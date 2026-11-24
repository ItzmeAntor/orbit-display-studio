"""Local REST API + static UI server (stdlib only).

Security defaults: binds to 127.0.0.1, optional ``X-API-Key``, Host-header allow-list
(DNS-rebinding guard), Origin check, and JSON-only bodies for mutating requests so a
web page in the user's browser cannot drive the monitors with a simple form post.
"""

from __future__ import annotations

import collections
import json
import mimetypes
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from ..core.models import OrbitError, ValidationError, strict_int
from ..services.paths import APP_NAME, PUBLISHER, REPO_URL, VERSION

WEB_ROOT = Path(__file__).resolve().parent.parent / "ui" / "web"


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
            raise ValidationError(f"Query parameter '{key}' must be an integer") from exc

    def b(self, key: str, default: Any = None) -> Any:
        return self.body.get(key, default) if isinstance(self.body, dict) else default

    def need(self, key: str) -> Any:
        if not isinstance(self.body, dict) or key not in self.body:
            raise ValidationError(f"Missing required field '{key}'")
        return self.body[key]

    @property
    def mon(self) -> str:
        return self.params.get("id", "default")


class Router:
    def __init__(self) -> None:
        self.routes: list[tuple[str, re.Pattern[str], str, Callable[[Request], Any], str, str]] = []

    def add(self, method: str, pattern: str, tag: str, summary: str) -> Callable:
        rx = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")

        def deco(fn: Callable[[Request], Any]) -> Callable[[Request], Any]:
            self.routes.append((method, rx, pattern, fn, tag, summary))
            return fn
        return deco

    def match(self, method: str, path: str) -> tuple[Callable[[Request], Any] | None, dict[str, str], bool]:
        path_hit = False
        for m, rx, _, fn, _, _ in self.routes:
            mm = rx.match(path)
            if mm:
                path_hit = True
                if m == method:
                    return fn, {k: unquote(v) for k, v in mm.groupdict().items()}, True
        return None, {}, path_hit

    def openapi(self, base: str) -> dict[str, Any]:
        paths: dict[str, Any] = {}
        for m, _, pattern, _, tag, summary in self.routes:
            op = {"summary": summary, "tags": [tag], "responses": {"200": {"description": "OK"}, "4XX": {"description": "Error envelope"}}}
            params = [{"name": p, "in": "path", "required": True, "schema": {"type": "string"}} for p in re.findall(r"\{(\w+)\}", pattern)]
            if params:
                op["parameters"] = params
            if m in ("POST", "PUT", "DELETE"):
                op["requestBody"] = {"required": False, "content": {"application/json": {"schema": {"type": "object"}}}}
            paths.setdefault(pattern, {})[m.lower()] = op
        return {"openapi": "3.0.3", "info": {"title": f"{APP_NAME} API", "version": VERSION, "contact": {"name": PUBLISHER, "url": REPO_URL}, "license": {"name": "MIT"},
                "description": "Local REST API. Monitor ids accept: default, primary, internal, an index, a vendor id (acer, dell, lg ...), or the monitor_id."},
                "servers": [{"url": base}], "components": {"securitySchemes": {"ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}},
                "paths": paths}


def ok(msg_pair: tuple[bool, str], **extra: Any) -> dict[str, Any]:
    return {"ok": bool(msg_pair[0]), "message": msg_pair[1], **extra}


def build_router(s: Any) -> Router:  # noqa: C901 - flat route table on purpose
    r = Router()
    A = r.add

    # ---------------- system
    @A("GET", "/health", "System", "Health check")
    def _(q: Request) -> Any:
        return {"status": "ok", "app": APP_NAME, "version": VERSION, "publisher": PUBLISHER, "platform": s.platform.name, "demo": s.demo}

    @A("GET", "/api/v1/about", "System", "App, platform and backend capabilities")
    def _(q: Request) -> Any:
        return s.about()

    @A("GET", "/api/v1/settings", "System", "App settings: performance, animations, fps limit, hardware acceleration")
    def _(q: Request) -> Any:
        return s.get_settings()

    @A("POST", "/api/v1/settings", "System", "Update app settings (partial)")
    def _(q: Request) -> Any:
        return s.update_settings(q.body or {})

    @A("POST", "/api/v1/app/restart", "System", "Restart the desktop app (applies hardware acceleration changes)")
    def _(q: Request) -> Any:
        return s.request_restart()

    # ---------------- monitors
    @A("GET", "/api/v1/monitors", "Monitors", "List monitors (?fast=true&refresh=true)")
    def _(q: Request) -> Any:
        return {"monitors": [m.to_dict() for m in s.list_monitors(refresh=q.qbool("refresh"), fast=q.qbool("fast"))]}

    @A("POST", "/api/v1/monitors/refresh", "Monitors", "Re-detect monitors")
    def _(q: Request) -> Any:
        return {"monitors": [m.to_dict() for m in s.list_monitors(refresh=True, fast=q.qbool("fast"))]}

    @A("POST", "/api/v1/monitors/sync-brightness", "Brightness", "Set every monitor's brightness ({value, offsets})")
    def _(q: Request) -> Any:
        return s.sync_brightness(q.need("value"), q.b("offsets") or {})

    @A("GET", "/api/v1/monitors/{id}", "Monitors", "Monitor details")
    def _(q: Request) -> Any:
        m = s.get_monitor(q.mon, refresh=q.qbool("refresh"))
        return {**m.to_dict(), "vendor_pack": s.pack_for(m).to_dict()}

    @A("GET", "/api/v1/monitors/{id}/controls", "Controls", "Brand-neutral controls with live values")
    def _(q: Request) -> Any:
        return s.controls(q.mon, read=not q.qbool("no_read"))

    @A("POST", "/api/v1/monitors/{id}/controls/{key}", "Controls", "Set a control ({value, confirm, background})")
    def _(q: Request) -> Any:
        return s.set_control(q.mon, q.params["key"], q.need("value"), confirm=bool(q.b("confirm", False)),
                             background=bool(q.b("background", False)) or q.qbool("async"))

    # ---------------- VCP
    @A("GET", "/api/v1/monitors/{id}/vcp", "VCP", "Scan a VCP range (?start=0&end=255&include_unsupported=false)")
    def _(q: Request) -> Any:
        return s.scan_vcp(q.mon, q.qint("start", 0), q.qint("end", 255), include_unsupported=q.qbool("include_unsupported")).to_dict()

    @A("POST", "/api/v1/monitors/{id}/vcp-batch", "VCP", "Read several codes in one session ({codes: [...]})")
    def _(q: Request) -> Any:
        codes = q.need("codes")
        if not isinstance(codes, list) or not codes:
            raise ValidationError("'codes' must be a non-empty list")
        res = s.get_vcp_batch(q.mon, codes, use_cache=bool(q.b("use_cache", True)))
        return {"readings": {f"0x{c:02X}": v.to_dict() for c, v in res.items()}}

    @A("GET", "/api/v1/monitors/{id}/vcp/{code}", "VCP", "Read one register")
    def _(q: Request) -> Any:
        return s.get_vcp(q.mon, q.params["code"], use_cache=not q.qbool("fresh")).to_dict()

    @A("POST", "/api/v1/monitors/{id}/vcp/{code}", "VCP", "Write one register ({value, confirm_destructive, verify, save_nvram, retries})")
    def _(q: Request) -> Any:
        if q.qbool("async") or q.b("background"):
            return s.set_vcp_async(q.mon, q.params["code"], q.need("value"), confirm_destructive=bool(q.b("confirm_destructive")))
        return ok(s.set_vcp(q.mon, q.params["code"], q.need("value"), confirm_destructive=bool(q.b("confirm_destructive")),
                            retries=strict_int(q.b("retries", 3), "retries"), verify=bool(q.b("verify")), save_nvram=bool(q.b("save_nvram"))))

    @A("GET", "/api/v1/monitors/{id}/vcp/{code}/conflicts", "VCP", "Firmware conflict check (?value=)")
    def _(q: Request) -> Any:
        return s.check_conflicts(q.mon, q.params["code"], q.qint("value"))

    @A("POST", "/api/v1/monitors/{id}/save", "VCP", "Save current settings to monitor memory")
    def _(q: Request) -> Any:
        return ok(s.save_settings(q.mon))

    @A("GET", "/api/v1/monitors/{id}/catalog", "VCP", "Register catalog for this monitor's vendor")
    def _(q: Request) -> Any:
        return {"registers": [d.to_dict() for d in s.catalog(q.mon)]}

    # ---------------- brightness / HDR / modes
    @A("GET", "/api/v1/monitors/{id}/brightness", "Brightness", "Current brightness and method")
    def _(q: Request) -> Any:
        return s.get_brightness(q.mon)

    @A("POST", "/api/v1/monitors/{id}/brightness", "Brightness", "Set brightness ({value})")
    def _(q: Request) -> Any:
        if q.qbool("async") or q.b("background"):
            return s.set_brightness_async(q.mon, q.need("value"))
        return ok(s.set_brightness(q.mon, q.need("value"), software_fallback=bool(q.b("software_fallback", True))))

    @A("GET", "/api/v1/monitors/{id}/sdr-brightness", "HDR", "HDR SDR content brightness")
    def _(q: Request) -> Any:
        return s.get_sdr_brightness(q.mon)

    @A("POST", "/api/v1/monitors/{id}/sdr-brightness", "HDR", "Set HDR SDR content brightness ({value})")
    def _(q: Request) -> Any:
        return ok(s.set_sdr_brightness(q.mon, q.need("value")))

    @A("POST", "/api/v1/monitors/{id}/hdr", "HDR", "Toggle HDR ({enabled})")
    def _(q: Request) -> Any:
        return ok(s.set_hdr(q.mon, bool(q.need("enabled"))))

    @A("GET", "/api/v1/monitors/{id}/modes", "Display", "Available display modes")
    def _(q: Request) -> Any:
        return {"modes": [m.to_dict() for m in s.list_modes(q.mon)]}

    @A("POST", "/api/v1/monitors/{id}/mode", "Display", "Apply mode ({width,height,refresh_rate,orientation,scaling_mode,test_only,safety_timeout})")
    def _(q: Request) -> Any:
        timer = None
        if q.b("safety_timeout") and not q.b("test_only"):
            timer = s.begin_safety(q.mon, timeout_sec=q.b("safety_timeout"), reason="display_mode")
        res = s.set_mode(q.mon, width=q.b("width"), height=q.b("height"), refresh_rate=q.b("refresh_rate"),
                         orientation=q.b("orientation"), scaling_mode=q.b("scaling_mode"), test_only=bool(q.b("test_only")))
        return ok(res, safety=timer)

    @A("POST", "/api/v1/monitors/{id}/native-max", "Display", "Native resolution at the highest refresh rate")
    def _(q: Request) -> Any:
        return ok(s.apply_native_max(q.mon))

    # ---------------- color
    @A("GET", "/api/v1/monitors/{id}/lut", "Color", "Software color (gamma ramp) state")
    def _(q: Request) -> Any:
        return s.get_lut(q.mon).to_dict()

    @A("POST", "/api/v1/monitors/{id}/lut", "Color", "Apply software color")
    def _(q: Request) -> Any:
        if q.qbool("async"):
            return s.set_lut_async(q.mon, q.body or {})
        return ok(s.set_lut(q.mon, q.body or {}))

    @A("POST", "/api/v1/monitors/{id}/lut/reset", "Color", "Reset software color")
    def _(q: Request) -> Any:
        return ok(s.reset_lut(q.mon))

    @A("POST", "/api/v1/monitors/{id}/comfort", "Color", "Low blue light on any monitor ({level 0..4, color_temp_k})")
    def _(q: Request) -> Any:
        return s.apply_comfort(q.mon, strict_int(q.need("level"), "level"), strict_int(q.b("color_temp_k", 6500), "color_temp_k"))

    @A("GET", "/api/v1/monitors/{id}/color-health", "Color", "Color pipeline diagnostics")
    def _(q: Request) -> Any:
        return s.color_health(q.mon)

    @A("POST", "/api/v1/monitors/{id}/color-health/reset", "Color", "Reset OS + GPU color state")
    def _(q: Request) -> Any:
        return s.reset_color(q.mon)

    # ---------------- input / safety / reset
    @A("POST", "/api/v1/monitors/{id}/kvm", "Input", "Switch input ({input_source, mute_audio, dim_internal_pct})")
    def _(q: Request) -> Any:
        return s.kvm_switch(q.mon, input_source=q.b("input_source", "hdmi1"), mute_audio=q.b("mute_audio"), dim_internal_pct=q.b("dim_internal_pct"))

    @A("POST", "/api/v1/monitors/{id}/reset", "Safety", "Scoped reset ({scope: picture|gaming|display|all, confirm})")
    def _(q: Request) -> Any:
        return s.reset_defaults(q.mon, scope=str(q.b("scope", "picture")), confirm=bool(q.b("confirm")))

    @A("GET", "/api/v1/monitors/{id}/snapshot", "Safety", "Capture a restorable snapshot")
    def _(q: Request) -> Any:
        return s.snapshot(q.mon)

    @A("POST", "/api/v1/monitors/{id}/safety", "Safety", "Start a keep-or-revert timer ({timeout_sec, reason})")
    def _(q: Request) -> Any:
        return s.begin_safety(q.mon, timeout_sec=q.b("timeout_sec", 10.0), reason=str(q.b("reason", "manual")))

    @A("GET", "/api/v1/safety", "Safety", "Safety timer status (?token=)")
    def _(q: Request) -> Any:
        return s.safety_status(q.q("token"))

    @A("POST", "/api/v1/safety/confirm", "Safety", "Keep changes ({token})")
    def _(q: Request) -> Any:
        return s.confirm_safety(str(q.need("token")))

    @A("POST", "/api/v1/safety/revert", "Safety", "Revert now ({token})")
    def _(q: Request) -> Any:
        return s.revert_safety(str(q.need("token")))

    # ---------------- vendors
    @A("GET", "/api/v1/vendors", "Vendors", "Vendor packs")
    def _(q: Request) -> Any:
        return {"vendors": s.vendor_list(), "errors": list(s.vendors.load_errors)}

    @A("GET", "/api/v1/vendors/{vendor}", "Vendors", "Vendor pack details")
    def _(q: Request) -> Any:
        return s.vendor_get(q.params["vendor"])

    @A("POST", "/api/v1/vendors", "Vendors", "Create or replace a user vendor pack (JSON schema in docs)")
    def _(q: Request) -> Any:
        return s.vendor_save(q.body or {})

    @A("DELETE", "/api/v1/vendors/{vendor}", "Vendors", "Delete a user vendor pack")
    def _(q: Request) -> Any:
        return {"ok": s.vendor_delete(q.params["vendor"])}

    # ---------------- crosshair
    @A("GET", "/api/v1/crosshair", "Gaming", "Software crosshair config")
    def _(q: Request) -> Any:
        return s.get_crosshair()

    @A("POST", "/api/v1/crosshair", "Gaming", "Update software crosshair")
    def _(q: Request) -> Any:
        return s.set_crosshair(q.body or {})

    # ---------------- GPU
    @A("GET", "/api/v1/gpu", "GPU", "GPU summary")
    def _(q: Request) -> Any:
        return s.gpu_info(refresh=q.qbool("refresh"))

    @A("GET", "/api/v1/gpu/adapters", "GPU", "GPU adapters")
    def _(q: Request) -> Any:
        return {"adapters": s.gpu_adapters()}

    @A("GET", "/api/v1/gpu/telemetry", "GPU", "Live GPU temperature / load")
    def _(q: Request) -> Any:
        return s.gpu_telemetry()

    @A("GET", "/api/v1/gpu/pipeline", "GPU", "Acceleration pipeline")
    def _(q: Request) -> Any:
        return s.gpu_pipeline()

    @A("GET", "/api/v1/monitors/{id}/gpu-color", "GPU", "GPU vibrance / hue for a display")
    def _(q: Request) -> Any:
        return s.gpu_color(q.mon)

    @A("POST", "/api/v1/monitors/{id}/gpu-color", "GPU", "Set GPU color ({vibrance, hue})")
    def _(q: Request) -> Any:
        out: dict[str, Any] = {"ok": True}
        if q.b("vibrance") is not None:
            out["vibrance"] = ok(s.set_gpu_vibrance(q.mon, q.b("vibrance")))
        if q.b("hue") is not None:
            out["hue"] = ok(s.set_gpu_hue(q.mon, q.b("hue")))
        out["ok"] = all(v["ok"] for k, v in out.items() if isinstance(v, dict))
        return out

    # ---------------- profiles
    @A("GET", "/api/v1/profiles", "Profiles", "List profiles")
    def _(q: Request) -> Any:
        return {"profiles": [p.to_dict() for p in s.profiles.list()]}

    @A("POST", "/api/v1/profiles", "Profiles", "Save a profile ({name, capture, monitor_id, settings, vcp, lut, display, gpu, crosshair})")
    def _(q: Request) -> Any:
        body = dict(q.body or {})
        name = str(body.pop("name", "") or "")
        capture = bool(body.pop("capture", False))
        mon = body.pop("monitor_id", None)
        return s.save_profile(name, monitor=mon, capture=capture, **body).to_dict()

    @A("POST", "/api/v1/profiles/import", "Profiles", "Import ({path} or {profile: {...}})")
    def _(q: Request) -> Any:
        src = q.b("profile") or q.b("path")
        if not src:
            raise ValidationError("Provide 'path' or 'profile'")
        return s.profiles.import_(src, overwrite=bool(q.b("overwrite", True))).to_dict()

    @A("GET", "/api/v1/profiles/{name}", "Profiles", "Get a profile")
    def _(q: Request) -> Any:
        return s.profiles.get(q.params["name"]).to_dict()

    @A("DELETE", "/api/v1/profiles/{name}", "Profiles", "Delete a profile")
    def _(q: Request) -> Any:
        return {"ok": s.profiles.delete(q.params["name"])}

    @A("POST", "/api/v1/profiles/{name}/apply", "Profiles", "Apply ({monitor_id}: id or 'all')")
    def _(q: Request) -> Any:
        return s.apply_profile(q.params["name"], q.b("monitor_id"))

    @A("POST", "/api/v1/profiles/{name}/export", "Profiles", "Export to {destination}")
    def _(q: Request) -> Any:
        return {"ok": True, "path": str(s.profiles.export(q.params["name"], str(q.need("destination"))))}

    # ---------------- automation
    @A("GET", "/api/v1/automation", "Automation", "Status and config")
    def _(q: Request) -> Any:
        return s.automation.status()

    @A("POST", "/api/v1/automation", "Automation", "Patch config (deep merge)")
    def _(q: Request) -> Any:
        return s.automation.update(q.body or {})

    @A("POST", "/api/v1/automation/start", "Automation", "Start the engine")
    def _(q: Request) -> Any:
        return s.automation.start()

    @A("POST", "/api/v1/automation/stop", "Automation", "Stop the engine")
    def _(q: Request) -> Any:
        return s.automation.stop()

    @A("POST", "/api/v1/automation/action", "Automation", "Trigger an action ({action, params})")
    def _(q: Request) -> Any:
        return s.automation.trigger(str(q.need("action")), q.b("params") or {}, source="api")

    @A("POST", "/api/v1/automation/recover", "Automation", "Re-apply after sleep / topology change ({delay_sec})")
    def _(q: Request) -> Any:
        return s.automation.recover(delay_sec=float(q.b("delay_sec", 0)), reason=str(q.b("reason", "manual")))

    @A("POST", "/api/v1/automation/schedule/evaluate", "Automation", "Evaluate day / evening / night now")
    def _(q: Request) -> Any:
        return s.automation.evaluate_schedule(force=bool(q.b("force", True)))

    @A("POST", "/api/v1/automation/app-rules/evaluate", "Automation", "Evaluate per-app rules ({app})")
    def _(q: Request) -> Any:
        return s.automation.evaluate_app_rules(q.b("app"), bypass_dwell=True)

    @A("GET", "/api/v1/events", "Automation", "OSD event feed (?since_id=0)")
    def _(q: Request) -> Any:
        return {"events": s.automation.osd_events(q.qint("since_id", 0) or 0)}

    # ---------------- integrations
    @A("GET", "/api/v1/integrations/home-assistant", "Integrations", "Home Assistant YAML (?raw=true)")
    def _(q: Request) -> Any:
        y = s.automation.home_assistant_yaml(s.base_url())
        return ("text/plain; charset=utf-8", y) if q.qbool("raw") else {"yaml": y}

    @A("GET", "/api/v1/integrations/stream-deck", "Integrations", "Stream Deck / macro-pad presets")
    def _(q: Request) -> Any:
        return {"presets": s.automation.stream_deck(s.base_url(), "orbit-display")}

    # ---------------- logs / perf / server
    @A("GET", "/api/v1/logs/errors", "Diagnostics", "Error log (?limit=200)")
    def _(q: Request) -> Any:
        return {"errors": s.error_logs(q.qint("limit", 200) or 200), "log_file": str(s.log_path)}

    @A("POST", "/api/v1/logs/errors/export", "Diagnostics", "Export a diagnostics bundle ({destination})")
    def _(q: Request) -> Any:
        return {"ok": True, "path": s.export_logs(q.b("destination"))}

    @A("POST", "/api/v1/logs/errors/report", "Diagnostics", "Record a client-side error ({source, message, detail})")
    def _(q: Request) -> Any:
        return s.log_error(str(q.b("source", "ui"))[:40], str(q.need("message"))[:500], str(q.b("detail", ""))[:4000])

    @A("GET", "/api/v1/logs/api", "Diagnostics", "Recent API requests")
    def _(q: Request) -> Any:
        return {"requests": s.api_logs(q.qint("limit", 50) or 50)}

    @A("GET", "/api/v1/perf", "Diagnostics", "Writer / DDC / cache statistics")
    def _(q: Request) -> Any:
        return s.perf()

    @A("GET", "/api/v1/server", "Diagnostics", "API server status")
    def _(q: Request) -> Any:
        return s.api_status()

    return r


DOCS_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orbit Display API</title><style>
:root{color-scheme:dark;--bg:#0b0a0c;--card:#161317;--line:#2a2429;--fg:#f4efe9;--muted:#a59a92;--acc:#ff7a1a}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Inter,sans-serif}
main{max-width:980px;margin:0 auto;padding:48px 24px}h1{font-size:34px;margin:0 0 6px}p{color:var(--muted)}
.tag{margin:36px 0 10px;font-size:13px;color:var(--acc);letter-spacing:.04em}
.r{display:grid;grid-template-columns:72px 1fr;gap:12px;padding:12px 16px;border:1px solid var(--line);border-radius:14px;background:var(--card);margin:8px 0}
.m{font:600 12px ui-monospace,Consolas,monospace;padding:3px 0;border-radius:8px;text-align:center;background:#2a2016;color:#ffb27a}
.m.get{background:#14251c;color:#7ee2a8}.m.delete{background:#2b1518;color:#ff8f99}
code{font:13px ui-monospace,Consolas,monospace}small{display:block;color:var(--muted)}a{color:var(--acc)}</style></head>
<body><main><h1>Orbit Display API</h1><p>Local REST API. Schema: <a href="/openapi.json">/openapi.json</a>. Send <code>X-API-Key</code> when a key is configured. Bodies are JSON.</p>
<div id="list"></div></main><script>
fetch('/openapi.json').then(r=>r.json()).then(s=>{const by={};for(const[p,ops]of Object.entries(s.paths))for(const[m,o]of Object.entries(ops))(by[o.tags[0]]=by[o.tags[0]]||[]).push([m,p,o.summary]);
const L=document.getElementById('list');for(const[t,rows]of Object.entries(by)){const h=document.createElement('div');h.className='tag';h.textContent=t;L.append(h);
for(const[m,p,sum]of rows){const d=document.createElement('div');d.className='r';const b=document.createElement('span');b.className='m '+m;b.textContent=m.toUpperCase();
const c=document.createElement('div');const code=document.createElement('code');code.textContent=p;const sm=document.createElement('small');sm.textContent=sum;c.append(code,sm);d.append(b,c);L.append(d)}}})
</script></body></html>"""


class ApiServer:
    def __init__(self, studio: Any) -> None:
        self.s = studio
        self.router = build_router(studio)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._log: collections.deque[dict[str, Any]] = collections.deque(maxlen=300)
        self.host, self.port, self.api_key = "127.0.0.1", 8421, None
        self.started_at = ""
        self.requests = 0
        self.ui_token = secrets.token_urlsafe(16)

    def status(self) -> dict[str, Any]:
        running = self._httpd is not None
        host = "127.0.0.1" if self.host in ("0.0.0.0", "") else self.host
        base = f"http://{host}:{self.port}"
        return {"running": running, "host": self.host, "port": self.port, "base_url": base, "docs_url": f"{base}/docs",
                "ui_url": f"{base}/", "auth_enabled": bool(self.api_key), "requests": self.requests, "started_at": self.started_at}

    def logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._log)[-max(1, min(300, limit)):]

    def start(self, host: str = "127.0.0.1", port: int = 8421, *, api_key: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._httpd is not None:
                if (host, int(port)) == (self.host, self.port):
                    self.api_key = api_key or self.api_key
                    return self.status()
                self.stop()
            self.host, self.port, self.api_key = host, int(port), api_key or None
            handler = _make_handler(self)
            httpd = ThreadingHTTPServer((host, self.port), handler)
            httpd.daemon_threads = True
            self.port = httpd.server_address[1]
            self._httpd = httpd
            self.started_at = datetime.now(timezone.utc).isoformat()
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

    def record(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self.requests += 1
            self._log.append(entry)


def _make_handler(api: ApiServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"OrbitDisplay/{VERSION}"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # silence stderr
            pass

        def _send(self, status: int, payload: Any, ctype: str = "application/json; charset=utf-8", extra: dict[str, str] | None = None) -> None:
            body = payload if isinstance(payload, (bytes, bytearray)) else (
                payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload, default=str).encode("utf-8"))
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
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            csp = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                   "connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'")
            self._send(200, target.read_bytes(), ctype, {"Content-Security-Policy": csp})

        def _handle(self, method: str) -> None:
            t0 = time.perf_counter()
            url = urlparse(self.path)
            path = url.path.rstrip("/") or "/"
            status = 200
            try:
                if not self._guard():
                    return
                if path == "/openapi.json":
                    return self._send(200, api.router.openapi(api.s.base_url()))
                if path == "/docs":
                    return self._send(200, DOCS_HTML, "text/html; charset=utf-8")
                if method in ("GET", "HEAD") and not path.startswith(("/api/", "/health")):
                    return self._static(url.path)
                if not self._auth(path):
                    status = 401
                    return self._err(401, "unauthorized", "Missing or invalid X-API-Key")
                fn, params, path_hit = api.router.match("GET" if method == "HEAD" else method, path)
                if fn is None:
                    status = 405 if path_hit else 404
                    return self._err(status, "method_not_allowed" if path_hit else "not_found", f"{method} {path}")
                body: Any = None
                length = int(self.headers.get("Content-Length") or 0)
                if length > 2_000_000:
                    status = 413
                    return self._err(413, "too_large", "Request body too large")
                if method in ("POST", "PUT", "DELETE") and length:
                    if "application/json" not in (self.headers.get("Content-Type") or "").lower():
                        status = 415
                        return self._err(415, "unsupported_media_type", "Send JSON with Content-Type: application/json")
                    raw = self.rfile.read(length)
                    try:
                        body = json.loads(raw.decode("utf-8")) if raw.strip() else {}
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise ValidationError(f"Invalid JSON body: {exc}") from exc
                res = fn(Request(method, path, params, parse_qs(url.query), body if body is not None else {}))
                if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], str):
                    return self._send(200, res[1], res[0])
                self._send(200, res)
            except OrbitError as exc:
                status = exc.status_code
                self._send(status, {"ok": False, "error": {"code": exc.error_code, "message": str(exc)}})
            except Exception as exc:  # pragma: no cover - last resort
                status = 500
                api.s.log_error("api", f"{method} {path} crashed", repr(exc))
                self._err(500, "internal_error", str(exc))
            finally:
                if path.startswith("/api/"):
                    api.record({"t": datetime.now(timezone.utc).isoformat(), "method": method, "path": path, "status": status,
                                "ms": round((time.perf_counter() - t0) * 1000, 2)})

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
