"""Buttons must react at once, survive a flaky DDC/CI bus, and never claim success when nothing changed."""

import http.client
import json
import threading
import time

from orbit_display import cli
from orbit_display.services import automation as automation_mod
from orbit_display.services.studio import Studio

REG_MS = 0.03


def slow_bus(studio, monkeypatch, delay=REG_MS):
    """Make every register read take as long as on hardware."""
    from orbit_display.platform import demo
    real = demo._DemoSession.read

    def read(self, code):
        time.sleep(delay)
        return real(self, code)
    monkeypatch.setattr(demo._DemoSession, "read", read)


def test_button_press_does_not_wait_for_a_full_read(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    slow_bus(studio, monkeypatch)
    t = threading.Thread(target=lambda: studio.controls("acer", max_age=0))
    t0 = time.monotonic()
    t.start()
    time.sleep(REG_MS * 1.5)
    t1 = time.monotonic()
    assert studio.ddc.write("DEMO1", 0x12, 41)[0]
    pressed = time.monotonic() - t1
    t.join()
    assert pressed < REG_MS * 4 and pressed < (time.monotonic() - t0) / 3
    assert studio.ddc.stats["yields"] >= 1


def test_register_that_repeats_its_neighbour_is_not_believed(studio, monkeypatch):
    """Real Acer SA242Y P1: 0xE8 never answers and Windows returns the reply of the register read before it."""
    from orbit_display.platform import demo
    read, last = demo._DemoSession.read, {}

    def stale(self, code):
        if code != 0xE8:
            last["reply"] = read(self, code)
        return last.get("reply", (False, 0, 0, 0))
    monkeypatch.setattr(demo._DemoSession, "read", stale)
    for _ in range(3):
        items = {c["key"]: c for c in studio.controls("acer", max_age=0)["controls"]}
    low = items["low_blue_light"]
    assert low["available"] and low["value"] is None and low["reported"] is False
    assert items["contrast"]["value"] is not None and items["overdrive"]["value"] is not None
    for level in (1, 3, 1):
        res = studio.set_control("acer", "low_blue_light", level)
        assert res["ok"] and res["verified"] is None     # no false "did not change"
    items = {c["key"]: c for c in studio.controls("acer", max_age=0)["controls"]}
    assert items["low_blue_light"]["value"] == 1 and items["low_blue_light"]["reported"] is False


def test_a_system_proxy_does_not_get_between_orbit_and_itself(studio, monkeypatch):
    from orbit_display import cli
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # a proxy client that answers nothing
    monkeypatch.delenv("no_proxy", raising=False)
    port = studio.start_api("127.0.0.1", 0)["port"]
    monkeypatch.setattr(studio, "demo", False)  # a demo copy is never used
    remote = cli.find_remote("127.0.0.1", port, None)
    assert remote is not None and remote.call("GET", "/api/v1/about")["version"]


def test_button_press_with_firmware_checks_goes_first(studio, monkeypatch):
    studio.controls("acer")
    slow_bus(studio, monkeypatch)
    t = threading.Thread(target=lambda: studio.controls("acer", max_age=0))
    t.start()
    time.sleep(REG_MS * 1.5)
    t1 = time.monotonic()
    assert studio.set_control("acer", "low_blue_light", 3)["verified"]  # rule check + write + read back
    assert time.monotonic() - t1 < REG_MS * 10 and t.is_alive()
    t.join()


def test_read_never_returns_a_value_older_than_a_write(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    slow_bus(studio, monkeypatch)
    out = {}
    t = threading.Thread(target=lambda: out.update(studio.ddc.read_many("DEMO1", [0x12, 0x16, 0x18, 0x1A, 0x62], use_cache=False)))
    t.start()
    time.sleep(REG_MS * 1.5)
    studio.ddc.write("DEMO1", 0x12, 77)
    t.join()
    assert out[0x12].current == 77


def test_lost_reply_does_not_disable_a_control(studio, monkeypatch):
    from orbit_display.platform import demo
    studio.controls("acer")
    real, calls = demo._DemoSession.read, {"n": 0}

    def flaky(self, code):
        if code == 0xE8:
            calls["n"] += 1
            return False, 0, 0, 0
        return real(self, code)
    monkeypatch.setattr(demo._DemoSession, "read", flaky)

    def lbl():
        return next(c for c in studio.controls("acer", max_age=0)["controls"] if c["key"] == "low_blue_light")
    assert lbl()["available"] and lbl()["available"] and calls["n"] >= 4
    assert not lbl()["available"]  # still silent after several rounds: really gone


def test_recent_values_are_served_without_touching_the_bus(studio):
    studio.controls("acer")
    before = studio.ddc.stats["reads"]
    studio.controls("acer", max_age=600)
    assert studio.ddc.stats["reads"] - before <= 4  # only registers that never answered


def test_ignored_write_is_reported(studio, monkeypatch):
    from orbit_display.platform import demo
    monkeypatch.setattr(demo._DemoSession, "write", lambda self, c, v: True)  # monitor says OK and does nothing
    r = studio.set_control("acer", "low_blue_light", 3)
    assert r["ok"] is False and r["verified"] is False and r["actual"] == 0 and "kept its previous" in r["message"]
    assert studio.error_logs()


def test_real_write_is_verified_and_unknown_state_is_not_an_error(studio):
    r = studio.set_control("acer", "low_blue_light", 3)
    assert r["ok"] and r["verified"] is True and r["actual"] == 3
    studio.platform.transport.s.regs["DEMO1"][0xE8][0] = 255
    c = next(c for c in studio.controls("acer", max_age=0)["controls"] if c["key"] == "low_blue_light")
    assert c["available"] and c["reported"] is False and c["value"] == 3  # what Orbit set last is the best guess


def test_capabilities_are_not_probed_again_and_again(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    calls = []
    monkeypatch.setattr(studio.platform.transport, "capabilities", lambda d: calls.append(d) or "")
    for key, (ts, raw, parsed) in list(studio.ddc._caps.items()):
        studio.ddc._caps[key] = (ts - 3600, raw, parsed)
    assert all(m.ddc_supported for m in studio.list_monitors(refresh=True, fast=True) if not m.is_internal)
    assert not [c for c in calls if c != "DEMO4"]


def test_swapped_monitor_is_not_mistaken_for_the_old_one(studio, monkeypatch):
    studio.controls("acer")
    raw = studio.platform.transport.enumerate()
    raw[0].update(monitor_id="AOC1234-DEMO1", serial_number="NEW", manufacturer_code="AOC")
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: raw)
    seen = []
    real = studio.platform.transport.capabilities
    monkeypatch.setattr(studio.platform.transport, "capabilities", lambda d: seen.append(d) or real(d))
    studio.list_monitors(refresh=True)
    assert "DEMO1" in seen


def test_brightness_read_waits_for_queued_change(studio, monkeypatch):
    studio.set_brightness("acer", 10)
    real = studio.set_brightness

    def slow(*a, **k):
        time.sleep(0.15)
        return real(*a, **k)
    monkeypatch.setattr(studio, "set_brightness", slow)
    studio.set_brightness_async("acer", 88)
    assert studio.get_brightness("acer")["brightness"] == 88


def test_comfort_temperature_works_with_a_hardware_filter(studio):
    r = studio.apply_comfort("acer", 2, 4000)
    assert r["ok"] and r["method"] == "hardware" and studio.get_lut("acer").color_temp_k == 4000
    studio.apply_comfort("acer", 0, 6500)
    assert studio.get_lut("acer").color_temp_k == 6500


def test_failed_profile_is_not_reported_as_applied(studio, monkeypatch):
    studio.apply_profile("Cinema", "acer")
    monkeypatch.setattr(studio.ddc, "write_many", lambda *a, **k: (False, "bus error"))
    monkeypatch.setattr(studio.platform.display, "apply_lut", lambda *a, **k: (False, "lut failed"))
    r = studio.apply_profile("Night", "acer")
    assert r["ok"] is False and r["message"] and "low_blue_light" not in r["applied"]
    assert studio.automation.active_profile == "Cinema"


def test_leaving_a_game_brings_back_the_previous_look(studio):
    a = studio.automation
    studio.apply_profile("Night", "acer")
    studio.set_brightness("acer", 33)
    lut, vcp = studio.get_lut("acer").to_dict(), studio.snapshot("acer")["vcp"]
    assert a.evaluate_app_rules("cs2.exe")["profile"] == "Competitive"
    assert studio.snapshot("acer")["vcp"] != vcp
    r = a.evaluate_app_rules("explorer.exe")
    assert r["restored_previous"] and a.active_profile == "Night"
    assert studio.get_lut("acer").to_dict() == lut and studio.snapshot("acer")["vcp"] == vcp


def test_look_chosen_during_a_game_is_kept(studio):
    a = studio.automation
    a.evaluate_app_rules("cs2.exe")
    studio.apply_profile("Cinema", "acer")
    assert not a.evaluate_app_rules("explorer.exe")["switched"] and a.active_profile == "Cinema"


def test_explicit_fallback_profile_still_works(studio):
    a = studio.automation
    a.update({"app_rules": {"default_profile": "Reading"}})
    a.evaluate_app_rules("cs2.exe")
    assert a.evaluate_app_rules("explorer.exe")["profile"] == "Reading"


def test_wake_recovery_restores_the_mode_in_use(studio):
    studio.set_mode("acer", width=1920, height=1080, refresh_rate=60)
    studio.platform.display.set_mode("DEMO1", width=1280, height=720, refresh_rate=60)  # Windows falls back after sleep
    studio.automation.recover(delay_sec=0, reason="power_resume")
    m = studio.get_monitor("acer", refresh=True)
    assert (m.width, m.height, round(m.refresh_hz)) == (1920, 1080, 60)


def test_changing_resolution_is_not_undone(studio):
    a = studio.automation
    a.remember_modes(force=True)
    studio.platform.display.set_mode("DEMO1", width=1280, height=720, refresh_rate=60)  # e.g. in Windows Settings
    assert a.recover(delay_sec=0, reason="display_change")["skipped"]
    assert studio.get_monitor("acer", refresh=True).width == 1280


def test_automation_runs_exactly_while_something_needs_it(tmp_path):
    s = Studio(demo=True, home=tmp_path)
    s.automation.update({"schedule": {"enabled": True}, "wake_recovery": {"restore_max_refresh": False}})
    assert s.automation.running
    s.shutdown()
    s = Studio(demo=True, home=tmp_path)
    try:
        assert not s.automation.running and s.automation.resume()  # comes back by itself after a restart
        s.automation.update({"schedule": {"enabled": False}, "app_rules": {"enabled": False}, "hotkeys": {"enabled": False}})
        assert not s.automation.running and not s.automation.resume()
        s.automation.update({"wake_recovery": {"restore_max_refresh": True}})
        assert s.automation.running
    finally:
        s.shutdown()


def test_damaged_settings_are_restored_from_backup(tmp_path):
    s = Studio(demo=True, home=tmp_path)
    s.automation.update({"schedule": {"day_start": "05:55"}})
    s.update_settings({"performance": "low"})
    s.shutdown()
    for name in ("automation.json", "settings.json"):
        p = tmp_path / name
        p.write_text(p.read_text(encoding="utf-8")[:20], encoding="utf-8")
    s = Studio(demo=True, home=tmp_path)
    try:
        assert s.automation.config["schedule"]["day_start"] == "05:55" and s.settings.value("performance") == "low"
        assert len(s.error_logs()) == 2 and (tmp_path / "automation.json.damaged").exists()
    finally:
        s.shutdown()


def test_connection_survives_a_refused_request(api):
    _, _, port = api
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/api/v1/nope", body=json.dumps({"x": 1}), headers={"Content-Type": "application/json"})
    r = c.getresponse()
    r.read()
    assert r.status == 404
    c.request("GET", "/health")
    r = c.getresponse()
    assert r.status == 200 and json.loads(r.read())["status"] == "ok"


def test_second_launch_shows_the_running_window(api, monkeypatch):
    studio, _, port = api
    args = cli.build_parser().parse_args(["--port", str(port)])
    assert not cli._hand_over(args)  # a demo instance never takes over the real app
    monkeypatch.setattr(studio, "demo", False)
    assert not cli._hand_over(args)  # headless: nothing to show
    studio.runtime["shell"] = "native"
    assert cli._hand_over(args) and studio.show_requested.is_set()
    studio.runtime["shell"] = "headless"  # still starting: its window is there a moment later
    threading.Timer(0.4, studio.runtime.update, kwargs={"shell": "native"}).start()
    assert cli._hand_over(args, wait=5.0)
    assert automation_mod.PREVIOUS_LOOK
