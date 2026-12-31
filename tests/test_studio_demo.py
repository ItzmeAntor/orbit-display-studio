import time
from datetime import datetime

import pytest

from orbit_display.core.models import ConfirmationRequiredError, UnsupportedFeatureError, ValidationError


def test_monitors(studio):
    mons = studio.list_monitors(refresh=True)
    assert [m.vendor_id for m in mons] == ["acer", "dell", "lg", "internal"]
    assert studio.get_monitor("internal").is_internal
    assert studio.get_monitor("default").vendor_id == "acer"
    assert studio.get_monitor("Dell").vendor_id == "dell"


def test_acer_guarded_overdrive(studio):
    res = studio.set_control("acer", "overdrive", 2)
    assert res["ok"] and res["sequenced"]
    assert [s["code_hex"] for s in res["steps"]] == ["0xE6", "0xE7", "0xE6"]
    assert studio.get_vcp("acer", 0xE7, use_cache=False).current == 2
    assert studio.get_vcp("acer", 0xE6, use_cache=False).current == 1


def test_lg_vendor_input(studio):
    r = studio.kvm_switch("lg", input_source="dp1")
    assert r["ok"] and studio.get_vcp("lg", 0xF4, use_cache=False).current == 0xD0


def test_unmapped_control(studio):
    with pytest.raises(UnsupportedFeatureError):
        studio.set_control("dell", "overdrive", 1)
    with pytest.raises(UnsupportedFeatureError):
        studio.set_control("internal", "contrast", 40)


def test_power_needs_confirm(studio):
    with pytest.raises(ConfirmationRequiredError):
        studio.set_control("acer", "power", 4)


def test_brightness_paths(studio):
    assert studio.set_brightness("acer", 33)[0] and studio.get_brightness("acer")["brightness"] == 33
    assert studio.set_brightness("internal", 44)[0] and studio.get_brightness("internal")["method"] == "demo-backlight"
    studio.set_hdr("dell", True)
    assert studio.get_brightness("dell")["method"] == "hdr_sdr_white"
    with pytest.raises(ValidationError):
        studio.set_brightness("acer", 101)
    assert studio.sync_brightness(60, {"DELA1B2-DEMO2": -10})["ok"]


def test_async_writer_coalesces(studio):
    for v in range(10, 60):
        studio.set_brightness_async("acer", v)
    assert studio.flush(5)
    assert studio.get_brightness("acer")["brightness"] == 59


def test_profile_software_fallback(studio):
    res = studio.apply_profile("Night", "dell")
    assert res["applied"]["low_blue_light"] == "4 (software)"
    assert studio.get_lut("dell").blue_light_filter == 60
    assert len(studio.apply_profile("Competitive", "all")["monitors"]) == 4


def test_profile_capture_roundtrip(studio, tmp_path):
    p = studio.save_profile("Mine", monitor="acer", capture=True)
    assert p.settings["overdrive"] == 1 and "input" not in p.settings
    assert p.display == {} and studio.save_profile("Sneaky", display={"width": 1280, "height": 720}).display == {}
    path = studio.profiles.export("Mine", tmp_path)
    studio.profiles.delete("Mine")
    assert studio.profiles.import_(path).name == "Mine"
    with pytest.raises(ValidationError):
        studio.profiles.delete("Night")


def test_safety_auto_revert(studio):
    tok = studio.begin_safety("acer", timeout_sec=0.3)["token"]
    studio.set_mode("acer", width=1920, height=1080, refresh_rate=144)
    time.sleep(0.9)
    assert studio.safety_status(tok)["status"] == "reverted"
    assert studio.get_monitor("acer", refresh=True).width == 2560


def test_safety_confirm(studio):
    tok = studio.begin_safety("acer", timeout_sec=5)["token"]
    assert studio.confirm_safety(tok)["status"] == "confirmed"


def test_second_change_replaces_the_first_countdown(studio):
    first = studio.begin_safety("acer", timeout_sec=0.6)["token"]
    studio.set_mode("acer", width=2560, height=1440, refresh_rate=60)
    second = studio.begin_safety("acer", timeout_sec=5)["token"]
    studio.set_mode("acer", width=2560, height=1440, refresh_rate=144)
    assert studio.safety_status(first)["status"] == "replaced"
    assert studio.confirm_safety(second)["status"] == "confirmed"
    time.sleep(0.8)
    assert studio.get_monitor("acer", refresh=True).refresh_hz == 144
    studio.revert_safety(second)                              # back to where the first change began
    assert studio.get_monitor("acer", refresh=True).refresh_hz == 170


def test_countdowns_of_two_monitors_do_not_mix(studio):
    first = studio.begin_safety("acer", timeout_sec=5)["token"]
    studio.begin_safety("dell", timeout_sec=5)
    assert studio.confirm_safety(first)["status"] == "confirmed"


def test_reset_scopes(studio):
    with pytest.raises(ConfirmationRequiredError):
        studio.reset_defaults("acer", scope="all")
    assert "gaming_defaults" in studio.reset_defaults("acer", scope="gaming")["actions"]


def test_raw_register_tools_are_gone(studio):
    for name in ("scan_vcp", "set_vcp", "catalog", "check_conflicts", "vendor_save", "gpu_info", "perf", "api_logs"):
        assert not hasattr(studio, name)
    assert studio.set_control("acer", "black_equalizer", 9)["ok"]  # firmware rules are still checked on every write


def test_crosshair_validation(studio):
    assert studio.set_crosshair({"enabled": True, "size": 999})["size"] == 128
    with pytest.raises(ValidationError):
        studio.set_crosshair({"color": "red"})


def test_automation(studio):
    a = studio.automation
    r = a.evaluate_app_rules("cs2.exe")
    assert r["switched"] and r["profile"] == "Competitive"
    assert a.evaluate_app_rules("explorer.exe")["restored_previous"]
    s = a.evaluate_schedule(force=True, now=datetime(2026, 1, 1, 23, 0))
    assert s["phase"] == "night" and s["applied"]
    assert a.trigger("brightness_delta", {"delta": -5})["ok"]
    for action in ("explode", "power_off", "kvm_switch"):
        with pytest.raises(ValidationError):
            a.trigger(action)
    assert a.osd_events(0)
