# ADR 0004 — PDFs: text layer first, OCR fallback per page

Status: accepted · 2026-11

## Context
Many PDFs are born-digital (exact text available), others are scans, and many are mixed.
OCRing born-digital pages is slow and less accurate; trusting a text layer blindly fails
on scans or on PDFs with garbage OCR layers.

## Decision
Use **PyMuPDF** (`import pymupdf`) for reading, rendering and writing PDFs. `PdfMode`:
`auto` (default) decides **per page** — use the embedded text layer when it is present and
plausible, otherwise render at the job DPI and OCR; `text-layer` never OCRs; `ocr` always
OCRs. Text-layer pages carry `Page.text_layer_used = True`, `engine = "text-layer"`.
Searchable-PDF export also uses PyMuPDF (invisible text, render mode 3, over page images).

## Consequences
+ Born-digital pages are instant and exact; mixed documents are handled correctly.
+ One library for read/render/write; no Ghostscript/OCRmyPDF dependency.
− PyMuPDF is AGPL (or commercial) — acceptable for an open-source desktop app; must be
  revisited for closed-source distribution.
− The "plausible text layer" heuristic can misjudge; users can force a mode.
