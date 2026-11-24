# Translating Orbit

UI strings live in `orbit_display/ui/web/i18n.js`. English is the fallback written next to each string in the code (`t("key", "English text")`), so a translation only needs the keys you translate — anything missing shows in English.

1. Add your language to `LANGS` (native name) and, for right-to-left scripts, to `RTL`.
2. Add a block to `T` with the keys you translate. Start with the stage and navigation keys used by the `es`, `zh` or `bn` blocks — they are the most complete.
3. Keep placeholders like `{name}`, `{w}`, `{hz}` unchanged.
4. Check it: `python -m orbit_display --demo --browser`, then Studio → Settings → Language.
