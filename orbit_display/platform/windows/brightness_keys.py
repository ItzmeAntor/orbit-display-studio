"""Signals of the laptop brightness keys: the panel level (power setting) and the raw key event.

Raw Input is used instead of a keyboard hook, so typing is never delayed. Only keys Windows itself has no
name for (VK 0xFF) are looked at; everything else is dropped unread.
"""

from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from typing import Any, Callable

_u = ctypes.WinDLL("user32")
_k = ctypes.WinDLL("kernel32")
_P = ctypes.c_void_p
_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, _P, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
_register_power = ctypes.WINFUNCTYPE(_P, _P, _P, wintypes.DWORD)(("RegisterPowerSettingNotification", _u))
_unregister_power = ctypes.WINFUNCTYPE(wintypes.BOOL, _P)(("UnregisterPowerSettingNotification", _u))
_raw_data = ctypes.WINFUNCTYPE(wintypes.UINT, _P, wintypes.UINT, _P, _P, wintypes.UINT)(("GetRawInputData", _u))
_register_raw = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, wintypes.UINT, wintypes.UINT)(("RegisterRawInputDevices", _u))

PANEL_LEVEL = uuid.UUID("aded5e82-b909-4619-9949-f5d71dac0bcb").bytes_le  # GUID_DEVICE_POWER_POLICY_VIDEO_BRIGHTNESS
WM_DISPLAYCHANGE = 0x007E
WM_INPUT, WM_POWERBROADCAST, WM_QUIT, PBT_POWERSETTINGCHANGE = 0x00FF, 0x0218, 0x0012, 0x8013
RIDEV_REMOVE, RIDEV_INPUTSINK, RID_INPUT = 0x1, 0x100, 0x10000003


class _RawHeader(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("size", wintypes.DWORD), ("device", _P), ("wparam", ctypes.c_size_t)]


class _RawKeyboard(ctypes.Structure):
    _fields_ = [("header", _RawHeader), ("scan", wintypes.USHORT), ("flags", wintypes.USHORT), ("reserved", wintypes.USHORT),
                ("vkey", wintypes.USHORT), ("message", wintypes.UINT), ("extra", wintypes.ULONG)]


class _RawDevice(ctypes.Structure):
    _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT), ("flags", wintypes.DWORD), ("hwnd", _P)]


class _WndClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", _WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", _P), ("icon", _P),
                ("cursor", _P), ("brush", _P), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD),
                ("device", wintypes.WCHAR * 32)]


def monitor_under_mouse() -> str:
    """GDI device name (\\\\.\\DISPLAYn) of the monitor the mouse is on."""
    from_point = ctypes.WINFUNCTYPE(_P, wintypes.POINT, wintypes.DWORD)(("MonitorFromPoint", _u))
    info_of = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P)(("GetMonitorInfoW", _u))
    pt = wintypes.POINT()
    if not _u.GetCursorPos(ctypes.byref(pt)):
        return ""
    info = _MonitorInfo()
    info.size = ctypes.sizeof(info)
    return info.device if info_of(from_point(pt, 2), ctypes.byref(info)) else ""


_find = ctypes.WINFUNCTYPE(_P, _P, _P, wintypes.LPCWSTR, wintypes.LPCWSTR)(("FindWindowExW", _u))
_rect_of = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P)(("GetWindowRect", _u))
_dpi_of = ctypes.WINFUNCTYPE(wintypes.UINT, _P)(("GetDpiForWindow", _u))
_get_long = ctypes.WINFUNCTYPE(ctypes.c_long, _P, ctypes.c_int)(("GetWindowLongW", _u))
_set_long = ctypes.WINFUNCTYPE(ctypes.c_long, _P, ctypes.c_int, ctypes.c_long)(("SetWindowLongW", _u))
_set_alpha = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD)(("SetLayeredWindowAttributes", _u))
_show = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, ctypes.c_int)(("ShowWindow", _u))
_EXSTYLE, _LAYERED, _LWA_ALPHA = -20, 0x80000, 2
_covered: dict[int, int] = {}  # popup windows made invisible, with their original style


def _popups() -> list[int]:
    """The Windows 11 volume / brightness popup. Alt+Tab and Task View use the same class but are much bigger."""
    out, hwnd = [], _find(None, None, "XamlExplorerHostIslandWindow", None)
    while hwnd:
        r, k = wintypes.RECT(), max(96, _dpi_of(hwnd)) / 96
        if _rect_of(hwnd, ctypes.byref(r)) and 0 < r.right - r.left < 420 * k and 0 < r.bottom - r.top < 130 * k:
            out.append(hwnd)
        hwnd = _find(None, hwnd, "XamlExplorerHostIslandWindow", None)
    return out


def cover_popup() -> None:
    """Make the popup fully transparent. Closing it instead makes it flicker, because Windows opens it again on
    every repeat of a held key."""
    for hwnd in _popups():
        if hwnd not in _covered:
            style = _get_long(hwnd, _EXSTYLE)
            _covered[hwnd] = style
            _set_long(hwnd, _EXSTYLE, style | _LAYERED)
            _set_alpha(hwnd, 0, 0, _LWA_ALPHA)


def uncover_popup() -> None:
    """Close the transparent popup and make the window normal again, so the volume popup looks as always."""
    for hwnd, style in _covered.items():
        _show(hwnd, 0)
        _set_alpha(hwnd, 0, 255, _LWA_ALPHA)
        _set_long(hwnd, _EXSTYLE, style)
    _covered.clear()


def repair_popup() -> None:
    """A copy of Orbit that was killed in the middle of a key press may have left the popup transparent."""
    for hwnd in _popups():
        if hwnd not in _covered and _get_long(hwnd, _EXSTYLE) & _LAYERED:
            _set_alpha(hwnd, 0, 255, _LWA_ALPHA)


def watch(on_panel: Callable[[int], None], on_key: Callable[[tuple[int, bool], bool], None], on_display: Callable[[], None], stop: Any,
          on_thread: Callable[[int], None]) -> None:
    """Message loop; returns after WM_QUIT is posted to the thread given to ``on_thread``."""
    from . import _kernel32, _user32  # prototypes are declared there
    tid = _k.GetCurrentThreadId()
    head = ctypes.sizeof(_RawHeader)

    def proc(hwnd: Any, msg: int, wp: int, lp: int) -> int:
        if msg == WM_INPUT:
            raw, size = _RawKeyboard(), wintypes.UINT(ctypes.sizeof(_RawKeyboard))
            got = _raw_data(lp, RID_INPUT, ctypes.byref(raw), ctypes.byref(size), head)
            if got != 0xFFFFFFFF and raw.header.type == 1 and raw.vkey == 0xFF:
                on_key((int(raw.scan), bool(raw.flags & 2)), not raw.flags & 1)
        elif msg == WM_POWERBROADCAST and wp == PBT_POWERSETTINGCHANGE and lp and ctypes.string_at(lp, 16) == PANEL_LEVEL:
            on_panel(int.from_bytes(ctypes.string_at(lp + 20, 4), "little"))
        elif msg == WM_DISPLAYCHANGE:
            on_display()
        return _user32.DefWindowProcW(hwnd, msg, wp, lp)

    cb = _WNDPROC(proc)
    inst = _kernel32.GetModuleHandleW(None)
    wc = _WndClass(proc=cb, inst=inst, name=f"OrbitBrightnessKeys_{tid}")
    _user32.RegisterClassW(ctypes.byref(wc))
    hwnd = _user32.CreateWindowExW(0, wc.name, "OrbitBrightnessKeys", 0, 0, 0, 0, 0, None, None, inst, None)
    guid = (ctypes.c_char * 16)(*PANEL_LEVEL)
    power = None
    try:
        msg = wintypes.MSG()
        _u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates the queue, so a stop request can't get lost
        on_thread(tid)
        power = _register_power(hwnd, ctypes.byref(guid), 0)
        dev = _RawDevice(1, 6, RIDEV_INPUTSINK, hwnd)
        if not power or not _register_raw(ctypes.byref(dev), 1, ctypes.sizeof(dev)):
            raise OSError("Windows refused the brightness key notifications")
        while not stop.is_set() and _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        on_thread(0)
        dev = _RawDevice(1, 6, RIDEV_REMOVE, None)
        _register_raw(ctypes.byref(dev), 1, ctypes.sizeof(dev))
        if power:
            _unregister_power(power)
        if hwnd:
            _user32.DestroyWindow(hwnd)
        _user32.UnregisterClassW(wc.name, inst)
