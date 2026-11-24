"""App-level settings persisted to settings.json (read by the shell before the window opens)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from ..core.models import ValidationError

DEFAULTS: dict[str, Any] = {
    "performance": "auto",          # auto | high | balanced | low
    "animations": "system",         # system | on | off
    "fps_limit": 0,                 # 0 = match display, or 30 / 60
    "hardware_acceleration": True,  # GPU compositing in the native window (needs restart)
}

CHOICES: dict[str, tuple[Any, ...]] = {
    "performance": ("auto", "high", "balanced", "low"),
    "animations": ("system", "on", "off"),
    "fps_limit": (0, 30, 60),
}


class Settings:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._data = dict(DEFAULTS)
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        try:
                            self._data[k] = self._validate(k, v)
                        except ValidationError:
                            pass
            except (OSError, json.JSONDecodeError):
                pass
        # What the running process actually uses (GPU flag can only change on restart).
        self.applied_hardware_acceleration = bool(self._data["hardware_acceleration"])

    @staticmethod
    def _validate(key: str, value: Any) -> Any:
        if key not in DEFAULTS:
            raise ValidationError(f"Unknown setting '{key}'")
        if key == "hardware_acceleration":
            if not isinstance(value, bool):
                raise ValidationError("hardware_acceleration must be true or false")
            return value
        if key == "fps_limit":
            try:
                value = int(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError("fps_limit must be 0, 30 or 60") from exc
        if value not in CHOICES[key]:
            raise ValidationError(f"{key} must be one of {', '.join(map(str, CHOICES[key]))}")
        return value

    def get(self) -> dict[str, Any]:
        with self._lock:
            out = dict(self._data)
        out["applied_hardware_acceleration"] = self.applied_hardware_acceleration
        out["restart_required"] = out["hardware_acceleration"] != self.applied_hardware_acceleration
        return out

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValidationError("Settings patch must be a JSON object")
        clean = {k: self._validate(k, v) for k, v in patch.items()}
        with self._lock:
            self._data.update(clean)
            try:
                self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            except OSError:
                pass
        return self.get()

    def value(self, key: str) -> Any:
        with self._lock:
            return self._data[key]
