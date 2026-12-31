"""Platform abstraction. Every OS backend implements these four pieces.

Defaults raise :class:`UnsupportedFeatureError` or return neutral data, so a
backend only overrides what its OS can actually do.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from ..core.models import ColorHealth, ColorLUT, DisplayMode, UnsupportedFeatureError


class DDCSession:
    """An open channel to one monitor (Windows keeps one physical handle for a batch)."""

    def read(self, code: int) -> tuple[bool, int, int, int]:
        """Return (ok, current, maximum, vcp_type)."""
        raise UnsupportedFeatureError("Orbit can't read settings from this monitor")

    def write(self, code: int, value: int) -> bool:
        raise UnsupportedFeatureError("Orbit can't change settings on this monitor")


class DDCTransport:
    name = "none"

    def enumerate(self, *, fast: bool = False) -> list[dict[str, Any]]:
        """Raw monitor descriptors. Keys mirror :class:`core.models.Monitor`."""
        return []

    def capabilities(self, device_name: str) -> str:
        return ""

    @contextlib.contextmanager
    def session(self, device_name: str) -> Iterator[DDCSession]:
        raise UnsupportedFeatureError("Orbit can't control external monitors on this system")
        yield DDCSession()  # pragma: no cover


class DisplayControl:
    """OS display pipeline: modes, HDR, backlight, gamma ramps, color health."""

    name = "none"

    def config_map(self) -> dict[str, dict[str, Any]]:
        return {}

    def dpi_scale(self, native_handle: int) -> int:
        return 100

    def current_mode(self, device_name: str) -> DisplayMode:
        raise UnsupportedFeatureError("Orbit can't read the resolution on this system")

    def list_modes(self, device_name: str) -> list[DisplayMode]:
        return []

    def set_mode(self, device_name: str, *, width: int | None = None, height: int | None = None,
                 refresh_rate: int | None = None, orientation: int | None = None,
                 scaling_mode: int | None = None, test_only: bool = False) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Orbit can't change the resolution on this system")

    def set_hdr(self, device_name: str, enabled: bool) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Orbit can't switch HDR on this system")

    def get_sdr_brightness(self, device_name: str) -> dict[str, Any]:
        return {"device_name": device_name, "level_pct": 0, "nits": 80.0, "hdr_enabled": False, "supported": False}

    def set_sdr_brightness(self, device_name: str, pct: int, *, native_handle: int = 0, lut_fallback: bool = True) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Brightness in HDR can only be changed on Windows")

    def get_backlight(self, device_name: str = "") -> dict[str, Any]:
        return {"supported": False, "brightness": 0, "method": "unavailable"}

    def set_backlight(self, pct: int, device_name: str = "") -> tuple[bool, str]:
        raise UnsupportedFeatureError("Orbit can't change the brightness of the built-in screen")

    def get_lut(self, device_name: str) -> ColorLUT:
        return ColorLUT()

    def apply_lut(self, device_name: str, lut: ColorLUT) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Orbit can't change the screen colors on this system")

    def reset_lut(self, device_name: str) -> tuple[bool, str]:
        return self.apply_lut(device_name, ColorLUT(enabled=False))

    def color_health(self, monitor_id: str, device_name: str, *, device_id: str = "", gpu_color: dict[str, Any] | None = None) -> ColorHealth:
        lut = self.get_lut(device_name)
        return ColorHealth(monitor_id=monitor_id, status="healthy", software_lut=lut.enabled)

    def reset_color_state(self, device_name: str) -> tuple[bool, str]:
        try:
            return self.reset_lut(device_name)
        except UnsupportedFeatureError as exc:
            return False, str(exc)


class GPUControl:
    """Graphics-card color: vibrance and hue."""

    name = "none"

    def display_color(self, device_name: str) -> dict[str, Any]:
        return {"attached": False, "digital_vibrance": None, "hue_angle": None}

    def set_vibrance(self, device_name: str, level: int) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Vibrance needs an NVIDIA graphics card on Windows")

    def set_hue(self, device_name: str, angle: int) -> tuple[bool, str]:
        raise UnsupportedFeatureError("Hue needs an NVIDIA graphics card on Windows")


class SystemHooks:
    """Foreground-app detection, global hotkeys, topology events."""

    name = "none"
    supports_hotkeys = False
    supports_brightness_keys = False

    def watch_brightness_keys(self, on_panel: Callable[[int], None], on_key: Callable[[tuple[int, bool], bool], None],
                              on_display: Callable[[], None], stop: Any) -> None:
        """Report built-in panel levels, unnamed laptop keys and monitor changes until ``stop`` is set."""
        stop.wait()

    def wake_brightness_keys(self) -> None:
        pass

    def cover_brightness_popup(self, on: bool) -> None:
        """Make the system's own brightness popup invisible, or normal again."""

    def monitor_under_mouse(self) -> str:
        return ""

    def foreground_app(self) -> str:
        return ""

    def run_event_loop(self, hotkeys: list[tuple[int, str]], on_hotkey: Callable[[int], None],
                       on_topology: Callable[[str], None], stop: Any) -> list[int]:
        """Block until ``stop`` is set. Returns registered hotkey ids. Default: just wait."""
        stop.wait()
        return []

    def wake_event_loop(self) -> None:
        pass


@dataclass
class Platform:
    name: str
    transport: DDCTransport = field(default_factory=DDCTransport)
    display: DisplayControl = field(default_factory=DisplayControl)
    gpu: GPUControl = field(default_factory=GPUControl)
    system: SystemHooks = field(default_factory=SystemHooks)
    notes: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "platform": self.name,
            "ddc": self.transport.name,
            "display": self.display.name,
            "gpu": self.gpu.name,
            "system": self.system.name,
            "hotkeys": self.system.supports_hotkeys,
            "notes": list(self.notes),
        }
