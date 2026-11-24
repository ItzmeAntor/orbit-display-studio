# Changelog

## 1.1.3 — 2026-11-24
* Fixed: in **Low** performance mode the 3D background stayed frozen even with Animations turned on. Low now animates lightly (24 fps, fewer particles, no blur, ~0.3 ms per frame); only **Reduce animations** shows a still background.

## 1.1.2 — 2026-11-24
* Fixed: the packaged app could fail to come back after "Restart now" (or the admin relaunch) with "Security validation failure: invalid originating onefile parent process (PID not found)". Relaunched copies now start with a clean environment.
* Fixed: after a 3D acceleration restart the new window could receive both the old and the new graphics flags; it now uses only the new setting.

## 1.1.1 — 2026-11-24
* Fixed: turning Settings switches (Reduce animations, 3D acceleration) on and off quickly could start extra animation loops, making the 3D background spin too fast, stutter and use more CPU.
* Fixed: a switch could show the wrong position after fast taps or a failed save; switches now save one change at a time and snap back if saving fails.
* Settings changes are saved strictly in order.


## 1.1.0 — 2026-11-24
* Performance system: GPU (WebGL) particle renderer with Canvas fallback, Auto/High/Balanced/Low modes with live downgrade, animations on/off, frame-rate limit, and a hardware-acceleration switch with one-click restart (`--gpu` / `--no-gpu`).
* Simple Settings menu (gear button, Ctrl+,) with 3D acceleration and Reduce animations switches, plus an Advanced settings page.
* Runs with administrator rights on Windows: the exe requests elevation, source runs relaunch through UAC with a Retry prompt, and the installer's sign-in option uses a highest-privilege scheduled task.
* Version bump script (`scripts/bump_version.py`); CI and release workflows parked in `packaging/github-workflows/` until the repository token has the `workflow` permission.


## 1.0.0 — 2026-11-24
Initial version: a vendor-neutral, cross-platform rewrite of Acer Display Studio.

* New cinematic UI (particle helix, brightness ring, tick ruler, card stack, white sheets) served to a native window or any browser.
* Vendor packs (Acer verified; LG, Dell, Samsung, ASUS, BenQ, MSI and 15 more) with brand-neutral controls, firmware rules and guarded sequences; JSON user packs created from register scans.
* Platform backends for Windows, Linux (native i2c-dev + ddcutil, xrandr, sysfs) and macOS (CoreGraphics, m1ddc/ddcctl), plus a demo backend.
* Profiles that work across brands with software fallbacks; day/evening/night schedule; per-app rules; hotkeys; wake recovery.
* Hardened local REST API (Host/Origin checks, JSON-only writes, optional API key) with OpenAPI and a docs page.
* 13 UI languages including RTL Arabic; keyboard, reduced-motion and high-contrast support.
* Imports Acer Display Studio profiles.
* Responsive layout for any window size, from 4K desktops to narrow windows.
