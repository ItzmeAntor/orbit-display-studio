"""Win32 display pipeline (ported from Acer Display Studio, vendor-neutral): DisplayConfig, GDI Display Modes, HDR/SDR Boost, \\\\.\\LCD IOCTL, Software LUT, and Color Health."""

from __future__ import annotations

import ctypes
import math
import subprocess
import threading
import winreg
from ctypes import wintypes
from typing import Any

from ...core.color import build_ramp16
from ...core.models import (
    ColorHealth,
    ColorLUT,
    DisplayMode,
    UnsupportedFeatureError,
    ValidationError,
)

_user32 = ctypes.WinDLL("user32")
_gdi32 = ctypes.WinDLL("gdi32")
_kernel32 = ctypes.WinDLL("kernel32")
_dwmapi = ctypes.WinDLL("dwmapi")

try:
    _shcore = ctypes.WinDLL("shcore")
except OSError:
    _shcore = None

# Explicit 64-bit ctypes prototypes so HANDLE / HDC / HMONITOR never truncate to 32-bit c_int
_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
_kernel32.CreateFileW.restype = ctypes.c_void_p

_kernel32.DeviceIoControl.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p,
]
_kernel32.DeviceIoControl.restype = wintypes.BOOL

_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL

_gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
_gdi32.CreateDCW.restype = ctypes.c_void_p

_gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
_gdi32.DeleteDC.restype = wintypes.BOOL

_gdi32.GetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_gdi32.GetDeviceGammaRamp.restype = wintypes.BOOL

_gdi32.SetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_gdi32.SetDeviceGammaRamp.restype = wintypes.BOOL

_gdi32.GetICMProfileW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR]
_gdi32.GetICMProfileW.restype = wintypes.BOOL

_user32.EnumDisplaySettingsExW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_user32.EnumDisplaySettingsExW.restype = wintypes.BOOL

_user32.ChangeDisplaySettingsExW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
_user32.ChangeDisplaySettingsExW.restype = ctypes.c_long

_user32.GetDisplayConfigBufferSizes.argtypes = [wintypes.UINT, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT)]
_user32.GetDisplayConfigBufferSizes.restype = ctypes.c_long

_user32.QueryDisplayConfig.argtypes = [
    wintypes.UINT,
    ctypes.POINTER(wintypes.UINT),
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.UINT),
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_user32.QueryDisplayConfig.restype = ctypes.c_long

_user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.c_void_p]
_user32.DisplayConfigGetDeviceInfo.restype = ctypes.c_long

_user32.DisplayConfigSetDeviceInfo.argtypes = [ctypes.c_void_p]
_user32.DisplayConfigSetDeviceInfo.restype = ctypes.c_long


# ---------------------------------------------------------------------------
# High-DPI Per-Monitor V2 Initialization
# ---------------------------------------------------------------------------

_DPI_INITIALIZED = False


def enable_per_monitor_dpi_v2() -> bool:
    """Enable Per-Monitor V2 DPI awareness safely (idempotent)."""
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED:
        return True
    try:
        fn = _user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        ok = bool(fn(ctypes.c_void_p(-4)))
        _DPI_INITIALIZED = True
        return ok
    except Exception:
        try:
            if _shcore is not None:
                _shcore.SetProcessDpiAwareness(2)
                _DPI_INITIALIZED = True
                return True
        except Exception:
            pass
    return False


enable_per_monitor_dpi_v2()


# ---------------------------------------------------------------------------
# Win32 Constants & Structures
# ---------------------------------------------------------------------------

ENUM_CURRENT_SETTINGS = -1
CDS_UPDATEREGISTRY = 0x00000001
CDS_TEST = 0x00000002
CDS_RESET = 0x40000000
DISP_CHANGE_SUCCESSFUL = 0
DISP_CHANGE_RESTART = 1

DM_DISPLAYORIENTATION = 0x00000080
DM_DISPLAYFIXEDOUTPUT = 0x20000000
DM_BITSPERPEL = 0x00040000
DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
DM_DISPLAYFREQUENCY = 0x00400000

QDC_ONLY_ACTIVE_PATHS = 0x00000002

DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME = 1
DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME = 2
DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO = 9
DISPLAYCONFIG_DEVICE_INFO_SET_ADVANCED_COLOR_STATE = 10
DISPLAYCONFIG_DEVICE_INFO_GET_SDR_WHITE_LEVEL = 11
DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO_2 = 15
DISPLAYCONFIG_DEVICE_INFO_SET_HDR_STATE = 16
DISPLAYCONFIG_DEVICE_INFO_SET_WCG_STATE = 17

DISPLAYCONFIG_OUTPUT_TECH_NAMES: dict[int, str] = {
    0xFFFFFFFF: "Other",
    0: "HD15 (VGA)",
    1: "S-Video",
    2: "Composite",
    3: "Component",
    4: "DVI",
    5: "HDMI",
    6: "LVDS",
    8: "D-Jpn",
    9: "SDI",
    10: "DisplayPort (External)",
    11: "DisplayPort (Embedded)",
    12: "UDI (External)",
    13: "UDI (Embedded)",
    14: "SDTV Dongle",
    15: "Miracast",
    16: "Indirect Wired",
    0x80000000: "Internal Panel",
}

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
IOCTL_VIDEO_QUERY_DISPLAY_BRIGHTNESS = 0x00230498
IOCTL_VIDEO_SET_DISPLAY_BRIGHTNESS = 0x0023049C


class POINTL(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPosition", POINTL),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class DISPLAYCONFIG_RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", wintypes.UINT), ("Denominator", wintypes.UINT)]


class DISPLAYCONFIG_PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", wintypes.UINT),
        ("modeInfoIdx", wintypes.UINT),
        ("statusFlags", wintypes.UINT),
    ]


class DISPLAYCONFIG_PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", wintypes.UINT),
        ("modeInfoIdx", wintypes.UINT),
        ("outputTechnology", wintypes.UINT),
        ("rotation", wintypes.UINT),
        ("scaling", wintypes.UINT),
        ("refreshRate", DISPLAYCONFIG_RATIONAL),
        ("scanLineOrdering", wintypes.UINT),
        ("targetAvailable", wintypes.BOOL),
        ("statusFlags", wintypes.UINT),
    ]


class DISPLAYCONFIG_PATH_INFO(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", DISPLAYCONFIG_PATH_SOURCE_INFO),
        ("targetInfo", DISPLAYCONFIG_PATH_TARGET_INFO),
        ("flags", wintypes.UINT),
    ]


class DISPLAYCONFIG_DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.INT),
        ("size", wintypes.UINT),
        ("adapterId", LUID),
        ("id", wintypes.UINT),
    ]


class DISPLAYCONFIG_SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("viewGdiDeviceName", ctypes.c_wchar * 32),
    ]


class DISPLAYCONFIG_TARGET_DEVICE_NAME_FLAGS(ctypes.Structure):
    _fields_ = [("value", wintypes.UINT)]


class DISPLAYCONFIG_TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("flags", DISPLAYCONFIG_TARGET_DEVICE_NAME_FLAGS),
        ("outputTechnology", wintypes.UINT),
        ("edidManufactureId", wintypes.USHORT),
        ("edidProductCodeId", wintypes.USHORT),
        ("connectorInstance", wintypes.UINT),
        ("monitorFriendlyDeviceName", ctypes.c_wchar * 64),
        ("monitorDevicePath", ctypes.c_wchar * 128),
    ]


class DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", wintypes.UINT),
        ("colorEncoding", wintypes.INT),
        ("bitsPerColorChannel", wintypes.UINT),
    ]


class DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO_2(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", wintypes.UINT),
        ("colorEncoding", wintypes.INT),
        ("bitsPerColorChannel", wintypes.UINT),
        ("activeColorMode", wintypes.INT),
    ]


class DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", wintypes.UINT),
    ]


class DISPLAYCONFIG_SET_HDR_STATE(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", wintypes.UINT),
    ]


class DISPLAYCONFIG_SDR_WHITE_LEVEL(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("SDRWhiteLevel", wintypes.ULONG),
    ]


class DISPLAY_BRIGHTNESS(ctypes.Structure):
    _fields_ = [
        ("ucDisplayPolicy", ctypes.c_ubyte),
        ("ucACBrightness", ctypes.c_ubyte),
        ("ucDCBrightness", ctypes.c_ubyte),
    ]


RampArray = (wintypes.WORD * 256) * 3


class WinDisplayController:
    """Thread-safe controller for Windows DisplayConfig, GDI modes, HDR/SDR Boost, \\\\.\\LCD, and LUTs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._lut_states: dict[str, ColorLUT] = {}
        self._hdr_boost_cache: dict[str, int] = {}

        # Resolve dwmapi ordinal 171 (DwmpSDRToHDRBoost) if available
        self._dwm_sdr_boost = None
        try:
            _kernel32.GetProcAddress.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
            _kernel32.GetProcAddress.restype = ctypes.c_void_p
            addr = _kernel32.GetProcAddress(_dwmapi._handle, 171)
            if addr:
                self._dwm_sdr_boost = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HMONITOR, ctypes.c_double)(addr)
        except Exception:
            self._dwm_sdr_boost = None

    @staticmethod
    def _norm(device_name: str) -> str:
        return (device_name or "").strip().upper()

    def get_dpi_scale(self, hmonitor: int) -> int:
        if _shcore is not None and hmonitor:
            try:
                scale = wintypes.UINT(100)
                hr = _shcore.GetScaleFactorForMonitor(wintypes.HMONITOR(hmonitor), ctypes.byref(scale))
                if hr == 0 and scale.value >= 100:
                    return int(scale.value)
            except Exception:
                pass
        return 100

    # -----------------------------------------------------------------------
    # Display Modes (GDI EnumDisplaySettingsExW / ChangeDisplaySettingsExW)
    # -----------------------------------------------------------------------

    def get_current_display_mode(self, device_name: str) -> DisplayMode:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if not _user32.EnumDisplaySettingsExW(device_name, ENUM_CURRENT_SETTINGS, ctypes.byref(dm), 0):
            raise UnsupportedFeatureError(f"Unable to read current display mode for {device_name}")
        return DisplayMode(
            width=int(dm.dmPelsWidth),
            height=int(dm.dmPelsHeight),
            refresh_rate=int(dm.dmDisplayFrequency),
            bits_per_pixel=int(dm.dmBitsPerPel),
            orientation=int(dm.dmDisplayOrientation),
            scaling_mode=int(dm.dmDisplayFixedOutput),
            is_current=True,
        )

    def list_display_modes(self, device_name: str) -> list[DisplayMode]:
        cur = self.get_current_display_mode(device_name)
        seen: dict[tuple[int, int, int, int], DisplayMode] = {}
        idx = 0
        while True:
            dm = DEVMODEW()
            dm.dmSize = ctypes.sizeof(DEVMODEW)
            if not _user32.EnumDisplaySettingsExW(device_name, idx, ctypes.byref(dm), 0):
                break
            idx += 1
            if dm.dmBitsPerPel < 32:
                continue
            key = (int(dm.dmPelsWidth), int(dm.dmPelsHeight), int(dm.dmDisplayFrequency), int(dm.dmBitsPerPel))
            is_cur = (
                key[0] == cur.width
                and key[1] == cur.height
                and key[2] == cur.refresh_rate
            )
            if key not in seen or is_cur:
                seen[key] = DisplayMode(
                    width=key[0],
                    height=key[1],
                    refresh_rate=key[2],
                    bits_per_pixel=key[3],
                    orientation=cur.orientation,
                    scaling_mode=int(dm.dmDisplayFixedOutput),
                    is_current=is_cur,
                )

        modes = list(seen.values())
        modes.sort(key=lambda m: (m.width * m.height, m.refresh_rate), reverse=True)
        return modes

    def set_display_mode(
        self,
        device_name: str,
        *,
        width: int | None = None,
        height: int | None = None,
        refresh_rate: int | None = None,
        orientation: int | None = None,
        scaling_mode: int | None = None,
        test_only: bool = False,
    ) -> tuple[bool, str]:
        with self._lock:
            dm = DEVMODEW()
            dm.dmSize = ctypes.sizeof(DEVMODEW)
            if not _user32.EnumDisplaySettingsExW(device_name, ENUM_CURRENT_SETTINGS, ctypes.byref(dm), 0):
                raise UnsupportedFeatureError(f"Display {device_name} not found")

            cur_orient = int(dm.dmDisplayOrientation)
            fields = 0

            def _to_int(val: Any, name: str) -> int:
                if isinstance(val, bool):
                    raise ValidationError(f"'{name}' must be an integer (got {val!r})")
                try:
                    return int(val)
                except (TypeError, ValueError) as exc:
                    raise ValidationError(f"'{name}' must be an integer (got {val!r})") from exc

            if width is not None:
                w = _to_int(width, "width")
                if w < 320 or w > 16384:
                    raise ValidationError(f"Invalid display width: {width}")
                dm.dmPelsWidth = w
                fields |= DM_PELSWIDTH
            if height is not None:
                h = _to_int(height, "height")
                if h < 200 or h > 16384:
                    raise ValidationError(f"Invalid display height: {height}")
                dm.dmPelsHeight = h
                fields |= DM_PELSHEIGHT
            if refresh_rate is not None:
                hz = _to_int(refresh_rate, "refresh_rate")
                if hz < 23 or hz > 1000:
                    raise ValidationError(f"Invalid refresh rate: {refresh_rate}")
                dm.dmDisplayFrequency = hz
                fields |= DM_DISPLAYFREQUENCY
            if orientation is not None:
                ori = _to_int(orientation, "orientation")
                if ori not in (0, 1, 2, 3):
                    raise ValidationError(f"Orientation must be 0..3 (got {orientation})")
                # Swap width/height when crossing landscape <-> portrait if dimensions were not explicitly given
                if width is None and height is None and ((cur_orient % 2) != (ori % 2)):
                    dm.dmPelsWidth, dm.dmPelsHeight = dm.dmPelsHeight, dm.dmPelsWidth
                    fields |= DM_PELSWIDTH | DM_PELSHEIGHT
                dm.dmDisplayOrientation = ori
                fields |= DM_DISPLAYORIENTATION
            if scaling_mode is not None:
                sm = _to_int(scaling_mode, "scaling_mode")
                if sm not in (0, 1, 2):
                    raise ValidationError(f"Scaling mode must be 0, 1, or 2 (got {scaling_mode})")
                dm.dmDisplayFixedOutput = sm
                fields |= DM_DISPLAYFIXEDOUTPUT

            if fields == 0:
                return True, "No display mode changes requested"

            # Fast no-op check when target already matches active settings
            cur_dm = DEVMODEW()
            cur_dm.dmSize = ctypes.sizeof(DEVMODEW)
            _user32.EnumDisplaySettingsExW(device_name, ENUM_CURRENT_SETTINGS, ctypes.byref(cur_dm), 0)
            already_active = (
                int(dm.dmPelsWidth) == int(cur_dm.dmPelsWidth)
                and int(dm.dmPelsHeight) == int(cur_dm.dmPelsHeight)
                and int(dm.dmDisplayFrequency) == int(cur_dm.dmDisplayFrequency)
                and int(dm.dmDisplayOrientation) == int(cur_dm.dmDisplayOrientation)
                and int(dm.dmDisplayFixedOutput) == int(cur_dm.dmDisplayFixedOutput)
            )
            if already_active and not test_only:
                return True, f"Display mode already active: {dm.dmPelsWidth}x{dm.dmPelsHeight}@{dm.dmDisplayFrequency}Hz (orient={dm.dmDisplayOrientation})"

            dm.dmDriverExtra = 0
            dm.dmFields |= fields
            flags = CDS_TEST if test_only else CDS_UPDATEREGISTRY
            rc = _user32.ChangeDisplaySettingsExW(device_name, ctypes.byref(dm), None, flags, None)
            if rc == DISP_CHANGE_SUCCESSFUL:
                verb = "Mode supported (test only)" if test_only else "Display mode applied"
                return True, f"{verb}: {dm.dmPelsWidth}x{dm.dmPelsHeight}@{dm.dmDisplayFrequency}Hz (orient={dm.dmDisplayOrientation})"
            if rc == DISP_CHANGE_RESTART:
                return True, "Display mode staged (requires restart)"
            if rc == -1 and test_only and already_active:
                return True, f"Mode supported (currently active): {dm.dmPelsWidth}x{dm.dmPelsHeight}@{dm.dmDisplayFrequency}Hz"
            return False, f"ChangeDisplaySettingsExW failed with code {rc}"

    # -----------------------------------------------------------------------
    # DisplayConfig: Paths, HDR, WCG/ACM, SDR White Level
    # -----------------------------------------------------------------------

    def _query_active_paths(self) -> list[DISPLAYCONFIG_PATH_INFO]:
        num_paths = wintypes.UINT(0)
        num_modes = wintypes.UINT(0)
        rc = _user32.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(num_paths), ctypes.byref(num_modes))
        if rc != 0 or num_paths.value == 0:
            return []
        paths = (DISPLAYCONFIG_PATH_INFO * num_paths.value)()
        modes = (ctypes.c_byte * (64 * max(1, num_modes.value)))()
        rc = _user32.QueryDisplayConfig(
            QDC_ONLY_ACTIVE_PATHS,
            ctypes.byref(num_paths),
            paths,
            ctypes.byref(num_modes),
            modes,
            None,
        )
        if rc != 0:
            return []
        return [paths[i] for i in range(num_paths.value)]

    def get_display_config_map(self) -> dict[str, dict[str, Any]]:
        """Query DisplayConfig info keyed by normalized GDI device name."""
        with self._lock:
            out: dict[str, dict[str, Any]] = {}
            for path in self._query_active_paths():
                src_name = DISPLAYCONFIG_SOURCE_DEVICE_NAME()
                src_name.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME
                src_name.header.size = ctypes.sizeof(src_name)
                src_name.header.adapterId = path.sourceInfo.adapterId
                src_name.header.id = path.sourceInfo.id
                if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(src_name)) != 0:
                    continue

                gdi_dev = src_name.viewGdiDeviceName
                norm = self._norm(gdi_dev)

                tech_val = int(path.targetInfo.outputTechnology)
                tech_name = DISPLAYCONFIG_OUTPUT_TECH_NAMES.get(tech_val, f"0x{tech_val:X}")
                is_internal = tech_val in (6, 11, 13, 0x80000000)

                denom = max(1, int(path.targetInfo.refreshRate.Denominator))
                refresh_hz = round(float(path.targetInfo.refreshRate.Numerator) / denom, 3)

                # Query Windows 11 24H2+ Advanced Color Info 2 first, fallback to legacy type 9
                hdr_supported = False
                hdr_enabled = False
                wide_color_supported = False
                wide_color_enforced = False
                active_mode_str = "SDR"
                bpc = 8

                ac2 = DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO_2()
                ac2.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO_2
                ac2.header.size = ctypes.sizeof(ac2)
                ac2.header.adapterId = path.targetInfo.adapterId
                ac2.header.id = path.targetInfo.id
                if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(ac2)) == 0:
                    v = int(ac2.value)
                    bpc = int(ac2.bitsPerColorChannel or 8)
                    hdr_supported = bool(v & 0x10)
                    wide_color_supported = bool(v & 0x40)
                    wide_color_user = bool(v & 0x80)
                    hdr_user = bool(v & 0x20)
                    mode_map = {0: "SDR", 1: "WCG", 2: "HDR"}
                    active_mode_str = mode_map.get(int(ac2.activeColorMode), "SDR")
                    hdr_enabled = (int(ac2.activeColorMode) == 2) or hdr_user
                    wide_color_enforced = (int(ac2.activeColorMode) == 1) or wide_color_user
                else:
                    ac = DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO()
                    ac.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO
                    ac.header.size = ctypes.sizeof(ac)
                    ac.header.adapterId = path.targetInfo.adapterId
                    ac.header.id = path.targetInfo.id
                    if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(ac)) == 0:
                        v = int(ac.value)
                        bpc = int(ac.bitsPerColorChannel or 8)
                        hdr_supported = bool(v & 0x01)
                        hdr_enabled = bool(v & 0x02)
                        wide_color_enforced = bool(v & 0x04)
                        wide_color_supported = hdr_supported or wide_color_enforced
                        active_mode_str = "HDR" if hdr_enabled else ("WCG" if wide_color_enforced else "SDR")

                # Legacy type 9 also exposes wideColorEnforced if activeColorMode is SDR on Win11
                if not wide_color_enforced:
                    ac_leg = DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO()
                    ac_leg.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO
                    ac_leg.header.size = ctypes.sizeof(ac_leg)
                    ac_leg.header.adapterId = path.targetInfo.adapterId
                    ac_leg.header.id = path.targetInfo.id
                    if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(ac_leg)) == 0:
                        if ac_leg.value & 0x04:
                            wide_color_supported = True

                # SDR White Level (1000 = 80 nits, 6000 = 480 nits)
                sdr_nits = 80.0
                sw = DISPLAYCONFIG_SDR_WHITE_LEVEL()
                sw.header.type = DISPLAYCONFIG_DEVICE_INFO_GET_SDR_WHITE_LEVEL
                sw.header.size = ctypes.sizeof(sw)
                sw.header.adapterId = path.targetInfo.adapterId
                sw.header.id = path.targetInfo.id
                if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(sw)) == 0 and sw.SDRWhiteLevel >= 1000:
                    sdr_nits = round((sw.SDRWhiteLevel / 1000.0) * 80.0, 1)

                out[norm] = {
                    "device_name": gdi_dev,
                    "adapter_luid": (int(path.targetInfo.adapterId.LowPart), int(path.targetInfo.adapterId.HighPart)),
                    "source_id": int(path.sourceInfo.id),
                    "target_id": int(path.targetInfo.id),
                    "output_technology": tech_name,
                    "is_internal": is_internal,
                    "refresh_rate_hz": refresh_hz,
                    "bits_per_color_channel": bpc,
                    "hdr_supported": hdr_supported,
                    "hdr_enabled": hdr_enabled,
                    "wide_color_supported": wide_color_supported,
                    "wide_color_enforced": wide_color_enforced,
                    "active_color_mode": active_mode_str,
                    "sdr_white_level_nits": sdr_nits,
                    "_raw_adapter_id": path.targetInfo.adapterId,
                }
            return out

    def set_hdr(self, device_name: str, enabled: bool) -> tuple[bool, str]:
        with self._lock:
            cfg = self.get_display_config_map().get(self._norm(device_name))
            if cfg is None:
                raise UnsupportedFeatureError(f"DisplayConfig path not found for {device_name}")

            if not cfg["hdr_supported"]:
                raise UnsupportedFeatureError(
                    f"Display {device_name} does not report Windows HDR10 support in DisplayConfig "
                    f"(active mode: {cfg['active_color_mode']}, WCG supported={cfg['wide_color_supported']})"
                )

            # Try Win11 24H2+ SET_HDR_STATE first, fallback to legacy SET_ADVANCED_COLOR_STATE
            pkt = DISPLAYCONFIG_SET_HDR_STATE()
            pkt.header.type = DISPLAYCONFIG_DEVICE_INFO_SET_HDR_STATE
            pkt.header.size = ctypes.sizeof(pkt)
            pkt.header.adapterId = cfg["_raw_adapter_id"]
            pkt.header.id = cfg["target_id"]
            pkt.value = 1 if enabled else 0
            rc = _user32.DisplayConfigSetDeviceInfo(ctypes.byref(pkt))
            if rc != 0:
                leg = DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE()
                leg.header.type = DISPLAYCONFIG_DEVICE_INFO_SET_ADVANCED_COLOR_STATE
                leg.header.size = ctypes.sizeof(leg)
                leg.header.adapterId = cfg["_raw_adapter_id"]
                leg.header.id = cfg["target_id"]
                leg.value = 1 if enabled else 0
                rc = _user32.DisplayConfigSetDeviceInfo(ctypes.byref(leg))

            if rc == 0:
                return True, f"Windows HDR {'enabled' if enabled else 'disabled'} for {device_name}"
            return False, f"DisplayConfigSetDeviceInfo(HDR) failed with code {rc}"

    def set_wcg_acm(self, device_name: str, enabled: bool) -> tuple[bool, str]:
        """Toggle Windows 11 Auto Color Management (WCG) when supported."""
        with self._lock:
            cfg = self.get_display_config_map().get(self._norm(device_name))
            if cfg is None:
                raise UnsupportedFeatureError(f"DisplayConfig path not found for {device_name}")
            if not cfg["wide_color_supported"]:
                raise UnsupportedFeatureError(f"Display {device_name} does not support Windows 11 WCG/ACM")

            pkt = DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE()
            pkt.header.type = DISPLAYCONFIG_DEVICE_INFO_SET_WCG_STATE
            pkt.header.size = ctypes.sizeof(pkt)
            pkt.header.adapterId = cfg["_raw_adapter_id"]
            pkt.header.id = cfg["target_id"]
            pkt.value = 1 if enabled else 0
            rc = _user32.DisplayConfigSetDeviceInfo(ctypes.byref(pkt))
            if rc == 0:
                return True, f"Windows WCG/ACM {'enabled' if enabled else 'disabled'} for {device_name}"
            return False, f"DisplayConfigSetDeviceInfo(WCG) failed with code {rc}"

    # -----------------------------------------------------------------------
    # Native HDR SDR Content Brightness (dwmapi ordinal 171 + LUT fallback)
    # -----------------------------------------------------------------------

    def get_hdr_sdr_brightness(self, device_name: str) -> dict[str, Any]:
        norm = self._norm(device_name)
        cfg = self.get_display_config_map().get(norm)
        nits = float(cfg["sdr_white_level_nits"]) if cfg else 80.0
        # 80..480 nits -> 0..100%
        pct = int(round(max(0.0, min(100.0, (nits - 80.0) / 4.0))))
        if norm in self._hdr_boost_cache:
            pct = self._hdr_boost_cache[norm]
            nits = round(80.0 + pct * 4.0, 1)
        return {
            "device_name": device_name,
            "level_pct": pct,
            "nits": nits,
            "hdr_enabled": bool(cfg["hdr_enabled"]) if cfg else False,
            "dwmapi_boost_available": self._dwm_sdr_boost is not None,
        }

    def set_hdr_sdr_brightness(
        self,
        device_name: str,
        level_pct: int,
        *,
        hmonitor: int | None = None,
        use_lut_fallback: bool = True,
    ) -> tuple[bool, str]:
        pct = max(0, min(100, int(level_pct)))
        norm = self._norm(device_name)
        boost = 1.0 + (pct / 100.0) * 5.0  # 1.0 (80 nits) .. 6.0 (480 nits)
        nits = round(80.0 * boost, 1)

        with self._lock:
            if self._dwm_sdr_boost is not None and hmonitor:
                try:
                    hr = int(self._dwm_sdr_boost(wintypes.HMONITOR(hmonitor), ctypes.c_double(boost)))
                    if hr == 0:
                        self._hdr_boost_cache[norm] = pct
                        return True, f"HDR SDR Content Brightness set to {pct}% ({nits:.0f} nits, DwmpSDRToHDRBoost)"
                except Exception:
                    pass

            if use_lut_fallback:
                cur = self.get_lut_state(device_name)
                new_state = ColorLUT(
                    enabled=True,
                    brightness=max(20, pct),
                    contrast=cur.contrast,
                    gamma=cur.gamma,
                    color_temp_k=cur.color_temp_k,
                    blue_light_filter=cur.blue_light_filter,
                    black_boost=cur.black_boost,
                    vibrance=cur.vibrance,
                    red_gain=cur.red_gain,
                    green_gain=cur.green_gain,
                    blue_gain=cur.blue_gain,
                    red_offset=cur.red_offset,
                    green_offset=cur.green_offset,
                    blue_offset=cur.blue_offset,
                )
                ok, msg = self.apply_software_lut(device_name, new_state)
                if ok:
                    self._hdr_boost_cache[norm] = pct
                    return True, f"HDR SDR Content Brightness approximated via Software LUT ({pct}%)"
                return False, msg

            return False, "DwmpSDRToHDRBoost unavailable and LUT fallback disabled"

    # -----------------------------------------------------------------------
    # Internal Panel Brightness (\\.\LCD DeviceIoControl <1ms + WMI Fallback)
    # -----------------------------------------------------------------------

    def get_internal_brightness(self) -> dict[str, Any]:
        """Query internal panel brightness via \\\\.\\LCD IOCTL (~0.1ms) with WMI fallback."""
        with self._lock:
            h_lcd = _kernel32.CreateFileW(
                "\\\\.\\LCD",
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if h_lcd not in (None, 0, INVALID_HANDLE_VALUE, -1):
                try:
                    info = DISPLAY_BRIGHTNESS()
                    bytes_ret = wintypes.DWORD(0)
                    ok = _kernel32.DeviceIoControl(
                        h_lcd,
                        IOCTL_VIDEO_QUERY_DISPLAY_BRIGHTNESS,
                        None,
                        0,
                        ctypes.byref(info),
                        ctypes.sizeof(info),
                        ctypes.byref(bytes_ret),
                        None,
                    )
                    if ok and bytes_ret.value >= 3:
                        # policy 1=AC, 2=DC, 3=AC+DC
                        val = int(info.ucACBrightness if info.ucDisplayPolicy != 2 else info.ucDCBrightness)
                        return {
                            "supported": True,
                            "brightness": max(0, min(100, val)),
                            "ac_brightness": int(info.ucACBrightness),
                            "dc_brightness": int(info.ucDCBrightness),
                            "policy": int(info.ucDisplayPolicy),
                            "method": "lcd_ioctl",
                        }
                finally:
                    _kernel32.CloseHandle(h_lcd)

            # Fallback to PowerShell WMI
            try:
                proc = subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1 -ExpandProperty CurrentBrightness)",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=3.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.returncode == 0 and proc.stdout.strip().isdigit():
                    val = max(0, min(100, int(proc.stdout.strip())))
                    return {
                        "supported": True,
                        "brightness": val,
                        "ac_brightness": val,
                        "dc_brightness": val,
                        "policy": 3,
                        "method": "wmi",
                    }
            except Exception:
                pass

            return {"supported": False, "brightness": 0, "method": "unavailable"}

    def set_internal_brightness(self, level_pct: int) -> tuple[bool, str]:
        """Set internal panel brightness via \\\\.\\LCD IOCTL (<1ms) with WMI fallback."""
        pct = max(0, min(100, int(level_pct)))
        with self._lock:
            h_lcd = _kernel32.CreateFileW(
                "\\\\.\\LCD",
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if h_lcd not in (None, 0, INVALID_HANDLE_VALUE, -1):
                try:
                    info = DISPLAY_BRIGHTNESS(3, pct, pct)
                    bytes_ret = wintypes.DWORD(0)
                    ok = _kernel32.DeviceIoControl(
                        h_lcd,
                        IOCTL_VIDEO_SET_DISPLAY_BRIGHTNESS,
                        ctypes.byref(info),
                        ctypes.sizeof(info),
                        None,
                        0,
                        ctypes.byref(bytes_ret),
                        None,
                    )
                    if ok:
                        return True, f"Internal panel brightness set to {pct}% via \\\\.\\LCD IOCTL"
                finally:
                    _kernel32.CloseHandle(h_lcd)

            # WMI fallback
            try:
                proc = subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1) | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=0;Brightness={pct}}} | Out-Null",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=4.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.returncode == 0:
                    return True, f"Internal panel brightness set to {pct}% via WMI"
            except Exception as exc:
                return False, f"Internal brightness update failed: {exc}"

            return False, "Internal brightness control unavailable"

    # Keep legacy aliases for convenience
    def get_wmi_brightness(self) -> int:
        info = self.get_internal_brightness()
        if not info.get("supported"):
            raise UnsupportedFeatureError("Internal panel brightness control unavailable")
        return int(info["brightness"])

    def set_wmi_brightness(self, level_pct: int) -> tuple[bool, str]:
        return self.set_internal_brightness(level_pct)

    # -----------------------------------------------------------------------
    # 256-Step GDI Software LUT (SetDeviceGammaRamp / GetDeviceGammaRamp)
    # -----------------------------------------------------------------------

    def _read_raw_gamma_ramp(self, device_name: str) -> RampArray | None:
        hdc = _gdi32.CreateDCW("DISPLAY", device_name, None, None)
        if not hdc:
            return None
        try:
            ramp = RampArray()
            if _gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(ramp)):
                return ramp
            return None
        finally:
            _gdi32.DeleteDC(hdc)

    def is_gdi_lut_modified(self, device_name: str) -> bool:
        ramp = self._read_raw_gamma_ramp(device_name)
        if ramp is None:
            return False
        # Compare against Windows standard linear ramp (i * 256 or i * 257)
        max_diff = 0
        for ch in range(3):
            for i in range(0, 256, 8):
                expected = i * 256
                diff = abs(int(ramp[ch][i]) - expected)
                if diff > max_diff:
                    max_diff = diff
        return max_diff > 600

    def get_lut_state(self, device_name: str) -> ColorLUT:
        norm = self._norm(device_name)
        with self._lock:
            if norm in self._lut_states:
                return ColorLUT.from_any(self._lut_states[norm])
            modified = self.is_gdi_lut_modified(device_name)
            return ColorLUT(enabled=modified)

    def apply_software_lut(self, device_name: str, state: ColorLUT | dict[str, Any]) -> tuple[bool, str]:
        lut = ColorLUT.from_any(state)
        norm = self._norm(device_name)
        tables = build_ramp16(lut)

        ramp = RampArray()
        for ch in range(3):
            for i in range(256):
                ramp[ch][i] = int(tables[ch][i])

        with self._lock:
            hdc = _gdi32.CreateDCW("DISPLAY", device_name, None, None)
            if not hdc:
                return False, f"CreateDCW failed for {device_name}"
            try:
                ok = bool(_gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(ramp)))
                if not ok:
                    return False, f"SetDeviceGammaRamp rejected ramp for {device_name}"
                self._lut_states[norm] = lut
                if lut.enabled:
                    return True, f"Software LUT applied to {device_name} (bright={lut.brightness}%, gamma={lut.gamma}, {lut.color_temp_k}K)"
                return True, f"Software LUT reset to identity on {device_name}"
            finally:
                _gdi32.DeleteDC(hdc)

    def reset_lut(self, device_name: str) -> tuple[bool, str]:
        return self.apply_software_lut(device_name, ColorLUT(enabled=False))

    # -----------------------------------------------------------------------
    # Hybrid Color Pipeline Health Detector (Night Light, ACM, ICC, LUT, NVAPI, HDR)
    # -----------------------------------------------------------------------

    def is_night_light_enabled(self) -> bool:
        reg_path = (
            r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store\DefaultAccount\Current"
            r"\default$windows.data.bluelightreduction.bluelightreductionstate"
            r"\windows.data.bluelightreduction.bluelightreductionstate"
        )
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as k:
                data, _ = winreg.QueryValueEx(k, "Data")
                if isinstance(data, (bytes, bytearray)) and len(data) > 18:
                    return data[18] == 0x15
        except OSError:
            pass
        return False

    def get_default_icc_profile(self, device_name: str) -> str:
        """Query active GDI ICM/ICC profile path cleanly in <1ms."""
        hdc = _gdi32.CreateDCW("DISPLAY", device_name, None, None)
        if not hdc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = wintypes.DWORD(260)
            if _gdi32.GetICMProfileW(hdc, ctypes.byref(size), buf) and buf.value:
                return buf.value
        except Exception:
            pass
        finally:
            _gdi32.DeleteDC(hdc)
        return ""

    def get_win11_acm_registry_state(self, device_id: str) -> bool | None:
        # Check HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\MonitorDataStore\<key>
        if not device_id:
            return None
        parts = device_id.split("#")
        pnp = parts[1] if len(parts) >= 2 else ""
        if not pnp:
            return None
        base = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers\MonitorDataStore"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(k, i)
                        i += 1
                        if sub.upper().startswith(pnp.upper()):
                            with winreg.OpenKey(k, sub) as sk:
                                val, _ = winreg.QueryValueEx(sk, "AutoColorManagementEnabled")
                                return bool(val)
                    except OSError:
                        break
        except OSError:
            pass
        return None

    def get_color_pipeline_health(
        self,
        monitor_id: str,
        device_name: str,
        *,
        device_id: str = "",
        nvapi_info: dict[str, Any] | None = None,
    ) -> ColorHealth:
        norm = self._norm(device_name)
        cfg = self.get_display_config_map().get(norm, {})
        hdr_enabled = bool(cfg.get("hdr_enabled", False))
        acm_cfg = bool(cfg.get("wide_color_enforced", False))
        acm_reg = self.get_win11_acm_registry_state(device_id)
        wide_color_acm = acm_cfg or bool(acm_reg)
        night_light = self.is_night_light_enabled()
        lut_state = self.get_lut_state(device_name)
        gdi_lut_active = bool(lut_state.enabled) or self.is_gdi_lut_modified(device_name)
        icc_profile = self.get_default_icc_profile(device_name)

        nv_attached = bool((nvapi_info or {}).get("attached", False))
        nv_vibrance = (nvapi_info or {}).get("digital_vibrance")
        nv_hue = (nvapi_info or {}).get("hue_angle")

        conflicts: list[str] = []
        recommendations: list[str] = []

        if hdr_enabled and gdi_lut_active:
            conflicts.append("Windows HDR is ON while a GDI Software Gamma LUT is active (can clip highlights or distort HDR tone-mapping).")
            recommendations.append("Reset GDI LUT and use HDR SDR Content Brightness slider instead.")

        if night_light and gdi_lut_active:
            conflicts.append("Windows Night Light is active simultaneously with a custom GDI Software LUT (double color-temperature shift).")
            recommendations.append("Disable Windows Night Light or use the monitor's low-blue-light mode or the software LUT alone.")

        if wide_color_acm and gdi_lut_active:
            conflicts.append("Windows 11 Auto Color Management (ACM) is active alongside GDI Software LUT (may double-clamp gamut).")
            recommendations.append("Use one color management layer at a time for accurate sRGB/D65.")

        if nv_attached and nv_vibrance is not None and nv_vibrance != 50 and (wide_color_acm or hdr_enabled):
            conflicts.append(f"GPU digital vibrance ({nv_vibrance}) is non-default while HDR/ACM is active.")
            recommendations.append("Reset GPU digital vibrance to 50 for color-accurate HDR/ACM output.")

        if nv_attached and nv_hue is not None and nv_hue != 0:
            conflicts.append(f"GPU hue angle is shifted ({nv_hue} deg).")
            recommendations.append("Reset GPU hue angle to 0 deg unless intentionally calibrating.")

        if not conflicts and icc_profile and gdi_lut_active:
            recommendations.append(f"ICC profile '{icc_profile}' is associated; verify vcgt calibration does not stack with Software LUT.")

        if hdr_enabled:
            recommendations.append("In HDR mode, DDC brightness (0x10) is typically locked by monitor scalar; use SDR Content Brightness.")

        if any("GDI Software" in c or "HDR" in c for c in conflicts):
            status = "conflict"
        elif conflicts:
            status = "warning"
        else:
            status = "healthy"

        return ColorHealth(
            monitor_id=monitor_id,
            status=status,
            hdr_enabled=hdr_enabled,
            auto_color_management=wide_color_acm,
            night_light=night_light,
            software_lut=gdi_lut_active,
            icc_profile=icc_profile,
            gpu_color_attached=nv_attached,
            gpu_vibrance=nv_vibrance,
            gpu_hue=nv_hue,
            conflicts=conflicts,
            recommendations=recommendations,
        )

    def reset_windows_color_state(self, device_name: str) -> tuple[bool, str]:
        """Safely reset GDI Software LUT and clear HDR boost cache for a display."""
        norm = self._norm(device_name)
        self._hdr_boost_cache.pop(norm, None)
        return self.reset_lut(device_name)
