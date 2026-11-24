"""Windows DDC/CI transport over dxva2.dll + EDID from the registry."""

from __future__ import annotations

import contextlib
import ctypes
import threading
import winreg
from ctypes import wintypes
from typing import Any, Iterator

from ...core.edid import INTERNAL_PANEL_MAKERS, parse_edid, vendor_name
from ...core.models import UnsupportedFeatureError
from ..base import DDCSession, DDCTransport


class PHYSICAL_MONITOR(ctypes.Structure):
    # c_size_t keeps a legitimate handle value of 0 as int 0 (never None).
    _fields_ = [("hPhysicalMonitor", ctypes.c_size_t), ("szPhysicalMonitorDescription", ctypes.c_wchar * 128)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", ctypes.c_wchar * 32)]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", ctypes.c_wchar * 32), ("DeviceString", ctypes.c_wchar * 128),
                ("StateFlags", wintypes.DWORD), ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]


_user32 = ctypes.WinDLL("user32")
_dxva2 = ctypes.WinDLL("dxva2")
_ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
_dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
_dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
_dxva2.DestroyPhysicalMonitors.argtypes = [wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)]
_dxva2.DestroyPhysicalMonitors.restype = wintypes.BOOL
_dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [ctypes.c_size_t, ctypes.c_ubyte, ctypes.POINTER(wintypes.DWORD),
                                                   ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
_dxva2.GetVCPFeatureAndVCPFeatureReply.restype = wintypes.BOOL
_dxva2.SetVCPFeature.argtypes = [ctypes.c_size_t, ctypes.c_ubyte, wintypes.DWORD]
_dxva2.SetVCPFeature.restype = wintypes.BOOL
_dxva2.GetCapabilitiesStringLength.argtypes = [ctypes.c_size_t, ctypes.POINTER(wintypes.DWORD)]
_dxva2.GetCapabilitiesStringLength.restype = wintypes.BOOL
_dxva2.CapabilitiesRequestAndCapabilitiesReply.argtypes = [ctypes.c_size_t, ctypes.c_char_p, wintypes.DWORD]
_dxva2.CapabilitiesRequestAndCapabilitiesReply.restype = wintypes.BOOL
_dxva2.SaveCurrentSettings.argtypes = [ctypes.c_size_t]
_dxva2.SaveCurrentSettings.restype = wintypes.BOOL


class _WinSession(DDCSession):
    def __init__(self, handle: int) -> None:
        self.handle = handle

    def read(self, code: int) -> tuple[bool, int, int, int]:
        vt, cur, mx = wintypes.DWORD(0), wintypes.DWORD(0), wintypes.DWORD(0)
        ok = _dxva2.GetVCPFeatureAndVCPFeatureReply(self.handle, ctypes.c_ubyte(code), ctypes.byref(vt), ctypes.byref(cur), ctypes.byref(mx))
        return bool(ok), int(cur.value), int(mx.value), int(vt.value)

    def write(self, code: int, value: int) -> bool:
        return bool(_dxva2.SetVCPFeature(self.handle, ctypes.c_ubyte(code), wintypes.DWORD(value)))

    def save(self) -> bool:
        return bool(_dxva2.SaveCurrentSettings(self.handle))


def _norm(s: str) -> str:
    return (s or "").strip().upper()


class WindowsDDCTransport(DDCTransport):
    name = "dxva2"

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._edid_cache: dict[str, dict[str, Any]] = {}

    def _hmonitors(self) -> list[tuple[int, str, tuple[int, int, int, int], bool]]:
        out: list[tuple[int, str, tuple[int, int, int, int], bool]] = []

        def _cb(hmon: int, hdc: int, rect: Any, lp: int) -> bool:
            mi = MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcMonitor
                out.append((int(hmon), mi.szDevice, (int(r.left), int(r.top), int(r.right), int(r.bottom)), bool(mi.dwFlags & 1)))
            return True

        _user32.EnumDisplayMonitors(None, None, _ENUMPROC(_cb), 0)
        return out

    def _find_hmonitor(self, device_name: str) -> int | None:
        target = _norm(device_name)
        return next((h for h, dev, _, _ in self._hmonitors() if _norm(dev) == target), None)

    def _edid(self, device_id: str) -> dict[str, Any]:
        if not device_id:
            return {}
        if device_id in self._edid_cache:
            return dict(self._edid_cache[device_id])
        parts = device_id.split("#")
        pnp = parts[1] if len(parts) >= 3 else ""
        inst = parts[2] if len(parts) >= 3 else ""
        parsed: dict[str, Any] = {}
        if pnp and inst:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{pnp}\{inst}\Device Parameters") as k:
                    raw, _ = winreg.QueryValueEx(k, "EDID")
                    parsed = parse_edid(bytes(raw))
            except OSError:
                parsed = {}
        if not parsed.get("manufacturer_code") and pnp:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{pnp}") as base:
                    i = 0
                    while True:
                        try:
                            sub = winreg.EnumKey(base, i)
                            i += 1
                            with winreg.OpenKey(base, rf"{sub}\Device Parameters") as dp:
                                raw, _ = winreg.QueryValueEx(dp, "EDID")
                                parsed = parse_edid(bytes(raw))
                                if parsed.get("manufacturer_code"):
                                    break
                        except OSError:
                            break
            except OSError:
                pass
        if parsed:
            self._edid_cache[device_id] = dict(parsed)
        return parsed

    def enumerate(self, *, fast: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            results: list[dict[str, Any]] = []
            for hmon, dev, rect, primary in self._hmonitors():
                adapter = ""
                dd = DISPLAY_DEVICEW()
                dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
                i = 0
                while _user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
                    if _norm(dd.DeviceName) == _norm(dev):
                        adapter = dd.DeviceString.strip()
                        break
                    i += 1
                mon_id, mon_str = "", ""
                for flag in (1, 0):  # EDD_GET_DEVICE_INTERFACE_NAME first
                    dm = DISPLAY_DEVICEW()
                    dm.cb = ctypes.sizeof(DISPLAY_DEVICEW)
                    if _user32.EnumDisplayDevicesW(dev, 0, ctypes.byref(dm), flag):
                        mon_id, mon_str = dm.DeviceID.strip(), dm.DeviceString.strip()
                        break
                edid = self._edid(mon_id)
                mfg = edid.get("manufacturer_code", "")
                if not mfg and mon_id.count("#") >= 2:
                    mfg = mon_id.split("#")[1][:3].upper()
                prod = edid.get("product_code", "")
                short = dev.replace("\\\\.\\", "")
                if not edid.get("friendly_name") and (not mon_str or mon_str.lower().startswith("generic")) and mfg:
                    mon_str = f"{vendor_name(mfg)} {prod}".strip()
                results.append({
                    "monitor_id": f"{mfg}{prod}-{short}" if (mfg or prod) else short,
                    "device_name": dev,
                    "friendly_name": edid.get("friendly_name") or mon_str or short,
                    "manufacturer_code": mfg,
                    "product_code": prod,
                    "serial_number": edid.get("serial_number", ""),
                    "manufacture_year": edid.get("manufacture_year"),
                    "manufacture_week": edid.get("manufacture_week"),
                    "width_cm": int(edid.get("width_cm", 0)),
                    "height_cm": int(edid.get("height_cm", 0)),
                    "diagonal_in": float(edid.get("diagonal_in", 0.0)),
                    "gamma_edid": float(edid.get("gamma", 2.2)),
                    "is_internal_guess": mfg.upper() in INTERNAL_PANEL_MAKERS,
                    "is_primary": primary,
                    "adapter_name": adapter,
                    "device_id": mon_id,
                    "native_handle": hmon,
                    "rect": rect,
                })
            return results

    @contextlib.contextmanager
    def session(self, device_name: str) -> Iterator[DDCSession]:
        with self._lock:
            hmon = self._find_hmonitor(device_name)
            if hmon is None:
                raise UnsupportedFeatureError(f"Monitor handle not found for {device_name}")
            count = wintypes.DWORD(0)
            if not _dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmon, ctypes.byref(count)) or count.value == 0:
                raise UnsupportedFeatureError(f"No DDC/CI channel for {device_name}")
            arr = (PHYSICAL_MONITOR * count.value)()
            if not _dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, count.value, arr):
                raise UnsupportedFeatureError(f"GetPhysicalMonitorsFromHMONITOR failed for {device_name}")
            try:
                yield _WinSession(int(arr[0].hPhysicalMonitor))
            finally:
                _dxva2.DestroyPhysicalMonitors(count.value, arr)

    def capabilities(self, device_name: str) -> str:
        try:
            with self.session(device_name) as s:
                h = s.handle  # type: ignore[attr-defined]
                length = wintypes.DWORD(0)
                if not _dxva2.GetCapabilitiesStringLength(h, ctypes.byref(length)) or length.value <= 1:
                    return ""
                buf = ctypes.create_string_buffer(length.value + 4)
                if not _dxva2.CapabilitiesRequestAndCapabilitiesReply(h, buf, length.value):
                    return ""
                return buf.value.decode("ascii", errors="ignore").strip()
        except UnsupportedFeatureError:
            return ""
