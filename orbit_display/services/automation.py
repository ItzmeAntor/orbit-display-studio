"""Automation: per-app profiles, day/night schedule, hotkeys, wake recovery and on-screen messages.

The background engine has no switch of its own: it runs while one of these features needs it."""

from __future__ import annotations

import collections
import copy
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.models import NotFoundError, ValidationError
from .brightness_keys import BrightnessKeys
from .jsonfile import load_json, save_json

PREVIOUS_LOOK = "__previous__"  # app rules: go back to whatever was on screen before the app came to front


def default_config() -> dict[str, Any]:
    return {
        "wake_recovery": {"settle_delay_sec": 2.0, "restore_max_refresh": True},
        "app_rules": {
            "enabled": False, "dwell_sec": 1.5, "poll_interval_sec": 0.5, "default_profile": PREVIOUS_LOOK,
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
        "brightness_keys": {"enabled": True, "step": 10, "hide_system_popup": True},
        "popup": {"style": "orbit", "theme": "dark", "color": "auto", "position": "auto", "size": "medium", "show_name": True},
    }


def _merge(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for k, v in src.items():
        if isinstance(dst.get(k), dict):
            if isinstance(v, dict):  # anything else would replace a whole block of settings by accident
                _merge(dst[k], v)
        else:
            dst[k] = v


def _upgrade(old: dict[str, Any]) -> dict[str, Any]:
    """Settings saved by an older version, without what no longer exists."""
    new = {k: copy.deepcopy(v) for k, v in old.items() if k in default_config()}
    wake = new.get("wake_recovery")
    if isinstance(wake, dict):
        if wake.pop("enabled", True) is False:
            wake["restore_max_refresh"] = False
        wake.pop("reapply_last_profile", None)
    keys = new.get("hotkeys")
    if isinstance(keys, dict) and isinstance(keys.get("bindings"), list):
        keys["bindings"] = [b for b in keys["bindings"] if isinstance(b, dict) and b.get("action") in ACTIONS]
    rules = new.get("app_rules")
    if isinstance(rules, dict):
        rules.pop("default_profile", None)  # written by 1.1.3 without being asked, and no page shows it any more
    if old.get("enabled") is False:  # the old main switch: what it held back must not start with the update
        for k in ("schedule", "app_rules", "hotkeys"):
            if isinstance(new.get(k), dict):
                new[k]["enabled"] = False
    return new


def _usable_combo(combo: str) -> bool:
    """A shortcut needs Ctrl, Alt or Win, or it would take a normal key away from every other program. F1-F12 are fine alone."""
    parts = [p.strip().upper() for p in str(combo).split("+") if p.strip()]
    if not parts or parts[-1] in ("CTRL", "CONTROL", "ALT", "SHIFT", "WIN", "SUPER", "META", "CMD"):
        return False
    return bool({"CTRL", "CONTROL", "ALT", "WIN", "SUPER", "META", "CMD"} & set(parts[:-1])) or bool(re.fullmatch(r"F([1-9]|1[0-2])", parts[-1]))


def _hhmm(s: Any, default: int) -> int:
    try:
        hh, mm = str(s).strip().split(":")
        return max(0, min(1439, int(hh) * 60 + int(mm)))
    except Exception:
        return default


ACTIONS = ("brightness_delta", "apply_profile", "crosshair_toggle")
SCHEDULE_EVERY = 30.0   # seconds between two looks at the clock
IDLE_EVERY = 30.0       # nothing to watch: only remember the resolution now and then
SETTLE = 12.0           # how long Windows may shuffle resolutions after a wake-up or a replug


class Automation:
    def __init__(self, studio: Any, config_path: str | Path) -> None:
        self.s = studio
        self.path = Path(config_path)
        self._lock = threading.RLock()
        self.config = default_config()
        loaded, problem = load_json(self.path)
        if loaded:
            _merge(self.config, _upgrade(loaded))
        if problem:
            self.s.log_error("automation", problem)
        self.running = False
        self._closed = False
        self._stop = threading.Event()
        self._wake = threading.Event()          # makes the background thread look again at once
        self._refused: list[str] = []           # shortcuts Orbit doesn't register because they would block a normal key
        self._osd_seq = 0
        self.on_osd: Any = None  # the desktop shell draws key presses at once instead of on its next check
        self._osd: collections.deque[dict[str, Any]] = collections.deque(maxlen=120)
        self._cand_app, self._cand_since = "", 0.0
        self._rule_app, self._rule_profile = "", ""
        self._told_gone: set[tuple[str, str]] = set()  # (app, look) of rules already reported because the look is gone
        self._phase = ""                        # part of the day that was applied last
        self._phase_done: set[str] = set()      # monitors that really got it; the others are tried again
        self._phase_told = False
        self._schedule_lock = threading.Lock()
        self._schedule_gen = 0                  # goes up when the schedule is edited
        self._last_schedule = -1e9
        self._recovery_timer: threading.Timer | None = None
        self._recovery_reason = ""
        self._apply_lock = threading.Lock()     # one app-rule switch at a time, without blocking status()
        self._before: dict[str, Any] | None = None  # look to return to when the app closes
        self._modes: dict[str, tuple[int, int, int]] = {}  # last mode the user was really using, per monitor
        self._known_ids: set[str] = set()
        self._unsettled_until = 0.0
        self._evt_stop: threading.Event | None = None
        self._evt_thread: threading.Thread | None = None
        self._evt_lock = threading.Lock()
        self.active_profile = ""
        self.keys = BrightnessKeys(studio)

    # ------------------------------------------------------------------ config
    def _save(self) -> None:
        try:
            save_json(self.path, self.config)
        except OSError as exc:
            self.s.log_error("automation", "Automation settings could not be saved", str(exc))

    def status(self) -> dict[str, Any]:
        try:
            front = self.s.platform.system.foreground_app()
        except Exception:
            front = ""
        with self._lock:
            return {
                "running": self.running, "config": copy.deepcopy(self.config), "defaults": default_config(), "active_profile": self.active_profile,
                "schedule_phase": self._phase, "front_app": front,
                "brightness_keys_supported": self.keys.supported, "brightness_keys_running": self.keys.running,
                "hotkeys_supported": self.s.platform.system.supports_hotkeys,
                "hotkeys_failed": [*self._refused, *getattr(self.s.platform.system, "failed_hotkeys", [])] if self.config["hotkeys"].get("enabled") else [],
            }

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValidationError("Automation settings must be a JSON object")
        patch = {k: v for k, v in patch.items() if k in self.config}
        self._check_combos(patch.get("hotkeys"))
        with self._lock:
            before = self._schedule_now()
            _merge(self.config, patch)
            self._save()
            if "schedule" in patch and self._schedule_now() != before:
                self._forget_phase()
                self._schedule_gen += 1
            if not self.config["app_rules"].get("enabled"):
                self._rule_app = self._rule_profile = ""
                self._before = None
        if "brightness_keys" in patch:
            self.keys.sync()
        if patch and set(patch) <= {"brightness_keys", "popup"}:
            return self.status()
        self._sync_engine()
        if "hotkeys" in patch:
            self._restart_events()
        self._wake.set()
        return self.status()

    def _check_combos(self, patch: Any) -> None:
        rows = patch.get("bindings") if isinstance(patch, dict) else None
        if rows is None:
            return
        if not isinstance(rows, list) or not all(isinstance(b, dict) for b in rows):
            raise ValidationError("The list of shortcuts is not valid")
        known = {str(b.get("combo", "")) for b in self.config["hotkeys"].get("bindings", [])}
        for combo in (str(b.get("combo") or "") for b in rows):
            if combo and combo not in known and not _usable_combo(combo):
                raise ValidationError(f"'{combo}' can't be a shortcut on its own. Use Ctrl or Alt together with another key, for example Ctrl+Alt+G.")

    # ------------------------------------------------------------------ on-screen messages
    def osd(self, title: str, subtitle: str = "", *, value: Any = None, source: str = "automation",
            rect: tuple[int, int, int, int] | None = None) -> dict[str, Any]:
        with self._lock:
            self._osd_seq += 1
            ev = {"id": self._osd_seq, "timestamp": datetime.now(timezone.utc).isoformat(), "title": title,
                  "subtitle": subtitle, "value": value, "source": source, "popup": rect is not None}
            self._osd.append(ev)
        if self.on_osd is not None and rect is not None:
            self.on_osd(ev, rect)
        return ev

    def osd_events(self, since_id: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(e) for e in self._osd if e["id"] > int(since_id)]

    # ------------------------------------------------------------------ lifecycle
    def _needed(self) -> bool:
        c = self.config
        return any(c[k].get("enabled") for k in ("schedule", "app_rules", "hotkeys")) or bool(c["wake_recovery"].get("restore_max_refresh"))

    def _sync_engine(self) -> None:
        """Run exactly while a feature needs it."""
        if self._needed():
            self.start()
        else:
            self.stop()

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.running or self._closed:
                return self.status()
            self.running = True
            self._stop = threading.Event()  # a fresh event: the old background thread keeps seeing its own "stop"
            threading.Thread(target=self._poll, args=(self._stop,), daemon=True, name="OrbitAutomation").start()
        if self._evt_thread is None:
            self._restart_events()
        return self.status()

    def resume(self) -> bool:
        """Called once when Orbit starts. The brightness keys and the display events don't need the engine."""
        self.keys.sync()
        # The schedule builds on the tint that is on screen, so the remembered one has to be drawn first.
        hold = self._unsettled_until = time.monotonic() + SETTLE
        self._sync_engine()
        if self._evt_thread is None:
            self._restart_events()
        threading.Thread(target=self._first_look, args=(hold,), daemon=True, name="OrbitTint").start()
        return self.running

    def _first_look(self, hold: float) -> None:
        try:
            self.s.reapply_tint()
            with self._lock:
                self._known_ids |= {m.monitor_id for m in self.s.known_monitors()}
        except Exception as exc:
            self.s.log_error("automation", "The tint could not be put back", str(exc))
        finally:
            if self._unsettled_until == hold:  # otherwise the screens changed meanwhile, and that has its own wait
                self._unsettled_until = 0.0
                self._wake.set()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if self.running:
                self.running = False
                self._stop.set()
                self._wake.set()
                self._rule_app = self._rule_profile = ""
                self._before = None
                self._forget_phase()
        return self.status()

    def shutdown(self) -> None:
        self._closed = True
        self.keys.stop()
        with self._lock:
            self.running = False
            self._stop.set()
            self._wake.set()
            if self._recovery_timer:
                self._recovery_timer.cancel()
        if self._evt_stop is not None:
            self._evt_stop.set()
        self.s.platform.system.wake_event_loop()

    def _restart_events(self) -> None:
        """Listen for shortcuts, wake-ups and display changes. Always on: the tint and the monitor list need the last two."""
        sys_hooks = self.s.platform.system
        with self._evt_lock:
            if self._evt_stop is not None:
                self._evt_stop.set()
            sys_hooks.wake_event_loop()
            if self._evt_thread is not None:
                self._evt_thread.join(timeout=1.0)
            if self._closed:
                return
            stop_evt = self._evt_stop = threading.Event()
            with self._lock:
                hk = self.config["hotkeys"]
                rows = [b for b in hk.get("bindings", []) if hk.get("enabled") and b.get("enabled", True) and b.get("combo")]
                self._refused = [str(b["combo"]) for b in rows if not _usable_combo(b["combo"])]
                binds = [(b.get("id"), str(b["combo"])) for b in rows if _usable_combo(b["combo"])]

            def _loop() -> None:
                try:
                    sys_hooks.run_event_loop([(int(i), c) for i, c in binds], self._on_hotkey, self._on_topology, stop_evt)
                except Exception as exc:
                    self.s.log_error("automation", "Event loop failed", str(exc))

            self._evt_thread = threading.Thread(target=_loop, daemon=True, name="OrbitEvents")
            self._evt_thread.start()

    def _poll(self, stop: threading.Event) -> None:
        last_modes = -1e9
        while not stop.is_set():
            self._wake.clear()
            interval = IDLE_EVERY
            try:
                if time.monotonic() >= max(last_modes + 5.0, self._unsettled_until):
                    last_modes = time.monotonic()
                    self.remember_modes()
                with self._lock:
                    apps = bool(self.config["app_rules"].get("enabled"))
                    sched = bool(self.config["schedule"].get("enabled"))
                    if apps:
                        interval = max(0.25, float(self.config["app_rules"].get("poll_interval_sec", 0.5)))
                if apps:
                    self.evaluate_app_rules(bypass_dwell=False)
                if sched:
                    # Not while the monitors are still waking up: they would miss the change.
                    ready = max(self._unsettled_until, self._last_schedule + SCHEDULE_EVERY)
                    if time.monotonic() >= ready:
                        self._last_schedule = time.monotonic()
                        self.evaluate_schedule()
                        ready = max(self._unsettled_until, self._last_schedule + SCHEDULE_EVERY)
                    interval = min(interval, max(0.1, ready - time.monotonic()))
            except Exception as exc:
                self.s.log_error("automation", "Automation tick failed", str(exc))
                interval = 2.0
            before = time.time()
            self._wake.wait(interval)
            if time.time() - before > interval + 20.0 and not stop.is_set():  # the PC was asleep, in case nobody told us
                self._on_topology("power_resume")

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
        self.s._invalidate_monitors()  # the next key press must see the real screens
        self._unsettled_until = time.monotonic() + SETTLE
        self.recover(delay_sec=max(0.5, float(self.config["wake_recovery"].get("settle_delay_sec", 2.0))), reason=reason)

    def remember_modes(self, *, force: bool = False) -> None:
        """Remember the resolution and refresh rate in use, so recovery restores that and not the maximum."""
        if not force and (time.monotonic() < self._unsettled_until or self._recovery_timer is not None):
            return
        mons = self.s.list_monitors(fast=True)
        modes = {}
        for m in mons:
            try:
                c = self.s.platform.display.current_mode(m.device_name)
                modes[m.monitor_id] = (int(c.width), int(c.height), int(round(c.refresh_rate)))
            except Exception:
                continue
        with self._lock:
            self._modes.update(modes)
            self._known_ids = {m.monitor_id for m in mons}

    # ------------------------------------------------------------------ actions
    def trigger(self, action: str, params: dict[str, Any] | None = None, *, source: str = "api") -> dict[str, Any]:
        p = dict(params or {})
        act = (action or "").strip().lower()
        mon = p.get("monitor_id")
        if act == "brightness_delta":
            target = int(self.s.get_brightness(mon).get("brightness", 50)) + int(p.get("delta", 10))
            target = max(0, min(100, target))
            ok, msg = self.s.set_brightness(mon, target)
            m = self.s.get_monitor(mon)
            ev = (self.osd(m.friendly_name, f"{target}%", value=target, source=source, rect=tuple(m.rect)) if ok
                  else self.osd("Brightness not changed", f"{m.friendly_name} did not answer", source=source))
            return {"ok": ok, "message": msg, "brightness": target, "osd": ev}
        if act == "apply_profile":
            name = str(p.get("profile") or "Native Max Refresh")
            res = self.s.apply_profile(name, mon)
            ev = self.osd("Profile" if res["ok"] else "Profile not applied", name if res["ok"] else f"{name}: the monitor did not answer",
                          value=name, source=source)
            return {"ok": res["ok"], "profile": name, "result": res, "osd": ev}
        if act == "crosshair_toggle":
            cur = self.s.get_crosshair()
            nxt = self.s.set_crosshair({"enabled": not cur["enabled"]})
            return {"ok": True, "crosshair": nxt, "osd": self.osd("Crosshair", "On" if nxt["enabled"] else "Off", source=source)}
        raise ValidationError(f"Unknown action '{action}'. Allowed: {', '.join(ACTIONS)}")

    def recover(self, *, delay_sec: float = 2.0, reason: str = "manual") -> dict[str, Any]:
        """After a wake-up, a replug or a mode change: bring back what Windows dropped (resolution, then tint)."""
        with self._lock:
            # Waking up also raises "display changed" events; they must not hide that we resumed from sleep.
            why = "power_resume" if self._recovery_timer is not None and self._recovery_reason == "power_resume" else reason

        def _run() -> dict[str, Any]:
            mons = self.s.list_monitors(refresh=True, fast=True)
            with self._lock:
                self._recovery_timer = None
                ids = {m.monitor_id for m in mons}
                appeared, self._known_ids = ids - self._known_ids, ids
            # Same monitors as before: somebody changed the resolution or HDR on purpose. Leave that alone.
            on_purpose = why == "display_change" and not appeared
            restored, wanted = [], dict(self._modes)  # a copy: every set_mode below refreshes the original
            if self.config["wake_recovery"].get("restore_max_refresh") and not on_purpose:
                for m in mons:
                    mode = wanted.get(m.monitor_id)
                    if mode is None or (why == "display_change" and m.monitor_id not in appeared):
                        continue
                    try:
                        if ((m.width, m.height) != mode[:2] or abs(m.refresh_hz - mode[2]) > 1.0) and self.s.set_mode(
                                m.monitor_id, width=mode[0], height=mode[1], refresh_rate=mode[2])[0]:
                            restored.append(m.monitor_id)
                    except Exception as exc:
                        self.s.log_error("recovery", f"Mode restore failed on {m.monitor_id}", str(exc))
            tinted = self.s.reapply_tint()
            self._unsettled_until = 0.0
            self._last_schedule = -1e9  # a monitor that just came back may still need this part of the day
            self._wake.set()
            out: dict[str, Any] = {"ok": True, "reason": why, "restored_modes": restored, "tint": tinted}
            if on_purpose:
                out["skipped"] = "no monitor was reconnected"
            if restored:
                self.osd("Screens are back", "Your resolution was restored", source="recovery")
            return out

        if delay_sec <= 0:
            return _run()

        def _later() -> None:
            try:
                _run()
            except Exception as exc:
                self._unsettled_until = 0.0
                self.s.log_error("recovery", "Restoring the screens failed", str(exc))

        with self._lock:
            if self._recovery_timer:
                self._recovery_timer.cancel()
            if self._closed:
                return {"ok": False, "scheduled": False, "reason": reason}
            self._recovery_reason = why
            self._recovery_timer = threading.Timer(float(delay_sec), _later)
            self._recovery_timer.daemon = True
            self._recovery_timer.start()
        return {"ok": True, "scheduled": True, "delay_sec": delay_sec, "reason": reason}

    def evaluate_app_rules(self, app: str | None = None, *, bypass_dwell: bool = True) -> dict[str, Any]:
        with self._lock:
            cfg = copy.deepcopy(self.config["app_rules"])
        current = (app if app is not None else self.s.platform.system.foreground_app()).strip()
        if not current and app is None:  # nothing in front (lock screen, window switching): not a decision
            return {"switched": False, "app": "", "profile": self.active_profile}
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
        # Talking to the monitor takes a while, so it happens outside self._lock (status() stays instant).
        with self._apply_lock:
            if rule is not None and self._look_exists(current, str(rule.get("profile", ""))):
                return self._enter_rule(current, rule)
            return self._leave_rule(current, str(cfg.get("default_profile") or ""))

    def _look_exists(self, app: str, look: str) -> bool:
        """A rule whose look was deleted counts as no rule."""
        if not look or look == self._rule_profile:
            return True
        try:
            self.s.profiles.get(look)
            return True
        except NotFoundError:
            if (app, look) not in self._told_gone:
                self._told_gone.add((app, look))
                self.s.log_error("app_rule", f"The look '{look}' for {app} no longer exists", "Pick another look in Games and apps")
            return False

    def forget_look(self, name: str) -> None:
        """This look was deleted: don't name it as the one in use any more."""
        low = name.strip().lower()
        with self._lock:
            if self.active_profile.lower() == low:
                self.active_profile = ""
            if self._before is not None and self._before["profile"].lower() == low:
                self._before["profile"] = ""

    def _enter_rule(self, current: str, rule: dict[str, Any]) -> dict[str, Any]:
        prof = str(rule.get("profile", ""))
        if not prof or prof == self._rule_profile:
            return {"switched": False, "app": current, "profile": self._rule_profile}
        if not self._rule_profile:  # coming from the desktop: remember the look to return to
            try:
                snap = self.s.snapshot(rule.get("monitor_id"))
                # The game is already in front, so the resolution and HDR may be its own and not the desktop's.
                snap["hdr_enabled"] = None
                if not self.s.sets_mode(self.s.profiles.get(prof)):
                    snap["display_mode"] = {}
                self._before = {"profile": self.active_profile, "snapshot": snap,
                                "crosshair": self.s.get_crosshair(), "phase": self._phase}
            except Exception as exc:
                self._before = None
                self.s.log_error("app_rule", "Could not remember the current look", str(exc))
        res = self.s.apply_profile(prof, rule.get("monitor_id"))
        with self._lock:
            self._rule_app, self._rule_profile = current, prof
        self.osd("Auto profile", f"{current} → {prof}", value=prof, source="app_rule")
        return {"switched": True, "app": current, "profile": prof, "ok": bool(res.get("ok"))}

    def _leave_rule(self, current: str, default: str) -> dict[str, Any]:
        used = self._rule_profile
        if not used:
            return {"switched": False, "app": current, "profile": self.active_profile}
        # Empty means the look was deleted while the app was open. That is no choice of another look.
        before, own_choice = self._before, self.active_profile not in (used, "")
        if before is not None and not own_choice and default in ("", PREVIOUS_LOOK):
            if "crosshair" in before:  # only once: the user may switch it on again while the monitor is away
                self.s.set_crosshair(before.pop("crosshair"))
            try:
                for look_again in (False, True):  # the known list first, it costs nothing while the monitor stays away
                    self.s.get_monitor(before["snapshot"]["monitor_id"], refresh=look_again)
            except NotFoundError:  # unplugged: tried again until it is back
                return {"switched": False, "app": current, "profile": self.active_profile}
        with self._lock:
            self._rule_app = self._rule_profile = ""
            self._before = None
        if own_choice:  # the user picked another look while the app was open: keep it
            return {"switched": False, "app": current, "profile": self.active_profile}
        if default and default != PREVIOUS_LOOK:
            if default == used:
                return {"switched": False, "app": current, "profile": used}
            self.s.apply_profile(default)
            self.osd("Auto profile restored", default, value=default, source="app_rule")
            return {"switched": True, "app": current, "profile": default, "restored_default": True}
        if before is None:
            return {"switched": False, "app": current, "profile": self.active_profile}
        self.s.restore_look(before["snapshot"])
        if self._phase != before["phase"]:  # evening or night began meanwhile: the old look is too bright now
            with self._lock:
                self._forget_phase()
        self.active_profile = before["profile"]
        self.osd("Previous look restored", before["profile"], source="app_rule")
        return {"switched": True, "app": current, "profile": before["profile"], "restored_previous": True}

    def _forget_phase(self) -> None:
        self._phase, self._phase_done, self._phase_told = "", set(), False
        self._last_schedule = -1e9

    def _schedule_now(self, now: datetime | None = None) -> tuple[bool, str, dict[str, Any]]:
        """(switched on, part of the day, its settings)"""
        t = now or datetime.now()
        mins = t.hour * 60 + t.minute
        with self._lock:
            sc = copy.deepcopy(self.config["schedule"])
        starts = (("night", _hhmm(sc.get("night_start"), 1290)), ("evening", _hhmm(sc.get("evening_start"), 1110)),
                  ("day", _hhmm(sc.get("day_start"), 420)))
        # Whatever began last is on now. Counting around midnight allows a night that begins at 00:30.
        phase = min(starts, key=lambda p: (mins - p[1]) % 1440)[0]
        return bool(sc.get("enabled")), phase, dict(sc.get(phase) or {})

    def evaluate_schedule(self, *, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
        """Bring every monitor to the current part of the day, once. Monitors that didn't answer are tried again next time."""
        with self._schedule_lock:
            gen = self._schedule_gen
            _, phase, target = self._schedule_now(now)
            with self._lock:
                if force or phase != self._phase:
                    self._forget_phase()
                    self._last_schedule = time.monotonic()
                done = set(self._phase_done)
            todo = [m for m in self.s.list_monitors(fast=True) if m.monitor_id not in done]
            if not todo:
                return {"applied": False, "phase": phase, **target}
            bright = int(target.get("brightness", 70))
            sync = self.s.sync_brightness(bright, only={m.monitor_id for m in todo})
            reached = {r["monitor_id"] for r in sync["monitors"] if r["ok"]}
            comfort = []
            for m in todo:
                if m.monitor_id not in reached:
                    continue
                try:
                    comfort.append(self.s.apply_comfort(m.monitor_id, int(target.get("low_blue_light", 0)), int(target.get("color_temp_k", 6500))))
                except Exception as exc:
                    comfort.append({"monitor_id": m.monitor_id, "ok": False, "message": str(exc)})
            with self._lock:
                if gen != self._schedule_gen:  # edited while this ran: the next look applies the new values
                    return {"applied": False, "phase": phase, **target}
                self._phase = phase
                self._phase_done |= reached
                tell = sync["ok"] and not self._phase_told
                self._phase_told = self._phase_told or tell
            if tell:
                self.osd("Schedule", f"{phase.title()} · {bright}%", value=phase, source="schedule")
            return {"applied": bool(reached), "phase": phase, **target, "sync": sync, "comfort": comfort}
