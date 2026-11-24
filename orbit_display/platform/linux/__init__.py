"""Linux backend.

* DDC/CI: native ``/dev/i2c-*`` (pure Python, needs the ``i2c-dev`` module and
  membership of the ``i2c`` group) with automatic fallback to ``ddcutil``.
* Monitors / EDID: ``/sys/class/drm``.
* Modes + software gamma: ``xrandr`` (X11) — Wayland compositors expose this
  through their own tools, so Orbit reports it as unsupported there.
* Built-in backlight: ``/sys/class/backlight`` or ``brightnessctl``.
* GPU telemetry: ``nvidia-smi`` when present, sysfs otherwise.
"""

from __future__ import annotations

import contextlib
import glob
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Iterator

from ...core.color import xrandr_gamma_and_brightness
from ...core.edid import INTERNAL_PANEL_MAKERS, parse_edid
from ...core.models import ColorHealth, ColorLUT, DisplayMode, UnsupportedFeatureError, ValidationError
from ..base import DDCSession, DDCTransport, DisplayControl, GPUControl, Platform, SystemHooks

I2C_SLAVE = 0x0703
DDC_ADDR = 0x37


def _run(args: list[str], timeout: float = 6.0) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


# ---------------------------------------------------------------------------
# Native DDC/CI over /dev/i2c-N
# ---------------------------------------------------------------------------

def _checksum(data: bytes, seed: int) -> int:
    c = seed
    for b in data:
        c ^= b
    return c


class _I2CSession(DDCSession):
    def __init__(self, bus: int) -> None:
        import fcntl
        self.fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
        fcntl.ioctl(self.fd, I2C_SLAVE, DDC_ADDR)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self.fd)

    def _send(self, payload: bytes) -> None:
        msg = bytes([0x51, 0x80 | len(payload)]) + payload
        os.write(self.fd, msg + bytes([_checksum(msg, 0x6E)]))

    def read(self, code: int) -> tuple[bool, int, int, int]:
        for _ in range(2):
            try:
                self._send(bytes([0x01, code]))
                time.sleep(0.045)
                r = os.read(self.fd, 12)
            except OSError:
                time.sleep(0.05)
                continue
            # Some adapters prepend the slave address; locate the 0x02 reply opcode.
            i = r.find(b"\x02")
            if i < 2 or len(r) < i + 9:
                continue
            body = r[i:i + 8]
            if body[1] != 0 or body[2] != code:
                return False, 0, 0, 0
            return True, (body[6] << 8) | body[7], (body[4] << 8) | body[5], body[3]
        return False, 0, 0, 0

    def write(self, code: int, value: int) -> bool:
        try:
            self._send(bytes([0x03, code, (value >> 8) & 0xFF, value & 0xFF]))
            time.sleep(0.05)
            return True
        except OSError:
            return False

    def save(self) -> bool:
        try:
            self._send(bytes([0x0C]))
            time.sleep(0.2)
            return True
        except OSError:
            return False

    def capabilities(self) -> str:
        out = bytearray()
        offset = 0
        for _ in range(64):
            try:
                self._send(bytes([0xF3, (offset >> 8) & 0xFF, offset & 0xFF]))
                time.sleep(0.05)
                r = os.read(self.fd, 40)
            except OSError:
                break
            i = r.find(b"\xe3")
            if i < 1:
                break
            length = (r[i - 1] & 0x7F) - 3
            chunk = r[i + 3:i + 3 + max(0, length)]
            if not chunk:
                break
            out += chunk
            offset += len(chunk)
        return out.split(b"\x00", 1)[0].decode("ascii", errors="ignore")


class _DdcutilSession(DDCSession):
    def __init__(self, bus: int) -> None:
        self.bus = str(bus)

    def read(self, code: int) -> tuple[bool, int, int, int]:
        rc, out = _run(["ddcutil", "--bus", self.bus, "getvcp", f"{code:02x}", "--brief"])
        m = re.search(r"VCP\s+[0-9A-Fa-f]+\s+C\s+(\d+)\s+(\d+)", out)
        if m:
            return True, int(m.group(1)), int(m.group(2)), 1
        m = re.search(r"VCP\s+[0-9A-Fa-f]+\s+SNC\s+x([0-9A-Fa-f]+)", out)
        if m:
            return True, int(m.group(1), 16), 255, 0
        m = re.search(r"VCP\s+[0-9A-Fa-f]+\s+CNC\s+x([0-9A-Fa-f]+)\s+x([0-9A-Fa-f]+)\s+x([0-9A-Fa-f]+)\s+x([0-9A-Fa-f]+)", out)
        if m:
            mh, ml, sh, sl = (int(g, 16) for g in m.groups())
            return True, (sh << 8) | sl, (mh << 8) | ml, 0
        return False, 0, 0, 0

    def write(self, code: int, value: int) -> bool:
        rc, _ = _run(["ddcutil", "--bus", self.bus, "setvcp", f"{code:02x}", str(value), "--noverify"])
        return rc == 0

    def save(self) -> bool:
        rc, _ = _run(["ddcutil", "--bus", self.bus, "scs"])
        return rc == 0


class LinuxDDCTransport(DDCTransport):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.has_ddcutil = shutil.which("ddcutil") is not None
        self.name = "i2c-dev" + ("+ddcutil" if self.has_ddcutil else "")
        self._bus_for: dict[str, int] = {}

    @staticmethod
    def _bus_of_connector(conn_dir: Path) -> int | None:
        ddc = conn_dir / "ddc"
        if ddc.exists():
            m = re.search(r"i2c-(\d+)", os.path.realpath(ddc))
            if m:
                return int(m.group(1))
        for p in conn_dir.glob("**/i2c-*"):
            m = re.fullmatch(r"i2c-(\d+)", p.name)
            if m:
                return int(m.group(1))
        return None

    def enumerate(self, *, fast: bool = False) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        x = 0
        for conn in sorted(Path("/sys/class/drm").glob("card*-*")):
            try:
                if (conn / "status").read_text().strip() != "connected":
                    continue
                raw = (conn / "edid").read_bytes()
            except OSError:
                continue
            edid = parse_edid(raw)
            name = conn.name.split("-", 1)[1]
            internal = name.startswith(("eDP", "LVDS", "DSI")) or edid.get("manufacturer_code", "") in INTERNAL_PANEL_MAKERS
            bus = None if internal else self._bus_of_connector(conn)
            if bus is not None:
                self._bus_for[name.upper()] = bus
            mfg, prod = edid.get("manufacturer_code", ""), edid.get("product_code", "")
            results.append({
                "monitor_id": f"{mfg}{prod}-{name}" if mfg else name,
                "device_name": name,
                "friendly_name": edid.get("friendly_name") or f"{mfg} {prod}".strip() or name,
                "manufacturer_code": mfg,
                "product_code": prod,
                "serial_number": edid.get("serial_number", ""),
                "manufacture_year": edid.get("manufacture_year"),
                "manufacture_week": edid.get("manufacture_week"),
                "width_cm": edid.get("width_cm", 0),
                "height_cm": edid.get("height_cm", 0),
                "diagonal_in": edid.get("diagonal_in", 0.0),
                "gamma_edid": edid.get("gamma", 2.2),
                "is_internal_guess": internal,
                "is_primary": x == 0,
                "adapter_name": conn.name.split("-", 1)[0],
                "device_id": f"i2c-{bus}" if bus is not None else "",
                "native_handle": bus or 0,
                "rect": (0, 0, 0, 0),
                "connection": re.sub(r"-\d+$", "", name),
            })
            x += 1
        if not results and self.has_ddcutil:
            results = self._ddcutil_detect()
        return results

    def _ddcutil_detect(self) -> list[dict[str, Any]]:
        rc, out = _run(["ddcutil", "detect", "--brief"], timeout=15)
        mons: list[dict[str, Any]] = []
        for block in re.split(r"\n(?=Display \d+)", out):
            bus_m = re.search(r"/dev/i2c-(\d+)", block)
            mon_m = re.search(r"Monitor:\s+([A-Z]{3}):([^:\n]*):?([^\n]*)", block)
            if not bus_m:
                continue
            bus = int(bus_m.group(1))
            name = f"i2c-{bus}"
            self._bus_for[name.upper()] = bus
            mfg = mon_m.group(1) if mon_m else ""
            model = mon_m.group(2).strip() if mon_m else name
            mons.append({"monitor_id": f"{mfg}-{name}", "device_name": name, "friendly_name": model or name,
                         "manufacturer_code": mfg, "serial_number": (mon_m.group(3).strip() if mon_m else ""),
                         "is_internal_guess": False, "is_primary": not mons, "device_id": name, "native_handle": bus})
        return mons

    def _bus(self, device_name: str) -> int:
        key = (device_name or "").upper()
        if key not in self._bus_for:
            self.enumerate()
        if key in self._bus_for:
            return self._bus_for[key]
        m = re.fullmatch(r"I2C-(\d+)", key)
        if m:
            return int(m.group(1))
        raise UnsupportedFeatureError(f"No DDC/CI I2C bus found for {device_name}")

    @contextlib.contextmanager
    def session(self, device_name: str) -> Iterator[DDCSession]:
        bus = self._bus(device_name)
        with self._lock:
            native = None
            if os.access(f"/dev/i2c-{bus}", os.R_OK | os.W_OK):
                with contextlib.suppress(OSError):
                    native = _I2CSession(bus)
            if native is not None:
                try:
                    yield native
                finally:
                    native.close()
            elif self.has_ddcutil:
                yield _DdcutilSession(bus)
            else:
                raise UnsupportedFeatureError(
                    f"/dev/i2c-{bus} is not accessible. Run 'sudo modprobe i2c-dev' and add your user to the 'i2c' group, or install ddcutil.")

    def capabilities(self, device_name: str) -> str:
        try:
            with self.session(device_name) as s:
                if isinstance(s, _I2CSession):
                    return s.capabilities()
                rc, out = _run(["ddcutil", "--bus", str(self._bus(device_name)), "capabilities", "--verbose"], timeout=15)
                m = re.search(r"Unparsed capabilities string:\s*(\(.*\))", out)
                return m.group(1) if m else ""
        except UnsupportedFeatureError:
            return ""


# ---------------------------------------------------------------------------
# Display (xrandr) & backlight
# ---------------------------------------------------------------------------

class LinuxDisplay(DisplayControl):
    def __init__(self) -> None:
        self.has_xrandr = shutil.which("xrandr") is not None and bool(os.environ.get("DISPLAY"))
        self.name = "xrandr" if self.has_xrandr else "sysfs"
        self._luts: dict[str, ColorLUT] = {}

    def _query(self) -> dict[str, dict[str, Any]]:
        if not self.has_xrandr:
            return {}
        rc, out = _run(["xrandr", "--query"])
        outputs: dict[str, dict[str, Any]] = {}
        cur: dict[str, Any] | None = None
        for line in out.splitlines():
            m = re.match(r"^(\S+) connected( primary)?\s*(\d+)?x?(\d+)?", line)
            if m:
                cur = {"name": m.group(1), "primary": bool(m.group(2)), "modes": [], "current": None}
                outputs[m.group(1).upper()] = cur
                continue
            if re.match(r"^\S", line):
                cur = None
                continue
            if cur is not None:
                mm = re.match(r"^\s+(\d+)x(\d+)\S*\s+(.*)$", line)
                if mm:
                    w, h = int(mm.group(1)), int(mm.group(2))
                    for rate in re.finditer(r"([\d.]+)(\*?)(\+?)", mm.group(3)):
                        hz = int(round(float(rate.group(1))))
                        is_cur = rate.group(2) == "*"
                        mode = DisplayMode(w, h, hz, 32, 0, 0, is_cur)
                        cur["modes"].append(mode)
                        if is_cur:
                            cur["current"] = mode
        return outputs

    def _output(self, device_name: str) -> dict[str, Any]:
        q = self._query()
        key = (device_name or "").upper()
        cand = [key, key.replace("-", ""), re.sub(r"^DP-", "DISPLAYPORT-", key), re.sub(r"^HDMI-A-", "HDMI-", key)]
        for c in cand:
            if c in q:
                return q[c]
        raise UnsupportedFeatureError(f"xrandr output for {device_name} not found (Wayland session or unknown connector)")

    def current_mode(self, device_name: str) -> DisplayMode:
        out = self._output(device_name)
        if out["current"] is None:
            raise UnsupportedFeatureError("No active mode")
        return out["current"]

    def list_modes(self, device_name: str) -> list[DisplayMode]:
        try:
            modes = self._output(device_name)["modes"]
        except UnsupportedFeatureError:
            return []
        modes.sort(key=lambda m: (m.width * m.height, m.refresh_rate), reverse=True)
        return modes

    def set_mode(self, device_name: str, *, width: int | None = None, height: int | None = None,
                 refresh_rate: int | None = None, orientation: int | None = None,
                 scaling_mode: int | None = None, test_only: bool = False) -> tuple[bool, str]:
        out = self._output(device_name)
        args = ["xrandr", "--output", out["name"]]
        cur = out["current"]
        if width or height:
            w, h = int(width or cur.width), int(height or cur.height)
            if not (320 <= w <= 16384 and 200 <= h <= 16384):
                raise ValidationError("Invalid resolution")
            args += ["--mode", f"{w}x{h}"]
        if refresh_rate:
            args += ["--rate", str(int(refresh_rate))]
        if orientation is not None:
            if orientation not in (0, 1, 2, 3):
                raise ValidationError("orientation must be 0..3")
            args += ["--rotate", ["normal", "left", "inverted", "right"][orientation]]
        if test_only:
            return True, "xrandr mode accepted (test only)"
        rc, msg = _run(args)
        return rc == 0, ("Display mode applied" if rc == 0 else msg.strip())

    def get_backlight(self, device_name: str = "") -> dict[str, Any]:
        for dev in sorted(glob.glob("/sys/class/backlight/*")):
            try:
                cur = int(Path(dev, "brightness").read_text())
                mx = int(Path(dev, "max_brightness").read_text()) or 1
                return {"supported": True, "brightness": round(cur * 100 / mx), "method": f"sysfs:{Path(dev).name}"}
            except (OSError, ValueError):
                continue
        return {"supported": False, "brightness": 0, "method": "unavailable"}

    def set_backlight(self, pct: int, device_name: str = "") -> tuple[bool, str]:
        pct = max(0, min(100, int(pct)))
        for dev in sorted(glob.glob("/sys/class/backlight/*")):
            try:
                mx = int(Path(dev, "max_brightness").read_text())
                Path(dev, "brightness").write_text(str(round(mx * pct / 100)))
                return True, f"Backlight set to {pct}%"
            except (OSError, ValueError):
                break
        if shutil.which("brightnessctl"):
            rc, msg = _run(["brightnessctl", "set", f"{pct}%"])
            return rc == 0, f"Backlight set to {pct}% (brightnessctl)" if rc == 0 else msg
        raise UnsupportedFeatureError("Backlight not writable: add a udev rule or install brightnessctl")

    def get_lut(self, device_name: str) -> ColorLUT:
        return ColorLUT.from_any(self._luts.get(device_name.upper()))

    def apply_lut(self, device_name: str, lut: ColorLUT) -> tuple[bool, str]:
        out = self._output(device_name)
        (r, g, b), bright = xrandr_gamma_and_brightness(lut)
        rc, msg = _run(["xrandr", "--output", out["name"], "--gamma", f"{r}:{g}:{b}", "--brightness", str(bright)])
        if rc == 0:
            self._luts[device_name.upper()] = lut
            return True, "Software color applied via xrandr gamma"
        return False, msg.strip()

    def color_health(self, monitor_id: str, device_name: str, *, device_id: str = "", gpu_color: dict[str, Any] | None = None) -> ColorHealth:
        lut = self.get_lut(device_name)
        recs = [] if self.has_xrandr else ["Software gamma needs an X11 session; on Wayland use your compositor's night-light."]
        return ColorHealth(monitor_id=monitor_id, status="healthy", software_lut=lut.enabled, recommendations=recs)


class LinuxGPU(GPUControl):
    name = "sysfs+nvidia-smi"

    def adapters(self) -> list[dict[str, Any]]:
        out = []
        for i, card in enumerate(sorted(glob.glob("/sys/class/drm/card[0-9]"))):
            try:
                ven = int(Path(card, "device/vendor").read_text(), 16)
                dev = int(Path(card, "device/device").read_text(), 16)
            except (OSError, ValueError):
                continue
            vendor = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}.get(ven, "Other")
            out.append({"index": i, "name": f"{vendor} GPU ({Path(card).name})", "vendor": vendor,
                        "vendor_hex": f"0x{ven:04X}", "device_hex": f"0x{dev:04X}", "is_software": False})
        return out

    def telemetry(self) -> dict[str, Any]:
        if shutil.which("nvidia-smi"):
            rc, out = _run(["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,driver_version",
                            "--format=csv,noheader,nounits"])
            if rc == 0 and out.strip():
                name, temp, util, drv = [s.strip() for s in out.splitlines()[0].split(",")[:4]]
                return {"available": True, "gpu": name, "temperature_c": float(temp), "utilization_pct": float(util), "driver": drv}
        for hw in glob.glob("/sys/class/drm/card[0-9]/device/hwmon/hwmon*/temp1_input"):
            try:
                return {"available": True, "temperature_c": int(Path(hw).read_text()) / 1000.0, "utilization_pct": None}
            except (OSError, ValueError):
                continue
        return {"available": False}

    def pipeline(self) -> dict[str, Any]:
        a = self.adapters()
        return {"hardware_3d_accelerated": bool(a), "primary_gpu": a[0]["name"] if a else "", "renderer": "Mesa / vendor driver"}


class LinuxHooks(SystemHooks):
    name = "x11" if os.environ.get("DISPLAY") else "headless"

    def foreground_app(self) -> str:
        if not shutil.which("xdotool"):
            return ""
        rc, pid = _run(["xdotool", "getactivewindow", "getwindowpid"], timeout=1.0)
        if rc != 0 or not pid.strip().isdigit():
            return ""
        try:
            return Path(f"/proc/{pid.strip()}/comm").read_text().strip()
        except OSError:
            return ""


def create_platform() -> Platform:
    t = LinuxDDCTransport()
    notes = []
    if not glob.glob("/dev/i2c-*"):
        notes.append("Load the i2c-dev kernel module (sudo modprobe i2c-dev) to enable DDC/CI.")
    if not os.environ.get("DISPLAY"):
        notes.append("No X11 DISPLAY: resolution and software gamma controls are disabled (Wayland).")
    notes.append("Global hotkeys: bind 'orbit-display --brightness +10' in your desktop's keyboard settings.")
    return Platform(name="linux", transport=t, display=LinuxDisplay(), gpu=LinuxGPU(), system=LinuxHooks(), notes=notes)
