import json

from orbit_display import cli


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
