"""OCR engines behind one interface (:class:`quarry.core.engines.base.OcrEngine`).

Use :mod:`quarry.core.engines.registry` to look engines up; never import an engine
module directly from outside this package (they import heavy optional backends).
"""

from quarry.core.engines.base import EngineUnavailableError, OcrEngine, OcrOptions, PageLayout

__all__ = ["EngineUnavailableError", "OcrEngine", "OcrOptions", "PageLayout"]
