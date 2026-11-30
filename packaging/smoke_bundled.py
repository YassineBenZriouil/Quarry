"""Check that a frozen Quarry build works with zero setup, using only what it ships.

Run by the Release workflow after the system Tesseract has been hidden, so the frozen CLI
must find the Tesseract bundled inside the app. Steps:

1. ``quarry-cli doctor --json``: Tesseract is found, inside ``APP_DIR``, with ``eng``.
2. ``quarry-cli extract --engine tesseract`` on a generated image: the text comes back.

Usage: python packaging/smoke_bundled.py CLI APP_DIR [--allow-external-tesseract]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WORDS = ("QUARRY", "WORKS")


def _inside(path: str | None, root: str) -> bool:
    if not path:
        return False
    p = os.path.normcase(str(Path(path).resolve()))
    return p.startswith(os.path.normcase(root))


def _run(*args: str) -> str:
    proc = subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if proc.returncode != 0:
        sys.exit(f"{' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cli", type=Path, help="frozen quarry-cli executable")
    ap.add_argument("app_dir", type=Path, help="Quarry.app or the dist\\Quarry folder")
    ap.add_argument("--allow-external-tesseract", action="store_true")
    args = ap.parse_args()

    info = json.loads(_run(str(args.cli), "doctor", "--json"))
    tess = info["tesseract"]
    print(f"frozen={info.get('frozen')} tesseract={tess['path']} tessdata={tess['tessdata']}")
    if not tess["path"]:
        sys.exit(f"Tesseract not found; candidates: {tess.get('candidates')}")
    app_dir = str(args.app_dir.resolve())
    if not args.allow_external_tesseract:
        if not _inside(tess["path"], app_dir):
            sys.exit(f"Tesseract {tess['path']} is not the one bundled in {app_dir}")
        if not _inside(tess["tessdata"], app_dir):
            sys.exit(f"tessdata {tess['tessdata']} is not the one bundled in {app_dir}")

    with tempfile.TemporaryDirectory() as tmp:
        img_path = Path(tmp) / "sample.png"
        img = Image.new("RGB", (900, 200), "white")
        font = ImageFont.load_default(size=72)
        ImageDraw.Draw(img).text((40, 50), " ".join(WORDS), fill="black", font=font)
        img.save(img_path)
        out_dir = Path(tmp) / "out"
        _run(
            str(args.cli), "extract", str(img_path), "--engine", "tesseract",
            "--no-library", "-f", "txt", "-o", str(out_dir), "-q",
        )  # fmt: skip
        texts = [p.read_text(encoding="utf-8", errors="replace") for p in out_dir.rglob("*.txt")]
        text = "\n".join(texts)
        print(f"extracted: {text.strip()!r}")
        missing = [w for w in WORDS if w not in text.upper()]
        if missing:
            sys.exit(f"OCR output is missing {missing}")
    print("bundled smoke test OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
