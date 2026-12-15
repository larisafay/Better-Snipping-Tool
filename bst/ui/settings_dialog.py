"""Settings dialog for theme selection, capture behavior, hotkeys, and default folders."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from bst.models.settings import AppSettings


HOTKEY_PRESETS = [
    "Win+Shift+S",
    "Alt+Shift+S",
    "Ctrl+Alt+S",
    "Ctrl+Shift+F12",
    "PrintScreen",
]


class SettingsDialog(QDialog):
    """Application Settings dialog with instant theme preview."""

    theme_changed = Signal(str)

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._original_theme = settings.theme

        self.setWindowTitle("Settings")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)

        # Theme selector
        self._theme_combo = QComboBox()
        self._theme_combo.addItem("Light (White)", "light")
        self._theme_combo.addItem("Dark", "dark")
        tidx = self._theme_combo.findData(settings.theme)
        if tidx >= 0:
            self._theme_combo.setCurrentIndex(tidx)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_preview)
        form.addRow("Theme:", self._theme_combo)

        # Auto-copy on capture
        self._auto_copy_cb = QCheckBox("Automatically copy screenshot to clipboard after capture")
        self._auto_copy_cb.setChecked(settings.auto_copy_on_capture)
        form.addRow("Clipboard:", self._auto_copy_cb)

        # Global hotkey
        self._hotkey_combo = QComboBox()
        self._hotkey_combo.setEditable(True)
        for hk in HOTKEY_PRESETS:
            self._hotkey_combo.addItem(hk)
        self._hotkey_combo.setCurrentText(settings.global_hotkey)
        form.addRow("Global Snip Hotkey:", self._hotkey_combo)

        hk_note = QLabel(
            "If Windows Snipping Tool reserves Win+Shift+S, the app automatically falls back to Alt+Shift+S."
        )
        hk_note.setProperty("role", "muted")
        hk_note.setWordWrap(True)
        form.addRow("", hk_note)

        # Default save folder
        folder_row = QHBoxLayout()
        self._folder_edit = QLineEdit(settings.last_save_dir)
        folder_row.addWidget(self._folder_edit, 1)
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(browse_btn)
        fw = QWidget()
        fw.setLayout(folder_row)
        form.addRow("Default Save Folder:", fw)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self._on_reject)
        layout.addWidget(buttons)

    def _on_theme_preview(self) -> None:
        theme = self._theme_combo.currentData() or "light"
        self.theme_changed.emit(theme)

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose Default Save Folder", self._folder_edit.text())
        if chosen:
            self._folder_edit.setText(chosen)

    def _on_accept(self) -> None:
        self._settings.theme = self._theme_combo.currentData() or "light"
        self._settings.auto_copy_on_capture = self._auto_copy_cb.isChecked()
        self._settings.global_hotkey = self._hotkey_combo.currentText().strip() or "Win+Shift+S"
        if self._folder_edit.text().strip():
            self._settings.last_save_dir = self._folder_edit.text().strip()
        self.accept()

    def _on_reject(self) -> None:
        # Revert live theme preview if cancelled
        self.theme_changed.emit(self._original_theme)
        self.reject()
