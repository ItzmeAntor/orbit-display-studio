"""Profile store with brand-neutral built-in looks."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.models import ColorLUT, NotFoundError, Profile, ValidationError

_SAFE = re.compile(r"[^A-Za-z0-9 _\-\.\(\)]+")


def builtin_profiles() -> list[Profile]:
    return [
        Profile(
            name="Native Max Refresh", builtin=True, accent="#FF7A1A", tags=["default", "gaming"],
            description="Native resolution at the highest refresh rate, Adaptive-Sync on, Overdrive normal, dynamic contrast off.",
            settings={"adaptive_sync": 1, "overdrive": 1, "dynamic_contrast": 0},
            display={"preset": "native_max"},
        ),
        Profile(
            name="Competitive", builtin=True, accent="#F43F5E", tags=["gaming"],
            description="Fast and clean for shooters: Overdrive normal, Adaptive-Sync on, mild shadow boost, low input lag.",
            settings={"overdrive": 1, "adaptive_sync": 1, "black_equalizer": 3, "dynamic_contrast": 0, "low_blue_light": 0, "low_latency": 1},
            display={"preset": "native_max"},
        ),
        Profile(
            name="Cinema", builtin=True, accent="#A855F7", tags=["media"],
            description="Film-friendly 6500K white point, gentle blue-light reduction and steady contrast.",
            settings={"color_preset": 5, "low_blue_light": 1, "dynamic_contrast": 0, "black_equalizer": 1},
        ),
        Profile(
            name="Reading", builtin=True, accent="#EAB308", tags=["comfort"],
            description="Low-glare eye comfort: stronger blue-light filter, softer contrast, warm 5400K software tint.",
            settings={"low_blue_light": 3, "contrast": 45, "dynamic_contrast": 0},
            lut=ColorLUT(enabled=True, color_temp_k=5400, brightness=95),
        ),
        Profile(
            name="Creator sRGB", builtin=True, accent="#22D3EE", tags=["color"],
            description="Neutral D65 / sRGB: monitor sRGB preset, no tinting, GPU color neutral.",
            settings={"color_preset": 1, "low_blue_light": 0, "dynamic_contrast": 0, "black_equalizer": 0},
            gpu={"vibrance": 50, "hue": 0},
        ),
        Profile(
            name="Night", builtin=True, accent="#6366F1", tags=["comfort"],
            description="Late-night: maximum blue-light reduction, dim backlight and a 4000K software tint.",
            settings={"low_blue_light": 4, "brightness": 30, "dynamic_contrast": 0},
            lut=ColorLUT(enabled=True, color_temp_k=4000, brightness=85),
        ),
    ]


class ProfileStore:
    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._builtins = {p.name.lower(): p for p in builtin_profiles()}

    @staticmethod
    def _file_name(name: str) -> str:
        clean = _SAFE.sub("_", name).strip().replace(" ", "_")
        if not clean:
            raise ValidationError("Profile name is empty")
        return f"{clean[:80]}.json"

    def _user(self) -> dict[str, Profile]:
        out: dict[str, Profile] = {}
        for path in sorted(self.dir.glob("*.json")):
            try:
                p = Profile.from_dict(json.loads(path.read_text(encoding="utf-8")))
                if p.name:
                    out[p.name.lower()] = p
            except Exception:
                continue
        return out

    def list(self) -> list[Profile]:
        with self._lock:
            merged = dict(self._builtins)
            merged.update(self._user())
            builtins_order = [p.name.lower() for p in builtin_profiles()]
            return sorted(merged.values(), key=lambda p: (p.name.lower() not in builtins_order,
                                                          builtins_order.index(p.name.lower()) if p.name.lower() in builtins_order else 0,
                                                          p.name.lower()))

    def get(self, name: str) -> Profile:
        key = (name or "").strip().lower()
        with self._lock:
            user = self._user()
            if key in user:
                return user[key]
            if key in self._builtins:
                return Profile.from_dict(self._builtins[key].to_dict())
        raise NotFoundError(f"Profile '{name}' not found")

    def save(self, profile: Profile) -> Profile:
        if not profile.name.strip():
            raise ValidationError("Profile name is required")
        if len(profile.name) > 80:
            raise ValidationError("Profile name is too long (max 80)")
        profile.builtin = False
        profile.updated_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            (self.dir / self._file_name(profile.name)).write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")
        return profile

    def delete(self, name: str) -> bool:
        key = (name or "").strip().lower()
        with self._lock:
            for path in self.dir.glob("*.json"):
                try:
                    if json.loads(path.read_text(encoding="utf-8")).get("name", "").lower() == key:
                        path.unlink()
                        return True
                except Exception:
                    continue
        if key in self._builtins:
            raise ValidationError(f"'{name}' is a built-in profile and cannot be deleted")
        raise NotFoundError(f"Profile '{name}' not found")

    def export(self, name: str, destination: str | Path) -> Path:
        p = self.get(name)
        dest = Path(destination)
        if dest.is_dir():
            dest = dest / self._file_name(p.name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(p.to_dict(), indent=2), encoding="utf-8")
        return dest

    def import_(self, source: str | Path | dict[str, Any], *, overwrite: bool = True) -> Profile:
        if isinstance(source, dict):
            data = source
        else:
            path = Path(source)
            if not path.is_file():
                raise NotFoundError(f"File not found: {source}")
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValidationError(f"Invalid JSON: {exc}") from exc
        p = Profile.from_dict(data)
        # Legacy Acer Display Studio exports carry raw Acer registers: lock them to Acer monitors.
        if "vcp_settings" in data and not p.vendor_lock and any(int(k, 16) >= 0xE0 for k in p.vcp if str(k).lower().startswith("0x")):
            p.vendor_lock = "acer"
        if not overwrite:
            try:
                self.get(p.name)
                raise ValidationError(f"Profile '{p.name}' already exists")
            except NotFoundError:
                pass
        return self.save(p)
