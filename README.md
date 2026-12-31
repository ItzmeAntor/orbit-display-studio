<p align="center">
  <img src="orbit_display/ui/web/assets/orbit.svg" width="88" alt="Orbit logo">
</p>

<h1 align="center">Orbit Display Studio</h1>

<p align="center"><b>Universal monitor control for Windows, macOS and Linux.</b><br>
Brightness, color, HDR, overdrive, Adaptive-Sync, looks and schedules — for any brand, over DDC/CI.</p>

<p align="center">
  <a href="https://github.com/ItzmeAntor/orbit-display-studio/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/ItzmeAntor/orbit-display-studio?color=ff7a1a"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-ff7a1a"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-1f1a1d">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-1f1a1d">
</p>

<p align="center">
  <a href="https://github.com/ItzmeAntor/orbit-display-studio/releases/latest"><b>Download</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#command-line">Command line</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

<p align="center"><img src="docs/screenshots/main.png" alt="Orbit Display Studio main screen" width="900"></p>

**Orbit Display Studio** is a free, open-source app that lets you control your monitor from your desktop instead of fiddling with its buttons. Adjust brightness, contrast and color; switch overdrive, Adaptive-Sync and low blue light; toggle HDR; change resolution and refresh rate safely; and switch inputs. It works with Acer, Dell, LG, Samsung, ASUS, BenQ, MSI and practically any other DDC/CI monitor, plus laptop screens. Save your settings as a look that works on every brand, and let Orbit switch looks when a game opens or when it gets dark.

Made by **Antor**.

## Download

| Platform | Get it |
|---|---|
| Windows 10/11 | `OrbitDisplayStudio-1.4.0-Setup.exe` (installer) or `OrbitDisplayStudio.exe` (portable) from [Releases](https://github.com/ItzmeAntor/orbit-display-studio/releases/latest) |
| macOS / Linux | Run from source (below) or build your own app with `python build.py` |

> Orbit runs as **administrator** on Windows because it controls monitor hardware directly. Windows shows a permission prompt when it starts. Choose "Start Orbit when I sign in" in the installer to start it in the tray without a prompt each time.
>
> Windows SmartScreen may warn about a new, unsigned app. Choose **More info → Run anyway**. Every release lists SHA-256 checksums so you can verify the download.

## Screenshots

| Gaming | Looks | Eye comfort |
|---|---|---|
| <img src="docs/screenshots/gaming.png" alt="Gaming page"> | <img src="docs/screenshots/profiles.png" alt="Looks page"> | <img src="docs/screenshots/picture.png" alt="Eye comfort page"> |

---

## Highlights

| | |
|---|---|
| **Any monitor** | Works with almost every external monitor made in the last 15 years (DDC/CI) and with laptop screens. If a monitor can't be controlled directly, Orbit dims and tints the picture instead. |
| **One look for every brand** | A saved look sets brightness, color and gaming options on Acer, Dell, LG or Samsung alike. |
| **Knows the brand** | Some monitors block one setting while another is on. On Acer, Orbit switches Adaptive-Sync off for a moment, changes Overdrive and switches it back on. |
| **Safe** | After a resolution change you have 10 seconds to keep it, or Orbit goes back by itself. Resets ask first. |
| **Fn keys follow the mouse** | On Windows laptops the Fn brightness keys change the screen the mouse is on, external monitors included, with Orbit's own popup in 8 styles. |
| **Works by itself** | Brightness and warmth by time of day, a look per game or app, keyboard shortcuts, and your resolution back after sleep. |
| **Runs on any PC** | The moving background can be simplified or switched off, and Orbit steps down by itself if it stutters. |
| **English and Bangla** | Also usable with the keyboard only, with reduced motion and with high contrast. |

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

## The window

| Part | What it does |
|---|---|
| **Ring and bar** | The brightness. Drag, scroll or use the arrow keys. |
| **Name (top right)** | The screen you are changing. Click it to choose another one or to give all screens the same brightness. |
| **Eye comfort** | Warmer colors for the evening. |
| **Picture** | Contrast and colors, resolution and refresh rate, HDR, input, sound, screen off and reset. |
| **Gaming** | Overdrive, Adaptive-Sync, shadow boost, low input lag and a crosshair. |
| **Looks** | Six ready-made looks plus your own, the day and night schedule, looks per game or app, and keyboard shortcuts. |
| **?** | Short help. |
| **⚙** (Ctrl+,) | Brightness keys and popup, language, color, moving background, and "Report a problem". |

## Command line

```bash
orbit-display --list-monitors
orbit-display --brightness 70 --monitor all
orbit-display --brightness +10                 # relative; bind this to a key on macOS/Linux
orbit-display --apply-profile "Night"
orbit-display --set overdrive=1 --set low_blue_light=2 --monitor acer
orbit-display --input hdmi2
orbit-display --hdr toggle
orbit-display --no-gpu                         # if the window flickers or stays black
```

`--monitor` accepts `default`, `primary`, `internal`, `all`, a number, a brand (`acer`, `dell`, `lg`…) or a monitor id from `--list-monitors`. Commands are passed to an Orbit that is already open, so the two never talk to the monitor at the same time. `orbit-display --help` lists everything.

## Supported brands

Every DDC/CI monitor gets the standard controls: brightness, contrast, colors, input, volume and power. Orbit knows more about these:

| Brand | Extra |
|---|---|
| Acer | Gaming settings, tested on the SA242Y P1 |
| LG | Switching inputs the LG way (reported by users) |

Something missing on your monitor? [Open an issue](https://github.com/ItzmeAntor/orbit-display-studio/issues) with the model name. Brands are described in `orbit_display/vendors/packs.py`.

## Data & privacy

Everything stays on your machine. Settings live in `%LOCALAPPDATA%\OrbitDisplay` (Windows), `~/Library/Application Support/OrbitDisplay` (macOS) or `~/.config/orbit-display` (Linux); override with `ORBIT_DISPLAY_HOME`. Orbit sends nothing over the internet. Its window talks to a small server that only this PC can reach.

## Development

```bash
python -m pytest            # or: python tests/run_tests.py (no pytest needed)
python -m orbit_display --demo --browser
```

Layout: `orbit_display/core` (models, DDC engine, color math) · `vendors` (what each brand can do) · `platform` (windows, linux, macos, demo) · `services` (Studio, profiles, automation) · `api` (local server for the window) · `ui` (window, tray, overlays, `web/`).

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [docs/TRANSLATING.md](docs/TRANSLATING.md).

## License

MIT © 2026 Antor. Orbit is not affiliated with any monitor or GPU manufacturer; brand names identify compatible hardware only.
