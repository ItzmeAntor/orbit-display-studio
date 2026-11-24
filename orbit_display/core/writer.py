"""Coalescing background writer: smooth slider drags without flooding the I2C bus."""

from __future__ import annotations

import collections
import threading
import time
from typing import Any, Callable


class CoalescingWriter:
    def __init__(self, execute: Callable[[tuple, dict[str, Any]], None], on_error: Callable[[str, str, str], Any]) -> None:
        self._execute = execute
        self._on_error = on_error
        self._cond = threading.Condition()
        self._pending: collections.OrderedDict[tuple, dict[str, Any]] = collections.OrderedDict()
        self._busy = False
        self._stop = False
        self._stats = {"enqueued": 0, "coalesced": 0, "executed": 0, "errors": 0, "last_ms": 0.0, "total_ms": 0.0}
        self._thread = threading.Thread(target=self._run, daemon=True, name="OrbitWriter")
        self._thread.start()

    def enqueue(self, key: tuple, payload: dict[str, Any]) -> dict[str, Any]:
        with self._cond:
            self._stats["enqueued"] += 1
            if key in self._pending:
                self._stats["coalesced"] += 1
            self._pending[key] = payload
            self._pending.move_to_end(key)
            self._cond.notify_all()
            return {"queued": True, "key": [str(k) for k in key], "pending": len(self._pending)}

    def flush(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + max(0.05, timeout)
        with self._cond:
            while self._pending or self._busy:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return False
                self._cond.wait(min(0.05, rem))
        return True

    def stats(self) -> dict[str, Any]:
        with self._cond:
            n = self._stats["executed"]
            return {
                "enqueued": self._stats["enqueued"], "coalesced": self._stats["coalesced"], "executed": n,
                "errors": self._stats["errors"], "pending": len(self._pending), "in_flight": self._busy,
                "last_write_ms": round(self._stats["last_ms"], 2),
                "avg_write_ms": round(self._stats["total_ms"] / n, 2) if n else 0.0,
            }

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify_all()

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._pending and not self._stop:
                    self._cond.wait()
                if self._stop and not self._pending:
                    return
                key, payload = self._pending.popitem(last=False)
                self._busy = True
            t0 = time.perf_counter()
            try:
                self._execute(key, payload)
                ms = (time.perf_counter() - t0) * 1000.0
                with self._cond:
                    self._stats["executed"] += 1
                    self._stats["last_ms"] = ms
                    self._stats["total_ms"] += ms
            except Exception as exc:
                with self._cond:
                    self._stats["errors"] += 1
                self._on_error("writer", f"Background write failed for {key}", str(exc))
            finally:
                with self._cond:
                    self._busy = False
                    self._cond.notify_all()
