# Translating Orbit

Orbit ships in English and in "English + বাংলা". Names, buttons and choices stay English in both, because people know these words from Windows and games. Everything that explains something is Bangla, in everyday words, and calls things by the English name on the screen.

The texts live in `orbit_display/ui/web/i18n.js`. English is written next to each text in the code (`t("key", "English text")`), and the `bn` block holds the translated sentences.

1. For another language, copy the `bn` block in `T`, rename it to the language code and translate the sentences.
2. Add the language to `LANGS`.
3. Keep placeholders like `{name}` and `{n}` unchanged.
4. Check it: `python -m orbit_display --demo --browser`, then ⚙ → Language. `tests/test_ui_texts.py` finds missing sentences.
