<p align="center">
  <img src="orbit_display/ui/web/assets/orbit.svg" width="88" alt="Orbit logo">
</p>

<h1 align="center">Orbit Display Studio</h1>

<p align="center"><b>Universal monitor control for Windows, macOS and Linux.</b><br>
Brightness, color, HDR, overdrive, Adaptive-Sync, profiles and automation — for any brand, over DDC/CI.</p>

<p align="center">
  <a href="https://github.com/ItzmeAntor/orbit-display-studio/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/ItzmeAntor/orbit-display-studio?color=ff7a1a"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-ff7a1a"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-1f1a1d">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-1f1a1d">
  <a href="https://github.com/ItzmeAntor/orbit-display-studio/actions"><img alt="CI" src="https://github.com/ItzmeAntor/orbit-display-studio/actions/workflows/ci.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://github.com/ItzmeAntor/orbit-display-studio/releases/latest"><b>Download</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/API.md">REST API</a> ·
  <a href="docs/VENDOR_PACKS.md">Vendor packs</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

<p align="center"><img src="docs/screenshots/main.png" alt="Orbit Display Studio main screen" width="900"></p>

**Orbit Display Studio** is a free, open-source app that lets you control your monitor from your desktop instead of fiddling with its buttons. Adjust brightness, contrast and color; switch overdrive, Adaptive-Sync and low blue light; toggle HDR; change resolution and refresh rate safely; and switch inputs. It works with Acer, Dell, LG, Samsung, ASUS, BenQ, MSI and practically any other DDC/CI monitor, plus laptop screens. Save looks as profiles that work on every brand, switch them per app or by time of day, and script it all through a command line and a local API.

Made by **Antor**.

## Download

| Platform | Get it |
|---|---|
| Windows 10/11 | `OrbitDisplayStudio-1.0.0-Setup.exe` (installer) or `OrbitDisplayStudio.exe` (portable) from [Releases](https://github.com/ItzmeAntor/orbit-display-studio/releases/latest) |
| macOS / Linux | Run from source (below) or build your own app with `python build.py` |

> Orbit runs as **administrator** on Windows because it controls monitor hardware directly. Windows shows a permission prompt when it starts. Choose "Start Orbit when I sign in" in the installer to start it in the tray without a prompt each time.
>
> Windows SmartScreen may warn about a new, unsigned app. Choose **More info → Run anyway**. Every release lists SHA-256 checksums so you can verify the download.

## Screenshots

| Gaming & Motion | Profiles & Automation |
|---|---|
| <img src="docs/screenshots/gaming.png" alt="Gaming and motion sheet"> | <img src="docs/screenshots/profiles.png" alt="Profiles sheet"> |
| **Register lab** | **Picture & Color** |
| <img src="docs/screenshots/registers.jpg" alt="Register lab"> | <img src="docs/screenshots/picture.png" alt="Picture and color sheet"> |

---

## Highlights

| | |
|---|---|
| **Any monitor** | Standard VESA MCCS (DDC/CI) works on virtually every external monitor made in the last 15 years. Built-in laptop panels use the OS backlight. Anything else falls back to a software color pipeline. |
| **Brand-neutral controls** | `overdrive`, `adaptive_sync`, `low_blue_light`, `black_equalizer`, `dynamic_contrast`, `low_latency`, `picture_mode`, `input`… mapped per brand. One profile works on Acer, Dell, LG and Samsung alike. |
| **Firmware-aware** | Vendor packs carry conflict rules and guarded sequences (e.g. Acer locks Overdrive while FreeSync is on — Orbit switches FreeSync off, writes, switches it back). |
| **Safe by default** | 10-second keep-or-revert timer for mode/HDR changes, confirmation for destructive registers, scoped resets, snapshot/restore. |
| **Everywhere** | Windows (dxva2, DisplayConfig, `\\.\LCD`, NVAPI), Linux (native `/dev/i2c`, ddcutil, xrandr, sysfs), macOS (CoreGraphics, m1ddc/ddcctl). A **demo mode** simulates monitors so you can explore without hardware. |
| **Scriptable** | CLI one-shots, REST API with OpenAPI + docs page, Home Assistant YAML, Stream Deck presets, webhooks. |
| **Runs on any PC** | Particles render on the GPU with WebGL (≈0.7 ms per frame), with a Canvas fallback. Performance modes Auto / High / Balanced / Low, Animations on/off, frame-rate limit, and a hardware-acceleration switch for old or problematic GPUs. Auto detects your hardware and steps down by itself if it stutters. |
| **Accessible & global** | Keyboard-operable slider ring and ruler, focus-trapped sheets, reduced-motion and high-contrast support, 13 languages including RTL Arabic. |

## Quick start

```bash
# From a source checkout (Python 3.10+). The core needs no third-party packages.
python -m orbit_display --demo          # explore with simulated monitors
python -m orbit_display                 # control your real monitors

# Optional: native window + tray icon
pip install -r requirements.txt
```

Or install it: `pip install .[desktop]` then run `orbit-display`.

Prebuilt apps: `python build.py` produces `OrbitDisplayStudio.exe` (Windows), `Orbit Display Studio.app` (macOS) or `orbit-display` (Linux). `packaging/windows/installer.iss` turns the exe into a setup wizard.

### Platform setup

* **Windows 10/11** – nothing to install. Enable *DDC/CI* in the monitor's on-screen menu if brightness doesn't respond.
* **Linux** – `sudo modprobe i2c-dev` and add yourself to the `i2c` group (rule in `packaging/linux/`). `ddcutil` is used automatically when present. Resolution/gamma control needs X11 (`xrandr`).
* **macOS** – `brew install m1ddc` (Apple Silicon) or `brew install ddcctl` (Intel) for external monitors.

## The interface

| Element | What it does |
|---|---|
| **Burning ring + number** | Current brightness. Drag around the ring, scroll, or use the arrow keys. |
| **Tick ruler + pill** | Drag along it to set brightness. The pill tells you *how* it's applied: DDC/CI, built-in backlight, HDR SDR white, or software dimming. |
| **Name + avatar (top right)** | The active display. Click to switch displays, sync brightness everywhere or re-detect. |
| **Picture & Color** | Hardware picture controls, white balance, software color with live curve, eye comfort, HDR, GPU color, color-pipeline health. |
| **Gaming & Motion** | Overdrive, Adaptive-Sync, shadow boost, low latency…, motion lab (pursuit, ghosting, frame pacing, VRR flicker, dead pixels, banding), resolution/refresh with safety timer, crosshair, input/KVM, OSD and power. |
| **Profiles & Automation** | Six brand-neutral looks plus your own, day/night schedule, per-app profiles, hotkeys, wake recovery, integrations. |
| **Display Snapshot** | Expands into a plain-language summary and recommendations. |
| **?** | Studio tools: register lab, vendor packs, GPU, REST API, diagnostics, about. |
| **⚙ Settings** (Ctrl+,) | 3D acceleration, Reduce animations, language, accent color, administrator status, and **Advanced settings** (performance mode, frame-rate limit, live stats). |

## Command line

```bash
orbit-display --list-monitors
orbit-display --brightness 70 --monitor all
orbit-display --brightness +10                 # relative; bind this to a key on macOS/Linux
orbit-display --apply-profile "Night"
orbit-display --set overdrive=1 --set low_blue_light=2 --monitor acer
orbit-display --input hdmi2                    # works with LG's vendor input register too
orbit-display --hdr toggle
orbit-display --vcp-get 0x10  ·  --vcp-set 0x10=60  ·  --scan
orbit-display --api-only --port 8421 --api-key s3cret
orbit-display --no-gpu                         # software rendering for old/buggy GPU drivers
orbit-display --performance low                # save a performance mode (auto | high | balanced | low)
orbit-display --smoke-test
```

`--monitor` accepts `default`, `primary`, `internal`, `all`, an index, a vendor id (`acer`, `dell`, `lg`…) or a monitor id. One-shot commands are forwarded to a running Orbit when one is listening on the port, so they never fight over the I²C bus.

## REST API

Runs on `http://127.0.0.1:8421` while the app is open (or headless with `--api-only`). Browse `/docs`; machine-readable schema at `/openapi.json`. See [docs/API.md](docs/API.md).

Security: bound to localhost by default; optional `X-API-Key`; Host-header and Origin checks block DNS-rebinding and cross-site requests; mutating requests must be JSON.

## Supported brands

Every DDC/CI monitor gets the standard controls. Built-in vendor packs add brand knowledge:

| Pack | Status |
|---|---|
| Acer | Gaming registers 0xE0–0xEA, conflict rules and guarded Overdrive sequence — verified on SA242Y P1 |
| LG | Vendor input register 0xF4 (community-reported) |
| Dell/Alienware, Samsung, ASUS/ROG, BenQ/ZOWIE, MSI, Gigabyte/AORUS, HP/OMEN, Lenovo/Legion, ViewSonic, AOC/AGON, Philips/Evnia, EIZO, Sony/INZONE, Xiaomi, KOORUI/HKC, iiyama, NEC, Huawei, Razer | Standard MCCS + identity and setup notes |

Missing something your monitor can do? Scan it in **Studio → Register lab → Turn this scan into a vendor pack**, or write JSON by hand: [docs/VENDOR_PACKS.md](docs/VENDOR_PACKS.md). Please share packs that work — that's how Orbit learns new brands.

## Data & privacy

Everything stays on your machine. Settings live in `%LOCALAPPDATA%\OrbitDisplay` (Windows), `~/Library/Application Support/OrbitDisplay` (macOS) or `~/.config/orbit-display` (Linux); override with `ORBIT_DISPLAY_HOME`. No telemetry. Webhooks only fire to URLs you add.

## Development

```bash
python -m pytest            # or: python tests/run_tests.py (no pytest needed)
python -m orbit_display --demo --browser
```

Layout: `orbit_display/core` (models, MCCS, EDID, DDC engine, color math) · `vendors` (packs + registry) · `platform` (windows, linux, macos, demo) · `services` (Studio facade, profiles, automation) · `api` (REST + static UI) · `ui` (desktop shell, tray, overlays, `web/`).

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [docs/TRANSLATING.md](docs/TRANSLATING.md).

## License

MIT © 2026 Antor. Orbit is not affiliated with any monitor or GPU manufacturer; brand names identify compatible hardware only. Writing undocumented vendor registers is at your own risk — Orbit marks them and asks before destructive writes.
