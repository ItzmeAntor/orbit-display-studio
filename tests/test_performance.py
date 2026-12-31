import os

import pytest

from orbit_display.core.models import UnsupportedFeatureError, ValidationError
from orbit_display.services.settings import Settings
from orbit_display.ui import shell


def test_settings_persist_and_validate(tmp_path):
    s = Settings(tmp_path / "settings.json")
    assert s.get()["performance"] == "auto" and s.get()["hardware_acceleration"] is True
    out = s.update({"performance": "low", "fps_limit": "30", "hardware_acceleration": False})
    assert out["performance"] == "low" and out["fps_limit"] == 30
    assert out["restart_required"] is True  # GPU change only applies after a restart
    again = Settings(tmp_path / "settings.json")
    assert again.get()["performance"] == "low" and again.get()["restart_required"] is False
    for bad in ({"performance": "ultra"}, {"fps_limit": 144}, {"hardware_acceleration": "yes"}, {"nope": 1}):
        with pytest.raises(ValidationError):
            s.update(bad)


def test_corrupt_settings_file_falls_back(tmp_path):
    (tmp_path / "settings.json").write_text("{broken", encoding="utf-8")
    assert Settings(tmp_path / "settings.json").get()["performance"] == "auto"


def test_gpu_environment_flags(monkeypatch):
    for var in ("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "WEBKIT_DISABLE_COMPOSITING_MODE", "QTWEBENGINE_CHROMIUM_FLAGS", "LIBGL_ALWAYS_SOFTWARE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(shell.sys, "platform", "win32")
    assert "software" in shell.apply_gpu_environment(False)
    assert "--disable-gpu" in os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    monkeypatch.delenv("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS")
    shell.apply_gpu_environment(True)
    assert "--disable-gpu" not in os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    monkeypatch.setattr(shell.sys, "platform", "linux")
    shell.apply_gpu_environment(False)
    assert os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] == "1" and "--disable-gpu" in os.environ["QTWEBENGINE_CHROMIUM_FLAGS"]


def test_settings_api_and_restart_guard(api):
    from tests.test_api import req
    studio, _, port = api
    st, body = req(port, "GET", "/api/v1/settings")
    assert st == 200 and body["performance"] == "auto" and "runtime" in body
    st, body = req(port, "POST", "/api/v1/settings", {"performance": "balanced", "animations": "off"})
    assert st == 200 and body["performance"] == "balanced" and body["animations"] == "off"
    assert req(port, "POST", "/api/v1/settings", {"performance": "turbo"})[0] == 400
    assert req(port, "POST", "/api/v1/app/restart")[0] == 422  # headless: no window to restart
    studio.runtime["restart_supported"] = True
    assert req(port, "POST", "/api/v1/app/restart")[0] == 200 and studio.restart_requested.is_set()


def test_relaunch_command_marks_restart(monkeypatch):
    monkeypatch.setattr(shell.sys, "argv", ["orbit", "--demo", "--minimized", "--no-gpu"])
    cmd = shell.relaunch_command()
    assert "--minimized" not in cmd and "--no-gpu" not in cmd  # they were meant for that one start
    assert cmd[-1] == "--restarted" and "--demo" in cmd
    with pytest.raises(UnsupportedFeatureError):
        raise UnsupportedFeatureError("sanity")
