"""Pipeline: orchestrates ingest -> enhance -> OCR -> layout/tables -> extraction ->
library -> export for a JobSpec. OWNER: pipeline agent.

Contract::

    def run_job(
        spec: JobSpec,
        on_progress: ProgressCallback | None = None,
        cancel: CancelToken | None = None,
    ) -> list[ExtractionResult]

    def process_page(page: PageImage, spec: JobSpec, engine: OcrEngine) -> Page

Synchronous; runs on the caller's thread. Calls ``cancel.raise_if_cancelled()`` between
pages and raises JobCancelled. A failure in one file does not abort the job: it emits a
ProgressEvent(status=FAILED, error=..., file=...) and moves on; the file is then absent
from the returned list. Emits a final ProgressEvent(fraction=1.0, status=DONE).
"""

from __future__ import annotations


def run_job(spec, on_progress=None, cancel=None):  # type: ignore[no-untyped-def]
    raise NotImplementedError("quarry.core.pipeline.run_job is not implemented yet")
