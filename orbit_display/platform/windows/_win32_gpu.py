"""NVIDIA driver (NVAPI): digital vibrance and hue per display."""

from __future__ import annotations

import ctypes
import threading
from typing import Any

from ...core.models import UnsupportedFeatureError, ValidationError

_NOT_NVIDIA = "This needs an NVIDIA graphics card, and this screen is not connected to one"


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


class NVAPIController:
    """Safe ctypes wrapper for nvapi64.dll (vibrance and hue)."""

    _ID_INIT = 0x0150E828
    _ID_ENUM_NVIDIA_DISPLAY = 0x9ABDD40D
    _ID_GET_DISP_NAME = 0x22A78B05
    _ID_GET_DVC_EX = 0x0E45002D
    _ID_SET_DVC_EX = 0x4A82C2B1
    _ID_GET_HUE = 0x95B64341
    _ID_SET_HUE = 0xF5A0F22C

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

    def get_display_color(self, device_name: str) -> dict[str, Any]:
        with self._lock:
            h = self._find_display_handle(device_name)
            if h is None:
                return {"attached": False, "digital_vibrance": None, "hue_angle": None}

            dvc_fn = self._resolve(self._ID_GET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            hue_fn = self._resolve(self._ID_GET_HUE, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_HUE_INFO))

            vibrance, angle = 50, 0
            if dvc_fn is not None:
                dvc = _NV_DISPLAY_DVC_INFO_EX()
                dvc.version = ctypes.sizeof(dvc) | (1 << 16)
                if dvc_fn(h, 0, ctypes.byref(dvc)) == 0:
                    vibrance = int(dvc.currentLevel)
            if hue_fn is not None:
                hue = _NV_DISPLAY_HUE_INFO()
                hue.version = ctypes.sizeof(hue) | (1 << 16)
                if hue_fn(h, 0, ctypes.byref(hue)) == 0:
                    angle = int(hue.currentHueAngle)
            return {"attached": True, "digital_vibrance": vibrance, "hue_angle": angle}

    def set_digital_vibrance(self, device_name: str, level: int) -> tuple[bool, str]:
        lvl = int(level)
        if not (0 <= lvl <= 100):
            raise ValidationError(f"Vibrance must be between 0 and 100 (got {level})")
        with self._lock:
            h = self._find_display_handle(device_name)
            if h is None:
                raise UnsupportedFeatureError(_NOT_NVIDIA)
            get_dvc = self._resolve(self._ID_GET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            set_dvc = self._resolve(self._ID_SET_DVC_EX, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_NV_DISPLAY_DVC_INFO_EX))
            if get_dvc is None or set_dvc is None:
                raise UnsupportedFeatureError("The NVIDIA driver on this PC can't change vibrance")

            dvc = _NV_DISPLAY_DVC_INFO_EX()
            dvc.version = ctypes.sizeof(dvc) | (1 << 16)
            get_dvc(h, 0, ctypes.byref(dvc))
            dvc.version = ctypes.sizeof(dvc) | (1 << 16)
            dvc.currentLevel = lvl
            rc = set_dvc(h, 0, ctypes.byref(dvc))
            if rc == 0:
                return True, f"Vibrance {lvl}"
            return False, f"The NVIDIA driver refused the change (error {rc})"

    def set_hue_angle(self, device_name: str, angle: int) -> tuple[bool, str]:
        ang = int(angle)
        if not (0 <= ang <= 359):
            raise ValidationError(f"Hue must be between 0 and 359 (got {angle})")
        with self._lock:
            h = self._find_display_handle(device_name)
            if h is None:
                raise UnsupportedFeatureError(_NOT_NVIDIA)
            set_hue = self._resolve(self._ID_SET_HUE, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32)
            if set_hue is None:
                raise UnsupportedFeatureError("The NVIDIA driver on this PC can't change the hue")
            rc = set_hue(h, 0, ang)
            if rc == 0:
                return True, f"Hue {ang}°"
            return False, f"The NVIDIA driver refused the change (error {rc})"
