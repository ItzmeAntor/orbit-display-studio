"""Windows GPU layer (ported, vendor-neutral): GPU and 3D hardware acceleration layer: DXGI, Direct3D 11, OpenGL, DWM, and NVIDIA NVAPI."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Any

from dataclasses import asdict, dataclass, field

from ...core.models import UnsupportedFeatureError, ValidationError


@dataclass
class GPUAdapterInfo:
    index: int
    name: str
    vendor_id: int
    device_id: int
    dedicated_vram_mb: int
    shared_memory_mb: int
    luid_low: int
    luid_high: int
    is_software: bool = False
    d3d11_feature_level: str = ""
    attached_outputs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["vendor_hex"] = f"0x{self.vendor_id:04X}"
        data["device_hex"] = f"0x{self.device_id:04X}"
        data["vendor"] = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel", 0x1414: "Microsoft", 0x5143: "Qualcomm"}.get(self.vendor_id, "Other")
        return data

_user32 = ctypes.WinDLL("user32")
_gdi32 = ctypes.WinDLL("gdi32")
_kernel32 = ctypes.WinDLL("kernel32")
_dwmapi = ctypes.WinDLL("dwmapi")

_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = ctypes.c_void_p

_user32.DefWindowProcW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
_user32.DefWindowProcW.restype = ctypes.c_ssize_t
_user32.RegisterClassW.argtypes = [ctypes.c_void_p]
_user32.RegisterClassW.restype = wintypes.ATOM
_user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
_user32.UnregisterClassW.restype = wintypes.BOOL
_user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
]
_user32.CreateWindowExW.restype = ctypes.c_void_p
_user32.GetDC.argtypes = [ctypes.c_void_p]
_user32.GetDC.restype = ctypes.c_void_p
_user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_user32.ReleaseDC.restype = ctypes.c_int
_user32.DestroyWindow.argtypes = [ctypes.c_void_p]
_user32.DestroyWindow.restype = wintypes.BOOL


# ---------------------------------------------------------------------------
# DXGI & D3D11 ctypes helpers
# ---------------------------------------------------------------------------

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.ULONG),
        ("Data2", wintypes.USHORT),
        ("Data3", wintypes.USHORT),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [
        ("Description", ctypes.c_wchar * 128),
        ("VendorId", wintypes.UINT),
        ("DeviceId", wintypes.UINT),
        ("SubSysId", wintypes.UINT),
        ("Revision", wintypes.UINT),
        ("DedicatedVideoMemory", ctypes.c_size_t),
        ("DedicatedSystemMemory", ctypes.c_size_t),
        ("SharedSystemMemory", ctypes.c_size_t),
        ("AdapterLuid", _LUID),
        ("Flags", wintypes.UINT),
    ]


class _DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [
        ("DeviceName", ctypes.c_wchar * 32),
        ("DesktopCoordinates", wintypes.RECT),
        ("AttachedToDesktop", wintypes.BOOL),
        ("Rotation", wintypes.UINT),
        ("Monitor", wintypes.HMONITOR),
    ]


class _UNSIGNED_RATIO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("uiNumerator", wintypes.UINT), ("uiDenominator", wintypes.UINT)]


class _DWM_TIMING_INFO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("rateRefresh", _UNSIGNED_RATIO),
        ("qpcRefreshPeriod", ctypes.c_uint64),
        ("rateCompose", _UNSIGNED_RATIO),
        ("qpcVBlank", ctypes.c_uint64),
        ("cRefresh", ctypes.c_uint64),
        ("cDXRefresh", wintypes.UINT),
        ("qpcCompose", ctypes.c_uint64),
        ("cFrame", ctypes.c_uint64),
        ("cDXPresent", wintypes.UINT),
        ("cRefreshFrame", ctypes.c_uint64),
        ("cFrameSubmitted", ctypes.c_uint64),
        ("cDXPresentSubmitted", wintypes.UINT),
        ("cFrameConfirmed", ctypes.c_uint64),
        ("cDXPresentConfirmed", wintypes.UINT),
        ("cRefreshConfirmed", ctypes.c_uint64),
        ("cDXRefreshConfirmed", wintypes.UINT),
        ("cFramesLate", ctypes.c_uint64),
        ("cFramesOutstanding", wintypes.UINT),
        ("cFrameDisplayed", ctypes.c_uint64),
        ("qpcFrameDisplayed", ctypes.c_uint64),
        ("cRefreshFrameDisplayed", ctypes.c_uint64),
        ("cFrameComplete", ctypes.c_uint64),
        ("qpcFrameComplete", ctypes.c_uint64),
        ("cFramePending", ctypes.c_uint64),
        ("qpcFramePending", ctypes.c_uint64),
        ("cFramesDisplayed", ctypes.c_uint64),
        ("cFramesComplete", ctypes.c_uint64),
        ("cFramesPending", ctypes.c_uint64),
        ("cFramesDropped", ctypes.c_uint64),
        ("cFramesMissed", ctypes.c_uint64),
        ("cRefreshNextDisplayed", ctypes.c_uint64),
        ("cRefreshNextPresented", ctypes.c_uint64),
        ("cRefreshesDisplayed", ctypes.c_uint64),
        ("cRefreshesPresented", ctypes.c_uint64),
        ("cRefreshStarted", ctypes.c_uint64),
        ("cPixelsReceived", ctypes.c_uint64),
        ("cPixelsDrawn", ctypes.c_uint64),
        ("cBuffersEmpty", ctypes.c_uint64),
        ("_win8_pad", ctypes.c_uint64),  # Total 292 bytes for Win8/10/11 DWM_TIMING_INFO
    ]


_IID_IDXGIFactory1 = _GUID(
    0x770AAE78,
    0xF26F,
    0x4DBA,
    (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87),
)

_FEATURE_LEVEL_NAMES = {
    0xC100: "12.1",
    0xC000: "12.0",
    0xB100: "11.1",
    0xB000: "11.0",
    0xA100: "10.1",
    0xA000: "10.0",
    0x9300: "9.3",
    0x9200: "9.2",
    0x9100: "9.1",
}


def _vtable_call(ptr: ctypes.c_void_p, index: int, restype: Any, *argtypes: Any) -> Any:
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


# ---------------------------------------------------------------------------
# NVAPI Controller
# ---------------------------------------------------------------------------

class _NV_DISPLAY_DVC_INFO_EX(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("currentLevel", ctypes.c_int32),
        ("minLevel", ctypes.c_int32),
        ("maxLevel", ctypes.c_int32),
        ("defaultLevel", ctypes.c_int32),
    ]


class _NV_DISPLAY_HUE_INFO(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("currentHueAngle", ctypes.c_int32),
        ("defaultHueAngle", ctypes.c_int32),
    ]


class _NV_GPU_THERMAL_SENSOR(ctypes.Structure):
    _fields_ = [
        ("controller", ctypes.c_int),
        ("defaultMinTemp", ctypes.c_int32),
        ("defaultMaxTemp", ctypes.c_int32),
        ("currentTemp", ctypes.c_int32),
        ("target", ctypes.c_int),
    ]


class _NV_GPU_THERMAL_SETTINGS_V2(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("count", ctypes.c_uint32),
        ("sensor", _NV_GPU_THERMAL_SENSOR * 3),
    ]


class _NV_DYNAMIC_PSTATES_UTIL(ctypes.Structure):
    _fields_ = [
        ("bIsPresent", ctypes.c_uint32),
        ("percentage", ctypes.c_uint32),
    ]


class _NV_DYNAMIC_PSTATES_INFO_EX(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("utilization", _NV_DYNAMIC_PSTATES_UTIL * 8),
    ]


class NVAPIController:
    """Safe ctypes wrapper for nvapi64.dll (DVC, Hue, Driver, Thermal, GPU Load)."""

    _ID_INIT = 0x0150E828
    _ID_UNLOAD = 0xD22BDD7E
    _ID_GET_DRIVER_VER = 0x2926AAAD
    _ID_ENUM_PHYSICAL_GPUS = 0xE5AC921F
    _ID_GPU_GET_FULL_NAME = 0xCEEE8E9F
    _ID_ENUM_NVIDIA_DISPLAY = 0x9ABDD40D
    _ID_GET_DISP_NAME = 0x22A78B05
    _ID_GET_DVC_EX = 0x0E45002D
    _ID_SET_DVC_EX = 0x4A82C2B1
    _ID_GET_HUE = 0x95B64341
    _ID_SET_HUE = 0xF5A0F22C
    _ID_GET_THERMAL = 0xE3640A56
    _ID_GET_PSTATES_EX = 0x60DED2ED

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._available = False
        self._dll: ctypes.WinDLL | None = None
        self._qi: Any = None
        self._fns: dict[int, Any] = {}
        self._init_nvapi()

    def _resolve(self, fid: int, restype: Any, *argtypes: Any) -> Any:
        if fid in self._fns:
            return self._fns[fid]
        if self._qi is None:
            return None
        addr = self._qi(fid)
        if not addr:
            return None
        fn = ctypes.CFUNCTYPE(restype, *argtypes)(addr)
        self._fns[fid] = fn
        return fn

    def _init_nvapi(self) -> None:
        with self._lock:
            try:
                dll = ctypes.WinDLL("nvapi64.dll")
                qi = dll.nvapi_QueryInterface
                qi.argtypes = [ctypes.c_uint32]
                qi.restype = ctypes.c_void_p
                self._dll = dll
                self._qi = qi
                init_fn = self._resolve(self._ID_INIT, ctypes.c_int)
                if init_fn is not None and init_fn() == 0:
                    self._available = True
            except Exception:
                self._available = False

    def is_available(self) -> bool:
        return self._available

    @staticmethod
    def _norm(device_name: str) -> str:
        return (device_name or "").strip().upper()

    def _find_display_handle(self, device_name: str) -> ctypes.c_void_p | None:
        if not self._available:
            return None
        enum_disp = self._resolve(self._ID_ENUM_NVIDIA_DISPLAY, ctypes.c_int, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))
        get_name = self._resolve(self._ID_GET_DISP_NAME, ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
        if enum_disp is None or get_name is None:
            return None

        target = self._norm(device_name)
        idx = 0
        while idx < 16:
            h = ctypes.c_void_p()
            rc = enum_disp(idx, ctypes.byref(h))
            if rc != 0:
                break
            buf = ctypes.create_string_buffer(64)
            if get_name(h, buf) == 0:
                name = buf.value.decode("ascii", errors="ignore").strip().upper()
                if name == target:
                    return h
            idx += 1
        return None

    def _enum_physical_gpus(self) -> list[ctypes.c_void_p]:
        if not self._available:
            return []
        enum_gpus = self._resolve(self._ID_ENUM_PHYSICAL_GPUS, ctypes.c_int, ctypes.c_void_p * 64, ctypes.POINTER(ctypes.c_uint32))
        if enum_gpus is None:
            return []
        gpus = (ctypes.c_void_p * 64)()
        cnt = ctypes.c_uint32(0)
        if enum_gpus(gpus, ctypes.byref(cnt)) != 0:
            return []
        return [ctypes.c_void_p(gpus[i]) for i in range(int(cnt.value)) if gpus[i]]

    def get_driver_info(self) -> dict[str, Any]:
        with self._lock:
            if not self._available:
                return {"available": False, "driver_version": "", "branch": "", "gpus": [], "attached_displays": []}

            drv_fn = self._resolve(self._ID_GET_DRIVER_VER, ctypes.c_int, ctypes.POINTER(ctypes.c_uint32), ctypes.c_char_p)
            ver_num = ctypes.c_uint32(0)
            branch_buf = ctypes.create_string_buffer(64)
            drv_str = ""
            branch_str = ""
            if drv_fn is not None and drv_fn(ctypes.byref(ver_num), branch_buf) == 0:
                v = int(ver_num.value)
                drv_str = f"{v // 100}.{v % 100:02d}"
                branch_str = branch_buf.value.decode("ascii", errors="ignore").strip()

            name_fn = self._resolve(self._ID_GPU_GET_FULL_NAME, ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
            gpu_names: list[str] = []
            for gpu in self._enum_physical_gpus():
                nb = ctypes.create_string_buffer(64)
                if name_fn is not None and name_fn(gpu, nb) == 0:
                    gpu_names.append(nb.value.decode("ascii", errors="ignore").strip())

            enum_disp = self._resolve(self._ID_ENUM_NVIDIA_DISPLAY, ctypes.c_int, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))
            get_name = self._resolve(self._ID_GET_DISP_NAME, ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
            attached: list[str] = []
            if enum_disp is not None and get_name is not None:
                for i in range(16):
                    h = ctypes.c_void_p()
                    if enum_disp(i, ctypes.byref(h)) != 0:
                        break
                    nb = ctypes.create_string_buffer(64)
                    if get_name(h, nb) == 0:
                        attached.append(nb.value.decode("ascii", errors="ignore").strip())

            return {
                "available": True,
                "driver_version": drv_str,
                "branch": branch_str,
                "gpus": gpu_names,
                "attached_displays": attached,
            }

    def get_telemetry(self) -> dict[str, Any]:
        with self._lock:
            if not self._available:
                return {"available": False, "temperature_c": None, "gpu_utilization_pct": None}

            gpus = self._enum_physical_gpus()
            if not gpus:
                return {"available": True, "temperature_c": None, "gpu_utilization_pct": None}

            gpu = gpus[0]
            temp_c: int | None = None
            therm_fn = self._resolve(self._ID_GET_THERMAL, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_GPU_THERMAL_SETTINGS_V2))
            if therm_fn is not None:
                ts = _NV_GPU_THERMAL_SETTINGS_V2()
                ts.version = ctypes.sizeof(ts) | (2 << 16)
                if therm_fn(gpu, 15, ctypes.byref(ts)) == 0 and ts.count > 0:
                    temp_c = int(ts.sensor[0].currentTemp)

            gpu_util: int | None = None
            fb_util: int | None = None
            vid_util: int | None = None
            bus_util: int | None = None
            pstate_fn = self._resolve(self._ID_GET_PSTATES_EX, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_NV_DYNAMIC_PSTATES_INFO_EX))
            if pstate_fn is not None:
                ps = _NV_DYNAMIC_PSTATES_INFO_EX()
                ps.version = ctypes.sizeof(ps) | (1 << 16)
                if pstate_fn(gpu, ctypes.byref(ps)) == 0:
                    if ps.utilization[0].bIsPresent:
                        gpu_util = int(ps.utilization[0].percentage)
                    if ps.utilization[1].bIsPresent:
                        fb_util = int(ps.utilization[1].percentage)
                    if ps.utilization[2].bIsPresent:
                        vid_util = int(ps.utilization[2].percentage)
                    if ps.utilization[3].bIsPresent:
                        bus_util = int(ps.utilization[3].percentage)

            return {
                "available": True,
                "temperature_c": temp_c,
                "gpu_utilization_pct": gpu_util,
                "fb_utilization_pct": fb_util,
                "video_utilization_pct": vid_util,
                "bus_utilization_pct": bus_util,
            }

    def get_display_color(self, device_name: str) -> dict[str, Any]:
        with self._lock:
            if not self._available:
                return {
                    "attached": False,
                    "device_name": device_name,
                    "digital_vibrance": None,
                    "hue_angle": None,
                    "reason": "NVAPI not available",
                }
            h = self._find_display_handle(device_name)
            if h is None:
                return {
                    "attached": False,
                    "device_name": device_name,
                    "digital_vibrance": None,
                    "hue_angle": None,
                    "reason": f"{device_name} is driven by non-NVIDIA / hybrid adapter",
                }

            dvc_fn = self._resolve(self._ID_GET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            hue_fn = self._resolve(self._ID_GET_HUE, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_HUE_INFO))

            dvc_cur, dvc_min, dvc_max, dvc_def = 50, 0, 100, 50
            if dvc_fn is not None:
                dvc = _NV_DISPLAY_DVC_INFO_EX()
                dvc.version = ctypes.sizeof(dvc) | (1 << 16)
                if dvc_fn(h, 0, ctypes.byref(dvc)) == 0:
                    dvc_cur = int(dvc.currentLevel)
                    dvc_min = int(dvc.minLevel)
                    dvc_max = int(dvc.maxLevel)
                    dvc_def = int(dvc.defaultLevel)

            hue_cur, hue_def = 0, 0
            if hue_fn is not None:
                hue = _NV_DISPLAY_HUE_INFO()
                hue.version = ctypes.sizeof(hue) | (1 << 16)
                if hue_fn(h, 0, ctypes.byref(hue)) == 0:
                    hue_cur = int(hue.currentHueAngle)
                    hue_def = int(hue.defaultHueAngle)

            return {
                "attached": True,
                "device_name": device_name,
                "digital_vibrance": dvc_cur,
                "dvc_min": dvc_min,
                "dvc_max": dvc_max,
                "dvc_default": dvc_def,
                "hue_angle": hue_cur,
                "hue_default": hue_def,
                "reason": "NVAPI active",
            }

    def set_digital_vibrance(self, device_name: str, level: int) -> tuple[bool, str]:
        lvl = int(level)
        if not (0 <= lvl <= 100):
            raise ValidationError(f"Digital Vibrance level must be 0..100 (got {level})")
        with self._lock:
            h = self._find_display_handle(device_name)
            if h is None:
                raise UnsupportedFeatureError(f"NVAPI Digital Vibrance unavailable on {device_name} (non-NVIDIA output)")
            get_dvc = self._resolve(self._ID_GET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            set_dvc = self._resolve(self._ID_SET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            if get_dvc is None or set_dvc is None:
                raise UnsupportedFeatureError("NVAPI SetDVCLevelEx unavailable")

            dvc = _NV_DISPLAY_DVC_INFO_EX()
            dvc.version = ctypes.sizeof(dvc) | (1 << 16)
            get_dvc(h, 0, ctypes.byref(dvc))
            dvc.version = ctypes.sizeof(dvc) | (1 << 16)
            dvc.currentLevel = lvl
            rc = set_dvc(h, 0, ctypes.byref(dvc))
            if rc == 0:
                return True, f"NVAPI Digital Vibrance set to {lvl} on {device_name}"
            return False, f"NvAPI_SetDVCLevelEx failed with status {rc}"

    def set_hue_angle(self, device_name: str, angle: int) -> tuple[bool, str]:
        ang = int(angle)
        if not (0 <= ang <= 359):
            raise ValidationError(f"Hue angle must be 0..359 (got {angle})")
        with self._lock:
            h = self._find_display_handle(device_name)
            if h is None:
                raise UnsupportedFeatureError(f"NVAPI Hue unavailable on {device_name} (non-NVIDIA output)")
            set_hue = self._resolve(self._ID_SET_HUE, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32)
            if set_hue is None:
                raise UnsupportedFeatureError("NVAPI SetHUEAngle unavailable")
            rc = set_hue(h, 0, ang)
            if rc == 0:
                return True, f"NVAPI Hue Angle set to {ang} deg on {device_name}"
            return False, f"NvAPI_SetHUEAngle failed with status {rc}"


# ---------------------------------------------------------------------------
# GPUAccelerationManager (DXGI + D3D11 + OpenGL + DWM + NVAPI)
# ---------------------------------------------------------------------------

class GPUAccelerationManager:
    """Enumerates DXGI/D3D11/OpenGL/DWM hardware acceleration and NVAPI controls."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.nvapi = NVAPIController()
        self._cached_info: dict[str, Any] | None = None
        self._cached_info_ts: float = 0.0
        self._opengl_cache: dict[str, Any] | None = None

    def enumerate_dxgi_adapters(self) -> list[GPUAdapterInfo]:
        adapters: list[GPUAdapterInfo] = []
        try:
            dxgi = ctypes.WinDLL("dxgi.dll")
            d3d11 = ctypes.WinDLL("d3d11.dll")
        except OSError:
            return adapters

        factory = ctypes.c_void_p()
        if dxgi.CreateDXGIFactory1(ctypes.byref(_IID_IDXGIFactory1), ctypes.byref(factory)) != 0 or not factory.value:
            return adapters

        fl_candidates = (wintypes.UINT * 6)(0xC100, 0xC000, 0xB100, 0xB000, 0xA100, 0xA000)

        try:
            enum_adapters1 = _vtable_call(factory, 12, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
            idx = 0
            while idx < 16:
                adapter = ctypes.c_void_p()
                if enum_adapters1(factory, idx, ctypes.byref(adapter)) != 0 or not adapter.value:
                    break
                try:
                    desc = _DXGI_ADAPTER_DESC1()
                    _vtable_call(adapter, 10, ctypes.c_long, ctypes.POINTER(_DXGI_ADAPTER_DESC1))(adapter, ctypes.byref(desc))

                    # Probe D3D11 Feature Level
                    dev = ctypes.c_void_p()
                    ctx = ctypes.c_void_p()
                    fl = wintypes.UINT(0)
                    hr_d3d = d3d11.D3D11CreateDevice(
                        adapter,
                        0,  # D3D_DRIVER_TYPE_UNKNOWN when pAdapter != NULL
                        None,
                        0,
                        fl_candidates,
                        6,
                        7,  # D3D11_SDK_VERSION
                        ctypes.byref(dev),
                        ctypes.byref(fl),
                        ctypes.byref(ctx),
                    )
                    if dev.value:
                        _vtable_call(dev, 2, wintypes.ULONG)(dev)
                    if ctx.value:
                        _vtable_call(ctx, 2, wintypes.ULONG)(ctx)
                    fl_str = _FEATURE_LEVEL_NAMES.get(int(fl.value), f"0x{fl.value:X}") if hr_d3d == 0 else ""

                    # Enumerate outputs
                    outs: list[str] = []
                    enum_out = _vtable_call(adapter, 7, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
                    oi = 0
                    while oi < 16:
                        out = ctypes.c_void_p()
                        if enum_out(adapter, oi, ctypes.byref(out)) != 0 or not out.value:
                            break
                        try:
                            odesc = _DXGI_OUTPUT_DESC()
                            if _vtable_call(out, 7, ctypes.c_long, ctypes.POINTER(_DXGI_OUTPUT_DESC))(out, ctypes.byref(odesc)) == 0:
                                if odesc.AttachedToDesktop and odesc.DeviceName:
                                    outs.append(odesc.DeviceName.strip())
                        finally:
                            _vtable_call(out, 2, wintypes.ULONG)(out)
                        oi += 1

                    adapters.append(
                        GPUAdapterInfo(
                            index=idx,
                            name=desc.Description.strip(),
                            vendor_id=int(desc.VendorId),
                            device_id=int(desc.DeviceId),
                            dedicated_vram_mb=int(desc.DedicatedVideoMemory // (1024 * 1024)),
                            shared_memory_mb=int(desc.SharedSystemMemory // (1024 * 1024)),
                            luid_low=int(desc.AdapterLuid.LowPart),
                            luid_high=int(desc.AdapterLuid.HighPart),
                            is_software=bool(desc.Flags & 2),
                            d3d11_feature_level=fl_str,
                            attached_outputs=outs,
                        )
                    )
                finally:
                    _vtable_call(adapter, 2, wintypes.ULONG)(adapter)
                idx += 1
        finally:
            _vtable_call(factory, 2, wintypes.ULONG)(factory)

        return adapters

    def probe_opengl_pipeline(self, *, force_refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._opengl_cache is not None and not force_refresh:
                return dict(self._opengl_cache)

            result = {"available": False, "vendor": "", "renderer": "", "version": "", "glsl_version": ""}
            try:
                opengl32 = ctypes.WinDLL("opengl32.dll")
                opengl32.wglCreateContext.argtypes = [ctypes.c_void_p]
                opengl32.wglCreateContext.restype = ctypes.c_void_p
                opengl32.wglMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                opengl32.wglMakeCurrent.restype = wintypes.BOOL
                opengl32.wglDeleteContext.argtypes = [ctypes.c_void_p]
                opengl32.wglDeleteContext.restype = wintypes.BOOL
                _gdi32.ChoosePixelFormat.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                _gdi32.ChoosePixelFormat.restype = ctypes.c_int
                _gdi32.SetPixelFormat.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
                _gdi32.SetPixelFormat.restype = wintypes.BOOL

                hinst = _kernel32.GetModuleHandleW(None)
                cls_name = f"OrbitGLProbe_{threading.get_ident()}"

                WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

                def _wndproc(hwnd: Any, msg: int, wp: int, lp: int) -> int:
                    return _user32.DefWindowProcW(hwnd, msg, wp, lp)

                wndproc_cb = WNDPROC(_wndproc)

                class WNDCLASSW(ctypes.Structure):
                    _fields_ = [
                        ("style", wintypes.UINT),
                        ("lpfnWndProc", WNDPROC),
                        ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int),
                        ("hInstance", ctypes.c_void_p),
                        ("hIcon", ctypes.c_void_p),
                        ("hCursor", ctypes.c_void_p),
                        ("hbrBackground", ctypes.c_void_p),
                        ("lpszMenuName", wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR),
                    ]

                class PIXELFORMATDESCRIPTOR(ctypes.Structure):
                    _fields_ = [
                        ("nSize", wintypes.WORD),
                        ("nVersion", wintypes.WORD),
                        ("dwFlags", wintypes.DWORD),
                        ("iPixelType", ctypes.c_ubyte),
                        ("cColorBits", ctypes.c_ubyte),
                        ("cRedBits", ctypes.c_ubyte),
                        ("cRedShift", ctypes.c_ubyte),
                        ("cGreenBits", ctypes.c_ubyte),
                        ("cGreenShift", ctypes.c_ubyte),
                        ("cBlueBits", ctypes.c_ubyte),
                        ("cBlueShift", ctypes.c_ubyte),
                        ("cAlphaBits", ctypes.c_ubyte),
                        ("cAlphaShift", ctypes.c_ubyte),
                        ("cAccumBits", ctypes.c_ubyte),
                        ("cAccumRedBits", ctypes.c_ubyte),
                        ("cAccumGreenBits", ctypes.c_ubyte),
                        ("cAccumBlueBits", ctypes.c_ubyte),
                        ("cAccumAlphaBits", ctypes.c_ubyte),
                        ("cDepthBits", ctypes.c_ubyte),
                        ("cStencilBits", ctypes.c_ubyte),
                        ("cAuxBuffers", ctypes.c_ubyte),
                        ("iLayerType", ctypes.c_ubyte),
                        ("bReserved", ctypes.c_ubyte),
                        ("dwLayerMask", wintypes.DWORD),
                        ("dwVisibleMask", wintypes.DWORD),
                        ("dwDamageMask", wintypes.DWORD),
                    ]

                wc = WNDCLASSW()
                wc.lpfnWndProc = wndproc_cb
                wc.hInstance = hinst
                wc.lpszClassName = cls_name
                _user32.RegisterClassW(ctypes.byref(wc))

                hwnd = _user32.CreateWindowExW(0, cls_name, "GLProbe", 0, 0, 0, 16, 16, None, None, hinst, None)
                if hwnd:
                    hdc = _user32.GetDC(hwnd)
                    hglrc = None
                    try:
                        pfd = PIXELFORMATDESCRIPTOR()
                        pfd.nSize = ctypes.sizeof(pfd)
                        pfd.nVersion = 1
                        pfd.dwFlags = 0x25  # PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER
                        pfd.cColorBits = 32
                        pfd.cDepthBits = 24
                        pf = _gdi32.ChoosePixelFormat(hdc, ctypes.byref(pfd))
                        if pf and _gdi32.SetPixelFormat(hdc, pf, ctypes.byref(pfd)):
                            hglrc = opengl32.wglCreateContext(hdc)
                            if hglrc and opengl32.wglMakeCurrent(hdc, hglrc):
                                glGetString = opengl32.glGetString
                                glGetString.argtypes = [wintypes.UINT]
                                glGetString.restype = ctypes.c_char_p

                                def _gl_str(enum_val: int) -> str:
                                    raw = glGetString(enum_val)
                                    return raw.decode("utf-8", errors="ignore") if raw else ""

                                result = {
                                    "available": True,
                                    "vendor": _gl_str(0x1F00),
                                    "renderer": _gl_str(0x1F01),
                                    "version": _gl_str(0x1F02),
                                    "glsl_version": _gl_str(0x8B8C),
                                }
                    finally:
                        if hglrc:
                            opengl32.wglMakeCurrent(None, None)
                            opengl32.wglDeleteContext(hglrc)
                        if hdc:
                            _user32.ReleaseDC(hwnd, hdc)
                        _user32.DestroyWindow(hwnd)
                _user32.UnregisterClassW(cls_name, hinst)
            except Exception:
                pass

            self._opengl_cache = dict(result)
            return result

    def probe_dwm_timing(self) -> dict[str, Any]:
        enabled = wintypes.BOOL(0)
        try:
            _dwmapi.DwmIsCompositionEnabled(ctypes.byref(enabled))
        except Exception:
            pass

        ti = _DWM_TIMING_INFO()
        ti.cbSize = ctypes.sizeof(ti)
        hz = 0.0
        frame_ms = 0.0
        c_frame = 0
        dropped = 0
        missed = 0
        try:
            if _dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(ti)) == 0:
                denom = max(1, int(ti.rateRefresh.uiDenominator))
                hz = round(float(ti.rateRefresh.uiNumerator) / denom, 3)
                frame_ms = round(1000.0 / hz, 3) if hz > 0 else 0.0
                c_frame = int(ti.cFrame)
                dropped = int(ti.cFramesDropped)
                missed = int(ti.cFramesMissed)
        except Exception:
            pass

        return {
            "composition_enabled": bool(enabled.value),
            "refresh_rate_hz": hz,
            "frame_period_ms": frame_ms,
            "frames_composed": c_frame,
            "frames_dropped": dropped,
            "frames_missed": missed,
        }

    def get_gpu_info(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            if not refresh and self._cached_info is not None and (now - self._cached_info_ts) < 30.0:
                return dict(self._cached_info)

            adapters = self.enumerate_dxgi_adapters()
            opengl = self.probe_opengl_pipeline(force_refresh=refresh)
            dwm = self.probe_dwm_timing()
            nvapi_drv = self.nvapi.get_driver_info()
            nvapi_tel = self.nvapi.get_telemetry()

            primary_hw = next((a for a in adapters if not a.is_software), adapters[0] if adapters else None)
            info = {
                "adapters": [a.to_dict() for a in adapters],
                "primary_adapter": primary_hw.to_dict() if primary_hw else None,
                "opengl": opengl,
                "dwm": dwm,
                "nvapi": {**nvapi_drv, **nvapi_tel},
                "hardware_3d_accelerated": bool(primary_hw and not primary_hw.is_software and (opengl.get("available") or primary_hw.d3d11_feature_level)),
            }
            self._cached_info = info
            self._cached_info_ts = now
            return dict(info)

    def get_gpu_telemetry(self, *, refresh: bool = True) -> dict[str, Any]:
        dwm = self.probe_dwm_timing()
        nv_tel = self.nvapi.get_telemetry()
        return {
            "timestamp": time.time(),
            "dwm": dwm,
            "nvapi": nv_tel,
        }

    def get_pipeline_summary(self) -> dict[str, Any]:
        info = self.get_gpu_info(refresh=False)
        primary = info.get("primary_adapter") or {}
        opengl = info.get("opengl") or {}
        dwm = info.get("dwm") or {}
        nv = info.get("nvapi") or {}
        return {
            "hardware_3d_accelerated": info.get("hardware_3d_accelerated", False),
            "primary_gpu": primary.get("name", ""),
            "d3d11_feature_level": primary.get("d3d11_feature_level", ""),
            "opengl_renderer": opengl.get("renderer", ""),
            "opengl_version": opengl.get("version", ""),
            "dwm_composition": dwm.get("composition_enabled", False),
            "dwm_refresh_hz": dwm.get("refresh_rate_hz", 0.0),
            "nvapi_driver": nv.get("driver_version", ""),
            "nvapi_temp_c": nv.get("temperature_c"),
            "nvapi_util_pct": nv.get("gpu_utilization_pct"),
        }
