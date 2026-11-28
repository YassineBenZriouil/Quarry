"""Tesseract language codes, display names and install help.

Pure data + tiny helpers, no backend imports. The UI uses :data:`LANGUAGE_NAMES` to label
language pickers and :func:`install_instructions` to explain how to get more languages.

Codes are the ``*.traineddata`` names of the official ``tessdata`` / ``tessdata_fast`` /
``tessdata_best`` repositories (Tesseract 4/5). Multi-language requests are written with
``+`` for Tesseract (``eng+fra``); in Quarry they travel as a list (``["eng", "fra"]``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TYPE_CHECKING

from quarry.core import platform

if TYPE_CHECKING:
    from quarry.core.engines.base import OcrEngine

__all__ = [
    "LANGUAGE_NAMES",
    "SCRIPT_NAMES",
    "NON_TEXT_MODELS",
    "LanguageNotInstalledError",
    "display_name",
    "is_valid_code",
    "parse_languages",
    "join_languages",
    "missing_languages",
    "install_instructions",
]

# fmt: off
LANGUAGE_NAMES: dict[str, str] = {
    "afr": "Afrikaans", "amh": "Amharic", "ara": "Arabic", "asm": "Assamese",
    "aze": "Azerbaijani", "aze_cyrl": "Azerbaijani (Cyrillic)", "bel": "Belarusian",
    "ben": "Bengali", "bod": "Tibetan", "bos": "Bosnian", "bre": "Breton",
    "bul": "Bulgarian", "cat": "Catalan", "ceb": "Cebuano", "ces": "Czech",
    "chi_sim": "Chinese (Simplified)", "chi_sim_vert": "Chinese (Simplified, vertical)",
    "chi_tra": "Chinese (Traditional)", "chi_tra_vert": "Chinese (Traditional, vertical)",
    "chr": "Cherokee", "cos": "Corsican", "cym": "Welsh", "dan": "Danish",
    "dan_frak": "Danish (Fraktur)", "deu": "German", "deu_frak": "German (Fraktur)",
    "deu_latf": "German (Fraktur, Latin)", "div": "Dhivehi", "dzo": "Dzongkha",
    "ell": "Greek", "eng": "English", "enm": "English, Middle (1100-1500)",
    "epo": "Esperanto", "equ": "Math / equation detection", "est": "Estonian",
    "eus": "Basque", "fao": "Faroese", "fas": "Persian", "fil": "Filipino",
    "fin": "Finnish", "fra": "French", "frk": "Frankish (Fraktur)",
    "frm": "French, Middle (1400-1600)", "fry": "Western Frisian",
    "gla": "Scottish Gaelic", "gle": "Irish", "glg": "Galician",
    "grc": "Greek, Ancient", "guj": "Gujarati", "hat": "Haitian Creole",
    "heb": "Hebrew", "hin": "Hindi", "hrv": "Croatian", "hun": "Hungarian",
    "hye": "Armenian", "iku": "Inuktitut", "ind": "Indonesian", "isl": "Icelandic",
    "ita": "Italian", "ita_old": "Italian (Old)", "jav": "Javanese",
    "jpn": "Japanese", "jpn_vert": "Japanese (vertical)", "kan": "Kannada",
    "kat": "Georgian", "kat_old": "Georgian (Old)", "kaz": "Kazakh",
    "khm": "Khmer", "kir": "Kyrgyz", "kmr": "Kurdish (Kurmanji)", "kor": "Korean",
    "kor_vert": "Korean (vertical)", "kur": "Kurdish", "lao": "Lao", "lat": "Latin",
    "lav": "Latvian", "lit": "Lithuanian", "ltz": "Luxembourgish",
    "mal": "Malayalam", "mar": "Marathi", "mkd": "Macedonian", "mlt": "Maltese",
    "mon": "Mongolian", "mri": "Maori", "msa": "Malay", "mya": "Burmese",
    "nep": "Nepali", "nld": "Dutch", "nor": "Norwegian", "oci": "Occitan",
    "ori": "Odia", "osd": "Orientation & script detection", "pan": "Punjabi",
    "pol": "Polish", "por": "Portuguese", "pus": "Pashto", "que": "Quechua",
    "ron": "Romanian", "rus": "Russian", "san": "Sanskrit", "sin": "Sinhala",
    "slk": "Slovak", "slk_frak": "Slovak (Fraktur)", "slv": "Slovenian",
    "snd": "Sindhi", "spa": "Spanish", "spa_old": "Spanish (Old)",
    "sqi": "Albanian", "srp": "Serbian (Cyrillic)", "srp_latn": "Serbian (Latin)",
    "sun": "Sundanese", "swa": "Swahili", "swe": "Swedish", "syr": "Syriac",
    "tam": "Tamil", "tat": "Tatar", "tel": "Telugu", "tgk": "Tajik",
    "tgl": "Tagalog", "tha": "Thai", "tir": "Tigrinya", "ton": "Tongan",
    "tur": "Turkish", "uig": "Uyghur", "ukr": "Ukrainian", "urd": "Urdu",
    "uzb": "Uzbek", "uzb_cyrl": "Uzbek (Cyrillic)", "vie": "Vietnamese",
    "yid": "Yiddish", "yor": "Yoruba",
}

# Script models (``script/Latin.traineddata`` etc.): recognise any language in a script.
SCRIPT_NAMES: dict[str, str] = {
    f"script/{s}": f"{s.replace('_', ' ')} script" for s in (
        "Arabic", "Armenian", "Bengali", "Canadian_Aboriginal", "Cherokee", "Cyrillic",
        "Devanagari", "Ethiopic", "Fraktur", "Georgian", "Greek", "Gujarati", "Gurmukhi",
        "HanS", "HanS_vert", "HanT", "HanT_vert", "Hangul", "Hangul_vert", "Hebrew",
        "Japanese", "Japanese_vert", "Kannada", "Khmer", "Lao", "Latin", "Malayalam",
        "Myanmar", "Oriya", "Sinhala", "Syriac", "Tamil", "Telugu", "Thaana", "Thai",
        "Tibetan", "Vietnamese",
    )
}
# fmt: on

# Installed models that are not text-recognition languages; hidden from language pickers.
NON_TEXT_MODELS: frozenset[str] = frozenset({"osd", "equ"})

_CODE_RE = re.compile(r"^[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)?$")


class LanguageNotInstalledError(ValueError):
    """Raised when OCR is asked for languages whose model files are not installed."""

    def __init__(self, missing: list[str], engine: str = "tesseract") -> None:
        self.missing = list(missing)
        self.engine = engine
        names = ", ".join(f"{display_name(c)} ({c})" for c in self.missing)
        hint = install_instructions(self.missing) if engine == "tesseract" else ""
        super().__init__(f"{engine}: language(s) not installed: {names}. {hint}".strip())


def display_name(code: str) -> str:
    """Human label for a code (``"fra"`` -> ``"French"``); unknown codes are returned as-is."""
    return LANGUAGE_NAMES.get(code) or SCRIPT_NAMES.get(code) or code


def is_valid_code(code: str) -> bool:
    """True if ``code`` is syntactically a traineddata name (letters/digits/_ , one '/')."""
    return bool(_CODE_RE.match(code))


def parse_languages(spec: str | Iterable[str]) -> list[str]:
    """Normalize ``"eng+fra"`` / ``"eng, fra"`` / ``["eng", "fra"]`` to a de-duplicated list.

    Invalid tokens are dropped; the result keeps the input order.
    """
    tokens: list[str] = []
    items = [spec] if isinstance(spec, str) else list(spec)
    for item in items:
        tokens += [t.strip() for t in re.split(r"[+,;\s]+", str(item)) if t.strip()]
    return list(dict.fromkeys(t for t in tokens if is_valid_code(t)))


def join_languages(languages: Iterable[str]) -> str:
    """Tesseract ``-l`` argument: ``["eng", "fra"]`` -> ``"eng+fra"`` (``"eng"`` if empty)."""
    return "+".join(parse_languages(list(languages))) or "eng"


def missing_languages(requested: Iterable[str], engine: OcrEngine) -> list[str]:
    """Requested codes that ``engine`` cannot use (``engine.available_languages()``).

    Returns every requested code when the engine is unavailable or cannot list languages.
    """
    wanted = parse_languages(list(requested))
    try:
        have = set(engine.available_languages())
    except Exception:
        have = set()
    return [c for c in wanted if c not in have]


def install_instructions(languages: Iterable[str] | None = None) -> str:
    """How to install extra Tesseract languages on the current OS (one short paragraph)."""
    langs = [c for c in (languages or []) if c]
    files = ", ".join(f"{c}.traineddata" for c in langs) or "<code>.traineddata"
    common = (
        f"Alternatively download {files} from https://github.com/tesseract-ocr/tessdata_fast "
        "(or tessdata_best for higher accuracy) into Tesseract's tessdata folder, or point "
        "Settings > OCR defaults > Tessdata folder at a folder containing them."
    )
    if platform.IS_WINDOWS:
        return (
            "Re-run the Tesseract installer (UB Mannheim build) and tick the languages under "
            "'Additional language data' / 'Additional script data'. " + common
        )
    if platform.IS_MAC:
        return "Install all languages with Homebrew: `brew install tesseract-lang`. " + common
    pkgs = " ".join(f"tesseract-ocr-{c.replace('_', '-')}" for c in langs) or "tesseract-ocr-all"
    return f"Install language packages, e.g. `sudo apt install {pkgs}`. " + common
