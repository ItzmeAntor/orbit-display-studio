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
        self._current: tuple | None = None
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True, name="OrbitWriter")
        self._thread.start()

    def enqueue(self, key: tuple, payload: dict[str, Any]) -> dict[str, Any]:
        with self._cond:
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

    def wait_for(self, key: tuple, timeout: float = 1.5) -> bool:
        """Wait until nothing is queued or running for ``key`` (so a read can't return the old value)."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while key in self._pending or self._current == key:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return False
                self._cond.wait(rem)
        return True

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
                self._current = key
            try:
                self._execute(key, payload)
            except Exception as exc:
                self._on_error("writer", "A change could not be sent to the monitor", f"{' '.join(map(str, key))}: {exc}")
            finally:
                with self._cond:
                    self._busy = False
                    self._current = None
                    self._cond.notify_all()
