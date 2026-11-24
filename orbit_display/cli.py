"""Command line: launch the app, run headless, or fire one-shot commands.

One-shot commands talk to an already running Orbit (GUI or --api-only) over its
local API when one is found, otherwise they drive the hardware directly.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any

from .services.paths import APP_NAME, PUBLISHER, VERSION

EXIT_OK, EXIT_ERR, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orbit-display", description=f"{APP_NAME} {VERSION} by {PUBLISHER} — universal monitor control.",
                                epilog="Examples:\n  orbit-display --brightness 70 --monitor all\n  orbit-display --brightness +10\n"
                                       "  orbit-display --apply-profile Night\n  orbit-display --set overdrive=1 --monitor acer\n"
                                       "  orbit-display --input hdmi2\n  orbit-display --api-only --port 8421 --api-key s3cret",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    run = p.add_argument_group("run modes")
    run.add_argument("--demo", action="store_true", help="use simulated monitors (no hardware needed)")
    run.add_argument("--api-only", action="store_true", help="run the REST API headless")
    run.add_argument("--browser", action="store_true", help="open the UI in the default browser instead of a native window")
    run.add_argument("--minimized", action="store_true", help="start hidden in the tray")
    run.add_argument("--host", default="127.0.0.1", help="API bind host (default 127.0.0.1)")
    run.add_argument("--port", type=int, default=8421, help="API port (default 8421)")
    run.add_argument("--api-key", default=None, help="require this X-API-Key for /api routes")
    run.add_argument("--smoke-test", action="store_true", help="verify UI + API and exit")
    gpu = run.add_mutually_exclusive_group()
    gpu.add_argument("--gpu", dest="gpu", action="store_const", const=True, default=None, help="force hardware acceleration on for this run")
    gpu.add_argument("--no-gpu", dest="gpu", action="store_const", const=False, help="software rendering for this run (old or problematic GPUs)")
    run.add_argument("--performance", choices=["auto", "high", "balanced", "low"], help="save the performance mode (auto adapts to your PC)")
    run.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)
    run.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION} by {PUBLISHER}")

    one = p.add_argument_group("one-shot commands")
    one.add_argument("--monitor", default="default", help="default | primary | internal | all | index | vendor (acer, dell…) | monitor id")
    one.add_argument("--list-monitors", action="store_true", help="print detected monitors")
    one.add_argument("--brightness", metavar="N|+N|-N", help="set or nudge brightness")
    one.add_argument("--apply-profile", metavar="NAME")
    one.add_argument("--list-profiles", action="store_true")
    one.add_argument("--input", metavar="SOURCE", help="hdmi1, hdmi2, dp1, dp2, usbc, vga or a hex code")
    one.add_argument("--hdr", choices=["on", "off", "toggle"])
    one.add_argument("--set", metavar="CONTROL=VALUE", action="append", help="brand-neutral control, e.g. overdrive=1, low_blue_light=3")
    one.add_argument("--controls", action="store_true", help="print controls with live values")
    one.add_argument("--vcp-get", metavar="CODE")
    one.add_argument("--vcp-set", metavar="CODE=VALUE")
    one.add_argument("--scan", action="store_true", help="scan VCP 0x00-0xFF")
    one.add_argument("--native-max", action="store_true", help="native resolution at the highest refresh rate")
    one.add_argument("--list-vendors", action="store_true")
    one.add_argument("--export-logs", nargs="?", const="", metavar="PATH")
    one.add_argument("--json", action="store_true", help="machine-readable output")
    one.add_argument("--no-remote", action="store_true", help="never forward to a running instance")
    return p


class Remote:
    def __init__(self, base: str, key: str | None) -> None:
        self.base, self.key = base, key

    def call(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.key:
            req.add_header("X-API-Key", self.key)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read())["error"]["message"]
            except Exception:
                msg = str(e)
            raise SystemExit(f"error: {msg}") from None


def find_remote(host: str, port: int, key: str | None) -> Remote | None:
    h = "127.0.0.1" if host in ("0.0.0.0", "") else host
    try:
        with urllib.request.urlopen(f"http://{h}:{port}/health", timeout=0.4) as r:
            if json.loads(r.read()).get("app") == APP_NAME:
                return Remote(f"http://{h}:{port}", key)
    except Exception:
        return None
    return None


def _print(obj: Any, as_json: bool) -> None:
    if as_json or not isinstance(obj, (str, list)):
        print(json.dumps(obj, indent=2, default=str))
    elif isinstance(obj, list):
        for line in obj:
            print(line)
    else:
        print(obj)


def _parse_pairs(items: list[str]) -> list[tuple[str, str]]:
    out = []
    for it in items:
        if "=" not in it:
            raise SystemExit(f"error: expected KEY=VALUE, got {it!r}")
        k, v = it.split("=", 1)
        out.append((k.strip(), v.strip()))
    return out


def run_oneshot(a: argparse.Namespace) -> int:
    from urllib.parse import quote

    remote = None if (a.no_remote or a.demo) else find_remote(a.host, a.port, a.api_key)
    studio = None

    def S() -> Any:
        nonlocal studio
        if studio is None:
            from .services.studio import Studio
            studio = Studio(demo=a.demo)
        return studio

    targets: list[str]
    if a.monitor == "all":
        mons = remote.call("GET", "/api/v1/monitors?fast=true")["monitors"] if remote else [m.to_dict() for m in S().list_monitors()]
        targets = [m["monitor_id"] for m in mons]
    else:
        targets = [a.monitor]
    m = quote(targets[0], safe="")
    try:
        if a.list_monitors:
            mons = remote.call("GET", "/api/v1/monitors")["monitors"] if remote else [x.to_dict() for x in S().list_monitors(refresh=True)]
            if a.json:
                _print(mons, True)
            else:
                for i, x in enumerate(mons):
                    print(f"[{i}] {x['friendly_name']:<28} {x['vendor_name']:<18} {x['width']}x{x['height']}@{round(x['refresh_hz'])}Hz  "
                          f"{'DDC/CI' if x['ddc_supported'] else ('built-in' if x['is_internal'] else 'software')}  id={x['monitor_id']}")
        if a.list_profiles:
            profs = remote.call("GET", "/api/v1/profiles")["profiles"] if remote else [p.to_dict() for p in S().profiles.list()]
            _print(profs if a.json else [f"{p['name']}{' (built-in)' if p['builtin'] else ''} — {p['description']}" for p in profs], a.json)
        if a.list_vendors:
            v = remote.call("GET", "/api/v1/vendors")["vendors"] if remote else S().vendor_list()
            _print(v if a.json else [f"{x['vendor_id']:<12} {x['name']:<22} PNP {','.join(x['pnp_codes']) or '—':<10} {x['source']}" for x in v], a.json)
        if a.brightness is not None:
            raw = a.brightness.strip()
            for tgt in targets:
                mm = quote(tgt, safe="")
                if raw[0] in "+-":
                    cur = remote.call("GET", f"/api/v1/monitors/{mm}/brightness")["brightness"] if remote else S().get_brightness(tgt)["brightness"]
                    val = max(0, min(100, int(cur) + int(raw)))
                else:
                    val = int(raw)
                res = remote.call("POST", f"/api/v1/monitors/{mm}/brightness", {"value": val}) if remote else dict(zip(("ok", "message"), S().set_brightness(tgt, val)))
                _print(res if a.json else f"{tgt}: {res['message']}", a.json)
        if a.apply_profile:
            body = {"monitor_id": "all" if a.monitor == "all" else a.monitor}
            res = remote.call("POST", f"/api/v1/profiles/{quote(a.apply_profile, safe='')}/apply", body) if remote else S().apply_profile(a.apply_profile, body["monitor_id"])
            _print(res, a.json or True)
        if a.input:
            res = remote.call("POST", f"/api/v1/monitors/{m}/kvm", {"input_source": a.input}) if remote else S().kvm_switch(targets[0], input_source=a.input)
            _print(res if a.json else f"{res['input_label']}: {res['ddc_message']}", a.json)
        if a.hdr:
            if a.hdr == "toggle":
                cur = remote.call("GET", f"/api/v1/monitors/{m}")["hdr_enabled"] if remote else S().get_monitor(targets[0]).hdr_enabled
                on = not cur
            else:
                on = a.hdr == "on"
            res = remote.call("POST", f"/api/v1/monitors/{m}/hdr", {"enabled": on}) if remote else dict(zip(("ok", "message"), S().set_hdr(targets[0], on)))
            _print(res if a.json else res["message"], a.json)
        for key, val in _parse_pairs(a.set or []):
            v: Any
            try:
                v = int(val, 0)
            except ValueError:
                v = val
            for tgt in targets:
                mm = quote(tgt, safe="")
                res = remote.call("POST", f"/api/v1/monitors/{mm}/controls/{key}", {"value": v}) if remote else S().set_control(tgt, key, v)
                _print(res if a.json else f"{tgt}: {key} → {val} ({res.get('message', '')})", a.json)
        if a.controls:
            res = remote.call("GET", f"/api/v1/monitors/{m}/controls") if remote else S().controls(targets[0])
            _print(res if a.json else [f"{c['key']:<20} {str(c['value']):<8} {c['code_hex']}  {'' if c['available'] else '(n/a)'}" for c in res["controls"]], a.json)
        if a.vcp_get:
            res = remote.call("GET", f"/api/v1/monitors/{m}/vcp/{quote(a.vcp_get)}") if remote else S().get_vcp(targets[0], a.vcp_get).to_dict()
            _print(res if a.json else f"{res['code_hex']} {res['name']}: {res['current']} / {res['maximum']} {res['label']}", a.json)
        if a.vcp_set:
            (code, val), = _parse_pairs([a.vcp_set])
            res = remote.call("POST", f"/api/v1/monitors/{m}/vcp/{quote(code)}", {"value": int(val, 0)}) if remote else dict(zip(("ok", "message"), S().set_vcp(targets[0], code, int(val, 0))))
            _print(res if a.json else res["message"], a.json)
        if a.scan:
            res = remote.call("GET", f"/api/v1/monitors/{m}/vcp") if remote else S().scan_vcp(targets[0]).to_dict()
            _print(res if a.json else [f"{r['code_hex']}  {r['name']:<34} {r['current']:>6} / {r['maximum']:<6} {r['label']}" for r in res["readings"]], a.json)
        if a.native_max:
            res = remote.call("POST", f"/api/v1/monitors/{m}/native-max") if remote else dict(zip(("ok", "message"), S().apply_native_max(targets[0])))
            _print(res if a.json else res["message"], a.json)
        if a.export_logs is not None:
            path = remote.call("POST", "/api/v1/logs/errors/export", {"destination": a.export_logs or None})["path"] if remote else S().export_logs(a.export_logs or None)
            print(path)
        return EXIT_OK
    except SystemExit:
        raise
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERR
    finally:
        if studio is not None:
            studio.shutdown()


ONESHOT = ("list_monitors", "list_profiles", "list_vendors", "brightness", "apply_profile", "input", "hdr", "set", "controls",
           "vcp_get", "vcp_set", "scan", "native_max", "export_logs")


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    a = build_parser().parse_args(argv)
    from .elevation import ensure_admin
    if any(getattr(a, k) not in (None, False) for k in ONESHOT):
        # Commands forwarded to a running (already elevated) Orbit need no second UAC prompt.
        remote = None if (a.no_remote or a.demo) else find_remote(a.host, a.port, a.api_key)
        if remote is None and not ensure_admin(raw, console=True):
            return EXIT_OK
        return run_oneshot(a)
    if not ensure_admin(raw, console=a.api_only or a.smoke_test):
        return EXIT_OK  # an elevated copy has taken over (or the user cancelled)

    from .services.studio import Studio
    studio = Studio(demo=a.demo)
    if a.performance:
        studio.update_settings({"performance": a.performance})
    if a.smoke_test:
        from .ui.shell import smoke_test
        try:
            res = smoke_test(studio)
            print(json.dumps(res, indent=2))
            return EXIT_OK if res["ok"] else EXIT_ERR
        finally:
            studio.shutdown()
    if a.api_only:
        st = studio.start_api(a.host, a.port, api_key=a.api_key)
        print(f"{APP_NAME} API on {st['base_url']}  ·  docs {st['docs_url']}  ·  UI {st['ui_url']}  (Ctrl+C to stop)")
        if a.host not in ("127.0.0.1", "localhost", "::1") and not a.api_key:
            print("warning: the API is reachable from your network without an API key. Pass --api-key.", file=sys.stderr)
        try:
            import threading
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            studio.shutdown()
        return EXIT_OK
    from .ui.shell import Shell
    return Shell(studio, host=a.host, port=a.port, api_key=a.api_key, restarted=a.restarted, gpu=a.gpu).run(minimized=a.minimized, browser=a.browser)


if __name__ == "__main__":
    sys.exit(main())
