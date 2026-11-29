# Quarry documentation

Start with the [project README](../README.md) for installation and usage. The documents
below are for contributors and anyone who wants to know how Quarry works and why it was
built this way.

## Design

| Document | What's in it |
|---|---|
| [Architecture](architecture.md) | Layers, module map, data flow, threading model, public contracts, cross-platform rules and testing. Read this before changing code. |
| [Research](research.md) | Survey of OCR engines, PDF, layout, table and extraction tools: what Quarry uses now and what it may adopt later. |
| [Brand guide](brand.md) | How Quarry applies the ybz design system (shared with Life Toolbox and FlipClock): name, voice, logo, colour tokens with WCAG contrast checks and known exceptions, typography, spacing, motion, icons and the Qt mapping. |

## Architecture decision records

| ADR | Decision |
|---|---|
| [0001](adr/0001-desktop-stack-pyside6.md) | Desktop stack: Python 3.12 and PySide6 |
| [0002](adr/0002-qt-free-core-and-cli.md) | A Qt-free core library with a headless CLI |
| [0003](adr/0003-ocr-engine-strategy.md) | OCR engines: Tesseract by default, RapidOCR, optional TrOCR, pluggable |
| [0004](adr/0004-pdf-strategy.md) | PDFs: text layer first, OCR fallback per page |
| [0005](adr/0005-sqlite-fts5-library.md) | Local library in SQLite with FTS5 |
| [0006](adr/0006-local-first-privacy.md) | Local-first and private by default |
| [0007](adr/0007-cross-platform-and-distribution.md) | Cross-platform support and distribution |
| [0008](adr/0008-integration-decisions.md) | Integration decisions: corrections, rule removal, field templates, Classic |
| [0009](adr/0009-packaging.md) | Packaging details |
| [0010](adr/0010-ybz-design-system.md) | UI built on the ybz design system, shared with Life Toolbox and FlipClock |

## Building and releasing

| Document | What's in it |
|---|---|
| [Packaging](../packaging/README.md) | Building the macOS `.app` / `.dmg` and the Windows installer with PyInstaller, and bundling Tesseract. |
| [Changelog](../CHANGELOG.md) | Release history. |

## Other material

- [`media/`](media/): screenshots used in the README.
- [`brand/`](brand/): theme and icon previews used in the brand guide.
- [`../legacy/`](../legacy/README.md): the original Img-To-Txt script, kept for reference.
