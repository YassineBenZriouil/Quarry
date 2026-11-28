"""Tests for the ``quarry`` CLI (fake stages; no Tesseract needed)."""

from __future__ import annotations

import json
import signal
import threading
from pathlib import Path

import pytest

from pipeline_fakes import install_fakes, uninstall_engine, write_fake
from quarry import __version__, cli
from quarry.core.library import Library
from quarry.core.pipeline_types import CancelToken


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, quarry_home: Path):
    f = install_fakes(monkeypatch)
    yield f
    uninstall_engine()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    d = tmp_path / "imgs"
    write_fake(d / "b.png", "pages=1 b")  # distinct content -> distinct sha256
    write_fake(d / "a.jpg", "pages=1 a")
    write_fake(d / "notes.txt", "ignored")
    return d


def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_version(capsys) -> None:
    code, out, _ = run(capsys, "--version")
    assert code == 0 and __version__ in out


def test_no_command_is_usage_error(capsys) -> None:
    code, _, err = run(capsys)
    assert code == 2 and "usage" in err.lower()
    assert run(capsys, "extract")[0] == 2  # missing inputs


def test_classic_default_matches_main_py(
    fakes, folder: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    code, out, _ = run(capsys, "extract", str(folder))
    assert code == 0
    dest = tmp_path / "extracted_text.txt"
    assert f"Wrote {dest}" in out
    text = dest.read_text(encoding="utf-8")
    body = "hello world@example.com"
    assert text == f"--- a.jpg ---\n{body}\n\n\n--- b.png ---\n{body}\n\n\n"
    with Library() as lib:  # saved to the library by default
        assert lib.stats().documents == 2


def test_classic_failed_file_and_output_dir(fakes, folder: Path, tmp_path: Path, capsys) -> None:
    write_fake(folder / "c.png", "BROKEN")
    outdir = tmp_path / "out"
    outdir.mkdir()
    code, _, err = run(capsys, "extract", str(folder), "-o", str(outdir), "--no-library", "-q")
    assert code == 1
    assert "failed:" in err and "c.png" in err
    text = (outdir / "extracted_text.txt").read_text(encoding="utf-8")
    assert "--- c.png ---\nError reading image.\n\n" in text
    with Library() as lib:
        assert lib.stats().documents == 0


def test_formats_merge_and_options(fakes, folder: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "exp"
    code, stdout, _ = run(
        capsys,
        "extract",
        str(folder),
        "-f",
        "txt",
        "-f",
        "json",
        "-o",
        str(out),
        "--engine",
        "fake",
        "--lang",
        "eng+fra",
        "--enhance",
        "receipt",
        "--pdf-mode",
        "ocr",
        "--tables",
        "--entities",
        "--jobs",
        "2",
        "--no-library",
        "-q",
    )
    assert code == 0 and stdout == ""
    calls = fakes.export.calls
    assert [t.format.value for _, t in calls] == ["txt", "json"]
    assert all(t.path == out and not t.options for _, t in calls)
    res = calls[0][0][0]
    assert res.document.pages[0].languages == ["eng", "fra"]
    assert res.document.pages[0].tables and res.entities
    assert not (tmp_path / "extracted_text.txt").exists()

    fakes.export.calls.clear()
    merged = tmp_path / "all.md"
    code, _, _ = run(
        capsys,
        "extract",
        str(folder),
        "-f",
        "md",
        "-o",
        str(merged),
        "--merge",
        "--no-library",
        "-q",
    )
    assert code == 0
    ((_, target),) = fakes.export.calls
    assert target.path == merged and target.options == {"single_file": True}
    res = fakes.export.calls[0][0][0]
    assert res.document.pages[0].tables == [] and res.entities == []  # off by default


def test_file_output_needs_merge_for_many_inputs(fakes, folder: Path, tmp_path: Path, capsys):
    code, _, err = run(capsys, "extract", str(folder), "-f", "txt", "-o", str(tmp_path / "x.txt"))
    assert code == 2 and "--merge" in err


def test_json_progress(fakes, folder: Path, tmp_path: Path, capsys) -> None:
    code, out, _ = run(
        capsys,
        "extract",
        str(folder),
        "--json-progress",
        "--no-library",
        "-o",
        str(tmp_path / "o"),
    )
    assert code == 0
    lines = [json.loads(ln) for ln in out.splitlines()]
    assert lines[0]["type"] == "progress"
    progress = [ln for ln in lines if ln["type"] == "progress"]
    assert progress[-1]["status"] == "done" and progress[-1]["fraction"] == 1.0
    summary = lines[-1]
    assert summary["type"] == "summary" and summary["processed"] == 2
    assert summary["exported"][0].endswith("extracted_text.txt")


def test_no_supported_files(fakes, tmp_path: Path, capsys) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    code, _, err = run(capsys, "extract", str(empty), "--no-library")
    assert code == 2 and "no supported files" in err


def test_recursive_flag(fakes, tmp_path: Path, monkeypatch, capsys) -> None:
    write_fake(tmp_path / "root" / "sub" / "deep.png")
    monkeypatch.chdir(tmp_path)
    assert run(capsys, "extract", str(tmp_path / "root"), "--no-library")[0] == 2
    code, _, _ = run(capsys, "extract", str(tmp_path / "root"), "-r", "--no-library", "-q")
    assert code == 0
    assert "deep.png" in (tmp_path / "extracted_text.txt").read_text(encoding="utf-8")


def test_cancel_returns_130(fakes, folder: Path, monkeypatch, tmp_path, capsys) -> None:
    from quarry.core import pipeline
    from quarry.core.pipeline_types import JobCancelled

    def cancelled(*a, **k):
        raise JobCancelled()

    monkeypatch.setattr(pipeline, "run_job_detailed", cancelled)
    code, _, err = run(capsys, "extract", str(folder), "--no-library")
    assert code == 130 and "Cancelled" in err


def test_sigint_handler_cancels_then_aborts() -> None:
    token = CancelToken()
    before = signal.getsignal(signal.SIGINT)
    with cli._sigint_cancels(token):
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler) and handler is not before
        handler(signal.SIGINT, None)  # type: ignore[operator]
        assert token.cancelled
        with pytest.raises(KeyboardInterrupt):
            handler(signal.SIGINT, None)  # type: ignore[operator]
    assert signal.getsignal(signal.SIGINT) is before
    # off the main thread it is a no-op
    errors = []

    def worker() -> None:
        try:
            with cli._sigint_cancels(CancelToken()):
                pass
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert not errors


def test_search_and_library_commands(fakes, folder: Path, tmp_path: Path, capsys) -> None:
    db = tmp_path / "lib.sqlite3"
    assert (
        run(capsys, "--db", str(db), "extract", str(folder), "-o", str(tmp_path / "o"), "-q")[0]
        == 0
    )
    code, out, _ = run(capsys, "--db", str(db), "search", "hello")
    assert code == 0 and "[hello]" in out and "page 1" in out
    code, out, _ = run(capsys, "--db", str(db), "search", "hello", "--json", "--kind", "image")
    hits = json.loads(out)
    assert len(hits) == 2 and hits[0]["page"] == 0
    assert run(capsys, "--db", str(db), "search", "zzzz")[1].strip() == "No matches."

    code, out, _ = run(capsys, "--db", str(db), "library", "list", "--json", "--sort", "title_asc")
    docs = json.loads(out)
    assert [d["title"] for d in docs] == ["a.jpg", "b.png"]
    doc_id = docs[0]["doc_id"]
    code, out, _ = run(capsys, "--db", str(db), "library", "list")
    assert doc_id in out and "a.jpg" in out

    code, out, _ = run(capsys, "--db", str(db), "library", "show", doc_id[:8])
    assert code == 0 and "a.jpg" in out and "hello world" in out
    code, out, _ = run(capsys, "--db", str(db), "library", "show", doc_id, "--text")
    assert out.strip() == "hello world@example.com"
    code, out, _ = run(capsys, "--db", str(db), "library", "show", doc_id, "--json")
    assert json.loads(out)["document"]["id"] == doc_id
    assert run(capsys, "--db", str(db), "library", "show", "ffffffff")[0] == 1

    code, out, _ = run(capsys, "--db", str(db), "library", "stats", "--json")
    assert json.loads(out)["documents"] == 2
    code, out, _ = run(capsys, "--db", str(db), "library", "jobs")
    assert "done" in out and "2/2 files" in out

    backup = tmp_path / "bk" / "copy.sqlite3"
    assert run(capsys, "--db", str(db), "library", "export", str(backup))[0] == 0
    with Library(backup) as copy:
        assert copy.stats().documents == 2
    dump = tmp_path / "dump.json"
    assert run(capsys, "--db", str(db), "library", "export", str(dump))[0] == 0
    assert len(json.loads(dump.read_text(encoding="utf-8"))["documents"]) == 2
    assert run(capsys, "--db", str(db), "library", "vacuum")[0] == 0

    code, out, _ = run(capsys, "--db", str(db), "library", "delete", doc_id, "nope1234")
    assert code == 1 and f"Deleted {doc_id}" in out
    assert run(capsys, "--db", str(db), "library", "jobs", "--clear")[0] == 0
    code, out, _ = run(capsys, "--db", str(db), "library", "stats")
    assert "documents: 1" in out and "jobs: 0" in out


def test_cache_flag_skips_ocr(fakes, folder: Path, tmp_path: Path, capsys) -> None:
    db = tmp_path / "lib.sqlite3"
    assert run(capsys, "--db", str(db), "extract", str(folder), "-o", str(tmp_path), "-q")[0] == 0
    calls = fakes.engine.calls
    from quarry.core import pipeline

    pipeline.RESULT_CACHE.clear()
    code, out, _ = run(
        capsys,
        "--db",
        str(db),
        "extract",
        str(folder),
        "-o",
        str(tmp_path),
        "--cache",
        "--json-progress",
    )
    assert code == 0 and fakes.engine.calls == calls
    assert len(json.loads(out.splitlines()[-1])["cached"]) == 2


def test_engines_command(fakes, capsys) -> None:
    code, out, _ = run(capsys, "engines")
    assert code == 0 and "fake" in out and "available" in out and "tesseract binary:" in out
    code, out, _ = run(capsys, "engines", "--json")
    data = json.loads(out)
    fake = next(e for e in data["engines"] if e["name"] == "fake")
    assert fake["available"] and fake["languages"] == ["eng", "fra"]
    assert "tesseract_path" in data


def test_doctor(fakes, capsys, quarry_home: Path) -> None:
    code, out, _ = run(capsys, "doctor", "--json")
    assert code == 0
    info = json.loads(out)
    for key in ("platform", "python", "tesseract", "packages", "sqlite", "dirs", "library"):
        assert key in info
    assert info["dirs"]["data"]["writable"] is True
    assert info["dirs"]["data"]["path"].startswith(str(quarry_home))
    assert info["packages"]["numpy"]
    assert isinstance(info["sqlite"]["fts5"], bool)
    code, out, _ = run(capsys, "doctor")
    assert code == 0 and "diagnostics" in out and "python:" in out and "tesseract.path" in out


def test_doctor_windows_branch(fakes, monkeypatch, capsys) -> None:
    from quarry.core import platform as qp

    monkeypatch.setattr(qp, "IS_WINDOWS", True)
    monkeypatch.setattr(qp, "IS_MAC", False)
    monkeypatch.setattr(qp, "find_tesseract", lambda *a, **k: None)
    info = cli.doctor_info()
    assert info["os"] == "windows" and info["tesseract"]["path"] is None
    assert isinstance(info["tesseract"]["candidates"], list)


def test_write_classic_is_utf8(tmp_path: Path) -> None:
    files = [tmp_path / "reçu_été.png", tmp_path / "bad.png"]
    dest = cli.write_classic(files, {str(files[0]): "café"}, tmp_path / "o" / "x.txt")
    assert (
        dest.read_bytes()
        == ("--- reçu_été.png ---\ncafé\n\n--- bad.png ---\nError reading image.\n\n").encode()
    )
