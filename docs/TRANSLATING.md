# Translating Orbit

Orbit ships in English and Bangla. A language is added when it is complete, so nobody sees a mix of two languages.

The texts live in `orbit_display/ui/web/i18n.js`. English is written next to each text in the code (`t("key", "English text")`), and the `bn` block shows every key that needs a translation.

1. Copy the `bn` block in `T`, rename it to your language code and translate every text.
2. Add your language to `LANGS` with its own name.
3. Keep placeholders like `{name}` and `{n}` unchanged.
4. Check it: `python -m orbit_display --demo --browser`, then ⚙ → Language. Open every page and look for English.
