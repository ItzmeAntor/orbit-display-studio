"""Keep the Orbit window inside the visible part of a monitor (never under the taskbar)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_u = ctypes.WinDLL("user32")
_P = ctypes.c_void_p
_from_point = ctypes.WINFUNCTYPE(_P, wintypes.POINT, wintypes.DWORD)(("MonitorFromPoint", _u))
_from_window = ctypes.WINFUNCTYPE(_P, _P, wintypes.DWORD)(("MonitorFromWindow", _u))
_monitor_info = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P)(("GetMonitorInfoW", _u))
_window_rect = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P)(("GetWindowRect", _u))
_is_zoomed = ctypes.WINFUNCTYPE(wintypes.BOOL, _P)(("IsZoomed", _u))
_is_iconic = ctypes.WINFUNCTYPE(wintypes.BOOL, _P)(("IsIconic", _u))
_set_pos = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)(("SetWindowPos", _u))
_dpi = ctypes.WINFUNCTYPE(ctypes.c_long, _P, ctypes.c_int, _P, _P)(("GetDpiForMonitor", ctypes.WinDLL("shcore")))


class _Info(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def _work(monitor: int) -> tuple[int, int, int, int]:
    info = _Info(size=ctypes.sizeof(_Info))
    _monitor_info(monitor, ctypes.byref(info))
    r = info.work
    return r.left, r.top, r.right, r.bottom


def centered(work: tuple[int, int, int, int], scale: float, want: tuple[int, int] = (1280, 820)) -> tuple[int, int, int, int]:
    """x, y, width, height for a window of ``want`` logical pixels, with some room around it."""
    x0, y0, x1, y1 = work
    w, h = min(round(want[0] * scale), round((x1 - x0) * 0.86)), min(round(want[1] * scale), round((y1 - y0) * 0.88))
    return x0 + (x1 - x0 - w) // 2, y0 + (y1 - y0 - h) // 2, w, h


def on_screen(hwnd: int) -> bool:
    """False while the window is hidden in the tray or minimised."""
    return bool(_u.IsWindowVisible(_P(hwnd))) and not _is_iconic(hwnd)


def fits(hwnd: int) -> bool:
    """True if the window is fully visible, or maximised / minimised by the user."""
    if _is_zoomed(hwnd) or _is_iconic(hwnd):
        return True
    r = wintypes.RECT()
    _window_rect(hwnd, ctypes.byref(r))
    x0, y0, x1, y1 = _work(_from_window(hwnd, 2))
    slack = 10  # the invisible resize border
    return r.left >= x0 - slack and r.top >= y0 - slack and r.right <= x1 + slack and r.bottom <= y1 + slack


def center(hwnd: int, point: tuple[int, int] | None = None) -> tuple[int, int, int, int]:
    """Center the window on the monitor at ``point`` (default: where the mouse is)."""
    pt = wintypes.POINT(*(point or (0, 0)))
    if point is None:
        _u.GetCursorPos(ctypes.byref(pt))
    mon = _from_point(pt, 2)
    x, y = wintypes.UINT(96), wintypes.UINT(96)
    _dpi(mon, 0, ctypes.byref(x), ctypes.byref(y))
    place = centered(_work(mon), x.value / 96)
    for _ in range(2):  # moving to a monitor with another scale makes the window resize itself once
        _set_pos(hwnd, None, *place, 0x4 | 0x10)  # keep z-order, don't activate
    return place
