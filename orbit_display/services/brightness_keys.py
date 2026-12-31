"""Laptop brightness keys (Fn + sun) that follow the mouse.

Windows always applies these keys to the built-in panel. When the mouse is on another monitor, Orbit
changes that monitor instead and puts the built-in panel back.

Three facts about Windows (measured on an HP Victus) shape this file:

* The firmware sends the same "unknown key" for both keys, and for unrelated Fn keys such as mic mute. Which
  way to go is only visible in what Windows does to the panel.
* At 0% and 100% the panel can't move, so nothing would be visible. The panel therefore rests at 1% and 99%.
* Windows keeps its own idea of the level. When Orbit puts the panel back at once (so that it doesn't visibly move)
  Windows misses that and counts on from its own number; when Orbit sets it again a moment later Windows notices.
  Both possibilities are tracked, and the quick value is 1-2% off so that the next change tells them apart.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable

KNOWN_KEYS = {(0x2B, True)}   # (scan code, extended): HP. Other laptops are recognised on first use.
PAIR = 0.15                   # a key press and its panel change arrive within this time of each other
GIVE_UP = 0.6                 # a press that moved nothing: some other Fn key
LOST_UP = 1.5                 # a held key repeats at least this often
TRAIL = 0.3                   # panel changes still belonging to a key that was just released
REPEAT = 0.1                  # one step per this time while the key is held
SETTLE = 0.2                  # quiet time before the panel is put back
IDLE = 1.0                    # the same after somebody moved the Windows slider


HELD_STEP = 5                 # percent per repeat while the key is held; a single press uses the user's step
STRIDE = 10                   # what Windows adds or takes away per press


def resting_level(level: int) -> int:
    return max(1, min(99, level))


def quick_level(level: int, windows: int) -> int:
    """Close to ``level``, but not on the numbers Windows would reach from ``windows``."""
    rest = resting_level(level)
    return next(rest + d for d in (1, -1, 2, -2, 3, -3) if 1 <= rest + d <= 99 and (rest + d - windows) % STRIDE)


def _same(a: Any, b: Any) -> bool:
    return getattr(a, "monitor_id", a) == getattr(b, "monitor_id", b)


class KeyLogic:
    """Turns raw key and panel events into steps. No Windows calls, no threads.

    ``target()`` gives the monitor the mouse is on, None for the built-in panel. It is asked again on every repeat,
    so a held key follows the mouse from screen to screen."""

    def __init__(self, target: Callable[[], Any], step: Callable[[Any, int, bool], None], set_panel: Callable[[int], None],
                 panel_moved: Callable[[int], None], used: Callable[[], None] = lambda: None,
                 size: Callable[[], int] = lambda: STRIDE) -> None:
        self._size = size
        self._target, self._step, self._set_panel, self._panel_moved, self._used = target, step, set_panel, panel_moved, used
        self.known = set(KNOWN_KEYS)
        self.panel: int | None = None      # what the built-in panel is at now
        self.base: int | None = None       # what the user wants it at
        self._change: tuple[float, int, int] | None = None  # (time, direction, old level) of a change without a key so far
        self._press: dict[str, Any] | None = None           # key that is down, or still waiting for its direction
        self._stranger: tuple[float, tuple[int, bool]] | None = None
        self._last = -10.0                 # last event of a key press that Orbit, not Windows, carries out
        self._settle: float | None = None  # when to put the panel back
        self._echo: list[tuple[float, int]] = []            # panel levels Orbit itself just set
        self._models: list[int] = []       # levels Windows may be counting from, likeliest first

    # ---------------------------------------------------------------- events
    def panel_changed(self, value: int, now: float) -> None:
        self._before_event(now)
        if self.panel is None:
            self.panel = self.base = value
            self._models = [value]
            self._settle = now + IDLE
            return
        self._echo = [e for e in self._echo if now - e[0] < 0.4]
        for e in self._echo:
            if e[1] == value:
                self._echo.remove(e)
                self.panel = value
                return
        p = self._press
        away = p is not None and p["way"] is not None and p["own"]
        if value == self.panel and not away:
            return
        old, self.panel = self.panel, value
        way = self._direction(value)
        self._models = [value]
        if away:
            assert p is not None
            self._put_back(now)
            self._used()
            self._last, self._settle = now, now + SETTLE
            if way and way != p["way"]:   # changed over to the other key without letting go
                p["way"], p["next"] = way, now + 2 * REPEAT
                self._move(p, held=False, now=now)
            return
        way = way or (1 if value > old else -1)
        if self._press is None and self._stranger and now - self._stranger[0] <= PAIR:
            self.known.add(self._stranger[1])
            self._down(self._stranger[0])
        p = self._press
        if p is None:
            self._change = (now, way, old)
        elif p["way"] is None:
            self._resolve(way, old, now)
        else:
            self._used()
            self._settle = now + SETTLE
            self._follow()

    def key(self, sig: tuple[int, bool], down: bool, now: float) -> None:
        self._before_event(now)
        if sig not in self.known:
            if not down:
                return
            if self._change is None:
                self._stranger = (now, sig)
                return
            self.known.add(sig)
        p = self._press
        if not down:
            if p is not None:
                p["held"], p["up"] = False, now
                if p["own"] and p["way"] is not None:
                    self._last = now
                if p["way"] is not None:
                    self._press = None
            return
        if p is not None and p["held"]:   # auto-repeat
            p["seen"] = now
            if p["way"] is not None:
                self._used()
                self._settle = now + SETTLE   # nothing is put back while the key is held
                target = self._target()
                if not _same(target, p["target"]):   # the mouse went to another screen: carry on there
                    p.update(target=target, own=True, next=now)
                if p["own"]:
                    self._last = now
                    if now >= p["next"]:
                        p["next"] = now + REPEAT
                        self._move(p, held=True, now=now)
            return
        self._down(now)
        if self._change is not None:
            _, way, old = self._change
            self._resolve(way, old, now)

    def _before_event(self, now: float) -> None:
        # Events can arrive in a bunch after a busy moment. The one at hand comes before putting the panel back.
        if self._settle is not None and now >= self._settle and self._change is None:
            self._settle = now + 0.001
        self.tick(now)

    def tick(self, now: float) -> None:
        if self._change is not None and now - self._change[0] > PAIR:
            self._change = None
            if now - self._last <= TRAIL + PAIR:
                self._settle = now        # the tail of a held key
            else:
                self.base = self.panel    # the Windows slider or another program: not ours
                self._settle = now + IDLE
        p = self._press
        if p is not None and p["way"] is not None and now - p["seen"] > LOST_UP:
            self._press = p = None        # the key-up never came (lock screen, permission prompt)
        if p is not None and p["way"] is None and now >= self._expires(p):
            self._press = p = None
        if self._settle is not None and now >= self._settle and self._change is None and (p is None or p["way"] is not None):
            self._settle = None
            rest = None if self.base is None else resting_level(self.base)
            if rest is not None and self.panel != rest:
                self._models = [rest, *[m for m in self._models if m != rest]]
                self._echo.append((now, rest))
                self._set_panel(rest)
            if p is not None and p["target"] is None and self.base is not None:
                p["own"], p["off"] = False, self.base - resting_level(self.base)  # Windows knows the level again

    @staticmethod
    def _expires(p: dict[str, Any]) -> float:
        """Until when a press that moved nothing may still turn out to be a brightness key."""
        return p["at"] + GIVE_UP if p["held"] else p["up"] + 0.03

    def deadline(self) -> float | None:
        due = [] if self._settle is None else [self._settle]
        if self._change is not None:
            due = [self._change[0] + PAIR + 0.005]
        elif self._press is not None and self._press["way"] is None:
            due = [self._expires(self._press)]
        return min(due) if due else None

    # ---------------------------------------------------------------- helpers
    def _down(self, now: float) -> None:
        self._stranger = None
        target = self._target()
        self._press = {"at": now, "seen": now, "way": None, "held": True, "target": target, "own": target is not None, "next": 0.0, "off": 0}

    def _resolve(self, way: int, old: int, now: float) -> None:
        p = self._press
        assert p is not None
        self._change = None
        p["way"], p["next"], self._settle = way, now + 2 * REPEAT, now + SETTLE
        self._used()
        if p["target"] is None:
            # Windows may do it for the built-in panel, unless it counted from a wrong level or the user wants other steps.
            asked = max(0, min(100, old + way * STRIDE))
            p["own"] = self.panel != asked or self._size() != STRIDE or self.base is None or old != resting_level(self.base)
            p["off"] = 0 if self.base is None else self.base - old
        if p["own"]:
            self._last = now
            if p["target"] is not None:
                self._put_back(now)
            self._move(p, held=False, now=now)
        else:
            self._follow()
        if not p["held"]:
            self._press = None

    def _move(self, p: dict[str, Any], *, held: bool, now: float) -> None:
        if p["target"] is not None:
            self._step(p["target"], p["way"], held)
            return
        assert self.base is not None
        by = HELD_STEP if held else self._size()
        self.base = max(0, min(100, self.base + p["way"] * by))
        self._put_back(now)
        self._panel_moved(self.base)

    def _direction(self, value: int) -> int:
        """Which way Windows just went, 0 if it only repeated its level. Reached numbers decide, not "brighter than
        before": the panel may have been put back in between."""
        if value in self._models:
            return 1 if value == 100 else -1 if value == 0 else 0
        for m in self._models:
            if value in (min(100, m + STRIDE), max(0, m - STRIDE)):
                return 1 if value > m else -1
        return 1 if value > self._models[0] else -1

    def _put_back(self, now: float) -> None:
        """At once, before the eye can see the built-in panel move."""
        assert self.base is not None and self.panel is not None
        # If the panel shows Orbit's own value right now, Windows still counts from where it was seen last.
        windows = self._models[0] if self.panel in self._models[1:] else self.panel
        quick = quick_level(self.base, windows)
        self._models = [windows, quick]
        self._echo.append((now, quick))
        self._set_panel(quick)

    def _follow(self) -> None:
        """Take over the level Windows chose, undoing the 1% that the resting level put in (99 - 10 = 89, not 90)."""
        assert self._press is not None and self.panel is not None
        even = self.panel + self._press["off"]
        self.base = even if even % 10 == 0 else self.panel
        if self.base in (0, 100) and self._settle is not None:
            self._settle -= SETTLE - 0.08     # leave the end quickly, or the next press moves nothing and goes unseen
        self._panel_moved(self.base)


class BrightnessKeys:
    """Runs the key watcher and applies the steps to the monitor under the mouse."""

    def __init__(self, studio: Any) -> None:
        self.s = studio
        self._stop: threading.Event | None = None
        self._threads: list[threading.Thread] = []
        self._q: queue.Queue[tuple[Any, ...] | None] = queue.Queue()
        self._logic: KeyLogic | None = None
        self._levels: dict[str, tuple[float, int]] = {}  # level the keys are at, so fast presses don't wait for reads
        self._cond = threading.Condition()
        self._goals: dict[str, int] = {}   # where each monitor is gliding to
        self._at: dict[str, int] = {}      # where it is now
        self._wrote: dict[str, int] = {}   # write counter after the keys' own last change
        self._devices: dict[str, str] = {}
        self._refreshed = 0.0
        self._hide_until = 0.0
        self._hide = threading.Event()

    @property
    def config(self) -> dict[str, Any]:
        return self.s.automation.config.get("brightness_keys", {})

    @property
    def supported(self) -> bool:
        return bool(self.s.platform.system.supports_brightness_keys)

    @property
    def running(self) -> bool:
        return self._stop is not None

    def sync(self) -> None:
        """Start or stop to match the settings."""
        want = self.supported and bool(self.config.get("enabled", True))
        if want and not self.running:
            self._start()
        elif not want and self.running:
            self.stop()

    def _start(self) -> None:
        stop = self._stop = threading.Event()
        self._q = q = queue.Queue()
        self._logic = logic = KeyLogic(self.monitor_under_mouse, self.step, self._set_panel, self._panel_moved, self._used,
                                       self._size)
        hooks = self.s.platform.system

        def watch() -> None:
            try:
                hooks.watch_brightness_keys(lambda v: q.put(("panel", v, time.monotonic())),
                                            lambda sig, down: q.put(("key", sig, down, time.monotonic())),
                                            lambda: self._refresh_monitors(changed=True), stop)
            except Exception as exc:
                self.s.log_error("brightness_keys", "Brightness key watcher failed", str(exc))

        self._threads = [threading.Thread(target=watch, daemon=True, name="OrbitKeyWatch"),
                         threading.Thread(target=self._work, args=(q, stop, logic), daemon=True, name="OrbitKeyWork"),
                         threading.Thread(target=self._glide, args=(stop,), daemon=True, name="OrbitKeyGlide"),
                         threading.Thread(target=self._hide_popup, args=(stop,), daemon=True, name="OrbitKeyPopup")]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        if self._stop is None:
            return
        self._stop.set()
        self._stop = None
        self._q.put(None)
        self._hide.set()
        with self._cond:
            self._goals.clear()
            self._cond.notify_all()
        self.s.platform.system.wake_brightness_keys()
        for t in self._threads:
            t.join(timeout=1.0)
        lg = self._logic
        if lg is not None and lg.base is not None and lg.panel != lg.base:
            self._set_panel(lg.base)      # leave the panel exactly where the user had it

    def _work(self, q: queue.Queue, stop: threading.Event, logic: KeyLogic) -> None:
        while not stop.is_set():
            due = logic.deadline()
            try:
                ev = q.get(timeout=None if due is None else max(0.0, due - time.monotonic()))
            except queue.Empty:
                ev = ()
            if ev is None:
                return
            try:
                if not ev:
                    logic.tick(time.monotonic())
                elif ev[0] == "panel":
                    logic.panel_changed(ev[1], ev[2])
                else:
                    logic.key(ev[1], ev[2], ev[3])
            except Exception as exc:
                self.s.log_error("brightness_keys", "Brightness key failed", str(exc))

    # ---------------------------------------------------------------- Windows' own popup
    def _used(self) -> None:
        if self.s.automation.on_osd is not None and self.config.get("hide_system_popup", True):
            self._hide_until = time.monotonic() + 0.7
            self._hide.set()

    def _hide_popup(self, stop: threading.Event) -> None:
        """Windows' popup stays invisible from the first press until the keys are quiet again."""
        hooks = self.s.platform.system
        while not stop.is_set():
            self._hide.wait()
            self._hide.clear()
            try:
                while time.monotonic() < self._hide_until and not stop.is_set():
                    hooks.cover_brightness_popup(True)
                    time.sleep(0.02)
            finally:
                hooks.cover_brightness_popup(False)

    # ---------------------------------------------------------------- actions
    def _size(self) -> int:
        return max(1, min(50, int(self.config.get("step", STRIDE))))

    def monitor_under_mouse(self) -> Any:
        """The external monitor the mouse is on, or None for the built-in panel."""
        name = self.s.platform.system.monitor_under_mouse()
        mon = next((m for m in self.s.known_monitors() if name and m.device_name == name), None)
        if mon is None:
            mon = next((m for m in self.s.list_monitors(refresh=True, fast=True) if name and m.device_name == name), None)
        elif time.monotonic() - self._refreshed > 60.0:
            self._refresh_monitors()
        return None if mon is None or mon.is_internal else mon

    def _refresh_monitors(self, *, changed: bool = False) -> None:
        """Look for monitor changes without making a key press wait."""
        self._refreshed = time.monotonic()
        if changed:
            self._levels.clear()
        threading.Thread(target=self.s.list_monitors, kwargs={"refresh": True, "fast": True}, daemon=True, name="OrbitKeyMonitors").start()

    def step(self, mon: Any, way: int, held: bool = False) -> int:
        size, key = HELD_STEP if held else self._size(), mon.monitor_id
        at, level = self._levels.get(key, (-100.0, 0))
        with self._cond:
            elsewhere = key not in self._goals and self.s.ddc.write_count(mon.device_name, 0x10) != self._wrote.get(key, -1)
        if time.monotonic() - at > 2.0 or elsewhere:   # the ring, a look or the monitor's own buttons changed it
            level = self._level_now(mon)
            with self._cond:
                self._at[key] = level
        level = max(0, min(100, level + way * size))
        self._levels[key] = (time.monotonic(), level)
        with self._cond:
            self._goals[key], self._devices[key] = level, mon.device_name
            self._cond.notify_all()
        self._show(mon, level)
        return level

    def _level_now(self, mon: Any) -> int:
        if not mon.hdr_enabled:
            seen = self.s.ddc.known(mon.device_name, 0x10, max_age=20.0)
            if seen:
                return round(seen.current * 100 / (seen.maximum or 100))
        with self.s.ddc.priority():
            return int(self.s.get_brightness(mon.monitor_id).get("brightness", 50))

    def _glide(self, stop: threading.Event) -> None:
        """Walk each monitor to its goal in a few quick small steps instead of one visible jump."""
        devices = self._devices
        while not stop.is_set():
            with self._cond:
                while not self._goals and not stop.is_set():
                    self._cond.wait()
                if stop.is_set():
                    return
                key, goal = next(iter(self._goals.items()))
                at = self._at.get(key, goal)
            left = goal - at
            by = min(abs(left), max(5, -(-abs(left) // 3)))
            to = at + by if left > 0 else at - by
            try:
                ok, msg = self.s.set_brightness(key, to)
            except Exception as exc:
                ok, msg = False, str(exc)
            if not ok:
                self.s.log_error("brightness_keys", f"Brightness could not be changed on {key}", msg)
                self._levels.pop(key, None)
            with self._cond:
                self._at[key], self._wrote[key] = to, self.s.ddc.write_count(devices.get(key, ""), 0x10)
                if not ok or self._goals.get(key) == to:
                    self._goals.pop(key, None)
                elif key in self._goals:   # the other monitor's turn, if there is one
                    self._goals[key] = self._goals.pop(key)
                self._cond.notify_all()

    def wait_idle(self, timeout: float = 5.0) -> bool:
        with self._cond:
            return self._cond.wait_for(lambda: not self._goals, timeout)

    def _show(self, mon: Any, level: int) -> None:
        self.s.automation.osd(mon.friendly_name, f"{level}%", value=level, source="brightness_key", rect=tuple(mon.rect))

    def _panel_moved(self, level: int) -> None:
        mon = next((m for m in self.s.known_monitors() if m.is_internal), None)
        if mon is not None:
            self._show(mon, level)

    def _set_panel(self, value: int) -> None:
        ok, msg = self.s.platform.display.set_backlight(value)
        if not ok:
            self.s.log_error("brightness_keys", "Could not put the built-in panel back", msg)
