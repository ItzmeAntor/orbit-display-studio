"""A click-through, per-pixel transparent window for the brightness popup (Windows)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

from PIL import Image

_P = ctypes.c_void_p


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
                ("compression", wintypes.DWORD), ("image_size", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD), ("colors", wintypes.DWORD * 3)]


def _fn(dll: Any, name: str, res: Any, *args: Any) -> Any:
    return ctypes.WINFUNCTYPE(res, *args)((name, dll))


class PopupWindow:
    """Must be created and used on one thread that pumps messages."""

    def __init__(self) -> None:
        u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        self._get_dc = _fn(u, "GetDC", _P, _P)
        self._release_dc = _fn(u, "ReleaseDC", ctypes.c_int, _P, _P)
        self._update = _fn(u, "UpdateLayeredWindow", wintypes.BOOL, _P, _P, _P, _P, _P, _P, wintypes.DWORD, _P, wintypes.DWORD)
        self._show = _fn(u, "ShowWindow", wintypes.BOOL, _P, ctypes.c_int)
        self._set_pos = _fn(u, "SetWindowPos", wintypes.BOOL, _P, _P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
        self._mem_dc = _fn(g, "CreateCompatibleDC", _P, _P)
        self._delete_dc = _fn(g, "DeleteDC", wintypes.BOOL, _P)
        self._dib = _fn(g, "CreateDIBSection", _P, _P, _P, wintypes.UINT, _P, _P, wintypes.DWORD)
        self._select = _fn(g, "SelectObject", _P, _P, _P)
        self._delete = _fn(g, "DeleteObject", wintypes.BOOL, _P)
        create = _fn(u, "CreateWindowExW", _P, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                     ctypes.c_int, ctypes.c_int, _P, _P, _P, _P)
        # layered + click-through + no taskbar button + always on top + never takes focus
        self.hwnd = create(0x80000 | 0x20 | 0x80 | 0x8 | 0x08000000, "STATIC", "Orbit brightness", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        self.visible = False

    def draw(self, image: Any, x: int, y: int, alpha: int = 255) -> None:
        w, h = image.size
        r, g, b, a = image.convert("RGBa").split()  # premultiplied, as Windows expects
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()
        screen = self._get_dc(None)
        dc = self._mem_dc(screen)
        info = _BitmapInfo(size=40, width=w, height=-h, planes=1, bits=32)
        bits = _P()
        bmp = self._dib(screen, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        try:
            if not bmp:
                return
            ctypes.memmove(bits, data, len(data))
            old = self._select(dc, bmp)
            pos, src, size, blend = wintypes.POINT(x, y), wintypes.POINT(0, 0), wintypes.SIZE(w, h), _Blend(0, 0, alpha, 1)
            self._update(self.hwnd, screen, ctypes.byref(pos), ctypes.byref(size), dc, ctypes.byref(src), 0, ctypes.byref(blend), 2)
            self._select(dc, old)
        finally:
            if bmp:
                self._delete(bmp)
            self._delete_dc(dc)
            self._release_dc(None, screen)
        if not self.visible:
            self.visible = True
            self._show(self.hwnd, 4)  # without activating
            self._set_pos(self.hwnd, _P(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def hide(self) -> None:
        if self.visible:
            self.visible = False
            self._show(self.hwnd, 0)


def scale_of(rect: tuple[int, int, int, int]) -> float:
    """DPI scale (1.0 = 100%) of the monitor at ``rect``."""
    try:
        at = _fn(ctypes.WinDLL("user32"), "MonitorFromPoint", _P, wintypes.POINT, wintypes.DWORD)
        dpi = _fn(ctypes.WinDLL("shcore"), "GetDpiForMonitor", ctypes.c_long, _P, ctypes.c_int, _P, _P)
        x, y = wintypes.UINT(96), wintypes.UINT(96)
        dpi(at(wintypes.POINT((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2), 2), 0, ctypes.byref(x), ctypes.byref(y))
        return max(1.0, x.value / 96)
    except (OSError, AttributeError):
        return 1.0


def mouse_position() -> tuple[int, int]:
    pt = wintypes.POINT()
    ctypes.WinDLL("user32").GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y
