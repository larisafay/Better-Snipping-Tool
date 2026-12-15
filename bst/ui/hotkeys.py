"""Win32 global hotkey registration via QAbstractNativeEventFilter."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Optional, Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


def parse_hotkey(combo: str) -> Tuple[int, int]:
    """Parse a hotkey string like 'Win+Shift+S' or 'Alt+Shift+S' into (modifiers, vk)."""
    mods = MOD_NOREPEAT
    vk = 0
    for part in combo.replace(" ", "").split("+"):
        p = part.lower()
        if p in ("win", "meta", "super"):
            mods |= MOD_WIN
        elif p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p == "alt":
            mods |= MOD_ALT
        elif len(p) == 1 and ("a" <= p <= "z" or "0" <= p <= "9"):
            vk = ord(p.upper())
        elif p in ("printscreen", "prtsc", "snapshot"):
            vk = 0x2C
        elif p.startswith("f") and p[1:].isdigit():
            n = int(p[1:])
            if 1 <= n <= 24:
                vk = 0x70 + (n - 1)
    return mods, vk


class GlobalHotkeyManager(QObject):
    """Registers a Windows global hotkey and emits triggered() when pressed."""

    triggered = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._hotkey_id = 0xB571
        self._registered_combo: Optional[str] = None
        self._filter = _WinHotkeyFilter(self._hotkey_id, self.triggered)

    @property
    def active_combo(self) -> Optional[str]:
        return self._registered_combo

    @property
    def event_filter(self) -> QAbstractNativeEventFilter:
        return self._filter

    def register_with_fallback(self, preferred: str = "Win+Shift+S") -> Optional[str]:
        """Try preferred hotkey (e.g. Win+Shift+S), falling back cleanly if Windows reserves it."""
        self.unregister()
        candidates = [preferred]
        for fb in ("Alt+Shift+S", "Ctrl+Alt+S", "Ctrl+Shift+F12"):
            if fb.lower() != preferred.lower():
                candidates.append(fb)

        user32 = ctypes.windll.user32
        for combo in candidates:
            mods, vk = parse_hotkey(combo)
            if vk == 0:
                continue
            if user32.RegisterHotKey(None, self._hotkey_id, mods, vk):
                self._registered_combo = combo
                return combo
        return None

    def unregister(self) -> None:
        if self._registered_combo is not None:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
            except Exception:
                pass
            self._registered_combo = None


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, signal: Signal) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._signal = signal

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._signal.emit()
                    return True, 0
            except Exception:
                pass
        return False, 0
