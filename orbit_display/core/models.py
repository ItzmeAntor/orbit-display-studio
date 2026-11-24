"""Vendor-neutral data models and domain errors for Orbit Display Studio."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Errors (each carries an HTTP status hint for the REST layer)
# ---------------------------------------------------------------------------

class OrbitError(Exception):
    """Base error raised by the display engine."""

    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(self, message: str, *, status_code: int | None = None, error_code: str | None = None, detail: Any = None):
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.detail = detail


class ValidationError(OrbitError):
    status_code = 400
    error_code = "validation_error"


class NotFoundError(OrbitError):
    status_code = 404
    error_code = "not_found"


class ConfirmationRequiredError(OrbitError):
    status_code = 409
    error_code = "confirmation_required"


class UnsupportedFeatureError(OrbitError):
    status_code = 422
    error_code = "unsupported_feature"


def strict_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or val is None:
        raise ValidationError(f"'{name}' must be an integer (got {val!r})")
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"'{name}' must be an integer (got {val!r})") from exc


def strict_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or val is None:
        raise ValidationError(f"'{name}' must be a number (got {val!r})")
    try:
        return float(val)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"'{name}' must be a number (got {val!r})") from exc


# ---------------------------------------------------------------------------
# Monitors
# ---------------------------------------------------------------------------

@dataclass
class Monitor:
    """Unified descriptor for a connected display on any platform."""

    monitor_id: str
    device_name: str            # OS handle: "\\.\DISPLAY1", "DP-1", "i2c-4", "display:1" ...
    friendly_name: str
    manufacturer_code: str = ""  # 3-letter PNP id from EDID (ACR, DEL, GSM, SAM ...)
    vendor_id: str = "generic"   # vendor pack id resolved from the PNP code
    vendor_name: str = "Generic"
    product_code: str = ""
    serial_number: str = ""
    manufacture_year: int | None = None
    manufacture_week: int | None = None
    width_cm: int = 0
    height_cm: int = 0
    diagonal_in: float = 0.0
    gamma_edid: float = 2.2
    is_internal: bool = False
    is_primary: bool = False
    adapter_name: str = ""
    device_id: str = ""
    native_handle: int = 0       # HMONITOR on Windows, display id on macOS, 0 elsewhere
    rect: tuple[int, int, int, int] = (0, 0, 1920, 1080)
    width: int = 1920
    height: int = 1080
    refresh_hz: float = 60.0
    bits_per_pixel: int = 32
    dpi_scale_pct: int = 100
    connection: str = "Unknown"
    ddc_supported: bool = False
    capabilities_raw: str = ""
    mccs_version: str = ""
    supported_vcp_codes: list[int] = field(default_factory=list)
    hdr_supported: bool = False
    hdr_enabled: bool = False
    wide_color_supported: bool = False
    wide_color_enforced: bool = False
    color_mode: str = "SDR"
    bits_per_channel: int = 8
    sdr_white_nits: float = 80.0
    capabilities_loaded: bool = False
    backend: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["rect"] = list(self.rect)
        data["supported_vcp_hex"] = [f"0x{c:02X}" for c in self.supported_vcp_codes]
        return data


# ---------------------------------------------------------------------------
# VCP
# ---------------------------------------------------------------------------

@dataclass
class VCPDefinition:
    """Static metadata describing an MCCS or vendor VCP code."""

    code: int
    name: str
    category: str
    access: str = "rw"                 # rw | ro | wo
    value_type: str = "continuous"     # continuous | non_continuous | table
    description: str = ""
    min_value: int = 0
    max_value: int | None = None
    values: dict[int, str] = field(default_factory=dict)
    vendor: str = "MCCS"
    destructive: bool = False
    requires_confirmation: bool = False
    caution: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "code_hex": f"0x{self.code:02X}",
            "name": self.name,
            "category": self.category,
            "access": self.access,
            "value_type": self.value_type,
            "description": self.description,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "values": {str(k): v for k, v in self.values.items()},
            "vendor": self.vendor,
            "destructive": self.destructive,
            "requires_confirmation": self.requires_confirmation,
            "caution": self.caution,
        }


@dataclass
class VCPReading:
    """Live VCP register reading."""

    code: int
    name: str
    category: str
    current: int
    maximum: int
    vcp_type: int = 0
    supported: bool = True
    access: str = "rw"
    values: dict[int, str] = field(default_factory=dict)
    vendor: str = "MCCS"
    destructive: bool = False
    caution: bool = False
    cached: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "code_hex": f"0x{self.code:02X}",
            "name": self.name,
            "category": self.category,
            "current": self.current,
            "maximum": self.maximum,
            "vcp_type": self.vcp_type,
            "supported": self.supported,
            "access": self.access,
            "values": {str(k): v for k, v in self.values.items()},
            "label": self.values.get(self.current, ""),
            "vendor": self.vendor,
            "destructive": self.destructive,
            "caution": self.caution,
            "cached": self.cached,
            "error": self.error,
        }


@dataclass
class VCPScan:
    monitor_id: str
    start_code: int
    end_code: int
    probed: int
    supported_count: int
    vendor_count: int
    duration_ms: float
    readings: list[VCPReading] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "monitor_id": self.monitor_id,
            "start_code": self.start_code,
            "end_code": self.end_code,
            "probed": self.probed,
            "supported_count": self.supported_count,
            "vendor_count": self.vendor_count,
            "duration_ms": round(self.duration_ms, 2),
            "readings": [r.to_dict() for r in self.readings],
        }


# ---------------------------------------------------------------------------
# Display modes & software color
# ---------------------------------------------------------------------------

@dataclass
class DisplayMode:
    width: int
    height: int
    refresh_rate: int
    bits_per_pixel: int = 32
    orientation: int = 0    # 0, 1=90, 2=180, 3=270
    scaling_mode: int = 0   # 0 default, 1 stretch, 2 center
    is_current: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ColorLUT:
    """Parameters for the 256-step software gamma ramp (works on every panel)."""

    enabled: bool = False
    brightness: int = 100
    contrast: int = 50
    gamma: float = 1.0
    color_temp_k: int = 6500
    blue_light_filter: int = 0
    black_boost: int = 0
    vibrance: int = 50
    red_gain: float = 1.0
    green_gain: float = 1.0
    blue_gain: float = 1.0
    red_offset: float = 0.0
    green_offset: float = 0.0
    blue_offset: float = 0.0

    _INT = ("brightness", "contrast", "color_temp_k", "blue_light_filter", "black_boost", "vibrance")
    _FLOAT = ("gamma", "red_gain", "green_gain", "blue_gain", "red_offset", "green_offset", "blue_offset")

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("enabled",) + self._INT + self._FLOAT}

    @classmethod
    def from_any(cls, data: Any) -> "ColorLUT":
        if isinstance(data, ColorLUT):
            return cls(**data.to_dict())
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValidationError("LUT must be a JSON object")
        out: dict[str, Any] = {}
        for k, v in data.items():
            if k == "enabled":
                out[k] = bool(v)
            elif k in cls._INT:
                out[k] = strict_int(v, f"lut.{k}")
            elif k in cls._FLOAT:
                out[k] = strict_float(v, f"lut.{k}")
        lut = cls(**out)
        lut.brightness = max(10, min(120, lut.brightness))
        lut.contrast = max(0, min(100, lut.contrast))
        lut.gamma = max(0.4, min(2.8, lut.gamma))
        lut.color_temp_k = max(1900, min(12000, lut.color_temp_k))
        lut.blue_light_filter = max(0, min(100, lut.blue_light_filter))
        lut.black_boost = max(0, min(100, lut.black_boost))
        lut.vibrance = max(0, min(100, lut.vibrance))
        return lut


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------

@dataclass
class Profile:
    """A saved look.

    ``settings`` holds *semantic* controls (``brightness``, ``overdrive``,
    ``adaptive_sync`` ...) that every vendor pack translates to its own VCP
    registers, so one profile works on Acer, Dell, LG, Samsung and others.
    ``vcp`` holds optional raw register overrides for power users.
    """

    name: str
    description: str = ""
    builtin: bool = False
    accent: str = "#FF7A1A"
    settings: dict[str, int] = field(default_factory=dict)
    vcp: dict[str, int] = field(default_factory=dict)
    lut: ColorLUT = field(default_factory=ColorLUT)
    display: dict[str, Any] = field(default_factory=dict)
    gpu: dict[str, Any] = field(default_factory=dict)
    crosshair: dict[str, Any] = field(default_factory=dict)
    vendor_lock: str = ""        # optional: only apply raw vcp on this vendor id
    tags: list[str] = field(default_factory=list)
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "builtin": self.builtin,
            "accent": self.accent,
            "settings": dict(self.settings),
            "vcp": dict(self.vcp),
            "lut": self.lut.to_dict(),
            "display": dict(self.display),
            "gpu": dict(self.gpu),
            "crosshair": dict(self.crosshair),
            "vendor_lock": self.vendor_lock,
            "tags": list(self.tags),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Profile":
        if not isinstance(data, dict):
            raise ValidationError("Profile payload must be a JSON object")

        def _int_map(raw: Any, label: str) -> dict[str, int]:
            if raw is None:
                return {}
            if not isinstance(raw, dict):
                raise ValidationError(f"Profile '{label}' must be a JSON object")
            return {str(k): strict_int(v, f"{label}.{k}") for k, v in raw.items()}

        # Accept legacy Acer Display Studio exports transparently.
        vcp_raw = data.get("vcp") if "vcp" in data else data.get("vcp_settings")
        lut_raw = data.get("lut") if "lut" in data else data.get("software_lut")
        display_raw = data.get("display") if "display" in data else data.get("windows_display")
        gpu_raw = data.get("gpu") if "gpu" in data else data.get("nvapi")
        cross_raw = data.get("crosshair") if "crosshair" in data else data.get("aim_point")
        return cls(
            name=str(data.get("name", "")).strip(),
            description=str(data.get("description", "")),
            builtin=bool(data.get("builtin", False)),
            accent=str(data.get("accent", "#FF7A1A")),
            settings=_int_map(data.get("settings"), "settings"),
            vcp=_int_map(vcp_raw, "vcp"),
            lut=ColorLUT.from_any(lut_raw),
            display=dict(display_raw or {}),
            gpu=dict(gpu_raw or {}),
            crosshair=dict(cross_raw or {}),
            vendor_lock=str(data.get("vendor_lock", "")),
            tags=[str(t) for t in (data.get("tags") or [])],
            updated_at=str(data.get("updated_at", "")),
        )


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

@dataclass
class GPUAdapter:
    index: int
    name: str
    vendor_id: int
    device_id: int
    dedicated_vram_mb: int = 0
    shared_memory_mb: int = 0
    is_software: bool = False
    feature_level: str = ""
    outputs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["vendor_hex"] = f"0x{self.vendor_id:04X}"
        data["device_hex"] = f"0x{self.device_id:04X}"
        data["vendor"] = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel", 0x106B: "Apple", 0x5143: "Qualcomm", 0x1414: "Microsoft"}.get(self.vendor_id, "Other")
        return data


@dataclass
class ColorHealth:
    monitor_id: str
    status: str                  # healthy | warning | conflict
    hdr_enabled: bool = False
    auto_color_management: bool = False
    night_light: bool = False
    software_lut: bool = False
    icc_profile: str = ""
    gpu_color_attached: bool = False
    gpu_vibrance: int | None = None
    gpu_hue: int | None = None
    conflicts: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SafetyTimer:
    token: str
    monitor_id: str
    status: str                  # pending | confirmed | reverted
    timeout_sec: float = 10.0
    remaining_sec: float = 10.0
    created_at: float = 0.0
    reason: str = ""
    snapshot: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
