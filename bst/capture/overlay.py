"""Per-monitor DPI-safe capture overlay matching Windows 11 Snipping Tool UX."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal, QObject
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QScreen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from bst.capture.screen_capture import (
    DesktopSnapshot,
    MonitorRect,
    WindowInfo,
    capture_virtual_desktop,
    enumerate_visible_windows,
    find_window_at,
)


class CountdownWidget(QWidget):
    """Floating countdown banner shown before a delayed capture."""

    cancelled = Signal()

    def __init__(self, seconds: int) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._remaining = seconds

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(12)

        self._label = QLabel(f"Capturing in {self._remaining}s…")
        self._label.setStyleSheet(
            "color: #FFFFFF; font-family: 'Segoe UI'; font-size: 15px; font-weight: 600;"
        )
        layout.addWidget(self._label)

        cancel_btn = QPushButton("Cancel (Esc)")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(
            """
            QPushButton {
                background: rgba(255, 255, 255, 0.16);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.28);
                border-radius: 6px;
                padding: 4px 10px;
                font-family: 'Segoe UI';
                font-size: 12px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.28);
            }
            """
        )
        cancel_btn.clicked.connect(self.cancelled.emit)
        layout.addWidget(cancel_btn)

        self.adjustSize()
        primary = QGuiApplication.primaryScreen()
        if primary:
            geo = primary.availableGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.top() + 36)

    def set_remaining(self, seconds: int) -> None:
        self._remaining = seconds
        self._label.setText(f"Capturing in {self._remaining}s…")

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor(24, 24, 28, 232))
        p.setPen(QPen(QColor(255, 255, 255, 48), 1))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 10, 10)
        p.end()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)


class CaptureModeBar(QWidget):
    """Floating Windows 11-style mode selector bar shown at top of primary screen."""

    mode_changed = Signal(str)
    fullscreen_triggered = Signal()
    cancel_triggered = Signal()

    MODES = [
        ("rectangle", "▭ Rectangle"),
        ("freeform", "✎ Freeform"),
        ("window", "❐ Window"),
        ("fullscreen", "🖥 Full Screen"),
    ]

    def __init__(self, current_mode: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._buttons: Dict[str, QPushButton] = {}
        self._current_mode = current_mode

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        for mode_id, label in self.MODES:
            btn = QPushButton(label)
            btn.setCheckable(mode_id != "fullscreen")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if mode_id == "fullscreen":
                btn.clicked.connect(self.fullscreen_triggered.emit)
            else:
                btn.clicked.connect(lambda _checked=False, m=mode_id: self._on_mode_clicked(m))
            self._buttons[mode_id] = btn
            layout.addWidget(btn)

        close_btn = QPushButton("✕")
        close_btn.setToolTip("Cancel (Esc)")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.clicked.connect(self.cancel_triggered.emit)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: #F2F2F7;
                border: none;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: rgba(255, 59, 48, 0.85);
                color: #FFFFFF;
            }
            """
        )
        layout.addWidget(close_btn)

        self.set_mode(current_mode)
        self.adjustSize()

    def _on_mode_clicked(self, mode_id: str) -> None:
        self.set_mode(mode_id)
        self.mode_changed.emit(mode_id)

    def set_mode(self, mode_id: str) -> None:
        self._current_mode = mode_id
        for mid, btn in self._buttons.items():
            active = mid == mode_id
            if btn.isCheckable():
                btn.setChecked(active)
            bg = "rgba(0, 120, 212, 0.92)" if active else "rgba(255, 255, 255, 0.08)"
            hover = "rgba(0, 136, 238, 0.95)" if active else "rgba(255, 255, 255, 0.18)"
            btn.setStyleSheet(
                f"""
                QPushButton {{
                    background: {bg};
                    color: #FFFFFF;
                    border: 1px solid rgba(255, 255, 255, 0.14);
                    border-radius: 6px;
                    padding: 6px 12px;
                    font-family: 'Segoe UI';
                    font-size: 12px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background: {hover};
                }}
                """
            )

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor(28, 28, 32, 238))
        p.setPen(QPen(QColor(255, 255, 255, 42), 1))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 10, 10)
        p.end()


class ScreenOverlayWindow(QWidget):
    """Borderless overlay covering one QScreen, mapped cleanly to physical pixel coordinates."""

    def __init__(
        self,
        session: "CaptureSession",
        screen: QScreen,
        phys_rect: QRect,
        screen_pixmap: QPixmap,
        is_primary: bool,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._session = session
        self._screen = screen
        self._phys_rect = phys_rect
        self._screen_pixmap = screen_pixmap
        self._is_primary = is_primary

        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())

        self._mode_bar: Optional[CaptureModeBar] = None
        if is_primary:
            self._mode_bar = CaptureModeBar(session.mode, self)
            self._mode_bar.mode_changed.connect(session.set_mode)
            self._mode_bar.fullscreen_triggered.connect(session.capture_fullscreen_now)
            self._mode_bar.cancel_triggered.connect(session.cancel)
            self._position_mode_bar()

    def _position_mode_bar(self) -> None:
        if self._mode_bar:
            self._mode_bar.adjustSize()
            x = (self.width() - self._mode_bar.width()) // 2
            self._mode_bar.move(max(12, x), 18)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_mode_bar()

    def local_to_phys(self, pt: QPointF) -> QPointF:
        """Convert widget-local logical coordinates to exact physical virtual-desktop coordinates."""
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        px = self._phys_rect.x() + (pt.x() / w) * self._phys_rect.width()
        py = self._phys_rect.y() + (pt.y() / h) * self._phys_rect.height()
        return QPointF(px, py)

    def phys_to_local(self, pt: QPointF) -> QPointF:
        """Convert physical virtual-desktop coordinates to widget-local logical coordinates."""
        pw = max(1.0, float(self._phys_rect.width()))
        ph = max(1.0, float(self._phys_rect.height()))
        lx = ((pt.x() - self._phys_rect.x()) / pw) * self.width()
        ly = ((pt.y() - self._phys_rect.y()) / ph) * self.height()
        return QPointF(lx, ly)

    def phys_rect_to_local(self, r: QRect) -> QRectF:
        tl = self.phys_to_local(QPointF(r.left(), r.top()))
        br = self.phys_to_local(QPointF(r.right() + 1, r.bottom() + 1))
        return QRectF(tl, br)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        target = QRectF(0, 0, self.width(), self.height())
        # Draw frozen desktop screenshot for this monitor without bilinear softening
        p.drawPixmap(target, self._screen_pixmap, QRectF(self._screen_pixmap.rect()))

        # Dim the entire desktop
        dim_color = QColor(0, 0, 0, 120)
        mode = self._session.mode

        if mode == "rectangle" and self._session.drag_rect_phys is not None:
            sel_local = self.phys_rect_to_local(self._session.drag_rect_phys)
            self._paint_dim_with_rect_cutout(p, target, sel_local, dim_color)

            # Crisp selection border
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel_local)

            # Size badge in physical pixels
            phys_r = self._session.drag_rect_phys
            if sel_local.intersects(target):
                self._draw_badge(
                    p,
                    f"{phys_r.width()} × {phys_r.height()}",
                    QPointF(sel_local.left() + 6, max(6.0, sel_local.top() - 28)),
                )

        elif mode == "freeform" and len(self._session.freeform_points_phys) >= 2:
            local_pts = [self.phys_to_local(pt) for pt in self._session.freeform_points_phys]
            poly_path = QPainterPath()
            poly_path.addPolygon(QPolygonF(local_pts))
            poly_path.closeSubpath()

            full_path = QPainterPath()
            full_path.addRect(target)
            p.fillPath(full_path.subtracted(poly_path), dim_color)

            p.setPen(QPen(QColor(0, 180, 255), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(poly_path)

        elif mode == "window" and self._session.hovered_window is not None:
            win = self._session.hovered_window
            sel_local = self.phys_rect_to_local(win.rect)
            self._paint_dim_with_rect_cutout(p, target, sel_local, dim_color)

            p.setPen(QPen(QColor(0, 150, 255), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel_local)

            if sel_local.intersects(target):
                title = win.title if len(win.title) <= 48 else win.title[:45] + "…"
                self._draw_badge(
                    p,
                    f"{title} ({win.rect.width()} × {win.rect.height()})",
                    QPointF(max(8.0, sel_local.left() + 8), max(8.0, sel_local.top() + 8)),
                )
        else:
            p.fillRect(target, dim_color)

        p.end()

    def _paint_dim_with_rect_cutout(
        self, p: QPainter, target: QRectF, cutout: QRectF, dim_color: QColor
    ) -> None:
        full_path = QPainterPath()
        full_path.addRect(target)
        cut_path = QPainterPath()
        cut_path.addRect(cutout)
        p.fillPath(full_path.subtracted(cut_path), dim_color)

    def _draw_badge(self, p: QPainter, text: str, pos: QPointF) -> None:
        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 14
        th = fm.height() + 8
        x = min(max(6.0, pos.x()), max(6.0, self.width() - tw - 6.0))
        y = min(max(6.0, pos.y()), max(6.0, self.height() - th - 6.0))
        box = QRectF(x, y, tw, th)
        p.setBrush(QColor(20, 20, 24, 225))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._session.cancel()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._mode_bar and self._mode_bar.geometry().contains(event.position().toPoint()):
            return
        phys_pt = self.local_to_phys(event.position())
        self._session.on_mouse_press(phys_pt)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        phys_pt = self.local_to_phys(event.position())
        self._session.on_mouse_move(phys_pt)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        phys_pt = self.local_to_phys(event.position())
        self._session.on_mouse_release(phys_pt)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._session.cancel()
        else:
            super().keyPressEvent(event)


class CaptureSession(QObject):
    """Coordinates delayed countdown, multi-monitor snapshot, and interactive capture overlays."""

    captured = Signal(QImage)
    cancelled = Signal()

    def __init__(self, exclude_hwnds: Optional[set[int]] = None) -> None:
        super().__init__()
        self._exclude_hwnds = exclude_hwnds or set()
        self.mode: str = "rectangle"
        self._snapshot: Optional[DesktopSnapshot] = None
        self._windows: List[WindowInfo] = []
        self._overlays: List[ScreenOverlayWindow] = []
        self._countdown_widget: Optional[CountdownWidget] = None
        self._countdown_timer: Optional[QTimer] = None
        self._countdown_left: int = 0

        # Active selection state in physical virtual-desktop coordinates
        self._dragging: bool = False
        self._drag_start_phys: Optional[QPointF] = None
        self.drag_rect_phys: Optional[QRect] = None
        self.freeform_points_phys: List[QPointF] = []
        self.hovered_window: Optional[WindowInfo] = None

    def start(self, mode: str = "rectangle", delay_seconds: int = 0) -> None:
        """Begin a capture session (optionally with a countdown delay)."""
        self.mode = mode
        if delay_seconds > 0:
            self._start_countdown(delay_seconds)
        else:
            # Small delay so caller window finishes hiding before desktop grab
            QTimer.singleShot(140, self._begin_capture_now)

    def _start_countdown(self, seconds: int) -> None:
        self._countdown_left = seconds
        self._countdown_widget = CountdownWidget(seconds)
        self._countdown_widget.cancelled.connect(self.cancel)
        self._countdown_widget.show()
        self._countdown_widget.activateWindow()

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)
        self._countdown_timer.start()

    def _on_countdown_tick(self) -> None:
        self._countdown_left -= 1
        if self._countdown_left <= 0:
            if self._countdown_timer:
                self._countdown_timer.stop()
                self._countdown_timer = None
            if self._countdown_widget:
                self._countdown_widget.hide()
                self._countdown_widget.close()
                self._countdown_widget = None
            QTimer.singleShot(120, self._begin_capture_now)
        elif self._countdown_widget:
            self._countdown_widget.set_remaining(self._countdown_left)

    def _begin_capture_now(self) -> None:
        self._snapshot = capture_virtual_desktop()
        if self.mode == "fullscreen":
            img = self._snapshot.image.copy()
            self._cleanup()
            self.captured.emit(img)
            return

        self._windows = enumerate_visible_windows(exclude_hwnds=self._exclude_hwnds)
        self._create_overlays()

    def _match_monitor_rect(self, screen: QScreen, monitors: List[MonitorRect]) -> QRect:
        """Match a Qt QScreen to its exact Win32 physical MonitorRect."""
        sname = screen.name()
        for m in monitors:
            if m.device_name == sname:
                return m.qrect
        # Fallback: compute from QScreen geometry and devicePixelRatio
        geo = screen.geometry()
        dpr = screen.devicePixelRatio()
        return QRect(
            round(geo.x() * dpr),
            round(geo.y() * dpr),
            round(geo.width() * dpr),
            round(geo.height() * dpr),
        )

    def _create_overlays(self) -> None:
        assert self._snapshot is not None
        primary = QGuiApplication.primaryScreen()
        screens = QGuiApplication.screens()

        for scr in screens:
            phys_rect = self._match_monitor_rect(scr, self._snapshot.monitors)
            slice_img = self._snapshot.crop_physical(phys_rect)
            pixmap = QPixmap.fromImage(slice_img)
            overlay = ScreenOverlayWindow(
                session=self,
                screen=scr,
                phys_rect=phys_rect,
                screen_pixmap=pixmap,
                is_primary=(scr == primary),
            )
            self._overlays.append(overlay)

        for overlay in self._overlays:
            overlay.show()
            overlay.raise_()

        if self._overlays:
            self._overlays[0].activateWindow()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._dragging = False
        self._drag_start_phys = None
        self.drag_rect_phys = None
        self.freeform_points_phys.clear()
        self.hovered_window = None
        self._repaint_all()

    def capture_fullscreen_now(self) -> None:
        if self._snapshot is not None:
            img = self._snapshot.image.copy()
            self._cleanup()
            self.captured.emit(img)

    def on_mouse_press(self, phys_pt: QPointF) -> None:
        if self.mode == "rectangle":
            self._dragging = True
            self._drag_start_phys = phys_pt
            self.drag_rect_phys = QRect(round(phys_pt.x()), round(phys_pt.y()), 1, 1)
            self._repaint_all()
        elif self.mode == "freeform":
            self._dragging = True
            self.freeform_points_phys = [phys_pt]
            self._repaint_all()
        elif self.mode == "window":
            win = find_window_at(self._windows, QPoint(round(phys_pt.x()), round(phys_pt.y())))
            if win and self._snapshot:
                img = self._snapshot.crop_physical(win.rect)
                self._cleanup()
                if not img.isNull():
                    self.captured.emit(img)
                else:
                    self.cancelled.emit()

    def on_mouse_move(self, phys_pt: QPointF) -> None:
        if self.mode == "rectangle" and self._dragging and self._drag_start_phys is not None:
            x1, y1 = round(self._drag_start_phys.x()), round(self._drag_start_phys.y())
            x2, y2 = round(phys_pt.x()), round(phys_pt.y())
            self.drag_rect_phys = QRect(QPoint(x1, y1), QPoint(x2, y2)).normalized()
            self._repaint_all()
        elif self.mode == "freeform" and self._dragging:
            if (
                not self.freeform_points_phys
                or (self.freeform_points_phys[-1] - phys_pt).manhattanLength() >= 4.0
            ):
                self.freeform_points_phys.append(phys_pt)
                self._repaint_all()
        elif self.mode == "window":
            win = find_window_at(self._windows, QPoint(round(phys_pt.x()), round(phys_pt.y())))
            if win != self.hovered_window:
                self.hovered_window = win
                self._repaint_all()

    def on_mouse_release(self, phys_pt: QPointF) -> None:
        if not self._dragging or self._snapshot is None:
            return
        self._dragging = False

        if self.mode == "rectangle" and self.drag_rect_phys is not None:
            rect = self.drag_rect_phys
            if rect.width() >= 4 and rect.height() >= 4:
                img = self._snapshot.crop_physical(rect)
                self._cleanup()
                self.captured.emit(img)
                return
            self.drag_rect_phys = None
            self._repaint_all()

        elif self.mode == "freeform":
            self.freeform_points_phys.append(phys_pt)
            if len(self.freeform_points_phys) >= 3:
                img = self._snapshot.crop_freeform_physical(self.freeform_points_phys)
                if not img.isNull():
                    self._cleanup()
                    self.captured.emit(img)
                    return
            self.freeform_points_phys.clear()
            self._repaint_all()

    def cancel(self) -> None:
        self._cleanup()
        self.cancelled.emit()

    def _repaint_all(self) -> None:
        for overlay in self._overlays:
            overlay.update()

    def _cleanup(self) -> None:
        if self._countdown_timer:
            self._countdown_timer.stop()
            self._countdown_timer = None
        if self._countdown_widget:
            self._countdown_widget.close()
            self._countdown_widget = None
        for overlay in self._overlays:
            overlay.hide()
            overlay.close()
        self._overlays.clear()
