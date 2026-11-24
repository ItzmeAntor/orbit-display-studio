"""Per-OS application data locations (override with ORBIT_DISPLAY_HOME)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Orbit Display Studio"
APP_SLUG = "OrbitDisplay"
VERSION = "1.1.0"
PUBLISHER = "Antor"
REPO_URL = "https://github.com/ItzmeAntor/orbit-display-studio"
COPYRIGHT = f"© 2026 {PUBLISHER}"


def app_home() -> Path:
    override = os.environ.get("ORBIT_DISPLAY_HOME")
    if override:
        p = Path(override)
    elif sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_SLUG
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / APP_SLUG
    else:
        p = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "orbit-display"
    p.mkdir(parents=True, exist_ok=True)
    return p


def sub(name: str, home: Path | None = None) -> Path:
    p = (home or app_home()) / name
    p.mkdir(parents=True, exist_ok=True)
    return p
