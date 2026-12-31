"""System tray / menu-bar icon (pystray). Optional: Orbit runs fine without it."""

from __future__ import annotations

import threading
from typing import Any, Callable

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # pragma: no cover
    pystray = None  # type: ignore[assignment]


def tray_image(size: int = 64) -> Any:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    d.ellipse((5 * s, 5 * s, 59 * s, 59 * s), outline=(255, 255, 255, 255), width=int(5 * s))
    d.ellipse((24 * s, 24 * s, 40 * s, 40 * s), fill=(255, 255, 255, 255))
    d.ellipse((46 * s, 8 * s, 58 * s, 20 * s), fill=(255, 122, 26, 255))
    return img


class Tray:
    def __init__(self, studio: Any, *, on_open: Callable[[], None], on_quit: Callable[[], None]) -> None:
        self.s = studio
        self.on_open, self.on_quit = on_open, on_quit
        self.icon: Any = None

    @property
    def available(self) -> bool:
        return pystray is not None

    def _menu(self) -> Any:
        M, I = pystray.Menu, pystray.MenuItem

        def apply(name: str) -> Callable[..., None]:
            def run() -> None:
                try:
                    self.s.automation.trigger("apply_profile", {"profile": name}, source="tray")
                except Exception as exc:  # deleted meanwhile, or no monitor
                    self.s.log_error("tray", f"Profile '{name}' could not be applied", str(exc))
                    self.s.automation.osd("Profile not applied", name, source="tray")
            return lambda *_: threading.Thread(target=run, daemon=True).start()

        def bright(v: int) -> Callable[..., None]:
            return lambda *_: threading.Thread(target=lambda: self.s.sync_brightness(v), daemon=True).start()

        profiles = [I(p.name, apply(p.name)) for p in self.s.profiles.list()]
        return M(
            I("Open Orbit", lambda *_: self.on_open(), default=True),
            I("Brightness", M(*[I(f"{v}%", bright(v)) for v in (100, 80, 60, 40, 20)])),
            I("Profiles", M(*profiles)),
            I("Crosshair", lambda *_: self.s.automation.trigger("crosshair_toggle", source="tray"),
              checked=lambda _i: bool(self.s.get_crosshair().get("enabled"))),
            M.SEPARATOR,
            I("Quit", lambda *_: self.on_quit()),
        )

    def start(self) -> bool:
        if not self.available:
            return False
        self.icon = pystray.Icon("orbit-display", tray_image(), "Orbit Display Studio — by Antor", self._menu())
        threading.Thread(target=self.icon.run, daemon=True, name="OrbitTray").start()
        return True

    def refresh(self) -> None:
        if self.icon is not None:
            self.icon.menu = self._menu()
            try:
                self.icon.update_menu()
            except Exception:
                pass

    def stop(self) -> None:
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
