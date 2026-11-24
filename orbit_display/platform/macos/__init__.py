"""macOS backend.

* Monitors, modes, gamma tables: CoreGraphics through ctypes (no extra installs).
* DDC/CI: ``m1ddc`` (Apple Silicon) or ``ddcctl`` (Intel) when installed
  (``brew install m1ddc`` / ``brew install ddcctl``). These tools expose the common
  controls (brightness, contrast, volume, mute, input) rather than raw registers.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import re
import shutil
import subprocess
import threading
from typing import Any, Iterator

from ...core.color import build_ramp
from ...core.edid import vendor_name
from ...core.models import ColorHealth, ColorLUT, DisplayMode, UnsupportedFeatureError, ValidationError
from ..base import DDCSession, DDCTransport, DisplayControl, GPUControl, Platform, SystemHooks


def _load(name: str) -> Any:
    path = ctypes.util.find_library(name)
    return ctypes.cdll.LoadLibrary(path) if path else None


_cg = _load("CoreGraphics") or _load("ApplicationServices")
_cf = _load("CoreFoundation")

if _cg is not None:
    U32, P = ctypes.c_uint32, ctypes.c_void_p
    _cg.CGGetActiveDisplayList.argtypes = [U32, ctypes.POINTER(U32), ctypes.POINTER(U32)]
    _cg.CGMainDisplayID.restype = U32
    for fn in ("CGDisplayVendorNumber", "CGDisplayModelNumber", "CGDisplaySerialNumber", "CGDisplayIsBuiltin", "CGDisplayUnitNumber"):
        getattr(_cg, fn).argtypes = [U32]
        getattr(_cg, fn).restype = U32
    _cg.CGDisplayPixelsWide.argtypes = [U32]
    _cg.CGDisplayPixelsWide.restype = ctypes.c_size_t
    _cg.CGDisplayPixelsHigh.argtypes = [U32]
    _cg.CGDisplayPixelsHigh.restype = ctypes.c_size_t
    _cg.CGDisplayCopyDisplayMode.argtypes = [U32]
    _cg.CGDisplayCopyDisplayMode.restype = P
    _cg.CGDisplayCopyAllDisplayModes.argtypes = [U32, P]
    _cg.CGDisplayCopyAllDisplayModes.restype = P
    _cg.CGDisplayModeGetWidth.argtypes = [P]
    _cg.CGDisplayModeGetWidth.restype = ctypes.c_size_t
    _cg.CGDisplayModeGetHeight.argtypes = [P]
    _cg.CGDisplayModeGetHeight.restype = ctypes.c_size_t
    _cg.CGDisplayModeGetRefreshRate.argtypes = [P]
    _cg.CGDisplayModeGetRefreshRate.restype = ctypes.c_double
    _cg.CGDisplayModeRelease.argtypes = [P]
    _cg.CGDisplaySetDisplayMode.argtypes = [U32, P, P]
    _cg.CGDisplaySetDisplayMode.restype = ctypes.c_int32
    _cg.CGDisplayRotation.argtypes = [U32]
    _cg.CGDisplayRotation.restype = ctypes.c_double
    _cg.CGSetDisplayTransferByTable.argtypes = [U32, U32, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
    _cg.CGSetDisplayTransferByTable.restype = ctypes.c_int32
    _cg.CGDisplayRestoreColorSyncSettings.restype = None
if _cf is not None:
    _cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    _cf.CFArrayGetCount.restype = ctypes.c_long
    _cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    _cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    _cf.CFRelease.argtypes = [ctypes.c_void_p]


def _pnp_from_vendor(num: int) -> str:
    if not num:
        return ""
    return "".join(chr(((num >> s) & 0x1F) + 64) for s in (10, 5, 0))


def _displays() -> list[int]:
    if _cg is None:
        return []
    arr = (ctypes.c_uint32 * 16)()
    n = ctypes.c_uint32(0)
    if _cg.CGGetActiveDisplayList(16, arr, ctypes.byref(n)) != 0:
        return []
    return [int(arr[i]) for i in range(n.value)]


def _did(device_name: str) -> int:
    m = re.search(r"(\d+)$", device_name or "")
    if not m:
        raise ValidationError(f"Unknown display {device_name}")
    return int(m.group(1))


# ---------------------------------------------------------------------------
# DDC via m1ddc / ddcctl
# ---------------------------------------------------------------------------

_M1 = {0x10: "luminance", 0x12: "contrast", 0x62: "volume", 0x8D: "mute", 0x60: "input"}
_DDCCTL = {0x10: "-b", 0x12: "-c", 0x62: "-v", 0x8D: "-m", 0x60: "-i"}


class _MacSession(DDCSession):
    def __init__(self, tool: str, index: int) -> None:
        self.tool, self.index = tool, index

    def read(self, code: int) -> tuple[bool, int, int, int]:
        try:
            if self.tool == "m1ddc" and code in _M1:
                out = subprocess.run(["m1ddc", "display", str(self.index), "get", _M1[code]], capture_output=True, text=True, timeout=4).stdout
                return (True, int(out.strip()), 100, 1) if out.strip().lstrip("-").isdigit() else (False, 0, 0, 0)
            if self.tool == "ddcctl" and code in _DDCCTL:
                out = subprocess.run(["ddcctl", "-d", str(self.index), _DDCCTL[code], "?"], capture_output=True, text=True, timeout=4).stdout
                m = re.search(r"current:\s*(\d+),\s*max:\s*(\d+)", out)
                return (True, int(m.group(1)), int(m.group(2)), 1) if m else (False, 0, 0, 0)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        return False, 0, 0, 0

    def write(self, code: int, value: int) -> bool:
        try:
            if self.tool == "m1ddc" and code in _M1:
                return subprocess.run(["m1ddc", "display", str(self.index), "set", _M1[code], str(value)], timeout=4).returncode == 0
            if self.tool == "ddcctl" and code in _DDCCTL:
                return subprocess.run(["ddcctl", "-d", str(self.index), _DDCCTL[code], str(value)], timeout=4).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
        raise UnsupportedFeatureError(f"VCP 0x{code:02X} is not exposed by {self.tool} on macOS")


class MacDDCTransport(DDCTransport):
    def __init__(self) -> None:
        self.tool = "m1ddc" if shutil.which("m1ddc") else ("ddcctl" if shutil.which("ddcctl") else "")
        self.name = self.tool or "none"
        self._lock = threading.RLock()

    def enumerate(self, *, fast: bool = False) -> list[dict[str, Any]]:
        out = []
        main = int(_cg.CGMainDisplayID()) if _cg is not None else 0
        ext_index = 0
        for did in _displays():
            builtin = bool(_cg.CGDisplayIsBuiltin(did))
            pnp = "APP" if builtin else _pnp_from_vendor(int(_cg.CGDisplayVendorNumber(did)))
            model = int(_cg.CGDisplayModelNumber(did))
            if not builtin:
                ext_index += 1
            out.append({
                "monitor_id": f"{pnp}{model:04X}-display{did}",
                "device_name": f"display:{did}",
                "friendly_name": "Built-in Display" if builtin else f"{vendor_name(pnp)} {model:04X}",
                "manufacturer_code": pnp,
                "product_code": f"{model:04X}",
                "serial_number": str(int(_cg.CGDisplaySerialNumber(did)) or ""),
                "is_internal_guess": builtin,
                "is_primary": did == main,
                "device_id": f"ddc-index:{ext_index}" if not builtin else "",
                "native_handle": did,
                "rect": (0, 0, int(_cg.CGDisplayPixelsWide(did)), int(_cg.CGDisplayPixelsHigh(did))),
            })
        return out

    @contextlib.contextmanager
    def session(self, device_name: str) -> Iterator[DDCSession]:
        if not self.tool:
            raise UnsupportedFeatureError("Install m1ddc (Apple Silicon) or ddcctl (Intel) with Homebrew to control external monitors")
        idx = 1
        for m in self.enumerate():
            if m["device_name"] == device_name and m.get("device_id", "").startswith("ddc-index:"):
                idx = int(m["device_id"].split(":")[1])
        with self._lock:
            yield _MacSession(self.tool, idx)


class MacDisplay(DisplayControl):
    name = "coregraphics"

    def __init__(self) -> None:
        self._luts: dict[str, ColorLUT] = {}

    def _modes(self, did: int) -> list[tuple[Any, DisplayMode]]:
        if _cg is None or _cf is None:
            return []
        cur = _cg.CGDisplayCopyDisplayMode(did)
        cw, ch, chz = (_cg.CGDisplayModeGetWidth(cur), _cg.CGDisplayModeGetHeight(cur), round(_cg.CGDisplayModeGetRefreshRate(cur))) if cur else (0, 0, 0)
        if cur:
            _cg.CGDisplayModeRelease(cur)
        arr = _cg.CGDisplayCopyAllDisplayModes(did, None)
        out = []
        if arr:
            for i in range(_cf.CFArrayGetCount(arr)):
                m = _cf.CFArrayGetValueAtIndex(arr, i)
                w, h, hz = int(_cg.CGDisplayModeGetWidth(m)), int(_cg.CGDisplayModeGetHeight(m)), int(round(_cg.CGDisplayModeGetRefreshRate(m) or 60))
                out.append((m, DisplayMode(w, h, hz, 32, 0, 0, (w, h, hz) == (cw, ch, chz or 60))))
        self._keep = arr  # keep CFArray alive while mode refs are used
        return out

    def current_mode(self, device_name: str) -> DisplayMode:
        did = _did(device_name)
        cur = _cg.CGDisplayCopyDisplayMode(did) if _cg is not None else None
        if not cur:
            raise UnsupportedFeatureError("CoreGraphics unavailable")
        try:
            rot = int(_cg.CGDisplayRotation(did)) // 90
            return DisplayMode(int(_cg.CGDisplayModeGetWidth(cur)), int(_cg.CGDisplayModeGetHeight(cur)),
                               int(round(_cg.CGDisplayModeGetRefreshRate(cur) or 60)), 32, rot % 4, 0, True)
        finally:
            _cg.CGDisplayModeRelease(cur)

    def list_modes(self, device_name: str) -> list[DisplayMode]:
        seen: dict[tuple[int, int, int], DisplayMode] = {}
        for _, dm in self._modes(_did(device_name)):
            seen[(dm.width, dm.height, dm.refresh_rate)] = dm
        return sorted(seen.values(), key=lambda m: (m.width * m.height, m.refresh_rate), reverse=True)

    def set_mode(self, device_name: str, *, width: int | None = None, height: int | None = None,
                 refresh_rate: int | None = None, orientation: int | None = None,
                 scaling_mode: int | None = None, test_only: bool = False) -> tuple[bool, str]:
        if orientation not in (None, 0):
            raise UnsupportedFeatureError("Rotation is changed in System Settings on macOS")
        did = _did(device_name)
        cur = self.current_mode(device_name)
        tw, th, thz = int(width or cur.width), int(height or cur.height), int(refresh_rate or cur.refresh_rate)
        for ref, dm in self._modes(did):
            if (dm.width, dm.height, dm.refresh_rate) == (tw, th, thz):
                if test_only:
                    return True, "Mode supported (test only)"
                rc = _cg.CGDisplaySetDisplayMode(did, ref, None)
                return rc == 0, f"Display mode applied: {tw}x{th}@{thz}Hz" if rc == 0 else f"CGDisplaySetDisplayMode failed ({rc})"
        raise ValidationError(f"Mode {tw}x{th}@{thz}Hz is not offered by this display")

    def get_lut(self, device_name: str) -> ColorLUT:
        return ColorLUT.from_any(self._luts.get(device_name))

    def apply_lut(self, device_name: str, lut: ColorLUT) -> tuple[bool, str]:
        if _cg is None:
            raise UnsupportedFeatureError("CoreGraphics unavailable")
        did = _did(device_name)
        if not lut.enabled:
            _cg.CGDisplayRestoreColorSyncSettings()
            self._luts.pop(device_name, None)
            return True, "ColorSync settings restored"
        ramp = build_ramp(lut)
        F = ctypes.c_float * 256
        rc = _cg.CGSetDisplayTransferByTable(did, 256, F(*ramp[0]), F(*ramp[1]), F(*ramp[2]))
        if rc == 0:
            self._luts[device_name] = lut
            return True, "Software color applied (CoreGraphics transfer table)"
        return False, f"CGSetDisplayTransferByTable failed ({rc})"

    def get_backlight(self, device_name: str = "") -> dict[str, Any]:
        if shutil.which("brightness"):
            out = subprocess.run(["brightness", "-l"], capture_output=True, text=True, timeout=3).stdout
            m = re.search(r"brightness ([\d.]+)", out)
            if m:
                return {"supported": True, "brightness": round(float(m.group(1)) * 100), "method": "brightness-cli"}
        return {"supported": False, "brightness": 0, "method": "unavailable"}

    def set_backlight(self, pct: int, device_name: str = "") -> tuple[bool, str]:
        if shutil.which("brightness"):
            rc = subprocess.run(["brightness", str(max(0, min(100, int(pct))) / 100)], timeout=3).returncode
            return rc == 0, f"Built-in brightness set to {pct}%"
        raise UnsupportedFeatureError("Install the 'brightness' CLI (brew install brightness) for built-in panel control")

    def color_health(self, monitor_id: str, device_name: str, *, device_id: str = "", gpu_color: dict[str, Any] | None = None) -> ColorHealth:
        lut = self.get_lut(device_name)
        recs = ["Night Shift and a custom transfer table stack; use one at a time."] if lut.enabled else []
        return ColorHealth(monitor_id=monitor_id, status="healthy", software_lut=lut.enabled, recommendations=recs)


class MacGPU(GPUControl):
    name = "metal"

    def adapters(self) -> list[dict[str, Any]]:
        try:
            out = subprocess.run(["system_profiler", "SPDisplaysDataType"], capture_output=True, text=True, timeout=8).stdout
        except (OSError, subprocess.TimeoutExpired):
            return []
        names = re.findall(r"Chipset Model:\s*(.+)", out)
        return [{"index": i, "name": n.strip(), "vendor": "Apple" if "Apple" in n else "Other", "is_software": False} for i, n in enumerate(names)]

    def pipeline(self) -> dict[str, Any]:
        a = self.adapters()
        return {"hardware_3d_accelerated": True, "primary_gpu": a[0]["name"] if a else "", "renderer": "Metal"}


class MacHooks(SystemHooks):
    name = "appkit"

    def foreground_app(self) -> str:
        try:
            out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'],
                                 capture_output=True, text=True, timeout=2).stdout
            return out.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""


def create_platform() -> Platform:
    t = MacDDCTransport()
    notes = [] if t.tool else ["Install m1ddc or ddcctl with Homebrew for external monitor DDC/CI control."]
    notes.append("Global hotkeys: map 'orbit-display --brightness +10' in Shortcuts.app.")
    return Platform(name="macos", transport=t, display=MacDisplay(), gpu=MacGPU(), system=MacHooks(), notes=notes)
