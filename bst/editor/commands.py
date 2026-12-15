"""QUndoCommand implementations for unlimited undo/redo of all editor actions."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Tuple

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QImage, QUndoCommand
from PySide6.QtWidgets import QGraphicsItem


class AddItemCommand(QUndoCommand):
    """Undoable addition of one or more annotation items to the scene."""

    def __init__(self, scene, items: List[QGraphicsItem], description: str = "Add Annotation") -> None:
        super().__init__(description)
        self._scene = scene
        self._items = list(items)

    def redo(self) -> None:
        for item in self._items:
            if item.scene() is not self._scene:
                self._scene.addItem(item)
        self._scene.notify_annotations_changed()

    def undo(self) -> None:
        for item in self._items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._scene.notify_annotations_changed()


class RemoveItemsCommand(QUndoCommand):
    """Undoable deletion or erasing of one or more annotation items."""

    def __init__(self, scene, items: List[QGraphicsItem], description: str = "Delete Annotation") -> None:
        super().__init__(description)
        self._scene = scene
        self._items = list(items)

    def redo(self) -> None:
        for item in self._items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._scene.notify_annotations_changed()

    def undo(self) -> None:
        for item in self._items:
            if item.scene() is not self._scene:
                self._scene.addItem(item)
        self._scene.notify_annotations_changed()


class MoveItemsCommand(QUndoCommand):
    """Undoable movement of one or more annotation items."""

    def __init__(
        self,
        scene,
        moves: List[Tuple[QGraphicsItem, QPointF, QPointF]],
        description: str = "Move Annotation",
    ) -> None:
        super().__init__(description)
        self._scene = scene
        self._moves = [(item, QPointF(old_pos), QPointF(new_pos)) for item, old_pos, new_pos in moves]

    def redo(self) -> None:
        for item, _old, new in self._moves:
            item.setPos(new)
        self._scene.notify_annotations_changed()

    def undo(self) -> None:
        for item, old, _new in self._moves:
            item.setPos(old)
        self._scene.notify_annotations_changed()


class ModifyItemCommand(QUndoCommand):
    """Undoable state modification for any annotation item (resize, text edit, inspector property)."""

    def __init__(
        self,
        scene,
        item: QGraphicsItem,
        before_state: Dict[str, Any],
        after_state: Dict[str, Any],
        description: str = "Edit Annotation",
    ) -> None:
        super().__init__(description)
        self._scene = scene
        self._item = item
        self._before = copy.deepcopy(before_state)
        self._after = copy.deepcopy(after_state)

    def redo(self) -> None:
        self._item.apply_state(self._after)
        self._scene.notify_annotations_changed()

    def undo(self) -> None:
        self._item.apply_state(self._before)
        self._scene.notify_annotations_changed()


class CropCommand(QUndoCommand):
    """Undoable crop of the base image, keeping all annotations aligned."""

    def __init__(self, scene, crop_rect: QRect) -> None:
        super().__init__("Crop Image")
        self._scene = scene
        self._old_image = scene.base_image.copy()
        self._new_image = scene.base_image.copy(crop_rect)
        self._offset = QPointF(crop_rect.x(), crop_rect.y())

    def redo(self) -> None:
        self._scene.set_base_image_internal(self._new_image)
        for item in self._scene.annotation_items():
            item.setPos(item.pos() - self._offset)
        self._scene.notify_annotations_changed()

    def undo(self) -> None:
        self._scene.set_base_image_internal(self._old_image)
        for item in self._scene.annotation_items():
            item.setPos(item.pos() + self._offset)
        self._scene.notify_annotations_changed()
