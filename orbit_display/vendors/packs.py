"""Built-in vendor packs.

Only the Acer pack ships gaming controls, verified on real hardware (SA242Y P1).
Every other brand gets the standard MCCS controls. LG switches inputs through its
own register 0xF4, as reported by users.
"""

from __future__ import annotations

from ..core.models import VCPDefinition as D
from .base import ConflictRule, GuardedSequence, SemanticControl as C, VendorPack


def standard_controls() -> list[C]:
    """MCCS controls every DDC/CI monitor understands."""
    return [
        C("brightness", 0x10),
        C("contrast", 0x12),
        C("sharpness", 0x87),
        C("red_gain", 0x16),
        C("green_gain", 0x18),
        C("blue_gain", 0x1A),
        C("color_preset", 0x14),
        C("gamma", 0x72),
        C("picture_mode", 0xDC),
        C("input", 0x60),
        C("volume", 0x62),
        C("mute", 0x8D, levels=[2, 1]),
        C("osd_lock", 0xCA, levels=[2, 1]),
        C("osd_language", 0xCC),
        C("power", 0xD6),
    ]


STANDARD_RESET_PICTURE = [(0x12, 50), (0x14, 5), (0x16, 50), (0x18, 50), (0x1A, 50)]

# Shown to the user as they are: plain words, no register codes.
COMMON_RULES = [
    ConflictRule("dpms_off", 0xD6, "warning", "The screen turns off. Press the monitor's power button to turn it on again.",
                 when=lambda v: v is not None and v >= 4),
    ConflictRule("osd_lock", 0xCA, "info", "The buttons on the monitor stop working until you unlock them in Orbit.", when=lambda v: v == 1),
]


def _acer() -> VendorPack:
    registers = [
        D(0xE0, "Color Mode (internal)", "Acer", "rw", "non_continuous", "Scaler color slot", 0, 15, {0: "Standard", 4: "Warm / low blue", 5: "User"}, vendor="Acer"),
        D(0xE1, "Power / ECO profile", "Acer", "rw", "non_continuous", "Scaler power profile", 0, 2, {0: "Standard", 1: "ECO", 2: "High performance"}, vendor="Acer"),
        D(0xE2, "Scenario Mode", "Acer Gaming", "rw", "non_continuous", "eColor / scenario preset", 0, 27, {
            0: "Standard", 1: "ECO", 2: "Graphics", 3: "Movie", 4: "Action", 9: "Racing", 12: "Sports", 13: "User", 20: "HDR", 21: "FPS", 22: "RTS",
        }, vendor="Acer"),
        D(0xE3, "Fine Backlight PWM", "Acer", "rw", "continuous", "12-bit backlight duty", 0, 4095, vendor="Acer"),
        D(0xE4, "Auto contrast", "Acer", "rw", "non_continuous", "Dynamic contrast (ACM)", 0, 3, {0: "Off", 1: "On", 2: "Auto", 3: "High"}, vendor="Acer"),
        D(0xE5, "Black Boost", "Acer Gaming", "rw", "continuous", "Shadow lift 0..10", 0, 10, vendor="Acer"),
        D(0xE6, "Adaptive-Sync / FreeSync", "Acer Gaming", "rw", "non_continuous", "VRR toggle (unlisted in caps)", 0, 1, {0: "Off", 1: "On"}, vendor="Acer", caution=True),
        D(0xE7, "Overdrive", "Acer Gaming", "rw", "non_continuous", "Pixel response overdrive", 0, 3, {0: "Off", 1: "Normal", 2: "Extreme"}, vendor="Acer"),
        D(0xE8, "BlueLight Shield / VRB", "Acer Gaming", "rw", "non_continuous", "Low blue light level", 0, 4, {0: "Off", 1: "50%", 2: "60%", 3: "70%", 4: "80%"}, vendor="Acer"),
        D(0xE9, "Hardware Aim Point", "Acer Hidden", "rw", "non_continuous", "OSD crosshair slot (unlisted)", 0, 255, {0: "Off", 1: "Crosshair 1", 2: "Crosshair 2", 3: "Crosshair 3", 255: "Unset"}, vendor="Acer", caution=True),
        D(0xEA, "Ultra-Low Latency", "Acer Hidden", "rw", "non_continuous", "Scaler bypass slot (unlisted)", 0, 255, {0: "Off", 1: "On", 255: "Unset"}, vendor="Acer", caution=True),
    ]

    controls = standard_controls()
    controls = [c for c in controls if c.key != "picture_mode"] + [
        C("picture_mode", 0xE2),
        C("overdrive", 0xE7, levels=[0, 1, 2], labels=["Off", "Normal", "Extreme"]),
        C("adaptive_sync", 0xE6, levels=[0, 1]),
        C("low_blue_light", 0xE8, levels=[0, 1, 2, 3, 4]),
        C("black_equalizer", 0xE5, scale=(0, 10)),
        C("dynamic_contrast", 0xE4, levels=[0, 1, 2, 3]),
        C("low_latency", 0xEA, levels=[0, 1], note="Not every Acer monitor has this"),
        C("crosshair_hw", 0xE9, levels=[0, 1, 2, 3], note="Not every Acer monitor has this. Orbit's own crosshair works on all of them"),
        C("eco_mode", 0xE1, levels=[0, 1, 2]),
        C("backlight_fine", 0xE3, scale=(0, 4095)),
    ]
    rules = COMMON_RULES + [
        ConflictRule("freesync_locks_overdrive", 0xE7, "info", "Orbit switches Adaptive-Sync off for a moment to change Overdrive.",
                     state_code=0xE6, state_value=1),
        ConflictRule("overdrive_overshoot", 0xE7, "warning", "Extreme can leave bright trails behind moving objects. Normal usually looks best.",
                     when=lambda v: v == 2),
        ConflictRule("bluelight_vrb", 0xE8, "info", "On some monitors the blue light filter does not work while Adaptive-Sync is on.",
                     when=lambda v: v is not None and v > 0, state_code=0xE6, state_value=1),
        ConflictRule("acm_pumping", 0xE4, "warning", "Auto contrast changes the brightness by itself while you watch. Off is best for most people.",
                     when=lambda v: v is None or v != 0),
        ConflictRule("black_boost_washout", 0xE5, "warning", "Above 6, dark parts of the picture can turn grey. 5 is normal.",
                     when=lambda v: v is not None and v > 6),
    ]
    return VendorPack(
        vendor_id="acer", name="Acer", pnp_codes={"ACR"},
        registers=registers, controls=controls, rules=rules,
        sequences=[GuardedSequence("overdrive", 0xE6, 1, 0, "Acer firmware locks Overdrive while Adaptive-Sync is on")],
        reset_picture=[(0xE2, 0)] + STANDARD_RESET_PICTURE + [(0xE4, 0), (0xE8, 0)],
        factory_known=True,
        reset_gaming=[(0xE2, 0), (0xE4, 0), (0xE5, 5), (0xE6, 0), (0xE7, 1), (0xE6, 1)],
    )


def _lg() -> VendorPack:
    # Many LG UltraGear / UltraFine models ignore 0x60 and switch inputs through 0xF4 (reported by users).
    controls = [c for c in standard_controls() if c.key != "input"] + [C("input", 0xF4)]
    return VendorPack(
        vendor_id="lg", name="LG", pnp_codes={"GSM"},
        registers=[D(0xF4, "Input Select (LG)", "LG", "rw", "non_continuous", "LG input switch register", 0, 255,
                     {0x90: "HDMI-1", 0x91: "HDMI-2", 0xD0: "DisplayPort-1", 0xD1: "USB-C"}, vendor="LG", caution=True)],
        controls=controls, rules=list(COMMON_RULES),
        input_values={0x90: "HDMI-1", 0x91: "HDMI-2", 0xD0: "DisplayPort-1", 0xD1: "USB-C"}, input_code=0xF4,
        reset_picture=STANDARD_RESET_PICTURE,
    )


def _simple(vendor_id: str, name: str, pnp: set[str]) -> VendorPack:
    return VendorPack(
        vendor_id=vendor_id, name=name, pnp_codes=pnp,
        controls=standard_controls(), rules=list(COMMON_RULES),
        reset_picture=STANDARD_RESET_PICTURE,
    )


def builtin_packs() -> list[VendorPack]:
    return [
        _acer(),
        _lg(),
        _simple("dell", "Dell / Alienware", {"DEL", "ALI"}),
        _simple("samsung", "Samsung", {"SAM", "SEC"}),
        _simple("asus", "ASUS / ROG", {"AUS", "ACI"}),
        _simple("benq", "BenQ / ZOWIE", {"BNQ", "ZOW"}),
        _simple("msi", "MSI", {"MSI"}),
        _simple("gigabyte", "Gigabyte / AORUS", {"GBT"}),
        _simple("hp", "HP / OMEN", {"HWP", "HPN"}),
        _simple("lenovo", "Lenovo / Legion", {"LEN"}),
        _simple("viewsonic", "ViewSonic", {"VSC"}),
        _simple("aoc", "AOC / AGON", {"AOC"}),
        _simple("philips", "Philips / Evnia", {"PHL"}),
        _simple("eizo", "EIZO", {"EIZ", "ENC"}),
        _simple("sony", "Sony / INZONE", {"SNY"}),
        _simple("xiaomi", "Xiaomi / Redmi", {"XMI"}),
        _simple("koorui", "KOORUI / HKC", {"KOS", "HKC"}),
        _simple("iiyama", "iiyama", {"IVM"}),
        _simple("nec", "NEC / Sharp NEC", {"NEC"}),
        _simple("huawei", "Huawei", {"HUW"}),
        _simple("razer", "Razer", {"RZR"}),
    ]


def generic_pack() -> VendorPack:
    return _simple("generic", "Generic MCCS", set())


def internal_pack() -> VendorPack:
    """Laptop panels: no DDC/CI, so brightness comes from the OS and color from the graphics card."""
    return VendorPack(vendor_id="internal", name="Built-in panel", pnp_codes=set())
