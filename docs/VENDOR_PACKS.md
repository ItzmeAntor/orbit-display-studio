# Vendor packs

A vendor pack teaches Orbit what a monitor brand can do beyond standard MCCS. Packs are JSON files in the `vendors/` folder of Orbit's data directory (Studio → About shows the path), or created from the UI (**Studio → Register lab → Turn this scan into a vendor pack**) or via `POST /api/v1/vendors`.

User packs override built-in ones with the same PNP code.

## Schema

```json
{
  "vendor_id": "msi-mag",                 // a-z 0-9 _ - (max 41)
  "name": "MSI MAG",
  "pnp_codes": ["MSI"],                   // 3-letter EDID manufacturer ids
  "notes": "Verified on MAG274QRF-QD firmware 1.2",
  "verified_models": ["MAG274QRF-QD"],
  "include_standard_controls": true,      // keep brightness/contrast/input/... (default true)

  "registers": [
    { "code": "0xE5", "name": "Response time", "values": { "0": "Normal", "1": "Fast", "2": "Fastest" },
      "min": 0, "max": 2, "caution": true, "destructive": false, "description": "…" }
  ],

  "controls": [
    { "key": "overdrive", "code": "0xE5", "levels": [0, 1, 2], "labels": ["Off", "Fast", "Fastest"] },
    { "key": "black_equalizer", "code": "0xE6", "scale": [0, 20] },
    { "key": "picture_mode", "code": "0xDC" }
  ],

  "sequences": [
    { "target": "overdrive", "guard_code": "0xE6", "guard_on": 1, "guard_off": 0, "reason": "Firmware locks overdrive while VRR is on" }
  ],

  "input_code": "0x60",
  "input_values": { "0x11": "HDMI-1", "0x0F": "DisplayPort-1" },

  "reset_picture": [["0x12", 50], ["0x14", 5]],
  "reset_gaming": [["0xE5", 1]]
}
```

### Control keys

`brightness, contrast, sharpness, gamma, color_preset, red_gain, green_gain, blue_gain, picture_mode, input, volume, mute, osd_lock, osd_language, power, overdrive, adaptive_sync, low_blue_light, black_equalizer, dynamic_contrast, low_latency, crosshair_hw, motion_blur_reduction, eco_mode, backlight_fine`

* **levels** – raw value for each normalised level. Normalised levels: `overdrive` Off/Normal/Fast/Fastest, `adaptive_sync` Off/On, `low_blue_light` Off/Low/Medium/High/Max, `dynamic_contrast` Off/On/Auto/High.
* **scale** – linear mapping of the normalised range (e.g. `black_equalizer` 0–10) to the raw range.
* neither – raw value passes through (with options from the register's `values`).

## Contributing a pack

1. Scan your monitor and try each register carefully (one at a time, write the value you read back first).
2. Save the pack, test it with a profile, then open a pull request adding it to `orbit_display/vendors/packs.py` or as JSON under `docs/community-packs/` with the model and firmware you verified.
