"""Layout: reading order, block classification and table detection. OWNER: layout agent.

Contract:

    layout.order.sort_blocks(blocks: list[Block], page_width: int) -> list[Block]
    layout.tables.detect(image: np.ndarray, blocks: list[Block]) -> list[Table]
        # ruled tables via morphology (line detection) + borderless via text alignment;
        # fills cell text from the OCR words/lines that fall inside each cell bbox.
"""
