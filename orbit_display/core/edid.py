"""EDID + MCCS capabilities parsing, and a PNP manufacturer database."""

from __future__ import annotations

import math
import re
from typing import Any

# 3-letter PNP id -> brand. Covers the overwhelming majority of retail monitors and laptop panels.
PNP_VENDORS: dict[str, str] = {
    "ACR": "Acer", "ACI": "ASUS", "AUS": "ASUS", "DEL": "Dell", "DELL": "Dell",
    "GSM": "LG", "LGD": "LG Display", "SAM": "Samsung", "SEC": "Samsung", "SDC": "Samsung Display",
    "BNQ": "BenQ", "MSI": "MSI", "GBT": "Gigabyte", "HWP": "HP", "HPN": "HP",
    "LEN": "Lenovo", "VSC": "ViewSonic", "AOC": "AOC", "PHL": "Philips", "SNY": "Sony",
    "EIZ": "EIZO", "ENC": "EIZO", "NEC": "NEC", "IVM": "iiyama", "HKC": "HKC", "KOS": "KOORUI",
    "XMI": "Xiaomi", "HSD": "HannStar", "HSP": "HannStar", "APP": "Apple", "MSF": "Microsoft",
    "CMN": "Chimei Innolux", "CMO": "Chimei Innolux", "BOE": "BOE", "AUO": "AU Optronics",
    "SHP": "Sharp", "IVO": "InfoVision", "TMA": "Tianma", "PNP": "Generic", "RZR": "Razer",
    "ALI": "Alienware", "HUW": "Huawei", "FUS": "Fujitsu", "TCL": "TCL", "HIS": "Hisense",
    "VIZ": "Vizio", "PRT": "Princeton", "MEI": "Panasonic", "PNR": "Planar", "WAC": "Wacom",
    "ZOW": "BenQ ZOWIE", "INN": "Innocn", "SCT": "Sceptre", "ONN": "onn.", "PCK": "Pixio",
    "MAG": "MAG", "CTX": "CTX", "CPQ": "Compaq", "GWY": "Gateway", "ELO": "Elo Touch",
}

# Panel makers mostly seen on built-in laptop screens (no DDC/CI).
INTERNAL_PANEL_MAKERS = {"CMN", "CMO", "BOE", "AUO", "LGD", "SDC", "SHP", "IVO", "TMA", "APP"}


def vendor_name(pnp: str) -> str:
    return PNP_VENDORS.get((pnp or "").upper(), pnp.upper() if pnp else "Unknown")


def parse_edid(raw: bytes) -> dict[str, Any]:
    """Parse a 128/256-byte VESA EDID blob."""
    info: dict[str, Any] = {
        "manufacturer_code": "",
        "product_code": "",
        "serial_dword": 0,
        "serial_number": "",
        "friendly_name": "",
        "manufacture_week": None,
        "manufacture_year": None,
        "width_cm": 0,
        "height_cm": 0,
        "diagonal_in": 0.0,
        "gamma": 2.2,
        "edid_version": "",
        "digital": True,
    }
    if not raw or len(raw) < 128:
        return info
    if raw[0:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return info

    mfg_raw = (raw[8] << 8) | raw[9]
    info["manufacturer_code"] = "".join(chr(((mfg_raw >> s) & 0x1F) + 64) for s in (10, 5, 0))
    info["product_code"] = f"{int.from_bytes(raw[10:12], 'little'):04X}"
    info["serial_dword"] = int.from_bytes(raw[12:16], "little")
    week, year = raw[16], raw[17]
    if 1 <= week <= 54:
        info["manufacture_week"] = week
    if year > 0:
        info["manufacture_year"] = 1990 + year
    info["edid_version"] = f"{raw[18]}.{raw[19]}"
    info["digital"] = bool(raw[20] & 0x80)
    info["width_cm"] = int(raw[21])
    info["height_cm"] = int(raw[22])
    if info["width_cm"] and info["height_cm"]:
        info["diagonal_in"] = round(math.hypot(info["width_cm"], info["height_cm"]) / 2.54, 1)
    if raw[23] != 0xFF:
        info["gamma"] = round((raw[23] + 100) / 100.0, 2)

    for offset in (54, 72, 90, 108):
        block = raw[offset:offset + 18]
        if len(block) < 18 or block[0] or block[1] or block[2]:
            continue
        tag = block[3]
        text = block[5:18].split(b"\n", 1)[0].split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
        if tag == 0xFC and text:
            info["friendly_name"] = text
        elif tag == 0xFF and text:
            info["serial_number"] = text
    return info


def parse_capabilities(caps_raw: str) -> dict[str, Any]:
    """Parse an MCCS capabilities string: ``(prot(monitor)type(lcd)model(X)cmds(..)vcp(10 14(05 06) ..)mccs_ver(2.2))``."""
    result: dict[str, Any] = {"model": "", "type": "", "mccs_ver": "", "cmds": [], "vcp_codes": [], "vcp_values": {}}
    if not caps_raw:
        return result

    for key, field_name in (("model", "model"), ("type", "type"), ("mccs_ver", "mccs_ver")):
        m = re.search(rf"\b{key}\(([^)]+)\)", caps_raw, re.IGNORECASE)
        if m:
            result[field_name] = m.group(1).strip()

    m_cmds = re.search(r"cmds\(([^)]+)\)", caps_raw, re.IGNORECASE)
    if m_cmds:
        for tok in m_cmds.group(1).split():
            try:
                result["cmds"].append(int(tok, 16))
            except ValueError:
                pass

    idx = caps_raw.lower().find("vcp(")
    if idx == -1:
        return result
    start = idx + 4
    depth, pos = 1, start
    while pos < len(caps_raw) and depth > 0:
        if caps_raw[pos] == "(":
            depth += 1
        elif caps_raw[pos] == ")":
            depth -= 1
        pos += 1
    inner = caps_raw[start:pos - 1]

    codes: list[int] = []
    values: dict[int, list[int]] = {}
    i, n = 0, len(inner)
    while i < n:
        while i < n and inner[i].isspace():
            i += 1
        if i >= n:
            break
        j = i
        while j < n and not inner[j].isspace() and inner[j] not in "()":
            j += 1
        tok, i = inner[i:j], j
        if not tok:
            i += 1
            continue
        try:
            code = int(tok, 16)
        except ValueError:
            continue
        if code not in codes:
            codes.append(code)
        while i < n and inner[i].isspace():
            i += 1
        if i < n and inner[i] == "(":
            end_p = inner.find(")", i + 1)
            if end_p != -1:
                vals = []
                for vt in inner[i + 1:end_p].split():
                    try:
                        vals.append(int(vt, 16))
                    except ValueError:
                        pass
                values[code] = vals
                i = end_p + 1
    result["vcp_codes"] = codes
    result["vcp_values"] = values
    return result
