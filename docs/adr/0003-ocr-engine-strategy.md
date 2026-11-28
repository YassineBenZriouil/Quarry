# ADR 0003 — OCR engines: Tesseract default, RapidOCR neural, optional TrOCR, pluggable

Status: accepted · 2026-11

## Context
No single OCR engine wins everywhere. Tesseract 5 (LSTM) is fast, has 100+ languages and
word-level boxes/confidences, but struggles with photos, low contrast and scene text.
PaddleOCR-derived models are much stronger on photos but PaddlePaddle itself is heavy.
Handwriting needs a different model class (seq2seq transformers).

## Decision
* An `OcrEngine` ABC + a registry (`engines/registry.py`) with lazy, import-string
  registration; a missing backend makes an engine *unavailable*, never crashes the app.
* **Tesseract** (via pytesseract, external binary) is the default for `auto` when found.
* **RapidOCR** (`rapidocr-onnxruntime`: PP-OCR det/cls/rec models on ONNX Runtime, models
  inside the wheel) is the second engine and the automatic fallback when Tesseract is not
  installed — so a fresh install always has a working engine.
* **TrOCR** (`transformers` + `torch`, extra `quarry[handwriting]`) is optional, chosen by
  `auto` only when the handwriting hint is set; models loaded only from the local models dir.
* Engines report confidences normalized to 0..1 and boxes in image pixels.

## Consequences
+ Works out of the box (RapidOCR) and best-in-class for clean documents (Tesseract).
+ New engines (docTR, Surya, a local VLM) are one module + one registry line.
− Two OCR stacks to keep consistent; RapidOCR gives line-level, not word-level boxes.
− The handwriting extra is multi-GB; torch ≥ 2.3 has no Intel-mac wheels, so TrOCR is
  unavailable on Intel Macs (the extra's markers skip it there).
− Language support differs by engine; the UI must show per-engine languages.
