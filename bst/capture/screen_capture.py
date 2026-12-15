"""Windows multi-monitor DPI-aware screenshot capture and window enumeration."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import List, Optional, Tuple

import mss
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPolygonF

# Windows API constants
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
MONITORINFOF_PRIMARY = 0x00000001


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


@dataclass
class MonitorRect:
    """Physical pixel bounds of a Windows display monitor."""

    device_name: str
    left: int
    top: int
    width: int
    height: int
    is_primary: bool

    @property
    def qrect(self) -> QRect:
        return QRect(self.left, self.top, self.width, self.height)


@dataclass
class WindowInfo:
    """Visible top-level window in physical screen coordinates."""

    hwnd: int
    title: str
    rect: QRect  # Physical virtual-desktop coordinates


@dataclass
class DesktopSnapshot:
    """Frozen full virtual-desktop capture in physical pixels."""

    image: QImage
    virtual_rect: QRect  # Physical virtual desktop (left, top, width, height)
    monitors: List[MonitorRect]

    def crop_physical(self, phys_rect: QRect) -> QImage:
        """Crop a rectangle in physical virtual-desktop coordinates."""
        clipped = phys_rect.intersected(self.virtual_rect)
        if clipped.isEmpty():
            return QImage()
        local = QRect(
            clipped.x() - self.virtual_rect.x(),
            clipped.y() - self.virtual_rect.y(),
            clipped.width(),
            clipped.height(),
        )
        return self.image.copy(local)

    def crop_freeform_physical(self, phys_points: List[QPointF]) -> QImage:
        """Crop an arbitrary polygon in physical coords, preserving transparent alpha outside."""
        if len(phys_points) < 3:
            return QImage()

        poly = QPolygonF(phys_points)
        bounds = poly.boundingRect().toAlignedRect().intersected(self.virtual_rect)
        if bounds.isEmpty() or bounds.width() < 2 or bounds.height() < 2:
            return QImage()

        cropped = self.crop_physical(bounds)
        if cropped.isNull():
            return QImage()

        result = QImage(bounds.size(), QImage.Format.Format_ARGB32_Premultiplied)
        result.fill(Qt.GlobalColor.transparent)

        local_poly = QPolygonF(
            [QPointF(p.x() - bounds.x(), p.y() - bounds.y()) for p in phys_points]
        )
        path = QPainterPath()
        path.addPolygon(local_poly)
        path.closeSubpath()

        painter = QPainter(result)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipPath(path)
        painter.drawImage(0, 0, cropped)
        painter.end()

        return result.convertToFormat(QImage.Format.Format_ARGB32)


def enable_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness on Windows (safe no-op if already set)."""
    try:
        user32 = ctypes.windll.user32
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def enumerate_monitors() -> List[MonitorRect]:
    """Enumerate all Windows monitors with exact physical pixel bounds and device names."""
    monitors: List[MonitorRect] = []
    try:
        user32 = ctypes.windll.user32
        MonitorEnumProc = ctypes.WINFUNCTYPE(
            ctypes.c_int,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(RECT),
            wintypes.LPARAM,
        )

        def _callback(hmonitor, _hdc, _lprect, _lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                r = info.rcMonitor
                monitors.append(
                    MonitorRect(
                        device_name=info.szDevice,
                        left=r.left,
                        top=r.top,
                        width=r.right - r.left,
                        height=r.bottom - r.top,
                        is_primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                    )
                )
            return 1

        user32.EnumDisplayMonitors(None, None, MonitorEnumProc(_callback), 0)
    except Exception:
        pass
    return monitors


def capture_virtual_desktop() -> DesktopSnapshot:
    """Capture the entire virtual desktop across all monitors in physical pixels."""
    monitors = enumerate_monitors()
    with mss.mss() as sct:
        virt = sct.monitors[0]
        raw = sct.grab(virt)
        # mss returns BGRA bytes
        qimg = QImage(
            raw.bgra,
            raw.width,
            raw.height,
            raw.width * 4,
            QImage.Format.Format_ARGB32,
        ).copy()
        vrect = QRect(virt["left"], virt["top"], virt["width"], virt["height"])

    if not monitors:
        monitors = [
            MonitorRect(
                device_name="\\\\.\\DISPLAY1",
                left=vrect.x(),
                top=vrect.y(),
                width=vrect.width(),
                height=vrect.height(),
                is_primary=True,
            )
        ]
    return DesktopSnapshot(image=qimg, virtual_rect=vrect, monitors=monitors)


def enumerate_visible_windows(exclude_hwnds: Optional[set[int]] = None) -> List[WindowInfo]:
    """Enumerate visible top-level windows in Z-order (front-to-back) in physical pixels."""
    exclude = exclude_hwnds or set()
    windows: List[WindowInfo] = []

    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, _lparam):
            if hwnd in exclude:
                return True
            if not user32.IsWindowVisible(hwnd):
                return True
            if user32.IsIconic(hwnd):
                return True

            # Skip cloaked UWP/virtual-desktop windows
            cloaked = ctypes.c_int(0)
            if (
                dwmapi.DwmGetWindowAttribute(
                    hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
                )
                == 0
                and cloaked.value != 0
            ):
                return True

            ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if ex_style & WS_EX_TOOLWINDOW:
                return True

            length = user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True

            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title in ("Program Manager", "Windows Input Experience"):
                return True

            rect = RECT()
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
            )
            if hr != 0:
                user32.GetWindowRect(hwnd, ctypes.byref(rect))

            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w < 20 or h < 20:
                return True

            windows.append(WindowInfo(hwnd=int(hwnd), title=title, rect=QRect(rect.left, rect.top, w, h)))
            return True

        user32.EnumWindows(EnumWindowsProc(_callback), 0)
    except Exception:
        pass

    return windows


def find_window_at(windows: List[WindowInfo], phys_point: QPoint) -> Optional[WindowInfo]:
    """Return the topmost window containing the given physical point."""
    for win in windows:
        if win.rect.contains(phys_point):
            return win
    return None
