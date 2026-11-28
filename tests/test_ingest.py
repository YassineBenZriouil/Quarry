"""Tests for quarry.core.ingest: discovery, images (EXIF, TIFF, alpha, 16-bit), PDFs."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from conftest import CLEAN_TEXT, make_text_image
from quarry.core import ingest, platform
from quarry.core.models import DocumentKind
from quarry.core.pipeline_types import CancelToken, JobCancelled, PdfMode

HAS_TESSERACT = platform.find_tesseract(use_settings=False) is not None


def _save_pil(img: Image.Image, path: Path, **kw) -> Path:
    buf = io.BytesIO()
    img.save(buf, format=kw.pop("format", None) or path.suffix.lstrip(".").upper(), **kw)
    path.write_bytes(buf.getvalue())
    return path


def _text_pil() -> Image.Image:
    return Image.fromarray(cv2.cvtColor(make_text_image(), cv2.COLOR_BGR2RGB))


# --------------------------------------------------------------------------- discovery


def test_supported_extensions_and_filter() -> None:
    for ext in (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".pdf"):
        assert ext in ingest.SUPPORTED_EXTENSIONS
    assert all(e == e.lower() and e.startswith(".") for e in ingest.SUPPORTED_EXTENSIONS)
    flt = ingest.file_dialog_filter()
    assert flt.startswith("Images and PDFs (") and "*.pdf" in flt and "*.png" in flt
    assert ingest.is_supported("SCAN.PNG") and not ingest.is_supported("notes.txt")


def test_discover_sorts_dedupes_and_filters(tmp_path: Path) -> None:
    for name in ("page10.png", "page2.png", "page1.jpg", "notes.txt", ".hidden.png", "._x.png"):
        (tmp_path / name).write_bytes(b"x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "deep.pdf").write_bytes(b"x")
    flat = ingest.discover([tmp_path, tmp_path / "page2.png"])
    assert [p.name for p in flat] == ["page1.jpg", "page2.png", "page10.png"]
    deep = ingest.discover([tmp_path], recursive=True)
    assert [p.name for p in deep] == ["page1.jpg", "page2.png", "page10.png", "deep.pdf"]
    with pytest.raises(FileNotFoundError):
        ingest.discover([tmp_path / "missing"])


def test_sha256_and_kind(clean_text_image: Path, sample_pdf: Path) -> None:
    import hashlib

    assert (
        ingest.sha256_file(clean_text_image)
        == hashlib.sha256(clean_text_image.read_bytes()).hexdigest()
    )
    assert ingest.detect_kind(clean_text_image) == DocumentKind.IMAGE
    assert ingest.detect_kind(sample_pdf) == DocumentKind.PDF
    assert ingest.page_count(sample_pdf) == 3
    assert ingest.page_count(clean_text_image) == 1
    with pytest.raises(ingest.UnsupportedFormatError):
        ingest.detect_kind(Path("x.docx"))


# --------------------------------------------------------------------------- images


def test_load_png(clean_text_image: Path) -> None:
    pages = list(ingest.load(clean_text_image))
    assert len(pages) == 1
    p = pages[0]
    assert p.image.dtype == np.uint8 and p.image.ndim == 3 and p.image.shape[2] == 3
    assert np.array_equal(p.image, make_text_image())
    assert p.kind == DocumentKind.IMAGE and p.page_count == 1 and p.text_layer is None
    assert p.index == 0 and p.source_path == str(clean_text_image)


def test_load_unicode_path(unicode_path_image: Path) -> None:
    assert "é" in str(unicode_path_image)
    assert ingest.discover([unicode_path_image.parent]) == [unicode_path_image]
    page = next(ingest.load(unicode_path_image))
    assert page.image.shape[:2] == make_text_image().shape[:2]


def test_exif_orientation_is_applied(tmp_path: Path) -> None:
    base = _text_pil()  # wide image
    stored = base.transpose(Image.Transpose.ROTATE_90)  # stored rotated (tall) ...
    exif = Image.Exif()
    exif[0x0112] = 6  # ... with "rotate 90 CW to display" (orientation 6)
    path = _save_pil(stored, tmp_path / "photo.jpg", format="JPEG", exif=exif, quality=95)
    page = next(ingest.load(path))
    assert page.image.shape[1] > page.image.shape[0]  # displayed upright: wide again
    assert page.metadata["exif_orientation"] == 6


def test_multipage_tiff(tmp_path: Path) -> None:
    frames = [_text_pil(), _text_pil().convert("L"), _text_pil().convert("1")]
    path = tmp_path / "scan.tiff"
    buf = io.BytesIO()
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:], dpi=(200, 200))
    path.write_bytes(buf.getvalue())
    assert ingest.page_count(path) == 3
    assert ingest.detect_kind(path) == DocumentKind.TIFF
    pages = list(ingest.load(path))
    assert [p.index for p in pages] == [0, 1, 2]
    assert all(p.page_count == 3 and p.kind == DocumentKind.TIFF for p in pages)
    assert all(p.image.shape == pages[0].image.shape and p.image.shape[2] == 3 for p in pages)
    assert pages[0].dpi == 200 and pages[0].metadata["dpi_source"] == "file"


def test_alpha_and_16bit(tmp_path: Path) -> None:
    rgba = np.zeros((50, 80, 4), np.uint8)  # fully transparent -> white
    rgba[10:20, 10:20] = (0, 0, 0, 255)  # opaque black square
    p1 = _save_pil(Image.fromarray(rgba, "RGBA"), tmp_path / "alpha.png")
    img = next(ingest.load(p1)).image
    assert img[0, 0].tolist() == [255, 255, 255] and img[15, 15].tolist() == [0, 0, 0]

    g16 = (np.linspace(0, 65535, 100 * 60).reshape(60, 100)).astype(np.uint16)
    p2 = tmp_path / "deep.png"
    ok, buf = cv2.imencode(".png", g16)
    assert ok
    buf.tofile(str(p2))
    img16 = next(ingest.load(p2)).image
    assert img16.dtype == np.uint8 and img16.max() >= 250 and img16.min() <= 5


def test_webp_bmp_and_assumed_dpi(tmp_path: Path) -> None:
    for ext in (".webp", ".bmp"):
        path = tmp_path / f"img{ext}"
        ok, buf = cv2.imencode(ext, make_text_image())
        assert ok
        buf.tofile(str(path))
        page = next(ingest.load(path, dpi=250))
        assert page.image.shape[:2] == make_text_image().shape[:2]
        assert page.dpi == 250 and page.metadata["dpi_source"] == "assumed"


def test_corrupt_and_missing_images(tmp_path: Path) -> None:
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nnot really a png")
    with pytest.raises(ingest.CorruptFileError) as exc:
        list(ingest.load(bad))
    assert "broken.png" in str(exc.value)
    with pytest.raises(FileNotFoundError):
        list(ingest.load(tmp_path / "nope.png"))
    with pytest.raises(ingest.UnsupportedFormatError):
        list(ingest.load(tmp_path / "file.xyz"))


def test_cancel_between_pages(sample_pdf: Path) -> None:
    token = CancelToken()
    it = ingest.load(sample_pdf, cancel=token)
    next(it)
    token.cancel()
    with pytest.raises(JobCancelled):
        next(it)


# --------------------------------------------------------------------------- PDFs


def test_pdf_auto_text_layer_vs_ocr(sample_pdf: Path) -> None:
    pages = list(ingest.load(sample_pdf, dpi=150))
    assert [p.index for p in pages] == [0, 1, 2]
    assert all(p.kind == DocumentKind.PDF and p.page_count == 3 for p in pages)
    p0, p1, p2 = pages
    h, w = p0.image.shape[:2]
    assert abs(h - 842 * 150 / 72) <= 1.5 and abs(w - 595 * 150 / 72) <= 1.5
    assert p0.text_layer is not None and p1.text_layer is not None
    assert p2.text_layer is None  # image-only page -> needs OCR
    text0 = "\n".join(b.text for b in p0.text_layer)
    assert "Page one has a text layer" in text0 and "hello@example.com" in text0
    assert "Invoice total: 42.00 EUR" in "\n".join(b.text for b in p1.text_layer)
    assert p0.metadata["has_text_layer"] is True and p2.metadata["has_text_layer"] is False
    # bboxes are pixels at the render dpi: "Page" starts at x = 72pt -> 150 px
    first = p0.text_layer[0].lines[0].words[0]
    assert first.text == "Page"
    assert first.bbox.x0 == pytest.approx(150, abs=2)
    assert first.confidence is None
    # the box covers dark pixels in the rendered page
    b = first.bbox
    crop = p0.image[int(b.y0) : int(b.y1), int(b.x0) : int(b.x1)]
    assert crop.min() < 100


def test_pdf_modes(sample_pdf: Path) -> None:
    ocr = list(ingest.load(sample_pdf, pdf_mode=PdfMode.OCR, dpi=72))
    assert all(p.text_layer is None for p in ocr)
    tl = list(ingest.load(sample_pdf, pdf_mode=PdfMode.TEXT_LAYER, dpi=72))
    assert all(p.text_layer is not None for p in tl)
    assert tl[2].text_layer == []


def test_pdf_rotated_page_boxes(tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Rotated page with text layer", fontsize=18)
    page.set_rotation(90)
    path = tmp_path / "rot.pdf"
    doc.save(str(path))
    doc.close()
    p = next(ingest.load(path, dpi=100))
    assert p.image.shape[1] > p.image.shape[0]  # landscape after /Rotate 90
    assert p.text_layer
    for w in p.text_layer[0].words:
        crop = p.image[int(w.bbox.y0) : int(w.bbox.y1) + 1, int(w.bbox.x0) : int(w.bbox.x1) + 1]
        assert crop.size and crop.min() < 128, w.text


def test_pdf_garbage_and_invisible_layers(tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    g = doc.new_page()
    g.insert_text((72, 100), "░▒▓ ### %%% @@@ ^^^ ~~~ +++ === ||| ###", fontsize=12)
    inv = doc.new_page()
    inv.insert_text((72, 100), "Invisible OCR layer with real words inside", render_mode=3)
    path = tmp_path / "layers.pdf"
    doc.save(str(path))
    doc.close()
    garbage, invisible = list(ingest.load(path, dpi=72))
    assert garbage.text_layer is None
    assert "garbage" in garbage.metadata["text_layer_reason"]
    assert invisible.text_layer is not None
    assert invisible.metadata["text_layer_invisible"] > 0.9


def test_scanned_pdf_with_stamp_text_uses_ocr(tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    ok, png = cv2.imencode(".png", np.full((842, 595, 3), 250, np.uint8))
    assert ok
    page.insert_image(page.rect, stream=png.tobytes())
    page.insert_text((20, 830), "Scanned with SomeScanner App", fontsize=8)
    path = tmp_path / "scan.pdf"
    doc.save(str(path))
    doc.close()
    p = next(ingest.load(path, dpi=72))
    assert p.text_layer is None
    assert p.metadata["text_layer_reason"].startswith("scanned")


def test_encrypted_and_corrupt_pdf(tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret text content here for the test")
    enc = tmp_path / "locked.pdf"
    doc.save(
        str(enc),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="pw",
        owner_pw="owner",
    )
    doc.close()
    with pytest.raises(ingest.EncryptedPdfError):
        list(ingest.load(enc))
    with pytest.raises(ingest.EncryptedPdfError):
        list(ingest.load(enc, password="wrong"))
    pages = list(ingest.load(enc, password="pw", pdf_mode=PdfMode.TEXT_LAYER, dpi=72))
    assert "secret" in pages[0].text_layer[0].text

    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.7\nthis is not a pdf at all")
    with pytest.raises(ingest.CorruptFileError):
        list(ingest.load(bad))
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(ingest.CorruptFileError):
        ingest.page_count(empty)
    assert issubclass(ingest.EncryptedPdfError, ingest.IngestError)


def test_pdf_file_not_locked_after_load(sample_pdf: Path) -> None:
    gen = ingest.load(sample_pdf)
    next(gen)
    # the PDF was read into memory: the file can be replaced/deleted mid-iteration
    sample_pdf.unlink()
    assert len(list(gen)) == 2


def test_document_metadata(sample_pdf: Path, clean_text_image: Path) -> None:
    meta = ingest.document_metadata(sample_pdf)
    assert meta["kind"] == "pdf" and meta["page_count"] == 3 and meta["file_size"] > 0
    assert ingest.document_metadata(clean_text_image)["page_count"] == 1


@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract not installed")
def test_image_only_pdf_page_is_ocrable(sample_pdf: Path, quarry_home: Path) -> None:
    from quarry.core.engines.base import OcrOptions
    from quarry.core.engines.tesseract import TesseractEngine

    page = list(ingest.load(sample_pdf))[2]
    blocks = TesseractEngine().recognize(page.image, OcrOptions())
    text = " ".join(b.text for b in blocks)
    assert " ".join(text.split()).lower() == CLEAN_TEXT.lower()
