"""Desktop shell: native window via pywebview (Edge WebView2 / WebKit / GTK-Qt),
falling back to the default browser. Also wires tray, crosshair and OSD overlays."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any

from ..services.paths import APP_NAME, PUBLISHER
from .overlay import OverlayHost
from .tray import Tray


GPU_ON_ARGS = "--enable-gpu-rasterization --enable-zero-copy --ignore-gpu-blocklist"
GPU_OFF_ARGS = "--disable-gpu --disable-gpu-compositing --disable-gpu-rasterization --disable-accelerated-2d-canvas"


def apply_gpu_environment(enabled: bool) -> str:
    """Configure the embedded browser engine BEFORE it starts. Returns a human description."""
    def add(var: str, flags: str) -> None:
        cur = os.environ.get(var, "")
        os.environ[var] = (cur + " " + flags).strip() if flags not in cur else cur

    if sys.platform == "win32":  # Edge WebView2 (Chromium)
        add("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--no-proxy-server")  # the window only ever loads this PC's own address
        add("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", GPU_ON_ARGS if enabled else GPU_OFF_ARGS)
        return "WebView2 " + ("GPU" if enabled else "software (CPU)")
    if sys.platform.startswith("linux"):  # WebKitGTK or QtWebEngine
        if not enabled:
            os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
            os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
            os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
            add("QTWEBENGINE_CHROMIUM_FLAGS", GPU_OFF_ARGS)
        else:
            add("QTWEBENGINE_CHROMIUM_FLAGS", "--ignore-gpu-blocklist")
        return "WebKit/Qt " + ("GPU" if enabled else "software (CPU)")
    return "WKWebView (macOS always uses the GPU)"


class PortTaken(Exception):
    """Another program, probably a second copy of Orbit, already listens on the wanted port."""


def relaunch_command() -> list[str]:
    # "Restart now" is pressed in the window and applies the saved settings, so flags for one run are left out.
    args = [a for a in sys.argv[1:] if a not in ("--restarted", "--minimized", "--gpu", "--no-gpu")] + ["--restarted"]
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "orbit_display", *args]


class Shell:
    def __init__(self, studio: Any, *, host: str = "127.0.0.1", port: int = 8421, api_key: str | None = None,
                 restarted: bool = False, gpu: bool | None = None, any_port: bool = False) -> None:
        self.s = studio
        self.gpu = studio.settings.value("hardware_acceleration") if gpu is None else bool(gpu)
        studio.settings.applied_hardware_acceleration = self.gpu
        deadline = time.monotonic() + (10.0 if restarted else 0.0)
        while True:  # after a restart, wait for the previous instance to release the port
            try:
                self.status = studio.start_api(host, port, api_key=api_key)
                break
            except OSError as exc:
                if time.monotonic() < deadline:
                    time.sleep(0.25)
                    continue
                if not (restarted or any_port):
                    raise PortTaken(f"Port {port} is in use") from exc
                self.status = studio.start_api(host, 0, api_key=api_key)  # port busy: pick a free one
                break
        self.url = self.status["ui_url"] + (f"#key={api_key}" if api_key else "")
        self.overlay = OverlayHost()
        studio.automation.on_osd = self._on_osd
        self.window: Any = None
        self._stop = threading.Event()
        self._page_ready = False
        self._away: bool | None = False
        self._telling = False
        self._restarting = False
        self.tray = Tray(studio, on_open=self.show, on_quit=self.quit)

    # ------------------------------------------------------------------ overlays follow studio state
    def _watch(self) -> None:
        last_cross: tuple[dict[str, Any], tuple[int, ...] | None] | None = None
        last_ev = max([e["id"] for e in self.s.automation.osd_events(0)] or [0])
        saved = self._profiles_changed_at()
        ticks = 0
        while not self._stop.wait(0.25):
            if self.s.restart_requested.is_set():
                self.restart()
                return
            if self.s.show_requested.is_set():
                self.s.show_requested.clear()
                self.show()
            self._tell_page_if_away()
            try:
                ticks += 1
                if ticks % 8 == 0:  # profiles saved or deleted in the window must show up in the tray menu
                    now = self._profiles_changed_at()
                    if now != saved:
                        saved = now
                        self.tray.refresh()
                c = self.s.get_crosshair()
                rect = self._main_screen() if c.get("enabled") else None
                if (c, rect) != last_cross:  # also when the resolution or the main screen changed
                    last_cross = (c, rect)
                    if c.get("enabled") or self.overlay._cross is not None:
                        self.overlay.crosshair(c, rect)
                for ev in self.s.automation.osd_events(last_ev):
                    last_ev = ev["id"]
                    if ev.get("source") in ("hotkey", "tray", "app_rule", "schedule", "recovery", "safety") and not ev.get("popup"):
                        self.overlay.toast(ev["title"], ev.get("subtitle", ""))
            except Exception as exc:
                self.s.log_error("shell", "Overlay watcher error", str(exc))

    def _profiles_changed_at(self) -> int:
        """Cheap check for saved or deleted profiles: reading them all every few seconds keeps the disk awake."""
        try:
            return self.s.profiles.dir.stat().st_mtime_ns
        except OSError:
            return 0

    def _main_screen(self) -> tuple[int, ...] | None:
        try:
            # Windows reports display changes, so the known list is current. Elsewhere, look again now and then.
            mons = self.s.known_monitors() if sys.platform == "win32" else self.s.list_monitors(fast=True)
            return tuple(next((m for m in mons if m.is_primary), mons[0]).rect)
        except Exception:
            return None

    def _tell_page_if_away(self) -> None:
        """WebView2 keeps drawing at full speed in a hidden window, so tell the page to stop."""
        if sys.platform != "win32" or not self._page_ready or self._telling:
            return
        try:
            from ..platform.windows import window_place
            away = not window_place.on_screen(self.window.native.Handle.ToInt32())
        except Exception:
            return  # closing
        if away == self._away:
            return
        self._telling = True

        def tell() -> None:
            try:
                if self.window.evaluate_js(f"window.orbitAway ? window.orbitAway({str(away).lower()}) : null") == away:
                    self._away = away
            except Exception:
                pass  # the page is reloading: tried again on the next tick
            finally:
                self._telling = False

        # evaluate_js never returns if the page has crashed, so the watcher must not wait for it.
        threading.Thread(target=tell, daemon=True, name="OrbitTellPage").start()

    def _keep_on_screen(self, *, always: bool = False) -> None:
        """Center the window if part of it is off the screen or under the taskbar."""
        if sys.platform != "win32":
            return
        try:
            from ..platform.windows import window_place
            hwnd = self.window.native.Handle.ToInt32()
            if always or not window_place.fits(hwnd):
                window_place.center(hwnd)
        except Exception as exc:
            self.s.log_error("shell", "Could not place the window", str(exc))

    def _on_osd(self, ev: dict[str, Any], rect: tuple[int, int, int, int]) -> None:
        self.overlay.brightness(ev["value"], ev["title"], self.s.automation.config.get("popup", {}), rect)

    # ------------------------------------------------------------------ window
    def show(self) -> None:
        if self.window is not None:
            try:
                self._keep_on_screen()
                self.window.show()
                if self._minimised():  # restore() would also shrink a maximised window
                    self.window.restore()
                self.window.on_top = True   # nudge it in front of other windows
                self.window.on_top = False
                return
            except Exception:
                pass
        webbrowser.open(self.url)

    def _minimised(self) -> bool:
        if sys.platform != "win32":
            return True
        from ..platform.windows import window_place
        return bool(window_place._is_iconic(self.window.native.Handle.ToInt32()))

    def restart(self) -> None:
        try:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
            from ..elevation import child_environment
            subprocess.Popen(relaunch_command(), close_fds=True, creationflags=flags, env=child_environment())
        except Exception as exc:
            self.s.log_error("shell", "Restart failed", str(exc))
            self.s.restart_requested.clear()
            return
        self._restarting = True
        self.quit()

    def quit(self) -> None:
        self._stop.set()
        try:
            if self.window is not None:
                self.window.destroy()
        except Exception:
            pass

    def run(self, *, minimized: bool = False, browser: bool = False) -> int:
        webview = None
        if not browser:
            self.s.runtime.update(shell="native", gpu_flags=apply_gpu_environment(self.gpu), restart_supported=True)
            try:
                import webview  # type: ignore[no-redef]
            except Exception:
                webview = None
        if webview is None:
            self.s.runtime.update(shell="browser", gpu_flags="controlled by your browser", restart_supported=False)
        threading.Thread(target=self._watch, daemon=True, name="OrbitWatch").start()
        self.tray.start()
        self.overlay.start()  # ready before the first key press
        self.s.automation.resume()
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

            webview.settings["ALLOW_DOWNLOADS"] = True  # without this the Export buttons silently do nothing
            w, hgt = 1280, 820
            try:
                scr = webview.screens[0]
                w, hgt = min(w, int(scr.width * 0.9)), min(hgt, int(scr.height * 0.88))
            except Exception:
                pass
            self.window = webview.create_window(
                APP_NAME, self.url, width=w, height=hgt, min_size=(420, 520),
                background_color="#17121a", hidden=minimized or sys.platform == "win32", text_select=False,
            )

            def ready() -> None:
                """Windows: put the window in place first and show it once the page is there."""
                if sys.platform != "win32":
                    return
                self.window.events.loaded.wait(4.0)
                self._keep_on_screen(always=True)
                if not minimized:
                    self.window.show()
                self._page_ready = True

            def on_closing() -> bool:
                if self.tray.available and not self._stop.is_set():
                    self.window.hide()
                    return False  # keep running in the tray
                return True

            self.window.events.closing += on_closing
            # Each rendering mode gets its own WebView2 profile: WebView2 refuses to share a profile
            # between engines started with different GPU flags (0x8007139F), e.g. right after a restart.
            storage = self.s.home / "webview" / ("gpu" if self.gpu else "software")
            storage.mkdir(parents=True, exist_ok=True)
            webview.start(ready, gui=None, debug=False, private_mode=False, storage_path=str(storage))
            return 0
        finally:
            self._stop.set()
            self.tray.stop()
            self.overlay.stop()
            self.s.shutdown(reset_tint=not self._restarting)  # the next copy takes the tint over


def smoke_test(studio: Any, *, screenshot: str | None = None, timeout: float = 25.0) -> dict[str, Any]:
    """Headless check that the UI loads, talks to the API and renders the stage."""
    import json
    import urllib.request

    direct = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    st = studio.start_api("127.0.0.1", 0)
    base = st["base_url"]
    out: dict[str, Any] = {"base_url": base}
    for path in ("/", "/app.js", "/styles.css", "/api/v1/about", "/api/v1/monitors?fast=true"):
        req = urllib.request.Request(base + path, headers={"Host": f"127.0.0.1:{st['port']}"})
        with direct(req, timeout=5) as r:
            out[path] = r.status
    with direct(base + "/api/v1/monitors", timeout=10) as r:
        out["monitors"] = len(json.loads(r.read())["monitors"])
    try:
        import webview  # noqa: F401
        out["webview"] = True
    except Exception:
        out["webview"] = False
    out["ok"] = all(v == 200 for k, v in out.items() if k.startswith("/"))
    time.sleep(0.1)
    return out
