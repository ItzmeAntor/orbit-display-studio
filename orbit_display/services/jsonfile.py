"""Crash-safe JSON files: atomic writes, one known-good backup, and recovery from a damaged file."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any


def _read(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def load_json(path: Path) -> tuple[dict[str, Any] | None, str]:
    """Return ``(data, problem)``. ``problem`` is empty unless the file was damaged.

    A damaged file is kept as ``<name>.damaged`` and the last good backup is used instead.
    """
    if not path.exists():
        return None, ""
    try:
        return _read(path), ""
    except (OSError, ValueError) as exc:
        reason = str(exc)
    try:
        shutil.copyfile(path, path.with_name(path.name + ".damaged"))
    except OSError:
        pass
    try:
        return _read(path.with_name(path.name + ".bak")), f"{path.name} was damaged ({reason}); restored the last good copy"
    except (OSError, ValueError):
        return None, f"{path.name} was damaged ({reason}) and no backup was available; using defaults"


def save_json(path: Path, data: dict[str, Any]) -> None:
    """Write to a temporary file, then swap it in, so a crash can never leave half a file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
    except OSError:
        pass
