"""find_tesseract search order, exercised for Windows, macOS and Linux on any host."""

from __future__ import annotations

import sys

import pytest

from quarry.core import platform as plat


@pytest.fixture
def fake_os(monkeypatch):
    """Return a function that switches the module into a given OS with a fake filesystem."""

    def setup(os_name: str, *, which=None, existing=(), dirs=(), env=None, frozen=None):
        monkeypatch.setattr(plat, "IS_WINDOWS", os_name == "win")
        monkeypatch.setattr(plat, "IS_MAC", os_name == "mac")
        monkeypatch.setattr(plat, "IS_LINUX", os_name == "linux")
        monkeypatch.setattr(plat.shutil, "which", lambda name: which)
        files = set(existing)
        monkeypatch.setattr(plat, "_is_executable", lambda p: p in files)
        monkeypatch.setattr(plat, "_is_dir", lambda p: p in set(dirs))
        for var in (
            "ProgramFiles",
            "ProgramW6432",
            "ProgramFiles(x86)",
            "LOCALAPPDATA",
            "TESSDATA_PREFIX",
        ):
            monkeypatch.delenv(var, raising=False)
        for k, v in (env or {}).items():
            monkeypatch.setenv(k, v)
        if frozen:
            monkeypatch.setattr(sys, "frozen", True, raising=False)
            monkeypatch.setattr(sys, "_MEIPASS", frozen["meipass"], raising=False)
            monkeypatch.setattr(sys, "executable", frozen["exe"])
        else:
            monkeypatch.delattr(sys, "frozen", raising=False)

    return setup


WIN_ENV = {
    "ProgramFiles": r"C:\Program Files",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "LOCALAPPDATA": r"C:\Users\yassi\AppData\Local",
}


def test_windows_candidate_order(fake_os):
    fake_os("win", which=r"D:\tools\tesseract.exe", env=WIN_ENV)
    c = plat.tesseract_candidates(r"E:\custom\tesseract.exe")
    assert c[:5] == [
        r"E:\custom\tesseract.exe",
        r"D:\tools\tesseract.exe",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        r"C:\Users\yassi\AppData\Local\Programs\Tesseract-OCR\tesseract.exe",
    ]


def test_windows_finds_original_author_location(fake_os):
    author = r"C:\Users\yassi\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"
    fake_os("win", env=WIN_ENV, existing={author})
    assert plat.find_tesseract(use_settings=False) == author


def test_windows_override_wins_and_missing_override_falls_through(fake_os):
    pf = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    fake_os("win", env=WIN_ENV, existing={pf, r"E:\t.exe"})
    assert plat.find_tesseract(r"E:\t.exe") == r"E:\t.exe"
    assert plat.find_tesseract(r"E:\missing.exe") == pf


def test_windows_bundled(fake_os):
    bundled = r"C:\Apps\Quarry\_internal\tesseract\tesseract.exe"
    fake_os(
        "win",
        existing={bundled},
        frozen={"meipass": r"C:\Apps\Quarry\_internal", "exe": r"C:\Apps\Quarry\Quarry.exe"},
    )
    assert plat.find_tesseract(use_settings=False) == bundled


def test_mac_homebrew_when_path_missing(fake_os):
    # Finder-launched apps don't get /opt/homebrew/bin on PATH
    fake_os("mac", which=None, existing={"/usr/local/bin/tesseract", "/opt/local/bin/tesseract"})
    assert plat.find_tesseract(use_settings=False) == "/usr/local/bin/tesseract"
    c = plat.tesseract_candidates()
    assert c == [
        "/opt/homebrew/bin/tesseract",
        "/usr/local/bin/tesseract",
        "/opt/local/bin/tesseract",
    ]


def test_mac_path_beats_homebrew(fake_os):
    fake_os(
        "mac",
        which="/Users/me/bin/tesseract",
        existing={"/Users/me/bin/tesseract", "/opt/homebrew/bin/tesseract"},
    )
    assert plat.find_tesseract(use_settings=False) == "/Users/me/bin/tesseract"


def test_mac_bundled_resources(fake_os):
    exe = "/Applications/Quarry.app/Contents/MacOS/Quarry"
    res = "/Applications/Quarry.app/Contents/Resources/tesseract/bin/tesseract"
    fake_os(
        "mac",
        existing={res},
        frozen={"meipass": "/Applications/Quarry.app/Contents/Frameworks", "exe": exe},
    )
    assert plat.find_tesseract(use_settings=False) == res


def test_none_when_nothing_found(fake_os):
    fake_os("linux")
    assert plat.find_tesseract(use_settings=False) is None


def test_find_tesseract_uses_settings_override(fake_os, quarry_home):
    from quarry.core import settings

    settings.save(settings.Settings(tesseract_cmd="/custom/tesseract"))
    fake_os("mac", existing={"/custom/tesseract", "/opt/homebrew/bin/tesseract"})
    assert plat.find_tesseract() == "/custom/tesseract"


def test_tessdata_order(fake_os):
    fake_os("win", dirs={r"C:\Program Files\Tesseract-OCR\tessdata"})
    assert (
        plat.tessdata_dir(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        == r"C:\Program Files\Tesseract-OCR\tessdata"
    )
    fake_os(
        "mac",
        dirs={"/opt/homebrew/share/tessdata", "/env/tessdata"},
        env={"TESSDATA_PREFIX": "/env"},
    )
    assert plat.tessdata_dir("/opt/homebrew/bin/tesseract") == "/env/tessdata"
    fake_os("mac", dirs={"/opt/homebrew/share/tessdata"})
    assert plat.tessdata_dir("/opt/homebrew/bin/tesseract") == "/opt/homebrew/share/tessdata"
    assert (
        plat.tessdata_dir("/opt/homebrew/bin/tesseract", override="/nope")
        == "/opt/homebrew/share/tessdata"
    )


def test_subprocess_kwargs(fake_os):
    fake_os("win")
    assert plat.subprocess_kwargs() == {"creationflags": plat.CREATE_NO_WINDOW}
    fake_os("mac")
    assert plat.subprocess_kwargs() == {}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("inv:oice?/2024*.pdf", "inv_oice__2024_.pdf"),
        ("CON.txt", "CON_.txt"),
        ("nul", "nul_"),
        ("report. ", "report"),
        ("", "untitled"),
        ("reçu été.png", "reçu été.png"),
    ],
)
def test_sanitize_filename(raw, expected):
    assert plat.sanitize_filename(raw) == expected


def test_sanitize_filename_truncates_keeping_extension():
    out = plat.sanitize_filename("a" * 300 + ".xlsx", max_len=50)
    assert len(out) == 50 and out.endswith(".xlsx")


def test_long_path(fake_os, monkeypatch):
    fake_os("mac")
    assert plat.long_path("/x" * 200) == "/x" * 200


def test_real_host_detects_tesseract():
    """On the dev Mac tesseract is installed via Homebrew; elsewhere just don't crash."""
    found = plat.find_tesseract(use_settings=False)
    # Windows file names are case-insensitive: compare that way so ".EXE" is fine too.
    assert found is None or found.lower().endswith(("tesseract", "tesseract.exe"))


def test_windows_which_pathext_casing_is_normalised(fake_os):
    """shutil.which() on Windows returns the PATHEXT spelling (``tesseract.EXE``)."""
    exe = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    fake_os("win", which=r"C:\Program Files\Tesseract-OCR\tesseract.EXE", existing={exe},
            env=WIN_ENV)  # fmt: skip
    c = plat.tesseract_candidates()
    assert c[0] == exe and c.count(exe) == 1  # lower-cased, and deduped with the default
    assert plat.find_tesseract(use_settings=False) == exe
