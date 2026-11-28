"""GUI entry point (``quarry-gui``). OWNER: UI agent.

Will create the QApplication (app name/org "Quarry", HiDPI defaults, theme from
Settings / Qt colorScheme), the MainWindow from quarry.ui, and run the event loop.
"""

from __future__ import annotations


def main(argv: list[str] | None = None) -> int:
    print("quarry GUI: not implemented yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
