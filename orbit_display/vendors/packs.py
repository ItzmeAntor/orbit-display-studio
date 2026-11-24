"""Built-in vendor packs.

Only the Acer pack ships register-level gaming controls verified on real
hardware (SA242Y P1). Other brands map the standard MCCS controls, carry the
quirks that are widely reported by the community, and are flagged so users
can verify with the VCP scanner and extend them through user packs.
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

COMMON_RULES = [
    ConflictRule("dpms_off", 0xD6, "caution", "Power mode 4/5 turns the panel off until it is woken by input or the power button.",
                 "Only use for scripted screen-off; keep a keyboard nearby.", when=lambda v: v is not None and v >= 4),
    ConflictRule("osd_lock", 0xCA, "info", "Locking the OSD disables the monitor's physical buttons.",
                 "Unlock with value 2 from Orbit or the CLI.", when=lambda v: v == 1),
]


def _acer() -> VendorPack:
    registers = [
        D(0xE0, "Color Mode (internal)", "Acer", "rw", "non_continuous", "Scaler color slot", 0, 15, {0: "Standard", 4: "Warm / low blue", 5: "User"}, vendor="Acer"),
        D(0xE1, "Power / ECO profile", "Acer", "rw", "non_continuous", "Scaler power profile", 0, 2, {0: "Standard", 1: "ECO", 2: "High performance"}, vendor="Acer"),
        D(0xE2, "Scenario Mode", "Acer Gaming", "rw", "non_continuous", "eColor / scenario preset", 0, 27, {
            0: "Standard", 1: "ECO", 2: "Graphics", 3: "Movie", 4: "Action", 9: "Racing", 12: "Sports", 13: "User", 20: "HDR", 21: "FPS", 22: "RTS",
        }, vendor="Acer"),
        D(0xE3, "Fine Backlight PWM", "Acer", "rw", "continuous", "12-bit backlight duty", 0, 4095, vendor="Acer"),
        D(0xE4, "ACM (Adaptive Contrast)", "Acer", "rw", "non_continuous", "Dynamic contrast", 0, 3, {0: "Off", 1: "On", 2: "Auto", 3: "High"}, vendor="Acer"),
        D(0xE5, "Black Boost", "Acer Gaming", "rw", "continuous", "Shadow lift 0..10", 0, 10, vendor="Acer"),
        D(0xE6, "Adaptive-Sync / FreeSync", "Acer Gaming", "rw", "non_continuous", "VRR toggle (unlisted in caps)", 0, 1, {0: "Off", 1: "On"}, vendor="Acer", caution=True),
        D(0xE7, "Overdrive", "Acer Gaming", "rw", "non_continuous", "Pixel response overdrive", 0, 3, {0: "Off", 1: "Normal", 2: "Extreme"}, vendor="Acer"),
        D(0xE8, "BlueLight Shield / VRB", "Acer Gaming", "rw", "non_continuous", "Low blue light level", 0, 4, {0: "Off", 1: "50%", 2: "60%", 3: "70%", 4: "80%"}, vendor="Acer"),
        D(0xE9, "Hardware Aim Point", "Acer Hidden", "rw", "non_continuous", "OSD crosshair slot (unlisted)", 0, 255, {0: "Off", 1: "Crosshair 1", 2: "Crosshair 2", 3: "Crosshair 3", 255: "Unset"}, vendor="Acer", caution=True),
        D(0xEA, "Ultra-Low Latency", "Acer Hidden", "rw", "non_continuous", "Scaler bypass slot (unlisted)", 0, 255, {0: "Off", 1: "On", 255: "Unset"}, vendor="Acer", caution=True),
    ]
    for code in range(0xEB, 0x100):
        registers.append(D(code, f"Acer Service 0x{code:02X}", "Acer Service", "rw", "continuous", "Manufacturer service register", 0, 65535, vendor="Acer", caution=True))

    controls = standard_controls()
    controls = [c for c in controls if c.key != "picture_mode"] + [
        C("picture_mode", 0xE2, note="Acer scenario modes"),
        C("overdrive", 0xE7, levels=[0, 1, 2], labels=["Off", "Normal", "Extreme"]),
        C("adaptive_sync", 0xE6, levels=[0, 1]),
        C("low_blue_light", 0xE8, levels=[0, 1, 2, 3, 4]),
        C("black_equalizer", 0xE5, scale=(0, 10)),
        C("dynamic_contrast", 0xE4, levels=[0, 1, 2, 3]),
        C("low_latency", 0xEA, levels=[0, 1], note="Unlisted on some models"),
        C("crosshair_hw", 0xE9, levels=[0, 1, 2, 3], note="Unlisted on some models; software crosshair is the fallback"),
        C("eco_mode", 0xE1, levels=[0, 1, 2]),
        C("backlight_fine", 0xE3, scale=(0, 4095)),
    ]
    rules = COMMON_RULES + [
        ConflictRule("freesync_locks_overdrive", 0xE7, "warning", "Adaptive-Sync is ON, which locks Overdrive in Acer firmware.",
                     "Orbit will briefly switch Adaptive-Sync off, write Overdrive, then switch it back on.", state_code=0xE6, state_value=1),
        ConflictRule("overdrive_overshoot", 0xE7, "warning", "Extreme overdrive often causes inverse ghosting (bright coronas).",
                     "Normal is the cleanest setting at high refresh rates.", when=lambda v: v == 2),
        ConflictRule("freesync_vrb", 0xE6, "info", "Turning Adaptive-Sync on disables VRB strobing and locks Overdrive in the OSD.",
                     "Set Overdrive first, or let Orbit sequence it.", when=lambda v: v == 1),
        ConflictRule("bluelight_vrb", 0xE8, "info", "On some revisions 0xE8 shares the VRB slot and cannot run with Adaptive-Sync.",
                     when=lambda v: v is not None and v > 0, state_code=0xE6, state_value=1),
        ConflictRule("acm_pumping", 0xE4, "warning", "ACM shifts the backlight dynamically and causes brightness pumping.",
                     "Keep ACM off for stable luminance.", when=lambda v: v is None or v != 0),
        ConflictRule("black_boost_washout", 0xE5, "warning", "Black Boost above 6 lifts shadows to milky grey.",
                     "Stay between 0 and 4.", when=lambda v: v is not None and v > 6),
        ConflictRule("unlisted_e9", 0xE9, "caution", "0xE9 is not in the capabilities string (often reads 255).",
                     "Write carefully, or use the software crosshair."),
        ConflictRule("unlisted_ea", 0xEA, "caution", "0xEA is not in the capabilities string (often reads 255).",
                     "Verify the effect after writing."),
    ]
    return VendorPack(
        vendor_id="acer", name="Acer", pnp_codes={"ACR"},
        registers=registers, controls=controls, rules=rules,
        sequences=[GuardedSequence("overdrive", 0xE6, 1, 0, "Acer firmware locks Overdrive while Adaptive-Sync is on")],
        reset_picture=STANDARD_RESET_PICTURE + [(0xE4, 0), (0xE8, 0)],
        reset_gaming=[(0xE2, 0), (0xE4, 0), (0xE5, 0), (0xE6, 0), (0xE7, 1), (0xE6, 1)],
        notes="Gaming registers 0xE0-0xEA verified on Acer SA242Y P1. Other Acer models usually share the Realtek scaler map.",
        verified_models=["SA242Y P1 (ACR101B)"],
    )


def _lg() -> VendorPack:
    controls = standard_controls() + [C("input", 0xF4, note="LG uses 0xF4 with LG-specific input values")]
    controls = [c for c in controls if not (c.key == "input" and c.code == 0x60)]
    return VendorPack(
        vendor_id="lg", name="LG", pnp_codes={"GSM"},
        registers=[D(0xF4, "Input Select (LG)", "LG", "rw", "non_continuous", "LG input switch register", 0, 255,
                     {0x90: "HDMI-1", 0x91: "HDMI-2", 0xD0: "DisplayPort-1", 0xD1: "USB-C"}, vendor="LG", caution=True)],
        controls=controls, rules=list(COMMON_RULES),
        input_values={0x90: "HDMI-1", 0x91: "HDMI-2", 0xD0: "DisplayPort-1", 0xD1: "USB-C"}, input_code=0xF4,
        reset_picture=STANDARD_RESET_PICTURE,
        notes="Many LG UltraGear / UltraFine models ignore 0x60 writes and switch inputs through 0xF4 (community-reported).",
        source="community",
    )


def _simple(vendor_id: str, name: str, pnp: set[str], notes: str, **extra) -> VendorPack:
    return VendorPack(
        vendor_id=vendor_id, name=name, pnp_codes=pnp,
        controls=standard_controls(), rules=list(COMMON_RULES),
        reset_picture=STANDARD_RESET_PICTURE, notes=notes,
        source=extra.pop("source", "community"), **extra,
    )


def builtin_packs() -> list[VendorPack]:
    return [
        _acer(),
        _lg(),
        _simple("dell", "Dell / Alienware", {"DEL", "ALI"}, "Excellent MCCS compliance. USB-C input is 0x1B on most U-series models."),
        _simple("samsung", "Samsung", {"SAM", "SEC"}, "Enable 'DDC/CI' (sometimes under System > PC/AV mode) in the OSD before use. Odyssey models may restrict writes in Game mode."),
        _simple("asus", "ASUS / ROG", {"AUS", "ACI"}, "GameVisual presets map to 0xDC on many models; verify with the VCP scanner."),
        _simple("benq", "BenQ / ZOWIE", {"BNQ", "ZOW"}, "ZOWIE models expose picture modes on 0xDC; DyAc is not exposed over DDC on most firmware."),
        _simple("msi", "MSI", {"MSI"}, "Gaming OSD registers are vendor-specific; scan 0xE0-0xFF and save a user pack."),
        _simple("gigabyte", "Gigabyte / AORUS", {"GBT"}, "OSD Sidekick features use vendor registers; standard MCCS controls work."),
        _simple("hp", "HP / OMEN", {"HWP", "HPN"}, "Standard MCCS. Some models need DDC/CI enabled in the OSD."),
        _simple("lenovo", "Lenovo / Legion", {"LEN"}, "Standard MCCS."),
        _simple("viewsonic", "ViewSonic", {"VSC"}, "Standard MCCS. Elite models expose extra gaming registers."),
        _simple("aoc", "AOC / AGON", {"AOC"}, "Standard MCCS. Overdrive is often on a vendor register; scan to discover it."),
        _simple("philips", "Philips / Evnia", {"PHL"}, "Standard MCCS. SmartImage presets may map to 0xDC."),
        _simple("eizo", "EIZO", {"EIZ", "ENC"}, "Advanced calibration is USB-only; DDC covers brightness / contrast / input."),
        _simple("sony", "Sony / INZONE", {"SNY"}, "Standard MCCS."),
        _simple("xiaomi", "Xiaomi / Redmi", {"XMI"}, "Standard MCCS."),
        _simple("koorui", "KOORUI / HKC", {"KOS", "HKC"}, "Standard MCCS."),
        _simple("iiyama", "iiyama", {"IVM"}, "Standard MCCS."),
        _simple("nec", "NEC / Sharp NEC", {"NEC"}, "Excellent MCCS compliance including 6-axis color."),
        _simple("huawei", "Huawei", {"HUW"}, "Standard MCCS."),
        _simple("razer", "Razer", {"RZR"}, "Standard MCCS."),
    ]


def generic_pack() -> VendorPack:
    return VendorPack(
        vendor_id="generic", name="Generic MCCS", pnp_codes=set(),
        controls=standard_controls(), rules=list(COMMON_RULES),
        reset_picture=STANDARD_RESET_PICTURE,
        notes="Any DDC/CI monitor. Use the VCP scanner to discover extra registers and save them as a user pack.",
        source="builtin",
    )


def internal_pack() -> VendorPack:
    return VendorPack(
        vendor_id="internal", name="Built-in panel", pnp_codes=set(),
        notes="Laptop / all-in-one panels are controlled through the OS backlight API and the software color pipeline.",
        source="builtin",
    )
