"""PyInstaller entry point for the console CLI (``quarry-cli`` / ``quarry-cli.exe``)."""

from quarry.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
