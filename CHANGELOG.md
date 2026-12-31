# Changelog

## 1.4.1 — 2026-12-31
* Clearer Bangla: titles, buttons and choices stay English, and only the explanations are Bangla, rewritten in everyday words. The language is now called "English + বাংলা".
* Bangla text uses the clean Windows font (Nirmala UI) instead of whichever Bangla font is installed.

## 1.4.0 — 2026-12-31
* New: every setting shows its default. When you change something, the default becomes a button that puts it back.
* New: "All back to default" at the bottom of each page.
* "Your monitor doesn't say what this is set to" disappears once you pick something.
* Fixed: when a change can't be saved, sliders and lists go back to the value that is really set.
* Fixed: "Reset picture" now also resets the picture mode and color strength, and "See in dark places" goes back to 5.

## 1.3.0 — 2026-12-31
* New, simpler window: 16 pages in plain words instead of 31. Eye comfort is on the home screen, looks are switched with one press, and every text is available in Bangla.
* Hold a Fn brightness key and move the mouse: the screen under the mouse takes over at once. Brightness glides instead of jumping.
* Fixed: turning the brightness ring past 100% made it jump to about 50%.
* Fixed: a single missed reply could leave a monitor dimmed in software although it showed full brightness.
* Fixed: eye comfort came off after sleep, replugging, or a resolution or HDR change, and after restarting Orbit. It is put back now.
* Fixed: after sleep Orbit no longer replaces the brightness you set by hand.
* Fixed: the day and night schedule could miss a change while the monitor was waking up, and mixed up a night that starts after midnight. Changes to it apply at once.
* Fixed: looks no longer change your resolution, and closing a game no longer switches the monitor's input.
* Fixed: looks saved with Bangla or other non-Latin names replaced each other.
* Fixed: a single letter could be taken as a global shortcut.
* Fixed: closing a full-screen game could leave the desktop in the game's resolution or HDR mode.
* Fixed: "Restart now" could bring Orbit back hidden, and starting it twice quickly could run two copies.
* Fixed: pressing Keep after a second resolution change could still go back to the old one.
* Fixed: the report file no longer contains web addresses or the Windows user name.
* Command line: --hdr and --set print the screen name and plain characters; --hdr works with --monitor all.
* Every page has one switch that really means on or off; the separate "automation engine" is gone.
* Removed: register lab, vendor pack editor, GPU and API pages, motion lab, Home Assistant, Stream Deck and webhooks, software gamma curves, and eleven unfinished translations.

## 1.2.0 — 2026-12-31
* New: the laptop's Fn brightness keys follow the mouse. They change the screen the mouse is on, over DDC/CI for external monitors.
* New: brightness popup in 8 styles (Orbit, Windows, Ring, Vertical, Blocks, Big number, Minimal, Edge line) with theme, color, size and position. Orbit shows its own popup instead of the Windows one; both can be changed in Settings.
* Fixed: the window opened larger than the screen and partly under the taskbar on scaled displays.
* Fixed: Orbit kept drawing its 3D background at full speed while hidden in the tray (about 77% of a CPU core on a laptop, now about 3%). An open window uses about a third of what it did, and nothing is drawn behind an open page.
* Brightness steps reach the monitor twice as fast (one DDC/CI message instead of two).
* Fixed: registers that a monitor never answers (0xE8 on the Acer SA242Y P1) showed the value of another register. Orbit now recognises them and says the state is unknown.
* Fixed: Windows closed Orbit when the laptop was unplugged, and after 3 days, if it was started at sign-in.
* Fixed: a system proxy or VPN client could get between Orbit and its own running copy.
* Notifications appear at the top so they don't cover the buttons you are using.
* Fixed: buttons that seemed dead. A click had to wait while Orbit re-read the whole monitor (1 to 4 seconds on many displays); clicks now go first and background reads step aside.
* Fixed: a button could look selected although the monitor refused or ignored the command. Orbit reads the setting back, tells you, and returns the button to the real value.
* Fixed: one lost reply from the monitor greyed out a working control. Reads are retried and the last known value is kept.
* Buttons show when they are working, ignore accidental double clicks, and always report an error.
* Fixed: Export did nothing in the desktop window.
* Fixed: turning on the schedule, per-app profiles or hotkeys had no effect until the engine was started by hand, and the engine did not come back after restarting Orbit.
* Fixed: after a game closed, your own look was not restored. "Go back to my previous look" is the new default.
* Fixed: waking from sleep could replace the resolution and refresh rate you had chosen.
* Fixed: a damaged settings or automation file was silently reset. Orbit now recovers from a backup and keeps the damaged file.
* Fixed: a profile was reported as applied even when every change failed.
* Fixed: Eye comfort ignored the color temperature on monitors with their own blue-light filter.
* Fixed: opening Orbit twice started two copies competing for the monitor; the second start now opens the running window.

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
