"""Laptop brightness keys follow the mouse. Timing and events copied from a real HP Victus."""
import tempfile
import time

from orbit_display.platform.base import SystemHooks
from orbit_display.services.brightness_keys import KeyLogic
from orbit_display.services.studio import Studio

HP = (0x2B, True)


class Laptop:
    """Windows moves the built-in panel by 10 from its own idea of the level and sends the same key event for
    every Fn key. It misses levels set by others within 50 ms of its own change (seen on the real laptop)."""

    def __init__(self, panel=70, mouse_on="acer", size=10):
        self.t, self.panel, self.model, self.mouse = 100.0, panel, panel, mouse_on
        self.sizes = []
        self.steps, self.set, self.shown, self.changed_at, self.events = [], [], [], 0.0, []
        self.away, self.want = 0.0, max(1, min(99, panel))   # longest time the panel was visibly off
        self.logic = KeyLogic(lambda: self.mouse, self._step, self._set_panel, self._show, size=lambda: size)
        self.off = 0.0
        self.logic.panel_changed(panel, self.t)
        self.wait(1.5)

    def _step(self, mon, way, held):
        self.steps.append((mon, way))
        self.sizes.append(5 if held else 0)

    def _show(self, level):
        self.shown.append(level)
        self.want = max(1, min(99, level))

    def _set_panel(self, v):
        self.set.append(v)
        self.panel = v
        if self.t - self.changed_at > 0.05:
            self.model = v
        self.events.append(v)

    def wait(self, sec):
        end = self.t + sec
        while self.t < end:
            self.t += 0.005
            self.off = self.off + 0.005 if abs(self.panel - self.want) > 3 else 0.0
            self.away = max(self.away, self.off)
            while self.events:
                self.logic.panel_changed(self.events.pop(0), self.t)
            self.logic.tick(self.t)

    def windows(self, way):
        self.model = max(0, min(100, self.model + 10 * way))
        self.changed_at = self.t
        if self.model != self.panel:
            self.panel = self.model
            self.events.append(self.panel)
            self.wait(0.005)

    def tap(self, way, key_first=False, sig=HP, gap=0.15):
        if key_first:
            self.logic.key(sig, True, self.t)
            self.wait(0.02)
        self.windows(way)
        self.wait(0.01)
        if not key_first:
            self.logic.key(sig, True, self.t)
        self.wait(0.1)
        self.logic.key(sig, False, self.t)
        self.wait(gap)

    def hold(self, way, sec, route=()):
        """``route``: (seconds into the hold, screen the mouse goes to)."""
        t0, route = self.t, list(route)
        self.windows(way)
        self.logic.key(HP, True, self.t)
        self.wait(0.4)
        end, n = self.t + sec, 0
        while self.t < end:
            n += 1
            while route and self.t - t0 >= route[0][0]:
                self.mouse = route.pop(0)[1]
            self.windows(way if n % 6 == 0 else 0)   # every repeat sets Windows' level again, some move it on
            self.logic.key(HP, True, self.t)
            self.wait(0.03)
        self.logic.key(HP, False, self.t)
        self.wait(0.6)


def test_mouse_on_other_monitor_moves_that_monitor_only():
    ways = (1, 1, 1, -1, -1, 1, -1, -1, -1, 1)
    for key_first in (False, True):
        for gap in (0.02, 0.1, 0.15, 0.25, 0.5, 2.0):   # fast and slow tapping
            pc = Laptop(70)
            for way in ways:
                pc.tap(way, key_first, gap=gap)
            pc.wait(0.5)
            assert [w for _, w in pc.steps] == list(ways), (key_first, gap, pc.steps)
            assert pc.panel == 70 and pc.away <= 0.03, (pc.panel, pc.away)   # only one screen moves


def test_mouse_on_laptop_screen_is_left_to_windows():
    pc = Laptop(70, mouse_on=None)
    pc.tap(1)
    pc.tap(1)
    assert pc.panel == 90 and pc.steps == [] and pc.shown == [80, 90]
    pc.mouse = "acer"
    pc.tap(-1, gap=0.5)
    assert pc.panel == 90 and pc.steps == [("acer", -1)] and pc.shown == [80, 90]


def test_direction_is_known_at_both_ends():
    top = Laptop(100)
    assert top.panel == 99
    for way in (1, 1, -1, 1):
        top.tap(way, gap=0.4)
    assert [w for _, w in top.steps] == [1, 1, -1, 1] and top.panel == 99
    bottom = Laptop(0)
    for way in (-1, -1, 1):
        bottom.tap(way, gap=0.4)
    assert [w for _, w in bottom.steps] == [-1, -1, 1] and bottom.panel == 1


def test_laptop_screen_shows_round_numbers_despite_the_resting_level():
    pc = Laptop(100, mouse_on=None)
    for way in (1, -1, -1, 1, 1, 1):
        pc.tap(way, gap=0.4)
    assert pc.shown == [100, 90, 80, 90, 100, 100], pc.shown
    pc = Laptop(0, mouse_on=None)
    for way in (-1, 1, 1):
        pc.tap(way, gap=0.4)
    assert pc.shown == [0, 10, 20], pc.shown


def test_other_fn_keys_with_the_same_code_do_nothing():
    for level in (0, 60, 100):
        pc = Laptop(level)
        n = len(pc.set)
        for _ in range(4):               # mic mute, keyboard light...
            pc.logic.key(HP, True, pc.t)
            pc.wait(0.15)
            pc.logic.key(HP, False, pc.t)
            pc.wait(0.3)
        assert pc.steps == [] and pc.shown == [] and len(pc.set) == n
        pc.tap(1)
        assert pc.steps == [("acer", 1)]


def test_holding_the_key_keeps_one_direction():
    for start, way in ((100, -1), (100, 1), (70, 1), (0, 1), (60, -1)):
        pc = Laptop(start)
        pc.hold(way, 1.2)
        assert {w for _, w in pc.steps} == {way}, (start, way, pc.steps)
        assert 7 <= len(pc.steps) <= 15, len(pc.steps)
        assert pc.panel == max(1, min(99, start)), pc.panel
        assert pc.away <= 0.03, pc.away   # the built-in panel does not go along


def test_holding_at_the_end_of_the_laptop_screen_is_quiet():
    pc = Laptop(80, mouse_on=None)
    before = len(pc.set)
    pc.hold(1, 1.5)
    assert pc.shown[-1] == 100 and pc.shown.count(100) == 1 and len(pc.set) - before == 1 and pc.panel == 99, (pc.shown, pc.set)


def test_going_back_to_the_laptop_screen_continues_from_its_own_level():
    for gap in (0.3, 1.0):
        pc = Laptop(60)
        for way in (1, 1, 1):
            pc.tap(way, gap=0.05)
        pc.wait(gap)
        pc.mouse = None
        pc.tap(1, gap=0.4)
        pc.tap(-1, gap=0.4)
        assert pc.shown == [70, 60] and pc.panel == 60, (gap, pc.shown, pc.panel)


def test_held_key_follows_the_mouse_to_the_next_screen():
    for way, start in ((-1, 80), (1, 20)):
        pc = Laptop(start)                                    # Acer -> LG -> laptop -> Acer, one long press
        pc.hold(way, 2.4, [(0.9, "lg"), (1.5, None), (2.1, "acer")])
        order = [m for i, (m, _) in enumerate(pc.steps) if i == 0 or pc.steps[i - 1][0] != m]
        assert order == ["acer", "lg", "acer"] and {w for _, w in pc.steps} == {way}, pc.steps
        assert 4 <= len(pc.shown) <= 9, pc.shown               # the laptop screen took its turn in small steps
        assert all(b - a == 5 * way for a, b in zip([start, *pc.shown], pc.shown)), pc.shown
        assert pc.panel == pc.shown[-1], (pc.panel, pc.shown)  # and stays there
        pc.mouse = None
        pc.tap(-way, gap=0.5)
        assert pc.shown[-1] == pc.shown[-2] - 10 * way, pc.shown


def test_from_laptop_screen_to_monitor_while_holding():
    pc = Laptop(80, mouse_on=None)
    pc.hold(-1, 1.8, [(1.0, "acer")])
    assert pc.steps and pc.shown and pc.panel == pc.shown[-1], (pc.panel, pc.shown)


def test_step_size_applies_to_the_laptop_screen_too():
    for size in (5, 20):
        pc = Laptop(60, mouse_on=None, size=size)
        for way in (1, -1, -1):
            pc.tap(way, gap=0.4)
        assert pc.shown == [60 + size, 60, 60 - size] and pc.panel == 60 - size, (pc.shown, pc.panel)
        pc.tap(1, gap=0.02)
        pc.tap(1, gap=0.4)
        assert pc.shown[-1] == 60 + size, pc.shown


def test_pressing_on_at_the_end_does_not_swallow_the_next_press():
    for start, way in ((100, 1), (0, -1)):
        for gap in (0.03, 0.08, 0.3):
            pc = Laptop(start, mouse_on=None)
            pc.tap(way, gap=0.03)
            pc.tap(way, gap=gap)
            pc.mouse = "acer"
            pc.tap(-way, gap=0.5)
            assert pc.steps == [("acer", -way)] and pc.panel == max(1, min(99, start)), (start, gap, pc.steps, pc.panel)


def test_a_lost_key_up_does_not_capture_the_windows_slider():
    pc = Laptop(70)
    pc.windows(1)
    pc.logic.key(HP, True, pc.t)      # and the lock screen swallows the key-up
    pc.wait(60)
    steps = len(pc.steps)
    for level in (65, 50, 40):
        pc.model = pc.panel = level
        pc.logic.panel_changed(level, pc.t)
        pc.wait(0.3)
    pc.wait(1.5)
    assert pc.panel == 40 and len(pc.steps) == steps


def test_direction_survives_a_step_between_key_and_panel_event():
    """On a repeat the key event can be handled before the panel event that belongs to it."""
    for way, start in ((1, 30), (-1, 70)):
        pc = Laptop(start)
        pc.windows(way)
        pc.logic.key(HP, True, pc.t)
        pc.wait(0.4)
        for n in range(1, 60):
            if n == 25:
                pc.mouse = None
            pc.logic.key(HP, True, pc.t)
            pc.windows(way if n % 6 == 0 else 0)
            pc.wait(0.03)
        pc.logic.key(HP, False, pc.t)
        pc.wait(0.6)
        assert {w for _, w in pc.steps} == {way}
        assert all((b - a) * way >= 0 for a, b in zip([start, *pc.shown], pc.shown)), pc.shown


def test_windows_slider_is_not_a_key():
    pc = Laptop(70)
    pc.model = pc.panel = 40
    pc.logic.panel_changed(40, pc.t)
    pc.wait(1.5)
    assert pc.steps == [] and pc.panel == 40 and pc.set == []
    pc.tap(1, gap=0.5)
    assert pc.steps == [("acer", 1)] and pc.panel == 40


def test_other_laptop_key_is_learned_and_unrelated_keys_are_ignored():
    pc = Laptop(70)
    other = (0x71, True)
    pc.logic.key(other, True, pc.t)   # nothing happened to the panel
    pc.wait(1.0)
    assert pc.steps == []
    pc.tap(1, sig=(0x55, False))
    pc.tap(-1, key_first=True, sig=(0x55, False), gap=0.5)
    assert pc.steps == [("acer", 1), ("acer", -1)] and pc.panel == 70
    assert other not in pc.logic.known


class FakeHooks(SystemHooks):
    supports_brightness_keys = True
    name, device, hidden = "fake", "", 0

    def cover_brightness_popup(self, on):
        self.hidden += on
        self.covered = on

    def watch_brightness_keys(self, on_panel, on_key, on_display, stop):
        self.panel, self.key = on_panel, on_key
        on_panel(70)
        stop.wait()

    def monitor_under_mouse(self):
        return self.device


def _studio():
    s = Studio(demo=True, home=tempfile.mkdtemp())
    s.platform.system = FakeHooks()
    return s, s.platform.system


def test_key_reaches_the_monitor_under_the_mouse():
    s, hooks = _studio()
    try:
        mons = s.list_monitors()
        ext = next(m for m in mons if not m.is_internal and m.ddc_supported and not m.hdr_enabled)
        panel = next(m for m in mons if m.is_internal)
        s.set_brightness(ext.monitor_id, 50)
        s.platform.display.set_backlight(70)
        shown = []
        s.automation.on_osd = lambda ev, rect: shown.append((ev["title"], ev["value"], rect))
        s.automation.resume()
        assert s.automation.keys.running
        hooks.device = ext.device_name
        time.sleep(0.1)
        for level in (80, 90, 100):
            hooks.panel(level)
            hooks.key(HP, True)
            time.sleep(0.02)
            hooks.key(HP, False)
            time.sleep(0.05)
        s.platform.display.set_backlight(100)
        time.sleep(0.4)
        s.automation.keys.wait_idle()
        assert s.get_brightness(ext.monitor_id)["brightness"] == 80
        assert s.get_brightness(panel.monitor_id)["brightness"] == 70
        assert shown[-1] == (ext.friendly_name, 80, tuple(ext.rect))
        assert hooks.hidden > 0                      # Windows' own popup is taken down
        s.automation.update({"brightness_keys": {"hide_system_popup": False}})
        time.sleep(0.8)
        n = hooks.hidden
        assert not hooks.covered                     # and is normal again for the volume keys
        hooks.panel(80)
        hooks.key(HP, True)
        time.sleep(0.1)
        assert hooks.hidden == n
    finally:
        s.shutdown()


def test_monitor_glides_in_small_steps():
    s, _ = _studio()
    try:
        ext = next(m for m in s.list_monitors() if not m.is_internal and m.ddc_supported and not m.hdr_enabled)
        s.set_brightness(ext.monitor_id, 80)
        s.automation.resume()
        seen, real = [], s.set_brightness
        s.set_brightness = lambda ref, v, **k: (seen.append(v), real(ref, v, **k))[1]
        s.automation.update({"brightness_keys": {"step": 20}})
        assert s.automation.keys.step(ext, -1) == 60 and s.automation.keys.wait_idle()
        assert seen[-1] == 60 and len(seen) >= 3 and all(0 < a - b <= 8 for a, b in zip([80, *seen], seen)), seen
    finally:
        s.shutdown()


def test_next_press_continues_from_a_level_set_elsewhere():
    s, _ = _studio()
    try:
        ext = next(m for m in s.list_monitors() if not m.is_internal and m.ddc_supported and not m.hdr_enabled)
        s.set_brightness(ext.monitor_id, 50)
        s.automation.resume()
        keys = s.automation.keys
        assert keys.step(ext, 1) == 60 and keys.wait_idle()
        s.set_brightness(ext.monitor_id, 20)     # the ring in the window
        assert keys.step(ext, 1) == 30 and keys.wait_idle()
        assert keys.step(ext, 1) == 40 and keys.step(ext, 1) == 50
    finally:
        s.shutdown()


def test_switch_turns_it_off_and_on():
    s, _ = _studio()
    try:
        s.automation.resume()
        assert s.automation.status()["brightness_keys_running"]
        assert not s.automation.update({"brightness_keys": {"enabled": False}})["brightness_keys_running"]
        assert s.automation.update({"brightness_keys": {"enabled": True}})["brightness_keys_running"]
    finally:
        s.shutdown()


def test_popup_designs_and_settings():
    from orbit_display.ui import popup_styles as ps
    if ps.Image is None:
        return
    screen = (1920, 0, 3840, 1080)
    for style in ps.STYLES:
        for theme in ps.THEMES:
            for level in (0, 3, 55, 100):
                cfg = {"style": style, "theme": theme, "size": "large"}
                img = ps.render(level, "A monitor with a really long name " * 3, cfg, scale=1.5, edge_width=1920)
                assert img.mode == "RGBA" and img.getbbox()
                for pos in ps.POSITIONS:
                    x, y = ps.place(img.size, screen, {**cfg, "position": pos}, 1.5, (3835, 1075))
                    assert 1920 <= x and x + img.width <= 3840 + 2 and 0 <= y and y + img.height <= 1080, (style, pos, x, y, img.size)
    assert ps.clean({"style": "nope", "color": "red; x", "size": 9, "junk": 1}) == ps.DEFAULTS
    s, hooks = _studio()
    try:
        assert not s.popup_preview()["ok"]           # no desktop shell: say so
        s.automation.update({"popup": {"style": "ring", "theme": "light"}})
        g = s.popup_gallery()
        assert g["config"]["style"] == "ring" and [x["id"] for x in g["styles"]] == list(ps.STYLES)
        shown = []
        s.automation.on_osd = lambda ev, rect: shown.append(ev["title"])
        assert s.popup_preview()["ok"] and len(shown) == 1
    finally:
        s.shutdown()


def test_window_opens_inside_the_work_area():
    import sys
    if sys.platform != "win32":
        return
    from orbit_display.platform.windows.window_place import centered
    for work, scale in (((0, 0, 1920, 1020), 1.25), ((1920, 0, 3840, 1032), 1.0), ((-1366, 0, 0, 728), 1.0), ((0, 0, 3840, 2080), 2.0)):
        x, y, w, h = centered(work, scale)
        assert work[0] < x and work[1] < y and x + w < work[2] and y + h < work[3], (work, x, y, w, h)
