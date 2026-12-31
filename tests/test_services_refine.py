"""One test per bug found in the services: missed replies, sleep, schedule, tint, profiles, shortcuts."""

import json
import sys
import threading
import time
import types
from datetime import datetime

import pytest

from orbit_display.core.models import ColorLUT, UnsupportedFeatureError, ValidationError
from orbit_display.services import automation as automation_mod
from orbit_display.services import studio as studio_mod
from orbit_display.services.studio import Studio
from orbit_display.ui import shell as shell_mod
from orbit_display.ui.tray import Tray

NIGHT = datetime(2026, 1, 1, 23, 0)
EVENING = datetime(2026, 1, 1, 19, 0)


def deaf(studio, monkeypatch, *devices):
    """These monitors are asleep: every write is lost. Clear the set to wake them up."""
    asleep, real = set(devices), studio.ddc.write_many

    def write_many(dev, *a, **k):
        return (False, "no reply") if dev in asleep else real(dev, *a, **k)
    monkeypatch.setattr(studio.ddc, "write_many", write_many)
    return asleep


def silent_filter(studio, monkeypatch):
    """Real Acer SA242Y P1: the blue-light filter works but never says what it is set to."""
    real = studio.ddc.read_many

    def read_many(dev, codes, **k):
        out = real(dev, codes, **k)
        if dev == "DEMO1" and 0xE8 in out:
            out[0xE8] = studio.ddc._mute(dev, 0xE8)
        return out
    monkeypatch.setattr(studio.ddc, "read_many", read_many)


def wait_until(check, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def low_blue(studio):
    return next(c for c in studio.controls("acer", max_age=0)["controls"] if c["key"] == "low_blue_light")


# ---------------------------------------------------------------- brightness
def test_missed_reply_does_not_leave_a_software_dim(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    before = studio.get_lut("acer").to_dict()
    asleep = deaf(studio, monkeypatch, "DEMO1")
    ok, msg = studio.set_brightness("acer", 30)
    assert not ok and "did not answer" in msg
    assert studio.get_lut("acer").to_dict() == before
    asleep.clear()
    assert studio.set_brightness("acer", 90)[0]
    assert studio.get_brightness("acer")["brightness"] == 90 and studio.get_lut("acer").to_dict() == before


def test_dim_from_before_the_monitor_was_known_is_removed(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    studio.apply_comfort("acer", None, 4000)
    asleep = deaf(studio, monkeypatch, "DEMO1")
    mon = studio.get_monitor("acer")
    mon.capabilities_loaded = False             # just plugged in: Orbit doesn't know yet what it can do
    assert studio.set_brightness("acer", 30)[0] and studio.get_lut("acer").brightness == 30
    asleep.clear()
    assert studio.set_brightness("acer", 80)[0]
    assert studio.get_lut("acer").brightness == 100 and studio.get_lut("acer").color_temp_k == 4000


def test_failed_background_change_is_logged(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    deaf(studio, monkeypatch, "DEMO1")
    studio.set_brightness_async("acer", 20)
    assert studio.flush(5) and "did not answer" in studio.error_logs()[-1]["detail"]


# ---------------------------------------------------------------- schedule
def test_schedule_tries_again_until_the_monitor_answers(studio, monkeypatch):
    a = studio.automation
    studio.list_monitors(refresh=True)
    asleep = deaf(studio, monkeypatch, "DEMO1")
    first = a.evaluate_schedule(now=NIGHT)
    assert not first["sync"]["ok"] and not [e for e in a.osd_events(0) if e["source"] == "schedule"]
    studio.set_brightness("dell", 77)           # changed by hand meanwhile: a retry must leave it alone
    asleep.clear()
    again = a.evaluate_schedule(now=NIGHT)
    assert again["applied"] and [m["monitor_id"] for m in again["sync"]["monitors"]] == ["ACR0A4B-DEMO1"]
    assert studio.get_brightness("acer")["brightness"] == 35 and studio.get_brightness("dell")["brightness"] == 77
    assert not a.evaluate_schedule(now=NIGHT)["applied"]


def test_schedule_waits_while_monitors_wake_up(studio):
    a = studio.automation
    a._unsettled_until = time.monotonic() + 60
    a.update({"schedule": {"enabled": True}})
    time.sleep(0.3)
    assert a.running and a.status()["schedule_phase"] == ""
    a.recover(delay_sec=0, reason="power_resume")
    assert wait_until(lambda: a.status()["schedule_phase"])


def test_monitor_plugged_in_later_gets_the_current_phase(studio, monkeypatch):
    a, real = studio.automation, studio.platform.transport.enumerate
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: [r for r in real() if r["device_name"] != "DEMO1"])
    studio.list_monitors(refresh=True)
    a.evaluate_schedule(now=NIGHT)
    monkeypatch.setattr(studio.platform.transport, "enumerate", real)
    studio.list_monitors(refresh=True)
    assert a.evaluate_schedule(now=NIGHT)["applied"] and studio.get_brightness("acer")["brightness"] == 35


def test_night_may_begin_after_midnight(studio):
    a = studio.automation
    a.config["schedule"].update(evening_start="18:30", night_start="00:30")
    got = {t: a._schedule_now(datetime(2026, 1, 1, *t))[1] for t in ((19, 0), (0, 10), (1, 0), (6, 59), (7, 0), (18, 29))}
    assert got == {(19, 0): "evening", (0, 10): "evening", (1, 0): "night", (6, 59): "night", (7, 0): "day", (18, 29): "day"}
    a.config["schedule"].update(night_start="21:30")
    assert [a._schedule_now(datetime(2026, 1, 1, h, 0))[1] for h in (3, 12, 20, 22)] == ["night", "day", "evening", "night"]


def test_schedule_edits_apply_at_once(studio):
    a = studio.automation
    every = {p: {"brightness": 41} for p in ("day", "evening", "night")}
    a.update({"schedule": {"enabled": True, **every}})
    assert wait_until(lambda: studio.get_brightness("acer")["brightness"] == 41)
    a.update({"schedule": {p: {"brightness": 62} for p in every}})
    assert wait_until(lambda: studio.get_brightness("acer")["brightness"] == 62)


def test_editing_another_part_of_the_day_changes_nothing_now(studio):
    a = studio.automation
    a.evaluate_schedule()
    now = a.status()["schedule_phase"]
    other = next(p for p in ("day", "evening", "night") if p != now)
    a.update({"schedule": {other: {"brightness": 12}}})
    assert a.status()["schedule_phase"] == now


def test_game_closed_at_night_does_not_bring_back_the_evening(studio):
    a = studio.automation
    a.evaluate_schedule(now=EVENING)
    a.evaluate_app_rules("cs2.exe")
    a.evaluate_schedule(now=NIGHT)
    assert a.evaluate_app_rules("explorer.exe")["restored_previous"]
    assert studio.get_brightness("acer")["brightness"] == 55
    assert a.evaluate_schedule(now=NIGHT)["applied"] and studio.get_brightness("acer")["brightness"] == 35


# ---------------------------------------------------------------- after sleep
def test_brightness_set_by_hand_survives_sleep(studio):
    a = studio.automation
    studio.apply_profile("Night", "acer")
    studio.set_brightness("acer", 77)
    a.evaluate_schedule(now=NIGHT)
    studio.set_brightness("acer", 66)
    a.recover(delay_sec=0, reason="power_resume")
    assert not a.evaluate_schedule(now=NIGHT)["applied"]
    assert studio.get_brightness("acer")["brightness"] == 66 and a.active_profile == "Night"


def test_unknown_monitor_keeps_the_mode_windows_chose(studio):
    a = studio.automation
    studio.platform.display.set_mode("DEMO1", width=1280, height=720, refresh_rate=60)
    a.recover(delay_sec=0, reason="power_resume")
    assert studio.get_monitor("acer", refresh=True).width == 1280


def test_every_monitor_gets_its_mode_back(studio):
    for ref in ("acer", "lg"):
        studio.set_mode(ref, width=1920, height=1080, refresh_rate=60)
    for dev in ("DEMO1", "DEMO3"):
        studio.platform.display.set_mode(dev, width=1280, height=720, refresh_rate=60)
    out = studio.automation.recover(delay_sec=0, reason="power_resume")
    assert len(out["restored_modes"]) == 2
    assert all(studio.get_monitor(ref, refresh=True).width == 1920 for ref in ("acer", "lg"))


def test_display_change_forgets_the_old_monitor_list(studio, monkeypatch):
    studio.list_monitors(refresh=True)
    real = studio.platform.transport.enumerate
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: real()[:1])
    assert len(studio.list_monitors(fast=True)) == 4
    studio.automation._on_topology("display_change")
    assert len(studio.list_monitors(fast=True)) == 1


def test_tint_is_put_back_after_sleep(studio):
    studio.apply_comfort("acer", None, 4200)
    for reason in ("power_resume", "display_change"):
        studio.platform.display.s.luts.clear()  # what Windows does to the gamma ramp
        assert studio.automation.recover(delay_sec=0, reason=reason)["tint"] == ["ACR0A4B-DEMO1"]
        assert studio.get_lut("acer").color_temp_k == 4200


def test_tint_is_remembered_after_a_restart(tmp_path):
    s = Studio(demo=True, home=tmp_path)
    s.apply_comfort("dell", 3, 3900)
    s.shutdown(reset_tint=True)
    assert not s.platform.display.get_lut("DEMO2").enabled   # quitting turns it off on screen...
    s = Studio(demo=True, home=tmp_path)
    try:
        assert not s.get_lut("dell").enabled
        s.automation.resume()                                  # ...and the next start brings it back
        assert wait_until(lambda: s.get_lut("dell").enabled)
        lut = s.get_lut("dell")
        assert lut.color_temp_k == 3900 and lut.blue_light_filter == 45
    finally:
        s.shutdown()
    assert s.get_lut("dell").enabled                           # a restart leaves the screen as it is


def test_reset_tint_does_not_come_back(studio):
    studio.apply_comfort("dell", 3, 3900)
    studio.reset_lut("dell")
    assert studio.reapply_tint() == [] and not studio.get_lut("dell").enabled


def test_tint_follows_the_monitor_to_another_output(studio, monkeypatch):
    studio.apply_comfort("dell", 0, 3900)
    raw = studio.platform.transport.enumerate()
    raw[1]["device_name"], raw[2]["device_name"] = "DEMO3", "DEMO2"
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: raw)
    studio.reapply_tint()
    assert studio.platform.display.get_lut("DEMO3").color_temp_k == 3900
    assert not studio.platform.display.get_lut("DEMO2").enabled


def test_tint_follows_the_monitor_when_its_id_changes_with_the_port(studio, monkeypatch):
    real, out = studio.platform.transport.enumerate, []

    def plug(*devices):                                          # the same Dell on these outputs, with ids the way Windows builds them
        dell = next(r for r in real() if r["device_name"] == "DEMO2")
        out[:] = [{**dell, "device_name": d, "monitor_id": f"DELA1B2-{d}"} for d in devices]
        studio.platform.display.s.luts.clear()
        return studio.reapply_tint()
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: list(out))
    plug("DEMO2")
    studio.apply_comfort("DELA1B2-DEMO2", 0, 3900)
    assert plug("DEMO3") == ["DELA1B2-DEMO3"] and studio.get_lut("DELA1B2-DEMO3").color_temp_k == 3900
    studio.reset_lut("DELA1B2-DEMO3")
    assert plug("DEMO2") == []                                   # switched off since: the old one must not come back
    plug("DEMO2", "DEMO3")                                       # two monitors that claim the same serial number
    studio.apply_comfort("DELA1B2-DEMO2", 0, 3000)
    studio.apply_comfort("DELA1B2-DEMO3", 0, 5000)
    assert len(plug("DEMO2", "DEMO3")) == 2 and studio.get_lut("DELA1B2-DEMO2").color_temp_k == 3000
    assert plug("DEMO3") and studio.get_lut("DELA1B2-DEMO3").color_temp_k == 5000


def test_schedule_waits_for_the_remembered_tint(tmp_path, monkeypatch):
    s = Studio(demo=True, home=tmp_path)
    s.set_lut("acer", {"enabled": True, "contrast": 60, "gamma": 1.2})
    s.shutdown(reset_tint=True)
    s = Studio(demo=True, home=tmp_path)
    try:
        s.automation.config["schedule"]["enabled"] = True
        real = s.reapply_tint
        monkeypatch.setattr(s, "reapply_tint", lambda: time.sleep(0.6) or real())
        s.automation.resume()
        assert wait_until(lambda: s.automation.status()["schedule_phase"])
        lut = s.get_lut("acer")
        assert lut.enabled and lut.contrast == 60 and lut.gamma == 1.2
        assert wait_until(lambda: s.automation._modes)           # the resolution is still remembered right after the start
    finally:
        s.shutdown()


def test_no_tint_is_drawn_after_quitting(studio, monkeypatch):
    real = studio.platform.display.reset_lut
    drawn = []

    def reset(dev):                                              # the schedule arrives while the tints are being removed
        t = threading.Thread(target=lambda: drawn.append(studio.apply_comfort("acer", None, 3000)["ok"]))
        t.start()
        t.join(0.2)
        return real(dev)
    studio.apply_comfort("acer", None, 4200)
    monkeypatch.setattr(studio.platform.display, "reset_lut", reset)
    studio.shutdown(reset_tint=True)
    assert wait_until(lambda: drawn) and drawn == [False] and not studio.get_lut("acer").enabled


# ---------------------------------------------------------------- games and apps
def test_game_resolution_and_hdr_stay_with_the_game(studio):
    a, d = studio.automation, studio.platform.display
    d.set_mode("DEMO1", width=1280, height=720, refresh_rate=60)     # the game did this before its rule was applied
    d.set_hdr("DEMO1", True)
    studio.list_monitors(refresh=True)
    a.evaluate_app_rules("cs2.exe")
    d.set_mode("DEMO1", width=2560, height=1440, refresh_rate=170)   # and takes it back when it closes
    d.set_hdr("DEMO1", False)
    assert a.evaluate_app_rules("explorer.exe")["restored_previous"]
    mon = studio.get_monitor("acer", refresh=True)
    assert mon.width == 2560 and not mon.hdr_enabled


def test_native_max_rule_gives_the_resolution_back(studio):
    a = studio.automation
    a.config["app_rules"]["rules"] = [{"app": "game", "profile": "Native Max Refresh"}]
    studio.set_mode("acer", width=1920, height=1080, refresh_rate=60)
    a.evaluate_app_rules("game")
    assert studio.get_monitor("acer", refresh=True).width == 2560
    a.evaluate_app_rules("explorer.exe")
    assert studio.get_monitor("acer", refresh=True).width == 1920


def test_rule_with_a_deleted_look_is_no_rule(studio, monkeypatch):
    a = studio.automation
    studio.save_profile("My game", settings={"brightness": 90})
    a.config["app_rules"]["rules"] = [{"app": "game.exe", "profile": "My game"}, {"app": "cs2.exe", "profile": "Competitive"}]
    studio.apply_profile("my game", "acer")
    assert studio.profiles.delete("my game") and a.active_profile == ""
    snaps, real = [], studio.snapshot
    monkeypatch.setattr(studio, "snapshot", lambda *x: snaps.append(1) or real(*x))
    for _ in range(3):
        assert not a.evaluate_app_rules("game.exe")["switched"]
    assert not snaps and len(studio.error_logs()) == 1
    a.evaluate_app_rules("cs2.exe")
    assert a.evaluate_app_rules("game.exe")["restored_previous"]     # leaving another game still works


def test_look_deleted_while_its_game_runs(studio):
    a = studio.automation
    studio.save_profile("Mine", settings={"brightness": 90})
    a.config["app_rules"]["rules"] = [{"app": "game.exe", "profile": "Mine"}]
    studio.set_brightness("acer", 40)
    a.evaluate_app_rules("game.exe")
    studio.profiles.delete("Mine")
    assert a.evaluate_app_rules("explorer.exe")["restored_previous"] and studio.get_brightness("acer")["brightness"] == 40


def test_own_brightness_comes_back_on_the_laptop_and_in_hdr(studio, monkeypatch):
    a = studio.automation
    a.config["app_rules"]["rules"] = [{"app": "vlc", "profile": "Night"}]
    studio.set_hdr("acer", True)
    studio.set_brightness("acer", 70)
    a.evaluate_app_rules("vlc")
    assert studio.get_brightness("acer")["brightness"] == 30
    a.evaluate_app_rules("explorer.exe")
    assert studio.get_brightness("acer")["brightness"] == 70
    real = studio.platform.transport.enumerate
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: real()[3:])
    studio.list_monitors(refresh=True)
    a.evaluate_app_rules("vlc")
    assert studio.get_brightness()["brightness"] == 30
    a.evaluate_app_rules("explorer.exe")
    assert studio.get_brightness()["brightness"] == 65


def test_own_look_waits_for_an_unplugged_monitor(studio, monkeypatch):
    a = studio.automation
    studio.save_profile("G", settings={"brightness": 90}, crosshair={"enabled": True})
    a.config["app_rules"]["rules"] = [{"app": "game.exe", "profile": "G"}]
    studio.set_brightness("acer", 40)
    a.evaluate_app_rules("game.exe")
    assert studio.get_crosshair()["enabled"]
    real = studio.platform.transport.enumerate
    monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: real()[1:])   # the known list is still the old one
    assert not a.evaluate_app_rules("explorer.exe")["switched"] and not studio.get_crosshair()["enabled"]
    studio.set_crosshair({"enabled": True})
    a.evaluate_app_rules("explorer.exe")
    assert studio.get_crosshair()["enabled"]                         # switched on by the user: not touched again
    monkeypatch.setattr(studio.platform.transport, "enumerate", real)
    studio.list_monitors(refresh=True)
    assert a.evaluate_app_rules("explorer.exe")["restored_previous"] and studio.get_brightness("acer")["brightness"] == 40


# ---------------------------------------------------------------- looks
def test_look_dims_a_monitor_that_only_software_can_dim(studio, monkeypatch):
    def refuse(dev):
        raise UnsupportedFeatureError("DDC/CI is off")
    monkeypatch.setattr(studio.platform.transport, "session", refuse)
    monkeypatch.setattr(studio.platform.transport, "capabilities", lambda dev: "")
    studio.list_monitors(refresh=True)
    assert not studio.get_monitor("dell").ddc_supported
    studio.save_profile("Dim", settings={"brightness": 40}, lut={"enabled": False, "color_temp_k": 3000})
    assert studio.apply_profile("Dim", "dell")["applied"]["brightness"] == 40
    lut = studio.get_lut("dell")
    assert studio.get_brightness("dell")["brightness"] == 40 and lut.color_temp_k == 6500
    studio.apply_profile("Night", "dell")
    lut = studio.get_lut("dell")
    assert lut.brightness == 30 and lut.color_temp_k == 4000 and studio._undimmed(studio.get_monitor("dell"), lut) == 85


def test_input_is_not_part_of_a_look(studio):
    snap = studio.snapshot("acer")
    assert "0x60" not in snap["vcp"] and "0x10" in snap["vcp"]
    studio.set_control("acer", "input", 0x11)
    studio.restore_look({**snap, "vcp": {**snap["vcp"], "0x60": 0x0F}})     # a snapshot from an older version
    assert studio.get_vcp("acer", 0x60, use_cache=False).current == 0x11


def test_resolution_is_set_before_the_tint(studio, monkeypatch):
    studio.set_mode("acer", width=1920, height=1080, refresh_rate=60)
    order, d = [], studio.platform.display
    mode, lut = d.set_mode, d.apply_lut
    monkeypatch.setattr(d, "set_mode", lambda *a, **k: order.append("mode") or mode(*a, **k))
    monkeypatch.setattr(d, "apply_lut", lambda *a, **k: order.append("tint") or lut(*a, **k))
    assert studio.apply_profile("Native Max Refresh", "acer")["ok"] and order == ["mode", "tint"]


def test_only_one_built_in_look_changes_the_resolution(studio):
    studio.set_mode("acer", width=1920, height=1080, refresh_rate=60)
    (studio.profiles.dir / "Old.json").write_text(json.dumps(
        {"name": "Old", "settings": {"brightness": 40}, "display": {"width": 1280, "height": 720, "refresh_rate": 60}}), encoding="utf-8")
    assert studio.apply_profile("Old", "acer")["ok"] and studio.apply_profile("Competitive", "acer")["ok"]
    assert studio.get_monitor("acer", refresh=True).width == 1920
    studio.apply_profile("Native Max Refresh", "acer")
    assert studio.get_monitor("acer", refresh=True).width == 2560


def test_profile_names_in_other_alphabets(studio):
    names = ["রাত", "দিন", "কি", "কা", "夜", "ночь", "a/b", "a?b", "con", "My look", "My_look"]
    for i, n in enumerate(names):
        studio.save_profile(n, settings={"brightness": i})
    assert [studio.profiles.get(n).settings["brightness"] for n in names] == list(range(len(names)))
    studio.save_profile("রাত", settings={"brightness": 99})                    # the same name still replaces itself
    assert studio.profiles.get("রাত").settings["brightness"] == 99
    assert len(list(studio.profiles.dir.glob("*.json"))) == len(names)
    assert studio.profiles.delete("কা") and studio.profiles.get("কি")


def test_failed_profile_is_announced_as_failed(studio, monkeypatch):
    a = studio.automation
    monkeypatch.setattr(studio, "apply_profile", lambda *x, **k: {"ok": False})
    ev = a.trigger("apply_profile", {"profile": "Night"}, source="tray")["osd"]
    assert ev["title"] == "Profile not applied" and "Night" in ev["subtitle"]


def test_kvm_leaves_the_laptop_alone_if_the_monitor_did_not_switch(studio, monkeypatch):
    studio.set_brightness("internal", 70)
    asleep = deaf(studio, monkeypatch, "DEMO1")
    assert not studio.kvm_switch("acer", input_source="hdmi1", dim_internal_pct=20)["ok"]
    assert not studio.kvm_switch("internal", dim_internal_pct=20)["ok"]
    assert studio.get_brightness("internal")["brightness"] == 70
    asleep.clear()
    assert studio.kvm_switch("acer", input_source="hdmi1", dim_internal_pct=20)["ok"]
    assert studio.get_brightness("internal")["brightness"] == 20


# ---------------------------------------------------------------- eye comfort
def test_comfort_level_is_remembered(studio, monkeypatch):
    silent_filter(studio, monkeypatch)
    c = low_blue(studio)
    assert c["available"] and c["reported"] is False and c["value"] is None
    assert studio.apply_comfort("acer", 3)["method"] == "hardware"
    c = low_blue(studio)
    assert c["reported"] is False and c["value"] == 3
    assert studio.snapshot("acer")["vcp"]["0xE8"] == 3      # so a game can hand it back too
    asleep = deaf(studio, monkeypatch, "DEMO1")
    assert not studio.set_control("acer", "low_blue_light", 1)["ok"] and low_blue(studio)["value"] == 3
    asleep.clear()


def test_warmth_only_leaves_the_blue_light_level(studio):
    studio.apply_comfort("acer", 2, 6500)
    r = studio.apply_comfort("acer", None, 4000)
    assert r["ok"] and r["level"] == 2 and studio.get_lut("acer").color_temp_k == 4000
    assert studio.get_vcp("acer", 0xE8, use_cache=False).current == 2 and studio.get_lut("acer").blue_light_filter == 0
    studio.apply_comfort("dell", 3, 6500)                       # no hardware filter: the level is part of the tint
    r = studio.apply_comfort("dell", None, 4500)
    assert r["level"] == 3 and studio.get_lut("dell").blue_light_filter == 45 and studio.get_lut("dell").color_temp_k == 4500


# ---------------------------------------------------------------- engine and settings
def test_engine_runs_only_while_something_needs_it(studio):
    a = studio.automation
    a.update({"wake_recovery": {"restore_max_refresh": False}})
    assert not a.running and not a.resume()
    for block in ("schedule", "app_rules", "hotkeys"):
        assert a.update({block: {"enabled": True}})["running"]
        assert not a.update({block: {"enabled": False}})["running"]
    assert a.update({"wake_recovery": {"restore_max_refresh": True}})["running"]
    assert "enabled" not in a.update({"enabled": False})["config"] and a.running


def test_display_events_are_heard_without_the_engine(studio, monkeypatch):
    a, heard = studio.automation, []

    def loop(hotkeys, on_hotkey, on_topology, stop):
        heard.append((hotkeys, on_topology))
        stop.wait()
        return []
    monkeypatch.setattr(studio.platform.system, "run_event_loop", loop)
    a.update({"wake_recovery": {"restore_max_refresh": False}})
    a.resume()
    assert not a.running and wait_until(lambda: heard) and heard[-1][0] == []


def test_status_has_exactly_what_the_window_uses(studio):
    assert set(studio.automation.status()) == {
        "config", "defaults", "brightness_keys_supported", "brightness_keys_running", "running", "hotkeys_supported", "hotkeys_failed",
        "front_app", "active_profile", "schedule_phase"}


def test_old_settings_file_still_loads(tmp_path):
    (tmp_path / "automation.json").write_text(json.dumps({
        "enabled": False, "webhooks": {"enabled": True, "urls": ["http://127.0.0.1:9"]},
        "wake_recovery": {"enabled": True, "reapply_last_profile": True}, "app_rules": "broken",
        "schedule": {"enabled": True, "day_start": "06:15"},
        "hotkeys": {"bindings": [{"id": 1, "combo": "Ctrl+Alt+P", "action": "power_off"},
                                 {"id": 2, "combo": "G", "action": "crosshair_toggle", "enabled": True}]}}), encoding="utf-8")
    s = Studio(demo=True, home=tmp_path)
    try:
        c = s.automation.config
        assert "webhooks" not in c and "enabled" not in c and "reapply_last_profile" not in c["wake_recovery"]
        assert c["schedule"]["day_start"] == "06:15" and c["app_rules"]["rules"] and len(c["hotkeys"]["bindings"]) == 1
        assert not c["schedule"]["enabled"]                    # the old main switch was off, so nothing may start by itself
        assert s.automation.resume() and not s.error_logs()
        assert s.automation.update({"hotkeys": {"enabled": True}})["hotkeys_failed"] == ["G"]
    finally:
        s.shutdown()


def test_fixed_look_from_an_older_version_is_dropped(tmp_path):
    (tmp_path / "automation.json").write_text(json.dumps(
        {"enabled": True, "app_rules": {"enabled": True, "default_profile": "Native Max Refresh"}}), encoding="utf-8")
    s = Studio(demo=True, home=tmp_path)
    try:
        assert s.automation.config["app_rules"]["enabled"]
        s.set_mode("acer", width=1920, height=1080, refresh_rate=60)
        s.apply_comfort("acer", None, 4500)
        s.automation.evaluate_app_rules("cs2.exe")
        assert s.automation.evaluate_app_rules("explorer.exe").get("restored_previous")
        assert s.get_monitor("acer", refresh=True).width == 1920 and s.get_lut("acer").color_temp_k == 4500
    finally:
        s.shutdown()


def test_single_letter_shortcuts_are_refused(studio):
    a = studio.automation

    def bind(combo):
        a.update({"hotkeys": {"bindings": [{"id": 1, "combo": combo, "action": "crosshair_toggle", "params": {}, "enabled": True}]}})
    for bad in ("G", "Shift+G", "F13", "Space", "Ctrl", "Ctrl+Alt"):
        with pytest.raises(ValidationError):
            bind(bad)
    assert len(a.config["hotkeys"]["bindings"]) == 5
    for good in ("Ctrl+G", "Win+Shift+Up", "F9"):
        bind(good)
        assert a.config["hotkeys"]["bindings"][0]["combo"] == good
    assert automation_mod.ACTIONS == ("brightness_delta", "apply_profile", "crosshair_toggle")


# ---------------------------------------------------------------- report file
def test_report_file_has_no_addresses_and_no_user_folder(studio, monkeypatch, tmp_path):
    home = "C:\\Users\\Some One" if sys.platform == "win32" else "/home/some one"
    monkeypatch.setattr(studio_mod.Path, "home", classmethod(lambda cls: cls(home)))
    inside = home + ("\\" if sys.platform == "win32" else "/") + "file.tmp"
    studio._logger.error("[webhook] Webhook POST failed: http://ha.local:8123/api/webhook/SECRET1 | ha.local SECRET1")  # version 1.1.3
    studio.log_error("ui", "Failed at https://example.org/SECRET2?x", "http://127.0.0.1:8421/app.js:12")
    studio.log_error("automation", f"Not saved: {inside}", str(PermissionError(13, "Permission denied", inside)))
    studio.log_error("automation", "Other account", r"[Errno 2] 'C:\\Users\\OTHER~1\\x.json' and /home/other/x.json")
    data = json.loads(open(studio.export_logs(tmp_path / "report.json"), encoding="utf-8").read())
    text = json.dumps([data["errors"], data["log_tail"]])
    for private in ("SECRET", "Some One", "some one", "OTHER~1", "/home/other"):
        assert private not in text, private
    assert "file.tmp" in text and "app.js:12" in text and "webhook" not in data["log_tail"]


def test_report_file_never_starts_inside_a_line(studio, tmp_path):
    studio.log_path.write_text("x [webhook] ha.local/SECRET" + "3" * 32700 + "\nlast line, long enough to push the tag out of the tail\n", encoding="utf-8")
    tail = json.loads(open(studio.export_logs(tmp_path / "report.json"), encoding="utf-8").read())["log_tail"]
    assert "3333" not in tail and "last line" in tail


# ---------------------------------------------------------------- window and tray
def test_restart_now_forgets_the_flags_of_one_run(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["orbit", "--minimized", "--no-gpu", "--port", "9000", "--restarted"])
    assert shell_mod.relaunch_command()[-3:] == ["--port", "9000", "--restarted"]
    assert not {"--minimized", "--no-gpu"} & set(shell_mod.relaunch_command())


def test_taken_port_is_reported_unless_any_port_will_do(studio, monkeypatch):
    real = studio.start_api

    def start_api(host, port, **k):
        if port:
            raise OSError("in use")
        return real(host, port, **k)
    monkeypatch.setattr(studio, "start_api", start_api)
    with pytest.raises(shell_mod.PortTaken):
        shell_mod.Shell(studio, port=9000)
    assert shell_mod.Shell(studio, port=9000, any_port=True).status["running"]


class FakeOverlay:
    def __init__(self):
        self.drawn, self._cross = [], None

    def crosshair(self, cfg, rect):
        self.drawn.append((cfg["enabled"], rect))
        self._cross = object()

    def toast(self, *a):
        pass


def test_crosshair_moves_with_the_main_screen(studio, monkeypatch):
    sh = shell_mod.Shell(studio, port=0)
    sh.overlay = FakeOverlay()
    studio.set_crosshair({"enabled": True})
    t = threading.Thread(target=sh._watch, daemon=True)
    t.start()
    try:
        assert wait_until(lambda: sh.overlay.drawn)
        raw = studio.platform.transport.enumerate()
        raw[0]["rect"] = (0, 0, 1920, 1080)
        monkeypatch.setattr(studio.platform.transport, "enumerate", lambda fast=False: raw)
        studio.list_monitors(refresh=True)
        assert wait_until(lambda: sh.overlay.drawn[-1][1] == (0, 0, 1920, 1080)) and len(sh.overlay.drawn) == 2
    finally:
        sh._stop.set()
        t.join(2)


def test_deleted_profile_in_the_tray_is_reported(studio, monkeypatch):
    from orbit_display.ui import tray as tray_mod
    if tray_mod.pystray is None:
        return
    rows = {}

    class Item:
        def __init__(self, text, action=None, **_):
            rows[text] = action

    class Menu:
        SEPARATOR = None

        def __init__(self, *_):
            pass
    monkeypatch.setattr(tray_mod.pystray, "Menu", Menu)
    monkeypatch.setattr(tray_mod.pystray, "MenuItem", Item)
    studio.save_profile("Gone")
    Tray(studio, on_open=lambda: None, on_quit=lambda: None)._menu()
    studio.profiles.delete("Gone")
    rows["Gone"]()
    assert wait_until(lambda: any(e["title"] == "Profile not applied" for e in studio.automation.osd_events(0)))


def test_only_a_minimised_window_is_restored(studio, monkeypatch):
    sh = shell_mod.Shell(studio, port=0)
    calls = []

    class Window:
        def show(self):
            calls.append("show")

        def restore(self):
            calls.append("restore")
    sh.window = Window()
    monkeypatch.setattr(sh, "_keep_on_screen", lambda **k: None)
    monkeypatch.setattr(sh, "_minimised", lambda: False)
    sh.show()
    assert calls == ["show"]
    monkeypatch.setattr(sh, "_minimised", lambda: True)
    sh.show()
    assert calls == ["show", "show", "restore"]


def test_crashed_page_does_not_stop_the_watcher(studio, monkeypatch):
    if sys.platform != "win32":
        return
    from orbit_display.platform.windows import window_place
    sh, never, asked = shell_mod.Shell(studio, port=0), threading.Event(), []

    class Window:
        native = types.SimpleNamespace(Handle=types.SimpleNamespace(ToInt32=lambda: 0))

        def evaluate_js(self, _):
            asked.append(1)
            never.wait(10)
    sh.window, sh._page_ready = Window(), True
    monkeypatch.setattr(window_place, "on_screen", lambda hwnd: False)
    t0 = time.monotonic()
    for _ in range(3):
        sh._tell_page_if_away()
    assert time.monotonic() - t0 < 1.0 and wait_until(lambda: asked) and len(asked) == 1
    never.set()


# ---------------------------------------------------------------- Windows display module, without touching a screen
def win_display():
    from orbit_display.platform.windows._win32_display import WinDisplayController
    w = object.__new__(WinDisplayController)
    w._lock, w._lut_states, w._hdr_boost_cache = threading.RLock(), {}, {}
    w.cfg = {"sdr_white_level_nits": 200.0, "hdr_enabled": True, "hdr_supported": True, "wide_color_enforced": True}
    w.get_display_config_map = lambda: {w._norm("X"): w.cfg}
    w.is_night_light_enabled = lambda: True
    w.is_gdi_lut_modified = lambda dev: False
    w.get_default_icc_profile = lambda dev: "some.icm"
    w.get_win11_acm_registry_state = lambda dev: True
    w._dwm_sdr_boost = lambda handle, level: 0
    return w


def test_hdr_brightness_changed_in_windows_is_noticed(monkeypatch):
    if sys.platform != "win32":
        return
    w = win_display()
    assert w.set_hdr_sdr_brightness("X", 80, hmonitor=1)[0]
    assert w.get_hdr_sdr_brightness("X")["level_pct"] == 80       # Windows needs a moment
    real = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + 3.0)
    assert w.get_hdr_sdr_brightness("X")["level_pct"] == 30       # then Windows is right


def test_color_advice_is_plain_and_useful():
    if sys.platform != "win32":
        return
    w = win_display()
    w.cfg["hdr_enabled"] = False
    quiet = w.get_color_pipeline_health("m", "X")
    assert quiet.status == "healthy" and quiet.recommendations == []
    w._lut_states[w._norm("X")] = ColorLUT(enabled=True, color_temp_k=4000)
    h = w.get_color_pipeline_health("m", "X")
    assert h.status == "conflict"
    assert h.recommendations == ["Windows Night light and Orbit are both warming the screen. Turn one of them off."]
