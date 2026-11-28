# ADR 0009 — Packaging details

Status: accepted · 2026-11 · refines ADR 0007

## Context
ADR 0007 chose PyInstaller one-folder builds, a `.dmg` on macOS and an Inno Setup installer
on Windows, both bundling Tesseract. This ADR records the concrete choices made in
`packaging/`.

## Decision
* **One spec, two executables.** `packaging/quarry.spec` builds a windowed `Quarry` and a
  console `quarry-cli` from two Analyses into one `COLLECT`, so they share all libraries.
  The CLI is not called `quarry` because it would collide with `Quarry` on
  case-insensitive file systems. On Windows the installer adds a `quarry.cmd` shim.
* **Trimming.** Only QtCore/Gui/Widgets/Svg are used. Unused PySide6 modules are excluded,
  and a destination-path filter drops Qt plugins that would pull in QtQuick/QML/QtPdf/
  QtNetwork (virtual keyboard, PDF image format, TLS, network information), plus
  `pymupdf.layout` models and `mupdf-devel` headers. `torch`/`transformers` (handwriting
  extra) are not shipped in desktop builds.
* **Metadata.** dist-info of the main runtime packages is copied so `quarry doctor` can
  report versions from a frozen build.
* **macOS bundle.** Bundle id `app.quarry.desktop`, `LSMinimumSystemVersion` 14.0,
  `NSHighResolutionCapable`, `NSRequiresAquaSystemAppearance=false` (dark mode),
  `LSBackgroundOnly=false` (PyInstaller would otherwise inherit it from the console CLI),
  document types for images and PDF (rank *Alternate*). `argv_emulation` is on for the GUI
  so files opened from Finder at launch arrive as argv, which `quarry.app.main` already
  handles.
* **Tesseract on macOS.** `packaging/macos/bundle_tesseract.py` copies Homebrew's
  `tesseract` and its non-system dylibs to `Contents/Resources/tesseract/{bin,lib}`,
  rewrites load commands to `@loader_path`, ad-hoc re-signs, and copies eng+osd tessdata.
  A user's Homebrew Tesseract still wins (it is earlier in `tesseract_candidates()`).
* **Tesseract on Windows.** The UB-Mannheim build is **copied** (not chain-installed) into
  `{app}\tesseract\` — `tesseract.exe` + DLLs + selected tessdata. Copying avoids a second
  installer UI, a second uninstaller, admin rights for the user and version conflicts with
  an existing system Tesseract. `find_tesseract()` finds it as `<exe dir>\tesseract\
  tesseract.exe`; tessdata is found next to the binary.
* **Installer.** Inno Setup 6, Program Files by default with a per-user option
  (`PrivilegesRequiredOverridesAllowed=dialog`), AGPL licence page, *Open with*
  registration via `OpenWithProgids` (does not steal defaults), optional PATH entry.
* **Licence.** AGPL-3.0-or-later; `LICENSE` ships in the wheel, `Contents/Resources`, the
  `.dmg` root, and `{app}\LICENSE.txt`.
* **Wheel assets.** `assets/` is force-included as `quarry/assets` so the
  `<package>/assets` lookup works for non-editable installs.

## Consequences
+ Reproducible local and CI builds from a single spec.
+ Users on either OS get working OCR without installing Tesseract.
− Bundles stay large (~400 MB unpacked on macOS arm64) because opencv-python links FFmpeg and
  onnxruntime/MuPDF are big; further trimming would need a custom OpenCV build.
− Windows packaging is validated only in CI (no local Windows machine was used to write it).
− A file dropped on the Dock icon while Quarry is already running is ignored until
  `quarry.app` handles `QFileOpenEvent`.
