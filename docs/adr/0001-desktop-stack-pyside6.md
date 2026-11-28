# ADR 0001 — Desktop stack: Python 3.12 + PySide6

Status: accepted · 2026-11

## Context
The original tool was a single Tkinter script. Quarry needs a real desktop UI (page viewer
with bounding-box overlays, multi-pane results, drag & drop, background jobs, dark mode,
HiDPI) on Windows and macOS, while the heavy lifting (OCR, OpenCV, PyMuPDF, ONNX) lives in
the Python ecosystem. Options considered: Tkinter, Electron/Tauri + Python sidecar,
PySide6 (Qt 6), wxPython, a local web UI.

## Decision
Python 3.12 (managed by `uv`) with **PySide6** (LGPL, official Qt binding). Packaging via
src-layout + hatchling; one universal `uv.lock`.

## Consequences
+ One language and process; numpy arrays go straight to `QImage` without IPC.
+ Native-feeling widgets, HiDPI and light/dark (Qt colorScheme) on both OSes; mature
  graphics view for overlays; QThreadPool for background work.
− PySide6 wheels are large (~150–250 MB installed); bundles will be big.
− Electron/Tauri would give web-tech UI flexibility, but would require a Python sidecar,
  IPC serialization of page images and two toolchains. Tkinter cannot deliver the UI.
− Python 3.13+ is held back until every native dependency ships wheels for it
  (`requires-python = ">=3.12,<3.14"`).
