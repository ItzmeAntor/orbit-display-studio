# Contributing

Thanks for helping Orbit support more monitors, systems and languages!

* **Run it without hardware:** `python -m orbit_display --demo --browser`.
* **Tests:** `python -m pytest` (or `python tests/run_tests.py`). New features need a test against the demo backend.
* **Vendor packs:** the most valuable contribution. See [orbit_display/vendors/packs.py](orbit_display/vendors/packs.py); always state the model and firmware you verified on.
* **Platforms:** backends implement `orbit_display/platform/base.py`. Keep defaults safe: unsupported features raise `UnsupportedFeatureError`, never guess.
* **UI:** plain ES modules in `orbit_display/ui/web/`, no build step, no CDNs, no `innerHTML` with data — use the `h()` helper.
* **Translations:** see [docs/TRANSLATING.md](docs/TRANSLATING.md).
* **Style:** Python 3.10+, type hints, standard library in the core.

Be kind in reviews and issues.
