"""Enumerate the physical displays available to the Windows desktop."""

import ctypes
import os
from ctypes import wintypes


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("bounds", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD), ("device", wintypes.WCHAR * 32)]


def monitors():
    if os.name != "nt":
        return []
    results = []
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                      ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    @callback_type
    def collect(handle, _dc, _rect, _data):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            bounds = info.bounds
            width, height = bounds.right - bounds.left, bounds.bottom - bounds.top
            number = info.device.rsplit("DISPLAY", 1)[-1]
            results.append({"id": info.device, "label": f"Display {number} · {width} × {height}",
                            "left": bounds.left, "top": bounds.top, "width": width, "height": height,
                            "primary": bool(info.flags & 1)})
        return True

    user32.EnumDisplayMonitors(None, None, collect, 0)
    return sorted(results, key=lambda display: display["id"])


def default_monitor(available):
    if not available:
        return None
    return max(available, key=lambda display: (display["width"] * display["height"], display["primary"]))
