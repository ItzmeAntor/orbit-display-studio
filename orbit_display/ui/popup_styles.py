"""Brightness popup designs, drawn with Pillow so the desktop popup and the settings thumbnails are identical."""

from __future__ import annotations

import math
import sys
from functools import lru_cache
from typing import Any

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - minimal install without Pillow
    Image = None  # type: ignore[assignment]

STYLES = {  # id: (label, where it sits when the position is "auto")
    "orbit": ("Orbit", "bottom"),
    "windows": ("Windows", "bottom"),
    "ring": ("Ring", "center"),
    "vertical": ("Vertical", "right"),
    "blocks": ("Blocks", "bottom"),
    "number": ("Big number", "center"),
    "minimal": ("Minimal", "bottom"),
    "edge": ("Edge line", "top"),
}
THEMES = {  # background, text, quiet text, empty part of the bar, outline
    "dark": ((21, 18, 20, 246), (255, 255, 255, 255), (184, 173, 166, 255), (255, 255, 255, 46), (255, 255, 255, 28)),
    "light": ((251, 250, 249, 248), (27, 23, 25, 255), (110, 101, 104, 255), (0, 0, 0, 38), (0, 0, 0, 30)),
    "glass": ((16, 14, 18, 150), (255, 255, 255, 255), (222, 216, 214, 255), (255, 255, 255, 70), (255, 255, 255, 60)),
}
POSITIONS = ("auto", "bottom", "top", "left", "right", "center", "mouse")
SIZES = {"small": 0.8, "medium": 1.0, "large": 1.35}
DEFAULTS = {"style": "orbit", "theme": "dark", "color": "auto", "position": "auto", "size": "medium", "show_name": True}
ORBIT_ORANGE = "#ff7a1a"
_SS = 3  # drawn this much larger, then scaled down for smooth edges


def clean(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Fill in defaults and drop values this version doesn't know."""
    c = {**DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in DEFAULTS}}
    for key, allowed in (("style", STYLES), ("theme", THEMES), ("position", POSITIONS), ("size", SIZES)):
        if not isinstance(c[key], str) or c[key] not in allowed:
            c[key] = DEFAULTS[key]
    if c["color"] != "auto" and _rgb(c["color"]) is None:
        c["color"] = "auto"
    c["show_name"] = bool(c["show_name"])
    return c


def _rgb(text: Any) -> tuple[int, int, int] | None:
    s = str(text).lstrip("#")
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)) if len(s) == 6 else None
    except ValueError:
        return None


def windows_accent(light: bool) -> tuple[int, int, int]:
    """The accent colour Windows uses for its own sliders."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent") as k:
                pal = winreg.QueryValueEx(k, "AccentPalette")[0]
            i = 16 if light else 4
            return pal[i], pal[i + 1], pal[i + 2]
        except (OSError, IndexError):
            pass
    return (0, 95, 184) if light else (118, 185, 237)


@lru_cache(maxsize=64)
def _font(px: int, bold: bool) -> Any:
    names = ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf") if bold else ("segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf")
    for n in names:
        try:
            return ImageFont.truetype(n, px)
        except OSError:
            continue
    return ImageFont.load_default(px)


class _Pen:
    """Drawing in design units; everything is scaled to the monitor's DPI."""

    def __init__(self, w: float, h: float, scale: float) -> None:
        self.k = scale * _SS
        self.size = (max(1, round(w * scale)), max(1, round(h * scale)))
        self.img = Image.new("RGBA", (self.size[0] * _SS, self.size[1] * _SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def _over(self, fn: Any) -> None:
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        fn(ImageDraw.Draw(layer))
        self.img = Image.alpha_composite(self.img, layer)

    def box(self, x0: float, y0: float, x1: float, y1: float, r: float, fill: Any, line: Any = None) -> None:
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            return
        k = self.k
        self._over(lambda d: d.rounded_rectangle((x0 * k, y0 * k, x1 * k - 1, y1 * k - 1), r * k, fill=fill,
                                                 outline=line, width=max(1, round(k)) if line else 0))

    def bar(self, x0: float, y0: float, x1: float, y1: float, level: float, color: Any, track: Any) -> None:
        r = min(x1 - x0, y1 - y0) / 2
        self.box(x0, y0, x1, y1, r, track)
        if level <= 0:
            return
        if x1 - x0 >= y1 - y0:
            self.box(x0, y0, max(x0 + 2 * r, x0 + (x1 - x0) * level / 100), y1, r, color)
        else:
            self.box(x0, min(y1 - 2 * r, y1 - (y1 - y0) * level / 100), x1, y1, r, color)

    def text(self, x: float, y: float, s: str, px: float, fill: Any, anchor: str = "lm", bold: bool = False, width: float | None = None) -> None:
        f = _font(max(6, round(px * self.k)), bold)
        if width is not None and f.getlength(s) > width * self.k:
            while s and f.getlength(s + "…") > width * self.k:
                s = s[:-1]
            s = s.rstrip() + "…"
        self._over(lambda d: d.text((x * self.k, y * self.k), s, font=f, fill=fill, anchor=anchor))

    def sun(self, cx: float, cy: float, r: float, color: Any) -> None:
        k = self.k

        def go(d: Any) -> None:
            c = r * 0.46
            d.ellipse(((cx - c) * k, (cy - c) * k, (cx + c) * k, (cy + c) * k), fill=color)
            w = max(1, round(r * 0.18 * k))
            for i in range(8):
                a = i * math.pi / 4
                p = [((cx + math.cos(a) * q * r) * k, (cy + math.sin(a) * q * r) * k) for q in (0.72, 1.0)]
                d.line(p, fill=color, width=w)
                for x, y in p:
                    d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=color)
        self._over(go)

    def ring(self, cx: float, cy: float, r: float, w: float, level: float, color: Any, track: Any) -> None:
        k = self.k
        box = ((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k)
        self._over(lambda d: d.arc(box, 0, 360, fill=track, width=round(w * k)))
        if level <= 0:
            return

        def go(d: Any) -> None:
            end = -90 + 3.6 * level
            d.arc(box, -90, end, fill=color, width=round(w * k))
            for a in (-90, end):
                x, y = cx + math.cos(math.radians(a)) * (r - w / 2), cy + math.sin(math.radians(a)) * (r - w / 2)
                d.ellipse(((x - w / 2) * k, (y - w / 2) * k, (x + w / 2) * k, (y + w / 2) * k), fill=color)
        self._over(go)

    def done(self) -> Any:
        return self.img.resize(self.size, Image.LANCZOS)


def render(level: float, name: str = "", cfg: dict[str, Any] | None = None, *, scale: float = 1.0, edge_width: int = 0) -> Any:
    """The popup as an RGBA image. ``edge_width`` is the monitor width in pixels, used by the edge line."""
    c = clean(cfg)
    style, light = c["style"], c["theme"] == "light"
    bg, fg, quiet, track, line = THEMES[c["theme"]]
    rgb = _rgb(c["color"]) if c["color"] != "auto" else None
    if rgb is None:
        rgb = windows_accent(light) if style == "windows" else _rgb(ORBIT_ORANGE)
    color = (*rgb, 255)
    k = scale * SIZES[c["size"]]
    pct, named = f"{round(level)}%", c["show_name"] and bool(name)

    if style == "windows":
        p = _Pen(214, 60 if not named else 78, k)
        y = 30 if not named else 48
        if c["theme"] == "dark":
            bg = (32, 34, 38, 244)
        p.box(0, 0, 214, 60 if not named else 78, 9, bg, line)
        if named:
            p.text(20, 20, name, 12, quiet, width=174)
        p.sun(29, y, 8.5, fg)
        p.bar(56, y - 2, 194, y + 2, level, color, track)
    elif style == "ring":
        h = 168 if not named else 192
        p = _Pen(168, h, k)
        p.box(0, 0, 168, h, 30, bg, line)
        p.ring(84, 84, 60, 9, level, color, track)
        p.sun(84, 57, 9, quiet)
        p.text(84, 91, f"{round(level)}", 38, fg, "mm", True)
        if named:
            p.text(84, 168, name, 12.5, quiet, "mm", width=148)
    elif style == "vertical":
        p = _Pen(64, 236, k)
        p.box(0, 0, 64, 236, 32, bg, line)
        p.text(32, 28, pct, 13.5, fg, "mm", True)
        p.bar(23, 46, 41, 190, level, color, track)
        p.sun(32, 211, 9, fg)
    elif style == "blocks":
        h = 74 if not named else 94
        p = _Pen(300, h, k)
        p.box(0, 0, 300, h, 16, bg, line)
        y = h - 37
        if named:
            p.text(24, 24, name, 13.5, fg, bold=True, width=252)
        p.sun(33, y, 10, fg)
        for i in range(10):
            x = 58 + i * 22
            p.box(x, y - 9, x + 17, y + 9, 4, track)
            part = max(0.0, min(1.0, level / 10 - i))
            if part > 0:
                p.box(x, y - 9, x + max(8, 17 * part), y + 9, 4, color)
    elif style == "number":
        h = 128 if not named else 150
        p = _Pen(210, h, k)
        p.box(0, 0, 210, h, 28, bg, line)
        p.text(105, 60, pct, 64, fg, "mm", True)
        if named:
            p.text(105, 112, name, 13, quiet, "mm", width=182)
        p.bar(32, h - 22, 178, h - 17, level, color, track)
    elif style == "minimal":
        p = _Pen(200, 30, k)
        p.box(0, 0, 200, 30, 15, bg, line)
        p.bar(16, 12, 146, 18, level, color, track)
        p.text(184, 15, pct, 12.5, fg, "rm", True)
    elif style == "edge":
        w = max(200.0, edge_width / k) if edge_width else 640.0
        p = _Pen(w, 7, k)
        p.box(0, 0, w, 7, 0, bg)
        p.box(0, 0, w * level / 100, 7, 0, color)
    else:
        h = 86 if named else 60
        p = _Pen(340, h, k)
        p.box(0, 0, 340, h, 18, bg, line)
        y = h - 30
        if named:
            p.sun(32, 31, 10, color)
            p.text(54, 30, name, 16.5, fg, bold=True, width=262)
            x = 24
        else:
            p.sun(32, y, 10, color)
            x = 56
        p.bar(x, y - 3, 266, y + 3, level, color, track)
        p.text(316, y, pct, 14.5, fg, "rm")
    return p.done()


def place(size: tuple[int, int], rect: tuple[int, int, int, int], cfg: dict[str, Any], scale: float, mouse: tuple[int, int] | None = None) -> tuple[int, int]:
    """Top-left corner for a popup of ``size`` on the monitor ``rect``."""
    c = clean(cfg)
    x0, y0, x1, y1 = rect
    w, h = size
    cx, cy = (x0 + x1 - w) // 2, (y0 + y1 - h) // 2
    where = STYLES[c["style"]][1] if c["position"] == "auto" else c["position"]
    gap, taskbar = round(36 * scale), round(72 * scale)
    if c["style"] == "edge":
        return x0, y1 - h if where == "bottom" else y0
    if where == "mouse" and mouse and x0 <= mouse[0] < x1 and y0 <= mouse[1] < y1:
        off = round(22 * scale)
        x = mouse[0] + off if mouse[0] + off + w <= x1 else mouse[0] - off - w
        y = mouse[1] + off if mouse[1] + off + h <= y1 else mouse[1] - off - h
        return max(x0, x), max(y0, y)
    return {"top": (cx, y0 + gap), "left": (x0 + gap, cy), "right": (x1 - w - gap, cy), "center": (cx, cy)}.get(where, (cx, y1 - h - taskbar))
