import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from orbit_display import cli
from orbit_display.platform.demo import DemoDisplay
from orbit_display.services.studio import Studio

ROOT = Path(__file__).resolve().parent.parent


def test_cli_list(capsys):
    assert cli.main(["--demo", "--list-monitors", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {m["vendor_id"] for m in data} == {"acer", "dell", "lg", "internal"}


def test_cli_set_and_relative(capsys):
    assert cli.main(["--demo", "--set", "overdrive=2", "--monitor", "acer"]) == 0
    assert cli.main(["--demo", "--brightness", "+10", "--monitor", "all"]) == 0
    assert "Brightness" in capsys.readouterr().out


def test_cli_error_exit():
    assert cli.main(["--demo", "--set", "overdrive=1", "--monitor", "dell"]) == 1
    assert cli.main(["--demo", "--brightness", "bright", "--monitor", "acer"]) == 1
    assert cli.main(["--demo", "--input", "scart", "--monitor", "acer"]) == 1


def test_cli_output_can_go_to_a_file_with_a_western_code_page(tmp_path):
    s = Studio(demo=True, home=tmp_path)
    s.save_profile("\u09b0\u09be\u09a4")
    s.shutdown()
    env = {**os.environ, "ORBIT_DISPLAY_HOME": str(tmp_path), "ORBIT_NO_ELEVATE": "1", "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    for args, count in ((["--set", "overdrive=1", "--set", "low_blue_light=2", "--monitor", "acer"], 2), (["--list-profiles"], 5)):
        r = subprocess.run([sys.executable, "-m", "orbit_display", "--demo", *args], cwd=ROOT, env=env, capture_output=True, timeout=30)
        assert r.returncode == 0 and len(r.stdout.splitlines()) >= count, r


def test_cli_hdr_reaches_every_screen(monkeypatch):
    calls = []
    real = DemoDisplay.set_hdr

    def set_hdr(self, device_name, enabled):
        calls.append(device_name)
        return real(self, device_name, enabled)
    monkeypatch.setattr(DemoDisplay, "set_hdr", set_hdr)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = cli.main(["--demo", "--hdr", "on", "--monitor", "all"])
    assert len(set(calls)) == 4  # one without HDR does not stop the others, but it is reported
    assert rc == 1 and "does not support HDR" in err.getvalue()
    assert cli.main(["--demo", "--hdr", "on", "--monitor", "acer"]) == 0


def test_cli_input_needs_one_screen():
    with pytest.raises(SystemExit):
        cli.main(["--demo", "--input", "hdmi2", "--monitor", "all"])


def test_cli_without_screens_says_so(monkeypatch):
    monkeypatch.setattr(Studio, "list_monitors", lambda self, **k: [])
    with pytest.raises(SystemExit):
        cli.main(["--demo", "--brightness", "50", "--monitor", "all"])


def test_commands_never_go_to_a_demo_copy(api, monkeypatch):
    studio, _, port = api
    assert cli.find_remote("127.0.0.1", port, None) is None
    monkeypatch.setattr(studio, "demo", False)
    assert cli.find_remote("127.0.0.1", port, None) is not None


def test_a_copy_started_at_the_same_moment_hands_over(monkeypatch):
    """Both looked for a running Orbit before either was listening. The slower one finds the port taken."""
    from orbit_display.services import studio as studio_mod
    from orbit_display.ui import shell
    built, closed, answers = [], [], iter([False, True, False, False])

    class FakeStudio:
        def __init__(self, demo=False):
            pass

        def shutdown(self):
            closed.append(1)

    class FakeShell:
        def __init__(self, studio, *, any_port=False, **kw):
            built.append(any_port)
            if not any_port:
                raise shell.PortTaken("busy")

        def run(self, **kw):
            return 7
    monkeypatch.setattr(studio_mod, "Studio", FakeStudio)
    monkeypatch.setattr(shell, "Shell", FakeShell)
    monkeypatch.setattr(cli, "_hand_over", lambda a, wait=0.0: next(answers))
    assert cli.main(["--port", "1"]) == 0 and built == [False] and closed == [1]
    assert cli.main(["--port", "1"]) == 7 and built == [False, False, True]  # another program has the port


def test_api_only_says_when_the_port_is_taken(api, tmp_path):
    env = {**os.environ, "ORBIT_DISPLAY_HOME": str(tmp_path / "second"), "ORBIT_NO_ELEVATE": "1"}
    r = subprocess.run([sys.executable, "-m", "orbit_display", "--demo", "--api-only", "--port", str(api[2])],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
    assert r.returncode == 1 and "can't use port" in r.stderr and "Traceback" not in r.stderr


def test_unticking_the_sign_in_option_removes_the_task():
    lines = (ROOT / "packaging/windows/installer.iss").read_text(encoding="utf-8").splitlines()
    run = lines[lines.index("[Run]"):lines.index("[UninstallRun]")]
    assert any("/Delete" in x and "Orbit Display Studio" in x and x.endswith("Tasks: not autostart") for x in run)


def test_shortcuts_never_take_a_typing_key_away():
    if sys.platform != "win32":
        return
    from orbit_display.platform.windows import parse_hotkey
    for combo in ("G", "7", "Shift+G", "Enter", "", "Ctrl", "Ctrl+Nope"):
        assert parse_hotkey(combo) is None, combo
    for combo in ("Ctrl+Alt+C", "Alt+G", "Win+Up", "Ctrl+Shift+7", "F5", "Shift+F12"):
        assert parse_hotkey(combo) is not None, combo


def test_ddcutil_parsing(monkeypatch):
    from orbit_display.platform import linux
    outs = {"10": "VCP 10 C 42 100", "14": "VCP 14 SNC x05", "e7": "VCP e7 ERR"}
    monkeypatch.setattr(linux, "_run", lambda args, timeout=6.0: (0, outs.get(args[4], "")))
    s = linux._DdcutilSession(4)
    assert s.read(0x10) == (True, 42, 100, 1)
    assert s.read(0x14)[:2] == (True, 5)
    assert s.read(0xE7)[0] is False


def test_xrandr_parsing(monkeypatch):
    from orbit_display.platform import linux
    out = ("Screen 0: minimum 8 x 8\nDP-1 connected primary 2560x1440+0+0 (normal) 600mm x 340mm\n"
           "   2560x1440     59.95 + 143.97*  \n   1920x1080     60.00    144.00  \nHDMI-1 disconnected\n")
    monkeypatch.setattr(linux, "_run", lambda args, timeout=6.0: (0, out))
    d = linux.LinuxDisplay()
    d.has_xrandr = True
    assert d.current_mode("DP-1").refresh_rate == 144
    assert len(d.list_modes("DP-1")) == 4
