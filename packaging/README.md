# Packaging Quarry

PyInstaller **one-folder** builds (ADR 0007, details in ADR 0009). Everything is driven by
`packaging/quarry.spec`; outputs go to `dist/` (git-ignored).

| File | Purpose |
| --- | --- |
| `quarry.spec` | PyInstaller spec: GUI `Quarry` (windowed) + CLI `quarry-cli` (console) sharing one set of libraries; macOS `BUNDLE` |
| `entry_gui.py`, `entry_cli.py` | Tiny entry scripts (`quarry.app:main`, `quarry.cli:main`) |
| `build_macos.sh` | Build `Quarry.app`, bundle Tesseract, codesign, make `.dmg` |
| `macos/bundle_tesseract.py` | Copy Homebrew Tesseract + its dylibs into the app, relinked to `@loader_path` |
| `macos/entitlements.plist` | Hardened-runtime entitlements (Developer ID signing only) |
| `build_windows.ps1` | Build `dist\Quarry\`, copy a portable Tesseract into it, run Inno Setup |
| `smoke_bundled.py` | Release check: the frozen CLI finds the *bundled* Tesseract and OCRs a generated image |
| `windows/quarry.iss` | Inno Setup 6 installer script |
| `windows/quarry.cmd` | `quarry` command shim installed into `{app}\bin` (optional PATH entry) |

The CLI executable is called `quarry-cli` because `Quarry` and `quarry` are the same file
on the case-insensitive file systems of macOS and Windows.

## macOS

Requirements: Xcode command-line tools, [uv](https://docs.astral.sh/uv/), `brew install tesseract`.

```sh
packaging/build_macos.sh                 # dist/Quarry.app + dist/Quarry-mac-AppleSilicon.dmg
                                         #   (or Quarry-mac-Intel.dmg on x86_64)
packaging/build_macos.sh --no-tesseract  # rely on the user's Homebrew Tesseract instead
packaging/build_macos.sh --no-dmg
TESS_LANGS="eng osd deu fra" packaging/build_macos.sh
```

Build per architecture on a matching machine (arm64 and x86_64 produce separate `.dmg`s;
universal2 is impossible while onnxruntime/pymupdf have no universal wheels). The app
requires macOS 14+.

Layout:

```
Quarry.app/Contents/MacOS/Quarry          GUI (CFBundleExecutable)
Quarry.app/Contents/MacOS/quarry-cli      CLI  (ln -s …/quarry-cli /usr/local/bin/quarry)
Quarry.app/Contents/Resources/assets/     icons + brand (sys._MEIPASS/assets is a symlink)
Quarry.app/Contents/Resources/tesseract/  bin/tesseract, lib/*.dylib, tessdata/{eng,osd}
Quarry.app/Contents/Resources/LICENSE     AGPL-3.0-or-later
```

`quarry.core.platform.find_tesseract()` prefers a Homebrew/MacPorts Tesseract (more
languages) and falls back to `Contents/Resources/tesseract/bin/tesseract`; `tessdata_dir()`
finds `Contents/Resources/tesseract/tessdata`.

Smoke test:

```sh
dist/Quarry.app/Contents/MacOS/quarry-cli doctor
dist/Quarry.app/Contents/MacOS/quarry-cli extract --no-library -f txt -o /tmp/out some.png
QT_QPA_PLATFORM=offscreen dist/Quarry.app/Contents/MacOS/Quarry   # should stay running
```

### Signing and notarization (placeholder)

Without configuration the app is **ad-hoc signed** (runs on the build machine; on other
Macs Gatekeeper blocks the first launch until the user clicks *Open Anyway* in System
Settings → Privacy & Security, or right-click → Open on macOS 14). For distribution:

```sh
xcrun notarytool store-credentials quarry-notary --apple-id … --team-id … --password …
CODESIGN_IDENTITY="Developer ID Application: <Name> (<TEAMID>)" \
NOTARIZE_PROFILE=quarry-notary packaging/build_macos.sh
```

This signs every Mach-O with the hardened runtime + `macos/entitlements.plist`, signs the
`.dmg`, submits it with `notarytool` and staples the ticket. In CI, set the secrets
`MACOS_CERT_P12` (base64), `MACOS_CERT_PASSWORD`, `APPLE_ID`, `APPLE_TEAM_ID`,
`APPLE_APP_PASSWORD`.

## Windows

Requirements: uv, [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`choco install innosetup`),
and Tesseract from UB-Mannheim (`choco install tesseract`, or let the script download it).

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# options: -TesseractDir C:\path\to\Tesseract-OCR  -Languages eng,osd,deu
#          -NoTesseract  -NoInstaller  -Iscc C:\path\ISCC.exe
```

Tesseract source, first match wins: `-TesseractDir`, then
`C:\Program Files\Tesseract-OCR`, then the pinned UB-Mannheim installer
(`-TesseractInstallerUrl`), silently installed into `build\tesseract-stage` (needs admin).
Its `tesseract.exe` + DLLs + selected `tessdata` are **copied** into
`dist\Quarry\tesseract\`. The installed app therefore has a private, portable Tesseract at
`{app}\tesseract\tesseract.exe`, which `find_tesseract()` discovers via the executable
directory. A system-wide Tesseract, if present, still takes precedence.

Output: `dist\Quarry\` (`Quarry.exe`, `quarry-cli.exe`, `_internal\`, `tesseract\`) and
`dist\Quarry-Windows-Setup.exe`. The installer:

* defaults to `C:\Program Files\Quarry` (admin); the privileges dialog (or `/CURRENTUSER`)
  allows a per-user install into `%LOCALAPPDATA%\Programs\Quarry`;
* shows the AGPL licence, creates a Start-menu shortcut, optional desktop shortcut;
* optionally adds Quarry to *Open with* for images/PDFs (never takes over the default app);
* optionally puts `{app}\bin` (containing `quarry.cmd`) on `PATH`;
* registers an uninstaller; user data in `%APPDATA%\Quarry` / `%LOCALAPPDATA%\Quarry` is kept.

### Code signing (placeholder)

Sign `Quarry.exe` / `quarry-cli.exe` with `signtool` before running ISCC (commented block in
`build_windows.ps1`) and configure an Inno `SignTool` (commented `SignTool=` line in
`quarry.iss`) so the installer and uninstaller are signed too.

## CI

* `.github/workflows/ci.yml` — ruff + pytest on `macos-15`, `windows-latest`
  (and `ubuntu-latest`, allowed to fail) with `QT_QPA_PLATFORM=offscreen`.
* `.github/workflows/release.yml` — macOS arm64 (`macos-15`) + x86_64 (`macos-15-intel`)
  `.dmg` and the Windows installer. Each build is smoke-tested with the system Tesseract
  removed (`smoke_bundled.py`; on Windows against the silently installed app). Run it by
  hand (`gh workflow run release.yml --ref main`) to build without publishing; a `v*`
  tag that matches `__version__` also publishes a GitHub release with
  `.github/release-notes.md` on top of the generated notes.

### Release asset names (a contract)

The website links to `https://github.com/YassineBenZriouil/Quarry/releases/latest/download/<name>`,
so these names never change and carry no version:

| Asset | Platform |
| --- | --- |
| `Quarry-mac-AppleSilicon.dmg` | macOS 14+, Apple silicon |
| `Quarry-mac-Intel.dmg` | macOS 14+, Intel |
| `Quarry-Windows-Setup.exe` | Windows 10/11 x64 |

### Version

`src/quarry/__init__.py` (`__version__`) is the single source: `quarry.spec` writes it to
the macOS `Info.plist`, `build_windows.ps1` passes it to Inno Setup as `AppVersion` (the
`.iss` refuses to build without it), and `tests/test_version.py` keeps `pyproject.toml`
in step. To release: bump both, add a CHANGELOG entry, push, then
`git tag vX.Y.Z && git push origin vX.Y.Z`.

## Size

The bundle is large by nature (Qt + ONNX Runtime + OpenCV with its FFmpeg libraries +
MuPDF). The spec trims unused Qt modules/plugins (QML/Quick, WebEngine, Pdf, virtual
keyboard, TLS) and pymupdf's optional layout models. Reference build (macOS arm64,
Nov 2026): `Quarry.app` ≈ 403 MB, `.dmg` ≈ 167 MB.
