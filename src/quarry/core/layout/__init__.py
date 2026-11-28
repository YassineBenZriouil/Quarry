"""Layout: reading order, columns/paragraphs, table reconstruction and layout rendering.

Contract (architecture §5)::

    layout.order.sort_blocks(blocks: list[Block], page_width: int) -> list[Block]
    layout.tables.detect(image: np.ndarray | None, blocks: list[Block]) -> list[Table]

Extras: :func:`detect_columns`, :func:`group_paragraphs`, :func:`detect_ruled`,
:func:`detect_borderless`, :func:`detect_header`, :func:`remove_rules`, :func:`to_markdown_layout`,
:func:`to_text_layout`, :func:`table_to_markdown`, :func:`table_to_text`,
:func:`layout_items`.
"""

from __future__ import annotations

from .order import detect_columns, group_paragraphs, sort_blocks
from .render import (
    layout_items,
    table_to_markdown,
    table_to_text,
    to_markdown_layout,
    to_text_layout,
)
from .tables import detect, detect_borderless, detect_header, detect_ruled, remove_rules

__all__ = [
    "sort_blocks",
    "detect_columns",
    "group_paragraphs",
    "detect",
    "detect_ruled",
    "detect_borderless",
    "detect_header",
    "remove_rules",
    "layout_items",
    "table_to_markdown",
    "table_to_text",
    "to_markdown_layout",
    "to_text_layout",
]
