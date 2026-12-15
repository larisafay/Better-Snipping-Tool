"""AnnotationScene: QGraphicsScene managing base screenshot, annotation items, tools, and QUndoStack."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QUndoStack
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
)

from bst.editor.commands import (
    AddItemCommand,
    CropCommand,
    ModifyItemCommand,
    MoveItemsCommand,
    RemoveItemsCommand,
)
from bst.editor.items import (
    CropOverlayItem,
    EditableTextItem,
    ShapeItem,
    StampItem,
    StrokeItem,
    item_from_dict,
)
from bst.models.settings import ToolDefaults


ANNOTATION_TYPES = (StrokeItem, ShapeItem, EditableTextItem, StampItem)


class OcrHighlightItem(QGraphicsRectItem):
    """Non-serialized interactive highlight box over an OCR-detected text line."""

    def __init__(self, rect: QRectF, line_index: int, text: str) -> None:
        super().__init__(rect)
        self.line_index = line_index
        self.ocr_text = text
        self._ocr_selected = False
        self.setZValue(8000)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_style()

    @property
    def ocr_selected(self) -> bool:
        return self._ocr_selected

    def set_ocr_selected(self, selected: bool) -> None:
        self._ocr_selected = selected
        self._update_style()

    def _update_style(self) -> None:
        if self._ocr_selected:
            self.setPen(QPen(QColor(0, 120, 212), 2.0))
            self.setBrush(QBrush(QColor(0, 120, 212, 85)))
        else:
            self.setPen(QPen(QColor(0, 160, 255, 180), 1.2, Qt.PenStyle.DashLine))
            self.setBrush(QBrush(QColor(0, 160, 255, 36)))


class AnnotationScene(QGraphicsScene):
    """Core MVC scene owning the base image, non-destructive annotation layer, and QUndoStack."""

    annotations_changed = Signal()
    tool_changed = Signal(str)
    ocr_selection_changed = Signal(list)  # list of selected line indices
    image_changed = Signal()

    def __init__(self, tool_defaults: ToolDefaults, parent=None) -> None:
        super().__init__(parent)
        self.tool_defaults = tool_defaults
        self.undo_stack = QUndoStack(self)

        self._base_image: QImage = QImage()
        self._base_pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._current_tool: str = "select"
        self._next_z: float = 1.0

        # Active drawing state
        self._drawing_item: Optional[QGraphicsItem] = None
        self._draw_start: Optional[QPointF] = None
        self._erased_in_drag: List[QGraphicsItem] = []
        self._erasing_active: bool = False

        # Move tracking for QUndoStack
        self._move_starts: Dict[QGraphicsItem, QPointF] = {}

        # Crop & OCR overlays
        self._crop_overlay: Optional[CropOverlayItem] = None
        self._ocr_items: List[OcrHighlightItem] = []

    @property
    def base_image(self) -> QImage:
        return self._base_image

    @property
    def has_image(self) -> bool:
        return not self._base_image.isNull()

    @property
    def current_tool(self) -> str:
        return self._current_tool

    def set_tool(self, tool: str) -> None:
        if self._current_tool == "crop" and tool != "crop":
            self.cancel_crop()
        self.finish_active_text_editing()
        self._current_tool = tool
        if tool != "select":
            self.clearSelection()
        self.tool_changed.emit(tool)

    def load_image(self, image: QImage, clear_annotations: bool = True) -> None:
        """Load a new base screenshot into the scene."""
        self.cancel_crop()
        self.clear_ocr_boxes()
        if clear_annotations:
            for item in self.annotation_items():
                self.removeItem(item)
            self.undo_stack.clear()
            self._next_z = 1.0

        self.set_base_image_internal(image)
        self.annotations_changed.emit()

    def set_base_image_internal(self, image: QImage) -> None:
        """Update the base pixmap item without clearing annotations or undo history."""
        self._base_image = image.convertToFormat(QImage.Format.Format_ARGB32)
        if self._base_pixmap_item is None:
            self._base_pixmap_item = QGraphicsPixmapItem()
            self._base_pixmap_item.setZValue(-1000.0)
            self._base_pixmap_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._base_pixmap_item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
            self._base_pixmap_item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
            self.addItem(self._base_pixmap_item)
        self._base_pixmap_item.setPixmap(QPixmap.fromImage(self._base_image))
        self._base_pixmap_item.setTransformationMode(Qt.TransformationMode.FastTransformation)
        self.setSceneRect(QRectF(0, 0, self._base_image.width(), self._base_image.height()))
        self.image_changed.emit()

    def set_base_pixmap_smooth(self, smooth: bool) -> None:
        """Use SmoothTransformation only when zoomed out (<100%); keep >=100% razor sharp."""
        if self._base_pixmap_item is not None:
            mode = (
                Qt.TransformationMode.SmoothTransformation
                if smooth
                else Qt.TransformationMode.FastTransformation
            )
            self._base_pixmap_item.setTransformationMode(mode)

    def annotation_items(self) -> List[QGraphicsItem]:
        """Return all user annotation items sorted by z-order."""
        items = [it for it in self.items() if isinstance(it, ANNOTATION_TYPES)]
        items.sort(key=lambda i: i.zValue())
        return items

    def selected_annotation_items(self) -> List[QGraphicsItem]:
        return [it for it in self.selectedItems() if isinstance(it, ANNOTATION_TYPES)]

    def notify_annotations_changed(self) -> None:
        self.annotations_changed.emit()

    def record_item_modification(
        self,
        item: QGraphicsItem,
        before_state: Dict[str, Any],
        after_state: Dict[str, Any],
        description: str = "Edit Annotation",
    ) -> None:
        if before_state != after_state:
            self.undo_stack.push(ModifyItemCommand(self, item, before_state, after_state, description))

    def apply_properties_to_selection(self, props: Dict[str, Any], description: str = "Update Style") -> None:
        """Apply inspector property changes to all selected annotation items via QUndoStack."""
        selected = self.selected_annotation_items()
        if not selected:
            return
        if len(selected) == 1:
            item = selected[0]
            before = item.to_dict()
            item.apply_properties(props)
            after = item.to_dict()
            if before != after:
                self.undo_stack.push(ModifyItemCommand(self, item, before, after, description))
        else:
            self.undo_stack.beginMacro(description)
            for item in selected:
                before = item.to_dict()
                item.apply_properties(props)
                after = item.to_dict()
                if before != after:
                    self.undo_stack.push(ModifyItemCommand(self, item, before, after, description))
            self.undo_stack.endMacro()

    def delete_selected(self) -> None:
        """Delete currently selected annotation items via QUndoStack."""
        self.finish_active_text_editing()
        selected = self.selected_annotation_items()
        if selected:
            self.undo_stack.push(RemoveItemsCommand(self, selected, "Delete Annotation"))

    def finish_active_text_editing(self) -> None:
        for item in self.annotation_items():
            if isinstance(item, EditableTextItem) and item._is_editing:
                item.finish_editing()

    def _connect_text_item(self, item: EditableTextItem) -> None:
        item.editing_finished.connect(self._on_text_editing_finished)

    def _on_text_editing_finished(
        self, item: EditableTextItem, before: Dict[str, Any], after: Dict[str, Any]
    ) -> None:
        if not item.toPlainText().strip():
            # Cleanly remove empty text box that was never filled
            if item.scene() is self:
                self.undo_stack.push(RemoveItemsCommand(self, [item], "Remove Empty Text"))
            return
        if before != after:
            self.undo_stack.push(ModifyItemCommand(self, item, before, after, "Edit Text"))

    # --- Crop Mode ---

    def enter_crop_mode(self) -> None:
        if not self.has_image or self._crop_overlay is not None:
            return
        self.finish_active_text_editing()
        self.clearSelection()
        self._current_tool = "crop"
        self._crop_overlay = CropOverlayItem(self.sceneRect())
        self.addItem(self._crop_overlay)
        self.tool_changed.emit("crop")

    def apply_crop(self) -> bool:
        if self._crop_overlay is None or not self.has_image:
            return False
        rect = self._crop_overlay.crop_rect.toAlignedRect().intersected(self._base_image.rect())
        self.removeItem(self._crop_overlay)
        self._crop_overlay = None
        if rect.width() >= 4 and rect.height() >= 4:
            self.undo_stack.push(CropCommand(self, rect))
            self.set_tool("select")
            return True
        self.set_tool("select")
        return False

    def cancel_crop(self) -> None:
        if self._crop_overlay is not None:
            self.removeItem(self._crop_overlay)
            self._crop_overlay = None
            if self._current_tool == "crop":
                self._current_tool = "select"
                self.tool_changed.emit("select")

    # --- OCR Overlay & Quick Redact ---

    def show_ocr_boxes(self, lines: List[Dict[str, Any]]) -> None:
        """Display clickable highlight boxes for OCR-detected text lines."""
        self.clear_ocr_boxes()
        for idx, line in enumerate(lines):
            b = line["bbox"]
            box = OcrHighlightItem(QRectF(b[0], b[1], b[2], b[3]), idx, line["text"])
            self.addItem(box)
            self._ocr_items.append(box)

    def clear_ocr_boxes(self) -> None:
        for box in self._ocr_items:
            if box.scene() is self:
                self.removeItem(box)
        self._ocr_items.clear()

    def set_ocr_selected_indices(self, indices: Set[int]) -> None:
        for box in self._ocr_items:
            box.set_ocr_selected(box.line_index in indices)

    def add_quick_redactions(self, rects: List[QRectF]) -> int:
        """Add opaque black Redaction items for detected sensitive regions (undoable)."""
        if not rects:
            return 0
        created: List[QGraphicsItem] = []
        for r in rects:
            padded = r.adjusted(-2, -2, 2, 2)
            item = ShapeItem(
                shape_type="redaction",
                p1=padded.topLeft(),
                p2=padded.bottomRight(),
                stroke_color="transparent",
                fill_color=self.tool_defaults.redaction_color,
                stroke_width=0.0,
            )
            item.setZValue(self._alloc_z())
            created.append(item)
        self.undo_stack.push(AddItemCommand(self, created, f"Quick Redact ({len(created)})"))
        return len(created)

    def _alloc_z(self) -> float:
        z = self._next_z
        self._next_z += 1.0
        return z

    # --- Serialization ---

    def serialize_annotations(self) -> List[Dict[str, Any]]:
        return [item.to_dict() for item in self.annotation_items()]

    def deserialize_annotations(self, items_data: List[Dict[str, Any]]) -> None:
        for item in self.annotation_items():
            self.removeItem(item)
        self.undo_stack.clear()
        max_z = 0.0
        for data in items_data:
            item = item_from_dict(data)
            if isinstance(item, EditableTextItem):
                self._connect_text_item(item)
            self.addItem(item)
            max_z = max(max_z, item.zValue())
        self._next_z = max_z + 1.0
        self.annotations_changed.emit()

    # --- Export / Flatten ---

    def render_flattened(self) -> QImage:
        """Render bit-exact base screenshot + antialiased annotations at full native resolution."""
        if not self.has_image:
            return QImage()

        self.finish_active_text_editing()
        previously_selected = list(self.selectedItems())
        self.clearSelection()

        crop_was_visible = self._crop_overlay.isVisible() if self._crop_overlay else False
        if self._crop_overlay:
            self._crop_overlay.setVisible(False)
        for box in self._ocr_items:
            box.setVisible(False)

        # Start from a bit-exact copy of the captured screenshot so zero pixels are resampled/blurred
        out = self._base_image.copy()
        if self._base_pixmap_item is not None:
            self._base_pixmap_item.setVisible(False)

        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.render(painter, QRectF(out.rect()), self.sceneRect())
        painter.end()

        if self._base_pixmap_item is not None:
            self._base_pixmap_item.setVisible(True)
        if self._crop_overlay:
            self._crop_overlay.setVisible(crop_was_visible)
        for box in self._ocr_items:
            box.setVisible(True)
        for item in previously_selected:
            item.setSelected(True)

        return out

    # --- Mouse Interaction ---

    def _erase_at(self, scene_pos: QPointF) -> None:
        probe = QRectF(scene_pos.x() - 6, scene_pos.y() - 6, 12, 12)
        hits = self.items(probe)
        for item in hits:
            if isinstance(item, ANNOTATION_TYPES) and item not in self._erased_in_drag:
                self._erased_in_drag.append(item)
                self.removeItem(item)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        pos = event.scenePos()

        # Check OCR highlight click first when OCR overlay is active and in select tool
        if self._ocr_items and self._current_tool == "select" and event.button() == Qt.MouseButton.LeftButton:
            for it in self.items(pos):
                if isinstance(it, OcrHighlightItem):
                    if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                        it.set_ocr_selected(not it.ocr_selected)
                    else:
                        new_state = not it.ocr_selected
                        for other in self._ocr_items:
                            other.set_ocr_selected(False)
                        it.set_ocr_selected(new_state)
                    selected_indices = [b.line_index for b in self._ocr_items if b.ocr_selected]
                    self.ocr_selection_changed.emit(selected_indices)
                    event.accept()
                    return

        if self._current_tool == "crop":
            super().mousePressEvent(event)
            return

        if event.button() != Qt.MouseButton.LeftButton or not self.has_image:
            super().mousePressEvent(event)
            return

        tool = self._current_tool

        if tool == "select":
            super().mousePressEvent(event)
            # Record starting positions of selected annotation items for MoveItemsCommand
            self._move_starts = {
                item: QPointF(item.pos()) for item in self.selected_annotation_items()
            }
            return

        if tool in ("pen", "highlighter"):
            td = self.tool_defaults
            is_hl = tool == "highlighter"
            stroke = StrokeItem(
                points=[(pos.x(), pos.y())],
                color=td.highlighter_color if is_hl else td.pen_color,
                width=td.highlighter_width if is_hl else td.pen_width,
                is_highlighter=is_hl,
                opacity=td.highlighter_opacity if is_hl else 1.0,
            )
            stroke.setZValue(self._alloc_z())
            self.addItem(stroke)
            self._drawing_item = stroke
            event.accept()
            return

        if tool == "eraser":
            self._erasing_active = True
            self._erased_in_drag = []
            self._erase_at(pos)
            event.accept()
            return

        if tool in ("rect", "rounded_rect", "ellipse", "line", "arrow", "redact"):
            td = self.tool_defaults
            shape_type = "redaction" if tool == "redact" else tool
            shape = ShapeItem(
                shape_type=shape_type,
                p1=pos,
                p2=pos,
                stroke_color="transparent" if shape_type == "redaction" else td.shape_stroke_color,
                fill_color=td.redaction_color if shape_type == "redaction" else td.shape_fill_color,
                stroke_width=0.0 if shape_type == "redaction" else td.shape_stroke_width,
            )
            shape.setZValue(self._alloc_z())
            self.addItem(shape)
            self._drawing_item = shape
            self._draw_start = pos
            event.accept()
            return

        if tool == "text":
            # If user clicked an existing EditableTextItem, reopen it for editing
            for it in self.items(pos):
                if isinstance(it, EditableTextItem):
                    self.clearSelection()
                    it.setSelected(True)
                    it.begin_editing()
                    event.accept()
                    return

            td = self.tool_defaults
            sr = self.sceneRect()
            pad = 4.0
            min_box_w = min(120.0, max(40.0, sr.width() - pad * 2))
            min_box_h = min(40.0, max(20.0, sr.height() - pad * 2))
            clamped_x = max(sr.left() + pad, min(pos.x(), sr.right() - min_box_w - pad))
            clamped_y = max(sr.top() + pad, min(pos.y(), sr.bottom() - min_box_h - pad))
            initial_width = max(40.0, sr.right() - clamped_x - pad)

            text_item = EditableTextItem(
                text="",
                font_family=td.text_font_family,
                font_size=td.text_font_size,
                color=td.text_color,
                bold=td.text_bold,
                italic=td.text_italic,
                underline=td.text_underline,
                alignment=td.text_alignment,
                outline_enabled=td.text_outline_enabled,
                outline_color=td.text_outline_color,
                outline_width=td.text_outline_width,
                shadow_enabled=td.text_shadow_enabled,
                bg_color=td.text_bg_color,
                text_width=initial_width,
            )
            text_item.setPos(clamped_x, clamped_y)
            text_item.setZValue(self._alloc_z())
            self._connect_text_item(text_item)
            self.undo_stack.push(AddItemCommand(self, [text_item], "Add Text"))
            self.clearSelection()
            text_item.setSelected(True)
            text_item.begin_editing()
            event.accept()
            return

        if tool in ("stamp", "callout"):
            td = self.tool_defaults
            is_callout = tool == "callout"
            stamp = StampItem(
                symbol=td.stamp_symbol,
                size=td.stamp_size,
                is_callout=is_callout,
                callout_number=td.callout_next_number,
                color=td.stamp_color,
            )
            stamp.setPos(pos)
            stamp.setZValue(self._alloc_z())
            if is_callout:
                td.callout_next_number += 1
            self.undo_stack.push(AddItemCommand(self, [stamp], "Add Callout" if is_callout else "Add Stamp"))
            self.clearSelection()
            stamp.setSelected(True)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        pos = event.scenePos()

        if self._drawing_item is not None:
            if isinstance(self._drawing_item, StrokeItem):
                self._drawing_item.add_point(pos)
            elif isinstance(self._drawing_item, ShapeItem) and self._draw_start is not None:
                p2 = pos
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    p2 = self._constrain_point(self._draw_start, pos, self._drawing_item.is_line_like)
                self._drawing_item.set_endpoints(self._draw_start, p2)
            event.accept()
            return

        if self._erasing_active:
            self._erase_at(pos)
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._drawing_item is not None:
            item = self._drawing_item
            self._drawing_item = None
            self._draw_start = None
            # Remove temporarily so AddItemCommand owns adding it cleanly
            self.removeItem(item)

            keep = True
            if isinstance(item, ShapeItem):
                r = QRectF(item._p1, item._p2).normalized()
                if max(r.width(), r.height()) < 4.0:
                    keep = False

            if keep:
                label = f"Add {item.item_type.replace('_', ' ').title()}"
                self.undo_stack.push(AddItemCommand(self, [item], label))
                if isinstance(item, ShapeItem):
                    self.clearSelection()
                    item.setSelected(True)
            event.accept()
            return

        if self._erasing_active:
            self._erasing_active = False
            if self._erased_in_drag:
                erased = list(self._erased_in_drag)
                self._erased_in_drag.clear()
                # Re-add momentarily so RemoveItemsCommand.redo() cleanly removes them
                for it in erased:
                    self.addItem(it)
                self.undo_stack.push(RemoveItemsCommand(self, erased, "Erase Annotations"))
            event.accept()
            return

        super().mouseReleaseEvent(event)

        if self._move_starts:
            moves: List[Tuple[QGraphicsItem, QPointF, QPointF]] = []
            for item, old_pos in self._move_starts.items():
                if item.scene() is self and (item.pos() - old_pos).manhattanLength() > 0.5:
                    moves.append((item, old_pos, QPointF(item.pos())))
            self._move_starts.clear()
            if moves:
                self.undo_stack.push(MoveItemsCommand(self, moves, "Move Annotation"))

    @staticmethod
    def _constrain_point(p1: QPointF, p2: QPointF, is_line: bool) -> QPointF:
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        if is_line:
            length = math.hypot(dx, dy)
            angle = round(math.atan2(dy, dx) / (math.pi / 4.0)) * (math.pi / 4.0)
            return QPointF(p1.x() + length * math.cos(angle), p1.y() + length * math.sin(angle))
        side = max(abs(dx), abs(dy))
        sx = 1.0 if dx >= 0 else -1.0
        sy = 1.0 if dy >= 0 else -1.0
        return QPointF(p1.x() + sx * side, p1.y() + sy * side)
