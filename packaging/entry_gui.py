"""PyInstaller entry point for the windowed app (``Quarry`` / ``Quarry.exe``)."""

from quarry.app import main

if __name__ == "__main__":
    raise SystemExit(main())
