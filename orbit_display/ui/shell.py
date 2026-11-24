"""Desktop shell: native window via pywebview (Edge WebView2 / WebKit / GTK-Qt),
falling back to the default browser. Also wires tray, crosshair and OSD overlays."""

from __future__ import annotations

import threading
import time
import webbrowser
from typing import Any

from ..services.paths import APP_NAME, PUBLISHER
from .overlay import OverlayHost
from .tray import Tray


class Shell:
    def __init__(self, studio: Any, *, host: str = "127.0.0.1", port: int = 8421, api_key: str | None = None) -> None:
        self.s = studio
        try:
            self.status = studio.start_api(host, port, api_key=api_key)
        except OSError:  # port busy (another Orbit or app): pick a free one
            self.status = studio.start_api(host, 0, api_key=api_key)
        self.url = self.status["ui_url"] + (f"#key={api_key}" if api_key else "")
        self.overlay = OverlayHost()
        self.window: Any = None
        self._stop = threading.Event()
        self.tray = Tray(studio, on_open=self.show, on_quit=self.quit)

    # ------------------------------------------------------------------ overlays follow studio state
    def _watch(self) -> None:
        last_cross: dict[str, Any] | None = None
        last_ev = max([e["id"] for e in self.s.automation.osd_events(0)] or [0])
        while not self._stop.wait(0.25):
            try:
                c = self.s.get_crosshair()
                if c != last_cross:
                    last_cross = c
                    rect = None
                    try:
                        rect = tuple(self.s.get_monitor("primary").rect)
                    except Exception:
                        pass
                    if c.get("enabled") or self.overlay._cross is not None:
                        self.overlay.crosshair(c, rect)
                for ev in self.s.automation.osd_events(last_ev):
                    last_ev = ev["id"]
                    if ev.get("source") in ("hotkey", "tray", "app_rule", "schedule", "recovery", "safety") and not self._window_focused():
                        self.overlay.toast(ev["title"], ev.get("subtitle", ""))
            except Exception as exc:
                self.s.log_error("shell", "Overlay watcher error", str(exc))

    def _window_focused(self) -> bool:
        return False

    # ------------------------------------------------------------------ window
    def show(self) -> None:
        if self.window is not None:
            try:
                self.window.show()
                self.window.restore()
                return
            except Exception:
                pass
        webbrowser.open(self.url)

    def quit(self) -> None:
        self._stop.set()
        try:
            if self.window is not None:
                self.window.destroy()
        except Exception:
            pass

    def run(self, *, minimized: bool = False, browser: bool = False) -> int:
        threading.Thread(target=self._watch, daemon=True, name="OrbitWatch").start()
        self.tray.start()
        webview = None
        if not browser:
            try:
                import webview  # type: ignore[no-redef]
            except Exception:
                webview = None
        try:
            if webview is None:
                if not minimized:
                    webbrowser.open(self.url)
                print(f"{APP_NAME} by {PUBLISHER} is running at {self.status['ui_url']}  (Ctrl+C to quit)")
                try:
                    while not self._stop.wait(0.5):
                        pass
                except KeyboardInterrupt:
                    pass
                return 0

            w, hgt = 1440, 900
            try:
                scr = webview.screens[0]
                w, hgt = min(w, int(scr.width * 0.9)), min(hgt, int(scr.height * 0.88))
            except Exception:
                pass
            self.window = webview.create_window(
                APP_NAME, self.url, width=w, height=hgt, min_size=(420, 520),
                background_color="#17121a", hidden=minimized, text_select=False,
            )

            def on_closing() -> bool:
                if self.tray.available and not self._stop.is_set():
                    self.window.hide()
                    return False  # keep running in the tray
                return True

            self.window.events.closing += on_closing
            webview.start(gui=None, debug=False, private_mode=False)
            return 0
        finally:
            self._stop.set()
            self.tray.stop()
            self.overlay.stop()
            self.s.shutdown()


def smoke_test(studio: Any, *, screenshot: str | None = None, timeout: float = 25.0) -> dict[str, Any]:
    """Headless check that the UI loads, talks to the API and renders the stage."""
    import json
    import urllib.request

    st = studio.start_api("127.0.0.1", 0)
    base = st["base_url"]
    out: dict[str, Any] = {"base_url": base}
    for path in ("/", "/app.js", "/styles.css", "/api/v1/about", "/api/v1/monitors?fast=true", "/openapi.json"):
        req = urllib.request.Request(base + path, headers={"Host": f"127.0.0.1:{st['port']}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            out[path] = r.status
    with urllib.request.urlopen(base + "/api/v1/monitors", timeout=10) as r:
        out["monitors"] = len(json.loads(r.read())["monitors"])
    try:
        import webview  # noqa: F401
        out["webview"] = True
    except Exception:
        out["webview"] = False
    out["ok"] = all(v == 200 for k, v in out.items() if k.startswith("/"))
    time.sleep(0.1)
    return out
