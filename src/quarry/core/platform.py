"""OS-specific helpers. The ONLY place in Quarry allowed to branch on the operating system.

Everything here is Qt-free and import-cheap. Other modules must use these helpers
instead of re-implementing OS checks:

* :data:`IS_WINDOWS`, :data:`IS_MAC`, :data:`IS_LINUX`, :func:`is_frozen`
* :func:`find_tesseract` / :func:`tesseract_candidates` / :func:`tessdata_dir`
* :func:`open_in_file_manager`
* :func:`subprocess_kwargs` — pass to every ``subprocess`` call (hides console on Windows)
* :func:`sanitize_filename` — make an output file name valid on every OS
* :func:`long_path` — Windows ``\\\\?\\`` prefix for paths beyond MAX_PATH

Note: GUI apps launched from Finder/Explorer do not inherit the shell ``PATH``, which is
why :func:`find_tesseract` also probes well-known install locations.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

IS_WINDOWS: bool = sys.platform == "win32"
IS_MAC: bool = sys.platform == "darwin"
IS_LINUX: bool = sys.platform.startswith("linux")

CREATE_NO_WINDOW = 0x08000000  # subprocess flag (Windows only)

__all__ = [
    "IS_WINDOWS",
    "IS_MAC",
    "IS_LINUX",
    "is_frozen",
    "bundle_dirs",
    "tesseract_candidates",
    "find_tesseract",
    "tessdata_dir",
    "open_in_file_manager",
    "subprocess_kwargs",
    "sanitize_filename",
    "long_path",
]


def is_frozen() -> bool:
    """True when running from a PyInstaller (or similar) bundle."""
    return bool(getattr(sys, "frozen", False))


def _is_executable(path: str) -> bool:
    """Indirection so tests can fake the filesystem."""
    try:
        p = Path(path)
        return p.is_file() and (IS_WINDOWS or os.access(p, os.X_OK))
    except (OSError, ValueError):  # EPERM under sandboxing (Python 3.12), bad names
        return False


def _is_dir(path: str) -> bool:
    try:
        return Path(path).is_dir()
    except (OSError, ValueError):
        return False


def _tesseract_exe() -> str:
    return "tesseract.exe" if IS_WINDOWS else "tesseract"


def _join(base: str, *parts: str) -> str:
    """Join with the *target* OS's rules (so Windows branches are testable on macOS)."""
    if IS_WINDOWS:
        return ntpath.normpath(str(PureWindowsPath(base, *parts)))
    return posixpath.normpath(str(PurePosixPath(base, *parts)))


def bundle_dirs() -> list[str]:
    """Directories that may contain files shipped with a frozen app (most specific first)."""
    if not is_frozen():
        return []
    out: list[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        out.append(str(meipass))
    exe_dir = os.path.dirname(sys.executable)
    out.append(exe_dir)
    if IS_MAC:  # Foo.app/Contents/MacOS/Foo -> Foo.app/Contents/Resources
        out.append(_join(exe_dir, "..", "Resources"))
    return list(dict.fromkeys(out))


def tesseract_candidates(override: str | None = None) -> list[str]:
    """Ordered list of places to look for the tesseract binary (existence not checked).

    Order: explicit override -> PATH -> OS install locations -> bundled with the app.
    """
    exe = _tesseract_exe()
    out: list[str] = []
    if override:
        out.append(_join(os.path.expanduser(override)))
    on_path = shutil.which("tesseract")
    if on_path:
        if IS_WINDOWS:
            # which() appends the PATHEXT spelling (".EXE"); NTFS is case-insensitive, so
            # report the conventional lower-case extension (stable for display/dedup).
            root, ext = ntpath.splitext(on_path)
            on_path = root + ext.lower()
        out.append(_join(on_path))
    env = os.environ
    if IS_WINDOWS:
        for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            if env.get(var):
                out.append(_join(env[var], "Tesseract-OCR", exe))
        if env.get("LOCALAPPDATA"):
            # Per-user installer default (also where the original Img-To-Txt author had it).
            out.append(_join(env["LOCALAPPDATA"], "Programs", "Tesseract-OCR", exe))
            out.append(_join(env["LOCALAPPDATA"], "Tesseract-OCR", exe))
        out.append(_join("C:\\", "Program Files", "Tesseract-OCR", exe))
    elif IS_MAC:
        for d in ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"):
            out.append(_join(d, exe))
    else:
        for d in ("/usr/bin", "/usr/local/bin", "/snap/bin"):
            out.append(_join(d, exe))
    for base in bundle_dirs():
        out.append(_join(base, "tesseract", exe))
        out.append(_join(base, "tesseract", "bin", exe))
    return list(dict.fromkeys(out))


def find_tesseract(override: str | None = None, *, use_settings: bool = True) -> str | None:
    """Return the path of a usable tesseract binary, or None.

    ``override`` wins; otherwise, when ``use_settings`` is true, ``Settings.tesseract_cmd``
    is used as the override. A non-existent override is skipped (falls through to search).
    """
    if override is None and use_settings:
        try:
            from quarry.core import settings as _settings

            override = _settings.load().tesseract_cmd
        except Exception:
            override = None
    for cand in tesseract_candidates(override):
        if _is_executable(cand):
            return cand
    return None


def tessdata_dir(tesseract_cmd: str | None = None, override: str | None = None) -> str | None:
    """Locate a ``tessdata`` folder, or None to let Tesseract use its compiled-in default.

    Order: ``override`` -> ``$TESSDATA_PREFIX`` (and its ``tessdata`` child) -> next to the
    binary (Windows installer layout) -> ``<bin>/../share/tessdata`` (Homebrew/Linux) ->
    bundled ``tesseract/tessdata`` in a frozen app.
    """
    cands: list[str] = []
    if override:
        cands.append(_join(os.path.expanduser(override)))
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        cands += [_join(prefix), _join(prefix, "tessdata")]
    if tesseract_cmd:
        bin_dir = str(
            PureWindowsPath(tesseract_cmd).parent
            if IS_WINDOWS
            else PurePosixPath(tesseract_cmd).parent
        )
        cands.append(_join(bin_dir, "tessdata"))
        cands.append(_join(bin_dir, "..", "share", "tessdata"))
        cands.append(_join(bin_dir, "..", "share", "tesseract-ocr", "5", "tessdata"))
    for base in bundle_dirs():
        cands.append(_join(base, "tesseract", "tessdata"))
    for c in dict.fromkeys(cands):
        if _is_dir(c):
            return c
    return None


def subprocess_kwargs() -> dict[str, object]:
    """Extra kwargs for ``subprocess.run/Popen`` so no console window flashes on Windows."""
    if IS_WINDOWS:
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


def open_in_file_manager(path: str | os.PathLike[str], *, reveal: bool = True) -> None:
    """Open ``path`` in Explorer/Finder/the desktop file manager.

    With ``reveal`` and a file path, select the file in its folder (Windows/macOS);
    otherwise open the folder (or the file with its default app if ``reveal`` is False).
    """
    p = Path(path)
    if IS_WINDOWS:
        if reveal and p.is_file():
            subprocess.Popen(["explorer", f"/select,{p}"], **subprocess_kwargs())  # noqa: S603
        else:
            os.startfile(str(p))  # type: ignore[attr-defined]  # noqa: S606
    elif IS_MAC:
        args = ["open", "-R", str(p)] if reveal and p.exists() else ["open", str(p)]
        subprocess.Popen(args)  # noqa: S603
    else:
        target = p.parent if (reveal and p.is_file()) else p
        subprocess.Popen(["xdg-open", str(target)])  # noqa: S603


_WIN_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str, replacement: str = "_", max_len: int = 200) -> str:
    """Return a file name (no directories) valid on Windows, macOS and Linux.

    Replaces ``<>:"/\\|?*`` and control chars, strips trailing dots/spaces, avoids reserved
    device names (``CON``, ``NUL``, ``COM1``...) and truncates while keeping the extension.
    """
    cleaned = _BAD_CHARS.sub(replacement, name).strip().rstrip(". ")
    if not cleaned:
        cleaned = "untitled"
    stem, dot, ext = cleaned.rpartition(".")
    if not dot:
        stem, ext = cleaned, ""
    if stem.split(".")[0].upper() in _WIN_RESERVED or cleaned.upper() in _WIN_RESERVED:
        stem = f"{stem}{replacement}"
    suffix = f".{ext}" if dot else ""
    if len(stem) + len(suffix) > max_len:
        stem = stem[: max(1, max_len - len(suffix))]
    return f"{stem}{suffix}"


def long_path(path: str | os.PathLike[str]) -> str:
    """On Windows, prefix long absolute paths with ``\\\\?\\`` so Win32 APIs accept them."""
    s = os.fspath(path)
    if not IS_WINDOWS or len(s) < 240 or s.startswith("\\\\?\\"):
        return s
    s = os.path.abspath(s)
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s
