from orbit_display import elevation


def _win(monkeypatch, admin=False):
    monkeypatch.setattr(elevation.sys, "platform", "win32")
    monkeypatch.setattr(elevation, "is_admin", lambda: admin)
    monkeypatch.delenv(elevation.SKIP_ENV, raising=False)


def test_already_admin_continues(monkeypatch):
    _win(monkeypatch, admin=True)
    assert elevation.ensure_admin(["--demo"]) is True


def test_not_admin_hands_over_to_elevated_copy(monkeypatch):
    _win(monkeypatch)
    calls = []
    monkeypatch.setattr(elevation, "_relaunch_elevated", lambda args, console=False: calls.append(args) or 42)
    assert elevation.ensure_admin(["--demo"]) is False  # this copy exits; elevated one runs
    assert calls == [["--demo"]]


def test_declined_uac_then_retry(monkeypatch):
    _win(monkeypatch)
    codes = iter([5, 42])  # 5 = user clicked "No", then succeeds after Retry
    answers = iter([True])
    monkeypatch.setattr(elevation, "_relaunch_elevated", lambda args, console=False: next(codes))
    monkeypatch.setattr(elevation, "_ask_retry", lambda: next(answers))
    assert elevation.ensure_admin([]) is False


def test_declined_uac_and_cancel(monkeypatch):
    _win(monkeypatch)
    monkeypatch.setattr(elevation, "_relaunch_elevated", lambda args, console=False: 5)
    monkeypatch.setattr(elevation, "_ask_retry", lambda: False)
    assert elevation.ensure_admin([]) is False


def test_other_platforms_and_dev_override(monkeypatch):
    monkeypatch.setattr(elevation.sys, "platform", "linux")
    assert elevation.ensure_admin([]) is True
    monkeypatch.setattr(elevation.sys, "platform", "win32")
    monkeypatch.setattr(elevation, "is_admin", lambda: False)
    monkeypatch.setenv(elevation.SKIP_ENV, "1")
    assert elevation.ensure_admin([]) is True


def test_child_environment_drops_pyinstaller_and_engine_vars():
    from orbit_display.elevation import child_environment
    env = child_environment({
        "PATH": "C:\\Windows", "_PYI_ARCHIVE_FILE": "x.exe", "_PYI_PARENT_PROCESS_LEVEL": "1",
        "_PYI_APPLICATION_HOME_DIR": "C:\\tmp\\_MEI1", "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": "--disable-gpu",
    })
    assert env["PATH"] == "C:\\Windows"
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert not any(k.startswith("_PYI_") for k in env)
    assert "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS" not in env
