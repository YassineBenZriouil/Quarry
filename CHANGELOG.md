# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.0.0] - 2026-11-28

A rewrite. Img-To-Txt is now **Quarry**, a local-first desktop app and command-line tool for
getting text, tables and data out of images and PDFs on Windows and macOS.

### Added

- **Desktop app** (`quarry-gui`, PySide6) with Import, Queue, Library, History and
  Settings views, a document viewer, a command palette (Ctrl/⌘+K), native menus and
  light and dark themes that follow the OS.
- **Inputs:** PNG, JPEG, TIFF (multi-page), WEBP, BMP, GIF, PNM and PDF, from files,
  folders (optionally recursive), drag and drop or the clipboard.
- **OCR engines:** Tesseract 5 (default) and RapidOCR (PP-OCR on ONNX Runtime, shipped as
  a wheel), with automatic selection. TrOCR handwriting recognition is available through
  the optional `handwriting` extra. Engines are pluggable.
- **PDF handling:** the embedded text layer is used where a page has one, and pages
  without one fall back to OCR (`--pdf-mode auto|text-layer|ocr`).
- **Image clean-up:** deskew, auto-rotation, denoise, binarization, contrast and upscale,
  with presets (`auto`, `document`, `photo`, `receipt`, `handwriting`) and a before/after
  preview in the app.
- **Layout and tables:** reading-order sorting for multi-column pages, and table
  detection with cell-level output.
- **Structured data:** emails, phone numbers, dates, amounts, URLs, IBANs and key-value
  pairs, normalized (ISO dates, E.164 phone numbers). Also document classification and
  user-defined JSON field templates (Python API).
- **Exports:** TXT (plain, classic, layout), Markdown, JSON, CSV, Excel (XLSX), Word
  (DOCX), searchable PDF and hOCR. Naming templates, merge-into-one-file and
  overwrite/rename/skip policies.
- **Library:** every result is stored in a local SQLite database with FTS5 full-text
  search, filters, tags, favorites, job history and re-export without re-running OCR.
- **Viewer:** zoomable pages with word boxes styled by confidence, text/tables/data/JSON
  tabs, find-in-text and editable corrections.
- **CLI** (`quarry`): `extract`, `search`, `library` (list, show, delete, export, stats,
  vacuum, jobs), `engines`, `doctor` and `gui`; JSON progress output, parallel jobs,
  a result cache and documented exit codes.
- **Cross-platform support:** Windows 10/11 x64 and macOS 14+ (Apple silicon and Intel).
  Tesseract is located automatically (PATH, Program Files, LocalAppData, Homebrew,
  MacPorts, bundled copy) and its path can be set in Settings.
- **Packaging:** PyInstaller specs for a macOS `.app` / `.dmg` and a Windows installer.
- **Docs:** architecture guide, ADRs, research notes and brand guide.

### Changed

- `quarry extract <folder>` without `-f` writes `extracted_text.txt` in the original
  `--- name ---` format. The text now comes from the new pipeline, so it can differ
  slightly from 1.x output (for example, Tesseract's trailing newline is trimmed).
- The original script moved to `legacy/img_to_txt.py` and its sample output to
  `legacy/extracted_text.sample.txt`. Before the move it was fixed to run on macOS and
  Linux: the Windows Tesseract path is now optional and the file filter is portable.

### Security

- No network access by default: no telemetry, no update checks, no cloud OCR and no
  automatic model downloads.

## [1.1.0] - 2025-02-25

### Added

- Tkinter interface: *Select Folder*, *Select Files* and *Process Images* buttons, in
  place of a hardcoded `screenshots/` folder.

## [1.0.0] - 2025-02-12

Initial release of **Img-To-Txt**, by Yassine Ben Zriouil.

### Added

- Python script that runs Tesseract OCR (via `pytesseract`) on the greyscale PNG and
  JPEG images in a `screenshots/` folder and writes all results to `extracted_text.txt`,
  with a `--- filename ---` header for each image.

[Unreleased]: https://github.com/YassineBenZriouil/Img-To-Txt/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/YassineBenZriouil/Img-To-Txt/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/YassineBenZriouil/Img-To-Txt/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/YassineBenZriouil/Img-To-Txt/releases/tag/v1.0.0
