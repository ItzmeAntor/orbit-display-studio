"""Platform-independent DDC/CI engine: caching, batching, pacing and retries."""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Any, Callable, Iterator

from .models import ConfirmationRequiredError, UnsupportedFeatureError, ValidationError, VCPReading
from .edid import parse_capabilities
from .vcp import parse_vcp_code


class DDCEngine:
    """One register takes ~70 ms on real monitors, so reading a full page of controls keeps the bus
    busy for more than a second. Long reads therefore step aside between registers whenever a write
    (a button press) is waiting."""

    VCP_TTL = 1.5
    CAPS_TTL = 86400.0        # what a monitor supports never changes while it stays connected
    CAPS_RETRY_TTL = 180.0    # ...but an empty answer may just be a bus glitch, so ask again later
    MISS_TTL = 30.0           # how long "this register doesn't answer" may be served from the cache
    READ_ATTEMPTS = 3
    MAX_MISSES = 3            # failed reads in a row before a register that used to work counts as gone

    def __init__(self, transport: Any, describe: Callable[[str, int], Any]) -> None:
        """``describe(device_name, code) -> VCPDefinition`` lets the vendor pack name registers."""
        self.transport = transport
        self._describe = describe
        self._lock = threading.RLock()
        self._vcp: dict[tuple[str, int], tuple[float, VCPReading]] = {}
        self._caps: dict[str, tuple[float, str, dict[str, Any]]] = {}
        self._good: dict[tuple[str, int], VCPReading] = {}   # last successful reading per register
        self._misses: dict[tuple[str, int], int] = {}
        self._written: dict[tuple[str, int], float] = {}
        self._write_count: dict[tuple[str, int], int] = {}
        self._last: dict[str, tuple[int, tuple[int, int]]] = {}  # newest reply per device: (register, (value, maximum))
        self._own: dict[tuple[str, int], int] = {}   # how often a register gave an answer of its own
        self._silent: set[tuple[str, int]] = set()   # registers that never answer
        self._wait_lock = threading.Lock()
        self._waiting = 0   # writes that want the bus right now
        self._local = threading.local()
        self.stats = {"reads": 0, "writes": 0, "cache_hits": 0, "retries": 0, "failures": 0, "yields": 0}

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

    def forget(self, device_name: str) -> None:
        """Drop everything known about a device (a different monitor is plugged in there now)."""
        with self._lock:
            n = self._norm(device_name)
            self._caps.pop(n, None)
            self._last.pop(n, None)
            self._silent = {k for k in self._silent if k[0] != n}
            for d in (self._vcp, self._good, self._misses, self._written, self._own):
                for key in [k for k in d if k[0] == n]:
                    d.pop(key, None)

    @contextlib.contextmanager
    def priority(self) -> Iterator[None]:
        """Everything this thread does on the bus counts as a user action, including the reads that
        check firmware rules before a write and confirm it afterwards."""
        self._local.depth = getattr(self._local, "depth", 0) + 1
        try:
            yield
        finally:
            self._local.depth -= 1

    @contextlib.contextmanager
    def _bus(self, *, write: bool = False) -> Iterator[None]:
        """Take the bus. A waiting write is announced so that long reads can step aside."""
        urgent = int(write or getattr(self._local, "depth", 0) > 0)
        with self._wait_lock:
            self._waiting += urgent
        try:
            self._lock.acquire()
        finally:
            with self._wait_lock:
                self._waiting -= urgent
        try:
            yield
        finally:
            self._lock.release()

    def _contended(self) -> bool:
        with self._wait_lock:
            return self._waiting > 0

    def _step_aside(self) -> None:
        self.stats["yields"] += 1
        deadline = time.monotonic() + 3.0
        while self._contended() and time.monotonic() < deadline:
            time.sleep(0.002)

    # ------------------------------------------------------------------ capabilities
    def capabilities(self, device_name: str, *, force: bool = False) -> tuple[str, dict[str, Any]]:
        n = self._norm(device_name)
        with self._bus():
            now = time.monotonic()
            hit = self._caps.get(n)
            if hit and not force and self._caps_fresh(hit, now):
                return hit[1], dict(hit[2])
            try:
                raw = self.transport.capabilities(device_name) or ""
            except Exception:
                raw = ""
            parsed = parse_capabilities(raw)
            self._caps[n] = (now, raw, parsed)
            return raw, dict(parsed)

    def cached_capabilities(self, device_name: str) -> tuple[str, dict[str, Any]] | None:
        hit = self._caps.get(self._norm(device_name))  # lock-free: must not wait for a busy bus
        if hit and self._caps_fresh(hit, time.monotonic()):
            return hit[1], dict(hit[2])
        return None

    def _caps_fresh(self, hit: tuple[float, str, dict[str, Any]], now: float) -> bool:
        return now - hit[0] < (self.CAPS_TTL if hit[1] else self.CAPS_RETRY_TTL)

    # ------------------------------------------------------------------ reads
    def _reading(self, device_name: str, code: int, ok: bool, cur: int, mx: int, vtype: int) -> VCPReading:
        d = self._describe(device_name, code)
        return VCPReading(
            code=code, name=d.name, category=d.category, current=cur if ok else 0, maximum=mx if ok else 0,
            vcp_type=vtype, supported=ok, access=d.access, values=dict(d.values), vendor=d.vendor,
            destructive=d.destructive, caution=d.caution, error="" if ok else "The monitor did not answer",
        )

    def _read_register(self, s: Any, n: str, code: int) -> tuple[bool, int, int, int]:
        """Read one register, retrying glitches. DDC/CI drops a reply now and then; without a retry a
        single lost reply made a working control look unsupported."""
        proven = (n, code) in self._good
        attempts = self.READ_ATTEMPTS if proven else (1 if self._misses.get((n, code), 0) else 2)
        res = (False, 0, 0, 0)
        for attempt in range(attempts):
            if attempt:
                self.stats["retries"] += 1
                time.sleep(0.04)
            try:
                res = s.read(code)
            except UnsupportedFeatureError:
                raise
            except Exception:
                res = (False, 0, 0, 0)
            self.stats["reads"] += 1
            if res[0]:
                break
        return res

    def _answers(self, s: Any, n: str, code: int, reply: tuple[int, int]) -> bool:
        """Is this reply really about ``code``?

        If a monitor ignores a read, Windows hands out the previous reply again without an error, so the register
        seems to have the value of whatever was read before it. A register that repeats two different neighbours
        has nothing of its own to say."""
        key = (n, code)
        before, self._last[n] = self._last.get(n), (code, reply)
        if self._own.get(key, 0) >= 2 or (before is not None and before[0] == code):
            return True
        if before is not None and before[1] != reply:
            self._own[key] = self._own.get(key, 0) + 1
            return True
        for (dev, other), good in list(self._good.items()):
            if dev != n or other == code or not self._own.get((n, other)) or (good.current, good.maximum) == reply:
                continue
            try:
                a, b = s.read(other), s.read(code)
            except Exception:
                return True
            self.stats["reads"] += 2
            if not a[0] or not b[0] or (a[1], a[2]) == reply:
                return True      # nothing proven, ask again next time
            self._last[n] = (code, (b[1], b[2]))
            if (b[1], b[2]) == (a[1], a[2]):
                return False
            self._own[key] = 2
            return True
        return True

    def _mute(self, device_name: str, code: int) -> VCPReading:
        r = self._reading(device_name, code, False, 0, 0, 0)
        r.silent, r.error = True, "The monitor doesn't report this setting"
        return r

    def read_many(self, device_name: str, codes: list[Any], *, use_cache: bool = True, max_age: float | None = None) -> dict[int, VCPReading]:
        """Read registers. ``max_age`` accepts cached values up to that many seconds old."""
        parsed = [parse_vcp_code(c) for c in codes]
        n = self._norm(device_name)
        ttl = self.VCP_TTL if max_age is None else max(0.0, float(max_age))
        out: dict[int, VCPReading] = {}
        read_at: dict[int, float] = {}
        todo: list[int] = []
        # Cached answers never wait for a busy bus (dict lookups are atomic, so no lock is needed).
        now = time.monotonic()
        for c in parsed:
            if (n, c) in self._silent:
                out[c] = self._mute(device_name, c)
                continue
            hit = self._vcp.get((n, c)) if use_cache else None
            if hit and now - hit[0] < (ttl if hit[1].supported else min(ttl, self.MISS_TTL)):
                r = hit[1]
                out[c] = VCPReading(**{**r.__dict__, "values": dict(r.values), "cached": True})
                self.stats["cache_hits"] += 1
            elif c not in todo:
                todo.append(c)
        for _pass in range(2):
            while todo:
                with self._bus():
                    with self.transport.session(device_name) as s:
                        while todo:
                            c = todo.pop(0)
                            ok, cur, mx, vt = self._read_register(s, n, c)
                            ts = time.monotonic()
                            key = (n, c)
                            r = self._reading(device_name, c, ok, cur, mx, vt)
                            if not ok:
                                self._last.pop(n, None)
                            elif not self._answers(s, n, c, (cur, mx)):
                                self._silent.add(key)
                                self._good.pop(key, None)
                                out[c] = self._mute(device_name, c)
                                self._vcp[key] = (ts, out[c])
                                continue
                            if ok:
                                self._good[key] = r
                                self._misses.pop(key, None)
                            else:
                                self._misses[key] = self._misses.get(key, 0) + 1
                                last = self._good.get(key)
                                if last is not None and use_cache and self._misses[key] < self.MAX_MISSES:
                                    r = VCPReading(**{**last.__dict__, "values": dict(last.values), "cached": True})
                                elif self._misses[key] >= self.MAX_MISSES:
                                    self._good.pop(key, None)
                            out[c], read_at[c] = r, ts
                            self._vcp[key] = (ts, r)
                            if todo and self._contended():
                                break
                if todo:
                    self._step_aside()
            # A write that slipped in between may have changed something read earlier: read it again.
            todo = [c for c, ts in read_at.items() if self._written.get((n, c), 0.0) > ts]
            if not todo:
                break
        return out

    def write_count(self, device_name: str, code: int) -> int:
        """How often a register was written, to notice that somebody else changed it."""
        return self._write_count.get((self._norm(device_name), code), 0)

    def known(self, device_name: str, code: int, max_age: float = 1e9) -> VCPReading | None:
        """The last good answer without touching the bus, if it isn't older than ``max_age`` seconds."""
        key = (self._norm(device_name), code)
        hit, good = self._vcp.get(key), self._good.get(key)
        if good is None or (max_age < 1e9 and (hit is None or time.monotonic() - hit[0] > max_age)):
            return None
        return good

    def read(self, device_name: str, code: Any, *, use_cache: bool = True) -> VCPReading:
        c = parse_vcp_code(code)
        return self.read_many(device_name, [c], use_cache=use_cache)[c]

    # ------------------------------------------------------------------ writes
    def validate(self, device_name: str, code: Any, value: Any, *, confirm_destructive: bool = False) -> tuple[int, int]:
        c = parse_vcp_code(code)
        d = self._describe(device_name, c)
        if d.access == "ro":
            raise UnsupportedFeatureError(f"{d.name} can be read but not changed")
        if d.requires_confirmation and not confirm_destructive:
            raise ConfirmationRequiredError(f"{d.name} can't be undone, so it needs your confirmation first")
        if isinstance(value, bool) or value is None:
            raise ValidationError(f"The new value must be a whole number (got {value!r})")
        try:
            v = int(value)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"The new value must be a whole number (got {value!r})") from exc
        if not 0 <= v <= 65535:
            raise ValidationError(f"The new value must be between 0 and 65535 (got {v})")
        return c, v

    def write_many(self, device_name: str, updates: list[tuple[Any, Any]], *, confirm_destructive: bool = False,
                   pace_ms: float = 40.0, retries: int = 3, retry_delay_ms: float = 40.0) -> tuple[bool, str]:
        if not updates:
            return True, "Nothing to write"
        valid = [self.validate(device_name, c, v, confirm_destructive=confirm_destructive) for c, v in updates]
        attempts = max(1, int(retries))
        n = self._norm(device_name)
        with self._bus(write=True):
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
                        if ok:
                            done = True
                            break
                        if attempt < attempts - 1:
                            self.stats["retries"] += 1
                            time.sleep((retry_delay_ms / 1000.0) * (1.5 ** attempt))
                    self.invalidate(n, c)
                    self._written[(n, c)] = time.monotonic()
                    self._write_count[(n, c)] = self._write_count.get((n, c), 0) + 1
                    if not done:
                        self.stats["failures"] += 1
                        return False, "The monitor did not accept the change. Try again in a moment."
        return True, "The monitor accepted the change"

    def write(self, device_name: str, code: Any, value: Any, **kw: Any) -> tuple[bool, str]:
        kw.setdefault("pace_ms", 0.0)
        return self.write_many(device_name, [(code, value)], **kw)
