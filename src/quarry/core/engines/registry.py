"""Engine registry: name -> engine, with lazy imports and "auto" selection.

Engines are registered by *import string* (``"module:Class"``) so this module never
imports an engine backend until the engine is actually asked for. A missing or broken
engine module simply shows up as unavailable — the app keeps working.

Public API::

    register(name, engine_or_class)          # direct registration (tests, plugins)
    register_lazy(name, "pkg.module:Class")  # deferred registration
    get(name) -> OcrEngine                   # cached instance; raises EngineNotFoundError
    resolve(name="auto", *, handwriting=False) -> OcrEngine   # raises EngineUnavailableError
    list_engines() -> list[EngineInfo]       # all registered, with availability
    list_available() -> list[str]            # names of usable engines
"""

from __future__ import annotations

import importlib
import threading
from dataclasses import dataclass

from quarry.core.engines.base import EngineNotFoundError, EngineUnavailableError, OcrEngine

AUTO = "auto"

# Order matters: "auto" picks the first available engine in this list.
AUTO_PREFERENCE: list[str] = ["tesseract", "rapidocr"]
HANDWRITING_PREFERENCE: list[str] = ["trocr"]

# Built-in engines, registered lazily. ENGINE AGENT: create the module + class named here.
# Adding a new engine = create its module and add ONE line below.
_LAZY: dict[str, str] = {
    "tesseract": "quarry.core.engines.tesseract:TesseractEngine",  # TODO(engines): implement
    "rapidocr": "quarry.core.engines.rapidocr:RapidOcrEngine",  # TODO(engines): implement
    "trocr": "quarry.core.engines.trocr:TrOcrEngine",  # TODO(engines): optional extra
}

_instances: dict[str, OcrEngine] = {}
_load_errors: dict[str, str] = {}
_lock = threading.RLock()


@dataclass(frozen=True, slots=True)
class EngineInfo:
    name: str
    display_name: str
    available: bool
    supports_handwriting: bool
    reason: str | None = None  # why unavailable


def register(name: str, engine: OcrEngine | type[OcrEngine]) -> None:
    """Register an engine instance or class (instantiated with no args) under ``name``."""
    with _lock:
        _instances[name] = engine() if isinstance(engine, type) else engine
        _LAZY.pop(name, None)
        _load_errors.pop(name, None)


def register_lazy(name: str, target: str) -> None:
    """Register ``"package.module:ClassName"`` to be imported on first use."""
    if ":" not in target:
        raise ValueError("target must look like 'package.module:ClassName'")
    with _lock:
        _LAZY[name] = target
        _instances.pop(name, None)
        _load_errors.pop(name, None)


def unregister(name: str) -> None:
    with _lock:
        _LAZY.pop(name, None)
        _instances.pop(name, None)
        _load_errors.pop(name, None)


def names() -> list[str]:
    """All registered engine names (available or not), in registration order."""
    with _lock:
        return list(dict.fromkeys([*_LAZY, *_instances]))


def _load(name: str) -> OcrEngine | None:
    with _lock:
        if name in _instances:
            return _instances[name]
        target = _LAZY.get(name)
        if target is None:
            raise EngineNotFoundError(name)
        if name in _load_errors:
            return None
        module_name, _, cls_name = target.partition(":")
        try:
            cls = getattr(importlib.import_module(module_name), cls_name)
            inst = cls()
        except Exception as exc:  # missing module, missing class, broken backend...
            _load_errors[name] = f"{type(exc).__name__}: {exc}"
            return None
        _instances[name] = inst
        return inst


def get(name: str) -> OcrEngine:
    """Return the (cached) engine instance. Raises EngineNotFoundError / EngineUnavailableError
    if the name is unknown or its module cannot be imported. Does NOT check is_available()."""
    inst = _load(name)
    if inst is None:
        raise EngineUnavailableError(f"engine {name!r} failed to load: {_load_errors.get(name)}")
    return inst


def _usable(name: str) -> OcrEngine | None:
    try:
        inst = _load(name)
    except EngineNotFoundError:
        return None
    if inst is None:
        return None
    try:
        return inst if inst.is_available() else None
    except Exception:
        return None


def resolve(name: str = AUTO, *, handwriting: bool = False) -> OcrEngine:
    """Pick the engine to run.

    * A concrete name returns that engine if available, else raises EngineUnavailableError.
    * ``"auto"``: if ``handwriting`` and a handwriting engine is available, use it; otherwise
      the first available of :data:`AUTO_PREFERENCE`, then any other available engine.
    """
    if name and name != AUTO:
        inst = _usable(name)
        if inst is None:
            if name not in names():
                raise EngineNotFoundError(name)
            raise EngineUnavailableError(_reason(name) or f"engine {name!r} is not available")
        return inst
    order = ([*HANDWRITING_PREFERENCE] if handwriting else []) + AUTO_PREFERENCE
    order += [n for n in names() if n not in order and n not in HANDWRITING_PREFERENCE]
    for candidate in order:
        inst = _usable(candidate)
        if inst is not None:
            return inst
    raise EngineUnavailableError(
        "no OCR engine is available — install Tesseract or the rapidocr-onnxruntime package"
    )


def _reason(name: str) -> str | None:
    if name in _load_errors:
        return _load_errors[name]
    inst = _instances.get(name)
    if inst is None:
        return None
    try:
        return inst.unavailable_reason()
    except Exception as exc:
        return str(exc)


def list_engines() -> list[EngineInfo]:
    out: list[EngineInfo] = []
    for n in names():
        inst = _load(n)
        if inst is None:
            out.append(EngineInfo(n, n, False, False, _reason(n)))
            continue
        try:
            ok = bool(inst.is_available())
        except Exception:
            ok = False
        out.append(
            EngineInfo(
                name=n,
                display_name=getattr(inst, "display_name", n),
                available=ok,
                supports_handwriting=bool(getattr(inst, "supports_handwriting", False)),
                reason=None if ok else _reason(n),
            )
        )
    return out


def list_available() -> list[str]:
    return [info.name for info in list_engines() if info.available]


def reset_cache() -> None:
    """Forget instances and load errors (e.g. after the user changes the Tesseract path)."""
    with _lock:
        for n in list(_instances):
            if n in _LAZY:
                _instances.pop(n)
        _load_errors.clear()
