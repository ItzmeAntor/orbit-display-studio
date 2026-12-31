import http.client
import json
import mimetypes
import socket
import struct
import sys
import time

import pytest

from orbit_display.api.server import ApiServer


def req(port, method, path, body=None, headers=None, raw_body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Host": f"127.0.0.1:{port}", **(headers or {})}
    data = raw_body
    if body is not None:
        data = json.dumps(body)
        h.setdefault("Content-Type", "application/json")
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw)
    except Exception:
        return r.status, raw


def test_basic_routes(api):
    _, _, port = api
    assert req(port, "GET", "/health")[1]["status"] == "ok"
    st, mons = req(port, "GET", "/api/v1/monitors")
    assert st == 200 and len(mons["monitors"]) == 4
    _, ctl = req(port, "GET", "/api/v1/monitors/acer/controls")
    assert any(c["key"] == "overdrive" for c in ctl["controls"])
    st, res = req(port, "POST", "/api/v1/monitors/acer/controls/low_blue_light", {"value": 2})
    assert st == 200 and res["ok"]
    st, res = req(port, "POST", "/api/v1/profiles/Creator%20sRGB/apply", {"monitor_id": "lg"})
    assert st == 200 and res["profile"] == "Creator sRGB"
    assert req(port, "GET", "/")[0] == 200


def test_removed_routes_are_gone(api):
    """Nothing in the app calls these, and some could write anywhere on the disk or to any register."""
    _, _, port = api
    for path in ("/docs", "/openapi.json", "/api/v1/vendors", "/api/v1/gpu", "/api/v1/server", "/api/v1/perf", "/api/v1/logs/api",
                 "/api/v1/safety", "/api/v1/monitors/acer/vcp", "/api/v1/monitors/acer/vcp/0x10", "/api/v1/monitors/acer/catalog",
                 "/api/v1/monitors/acer/snapshot", "/api/v1/integrations/stream-deck"):
        assert req(port, "GET", path)[0] == 404, path
    for path in ("/api/v1/profiles/Night/export", "/api/v1/automation/start", "/api/v1/automation/stop", "/api/v1/automation/action",
                 "/api/v1/automation/recover", "/api/v1/monitors/acer/vcp/0x10", "/api/v1/monitors/acer/save"):
        assert req(port, "POST", path, {"destination": "x", "value": 1})[0] == 404, path


def test_profiles_tell_which_one_is_in_use(api):
    _, _, port = api
    assert req(port, "GET", "/api/v1/profiles")[1]["active"] == ""
    assert req(port, "POST", "/api/v1/profiles/Night/apply", {"monitor_id": "acer"})[0] == 200
    assert req(port, "GET", "/api/v1/profiles")[1]["active"] == "Night"


def test_a_deleted_profile_is_not_in_use_any_more(api):
    _, _, port = api
    assert req(port, "POST", "/api/v1/profiles", {"name": "My evening", "settings": {"brightness": 40}})[0] == 200
    assert req(port, "POST", "/api/v1/profiles/My%20evening/apply", {"monitor_id": "acer"})[0] == 200
    assert req(port, "DELETE", "/api/v1/profiles/My%20evening")[1]["ok"]
    assert req(port, "GET", "/api/v1/profiles")[1]["active"] == ""


def test_import_takes_a_profile_but_never_a_file_name(api, tmp_path):
    studio, _, port = api
    path = studio.profiles.export("Night", tmp_path)
    assert req(port, "POST", "/api/v1/profiles/import", {"path": str(path)})[0] == 400
    assert req(port, "POST", "/api/v1/profiles/import", {"profile": str(path)})[0] == 400
    st, p = req(port, "POST", "/api/v1/profiles/import", {"profile": {"name": "Mine", "settings": {"brightness": 40}}})
    assert st == 200 and p["name"] == "Mine"


def test_error_export_always_goes_to_the_log_folder(api, tmp_path):
    studio, _, port = api
    st, r = req(port, "POST", "/api/v1/logs/errors/export", {"destination": str(tmp_path / "elsewhere.json")})
    assert st == 200 and r["path"].startswith(str(studio.logs_dir)) and not (tmp_path / "elsewhere.json").exists()


def test_failed_mode_change_leaves_no_countdown(api):
    studio, _, port = api
    mode = {"width": 1234, "height": 567, "refresh_rate": 60, "safety_timeout": 10}
    assert req(port, "POST", "/api/v1/monitors/acer/mode", mode)[0] == 400
    assert not studio.safety_status()["active"]
    st, r = req(port, "POST", "/api/v1/monitors/acer/mode", {**mode, "width": 1920, "height": 1080})
    assert st == 200 and r["ok"] and r["safety"]["status"] == "pending"
    assert req(port, "POST", "/api/v1/safety/revert", {"token": r["safety"]["token"]})[0] == 200


def test_a_refused_second_mode_keeps_the_first_countdown(api):
    _, _, port = api
    url, small = "/api/v1/monitors/acer/mode", {"width": 1920, "height": 1080, "refresh_rate": 60, "safety_timeout": 10}
    first = req(port, "POST", url, small)[1]["safety"]
    assert req(port, "POST", url, {**small, "width": 1234, "height": 567})[0] == 400
    assert req(port, "POST", "/api/v1/safety/confirm", {"token": first["token"]})[1]["status"] == "confirmed"


def test_a_second_mode_that_fails_late_still_goes_back(api, monkeypatch):
    """The driver may refuse a mode it said it supports. The first change was never kept, so it must still be undone."""
    studio, _, port = api
    url, small = "/api/v1/monitors/acer/mode", {"width": 1920, "height": 1080, "refresh_rate": 60, "safety_timeout": 10}
    assert req(port, "POST", url, small)[1]["ok"]
    display, real = studio.platform.display, studio.platform.display.set_mode
    monkeypatch.setattr(display, "set_mode", lambda dev, **kw: real(dev, **kw) if kw.get("test_only") else (False, "refused"))
    st, r = req(port, "POST", url, {**small, "refresh_rate": 144})
    assert st == 200 and not r["ok"] and studio.safety_status()["active"]


def test_errors(api):
    _, _, port = api
    assert req(port, "GET", "/api/v1/nope")[0] == 404
    assert req(port, "DELETE", "/api/v1/monitors")[0] == 405
    assert req(port, "POST", "/api/v1/profiles/Nope/apply", {})[0] == 404
    assert req(port, "POST", "/api/v1/monitors/acer/brightness", {"value": 999})[0] == 400
    assert req(port, "POST", "/api/v1/monitors/acer/reset", {"scope": "all"})[0] == 409
    assert req(port, "POST", "/api/v1/monitors/internal/controls/contrast", {"value": 1})[0] == 422


def test_security(api):
    studio, _, port = api
    assert req(port, "GET", "/health", headers={"Host": "evil.example"})[0] == 403
    assert req(port, "POST", "/api/v1/monitors/acer/brightness", {"value": 1}, headers={"Origin": "https://evil.example"})[0] == 403
    st, _ = req(port, "POST", "/api/v1/monitors/acer/brightness", raw_body="value=10",
                headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert st == 415
    assert req(port, "GET", "/../../etc/passwd")[0] == 404
    assert req(port, "GET", "/%2e%2e/%2e%2e/cli.py")[0] == 404
    studio.start_api("127.0.0.1", port, api_key="s3cret")
    assert req(port, "GET", "/api/v1/monitors")[0] == 401
    assert req(port, "GET", "/api/v1/monitors", headers={"X-API-Key": "s3cret"})[0] == 200
    assert req(port, "GET", "/health")[0] == 200


def test_warmth_can_change_without_touching_the_blue_light_level():
    import json
    import tempfile
    import urllib.request

    from orbit_display.services.studio import Studio
    s = Studio(demo=True, home=tempfile.mkdtemp())
    try:
        base = s.start_api("127.0.0.1", 0)["base_url"]
        mon = next(m for m in s.list_monitors() if not m.is_internal)
        for body in ({"level": 2, "color_temp_k": 5000}, {"level": None, "color_temp_k": 4000}):
            req = urllib.request.Request(f"{base}/api/v1/monitors/{mon.monitor_id}/comfort", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                assert json.loads(r.read())["ok"]
        assert next(c["value"] for c in s.controls(mon.monitor_id)["controls"] if c["key"] == "low_blue_light") == 2
        assert s.platform.display.get_lut(mon.device_name).color_temp_k == 4000
    finally:
        s.shutdown()


def test_scripts_are_javascript_whatever_windows_says(api, monkeypatch):
    """Some programs register .js as plain text, and a browser refuses to run that."""
    _, _, port = api
    monkeypatch.setattr(mimetypes, "guess_type", lambda *a, **k: ("text/plain", None))
    for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/styles.css", "text/css")):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", path)
        assert c.getresponse().getheader("Content-Type") == f"{kind}; charset=utf-8", path
        c.close()


def test_two_servers_never_share_a_port(api):
    studio, _, port = api
    other = ApiServer(studio)
    try:
        with pytest.raises(OSError):
            other.start("127.0.0.1", port)
    finally:
        other.stop()


def test_a_closed_page_is_not_a_problem_to_report(api, monkeypatch):
    studio, _, port = api
    real, done = studio.controls, []

    def slow(*a, **k):
        time.sleep(0.2)
        done.append(1)
        return real(*a, **k)
    monkeypatch.setattr(studio, "controls", slow)
    for _ in range(3):
        s = socket.create_connection(("127.0.0.1", port))
        s.sendall(f"GET /api/v1/monitors/acer/controls HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        time.sleep(0.1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
        s.close()  # drops the line at once
    end = time.monotonic() + 5
    while len(done) < 3 and time.monotonic() < end:
        time.sleep(0.02)
    time.sleep(0.3)
    assert (len(done), studio.error_logs()) == (3, [])
