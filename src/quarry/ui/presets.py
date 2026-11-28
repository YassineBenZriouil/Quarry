"""Quick presets (preconfigured jobs) and language display names."""

from __future__ import annotations

from dataclasses import dataclass, field

from quarry.core.pipeline_types import EnhancePreset, PdfMode


@dataclass(frozen=True)
class JobPreset:
    id: str
    title: str
    description: str
    icon: str
    engine: str = "auto"
    enhance: EnhancePreset = EnhancePreset.AUTO
    pdf_mode: PdfMode = PdfMode.AUTO
    detect_tables: bool = True
    extract_entities: bool = True
    handwriting: bool = False
    formats: tuple[str, ...] = ("txt",)
    extra: dict[str, object] = field(default_factory=dict)


PRESETS: tuple[JobPreset, ...] = (
    JobPreset("quick", "Quick text", "Plain text from images and PDFs", "text",
              detect_tables=False, extract_entities=False, formats=("txt",)),
    JobPreset("searchable", "Searchable PDF", "Scanned PDF in, searchable PDF out", "pdf",
              enhance=EnhancePreset.DOCUMENT, pdf_mode=PdfMode.OCR,
              detect_tables=False, extract_entities=False, formats=("searchable-pdf",)),
    JobPreset("tables", "Tables to Excel", "Find tables and keep rows and columns", "table",
              enhance=EnhancePreset.DOCUMENT, formats=("xlsx",)),
    JobPreset("receipts", "Receipts to data", "Dates, totals and merchants as CSV", "csv",
              enhance=EnhancePreset.RECEIPT, detect_tables=False, formats=("csv", "json")),
    JobPreset("handwriting", "Handwriting", "Notes and forms written by hand", "handwriting",
              engine="trocr", enhance=EnhancePreset.HANDWRITING, handwriting=True,
              detect_tables=False, formats=("txt",)),
)


def preset(pid: str) -> JobPreset:
    for p in PRESETS:
        if p.id == pid:
            return p
    return PRESETS[0]


LANGUAGE_NAMES: dict[str, str] = {
    "eng": "English", "deu": "German", "fra": "French", "spa": "Spanish", "ita": "Italian",
    "nld": "Dutch", "por": "Portuguese", "pol": "Polish", "ces": "Czech", "dan": "Danish",
    "fin": "Finnish", "swe": "Swedish", "nor": "Norwegian", "tur": "Turkish",
    "rus": "Russian", "ukr": "Ukrainian", "ell": "Greek", "heb": "Hebrew", "ara": "Arabic",
    "hin": "Hindi", "jpn": "Japanese", "kor": "Korean", "chi_sim": "Chinese (Simplified)",
    "chi_tra": "Chinese (Traditional)", "vie": "Vietnamese", "tha": "Thai", "hun": "Hungarian",
    "ron": "Romanian", "osd": "Orientation detection", "equ": "Math equations",
}


def language_name(code: str) -> str:
    if code in LANGUAGE_NAMES:
        return LANGUAGE_NAMES[code]
    from quarry.ui.services import language_display_name

    return language_display_name(code)


def languages_summary(codes: list[str]) -> str:
    if not codes:
        return "No language"
    names = [language_name(c) for c in codes]
    if len(names) <= 2:
        return " + ".join(names)
    return f"{names[0]} + {len(names) - 1} more"
