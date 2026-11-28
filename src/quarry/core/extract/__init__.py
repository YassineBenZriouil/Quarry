"""Extract: structured entities from OCR text. OWNER: extract agent.

Contract:

    entities(document: Document) -> list[Entity]
        # email, phone, date, amount, url, iban, key_value; with page index and bbox
        # (bbox resolved from the matching words/lines when possible) and a
        # normalized form (ISO-8601 dates, E.164-ish phones, "1234.50 EUR" amounts, IBAN
        # without spaces and checksum-validated).

Pure Python (re, datetime); no network, no ML.
"""
