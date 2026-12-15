"""AnnotationView: QGraphicsView with smooth zoom presets, mouse wheel zoom, and pan."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QKeyEvent, QMouseEvent, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import QGraphicsView


class AnnotationView(QGraphicsView):
    """Zoomable, pannable canvas view for AnnotationScene."""

    zoom_changed = Signal(float)  # percentage, e.g. 100.0

    MIN_ZOOM = 0.1
    MAX_ZOOM = 8.0

    def __init__(self, scene, parent=None) -> None:
        super().__init__(scene, parent)
        self._zoom_factor: float = 1.0
        self._panning: bool = False
        self._space_held: bool = False
        self._pan_start: QPoint = QPoint()

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setBackgroundBrush(QBrush(QColor(30, 30, 34)))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)

        # Prebuild checkerboard tile for transparent regions (e.g. Freeform snips)
        self._checker = QPixmap(16, 16)
        self._checker.fill(QColor(215, 215, 220))
        p = QPainter(self._checker)
        p.fillRect(0, 0, 8, 8, QColor(240, 240, 244))
        p.fillRect(8, 8, 8, 8, QColor(240, 240, 244))
        p.end()

    @property
    def zoom_percent(self) -> float:
        return self._zoom_factor * 100.0

    def _apply_scale_transform(self, logical_zoom: float) -> None:
        """Map logical_zoom=1.0 to exact 1:1 physical pixels on any DPI display."""
        dpr = max(1.0, float(self.devicePixelRatioF()))
        view_scale = logical_zoom / dpr
        self.resetTransform()
        self.scale(view_scale, view_scale)
        self._zoom_factor = logical_zoom
        scene = self.scene()
        if scene is not None and hasattr(scene, "set_base_pixmap_smooth"):
            scene.set_base_pixmap_smooth(view_scale < 0.999)
        self.zoom_changed.emit(self.zoom_percent)

    def set_zoom(self, factor: float) -> None:
        factor = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(factor)))
        self._apply_scale_transform(factor)

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_factor * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_factor / 1.25)

    def fit_to_window(self) -> None:
        sr = self.sceneRect()
        if sr.isEmpty():
            return
        vp = self.viewport().size()
        if vp.width() <= 32 or vp.height() <= 32:
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        avail_w = (vp.width() - 28) * dpr
        avail_h = (vp.height() - 28) * dpr
        fit_factor = min(avail_w / sr.width(), avail_h / sr.height())
        self.set_zoom(fit_factor)
        self.centerOn(sr.center())

    def fit_if_larger(self) -> None:
        """Display at crisp 1:1 (100%) when image fits in viewport; shrink to fit only if larger."""
        sr = self.sceneRect()
        if sr.isEmpty():
            return
        vp = self.viewport().size()
        if vp.width() <= 32 or vp.height() <= 32:
            self.set_zoom(1.0)
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        avail_w = (vp.width() - 28) * dpr
        avail_h = (vp.height() - 28) * dpr
        if sr.width() <= avail_w and sr.height() <= avail_h:
            self.set_zoom(1.0)
        else:
            self.set_zoom(min(avail_w / sr.width(), avail_h / sr.height()))
        self.centerOn(sr.center())

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        sr = self.sceneRect()
        if not sr.isEmpty():
            # Subtle drop shadow behind canvas
            painter.fillRect(sr.translated(4, 4), QColor(0, 0, 0, 80))
            painter.fillRect(sr, QBrush(self._checker))

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier or True:
            delta = event.angleDelta().y()
            if delta > 0:
                self.set_zoom(self._zoom_factor * 1.15)
            elif delta < 0:
                self.set_zoom(self._zoom_factor / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            # Don't hijack space while editing text
            focus_item = self.scene().focusItem() if self.scene() else None
            if focus_item is None or not getattr(focus_item, "_is_editing", False):
                self._space_held = True
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._panning = False
            self.viewport().unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            self._space_held and event.button() == Qt.MouseButton.LeftButton
        ):
            self._panning = True
            self._pan_start = event.pos()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            self._panning = False
            self.viewport().setCursor(
                Qt.CursorShape.OpenHandCursor if self._space_held else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return
        super().mouseReleaseEvent(event)
