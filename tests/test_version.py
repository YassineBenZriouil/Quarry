"""The version lives in ``src/quarry/__init__.py``; everything else must agree with it.

The packaging reads ``__version__`` directly (quarry.spec -> macOS Info.plist,
build_windows.ps1 -> Inno Setup AppVersion); pyproject.toml repeats it statically.
"""

import tomllib
from pathlib import Path

from quarry import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_version_matches_package() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__


def test_changelog_has_current_version() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{__version__}]" in text
