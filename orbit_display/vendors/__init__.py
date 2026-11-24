"""Vendor pack registry: built-in packs + community/user JSON packs."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from ..core.models import NotFoundError, ValidationError, VCPDefinition
from ..core.vcp import STANDARD_CATALOG, generic_definition, parse_vcp_code
from .base import SEMANTIC_VOCABULARY, ConflictRule, GuardedSequence, SemanticControl, VendorPack
from .packs import builtin_packs, generic_pack, internal_pack

__all__ = [
    "SEMANTIC_VOCABULARY", "ConflictRule", "GuardedSequence", "SemanticControl", "VendorPack", "VendorRegistry",
]

_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,40}$")


def pack_from_json(data: dict[str, Any], *, source: str = "user") -> VendorPack:
    """Build a pack from the JSON schema documented in docs/VENDOR_PACKS.md."""
    if not isinstance(data, dict):
        raise ValidationError("Vendor pack must be a JSON object")
    vid = str(data.get("vendor_id", "")).strip().lower()
    if not _SAFE_ID.match(vid):
        raise ValidationError("vendor_id must be 1-41 chars of a-z, 0-9, '_' or '-'")
    regs: list[VCPDefinition] = []
    for r in data.get("registers") or []:
        code = parse_vcp_code(r.get("code"))
        regs.append(VCPDefinition(
            code=code,
            name=str(r.get("name", f"0x{code:02X}"))[:80],
            category=str(r.get("category", data.get("name", vid)))[:40],
            access=str(r.get("access", "rw")) if r.get("access") in ("rw", "ro", "wo") else "rw",
            value_type=str(r.get("value_type", "non_continuous" if r.get("values") else "continuous")),
            description=str(r.get("description", ""))[:240],
            min_value=int(r.get("min", 0)),
            max_value=int(r["max"]) if r.get("max") is not None else None,
            values={int(k, 0) if isinstance(k, str) else int(k): str(v) for k, v in (r.get("values") or {}).items()},
            vendor=str(data.get("name", vid)),
            caution=bool(r.get("caution", True)),
            destructive=bool(r.get("destructive", False)),
            requires_confirmation=bool(r.get("destructive", False)),
        ))
    from .packs import standard_controls
    controls = standard_controls() if data.get("include_standard_controls", True) else []
    for c in data.get("controls") or []:
        key = str(c.get("key", ""))
        if key not in SEMANTIC_VOCABULARY:
            raise ValidationError(f"Unknown control key '{key}'. Allowed: {', '.join(sorted(SEMANTIC_VOCABULARY))}")
        controls = [x for x in controls if x.key != key]
        controls.append(SemanticControl(
            key=key,
            code=parse_vcp_code(c.get("code")),
            levels=[int(v) for v in c["levels"]] if c.get("levels") is not None else None,
            labels=[str(v) for v in c["labels"]] if c.get("labels") is not None else None,
            scale=(int(c["scale"][0]), int(c["scale"][1])) if c.get("scale") else None,
            note=str(c.get("note", "")),
        ))
    seqs = [
        GuardedSequence(str(s["target"]), parse_vcp_code(s["guard_code"]), int(s["guard_on"]), int(s["guard_off"]), str(s.get("reason", "")))
        for s in (data.get("sequences") or [])
    ]
    return VendorPack(
        vendor_id=vid,
        name=str(data.get("name", vid))[:60],
        pnp_codes={str(p).upper()[:3] for p in (data.get("pnp_codes") or [])},
        registers=regs,
        controls=controls,
        sequences=seqs,
        input_values={int(k, 0) if isinstance(k, str) else int(k): str(v) for k, v in (data.get("input_values") or {}).items()},
        input_code=parse_vcp_code(data.get("input_code", 0x60)),
        reset_picture=[(parse_vcp_code(a), int(b)) for a, b in (data.get("reset_picture") or [])],
        reset_gaming=[(parse_vcp_code(a), int(b)) for a, b in (data.get("reset_gaming") or [])],
        notes=str(data.get("notes", ""))[:400],
        verified_models=[str(m) for m in (data.get("verified_models") or [])],
        source=source,
    )


class VendorRegistry:
    """Resolves the right pack for a monitor and answers catalog questions."""

    def __init__(self, user_dir: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        self._user_dir = Path(user_dir) if user_dir else None
        self._builtin = builtin_packs()
        self._generic = generic_pack()
        self._internal = internal_pack()
        self._user: list[VendorPack] = []
        self.load_errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        with self._lock:
            self._user = []
            self.load_errors = []
            if not self._user_dir or not self._user_dir.exists():
                return
            for path in sorted(self._user_dir.glob("*.json")):
                try:
                    self._user.append(pack_from_json(json.loads(path.read_text(encoding="utf-8")), source="user"))
                except Exception as exc:  # keep going; surface in diagnostics
                    self.load_errors.append(f"{path.name}: {exc}")

    @property
    def packs(self) -> list[VendorPack]:
        with self._lock:
            return list(self._user) + list(self._builtin) + [self._generic, self._internal]

    def get(self, vendor_id: str) -> VendorPack:
        vid = (vendor_id or "").lower()
        for p in self.packs:
            if p.vendor_id == vid:
                return p
        raise NotFoundError(f"Vendor pack '{vendor_id}' not found")

    def resolve(self, pnp_code: str, *, is_internal: bool = False) -> VendorPack:
        if is_internal:
            return self._internal
        code = (pnp_code or "").upper()
        for p in self.packs:  # user packs win over built-ins
            if code and code in p.pnp_codes:
                return p
        return self._generic

    # ------------------------------------------------------------------ catalog
    def definition(self, code: int, pack: VendorPack | None = None) -> VCPDefinition:
        if pack is not None:
            reg = pack.register(code)
            if reg is not None:
                return reg
        return STANDARD_CATALOG.get(code) or generic_definition(code)

    def catalog(self, pack: VendorPack | None = None) -> list[VCPDefinition]:
        merged = dict(STANDARD_CATALOG)
        if pack is not None:
            for r in pack.registers:
                merged[r.code] = r
        return [merged[k] for k in sorted(merged)]

    def check_conflicts(self, pack: VendorPack, code: Any, value: int | None, state: dict[int, int]) -> dict[str, Any]:
        c = parse_vcp_code(code)
        d = self.definition(c, pack)
        warnings: list[dict[str, str]] = []
        recs: list[str] = []
        for rule in pack.rules:
            if rule.code == c and rule.matches(value, state):
                warnings.append({"level": rule.level, "code": rule.rule_id, "message": rule.message})
                if rule.recommendation:
                    recs.append(rule.recommendation)
        if d.destructive:
            warnings.append({"level": "danger", "code": "destructive", "message": f"0x{c:02X} ({d.name}) is destructive."})
            recs.append("Pass confirm_destructive=true after the user confirms.")
        if d.caution and not any(w["level"] == "caution" for w in warnings):
            warnings.append({"level": "caution", "code": "undocumented_register", "message": f"0x{c:02X} is a vendor register; behaviour varies by model."})
        seq = next((s for s in pack.sequences if (ctl := pack.control(s.target_key)) and ctl.code == c), None)
        return {
            "code": c,
            "code_hex": f"0x{c:02X}",
            "name": d.name,
            "value": value,
            "vendor": pack.vendor_id,
            "caution": d.caution or any(w["level"] in ("caution", "danger") for w in warnings),
            "destructive": d.destructive,
            "requires_confirmation": d.requires_confirmation,
            "guarded_sequence": seq.reason if seq else "",
            "has_warnings": bool(warnings),
            "warnings": warnings,
            "recommendations": recs,
        }

    def save_user_pack(self, data: dict[str, Any]) -> VendorPack:
        if self._user_dir is None:
            raise ValidationError("User vendor pack directory is not configured")
        pack = pack_from_json(data, source="user")
        self._user_dir.mkdir(parents=True, exist_ok=True)
        (self._user_dir / f"{pack.vendor_id}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        self.reload()
        return self.get(pack.vendor_id)

    def delete_user_pack(self, vendor_id: str) -> bool:
        if self._user_dir is None:
            return False
        vid = (vendor_id or "").lower()
        if not _SAFE_ID.match(vid):
            raise ValidationError("Invalid vendor id")
        path = self._user_dir / f"{vid}.json"
        if not path.exists():
            raise NotFoundError(f"User pack '{vendor_id}' not found")
        path.unlink()
        self.reload()
        return True
