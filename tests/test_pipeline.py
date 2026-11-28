"""Tests for quarry.core.pipeline (run_job, process_page, JobQueue) using fake stages."""

from __future__ import annotations

import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

from pipeline_fakes import (
    PAGE_H,
    PAGE_W,
    FakeEngine,
    UnavailableEngine,
    install_fakes,
    uninstall_engine,
    write_fake,
)
from quarry.core import pipeline
from quarry.core.engines import registry
from quarry.core.library import Library
from quarry.core.models import BBox, Document, DocumentKind, ExtractionResult, PageImage
from quarry.core.pipeline import (
    JobOutcome,
    JobQueue,
    QueueEventKind,
    _CoordMap,
    options_key,
    process_page,
    quality_hints,
    run_job,
    run_job_detailed,
)
from quarry.core.pipeline_types import (
    CancelToken,
    EnhanceOptions,
    EnhancePreset,
    ExportFormat,
    ExportTarget,
    JobCancelled,
    JobSpec,
    JobStatus,
    PdfMode,
    ProgressEvent,
)


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, quarry_home: Path):
    f = install_fakes(monkeypatch)
    yield f
    uninstall_engine()


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    d = tmp_path / "in"
    write_fake(d / "a.png", "pages=1")
    write_fake(d / "b.pdf", "pages=3")
    write_fake(d / "c.jpg", "pages=2")
    write_fake(d / "skip.txt", "pages=9")
    return d


def collect() -> tuple[list[ProgressEvent], callable]:
    events: list[ProgressEvent] = []
    return events, events.append


def test_run_job_basic(fakes, inputs: Path) -> None:
    events, cb = collect()
    spec = JobSpec(inputs=[inputs], engine="fake")
    results = run_job(spec, cb)
    assert [Path(r.document.source_path).name for r in results] == ["a.png", "b.pdf", "c.jpg"]
    assert [r.document.page_count for r in results] == [1, 3, 2]
    r = results[1]
    assert r.document.kind == DocumentKind.PDF
    assert r.document.sha256 and len(r.document.sha256) == 64
    page = r.document.pages[0]
    assert page.engine == "fake" and page.text == "hello world@example.com"
    assert page.width == PAGE_W and page.height == PAGE_H and page.languages == ["eng"]
    assert page.tables and page.tables[0].detector == "fake"
    assert r.entities and r.entities[0].value == "world@example.com"
    assert {"ocr", "enhance", "layout", "tables", "entities", "ingest"} <= set(
        r.document.metadata["timings_ms"]
    )
    assert r.elapsed_ms > 0 and page.elapsed_ms > 0
    # progress
    fracs = [e.fraction for e in events]
    assert fracs == sorted(fracs)
    assert events[-1].status == JobStatus.DONE and events[-1].fraction == 1.0
    assert all(e.job_id == spec.job_id for e in events)
    page_events = [e for e in events if e.page is not None]
    assert len(page_events) == 6
    assert any(e.file and e.file.endswith("b.pdf") and e.page_count == 3 for e in page_events)
    assert max(e.fraction for e in events[:-1]) < 1.0


def test_fraction_weighted_by_pages(fakes, tmp_path: Path) -> None:
    write_fake(tmp_path / "one.png", "pages=1")
    write_fake(tmp_path / "three.pdf", "pages=3")
    events, cb = collect()
    run_job(JobSpec(inputs=[tmp_path], engine="fake"), cb)
    done_one = next(e for e in events if e.message.startswith("Finished one.png"))
    assert done_one.fraction == pytest.approx(0.25)


def test_file_error_isolated(fakes, inputs: Path) -> None:
    write_fake(inputs / "bad.png", "BROKEN")
    events, cb = collect()
    out = run_job_detailed(JobSpec(inputs=[inputs], engine="fake"), cb)
    assert len(out.results) == 3
    assert [Path(f.path).name for f in out.failures] == ["bad.png"]
    assert "cannot decode" in out.failures[0].error and out.failures[0].traceback
    failed = [e for e in events if e.status == JobStatus.FAILED]
    assert failed and failed[0].file and failed[0].file.endswith("bad.png") and failed[0].error
    assert events[-1].status == JobStatus.DONE and "1 failed" in events[-1].message
    assert out.status == JobStatus.DONE and not out.ok


def test_missing_input_reported(fakes, tmp_path: Path) -> None:
    good = write_fake(tmp_path / "x.png")
    out = run_job_detailed(JobSpec(inputs=[good, tmp_path / "nope.png"], engine="fake"))
    assert len(out.results) == 1
    assert out.failures and "not found" in out.failures[0].error


def test_empty_job(fakes, tmp_path: Path) -> None:
    events, cb = collect()
    assert run_job(JobSpec(inputs=[tmp_path], engine="fake"), cb) == []
    assert events[-1].status == JobStatus.DONE


def test_text_layer_used_and_ocr_skipped(fakes, tmp_path: Path) -> None:
    pdf = write_fake(tmp_path / "t.pdf", "pages=2 textlayer")
    res = run_job(JobSpec(inputs=[pdf], engine="fake"))[0]
    assert fakes.engine.calls == 0 and fakes.enhance.calls == 0
    p = res.document.pages[0]
    assert p.engine == "text-layer" and p.text_layer_used and p.text == "layer0"
    assert p.languages == []
    res = run_job(JobSpec(inputs=[pdf], engine="fake", pdf_mode=PdfMode.OCR))[0]
    assert fakes.engine.calls == 2
    assert res.document.pages[0].engine == "fake" and not res.document.pages[0].text_layer_used


def test_text_layer_mode_never_ocrs(fakes, tmp_path: Path) -> None:
    pdf = write_fake(tmp_path / "scan.pdf", "pages=1")
    res = run_job(JobSpec(inputs=[pdf], engine="fake", pdf_mode=PdfMode.TEXT_LAYER))[0]
    assert fakes.engine.calls == 0
    assert res.document.pages[0].blocks == []
    assert any("text-layer" in w for w in res.document.pages[0].warnings)
    img = write_fake(tmp_path / "img.png", "pages=1")  # images are always OCR'd
    run_job(JobSpec(inputs=[img], engine="fake", pdf_mode=PdfMode.TEXT_LAYER))
    assert fakes.engine.calls == 1


@pytest.mark.parametrize(
    ("rotation", "scale", "expected"),
    [
        (0, 1.0, BBox(0, 0, 20, 20)),
        (0, 2.0, BBox(0, 0, 20, 20)),
        (90, 2.0, BBox(0, 90, 40, 100)),  # top-left of CW-rotated image = bottom-left
        (180, 1.0, BBox(180, 80, 200, 100)),
        (270, 1.5, BBox(160, 0, 200, 10)),
    ],
)
def test_bboxes_mapped_back(
    monkeypatch: pytest.MonkeyPatch, quarry_home: Path, tmp_path: Path, rotation, scale, expected
) -> None:
    f = install_fakes(monkeypatch, rotation=rotation, scale=scale)
    try:
        img = write_fake(tmp_path / "r.png")
        page = run_job(JobSpec(inputs=[img], engine="fake"))[0].document.pages[0]
    finally:
        uninstall_engine()
    assert page.rotation == rotation
    assert (page.width, page.height) == (PAGE_W, PAGE_H)
    for got in (
        page.blocks[0].bbox,
        page.blocks[0].lines[0].bbox,
        page.blocks[0].lines[0].words[0].bbox,
    ):
        assert got is not None
        assert got.to_list() == pytest.approx(expected.to_list(), abs=0.6)
    cell = page.tables[0].cells[0].bbox
    assert cell is not None and cell.x1 <= PAGE_W and cell.y1 <= PAGE_H
    # OCR dpi reflects the upscale
    assert f.engine.last_options is not None
    assert f.engine.last_options.dpi == round(300 * scale)


def test_coordmap_matches_cv2_rotation() -> None:
    import cv2

    img = np.full((100, 200), 255, np.uint8)
    img[80:100, 0:20] = 0  # black square, bottom-left
    for rot, code in (
        (90, cv2.ROTATE_90_CLOCKWISE),
        (180, cv2.ROTATE_180),
        (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
    ):
        r = cv2.rotate(img, code)
        ys, xs = np.where(r == 0)
        box = BBox(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
        back = _CoordMap(200, 100, rot, r.shape[1], r.shape[0]).bbox(box)
        assert back is not None
        assert back.to_list() == pytest.approx([0, 80, 20, 100], abs=1)


def test_process_page_direct(fakes) -> None:
    page = PageImage(0, np.full((50, 60, 3), 255, np.uint8), 300, "x.png", DocumentKind.IMAGE)
    out = process_page(page, JobSpec(inputs=[], engine="fake"), fakes.engine)
    assert out.text == "hello world@example.com"
    out2 = process_page(page, JobSpec(inputs=[], engine="fake", detect_tables=False))
    assert out2.tables == []
    assert any("resolution" in w for w in out.warnings)


def test_missing_optional_stages_degrade(monkeypatch, fakes, tmp_path: Path) -> None:
    for name in ("quarry.core.enhance", "quarry.core.extract"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "quarry.core.layout.order", None)  # -> ImportError
    monkeypatch.setitem(sys.modules, "quarry.core.layout.tables", None)
    img = write_fake(tmp_path / "x.png")
    res = run_job(JobSpec(inputs=[img], engine="fake"))[0]
    assert res.document.pages[0].text == "hello world@example.com"
    assert res.entities == []
    warnings = res.warnings + res.document.pages[0].warnings
    assert any("enhancement unavailable" in w for w in warnings)
    assert any("table detection unavailable" in w for w in warnings)
    assert any("entity extraction unavailable" in w for w in warnings)


def test_stage_exception_becomes_warning(monkeypatch, fakes, tmp_path: Path) -> None:
    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(fakes.tables, "detect", boom)
    monkeypatch.setattr(fakes.enhance, "apply_with_report", boom)
    res = run_job(JobSpec(inputs=[write_fake(tmp_path / "x.png")], engine="fake"))[0]
    w = res.document.pages[0].warnings
    assert any("table detection failed" in x for x in w)
    assert any("enhancement failed" in x for x in w)


def test_engine_unavailable_fails_ocr_files_only(monkeypatch, fakes, tmp_path: Path) -> None:
    registry.register("broken", UnavailableEngine())
    write_fake(tmp_path / "scan.png")
    write_fake(tmp_path / "text.pdf", "pages=1 textlayer")
    out = run_job_detailed(JobSpec(inputs=[tmp_path], engine="broken"))
    assert [Path(r.document.source_path).name for r in out.results] == ["text.pdf"]
    assert "not installed" in out.failures[0].error


def test_cancel_between_pages(fakes, tmp_path: Path) -> None:
    write_fake(tmp_path / "a.pdf", "pages=5")
    write_fake(tmp_path / "b.pdf", "pages=5")
    token = CancelToken()
    events: list[ProgressEvent] = []

    def cb(ev: ProgressEvent) -> None:
        events.append(ev)
        if ev.page == 1:
            token.cancel()

    with pytest.raises(JobCancelled) as info:
        run_job(JobSpec(inputs=[tmp_path], engine="fake"), cb, token)
    assert fakes.engine.calls == 2
    assert events[-1].status == JobStatus.CANCELLED
    outcome: JobOutcome = info.value.outcome  # type: ignore[attr-defined]
    assert outcome.status == JobStatus.CANCELLED and outcome.results == []
    assert not fakes.export.calls


def test_parallel_deterministic_and_callbacks_on_caller_thread(monkeypatch, quarry_home, tmp_path):
    f = install_fakes(monkeypatch, engine=FakeEngine(delay=0.01))
    try:
        names = [f"f{i:02d}.png" for i in range(12)]
        for i, n in enumerate(names):
            write_fake(tmp_path / n, f"pages={1 + i % 3}")
        write_fake(tmp_path / "f05.png", "BROKEN")
        threads: set[int] = set()
        events: list[ProgressEvent] = []

        def cb(ev: ProgressEvent) -> None:
            threads.add(threading.get_ident())
            events.append(ev)

        out = run_job_detailed(JobSpec(inputs=[tmp_path], engine="fake"), cb, max_workers=4)
    finally:
        uninstall_engine()
    assert threads == {threading.get_ident()}
    assert [Path(r.document.source_path).name for r in out.results] == [
        n for n in names if n != "f05.png"
    ]
    assert [Path(x.path).name for x in out.failures] == ["f05.png"]
    assert len(f.engine.threads) > 1
    fr = [e.fraction for e in events]
    assert fr == sorted(fr) and fr[-1] == 1.0


def test_parallel_cancel(monkeypatch, quarry_home, tmp_path):
    install_fakes(monkeypatch, engine=FakeEngine(delay=0.02))
    try:
        for i in range(8):
            write_fake(tmp_path / f"p{i}.pdf", "pages=4")
        token = CancelToken()

        def cb(ev: ProgressEvent) -> None:
            if ev.page is not None:
                token.cancel()

        t0 = time.monotonic()
        with pytest.raises(JobCancelled):
            run_job_detailed(JobSpec(inputs=[tmp_path], engine="fake"), cb, token, max_workers=3)
        assert time.monotonic() - t0 < 5
    finally:
        uninstall_engine()


def test_result_cache(fakes, inputs: Path) -> None:
    spec = JobSpec(inputs=[inputs], engine="fake")
    first = run_job_detailed(spec, use_cache=True)
    calls = fakes.engine.calls
    second = run_job_detailed(JobSpec(inputs=[inputs], engine="fake"), use_cache=True)
    assert fakes.engine.calls == calls
    assert len(second.cached) == 3
    assert [r.text for r in second.results] == [r.text for r in first.results]
    # different options -> cache miss
    run_job_detailed(JobSpec(inputs=[inputs], engine="fake", detect_tables=False), use_cache=True)
    assert fakes.engine.calls > calls
    # cached result is a copy
    second.results[0].document.pages.clear()
    third = run_job_detailed(JobSpec(inputs=[inputs], engine="fake"), use_cache=True)
    assert third.results[0].document.pages


def test_options_key() -> None:
    a = JobSpec(inputs=[Path("x")])
    b = JobSpec(inputs=[Path("y")])
    assert options_key(a) == options_key(b)
    c = JobSpec(inputs=[Path("x")], enhance=EnhanceOptions(EnhancePreset.RECEIPT))
    assert options_key(a) != options_key(c)


def test_save_to_library_with_thumbnails_and_history(fakes, inputs: Path, tmp_path: Path):
    with Library(tmp_path / "lib.sqlite3") as lib:
        spec = JobSpec(inputs=[inputs], engine="fake", save_to_library=True)
        out = run_job_detailed(spec, library=lib)
        assert len(out.doc_ids) == 3
        assert lib.stats().documents == 3
        assert lib.get_thumbnail(out.doc_ids[1], 2) is not None
        assert lib.search("hello")
        job = lib.get_job(spec.job_id)
        assert job and job.status == "done" and job.n_done == 3 and job.n_pages == 6
        assert lib.summary(out.doc_ids[0]).job_id == spec.job_id  # type: ignore[union-attr]
        # cache served from the library on a fresh process cache
        pipeline.RESULT_CACHE.clear()
        calls = fakes.engine.calls
        again = run_job_detailed(
            JobSpec(inputs=[inputs], engine="fake", save_to_library=True),
            library=lib,
            use_cache=True,
        )
        assert fakes.engine.calls == calls and again.doc_ids == out.doc_ids
        assert lib.stats().documents == 3


def test_save_to_default_library(fakes, inputs: Path, quarry_home: Path) -> None:
    out = run_job_detailed(JobSpec(inputs=[inputs], engine="fake", save_to_library=True))
    with Library() as lib:
        assert lib.stats().documents == 3 and out.doc_ids


def test_exports(fakes, inputs: Path, tmp_path: Path) -> None:
    targets = [
        ExportTarget(ExportFormat.TXT, tmp_path / "out"),
        ExportTarget(ExportFormat.JSON, tmp_path / "merged.json", {"single_file": True}),
        ExportTarget(ExportFormat.MD, tmp_path / "x", {"fail": True}),
    ]
    out = run_job_detailed(JobSpec(inputs=[inputs], engine="fake", exports=targets))
    assert len(fakes.export.calls) == 3
    assert [Path(r.document.source_path).name for r in fakes.export.calls[0][0]] == [
        "a.png",
        "b.pdf",
        "c.jpg",
    ]
    assert (tmp_path / "out" / "b.txt").exists() and (tmp_path / "merged.json").exists()
    assert len(out.exported) == 4
    assert out.export_errors and "disk full" in out.export_errors[0]
    assert out.status == JobStatus.DONE


def test_quality_hints() -> None:
    assert "page looks blank" in quality_hints(np.full((500, 500), 255, np.uint8))
    small = quality_hints(np.zeros((50, 50, 3), np.uint8), dpi=72)
    assert any("resolution" in h for h in small) and any("dpi" in h for h in small)
    rng = np.random.default_rng(0)
    noisy = rng.integers(0, 255, (600, 600), dtype=np.uint8)
    assert quality_hints(noisy) == []
    low = np.full((600, 600), 120, np.uint8)
    low[::2] = 135
    assert any("contrast" in h for h in quality_hints(low))


# ------------------------------------------------------------------ JobQueue


def fake_runner(log: list[str], fail: set[str] | None = None, pages: int = 3, delay: float = 0.0):
    fail = fail or set()

    def runner(spec, on_progress, cancel, *, gate=None, **kwargs) -> JobOutcome:
        name = spec.inputs[0].name
        log.append(name)
        if name in fail:
            raise RuntimeError(f"{name} exploded")
        out = JobOutcome(job_id=spec.job_id, files=list(spec.inputs))
        for i in range(pages):
            if gate:
                gate()
            cancel.raise_if_cancelled()
            time.sleep(delay)
            on_progress(ProgressEvent(spec.job_id, (i + 1) / pages, f"p{i}"))
        if "partial" in name:  # one file ok, one failed
            doc = Document(source_path="ok.png", kind=DocumentKind.IMAGE)
            out.results.append(ExtractionResult(document=doc))
            out.failures.append(pipeline.FileFailure(str(spec.inputs[0]), "bad page"))
        out.status = JobStatus.DONE
        return out

    return runner


def spec_for(name: str) -> JobSpec:
    return JobSpec(inputs=[Path(name)])


def test_queue_runs_in_order_and_emits_events() -> None:
    log: list[str] = []
    events = []
    q = JobQueue(fake_runner(log), autostart=False)
    q.subscribe(events.append)
    ids = q.extend([spec_for("a"), spec_for("b"), spec_for("c")])
    q.move(ids[2], 0)
    assert [it.job_id for it in q.items()] == [ids[2], ids[0], ids[1]]
    assert q.move_down(ids[2]) and q.move_up(ids[2]) and not q.move_up(ids[2])
    q.start()
    assert q.wait(5)
    q.shutdown()
    assert log == ["c", "a", "b"]
    assert all(it.status == JobStatus.DONE and it.fraction == 1.0 for it in q.items())
    kinds = [e.kind for e in events]
    assert kinds.count(QueueEventKind.ADDED) == 3
    assert kinds.count(QueueEventKind.STARTED) == 3
    assert kinds.count(QueueEventKind.FINISHED) == 3
    assert kinds.count(QueueEventKind.PROGRESS) == 9
    assert QueueEventKind.IDLE in kinds
    prog = next(e for e in events if e.kind == QueueEventKind.PROGRESS)
    assert prog.progress is not None and prog.item is not None


def test_queue_pause_resume_cancel_and_retry() -> None:
    log: list[str] = []
    q = JobQueue(fake_runner(log, fail={"bad"}, delay=0.01))
    q.pause()
    a = q.add(spec_for("a"))
    bad = q.add(spec_for("bad"))
    c = q.add(spec_for("c"))
    time.sleep(0.1)
    assert log == [] and q.paused
    assert q.cancel(c) and q.get(c).status == JobStatus.CANCELLED  # type: ignore[union-attr]
    assert q.remove(c)
    q.resume()
    assert q.wait(5)
    assert q.get(a).status == JobStatus.DONE  # type: ignore[union-attr]
    failed = q.get(bad)
    assert failed and failed.status == JobStatus.FAILED and "exploded" in (failed.error or "")
    assert q.retry_failed() == [bad]
    assert q.wait(5)
    assert log == ["a", "bad", "bad"] and q.get(bad).attempts == 1  # type: ignore[union-attr]
    assert q.clear_finished() == 2 and q.items() == []
    q.shutdown()


def test_queue_pause_mid_job_and_cancel_running() -> None:
    log: list[str] = []
    q = JobQueue(fake_runner(log, pages=50, delay=0.01))
    started = threading.Event()
    q.subscribe(lambda e: started.set() if e.kind == QueueEventKind.PROGRESS else None)
    jid = q.add(spec_for("long"))
    assert started.wait(5)
    q.pause()
    time.sleep(0.05)
    frac = q.get(jid).fraction  # type: ignore[union-attr]
    time.sleep(0.15)
    assert q.get(jid).fraction == frac  # type: ignore[union-attr]  # paused between pages
    assert q.running_job_id == jid
    assert q.cancel(jid)  # cancelling a paused job unblocks it
    assert q.wait(5)
    assert q.get(jid).status == JobStatus.CANCELLED  # type: ignore[union-attr]
    q.resume()
    assert q.retry(jid) == jid
    assert q.wait(5) and q.get(jid).status == JobStatus.DONE  # type: ignore[union-attr]
    q.shutdown()


def test_queue_retry_partial_files_and_duplicates() -> None:
    log: list[str] = []
    q = JobQueue(fake_runner(log))
    jid = q.add(spec_for("partial"))
    with pytest.raises(ValueError):
        q.add(q.get(jid).spec)  # type: ignore[union-attr]
    assert q.wait(5)
    new = q.retry(jid)
    assert new and new != jid
    assert q.wait(5)
    assert q.get(new).spec.inputs == [Path("partial")]  # type: ignore[union-attr]
    assert q.retry("missing") is None
    q.shutdown()


def test_queue_with_real_runner(fakes, inputs: Path) -> None:
    q = JobQueue()
    jid = q.add(JobSpec(inputs=[inputs], engine="fake"))
    assert q.wait(10)
    item = q.get(jid)
    assert item and item.status == JobStatus.DONE and len(item.results) == 3
    q.shutdown()
