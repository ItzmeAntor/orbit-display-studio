"""Command line: launch the app, run it without a window, or fire one-shot commands.

One-shot commands talk to an already running Orbit (GUI or --api-only) over its
local API when one is found, otherwise they drive the hardware directly.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from .core.models import ValidationError
from .services.paths import APP_NAME, PUBLISHER, VERSION

EXIT_OK, EXIT_ERR = 0, 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orbit-display", description=f"{APP_NAME} {VERSION} by {PUBLISHER} — universal monitor control.",
                                epilog="Examples:\n  orbit-display --brightness 70 --monitor all\n  orbit-display --brightness +10\n"
                                       "  orbit-display --apply-profile Night\n  orbit-display --set overdrive=1 --monitor acer\n"
                                       "  orbit-display --input hdmi2\n  orbit-display --api-only --port 8421 --api-key s3cret",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    run = p.add_argument_group("run modes")
    run.add_argument("--demo", action="store_true", help="use simulated monitors (no hardware needed)")
    run.add_argument("--api-only", action="store_true", help="run without a window or tray icon")
    run.add_argument("--browser", action="store_true", help="open the UI in the default browser instead of a native window")
    run.add_argument("--minimized", action="store_true", help="start hidden in the tray")
    run.add_argument("--host", default="127.0.0.1", help="address Orbit listens on (default 127.0.0.1, this PC only)")
    run.add_argument("--port", type=int, default=8421, help="port Orbit listens on (default 8421)")
    run.add_argument("--api-key", default=None, help="only accept requests that carry this key")
    run.add_argument("--smoke-test", action="store_true", help="check that Orbit starts, then exit")
    gpu = run.add_mutually_exclusive_group()
    gpu.add_argument("--gpu", dest="gpu", action="store_const", const=True, default=None, help="turn 3D acceleration on for this run")
    gpu.add_argument("--no-gpu", dest="gpu", action="store_const", const=False, help="turn 3D acceleration off for this run (if the window stays black)")
    run.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)
    run.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION} by {PUBLISHER}")

    one = p.add_argument_group("one-shot commands")
    one.add_argument("--monitor", default="default", help="default | primary | internal | all | index | vendor (acer, dell…) | monitor id")
    one.add_argument("--list-monitors", action="store_true", help="print detected monitors")
    one.add_argument("--brightness", metavar="N|+N|-N", help="set or nudge brightness")
    one.add_argument("--apply-profile", metavar="NAME")
    one.add_argument("--list-profiles", action="store_true")
    one.add_argument("--input", metavar="SOURCE", help="hdmi1, hdmi2, dp1, dp2, usbc or vga")
    one.add_argument("--hdr", choices=["on", "off", "toggle"])
    one.add_argument("--set", metavar="CONTROL=VALUE", action="append", help="change a setting, e.g. overdrive=1 or low_blue_light=3")
    one.add_argument("--json", action="store_true", help="machine-readable output")
    one.add_argument("--no-remote", action="store_true", help="do not pass the command to an Orbit that is already open")
    return p


# Orbit talks to its own running copy. A system proxy or VPN client must never get in between.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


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
            with _direct(req, timeout=15) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read())["error"]["message"]
            except Exception:
                msg = str(e)
            raise SystemExit(f"error: {msg}") from None


def find_remote(host: str, port: int, key: str | None) -> Remote | None:
    """The Orbit that is already open, if any. A demo copy does not count: its monitors are not real."""
    h = "127.0.0.1" if host in ("0.0.0.0", "") else host
    try:
        with _direct(f"http://{h}:{port}/health", timeout=0.4) as r:
            d = json.loads(r.read())
            if d.get("app") == APP_NAME and not d.get("demo"):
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

    code = EXIT_OK
    try:
        targets = [a.monitor]
        if a.monitor == "all":
            mons = remote.call("GET", "/api/v1/monitors?fast=true")["monitors"] if remote else [m.to_dict() for m in S().list_monitors()]
            targets = [m["monitor_id"] for m in mons]
        if not targets:
            raise SystemExit("error: No screens found")
        if a.input and len(targets) > 1:
            raise SystemExit("error: --input works on one screen at a time. Name it, for example --monitor acer")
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
        if a.brightness is not None:
            raw = a.brightness.strip()
            try:
                step = int(raw)
            except ValueError:
                raise ValidationError(f"Brightness must be a number like 70, +10 or -10 (got {a.brightness!r})") from None
            for tgt in targets:
                mm = quote(tgt, safe="")
                if raw[0] in "+-":
                    cur = remote.call("GET", f"/api/v1/monitors/{mm}/brightness")["brightness"] if remote else S().get_brightness(tgt)["brightness"]
                    val = max(0, min(100, int(cur) + step))
                else:
                    val = step
                res = remote.call("POST", f"/api/v1/monitors/{mm}/brightness", {"value": val}) if remote else dict(zip(("ok", "message"), S().set_brightness(tgt, val)))
                _print(res if a.json else f"{tgt}: {res['message']}", a.json)
        if a.apply_profile:
            body = {"monitor_id": "all" if a.monitor == "all" else a.monitor}
            res = remote.call("POST", f"/api/v1/profiles/{quote(a.apply_profile, safe='')}/apply", body) if remote else S().apply_profile(a.apply_profile, body["monitor_id"])
            _print(res, True)
        if a.input:
            res = remote.call("POST", f"/api/v1/monitors/{quote(targets[0], safe='')}/kvm", {"input_source": a.input}) if remote else S().kvm_switch(targets[0], input_source=a.input)
            _print(res if a.json else f"{res['input_label']}: {res['ddc_message']}", a.json)
        if a.hdr:
            for tgt in targets:
                mm = quote(tgt, safe="")
                try:
                    if a.hdr == "toggle":
                        on = not (remote.call("GET", f"/api/v1/monitors/{mm}")["hdr_enabled"] if remote else S().get_monitor(tgt).hdr_enabled)
                    else:
                        on = a.hdr == "on"
                    res = remote.call("POST", f"/api/v1/monitors/{mm}/hdr", {"enabled": on}) if remote else dict(zip(("ok", "message"), S().set_hdr(tgt, on)))
                    _print(res if a.json else f"{tgt}: {res['message']}", a.json)
                except (Exception, SystemExit) as exc:  # a screen without HDR must not stop the others
                    print(f"error: {tgt}: {str(exc).removeprefix('error: ')}", file=sys.stderr)
                    code = EXIT_ERR
        for key, val in _parse_pairs(a.set or []):
            v: Any
            try:
                v = int(val, 0)
            except ValueError:
                v = val
            for tgt in targets:
                mm = quote(tgt, safe="")
                res = remote.call("POST", f"/api/v1/monitors/{mm}/controls/{key}", {"value": v}) if remote else S().set_control(tgt, key, v)
                _print(res if a.json else f"{tgt}: {key} -> {val} ({res.get('message', '')})", a.json)
        return code
    except SystemExit:
        raise
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERR
    finally:
        if studio is not None:
            studio.shutdown()


ONESHOT = ("list_monitors", "list_profiles", "brightness", "apply_profile", "input", "hdr", "set")


def _hand_over(a: argparse.Namespace, wait: float = 0.0) -> bool:
    """Orbit is already open: show that window instead of starting a second copy.

    Two copies would talk to the monitor at the same time and corrupt each other's DDC/CI messages.
    ``wait`` gives a copy that is just starting time to open its window."""
    end = time.monotonic() + wait
    while (remote := find_remote(a.host, a.port, a.api_key)) is not None:
        if _show_window(remote, a.minimized):
            return True
        if time.monotonic() >= end:
            break
        time.sleep(0.25)
    return False


def _show_window(remote: Remote, minimized: bool) -> bool:
    try:
        remote.call("GET", "/api/v1/about")  # refuses a wrong API key
        if not minimized:
            remote.call("POST", "/api/v1/app/show", {})
        return True
    except (Exception, SystemExit):
        return False  # no window or an older copy: start normally


def main(argv: list[str] | None = None) -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(errors="replace")  # a file or another program may not take every letter, e.g. a Bangla name
    raw = list(sys.argv[1:] if argv is None else argv)
    a = build_parser().parse_args(argv)
    from .elevation import ensure_admin
    if any(getattr(a, k) not in (None, False) for k in ONESHOT):
        # Commands forwarded to a running (already elevated) Orbit need no second UAC prompt.
        remote = None if (a.no_remote or a.demo) else find_remote(a.host, a.port, a.api_key)
        if remote is None and not ensure_admin(raw, console=True):
            return EXIT_OK
        return run_oneshot(a)
    if not (a.restarted or a.demo or a.api_only or a.smoke_test) and _hand_over(a):
        return EXIT_OK
    if not ensure_admin(raw, console=a.api_only or a.smoke_test):
        return EXIT_OK  # an elevated copy has taken over (or the user cancelled)

    from .services.studio import Studio
    studio = Studio(demo=a.demo)
    if a.smoke_test:
        from .ui.shell import smoke_test
        try:
            res = smoke_test(studio)
            print(json.dumps(res, indent=2))
            return EXIT_OK if res["ok"] else EXIT_ERR
        finally:
            studio.shutdown()
    if a.api_only:
        try:
            st = studio.start_api(a.host, a.port, api_key=a.api_key)
        except OSError as exc:
            print(f"error: Orbit can't use port {a.port}. Close the program that uses it or choose another --port. ({exc})", file=sys.stderr)
            studio.shutdown()
            return EXIT_ERR
        studio.automation.resume()
        print(f"{APP_NAME} is running at {st['ui_url']}  (Ctrl+C to stop)")
        if a.host not in ("127.0.0.1", "localhost", "::1") and not a.api_key:
            print("warning: anyone on your network can control your monitors. Add --api-key to protect Orbit.", file=sys.stderr)
        try:
            import threading
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            studio.shutdown()
        return EXIT_OK
    from .ui.shell import PortTaken, Shell
    opts = {"host": a.host, "port": a.port, "api_key": a.api_key, "restarted": a.restarted, "gpu": a.gpu}
    try:
        shell = Shell(studio, **opts)
    except PortTaken:  # two quick starts: the other copy was not listening yet when we looked for it
        if not a.demo and _hand_over(a, wait=3.0):
            studio.shutdown()
            return EXIT_OK
        shell = Shell(studio, **opts, any_port=True)
    return shell.run(minimized=a.minimized, browser=a.browser)


if __name__ == "__main__":
    sys.exit(main())
