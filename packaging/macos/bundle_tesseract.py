"""Copy a Homebrew/MacPorts Tesseract into a self-contained folder for Quarry.app.

Layout produced (what ``quarry.core.platform`` looks for under ``Contents/Resources``)::

    <dest>/tesseract/bin/tesseract
    <dest>/tesseract/lib/*.dylib          (every non-system dependency, relinked)
    <dest>/tesseract/tessdata/{eng,osd}.traineddata (+ any --lang extras)

All load commands are rewritten to ``@loader_path`` with ``install_name_tool`` and every
Mach-O file is ad-hoc re-signed (required on Apple Silicon after relinking; the final
``codesign`` of the .app replaces these signatures with the real identity).

Usage: python bundle_tesseract.py DEST [--tesseract PATH] [--lang eng --lang osd ...]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

SYSTEM_PREFIXES = ("/usr/lib/", "/System/")


def _run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def _deps(macho: Path) -> list[str]:
    out = _run("otool", "-L", str(macho)).splitlines()[1:]
    return [ln.strip().split(" (")[0] for ln in out if ln.strip()]


def _rpaths(macho: Path) -> list[str]:
    lines = _run("otool", "-l", str(macho)).splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.strip() == "cmd LC_RPATH":
            out.append(lines[i + 2].strip().split(" ")[1])
    return out


def _resolve(ref: str, owner: Path) -> Path | None:
    if ref.startswith(SYSTEM_PREFIXES):
        return None
    if ref.startswith("@loader_path/") or ref.startswith("@executable_path/"):
        return (owner.parent / ref.split("/", 1)[1]).resolve()
    if ref.startswith("@rpath/"):
        for rp in _rpaths(owner):
            base = Path(rp.replace("@loader_path", str(owner.parent)))
            cand = base / ref.split("/", 1)[1]
            if cand.exists():
                return cand.resolve()
        raise SystemExit(f"cannot resolve {ref} for {owner}")
    return Path(ref).resolve()


def _tessdata_for(tess: Path) -> Path:
    prefix = tess.resolve().parents[1]  # .../Cellar/tesseract/<ver>/bin/tesseract -> <ver>
    cands = [prefix / "share" / "tessdata"]
    if os.environ.get("TESSDATA_PREFIX"):
        cands.append(Path(os.environ["TESSDATA_PREFIX"]))
    for cand in cands:
        if (cand / "eng.traineddata").exists():
            return cand
    raise SystemExit(f"no tessdata found next to {tess}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dest", type=Path, help="folder that will contain tesseract/")
    ap.add_argument("--tesseract", default=shutil.which("tesseract") or "")
    ap.add_argument("--lang", action="append", default=None, help="tessdata languages")
    args = ap.parse_args()
    if not args.tesseract:
        print("tesseract not found (brew install tesseract)", file=sys.stderr)
        return 1
    src = Path(args.tesseract).resolve()
    root = args.dest / "tesseract"
    shutil.rmtree(root, ignore_errors=True)
    (root / "bin").mkdir(parents=True)
    (root / "lib").mkdir()
    (root / "tessdata").mkdir()

    exe = root / "bin" / "tesseract"
    shutil.copy2(src, exe)
    os.chmod(exe, 0o755)

    # Breadth-first walk of the dependency graph, copying each dylib once.
    copied: dict[Path, Path] = {}  # original -> copy
    queue: list[tuple[Path, Path]] = [(src, exe)]  # (original, copy)
    while queue:
        orig, copy = queue.pop()
        for ref in _deps(orig):
            real = _resolve(ref, orig)
            if real is None:
                continue
            if real == orig.resolve():  # LC_ID_DYLIB line of a dylib
                continue
            if real not in copied:
                target = root / "lib" / real.name
                shutil.copy2(real, target)
                os.chmod(target, 0o755)
                copied[real] = target
                queue.append((real, target))
            new_ref = (
                f"@loader_path/../lib/{real.name}" if copy == exe else f"@loader_path/{real.name}"
            )
            subprocess.run(
                ["install_name_tool", "-change", ref, new_ref, str(copy)],
                check=True,
                capture_output=True,
            )

    for lib in copied.values():
        subprocess.run(
            ["install_name_tool", "-id", f"@loader_path/{lib.name}", str(lib)],
            check=True,
            capture_output=True,
        )
        for rp in _rpaths(lib):
            subprocess.run(
                ["install_name_tool", "-delete_rpath", rp, str(lib)],
                check=False,
                capture_output=True,
            )
    for macho in [exe, *copied.values()]:
        subprocess.run(
            ["codesign", "--force", "-s", "-", str(macho)], check=True, capture_output=True
        )

    tessdata = _tessdata_for(src)
    for lang in args.lang or ["eng", "osd"]:
        f = tessdata / f"{lang}.traineddata"
        if not f.exists():
            print(f"warning: {f} missing, skipped", file=sys.stderr)
            continue
        shutil.copy2(f, root / "tessdata" / f.name)

    # Sanity check: nothing may still point into Homebrew/MacPorts.
    leaks = [
        f"{m.name}: {d}"
        for m in [exe, *copied.values()]
        for d in _deps(m)
        if d.startswith(("/opt/", "/usr/local/"))
    ]
    if leaks:
        print("unrelinked references:\n  " + "\n  ".join(leaks), file=sys.stderr)
        return 1
    print(f"bundled {src} + {len(copied)} dylibs -> {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
