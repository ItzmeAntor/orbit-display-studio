"""Run the suite with pytest when available, otherwise with a tiny built-in shim.

    python tests/run_tests.py
"""

from __future__ import annotations

import contextlib
import importlib
import inspect
import io
import math
import sys
import tempfile
import traceback
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import pytest  # noqa: F401
    sys.exit(__import__("pytest").main(["-q", str(ROOT / "tests")]))
except ImportError:
    pass

# ---------------------------------------------------------------- shim
shim = types.ModuleType("pytest")


class _Raises:
    def __init__(self, exc):
        self.exc = exc

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            raise AssertionError(f"DID NOT RAISE {self.exc.__name__}")
        return issubclass(et, self.exc)


class _Approx:
    def __init__(self, v, abs=1e-6):
        self.v, self.tol = v, abs

    def __eq__(self, other):
        if isinstance(self.v, (tuple, list)):
            return all(math.isclose(a, b, abs_tol=self.tol) for a, b in zip(self.v, other))
        return math.isclose(self.v, other, abs_tol=self.tol)


def _fixture(fn=None, **_):
    if fn is None:
        return lambda f: _fixture(f)
    fn._is_fixture = True
    return fn


class _Mark:
    @staticmethod
    def parametrize(names, values):
        def deco(fn):
            fn._params = ([n.strip() for n in names.split(",")], values)
            return fn
        return deco


shim.raises = _Raises
shim.approx = _Approx
shim.fixture = _fixture
shim.mark = _Mark()
sys.modules["pytest"] = shim


class MonkeyPatch:
    def __init__(self):
        self._undo = []
        self._env = []

    def setattr(self, obj, name, value):
        self._undo.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def setenv(self, name, value):
        import os
        self._env.append((name, os.environ.get(name)))
        os.environ[name] = value

    def delenv(self, name, raising=True):
        import os
        if name not in os.environ:
            if raising:
                raise KeyError(name)
            return
        self._env.append((name, os.environ.pop(name)))

    def undo(self):
        import os
        for obj, name, old in reversed(self._undo):
            setattr(obj, name, old)
        for name, old in reversed(self._env):
            if old is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = old


class CapSys:
    def __init__(self, buf):
        self.buf = buf

    def readouterr(self):
        out = self.buf.getvalue()
        self.buf.seek(0)
        self.buf.truncate()
        return types.SimpleNamespace(out=out, err="")


def main() -> int:
    conf = importlib.import_module("tests.conftest")
    fixtures = {n: f for n, f in vars(conf).items() if getattr(f, "_is_fixture", False)}
    passed = failed = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        mod = importlib.import_module(f"tests.{path.stem}")
        for name, fn in list(vars(mod).items()):
            if not (name.startswith("test_") and callable(fn)):
                continue
            cases = [{}]
            if hasattr(fn, "_params"):
                names, values = fn._params
                cases = [dict(zip(names, v if len(names) > 1 else (v,))) for v in values]
            for case in cases:
                gens, mp, buf = [], MonkeyPatch(), io.StringIO()
                tmp = tempfile.TemporaryDirectory()
                cache: dict[str, object] = {"tmp_path": Path(tmp.name), "monkeypatch": mp, "capsys": CapSys(buf)}

                def resolve(arg):
                    if arg in cache:
                        return cache[arg]
                    f = fixtures[arg]
                    kw = {a: resolve(a) for a in inspect.signature(f).parameters}
                    res = f(**kw)
                    if inspect.isgenerator(res):
                        gens.append(res)
                        res = next(res)
                    cache[arg] = res
                    return res

                label = f"{path.stem}::{name}{case or ''}"
                try:
                    kwargs = {a: case[a] if a in case else resolve(a) for a in inspect.signature(fn).parameters}
                    with contextlib.redirect_stdout(buf):
                        fn(**kwargs)
                    passed += 1
                except Exception:
                    failed += 1
                    print(f"FAIL {label}")
                    traceback.print_exc()
                finally:
                    for g in reversed(gens):
                        with contextlib.suppress(StopIteration, Exception):
                            next(g)
                    mp.undo()
                    with contextlib.suppress(Exception):
                        tmp.cleanup()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
