"""Build a standalone Orbit Display Studio app for the current OS with PyInstaller.

    python build.py            # one-file executable / .app in dist/
    python build.py --onedir   # faster start, folder output
    python build.py --console  # keep a console window for diagnostics

Outputs:
  Windows  dist/OrbitDisplayStudio.exe   (feed to packaging/windows/installer.iss for a setup.exe)
  macOS    dist/Orbit Display Studio.app
  Linux    dist/orbit-display            (see packaging/linux for .desktop + udev rule)
"""

from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "orbit_display" / "ui" / "web"


def _png(size: int) -> bytes:
    """Draw the orbit mark without Pillow (pure zlib PNG)."""
    import math
    rows = []
    c = (size - 1) / 2
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dx, dy = x - c, y - c
            r = math.hypot(dx, dy) / (size / 2)
            px = (18, 14, 16, 255)
            if r > 1.0:
                px = (0, 0, 0, 0)
            elif 0.56 < r < 0.68 or r < 0.2:
                px = (255, 255, 255, 255)
            sx, sy = dx / (size / 2) - 0.48, dy / (size / 2) + 0.48
            if math.hypot(sx, sy) < 0.14:
                px = (255, 122, 26, 255)
            row += bytes(px)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def make_ico(path: Path) -> None:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [_png(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = b""
    for s, data in zip(sizes, imgs):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(imgs))


def version_file(path: Path) -> None:
    """Windows VERSIONINFO so Explorer > Properties > Details shows the publisher."""
    sys.path.insert(0, str(ROOT))
    from orbit_display.services.paths import APP_NAME, PUBLISHER, VERSION
    v = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{PUBLISHER}'),
      StringStruct('FileDescription', '{APP_NAME}'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'OrbitDisplayStudio'),
      StringStruct('LegalCopyright', 'Copyright (C) 2026 {PUBLISHER}. MIT License.'),
      StringStruct('OriginalFilename', 'OrbitDisplayStudio.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onedir", action="store_true")
    ap.add_argument("--console", action="store_true")
    ap.add_argument("--dist", default=str(ROOT / "dist"), help="output folder (default: dist/)")
    a = ap.parse_args()
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is required: pip install pyinstaller", file=sys.stderr)
        return 1

    name = "OrbitDisplayStudio" if sys.platform == "win32" else ("Orbit Display Studio" if sys.platform == "darwin" else "orbit-display")
    sep = ";" if sys.platform == "win32" else ":"
    work = Path(tempfile.mkdtemp(prefix="orbit-build-"))
    try:
        icon = work / "orbit.ico"
        make_ico(icon)
        make_ico(ROOT / "packaging" / "windows" / "orbit.ico")  # used by the Inno Setup installer
        version_file(work / "version.txt")
        (work / "orbit.png").write_bytes(_png(512))
        entry = work / "orbit_entry.py"
        entry.write_text("import sys\nfrom orbit_display.cli import main\nsys.exit(main())\n", encoding="utf-8")
        args = [
            sys.executable, "-m", "PyInstaller", str(entry), "--noconfirm", "--clean",
            "--name", name, "--distpath", a.dist, "--workpath", str(work / "build"), "--specpath", str(work),
            "--add-data", f"{WEB}{sep}orbit_display/ui/web",
            "--collect-submodules", "orbit_display",
            "--hidden-import", "webview", "--hidden-import", "pystray", "--hidden-import", "PIL",
            "--onedir" if a.onedir else "--onefile",
            "--console" if a.console else "--windowed",
            "--paths", str(ROOT),
        ]
        if sys.platform == "win32":
            # requireAdministrator manifest: Windows asks for admin (UAC) before Orbit starts.
            args += ["--uac-admin", "--icon", str(icon), "--version-file", str(work / "version.txt"), "--collect-all", "webview", "--collect-all", "clr_loader", "--collect-all", "pythonnet"]
        elif sys.platform == "darwin":
            args += ["--icon", str(work / "orbit.png"), "--osx-bundle-identifier", "studio.orbit.display"]
        print(" ".join(args))
        rc = subprocess.call(args, cwd=ROOT)
        if rc == 0:
            print(f"\nBuilt: {ROOT / 'dist'}")
        return rc
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
