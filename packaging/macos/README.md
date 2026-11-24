# macOS

* `python build.py` produces `dist/Orbit Display Studio.app` (unsigned). Sign and notarize with your Developer ID:
  `codesign --deep --force --options runtime --sign "Developer ID Application: …" "dist/Orbit Display Studio.app"`
  then `xcrun notarytool submit … --wait` and `xcrun stapler staple`.
* External monitor DDC/CI: `brew install m1ddc` (Apple Silicon) or `brew install ddcctl` (Intel).
* Built-in brightness from the CLI: `brew install brightness`.
* Software color (gamma tables), resolution and refresh changes work with no extra installs.
