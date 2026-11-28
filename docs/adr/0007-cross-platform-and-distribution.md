# ADR 0007 — Cross-platform support and distribution

Status: accepted · 2026-11

## Context
Quarry must run on **Windows and macOS** (Linux nice-to-have). The original script
hardcoded a Windows Tesseract path. Native dependencies (PySide6, onnxruntime, OpenCV,
PyMuPDF) publish different wheel sets per OS/arch/OS-version.

## Decision
**Support matrix:** Windows 10/11 x64; macOS 14+ on arm64 and x86_64; Linux x86_64
best-effort. Python 3.12.

**Wheel audit (Python 3.12, checked with `uv pip compile --only-binary :all:`):**
all runtime deps resolve to wheels on win_amd64, macOS arm64 and macOS x86_64. Caveats,
handled in `pyproject.toml [tool.uv]` (`required-environments` + `constraint-dependencies`):
* PySide6 6.12 wheels need macOS 14 (universal2) → macOS floor is 14.
* onnxruntime ≥ 1.24 has no Intel-mac wheel → x86_64 macOS locks 1.23.2 (macOS 13+ wheel).
* pymupdf 2.x has no Intel-mac wheel → x86_64 macOS locks 1.28.2.
* opencv-python 5.1 wheels need macOS 15 → macOS locks 5.0.x; Windows/Linux 5.1.x.
  Only `opencv-python` is used (rapidocr requires it); never add `-headless`/`-contrib`.
* torch ≥ 2.3 has no Intel-mac wheel → the `handwriting` extra is skipped there.
* On Linux, opencv-python bundles its own Qt plugins; if a Qt platform-plugin clash appears,
  `quarry.app` should drop `QT_QPA_PLATFORM_PLUGIN_PATH` set by cv2 before creating the app.

**OS glue** is centralized in `quarry.core.platform` (Tesseract discovery including PATH,
Program Files, LocalAppData, Homebrew/MacPorts and bundled copies; tessdata; file-manager
reveal; subprocess flags; filename sanitizing; long paths). Rules in architecture.md §6.

**Distribution:** PyInstaller **one-folder** builds (fast start, no temp extraction).
* macOS: `Quarry.app` → signed + notarized `.dmg` (separate arm64 and x86_64 builds;
  universal2 impossible while onnxruntime/pymupdf lack universal wheels). Tesseract: use
  Homebrew's if present, else a bundled copy under `Contents/Resources/tesseract/`
  (binary + dylibs + eng/osd tessdata, relinked with `install_name_tool`).
* Windows: `Quarry.exe` folder → **Inno Setup** installer (per-user by default, no admin),
  bundling the UB-Mannheim Tesseract build under `{app}\tesseract\` with eng+osd; extra
  languages selectable as installer components.
* Build scripts and spec files live in `packaging/` (later agent); outputs in `dist/`.

**CI:** GitHub Actions matrix `windows-latest`, `macos-latest` (arm64) and optionally
`macos-13` (Intel) + `ubuntu-latest`: `uv sync --locked`, `ruff check`, `pytest` with
`QT_QPA_PLATFORM=offscreen`; Tesseract installed via `choco install tesseract` /
`brew install tesseract`. Tagged releases run the PyInstaller jobs and upload artifacts.

## Consequences
+ One codebase; platform differences are explicit and tested on every OS in CI.
+ Users never need to edit code or paths (the original pain point).
− Large bundles (Qt + ONNX + OpenCV ≈ 400–600 MB unpacked).
− Two mac builds and code-signing/notarization costs; Intel Macs run older
  onnxruntime/pymupdf, so code must stick to APIs common to both.
