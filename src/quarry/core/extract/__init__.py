"""Extract: structured data from a Document — entities, classification, field templates.

Contract (architecture §5)::

    entities(document: Document) -> list[Entity]

Extras: :func:`classify` (document type with reasons), :class:`Template` /
:func:`load_template` / :func:`apply_template` / :func:`apply_template_batch` (user
field templates), normalizers (:func:`parse_date`, :func:`parse_number`,
:func:`parse_amount`, :func:`normalize_phone`, :func:`iban_is_valid`).
Pure Python (re, datetime, unicodedata); no network, no ML.
"""

from __future__ import annotations

from .classify import DOC_TYPES, Classification, classify
from .entities import OTHER_KEYS, entities, find_entities
from .normalize import iban_is_valid, normalize_phone, parse_amount, parse_date, parse_number
from .templates import (
    VALUE_TYPES,
    FieldRule,
    Template,
    TemplateError,
    apply_template,
    apply_template_batch,
    extract_fields,
    load_template,
    save_template,
    validate_template,
)
from .textindex import PageText, build_document_text, build_page_text

__all__ = [
    "entities",
    "find_entities",
    "OTHER_KEYS",
    "classify",
    "Classification",
    "DOC_TYPES",
    "Template",
    "FieldRule",
    "TemplateError",
    "VALUE_TYPES",
    "validate_template",
    "load_template",
    "save_template",
    "extract_fields",
    "apply_template",
    "apply_template_batch",
    "parse_date",
    "parse_number",
    "parse_amount",
    "normalize_phone",
    "iban_is_valid",
    "PageText",
    "build_page_text",
    "build_document_text",
]
