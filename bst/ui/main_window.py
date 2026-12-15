"""Main editor window, toolbars, menus, system tray, and workflow controller."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QIcon,
    QImage,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QSystemTrayIcon,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from bst import APP_NAME, PROJECT_EXTENSION, __version__
from bst.capture.overlay import CaptureSession
from bst.editor.items import EditableTextItem
from bst.editor.scene import AnnotationScene
from bst.editor.view import AnnotationView
from bst.models.project import export_image, load_project, save_project
from bst.models.settings import AppSettings
from bst.ui.hotkeys import GlobalHotkeyManager
from bst.ui.inspector import InspectorPanel
from bst.ui.ocr_panel import OcrPanel
from bst.ui.settings_dialog import SettingsDialog
from bst.ui.themes import get_theme


def create_app_icon() -> QIcon:
    """Create a crisp vector-drawn application icon in memory (no external asset files required)."""
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor(0, 120, 212))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)

    # Dashed crop frame
    pen = QPen(QColor(255, 255, 255), 3.0, Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(14, 14, 36, 36, 4, 4)

    # Bold "T" badge in corner to signify editable text extension
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 45, 85))
    p.drawEllipse(34, 32, 24, 24)
    p.setPen(QColor(255, 255, 255))
    f = p.font()
    f.setFamily("Segoe UI")
    f.setPixelSize(16)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(34, 32, 24, 24), Qt.AlignmentFlag.AlignCenter, "T")
    p.end()
    return QIcon(pix)


class MainWindow(QMainWindow):
    """Main Better-Snipping-Tool application window."""

    def __init__(self, settings: Optional[AppSettings] = None) -> None:
        super().__init__()
        self.settings = settings or AppSettings()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon())
        self.resize(1240, 820)
        self.setAcceptDrops(True)

        self._current_image_path: Optional[str] = None
        self._current_project_path: Optional[str] = None
        self._capture_session: Optional[CaptureSession] = None
        self._tool_actions: Dict[str, QAction] = {}
        self._quitting = False

        # Core MVC Scene + View
        self.scene = AnnotationScene(self.settings.tool_defaults, self)
        self.view = AnnotationView(self.scene, self)

        # Central stack: Welcome screen vs Canvas
        self._stack = QStackedWidget()
        self._welcome = self._build_welcome_widget()
        self._canvas_wrapper = self._build_canvas_wrapper()
        self._stack.addWidget(self._welcome)
        self._stack.addWidget(self._canvas_wrapper)
        self.setCentralWidget(self._stack)

        # Right docks: Inspector & OCR Text Actions
        self.inspector = InspectorPanel(self.settings.tool_defaults, self)
        self._inspector_dock = QDockWidget("Object Inspector", self)
        self._inspector_dock.setWidget(self.inspector)
        self._inspector_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._inspector_dock)

        self.ocr_panel = OcrPanel(self)
        self._ocr_dock = QDockWidget("Text Actions (OCR)", self)
        self._ocr_dock.setWidget(self.ocr_panel)
        self._ocr_dock.setVisible(False)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._ocr_dock)

        # Menus, Toolbars, Status bar, Tray, Hotkeys
        self._build_menus()
        self._build_primary_toolbar()
        self._build_markup_toolbar()
        self._build_status_bar()
        self._build_tray_icon()
        self._setup_global_hotkey()
        self._connect_signals()
        self._update_enabled_states()
        self.apply_theme(self.settings.theme)

    # --- UI Construction ---

    def _build_welcome_widget(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(14)

        self._welcome_title = QLabel(APP_NAME)
        self._welcome_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._welcome_title)

        self._welcome_sub = QLabel(
            "Snipping Tool workflow + live editable text objects, unlimited undo/redo, "
            "local OCR, quick redaction, and .bstproject sessions."
        )
        self._welcome_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._welcome_sub.setWordWrap(True)
        self._welcome_sub.setMaximumWidth(560)
        layout.addWidget(self._welcome_sub)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        new_btn = QPushButton("＋ New Snip (Ctrl+N)")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setStyleSheet(
            "QPushButton { background: #0078D4; color: #FFFFFF; font-size: 14px; font-weight: 600; padding: 10px 20px; border-radius: 8px; }"
            "QPushButton:hover { background: #148AE6; }"
        )
        new_btn.clicked.connect(self.start_capture)
        btn_row.addWidget(new_btn)

        open_btn = QPushButton("Open Image / Project (Ctrl+O)")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setStyleSheet("QPushButton { padding: 10px 18px; font-size: 13px; border-radius: 8px; }")
        open_btn.clicked.connect(self.open_file_dialog)
        btn_row.addWidget(open_btn)

        paste_btn = QPushButton("Paste from Clipboard")
        paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        paste_btn.setStyleSheet("QPushButton { padding: 10px 18px; font-size: 13px; border-radius: 8px; }")
        paste_btn.clicked.connect(self.paste_image_from_clipboard)
        btn_row.addWidget(paste_btn)

        layout.addLayout(btn_row)
        return w

    def _build_canvas_wrapper(self) -> QWidget:
        wrapper = QWidget()
        v = QVBoxLayout(wrapper)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # Inline crop bar (hidden unless in Crop mode)
        self._crop_bar = QWidget()
        self._crop_bar.setStyleSheet("background: #252530; border-bottom: 1px solid #3C3C4A;")
        cb_layout = QHBoxLayout(self._crop_bar)
        cb_layout.setContentsMargins(12, 6, 12, 6)
        cb_layout.addWidget(QLabel("Crop Mode: Drag handles to adjust region."))
        cb_layout.addStretch(1)

        apply_crop_btn = QPushButton("✓ Apply Crop (Enter)")
        apply_crop_btn.setStyleSheet(
            "QPushButton { background: #0078D4; color: #FFFFFF; font-weight: 600; padding: 5px 14px; }"
            "QPushButton:hover { background: #148AE6; }"
        )
        apply_crop_btn.clicked.connect(self._apply_crop)
        cb_layout.addWidget(apply_crop_btn)

        cancel_crop_btn = QPushButton("✕ Cancel (Esc)")
        cancel_crop_btn.clicked.connect(self._cancel_crop)
        cb_layout.addWidget(cancel_crop_btn)
        self._crop_bar.setVisible(False)

        v.addWidget(self._crop_bar)
        v.addWidget(self.view, 1)
        return wrapper

    def _build_menus(self) -> None:
        mb = self.menuBar()

        # File menu
        file_menu = mb.addMenu("&File")
        self._act_new = file_menu.addAction("New Snip", self.start_capture, QKeySequence("Ctrl+N"))
        file_menu.addSeparator()
        file_menu.addAction("Open Image or Project…", self.open_file_dialog, QKeySequence("Ctrl+O"))
        file_menu.addAction("Paste Image from Clipboard", self.paste_image_from_clipboard, QKeySequence("Ctrl+Shift+V"))
        file_menu.addSeparator()
        self._act_save = file_menu.addAction("Save Image", self.save_image, QKeySequence("Ctrl+S"))
        self._act_save_as = file_menu.addAction("Save Image As…", self.save_image_as, QKeySequence("Ctrl+Shift+S"))
        self._act_save_proj = file_menu.addAction("Save Project (.bstproject)…", self.save_project_dialog, QKeySequence("Ctrl+Alt+S"))
        file_menu.addSeparator()

        # Share submenu (extensible architecture)
        self._share_menu = file_menu.addMenu("Share")
        self._act_share_open = self._share_menu.addAction("Open Copy in Default App…", self.share_open_in_default_app)
        self._act_share_path = self._share_menu.addAction("Copy Saved File Path", self.share_copy_path)
        self._share_menu.addSeparator()
        placeholder_share = self._share_menu.addAction("More Share Targets (Coming Soon)")
        placeholder_share.setEnabled(False)

        file_menu.addSeparator()
        file_menu.addAction("Settings…", self.open_settings_dialog, QKeySequence("Ctrl+,"))
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.quit_app, QKeySequence("Ctrl+Q"))

        # Edit menu
        edit_menu = mb.addMenu("&Edit")
        self._act_undo = self.scene.undo_stack.createUndoAction(self, "Undo")
        self._act_undo.setShortcut(QKeySequence("Ctrl+Z"))
        edit_menu.addAction(self._act_undo)

        self._act_redo = self.scene.undo_stack.createRedoAction(self, "Redo")
        self._act_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        edit_menu.addAction(self._act_redo)

        edit_menu.addSeparator()
        self._act_copy = edit_menu.addAction("Copy Image to Clipboard", self.copy_to_clipboard, QKeySequence("Ctrl+C"))
        self._act_delete = edit_menu.addAction("Delete Selected Object", self._delete_selected_if_not_typing)
        edit_menu.addSeparator()
        self._act_crop = edit_menu.addAction("Crop Image", self._toggle_crop_mode)
        self._act_ocr = edit_menu.addAction("Text Actions (Local OCR)", self.run_text_actions)

        # View menu
        view_menu = mb.addMenu("&View")
        view_menu.addAction("Zoom In", self.view.zoom_in, QKeySequence("Ctrl+="))
        view_menu.addAction("Zoom Out", self.view.zoom_out, QKeySequence("Ctrl+-"))
        view_menu.addAction("100% Actual Size", lambda: self.view.set_zoom(1.0), QKeySequence("Ctrl+0"))
        view_menu.addAction("Fit to Window", self.view.fit_to_window, QKeySequence("Ctrl+9"))
        view_menu.addSeparator()
        view_menu.addAction(self._inspector_dock.toggleViewAction())

    def _build_primary_toolbar(self) -> None:
        tb = QToolBar("Capture & Actions")
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        new_btn = QPushButton("＋ New")
        new_btn.setToolTip("Start a new snip (Ctrl+N)")
        new_btn.setStyleSheet(
            "QPushButton { background: #0078D4; color: #FFFFFF; font-weight: 600; padding: 5px 14px; }"
            "QPushButton:hover { background: #148AE6; }"
        )
        new_btn.clicked.connect(self.start_capture)
        tb.addWidget(new_btn)

        # Capture Mode selector
        self._mode_combo = QComboBox()
        self._mode_combo.addItem("▭ Rectangle", "rectangle")
        self._mode_combo.addItem("✎ Freeform", "freeform")
        self._mode_combo.addItem("❐ Window", "window")
        self._mode_combo.addItem("🖥 Full Screen", "fullscreen")
        idx = self._mode_combo.findData(self.settings.capture_mode)
        if idx >= 0:
            self._mode_combo.setCurrentIndex(idx)
        self._mode_combo.currentIndexChanged.connect(
            lambda: setattr(self.settings, "capture_mode", self._mode_combo.currentData())
        )
        tb.addWidget(self._mode_combo)

        # Delay selector
        self._delay_combo = QComboBox()
        for sec, label in ((0, "No delay"), (3, "3s delay"), (5, "5s delay"), (10, "10s delay")):
            self._delay_combo.addItem(label, sec)
        didx = self._delay_combo.findData(self.settings.capture_delay)
        if didx >= 0:
            self._delay_combo.setCurrentIndex(didx)
        self._delay_combo.currentIndexChanged.connect(
            lambda: setattr(self.settings, "capture_delay", int(self._delay_combo.currentData()))
        )
        tb.addWidget(self._delay_combo)

        tb.addSeparator()
        tb.addAction(self._act_undo)
        tb.addAction(self._act_redo)
        tb.addSeparator()

        self._btn_crop = QPushButton("Crop")
        self._btn_crop.setCheckable(True)
        self._btn_crop.clicked.connect(self._toggle_crop_mode)
        tb.addWidget(self._btn_crop)

        self._btn_ocr = QPushButton("Text Actions")
        self._btn_ocr.setToolTip("Extract text locally with Windows OCR & Quick Redact emails/phones")
        self._btn_ocr.clicked.connect(self.run_text_actions)
        tb.addWidget(self._btn_ocr)

        tb.addSeparator()

        # Zoom controls
        zoom_out_btn = QPushButton("−")
        zoom_out_btn.setFixedWidth(28)
        zoom_out_btn.setToolTip("Zoom Out")
        zoom_out_btn.clicked.connect(self.view.zoom_out)
        tb.addWidget(zoom_out_btn)

        self._zoom_combo = QComboBox()
        self._zoom_combo.setFixedWidth(92)
        for label, val in (("25%", 0.25), ("50%", 0.5), ("100%", 1.0), ("200%", 2.0), ("Fit", -1.0)):
            self._zoom_combo.addItem(label, val)
        self._zoom_combo.setCurrentIndex(2)
        self._zoom_combo.activated.connect(self._on_zoom_preset_chosen)
        tb.addWidget(self._zoom_combo)

        zoom_in_btn = QPushButton("+")
        zoom_in_btn.setFixedWidth(28)
        zoom_in_btn.setToolTip("Zoom In")
        zoom_in_btn.clicked.connect(self.view.zoom_in)
        tb.addWidget(zoom_in_btn)

        tb.addSeparator()

        self._btn_copy = QPushButton("Copy")
        self._btn_copy.setToolTip("Copy edited image to clipboard (Ctrl+C)")
        self._btn_copy.clicked.connect(self.copy_to_clipboard)
        tb.addWidget(self._btn_copy)

        self._btn_save = QPushButton("Save")
        self._btn_save.setToolTip("Save edited image (Ctrl+S)")
        self._btn_save.clicked.connect(self.save_image)
        tb.addWidget(self._btn_save)

        self._btn_proj = QPushButton("Save Project")
        self._btn_proj.setToolTip("Save editable .bstproject session")
        self._btn_proj.clicked.connect(self.save_project_dialog)
        tb.addWidget(self._btn_proj)

        tb.addSeparator()
        settings_btn = QPushButton("⚙ Settings")
        settings_btn.setToolTip("Theme, clipboard, hotkey & folder settings (Ctrl+,)")
        settings_btn.clicked.connect(self.open_settings_dialog)
        tb.addWidget(settings_btn)

    def _build_markup_toolbar(self) -> None:
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        tb = QToolBar("Markup Tools")
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        group = QActionGroup(self)
        group.setExclusive(True)

        tools = [
            ("select", "↖ Select", "Select, move, resize, or double-click text to edit (V)", "V"),
            ("text", "T Text", "Click anywhere on image to add & edit rich text (T)", "T"),
            ("pen", "✎ Pen", "Freehand pen stroke (P)", "P"),
            ("highlighter", "🖍 Highlighter", "Semi-transparent highlighter (H)", "H"),
            ("eraser", "⌫ Eraser", "Erase annotation objects without touching screenshot (E)", "E"),
            ("arrow", "↗ Arrow", "Draw arrow (hold Shift for 45° snap) (A)", "A"),
            ("line", "╱ Line", "Draw straight line (L)", "L"),
            ("rect", "▭ Rect", "Draw rectangle (R)", "R"),
            ("rounded_rect", "▢ Rounded", "Draw rounded rectangle", ""),
            ("ellipse", "◯ Ellipse", "Draw ellipse / circle (O)", "O"),
            ("stamp", "☺ Stamp", "Place emoji or symbol stamp", ""),
            ("callout", "① Callout", "Place auto-numbered callout badge", ""),
            ("redact", "█ Redact", "Draw manual black redaction box", ""),
        ]

        for tool_id, label, tip, shortcut in tools:
            act = QAction(label, self)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.setData(tool_id)
            act.triggered.connect(lambda _checked=False, tid=tool_id: self.scene.set_tool(tid))
            group.addAction(act)
            tb.addAction(act)
            self._tool_actions[tool_id] = act

            if tool_id in ("select", "eraser", "ellipse", "callout"):
                tb.addSeparator()

            if shortcut:
                sc = QShortcut(QKeySequence(shortcut), self)
                sc.activated.connect(lambda tid=tool_id: self._select_tool_if_not_typing(tid))

        self._tool_actions["select"].setChecked(True)

    def _build_status_bar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        self._dim_label = QLabel("No image")
        self._zoom_label = QLabel("100%")
        self._hotkey_label = QLabel("")
        sb.addPermanentWidget(self._dim_label)
        sb.addPermanentWidget(self._zoom_label)
        sb.addPermanentWidget(self._hotkey_label)

    def _build_tray_icon(self) -> None:
        self._tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu()
        menu.addAction("New Snip", self.start_capture)
        menu.addAction("Show Editor", self._restore_window)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_app)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _setup_global_hotkey(self) -> None:
        self._hotkey_mgr = GlobalHotkeyManager(self)
        self._hotkey_mgr.triggered.connect(self.start_capture)
        app = QApplication.instance()
        if app:
            app.installNativeEventFilter(self._hotkey_mgr.event_filter)
        self._refresh_global_hotkey()

    def _refresh_global_hotkey(self) -> None:
        active = self._hotkey_mgr.register_with_fallback(self.settings.global_hotkey)
        if active:
            self._hotkey_label.setText(f"Global Snip: {active}")
            self._tray.setToolTip(f"{APP_NAME} ({active})")
        else:
            self._hotkey_label.setText("Global Snip: unavailable")
            self._tray.setToolTip(APP_NAME)

    def apply_theme(self, theme_name: str) -> None:
        """Apply Light (White) or Dark theme across the entire app immediately."""
        spec = get_theme(theme_name)
        app = QApplication.instance()
        if app:
            app.setStyleSheet(spec.stylesheet)
        self.view.setBackgroundBrush(spec.canvas_bg)
        self._crop_bar.setStyleSheet(spec.crop_bar_style)
        self._welcome_title.setStyleSheet(
            f"font-size: 26px; font-weight: 700; color: {spec.welcome_title_color};"
        )
        self._welcome_sub.setStyleSheet(
            f"font-size: 13px; color: {spec.welcome_sub_color};"
        )

    def open_settings_dialog(self) -> None:
        old_hotkey = self.settings.global_hotkey
        dlg = SettingsDialog(self.settings, self)
        dlg.theme_changed.connect(self.apply_theme)
        if dlg.exec():
            self.apply_theme(self.settings.theme)
            if self.settings.global_hotkey != old_hotkey:
                self._refresh_global_hotkey()
            self.statusBar().showMessage(
                f"Settings saved (Theme: {self.settings.theme.title()}).", 3000
            )

    def _connect_signals(self) -> None:
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.scene.tool_changed.connect(self._on_tool_changed)
        self.scene.image_changed.connect(self._on_image_changed)
        self.scene.ocr_selection_changed.connect(self.ocr_panel.set_selected_line_indices)

        self.inspector.property_edited.connect(self.scene.apply_properties_to_selection)
        self.inspector.delete_requested.connect(self.scene.delete_selected)

        self.ocr_panel.ocr_ready.connect(self.scene.show_ocr_boxes)
        self.ocr_panel.quick_redact_requested.connect(self._on_quick_redact)
        self.ocr_panel.closed.connect(self._close_ocr_panel)

        self.view.zoom_changed.connect(self._on_zoom_changed)

    # --- Helpers ---

    def _is_typing_text(self) -> bool:
        fi = self.scene.focusItem()
        if isinstance(fi, EditableTextItem) and fi._is_editing:
            return True
        fw = QApplication.focusWidget()
        return fw is not None and fw.inherits("QLineEdit") or (fw is not None and fw.inherits("QPlainTextEdit"))

    def _select_tool_if_not_typing(self, tool_id: str) -> None:
        if not self._is_typing_text() and self.scene.has_image:
            self.scene.set_tool(tool_id)

    def _delete_selected_if_not_typing(self) -> None:
        if not self._is_typing_text():
            self.scene.delete_selected()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Delete and not self._is_typing_text():
            self.scene.delete_selected()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            if self.scene.current_tool == "crop":
                self._cancel_crop()
            elif self._is_typing_text():
                self.scene.finish_active_text_editing()
            else:
                self.scene.clearSelection()
                self.scene.set_tool("select")
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.scene.current_tool == "crop":
            self._apply_crop()
            event.accept()
            return
        super().keyPressEvent(event)

    def _update_enabled_states(self) -> None:
        has_img = self.scene.has_image
        self._stack.setCurrentWidget(self._canvas_wrapper if has_img else self._welcome)
        for act in (self._act_save, self._act_save_as, self._act_save_proj, self._act_copy, self._act_crop, self._act_ocr):
            act.setEnabled(has_img)
        for btn in (self._btn_crop, self._btn_ocr, self._btn_copy, self._btn_save, self._btn_proj):
            btn.setEnabled(has_img)
        self._share_menu.setEnabled(has_img)

    # --- Capture Workflow ---

    def start_capture(self) -> None:
        if self._capture_session is not None:
            return
        mode = self._mode_combo.currentData() or "rectangle"
        delay = int(self._delay_combo.currentData() or 0)

        self._was_visible = self.isVisible()
        self.hide()
        QApplication.processEvents()

        exclude = {int(self.winId())}
        self._capture_session = CaptureSession(exclude_hwnds=exclude)
        self._capture_session.captured.connect(self._on_captured)
        self._capture_session.cancelled.connect(self._on_capture_cancelled)
        self._capture_session.start(mode=mode, delay_seconds=delay)

    def _on_captured(self, image: QImage) -> None:
        self._capture_session = None
        if image.isNull():
            self._restore_window()
            return

        self._current_image_path = None
        self._current_project_path = None
        self._close_ocr_panel()
        self.scene.load_image(image, clear_annotations=True)
        self.scene.set_tool("select")
        self._update_enabled_states()

        if self.settings.auto_copy_on_capture:
            QGuiApplication.clipboard().setImage(image)

        self._restore_window()
        QTimer.singleShot(30, self.view.fit_if_larger)
        self.statusBar().showMessage(
            f"Captured {image.width()}×{image.height()} px — automatically copied to clipboard.", 5000
        )

    def _on_capture_cancelled(self) -> None:
        self._capture_session = None
        if getattr(self, "_was_visible", True):
            self._restore_window()
        self.statusBar().showMessage("Capture cancelled.", 2500)

    def _restore_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # --- Scene & Inspector Sync ---

    def _on_selection_changed(self) -> None:
        sel = self.scene.selected_annotation_items()
        item = sel[0] if len(sel) == 1 else None
        self.inspector.refresh(selected_item=item, active_tool=self.scene.current_tool)

    def _on_tool_changed(self, tool: str) -> None:
        if tool in self._tool_actions:
            self._tool_actions[tool].setChecked(True)
        in_crop = tool == "crop"
        self._crop_bar.setVisible(in_crop)
        self._btn_crop.setChecked(in_crop)
        sel = self.scene.selected_annotation_items()
        self.inspector.refresh(selected_item=sel[0] if len(sel) == 1 else None, active_tool=tool)

    def _on_image_changed(self) -> None:
        if self.scene.has_image:
            img = self.scene.base_image
            self._dim_label.setText(f"{img.width()} × {img.height()} px")
        else:
            self._dim_label.setText("No image")

    def _on_zoom_changed(self, pct: float) -> None:
        self._zoom_label.setText(f"{round(pct)}%")

    def _on_zoom_preset_chosen(self, index: int) -> None:
        val = self._zoom_combo.itemData(index)
        if val == -1.0:
            self.view.fit_to_window()
        elif isinstance(val, float):
            self.view.set_zoom(val)

    # --- Crop ---

    def _toggle_crop_mode(self) -> None:
        if not self.scene.has_image:
            return
        if self.scene.current_tool == "crop":
            self._cancel_crop()
        else:
            self.scene.enter_crop_mode()

    def _apply_crop(self) -> None:
        if self.scene.apply_crop():
            self.statusBar().showMessage("Image cropped (Ctrl+Z to undo).", 3500)

    def _cancel_crop(self) -> None:
        self.scene.cancel_crop()
        self.statusBar().showMessage("Crop cancelled.", 2000)

    # --- OCR & Quick Redact ---

    def run_text_actions(self) -> None:
        if not self.scene.has_image:
            return
        self._ocr_dock.setVisible(True)
        self._ocr_dock.raise_()
        self.scene.set_tool("select")
        self.ocr_panel.start_ocr(self.scene.render_flattened())

    def _on_quick_redact(self, rects) -> None:
        count = self.scene.add_quick_redactions(rects)
        self.statusBar().showMessage(f"Added {count} quick redaction box(es).", 4000)

    def _close_ocr_panel(self) -> None:
        self.scene.clear_ocr_boxes()
        self._ocr_dock.setVisible(False)

    # --- Clipboard, Save, Open, Share ---

    def copy_to_clipboard(self) -> None:
        if not self.scene.has_image:
            return
        flat = self.scene.render_flattened()
        QGuiApplication.clipboard().setImage(flat)
        self.statusBar().showMessage("Edited image copied to clipboard.", 3000)

    def paste_image_from_clipboard(self) -> None:
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage("Clipboard does not contain an image.", 3000)
            return
        self._current_image_path = None
        self._current_project_path = None
        self._close_ocr_panel()
        self.scene.load_image(img, clear_annotations=True)
        self._update_enabled_states()
        QTimer.singleShot(30, self.view.fit_if_larger)
        self.statusBar().showMessage(f"Pasted {img.width()}×{img.height()} px image from clipboard.", 3000)

    def _default_filename(self, ext: str = ".png") -> str:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        return f"Screenshot_{stamp}{ext}"

    def save_image(self) -> None:
        if not self.scene.has_image:
            return
        if self._current_image_path:
            try:
                export_image(self._current_image_path, self.scene.render_flattened())
                self.statusBar().showMessage(f"Saved {self._current_image_path}", 4000)
                return
            except Exception as exc:
                QMessageBox.warning(self, "Save Failed", str(exc))
                return
        self.save_image_as()

    def save_image_as(self) -> None:
        if not self.scene.has_image:
            return
        initial = str(Path(self.settings.last_save_dir) / self._default_filename(".png"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Image As",
            initial,
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg);;BMP Image (*.bmp);;WebP Image (*.webp)",
        )
        if not path:
            return
        try:
            export_image(path, self.scene.render_flattened())
            self._current_image_path = path
            self.settings.last_save_dir = str(Path(path).parent)
            self.statusBar().showMessage(f"Saved {path}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "Save Failed", str(exc))

    def save_project_dialog(self) -> None:
        if not self.scene.has_image:
            return
        initial = self._current_project_path or str(
            Path(self.settings.last_project_dir) / self._default_filename(PROJECT_EXTENSION)
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Editable Project",
            initial,
            f"Better Snipping Tool Project (*{PROJECT_EXTENSION})",
        )
        if not path:
            return
        if not path.lower().endswith(PROJECT_EXTENSION):
            path += PROJECT_EXTENSION
        try:
            self.scene.finish_active_text_editing()
            save_project(path, self.scene.base_image, self.scene.serialize_annotations())
            self._current_project_path = path
            self.settings.last_project_dir = str(Path(path).parent)
            self.setWindowTitle(f"{Path(path).name} — {APP_NAME}")
            self.statusBar().showMessage(f"Saved editable project: {path}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "Save Project Failed", str(exc))

    def open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Image or Project",
            self.settings.last_save_dir,
            f"All Supported (*{PROJECT_EXTENSION} *.png *.jpg *.jpeg *.bmp *.webp);;"
            f"Better Snipping Tool Project (*{PROJECT_EXTENSION});;"
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> None:
        p = Path(path)
        if not p.exists():
            return
        try:
            self._close_ocr_panel()
            if p.suffix.lower() == PROJECT_EXTENSION:
                base_img, annotations = load_project(str(p))
                self.scene.load_image(base_img, clear_annotations=True)
                self.scene.deserialize_annotations(annotations)
                self._current_project_path = str(p)
                self._current_image_path = None
                self.settings.last_project_dir = str(p.parent)
                self.setWindowTitle(f"{p.name} — {APP_NAME}")
                self.statusBar().showMessage(
                    f"Opened project {p.name} ({len(annotations)} editable object(s)).", 4000
                )
            else:
                img = QImage(str(p))
                if img.isNull():
                    raise ValueError("Unsupported or corrupted image file.")
                self.scene.load_image(img, clear_annotations=True)
                self._current_image_path = str(p)
                self._current_project_path = None
                self.settings.last_save_dir = str(p.parent)
                self.setWindowTitle(f"{p.name} — {APP_NAME}")
                self.statusBar().showMessage(f"Opened {p.name}", 4000)
            self._update_enabled_states()
            QTimer.singleShot(30, self.view.fit_if_larger)
        except Exception as exc:
            QMessageBox.warning(self, "Open Failed", str(exc))

    def share_open_in_default_app(self) -> None:
        if not self.scene.has_image:
            return
        tmp = os.path.join(tempfile.gettempdir(), self._default_filename(".png"))
        export_image(tmp, self.scene.render_flattened())
        QDesktopServices.openUrl(QUrl.fromLocalFile(tmp))

    def share_copy_path(self) -> None:
        target = self._current_image_path or self._current_project_path
        if not target:
            self.save_image_as()
            target = self._current_image_path
        if target:
            QGuiApplication.clipboard().setText(target)
            self.statusBar().showMessage(f"Copied path: {target}", 3000)

    # --- Drag & Drop ---

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local:
                self.open_path(local)

    # --- Tray & Lifecycle ---

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_window()

    def closeEvent(self, event) -> None:
        if self._quitting:
            self._hotkey_mgr.unregister()
            self._tray.hide()
            event.accept()
            return
        # Cleanly quit on window close (use tray "New Snip" whenever running)
        self._hotkey_mgr.unregister()
        self._tray.hide()
        event.accept()

    def quit_app(self) -> None:
        self._quitting = True
        self.close()
        QApplication.quit()
