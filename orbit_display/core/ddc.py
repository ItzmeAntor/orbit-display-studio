"""Platform-independent DDC/CI engine: caching, batching, pacing, retries, verification."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .models import ConfirmationRequiredError, UnsupportedFeatureError, ValidationError, VCPReading, VCPScan
from .edid import parse_capabilities
from .vcp import parse_vcp_code


class DDCEngine:
    VCP_TTL = 1.5
    CAPS_TTL = 180.0

    def __init__(self, transport: Any, describe: Callable[[str, int], Any]) -> None:
        """``describe(device_name, code) -> VCPDefinition`` lets the vendor pack name registers."""
        self.transport = transport
        self._describe = describe
        self._lock = threading.RLock()
        self._vcp: dict[tuple[str, int], tuple[float, VCPReading]] = {}
        self._caps: dict[str, tuple[float, str, dict[str, Any]]] = {}
        self.stats = {"reads": 0, "writes": 0, "cache_hits": 0, "retries": 0, "failures": 0}

    @staticmethod
    def _norm(dev: str) -> str:
        return (dev or "").strip().upper()

    def invalidate(self, device_name: str | None = None, code: int | None = None) -> None:
        with self._lock:
            if device_name is None:
                self._vcp.clear()
                return
            n = self._norm(device_name)
            for key in [k for k in self._vcp if k[0] == n and (code is None or k[1] == code)]:
                self._vcp.pop(key, None)

    def cache_sizes(self) -> dict[str, int]:
        with self._lock:
            return {"vcp": len(self._vcp), "capabilities": len(self._caps)}

    # ------------------------------------------------------------------ capabilities
    def capabilities(self, device_name: str, *, force: bool = False) -> tuple[str, dict[str, Any]]:
        n = self._norm(device_name)
        now = time.monotonic()
        with self._lock:
            hit = self._caps.get(n)
            if hit and not force and now - hit[0] < self.CAPS_TTL:
                return hit[1], dict(hit[2])
            try:
                raw = self.transport.capabilities(device_name) or ""
            except Exception:
                raw = ""
            parsed = parse_capabilities(raw)
            self._caps[n] = (now, raw, parsed)
            return raw, dict(parsed)

    def cached_capabilities(self, device_name: str) -> tuple[str, dict[str, Any]] | None:
        with self._lock:
            hit = self._caps.get(self._norm(device_name))
            if hit and time.monotonic() - hit[0] < self.CAPS_TTL:
                return hit[1], dict(hit[2])
        return None

    # ------------------------------------------------------------------ reads
    def _reading(self, device_name: str, code: int, ok: bool, cur: int, mx: int, vtype: int) -> VCPReading:
        d = self._describe(device_name, code)
        return VCPReading(
            code=code, name=d.name, category=d.category, current=cur if ok else 0, maximum=mx if ok else 0,
            vcp_type=vtype, supported=ok, access=d.access, values=dict(d.values), vendor=d.vendor,
            destructive=d.destructive, caution=d.caution, error="" if ok else "Read failed or unsupported",
        )

    def read_many(self, device_name: str, codes: list[Any], *, use_cache: bool = True) -> dict[int, VCPReading]:
        parsed = [parse_vcp_code(c) for c in codes]
        n = self._norm(device_name)
        now = time.monotonic()
        out: dict[int, VCPReading] = {}
        todo: list[int] = []
        with self._lock:
            for c in parsed:
                hit = self._vcp.get((n, c)) if use_cache else None
                if hit and now - hit[0] < self.VCP_TTL:
                    r = hit[1]
                    out[c] = VCPReading(**{**r.__dict__, "values": dict(r.values), "cached": True})
                    self.stats["cache_hits"] += 1
                elif c not in todo:
                    todo.append(c)
            if todo:
                with self.transport.session(device_name) as s:
                    ts = time.monotonic()
                    for c in todo:
                        try:
                            ok, cur, mx, vt = s.read(c)
                        except UnsupportedFeatureError:
                            raise
                        except Exception:
                            ok, cur, mx, vt = False, 0, 0, 0
                        self.stats["reads"] += 1
                        r = self._reading(device_name, c, ok, cur, mx, vt)
                        out[c] = r
                        self._vcp[(n, c)] = (ts, r)
        return out

    def read(self, device_name: str, code: Any, *, use_cache: bool = True) -> VCPReading:
        c = parse_vcp_code(code)
        return self.read_many(device_name, [c], use_cache=use_cache)[c]

    # ------------------------------------------------------------------ writes
    def validate(self, device_name: str, code: Any, value: Any, *, confirm_destructive: bool = False) -> tuple[int, int]:
        c = parse_vcp_code(code)
        d = self._describe(device_name, c)
        if d.access == "ro":
            raise UnsupportedFeatureError(f"VCP 0x{c:02X} ({d.name}) is read-only")
        if d.requires_confirmation and not confirm_destructive:
            raise ConfirmationRequiredError(f"VCP 0x{c:02X} ({d.name}) is destructive and requires confirm_destructive=true")
        if isinstance(value, bool) or value is None:
            raise ValidationError(f"VCP value must be an integer (got {value!r})")
        try:
            v = int(value)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"VCP value must be an integer (got {value!r})") from exc
        if not 0 <= v <= 65535:
            raise ValidationError(f"VCP value out of range (0..65535): {v}")
        return c, v

    def write_many(self, device_name: str, updates: list[tuple[Any, Any]], *, confirm_destructive: bool = False,
                   pace_ms: float = 40.0, retries: int = 3, retry_delay_ms: float = 40.0,
                   verify: bool = False, save_nvram: bool = False) -> tuple[bool, str]:
        if not updates:
            return True, "Nothing to write"
        valid = [self.validate(device_name, c, v, confirm_destructive=confirm_destructive) for c, v in updates]
        attempts = max(1, int(retries))
        n = self._norm(device_name)
        with self._lock:
            with self.transport.session(device_name) as s:
                for idx, (c, v) in enumerate(valid):
                    if idx and pace_ms > 0:
                        time.sleep(pace_ms / 1000.0)
                    done = False
                    for attempt in range(attempts):
                        try:
                            ok = bool(s.write(c, v))
                        except UnsupportedFeatureError:
                            raise
                        except Exception:
                            ok = False
                        self.stats["writes"] += 1
                        if ok and verify:
                            time.sleep(max(0.02, pace_ms / 1000.0))
                            rok, cur, _, _ = s.read(c)
                            ok = rok and cur == v
                        if ok:
                            done = True
                            break
                        if attempt < attempts - 1:
                            self.stats["retries"] += 1
                            time.sleep((retry_delay_ms / 1000.0) * (1.5 ** attempt))
                    self.invalidate(n, c)
                    if not done:
                        self.stats["failures"] += 1
                        return False, f"Failed writing 0x{c:02X}={v} after {attempts} attempt(s)"
                if save_nvram:
                    s.save()
        if len(valid) == 1:
            return True, f"0x{valid[0][0]:02X} set to {valid[0][1]}"
        return True, f"Applied {len(valid)} register update(s)"

    def write(self, device_name: str, code: Any, value: Any, **kw: Any) -> tuple[bool, str]:
        kw.setdefault("pace_ms", 0.0)
        return self.write_many(device_name, [(code, value)], **kw)

    def save(self, device_name: str) -> tuple[bool, str]:
        with self._lock:
            with self.transport.session(device_name) as s:
                if s.save():
                    return True, f"Settings saved to monitor memory ({device_name})"
        return False, "Monitor did not acknowledge the save command"

    def scan(self, device_name: str, start: Any = 0, end: Any = 255, *, include_unsupported: bool = False,
             monitor_id: str = "", progress: Callable[[int], None] | None = None) -> VCPScan:
        s_code, e_code = parse_vcp_code(start), parse_vcp_code(end)
        if s_code > e_code:
            raise ValidationError("start must be <= end")
        n = self._norm(device_name)
        t0 = time.perf_counter()
        found: list[VCPReading] = []
        supported = vendor = 0
        with self._lock:
            with self.transport.session(device_name) as s:
                now = time.monotonic()
                for c in range(s_code, e_code + 1):
                    try:
                        ok, cur, mx, vt = s.read(c)
                    except Exception:
                        ok, cur, mx, vt = False, 0, 0, 0
                    r = self._reading(device_name, c, ok, cur, mx, vt)
                    self._vcp[(n, c)] = (now, r)
                    if ok:
                        supported += 1
                        vendor += int(c >= 0xE0)
                        found.append(r)
                    elif include_unsupported:
                        found.append(r)
                    if progress:
                        progress(c)
        return VCPScan(monitor_id or device_name, s_code, e_code, e_code - s_code + 1, supported, vendor,
                       (time.perf_counter() - t0) * 1000.0, found)
