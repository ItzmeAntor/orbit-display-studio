"""Pure color math shared by every platform backend (gamma ramps, Kelvin)."""

from __future__ import annotations

import math

from .models import ColorLUT


def kelvin_to_rgb(kelvin: int) -> tuple[float, float, float]:
    """Tanner Helland approximation, normalised so 6500K == (1, 1, 1)."""
    k = max(1000, min(12000, int(kelvin))) / 100.0
    if k <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(k) - 161.1195681661
        b = 0.0 if k <= 19.0 else (138.5177312231 * math.log(k - 10.0) - 305.0447927307)
    else:
        r = 329.698727446 * ((k - 60.0) ** -0.1332047592)
        g = 288.1221695283 * ((k - 60.0) ** -0.0755148492)
        b = 255.0
    r65, g65, b65 = 255.0, 99.4708025861 * math.log(65.0) - 161.1195681661, 138.5177312231 * math.log(55.0) - 305.0447927307
    rm = max(0.25, min(1.0, max(0.0, min(255.0, r)) / r65))
    gm = max(0.25, min(1.0, max(0.0, min(255.0, g)) / g65))
    bm = max(0.25, min(1.0, max(0.0, min(255.0, b)) / b65))
    mx = max(rm, gm, bm, 1e-6)
    return rm / mx, gm / mx, bm / mx


def build_ramp(lut: ColorLUT, size: int = 256) -> list[list[float]]:
    """Return 3 channels x ``size`` normalised (0..1) ramp values."""
    if not lut.enabled:
        return [[i / (size - 1) for i in range(size)] for _ in range(3)]

    bright = max(0.10, min(1.20, lut.brightness / 100.0))
    contrast = max(0.4, min(1.8, 1.0 + (lut.contrast - 50) / 80.0))
    inv_gamma = 1.0 / max(0.4, min(2.8, float(lut.gamma)))
    kr, kg, kb = kelvin_to_rgb(lut.color_temp_k)
    blue_f = max(0.0, min(1.0, lut.blue_light_filter / 100.0))
    lift = max(0.0, min(0.25, (lut.black_boost / 100.0) * 0.22))
    gains = (
        max(0.2, min(1.5, lut.red_gain)) * kr,
        max(0.2, min(1.5, lut.green_gain)) * kg * (1.0 - 0.12 * blue_f),
        max(0.2, min(1.5, lut.blue_gain)) * kb * (1.0 - 0.55 * blue_f),
    )
    offsets = tuple(max(-0.25, min(0.25, v)) for v in (lut.red_offset, lut.green_offset, lut.blue_offset))

    out: list[list[float]] = []
    for ch in range(3):
        table = []
        for i in range(size):
            x = i / (size - 1)
            if lift > 0.0 and x > 0.0:
                x = min(1.0, x + lift * (1.0 - x) * (1.0 - x))
            x = x ** inv_gamma
            x = (x - 0.5) * contrast + 0.5
            x = x * gains[ch] * bright + offsets[ch]
            table.append(max(0.0, min(1.0, x)))
        out.append(table)
    return out


def build_ramp16(lut: ColorLUT) -> list[list[int]]:
    """3x256 16-bit tables (Windows SetDeviceGammaRamp / macOS CGSetDisplayTransferByTable)."""
    return [[int(round(v * 65535.0)) for v in ch] for ch in build_ramp(lut)]


def xrandr_gamma_and_brightness(lut: ColorLUT) -> tuple[tuple[float, float, float], float]:
    """Approximate a LUT for ``xrandr --gamma r:g:b --brightness b`` on X11."""
    if not lut.enabled:
        return (1.0, 1.0, 1.0), 1.0
    kr, kg, kb = kelvin_to_rgb(lut.color_temp_k)
    blue_f = max(0.0, min(1.0, lut.blue_light_filter / 100.0))
    g = max(0.4, min(2.8, lut.gamma))
    rgb = (
        max(0.1, kr * lut.red_gain * g),
        max(0.1, kg * lut.green_gain * (1.0 - 0.12 * blue_f) * g),
        max(0.1, kb * lut.blue_gain * (1.0 - 0.55 * blue_f) * g),
    )
    return (round(rgb[0], 3), round(rgb[1], 3), round(rgb[2], 3)), round(max(0.1, min(1.2, lut.brightness / 100.0)), 3)
