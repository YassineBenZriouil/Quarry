"""Zoomable, pannable page view with the OCR bounding-box overlay.

Box colours follow the brand overlay palette. Confidence is never shown by
colour alone: high = solid, medium = dashed, low = dotted stroke.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneHoverEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QWidget,
)

from quarry.core.models import BBox, Page, Word
from quarry.ui.app_state import overlay_palette

CONF_HIGH = 0.9
CONF_MED = 0.6


def confidence_band(conf: float | None) -> str:
    if conf is None:
        return "none"
    if conf >= CONF_HIGH:
        return "high"
    if conf >= CONF_MED:
        return "medium"
    return "low"


def _style(band: str) -> tuple[str, Qt.PenStyle, list[float] | None]:
    ov = overlay_palette()
    if band == "high":
        return ov.conf_high, Qt.PenStyle.SolidLine, None
    if band == "medium":
        return ov.conf_medium, Qt.PenStyle.CustomDashLine, [4, 3]
    if band == "low":
        return ov.conf_low, Qt.PenStyle.CustomDashLine, [1, 3]
    return ov.block_text, Qt.PenStyle.SolidLine, None


class BoxItem(QGraphicsRectItem):
    def __init__(self, canvas: PageCanvas, index: int, word: Word) -> None:
        b = word.bbox or BBox(0, 0, 0, 0)
        super().__init__(QRectF(b.x0, b.y0, b.width, b.height))
        self.canvas, self.index, self.word = canvas, index, word
        self.band = confidence_band(word.confidence)
        self.hovered = False
        self.selected_ = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        conf = "unknown" if word.confidence is None else f"{round(word.confidence * 100)}%"
        self.setToolTip(f"{word.text}\nConfidence {conf}")
        self.restyle()

    def restyle(self) -> None:
        ov = overlay_palette()
        hexc, style, dashes = _style(self.band)
        c = QColor(hexc)
        if self.selected_:
            pen = QPen(QColor(ov.selected), 2.0)
        else:
            pen = QPen(c, ov.stroke_width)
            pen.setStyle(style)
            if dashes:
                pen.setDashPattern(dashes)
        pen.setCosmetic(True)
        self.setPen(pen)
        fill = QColor(c)
        fill.setAlpha(ov.hover_fill_alpha if (self.hovered or self.selected_) else ov.fill_alpha)
        self.setBrush(QBrush(fill))

    def hoverEnterEvent(self, e: QGraphicsSceneHoverEvent) -> None:  # noqa: N802
        self.hovered = True
        self.restyle()
        self.canvas.wordHovered.emit(self.index)
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e: QGraphicsSceneHoverEvent) -> None:  # noqa: N802
        self.hovered = False
        self.restyle()
        self.canvas.wordHovered.emit(-1)
        super().hoverLeaveEvent(e)

    def mousePressEvent(self, e: QGraphicsSceneMouseEvent) -> None:  # noqa: N802
        self.canvas.wordClicked.emit(self.index)
        e.accept()


class RegionItem(QGraphicsRectItem):
    def __init__(self, bbox: BBox, kind: str = "table") -> None:
        super().__init__(QRectF(bbox.x0, bbox.y0, bbox.width, bbox.height))
        self.kind = kind
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.restyle()

    def restyle(self) -> None:
        ov = overlay_palette()
        c = QColor(getattr(ov, f"block_{self.kind}", ov.block_table))
        pen = QPen(c, 1.5)
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([6, 4])
        self.setPen(pen)
        self.setBrush(Qt.BrushStyle.NoBrush)


class PageCanvas(QGraphicsView):
    wordHovered = Signal(int)  # noqa: N815  word index on this page, -1 when none
    wordClicked = Signal(int)  # noqa: N815
    zoomChanged = Signal(float)  # noqa: N815

    MIN_ZOOM, MAX_ZOOM = 0.05, 8.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.setAccessibleName("Page image")
        self.setAccessibleDescription(
            "Scanned page with recognised words outlined. Ctrl and scroll to zoom.")
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pix: QGraphicsPixmapItem | None = None
        self.boxes: list[BoxItem] = []
        self.regions: list[RegionItem] = []
        self._overlay = True
        self._zoom = 1.0
        self._rotation = 0
        self._fit = True
        self._highlight: QGraphicsRectItem | None = None
        self.page: Page | None = None

    # -- content ----------------------------------------------------------------------------
    def set_page(self, image: QImage, page: Page | None) -> None:
        sc = self.scene()
        sc.clear()
        self.boxes, self.regions = [], []
        self._highlight = None
        self.page = page
        w = page.width if page else image.width()
        h = page.height if page else image.height()
        if not image.isNull():
            self._pix = QGraphicsPixmapItem(QPixmap.fromImage(image))
            self._pix.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            if image.width() > 0:
                self._pix.setScale(w / image.width())
            self._pix.setZValue(0)
            sc.addItem(self._pix)
        else:
            self._pix = None
            bg = sc.addRect(QRectF(0, 0, w, h), QPen(Qt.PenStyle.NoPen), QColor("#FFFFFF"))
            bg.setZValue(0)
        if page is not None:
            for t in page.tables:
                if t.bbox is not None:
                    r = RegionItem(t.bbox, "table")
                    r.setZValue(1)
                    sc.addItem(r)
                    self.regions.append(r)
            for i, word in enumerate(self.words()):
                if word.bbox is None:
                    continue
                item = BoxItem(self, i, word)
                item.setZValue(2)
                sc.addItem(item)
                self.boxes.append(item)
        sc.setSceneRect(QRectF(0, 0, w, h))
        self.set_overlay_visible(self._overlay)
        if self._fit:
            self.fit()

    def words(self) -> list[Word]:
        if self.page is None:
            return []
        return [w for b in self.page.blocks for w in b.words]

    def restyle(self) -> None:
        for b in self.boxes:
            b.restyle()
        for r in self.regions:
            r.restyle()

    # -- overlay ---------------------------------------------------------------------------
    def overlay_visible(self) -> bool:
        return self._overlay

    def set_overlay_visible(self, on: bool) -> None:
        self._overlay = on
        for b in self.boxes:
            b.setVisible(on)
        for r in self.regions:
            r.setVisible(on)

    def box_for(self, index: int) -> BoxItem | None:
        for b in self.boxes:
            if b.index == index:
                return b
        return None

    def select_word(self, index: int, ensure_visible: bool = True) -> None:
        for b in self.boxes:
            sel = b.index == index
            if sel != b.selected_:
                b.selected_ = sel
                b.restyle()
            if sel and ensure_visible:
                self.ensureVisible(b, 60, 60)

    def highlight_bbox(self, bbox: BBox | None) -> None:
        if self._highlight is not None:
            self.scene().removeItem(self._highlight)
            self._highlight = None
        if bbox is None:
            return
        ov = overlay_palette()
        pen = QPen(QColor(ov.selected), 2.0)
        pen.setCosmetic(True)
        c = QColor(ov.block_title)
        c.setAlpha(ov.hover_fill_alpha)
        self._highlight = self.scene().addRect(
            QRectF(bbox.x0 - 4, bbox.y0 - 4, bbox.width + 8, bbox.height + 8), pen, QBrush(c))
        self._highlight.setZValue(3)
        self._highlight.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.ensureVisible(self._highlight, 80, 80)

    # -- zoom / rotate ---------------------------------------------------------------------------
    def zoom(self) -> float:
        return self._zoom

    def _apply(self) -> None:
        self.resetTransform()
        self.rotate(self._rotation)
        self.scale(self._zoom, self._zoom)
        self.zoomChanged.emit(self._zoom)

    def set_zoom(self, z: float) -> None:
        self._fit = False
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, z))
        self._apply()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom / 1.25)

    def actual_size(self) -> None:
        self.set_zoom(1.0)

    def fit(self) -> None:
        self._fit = True
        rect = self.sceneRect()
        if rect.isEmpty():
            return
        vw = max(1, self.viewport().width() - 24)
        vh = max(1, self.viewport().height() - 24)
        rw, rh = (rect.height(), rect.width()) if self._rotation % 180 else (
            rect.width(), rect.height())
        self._zoom = max(self.MIN_ZOOM, min(vw / rw, vh / rh))
        self._apply()
        self.centerOn(rect.center())

    def rotate_by(self, deg: int = 90) -> None:
        self._rotation = (self._rotation + deg) % 360
        if self._fit:
            self.fit()
        else:
            self._apply()

    def rotation_deg(self) -> int:
        return self._rotation

    def resizeEvent(self, e: object) -> None:  # noqa: N802
        super().resizeEvent(e)  # type: ignore[arg-type]
        if self._fit:
            self.fit()

    def wheelEvent(self, e: QWheelEvent) -> None:  # noqa: N802
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.0 + e.angleDelta().y() / 1200
            self.set_zoom(self._zoom * factor)
            e.accept()
            return
        super().wheelEvent(e)
