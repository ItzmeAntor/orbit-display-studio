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


TITLES = {"fnKeys", "hideWinPopup", "keepMode", "appRulesOn", "tip_fn", "tip_switch", "tip_night", "tip_tray", "tip_dark"}


def test_bangla_explains_and_english_names():
    """Names, buttons and choices are English everywhere. Sentences are Bangla, with those English names in them."""
    en, bn = _english(), _bangla()
    assert not [k for k in bn if k not in en], [k for k in bn if k not in en]
    for k, v in en.items():
        words, sentence = len(v.split()), v.rstrip("”").endswith((".", "?", "!"))
        if k in TITLES:
            assert k not in bn, f"titles are English: {k}"
        elif (sentence and words >= 3) or words >= 7:
            assert k in bn, f"explain this in Bangla: {k}: {v}"
        elif words <= 3 and not sentence:
            assert k not in bn, f"a name stays English: {k}: {v}"
        if k in bn:
            assert sorted(re.findall(r"\{\w+\}", v)) == sorted(re.findall(r"\{\w+\}", bn[k])), k
            assert re.search("[\u0980-\u09ff]", bn[k]), k


def test_bangla_texts_name_things_that_exist():
    """A text that sends the user to "Eye comfort" must use the name on the screen."""
    names, bn = set(_english().values()), " ".join(_bangla().values())
    for name in ("Eye comfort", "Day and night", "Find screens again", "Normal"):
        assert name in bn and (name in names or name == "Normal"), name


def test_no_jargon():
    bad = re.compile(r"0x[0-9A-F]{2}|\bVCP\b|\bregister|MCCS|\bLUT\b|pipeline|\bAPI\b|vendor|scaler|firmware|\bOSD\b|KVM|gamma", re.I)
    hits = {k: v for k, v in _english().items() if bad.search(v)}
    assert not hits, hits


def test_every_setting_says_its_default():
    """A control without a default needs a reason, so nobody forgets it on a new setting."""
    pages = (WEB / "pages.js").read_text(encoding="utf-8")
    no_default = {"sdrBrightness": "depends on the screen", "allScreens": "a choice for the next press, not a setting"}
    for kind in ("toggle", "slider", "choice"):
        for call in re.finditer(rf"(?<![\w.]){kind}\((?!label|\{{ label, value)", pages):
            depth, i = 0, call.end() - 1
            while True:
                depth += {"(": 1, ")": -1}.get(pages[i], 0)
                i += 1
                if depth == 0:
                    break
            text = pages[call.start():i]
            if text.startswith(f"{kind}({{ label") and "def" not in text and "label, value = " in text:
                continue
            ok = "def:" in text if kind == "slider" else re.search(r"(false|true|0|\bd\.\w+|\bd\[key\]\.\w+|dp\.\w+\)?|dp\[key\]\)|d\.style\)|d\.step\)|c\.default|defaults\.\w+\.enabled)(, (true|c\.reported === false))?\)$", text)
            assert ok or any(k in text for k in no_default), text[:160]


def test_every_row_and_heading_has_a_default():
    pages = (WEB / "pages.js").read_text(encoding="utf-8")
    body = pages[pages.index("// ================================================================== EYE COMFORT"):]
    for name, args in (("settingRow", 5), ("heading", 2)):
        for call in re.finditer(rf"(?<!function ){name}\(", body):
            depth, i, commas = 0, call.end() - 1, 0
            while True:
                ch = body[i]
                depth += ch in "([{"
                depth -= ch in ")]}"
                commas += ch == "," and depth == 1
                i += 1
                if depth == 0:
                    break
            text = body[call.start():i]
            if "icon, title, desc" not in text:
                assert commas >= args - 1, f"no default: {text[:120]}"


def test_monitor_controls_have_a_default():
    from orbit_display.vendors import VendorRegistry
    pages = (WEB / "pages.js").read_text(encoding="utf-8")
    shown = re.findall(r"^  (\w+): \(\) => \[t\(\"c_", pages, re.M)
    acer = VendorRegistry().resolve("ACR", is_internal=False)
    missing = {c.key for c in acer.controls if c.key in shown and acer.default_of(c) is None}
    # input and volume are personal, sharpness differs between models
    assert len(shown) > 10 and missing == {"input", "volume", "sharpness"}, missing
    dell = VendorRegistry().resolve("DEL", is_internal=False)
    assert dell.default_of(dell.control("contrast")) is None   # not known, so nothing is claimed


def test_defaults_come_from_the_backend():
    import tempfile

    from orbit_display.services.automation import default_config
    from orbit_display.services.studio import Studio
    s = Studio(demo=True, home=tempfile.mkdtemp())
    try:
        assert s.automation.status()["defaults"] == default_config()
        assert s.get_settings()["defaults"]["hardware_acceleration"] is True
        acer = next(m for m in s.list_monitors() if m.vendor_id == "acer")
        found = {c["key"]: c["default"] for c in s.controls(acer.monitor_id)["controls"]}
        assert (found["overdrive"], found["adaptive_sync"], found["black_equalizer"], found["contrast"]) == (1, 1, 5, 50)
        # "Default" and the monitor reset must mean the same.
        s.set_control(acer.monitor_id, "black_equalizer", 9)
        s.set_control(acer.monitor_id, "picture_mode", 3)
        s.reset_defaults(acer.monitor_id, scope="picture")
        assert {c["key"]: c["value"] for c in s.controls(acer.monitor_id, max_age=0)["controls"]}["picture_mode"] == found["picture_mode"]
        s.reset_defaults(acer.monitor_id, scope="gaming")
        now = {c["key"]: c["value"] for c in s.controls(acer.monitor_id, max_age=0)["controls"]}
        assert now["black_equalizer"] == found["black_equalizer"] and now["overdrive"] == found["overdrive"]
    finally:
        s.shutdown()
