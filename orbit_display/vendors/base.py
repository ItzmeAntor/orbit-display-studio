"""Vendor pack model.

A *vendor pack* teaches Orbit about one monitor brand:

* extra VCP registers (gaming / hidden / service codes),
* *semantic controls* – brand-neutral names such as ``overdrive`` or
  ``low_blue_light`` mapped onto that brand's registers and values,
* firmware conflict rules (e.g. Acer locks Overdrive while FreeSync is on),
* optional guarded write sequences and reset defaults.

Packs are plain data, so the community can ship new ones as JSON files
(see ``docs/VENDOR_PACKS.md``) without touching Python.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..core.models import ValidationError, VCPDefinition

# Brand-neutral vocabulary used by profiles, automation and the UI.
SEMANTIC_VOCABULARY: dict[str, dict[str, Any]] = {
    "brightness":        {"label": "Brightness", "group": "picture", "min": 0, "max": 100},
    "contrast":          {"label": "Contrast", "group": "picture", "min": 0, "max": 100},
    "sharpness":         {"label": "Sharpness", "group": "picture", "min": 0, "max": 100},
    "gamma":             {"label": "Gamma", "group": "picture"},
    "color_preset":      {"label": "Color temperature", "group": "color"},
    "red_gain":          {"label": "Red gain", "group": "color", "min": 0, "max": 100},
    "green_gain":        {"label": "Green gain", "group": "color", "min": 0, "max": 100},
    "blue_gain":         {"label": "Blue gain", "group": "color", "min": 0, "max": 100},
    "picture_mode":      {"label": "Picture mode", "group": "picture"},
    "input":             {"label": "Input", "group": "input"},
    "volume":            {"label": "Volume", "group": "audio", "min": 0, "max": 100},
    "mute":              {"label": "Mute", "group": "audio", "levels": ["Unmuted", "Muted"]},
    "osd_lock":          {"label": "Button lock", "group": "osd", "levels": ["Unlocked", "Locked"]},
    "osd_language":      {"label": "OSD language", "group": "osd"},
    "power":             {"label": "Power state", "group": "power"},
    # Normalised gaming vocabulary (level index -> meaning)
    "overdrive":         {"label": "Overdrive", "group": "gaming", "levels": ["Off", "Normal", "Fast", "Fastest"]},
    "adaptive_sync":     {"label": "Adaptive-Sync", "group": "gaming", "levels": ["Off", "On"]},
    "low_blue_light":    {"label": "Low blue light", "group": "comfort", "levels": ["Off", "Low", "Medium", "High", "Max"]},
    "black_equalizer":   {"label": "Shadow boost", "group": "gaming", "min": 0, "max": 10},
    "dynamic_contrast":  {"label": "Dynamic contrast", "group": "picture", "levels": ["Off", "On", "Auto", "High"]},
    "low_latency":       {"label": "Low input lag", "group": "gaming", "levels": ["Off", "On"]},
    "crosshair_hw":      {"label": "Hardware crosshair", "group": "gaming", "levels": ["Off", "Style 1", "Style 2", "Style 3"]},
    "motion_blur_reduction": {"label": "Motion blur reduction", "group": "gaming", "levels": ["Off", "On"]},
    "eco_mode":          {"label": "Eco mode", "group": "power", "levels": ["Standard", "Eco", "Performance"]},
    "backlight_fine":    {"label": "Fine backlight", "group": "picture", "min": 0, "max": 100},
}


@dataclass
class SemanticControl:
    """Maps one brand-neutral control onto a register.

    ``levels``: raw value for each normalised level index (enum-like controls).
    ``scale``: (raw_min, raw_max) for linear controls; normalised range comes from the vocabulary.
    """

    key: str
    code: int
    levels: list[int] | None = None
    labels: list[str] | None = None
    scale: tuple[int, int] | None = None
    note: str = ""

    def encode(self, normalized: int) -> int:
        if self.levels is not None:
            if not 0 <= normalized < len(self.levels):
                raise ValidationError(f"'{self.key}' level must be 0..{len(self.levels) - 1} (got {normalized})")
            return self.levels[normalized]
        if self.scale is not None:
            voc = SEMANTIC_VOCABULARY.get(self.key, {})
            nmin, nmax = int(voc.get("min", 0)), int(voc.get("max", 100))
            n = max(nmin, min(nmax, normalized))
            rmin, rmax = self.scale
            return int(round(rmin + (n - nmin) * (rmax - rmin) / max(1, nmax - nmin)))
        return int(normalized)

    def decode(self, raw: int) -> int | None:
        if self.levels is not None:
            return self.levels.index(raw) if raw in self.levels else None
        if self.scale is not None:
            voc = SEMANTIC_VOCABULARY.get(self.key, {})
            nmin, nmax = int(voc.get("min", 0)), int(voc.get("max", 100))
            rmin, rmax = self.scale
            if rmax == rmin:
                return nmin
            return int(round(nmin + (raw - rmin) * (nmax - nmin) / (rmax - rmin)))
        return raw

    def to_dict(self) -> dict[str, Any]:
        voc = SEMANTIC_VOCABULARY.get(self.key, {})
        labels = self.labels or voc.get("levels")
        return {
            "key": self.key,
            "label": voc.get("label", self.key),
            "group": voc.get("group", "other"),
            "code": self.code,
            "code_hex": f"0x{self.code:02X}",
            "levels": list(self.levels) if self.levels is not None else None,
            "labels": list(labels) if labels and self.levels is not None else None,
            "scale": list(self.scale) if self.scale else None,
            "min": voc.get("min"),
            "max": voc.get("max"),
            "note": self.note,
        }


@dataclass
class ConflictRule:
    """Warns when writing ``code`` (optionally with a value matching ``when``) under a given state."""

    rule_id: str
    code: int
    level: str                                  # info | warning | caution | danger
    message: str
    recommendation: str = ""
    when: Callable[[int | None], bool] | None = None
    state_code: int | None = None
    state_value: int | None = None

    def matches(self, value: int | None, state: dict[int, int]) -> bool:
        if self.when is not None and not self.when(value):
            return False
        if self.state_code is not None:
            cur = state.get(self.state_code)
            if self.state_value is None:
                return cur is not None
            return cur == self.state_value
        return True


@dataclass
class GuardedSequence:
    """Temporarily flips ``guard_code`` to ``guard_off`` while writing ``target`` (firmware lock-outs)."""

    target_key: str
    guard_code: int
    guard_on: int
    guard_off: int
    reason: str = ""


@dataclass
class VendorPack:
    vendor_id: str
    name: str
    pnp_codes: set[str]
    registers: list[VCPDefinition] = field(default_factory=list)
    controls: list[SemanticControl] = field(default_factory=list)
    rules: list[ConflictRule] = field(default_factory=list)
    sequences: list[GuardedSequence] = field(default_factory=list)
    reset_picture: list[tuple[int, int]] = field(default_factory=list)
    reset_gaming: list[tuple[int, int]] = field(default_factory=list)
    input_values: dict[int, str] = field(default_factory=dict)  # overrides for 0x60 labels
    input_code: int = 0x60
    notes: str = ""
    verified_models: list[str] = field(default_factory=list)
    source: str = "builtin"     # builtin | community | user

    def control(self, key: str) -> SemanticControl | None:
        return next((c for c in self.controls if c.key == key), None)

    def register(self, code: int) -> VCPDefinition | None:
        return next((r for r in self.registers if r.code == code), None)

    def sequence_for(self, key: str) -> GuardedSequence | None:
        return next((s for s in self.sequences if s.target_key == key), None)

    def to_dict(self, *, full: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "vendor_id": self.vendor_id,
            "name": self.name,
            "pnp_codes": sorted(self.pnp_codes),
            "control_count": len(self.controls),
            "register_count": len(self.registers),
            "rule_count": len(self.rules),
            "notes": self.notes,
            "verified_models": list(self.verified_models),
            "source": self.source,
        }
        if full:
            data["registers"] = [r.to_dict() for r in self.registers]
            data["controls"] = [c.to_dict() for c in self.controls]
            data["rules"] = [
                {"rule_id": r.rule_id, "code_hex": f"0x{r.code:02X}", "level": r.level, "message": r.message, "recommendation": r.recommendation}
                for r in self.rules
            ]
            data["sequences"] = [
                {"target": s.target_key, "guard_code": f"0x{s.guard_code:02X}", "guard_on": s.guard_on, "guard_off": s.guard_off, "reason": s.reason}
                for s in self.sequences
            ]
            data["input_values"] = {str(k): v for k, v in self.input_values.items()}
            data["input_code"] = f"0x{self.input_code:02X}"
        return data
