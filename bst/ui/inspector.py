"""Object Inspector & Tool Properties panel for live non-destructive editing."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QFontComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from bst.editor.items import EditableTextItem, ShapeItem, StampItem, StrokeItem
from bst.models.settings import ToolDefaults

QUICK_SWATCHES = [
    "#FF2D55",
    "#FF3B30",
    "#FF9500",
    "#FFE600",
    "#34C759",
    "#00C7BE",
    "#007AFF",
    "#AF52DE",
    "#FFFFFF",
    "#000000",
]

STAMP_PRESETS = ["✅", "❌", "⚠️", "⭐", "👉", "🔥", "💡", "❓", "📌", "🔒", "✔️", "❗"]


class ColorButton(QPushButton):
    """Compact color swatch button that opens QColorDialog."""

    color_changed = Signal(str)

    def __init__(self, color: str = "#FF2D55", allow_transparent: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._color = color
        self._allow_transparent = allow_transparent
        self.setFixedHeight(26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick)
        self._refresh()

    @property
    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = color
        self._refresh()

    def _refresh(self) -> None:
        if not self._color or self._color.lower() == "transparent":
            self.setText("None")
            self.setStyleSheet("")
        else:
            self.setText("")
            self.setStyleSheet(
                f"QPushButton {{ background: {self._color}; border: 1px solid #888; border-radius: 5px; }}"
            )

    def _pick(self) -> None:
        initial = QColor(self._color) if self._color and self._color != "transparent" else QColor("#FF2D55")
        opts = QColorDialog.ColorDialogOption.ShowAlphaChannel if self._allow_transparent else QColorDialog.ColorDialogOption(0)
        chosen = QColorDialog.getColor(initial, self, "Choose Color", opts)
        if chosen.isValid():
            if chosen.alpha() == 0:
                val = "transparent"
            elif chosen.alpha() < 255:
                val = chosen.name(QColor.NameFormat.HexArgb)
            else:
                val = chosen.name(QColor.NameFormat.HexRgb)
            self.set_color(val)
            self.color_changed.emit(val)


class _StrokePresetButton(QPushButton):
    """Graphical button rendering an actual scaled dot or bar for stroke width."""

    def __init__(
        self,
        width_px: float,
        color: str,
        mode: str = "dot",  # "dot", "highlighter", "line"
        opacity: float = 1.0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._width_px = float(width_px)
        self._color = color
        self._mode = mode
        self._opacity = float(opacity)
        self.setCheckable(True)
        self.setFixedSize(40, 34)
        self.setToolTip(f"{int(width_px)} px")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_visual(self, color: str, opacity: float = 1.0) -> None:
        self._color = color
        self._opacity = float(opacity)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor(self._color) if self._color and self._color != "transparent" else QColor("#FF2D55")
        if self._mode == "highlighter":
            col.setAlphaF(max(0.2, min(0.85, self._opacity)))

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._mode == "dot":
            dia = max(3.0, min(22.0, self._width_px * 1.15))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(cx, cy), dia / 2.0, dia / 2.0)
        elif self._mode == "highlighter":
            h = max(4.0, min(20.0, self._width_px * 0.45))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(7, cy - h / 2.0, self.width() - 14, h), 2, 2)
        else:
            lw = max(1.5, min(14.0, self._width_px))
            p.setPen(QPen(col, lw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(8, cy), QPointF(self.width() - 8, cy))
        p.end()


class _StrokePreviewWidget(QWidget):
    """Live curved stroke preview showing exact color, width, and opacity."""

    def __init__(self, width_px: float, color: str, is_highlighter: bool = False, opacity: float = 1.0, parent=None) -> None:
        super().__init__(parent)
        self._width_px = float(width_px)
        self._color = color
        self._is_highlighter = is_highlighter
        self._opacity = float(opacity)
        self.setFixedHeight(44)

    def set_visual(self, width_px: float, color: str, opacity: float = 1.0) -> None:
        self._width_px = float(width_px)
        self._color = color
        self._opacity = float(opacity)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(130, 130, 145, 70), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)

        col = QColor(self._color) if self._color and self._color != "transparent" else QColor("#FF2D55")
        if self._is_highlighter:
            col.setAlphaF(max(0.15, min(0.9, self._opacity)))
            cap = Qt.PenCapStyle.FlatCap
        else:
            cap = Qt.PenCapStyle.RoundCap

        draw_w = max(1.0, min(32.0, self._width_px))
        p.setPen(QPen(col, draw_w, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin))

        w = self.width()
        h = self.height()
        path = QPainterPath()
        path.moveTo(16, h * 0.58)
        path.cubicTo(w * 0.35, h * 0.18, w * 0.65, h * 0.88, w - 16, h * 0.42)
        p.drawPath(path)
        p.end()


class StrokeWidthPicker(QWidget):
    """Graphical stroke-width selector with visual presets, live curve preview, and slider."""

    width_changed = Signal(float)

    def __init__(
        self,
        initial_width: float,
        color: str,
        presets: tuple[int, ...],
        mode: str = "dot",
        min_w: int = 1,
        max_w: int = 60,
        opacity: float = 1.0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._color = color
        self._opacity = float(opacity)
        self._mode = mode
        self._buttons: list[tuple[int, _StrokePresetButton]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Row of visual thickness buttons
        row = QHBoxLayout()
        row.setSpacing(4)
        for val in presets:
            btn = _StrokePresetButton(val, color, mode=mode, opacity=opacity)
            btn.clicked.connect(lambda _=False, v=val: self._select_width(float(v), emit=True))
            self._buttons.append((val, btn))
            row.addWidget(btn)
        layout.addLayout(row)

        # Live stroke preview
        self._preview = _StrokePreviewWidget(
            initial_width, color, is_highlighter=(mode == "highlighter"), opacity=opacity
        )
        layout.addWidget(self._preview)

        # Fine-tune slider + compact px readout
        fine_row = QHBoxLayout()
        fine_row.setSpacing(6)
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(min_w, max_w)
        self._slider.setValue(int(round(initial_width)))
        self._slider.valueChanged.connect(lambda v: self._select_width(float(v), emit=True))
        fine_row.addWidget(self._slider, 1)

        self._spin = QSpinBox()
        self._spin.setRange(min_w, max_w)
        self._spin.setValue(int(round(initial_width)))
        self._spin.setSuffix(" px")
        self._spin.setFixedWidth(74)
        self._spin.valueChanged.connect(lambda v: self._select_width(float(v), emit=True))
        fine_row.addWidget(self._spin)
        layout.addLayout(fine_row)

        self._select_width(float(initial_width), emit=False)

    def set_visual(self, color: Optional[str] = None, opacity: Optional[float] = None) -> None:
        if color is not None:
            self._color = color
        if opacity is not None:
            self._opacity = float(opacity)
        for _val, btn in self._buttons:
            btn.set_visual(self._color, self._opacity)
        self._preview.set_visual(float(self._spin.value()), self._color, self._opacity)

    def _select_width(self, width_px: float, emit: bool) -> None:
        iv = int(round(width_px))
        self._slider.blockSignals(True)
        self._spin.blockSignals(True)
        self._slider.setValue(iv)
        self._spin.setValue(iv)
        self._slider.blockSignals(False)
        self._spin.blockSignals(False)

        for val, btn in self._buttons:
            btn.blockSignals(True)
            btn.setChecked(val == iv)
            btn.blockSignals(False)

        self._preview.set_visual(width_px, self._color, self._opacity)
        if emit:
            self.width_changed.emit(float(width_px))


class InspectorPanel(QWidget):
    """Context-sensitive Object Inspector for selected items or active tool defaults."""

    property_edited = Signal(dict, str)  # props_dict, undo_description
    delete_requested = Signal()

    def __init__(self, tool_defaults: ToolDefaults, parent=None) -> None:
        super().__init__(parent)
        self._defaults = tool_defaults
        self._current_item = None
        self._current_tool = "select"
        self._updating_ui = False

        self.setMinimumWidth(250)
        self.setMaximumWidth(310)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(12, 12, 12, 12)
        self._layout.setSpacing(10)
        scroll.setWidget(self._container)

        self._title = QLabel("Inspector")
        self._title.setProperty("role", "title")
        self._layout.addWidget(self._title)

        self._body = QWidget()
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(10)
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)

        self.refresh(selected_item=None, active_tool="select")

    def _clear_body(self) -> None:
        while self._body_layout.count():
            child = self._body_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    def refresh(self, selected_item=None, active_tool: str = "select") -> None:
        """Rebuild inspector controls for the selected object or active tool."""
        self._current_item = selected_item
        self._current_tool = active_tool
        self._updating_ui = True
        self._clear_body()

        if selected_item is not None:
            props = selected_item.get_properties()
            itype = props.get("item_type", "")
            self._title.setText(f"Selected: {itype.replace('_', ' ').title()}")
            self._build_for_kind(itype, props, is_selection=True)
        else:
            if active_tool == "select":
                self._title.setText("Inspector")
                hint = QLabel(
                    "Select any object on the canvas to edit its properties live, "
                    "or pick a markup tool to configure its defaults.\n\n"
                    "Tip: Double-click any text object at any time to re-edit it."
                )
                hint.setWordWrap(True)
                hint.setProperty("role", "muted")
                self._body_layout.addWidget(hint)
            elif active_tool == "crop":
                self._title.setText("Crop Mode")
                hint = QLabel("Drag the handles on the canvas to adjust the crop region, then click Apply Crop or press Enter.")
                hint.setWordWrap(True)
                hint.setProperty("role", "muted")
                self._body_layout.addWidget(hint)
            elif active_tool == "eraser":
                self._title.setText("Annotation Eraser")
                hint = QLabel("Click or drag across strokes, shapes, text, or stamps to erase them. Your screenshot pixels are never erased.")
                hint.setWordWrap(True)
                hint.setProperty("role", "muted")
                self._body_layout.addWidget(hint)
            else:
                self._title.setText(f"Tool: {active_tool.replace('_', ' ').title()}")
                self._build_for_kind(active_tool, self._defaults_dict_for(active_tool), is_selection=False)

        self._updating_ui = False

    def _defaults_dict_for(self, tool: str) -> Dict[str, Any]:
        d = self._defaults
        if tool == "pen":
            return {"color": d.pen_color, "width": d.pen_width, "opacity": 1.0}
        if tool == "highlighter":
            return {"color": d.highlighter_color, "width": d.highlighter_width, "opacity": d.highlighter_opacity}
        if tool in ("rect", "rounded_rect", "ellipse", "line", "arrow"):
            return {
                "stroke_color": d.shape_stroke_color,
                "fill_color": d.shape_fill_color,
                "stroke_width": d.shape_stroke_width,
            }
        if tool in ("redact", "redaction"):
            return {"fill_color": d.redaction_color}
        if tool == "text":
            return {
                "font_family": d.text_font_family,
                "font_size": d.text_font_size,
                "color": d.text_color,
                "bold": d.text_bold,
                "italic": d.text_italic,
                "underline": d.text_underline,
                "alignment": d.text_alignment,
                "outline_enabled": d.text_outline_enabled,
                "outline_color": d.text_outline_color,
                "outline_width": d.text_outline_width,
                "shadow_enabled": d.text_shadow_enabled,
                "bg_color": d.text_bg_color,
            }
        if tool in ("stamp", "callout"):
            return {
                "symbol": d.stamp_symbol,
                "size": d.stamp_size,
                "callout_number": d.callout_next_number,
                "color": d.stamp_color,
            }
        return {}

    def _emit_change(self, props: Dict[str, Any], desc: str) -> None:
        if self._updating_ui:
            return
        # Always update defaults too for convenience
        self._sync_defaults(props)
        if self._current_item is not None:
            self.property_edited.emit(props, desc)

    def _sync_defaults(self, props: Dict[str, Any]) -> None:
        d = self._defaults
        kind = self._current_item.item_type if self._current_item is not None else self._current_tool
        if kind == "pen":
            if "color" in props:
                d.pen_color = props["color"]
            if "width" in props:
                d.pen_width = float(props["width"])
        elif kind == "highlighter":
            if "color" in props:
                d.highlighter_color = props["color"]
            if "width" in props:
                d.highlighter_width = float(props["width"])
            if "opacity" in props:
                d.highlighter_opacity = float(props["opacity"])
        elif kind in ("rect", "rounded_rect", "ellipse", "line", "arrow"):
            if "stroke_color" in props:
                d.shape_stroke_color = props["stroke_color"]
            if "fill_color" in props:
                d.shape_fill_color = props["fill_color"]
            if "stroke_width" in props:
                d.shape_stroke_width = float(props["stroke_width"])
        elif kind in ("redact", "redaction"):
            if "fill_color" in props:
                d.redaction_color = props["fill_color"]
        elif kind == "text":
            for key, attr in (
                ("font_family", "text_font_family"),
                ("font_size", "text_font_size"),
                ("color", "text_color"),
                ("bold", "text_bold"),
                ("italic", "text_italic"),
                ("underline", "text_underline"),
                ("alignment", "text_alignment"),
                ("outline_enabled", "text_outline_enabled"),
                ("outline_color", "text_outline_color"),
                ("outline_width", "text_outline_width"),
                ("shadow_enabled", "text_shadow_enabled"),
                ("bg_color", "text_bg_color"),
            ):
                if key in props:
                    setattr(d, attr, props[key])
        elif kind in ("stamp", "callout"):
            if "symbol" in props:
                d.stamp_symbol = props["symbol"]
            if "size" in props:
                d.stamp_size = int(props["size"])
            if "color" in props:
                d.stamp_color = props["color"]
            if "callout_number" in props and self._current_item is None:
                d.callout_next_number = int(props["callout_number"])

    def _add_swatches(self, on_pick: Callable[[str], None]) -> None:
        grid = QGridLayout()
        grid.setSpacing(4)
        for idx, hex_col in enumerate(QUICK_SWATCHES):
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: {hex_col}; border: 1px solid #666; border-radius: 4px; }}"
                f"QPushButton:hover {{ border: 2px solid #FFFFFF; }}"
            )
            btn.clicked.connect(lambda _=False, c=hex_col: on_pick(c))
            grid.addWidget(btn, idx // 5, idx % 5)
        w = QWidget()
        w.setLayout(grid)
        self._body_layout.addWidget(w)

    def _add_label(self, text: str) -> None:
        lbl = QLabel(text)
        lbl.setProperty("role", "section")
        self._body_layout.addWidget(lbl)

    def _build_for_kind(self, kind: str, props: Dict[str, Any], is_selection: bool) -> None:
        if kind in ("pen", "highlighter"):
            cur_color = props.get("color", "#FF2D55")
            cur_width = float(props.get("width", 18.0 if kind == "highlighter" else 3.0))
            cur_opacity = float(props.get("opacity", 0.42 if kind == "highlighter" else 1.0))

            self._add_label("Thickness")
            picker = StrokeWidthPicker(
                initial_width=cur_width,
                color=cur_color,
                presets=(10, 16, 24, 34, 46) if kind == "highlighter" else (2, 4, 7, 12, 20),
                mode="highlighter" if kind == "highlighter" else "dot",
                min_w=4 if kind == "highlighter" else 1,
                max_w=60,
                opacity=cur_opacity,
            )
            picker.width_changed.connect(lambda v: self._emit_change({"width": float(v)}, "Change Stroke Width"))
            self._body_layout.addWidget(picker)

            self._add_label("Color")
            col_btn = ColorButton(cur_color)

            def _on_color(c: str) -> None:
                picker.set_visual(color=c)
                self._emit_change({"color": c}, "Change Stroke Color")

            col_btn.color_changed.connect(_on_color)
            self._body_layout.addWidget(col_btn)
            self._add_swatches(lambda c: (col_btn.set_color(c), _on_color(c)))

            if kind == "highlighter":
                self._add_label("Opacity")
                op_slider = QSlider(Qt.Orientation.Horizontal)
                op_slider.setRange(15, 85)
                op_slider.setValue(int(cur_opacity * 100))

                def _on_opacity(v: int) -> None:
                    op = v / 100.0
                    picker.set_visual(opacity=op)
                    self._emit_change({"opacity": op}, "Change Highlighter Opacity")

                op_slider.valueChanged.connect(_on_opacity)
                self._body_layout.addWidget(op_slider)

        elif kind in ("rect", "rounded_rect", "ellipse", "line", "arrow"):
            cur_sc = props.get("stroke_color", "#FF3B30")
            cur_sw = float(props.get("stroke_width", 3.0))

            self._add_label("Stroke Thickness")
            picker = StrokeWidthPicker(
                initial_width=cur_sw,
                color=cur_sc,
                presets=(2, 4, 6, 10, 16),
                mode="line",
                min_w=1,
                max_w=30,
            )
            picker.width_changed.connect(lambda v: self._emit_change({"stroke_width": float(v)}, "Change Stroke Width"))
            self._body_layout.addWidget(picker)

            self._add_label("Stroke Color")
            sc_btn = ColorButton(cur_sc)

            def _on_sc(c: str) -> None:
                picker.set_visual(color=c)
                self._emit_change({"stroke_color": c}, "Change Stroke Color")

            sc_btn.color_changed.connect(_on_sc)
            self._body_layout.addWidget(sc_btn)
            self._add_swatches(lambda c: (sc_btn.set_color(c), _on_sc(c)))

            if kind not in ("line", "arrow"):
                self._add_label("Fill Color")
                fill_row = QHBoxLayout()
                fc_btn = ColorButton(props.get("fill_color", "transparent"), allow_transparent=True)
                fc_btn.color_changed.connect(lambda c: self._emit_change({"fill_color": c}, "Change Fill Color"))
                fill_row.addWidget(fc_btn, 1)
                no_fill = QPushButton("None")
                no_fill.clicked.connect(lambda: (fc_btn.set_color("transparent"), self._emit_change({"fill_color": "transparent"}, "Clear Fill")))
                fill_row.addWidget(no_fill)
                fw = QWidget()
                fw.setLayout(fill_row)
                self._body_layout.addWidget(fw)

        elif kind in ("redact", "redaction"):
            self._add_label("Redaction Color")
            rc_btn = ColorButton(props.get("fill_color", "#000000"))
            rc_btn.color_changed.connect(lambda c: self._emit_change({"fill_color": c}, "Change Redaction Color"))
            self._body_layout.addWidget(rc_btn)
            note = QLabel("Redaction boxes permanently cover underlying pixels when exported or copied.")
            note.setWordWrap(True)
            note.setProperty("role", "muted")
            self._body_layout.addWidget(note)

        elif kind == "text":
            self._add_label("Font Family")
            font_cb = QFontComboBox()
            font_cb.setCurrentFont(QFont(props.get("font_family", "Segoe UI")))
            font_cb.currentFontChanged.connect(
                lambda f: self._emit_change({"font_family": f.family()}, "Change Font")
            )
            self._body_layout.addWidget(font_cb)

            size_row = QHBoxLayout()
            size_lbl = QLabel("Size")
            size_lbl.setProperty("role", "section")
            size_row.addWidget(size_lbl)
            size_spin = QSpinBox()
            size_spin.setRange(6, 144)
            size_spin.setValue(int(props.get("font_size", 18)))
            size_spin.setSuffix(" pt")
            size_spin.valueChanged.connect(lambda v: self._emit_change({"font_size": int(v)}, "Change Font Size"))
            size_row.addWidget(size_spin, 1)
            sw = QWidget()
            sw.setLayout(size_row)
            self._body_layout.addWidget(sw)

            # Bold / Italic / Underline
            style_row = QHBoxLayout()
            for key, label, desc in (
                ("bold", "B", "Toggle Bold"),
                ("italic", "I", "Toggle Italic"),
                ("underline", "U", "Toggle Underline"),
            ):
                b = QPushButton(label)
                b.setCheckable(True)
                b.setChecked(bool(props.get(key, False)))
                b.setFixedHeight(28)
                if key == "bold":
                    b.setStyleSheet("font-weight: bold;")
                elif key == "italic":
                    b.setStyleSheet("font-style: italic;")
                elif key == "underline":
                    b.setStyleSheet("text-decoration: underline;")
                b.toggled.connect(lambda val, k=key, d=desc: self._emit_change({k: val}, d))
                style_row.addWidget(b)
            stw = QWidget()
            stw.setLayout(style_row)
            self._body_layout.addWidget(stw)

            # Alignment
            self._add_label("Alignment")
            align_row = QHBoxLayout()
            cur_align = props.get("alignment", "left")
            align_btns = {}
            for aid, label in (("left", "Left"), ("center", "Center"), ("right", "Right")):
                ab = QPushButton(label)
                ab.setCheckable(True)
                ab.setChecked(cur_align == aid)
                ab.setFixedHeight(26)
                align_btns[aid] = ab
                align_row.addWidget(ab)

            def _set_align(target_id: str) -> None:
                for k, btn in align_btns.items():
                    btn.blockSignals(True)
                    btn.setChecked(k == target_id)
                    btn.blockSignals(False)
                self._emit_change({"alignment": target_id}, "Change Text Alignment")

            for aid, ab in align_btns.items():
                ab.clicked.connect(lambda _=False, a=aid: _set_align(a))
            aw = QWidget()
            aw.setLayout(align_row)
            self._body_layout.addWidget(aw)

            # Text Color
            self._add_label("Text Color")
            tc_btn = ColorButton(props.get("color", "#FF2D55"))
            tc_btn.color_changed.connect(lambda c: self._emit_change({"color": c}, "Change Text Color"))
            self._body_layout.addWidget(tc_btn)
            self._add_swatches(lambda c: (tc_btn.set_color(c), self._emit_change({"color": c}, "Change Text Color")))

            # Background fill
            self._add_label("Background Box")
            bg_row = QHBoxLayout()
            bg_btn = ColorButton(props.get("bg_color", "transparent"), allow_transparent=True)
            bg_btn.color_changed.connect(lambda c: self._emit_change({"bg_color": c}, "Change Text Background"))
            bg_row.addWidget(bg_btn, 1)
            no_bg = QPushButton("None")
            no_bg.clicked.connect(lambda: (bg_btn.set_color("transparent"), self._emit_change({"bg_color": "transparent"}, "Clear Text Background")))
            bg_row.addWidget(no_bg)
            bgw = QWidget()
            bgw.setLayout(bg_row)
            self._body_layout.addWidget(bgw)

            # Outline & Drop shadow
            outline_cb = QCheckBox("Text Outline")
            outline_cb.setChecked(bool(props.get("outline_enabled", False)))
            outline_cb.toggled.connect(lambda v: self._emit_change({"outline_enabled": v}, "Toggle Text Outline"))
            self._body_layout.addWidget(outline_cb)

            out_row = QHBoxLayout()
            oc_btn = ColorButton(props.get("outline_color", "#FFFFFF"))
            oc_btn.color_changed.connect(lambda c: self._emit_change({"outline_color": c}, "Change Outline Color"))
            out_row.addWidget(oc_btn, 1)
            ow_spin = QSpinBox()
            ow_spin.setRange(1, 8)
            ow_spin.setValue(int(props.get("outline_width", 2)))
            ow_spin.setSuffix(" px")
            ow_spin.valueChanged.connect(lambda v: self._emit_change({"outline_width": float(v)}, "Change Outline Width"))
            out_row.addWidget(ow_spin)
            ow_w = QWidget()
            ow_w.setLayout(out_row)
            self._body_layout.addWidget(ow_w)

            shadow_cb = QCheckBox("Drop Shadow")
            shadow_cb.setChecked(bool(props.get("shadow_enabled", False)))
            shadow_cb.toggled.connect(lambda v: self._emit_change({"shadow_enabled": v}, "Toggle Drop Shadow"))
            self._body_layout.addWidget(shadow_cb)

        elif kind in ("stamp", "callout"):
            if kind == "stamp":
                self._add_label("Emoji / Symbol")
                grid = QGridLayout()
                grid.setSpacing(4)
                sym_edit = QLineEdit(props.get("symbol", "✅"))
                for idx, sym in enumerate(STAMP_PRESETS):
                    sb = QPushButton(sym)
                    sb.setFixedSize(34, 30)
                    sb.setCursor(Qt.CursorShape.PointingHandCursor)
                    sb.clicked.connect(
                        lambda _=False, s=sym: (sym_edit.setText(s), self._emit_change({"symbol": s}, "Change Stamp Symbol"))
                    )
                    grid.addWidget(sb, idx // 4, idx % 4)
                gw = QWidget()
                gw.setLayout(grid)
                self._body_layout.addWidget(gw)

                sym_edit.textChanged.connect(lambda s: self._emit_change({"symbol": s}, "Change Stamp Symbol"))
                self._body_layout.addWidget(sym_edit)
            else:
                self._add_label("Callout Number")
                num_row = QHBoxLayout()
                num_spin = QSpinBox()
                num_spin.setRange(1, 999)
                num_spin.setValue(int(props.get("callout_number", 1)))
                num_spin.valueChanged.connect(
                    lambda v: self._emit_change({"callout_number": int(v)}, "Change Callout Number")
                )
                num_row.addWidget(num_spin, 1)
                if not is_selection:
                    reset_btn = QPushButton("Reset to 1")
                    reset_btn.clicked.connect(lambda: num_spin.setValue(1))
                    num_row.addWidget(reset_btn)
                nw = QWidget()
                nw.setLayout(num_row)
                self._body_layout.addWidget(nw)

                self._add_label("Badge Color")
                cc_btn = ColorButton(props.get("color", "#FF3B30"))
                cc_btn.color_changed.connect(lambda c: self._emit_change({"color": c}, "Change Callout Color"))
                self._body_layout.addWidget(cc_btn)
                self._add_swatches(lambda c: (cc_btn.set_color(c), self._emit_change({"color": c}, "Change Callout Color")))

            self._add_label("Size")
            sz_spin = QSpinBox()
            sz_spin.setRange(16, 128)
            sz_spin.setValue(int(props.get("size", 36)))
            sz_spin.setSuffix(" px")
            sz_spin.valueChanged.connect(lambda v: self._emit_change({"size": int(v)}, "Change Stamp Size"))
            self._body_layout.addWidget(sz_spin)

        if is_selection:
            del_btn = QPushButton("Delete Selected (Del)")
            del_btn.setStyleSheet(
                "QPushButton { background: #8B2635; color: #FFFFFF; border-radius: 6px; padding: 6px; font-weight: 600; }"
                "QPushButton:hover { background: #A82E40; }"
            )
            del_btn.clicked.connect(self.delete_requested.emit)
            self._body_layout.addWidget(del_btn)
