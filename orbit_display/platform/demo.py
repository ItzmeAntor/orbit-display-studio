"""Demo backend: realistic simulated monitors for showcases, development and tests."""

from __future__ import annotations

import contextlib
import math
import threading
import time
from typing import Any, Iterator

from ..core.models import ColorHealth, ColorLUT, DisplayMode, UnsupportedFeatureError, ValidationError
from .base import DDCSession, DDCTransport, DisplayControl, GPUControl, Platform, SystemHooks

_SPECS: list[dict[str, Any]] = [
    {
        "monitor_id": "ACR0A4B-DEMO1", "device_name": "DEMO1", "friendly_name": "Acer Nitro XV272U",
        "manufacturer_code": "ACR", "product_code": "0A4B", "serial_number": "DEMO-ACR-01",
        "manufacture_year": 2024, "manufacture_week": 12, "width_cm": 60, "height_cm": 34, "diagonal_in": 27.0,
        "is_primary": True, "adapter_name": "Demo GPU", "rect": (0, 0, 2560, 1440),
        "native": (2560, 1440, 170), "hdr": True, "connection": "DisplayPort (External)",
        "caps": "(prot(monitor)type(lcd)model(XV272U)cmds(01 02 03 07 0C E3 F3)vcp(02 04 05 08 10 12 14(05 06 08 0B) 16 18 1A 60(0F 11 12) 62 6C 6E 70 72 87 8D(01 02) AC AE B2 B6 C6 C8 C9 CA(01 02) CC(01 02 03 04 05 06 0A) D6(01 04 05) DC DF E0 E1 E2 E3 E4 E5 E7 E8)mccs_ver(2.2))",
        "vcp": {0x10: (70, 100), 0x12: (50, 100), 0x14: (5, 11), 0x16: (50, 100), 0x18: (50, 100), 0x1A: (50, 100),
                0x60: (0x0F, 0x12), 0x62: (40, 100), 0x6C: (50, 100), 0x6E: (50, 100), 0x70: (50, 100), 0x72: (120, 160),
                0x87: (5, 10), 0x8D: (2, 2), 0xAC: (14830, 65535), 0xAE: (17000, 65535), 0xB2: (1, 8), 0xB6: (3, 8),
                0xC0: (3120, 65535), 0xC6: (0x45, 255), 0xC8: (0x12, 255), 0xC9: (0x0102, 65535), 0xCA: (2, 2),
                0xCC: (2, 37), 0xD6: (1, 5), 0xDC: (0, 15), 0xDF: (0x0202, 65535),
                0xE0: (0, 15), 0xE1: (0, 2), 0xE2: (4, 27), 0xE3: (2867, 4095), 0xE4: (0, 3), 0xE5: (3, 10),
                0xE6: (1, 1), 0xE7: (1, 3), 0xE8: (0, 4), 0xE9: (255, 6), 0xEA: (255, 6)},
    },
    {
        "monitor_id": "DELA1B2-DEMO2", "device_name": "DEMO2", "friendly_name": "Dell U2723QE",
        "manufacturer_code": "DEL", "product_code": "A1B2", "serial_number": "DEMO-DEL-02",
        "manufacture_year": 2023, "manufacture_week": 40, "width_cm": 60, "height_cm": 34, "diagonal_in": 27.0,
        "is_primary": False, "adapter_name": "Demo GPU", "rect": (2560, 0, 6400, 2160),
        "native": (3840, 2160, 60), "hdr": True, "connection": "USB-C / DisplayPort Alt",
        "caps": "(prot(monitor)type(LCD)model(U2723QE)cmds(01 02 03 07 0C E3 F3)vcp(02 04 05 08 10 12 14(01 05 08 0B 0C) 16 18 1A 52 60(0F 11 12 1B) AA(01 02) AC AE B2 B6 C6 C8 C9 CA D6(01 04 05) DC(00 02 03 05) DF E0 E1 E2 F0 F1 F2 FD)mccs_ver(2.1))",
        "vcp": {0x10: (55, 100), 0x12: (75, 100), 0x14: (5, 12), 0x16: (100, 100), 0x18: (100, 100), 0x1A: (100, 100),
                0x60: (0x1B, 0x1B), 0x87: (50, 100), 0xAA: (1, 4), 0xAC: (13500, 65535), 0xAE: (6000, 65535), 0xB2: (1, 8),
                0xB6: (3, 8), 0xC0: (812, 65535), 0xC8: (0x09, 255), 0xC9: (0x0105, 65535), 0xCA: (2, 2), 0xD6: (1, 5),
                0xDC: (0, 15), 0xDF: (0x0201, 65535), 0xE0: (0, 255), 0xE1: (1, 255), 0xE2: (0, 255), 0xF0: (0, 255),
                0xF1: (2, 255), 0xF2: (0, 255), 0xFD: (0x61, 255)},
    },
    {
        "monitor_id": "GSM5BBF-DEMO3", "device_name": "DEMO3", "friendly_name": "LG 27GP850",
        "manufacturer_code": "GSM", "product_code": "5BBF", "serial_number": "DEMO-GSM-03",
        "manufacture_year": 2022, "manufacture_week": 5, "width_cm": 60, "height_cm": 34, "diagonal_in": 27.0,
        "is_primary": False, "adapter_name": "Demo GPU", "rect": (-2560, 0, 0, 1440),
        "native": (2560, 1440, 165), "hdr": False, "connection": "HDMI",
        "caps": "(prot(monitor)type(LCD)model(27GP850)cmds(01 02 03 0C E3 F3)vcp(02 04 05 08 10 12 14(05 06 08 0B) 16 18 1A 52 60(11 12 0F) 62 87 8D D6(01 04) DF F4(90 91 D0))mccs_ver(2.1))",
        "vcp": {0x10: (80, 100), 0x12: (70, 100), 0x14: (5, 11), 0x16: (50, 100), 0x18: (50, 100), 0x1A: (50, 100),
                0x60: (0x11, 0x12), 0x62: (20, 100), 0x87: (50, 100), 0x8D: (2, 2), 0xD6: (1, 5), 0xDF: (0x0201, 65535),
                0xF4: (0x90, 255)},
    },
    {
        "monitor_id": "BOE0A1C-DEMO4", "device_name": "DEMO4", "friendly_name": "Built-in Retina-class Panel",
        "manufacturer_code": "BOE", "product_code": "0A1C", "is_primary": False, "adapter_name": "Demo iGPU",
        "width_cm": 34, "height_cm": 19, "diagonal_in": 15.6, "rect": (0, 1440, 1920, 2520),
        "native": (1920, 1080, 120), "hdr": False, "connection": "Internal Panel", "internal": True, "caps": "", "vcp": {},
    },
]


class _DemoSession(DDCSession):
    def __init__(self, regs: dict[int, list[int]], lock: threading.RLock) -> None:
        self.regs, self.lock = regs, lock

    def read(self, code: int) -> tuple[bool, int, int, int]:
        time.sleep(0.0005)
        with self.lock:
            r = self.regs.get(code)
            return (True, r[0], r[1], 1) if r else (False, 0, 0, 0)

    def write(self, code: int, value: int) -> bool:
        with self.lock:
            r = self.regs.get(code)
            if r is None:
                return False
            if code == 0xE7 and self.regs.get(0xE6, [0])[0] == 1:
                return False  # mimic Acer firmware: Overdrive locked while FreeSync on
            r[0] = value
            return True

    def save(self) -> bool:
        return True


class DemoState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.regs: dict[str, dict[int, list[int]]] = {s["device_name"]: {k: [v[0], v[1]] for k, v in s["vcp"].items()} for s in _SPECS}
        self.modes: dict[str, DisplayMode] = {}
        self.hdr: dict[str, bool] = {s["device_name"]: False for s in _SPECS}
        self.sdr: dict[str, int] = {}
        self.luts: dict[str, ColorLUT] = {}
        self.backlight = 65
        self.vibrance: dict[str, int] = {}
        self.hue: dict[str, int] = {}
        for s in _SPECS:
            w, h, hz = s["native"]
            self.modes[s["device_name"]] = DisplayMode(w, h, hz, 32, 0, 0, True)


class DemoTransport(DDCTransport):
    name = "demo"

    def __init__(self, state: DemoState) -> None:
        self.s = state

    def enumerate(self, *, fast: bool = False) -> list[dict[str, Any]]:
        out = []
        for spec in _SPECS:
            d = {k: v for k, v in spec.items() if k not in ("vcp", "caps", "native", "hdr", "internal")}
            d["is_internal_guess"] = bool(spec.get("internal"))
            d["native_handle"] = 1000 + _SPECS.index(spec)
            d["device_id"] = f"DEMO#{spec['manufacturer_code']}{spec['product_code']}#{spec['device_name']}"
            out.append(d)
        return out

    def capabilities(self, device_name: str) -> str:
        return next((s["caps"] for s in _SPECS if s["device_name"] == device_name.upper()), "")

    @contextlib.contextmanager
    def session(self, device_name: str) -> Iterator[DDCSession]:
        regs = self.s.regs.get((device_name or "").upper())
        if not regs:
            raise UnsupportedFeatureError(f"{device_name} has no DDC/CI channel")
        yield _DemoSession(regs, self.s.lock)


class DemoDisplay(DisplayControl):
    name = "demo"

    def __init__(self, state: DemoState) -> None:
        self.s = state

    def _spec(self, dev: str) -> dict[str, Any]:
        for sp in _SPECS:
            if sp["device_name"] == (dev or "").upper():
                return sp
        raise UnsupportedFeatureError(f"Unknown demo display {dev}")

    def config_map(self) -> dict[str, dict[str, Any]]:
        out = {}
        for sp in _SPECS:
            dev = sp["device_name"]
            out[dev] = {
                "connection": sp["connection"], "is_internal": bool(sp.get("internal")),
                "refresh_hz": float(self.s.modes[dev].refresh_rate), "bits_per_channel": 10 if sp["hdr"] else 8,
                "hdr_supported": sp["hdr"], "hdr_enabled": self.s.hdr[dev], "wide_color_supported": sp["hdr"],
                "wide_color_enforced": False, "color_mode": "HDR" if self.s.hdr[dev] else "SDR",
                "sdr_white_nits": 80.0 + self.s.sdr.get(dev, 0) * 4.0,
            }
        return out

    def dpi_scale(self, native_handle: int) -> int:
        return 150 if native_handle == 1001 else 100

    def current_mode(self, device_name: str) -> DisplayMode:
        self._spec(device_name)
        return self.s.modes[device_name.upper()]

    def list_modes(self, device_name: str) -> list[DisplayMode]:
        sp = self._spec(device_name)
        w, h, hz = sp["native"]
        cur = self.s.modes[sp["device_name"]]
        res = [(w, h), (1920, 1080), (1680, 1050), (1280, 720)] if w != 1920 else [(1920, 1080), (1600, 900), (1280, 720)]
        rates = sorted({hz, 144 if hz >= 144 else hz, 120 if hz >= 120 else 60, 100 if hz >= 100 else 60, 60}, reverse=True)
        out = []
        for rw, rh in res:
            for r in rates:
                out.append(DisplayMode(rw, rh, r, 32, cur.orientation, 0, (rw, rh, r) == (cur.width, cur.height, cur.refresh_rate)))
        return out

    def set_mode(self, device_name: str, *, width: int | None = None, height: int | None = None,
                 refresh_rate: int | None = None, orientation: int | None = None,
                 scaling_mode: int | None = None, test_only: bool = False) -> tuple[bool, str]:
        cur = self.current_mode(device_name)
        w, h, hz = int(width or cur.width), int(height or cur.height), int(refresh_rate or cur.refresh_rate)
        if orientation is not None and orientation not in (0, 1, 2, 3):
            raise ValidationError("orientation must be 0..3")
        if not any(m.width == w and m.height == h and m.refresh_rate == hz for m in self.list_modes(device_name)):
            raise ValidationError(f"{w}x{h}@{hz}Hz is not supported by this display")
        if test_only:
            return True, "Mode supported (test only)"
        self.s.modes[device_name.upper()] = DisplayMode(w, h, hz, 32, orientation if orientation is not None else cur.orientation,
                                                         scaling_mode if scaling_mode is not None else cur.scaling_mode, True)
        return True, f"Display mode applied: {w}x{h}@{hz}Hz"

    def set_hdr(self, device_name: str, enabled: bool) -> tuple[bool, str]:
        sp = self._spec(device_name)
        if not sp["hdr"]:
            raise UnsupportedFeatureError(f"{sp['friendly_name']} does not support HDR")
        self.s.hdr[sp["device_name"]] = bool(enabled)
        return True, f"HDR {'enabled' if enabled else 'disabled'}"

    def get_sdr_brightness(self, device_name: str) -> dict[str, Any]:
        dev = self._spec(device_name)["device_name"]
        pct = self.s.sdr.get(dev, 0)
        return {"device_name": dev, "level_pct": pct, "nits": 80.0 + pct * 4.0, "hdr_enabled": self.s.hdr[dev], "supported": True}

    def set_sdr_brightness(self, device_name: str, pct: int, *, native_handle: int = 0, lut_fallback: bool = True) -> tuple[bool, str]:
        dev = self._spec(device_name)["device_name"]
        self.s.sdr[dev] = max(0, min(100, int(pct)))
        return True, f"SDR content brightness {pct}% ({80 + pct * 4} nits)"

    def get_backlight(self, device_name: str = "") -> dict[str, Any]:
        return {"supported": True, "brightness": self.s.backlight, "method": "demo-backlight"}

    def set_backlight(self, pct: int, device_name: str = "") -> tuple[bool, str]:
        self.s.backlight = max(0, min(100, int(pct)))
        return True, f"Built-in backlight {self.s.backlight}%"

    def get_lut(self, device_name: str) -> ColorLUT:
        return ColorLUT.from_any(self.s.luts.get(device_name.upper()))

    def apply_lut(self, device_name: str, lut: ColorLUT) -> tuple[bool, str]:
        self._spec(device_name)
        self.s.luts[device_name.upper()] = ColorLUT.from_any(lut)
        return True, "Software color applied" if lut.enabled else "Software color reset"

    def color_health(self, monitor_id: str, device_name: str, *, device_id: str = "", gpu_color: dict[str, Any] | None = None) -> ColorHealth:
        dev = device_name.upper()
        lut = self.get_lut(dev)
        conflicts, recs = [], []
        if self.s.hdr.get(dev) and lut.enabled:
            conflicts.append("HDR is on while a software gamma ramp is active (highlights may clip).")
            recs.append("Reset the software color and use SDR content brightness instead.")
        vib = (gpu_color or {}).get("digital_vibrance")
        if vib not in (None, 50) and self.s.hdr.get(dev):
            conflicts.append(f"GPU vibrance is {vib} while HDR is on.")
            recs.append("Reset vibrance to 50 for accurate HDR.")
        if self.s.hdr.get(dev):
            recs.append("In HDR, many monitors lock DDC brightness; use SDR content brightness.")
        return ColorHealth(monitor_id=monitor_id, status="conflict" if conflicts else "healthy", hdr_enabled=self.s.hdr.get(dev, False),
                           software_lut=lut.enabled, gpu_color_attached=gpu_color is not None and gpu_color.get("attached", False),
                           gpu_vibrance=vib, gpu_hue=(gpu_color or {}).get("hue_angle"), conflicts=conflicts, recommendations=recs)


class DemoGPU(GPUControl):
    name = "demo"

    def __init__(self, state: DemoState) -> None:
        self.s = state
        self.t0 = time.monotonic()

    def adapters(self) -> list[dict[str, Any]]:
        return [
            {"index": 0, "name": "Demo GeForce RTX", "vendor": "NVIDIA", "vendor_hex": "0x10DE", "device_hex": "0x2684",
             "dedicated_vram_mb": 16384, "shared_memory_mb": 16000, "is_software": False, "feature_level": "12_2", "outputs": ["DEMO1", "DEMO2", "DEMO3"]},
            {"index": 1, "name": "Demo Integrated Graphics", "vendor": "Intel", "vendor_hex": "0x8086", "device_hex": "0xA7A0",
             "dedicated_vram_mb": 128, "shared_memory_mb": 8000, "is_software": False, "feature_level": "12_1", "outputs": ["DEMO4"]},
        ]

    def info(self, *, refresh: bool = False) -> dict[str, Any]:
        return {"adapters": self.adapters(), "primary_adapter": self.adapters()[0], "hardware_3d_accelerated": True,
                "opengl": {"available": True, "renderer": "Demo RTX/PCIe", "version": "4.6"},
                "dwm": {"composition_enabled": True, "refresh_rate_hz": 170.0}, "nvapi": {"available": True, "driver_version": "999.99"}}

    def telemetry(self) -> dict[str, Any]:
        t = time.monotonic() - self.t0
        return {"available": True, "timestamp": time.time(), "temperature_c": round(52 + 9 * math.sin(t / 7), 1),
                "utilization_pct": round(38 + 30 * abs(math.sin(t / 3)), 1),
                "dwm": {"refresh_rate_hz": 170.0, "frame_period_ms": 5.88, "frames_dropped": 0}}

    def pipeline(self) -> dict[str, Any]:
        return {"hardware_3d_accelerated": True, "primary_gpu": "Demo GeForce RTX", "d3d11_feature_level": "12_2",
                "opengl_renderer": "Demo RTX/PCIe", "dwm_refresh_hz": 170.0, "renderer": "Demo"}

    def display_color(self, device_name: str) -> dict[str, Any]:
        dev = (device_name or "").upper()
        if dev == "DEMO4":
            return {"attached": False, "digital_vibrance": None, "hue_angle": None}
        return {"attached": True, "digital_vibrance": self.s.vibrance.get(dev, 50), "hue_angle": self.s.hue.get(dev, 0)}

    def set_vibrance(self, device_name: str, level: int) -> tuple[bool, str]:
        if not 0 <= int(level) <= 100:
            raise ValidationError("Vibrance must be 0..100")
        self.s.vibrance[device_name.upper()] = int(level)
        return True, f"Digital vibrance {level}"

    def set_hue(self, device_name: str, angle: int) -> tuple[bool, str]:
        if not 0 <= int(angle) <= 359:
            raise ValidationError("Hue must be 0..359")
        self.s.hue[device_name.upper()] = int(angle)
        return True, f"Hue {angle}°"


class DemoHooks(SystemHooks):
    name = "demo"

    def __init__(self) -> None:
        self.app = "explorer.exe"

    def foreground_app(self) -> str:
        return self.app


def create_platform() -> Platform:
    st = DemoState()
    return Platform(name="demo", transport=DemoTransport(st), display=DemoDisplay(st), gpu=DemoGPU(st), system=DemoHooks(),
                    notes=["Demo mode: monitors are simulated. Launch without --demo to control real hardware."])
