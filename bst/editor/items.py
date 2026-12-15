"""Annotation QGraphicsItem hierarchy with serialization, resizing, and rich text."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsSceneMouseEvent,
    QGraphicsTextItem,
    QStyle,
    QStyleOptionGraphicsItem,
    QWidget,
)


HANDLE_SIZE = 9.0
HANDLE_HALF = HANDLE_SIZE / 2.0


def _color_from_str(val: str) -> QColor:
    if not val or val.lower() == "transparent":
        return QColor(0, 0, 0, 0)
    return QColor(val)


def _color_to_str(color: QColor) -> str:
    if not color.isValid() or color.alpha() == 0:
        return "transparent"
    if color.alpha() < 255:
        return color.name(QColor.NameFormat.HexArgb)
    return color.name(QColor.NameFormat.HexRgb)


def _build_smooth_path(points: List[Tuple[float, float]]) -> QPainterPath:
    """Create a smooth quadratic-Bezier QPainterPath through raw pointer samples."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0][0], points[0][1])
    if len(points) == 1:
        path.lineTo(points[0][0] + 0.1, points[0][1] + 0.1)
        return path
    if len(points) == 2:
        path.lineTo(points[1][0], points[1][1])
        return path
    for i in range(1, len(points) - 1):
        cx, cy = points[i]
        nx, ny = points[i + 1]
        mx, my = (cx + nx) / 2.0, (cy + ny) / 2.0
        path.quadTo(cx, cy, mx, my)
    path.lineTo(points[-1][0], points[-1][1])
    return path


class StrokeItem(QGraphicsPathItem):
    """Freehand pen or semi-transparent highlighter stroke on the annotation layer."""

    def __init__(
        self,
        points: Optional[List[Tuple[float, float]]] = None,
        color: str = "#FF2D55",
        width: float = 3.0,
        is_highlighter: bool = False,
        opacity: float = 1.0,
    ) -> None:
        super().__init__()
        self.item_type = "highlighter" if is_highlighter else "pen"
        self._points: List[Tuple[float, float]] = list(points) if points else []
        self._color = color
        self._width = float(width)
        self._is_highlighter = bool(is_highlighter)
        self._stroke_opacity = float(opacity if is_highlighter else 1.0)

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self._apply_pen()
        self._rebuild_path()

    def _apply_pen(self) -> None:
        c = _color_from_str(self._color)
        if self._is_highlighter:
            c.setAlphaF(max(0.1, min(0.9, self._stroke_opacity)))
            cap = Qt.PenCapStyle.FlatCap
        else:
            cap = Qt.PenCapStyle.RoundCap
        pen = QPen(c, self._width, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin)
        self.setPen(pen)

    def _rebuild_path(self) -> None:
        self.setPath(_build_smooth_path(self._points))

    def add_point(self, pt: QPointF) -> None:
        if self._points:
            lx, ly = self._points[-1]
            if (pt.x() - lx) ** 2 + (pt.y() - ly) ** 2 < 2.25:
                return
        self._points.append((float(pt.x()), float(pt.y())))
        self._rebuild_path()

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(max(10.0, self._width + 6.0))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return stroker.createStroke(self.path())

    def get_properties(self) -> Dict[str, Any]:
        return {
            "item_type": self.item_type,
            "color": self._color,
            "width": self._width,
            "opacity": self._stroke_opacity,
        }

    def apply_properties(self, props: Dict[str, Any]) -> None:
        if "color" in props:
            self._color = str(props["color"])
        if "width" in props:
            self._width = float(props["width"])
        if "opacity" in props and self._is_highlighter:
            self._stroke_opacity = float(props["opacity"])
        self._apply_pen()
        self.update()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.item_type,
            "pos": [self.pos().x(), self.pos().y()],
            "z": self.zValue(),
            "points": [[x, y] for x, y in self._points],
            "color": self._color,
            "width": self._width,
            "opacity": self._stroke_opacity,
        }

    def apply_state(self, data: Dict[str, Any]) -> None:
        pos = data.get("pos", [0.0, 0.0])
        self.setPos(float(pos[0]), float(pos[1]))
        self.setZValue(float(data.get("z", self.zValue())))
        self._points = [(float(p[0]), float(p[1])) for p in data.get("points", [])]
        self._color = str(data.get("color", self._color))
        self._width = float(data.get("width", self._width))
        self._stroke_opacity = float(data.get("opacity", self._stroke_opacity))
        self._apply_pen()
        self._rebuild_path()


class ShapeItem(QGraphicsItem):
    """Resizable vector shape: rect, rounded_rect, ellipse, line, arrow, or redaction."""

    HANDLES_BOX = ("tl", "t", "tr", "r", "br", "b", "bl", "l")
    HANDLES_LINE = ("p1", "p2")

    def __init__(
        self,
        shape_type: str = "rect",
        p1: QPointF = QPointF(0, 0),
        p2: QPointF = QPointF(100, 60),
        stroke_color: str = "#FF3B30",
        fill_color: str = "transparent",
        stroke_width: float = 3.0,
    ) -> None:
        super().__init__()
        self.item_type = shape_type
        self._p1 = QPointF(p1)
        self._p2 = QPointF(p2)
        self._stroke_color = stroke_color
        self._fill_color = fill_color
        self._stroke_width = float(stroke_width)

        self._active_handle: Optional[str] = None
        self._state_before_resize: Optional[Dict[str, Any]] = None

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)

    @property
    def is_line_like(self) -> bool:
        return self.item_type in ("line", "arrow")

    def set_endpoints(self, p1: QPointF, p2: QPointF) -> None:
        self.prepareGeometryChange()
        self._p1 = QPointF(p1)
        self._p2 = QPointF(p2)
        self.update()

    def _norm_rect(self) -> QRectF:
        return QRectF(self._p1, self._p2).normalized()

    def _handle_positions(self) -> Dict[str, QPointF]:
        if self.is_line_like:
            return {"p1": self._p1, "p2": self._p2}
        r = self._norm_rect()
        return {
            "tl": r.topLeft(),
            "t": QPointF(r.center().x(), r.top()),
            "tr": r.topRight(),
            "r": QPointF(r.right(), r.center().y()),
            "br": r.bottomRight(),
            "b": QPointF(r.center().x(), r.bottom()),
            "bl": r.bottomLeft(),
            "l": QPointF(r.left(), r.center().y()),
        }

    def _hit_handle(self, pos: QPointF) -> Optional[str]:
        if not self.isSelected():
            return None
        for name, hpt in self._handle_positions().items():
            box = QRectF(hpt.x() - HANDLE_HALF - 2, hpt.y() - HANDLE_HALF - 2, HANDLE_SIZE + 4, HANDLE_SIZE + 4)
            if box.contains(pos):
                return name
        return None

    def boundingRect(self) -> QRectF:
        pad = max(self._stroke_width * 2.5, HANDLE_SIZE + 8.0, 22.0)
        return self._norm_rect().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self.is_line_like:
            line_path = QPainterPath()
            line_path.moveTo(self._p1)
            line_path.lineTo(self._p2)
            stroker = QPainterPathStroker()
            stroker.setWidth(max(12.0, self._stroke_width + 8.0))
            path = stroker.createStroke(line_path)
        elif self.item_type == "ellipse":
            path.addEllipse(self._norm_rect())
        else:
            path.addRect(self._norm_rect())

        if self.isSelected():
            for hpt in self._handle_positions().values():
                path.addRect(QRectF(hpt.x() - HANDLE_HALF - 2, hpt.y() - HANDLE_HALF - 2, HANDLE_SIZE + 4, HANDLE_SIZE + 4))
        return path

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: Optional[QWidget] = None,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.item_type == "redaction":
            fill = _color_from_str(self._fill_color if self._fill_color != "transparent" else "#000000")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawRect(self._norm_rect())
        else:
            stroke = _color_from_str(self._stroke_color)
            fill = _color_from_str(self._fill_color)
            pen = QPen(stroke, self._stroke_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen if self._stroke_width > 0 and stroke.alpha() > 0 else Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill) if fill.alpha() > 0 else Qt.BrushStyle.NoBrush)

            r = self._norm_rect()
            if self.item_type == "rect":
                painter.drawRect(r)
            elif self.item_type == "rounded_rect":
                radius = min(16.0, min(r.width(), r.height()) * 0.25)
                painter.drawRoundedRect(r, radius, radius)
            elif self.item_type == "ellipse":
                painter.drawEllipse(r)
            elif self.item_type == "line":
                painter.drawLine(self._p1, self._p2)
            elif self.item_type == "arrow":
                self._paint_arrow(painter, stroke)

        if option.state & QStyle.StateFlag.State_Selected:
            sel_pen = QPen(QColor(0, 140, 255), 1.2, Qt.PenStyle.DashLine)
            painter.setPen(sel_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if not self.is_line_like:
                painter.drawRect(self._norm_rect().adjusted(-2, -2, 2, 2))
            painter.setPen(QPen(QColor(0, 120, 212), 1.5))
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            for hpt in self._handle_positions().values():
                painter.drawRect(QRectF(hpt.x() - HANDLE_HALF, hpt.y() - HANDLE_HALF, HANDLE_SIZE, HANDLE_SIZE))

        painter.restore()

    def _paint_arrow(self, painter: QPainter, color: QColor) -> None:
        dx = self._p2.x() - self._p1.x()
        dy = self._p2.y() - self._p1.y()
        length = math.hypot(dx, dy)
        if length < 1e-3:
            return
        angle = math.atan2(dy, dx)
        head_len = max(12.0, self._stroke_width * 4.2)
        head_len = min(head_len, length * 0.65)
        head_angle = math.radians(28.0)

        # Shorten shaft slightly so it doesn't poke past arrow tip
        shaft_end = QPointF(
            self._p2.x() - math.cos(angle) * (head_len * 0.65),
            self._p2.y() - math.sin(angle) * (head_len * 0.65),
        )
        painter.drawLine(self._p1, shaft_end)

        left_wing = QPointF(
            self._p2.x() - head_len * math.cos(angle - head_angle),
            self._p2.y() - head_len * math.sin(angle - head_angle),
        )
        right_wing = QPointF(
            self._p2.x() - head_len * math.cos(angle + head_angle),
            self._p2.y() - head_len * math.sin(angle + head_angle),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawPolygon(QPolygonF([self._p2, left_wing, right_wing]))

    def hoverMoveEvent(self, event) -> None:
        handle = self._hit_handle(event.pos())
        cursor_map = {
            "tl": Qt.CursorShape.SizeFDiagCursor,
            "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor,
            "bl": Qt.CursorShape.SizeBDiagCursor,
            "t": Qt.CursorShape.SizeVerCursor,
            "b": Qt.CursorShape.SizeVerCursor,
            "l": Qt.CursorShape.SizeHorCursor,
            "r": Qt.CursorShape.SizeHorCursor,
            "p1": Qt.CursorShape.CrossCursor,
            "p2": Qt.CursorShape.CrossCursor,
        }
        if handle:
            self.setCursor(cursor_map.get(handle, Qt.CursorShape.ArrowCursor))
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor if self.isSelected() else Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._hit_handle(event.pos())
            if handle:
                self._active_handle = handle
                self._state_before_resize = self.to_dict()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._active_handle:
            self.prepareGeometryChange()
            pos = event.pos()
            if self.is_line_like:
                if self._active_handle == "p1":
                    self._p1 = QPointF(pos)
                else:
                    self._p2 = QPointF(pos)
            else:
                r = self._norm_rect()
                if "l" in self._active_handle:
                    r.setLeft(pos.x())
                if "r" in self._active_handle:
                    r.setRight(pos.x())
                if "t" in self._active_handle:
                    r.setTop(pos.y())
                if "b" in self._active_handle:
                    r.setBottom(pos.y())
                nr = r.normalized()
                self._p1 = nr.topLeft()
                self._p2 = nr.bottomRight()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._active_handle:
            self._active_handle = None
            before = self._state_before_resize
            self._state_before_resize = None
            after = self.to_dict()
            scene = self.scene()
            if before is not None and before != after and hasattr(scene, "record_item_modification"):
                scene.record_item_modification(self, before, after, "Resize Shape")
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def get_properties(self) -> Dict[str, Any]:
        return {
            "item_type": self.item_type,
            "stroke_color": self._stroke_color,
            "fill_color": self._fill_color,
            "stroke_width": self._stroke_width,
        }

    def apply_properties(self, props: Dict[str, Any]) -> None:
        self.prepareGeometryChange()
        if "stroke_color" in props:
            self._stroke_color = str(props["stroke_color"])
        if "fill_color" in props:
            self._fill_color = str(props["fill_color"])
        if "stroke_width" in props:
            self._stroke_width = float(props["stroke_width"])
        self.update()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.item_type,
            "pos": [self.pos().x(), self.pos().y()],
            "z": self.zValue(),
            "p1": [self._p1.x(), self._p1.y()],
            "p2": [self._p2.x(), self._p2.y()],
            "stroke_color": self._stroke_color,
            "fill_color": self._fill_color,
            "stroke_width": self._stroke_width,
        }

    def apply_state(self, data: Dict[str, Any]) -> None:
        self.prepareGeometryChange()
        pos = data.get("pos", [0.0, 0.0])
        self.setPos(float(pos[0]), float(pos[1]))
        self.setZValue(float(data.get("z", self.zValue())))
        p1 = data.get("p1", [0.0, 0.0])
        p2 = data.get("p2", [100.0, 60.0])
        self._p1 = QPointF(float(p1[0]), float(p1[1]))
        self._p2 = QPointF(float(p2[0]), float(p2[1]))
        self._stroke_color = str(data.get("stroke_color", self._stroke_color))
        self._fill_color = str(data.get("fill_color", self._fill_color))
        self._stroke_width = float(data.get("stroke_width", self._stroke_width))
        self.update()


class EditableTextItem(QGraphicsTextItem):
    """Live-editable, movable, resizable rich-text annotation object."""

    editing_finished = Signal(object, dict, dict)  # item, before_state, after_state

    def __init__(
        self,
        text: str = "",
        font_family: str = "Segoe UI",
        font_size: int = 18,
        color: str = "#FF2D55",
        bold: bool = False,
        italic: bool = False,
        underline: bool = False,
        alignment: str = "left",
        outline_enabled: bool = False,
        outline_color: str = "#FFFFFF",
        outline_width: float = 2.0,
        shadow_enabled: bool = False,
        bg_color: str = "transparent",
        text_width: float = -1.0,
    ) -> None:
        super().__init__(text)
        self.item_type = "text"

        self._font_family = font_family
        self._font_size = int(font_size)
        self._color = color
        self._bold = bool(bold)
        self._italic = bool(italic)
        self._underline = bool(underline)
        self._alignment = alignment
        self._outline_enabled = bool(outline_enabled)
        self._outline_color = outline_color
        self._outline_width = float(outline_width)
        self._shadow_enabled = bool(shadow_enabled)
        self._bg_color = bg_color

        self._is_editing = False
        self._state_before_edit: Optional[Dict[str, Any]] = None
        self._resizing_width = False
        self._state_before_resize: Optional[Dict[str, Any]] = None

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsFocusable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        opt = self.document().defaultTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDefaultTextOption(opt)
        if text_width > 0:
            self.setTextWidth(text_width)

        self._clamping = False
        self.document().contentsChanged.connect(self._on_contents_changed)

        self._apply_formatting()
        self._apply_shadow()

    def _qt_alignment(self) -> Qt.AlignmentFlag:
        return {
            "left": Qt.AlignmentFlag.AlignLeft,
            "center": Qt.AlignmentFlag.AlignHCenter,
            "right": Qt.AlignmentFlag.AlignRight,
        }.get(self._alignment, Qt.AlignmentFlag.AlignLeft)

    def _apply_formatting(self) -> None:
        font = QFont(self._font_family, self._font_size)
        font.setBold(self._bold)
        font.setItalic(self._italic)
        font.setUnderline(self._underline)
        self.setFont(font)
        self.setDefaultTextColor(_color_from_str(self._color))

        # Apply character + block format across document (or current selection if editing with selection)
        cursor = self.textCursor()
        has_sel = self._is_editing and cursor.hasSelection()
        if not has_sel:
            cursor = QTextCursor(self.document())
            cursor.select(QTextCursor.SelectionType.Document)

        char_fmt = QTextCharFormat()
        char_fmt.setFont(font)
        char_fmt.setForeground(QBrush(_color_from_str(self._color)))
        cursor.mergeCharFormat(char_fmt)

        # Apply alignment to current block if editing, else entire document
        align_cursor = self.textCursor() if self._is_editing else cursor
        block_fmt = QTextBlockFormat()
        block_fmt.setAlignment(self._qt_alignment())
        align_cursor.mergeBlockFormat(block_fmt)

        if self._alignment != "left" and self.textWidth() <= 0:
            self.setTextWidth(max(180.0, self.document().idealWidth() + 12.0))

        self.clamp_to_scene_bounds()
        self.update()

    def _on_contents_changed(self) -> None:
        self.clamp_to_scene_bounds()

    def clamp_to_scene_bounds(self) -> None:
        """Keep text width and position strictly inside the image's sceneRect so nothing is clipped on save."""
        if self._clamping:
            return
        scene = self.scene()
        if scene is None:
            return
        sr = scene.sceneRect()
        if sr.isEmpty() or sr.width() < 20 or sr.height() < 20:
            return

        self._clamping = True
        try:
            pad = 2.0
            x = max(sr.left() + pad, min(self.pos().x(), sr.right() - 40.0))
            max_w = max(40.0, sr.right() - x - pad)

            cur_w = self.textWidth()
            if cur_w <= 0 or cur_w > max_w:
                self.setTextWidth(max_w)

            br = super().boundingRect()
            # If narrow column overflows image height and there is room to the left, widen leftwards
            if br.height() > sr.height() - pad * 2 and x > sr.left() + pad:
                x = sr.left() + pad
                self.setTextWidth(max(40.0, sr.width() - pad * 2))
                br = super().boundingRect()

            y = self.pos().y()
            if y + br.height() > sr.bottom() - pad:
                y = max(sr.top() + pad, sr.bottom() - br.height() - pad)
            if y < sr.top() + pad:
                y = sr.top() + pad

            if abs(x - self.pos().x()) > 0.5 or abs(y - self.pos().y()) > 0.5:
                self.setPos(x, y)
        finally:
            self._clamping = False

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and not self._clamping:
            scene = self.scene()
            if scene is not None:
                sr = scene.sceneRect()
                if not sr.isEmpty():
                    pad = 2.0
                    br = super().boundingRect()
                    box_w = min(br.width(), sr.width() - pad * 2)
                    box_h = min(br.height(), sr.height() - pad * 2)
                    nx = max(sr.left() + pad, min(float(value.x()), sr.right() - box_w - pad))
                    ny = max(sr.top() + pad, min(float(value.y()), sr.bottom() - box_h - pad))
                    return QPointF(nx, ny)
        return super().itemChange(change, value)

    def _apply_shadow(self) -> None:
        if self._shadow_enabled:
            eff = QGraphicsDropShadowEffect()
            eff.setBlurRadius(8.0)
            eff.setOffset(2.0, 2.0)
            eff.setColor(QColor(0, 0, 0, 175))
            self.setGraphicsEffect(eff)
        else:
            self.setGraphicsEffect(None)

    def begin_editing(self) -> None:
        if self._is_editing:
            return
        self._is_editing = True
        self._state_before_edit = self.to_dict()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(cursor)
        self.update()

    def finish_editing(self) -> None:
        if not self._is_editing:
            return
        self._is_editing = False
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        self.clearFocus()

        before = self._state_before_edit
        self._state_before_edit = None
        after = self.to_dict()
        if before is not None:
            self.editing_finished.emit(self, before, after)
        self.update()

    def _resize_handle_rect(self) -> QRectF:
        br = super().boundingRect()
        return QRectF(
            br.right() - HANDLE_HALF,
            br.center().y() - HANDLE_HALF,
            HANDLE_SIZE,
            HANDLE_SIZE,
        )

    def boundingRect(self) -> QRectF:
        br = super().boundingRect()
        pad = max(6.0, self._outline_width + 4.0)
        return br.adjusted(-pad, -pad, pad + HANDLE_SIZE, pad)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: Optional[QWidget] = None,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        inner = super().boundingRect()

        # Optional background fill
        bg = _color_from_str(self._bg_color)
        if bg.alpha() > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bg))
            painter.drawRoundedRect(inner.adjusted(-4, -2, 4, 2), 6, 6)

        # Optional outline behind text (drawn via radial offsets so rich multi-line text stays exact)
        if self._outline_enabled and self._outline_width > 0 and self.toPlainText():
            outline_col = _color_from_str(self._outline_color)
            if outline_col.alpha() > 0:
                doc_copy = self.document().clone()
                c = QTextCursor(doc_copy)
                c.select(QTextCursor.SelectionType.Document)
                fmt = QTextCharFormat()
                fmt.setForeground(QBrush(outline_col))
                c.mergeCharFormat(fmt)

                r = self._outline_width
                steps = 12
                for i in range(steps):
                    ang = (2.0 * math.pi * i) / steps
                    painter.save()
                    painter.translate(math.cos(ang) * r, math.sin(ang) * r)
                    doc_copy.drawContents(painter)
                    painter.restore()

        # Draw text itself without Qt's ugly default dotted selection rect
        clean_opt = QStyleOptionGraphicsItem(option)
        clean_opt.state &= ~QStyle.StateFlag.State_Selected
        clean_opt.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, clean_opt, widget)

        # Custom clean selection / editing frame + width resize handle
        if self._is_editing or (option.state & QStyle.StateFlag.State_Selected):
            border_color = QColor(0, 160, 255) if self._is_editing else QColor(0, 120, 212)
            style = Qt.PenStyle.SolidLine if self._is_editing else Qt.PenStyle.DashLine
            painter.setPen(QPen(border_color, 1.4, style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(inner.adjusted(-2, -2, 2, 2))

            if not self._is_editing:
                painter.setPen(QPen(QColor(0, 120, 212), 1.5))
                painter.setBrush(QBrush(QColor(255, 255, 255)))
                painter.drawRect(self._resize_handle_rect())

        painter.restore()

    def hoverMoveEvent(self, event) -> None:
        if not self._is_editing and self.isSelected() and self._resize_handle_rect().adjusted(-3, -3, 3, 3).contains(event.pos()):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif self._is_editing:
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor if self.isSelected() else Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.begin_editing()
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if not self._is_editing and event.button() == Qt.MouseButton.LeftButton:
            if self.isSelected() and self._resize_handle_rect().adjusted(-3, -3, 3, 3).contains(event.pos()):
                self._resizing_width = True
                self._state_before_resize = self.to_dict()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._resizing_width:
            max_w = 10000.0
            scene = self.scene()
            if scene is not None and not scene.sceneRect().isEmpty():
                max_w = max(50.0, scene.sceneRect().right() - self.pos().x() - 2.0)
            new_w = max(50.0, min(max_w, event.pos().x()))
            self.setTextWidth(new_w)
            self.clamp_to_scene_bounds()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._resizing_width:
            self._resizing_width = False
            before = self._state_before_resize
            self._state_before_resize = None
            after = self.to_dict()
            scene = self.scene()
            if before is not None and before != after and hasattr(scene, "record_item_modification"):
                scene.record_item_modification(self, before, after, "Resize Text Box")
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self._is_editing:
            self.finish_editing()

    def keyPressEvent(self, event) -> None:
        if self._is_editing and event.key() == Qt.Key.Key_Escape:
            self.finish_editing()
            event.accept()
            return
        super().keyPressEvent(event)

    def get_properties(self) -> Dict[str, Any]:
        return {
            "item_type": self.item_type,
            "font_family": self._font_family,
            "font_size": self._font_size,
            "color": self._color,
            "bold": self._bold,
            "italic": self._italic,
            "underline": self._underline,
            "alignment": self._alignment,
            "outline_enabled": self._outline_enabled,
            "outline_color": self._outline_color,
            "outline_width": self._outline_width,
            "shadow_enabled": self._shadow_enabled,
            "bg_color": self._bg_color,
        }

    def apply_properties(self, props: Dict[str, Any]) -> None:
        if "font_family" in props:
            self._font_family = str(props["font_family"])
        if "font_size" in props:
            self._font_size = int(props["font_size"])
        if "color" in props:
            self._color = str(props["color"])
        if "bold" in props:
            self._bold = bool(props["bold"])
        if "italic" in props:
            self._italic = bool(props["italic"])
        if "underline" in props:
            self._underline = bool(props["underline"])
        if "alignment" in props:
            self._alignment = str(props["alignment"])
        if "outline_enabled" in props:
            self._outline_enabled = bool(props["outline_enabled"])
        if "outline_color" in props:
            self._outline_color = str(props["outline_color"])
        if "outline_width" in props:
            self._outline_width = float(props["outline_width"])
        if "shadow_enabled" in props:
            self._shadow_enabled = bool(props["shadow_enabled"])
        if "bg_color" in props:
            self._bg_color = str(props["bg_color"])

        self._apply_formatting()
        self._apply_shadow()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": "text",
            "pos": [self.pos().x(), self.pos().y()],
            "z": self.zValue(),
            "html": self.toHtml(),
            "plain_text": self.toPlainText(),
            "text_width": self.textWidth(),
            "font_family": self._font_family,
            "font_size": self._font_size,
            "color": self._color,
            "bold": self._bold,
            "italic": self._italic,
            "underline": self._underline,
            "alignment": self._alignment,
            "outline_enabled": self._outline_enabled,
            "outline_color": self._outline_color,
            "outline_width": self._outline_width,
            "shadow_enabled": self._shadow_enabled,
            "bg_color": self._bg_color,
        }

    def apply_state(self, data: Dict[str, Any]) -> None:
        pos = data.get("pos", [0.0, 0.0])
        self.setPos(float(pos[0]), float(pos[1]))
        self.setZValue(float(data.get("z", self.zValue())))
        self._font_family = str(data.get("font_family", self._font_family))
        self._font_size = int(data.get("font_size", self._font_size))
        self._color = str(data.get("color", self._color))
        self._bold = bool(data.get("bold", self._bold))
        self._italic = bool(data.get("italic", self._italic))
        self._underline = bool(data.get("underline", self._underline))
        self._alignment = str(data.get("alignment", self._alignment))
        self._outline_enabled = bool(data.get("outline_enabled", self._outline_enabled))
        self._outline_color = str(data.get("outline_color", self._outline_color))
        self._outline_width = float(data.get("outline_width", self._outline_width))
        self._shadow_enabled = bool(data.get("shadow_enabled", self._shadow_enabled))
        self._bg_color = str(data.get("bg_color", self._bg_color))

        tw = float(data.get("text_width", -1.0))
        self.setTextWidth(tw)
        if "html" in data and data["html"]:
            self.setHtml(str(data["html"]))
        else:
            self.setPlainText(str(data.get("plain_text", "")))
            self._apply_formatting()
        self._apply_shadow()
        self.update()


class StampItem(QGraphicsItem):
    """Movable Emoji/Symbol stamp or numbered callout badge."""

    def __init__(
        self,
        symbol: str = "✅",
        size: int = 36,
        is_callout: bool = False,
        callout_number: int = 1,
        color: str = "#FF3B30",
    ) -> None:
        super().__init__()
        self.item_type = "callout" if is_callout else "stamp"
        self._symbol = symbol
        self._size = int(size)
        self._is_callout = bool(is_callout)
        self._callout_number = int(callout_number)
        self._color = color

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )

    def boundingRect(self) -> QRectF:
        half = self._size * 0.7
        return QRectF(-half, -half, half * 2, half * 2)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: Optional[QWidget] = None,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(-self._size / 2.0, -self._size / 2.0, self._size, self._size)

        if self._is_callout:
            fill = _color_from_str(self._color)
            painter.setPen(QPen(QColor(255, 255, 255), 2.0))
            painter.setBrush(QBrush(fill))
            painter.drawEllipse(r)

            font = QFont("Segoe UI", max(9, int(self._size * 0.45)), QFont.Weight.Bold)
            painter.setFont(font)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, str(self._callout_number))
        else:
            font = QFont("Segoe UI Emoji", max(10, int(self._size * 0.72)))
            painter.setFont(font)
            painter.setPen(_color_from_str(self._color))
            painter.drawText(self.boundingRect(), Qt.AlignmentFlag.AlignCenter, self._symbol)

        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(QPen(QColor(0, 140, 255), 1.4, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.boundingRect().adjusted(2, 2, -2, -2))

        painter.restore()

    def get_properties(self) -> Dict[str, Any]:
        return {
            "item_type": self.item_type,
            "symbol": self._symbol,
            "size": self._size,
            "callout_number": self._callout_number,
            "color": self._color,
        }

    def apply_properties(self, props: Dict[str, Any]) -> None:
        self.prepareGeometryChange()
        if "symbol" in props:
            self._symbol = str(props["symbol"])
        if "size" in props:
            self._size = int(props["size"])
        if "callout_number" in props:
            self._callout_number = int(props["callout_number"])
        if "color" in props:
            self._color = str(props["color"])
        self.update()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.item_type,
            "pos": [self.pos().x(), self.pos().y()],
            "z": self.zValue(),
            "symbol": self._symbol,
            "size": self._size,
            "callout_number": self._callout_number,
            "color": self._color,
        }

    def apply_state(self, data: Dict[str, Any]) -> None:
        self.prepareGeometryChange()
        pos = data.get("pos", [0.0, 0.0])
        self.setPos(float(pos[0]), float(pos[1]))
        self.setZValue(float(data.get("z", self.zValue())))
        self._symbol = str(data.get("symbol", self._symbol))
        self._size = int(data.get("size", self._size))
        self._callout_number = int(data.get("callout_number", self._callout_number))
        self._color = str(data.get("color", self._color))
        self.update()


class CropOverlayItem(QGraphicsItem):
    """Interactive crop region overlay with 8 handles and rule-of-thirds guides."""

    def __init__(self, image_rect: QRectF) -> None:
        super().__init__()
        self._bounds = QRectF(image_rect)
        margin_x = image_rect.width() * 0.08
        margin_y = image_rect.height() * 0.08
        self._crop_rect = image_rect.adjusted(margin_x, margin_y, -margin_x, -margin_y)
        self._active_handle: Optional[str] = None
        self._drag_origin: Optional[QPointF] = None
        self._rect_origin: Optional[QRectF] = None
        self.setZValue(9000)
        self.setAcceptHoverEvents(True)

    @property
    def crop_rect(self) -> QRectF:
        return self._crop_rect.normalized().intersected(self._bounds)

    def _handles(self) -> Dict[str, QPointF]:
        r = self._crop_rect
        return {
            "tl": r.topLeft(),
            "t": QPointF(r.center().x(), r.top()),
            "tr": r.topRight(),
            "r": QPointF(r.right(), r.center().y()),
            "br": r.bottomRight(),
            "b": QPointF(r.center().x(), r.bottom()),
            "bl": r.bottomLeft(),
            "l": QPointF(r.left(), r.center().y()),
        }

    def _hit_test(self, pos: QPointF) -> Optional[str]:
        for name, hpt in self._handles().items():
            if QRectF(hpt.x() - 8, hpt.y() - 8, 16, 16).contains(pos):
                return name
        if self._crop_rect.contains(pos):
            return "move"
        return None

    def boundingRect(self) -> QRectF:
        return self._bounds.adjusted(-16, -16, 16, 16)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: Optional[QWidget] = None) -> None:
        painter.save()
        full = QPainterPath()
        full.addRect(self._bounds)
        hole = QPainterPath()
        hole.addRect(self._crop_rect)
        painter.fillPath(full.subtracted(hole), QColor(0, 0, 0, 145))

        # Rule of thirds
        r = self._crop_rect
        painter.setPen(QPen(QColor(255, 255, 255, 95), 1))
        for frac in (1 / 3, 2 / 3):
            x = r.left() + r.width() * frac
            y = r.top() + r.height() * frac
            painter.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            painter.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        # Border
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r)

        # Handles
        painter.setPen(QPen(QColor(0, 120, 212), 1.5))
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        for hpt in self._handles().values():
            painter.drawRect(QRectF(hpt.x() - HANDLE_HALF, hpt.y() - HANDLE_HALF, HANDLE_SIZE, HANDLE_SIZE))
        painter.restore()

    def hoverMoveEvent(self, event) -> None:
        hit = self._hit_test(event.pos())
        cursors = {
            "tl": Qt.CursorShape.SizeFDiagCursor,
            "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor,
            "bl": Qt.CursorShape.SizeBDiagCursor,
            "t": Qt.CursorShape.SizeVerCursor,
            "b": Qt.CursorShape.SizeVerCursor,
            "l": Qt.CursorShape.SizeHorCursor,
            "r": Qt.CursorShape.SizeHorCursor,
            "move": Qt.CursorShape.SizeAllCursor,
        }
        self.setCursor(cursors.get(hit or "", Qt.CursorShape.ArrowCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._active_handle = self._hit_test(event.pos())
            self._drag_origin = event.pos()
            self._rect_origin = QRectF(self._crop_rect)
            if self._active_handle:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if not self._active_handle or self._rect_origin is None or self._drag_origin is None:
            return
        pos = event.pos()
        r = QRectF(self._rect_origin)
        min_size = 16.0

        if self._active_handle == "move":
            delta = pos - self._drag_origin
            r.translate(delta)
            if r.left() < self._bounds.left():
                r.moveLeft(self._bounds.left())
            if r.top() < self._bounds.top():
                r.moveTop(self._bounds.top())
            if r.right() > self._bounds.right():
                r.moveRight(self._bounds.right())
            if r.bottom() > self._bounds.bottom():
                r.moveBottom(self._bounds.bottom())
        else:
            cx = max(self._bounds.left(), min(self._bounds.right(), pos.x()))
            cy = max(self._bounds.top(), min(self._bounds.bottom(), pos.y()))
            if "l" in self._active_handle:
                r.setLeft(min(cx, r.right() - min_size))
            if "r" in self._active_handle:
                r.setRight(max(cx, r.left() + min_size))
            if "t" in self._active_handle:
                r.setTop(min(cy, r.bottom() - min_size))
            if "b" in self._active_handle:
                r.setBottom(max(cy, r.top() + min_size))

        self._crop_rect = r
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._active_handle = None
        event.accept()


def item_from_dict(data: Dict[str, Any]) -> QGraphicsItem:
    """Reconstruct any annotation QGraphicsItem from its serialized dictionary."""
    itype = str(data.get("type", ""))
    if itype in ("pen", "highlighter"):
        item = StrokeItem(
            points=[(float(p[0]), float(p[1])) for p in data.get("points", [])],
            color=str(data.get("color", "#FF2D55")),
            width=float(data.get("width", 3.0)),
            is_highlighter=(itype == "highlighter"),
            opacity=float(data.get("opacity", 0.42 if itype == "highlighter" else 1.0)),
        )
        item.apply_state(data)
        return item

    if itype in ("rect", "rounded_rect", "ellipse", "line", "arrow", "redaction"):
        p1 = data.get("p1", [0.0, 0.0])
        p2 = data.get("p2", [100.0, 60.0])
        item = ShapeItem(
            shape_type=itype,
            p1=QPointF(float(p1[0]), float(p1[1])),
            p2=QPointF(float(p2[0]), float(p2[1])),
            stroke_color=str(data.get("stroke_color", "#FF3B30")),
            fill_color=str(data.get("fill_color", "transparent")),
            stroke_width=float(data.get("stroke_width", 3.0)),
        )
        item.apply_state(data)
        return item

    if itype == "text":
        item = EditableTextItem()
        item.apply_state(data)
        return item

    if itype in ("stamp", "callout"):
        item = StampItem(
            symbol=str(data.get("symbol", "✅")),
            size=int(data.get("size", 36)),
            is_callout=(itype == "callout"),
            callout_number=int(data.get("callout_number", 1)),
            color=str(data.get("color", "#FF3B30")),
        )
        item.apply_state(data)
        return item

    raise ValueError(f"Unknown annotation item type: {itype!r}")
