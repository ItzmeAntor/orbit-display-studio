import pytest

from orbit_display.core.models import ValidationError
from orbit_display.vendors import SEMANTIC_VOCABULARY, VendorRegistry


def test_resolve():
    r = VendorRegistry()
    assert r.resolve("ACR").vendor_id == "acer"
    assert r.resolve("DEL").vendor_id == "dell"
    assert r.resolve("ACI").vendor_id == "asus"
    assert r.resolve("ZZZ").vendor_id == "generic"
    assert r.resolve("ACR", is_internal=True).vendor_id == "internal"


def test_encode_decode():
    acer = VendorRegistry().get("acer")
    od = acer.control("overdrive")
    assert od.encode(2) == 2 and od.decode(1) == 1
    with pytest.raises(ValidationError):
        od.encode(9)
    bl = acer.control("backlight_fine")
    assert bl.encode(100) == 4095 and bl.decode(4095) == 100


def test_acer_conflicts():
    r = VendorRegistry()
    acer = r.get("acer")
    res = r.check_conflicts(acer, 0xE7, 2, {0xE6: 1})
    codes = {w["code"] for w in res["warnings"]}
    assert {"freesync_locks_overdrive", "overdrive_overshoot"} <= codes and res["guarded_sequence"]
    assert r.check_conflicts(acer, 0x04, 1, {})["destructive"]
    assert not r.check_conflicts(r.get("dell"), 0x10, 50, {})["has_warnings"]


def test_warnings_and_labels_are_plain_words():
    """Everything a user can see: no register codes, and no warning that only says a setting is undocumented."""
    r = VendorRegistry()
    seen = [v["label"] for v in SEMANTIC_VOCABULARY.values()]
    for pack in r.packs:
        for c in pack.controls:
            assert "code_hex" not in c.to_dict()
            seen += [c.note, *(c.labels or [])]
            for value in (0, 1, 2, 9):
                seen += [w["message"] for w in r.check_conflicts(pack, c.code, value, {0xE6: 1})["warnings"]]
    assert not [t for t in seen if "0x" in t or "register" in t.lower() or "vcp" in t.lower()]
    acer = r.get("acer")
    assert not r.check_conflicts(acer, 0xE6, 1, {})["has_warnings"]   # Adaptive-Sync just works
    assert not r.check_conflicts(acer, 0xEA, 1, {})["has_warnings"]
