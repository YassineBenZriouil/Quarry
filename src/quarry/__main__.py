"""``python -m quarry`` — runs the CLI (``python -m quarry gui`` is up to the CLI owner)."""

from quarry.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
