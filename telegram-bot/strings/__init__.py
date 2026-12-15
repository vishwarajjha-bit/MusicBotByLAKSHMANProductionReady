#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import sys
from pathlib import Path

import yaml

languages = {}
languages_present = {}

_LANGS_DIR = Path(__file__).resolve().parent / "langs"
_PREFERRED_ORDER = (
    "en",
    "hi",
    "bn",
    "ar",
    "de",
    "es",
    "fr",
    "ja",
    "my",
    "pa",
    "pt",
    "ru",
    "tr",
    "zh",
)


def get_string(lang: str):
    return languages.get(lang, languages["en"])


def _load_all_languages() -> None:
    en_path = _LANGS_DIR / "en.yml"
    with en_path.open("r", encoding="utf8") as fh:
        languages["en"] = yaml.safe_load(fh)
    languages_present["en"] = languages["en"]["name"]

    discovered = sorted(p.stem for p in _LANGS_DIR.glob("*.yml") if p.stem != "en")
    ordered = [c for c in _PREFERRED_ORDER if c != "en" and c in discovered] + [
        c for c in discovered if c not in _PREFERRED_ORDER
    ]

    for language_name in ordered:
        lang_path = _LANGS_DIR / f"{language_name}.yml"
        with lang_path.open("r", encoding="utf8") as fh:
            languages[language_name] = yaml.safe_load(fh)
        for item in languages["en"]:
            if item not in languages[language_name]:
                languages[language_name][item] = languages["en"][item]
        try:
            languages_present[language_name] = languages[language_name]["name"]
        except Exception:
            print("There is some issue with the language file inside bot.")
            sys.exit()


_load_all_languages()
