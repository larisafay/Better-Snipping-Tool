"""Text Actions (Local Windows OCR & Quick Redact) side panel."""

from __future__ import annotations

from typing import List, Optional, Set

from PySide6.QtCore import QRectF, QThread, Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from bst.ocr.windows_ocr import (
    OcrResult,
    SensitiveMatch,
    detect_sensitive_regions,
    run_windows_ocr,
)


class _OcrWorker(QThread):
    finished_ok = Signal(object, object)  # OcrResult, List[SensitiveMatch]
    failed = Signal(str)

    def __init__(self, image: QImage) -> None:
        super().__init__()
        self._image = image.copy()

    def run(self) -> None:
        try:
            res = run_windows_ocr(self._image)
            sensitive = detect_sensitive_regions(res)
            self.finished_ok.emit(res, sensitive)
        except Exception as exc:
            self.failed.emit(str(exc))


class OcrPanel(QWidget):
    """Panel for Text Actions: Copy All, Copy Selected, Export Text, and Quick Redact."""

    ocr_ready = Signal(list)  # list of line dicts for canvas highlights
    quick_redact_requested = Signal(list)  # list of QRectF
    closed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._worker: Optional[_OcrWorker] = None
        self._result: Optional[OcrResult] = None
        self._sensitive: List[SensitiveMatch] = []
        self._selected_line_indices: Set[int] = set()

        self.setMinimumWidth(270)
        self.setMaximumWidth(340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Text Actions (Local OCR)")
        title.setProperty("role", "title")
        header.addWidget(title)
        header.addStretch(1)
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(26, 26)
        close_btn.clicked.connect(self.closed.emit)
        header.addWidget(close_btn)
        layout.addLayout(header)

        self._status = QLabel("Click 'Text Actions' to extract text locally.")
        self._status.setWordWrap(True)
        self._status.setProperty("role", "muted")
        layout.addWidget(self._status)

        self._text_edit = QPlainTextEdit()
        self._text_edit.setReadOnly(True)
        self._text_edit.setPlaceholderText("Extracted text will appear here…")
        layout.addWidget(self._text_edit, 1)

        btn_row1 = QHBoxLayout()
        self._copy_all_btn = QPushButton("Copy All Text")
        self._copy_all_btn.clicked.connect(self._copy_all)
        btn_row1.addWidget(self._copy_all_btn)

        self._copy_sel_btn = QPushButton("Copy Selected")
        self._copy_sel_btn.clicked.connect(self._copy_selected)
        btn_row1.addWidget(self._copy_sel_btn)
        layout.addLayout(btn_row1)

        self._export_btn = QPushButton("Export Extracted Text (.txt)…")
        self._export_btn.clicked.connect(self._export_txt)
        layout.addWidget(self._export_btn)

        # Quick Redact section
        qr_title = QLabel("Quick Redact (Privacy)")
        qr_title.setProperty("role", "section")
        layout.addWidget(qr_title)

        self._qr_info = QLabel("No sensitive items scanned yet.")
        self._qr_info.setWordWrap(True)
        self._qr_info.setProperty("role", "muted")
        layout.addWidget(self._qr_info)

        self._redact_all_btn = QPushButton("Quick Redact Emails & Phones")
        self._redact_all_btn.setEnabled(False)
        self._redact_all_btn.setStyleSheet(
            "QPushButton { background: #2D2D34; color: #FFFFFF; padding: 6px; border-radius: 6px; }"
            "QPushButton:enabled { background: #B83227; font-weight: 600; }"
            "QPushButton:enabled:hover { background: #D03B2F; }"
        )
        self._redact_all_btn.clicked.connect(lambda: self._emit_redact("all"))
        layout.addWidget(self._redact_all_btn)

        qr_row = QHBoxLayout()
        self._redact_email_btn = QPushButton("Emails Only")
        self._redact_email_btn.setEnabled(False)
        self._redact_email_btn.clicked.connect(lambda: self._emit_redact("email"))
        qr_row.addWidget(self._redact_email_btn)

        self._redact_phone_btn = QPushButton("Phones Only")
        self._redact_phone_btn.setEnabled(False)
        self._redact_phone_btn.clicked.connect(lambda: self._emit_redact("phone"))
        qr_row.addWidget(self._redact_phone_btn)
        layout.addLayout(qr_row)

    def start_ocr(self, image: QImage) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._result = None
        self._sensitive = []
        self._selected_line_indices.clear()
        self._text_edit.clear()
        self._status.setText("Running local Windows OCR…")
        self._redact_all_btn.setEnabled(False)
        self._redact_email_btn.setEnabled(False)
        self._redact_phone_btn.setEnabled(False)

        self._worker = _OcrWorker(image)
        self._worker.finished_ok.connect(self._on_ocr_done)
        self._worker.failed.connect(self._on_ocr_failed)
        self._worker.start()

    def _on_ocr_done(self, result: OcrResult, sensitive: List[SensitiveMatch]) -> None:
        self._result = result
        self._sensitive = sensitive
        self._text_edit.setPlainText(result.full_text)

        if result.lines:
            self._status.setText(
                f"Detected {len(result.lines)} line(s). Click highlighted text on the image (Ctrl+click for multiple) or select text below."
            )
            self.ocr_ready.emit([line.to_dict() for line in result.lines])
        else:
            self._status.setText("No text detected in this image.")
            self.ocr_ready.emit([])

        emails = [m for m in sensitive if m.kind == "email"]
        phones = [m for m in sensitive if m.kind == "phone"]
        if sensitive:
            self._qr_info.setText(f"Found {len(emails)} email(s) and {len(phones)} phone number(s).")
            self._redact_all_btn.setEnabled(True)
            self._redact_email_btn.setEnabled(bool(emails))
            self._redact_phone_btn.setEnabled(bool(phones))
        else:
            self._qr_info.setText("No email addresses or phone numbers detected.")

    def _on_ocr_failed(self, err: str) -> None:
        self._status.setText(f"OCR error: {err}")

    def set_selected_line_indices(self, indices: List[int]) -> None:
        self._selected_line_indices = set(indices)
        if self._result and indices:
            sel_text = "\n".join(
                self._result.lines[i].text for i in sorted(indices) if 0 <= i < len(self._result.lines)
            )
            self._status.setText(f"{len(indices)} line(s) selected on canvas.")
            # Show selected text preview by keeping full text, copy_selected will use canvas selection
            _ = sel_text

    def _copy_all(self) -> None:
        if self._result and self._result.full_text:
            QGuiApplication.clipboard().setText(self._result.full_text)
            self._status.setText("Copied all extracted text to clipboard.")

    def _copy_selected(self) -> None:
        cursor = self._text_edit.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText().replace("\u2029", "\n")
            QGuiApplication.clipboard().setText(text)
            self._status.setText("Copied selected text to clipboard.")
            return
        if self._result and self._selected_line_indices:
            text = "\n".join(
                self._result.lines[i].text
                for i in sorted(self._selected_line_indices)
                if 0 <= i < len(self._result.lines)
            )
            QGuiApplication.clipboard().setText(text)
            self._status.setText(f"Copied {len(self._selected_line_indices)} selected line(s) to clipboard.")
            return
        self._copy_all()

    def _export_txt(self) -> None:
        if not self._result or not self._result.full_text:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Extracted Text", "extracted_text.txt", "Text Files (*.txt)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._result.full_text)
                self._status.setText(f"Exported text to {path}")
            except OSError as exc:
                QMessageBox.warning(self, "Export Failed", str(exc))

    def _emit_redact(self, kind: str) -> None:
        rects: List[QRectF] = [
            m.rect for m in self._sensitive if kind == "all" or m.kind == kind
        ]
        if rects:
            self.quick_redact_requested.emit(rects)
            self._status.setText(f"Added {len(rects)} redaction box(es). Undo anytime with Ctrl+Z.")
