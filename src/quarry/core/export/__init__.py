"""Export: write ExtractionResults to files. OWNER: export agent.

Contract:

    FORMATS: tuple[ExportFormat, ...]
    write(result: ExtractionResult, fmt: ExportFormat, path: Path,
          options: dict | None = None) -> list[Path]
    write_many(results: list[ExtractionResult], target: ExportTarget) -> list[Path]

Formats: txt, md, json (ExtractionResult.to_dict), csv, xlsx (openpyxl), docx
(python-docx), searchable-pdf (PyMuPDF, invisible text over the page image), hocr.
Output names via quarry.core.platform.sanitize_filename; text written with
encoding="utf-8".
"""
