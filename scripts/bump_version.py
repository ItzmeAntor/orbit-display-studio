"""Set the version everywhere in one go.

    python scripts/bump_version.py 1.2.0

Updates: orbit_display/services/paths.py, pyproject.toml, the Windows installer
and the README download name, and opens a CHANGELOG section if missing.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FILES = [
    ("orbit_display/services/paths.py", r'VERSION = "[^"]+"', 'VERSION = "{v}"'),
    ("pyproject.toml", r'(?m)^version = "[^"]+"', 'version = "{v}"'),
    ("packaging/windows/installer.iss", r'#define AppVersion "[^"]+"', '#define AppVersion "{v}"'),
    ("packaging/windows/installer.iss", r"VersionInfoVersion=[\d.]+", "VersionInfoVersion={v}.0"),
    ("README.md", r"OrbitDisplayStudio-[\d.]+-Setup\.exe", "OrbitDisplayStudio-{v}-Setup.exe"),
]


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        print("usage: python scripts/bump_version.py MAJOR.MINOR.PATCH", file=sys.stderr)
        return 2
    v = sys.argv[1]
    for rel, pattern, repl in FILES:
        p = ROOT / rel
        text = p.read_text(encoding="utf-8")
        new, n = re.subn(pattern, repl.format(v=v), text)
        if n == 0:
            print(f"warning: no version found in {rel} ({pattern})", file=sys.stderr)
        p.write_text(new, encoding="utf-8")
        print(f"{rel}: {n} change(s)")
    cl = ROOT / "CHANGELOG.md"
    text = cl.read_text(encoding="utf-8")
    if f"## {v} " not in text:
        text = text.replace("# Changelog\n", f"# Changelog\n\n## {v} — {date.today().isoformat()}\n", 1)
        cl.write_text(text, encoding="utf-8")
        print(f"CHANGELOG.md: added section {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
