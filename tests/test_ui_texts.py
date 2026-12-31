"""Every text of the window is translated, and nothing technical slipped into what the user reads."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "orbit_display" / "ui" / "web"
FILES = ("app.js", "pages.js", "lib.js", "perf.js")


def _english() -> dict[str, str]:
    out: dict[str, str] = {}
    for f in FILES:
        for k, v in re.findall(r'\bt\("(\w+)", "((?:[^"\\]|\\.)*)"\)', (WEB / f).read_text(encoding="utf-8")):
            assert out.setdefault(k, v) == v, f"{k} has two English texts: {out[k]!r} and {v!r}"
    html = (WEB / "index.html").read_text(encoding="utf-8")
    out.update({k: v for k, v in re.findall(r'data-i18n="(\w+)"[^>]*>([^<]*)<', html) if k not in out})
    out.update({k: v for v, k in re.findall(r'aria-label="([^"]*)"[^>]*data-i18n-aria="(\w+)"', html) if k not in out})
    return out


def _bangla() -> dict[str, str]:
    js = (WEB / "i18n.js").read_text(encoding="utf-8")
    return dict(re.findall(r'(\w+): "((?:[^"\\]|\\.)*)"', js[js.index("  bn: {"):js.index("let lang")]))


def test_bangla_is_complete():
    en, bn = _english(), _bangla()
    assert not [k for k in en if k not in bn], [k for k in en if k not in bn]
    extra = [k for k in bn if k not in en and not k.startswith(("lvl_", "popup_"))]
    assert not extra, extra
    for k, v in en.items():
        assert sorted(re.findall(r"\{\w+\}", v)) == sorted(re.findall(r"\{\w+\}", bn[k])), k


def test_titles_and_popup_names_are_translated():
    from orbit_display.ui.popup_styles import STYLES
    bn, pages = _bangla(), (WEB / "pages.js").read_text(encoding="utf-8")
    assert all("popup_" + s in bn for s in STYLES)
    for name, title, key in re.findall(r'^const (\w+) = \{\n  title: "([^"]*)",(?: key: "(\w+)",)?', pages, re.M):
        assert title == "HDR" or (key or name) in bn, name


def test_no_jargon():
    bad = re.compile(r"0x[0-9A-F]{2}|\bVCP\b|\bregister|MCCS|\bLUT\b|pipeline|\bAPI\b|vendor|scaler|firmware|\bOSD\b|KVM|gamma", re.I)
    hits = {k: v for k, v in _english().items() if bad.search(v)}
    assert not hits, hits
