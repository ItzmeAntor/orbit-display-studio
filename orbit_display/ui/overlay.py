"""Desktop overlays on one dedicated Tk thread: click-through crosshair + OSD toasts.

Windows: fully click-through (WS_EX_TRANSPARENT). macOS / Linux: rendered as a
borderless top-most window; click-through depends on the window manager.
"""

from __future__ import annotations

import gc
import queue
import sys
import threading
import time
from typing import Any, Callable

try:
    import tkinter as tk
except Exception:  # pragma: no cover - python without Tk
    tk = None  # type: ignore[assignment]

KEY = "#010203"


def _click_through(widget: Any) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        hwnd = u.GetParent(widget.winfo_id()) or widget.winfo_id()
        style = u.GetWindowLongW(hwnd, -20)
        u.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000)
    except Exception:
        pass


def _transparent(win: Any) -> str:
    try:
        if sys.platform == "win32":
            win.wm_attributes("-transparentcolor", KEY)
            return KEY
        if sys.platform == "darwin":
            win.wm_attributes("-transparent", True)
            win.configure(bg="systemTransparent")
            return "systemTransparent"
    except Exception:
        pass
    return "black"


class OverlayHost:
    def __init__(self) -> None:
        self.available = tk is not None
        self._q: queue.Queue[Callable[[Any], None] | None] = queue.Queue()
        self._root: Any = None
        self._thread: threading.Thread | None = None
        self._cross: Any = None
        self._toast: Any = None
        self._toast_after: Any = None
        self._popup: Any = None                     # window, None before first use, False if not possible here
        self._pop: dict[str, Any] | None = None     # what the brightness popup is showing

    def start(self) -> bool:
        if not self.available:
            return False
        if self._thread and self._thread.is_alive():
            return True
        ready = threading.Event()

        def run() -> None:
            try:
                self._root = tk.Tk()
                self._root.withdraw()
            except Exception:
                self.available = False
                ready.set()
                return
            ready.set()

            def pump() -> None:
                try:
                    while True:
                        fn = self._q.get_nowait()
                        if fn is None:
                            self._root.quit()
                            return
                        try:
                            fn(self._root)
                        except Exception:
                            pass
                except queue.Empty:
                    pass
                # Quick while the popup moves, otherwise just often enough to feel instant.
                self._root.after(12 if self._pop is not None else 30, pump)

            self._root.after(30, pump)
            self._root.mainloop()
            try:
                self._root.destroy()
            except Exception:
                pass
            # Tcl aborts the process if its objects are freed on another thread, so let go of them here.
            self._root = self._cross = self._toast = self._toast_after = self._popup = self._pop = None
            del pump
            gc.collect()

        self._thread = threading.Thread(target=run, daemon=True, name="OrbitOverlay")
        self._thread.start()
        ready.wait(3.0)
        return self.available

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._q.put(None)
            self._thread.join(1.5)

    # ------------------------------------------------------------------ crosshair
    def crosshair(self, cfg: dict[str, Any], rect: tuple[int, int, int, int] | None) -> None:
        if not self.start():
            return
        self._q.put(lambda root: self._draw_cross(root, dict(cfg), rect))

    def _draw_cross(self, root: Any, c: dict[str, Any], rect: tuple[int, int, int, int] | None) -> None:
        if not c.get("enabled"):
            if self._cross is not None:
                self._cross.withdraw()
            return
        if self._cross is None or not self._cross.winfo_exists():
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            win.wm_attributes("-topmost", True)
            bg = _transparent(win)
            cv = tk.Canvas(win, bg=bg, highlightthickness=0, bd=0)
            cv.pack(fill="both", expand=True)
            win.canvas = cv
            self._cross = win
        win, cv = self._cross, self._cross.canvas
        size, th, gap, col = int(c["size"]), int(c["thickness"]), int(c["gap"]), str(c["color"])
        box = size * 2 + 40
        if rect and rect[2] > rect[0]:
            x0, y0 = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        else:
            x0, y0 = root.winfo_screenwidth() // 2, root.winfo_screenheight() // 2
        win.geometry(f"{box}x{box}+{x0 - box // 2}+{y0 - box // 2}")
        win.wm_attributes("-alpha", float(c.get("opacity", 0.9)))
        cv.delete("all")
        m = box // 2
        half = size // 2
        line = lambda a, b, d, e: cv.create_line(a, b, d, e, fill=col, width=th, capstyle="round")  # noqa: E731
        st = c.get("style", "cross")
        if st in ("cross", "t"):
            if st == "cross":
                line(m, m - gap - half, m, m - gap)
            line(m, m + gap, m, m + gap + half)
            line(m - gap - half, m, m - gap, m)
            line(m + gap, m, m + gap + half, m)
        elif st == "x":
            d, g = int(half * 0.7), int(gap * 0.7)
            line(m - g - d, m - g - d, m - g, m - g)
            line(m + g, m + g, m + g + d, m + g + d)
            line(m + g + d, m - g - d, m + g, m - g)
            line(m - g, m + g, m - g - d, m + g + d)
        elif st == "circle":
            r = half // 2 + gap
            cv.create_oval(m - r, m - r, m + r, m + r, outline=col, width=th)
        if c.get("dot") or st == "dot":
            r = max(1, th)
            cv.create_oval(m - r, m - r, m + r, m + r, fill=col, outline="")
        win.deiconify()
        win.lift()
        _click_through(win)

    # ------------------------------------------------------------------ toast
    def toast(self, title: str, subtitle: str = "", rect: tuple[int, int, int, int] | None = None) -> None:
        if not self.start():
            return
        self._q.put(lambda root: self._draw_toast(root, title, subtitle, rect))

    def _draw_toast(self, root: Any, title: str, subtitle: str, rect: tuple[int, int, int, int] | None) -> None:
        if self._toast is None or not self._toast.winfo_exists():
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            win.wm_attributes("-topmost", True)
            bg = _transparent(win)
            cv = tk.Canvas(win, width=340, height=86, bg=bg, highlightthickness=0, bd=0)
            cv.pack()
            win.canvas = cv
            self._toast = win
        win, cv = self._toast, self._toast.canvas
        cv.delete("all")
        w, hgt, r = 340, 86, 26
        pts = [r, 0, w - r, 0, w, 0, w, r, w, hgt - r, w, hgt, w - r, hgt, r, hgt, 0, hgt, 0, hgt - r, 0, r, 0, 0]
        cv.create_polygon(pts, smooth=True, fill="#151214", outline="#2c2629")
        cv.create_oval(22, 34, 38, 50, fill="#ff7a1a", outline="")
        cv.create_text(52, 30, text=title[:40], anchor="w", fill="#ffffff", font=("Segoe UI", 13, "bold"))
        cv.create_text(52, 56, text=subtitle[:48], anchor="w", fill="#b8ada6", font=("Segoe UI", 11))
        if rect:
            x, y = (rect[0] + rect[2]) // 2 - w // 2, rect[3] - hgt - 90
        else:
            x, y = root.winfo_screenwidth() // 2 - w // 2, root.winfo_screenheight() - hgt - 90
        win.geometry(f"{w}x{hgt}+{x}+{y}")
        win.wm_attributes("-alpha", 0.96)
        win.deiconify()
        win.lift()
        _click_through(win)
        if self._toast_after is not None:
            try:
                root.after_cancel(self._toast_after)
            except Exception:
                pass
        self._toast_after = root.after(1800, win.withdraw)

    # ------------------------------------------------------------------ brightness popup
    def brightness(self, level: int, name: str, cfg: dict[str, Any], rect: tuple[int, int, int, int]) -> None:
        if not self.start():
            return
        self._q.put(lambda root: self._start_popup(root, int(level), name, dict(cfg), tuple(rect)))

    def _start_popup(self, root: Any, level: int, name: str, cfg: dict[str, Any], rect: tuple[int, ...]) -> None:
        if self._popup is None:
            self._popup = False
            if sys.platform == "win32":
                try:
                    from .popup_window import PopupWindow
                    self._popup = PopupWindow()
                except Exception:  # Pillow missing: the plain toast still works
                    pass
        if not self._popup:
            self._draw_toast(root, name, f"{level}%", rect)
            return
        from .popup_styles import clean, place
        from .popup_window import mouse_position, scale_of
        now, old = time.monotonic(), self._pop
        same = old is not None and old["rect"] == rect and old["cfg"] == clean(cfg)
        scale = scale_of(rect)
        self._pop = {"cfg": clean(cfg), "name": name, "rect": rect, "scale": scale, "to": level, "since": now, "until": now + 1.6,
                     "from": old["now"] if same else level, "now": old["now"] if same else level,
                     "born": old["born"] if same else now, "xy": old["xy"] if same else None, "drawn": None,
                     "place": lambda size: place(size, rect, cfg, scale, mouse_position())}
        if old is None:
            self._tick_popup(root)

    def _tick_popup(self, root: Any) -> None:
        p = self._pop
        if p is None:
            return
        from .popup_styles import render
        now = time.monotonic()
        t = min(1.0, (now - p["since"]) / 0.09)
        p["now"] = p["from"] + (p["to"] - p["from"]) * (1 - (1 - t) ** 3)
        fade = max(0.0, min(1.0, (now - p["born"]) / 0.05 + 0.6, 1 - (now - p["until"]) / 0.18))
        if fade <= 0:
            self._pop = None
            self._popup.hide()
            return
        key = (round(p["now"], 1), round(fade, 2))
        if key != p["drawn"]:
            if p["drawn"] is None or p["drawn"][0] != key[0]:
                p["image"] = render(p["now"], p["name"], p["cfg"], scale=p["scale"], edge_width=p["rect"][2] - p["rect"][0])
            if p["xy"] is None:
                p["xy"] = p["place"](p["image"].size)
            p["drawn"] = key
            self._popup.draw(p["image"], *p["xy"], int(255 * fade))
        root.after(12 if t < 1 or fade < 1 else 40, lambda: self._tick_popup(root))
