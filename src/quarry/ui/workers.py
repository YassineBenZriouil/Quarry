"""Background work: a job queue on a dedicated QThreadPool, and generic tasks.

The core is synchronous. Each queue item runs ``services.run_job`` for one
file inside a :class:`QRunnable`. The runnable's signal object lives on the
GUI thread, so the worker's ``emit`` calls are queued to the GUI thread and
widgets are only ever touched there.
"""

from __future__ import annotations

import contextlib
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from quarry.core.models import ExtractionResult, new_id
from quarry.core.pipeline_types import (
    CancelToken,
    ExportTarget,
    JobCancelled,
    JobSpec,
    JobStatus,
    ProgressEvent,
)
from quarry.ui.services import Services

# --------------------------------------------------------------------------- generic task


class _TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _TaskSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            _safe_emit(self.signals.failed, _err(exc))
            return
        _safe_emit(self.signals.done, result)


def _safe_emit(signal: Any, *args: Any) -> None:
    """Emit from a worker; the receiver (and the signal object) may be gone at shutdown."""
    with contextlib.suppress(RuntimeError):
        signal.emit(*args)


_task_pool: QThreadPool | None = None
_live: set[Task] = set()


def task_pool() -> QThreadPool:
    global _task_pool
    if _task_pool is None:
        _task_pool = QThreadPool()
        _task_pool.setMaxThreadCount(3)
    return _task_pool


def run_task(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
             on_error: Callable[[str], None] | None = None) -> Task:
    """Run ``fn`` on a background thread; callbacks run on the GUI thread."""
    t = Task(fn)
    _live.add(t)

    # Callbacks may outlive their widgets (window closed while a task ran): a deleted
    # C++ object raises RuntimeError, which is safe to ignore here.
    def _done(r: object) -> None:
        _live.discard(t)
        if on_done is not None:
            _call_alive(on_done, r)

    def _fail(msg: str) -> None:
        _live.discard(t)
        if on_error is not None:
            _call_alive(on_error, msg)

    t.signals.done.connect(_done)
    t.signals.failed.connect(_fail)
    task_pool().start(t)
    return t


def _call_alive(fn: Callable[[Any], None], arg: Any) -> None:
    try:
        fn(arg)
    except RuntimeError as exc:
        if "deleted" not in str(exc):
            raise


def _err(exc: BaseException) -> str:
    msg = str(exc).strip() or exc.__class__.__name__
    if isinstance(exc, NotImplementedError):
        return f"This part of Quarry isn't available yet: {msg}"
    return msg


# --------------------------------------------------------------------------- queue model


@dataclass
class QueueItem:
    path: Path
    batch_id: str
    spec: JobSpec
    id: str = field(default_factory=new_id)
    status: str = JobStatus.QUEUED.value  # JobStatus value or "held"
    fraction: float = 0.0
    message: str = "Waiting"
    error: str | None = None
    detail: str | None = None
    page: int | None = None
    page_count: int | None = None
    started: float | None = None
    finished: float | None = None
    result: ExtractionResult | None = None
    cancel: CancelToken | None = None

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def is_final(self) -> bool:
        return self.status in ("done", "failed", "cancelled")

    def eta(self) -> float | None:
        if self.status != "running" or self.started is None or self.fraction <= 0.02:
            return None
        elapsed = time.monotonic() - self.started
        return elapsed * (1 - self.fraction) / self.fraction


@dataclass
class Batch:
    id: str
    spec: JobSpec
    merge_exports: list[ExportTarget]
    started: float = field(default_factory=time.monotonic)
    started_wall: float = field(default_factory=time.time)
    item_ids: list[str] = field(default_factory=list)
    finished: bool = False


class _JobSignals(QObject):
    progress = Signal(object)  # ProgressEvent
    finished = Signal(object)  # list[ExtractionResult]
    failed = Signal(str, str)  # message, traceback
    cancelled = Signal()


class _JobRunnable(QRunnable):
    def __init__(self, services: Services, spec: JobSpec, cancel: CancelToken,
                 gate: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.services, self.spec, self.cancel, self.gate = services, spec, cancel, gate
        self.signals = _JobSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        sig = self.signals
        try:
            results = self.services.run_job(
                self.spec, lambda ev: _safe_emit(sig.progress, ev), self.cancel, self.gate)
        except JobCancelled:
            _safe_emit(sig.cancelled)
            return
        except Exception as exc:  # noqa: BLE001
            _safe_emit(sig.failed, _err(exc), traceback.format_exc())
            return
        _safe_emit(sig.finished, results)


class JobQueue(QObject):
    """Per-file items grouped in batches; runs up to ``parallel`` at once."""

    itemAdded = Signal(str)  # noqa: N815
    itemChanged = Signal(str)  # noqa: N815
    itemRemoved = Signal(str)  # noqa: N815
    orderChanged = Signal()  # noqa: N815
    summaryChanged = Signal()  # noqa: N815
    itemFinished = Signal(str)  # noqa: N815  item id (done / failed / cancelled)
    batchFinished = Signal(str)  # noqa: N815
    exportFinished = Signal(str, object)  # noqa: N815  batch id, list[Path] | str (error)
    pausedChanged = Signal(bool)  # noqa: N815

    def __init__(self, services: Services, parallel: int = 1,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.services = services
        self.items: list[QueueItem] = []
        self.batches: dict[str, Batch] = {}
        self._by_id: dict[str, QueueItem] = {}
        self._runnables: dict[str, _JobRunnable] = {}
        self._paused = False
        self._running_evt = threading.Event()  # cleared while paused: workers block in gate
        self._running_evt.set()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, parallel))
        self._parallel = max(1, parallel)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)

    # -- queries ---------------------------------------------------------------------------
    def get(self, item_id: str) -> QueueItem | None:
        return self._by_id.get(item_id)

    def index_of(self, item_id: str) -> int:
        for i, it in enumerate(self.items):
            if it.id == item_id:
                return i
        return -1

    @property
    def paused(self) -> bool:
        return self._paused

    def running(self) -> list[QueueItem]:
        return [i for i in self.items if i.status == "running"]

    def pending(self) -> list[QueueItem]:
        return [i for i in self.items if i.status in ("queued", "held")]

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for i in self.items:
            c[i.status] = c.get(i.status, 0) + 1
        return c

    def overall_fraction(self) -> float:
        active = [i for i in self.items if i.status != "cancelled"]
        if not active:
            return 0.0
        return sum(1.0 if i.is_final else i.fraction for i in active) / len(active)

    def eta(self) -> float | None:
        done = [i for i in self.items if i.status == "done" and i.started and i.finished]
        remaining = [i for i in self.items if not i.is_final]
        if not remaining:
            return None
        if done:
            per = sum((i.finished or 0) - (i.started or 0) for i in done) / len(done)
        else:
            etas = [e for e in (i.eta() for i in self.running()) if e is not None]
            if not etas:
                return None
            r0 = self.running()[0]
            per = (time.monotonic() - (r0.started or time.monotonic())) / max(r0.fraction, 0.05)
        left = sum(1 - i.fraction for i in remaining)
        return per * left / self._parallel

    def is_active(self) -> bool:
        return any(not i.is_final for i in self.items)

    # -- mutations ---------------------------------------------------------------------------
    def set_parallel(self, n: int) -> None:
        self._parallel = max(1, int(n))
        self.pool.setMaxThreadCount(self._parallel)
        self._dispatch()

    def add_batch(self, files: list[Path], spec: JobSpec,
                  merge_exports: list[ExportTarget] | None = None) -> str:
        bid = new_id()
        batch = Batch(bid, spec, list(merge_exports or []))
        self.batches[bid] = batch
        for f in files:
            s = JobSpec.from_dict({**spec.to_dict(), "inputs": [str(f)], "job_id": new_id()})
            if merge_exports:
                s.exports = []
            item = QueueItem(Path(f), bid, s)
            self.items.append(item)
            self._by_id[item.id] = item
            batch.item_ids.append(item.id)
            self.itemAdded.emit(item.id)
        self.summaryChanged.emit()
        self._dispatch()
        return bid

    def pause(self) -> None:
        if not self._paused:
            self._paused = True
            self._running_evt.clear()
            self.pausedChanged.emit(True)
            self.summaryChanged.emit()

    def resume(self) -> None:
        if self._paused:
            self._paused = False
            self._running_evt.set()
            self.pausedChanged.emit(False)
            self.summaryChanged.emit()
            self._dispatch()

    def hold(self, item_id: str, held: bool = True) -> None:
        it = self.get(item_id)
        if it is None:
            return
        if held and it.status == "queued":
            it.status, it.message = "held", "On hold"
        elif not held and it.status == "held":
            it.status, it.message = "queued", "Waiting"
        else:
            return
        self.itemChanged.emit(item_id)
        self.summaryChanged.emit()
        self._dispatch()

    def cancel(self, item_id: str) -> None:
        it = self.get(item_id)
        if it is None or it.is_final:
            return
        if it.status == "running" and it.cancel is not None:
            it.cancel.cancel()
            it.message = "Cancelling…"
            self.itemChanged.emit(item_id)
            return
        it.status, it.message = "cancelled", "Cancelled"
        it.finished = time.monotonic()
        self.itemChanged.emit(item_id)
        self.itemFinished.emit(item_id)
        self._after_item(it)

    def cancel_all(self) -> None:
        for it in list(self.items):
            if not it.is_final:
                self.cancel(it.id)

    def retry(self, item_id: str) -> None:
        it = self.get(item_id)
        if it is None or it.status not in ("failed", "cancelled"):
            return
        it.status, it.fraction, it.message = "queued", 0.0, "Waiting"
        it.error = it.detail = None
        it.started = it.finished = None
        it.result = None
        batch = self.batches.get(it.batch_id)
        if batch is not None:
            batch.finished = False
        self.itemChanged.emit(item_id)
        self.summaryChanged.emit()
        self._dispatch()

    def retry_failed(self) -> None:
        for it in list(self.items):
            if it.status == "failed":
                self.retry(it.id)

    def remove(self, item_id: str) -> None:
        it = self.get(item_id)
        if it is None:
            return
        if it.status == "running":
            self.cancel(item_id)
            return
        self.items.remove(it)
        del self._by_id[item_id]
        batch = self.batches.get(it.batch_id)
        if batch is not None and item_id in batch.item_ids:
            batch.item_ids.remove(item_id)
        self.itemRemoved.emit(item_id)
        self.summaryChanged.emit()

    def clear_finished(self) -> None:
        for it in [i for i in self.items if i.is_final]:
            self.remove(it.id)

    def move(self, item_id: str, new_index: int) -> None:
        i = self.index_of(item_id)
        if i < 0:
            return
        new_index = max(0, min(len(self.items) - 1, new_index))
        if i == new_index:
            return
        it = self.items.pop(i)
        self.items.insert(new_index, it)
        self.orderChanged.emit()
        self._dispatch()

    def reorder(self, ids: list[str]) -> None:
        if sorted(ids) != sorted(self._by_id):
            return
        self.items = [self._by_id[i] for i in ids]
        self.orderChanged.emit()
        self._dispatch()

    def shutdown(self, wait_ms: int = 3000) -> None:
        self._paused = True
        self._running_evt.set()  # release paused workers so they see the cancel
        for it in self.items:
            if it.cancel is not None:
                it.cancel.cancel()
        self.pool.waitForDone(wait_ms)

    # -- dispatch ----------------------------------------------------------------------------
    def _dispatch(self) -> None:
        if self._paused:
            return
        free = self._parallel - len(self.running())
        for it in self.items:
            if free <= 0:
                break
            if it.status != "queued":
                continue
            self._start(it)
            free -= 1
        if self.running() and not self._tick.isActive():
            self._tick.start()

    def _start(self, it: QueueItem) -> None:
        it.status, it.message, it.fraction = "running", "Starting", 0.0
        it.started, it.cancel = time.monotonic(), CancelToken()
        r = _JobRunnable(self.services, it.spec, it.cancel, self._make_gate(it.cancel))
        iid = it.id
        r.signals.progress.connect(lambda ev, iid=iid: self._on_progress(iid, ev))
        r.signals.finished.connect(lambda res, iid=iid: self._on_finished(iid, res))
        r.signals.failed.connect(lambda m, tb, iid=iid: self._on_failed(iid, m, tb))
        r.signals.cancelled.connect(lambda iid=iid: self._on_cancelled(iid))
        self._runnables[iid] = r
        self.itemChanged.emit(iid)
        self.summaryChanged.emit()
        self.pool.start(r)

    def _make_gate(self, cancel: CancelToken) -> Callable[[], None]:
        evt = self._running_evt

        def gate() -> None:  # runs on the worker thread between pages
            while not evt.wait(0.2):
                if cancel.cancelled:
                    raise JobCancelled()
            if cancel.cancelled:
                raise JobCancelled()

        return gate

    @Slot()
    def _on_tick(self) -> None:
        if not self.running():
            self._tick.stop()
        self.summaryChanged.emit()

    def _on_progress(self, iid: str, ev: ProgressEvent) -> None:
        it = self.get(iid)
        if it is None or it.status != "running":
            return
        if ev.status == JobStatus.FAILED and ev.error:
            it.error = ev.error
            it.message = ev.message or "Couldn't read this file"
        elif ev.message:
            it.message = ev.message
        it.fraction = max(it.fraction, min(1.0, ev.fraction))
        it.page, it.page_count = ev.page, ev.page_count
        self.itemChanged.emit(iid)
        self.summaryChanged.emit()

    def _on_finished(self, iid: str, results: list[ExtractionResult]) -> None:
        self._runnables.pop(iid, None)
        it = self.get(iid)
        if it is None:
            return
        it.finished = time.monotonic()
        it.cancel = None
        if results:
            it.result = results[0]
            it.status, it.fraction = "done", 1.0
            pages = it.result.document.page_count
            secs = (it.finished - (it.started or it.finished))
            it.message = f"{pages} page{'s' if pages != 1 else ''} in {secs:.1f} s"
        else:
            it.status = "failed"
            it.error = it.error or "No text could be read from this file."
            it.message = "Couldn't read this file"
        self.itemChanged.emit(iid)
        self.itemFinished.emit(iid)
        self._after_item(it)

    def _on_failed(self, iid: str, message: str, tb: str) -> None:
        self._runnables.pop(iid, None)
        it = self.get(iid)
        if it is None:
            return
        it.finished = time.monotonic()
        it.cancel = None
        it.status, it.error, it.detail = "failed", message, tb
        it.message = "Failed"
        self.itemChanged.emit(iid)
        self.itemFinished.emit(iid)
        self._after_item(it)

    def _on_cancelled(self, iid: str) -> None:
        self._runnables.pop(iid, None)
        it = self.get(iid)
        if it is None:
            return
        it.finished = time.monotonic()
        it.cancel = None
        it.status, it.message = "cancelled", "Cancelled"
        self.itemChanged.emit(iid)
        self.itemFinished.emit(iid)
        self._after_item(it)

    def _after_item(self, it: QueueItem) -> None:
        self.summaryChanged.emit()
        batch = self.batches.get(it.batch_id)
        if batch is not None and not batch.finished:
            members = [self._by_id[i] for i in batch.item_ids if i in self._by_id]
            if all(m.is_final for m in members):
                batch.finished = True
                self._finish_batch(batch, members)
        self._dispatch()

    def _finish_batch(self, batch: Batch, members: list[QueueItem]) -> None:
        results = [m.result for m in members if m.result is not None]
        if batch.merge_exports and results:
            def work() -> list[Path]:
                out: list[Path] = []
                for t in batch.merge_exports:
                    out.extend(self.services.export(results, t))
                return out

            run_task(work, lambda paths: self.exportFinished.emit(batch.id, paths),
                     lambda err: self.exportFinished.emit(batch.id, err))
        self.batchFinished.emit(batch.id)
