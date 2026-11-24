"""Studio: the single thread-safe facade used by the UI, the REST API and the CLI."""

from __future__ import annotations

import collections
import concurrent.futures
import json
import logging
import logging.handlers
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
    ColorLUT, ConfirmationRequiredError, DisplayMode, Monitor, NotFoundError, OrbitError, Profile, SafetyTimer,
    UnsupportedFeatureError, ValidationError, VCPDefinition, VCPReading, VCPScan, strict_float, strict_int,
)
from ..core.vcp import INPUT_SOURCES, parse_input_source, parse_vcp_code
from ..core.writer import CoalescingWriter
from ..platform import Platform, create_platform
from ..vendors import SEMANTIC_VOCABULARY, VendorPack, VendorRegistry
from .automation import Automation
from .paths import APP_NAME, COPYRIGHT, PUBLISHER, REPO_URL, VERSION, app_home, sub
from .profiles import ProfileStore
from .settings import Settings

PREFETCH = [0x10, 0x12, 0x14, 0x60, 0x62, 0x87, 0x8D]


class Studio:
    MONITOR_TTL = 15.0

    def __init__(self, *, platform: Platform | None = None, demo: bool = False, home: str | Path | None = None) -> None:
        self.home = Path(home) if home else app_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.platform = platform or create_platform(demo=demo)
        self.demo = self.platform.name == "demo"
        self._lock = threading.RLock()
        self.vendors = VendorRegistry(sub("vendors", self.home))
        self.ddc = DDCEngine(self.platform.transport, self._describe)
        self.profiles = ProfileStore(sub("profiles", self.home))
        self.settings = Settings(self.home / "settings.json")
        self.restart_requested = threading.Event()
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

        self._monitors: list[Monitor] = []
        self._monitors_ts = 0.0
        self._hydrating = False
        self._crosshair = {"enabled": False, "style": "cross", "color": "#FF7A1A", "size": 24, "thickness": 2, "gap": 4, "opacity": 0.9, "dot": True}
        self._timers: dict[str, dict[str, Any]] = {}
        self._latest_timer: str | None = None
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
            entries = list(self._errors)
        tail = ""
        if self.log_path.exists():
            try:
                tail = self.log_path.read_text(encoding="utf-8", errors="ignore")[-32768:]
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

    def about(self) -> dict[str, Any]:
        return {"app": APP_NAME, "version": VERSION, "publisher": PUBLISHER, "copyright": COPYRIGHT, "homepage": REPO_URL, "demo": self.demo, "home": str(self.home), "platform": self.platform.describe(),
                "admin": self.runtime.get("admin"), "vendor_packs": len(self.vendors.packs), "vendor_pack_errors": list(self.vendors.load_errors)}

    # =================================================================== monitors
    def _describe(self, device_name: str, code: int) -> VCPDefinition:
        mon = next((m for m in self._monitors if m.device_name.upper() == (device_name or "").upper()), None)
        pack = self.vendors.resolve(mon.manufacturer_code, is_internal=mon.is_internal) if mon else None
        return self.vendors.definition(code, pack)

    def pack_for(self, mon: Monitor) -> VendorPack:
        return self.vendors.resolve(mon.manufacturer_code, is_internal=mon.is_internal)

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

        mons: list[Monitor] = []
        for r in raw:
            dev = r["device_name"]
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
            else:
                ddc_ok = self.platform.transport.name != "none"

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
        if fast and any(not m.capabilities_loaded for m in mons):
            self._hydrate([m.device_name for m in mons if not m.capabilities_loaded])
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
            raise UnsupportedFeatureError(f"{mon.friendly_name} does not answer DDC/CI. Enable DDC/CI in the monitor's OSD menu.")

    def _invalidate_monitors(self) -> None:
        with self._lock:
            self._monitors_ts = 0.0

    # =================================================================== semantic controls
    def controls(self, ref: Any = None, *, read: bool = True) -> dict[str, Any]:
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
                          "caution": d.caution, "options": None, "value": None, "raw": None, "maximum": None})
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
                readings = self.ddc.read_many(mon.device_name, codes)
                for e in items:
                    r = readings.get(e["code"])
                    if r and r.supported:
                        ctl = pack.control(e["key"])
                        e["raw"], e["maximum"] = r.current, r.maximum
                        e["value"] = ctl.decode(r.current) if ctl else r.current
                    elif r is not None:
                        e["available"] = False
            except OrbitError as exc:
                self.log_error("controls", f"Reading controls failed on {mon.monitor_id}", str(exc))
        return {"monitor_id": mon.monitor_id, "vendor": pack.to_dict(), "controls": items}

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
            raise UnsupportedFeatureError(f"'{SEMANTIC_VOCABULARY[key]['label']}' is not mapped for {pack.name} monitors. "
                                          "Scan registers and save a user vendor pack to add it.")
        if raw is None:
            norm = strict_int(value, "value")
            raw = ctl.encode(norm) if (ctl.levels is not None or ctl.scale is not None) else norm
        if key == "power" and raw >= 4 and not confirm:
            raise ConfirmationRequiredError("Turning the panel off requires confirm=true")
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
        if not ok:
            self.log_error("control", f"{key} failed on {mon.monitor_id}", msg)
        return {"ok": ok, "message": msg, "monitor_id": mon.monitor_id, "key": key, "value": value, "raw": raw,
                "code_hex": f"0x{ctl.code:02X}", "sequenced": len(steps) > 1,
                "steps": [{"code_hex": f"0x{c:02X}", "value": v} for c, v in steps], "warnings": conflicts["warnings"]}

    def _state(self, mon: Monitor, pack: VendorPack, code: int) -> dict[int, int]:
        codes = {r.state_code for r in pack.rules if r.code == code and r.state_code is not None}
        if not codes:
            return {}
        try:
            return {c: r.current for c, r in self.ddc.read_many(mon.device_name, sorted(codes)).items() if r.supported}
        except Exception:
            return {}

    # =================================================================== raw VCP
    def catalog(self, ref: Any = None) -> list[VCPDefinition]:
        pack = self.pack_for(self.get_monitor(ref)) if ref is not None else None
        return self.vendors.catalog(pack)

    def get_vcp(self, ref: Any, code: Any, *, use_cache: bool = True) -> VCPReading:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        return self.ddc.read(mon.device_name, code, use_cache=use_cache)

    def get_vcp_batch(self, ref: Any, codes: list[Any], *, use_cache: bool = True) -> dict[int, VCPReading]:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        return self.ddc.read_many(mon.device_name, codes, use_cache=use_cache)

    def set_vcp(self, ref: Any, code: Any, value: Any, *, confirm_destructive: bool = False, retries: int = 3,
                verify: bool = False, save_nvram: bool = False) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        ok, msg = self.ddc.write(mon.device_name, code, value, confirm_destructive=confirm_destructive, retries=retries,
                                 verify=verify, save_nvram=save_nvram)
        if not ok:
            self.log_error("ddc", f"Write failed on {mon.monitor_id}", msg)
        return ok, msg

    def set_vcp_async(self, ref: Any, code: Any, value: Any, *, confirm_destructive: bool = False) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        c, v = self.ddc.validate(mon.device_name, code, value, confirm_destructive=confirm_destructive)
        return self._writer.enqueue(("vcp", mon.monitor_id, c), {"device": mon.device_name, "code": c, "value": v, "confirm": confirm_destructive})

    def scan_vcp(self, ref: Any, start: Any = 0, end: Any = 255, *, include_unsupported: bool = False) -> VCPScan:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        return self.ddc.scan(mon.device_name, start, end, include_unsupported=include_unsupported, monitor_id=mon.monitor_id)

    def save_settings(self, ref: Any) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        self._need_ddc(mon)
        return self.ddc.save(mon.device_name)

    def check_conflicts(self, ref: Any, code: Any, value: int | None = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        c = parse_vcp_code(code)
        state = self._state(mon, pack, c) if mon.ddc_supported else {}
        res = self.vendors.check_conflicts(pack, c, value, state)
        res["monitor_id"] = mon.monitor_id
        res["state"] = {f"0x{k:02X}": v for k, v in state.items()}
        return res

    # =================================================================== brightness
    def get_brightness(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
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

    def set_brightness(self, ref: Any, value: Any, *, software_fallback: bool = True) -> tuple[bool, str]:
        val = strict_int(value, "value")
        if not 0 <= val <= 100:
            raise ValidationError(f"Brightness must be 0..100 (got {val})")
        mon = self.get_monitor(ref)
        if mon.is_internal:
            return self.platform.display.set_backlight(val, mon.device_name)
        if mon.hdr_enabled:
            return self.platform.display.set_sdr_brightness(mon.device_name, val, native_handle=mon.native_handle, lut_fallback=software_fallback)
        msg = "DDC/CI unavailable"
        if mon.ddc_supported:
            try:
                r = self.ddc.read(mon.device_name, 0x10)
                raw = round(val * (r.maximum or 100) / 100) if r.supported else val
                ok, msg = self.ddc.write(mon.device_name, 0x10, raw)
                if ok:
                    return True, f"Brightness {val}% ({mon.friendly_name})"
            except OrbitError as exc:
                msg = str(exc)
            if not software_fallback:
                return False, msg
        if software_fallback:
            cur = self._safe_lut(mon)
            lut = ColorLUT.from_any({**cur.to_dict(), "enabled": True, "brightness": max(10, val)})
            return self.platform.display.apply_lut(mon.device_name, lut)
        raise UnsupportedFeatureError(f"Brightness control unavailable on {mon.friendly_name}")

    def set_brightness_async(self, ref: Any, value: Any) -> dict[str, Any]:
        val = strict_int(value, "value")
        if not 0 <= val <= 100:
            raise ValidationError("Brightness must be 0..100")
        mon = self.get_monitor(ref)
        return self._writer.enqueue(("brightness", mon.monitor_id), {"monitor_id": mon.monitor_id, "value": val})

    def sync_brightness(self, master: Any, offsets: dict[str, int] | None = None) -> dict[str, Any]:
        m = strict_int(master, "value")
        if not 0 <= m <= 100:
            raise ValidationError("Brightness must be 0..100")
        offs = offsets or {}
        mons = self.list_monitors(fast=True)

        def one(mon: Monitor) -> dict[str, Any]:
            off = int(offs.get(mon.monitor_id, offs.get(mon.device_name, 0)))
            t = max(0, min(100, m + off))
            try:
                ok, msg = self.set_brightness(mon.monitor_id, t)
            except Exception as exc:
                ok, msg = False, str(exc)
            return {"monitor_id": mon.monitor_id, "name": mon.friendly_name, "target": t, "offset": off, "ok": ok, "message": msg}

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(4, len(mons)))) as pool:
            res = list(pool.map(one, mons))
        return {"ok": all(r["ok"] for r in res) if res else True, "value": m, "monitors": res}

    def get_sdr_brightness(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        return {**self.platform.display.get_sdr_brightness(mon.device_name), "monitor_id": mon.monitor_id}

    def set_sdr_brightness(self, ref: Any, value: Any) -> tuple[bool, str]:
        v = strict_int(value, "value")
        if not 0 <= v <= 100:
            raise ValidationError("SDR content brightness must be 0..100")
        mon = self.get_monitor(ref)
        return self.platform.display.set_sdr_brightness(mon.device_name, v, native_handle=mon.native_handle)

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
            self.automation.webhook("hdr_changed", {"monitor_id": mon.monitor_id, "enabled": bool(enabled)})
        return ok, msg

    # =================================================================== software color
    def get_lut(self, ref: Any = None) -> ColorLUT:
        return self._safe_lut(self.get_monitor(ref))

    def set_lut(self, ref: Any, lut: Any) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        return self.platform.display.apply_lut(mon.device_name, ColorLUT.from_any(lut))

    def set_lut_async(self, ref: Any, lut: Any) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        return self._writer.enqueue(("lut", mon.monitor_id), {"device": mon.device_name, "lut": ColorLUT.from_any(lut).to_dict()})

    def reset_lut(self, ref: Any = None) -> tuple[bool, str]:
        mon = self.get_monitor(ref)
        return self.platform.display.reset_lut(mon.device_name)

    def apply_comfort(self, ref: Any, level: int, color_temp_k: int = 6500) -> dict[str, Any]:
        """Low blue light everywhere: hardware filter when the vendor pack maps it, software tint otherwise."""
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        lvl = max(0, min(4, int(level)))
        if mon.ddc_supported and pack.control("low_blue_light") is not None:
            res = self.set_control(mon.monitor_id, "low_blue_light", lvl)
            if res["ok"]:
                return {"monitor_id": mon.monitor_id, "ok": True, "method": "hardware", "level": lvl}
        cur = self._safe_lut(mon)
        neutral = lvl == 0 and color_temp_k >= 6500
        lut = ColorLUT.from_any({**cur.to_dict(), "enabled": not neutral or cur.brightness < 100, "color_temp_k": color_temp_k, "blue_light_filter": lvl * 15})
        try:
            ok, msg = self.platform.display.apply_lut(mon.device_name, lut)
        except UnsupportedFeatureError as exc:
            ok, msg = False, str(exc)
        return {"monitor_id": mon.monitor_id, "ok": ok, "method": "software", "level": lvl, "message": msg}

    def color_health(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        gc = self.platform.gpu.display_color(mon.device_name)
        return self.platform.display.color_health(mon.monitor_id, mon.device_name, device_id=mon.device_id, gpu_color=gc).to_dict()

    def reset_color(self, ref: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        ok, msg = self.platform.display.reset_color_state(mon.device_name)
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
    def kvm_switch(self, ref: Any = None, *, input_source: Any = "hdmi1", mute_audio: Any = None, dim_internal_pct: Any = None) -> dict[str, Any]:
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        code = parse_input_source(input_source)
        label = pack.input_values.get(code) or INPUT_SOURCES.get(code, f"0x{code:02X}")
        ddc_ok, ddc_msg = False, "DDC/CI unavailable"
        if mon.ddc_supported:
            ctl = pack.control("input")
            ups: list[tuple[int, int]] = [(ctl.code if ctl else 0x60, self.vendor_input(pack, code))]
            if mute_audio is not None and pack.control("mute"):
                ups.append((0x8D, 1 if bool(mute_audio) else 2))
            ddc_ok, ddc_msg = self.ddc.write_many(mon.device_name, ups, pace_ms=45.0, retries=2)
        internal = None
        if dim_internal_pct is not None:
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
    def gpu_info(self, *, refresh: bool = False) -> dict[str, Any]:
        return self.platform.gpu.info(refresh=refresh)

    def gpu_telemetry(self) -> dict[str, Any]:
        return self.platform.gpu.telemetry()

    def gpu_pipeline(self) -> dict[str, Any]:
        return self.platform.gpu.pipeline()

    def gpu_adapters(self) -> list[dict[str, Any]]:
        return self.platform.gpu.adapters()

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
            if not prof.display:
                prof.display = {"width": mon.width, "height": mon.height, "refresh_rate": int(round(mon.refresh_hz))}
            if not prof.crosshair:
                prof.crosshair = self.get_crosshair()
            gc = self.platform.gpu.display_color(mon.device_name)
            if not prof.gpu and gc.get("attached"):
                prof.gpu = {"vibrance": gc.get("digital_vibrance"), "hue": gc.get("hue_angle")}
        return self.profiles.save(prof)

    def apply_profile(self, name: str, ref: Any = None) -> dict[str, Any]:
        prof = self.profiles.get(name)
        targets = self.list_monitors(fast=True) if isinstance(ref, str) and ref.lower() == "all" else [self.get_monitor(ref)]
        results = [self._apply_profile_to(prof, m) for m in targets]
        self.automation.active_profile = prof.name
        self.automation.webhook("profile_applied", {"profile": prof.name, "monitors": [m.monitor_id for m in targets]})
        out = dict(results[0]) if len(results) == 1 else {"ok": all(r["ok"] for r in results), "profile": prof.name, "monitors": results}
        return out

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
                skipped.append(f"{key}: DDC/CI unavailable")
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
                    applied["vcp"] = {f"0x{c:02X}": v for c, v in ups}
                else:
                    skipped.append(msg)
        lut = ColorLUT.from_any(prof.lut)
        lbl = prof.settings.get("low_blue_light")
        if lbl and "low_blue_light" not in applied:
            # No hardware filter on this monitor: emulate it with the software color pipeline.
            lut.enabled = True
            lut.blue_light_filter = max(lut.blue_light_filter, int(lbl) * 15)
            skipped[:] = [x for x in skipped if not x.startswith("low_blue_light")]
            applied["low_blue_light"] = f"{lbl} (software)"
        try:
            ok_l, msg_l = self.platform.display.apply_lut(mon.device_name, lut)
        except UnsupportedFeatureError as exc:
            ok_l, msg_l = False, str(exc)
        mode_msg = ""
        d = prof.display or {}
        try:
            if d.get("preset") == "native_max":
                _, mode_msg = self.apply_native_max(mon.monitor_id)
            elif d.get("width") and d.get("height"):
                w, h, hz = int(d["width"]), int(d["height"]), int(d.get("refresh_rate") or round(mon.refresh_hz))
                if (mon.width, mon.height) != (w, h) or abs(mon.refresh_hz - hz) > 1.0:
                    _, mode_msg = self.set_mode(mon.monitor_id, width=w, height=h, refresh_rate=hz)
                else:
                    mode_msg = f"Already at {w}x{h}@{hz}Hz"
        except OrbitError as exc:
            mode_msg = str(exc)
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
        self.automation.osd("Profile", prof.name, value=prof.name, source="profile")
        return {"ok": True, "profile": prof.name, "monitor_id": mon.monitor_id, "vendor": pack.vendor_id, "applied": applied,
                "skipped": skipped, "lut_ok": ok_l, "lut_message": msg_l, "display_message": mode_msg}

    # =================================================================== reset & safety
    def reset_defaults(self, ref: Any = None, *, scope: str = "all", confirm: bool = False) -> dict[str, Any]:
        sc = (scope or "all").lower()
        if sc not in ("picture", "gaming", "display", "all"):
            raise ValidationError("scope must be picture, gaming, display or all")
        if sc == "all" and not confirm:
            raise ConfirmationRequiredError("Reset 'all' requires confirm=true")
        mon = self.get_monitor(ref)
        pack = self.pack_for(mon)
        actions: list[str] = []
        if sc in ("picture", "all"):
            try:
                self.platform.display.reset_lut(mon.device_name)
                actions.append("software_color_reset")
            except OrbitError:
                pass
            if mon.ddc_supported and pack.reset_picture:
                ups = [(c, v) for c, v in pack.reset_picture]
                if not mon.hdr_enabled:
                    ups.insert(0, (0x10, 50))
                ok, _ = self.ddc.write_many(mon.device_name, ups, pace_ms=40.0, retries=2)
                if ok:
                    actions.append("picture_defaults")
        if sc in ("gaming", "all"):
            self.set_crosshair({"enabled": False})
            actions.append("crosshair_off")
            if mon.ddc_supported and pack.reset_gaming:
                ok, _ = self.ddc.write_many(mon.device_name, pack.reset_gaming, pace_ms=45.0, retries=2)
                if ok:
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
            codes = sorted({0x10, 0x12, 0x14, 0x60, 0x87} | {c.code for c in pack.controls if c.key in ("overdrive", "adaptive_sync", "low_blue_light", "black_equalizer", "dynamic_contrast", "picture_mode")})
            try:
                vcp = {f"0x{c:02X}": r.current for c, r in self.ddc.read_many(mon.device_name, codes, use_cache=False).items() if r.supported and r.access != "ro"}
            except OrbitError:
                pass
        gc = self.platform.gpu.display_color(mon.device_name)
        return {"monitor_id": mon.monitor_id, "captured_at": datetime.now(timezone.utc).isoformat(), "display_mode": mode,
                "hdr_enabled": mon.hdr_enabled, "lut": self._safe_lut(mon).to_dict(), "vcp": vcp,
                "gpu": {"attached": bool(gc.get("attached")), "vibrance": gc.get("digital_vibrance"), "hue": gc.get("hue_angle")}}

    def _restore(self, snap: dict[str, Any]) -> dict[str, Any]:
        mon = self.get_monitor(snap.get("monitor_id"), refresh=True)
        done: list[str] = []
        dm = snap.get("display_mode") or {}
        if dm.get("width"):
            try:
                if self.set_mode(mon.monitor_id, width=dm["width"], height=dm["height"], refresh_rate=dm.get("refresh_rate"),
                                 orientation=dm.get("orientation", 0))[0]:
                    done.append("display_mode")
            except OrbitError as exc:
                self.log_error("safety", "Mode restore failed", str(exc))
        if mon.hdr_supported and bool(snap.get("hdr_enabled")) != mon.hdr_enabled:
            try:
                self.set_hdr(mon.monitor_id, bool(snap.get("hdr_enabled")))
                done.append("hdr")
            except OrbitError as exc:
                self.log_error("safety", "HDR restore failed", str(exc))
        if snap.get("lut") is not None:
            try:
                self.platform.display.apply_lut(mon.device_name, ColorLUT.from_any(snap["lut"]))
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
            ups = [(parse_vcp_code(k), int(v)) for k, v in snap["vcp"].items() if not (parse_vcp_code(k) == 0x10 and mon.hdr_enabled)]
            pack = self.pack_for(mon)
            seq = pack.sequence_for("overdrive")
            if seq and any(c == seq.guard_code for c, _ in ups):
                guard_val = dict(ups)[seq.guard_code]
                ups = [(seq.guard_code, seq.guard_off)] + [(c, v) for c, v in ups if c != seq.guard_code] + [(seq.guard_code, guard_val)]
            ok, _ = self.ddc.write_many(mon.device_name, ups, pace_ms=40.0, retries=2)
            if ok:
                done.append("vcp")
        return {"monitor_id": mon.monitor_id, "restored": done}

    def begin_safety(self, ref: Any = None, *, timeout_sec: Any = 10.0, reason: str = "display_change", snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        t = strict_float(timeout_sec, "timeout_sec")
        if not 0.2 <= t <= 120.0:
            raise ValidationError("timeout_sec must be 0.2..120")
        mon = self.get_monitor(ref)
        snap = dict(snapshot) if snapshot else self.snapshot(mon.monitor_id)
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

    # =================================================================== async + perf
    def _execute_async(self, key: tuple, p: dict[str, Any]) -> None:
        kind = key[0]
        if kind == "vcp":
            ok, msg = self.ddc.write(p["device"], p["code"], p["value"], confirm_destructive=p.get("confirm", False), retries=2, retry_delay_ms=25.0)
            if not ok:
                raise OrbitError(msg)
        elif kind == "brightness":
            self.set_brightness(p["monitor_id"], p["value"])
        elif kind == "lut":
            self.platform.display.apply_lut(p["device"], ColorLUT.from_any(p["lut"]))

    def flush(self, timeout: float = 5.0) -> bool:
        return self._writer.flush(timeout)

    def perf(self) -> dict[str, Any]:
        return {"writer": self._writer.stats(), "ddc": dict(self.ddc.stats), "cache": self.ddc.cache_sizes(), "monitors": len(self._monitors)}

    # =================================================================== vendors
    def vendor_list(self) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self.vendors.packs]

    def vendor_get(self, vendor_id: str) -> dict[str, Any]:
        return self.vendors.get(vendor_id).to_dict(full=True)

    def vendor_save(self, data: dict[str, Any]) -> dict[str, Any]:
        p = self.vendors.save_user_pack(data)
        self._invalidate_monitors()
        return p.to_dict(full=True)

    def vendor_delete(self, vendor_id: str) -> bool:
        ok = self.vendors.delete_user_pack(vendor_id)
        self._invalidate_monitors()
        return ok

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

    def api_status(self) -> dict[str, Any]:
        with self._lock:
            return self._api.status() if self._api else {"running": False}

    def api_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return self._api.logs(limit) if self._api else []

    def base_url(self) -> str:
        st = self.api_status()
        return st.get("base_url") or "http://127.0.0.1:8421"

    def shutdown(self) -> None:
        with self._lock:
            for e in self._timers.values():
                e["timer"].cancel()
        self.automation.shutdown()
        self.flush(1.5)
        self._writer.stop()
        try:
            self.stop_api()
        except Exception:
            pass
        for h in list(self._logger.handlers):
            h.close()
            self._logger.removeHandler(h)
