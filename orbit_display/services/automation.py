"""Automation: per-app profiles, day/night schedule, hotkeys, wake recovery, OSD events, webhooks, integrations."""

from __future__ import annotations

import collections
import copy
import json
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.models import ValidationError
from .paths import APP_NAME, VERSION


def default_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "wake_recovery": {"enabled": True, "settle_delay_sec": 2.0, "reapply_last_profile": True, "restore_max_refresh": True},
        "app_rules": {
            "enabled": False, "dwell_sec": 1.5, "poll_interval_sec": 0.5, "default_profile": "Native Max Refresh",
            "rules": [
                {"app": "VALORANT-Win64-Shipping.exe", "profile": "Competitive", "enabled": True},
                {"app": "cs2.exe", "profile": "Competitive", "enabled": True},
                {"app": "vlc", "profile": "Cinema", "enabled": True},
                {"app": "Photoshop.exe", "profile": "Creator sRGB", "enabled": True},
            ],
        },
        "schedule": {
            "enabled": False, "day_start": "07:00", "evening_start": "18:30", "night_start": "21:30",
            "day": {"brightness": 85, "low_blue_light": 0, "color_temp_k": 6500},
            "evening": {"brightness": 55, "low_blue_light": 2, "color_temp_k": 5000},
            "night": {"brightness": 35, "low_blue_light": 4, "color_temp_k": 3800},
        },
        "hotkeys": {
            "enabled": False,
            "bindings": [
                {"id": 1, "combo": "Ctrl+Alt+Up", "action": "brightness_delta", "params": {"delta": 10}, "enabled": True},
                {"id": 2, "combo": "Ctrl+Alt+Down", "action": "brightness_delta", "params": {"delta": -10}, "enabled": True},
                {"id": 3, "combo": "Ctrl+Alt+G", "action": "apply_profile", "params": {"profile": "Competitive"}, "enabled": True},
                {"id": 4, "combo": "Ctrl+Alt+N", "action": "apply_profile", "params": {"profile": "Night"}, "enabled": True},
                {"id": 5, "combo": "Ctrl+Alt+C", "action": "crosshair_toggle", "params": {}, "enabled": True},
            ],
        },
        "webhooks": {"enabled": False, "urls": [], "events": ["profile_applied", "hdr_changed", "topology_recovery", "hotkey_triggered", "schedule_phase"]},
    }


def _merge(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


def _hhmm(s: Any, default: int) -> int:
    try:
        hh, mm = str(s).strip().split(":")
        return max(0, min(1439, int(hh) * 60 + int(mm)))
    except Exception:
        return default


ACTIONS = ("brightness_delta", "brightness_set", "apply_profile", "toggle_hdr", "kvm_switch", "crosshair_toggle", "input", "power_off")


class Automation:
    def __init__(self, studio: Any, config_path: str | Path) -> None:
        self.s = studio
        self.path = Path(config_path)
        self._lock = threading.RLock()
        self.config = default_config()
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    _merge(self.config, loaded)
            except Exception:
                pass
        self.running = False
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._hotkeys: list[int] = []
        self._osd_seq = 0
        self._osd: collections.deque[dict[str, Any]] = collections.deque(maxlen=120)
        self._cand_app, self._cand_since = "", 0.0
        self._rule_app, self._rule_profile = "", ""
        self._phase = ""
        self._recovery: dict[str, str] = {"at": "", "reason": ""}
        self._recovery_timer: threading.Timer | None = None
        self._evt_stop: threading.Event | None = None
        self.active_profile = ""

    # ------------------------------------------------------------------ config
    def _save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.config, indent=2), encoding="utf-8")
        except OSError:
            pass

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running, "config": copy.deepcopy(self.config), "active_profile": self.active_profile,
                "active_app": self._rule_app, "active_app_profile": self._rule_profile, "schedule_phase": self._phase,
                "last_recovery": dict(self._recovery), "registered_hotkeys": list(self._hotkeys),
                "hotkeys_supported": self.s.platform.system.supports_hotkeys, "osd_head": self._osd_seq,
                "actions": list(ACTIONS),
            }

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValidationError("Automation patch must be a JSON object")
        with self._lock:
            _merge(self.config, patch)
            self._save()
            want = bool(self.config.get("enabled"))
        if "enabled" in patch:
            (self.start if want else self.stop)()
        elif self.running:
            self._restart_events()
        return self.status()

    # ------------------------------------------------------------------ OSD + webhooks
    def osd(self, title: str, subtitle: str = "", *, value: Any = None, source: str = "automation") -> dict[str, Any]:
        with self._lock:
            self._osd_seq += 1
            ev = {"id": self._osd_seq, "timestamp": datetime.now(timezone.utc).isoformat(), "title": title,
                  "subtitle": subtitle, "value": value, "source": source}
            self._osd.append(ev)
            return ev

    def osd_events(self, since_id: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(e) for e in self._osd if e["id"] > int(since_id)]

    def webhook(self, event: str, payload: dict[str, Any]) -> None:
        with self._lock:
            wh = self.config.get("webhooks", {})
            if not wh.get("enabled"):
                return
            urls = [str(u).strip() for u in wh.get("urls") or [] if str(u).strip().startswith(("http://", "https://"))]
            allowed = set(wh.get("events") or [])
        if not urls or (allowed and event not in allowed):
            return
        body = json.dumps({"event": event, "timestamp": datetime.now(timezone.utc).isoformat(), "payload": payload}).encode()

        def _send(url: str) -> None:
            try:
                req = urllib.request.Request(url, data=body, method="POST",
                                             headers={"Content-Type": "application/json", "User-Agent": f"OrbitDisplay/{VERSION}"})
                with urllib.request.urlopen(req, timeout=3):
                    pass
            except Exception as exc:
                self.s.log_error("webhook", f"Webhook POST failed: {url}", str(exc))

        for u in urls:
            threading.Thread(target=_send, args=(u,), daemon=True).start()

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.running:
                return self.status()
            self.running = True
            self.config["enabled"] = True
            self._save()
            self._stop.clear()
            poll = threading.Thread(target=self._poll, daemon=True, name="OrbitAutomation")
            poll.start()
            self._threads = [poll]
        self._restart_events()
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self.running = False
            self.config["enabled"] = False
            self._save()
            self._stop.set()
            if self._recovery_timer:
                self._recovery_timer.cancel()
        self._restart_events()
        return self.status()

    def shutdown(self) -> None:
        self._stop.set()
        if self._evt_stop is not None:
            self._evt_stop.set()
        self.s.platform.system.wake_event_loop()
        if self._recovery_timer:
            self._recovery_timer.cancel()

    def _restart_events(self) -> None:
        sys_hooks = self.s.platform.system
        if self._evt_stop is not None:
            self._evt_stop.set()
        sys_hooks.wake_event_loop()
        for t in self._threads[1:]:
            t.join(timeout=1.0)
        self._threads = self._threads[:1]
        if not self.running:
            return
        stop_evt = threading.Event()
        self._evt_stop = stop_evt

        def _loop() -> None:
            with self._lock:
                hk = self.config.get("hotkeys", {})
                binds = [(int(b["id"]), str(b["combo"])) for b in hk.get("bindings", []) if hk.get("enabled") and b.get("enabled", True)]
            try:
                self._hotkeys = sys_hooks.run_event_loop(binds, self._on_hotkey, self._on_topology, stop_evt)
            except Exception as exc:
                self.s.log_error("automation", "Event loop failed", str(exc))

        t = threading.Thread(target=_loop, daemon=True, name="OrbitEvents")
        t.start()
        self._threads.append(t)

    def _poll(self) -> None:
        last_sched = 0.0
        while not self._stop.is_set():
            try:
                with self._lock:
                    apps = bool(self.config["app_rules"].get("enabled"))
                    sched = bool(self.config["schedule"].get("enabled"))
                    interval = max(0.25, float(self.config["app_rules"].get("poll_interval_sec", 0.5)))
                if apps:
                    self.evaluate_app_rules(bypass_dwell=False)
                if sched and time.monotonic() - last_sched >= 30.0:
                    last_sched = time.monotonic()
                    self.evaluate_schedule()
            except Exception as exc:
                self.s.log_error("automation", "Automation tick failed", str(exc))
                interval = 2.0
            self._stop.wait(interval)

    # ------------------------------------------------------------------ hooks
    def _on_hotkey(self, hk_id: int) -> None:
        for b in self.config.get("hotkeys", {}).get("bindings", []):
            if int(b.get("id", -1)) == hk_id:
                try:
                    self.trigger(str(b.get("action")), dict(b.get("params") or {}), source="hotkey")
                except Exception as exc:
                    self.s.log_error("hotkey", f"Hotkey {hk_id} failed", str(exc))
                return

    def _on_topology(self, reason: str) -> None:
        if self.config.get("wake_recovery", {}).get("enabled", True):
            self.recover(delay_sec=float(self.config["wake_recovery"].get("settle_delay_sec", 2.0)), reason=reason)

    # ------------------------------------------------------------------ actions
    def trigger(self, action: str, params: dict[str, Any] | None = None, *, source: str = "api") -> dict[str, Any]:
        p = dict(params or {})
        act = (action or "").strip().lower()
        mon = p.get("monitor_id")
        if act in ("brightness_delta", "brightness_set"):
            cur = int(self.s.get_brightness(mon).get("brightness", 50))
            target = cur + int(p.get("delta", 10)) if act == "brightness_delta" else int(p.get("value", cur))
            target = max(0, min(100, target))
            ok, msg = self.s.set_brightness(mon, target)
            ev = self.osd("Brightness", f"{target}%", value=target, source=source)
            self.webhook("hotkey_triggered", {"action": act, "brightness": target})
            return {"ok": ok, "message": msg, "brightness": target, "osd": ev}
        if act == "apply_profile":
            name = str(p.get("profile") or "Native Max Refresh")
            res = self.s.apply_profile(name, mon)
            return {"ok": res["ok"], "profile": name, "result": res, "osd": self.osd("Profile", name, value=name, source=source)}
        if act == "toggle_hdr":
            m = self.s.get_monitor(mon)
            ok, msg = self.s.set_hdr(m.monitor_id, not m.hdr_enabled)
            return {"ok": ok, "message": msg, "osd": self.osd("HDR", "On" if not m.hdr_enabled else "Off", source=source)}
        if act in ("kvm_switch", "input"):
            res = self.s.kvm_switch(mon, input_source=p.get("input_source", "hdmi1"), mute_audio=p.get("mute_audio"),
                                    dim_internal_pct=p.get("dim_internal_pct"))
            return {"ok": res["ok"], "result": res, "osd": self.osd("Input", str(res.get("input_label")), source=source)}
        if act == "crosshair_toggle":
            cur = self.s.get_crosshair()
            nxt = self.s.set_crosshair({"enabled": not cur["enabled"]})
            return {"ok": True, "crosshair": nxt, "osd": self.osd("Crosshair", "On" if nxt["enabled"] else "Off", source=source)}
        if act == "power_off":
            res = self.s.set_control(mon, "power", 4, confirm=True)
            return {"ok": res["ok"], "result": res}
        raise ValidationError(f"Unknown action '{action}'. Allowed: {', '.join(ACTIONS)}")

    def recover(self, *, delay_sec: float = 2.0, reason: str = "manual") -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self.s.list_monitors(refresh=True)
            cfg = self.config.get("wake_recovery", {})
            reapplied = None
            if cfg.get("reapply_last_profile") and self.active_profile:
                try:
                    self.s.apply_profile(self.active_profile)
                    reapplied = self.active_profile
                except Exception as exc:
                    self.s.log_error("recovery", "Profile re-apply failed", str(exc))
            elif cfg.get("restore_max_refresh"):
                for m in self.s.list_monitors():
                    try:
                        self.s.apply_native_max(m.monitor_id)
                    except Exception:
                        pass
            ts = datetime.now(timezone.utc).isoformat()
            with self._lock:
                self._recovery = {"at": ts, "reason": reason}
            self.osd("Display recovery", reason.replace("_", " "), source="recovery")
            self.webhook("topology_recovery", {"reason": reason, "timestamp": ts})
            return {"ok": True, "reason": reason, "timestamp": ts, "reapplied_profile": reapplied}

        if delay_sec <= 0:
            return _run()
        with self._lock:
            if self._recovery_timer:
                self._recovery_timer.cancel()
            self._recovery_timer = threading.Timer(float(delay_sec), _run)
            self._recovery_timer.daemon = True
            self._recovery_timer.start()
        return {"ok": True, "scheduled": True, "delay_sec": delay_sec, "reason": reason}

    def evaluate_app_rules(self, app: str | None = None, *, bypass_dwell: bool = True) -> dict[str, Any]:
        with self._lock:
            cfg = copy.deepcopy(self.config["app_rules"])
        current = (app if app is not None else self.s.platform.system.foreground_app()).strip()
        low = current.lower()
        rule = next((r for r in cfg.get("rules", []) if r.get("enabled", True) and str(r.get("app") or r.get("exe") or "").strip()
                     and str(r.get("app") or r.get("exe")).strip().lower() in (low, low.removesuffix(".exe"))), None)
        now = time.monotonic()
        with self._lock:
            if low != self._cand_app.lower():
                self._cand_app, self._cand_since = current, now
            waited = now - self._cand_since
            if not bypass_dwell and waited < float(cfg.get("dwell_sec", 1.5)):
                return {"switched": False, "pending": True, "app": current, "dwell_elapsed": round(waited, 2)}
            if rule is not None:
                prof = str(rule.get("profile", ""))
                if prof and prof != self._rule_profile:
                    self.s.apply_profile(prof, rule.get("monitor_id"))
                    self._rule_app, self._rule_profile = current, prof
                    self.osd("Auto profile", f"{current} → {prof}", value=prof, source="app_rule")
                    return {"switched": True, "app": current, "profile": prof}
                return {"switched": False, "app": current, "profile": self._rule_profile}
            default = str(cfg.get("default_profile") or "")
            if self._rule_profile and default and self._rule_profile != default:
                self.s.apply_profile(default)
                self._rule_app = self._rule_profile = ""
                self.osd("Auto profile restored", default, value=default, source="app_rule")
                return {"switched": True, "app": current, "profile": default, "restored_default": True}
            return {"switched": False, "app": current, "profile": self.active_profile}

    def evaluate_schedule(self, *, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
        t = now or datetime.now()
        mins = t.hour * 60 + t.minute
        with self._lock:
            sc = copy.deepcopy(self.config["schedule"])
        d, e, n = _hhmm(sc.get("day_start"), 420), _hhmm(sc.get("evening_start"), 1110), _hhmm(sc.get("night_start"), 1290)
        phase = "day" if d <= mins < e else ("evening" if e <= mins < n else "night")
        target = dict(sc.get(phase) or {})
        if not force and phase == self._phase:
            return {"applied": False, "phase": phase, **target}
        bright = int(target.get("brightness", 70))
        sync = self.s.sync_brightness(bright)
        comfort = []
        for m in self.s.list_monitors():
            try:
                comfort.append(self.s.apply_comfort(m.monitor_id, int(target.get("low_blue_light", 0)), int(target.get("color_temp_k", 6500))))
            except Exception as exc:
                comfort.append({"monitor_id": m.monitor_id, "ok": False, "message": str(exc)})
        with self._lock:
            self._phase = phase
        self.osd("Schedule", f"{phase.title()} · {bright}%", value=phase, source="schedule")
        self.webhook("schedule_phase", {"phase": phase, "brightness": bright})
        return {"applied": True, "phase": phase, **target, "sync": sync, "comfort": comfort}

    # ------------------------------------------------------------------ integrations
    def home_assistant_yaml(self, base: str) -> str:
        return f"""# {APP_NAME} – Home Assistant REST integration
rest_command:
  orbit_apply_profile:
    url: "{base}/api/v1/profiles/{{{{ profile | urlencode }}}}/apply"
    method: POST
    content_type: "application/json"
    payload: '{{}}'
  orbit_sync_brightness:
    url: "{base}/api/v1/monitors/sync-brightness"
    method: POST
    content_type: "application/json"
    payload: '{{"value": {{{{ brightness | int(50) }}}}}}'
  orbit_input:
    url: "{base}/api/v1/monitors/default/kvm"
    method: POST
    content_type: "application/json"
    payload: '{{"input_source": "{{{{ source | default('hdmi1') }}}}"}}'

sensor:
  - platform: rest
    name: "Orbit GPU"
    resource: "{base}/api/v1/gpu/telemetry"
    scan_interval: 15
    value_template: "{{{{ value_json.temperature_c | default('n/a') }}}}"
"""

    def stream_deck(self, base: str, exe: str) -> list[dict[str, Any]]:
        items = [("Native Max", "profile", "Native Max Refresh"), ("Competitive", "profile", "Competitive"),
                 ("Night", "profile", "Night"), ("Sync 80%", "bright", 80), ("Input DP", "input", "dp1"), ("Input HDMI", "input", "hdmi1")]
        out = []
        for label, kind, val in items:
            if kind == "profile":
                out.append({"label": label, "method": "POST", "url": f"{base}/api/v1/profiles/{str(val).replace(' ', '%20')}/apply", "body": {},
                            "cli": f'{exe} --apply-profile "{val}"'})
            elif kind == "bright":
                out.append({"label": label, "method": "POST", "url": f"{base}/api/v1/monitors/sync-brightness", "body": {"value": val},
                            "cli": f"{exe} --brightness {val} --monitor all"})
            else:
                out.append({"label": label, "method": "POST", "url": f"{base}/api/v1/monitors/default/kvm", "body": {"input_source": val},
                            "cli": f"{exe} --input {val}"})
        return out
