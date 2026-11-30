# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.1.0] - 2026-11-29 — ybz design system redesign

The desktop app now uses the ybz design system, shared with Life Toolbox (LTB) and
FlipClock, in place of Quarry's own brand. See [ADR 0010](docs/adr/0010-ybz-design-system.md)
and the [brand guide](docs/brand.md). Functionality is unchanged.

### Changed

- **Theme layer** moved to the ybz design system. The colour tokens are LTB's `--c-*`
  tokens one to one, with the old role names kept as aliases. Type is SF Pro on macOS and
  Segoe UI Variable on Windows. There are no shadows, the accent is monochrome (white in
  dark, near-black in light), `#ff3b30` is used for errors only, and danger buttons are
  outlined instead of filled.
- **Sidebar** is 200 px wide in LTB's style: the QUARRY wordmark, a search field with a
  ⌘K / Ctrl+K pill that opens the command palette, collapsible uppercase groups (EXTRACT:
  Import, Queue; LIBRARY: Library, History; RECENT), and Settings, the theme toggle and
  the version at the bottom.
- **Every screen restyled** as a page with a 32 px bold headline and content in cards
  (radius 16) with uppercase field labels, and one white or black primary action per
  screen. Presets, grid/list and the Dark / Light / Auto theme are segmented switches.
- **Settings** is laid out like FlipClock's Options dialog: uppercase row labels on the
  left, controls on the right, hairline rows, in sections DISPLAY, OCR, PROCESSING,
  LIBRARY, PRIVACY and ABOUT.
- **Dialogs** follow FlipClock: a title, a close button (×), and Cancel next to the
  primary action.
- **Command palette** restyled in LTB's style.
- **Toasts** are flat.
- **OCR overlay** is monochrome. Confidence is shown by stroke style, and low-confidence
  words are dotted in red.
- **Copy buttons** say "Copied" for 1.5 s after copying.
- **Reduced motion** now also honours the OS setting, not only the app setting.
- **Buttons** take keyboard focus only (`Qt.TabFocus`), so a mouse click no longer
  leaves a focus ring.
- **Shortcut hints** say Ctrl on Windows and Linux and ⌘ on macOS.
- **Screenshots** in the README and docs regenerated, with two new ones: the viewer on a
  real Tesseract run (`dark-viewer-real.png`) and Settings (`dark-settings.png`).

### Added

- An error shake on invalid input.
- ADR 0010, recording the move to the ybz design system.
- **Downloadable installers** on GitHub Releases, the first published release: a `.dmg`
  for Apple silicon and one for Intel Macs, and a Windows installer, each with Tesseract
  (English) bundled so nothing else needs installing. The asset names are fixed and carry
  no version (`Quarry-mac-AppleSilicon.dmg`, `Quarry-mac-Intel.dmg`,
  `Quarry-Windows-Setup.exe`), so `releases/latest/download/<name>` always works.
- Release notes with plain first-launch steps for the unsigned builds (Gatekeeper's
  "Open Anyway", SmartScreen's "Run anyway"), and a **Download** section at the top of
  the README.
- A release smoke test that hides the system Tesseract and runs OCR with the frozen app
  (the installed app on Windows), so the bundled Tesseract is proven to work.

### Fixed

- The Windows installer no longer has a fallback version: it always takes the version
  from `src/quarry/__init__.py`, like the macOS `Info.plist`. A test keeps
  `pyproject.toml` in step, and the release job checks the tag matches.
- README clone URLs now point at the `Quarry` repository.

### Removed

- The oxide (rust-orange `#A3471A`) accent.
- The warm grey palettes and the stone texture.
- Decorative icon tiles.
- Entrance fades.
- The per-view toolbar with the search pill. Search now lives in the sidebar.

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

[Unreleased]: https://github.com/YassineBenZriouil/Quarry/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/YassineBenZriouil/Quarry/releases/tag/v2.1.0
[2.0.0]: https://github.com/YassineBenZriouil/Quarry/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/YassineBenZriouil/Quarry/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/YassineBenZriouil/Quarry/releases/tag/v1.0.0
