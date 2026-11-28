# OCR and document-AI landscape (as it bears on Quarry)

A short survey of the tools we looked at, what Quarry adopts **now**, and what it may adopt
**later**. Selection criteria: runs fully offline, installs from wheels on Windows and
macOS, acceptable size and speed on a laptop CPU, permissive-enough licence, and quality on
real documents (scans, phone photos, receipts, forms).

## Text recognition engines

| Tool | What it is | Strengths | Weaknesses | Quarry |
|---|---|---|---|---|
| **Tesseract 5** | Classic engine with an LSTM line recognizer; C++ binary, `pytesseract` wrapper | 100+ languages, word boxes and confidences, hOCR/TSV, fast on CPU, Apache-2.0 | Weak on photos, low contrast, curved/scene text; external binary to install | **Now — default engine** |
| **PaddleOCR / PP-OCR (v4/v5)** | Baidu's detector (DB) + angle classifier + CRNN/SVTR recognizer | Excellent on photos and dense text, multilingual models | PaddlePaddle runtime is heavy and awkward on Windows/macOS | Via RapidOCR |
| **RapidOCR** | PP-OCR models converted to ONNX, run with ONNX Runtime | Same quality as PaddleOCR, pip-only, models in the wheel, no network, Apache-2.0 | Line-level boxes only, smaller language set | **Now — neural engine & fallback** |
| **EasyOCR** | CRAFT detector + CRNN recognizer on PyTorch | Easy API, 80+ languages | Requires torch (big), slower on CPU than RapidOCR | Not planned (RapidOCR covers it) |
| **docTR** (Mindee) | DB/LinkNet detection + CRNN/ViTSTR/PARSeq recognition; TF or PyTorch | Strong accuracy, word-level geometry, Apache-2.0 | torch dependency, slower CPU startup | Later: optional engine plug-in |
| **Surya** | Modern multilingual OCR + layout + reading order + table recognition (transformer) | State-of-the-art on many docs, 90+ languages, layout for free | GPL-3 code / model licence restrictions, heavy, slow on CPU | Later, optional, licence permitting |
| **TrOCR** (Microsoft) | ViT encoder + text decoder, line-level, printed and handwritten checkpoints | Best widely available open handwriting recognizer | Needs line crops (we supply them from a detector), torch, ~1.3 GB models | **Now — optional `handwriting` extra** |
| **Donut / Nougat** | OCR-free encoder–decoder transformers: Donut for forms/receipts → JSON, Nougat for academic PDFs → Markdown/LaTeX | End-to-end structure, great for papers (Nougat) | Domain-specific, hallucinate, slow on CPU | Later: specialised "paper → Markdown" mode |
| **Local VLMs** (Qwen2-VL / Qwen2.5-VL, MiniCPM-V, Llama 3.2 Vision, olmOCR, GOT-OCR2) via Ollama / llama.cpp | General vision-language models prompted to transcribe or extract fields | Handle messy layouts, handwriting, key-value extraction with a prompt; schema output | Multi-GB, GPU helpful, non-deterministic, hallucinations, no reliable boxes | Later: opt-in "Ask the document" / structured-extraction engine talking to a *local* Ollama, off by default (ADR 0006) |

## PDFs and searchable output

* **PyMuPDF** — fast PDF parse/render/write, text with coordinates (`get_text("dict")`),
  invisible-text insertion. **Now** (ingest, text layer, searchable-PDF export).
* **OCRmyPDF** — the reference "add an OCR layer to a PDF" tool (Tesseract + Ghostscript +
  pikepdf, PDF/A). Excellent but drags in Ghostscript and the CLI is process-heavy.
  **Not adopted**; we borrow its ideas: per-page skip when text exists, hOCR → invisible
  text, optional PDF/A later.
* **pdfplumber / pdfminer.six** — precise character-level extraction; slower than PyMuPDF.
  Not needed.

## Layout and tables

* **img2table** — table detection on images and PDFs using OpenCV line detection plus OCR
  cell assignment; MIT. Quarry's own `layout.tables` follows the same approach
  (morphological line extraction → grid → cell text from OCR words) to avoid its extra
  deps; we may adopt it directly later if ours falls short on borderless tables.
* **Camelot / Tabula** — tables from *born-digital* PDFs (lattice/stream). Camelot needs
  Ghostscript/OpenCV; Tabula needs Java. **Later**, maybe, for text-layer PDFs only; our
  PyMuPDF `find_tables()` covers many of those cases now.
* **layout-parser** (Detectron2/PaddleDetection models) — region classification (title,
  text, list, table, figure). Heavy and largely unmaintained. **Not adopted**; Surya
  layout or a small ONNX layout model (e.g. DocLayout-YOLO, PP-Structure layout) is the
  likely later path.
* **Table Transformer (TATR)** / PP-Structure table recognition — deep table structure
  recognition. Later, as an ONNX model behind the same `layout.tables.detect` contract.
* **Docling** (IBM) / **Marker** — end-to-end document → Markdown/JSON converters combining
  layout models, OCR and table models. Good references for reading-order and Markdown
  export quality; too heavy to embed now.

## Pre-processing

OpenCV covers what matters for OCR quality on CPU: grayscale, CLAHE contrast, denoising
(fastNlMeans / bilateral), adaptive or Sauvola-style binarization, deskew (min-area-rect /
Hough / projection profile), 90° orientation via Tesseract OSD, upscaling small text to
~30 px x-height, perspective correction for phone photos (document contour → warp).
**Now**, as presets (`document`, `photo`, `receipt`, `handwriting`, `auto`). Learned
dewarping (DocTr-dewarp, UVDoc) is a later option.

## Structured extraction

Rule-based extraction (regex + validation: Luhn/IBAN mod-97, date parsing with locale
hints, currency amounts, e-mail/URL/phone) is deterministic, fast and explainable —
**now**. Key–value pairs come from "Label: value" patterns and table header/value pairs.
ML/VLM-based field extraction (Donut, local VLMs with JSON schemas) is **later**, opt-in.

## Summary of choices

| Area | Now | Later (candidates) |
|---|---|---|
| OCR | Tesseract 5, RapidOCR (ONNX PP-OCR) | docTR, Surya, local VLM via Ollama |
| Handwriting | TrOCR (optional extra) | VLM transcription |
| PDF | PyMuPDF text layer + per-page OCR fallback | PDF/A output, OCRmyPDF-style optimisation |
| Tables | OpenCV line-grid detection + OCR cell fill; PyMuPDF `find_tables` for text PDFs | img2table, TATR/PP-Structure ONNX |
| Layout | Heuristic reading order (columns, top-to-bottom) | ONNX layout model (DocLayout-YOLO / Surya) |
| Extraction | Regex + validators + key–value heuristics | Schema-guided VLM extraction |
| Search | SQLite FTS5 | Local embeddings for semantic search |
