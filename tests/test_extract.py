"""Extract: entities + normalization, bbox traceability, classifier, field templates."""

from __future__ import annotations

import json

import pytest

from data_fixtures import make_block
from quarry.core.extract import (
    Template,
    TemplateError,
    apply_template,
    apply_template_batch,
    classify,
    entities,
    iban_is_valid,
    load_template,
    normalize_phone,
    parse_amount,
    parse_date,
    parse_number,
    save_template,
    validate_template,
)
from quarry.core.models import (
    BBox,
    Block,
    Document,
    DocumentKind,
    EntityKind,
    ExtractionResult,
    Line,
    Page,
)

VALID_IBAN = "FR76 3000 6000 0112 3456 7890 189"


def doc_from(lines: list[str], *, width: int = 1000, height: int = 1400, name: str = "doc.png",
             blocks: list[Block] | None = None) -> Document:  # fmt: skip
    if blocks is None:
        blocks = [make_block(lines, 20, 20)]
    page = Page(0, width, height, blocks=blocks)
    return Document(name, DocumentKind.IMAGE, pages=[page])


def find(ents, kind, key=None):
    return [e for e in ents if e.kind == kind and (key is None or e.key == key)]


# --------------------------------------------------------------------------- normalizers


@pytest.mark.parametrize(
    ("raw", "iso"),
    [
        ("2025-02-11", "2025-02-11"),
        ("11/02/2025", "2025-02-11"),
        ("11-02-25", "2025-02-11"),
        ("11.02.2025", "2025-02-11"),
        ("2025/02/11", "2025-02-11"),
        ("02/13/2025", "2025-02-13"),  # second part > 12 -> month first
        ("11 Feb 2025", "2025-02-11"),
        ("11 February 2025", "2025-02-11"),
        ("February 11, 2025", "2025-02-11"),
        ("11 février 2025", "2025-02-11"),
        ("1er mars 2024", "2024-03-01"),
        ("Mardi 11 févr. 2025", "2025-02-11"),
        ("15 août 2023", "2023-08-15"),
        ("31/02/2025", None),
        ("hello", None),
    ],
)
def test_parse_date(raw, iso):
    assert parse_date(raw) == iso


def test_parse_date_monthfirst_option():
    assert parse_date("03/04/2025", dayfirst=False) == "2025-03-04"
    assert parse_date("03/04/2025") == "2025-04-03"


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1 234,56", 1234.56),
        ("1 234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("1.234,56", 1234.56),
        ("1234.5", 1234.5),
        ("42", 42.0),
        ("1.234", 1234.0),
        ("0.125", 0.125),
        ("-3,5", -3.5),
        ("1,234,567", 1234567.0),
        ("abc", None),
        ("1.2.3", None),
    ],
)
def test_parse_number(raw, value):
    assert parse_number(raw) == value


def test_parse_amount_and_phone_and_iban():
    assert parse_amount("1 234,56", "€") == "1234.56 EUR"
    assert parse_amount("42", "Dhs") == "42.00 MAD"
    assert parse_amount("9.99", None) == "9.99"
    assert normalize_phone("+33 6 12 34 56 78") == "+33612345678"
    assert normalize_phone("0033 6 12 34 56 78") == "+33612345678"
    assert normalize_phone("06 12 34 56 78", "33") == "+33612345678"
    assert normalize_phone("0612345678") == "0612345678"
    assert normalize_phone("123") is None
    assert iban_is_valid(VALID_IBAN)
    assert iban_is_valid("GB82WEST12345698765432")
    assert not iban_is_valid("FR76 3000 6000 0112 3456 7890 188")  # bad checksum
    assert not iban_is_valid("FR76 3000 6000 0112 3456 7890")  # wrong length for FR


# --------------------------------------------------------------------------- entities


def test_contact_entities():
    doc = doc_from([
        "Contact: Billing@Example.COM or visit https://example.com/pay?x=1.",
        "See www.quarry.app (docs) and +44 (0)20 7946 0958",
        "Mobile 06 12 34 56 78 and (415) 555-2671",
    ])  # fmt: skip
    ents = entities(doc, default_country_code="33")
    assert [e.normalized for e in find(ents, EntityKind.EMAIL)] == ["billing@example.com"]
    urls = [e.normalized for e in find(ents, EntityKind.URL)]
    assert urls == ["https://example.com/pay?x=1", "https://www.quarry.app"]
    phones = [e.normalized for e in find(ents, EntityKind.PHONE)]
    assert "+442079460958" in phones
    assert "+33612345678" in phones
    assert any(p.endswith("4155552671") for p in phones)


def test_money_percent_iban_vat_invoice():
    doc = doc_from([
        "FACTURE N° FA-2025-0042",
        f"IBAN: {VALID_IBAN}",
        "IBAN: FR76 3000 6000 0112 3456 7890 188",
        "TVA intracommunautaire: FR40303265045",
        "ICE: 001234567000089",
        "Sous-total 1 234,56 €  remise 10 %",
        "Paid $1,234.50 and 500 MAD and EUR 12",
    ])  # fmt: skip
    ents = entities(doc)
    amounts = {e.normalized for e in find(ents, EntityKind.AMOUNT)}
    assert {"1234.56 EUR", "1234.50 USD", "500.00 MAD", "12.00 EUR"} <= amounts
    assert [e.normalized for e in find(ents, EntityKind.OTHER, "percentage")] == ["10%"]
    ibans = find(ents, EntityKind.IBAN)
    assert [e.normalized for e in ibans] == ["FR7630006000011234567890189"]  # bad checksum dropped
    assert ibans[0].value == VALID_IBAN
    assert [e.normalized for e in find(ents, EntityKind.OTHER, "vat_id")] == ["FR40303265045"]
    tax = find(ents, EntityKind.OTHER, "tax_id")
    assert tax and tax[0].normalized == "001234567000089" and tax[0].value.startswith("ICE")
    assert [e.value for e in find(ents, EntityKind.OTHER, "invoice_number")] == ["FA-2025-0042"]


def test_dates_in_text():
    doc = doc_from([
        "Issued 11/02/2025, due 11 mars 2025",
        "Delivered on February 3, 2025 at 2025-02-11T10:30:00+01:00",
    ])  # fmt: skip
    norms = [e.normalized for e in find(entities(doc), EntityKind.DATE)]
    assert norms == ["2025-02-11", "2025-03-11", "2025-02-03", "2025-02-11T10:30:00+01:00"]


def test_dates_are_not_phones_and_amounts_not_dates():
    ents = entities(doc_from(["Le 11.02.2025 total 12.50 €"]))
    assert not find(ents, EntityKind.PHONE)
    assert [e.normalized for e in find(ents, EntityKind.DATE)] == ["2025-02-11"]
    assert [e.normalized for e in find(ents, EntityKind.AMOUNT)] == ["12.50 EUR"]


def test_key_value_pairs():
    doc = doc_from(["Date : 11/02/2025", "Client: Société Générale", "Total: 42.00",
                    "Total TTC 1 481,47", "http://not-a-key.example"])  # fmt: skip
    kv = {e.key: e for e in find(entities(doc), EntityKind.KEY_VALUE)}
    assert kv["Date"].normalized == "2025-02-11"
    assert kv["Client"].value == "Société Générale"
    assert kv["Total"].normalized == "42"
    assert kv["Total TTC"].value == "1 481,47"
    assert "http" not in kv
    amounts = [e.normalized for e in find(entities(doc), EntityKind.AMOUNT)]
    assert "42.00" in amounts and "1481.47" in amounts


def test_entities_are_traceable_to_word_boxes():
    block = make_block(["Mail: someone@example.org", "Total: 42.00 €"], 100, 200)
    doc = doc_from([], blocks=[block])
    email = find(entities(doc), EntityKind.EMAIL)[0]
    word = block.lines[0].words[1]
    assert email.page == 0
    assert email.bbox == word.bbox
    assert email.confidence is not None and 0 < email.confidence <= 1
    amount = find(entities(doc), EntityKind.AMOUNT)[0]
    w1, w2 = block.lines[1].words[1], block.lines[1].words[2]
    assert amount.bbox == w1.bbox.union(w2.bbox)


def test_line_level_engine_bbox_falls_back_to_line():
    ln = Line(text="call +33 1 23 45 67 89", bbox=BBox(0, 0, 300, 20), confidence=0.8)
    doc = doc_from([], blocks=[Block.from_lines([ln])])
    phone = find(entities(doc), EntityKind.PHONE)[0]
    assert phone.bbox == ln.bbox and phone.normalized == "+33123456789"


def test_multipage_page_indices_and_ordering():
    p0 = Page(0, 100, 100, blocks=[make_block(["a@b.co"], 0, 0)])
    p1 = Page(1, 100, 100, blocks=[make_block(["c@d.co 2025-01-02"], 0, 0)])
    doc = Document("x.pdf", DocumentKind.PDF, pages=[p0, p1])
    ents = [e for e in entities(doc) if e.key != "document_type"]
    assert [(e.page, e.kind) for e in ents] == [
        (0, EntityKind.EMAIL), (1, EntityKind.EMAIL), (1, EntityKind.DATE)
    ]  # fmt: skip


def test_document_type_entity_and_opt_out():
    doc = doc_from(["Invoice #12345", "Total: 10.00 EUR"])
    dt = find(entities(doc), EntityKind.OTHER, "document_type")
    assert len(dt) == 1 and dt[0].value == "invoice" and dt[0].page is None
    assert not find(entities(doc, classify=False), EntityKind.OTHER, "document_type")


def test_empty_document():
    doc = Document("e.png", DocumentKind.IMAGE, pages=[Page(0, 10, 10)])
    ents = entities(doc)
    assert [e.key for e in ents] == ["document_type"] and ents[0].value == "other"


# --------------------------------------------------------------------------- classifier


@pytest.mark.parametrize(
    ("lines", "label", "size"),
    [
        (["FACTURE N° 2025-001", "Date d'échéance: 11/03/2025", "Total HT 100,00 €",
          "TVA 20 % 20,00 €", "Total TTC 120,00 €", f"IBAN {VALID_IBAN}"], "invoice", (1000, 1400)),
        (["SUPERMARCHE DU COIN", "Ticket 0042  12:31", "Pain 1,20 €", "Lait 0,95 €",
          "TOTAL 2,15 €", "CB VISA", "Merci de votre visite"], "receipt", (400, 1400)),
        (["Madame, Monsieur,", "Je vous prie de bien vouloir trouver ci-joint ...",
          "Veuillez agréer, Madame, Monsieur, mes salutations.", "Cordialement"], "letter",
         (1000, 1400)),
        (["CARTE NATIONALE D'IDENTITE", "Nom: DUPONT", "Date de naissance: 01/01/1990",
          "Nationalité: Française", "IDFRADUPONT<<<<<<<<<<<<<<<<<<<<<<<<<<<<<"], "id_card",
         (856, 540)),
        (["Application form", "Name: ____", "Address: ____", "Phone: ____", "Email: ____",
          "Signature: ____"], "form", (1000, 1400)),
        (["hello world"], "other", (1000, 1400)),
    ],
)  # fmt: skip
def test_classifier_labels(lines, label, size):
    res = classify(doc_from(lines, width=size[0], height=size[1]))
    assert res.label == label, res
    assert 0 < res.score <= 1
    assert res.reasons
    assert set(res.to_dict()) == {"label", "score", "reasons", "scores"}


def test_classifier_table_document():
    from data_fixtures import legacy_column_blocks
    from quarry.core.layout import detect_borderless

    blocks = legacy_column_blocks()
    page = Page(0, 1000, 800, blocks=blocks, tables=detect_borderless(blocks))
    res = classify(Document("t.png", DocumentKind.IMAGE, pages=[page]))
    assert res.label == "table"
    assert any("table" in r for r in res.reasons)


# --------------------------------------------------------------------------- templates

TEMPLATE = {
    "name": "Invoices",
    "fields": [
        {"name": "Invoice Total", "anchor": ["Total TTC", "Total"], "type": "amount",
         "required": True},
        {"name": "Due date", "anchor": "Échéance", "type": "date"},
        {"name": "Customer", "anchor": "Bill to", "direction": "below", "type": "text"},
        {"name": "Number", "regex": r"facture\s+n[°o]\s*(?P<id>\S+)", "group": "id",
         "flags": "i", "type": "text"},
        {"name": "Ref", "regex": r"REF-\d+", "occurrence": "all"},
        {"name": "Currency", "anchor": "Devise", "default": "EUR"},
    ],
}  # fmt: skip


def _invoice_doc(total: str = "1 481,47 €", name: str = "a.png") -> Document:
    lines = ["FACTURE N° FA-77", "Bill to", "ACME Corp", "Total HT 1 234,56 €",
             f"Total TTC: {total}", "Echeance : 11 mars 2025", "REF-1 REF-2"]  # fmt: skip
    return doc_from(lines, name=name)


def test_template_anchor_regex_default():
    tpl = Template.from_dict(TEMPLATE)
    got = apply_template(_invoice_doc(), tpl)
    assert got["Invoice Total"].normalized == "1481.47 EUR"
    assert got["Invoice Total"].key == "Invoice Total"
    assert got["Invoice Total"].bbox is not None
    assert got["Due date"].normalized == "2025-03-11"  # accent-insensitive anchor
    assert got["Customer"].value == "ACME Corp"
    assert got["Number"].value == "FA-77"
    assert got["Ref"].value == "REF-1"
    assert got["Currency"].value == "EUR" and got["Currency"].confidence == 0.0


def test_template_anchor_value_in_separate_block_to_the_right():
    label = make_block(["Invoice Total"], 60, 300)
    value = make_block(["99.90 USD"], 600, 300)
    doc = doc_from([], blocks=[label, value])
    tpl = Template.from_dict(
        {
            "name": "t",
            "fields": [
                {"name": "T", "anchor": "invoice total", "type": "amount", "direction": "right"}
            ],
        }
    )
    assert apply_template(doc, tpl)["T"].normalized == "99.90 USD"


def test_template_batch_rows_and_missing():
    tpl = Template.from_dict(TEMPLATE)
    results = [ExtractionResult(_invoice_doc("10,00 €", "a.png")),
               ExtractionResult(doc_from(["nothing here"], name="b.png"))]  # fmt: skip
    rows = apply_template_batch(results, tpl)
    assert rows[0]["name"] == "a.png" and rows[0]["Invoice Total"] == "10.00 EUR"
    assert rows[0]["Ref"] == "REF-1; REF-2"
    assert rows[0]["_missing"] == []
    assert rows[1]["Invoice Total"] is None and rows[1]["_missing"] == ["Invoice Total"]


def test_entities_accepts_templates():
    ents = entities(_invoice_doc(), templates=[TEMPLATE])
    tot = [e for e in ents if e.key == "Invoice Total"]
    assert tot and tot[0].kind == EntityKind.KEY_VALUE


def test_template_validation_and_io(tmp_path):
    errs = validate_template({"name": "", "fields": [
        {"name": "a", "regex": "(", "anchor": "x"},
        {"name": "a", "anchor": "y", "type": "colour", "direction": "up"},
        {"name": "b", "regex": "(x)", "group": 3},
    ]})  # fmt: skip
    text = "\n".join(errs)
    for needle in ("'name'", "exactly one", "duplicated", "type must", "direction", "group 3"):
        assert needle in text, text
    with pytest.raises(TemplateError):
        Template.from_dict({"name": "x", "fields": []})
    tpl = Template.from_dict(TEMPLATE)
    path = save_template(tpl, tmp_path / "modèle.json")
    assert json.loads(path.read_text(encoding="utf-8"))["fields"][1]["anchor"] == ["Échéance"]
    again = load_template(path)
    assert again.to_dict() == tpl.to_dict()
