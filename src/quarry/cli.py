"""Headless command-line interface (``quarry``). OWNER: CLI agent.

Planned commands: ``quarry ocr <inputs...> [-o DIR] [--format ...] [--engine ...]
[--lang eng+fra] [--pdf-mode ...] [--enhance ...] [--no-tables] [--no-entities]``,
``quarry engines`` (list availability), ``quarry search <query>``, ``quarry library ...``,
``quarry gui``. Built on argparse + quarry.core only (no Qt import unless ``gui``).
"""

from __future__ import annotations


def main(argv: list[str] | None = None) -> int:
    print("quarry CLI: not implemented yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
