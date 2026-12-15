"""Automated acceptance & unit tests for Better-Snipping-Tool."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from bst.capture.screen_capture import DesktopSnapshot, MonitorRect
from bst.editor.commands import AddItemCommand, CropCommand, MoveItemsCommand
from bst.editor.items import EditableTextItem, ShapeItem, StampItem, StrokeItem
from bst.editor.scene import AnnotationScene
from bst.models.project import export_image, load_project, save_project
from bst.models.settings import ToolDefaults
from bst.ocr.windows_ocr import detect_sensitive_regions, run_windows_ocr
from bst.ui.main_window import MainWindow
from bst.ui.settings_dialog import SettingsDialog


_APP = QApplication.instance() or QApplication(sys.argv)


def _make_sample_image(w: int = 400, h: int = 240) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255))
    p = QPainter(img)
    p.setPen(QColor(20, 20, 20))
    p.setFont(QFont("Segoe UI", 16))
    p.drawText(QRect(20, 20, w - 40, 50), Qt.AlignmentFlag.AlignLeft, "Hello Better Snipping Tool")
    p.drawText(QRect(20, 80, w - 40, 50), Qt.AlignmentFlag.AlignLeft, "Email: alice.smith@example.com")
    p.drawText(QRect(20, 140, w - 40, 50), Qt.AlignmentFlag.AlignLeft, "Phone: (555) 867-5309")
    p.end()
    return img


class TestBetterSnippingTool(unittest.TestCase):
    def setUp(self) -> None:
        self.scene = AnnotationScene(ToolDefaults())
        self.scene.load_image(_make_sample_image())

    def test_editable_text_and_undo_redo(self) -> None:
        txt = EditableTextItem(
            text="Initial note",
            font_family="Segoe UI",
            font_size=20,
            color="#FF2D55",
            bold=True,
            alignment="center",
            outline_enabled=True,
            shadow_enabled=True,
        )
        txt.setPos(30, 40)
        self.scene.undo_stack.push(AddItemCommand(self.scene, [txt], "Add Text"))
        self.assertEqual(len(self.scene.annotation_items()), 1)

        # Move + undo/redo
        self.scene.undo_stack.push(MoveItemsCommand(self.scene, [(txt, QPointF(30, 40), QPointF(100, 120))]))
        self.assertEqual(txt.pos(), QPointF(100, 120))
        self.scene.undo_stack.undo()
        self.assertEqual(txt.pos(), QPointF(30, 40))
        self.scene.undo_stack.redo()
        self.assertEqual(txt.pos(), QPointF(100, 120))

        # Property edit via selection
        txt.setSelected(True)
        self.scene.apply_properties_to_selection({"font_size": 28, "italic": True}, "Style Text")
        self.assertEqual(txt.get_properties()["font_size"], 28)
        self.assertTrue(txt.get_properties()["italic"])

        self.scene.undo_stack.undo()
        self.assertEqual(txt.get_properties()["font_size"], 20)
        self.assertFalse(txt.get_properties()["italic"])

    def test_crop_is_undoable_and_shifts_annotations(self) -> None:
        arrow = ShapeItem("arrow", QPointF(100, 100), QPointF(200, 150))
        self.scene.undo_stack.push(AddItemCommand(self.scene, [arrow], "Add Arrow"))
        self.scene.undo_stack.push(CropCommand(self.scene, QRect(50, 40, 250, 160)))

        self.assertEqual(self.scene.base_image.width(), 250)
        self.assertEqual(self.scene.base_image.height(), 160)
        self.assertEqual(arrow.pos(), QPointF(-50, -40))

        self.scene.undo_stack.undo()
        self.assertEqual(self.scene.base_image.width(), 400)
        self.assertEqual(arrow.pos(), QPointF(0, 0))

    def test_bstproject_roundtrip_all_item_types(self) -> None:
        pen = StrokeItem([(10, 10), (30, 40), (60, 20)], color="#007AFF", width=4.0, is_highlighter=False)
        hl = StrokeItem([(10, 80), (120, 80)], color="#FFE600", width=18.0, is_highlighter=True, opacity=0.4)
        arrow = ShapeItem("arrow", QPointF(20, 20), QPointF(140, 90), stroke_color="#FF3B30", stroke_width=3.5)
        rect = ShapeItem("rounded_rect", QPointF(50, 50), QPointF(150, 120), stroke_color="#34C759", fill_color="#4034C759")
        redact = ShapeItem("redaction", QPointF(10, 130), QPointF(200, 160), fill_color="#000000")
        txt = EditableTextItem(text="Re-editable text\nLine 2", font_size=16, bold=True, outline_enabled=True)
        txt.setPos(80, 10)
        stamp = StampItem(symbol="✅", size=32, is_callout=False)
        stamp.setPos(220, 40)
        callout = StampItem(size=34, is_callout=True, callout_number=3, color="#FF2D55")
        callout.setPos(260, 40)

        for idx, it in enumerate((pen, hl, arrow, rect, redact, txt, stamp, callout), start=1):
            it.setZValue(float(idx))
            self.scene.addItem(it)

        with tempfile.TemporaryDirectory() as td:
            proj_path = os.path.join(td, "session.bstproject")
            save_project(proj_path, self.scene.base_image, self.scene.serialize_annotations())

            loaded_img, loaded_ann = load_project(proj_path)
            self.assertEqual(loaded_img.size(), self.scene.base_image.size())
            self.assertEqual(len(loaded_ann), 8)

            scene2 = AnnotationScene(ToolDefaults())
            scene2.load_image(loaded_img)
            scene2.deserialize_annotations(loaded_ann)
            items2 = scene2.annotation_items()
            self.assertEqual(len(items2), 8)

            text_items = [i for i in items2 if isinstance(i, EditableTextItem)]
            self.assertEqual(len(text_items), 1)
            self.assertIn("Re-editable text", text_items[0].toPlainText())
            self.assertTrue(text_items[0].get_properties()["outline_enabled"])

            # Verify multi-format export (PNG, JPG, BMP, WebP)
            flat = scene2.render_flattened()
            self.assertEqual(flat.size(), loaded_img.size())
            for ext in (".png", ".jpg", ".bmp", ".webp"):
                out_file = os.path.join(td, f"out{ext}")
                export_image(out_file, flat)
                self.assertTrue(os.path.exists(out_file) and os.path.getsize(out_file) > 0)

    def test_freeform_crop_preserves_alpha(self) -> None:
        img = _make_sample_image(200, 200)
        snap = DesktopSnapshot(
            image=img,
            virtual_rect=QRect(0, 0, 200, 200),
            monitors=[MonitorRect("\\\\.\\DISPLAY1", 0, 0, 200, 200, True)],
        )
        # Triangle polygon leaving top-left corner transparent
        pts = [QPointF(100, 10), QPointF(190, 190), QPointF(10, 190)]
        cropped = snap.crop_freeform_physical(pts)
        self.assertFalse(cropped.isNull())
        self.assertEqual(cropped.pixelColor(2, 2).alpha(), 0)
        self.assertEqual(cropped.pixelColor(cropped.width() // 2, cropped.height() - 10).alpha(), 255)

    def test_local_windows_ocr_and_quick_redact(self) -> None:
        img = _make_sample_image(560, 220)
        ocr_res = run_windows_ocr(img)
        self.assertIn("Hello", ocr_res.full_text)
        sensitive = detect_sensitive_regions(ocr_res)
        kinds = {m.kind for m in sensitive}
        self.assertIn("email", kinds)
        self.assertIn("phone", kinds)

    def test_text_field_clamped_within_image_bounds(self) -> None:
        # Image is 400x240 from setUp
        txt = EditableTextItem(text="This is a very long sentence that should wrap cleanly inside the image bounds.")
        txt.setPos(350, 220)
        self.scene.addItem(txt)
        txt.clamp_to_scene_bounds()

        sr = self.scene.sceneRect()
        self.assertGreaterEqual(txt.pos().x(), sr.left())
        self.assertGreaterEqual(txt.pos().y(), sr.top())
        self.assertLessEqual(txt.pos().x() + txt.textWidth(), sr.right() + 0.5)
        self.assertLessEqual(txt.pos().y() + txt.document().size().height(), sr.bottom() + 2.0)

        # Attempting to drag outside image bounds clamps back inside
        txt.setPos(999, 999)
        self.assertLessEqual(txt.pos().x(), sr.right())
        self.assertLessEqual(txt.pos().y(), sr.bottom())
        txt.setPos(-200, -200)
        self.assertGreaterEqual(txt.pos().x(), sr.left())
        self.assertGreaterEqual(txt.pos().y(), sr.top())

    def test_render_flattened_is_bit_exact_and_no_upscale(self) -> None:
        base = _make_sample_image(300, 180)
        self.scene.load_image(base)
        flat = self.scene.render_flattened()
        self.assertEqual(flat, base)

        win = MainWindow()
        win.resize(1200, 800)
        win.scene.load_image(base)
        win.view.fit_if_larger()
        self.assertAlmostEqual(win.view.zoom_percent, 100.0, places=1)
        win.close()

    def test_main_window_instantiates_and_switches_themes(self) -> None:
        win = MainWindow()
        self.assertIsNotNone(win.scene)
        self.assertIsNotNone(win.view)
        win.apply_theme("light")
        win.apply_theme("dark")
        dlg = SettingsDialog(win.settings, win)
        self.assertEqual(dlg.windowTitle(), "Settings")
        dlg.close()
        win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
