import pytest

from orbit_display.core.color import build_ramp, build_ramp16, kelvin_to_rgb
from orbit_display.core.edid import parse_capabilities, parse_edid, vendor_name
from orbit_display.core.models import ColorLUT, Profile, ValidationError
from orbit_display.core.vcp import parse_input_source, parse_vcp_code


def make_edid(mfg="ACR", product=0x101B, name="SA242Y P1"):
    b = bytearray(128)
    b[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    v = ((ord(mfg[0]) - 64) << 10) | ((ord(mfg[1]) - 64) << 5) | (ord(mfg[2]) - 64)
    b[8], b[9] = v >> 8, v & 0xFF
    b[10:12] = product.to_bytes(2, "little")
    b[17], b[18], b[19], b[20], b[21], b[22], b[23] = 33, 1, 4, 0x80, 53, 30, 120
    b[57] = 0xFC
    b[59:59 + len(name) + 1] = name.encode() + b"\n"
    return bytes(b)


def test_edid():
    e = parse_edid(make_edid())
    assert e["manufacturer_code"] == "ACR" and e["product_code"] == "101B"
    assert e["friendly_name"] == "SA242Y P1" and e["manufacture_year"] == 2023
    assert e["diagonal_in"] == pytest.approx(24.0, abs=0.3) and e["gamma"] == 2.2
    assert parse_edid(b"garbage")["manufacturer_code"] == ""
    assert vendor_name("GSM") == "LG"


def test_capabilities():
    c = parse_capabilities("(prot(monitor)type(lcd)model(XV272U)cmds(01 02)vcp(10 14(05 06 08) 60(0F 11) E7)mccs_ver(2.2))")
    assert c["model"] == "XV272U" and c["mccs_ver"] == "2.2"
    assert c["vcp_codes"] == [0x10, 0x14, 0x60, 0xE7]
    assert c["vcp_values"][0x14] == [5, 6, 8]


@pytest.mark.parametrize("raw,val", [("0xE7", 0xE7), ("e7", 0xE7), ("231", 231), (16, 16)])
def test_vcp_code(raw, val):
    assert parse_vcp_code(raw) == val


@pytest.mark.parametrize("bad", ["", "0x1FF", True, None, 3.5, "zz"])
def test_vcp_code_bad(bad):
    with pytest.raises(ValidationError):
        parse_vcp_code(bad)


def test_input_aliases():
    assert parse_input_source("HDMI 2") == 0x12
    assert parse_input_source("usb-c") == 0x1B
    assert parse_input_source("0x0F") == 0x0F


def test_ramp():
    ident = build_ramp16(ColorLUT())
    assert ident[0][0] == 0 and ident[0][255] == 65535
    warm = build_ramp(ColorLUT(enabled=True, color_temp_k=3500))
    assert warm[2][255] < warm[0][255]
    assert kelvin_to_rgb(6500) == pytest.approx((1, 1, 1), abs=0.02)


def test_lut_validation_and_clamp():
    lut = ColorLUT.from_any({"enabled": True, "brightness": 500, "gamma": 9})
    assert lut.brightness == 120 and lut.gamma == 2.8
    with pytest.raises(ValidationError):
        ColorLUT.from_any({"brightness": "bright"})


def test_profile_legacy_import():
    p = Profile.from_dict({"name": "Old", "vcp_settings": {"0xE7": 1}, "software_lut": {"enabled": True}, "aim_point": {"size": 20}})
    assert p.vcp == {"0xE7": 1} and p.lut.enabled and p.crosshair["size"] == 20
