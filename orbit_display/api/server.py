"""Local HTTP server for the window, the tray and the command line (stdlib only).

Security defaults: binds to 127.0.0.1, optional ``X-API-Key``, Host-header allow-list
(DNS-rebinding guard), Origin check, and JSON-only bodies for mutating requests so a
web page in the user's browser cannot drive the monitors with a simple form post.
"""

from __future__ import annotations

import json
import mimetypes
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from ..core.models import CROSSHAIR_DEFAULTS, OrbitError, ValidationError, strict_int
from ..services.paths import APP_NAME, PUBLISHER, VERSION

WEB_ROOT = Path(__file__).resolve().parent.parent / "ui" / "web"
# mimetypes reads the Windows registry, where other programs may have listed .js as plain text. Browsers then refuse to run it.
WEB_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


class Request:
    def __init__(self, method: str, path: str, params: dict[str, str], query: dict[str, list[str]], body: Any) -> None:
        self.method, self.path, self.params, self.query, self.body = method, path, params, query, body

    def q(self, key: str, default: Any = None) -> Any:
        v = self.query.get(key)
        return v[0] if v else default

    def qbool(self, key: str, default: bool = False) -> bool:
        v = self.q(key)
        return default if v is None else str(v).lower() in ("1", "true", "yes", "on")

    def qint(self, key: str, default: int | None = None) -> int | None:
        v = self.q(key)
        if v in (None, ""):
            return default
        try:
            return int(str(v), 0)
        except ValueError as exc:
            raise ValidationError(f"'{key}' must be a whole number") from exc

    def b(self, key: str, default: Any = None) -> Any:
        return self.body.get(key, default) if isinstance(self.body, dict) else default

    def need(self, key: str) -> Any:
        if not isinstance(self.body, dict) or key not in self.body:
            raise ValidationError(f"'{key}' is missing")
        return self.body[key]

    @property
    def mon(self) -> str:
        return self.params.get("id", "default")


class Router:
    def __init__(self) -> None:
        self.routes: list[tuple[str, re.Pattern[str], Callable[[Request], Any]]] = []

    def add(self, method: str, pattern: str) -> Callable:
        rx = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")

        def deco(fn: Callable[[Request], Any]) -> Callable[[Request], Any]:
            self.routes.append((method, rx, fn))
            return fn
        return deco

    def match(self, method: str, path: str) -> tuple[Callable[[Request], Any] | None, dict[str, str], bool]:
        path_hit = False
        for m, rx, fn in self.routes:
            mm = rx.match(path)
            if mm:
                path_hit = True
                if m == method:
                    return fn, {k: unquote(v) for k, v in mm.groupdict().items()}, True
        return None, {}, path_hit


def ok(msg_pair: tuple[bool, str], **extra: Any) -> dict[str, Any]:
    return {"ok": bool(msg_pair[0]), "message": msg_pair[1], **extra}


def build_router(s: Any) -> Router:  # noqa: C901 - flat route table on purpose
    r = Router()
    A = r.add

    # ---------------- system
    @A("GET", "/health")  # Health check
    def _(q: Request) -> Any:
        return {"status": "ok", "app": APP_NAME, "version": VERSION, "publisher": PUBLISHER, "platform": s.platform.name, "demo": s.demo}

    @A("GET", "/api/v1/about")  # App, platform and backend capabilities
    def _(q: Request) -> Any:
        return s.about()

    @A("GET", "/api/v1/settings")  # App settings: performance, animations, fps limit, hardware acceleration
    def _(q: Request) -> Any:
        return s.get_settings()

    @A("POST", "/api/v1/settings")  # Update app settings (partial)
    def _(q: Request) -> Any:
        return s.update_settings(q.body or {})

    @A("POST", "/api/v1/app/restart")  # Restart the desktop app (applies hardware acceleration changes)
    def _(q: Request) -> Any:
        return s.request_restart()

    @A("POST", "/api/v1/app/show")  # Bring the running Orbit window to the front
    def _(q: Request) -> Any:
        return s.request_show()

    # ---------------- monitors
    @A("GET", "/api/v1/monitors")  # List monitors (?fast=true&refresh=true)
    def _(q: Request) -> Any:
        return {"monitors": [m.to_dict() for m in s.list_monitors(refresh=q.qbool("refresh"), fast=q.qbool("fast"))]}

    @A("POST", "/api/v1/monitors/sync-brightness")  # Set every monitor's brightness ({value, offsets})
    def _(q: Request) -> Any:
        return s.sync_brightness(q.need("value"), q.b("offsets") or {})

    @A("GET", "/api/v1/monitors/{id}")  # Monitor details
    def _(q: Request) -> Any:
        return s.get_monitor(q.mon, refresh=q.qbool("refresh")).to_dict()

    @A("GET", "/api/v1/monitors/{id}/controls")  # Brand-neutral controls with live values (?max_age=seconds accepts recently read values)
    def _(q: Request) -> Any:
        return s.controls(q.mon, read=not q.qbool("no_read"), max_age=q.qint("max_age"))

    @A("POST", "/api/v1/monitors/{id}/controls/{key}")  # Set a control ({value, confirm, background})
    def _(q: Request) -> Any:
        return s.set_control(q.mon, q.params["key"], q.need("value"), confirm=bool(q.b("confirm", False)),
                             background=bool(q.b("background", False)) or q.qbool("async"))

    # ---------------- brightness / HDR / modes
    @A("GET", "/api/v1/monitors/{id}/brightness")  # Current brightness and method
    def _(q: Request) -> Any:
        return s.get_brightness(q.mon)

    @A("POST", "/api/v1/monitors/{id}/brightness")  # Set brightness ({value})
    def _(q: Request) -> Any:
        if q.qbool("async") or q.b("background"):
            return s.set_brightness_async(q.mon, q.need("value"))
        return ok(s.set_brightness(q.mon, q.need("value"), software_fallback=bool(q.b("software_fallback", True))))

    @A("GET", "/api/v1/monitors/{id}/sdr-brightness")  # HDR SDR content brightness
    def _(q: Request) -> Any:
        return s.get_sdr_brightness(q.mon)

    @A("POST", "/api/v1/monitors/{id}/sdr-brightness")  # Set HDR SDR content brightness ({value})
    def _(q: Request) -> Any:
        return ok(s.set_sdr_brightness(q.mon, q.need("value")))

    @A("POST", "/api/v1/monitors/{id}/hdr")  # Toggle HDR ({enabled})
    def _(q: Request) -> Any:
        return ok(s.set_hdr(q.mon, bool(q.need("enabled"))))

    @A("GET", "/api/v1/monitors/{id}/modes")  # Available display modes
    def _(q: Request) -> Any:
        return {"modes": [m.to_dict() for m in s.list_modes(q.mon)]}

    @A("POST", "/api/v1/monitors/{id}/mode")  # Apply mode ({width,height,refresh_rate,orientation,scaling_mode,test_only,safety_timeout})
    def _(q: Request) -> Any:
        mode = {k: q.b(k) for k in ("width", "height", "refresh_rate", "orientation", "scaling_mode")}
        if q.b("test_only") or not q.b("safety_timeout"):
            return ok(s.set_mode(q.mon, **mode, test_only=bool(q.b("test_only"))), safety=None)
        mon = s.get_monitor(q.mon).monitor_id
        # An earlier change may still be waiting for "Keep". The new countdown replaces it, so refuse a bad mode before that.
        waiting = any(t["monitor_id"] == mon for t in s.safety_status()["active"])
        if waiting:
            check = s.set_mode(mon, **mode, test_only=True)
            if not check[0]:
                return ok(check, safety=None)
        timer = s.begin_safety(mon, timeout_sec=q.b("safety_timeout"), reason="display_mode")
        changed = False
        try:
            res = s.set_mode(mon, **mode)
            changed = res[0]
        finally:
            if not changed and not waiting:  # nothing changed, so there is nothing to keep or undo
                s.confirm_safety(timer["token"])
                timer = None
        return ok(res, safety=timer)

    @A("POST", "/api/v1/monitors/{id}/native-max")  # Native resolution at the highest refresh rate
    def _(q: Request) -> Any:
        return ok(s.apply_native_max(q.mon))

    # ---------------- color
    @A("GET", "/api/v1/monitors/{id}/lut")  # Software color (gamma ramp) state
    def _(q: Request) -> Any:
        return s.get_lut(q.mon).to_dict()

    @A("POST", "/api/v1/monitors/{id}/lut")  # Apply software color
    def _(q: Request) -> Any:
        if q.qbool("async"):
            return s.set_lut_async(q.mon, q.body or {})
        return ok(s.set_lut(q.mon, q.body or {}))

    @A("POST", "/api/v1/monitors/{id}/lut/reset")  # Reset software color
    def _(q: Request) -> Any:
        return ok(s.reset_lut(q.mon))

    @A("POST", "/api/v1/monitors/{id}/comfort")  # Low blue light on any monitor ({level 0..4, color_temp_k})
    def _(q: Request) -> Any:
        level = q.b("level")  # null: only the warmth changes
        return s.apply_comfort(q.mon, None if level is None else strict_int(level, "level"), strict_int(q.b("color_temp_k", 6500), "color_temp_k"))

    @A("GET", "/api/v1/monitors/{id}/color-health")  # Color pipeline diagnostics
    def _(q: Request) -> Any:
        return s.color_health(q.mon)

    @A("POST", "/api/v1/monitors/{id}/color-health/reset")  # Reset OS + GPU color state
    def _(q: Request) -> Any:
        return s.reset_color(q.mon)

    # ---------------- input / safety / reset
    @A("POST", "/api/v1/monitors/{id}/kvm")  # Switch input ({input_source, mute_audio, dim_internal_pct})
    def _(q: Request) -> Any:
        return s.kvm_switch(q.mon, input_source=q.b("input_source", "hdmi1"), mute_audio=q.b("mute_audio"), dim_internal_pct=q.b("dim_internal_pct"))

    @A("POST", "/api/v1/monitors/{id}/reset")  # Scoped reset ({scope: picture|gaming|display|all, confirm})
    def _(q: Request) -> Any:
        return s.reset_defaults(q.mon, scope=str(q.b("scope", "picture")), confirm=bool(q.b("confirm")))

    @A("POST", "/api/v1/safety/confirm")  # Keep changes ({token})
    def _(q: Request) -> Any:
        return s.confirm_safety(str(q.need("token")))

    @A("POST", "/api/v1/safety/revert")  # Revert now ({token})
    def _(q: Request) -> Any:
        return s.revert_safety(str(q.need("token")))

    # ---------------- crosshair
    @A("GET", "/api/v1/crosshair")  # Software crosshair config
    def _(q: Request) -> Any:
        return {**s.get_crosshair(), "defaults": CROSSHAIR_DEFAULTS}

    @A("POST", "/api/v1/crosshair")  # Update software crosshair
    def _(q: Request) -> Any:
        return s.set_crosshair(q.body or {})

    # ---------------- GPU
    @A("GET", "/api/v1/monitors/{id}/gpu-color")  # GPU vibrance / hue for a display
    def _(q: Request) -> Any:
        return s.gpu_color(q.mon)

    @A("POST", "/api/v1/monitors/{id}/gpu-color")  # Set GPU color ({vibrance, hue})
    def _(q: Request) -> Any:
        out: dict[str, Any] = {"ok": True}
        if q.b("vibrance") is not None:
            out["vibrance"] = ok(s.set_gpu_vibrance(q.mon, q.b("vibrance")))
        if q.b("hue") is not None:
            out["hue"] = ok(s.set_gpu_hue(q.mon, q.b("hue")))
        out["ok"] = all(v["ok"] for k, v in out.items() if isinstance(v, dict))
        return out

    # ---------------- profiles
    @A("GET", "/api/v1/profiles")  # List profiles and the one in use
    def _(q: Request) -> Any:
        return {"profiles": [p.to_dict() for p in s.profiles.list()], "active": s.automation.active_profile or ""}

    @A("POST", "/api/v1/profiles")  # Save a profile ({name, capture, monitor_id, settings, vcp, lut, display, gpu, crosshair})
    def _(q: Request) -> Any:
        body = dict(q.body or {})
        name = str(body.pop("name", "") or "")
        capture = bool(body.pop("capture", False))
        mon = body.pop("monitor_id", None)
        return s.save_profile(name, monitor=mon, capture=capture, **body).to_dict()

    @A("POST", "/api/v1/profiles/import")  # Import ({profile: {...}, overwrite})
    def _(q: Request) -> Any:
        src = q.need("profile")
        if not isinstance(src, dict):  # a text would be read as a file name
            raise ValidationError("That is not a saved profile")
        return s.profiles.import_(src, overwrite=bool(q.b("overwrite", True))).to_dict()

    @A("GET", "/api/v1/profiles/{name}")  # Get a profile
    def _(q: Request) -> Any:
        return s.profiles.get(q.params["name"]).to_dict()

    @A("DELETE", "/api/v1/profiles/{name}")  # Delete a profile
    def _(q: Request) -> Any:
        return {"ok": s.profiles.delete(q.params["name"])}

    @A("POST", "/api/v1/profiles/{name}/apply")  # Apply ({monitor_id}: id or 'all')
    def _(q: Request) -> Any:
        return s.apply_profile(q.params["name"], q.b("monitor_id"))

    # ---------------- automation
    @A("GET", "/api/v1/automation")  # Status and config
    def _(q: Request) -> Any:
        return s.automation.status()

    @A("POST", "/api/v1/automation")  # Patch config (deep merge)
    def _(q: Request) -> Any:
        return s.automation.update(q.body or {})

    @A("GET", "/api/v1/brightness-popup")  # Popup designs with pictures of the current (or given) look
    def _(q: Request) -> Any:
        return s.popup_gallery()

    @A("POST", "/api/v1/brightness-popup/preview")  # Show the brightness popup on the monitor the mouse is on
    def _(q: Request) -> Any:
        return s.popup_preview()

    @A("GET", "/api/v1/events")  # On-screen message feed (?since_id=0)
    def _(q: Request) -> Any:
        return {"events": s.automation.osd_events(q.qint("since_id", 0) or 0)}

    # ---------------- logs
    @A("GET", "/api/v1/logs/errors")  # Error log (?limit=200)
    def _(q: Request) -> Any:
        return {"errors": s.error_logs(q.qint("limit", 200) or 200), "log_file": str(s.log_path)}

    @A("POST", "/api/v1/logs/errors/export")  # Save the errors to a file and tell where it is
    def _(q: Request) -> Any:
        return {"ok": True, "path": s.export_logs()}

    @A("POST", "/api/v1/logs/errors/report")  # Record a client-side error ({source, message, detail})
    def _(q: Request) -> Any:
        return s.log_error(str(q.b("source", "ui"))[:40], str(q.need("message"))[:500], str(q.b("detail", ""))[:4000])

    return r


class _Server(ThreadingHTTPServer):
    # On Windows this option lets two programs open the same port at once.
    allow_reuse_address = sys.platform != "win32"


class ApiServer:
    def __init__(self, studio: Any) -> None:
        self.s = studio
        self.router = build_router(studio)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self.host, self.port, self.api_key = "127.0.0.1", 8421, None

    def status(self) -> dict[str, Any]:
        running = self._httpd is not None
        host = "127.0.0.1" if self.host in ("0.0.0.0", "") else self.host
        base = f"http://{host}:{self.port}"
        return {"running": running, "host": self.host, "port": self.port, "base_url": base, "ui_url": f"{base}/"}

    def start(self, host: str = "127.0.0.1", port: int = 8421, *, api_key: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._httpd is not None:
                if (host, int(port)) == (self.host, self.port):
                    self.api_key = api_key or self.api_key
                    return self.status()
                self.stop()
            self.host, self.port, self.api_key = host, int(port), api_key or None
            handler = _make_handler(self)
            httpd = _Server((host, self.port), handler)  # OSError when the port is taken
            self.port = httpd.server_address[1]
            self._httpd = httpd
            self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True, name="OrbitAPI")
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if self._httpd is not None:
                self._httpd.shutdown()
                self._httpd.server_close()
                self._httpd = None
            return self.status()

    def allowed_hosts(self) -> set[str]:
        hosts = {"127.0.0.1", "localhost", "[::1]", self.host}
        return {f"{h}:{self.port}" for h in hosts} | hosts


def _make_handler(api: ApiServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"OrbitDisplay/{VERSION}"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # silence stderr
            pass

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            except ConnectionError:  # the page was closed or reloaded: nobody is waiting for the answer
                self.close_connection = True

        def _send(self, status: int, payload: Any, ctype: str = "application/json; charset=utf-8", extra: dict[str, str] | None = None) -> None:
            body = payload if isinstance(payload, bytes) else json.dumps(payload, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _err(self, status: int, code: str, msg: str) -> None:
            self._send(status, {"ok": False, "error": {"code": code, "message": msg}})

        def _guard(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            if api.host in ("127.0.0.1", "localhost", "::1") and host not in api.allowed_hosts():
                self._err(403, "forbidden_host", "Host header not allowed")
                return False
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc.lower() not in api.allowed_hosts() and api.host in ("127.0.0.1", "localhost", "::1"):
                self._err(403, "forbidden_origin", "Cross-origin requests are not allowed")
                return False
            return True

        def _auth(self, path: str) -> bool:
            if not api.api_key or not path.startswith("/api/"):
                return True
            supplied = self.headers.get("X-API-Key") or ""
            return secrets.compare_digest(supplied, api.api_key)

        def _static(self, path: str) -> None:
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (WEB_ROOT / rel).resolve()
            try:
                target.relative_to(WEB_ROOT.resolve())
            except ValueError:
                return self._err(404, "not_found", "Not found")
            if not target.is_file():
                return self._err(404, "not_found", "Not found")
            ctype = WEB_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            csp = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                   "connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'")
            self._send(200, target.read_bytes(), ctype, {"Content-Security-Policy": csp})

        def _handle(self, method: str) -> None:
            url = urlparse(self.path)
            path = url.path.rstrip("/") or "/"
            unread = int(self.headers.get("Content-Length") or 0) if (self.headers.get("Content-Length") or "0").isdigit() else 0
            try:
                if not self._guard():
                    return
                if method in ("GET", "HEAD") and not path.startswith(("/api/", "/health")):
                    return self._static(url.path)
                if not self._auth(path):
                    return self._err(401, "unauthorized", "The API key is missing or wrong")
                fn, params, path_hit = api.router.match("GET" if method == "HEAD" else method, path)
                if fn is None:
                    return self._err(405 if path_hit else 404, "method_not_allowed" if path_hit else "not_found", f"Orbit has no {method} {path}")
                body: Any = None
                length = int(self.headers.get("Content-Length") or 0)
                if length > 2_000_000:
                    return self._err(413, "too_large", "That is too large for Orbit to read")
                if method in ("POST", "PUT", "DELETE") and length:
                    if "application/json" not in (self.headers.get("Content-Type") or "").lower():
                        return self._err(415, "unsupported_media_type", "Send JSON with Content-Type: application/json")
                    raw = self.rfile.read(length)
                    unread = 0
                    try:
                        body = json.loads(raw.decode("utf-8")) if raw.strip() else {}
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise ValidationError("Orbit could not read that data") from exc
                res = fn(Request(method, path, params, parse_qs(url.query), body if body is not None else {}))
                self._send(200, res)
            except OrbitError as exc:
                if method != "GET" and exc.status_code >= 422:  # a button that couldn't do its job must leave a trace
                    api.s.log_error("api", str(exc), f"{method} {path}")
                self._err(exc.status_code, exc.error_code, str(exc))
            except ConnectionError:
                raise  # see handle_one_request
            except Exception as exc:  # pragma: no cover - last resort
                api.s.log_error("api", "Something went wrong inside Orbit", f"{method} {path}: {exc!r}")
                self._err(500, "internal_error", "Something went wrong inside Orbit. Please try again.")
            finally:
                if 0 < unread <= 2_000_000:
                    self.rfile.read(unread)  # skip a refused body, or it would be parsed as the next request
                elif unread:
                    self.close_connection = True

        def do_GET(self) -> None:
            self._handle("GET")

        def do_HEAD(self) -> None:
            self._handle("HEAD")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_DELETE(self) -> None:
            self._handle("DELETE")

        def do_OPTIONS(self) -> None:
            self._err(405, "method_not_allowed", "CORS preflight is not supported; use the same origin")

    return Handler
