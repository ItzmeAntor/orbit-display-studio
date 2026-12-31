"""Studio: the single thread-safe facade used by the UI, the REST API and the CLI."""

from __future__ import annotations

import collections
import concurrent.futures
import functools
import json
import logging
import logging.handlers
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.ddc import DDCEngine
from ..core.edid import vendor_name
from ..core.models import (
    CROSSHAIR_DEFAULTS,
    ColorLUT, ConfirmationRequiredError, DisplayMode, Monitor, NotFoundError, OrbitError, Profile, SafetyTimer,
    UnsupportedFeatureError, ValidationError, VCPDefinition, VCPReading, strict_float, strict_int,
)
from ..core.vcp import INPUT_SOURCES, parse_input_source, parse_vcp_code
from ..core.writer import CoalescingWriter
from ..platform import Platform, create_platform
from ..vendors import SEMANTIC_VOCABULARY, VendorPack, VendorRegistry
from .automation import Automation
from .jsonfile import load_json, save_json
from .paths import APP_NAME, COPYRIGHT, PUBLISHER, REPO_URL, VERSION, app_home, sub
from .profiles import ProfileStore
from .settings import Settings

PREFETCH = [0x10, 0x12, 0x14, 0x60, 0x62, 0x87, 0x8D]


def _user_action(fn: Any) -> Any:
    """Monitor traffic of this method goes ahead of background reads."""
    @functools.wraps(fn)
    def wrapper(self: Any, *a: Any, **k: Any) -> Any:
        with self.ddc.priority():
            return fn(self, *a, **k)
    return wrapper


def _anonymous(text: str) -> str:
    """For the report file, which people attach to public issues: no web addresses and no user folder (it has the user's name)."""
    text = re.sub(r"https?://(?!127\.0\.0\.1:\d+/\w+\.js\b)\S+", "<address>", text)  # the own page's scripts may stay
    parts = Path.home().parts
    if len(parts) > 1:
        home = r"[\\/]+".join(re.escape(p.strip("\\/")) for p in parts)  # also with the doubled \\ of error texts
        text = re.sub(home + r"(?!\w)", "~", text, flags=re.I)
    return re.sub(r"(?:\b[a-z]:)?([\\/]+)(?:users|home)\1[^\\/:*?\"'<>|\r\n]+", "~", text, flags=re.I)


class Studio:
    MONITOR_TTL = 15.0

    def __init__(self, *, platform: Platform | None = None, demo: bool = False, home: str | Path | None = None) -> None:
        self.home = Path(home) if home else app_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.platform = platform or create_platform(demo=demo)
        self.demo = self.platform.name == "demo"
        self._lock = threading.RLock()
        self.vendors = VendorRegistry()
        self.ddc = DDCEngine(self.platform.transport, self._describe)
        self.profiles = ProfileStore(sub("profiles", self.home))
        self.profiles.on_deleted = lambda name: self.automation.forget_look(name)
        self.settings = Settings(self.home / "settings.json")
        self.restart_requested = threading.Event()
        self.show_requested = threading.Event()
        from ..elevation import is_admin
        self.runtime: dict[str, Any] = {"shell": "headless", "gpu_flags": "", "restart_supported": False, "admin": is_admin(),
                                        "admin_required": sys.platform == "win32"}

        self.logs_dir = sub("logs", self.home)
        self.log_path = self.logs_dir / "orbit-display.log"
        self._errors: collections.deque[dict[str, Any]] = collections.deque(maxlen=500)
        self._err_seq = 0
        self._logger = logging.getLogger(f"orbit.{id(self)}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        try:
            h = logging.handlers.RotatingFileHandler(self.log_path, maxBytes=1 << 20, backupCount=3, encoding="utf-8")
            h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            self._logger.addHandler(h)
        except OSError:
            pass

        if self.settings.load_problem:
            self.log_error("settings", self.settings.load_problem)

        self._monitors: list[Monitor] = []
        self._monitors_ts = 0.0
        self._identity: dict[str, str] = {}  # device name -> which physical monitor is on it
        self._hydrating = False
        self._crosshair = dict(CROSSHAIR_DEFAULTS)
        self._timers: dict[str, dict[str, Any]] = {}
        self._latest_timer: str | None = None
        self._set_levels: dict[tuple[str, str], int] = {}  # last level Orbit set, for monitors that never say what they are set to
        # The software tint of each monitor. Windows forgets it after sleep, a replug or a restart, so Orbit remembers it.
        # "undimmed" in an entry is the software brightness from before a dim that only stood in for the backlight.
        self._tint_path = self.home / "tint.json"
        self._tint_lock = threading.RLock()
        self._tint_file_lock = threading.Lock()
        self._closed = False
        self._tint_timer: threading.Timer | None = None
        self._tint_on: dict[str, str] = {}  # device name -> monitor (see _tint_key) whose tint was drawn there last
        tints, problem = load_json(self._tint_path)
        self._tints: dict[str, dict[str, Any]] = {k: v for k, v in (tints or {}).items() if isinstance(v, dict)}
        if problem:
            self.log_error("tint", problem)
        self._writer = CoalescingWriter(self._execute_async, self.log_error)
        self.automation = Automation(self, self.home / "automation.json")
        self._api: Any = None

    # =================================================================== logs
    def log_error(self, source: str, message: str, detail: str = "") -> dict[str, Any]:
        with self._lock:
            self._err_seq += 1
            e = {"id": self._err_seq, "timestamp": datetime.now(timezone.utc).isoformat(), "source": str(source),
                 "message": str(message), "detail": str(detail or "")}
            self._errors.append(e)
        try:
            self._logger.error("[%s] %s%s", source, message, f" | {detail}" if detail else "")
        except Exception:
            pass
        return e

    def error_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._errors)[-max(1, min(1000, int(limit))):]

    def export_logs(self, destination: str | Path | None = None) -> str:
        with self._lock:
            entries = [{k: _anonymous(v) if isinstance(v, str) else v for k, v in e.items()} for e in self._errors]
        tail = ""
        if self.log_path.exists():
            try:
                log = self.log_path.read_text(encoding="utf-8", errors="ignore")
                lines = log[-32768:].splitlines()[1 if len(log) > 32768 else 0:]  # half a line could hide what it is about
                # Older versions logged the addresses of webhooks, and such an address is as good as a password.
                tail = _anonymous("\n".join(x for x in lines if "[webhook]" not in x))
            except OSError:
                pass
        out = Path(destination) if destination and str(destination).strip() else self.logs_dir / f"orbit-errors-{datetime.now():%Y%m%d-%H%M%S}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"app": APP_NAME, "version": VERSION, "publisher": PUBLISHER, "platform": self.platform.describe(),
                                   "exported_at": datetime.now(timezone.utc).isoformat(), "errors": entries, "log_tail": tail}, indent=2), encoding="utf-8")
        return str(out)

    def get_settings(self) -> dict[str, Any]:
        return {**self.settings.get(), "runtime": dict(self.runtime)}

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        self.settings.update(patch)
        return self.get_settings()

    def request_restart(self) -> dict[str, Any]:
        if not self.runtime.get("restart_supported"):
            raise UnsupportedFeatureError("Restart is only available in the desktop app. Close and reopen Orbit to apply.")
        self.restart_requested.set()
        return {"ok": True, "message": "Restarting Orbit…"}

    def request_show(self) -> dict[str, Any]:
        if self.runtime.get("shell") not in ("native", "browser"):
            raise UnsupportedFeatureError("This Orbit runs without a window")
        self.show_requested.set()
        return {"ok": True}

    def about(self) -> dict[str, Any]:
        return {"app": APP_NAME, "version": VERSION, "publisher": PUBLISHER, "copyright": COPYRIGHT, "homepage": REPO_URL,
                "demo": self.demo, "home": str(self.home), "platform": self.platform.describe()}

    # =================================================================== monitors
    def _describe(self, device_name: str, code: int) -> VCPDefinition:
        mon = next((m for m in self._monitors if m.device_name.upper() == (device_name or "").upper()), None)
        pack = self.vendors.resolve(mon.manufacturer_code, is_internal=mon.is_internal) if mon else None
        return self.vendors.definition(code, pack)

    def pack_for(self, mon: Monitor) -> VendorPack:
        return self.vendors.resolve(mon.manufacturer_code, is_internal=mon.is_internal)

    def known_monitors(self) -> list[Monitor]:
        """The monitors found last, without looking again."""
        with self._lock:
            mons = list(self._monitors)
        return mons or self.list_monitors(fast=True)

    def list_monitors(self, *, refresh: bool = False, fast: bool = False) -> list[Monitor]:
        with self._lock:
            if not refresh and self._monitors and time.monotonic() - self._monitors_ts < self.MONITOR_TTL:
                return list(self._monitors)
        try:
            raw = self.platform.transport.enumerate(fast=fast)
        except Exception as exc:
            self.log_error("enumerate", "Monitor enumeration failed", str(exc))
            raw = []
        try:
            cfg_map = self.platform.display.config_map()
        except Exception:
            cfg_map = {}

        with self._lock:
            known = {m.monitor_id: m for m in self._monitors}
        rehydrate: list[str] = []
        mons: list[Monitor] = []
        for r in raw:
            dev = r["device_name"]
            ident = f"{r['monitor_id']}|{r.get('serial_number', '')}|{r.get('device_id', '')}"
            if self._identity.get(dev.upper(), ident) != ident:
                self.ddc.forget(dev)  # another monitor was plugged into this output
                known.pop(r["monitor_id"], None)
            self._identity[dev.upper()] = ident
            old = known.get(r["monitor_id"])
            cfg = cfg_map.get(dev.upper(), {})
            internal = bool(cfg.get("is_internal", r.get("is_internal_guess", False)))
            try:
                mode = self.platform.display.current_mode(dev)
                w, h, hz, bpp = mode.width, mode.height, float(mode.refresh_rate), mode.bits_per_pixel
            except Exception:
                rect = r.get("rect") or (0, 0, 0, 0)
                w, h, hz, bpp = max(0, rect[2] - rect[0]), max(0, rect[3] - rect[1]), float(cfg.get("refresh_hz") or 60.0), 32
            if cfg.get("refresh_hz"):
                hz = float(cfg["refresh_hz"])
            mfg = r.get("manufacturer_code", "")
            pack = self.vendors.resolve(mfg, is_internal=internal)

            caps_raw, caps, loaded = "", {}, False
            hit = self.ddc.cached_capabilities(dev)
            if internal:
                ddc_ok, loaded = False, True
            elif hit is not None:
                caps_raw, caps = hit
                loaded = True
                ddc_ok = bool(caps_raw or caps.get("vcp_codes")) or self._probe(dev)
            elif not fast:
                caps_raw, caps = self.ddc.capabilities(dev)
                loaded = True
                ddc_ok = bool(caps_raw or caps.get("vcp_codes")) or self._probe(dev)
            elif old is not None and old.capabilities_loaded:
                # Re-checking in the background: keep what we know instead of switching controls off meanwhile.
                caps_raw, loaded, ddc_ok = old.capabilities_raw, True, old.ddc_supported
                caps = {"mccs_ver": old.mccs_version, "vcp_codes": list(old.supported_vcp_codes)}
                rehydrate.append(dev)
            else:
                ddc_ok = self.platform.transport.name != "none"
                rehydrate.append(dev)

            friendly = r.get("friendly_name") or caps.get("model") or dev
            mons.append(Monitor(
                monitor_id=r["monitor_id"], device_name=dev, friendly_name=friendly, manufacturer_code=mfg,
                vendor_id=pack.vendor_id, vendor_name=pack.name if pack.vendor_id not in ("generic", "internal") else vendor_name(mfg),
                product_code=r.get("product_code", ""), serial_number=r.get("serial_number", ""),
                manufacture_year=r.get("manufacture_year"), manufacture_week=r.get("manufacture_week"),
                width_cm=int(r.get("width_cm") or 0), height_cm=int(r.get("height_cm") or 0), diagonal_in=float(r.get("diagonal_in") or 0.0),
                gamma_edid=float(r.get("gamma_edid") or 2.2), is_internal=internal, is_primary=bool(r.get("is_primary")),
                adapter_name=r.get("adapter_name", ""), device_id=r.get("device_id", ""), native_handle=int(r.get("native_handle") or 0),
                rect=tuple(r.get("rect") or (0, 0, w, h)), width=w, height=h, refresh_hz=round(hz, 2), bits_per_pixel=bpp,
                dpi_scale_pct=self.platform.display.dpi_scale(int(r.get("native_handle") or 0)),
                connection=str(cfg.get("connection") or r.get("connection") or ("Internal Panel" if internal else "External")),
                ddc_supported=ddc_ok, capabilities_raw=caps_raw, mccs_version=caps.get("mccs_ver", ""),
                supported_vcp_codes=list(caps.get("vcp_codes", [])), hdr_supported=bool(cfg.get("hdr_supported")),
                hdr_enabled=bool(cfg.get("hdr_enabled")), wide_color_supported=bool(cfg.get("wide_color_supported")),
                wide_color_enforced=bool(cfg.get("wide_color_enforced")), color_mode=str(cfg.get("color_mode", "SDR")),
                bits_per_channel=int(cfg.get("bits_per_channel") or 8), sdr_white_nits=float(cfg.get("sdr_white_nits") or 80.0),
                capabilities_loaded=loaded, backend=self.platform.name,
            ))
        mons.sort(key=lambda m: (m.is_internal, not m.ddc_supported, not m.is_primary, m.monitor_id))
        with self._lock:
            self._monitors = mons
            self._monitors_ts = time.monotonic()
        if rehydrate:
            self._hydrate(rehydrate)
        return list(mons)

    def _probe(self, dev: str) -> bool:
        try:
            return self.ddc.read(dev, 0x10).supported
        except Exception:
            return False

    def _hydrate(self, devices: list[str]) -> None:
        with self._lock:
            if self._hydrating:
                return
            self._hydrating = True

        def _run() -> None:
            try:
                for dev in devices:
                    try:
                        raw, parsed = self.ddc.capabilities(dev)
                        ok = bool(raw or parsed.get("vcp_codes")) or self._probe(dev)
                        if ok:
                            self.ddc.read_many(dev, PREFETCH, use_cache=False)
                        with self._lock:
                            for m in self._monitors:
                                if m.device_name.upper() == dev.upper():
                                    m.capabilities_raw, m.mccs_version = raw, parsed.get("mccs_ver", "")
                                    m.supported_vcp_codes = list(parsed.get("vcp_codes", []))
                                    m.ddc_supported, m.capabilities_loaded = ok, True
                                    if parsed.get("model") and m.friendly_name == m.device_name:
                                        m.friendly_name = parsed["model"]
                    except Exception as exc:
                        self.log_error("hydrate", f"Capability probe failed for {dev}", str(exc))
            finally:
                with self._lock:
                    self._hydrating = False

        threading.Thread(target=_run, daemon=True, name="OrbitHydrate").start()

    def get_monitor(self, ref: Any = None, *, refresh: bool = False, fast: bool = True) -> Monitor:
        mons = self.list_monitors(refresh=refresh, fast=fast)
        if not mons:
            raise NotFoundError("No displays detected")
        if ref is None or (isinstance(ref, str) and ref.strip().lower() in ("", "default", "auto")):
            return next((m for m in mons if m.ddc_supported and not m.is_internal), next((m for m in mons if m.is_primary), mons[0]))
        if isinstance(ref, int) or (isinstance(ref, str) and ref.strip().isdigit()):
            i = int(ref)
            if 0 <= i < len(mons):
                return mons[i]
            raise NotFoundError(f"Monitor index out of range: {ref}")
        key = str(ref).strip().lower()
        if key == "primary":
            return next((m for m in mons if m.is_primary), mons[0])
        if key in ("internal", "builtin", "laptop"):
            m = next((m for m in mons if m.is_internal), None)
            if m is None:
                raise NotFoundError("No built-in panel detected")
            return m
        if key in ("external",):
            return next((m for m in mons if not m.is_internal), mons[0])
        for m in mons:
            if key in (m.monitor_id.lower(), m.device_name.lower(), m.device_name.replace("\\\\.\\", "").lower()):
                return m
        for m in mons:
            if key == m.vendor_id or key == m.manufacturer_code.lower():
                return m
        for m in mons:
            if key in m.friendly_name.lower():
                return m
        raise NotFoundError(f"Monitor '{ref}' not found")

    def _need_ddc(self, mon: Monitor) -> None:
        if not mon.ddc_supported:
            raise UnsupportedFeatureError(f"Orbit can't reach the settings of {mon.friendly_name}. "
                                          "If it is an external monitor, turn on DDC/CI in the monitor's own menu.")

    def _invalidate_monitors(self) -> None:
        with self._lock:
            self._monitors_ts = 0.0

    # =================================================================== semantic controls
    def controls(self, ref: Any = None, *, read: bool = True, max_age: float | None = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        caps = set(mon.supported_vcp_codes)
        items = []
        codes = []
        for c in pack.controls:
            d = self.vendors.definition(c.code, pack)
            listed = (not caps) or c.code in caps or pack.register(c.code) is not None
            entry = c.to_dict()
            entry.update({"name": d.name, "listed_in_caps": c.code in caps, "available": mon.ddc_supported and listed,
                          "caution": d.caution, "options": None, "value": None, "raw": None, "maximum": None, "reported": True,
                          "default": pack.default_of(c)})
            if c.levels is None and d.values:
                opts = dict(d.values)
                if c.key == "input" and pack.input_values:
                    opts = dict(pack.input_values)
                if mon.supported_vcp_codes and c.code in caps:
                    pass
                entry["options"] = {str(k): v for k, v in opts.items()}
            items.append(entry)
            if entry["available"]:
                codes.append(c.code)
        if read and mon.ddc_supported and codes:
            try:
                readings = self.ddc.read_many(mon.device_name, codes, max_age=max_age)
                for e in items:
                    r = readings.get(e["code"])
                    if r and r.supported:
                        ctl = pack.control(e["key"])
                        e["raw"], e["maximum"] = r.current, r.maximum
                        e["value"] = ctl.decode(r.current) if ctl else r.current
                        # Some firmware answers 255 instead of the current level: writable, but state unknown.
                        e["reported"] = e["value"] is not None
                    elif r is not None and r.silent:
                        e["reported"] = False   # works, but the monitor never says what it is set to
                    elif r is not None:
                        e["available"] = False
                    if not e["reported"]:
                        e["value"] = self._set_levels.get((mon.monitor_id, e["key"]))
            except OrbitError as exc:
                self.log_error("controls", f"Reading controls failed on {mon.monitor_id}", str(exc))
        return {"monitor_id": mon.monitor_id, "vendor": pack.to_dict(), "controls": items}

    def _remember_levels(self, mon: Monitor, writes: list[tuple[int, int]]) -> None:
        """Registers were written successfully: keep the levels, some monitors never report them back."""
        by_code = {c.code: c for c in self.pack_for(mon).controls}
        for code, raw in writes:
            ctl = by_code.get(code)
            level = ctl.decode(raw) if ctl else None
            if level is not None:
                self._set_levels[(mon.monitor_id, ctl.key)] = level

    @_user_action
    def set_control(self, ref: Any, key: str, value: Any, *, confirm: bool = False, background: bool = False) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        if key not in SEMANTIC_VOCABULARY:
            raise ValidationError(f"Unknown control '{key}'")
        if key == "brightness":
            v = strict_int(value, "value")
            if background:
                return {"ok": True, **self.set_brightness_async(mon.monitor_id, v)}
            ok, msg = self.set_brightness(mon.monitor_id, v)
            return {"ok": ok, "message": msg, "monitor_id": mon.monitor_id, "key": key, "value": v}
        self._need_ddc(mon)
        pack = self.pack_for(mon)
        raw: int | None = None
        if key == "input":
            raw = self.vendor_input(pack, parse_input_source(value) if isinstance(value, str) else strict_int(value, "value"))
        ctl = pack.control(key)
        if ctl is None:
            raise UnsupportedFeatureError(f"Orbit can't change '{SEMANTIC_VOCABULARY[key]['label']}' on this monitor. "
                                          "Use the monitor's own menu.")
        if raw is None:
            norm = strict_int(value, "value")
            raw = ctl.encode(norm) if (ctl.levels is not None or ctl.scale is not None) else norm
        if key == "power" and raw >= 4 and not confirm:
            raise ConfirmationRequiredError("Please confirm that you want to turn the screen off.")
        conflicts = self.vendors.check_conflicts(pack, ctl.code, raw, self._state(mon, pack, ctl.code))
        if background:
            return {"ok": True, "conflicts": conflicts, **self.set_vcp_async(mon.monitor_id, ctl.code, raw)}
        seq = pack.sequence_for(key)
        steps: list[tuple[int, int]] = [(ctl.code, raw)]
        if seq is not None:
            guard = self.ddc.read(mon.device_name, seq.guard_code, use_cache=False)
            if guard.supported and guard.current == seq.guard_on:
                steps = [(seq.guard_code, seq.guard_off), (ctl.code, raw), (seq.guard_code, seq.guard_on)]
        ok, msg = self.ddc.write_many(mon.device_name, steps, pace_ms=50.0, retries=3, confirm_destructive=confirm)
        verified: bool | None = None
        actual: int | None = None
        if ok and key not in self._NO_READBACK and (ctl.levels is not None or self.vendors.definition(ctl.code, pack).values):
            verified, actual = self._verify_control(mon, pack, ctl, raw)
            if verified is False:
                ok = False
                msg = (f"{mon.friendly_name} accepted the command but kept its previous "
                       f"{SEMANTIC_VOCABULARY[key]['label']} setting. Another monitor mode may be locking it.")
        if ok:
            self._remember_levels(mon, [(ctl.code, raw)])
        else:
            self.log_error("control", f"{key} failed on {mon.monitor_id}", msg)
        return {"ok": ok, "message": msg, "monitor_id": mon.monitor_id, "key": key, "value": value, "raw": raw,
                "verified": verified, "actual": actual,
                "code_hex": f"0x{ctl.code:02X}", "sequenced": len(steps) > 1,
                "steps": [{"code_hex": f"0x{c:02X}", "value": v} for c, v in steps], "warnings": conflicts["warnings"]}

    # These change what the monitor is showing (or answering), so reading them back proves nothing.
    _NO_READBACK = frozenset({"input", "power", "osd_language"})

    def _verify_control(self, mon: Monitor, pack: VendorPack, ctl: Any, raw: int) -> tuple[bool | None, int | None]:
        """Did the monitor really change? DDC/CI writes are never refused, so the only proof is reading back.

        Returns (True | False | None, normalized value now). None means the monitor doesn't say."""
        valid = set(ctl.levels) if ctl.levels is not None else set(self.vendors.definition(ctl.code, pack).values)
        now: int | None = None
        for pause in (0.06, 0.18, 0.4):
            time.sleep(pause)
            try:
                r = self.ddc.read(mon.device_name, ctl.code, use_cache=False)
            except OrbitError:
                return None, None
            if not r.supported or r.current not in valid:
                return None, None
            now = ctl.decode(r.current)
            if r.current == raw:
                return True, now
        return False, now

    def _state(self, mon: Monitor, pack: VendorPack, code: int) -> dict[int, int]:
        codes = {r.state_code for r in pack.rules if r.code == code and r.state_code is not None}
        if not codes:
            return {}
        try:
            return {c: r.current for c, r in self.ddc.read_many(mon.device_name, sorted(codes)).items() if r.supported}
        except Exception:
            return {}

    # =================================================================== raw VCP
    def get_vcp(self, ref: Any, code: Any, *, use_cache: bool = True) -> VCPReading:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        return self.ddc.read(mon.device_name, code, use_cache=use_cache)

    def set_vcp_async(self, ref: Any, code: Any, value: Any, *, confirm_destructive: bool = False) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        c, v = self.ddc.validate(mon.device_name, code, value, confirm_destructive=confirm_destructive)
        return self._writer.enqueue(("vcp", mon.monitor_id, c), {"monitor_id": mon.monitor_id, "device": mon.device_name, "code": c, "value": v,
                                                                  "confirm": confirm_destructive})

    # =================================================================== brightness
    def get_brightness(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        self._writer.wait_for(("brightness", mon.monitor_id))  # never report the value from before a queued change
        base = {"monitor_id": mon.monitor_id, "max_value": 100, "hdr_enabled": mon.hdr_enabled}
        if mon.is_internal:
            info = self.platform.display.get_backlight(mon.device_name)
            return {**base, "brightness": int(info.get("brightness", 0)), "method": info.get("method", "backlight"), "supported": bool(info.get("supported"))}
        if mon.hdr_enabled:
            sdr = self.platform.display.get_sdr_brightness(mon.device_name)
            return {**base, "brightness": int(sdr.get("level_pct", 0)), "nits": sdr.get("nits"), "method": "hdr_sdr_white", "ddc_locked": True, "supported": True}
        if mon.ddc_supported:
            try:
                r = self.ddc.read(mon.device_name, 0x10)
                if r.supported:
                    mx = r.maximum or 100
                    return {**base, "brightness": round(r.current * 100 / mx), "raw": r.current, "raw_max": mx, "method": "ddc", "supported": True}
            except OrbitError:
                pass
        lut = self._safe_lut(mon)
        return {**base, "brightness": lut.brightness if lut.enabled else 100, "method": "software", "supported": True}

    def _safe_lut(self, mon: Monitor) -> ColorLUT:
        try:
            return self.platform.display.get_lut(mon.device_name)
        except Exception:
            return ColorLUT()

    @_user_action
    def set_brightness(self, ref: Any, value: Any, *, software_fallback: bool = True) -> tuple[bool, str]:
        val = strict_int(value, "value")
        if not 0 <= val <= 100:
            raise ValidationError(f"Brightness must be 0..100 (got {val})")
        mon = self.get_monitor(ref)
        if mon.is_internal:
            return self.platform.display.set_backlight(val, mon.device_name)
        if mon.hdr_enabled:
            return self._set_hdr_level(mon, val, software_fallback=software_fallback)
        if mon.ddc_supported:
            try:
                r = self.ddc.known(mon.device_name, 0x10) or self.ddc.read(mon.device_name, 0x10)  # only the maximum matters
                raw = round(val * (r.maximum or 100) / 100) if r.supported else val
                ok, msg = self.ddc.write(mon.device_name, 0x10, raw)
                if ok:
                    self._undim(mon)
                    return True, f"Brightness {val}% ({mon.friendly_name})"
            except OrbitError:
                pass
            # Dimming the picture instead is only for monitors that really can't be controlled. After one missed
            # reply it would stay on top of the backlight once the monitor answers again.
            if mon.capabilities_loaded or not software_fallback:
                return False, f"{mon.friendly_name} did not answer. Try again in a moment."
        if software_fallback:
            cur = self._safe_lut(mon)
            before = self._undimmed(mon, cur)
            lut = ColorLUT.from_any({**cur.to_dict(), "enabled": True, "brightness": max(10, val)})
            return self._apply_lut(mon, lut, undimmed=before)
        raise UnsupportedFeatureError(f"Orbit can't change the brightness of {mon.friendly_name}")

    def _set_hdr_level(self, mon: Monitor, val: int, *, software_fallback: bool = True) -> tuple[bool, str]:
        before = self._safe_lut(mon)
        ok, msg = self.platform.display.set_sdr_brightness(mon.device_name, val, native_handle=mon.native_handle, lut_fallback=software_fallback)
        if ok:
            after = self._safe_lut(mon)
            if after != before:  # Windows refused, so the picture was dimmed instead
                self._note_tint(mon, after, undimmed=self._undimmed(mon, before))
            elif after.brightness != max(20, val):
                self._undim(mon)
        return ok, msg

    # =================================================================== software tint
    def _apply_lut(self, mon: Monitor, lut: ColorLUT, *, undimmed: int | None = None) -> tuple[bool, str]:
        """Every change of the software color goes through here, so it can be put back when Windows drops it."""
        with self._tint_lock:
            if self._closed:
                return False, "Orbit is closing"  # nobody would be left to take this tint off again
            ok, msg = self.platform.display.apply_lut(mon.device_name, lut)
            if ok:
                self._note_tint(mon, lut, undimmed=undimmed)
        return ok, msg

    def _tint_key(self, mon: Monitor) -> str:
        """The physical monitor. On Windows the monitor_id names the output too, so it changes with the port."""
        key = f"{mon.manufacturer_code}{mon.product_code}-{mon.serial_number}"
        if not mon.serial_number or self._tints.get(key, {}).get("shared"):
            return mon.monitor_id
        if sum((m.manufacturer_code, m.product_code, m.serial_number) == (mon.manufacturer_code, mon.product_code, mon.serial_number)
               for m in self._monitors) > 1:  # some makers give every monitor the same serial number
            self._tints[key] = {"shared": True}
            return mon.monitor_id
        return key

    def _tint_of(self, mon: Monitor) -> dict[str, Any]:
        return self._tints.get(self._tint_key(mon)) or self._tints.get(mon.monitor_id, {})  # older versions only knew the monitor_id

    def _note_tint(self, mon: Monitor, lut: ColorLUT, *, undimmed: int | None = None) -> None:
        with self._tint_lock:
            key, old = self._tint_key(mon), self._tint_of(mon)
            if undimmed is None and old.get("brightness") == lut.brightness:
                undimmed = old.get("undimmed")
            self._tint_on[mon.device_name.upper()] = key
            new = {**lut.to_dict(), **({} if undimmed is None else {"undimmed": undimmed})}
            if new == self._tints.get(key) == self._tints.get(mon.monitor_id):
                return
            self._tints[key] = self._tints[mon.monitor_id] = new
            if self._tint_timer is None and not self._closed:  # a slider drag must not write the file for every step
                self._tint_timer = threading.Timer(1.0, self._save_tints)
                self._tint_timer.daemon = True
                self._tint_timer.start()

    def _save_tints(self) -> None:
        with self._tint_lock:
            if self._tint_timer is not None:
                self._tint_timer.cancel()
                self._tint_timer = None
        with self._tint_file_lock:  # a slider must not wait for the disk
            with self._tint_lock:
                tints = dict(self._tints)
            try:
                save_json(self._tint_path, tints)
            except OSError as exc:
                self.log_error("tint", "The color settings could not be saved", str(exc))

    def _undimmed(self, mon: Monitor, cur: ColorLUT) -> int:
        """Software brightness to go back to once the real brightness can be changed again."""
        return int(self._tint_of(mon).get("undimmed", cur.brightness if cur.enabled else 100))

    def _undim(self, mon: Monitor) -> None:
        """The real brightness works, so a software dim that stood in for it has to go."""
        with self._tint_lock:
            tint = self._tint_of(mon)
            if "undimmed" not in tint:
                return
            lut = ColorLUT.from_any({**tint, "brightness": tint["undimmed"]})
            lut.enabled = self._visible(lut)
            self._tints[self._tint_key(mon)] = {k: v for k, v in tint.items() if k != "undimmed"}
            try:
                self._apply_lut(mon, lut)
            except OrbitError as exc:
                self.log_error("tint", f"Software dimming could not be removed on {mon.monitor_id}", str(exc))

    @staticmethod
    def _visible(lut: ColorLUT) -> bool:
        """Does this tint change the picture at all?"""
        return {**lut.to_dict(), "enabled": False} != ColorLUT().to_dict()

    def reapply_tint(self) -> list[str]:
        """Draw every remembered tint again (after sleep, a replug, a resolution or HDR change, and at start)."""
        done = []
        for mon in self.list_monitors(refresh=True, fast=True):
            try:
                with self._tint_lock:
                    key, tint = self._tint_key(mon), self._tint_of(mon)
                    owner = self._tint_on.get(mon.device_name.upper(), key)
                    if tint.get("enabled"):
                        lut = ColorLUT.from_any(tint)
                    elif owner != key and self._safe_lut(mon).enabled:
                        lut = ColorLUT()  # another monitor was on this output: its tint doesn't belong here
                    else:
                        continue
                    if self._apply_lut(mon, lut)[0]:
                        done.append(mon.monitor_id)
            except Exception as exc:
                self.log_error("tint", f"The tint could not be put back on {mon.monitor_id}", str(exc))
        return done

    def _clear_tints(self) -> None:
        """Quitting turns the tint off on screen. The file keeps it for the next start."""
        mons = self.known_monitors()
        with self._tint_lock:  # the schedule may be drawing one right now
            for mon in mons:
                if self._tint_of(mon).get("enabled"):
                    try:
                        self.platform.display.reset_lut(mon.device_name)
                    except Exception:
                        pass

    def set_brightness_async(self, ref: Any, value: Any) -> dict[str, Any]:
        val = strict_int(value, "value")
        if not 0 <= val <= 100:
            raise ValidationError("Brightness must be 0..100")
        mon = self.get_monitor(ref)
        return self._writer.enqueue(("brightness", mon.monitor_id), {"monitor_id": mon.monitor_id, "value": val})

    def sync_brightness(self, master: Any, offsets: dict[str, int] | None = None, *, only: set[str] | None = None) -> dict[str, Any]:
        level = strict_int(master, "value")
        if not 0 <= level <= 100:
            raise ValidationError("Brightness must be 0..100")
        offs = offsets or {}
        mons = [m for m in self.list_monitors(fast=True) if only is None or m.monitor_id in only]

        def one(mon: Monitor) -> dict[str, Any]:
            off = int(offs.get(mon.monitor_id, offs.get(mon.device_name, 0)))
            t = max(0, min(100, level + off))
            try:
                ok, msg = self.set_brightness(mon.monitor_id, t)
            except Exception as exc:
                ok, msg = False, str(exc)
            return {"monitor_id": mon.monitor_id, "name": mon.friendly_name, "target": t, "offset": off, "ok": ok, "message": msg}

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(4, len(mons)))) as pool:
            res = list(pool.map(one, mons))
        return {"ok": all(r["ok"] for r in res) if res else True, "value": level, "monitors": res}

    def get_sdr_brightness(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        return {**self.platform.display.get_sdr_brightness(mon.device_name), "monitor_id": mon.monitor_id}

    def set_sdr_brightness(self, ref: Any, value: Any) -> tuple[bool, str]:
        v = strict_int(value, "value")
        if not 0 <= v <= 100:
            raise ValidationError("SDR content brightness must be 0..100")
        mon = self.get_monitor(ref)
        return self._set_hdr_level(mon, v)

    # =================================================================== modes / HDR
    def list_modes(self, ref: Any = None) -> list[DisplayMode]:
        mon = self.get_monitor(ref)
        return self.platform.display.list_modes(mon.device_name)

    def set_mode(self, ref: Any, *, width: Any = None, height: Any = None, refresh_rate: Any = None,
                 orientation: Any = None, scaling_mode: Any = None, test_only: bool = False) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        kw = {k: (strict_int(v, k) if v is not None else None) for k, v in
              {"width": width, "height": height, "refresh_rate": refresh_rate, "orientation": orientation, "scaling_mode": scaling_mode}.items()}
        ok, msg = self.platform.display.set_mode(mon.device_name, test_only=test_only, **kw)
        if ok and not test_only:
            self._invalidate_monitors()
            self.automation.remember_modes(force=True)
        return ok, msg

    def apply_native_max(self, ref: Any = None) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        modes = self.list_modes(mon.monitor_id)
        if not modes:
            return False, "Display modes are not available on this platform"
        native = max(modes, key=lambda m: (m.width * m.height, m.refresh_rate))
        best = max((m for m in modes if (m.width, m.height) == (native.width, native.height)), key=lambda m: m.refresh_rate)
        if (mon.width, mon.height) == (best.width, best.height) and abs(mon.refresh_hz - best.refresh_rate) <= 1.0:
            return True, f"Already at {best.width}x{best.height} @ {best.refresh_rate}Hz"
        return self.set_mode(mon.monitor_id, width=best.width, height=best.height, refresh_rate=best.refresh_rate)

    def set_hdr(self, ref: Any, enabled: bool) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        ok, msg = self.platform.display.set_hdr(mon.device_name, bool(enabled))
        if ok:
            self._invalidate_monitors()
        return ok, msg

    # =================================================================== software color
    def get_lut(self, ref: Any = None) -> ColorLUT:
        return self._safe_lut(self.get_monitor(ref))

    def set_lut(self, ref: Any, lut: Any) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        return self._apply_lut(mon, ColorLUT.from_any(lut))

    def set_lut_async(self, ref: Any, lut: Any) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        return self._writer.enqueue(("lut", mon.monitor_id), {"monitor_id": mon.monitor_id, "lut": ColorLUT.from_any(lut).to_dict()})

    def reset_lut(self, ref: Any = None) -> tuple[bool, str]:
        return self._reset_lut(self.get_monitor(ref))

    def _reset_lut(self, mon: Monitor, *, everything: bool = False) -> tuple[bool, str]:
        with self._tint_lock:
            display = self.platform.display
            ok, msg = (display.reset_color_state if everything else display.reset_lut)(mon.device_name)
            if ok:
                self._note_tint(mon, ColorLUT())
        return ok, msg

    @_user_action
    def apply_comfort(self, ref: Any, level: int | None, color_temp_k: int = 6500) -> dict[str, Any]:
        """Low blue light everywhere: the monitor's own filter where Orbit knows it, a software tint otherwise.

        ``level`` None leaves the blue-light level as it is and only changes the warmth."""
        mon = self.get_monitor(ref)
        want = max(1900, min(10000, int(color_temp_k)))
        lvl = None if level is None else max(0, min(4, int(level)))
        out = {"monitor_id": mon.monitor_id, "ok": True, "method": "software", "level": lvl, "color_temp_k": want, "message": "OK"}
        blue = None if lvl is None else lvl * 15
        if mon.ddc_supported and self.pack_for(mon).control("low_blue_light") is not None:
            if lvl is None:
                out.update(method="hardware", level=self._set_levels.get((mon.monitor_id, "low_blue_light")))
            elif self.set_control(mon.monitor_id, "low_blue_light", lvl)["ok"]:
                out["method"], blue = "hardware", 0
        # The hardware filter has no warmth setting, so that part always comes from the software tint.
        cur = self._safe_lut(mon)
        lut = ColorLUT.from_any({**(cur if cur.enabled else ColorLUT()).to_dict(), "color_temp_k": want})
        if blue is not None:
            lut.blue_light_filter = blue
        elif out["method"] == "software":
            out["level"] = min(4, round(lut.blue_light_filter / 15))
        lut.enabled = self._visible(lut)
        if out["method"] == "hardware" and lut == cur:
            return out
        try:
            out["ok"], out["message"] = self._apply_lut(mon, lut)
        except UnsupportedFeatureError as exc:
            out["ok"], out["message"] = False, str(exc)
        return out

    def color_health(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        gc = self.platform.gpu.display_color(mon.device_name)
        return self.platform.display.color_health(mon.monitor_id, mon.device_name, device_id=mon.device_id, gpu_color=gc).to_dict()

    def reset_color(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        ok, msg = self._reset_lut(mon, everything=True)
        gpu_ok, gpu_msg = False, "GPU color control not attached"
        if self.platform.gpu.display_color(mon.device_name).get("attached"):
            try:
                a, m1 = self.platform.gpu.set_vibrance(mon.device_name, 50)
                b, m2 = self.platform.gpu.set_hue(mon.device_name, 0)
                gpu_ok, gpu_msg = a and b, f"{m1}; {m2}"
            except OrbitError as exc:
                gpu_msg = str(exc)
        return {"ok": ok, "monitor_id": mon.monitor_id, "lut_message": msg, "gpu_reset": gpu_ok, "gpu_message": gpu_msg}

    # =================================================================== KVM / crosshair
    @_user_action
    def kvm_switch(self, ref: Any = None, *, input_source: Any = "hdmi1", mute_audio: Any = None, dim_internal_pct: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        code = parse_input_source(input_source)
        label = pack.input_values.get(code) or INPUT_SOURCES.get(code, f"0x{code:02X}")
        ddc_ok, ddc_msg = False, f"Orbit can't switch the input of {mon.friendly_name}"
        if mon.ddc_supported:
            ctl = pack.control("input")
            ups: list[tuple[int, int]] = [(ctl.code if ctl else 0x60, self.vendor_input(pack, code))]
            if mute_audio is not None and pack.control("mute"):
                ups.append((0x8D, 1 if bool(mute_audio) else 2))
            ddc_ok, ddc_msg = self.ddc.write_many(mon.device_name, ups, pace_ms=45.0, retries=2)
        internal = None
        if ddc_ok and dim_internal_pct is not None:  # still looking at this PC if the monitor did not switch
            pct = max(0, min(100, int(dim_internal_pct)))
            try:
                ok_i, m_i = self.platform.display.set_backlight(pct)
                internal = {"ok": ok_i, "brightness": pct, "message": m_i}
            except OrbitError as exc:
                internal = {"ok": False, "brightness": pct, "message": str(exc)}
        return {"ok": ddc_ok, "monitor_id": mon.monitor_id, "input_source": code, "input_label": label,
                "ddc_message": ddc_msg, "mute_audio": mute_audio, "internal_panel": internal}

    @staticmethod
    def vendor_input(pack: VendorPack, code: int) -> int:
        """Translate an MCCS input code (0x11 = HDMI-1) to the vendor's own value when it uses another register."""
        if pack.input_code == 0x60 or not pack.input_values or code in pack.input_values:
            return code
        def norm(s: str) -> str:
            return "".join(ch for ch in s.lower() if ch.isalnum())[:5]
        want = norm(INPUT_SOURCES.get(code, ""))
        for k, label in pack.input_values.items():
            if want and norm(label) == want:
                return k
        return code

    def get_crosshair(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._crosshair)

    def set_crosshair(self, cfg: Any) -> dict[str, Any]:
        if not isinstance(cfg, dict):
            raise ValidationError("Crosshair config must be a JSON object")
        with self._lock:
            c = dict(self._crosshair)
            for k in ("enabled", "style", "color", "size", "thickness", "gap", "opacity", "dot"):
                if k in cfg:
                    c[k] = cfg[k]
            c["enabled"], c["dot"] = bool(c["enabled"]), bool(c["dot"])
            if c["style"] not in ("cross", "dot", "circle", "t", "x"):
                raise ValidationError("style must be cross, dot, circle, t or x")
            if not (isinstance(c["color"], str) and len(c["color"]) in (4, 7) and c["color"].startswith("#")):
                raise ValidationError("color must be #RGB or #RRGGBB")
            c["size"] = max(6, min(128, strict_int(c["size"], "size")))
            c["thickness"] = max(1, min(16, strict_int(c["thickness"], "thickness")))
            c["gap"] = max(0, min(40, strict_int(c["gap"], "gap")))
            c["opacity"] = max(0.1, min(1.0, strict_float(c["opacity"], "opacity")))
            self._crosshair = c
            return dict(c)

    # =================================================================== GPU
    def gpu_color(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        return {**self.platform.gpu.display_color(mon.device_name), "monitor_id": mon.monitor_id}

    def set_gpu_vibrance(self, ref: Any, level: Any) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        return self.platform.gpu.set_vibrance(mon.device_name, strict_int(level, "value"))

    def set_gpu_hue(self, ref: Any, angle: Any) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        return self.platform.gpu.set_hue(mon.device_name, strict_int(angle, "value"))

    # =================================================================== profiles
    def save_profile(self, name: str, *, monitor: Any = None, capture: bool = False, **fields: Any) -> Profile:
        data = {"name": name, **{k: v for k, v in fields.items() if v is not None}}
        prof = Profile.from_dict(data)
        prof.display = {}  # a look is brightness, color and gaming; the resolution stays out of it
        if capture:
            mon = self.get_monitor(monitor)
            pack = self.pack_for(mon)
            if mon.ddc_supported and not prof.settings:
                ctl = self.controls(mon.monitor_id)
                skip = {"input", "power", "osd_lock", "osd_language", "mute", "volume"}
                prof.settings = {c["key"]: int(c["value"]) for c in ctl["controls"] if c.get("value") is not None and c["key"] not in skip}
                prof.vendor_lock = "" if pack.vendor_id == "generic" else prof.vendor_lock
            if "lut" not in fields:
                prof.lut = self._safe_lut(mon)
            if not prof.crosshair:
                prof.crosshair = self.get_crosshair()
            gc = self.platform.gpu.display_color(mon.device_name)
            if not prof.gpu and gc.get("attached"):
                prof.gpu = {"vibrance": gc.get("digital_vibrance"), "hue": gc.get("hue_angle")}
        return self.profiles.save(prof)

    @staticmethod
    def sets_mode(prof: Profile) -> bool:
        """Only one built-in look changes the resolution."""
        return prof.builtin and (prof.display or {}).get("preset") == "native_max"

    def apply_profile(self, name: str, ref: Any = None) -> dict[str, Any]:
        prof = self.profiles.get(name)
        targets = self.list_monitors(fast=True) if isinstance(ref, str) and ref.lower() == "all" else [self.get_monitor(ref)]
        results = [self._apply_profile_to(prof, m) for m in targets]
        if any(r["ok"] for r in results):
            self.automation.active_profile = prof.name
        out = dict(results[0]) if len(results) == 1 else {"ok": all(r["ok"] for r in results), "profile": prof.name, "monitors": results}
        return out

    @_user_action
    def _apply_profile_to(self, prof: Profile, mon: Monitor) -> dict[str, Any]:
        pack = self.pack_for(mon)
        applied: dict[str, Any] = {}
        skipped: list[str] = []
        order = sorted(prof.settings.items(), key=lambda kv: (kv[0] != "adaptive_sync", kv[0] == "overdrive"))
        for key, val in order:
            if key == "brightness":
                try:
                    ok, msg = self.set_brightness(mon.monitor_id, val)
                    if ok:
                        applied[key] = val
                    else:
                        skipped.append(f"brightness: {msg}")
                except OrbitError as exc:
                    skipped.append(f"brightness: {exc}")
                continue
            if not mon.ddc_supported:
                skipped.append(f"{key}: this screen has no such setting")
                continue
            if pack.control(key) is None:
                skipped.append(f"{key}: not available on {pack.name}")
                continue
            try:
                r = self.set_control(mon.monitor_id, key, val)
                if r["ok"]:
                    applied[key] = val
                else:
                    skipped.append(f"{key}: {r['message']}")
            except OrbitError as exc:
                skipped.append(f"{key}: {exc}")
        if prof.vcp:
            if prof.vendor_lock and prof.vendor_lock != pack.vendor_id:
                skipped.append(f"raw registers locked to {prof.vendor_lock} monitors")
            elif mon.ddc_supported:
                ups = [(parse_vcp_code(k), int(v)) for k, v in prof.vcp.items() if not (parse_vcp_code(k) == 0x10 and mon.hdr_enabled)]
                ok, msg = self.ddc.write_many(mon.device_name, ups, pace_ms=40.0, retries=2)
                if ok:
                    self._remember_levels(mon, ups)
                    applied["vcp"] = {f"0x{c:02X}": v for c, v in ups}
                else:
                    skipped.append(msg)
        # The mode comes before the tint: Windows drops the tint when the mode changes.
        mode_ok, mode_msg = True, ""
        wants_mode = self.sets_mode(prof)
        if wants_mode:
            try:
                mode_ok, mode_msg = self.apply_native_max(mon.monitor_id)
            except OrbitError as exc:
                mode_ok, mode_msg = False, str(exc)
        lut, undimmed = ColorLUT.from_any(prof.lut), None
        tint = self._tint_of(mon)
        if "brightness" in applied and "undimmed" in tint:  # dimmed in software just now: the look's own color must not undo it
            undimmed = lut.brightness if lut.enabled else 100
            if not lut.enabled:
                lut = ColorLUT()
            lut.enabled, lut.brightness = True, tint["brightness"]
        lbl = prof.settings.get("low_blue_light")
        soft_blue = bool(lbl and "low_blue_light" not in applied)
        if soft_blue:
            # No hardware filter on this monitor: emulate it with the software color pipeline.
            lut.enabled = True
            lut.blue_light_filter = max(lut.blue_light_filter, int(lbl) * 15)
        try:
            ok_l, msg_l = self._apply_lut(mon, lut, undimmed=undimmed)
        except UnsupportedFeatureError as exc:
            ok_l, msg_l = False, str(exc)
        if soft_blue and ok_l:
            skipped[:] = [x for x in skipped if not x.startswith("low_blue_light")]
            applied["low_blue_light"] = f"{lbl} (software)"
        if prof.gpu and self.platform.gpu.display_color(mon.device_name).get("attached"):
            try:
                if prof.gpu.get("vibrance") is not None:
                    self.platform.gpu.set_vibrance(mon.device_name, int(prof.gpu["vibrance"]))
                if prof.gpu.get("hue") is not None:
                    self.platform.gpu.set_hue(mon.device_name, int(prof.gpu["hue"]))
                applied["gpu"] = dict(prof.gpu)
            except OrbitError as exc:
                skipped.append(f"gpu: {exc}")
        if prof.crosshair:
            try:
                self.set_crosshair(prof.crosshair)
            except OrbitError:
                pass
        worked = bool(applied) or ok_l or (wants_mode and mode_ok)
        problem = "" if worked else (skipped[0] if skipped else msg_l or mode_msg or "Nothing could be applied")
        if worked:
            self.automation.osd("Profile", prof.name, value=prof.name, source="profile")
        else:
            self.log_error("profile", f"'{prof.name}' could not be applied to {mon.monitor_id}", "; ".join([*skipped, msg_l]))
        return {"ok": worked, "message": problem, "profile": prof.name, "monitor_id": mon.monitor_id, "vendor": pack.vendor_id, "applied": applied,
                "skipped": skipped, "lut_ok": ok_l, "lut_message": msg_l, "display_message": mode_msg}

    # =================================================================== reset & safety
    @_user_action
    def reset_defaults(self, ref: Any = None, *, scope: str = "all", confirm: bool = False) -> dict[str, Any]:
        sc = (scope or "all").lower()
        if sc not in ("picture", "gaming", "display", "all"):
            raise ValidationError("scope must be picture, gaming, display or all")
        if sc == "all" and not confirm:
            raise ConfirmationRequiredError("Please confirm: this erases every setting saved in the monitor.")
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        actions: list[str] = []
        if sc in ("picture", "all"):
            try:
                if self._reset_lut(mon)[0]:
                    actions.append("software_color_reset")
            except OrbitError:
                pass
            if mon.ddc_supported and pack.reset_picture:
                ups = [(c, v) for c, v in pack.reset_picture]
                if not mon.hdr_enabled:
                    ups.insert(0, (0x10, 50))
                ok, _ = self.ddc.write_many(mon.device_name, ups, pace_ms=40.0, retries=2)
                if ok:
                    self._remember_levels(mon, ups)
                    actions.append("picture_defaults")
            if self.platform.gpu.display_color(mon.device_name).get("attached"):
                try:
                    self.platform.gpu.set_vibrance(mon.device_name, 50)
                except OrbitError:
                    pass
        if sc in ("gaming", "all"):
            self.set_crosshair({"enabled": False})
            actions.append("crosshair_off")
            if mon.ddc_supported and pack.reset_gaming:
                ok, _ = self.ddc.write_many(mon.device_name, pack.reset_gaming, pace_ms=45.0, retries=2)
                if ok:
                    self._remember_levels(mon, pack.reset_gaming)
                    actions.append("gaming_defaults")
        if sc in ("display", "all"):
            r = self.reset_color(mon.monitor_id)
            actions.append("color_pipeline_reset")
            if r.get("gpu_reset"):
                actions.append("gpu_color_defaults")
            try:
                ok, _ = self.apply_native_max(mon.monitor_id)
                if ok:
                    actions.append("native_max_refresh")
            except OrbitError:
                pass
        if sc == "all" and mon.ddc_supported:
            try:
                ok, _ = self.ddc.write(mon.device_name, 0x04, 1, confirm_destructive=True, retries=1)
                if ok:
                    for key in [k for k in self._set_levels if k[0] == mon.monitor_id]:
                        self._set_levels.pop(key, None)
                    actions.append("factory_reset_0x04")
            except OrbitError as exc:
                self.log_error("reset", "Factory reset trigger failed", str(exc))
        return {"ok": True, "monitor_id": mon.monitor_id, "scope": sc, "actions": actions}

    def snapshot(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        try:
            mode = self.platform.display.current_mode(mon.device_name).to_dict()
        except OrbitError:
            mode = {}
        vcp: dict[str, int] = {}
        if mon.ddc_supported:
            # Not 0x60: the input is not part of a look, and putting it back would take the screen away from another device.
            look = [c for c in pack.controls if c.key in ("overdrive", "adaptive_sync", "low_blue_light", "black_equalizer", "dynamic_contrast", "picture_mode")]
            codes = sorted({0x10, 0x12, 0x14, 0x87} | {c.code for c in look})
            try:
                vcp = {f"0x{c:02X}": r.current for c, r in self.ddc.read_many(mon.device_name, codes, use_cache=False).items() if r.supported and r.access != "ro"}
            except OrbitError:
                pass
            for c in look:  # where the monitor doesn't say what it is set to, use what Orbit set, or leave it out
                reg, level = f"0x{c.code:02X}", self._set_levels.get((mon.monitor_id, c.key))
                if reg not in vcp or c.decode(vcp[reg]) is None:
                    vcp.pop(reg, None)
                    if level is not None:
                        vcp[reg] = c.encode(level)
        level = None  # brightness that is not a monitor register
        if mon.is_internal or mon.hdr_enabled:
            now = self.get_brightness(mon.monitor_id)
            level = now["brightness"] if now["supported"] else None
        gc = self.platform.gpu.display_color(mon.device_name)
        return {"monitor_id": mon.monitor_id, "captured_at": datetime.now(timezone.utc).isoformat(), "display_mode": mode,
                "hdr_enabled": mon.hdr_enabled, "lut": self._safe_lut(mon).to_dict(), "vcp": vcp, "level": level,
                "gpu": {"attached": bool(gc.get("attached")), "vibrance": gc.get("digital_vibrance"), "hue": gc.get("hue_angle")}}

    def restore_look(self, snap: dict[str, Any]) -> dict[str, Any]:
        """Bring back a look captured with :meth:`snapshot`."""
        return self._restore(snap)

    @_user_action
    def _restore(self, snap: dict[str, Any]) -> dict[str, Any]:
        mon = self.get_monitor(snap.get("monitor_id"), refresh=True)
        done: list[str] = []
        dm = snap.get("display_mode") or {}
        try:
            cur = self.platform.display.current_mode(mon.device_name).to_dict()
        except Exception:
            cur = {}
        same_mode = bool(cur) and all(cur.get(k) == dm.get(k) for k in ("width", "height", "refresh_rate", "orientation"))
        if dm.get("width") and not same_mode:  # setting the same mode again would only make the screen flicker
            try:
                if self.set_mode(mon.monitor_id, width=dm["width"], height=dm["height"], refresh_rate=dm.get("refresh_rate"),
                                 orientation=dm.get("orientation", 0))[0]:
                    done.append("display_mode")
            except OrbitError as exc:
                self.log_error("safety", "Mode restore failed", str(exc))
        hdr = snap.get("hdr_enabled")  # None: leave it as it is
        if hdr is not None and mon.hdr_supported and bool(hdr) != mon.hdr_enabled:
            try:
                self.set_hdr(mon.monitor_id, bool(hdr))
                done.append("hdr")
                mon = self.get_monitor(mon.monitor_id)
            except OrbitError as exc:
                self.log_error("safety", "HDR restore failed", str(exc))
        if snap.get("lut") is not None:
            try:
                if self._apply_lut(mon, ColorLUT.from_any(snap["lut"]))[0]:
                    done.append("lut")
            except OrbitError:
                pass
        g = snap.get("gpu") or {}
        if g.get("attached"):
            try:
                if g.get("vibrance") is not None:
                    self.platform.gpu.set_vibrance(mon.device_name, int(g["vibrance"]))
                if g.get("hue") is not None:
                    self.platform.gpu.set_hue(mon.device_name, int(g["hue"]))
                done.append("gpu")
            except OrbitError:
                pass
        if snap.get("vcp") and mon.ddc_supported:
            ups = [(parse_vcp_code(k), int(v)) for k, v in snap["vcp"].items()
                   if parse_vcp_code(k) != 0x60 and not (parse_vcp_code(k) == 0x10 and mon.hdr_enabled)]
            pack = self.pack_for(mon)
            seq = pack.sequence_for("overdrive")
            if seq and any(c == seq.guard_code for c, _ in ups):
                guard_val = dict(ups)[seq.guard_code]
                ups = [(seq.guard_code, seq.guard_off)] + [(c, v) for c, v in ups if c != seq.guard_code] + [(seq.guard_code, guard_val)]
            ok, _ = self.ddc.write_many(mon.device_name, ups, pace_ms=40.0, retries=2)
            if ok:
                self._remember_levels(mon, ups)
                done.append("vcp")
        if snap.get("level") is not None and (mon.is_internal or mon.hdr_enabled):
            try:
                if self.set_brightness(mon.monitor_id, snap["level"])[0]:
                    done.append("brightness")
            except OrbitError as exc:
                self.log_error("safety", "Brightness restore failed", str(exc))
        return {"monitor_id": mon.monitor_id, "restored": done}

    def begin_safety(self, ref: Any = None, *, timeout_sec: Any = 10.0, reason: str = "display_change", snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        t = strict_float(timeout_sec, "timeout_sec")
        if not 0.2 <= t <= 120.0:
            raise ValidationError("timeout_sec must be 0.2..120")
        mon = self.get_monitor(ref)
        snap = dict(snapshot) if snapshot else None
        with self._lock:
            for e in self._timers.values():  # a second change before "Keep": one countdown, back to where the first one began
                if e["state"].status == "pending" and e["state"].monitor_id == mon.monitor_id:
                    e["timer"].cancel()
                    e["state"].status, e["state"].remaining_sec = "replaced", 0.0
                    snap = dict(e["state"].snapshot)
        if snap is None:
            snap = self.snapshot(mon.monitor_id)
        token = uuid.uuid4().hex[:12]
        timer = threading.Timer(t, self._expire, args=(token,))
        timer.daemon = True
        st = SafetyTimer(token, mon.monitor_id, "pending", t, t, time.monotonic(), reason, snap)
        with self._lock:
            self._timers[token] = {"state": st, "timer": timer}
            self._latest_timer = token
        timer.start()
        return st.to_dict()

    def _expire(self, token: str) -> None:
        with self._lock:
            e = self._timers.get(token)
            if not e or e["state"].status != "pending":
                return
            e["state"].status, e["state"].remaining_sec = "reverted", 0.0
            snap = dict(e["state"].snapshot)
        try:
            self._restore(snap)
            self.automation.osd("Changes reverted", "Safety timer expired", source="safety")
        except Exception as exc:
            self.log_error("safety", f"Auto-revert failed ({token})", str(exc))

    def confirm_safety(self, token: str) -> dict[str, Any]:
        with self._lock:
            e = self._timers.get(token)
            if not e:
                raise NotFoundError(f"Safety token '{token}' not found")
            e["timer"].cancel()
            if e["state"].status == "pending":
                e["state"].status, e["state"].remaining_sec = "confirmed", 0.0
            return e["state"].to_dict()

    def revert_safety(self, token: str) -> dict[str, Any]:
        with self._lock:
            e = self._timers.get(token)
            if not e:
                raise NotFoundError(f"Safety token '{token}' not found")
            e["timer"].cancel()
            e["state"].status, e["state"].remaining_sec = "reverted", 0.0
            snap = dict(e["state"].snapshot)
            out = e["state"].to_dict()
        out["restored"] = self._restore(snap)
        return out

    def safety_status(self, token: str | None = None) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            def upd(st: SafetyTimer) -> dict[str, Any]:
                if st.status == "pending":
                    st.remaining_sec = max(0.0, round(st.timeout_sec - (now - st.created_at), 2))
                d = st.to_dict()
                d.pop("snapshot", None)
                return d
            if token:
                e = self._timers.get(token)
                if not e:
                    raise NotFoundError(f"Safety token '{token}' not found")
                return upd(e["state"])
            active = [upd(e["state"]) for e in self._timers.values() if e["state"].status == "pending"]
            latest = upd(self._timers[self._latest_timer]["state"]) if self._latest_timer in self._timers else None
            return {"active": active, "latest": latest}

    # =================================================================== brightness popup
    def popup_gallery(self) -> dict[str, Any]:
        """Every design drawn with the user's theme, colour and name setting."""
        from ..ui import popup_styles as ps
        cfg = ps.clean(self.automation.config.get("popup"))
        out: dict[str, Any] = {"available": ps.Image is not None, "config": cfg, "positions": list(ps.POSITIONS), "sizes": list(ps.SIZES),
                               "themes": list(ps.THEMES), "styles": []}
        if ps.Image is None:
            return out
        import base64
        import io
        name = next((m.friendly_name for m in self.list_monitors(fast=True) if not m.is_internal), "Display")
        for sid, (label, _) in ps.STYLES.items():
            buf = io.BytesIO()
            ps.render(70, name, {**cfg, "style": sid, "size": "medium"}, scale=1.5, edge_width=480).save(buf, "PNG")
            out["styles"].append({"id": sid, "label": label, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()})
        return out

    def popup_preview(self) -> dict[str, Any]:
        """Show the popup without changing any brightness."""
        name = self.platform.system.monitor_under_mouse()
        mon = next((m for m in self.list_monitors(fast=True) if name and m.device_name == name), None) or self.get_monitor(None)
        shown = self.automation.on_osd is not None
        if shown:
            level = int(self.get_brightness(mon.monitor_id).get("brightness", 50))
            self.automation.on_osd({"title": mon.friendly_name, "subtitle": f"{level}%", "value": level, "source": "preview"}, tuple(mon.rect))
        return {"ok": shown, "monitor": mon.friendly_name}

    # =================================================================== async
    def _execute_async(self, key: tuple, p: dict[str, Any]) -> None:
        kind = key[0]
        if kind == "vcp":
            ok, msg = self.ddc.write(p["device"], p["code"], p["value"], confirm_destructive=p.get("confirm", False), retries=2, retry_delay_ms=25.0)
            if ok:
                self._remember_levels(self.get_monitor(p["monitor_id"]), [(p["code"], p["value"])])
        elif kind == "brightness":
            ok, msg = self.set_brightness(p["monitor_id"], p["value"])
        else:
            ok, msg = self.set_lut(p["monitor_id"], p["lut"])
        if not ok:
            raise OrbitError(msg)

    def flush(self, timeout: float = 5.0) -> bool:
        return self._writer.flush(timeout)

    # =================================================================== REST server
    def start_api(self, host: str = "127.0.0.1", port: int = 8421, *, api_key: str | None = None) -> dict[str, Any]:
        from ..api.server import ApiServer
        with self._lock:
            if self._api is None:
                self._api = ApiServer(self)
            return self._api.start(host, port, api_key=api_key)

    def stop_api(self) -> dict[str, Any]:
        with self._lock:
            return self._api.stop() if self._api else {"running": False}

    def shutdown(self, *, reset_tint: bool = False) -> None:
        with self._lock:
            for e in self._timers.values():
                e["timer"].cancel()
        self.automation.shutdown()
        self.flush(1.5)
        self._writer.stop()
        self._closed = True
        if self._tint_timer is not None:
            self._save_tints()
        if reset_tint:
            self._clear_tints()
        try:
            self.stop_api()
        except Exception:
            pass
        for h in list(self._logger.handlers):
            h.close()
            self._logger.removeHandler(h)
