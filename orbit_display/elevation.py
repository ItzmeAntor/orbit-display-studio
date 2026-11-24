"""Administrator privileges.

Orbit talks to monitor hardware (DDC/CI over the I²C bus, display configuration,
GPU driver APIs), so on Windows it always runs elevated:

* the packaged ``OrbitDisplayStudio.exe`` carries a ``requireAdministrator``
  manifest, so Windows shows the UAC prompt before it even starts;
* when run from source, :func:`ensure_admin` relaunches the process through
  UAC and, if the user declines, explains why and offers to try again.

On macOS and Linux, desktop apps must not run as root (it breaks the window
session and is a security risk); hardware access there is granted with the
i2c group / udev rule instead, so elevation is reported but not forced.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys

ERROR_CANCELLED = 1223
SKIP_ENV = "ORBIT_NO_ELEVATE"  # developers / CI only


def is_admin() -> bool:
    if sys.platform == "win32":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


# Variables this process set for *itself* that a relaunched copy must not inherit.
_OWN_ENV = ("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "QTWEBENGINE_CHROMIUM_FLAGS",
            "WEBKIT_DISABLE_COMPOSITING_MODE", "WEBKIT_DISABLE_DMABUF_RENDERER", "LIBGL_ALWAYS_SOFTWARE")


def child_environment(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for starting a fresh copy of Orbit.

    A PyInstaller one-file exe passes private ``_PYI_*`` variables to its unpacked
    child. If that child starts ``sys.executable`` again with them, the new copy
    believes it is a helper of the original launcher, looks for its PID and aborts
    with "invalid originating onefile parent process (PID not found)" once the old
    instance has exited. ``PYINSTALLER_RESET_ENVIRONMENT=1`` makes it a clean,
    independent launch. Engine flags are dropped too so a GPU on/off restart
    starts from the new setting rather than mixing old and new flags.
    """
    env = dict(os.environ if base is None else base)
    for k in list(env):
        if k.upper().startswith("_PYI_") or k.upper() in _OWN_ENV:
            env.pop(k)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _quote_args(args: list[str]) -> str:
    return subprocess.list2cmdline(args)


def _relaunch_elevated(args: list[str], console: bool = False) -> int:
    """Start this program again through UAC. Returns the ShellExecute result code (>32 = started)."""
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, _quote_args(args)
    else:
        exe = sys.executable if console else sys.executable.replace("python.exe", "pythonw.exe")
        if not os.path.exists(exe):
            exe = sys.executable
        params = _quote_args(["-m", "orbit_display", *args])
    # ShellExecute has no env parameter: the new process inherits ours, so clean it in place
    # (this process exits right after handing over).
    clean = child_environment()
    for k in list(os.environ):
        if k not in clean:
            del os.environ[k]
    os.environ.update(clean)
    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.restype = ctypes.c_ssize_t
    return int(shell32.ShellExecuteW(None, "runas", exe, params, os.getcwd(), 1))  # SW_SHOWNORMAL


def _ask_retry() -> bool:
    MB_RETRYCANCEL, MB_ICONWARNING, MB_SETFOREGROUND, IDRETRY = 0x5, 0x30, 0x10000, 4
    text = ("Orbit Display Studio needs administrator permission to control your monitor hardware "
            "(brightness, color and gaming settings over DDC/CI, HDR and display modes).\n\n"
            "Click Retry and then Yes in the Windows prompt to continue.")
    return ctypes.windll.user32.MessageBoxW(None, text, "Administrator permission required",
                                            MB_RETRYCANCEL | MB_ICONWARNING | MB_SETFOREGROUND) == IDRETRY


def ensure_admin(args: list[str], *, console: bool = False) -> bool:
    """Return True if this process may continue; False if it handed over to an elevated copy (or the user gave up)."""
    if sys.platform != "win32" or is_admin() or os.environ.get(SKIP_ENV) == "1":
        return True
    while True:
        rc = _relaunch_elevated(args, console)
        if rc > 32:
            return False  # the elevated copy is starting; this one exits
        # rc == 5 (SE_ERR_ACCESSDENIED) when the user clicked "No" on the UAC prompt.
        if not _ask_retry():
            return False
