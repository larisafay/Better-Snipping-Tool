"""Light (White) and Dark Fluent-inspired themes for Better-Snipping-Tool."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor

_ASSETS = (Path(__file__).resolve().parent.parent.parent / "assets").as_posix()
_UP_DARK = f"{_ASSETS}/arrow_up_dark.svg"
_DOWN_DARK = f"{_ASSETS}/arrow_down_dark.svg"
_UP_LIGHT = f"{_ASSETS}/arrow_up_light.svg"
_DOWN_LIGHT = f"{_ASSETS}/arrow_down_light.svg"


@dataclass(frozen=True)
class ThemeSpec:
    name: str
    stylesheet: str
    canvas_bg: QColor
    crop_bar_style: str
    welcome_title_color: str
    welcome_sub_color: str


LIGHT_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #FFFFFF;
    color: #1C1C1E;
    font-family: 'Segoe UI', sans-serif;
    font-size: 12px;
}
QLabel[role="title"] {
    font-size: 14px;
    font-weight: 600;
    color: #111114;
}
QLabel[role="section"] {
    color: #3A3A44;
    font-size: 11px;
    font-weight: 600;
}
QLabel[role="muted"] {
    color: #5C5C66;
    font-size: 12px;
}
QMenuBar {
    background-color: #F5F5F7;
    color: #1C1C1E;
    border-bottom: 1px solid #DCDCE2;
    padding: 2px 4px;
}
QMenuBar::item:selected {
    background-color: #E4E4EC;
    border-radius: 4px;
}
QMenu {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #D0D0D8;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 14px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #0078D4;
    color: #FFFFFF;
}
QToolBar {
    background-color: #F7F7FA;
    border-bottom: 1px solid #DCDCE2;
    spacing: 4px;
    padding: 4px 8px;
}
QToolButton, QPushButton {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #CFD0D8;
    border-radius: 6px;
    padding: 5px 10px;
}
QToolButton:hover, QPushButton:hover {
    background-color: #EFEFF4;
    border-color: #B4B6C2;
}
QToolButton:checked, QPushButton:checked {
    background-color: #0078D4;
    border-color: #0066B8;
    color: #FFFFFF;
    font-weight: 600;
}
QToolButton:disabled, QPushButton:disabled {
    color: #9A9AA4;
    background-color: #F5F5F7;
    border-color: #E2E2E8;
}
QComboBox, QSpinBox, QLineEdit, QFontComboBox, QPlainTextEdit {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #C8CAD4;
    border-radius: 5px;
    padding: 4px 8px;
}
QSpinBox {
    padding-right: 22px;
}
QSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid #D4D6DE;
    border-bottom: 1px solid #D4D6DE;
    border-top-right-radius: 4px;
    background-color: #F4F5F8;
}
QSpinBox::up-button:hover {
    background-color: #E4E6EE;
}
QSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid #D4D6DE;
    border-bottom-right-radius: 4px;
    background-color: #F4F5F8;
}
QSpinBox::down-button:hover {
    background-color: #E4E6EE;
}
QSpinBox::up-arrow {
    image: url(__UP_DARK__);
    width: 10px;
    height: 6px;
}
QSpinBox::down-arrow {
    image: url(__DOWN_DARK__);
    width: 10px;
    height: 6px;
}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {
    border-color: #8E909E;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #1C1C1E;
    selection-background-color: #0078D4;
    selection-color: #FFFFFF;
}
QDockWidget {
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
}
QDockWidget::title {
    background: #F5F5F7;
    color: #1C1C1E;
    padding: 6px 10px;
    border-bottom: 1px solid #DCDCE2;
    font-weight: 600;
}
QStatusBar {
    background-color: #F5F5F7;
    border-top: 1px solid #DCDCE2;
    color: #4E4E58;
}
QCheckBox {
    color: #1C1C1E;
    spacing: 6px;
}
QScrollArea {
    background-color: #FFFFFF;
}
"""

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #1E1E22;
    color: #F2F2F7;
    font-family: 'Segoe UI', sans-serif;
    font-size: 12px;
}
QLabel[role="title"] {
    font-size: 14px;
    font-weight: 600;
    color: #F5F5F7;
}
QLabel[role="section"] {
    color: #C8C8D0;
    font-size: 11px;
    font-weight: 600;
}
QLabel[role="muted"] {
    color: #A0A0AA;
    font-size: 12px;
}
QMenuBar {
    background-color: #18181C;
    border-bottom: 1px solid #2E2E36;
    padding: 2px 4px;
}
QMenuBar::item:selected {
    background-color: #2E2E38;
    border-radius: 4px;
}
QMenu {
    background-color: #24242A;
    border: 1px solid #3A3A44;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 14px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #0078D4;
    color: #FFFFFF;
}
QToolBar {
    background-color: #24242A;
    border-bottom: 1px solid #32323C;
    spacing: 4px;
    padding: 4px 8px;
}
QToolButton, QPushButton {
    background-color: #2E2E36;
    color: #F2F2F7;
    border: 1px solid #3E3E4A;
    border-radius: 6px;
    padding: 5px 10px;
}
QToolButton:hover, QPushButton:hover {
    background-color: #3A3A46;
}
QToolButton:checked, QPushButton:checked {
    background-color: #0078D4;
    border-color: #2899F5;
    color: #FFFFFF;
    font-weight: 600;
}
QToolButton:disabled, QPushButton:disabled {
    color: #6E6E78;
    background-color: #24242A;
    border-color: #2C2C34;
}
QComboBox, QSpinBox, QLineEdit, QFontComboBox, QPlainTextEdit {
    background-color: #2A2A32;
    color: #F2F2F7;
    border: 1px solid #40404C;
    border-radius: 5px;
    padding: 4px 8px;
}
QSpinBox {
    padding-right: 22px;
}
QSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid #40404C;
    border-bottom: 1px solid #40404C;
    border-top-right-radius: 4px;
    background-color: #32323C;
}
QSpinBox::up-button:hover {
    background-color: #42424E;
}
QSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid #40404C;
    border-bottom-right-radius: 4px;
    background-color: #32323C;
}
QSpinBox::down-button:hover {
    background-color: #42424E;
}
QSpinBox::up-arrow {
    image: url(__UP_LIGHT__);
    width: 10px;
    height: 6px;
}
QSpinBox::down-arrow {
    image: url(__DOWN_LIGHT__);
    width: 10px;
    height: 6px;
}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {
    border-color: #5A5A6A;
}
QDockWidget {
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
}
QDockWidget::title {
    background: #24242A;
    padding: 6px 10px;
    border-bottom: 1px solid #32323C;
    font-weight: 600;
}
QStatusBar {
    background-color: #18181C;
    border-top: 1px solid #2E2E36;
    color: #A8A8B4;
}
"""

THEMES = {
    "light": ThemeSpec(
        name="light",
        stylesheet=LIGHT_STYLESHEET.replace("__UP_DARK__", _UP_DARK).replace("__DOWN_DARK__", _DOWN_DARK),
        canvas_bg=QColor(238, 238, 242),
        crop_bar_style="background: #F0F2F7; border-bottom: 1px solid #D4D8E2;",
        welcome_title_color="#111114",
        welcome_sub_color="#52525C",
    ),
    "dark": ThemeSpec(
        name="dark",
        stylesheet=DARK_STYLESHEET.replace("__UP_LIGHT__", _UP_LIGHT).replace("__DOWN_LIGHT__", _DOWN_LIGHT),
        canvas_bg=QColor(30, 30, 34),
        crop_bar_style="background: #252530; border-bottom: 1px solid #3C3C4A;",
        welcome_title_color="#FFFFFF",
        welcome_sub_color="#A8A8B4",
    ),
}


def get_theme(name: str) -> ThemeSpec:
    return THEMES.get(name.lower(), THEMES["light"])
