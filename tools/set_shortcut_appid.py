"""Stamp System.AppUserModel.ID onto a Windows .lnk shortcut via COM (100% SAC-safe, no compiled DLLs)."""

from __future__ import annotations

import ctypes
import sys
from ctypes import POINTER, Structure, byref, c_ulong, c_ushort, c_void_p, c_wchar_p
from ctypes.wintypes import DWORD, LPCOLESTR, LPWSTR, ULONG


class GUID(Structure):
    _fields_ = [
        ("Data1", c_ulong),
        ("Data2", c_ushort),
        ("Data3", c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, guid_str: str) -> "GUID":
        g = cls()
        hr = ctypes.windll.ole32.CLSIDFromString(LPCOLESTR(guid_str), byref(g))
        if hr != 0:
            raise OSError(f"CLSIDFromString failed for {guid_str}: 0x{hr & 0xFFFFFFFF:08X}")
        return g


class PROPERTYKEY(Structure):
    _fields_ = [("fmtid", GUID), ("pid", DWORD)]


class PROPVARIANT(Structure):
    _fields_ = [
        ("vt", c_ushort),
        ("wReserved1", c_ushort),
        ("wReserved2", c_ushort),
        ("wReserved3", c_ushort),
        ("pwszVal", LPWSTR),
        ("pad", c_void_p),
    ]


CLSID_ShellLink = GUID.from_string("{00021401-0000-0000-C000-000000000046}")
IID_IShellLinkW = GUID.from_string("{000214F9-0000-0000-C000-000000000046}")
IID_IPersistFile = GUID.from_string("{0000010B-0000-0000-C000-000000000046}")
IID_IPropertyStore = GUID.from_string("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")

# System.AppUserModel.ID = {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5
PKEY_AppUserModel_ID = PROPERTYKEY(
    GUID.from_string("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"),
    5,
)

VT_LPWSTR = 31
CLSCTX_INPROC_SERVER = 1
STGM_READWRITE = 0x00000002


def _com_call(obj_ptr: c_void_p, vtbl_index: int, restype, argtypes, *args):
    vtbl = ctypes.cast(obj_ptr, POINTER(POINTER(c_void_p))).contents
    fn_type = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    fn = fn_type(vtbl[vtbl_index])
    return fn(obj_ptr, *args)


def _release(obj_ptr: c_void_p) -> None:
    if obj_ptr and obj_ptr.value:
        _com_call(obj_ptr, 2, ULONG, [])


def set_shortcut_appid(lnk_path: str, app_id: str) -> None:
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    shell_link = c_void_p()
    persist_file = c_void_p()
    prop_store = c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            byref(CLSID_ShellLink),
            None,
            CLSCTX_INPROC_SERVER,
            byref(IID_IShellLinkW),
            byref(shell_link),
        )
        if hr != 0:
            raise OSError(f"CoCreateInstance failed: 0x{hr & 0xFFFFFFFF:08X}")

        # QueryInterface -> IPersistFile
        hr = _com_call(shell_link, 0, ctypes.c_long, [POINTER(GUID), POINTER(c_void_p)], byref(IID_IPersistFile), byref(persist_file))
        if hr != 0:
            raise OSError(f"QI IPersistFile failed: 0x{hr & 0xFFFFFFFF:08X}")

        # IPersistFile::Load (vtbl index 5)
        hr = _com_call(persist_file, 5, ctypes.c_long, [c_wchar_p, DWORD], lnk_path, STGM_READWRITE)
        if hr != 0:
            raise OSError(f"IPersistFile::Load failed for {lnk_path}: 0x{hr & 0xFFFFFFFF:08X}")

        # QueryInterface -> IPropertyStore
        hr = _com_call(shell_link, 0, ctypes.c_long, [POINTER(GUID), POINTER(c_void_p)], byref(IID_IPropertyStore), byref(prop_store))
        if hr != 0:
            raise OSError(f"QI IPropertyStore failed: 0x{hr & 0xFFFFFFFF:08X}")

        # IPropertyStore::SetValue (vtbl index 6)
        pv = PROPVARIANT()
        pv.vt = VT_LPWSTR
        pv.pwszVal = app_id
        hr = _com_call(prop_store, 6, ctypes.c_long, [POINTER(PROPERTYKEY), POINTER(PROPVARIANT)], byref(PKEY_AppUserModel_ID), byref(pv))
        if hr != 0:
            raise OSError(f"IPropertyStore::SetValue failed: 0x{hr & 0xFFFFFFFF:08X}")

        # IPropertyStore::Commit (vtbl index 7)
        hr = _com_call(prop_store, 7, ctypes.c_long, [])
        if hr != 0:
            raise OSError(f"IPropertyStore::Commit failed: 0x{hr & 0xFFFFFFFF:08X}")

        # IPersistFile::Save (vtbl index 6)
        hr = _com_call(persist_file, 6, ctypes.c_long, [c_wchar_p, ctypes.c_int], lnk_path, 1)
        if hr != 0:
            raise OSError(f"IPersistFile::Save failed: 0x{hr & 0xFFFFFFFF:08X}")
    finally:
        _release(prop_store)
        _release(persist_file)
        _release(shell_link)
        ole32.CoUninitialize()


if __name__ == "__main__":
    app_id = sys.argv[1]
    for path in sys.argv[2:]:
        set_shortcut_appid(path, app_id)
        print(f"Stamped AppUserModelID={app_id} on {path}")
