import http.client
import json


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
    assert req(port, "GET", "/openapi.json")[1]["openapi"] == "3.0.3"
    assert req(port, "GET", "/")[0] == 200
    assert req(port, "GET", "/docs")[0] == 200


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
    assert req(port, "POST", "/api/v1/monitors/refresh", headers={"Origin": "https://evil.example"})[0] == 403
    st, _ = req(port, "POST", "/api/v1/monitors/acer/brightness", raw_body="value=10",
                headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert st == 415
    assert req(port, "GET", "/../../etc/passwd")[0] == 404
    assert req(port, "GET", "/%2e%2e/%2e%2e/cli.py")[0] == 404
    studio.start_api("127.0.0.1", port, api_key="s3cret")
    assert req(port, "GET", "/api/v1/monitors")[0] == 401
    assert req(port, "GET", "/api/v1/monitors", headers={"X-API-Key": "s3cret"})[0] == 200
    assert req(port, "GET", "/health")[0] == 200
