"""VESA MCCS 2.2a VCP catalog (vendor-neutral) and helpers.

Vendor-specific registers (0xE0-0xFF and friends) live in ``orbit_display.vendors``.
"""

from __future__ import annotations

from typing import Any

from .models import ValidationError, VCPDefinition

D = VCPDefinition

INPUT_SOURCES: dict[int, str] = {
    0x01: "VGA-1", 0x02: "VGA-2", 0x03: "DVI-1", 0x04: "DVI-2",
    0x05: "Composite-1", 0x06: "Composite-2", 0x07: "S-Video-1", 0x08: "S-Video-2",
    0x09: "Tuner-1", 0x0A: "Tuner-2", 0x0B: "Tuner-3", 0x0C: "Component-1",
    0x0D: "Component-2", 0x0E: "Component-3", 0x0F: "DisplayPort-1", 0x10: "DisplayPort-2",
    0x11: "HDMI-1", 0x12: "HDMI-2", 0x13: "HDMI-3", 0x14: "HDMI-4",
    0x1B: "USB-C / Thunderbolt", 0x1C: "USB-C 2",
}

INPUT_ALIASES: dict[str, int] = {
    "vga": 0x01, "vga1": 0x01, "vga2": 0x02,
    "dvi": 0x03, "dvi1": 0x03, "dvi2": 0x04,
    "dp": 0x0F, "dp1": 0x0F, "displayport": 0x0F, "displayport1": 0x0F,
    "dp2": 0x10, "displayport2": 0x10,
    "hdmi": 0x11, "hdmi1": 0x11, "hdmi2": 0x12, "hdmi3": 0x13, "hdmi4": 0x14,
    "usbc": 0x1B, "usb-c": 0x1B, "typec": 0x1B, "thunderbolt": 0x1B, "usbc2": 0x1C,
}

_STANDARD: list[VCPDefinition] = [
    D(0x02, "New Control Value", "Status", "rw", "non_continuous", "Signals that a control value changed", 0, 255),
    D(0x04, "Restore Factory Defaults", "Factory", "wo", "non_continuous", "Restore every setting to factory defaults", 0, 1, {1: "Restore"}, destructive=True, requires_confirmation=True),
    D(0x05, "Restore Brightness & Contrast", "Factory", "wo", "non_continuous", "Restore luminance and contrast", 0, 1, {1: "Restore"}, destructive=True, requires_confirmation=True),
    D(0x06, "Restore Geometry", "Factory", "wo", "non_continuous", "Restore geometry defaults", 0, 1, {1: "Restore"}, destructive=True, requires_confirmation=True),
    D(0x08, "Restore Color", "Factory", "wo", "non_continuous", "Restore color defaults", 0, 1, {1: "Restore"}, destructive=True, requires_confirmation=True),
    D(0x0A, "Restore TV Defaults", "Factory", "wo", "non_continuous", "Restore TV / audio defaults", 0, 1, {1: "Restore"}, destructive=True, requires_confirmation=True),
    D(0x0B, "Color Temperature Increment", "Color", "ro", "continuous", "Kelvin step size for 0x0C", 0, 65535),
    D(0x0C, "Color Temperature Request", "Color", "rw", "continuous", "Requested color temperature step", 0, 63),
    D(0x0E, "Clock", "Geometry", "rw", "continuous", "ADC sampling clock (analog inputs)", 0, 100),
    D(0x10, "Brightness", "Picture", "rw", "continuous", "Backlight luminance", 0, 100),
    D(0x12, "Contrast", "Picture", "rw", "continuous", "Panel contrast", 0, 100),
    D(0x14, "Color Preset", "Color", "rw", "non_continuous", "Color temperature preset", 0, 15, {
        1: "sRGB", 2: "Native", 3: "4000K", 4: "5000K", 5: "6500K", 6: "7500K",
        7: "8200K", 8: "9300K", 9: "10000K", 10: "11500K", 11: "User 1", 12: "User 2", 13: "User 3",
    }),
    D(0x16, "Red Gain", "Color", "rw", "continuous", "Red white-balance gain", 0, 100),
    D(0x18, "Green Gain", "Color", "rw", "continuous", "Green white-balance gain", 0, 100),
    D(0x1A, "Blue Gain", "Color", "rw", "continuous", "Blue white-balance gain", 0, 100),
    D(0x1E, "Auto Setup", "Geometry", "wo", "non_continuous", "Auto geometry / clock setup", 0, 2),
    D(0x52, "Active Control", "Status", "ro", "non_continuous", "Active control FIFO", 0, 255),
    D(0x59, "Saturation Red", "6-Axis", "rw", "continuous", "Red saturation", 0, 100),
    D(0x5A, "Saturation Yellow", "6-Axis", "rw", "continuous", "Yellow saturation", 0, 100),
    D(0x5B, "Saturation Green", "6-Axis", "rw", "continuous", "Green saturation", 0, 100),
    D(0x5C, "Saturation Cyan", "6-Axis", "rw", "continuous", "Cyan saturation", 0, 100),
    D(0x5D, "Saturation Blue", "6-Axis", "rw", "continuous", "Blue saturation", 0, 100),
    D(0x5E, "Saturation Magenta", "6-Axis", "rw", "continuous", "Magenta saturation", 0, 100),
    D(0x60, "Input Source", "Input", "rw", "non_continuous", "Active video input", 0, 255, dict(INPUT_SOURCES)),
    D(0x62, "Speaker Volume", "Audio", "rw", "continuous", "Speaker / headphone volume", 0, 100),
    D(0x6C, "Red Black Level", "Color", "rw", "continuous", "Red offset", 0, 100),
    D(0x6E, "Green Black Level", "Color", "rw", "continuous", "Green offset", 0, 100),
    D(0x70, "Blue Black Level", "Color", "rw", "continuous", "Blue offset", 0, 100),
    D(0x72, "Gamma", "Picture", "rw", "non_continuous", "Gamma curve", 0, 255, {80: "1.8", 100: "2.0", 120: "2.2", 140: "2.4", 160: "2.6"}),
    D(0x86, "Display Scaling", "Picture", "rw", "non_continuous", "Image scaling / aspect", 0, 255, {1: "No scaling", 2: "Max image", 3: "Max vertical", 4: "Max horizontal", 5: "Max (aspect)"}),
    D(0x87, "Sharpness", "Picture", "rw", "continuous", "Edge sharpness", 0, 100),
    D(0x8A, "Color Saturation", "Picture", "rw", "continuous", "Global saturation", 0, 100),
    D(0x8D, "Audio Mute", "Audio", "rw", "non_continuous", "Mute / unmute", 0, 2, {1: "Muted", 2: "Unmuted"}),
    D(0x90, "Hue", "Picture", "rw", "continuous", "Global hue", 0, 100),
    D(0x9B, "Hue Red", "6-Axis", "rw", "continuous", "Red hue shift", 0, 100),
    D(0x9C, "Hue Yellow", "6-Axis", "rw", "continuous", "Yellow hue shift", 0, 100),
    D(0x9D, "Hue Green", "6-Axis", "rw", "continuous", "Green hue shift", 0, 100),
    D(0x9E, "Hue Cyan", "6-Axis", "rw", "continuous", "Cyan hue shift", 0, 100),
    D(0x9F, "Hue Blue", "6-Axis", "rw", "continuous", "Blue hue shift", 0, 100),
    D(0xA0, "Hue Magenta", "6-Axis", "rw", "continuous", "Magenta hue shift", 0, 100),
    D(0xAA, "Screen Orientation", "Telemetry", "ro", "non_continuous", "Panel orientation", 0, 255, {1: "0°", 2: "90°", 3: "180°", 4: "270°"}),
    D(0xAC, "Horizontal Frequency", "Telemetry", "ro", "continuous", "Horizontal scan frequency", 0, 65535),
    D(0xAE, "Vertical Frequency", "Telemetry", "ro", "continuous", "Refresh rate in 0.01 Hz", 0, 65535),
    D(0xB2, "Sub-Pixel Layout", "Telemetry", "ro", "non_continuous", "Panel sub-pixel geometry", 0, 255, {1: "RGB vertical", 2: "RGB horizontal", 3: "BGR vertical", 4: "BGR horizontal"}),
    D(0xB6, "Display Technology", "Telemetry", "ro", "non_continuous", "Panel technology", 0, 255, {1: "CRT (shadow mask)", 3: "LCD (TFT)", 5: "Plasma", 6: "OLED", 7: "EL"}),
    D(0xC0, "Usage Hours", "Telemetry", "ro", "continuous", "Cumulative power-on hours", 0, 65535),
    D(0xC6, "Application Enable Key", "Telemetry", "ro", "non_continuous", "Manufacturer application key", 0, 255),
    D(0xC8, "Controller ID", "Telemetry", "ro", "non_continuous", "Scaler / controller id", 0, 65535),
    D(0xC9, "Firmware Level", "Telemetry", "ro", "continuous", "Scaler firmware version", 0, 65535),
    D(0xCA, "OSD Lock", "OSD", "rw", "non_continuous", "Lock the monitor's buttons / OSD", 0, 2, {1: "Locked", 2: "Unlocked"}),
    D(0xCC, "OSD Language", "OSD", "rw", "non_continuous", "On-screen display language", 0, 40, {
        1: "Chinese (Trad.)", 2: "English", 3: "French", 4: "German", 5: "Italian", 6: "Japanese",
        7: "Korean", 8: "Portuguese (PT)", 9: "Russian", 10: "Spanish", 11: "Swedish", 12: "Turkish",
        13: "Chinese (Simp.)", 14: "Portuguese (BR)", 15: "Arabic", 16: "Bulgarian", 17: "Croatian",
        18: "Czech", 19: "Danish", 20: "Dutch", 21: "Estonian", 22: "Finnish", 23: "Greek",
        24: "Hebrew", 25: "Hindi", 26: "Hungarian", 27: "Latvian", 28: "Lithuanian",
        29: "Norwegian", 30: "Polish", 31: "Romanian", 32: "Serbian", 33: "Slovak",
        34: "Slovenian", 35: "Thai", 36: "Ukrainian", 37: "Vietnamese",
    }),
    D(0xD6, "Power Mode", "Power", "rw", "non_continuous", "DPMS power state", 1, 5, {1: "On", 2: "Standby", 3: "Suspend", 4: "Off", 5: "Hard off"}),
    D(0xDC, "Display Mode", "Picture", "rw", "non_continuous", "MCCS application / picture mode", 0, 15, {
        0: "Standard", 1: "Productivity", 2: "Mixed", 3: "Movie", 4: "User", 5: "Games",
        6: "Sports", 7: "Professional", 8: "Standard (low)", 9: "Demonstration", 0xF0: "Dynamic contrast",
    }),
    D(0xDF, "MCCS Version", "Telemetry", "ro", "continuous", "MCCS spec version (0x0202 = 2.2)", 0, 65535),
]

STANDARD_CATALOG: dict[int, VCPDefinition] = {d.code: d for d in _STANDARD}


def parse_vcp_code(code: Any) -> int:
    """Parse ``0xE7`` / ``E7`` / ``231`` / ``231`` int into 0..255."""
    if isinstance(code, bool):
        raise ValidationError(f"{code!r} is not a valid setting number")
    if isinstance(code, int):
        val = code
    elif isinstance(code, str):
        s = code.strip()
        if not s:
            raise ValidationError("The setting number is empty")
        try:
            if s.lower().startswith("0x"):
                val = int(s, 16)
            elif any(ch in "abcdefABCDEF" for ch in s):
                val = int(s, 16)
            else:
                val = int(s, 10)
        except ValueError as exc:
            raise ValidationError(f"{code!r} is not a valid setting number") from exc
    else:
        raise ValidationError(f"{code!r} is not a valid setting number")
    if not 0 <= val <= 255:
        raise ValidationError(f"The setting number must be between 0 and 255 (got {val})")
    return val


def parse_input_source(value: Any) -> int:
    """Accept ``hdmi1`` / ``dp`` / ``usbc`` / ``0x11`` / ``17``."""
    if isinstance(value, str):
        alias = INPUT_ALIASES.get(value.strip().lower().replace(" ", ""))
        if alias is not None:
            return alias
        try:
            return parse_vcp_code(value)
        except ValidationError as exc:
            raise ValidationError(f"Unknown input {value!r}. Use hdmi1, hdmi2, dp1, dp2, usbc or vga.") from exc
    if isinstance(value, bool) or value is None:
        raise ValidationError(f"Unknown input {value!r}")
    v = int(value)
    if not 0 <= v <= 255:
        raise ValidationError(f"Unknown input {v}")
    return v


def generic_definition(code: int) -> VCPDefinition:
    """Definition for a code nobody documented yet."""
    if code >= 0xE0:
        return D(code, "Maker's own setting", "Manufacturer", "rw", "continuous", "", 0, 65535, vendor="Unknown", caution=True)
    return D(code, "Other setting", "Other", "rw", "continuous", "", 0, 65535)
