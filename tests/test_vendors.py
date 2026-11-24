import pytest

from orbit_display.core.models import NotFoundError, ValidationError
from orbit_display.vendors import VendorRegistry


def test_resolve(tmp_path):
    r = VendorRegistry(tmp_path)
    assert r.resolve("ACR").vendor_id == "acer"
    assert r.resolve("DEL").vendor_id == "dell"
    assert r.resolve("ACI").vendor_id == "asus"
    assert r.resolve("ZZZ").vendor_id == "generic"
    assert r.resolve("ACR", is_internal=True).vendor_id == "internal"


def test_encode_decode(tmp_path):
    acer = VendorRegistry(tmp_path).get("acer")
    od = acer.control("overdrive")
    assert od.encode(2) == 2 and od.decode(1) == 1
    with pytest.raises(ValidationError):
        od.encode(9)
    bl = acer.control("backlight_fine")
    assert bl.encode(100) == 4095 and bl.decode(4095) == 100


def test_acer_conflicts(tmp_path):
    r = VendorRegistry(tmp_path)
    acer = r.get("acer")
    res = r.check_conflicts(acer, 0xE7, 2, {0xE6: 1})
    codes = {w["code"] for w in res["warnings"]}
    assert {"freesync_locks_overdrive", "overdrive_overshoot"} <= codes and res["guarded_sequence"]
    assert r.check_conflicts(acer, 0x04, 1, {})["destructive"]
    assert not r.check_conflicts(r.get("dell"), 0x10, 50, {})["has_warnings"]


def test_user_pack(tmp_path):
    r = VendorRegistry(tmp_path)
    pack = r.save_user_pack({
        "vendor_id": "msi-custom", "name": "MSI custom", "pnp_codes": ["MSI"],
        "registers": [{"code": "0xE0", "name": "Response time", "values": {"0": "Normal", "1": "Fast"}}],
        "controls": [{"key": "overdrive", "code": "0xE0", "levels": [0, 1]}],
    })
    assert r.resolve("MSI").vendor_id == "msi-custom"
    assert pack.control("overdrive").code == 0xE0 and pack.control("brightness") is not None
    (tmp_path / "broken.json").write_text("{nope", encoding="utf-8")
    r.reload()
    assert any("broken.json" in e for e in r.load_errors)
    assert r.delete_user_pack("msi-custom")
    with pytest.raises(NotFoundError):
        r.delete_user_pack("msi-custom")


def test_user_pack_validation(tmp_path):
    r = VendorRegistry(tmp_path)
    with pytest.raises(ValidationError):
        r.save_user_pack({"vendor_id": "../evil"})
    with pytest.raises(ValidationError):
        r.save_user_pack({"vendor_id": "ok", "controls": [{"key": "self_destruct", "code": 1}]})
