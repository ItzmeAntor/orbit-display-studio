"""Windows backend: dxva2 DDC/CI, DisplayConfig/GDI, \\.\\LCD, NVAPI, Win32 hooks."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

from ...core.models import ColorHealth, ColorLUT, DisplayMode
from ..base import DisplayControl, GPUControl, Platform, SystemHooks
from . import brightness_keys
from ._win32_display import WinDisplayController, enable_per_monitor_dpi_v2
from ._win32_gpu import NVAPIController
from .ddc import WindowsDDCTransport


class WindowsDisplay(DisplayControl):
    name = "displayconfig+gdi"

    def __init__(self) -> None:
        self.w = WinDisplayController()

    def config_map(self) -> dict[str, dict[str, Any]]:
        out = {}
        for k, v in self.w.get_display_config_map().items():
            v = {kk: vv for kk, vv in v.items() if not kk.startswith("_")}
            out[k] = {
                "connection": v.get("output_technology", "Unknown"),
                "is_internal": v.get("is_internal", False),
                "refresh_hz": v.get("refresh_rate_hz"),
                "bits_per_channel": v.get("bits_per_color_channel", 8),
                "hdr_supported": v.get("hdr_supported", False),
                "hdr_enabled": v.get("hdr_enabled", False),
                "wide_color_supported": v.get("wide_color_supported", False),
                "wide_color_enforced": v.get("wide_color_enforced", False),
                "color_mode": v.get("active_color_mode", "SDR"),
                "sdr_white_nits": v.get("sdr_white_level_nits", 80.0),
            }
        return out

    def dpi_scale(self, native_handle: int) -> int:
        return self.w.get_dpi_scale(native_handle)

    def current_mode(self, device_name: str) -> DisplayMode:
        return self.w.get_current_display_mode(device_name)

    def list_modes(self, device_name: str) -> list[DisplayMode]:
        return self.w.list_display_modes(device_name)

    def set_mode(self, device_name: str, **kw: Any) -> tuple[bool, str]:
        return self.w.set_display_mode(device_name, **kw)

    def set_hdr(self, device_name: str, enabled: bool) -> tuple[bool, str]:
        return self.w.set_hdr(device_name, enabled)

    def get_sdr_brightness(self, device_name: str) -> dict[str, Any]:
        res = self.w.get_hdr_sdr_brightness(device_name)
        res["supported"] = True
        return res

    def set_sdr_brightness(self, device_name: str, pct: int, *, native_handle: int = 0, lut_fallback: bool = True) -> tuple[bool, str]:
        return self.w.set_hdr_sdr_brightness(device_name, pct, hmonitor=native_handle or None, use_lut_fallback=lut_fallback)

    def get_backlight(self, device_name: str = "") -> dict[str, Any]:
        return self.w.get_internal_brightness()

    def set_backlight(self, pct: int, device_name: str = "") -> tuple[bool, str]:
        return self.w.set_internal_brightness(pct)

    def get_lut(self, device_name: str) -> ColorLUT:
        return self.w.get_lut_state(device_name)

    def apply_lut(self, device_name: str, lut: ColorLUT) -> tuple[bool, str]:
        return self.w.apply_software_lut(device_name, lut)

    def reset_lut(self, device_name: str) -> tuple[bool, str]:
        return self.w.reset_lut(device_name)

    def color_health(self, monitor_id: str, device_name: str, *, device_id: str = "", gpu_color: dict[str, Any] | None = None) -> ColorHealth:
        return self.w.get_color_pipeline_health(monitor_id, device_name, device_id=device_id, nvapi_info=gpu_color)

    def reset_color_state(self, device_name: str) -> tuple[bool, str]:
        return self.w.reset_windows_color_state(device_name)


class WindowsGPU(GPUControl):
    name = "nvapi"

    def __init__(self) -> None:
        self.nv = NVAPIController()

    def display_color(self, device_name: str) -> dict[str, Any]:
        return self.nv.get_display_color(device_name)

    def set_vibrance(self, device_name: str, level: int) -> tuple[bool, str]:
        return self.nv.set_digital_vibrance(device_name, level)

    def set_hue(self, device_name: str, angle: int) -> tuple[bool, str]:
        return self.nv.set_hue_angle(device_name, angle)


# ---------------------------------------------------------------------------
# Win32 system hooks: foreground process, RegisterHotKey, WM_DISPLAYCHANGE / resume
# ---------------------------------------------------------------------------

_user32 = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = ctypes.c_void_p
_user32.DefWindowProcW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
_user32.DefWindowProcW.restype = ctypes.c_ssize_t
_user32.RegisterClassW.argtypes = [ctypes.c_void_p]
_user32.RegisterClassW.restype = wintypes.ATOM
_user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
_user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
_user32.CreateWindowExW.restype = ctypes.c_void_p
_user32.DestroyWindow.argtypes = [ctypes.c_void_p]
_user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = ctypes.c_int
_user32.TranslateMessage.argtypes = [ctypes.c_void_p]
_user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
_user32.DispatchMessageW.restype = ctypes.c_ssize_t
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
_user32.GetForegroundWindow.restype = ctypes.c_void_p
_user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = ctypes.c_void_p
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]

WM_DISPLAYCHANGE, WM_POWERBROADCAST, WM_HOTKEY, WM_QUIT = 0x007E, 0x0218, 0x0312, 0x0012
PBT_RESUME = (0x0007, 0x0012)
MODS = {"CTRL": 0x2, "CONTROL": 0x2, "ALT": 0x1, "SHIFT": 0x4, "WIN": 0x8, "SUPER": 0x8, "META": 0x8, "CMD": 0x8}
VK = {"UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27, "SPACE": 0x20, "ENTER": 0x0D, "TAB": 0x09, "ESC": 0x1B,
      "HOME": 0x24, "END": 0x23, "PGUP": 0x21, "PGDN": 0x22, "PLUS": 0xBB, "MINUS": 0xBD,
      **{f"F{i}": 0x6F + i for i in range(1, 13)}, **{str(i): ord(str(i)) for i in range(10)},
      **{chr(c): c for c in range(ord("A"), ord("Z") + 1)}}


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    """Modifiers and key code for RegisterHotKey, or None if Orbit must not register it.

    Windows takes a registered key away from every program, so a plain letter (or Shift + letter)
    would stop working for typing. Only F1-F12 may stand without Ctrl, Alt or Win."""
    parts = [p.strip().upper() for p in (combo or "").split("+") if p.strip()]
    mods, vk = 0, None
    for p in parts:
        if p in MODS:
            mods |= MODS[p]
        elif p in VK:
            vk = VK[p]
        else:
            return None
    if vk is None or not (mods & ~MODS["SHIFT"] or VK["F1"] <= vk <= VK["F12"]):
        return None
    return mods | 0x4000, vk  # MOD_NOREPEAT


class WindowsHooks(SystemHooks):
    name = "win32"
    supports_hotkeys = True
    supports_brightness_keys = True

    def __init__(self) -> None:
        self._tid = 0
        self._keys_tid = 0
        self.failed_hotkeys: list[str] = []  # shortcuts another program already owns

    def watch_brightness_keys(self, on_panel: Callable[[int], None], on_key: Callable[[tuple[int, bool], bool], None],
                              on_display: Callable[[], None], stop: Any) -> None:
        brightness_keys.repair_popup()
        brightness_keys.watch(on_panel, on_key, on_display, stop, lambda tid: setattr(self, "_keys_tid", tid))

    def wake_brightness_keys(self) -> None:
        if self._keys_tid:
            _user32.PostThreadMessageW(self._keys_tid, WM_QUIT, 0, 0)

    def cover_brightness_popup(self, on: bool) -> None:
        brightness_keys.cover_popup() if on else brightness_keys.uncover_popup()

    def monitor_under_mouse(self) -> str:
        return brightness_keys.monitor_under_mouse()

    def foreground_app(self) -> str:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        hp = _kernel32.OpenProcess(0x1000, False, pid.value)
        if not hp:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            if _kernel32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name
        finally:
            _kernel32.CloseHandle(hp)
        return ""

    def run_event_loop(self, hotkeys: list[tuple[int, str]], on_hotkey: Callable[[int], None],
                       on_topology: Callable[[str], None], stop: Any) -> list[int]:
        self._tid = _kernel32.GetCurrentThreadId()
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

        def _proc(hw: Any, msg: int, wp: int, lp: int) -> int:
            if msg == WM_POWERBROADCAST and wp in PBT_RESUME:
                on_topology("power_resume")
            elif msg == WM_DISPLAYCHANGE:
                on_topology("display_change")
            return _user32.DefWindowProcW(hw, msg, wp, lp)

        cb = WNDPROC(_proc)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                        ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p),
                        ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        hinst = _kernel32.GetModuleHandleW(None)
        cls = f"OrbitDisplayHooks_{self._tid}"
        wc = WNDCLASSW()
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = cb, hinst, cls
        _user32.RegisterClassW(ctypes.byref(wc))
        hwnd = _user32.CreateWindowExW(0, cls, "OrbitHooks", 0, 0, 0, 0, 0, None, None, hinst, None)
        registered: list[int] = []
        self.failed_hotkeys = []
        try:
            for hk_id, combo in hotkeys:
                parsed = parse_hotkey(combo)
                if parsed and _user32.RegisterHotKey(hwnd, hk_id, parsed[0], parsed[1]):
                    registered.append(hk_id)
                else:
                    self.failed_hotkeys.append(combo)
            msg = wintypes.MSG()
            while not stop.is_set() and _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    on_hotkey(int(msg.wParam))
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            for hk in registered:
                _user32.UnregisterHotKey(hwnd, hk)
            if hwnd:
                _user32.DestroyWindow(hwnd)
            _user32.UnregisterClassW(cls, hinst)
            self._tid = 0
        return registered

    def wake_event_loop(self) -> None:
        if self._tid:
            _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)


def create_platform() -> Platform:
    enable_per_monitor_dpi_v2()
    return Platform(name="windows", transport=WindowsDDCTransport(), display=WindowsDisplay(), gpu=WindowsGPU(), system=WindowsHooks())
