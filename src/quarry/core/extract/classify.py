"""Light, explainable document classifier (keyword + structure scoring, no ML).

Labels: ``invoice``, ``receipt``, ``id_card``, ``form``, ``letter``, ``table``, ``other``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from quarry.core.models import Document, Entity, EntityKind

from .normalize import strip_accents

__all__ = ["Classification", "classify", "DOC_TYPES"]

DOC_TYPES = ("invoice", "receipt", "id_card", "form", "letter", "table", "other")

# (pattern on accent-stripped lower-case text, weight, reason label)
_KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "invoice": [
        (r"\binvoice\b", 3), (r"\bfacture\b", 3), (r"\bbill to\b", 2), (r"\bfacture?\s+a\b", 2),
        (r"\bdue date\b", 1.5), (r"\bdate d'?echeance\b", 1.5), (r"\becheance\b", 1),
        (r"\b(?:total\s+)?ht\b", 1), (r"\bttc\b", 1), (r"\bsub-?total\b", 1),
        (r"\bsous-?total\b", 1), (r"\bvat\b|\btva\b", 1), (r"\bpayment terms\b", 1),
        (r"\bconditions de paiement\b", 1), (r"\bqty\b|\bquantite\b|\bqte\b", 1),
        (r"\bunit price\b|\bprix unitaire\b", 1.5),
    ],
    "receipt": [
        (r"\breceipt\b", 3), (r"\brecu\b", 2), (r"\bticket\b", 2), (r"\bcaisse\b", 1.5),
        (r"\bcashier\b|\bcaissier\b", 1.5), (r"\bchange\b|\brendu\b", 1),
        (r"\bthank you\b|\bmerci\b", 1), (r"\bcash\b|\bespeces\b", 1),
        (r"\bvisa\b|\bmastercard\b|\bcarte bancaire\b|\bcb\b", 1), (r"\bstore\b|\bmagasin\b", 0.5),
        (r"\b\d{1,2}:\d{2}(?::\d{2})?\b", 0.5),
    ],
    "id_card": [
        (r"\bidentity card\b|\bid card\b", 4), (r"\bcarte nationale\b", 4),
        (r"\bcarte d'?identite\b", 4), (r"\bpassport\b|\bpasseport\b", 4),
        (r"\bdate of birth\b|\bdate de naissance\b|\bne\(?e?\)? le\b", 2),
        (r"\bnationality\b|\bnationalite\b", 2), (r"\bsex\b|\bsexe\b", 1),
        (r"\bdriving licen[cs]e\b|\bpermis de conduire\b", 4), (r"\bvalid until\b|\bvalable\b", 1),
        (r"\bsurname\b|\bnom\b.*\bprenom\b", 1.5),
    ],
    "form": [
        (r"\bform\b|\bformulaire\b", 2), (r"\bsignature\b", 1.5), (r"\bplease (?:fill|print)\b", 2),
        (r"\bveuillez remplir\b", 2), (r"[☐□■☑✓✔]|\[\s?[x ]?\s?\]", 2),
        (r"\bapplicant\b|\bdemandeur\b", 1.5), (r"_{4,}|\.{6,}", 1.5),
    ],
    "letter": [
        (r"^\s*dear\b", 3), (r"\bmadame,? monsieur\b", 3), (r"\bsincerely\b", 2),
        (r"\bcordialement\b", 2), (r"\bbest regards\b|\bkind regards\b", 2),
        (r"\bveuillez agreer\b", 3), (r"^\s*(?:objet|subject|re)\s*:", 2),
        (r"\bje vous prie\b", 2), (r"\byours (?:faithfully|truly)\b", 2),
    ],
}  # fmt: skip

_MRZ = re.compile(r"^[A-Z0-9<]{25,44}$", re.MULTILINE)


@dataclass(slots=True)
class Classification:
    """Classifier verdict: ``label`` with ``score`` (0..1), human ``reasons`` and raw scores."""

    label: str
    score: float
    reasons: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "score": self.score,
            "reasons": list(self.reasons),
            "scores": dict(self.scores),
        }


def classify(document: Document, entities: list[Entity] | None = None) -> Classification:
    """Classify ``document`` as invoice/receipt/id_card/form/letter/table/other.

    Args:
        document: the document to classify (text, tables and page shape are used).
        entities: already-extracted entities (computed if omitted) — invoice numbers,
            amounts, IBANs, key-value pairs and dates feed the scores.

    Returns:
        :class:`Classification` with the best label (``"other"`` when no label scores at
        least 3 points) and reasons such as ``"keyword 'facture'"``.
    """
    if entities is None:
        from .entities import entities as _entities

        entities = _entities(document, classify=False)
    raw = document.text
    text = strip_accents(raw).lower()
    scores: dict[str, float] = dict.fromkeys(DOC_TYPES, 0.0)
    reasons: dict[str, list[str]] = {k: [] for k in DOC_TYPES}

    def add(label: str, pts: float, why: str) -> None:
        scores[label] += pts
        reasons[label].append(why)

    for label, pats in _KEYWORDS.items():
        for pat, w in pats:
            m = re.search(pat, text, re.MULTILINE)
            if m:
                add(label, w, f"keyword '{m.group(0).strip()}'")

    kinds = [e.kind for e in entities]
    keys = [e.key for e in entities]
    n_amounts = kinds.count(EntityKind.AMOUNT)
    n_kv = kinds.count(EntityKind.KEY_VALUE)
    if "invoice_number" in keys:
        add("invoice", 2.5, "has an invoice/order number")
    if EntityKind.IBAN in kinds:
        add("invoice", 1.5, "has an IBAN")
    if "vat_id" in keys or "tax_id" in keys:
        add("invoice", 1, "has a VAT/tax id")
    if n_amounts >= 3:
        add("invoice", 1, f"{n_amounts} money amounts")
        add("receipt", 1.5, f"{n_amounts} money amounts")
    if _MRZ.search(raw.replace(" ", "")) and "<<" in raw:
        add("id_card", 5, "machine-readable zone (MRZ)")
    if n_kv >= 4:
        add("form", 1 + min(2.0, n_kv / 6), f"{n_kv} label: value pairs")
        empty = sum(1 for e in entities if e.kind == EntityKind.KEY_VALUE and
                    re.fullmatch(r"[_.\s]*", e.value or ""))  # fmt: skip
        if empty:
            add("form", 2, f"{empty} empty fields")

    pages = document.pages
    if pages:
        p0 = pages[0]
        if p0.width and p0.height / max(1, p0.width) > 2.0:
            add("receipt", 2.5, "tall narrow page (receipt roll)")
        if 1.4 < p0.width / max(1, p0.height) < 1.75 and len(raw) < 800:
            add("id_card", 1, "card-shaped page")
    n_tables = sum(len(p.tables) for p in pages)
    if n_tables:
        table_chars = sum(len(c.text) for p in pages for t in p.tables for c in t.cells)
        share = table_chars / max(1, len(raw.replace("\n", "").replace(" ", "")))
        add("table", 2 + 3 * min(1.0, share), f"{n_tables} table(s), {share:.0%} of text")
        add("invoice", 0.5, "has a table")
    paragraphs = [b for p in pages for b in p.blocks if len(b.text) > 200]
    if paragraphs:
        add("letter", min(2.0, 0.7 * len(paragraphs)), f"{len(paragraphs)} long paragraph(s)")

    best = max((k for k in DOC_TYPES if k != "other"), key=lambda k: scores[k])
    total = sum(scores.values())
    if scores[best] < 3:
        why = reasons[best][:3] if scores[best] > 0 else []
        return Classification(
            "other",
            round(1 - min(scores[best], 3) / 6, 3),
            ["no strong signal", *why],
            {k: round(v, 2) for k, v in scores.items()},
        )
    conf = 0.5 + 0.5 * (scores[best] / total) * min(1.0, scores[best] / 8)
    return Classification(
        best, round(min(0.99, conf), 3), reasons[best], {k: round(v, 2) for k, v in scores.items()}
    )
