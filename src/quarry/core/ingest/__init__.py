"""Ingest: turn input paths into page images. OWNER: ingest agent.

Contract (see docs/architecture.md):

    SUPPORTED_EXTENSIONS: frozenset[str]   # ".png", ".jpg", ".jpeg", ".tif", ".tiff",
                                           # ".bmp", ".webp", ".pdf", ...
    discover(inputs: list[Path], recursive: bool = False) -> list[Path]
    detect_kind(path: Path) -> DocumentKind
    page_count(path: Path) -> int
    sha256_file(path: Path) -> str
    load(path: Path, pdf_mode: PdfMode = PdfMode.AUTO, dpi: int = 300,
         cancel: CancelToken | None = None) -> Iterator[PageImage]

Uses PyMuPDF (`import pymupdf`) for PDFs and OpenCV/Pillow for images (EXIF orientation,
multi-page TIFF, 16-bit/alpha -> 8-bit BGR). Must read paths with non-ASCII names on
Windows (use np.fromfile + cv2.imdecode, never cv2.imread on raw str paths).
"""
