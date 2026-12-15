"""Application settings and tool style defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSettings


@dataclass
class ToolDefaults:
    """Default visual properties for annotation tools."""

    # Pen
    pen_color: str = "#FF2D55"
    pen_width: float = 3.0

    # Highlighter
    highlighter_color: str = "#FFE600"
    highlighter_width: float = 18.0
    highlighter_opacity: float = 0.42

    # Shapes & Arrows
    shape_stroke_color: str = "#FF3B30"
    shape_fill_color: str = "transparent"
    shape_stroke_width: float = 3.0

    # Text
    text_font_family: str = "Segoe UI"
    text_font_size: int = 18
    text_color: str = "#FF2D55"
    text_bold: bool = False
    text_italic: bool = False
    text_underline: bool = False
    text_alignment: str = "left"  # left, center, right
    text_outline_enabled: bool = False
    text_outline_color: str = "#FFFFFF"
    text_outline_width: float = 2.0
    text_shadow_enabled: bool = False
    text_bg_color: str = "transparent"

    # Stamp
    stamp_symbol: str = "✅"
    stamp_size: int = 36
    stamp_color: str = "#FF3B30"
    callout_next_number: int = 1

    # Redaction
    redaction_color: str = "#000000"


class AppSettings:
    """Persistent application settings backed by QSettings."""

    def __init__(self) -> None:
        self._qs = QSettings("BetterSnippingTool", "BetterSnippingTool")
        self.tool_defaults = ToolDefaults()

    @property
    def last_save_dir(self) -> str:
        default = str(Path.home() / "Pictures")
        if not os.path.isdir(default):
            default = str(Path.home())
        val = str(self._qs.value("paths/last_save_dir", default))
        return val if os.path.isdir(val) else default

    @last_save_dir.setter
    def last_save_dir(self, path: str) -> None:
        if path and os.path.isdir(path):
            self._qs.setValue("paths/last_save_dir", path)

    @property
    def last_project_dir(self) -> str:
        default = self.last_save_dir
        val = str(self._qs.value("paths/last_project_dir", default))
        return val if os.path.isdir(val) else default

    @last_project_dir.setter
    def last_project_dir(self, path: str) -> None:
        if path and os.path.isdir(path):
            self._qs.setValue("paths/last_project_dir", path)

    @property
    def capture_mode(self) -> str:
        return str(self._qs.value("capture/mode", "rectangle"))

    @capture_mode.setter
    def capture_mode(self, mode: str) -> None:
        self._qs.setValue("capture/mode", mode)

    @property
    def capture_delay(self) -> int:
        try:
            return int(self._qs.value("capture/delay", 0))
        except (TypeError, ValueError):
            return 0

    @capture_delay.setter
    def capture_delay(self, seconds: int) -> None:
        self._qs.setValue("capture/delay", int(seconds))

    @property
    def auto_copy_on_capture(self) -> bool:
        val = self._qs.value("capture/auto_copy", True)
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes")
        return bool(val)

    @auto_copy_on_capture.setter
    def auto_copy_on_capture(self, enabled: bool) -> None:
        self._qs.setValue("capture/auto_copy", bool(enabled))

    @property
    def global_hotkey(self) -> str:
        return str(self._qs.value("hotkeys/capture", "Win+Shift+S"))

    @global_hotkey.setter
    def global_hotkey(self, combo: str) -> None:
        self._qs.setValue("hotkeys/capture", combo)

    @property
    def theme(self) -> str:
        val = str(self._qs.value("appearance/theme", "light")).lower()
        return val if val in ("light", "dark") else "light"

    @theme.setter
    def theme(self, name: str) -> None:
        if name.lower() in ("light", "dark"):
            self._qs.setValue("appearance/theme", name.lower())
