"""Pick the right platform backend for the running OS."""

from __future__ import annotations

import sys

from .base import DDCSession, DDCTransport, DisplayControl, GPUControl, Platform, SystemHooks

__all__ = ["DDCSession", "DDCTransport", "DisplayControl", "GPUControl", "Platform", "SystemHooks", "create_platform"]


def create_platform(*, demo: bool = False) -> Platform:
    if demo:
        from .demo import create_platform as make
        return make()
    try:
        if sys.platform == "win32":
            from .windows import create_platform as make
        elif sys.platform == "darwin":
            from .macos import create_platform as make
        elif sys.platform.startswith(("linux", "freebsd")):
            from .linux import create_platform as make
        else:
            return Platform(name=sys.platform, notes=[f"{sys.platform} is not supported yet; running read-only."])
        return make()
    except Exception as exc:  # never crash the app because one OS layer failed to load
        return Platform(name=f"{sys.platform} (degraded)", notes=[f"Platform backend failed to load: {exc}"])
