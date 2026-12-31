"""Vendor pack registry: which pack belongs to a monitor, and what to know before a write."""

from __future__ import annotations

from typing import Any

from ..core.models import NotFoundError, VCPDefinition
from ..core.vcp import STANDARD_CATALOG, generic_definition, parse_vcp_code
from .base import SEMANTIC_VOCABULARY, ConflictRule, GuardedSequence, SemanticControl, VendorPack
from .packs import builtin_packs, generic_pack, internal_pack

__all__ = [
    "SEMANTIC_VOCABULARY", "ConflictRule", "GuardedSequence", "SemanticControl", "VendorPack", "VendorRegistry",
]


class VendorRegistry:
    """Resolves the right pack for a monitor."""

    def __init__(self) -> None:
        self._generic = generic_pack()
        self._internal = internal_pack()
        self.packs: list[VendorPack] = [*builtin_packs(), self._generic, self._internal]

    def get(self, vendor_id: str) -> VendorPack:
        vid = (vendor_id or "").lower()
        for p in self.packs:
            if p.vendor_id == vid:
                return p
        raise NotFoundError(f"Unknown monitor brand '{vendor_id}'")

    def resolve(self, pnp_code: str, *, is_internal: bool = False) -> VendorPack:
        if is_internal:
            return self._internal
        code = (pnp_code or "").upper()
        for p in self.packs:
            if code and code in p.pnp_codes:
                return p
        return self._generic

    def definition(self, code: int, pack: VendorPack | None = None) -> VCPDefinition:
        if pack is not None:
            reg = pack.register(code)
            if reg is not None:
                return reg
        return STANDARD_CATALOG.get(code) or generic_definition(code)

    def check_conflicts(self, pack: VendorPack, code: Any, value: int | None, state: dict[int, int]) -> dict[str, Any]:
        """Warnings the user should see for this write. ``state`` holds the live values the rules depend on."""
        c = parse_vcp_code(code)
        d = self.definition(c, pack)
        warnings = [{"level": r.level, "code": r.rule_id, "message": r.message}
                    for r in pack.rules if r.code == c and r.matches(value, state)]
        if d.destructive:
            warnings.append({"level": "danger", "code": "destructive", "message": f"{d.name} can't be undone."})
        seq = next((s for s in pack.sequences if (ctl := pack.control(s.target_key)) and ctl.code == c), None)
        return {
            "code": c,
            "value": value,
            "destructive": d.destructive,
            "guarded_sequence": seq.reason if seq else "",
            "has_warnings": bool(warnings),
            "warnings": warnings,
        }
