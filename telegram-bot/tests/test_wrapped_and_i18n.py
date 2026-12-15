import datetime as _dt
import importlib.util
import os
import re
import sys
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_module(name: str, rel_path: str):
    abs_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, abs_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


bot_i18n = _load_module("bot_i18n_mod", "LakshmanMusic/utils/bot_i18n.py")
wrapped_card = _load_module("wrapped_card_mod", "LakshmanMusic/utils/wrapped_card.py")

get_localized_help_page = bot_i18n.get_localized_help_page
t = bot_i18n.t
current_iso_week_key = wrapped_card.current_iso_week_key
current_iso_week_key_ist = wrapped_card.current_iso_week_key_ist
normalize_display_name_for_image = wrapped_card.normalize_display_name_for_image
should_run_weekly_wrapped = wrapped_card.should_run_weekly_wrapped
format_wrapped_caption_html = wrapped_card.format_wrapped_caption_html
format_ist_time_12h = wrapped_card.format_ist_time_12h
shift_ist_time = wrapped_card.shift_ist_time
compute_next_wrapped_run_ist = wrapped_card.compute_next_wrapped_run_ist
format_clock_status_lines = wrapped_card.format_clock_status_lines


def _extract_yaml_keys(path: str):
    try:
        import yaml  # type: ignore

        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return set(data.keys()) if isinstance(data, dict) else set()
    except Exception:
        keys = set()
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"^([A-Za-z0-9_]+)\s*:", line)
                if m:
                    keys.add(m.group(1))
        return keys


class WrappedCardAndI18nTests(unittest.TestCase):
    def test_normalize_custom_unicode_fonts(self):
        # Mathematical Bold / Script / Fraktur / Circled / Small Caps / Fullwidth
        self.assertEqual(normalize_display_name_for_image("𝐋𝐚𝐤𝐬𝐡𝐦𝐚𝐧"), "Lakshman")
        self.assertEqual(normalize_display_name_for_image("𝓡𝓸𝓱𝓲𝓽"), "Rohit")
        self.assertEqual(normalize_display_name_for_image("𝔎𝔞𝔯𝔞𝔫"), "Karan")
        self.assertEqual(normalize_display_name_for_image("Ⓐⓝⓙⓐⓛⓘ"), "Anjali")
        self.assertEqual(normalize_display_name_for_image("ᴀᴀʀᴀᴠ"), "AARAV")
        self.assertEqual(normalize_display_name_for_image("ＡＢＣ１２３"), "ABC123")
        # Tai Viet, Cherokee, Canadian Syllabics, Cyrillic & ornamental brackets
        self.assertEqual(normalize_display_name_for_image("꧁ꪖꪜꪱ꧂"), "avi")
        self.assertEqual(normalize_display_name_for_image("𓆩ᎪᏴᏟ𓆪"), "ABC")
        self.assertEqual(normalize_display_name_for_image("ᗩᗷᑕ"), "ABC")
        self.assertEqual(normalize_display_name_for_image("АВСН"), "ABCH")

    def test_normalize_preserves_indic_scripts_and_transliterates_when_no_font(self):
        self.assertEqual(normalize_display_name_for_image("<b>राहुल शर्मा</b>"), "राहुल शर्मा")
        self.assertEqual(normalize_display_name_for_image("সৌরভ দাস"), "সৌরভ দাস")
        self.assertEqual(normalize_display_name_for_image("🔥✨💎"), "Listener")
        self.assertEqual(normalize_display_name_for_image(""), "Listener")
        # When server lacks Indic fonts, cleanly transliterate to ASCII Latin (zero boxes!)
        deva_latin = normalize_display_name_for_image("राहुल शर्मा", allow_deva=False)
        self.assertTrue(deva_latin.isascii(), f"Expected ASCII Latin, got: {deva_latin}")
        self.assertIn("rahul", deva_latin.lower())
        beng_latin = normalize_display_name_for_image("সৌরভ দাস", allow_beng=False)
        self.assertTrue(beng_latin.isascii(), f"Expected ASCII Latin, got: {beng_latin}")
        self.assertIn("das", beng_latin.lower())

    def test_format_wrapped_caption_html_top_10_tagged_listeners(self):
        listeners = [
            {"user_id": 1000 + i, "name": f"User <{i}> LongDisplayNameHere", "plays": 15 - i, "is_anonymous": False}
            for i in range(1, 10)
        ]
        # Even if a real user had is_anonymous=True, their real account name & tag must appear
        listeners.append({"user_id": 1010, "name": "Lakshman Sharma", "plays": 1, "is_anonymous": True})
        # Legacy user_id=0 Anonymous Admin placeholder must be excluded completely
        listeners.append({"user_id": 0, "name": "Anonymous Admin", "plays": 99, "is_anonymous": True})

        recap = {
            "total_plays": 95,
            "unique_songs": 42,
            "unique_listeners": 10,
            "total_duration_sec": 7500,
            "top_listeners": listeners,
        }
        caption = format_wrapped_caption_html(
            "Ondine Music Lounge",
            recap,
            period_label="Last 7 Days",
            auto_post=True,
            now_utc=_dt.datetime(2026, 12, 6, 15, 0, tzinfo=_dt.timezone.utc),
        )
        self.assertLessEqual(len(caption), 1024)
        self.assertIn("Weekly Auto-Wrapped", caption)
        self.assertIn("Top 10 Listeners", caption)
        # Verify numbered 1..9 rows and clickable tg://user tags
        for idx in range(1, 10):
            self.assertIn(f'{idx}. <a href="tg://user?id={1000 + idx}">', caption)
            self.assertIn(f"— <b>{15 - idx} songs</b>", caption)
        # 10th listener shows real account name + clickable tag, singular "1 song"
        self.assertIn('10. <a href="tg://user?id=1010">Lakshman Sharma</a> — <b>1 song</b>', caption)
        # Never show Anonymous Admin or id=0 anywhere
        self.assertNotIn("Anonymous Admin", caption)
        self.assertNotIn("tg://user?id=0", caption)

    def test_should_run_weekly_wrapped_schedule(self):
        # Sunday 2026-12-06 at 15:00 UTC (weekday == 6, 20:30 IST)
        sunday_15 = _dt.datetime(2026, 12, 6, 15, 0, tzinfo=_dt.timezone.utc)
        week_key = current_iso_week_key(sunday_15)

        self.assertTrue(
            should_run_weekly_wrapped(
                {"enabled": True, "weekday": 6, "hour_utc": 14, "last_sent_week": ""},
                sunday_15,
            )
        )
        # Wrong weekday
        self.assertFalse(
            should_run_weekly_wrapped(
                {"enabled": True, "weekday": 0, "hour_utc": 14, "last_sent_week": ""},
                sunday_15,
            )
        )
        # Too early in the day
        self.assertFalse(
            should_run_weekly_wrapped(
                {"enabled": True, "weekday": 6, "hour_utc": 18, "last_sent_week": ""},
                sunday_15,
            )
        )
        # Already sent this ISO week
        self.assertFalse(
            should_run_weekly_wrapped(
                {"enabled": True, "weekday": 6, "hour_utc": 14, "last_sent_week": week_key},
                sunday_15,
            )
        )
        # Disabled by owner
        self.assertFalse(
            should_run_weekly_wrapped(
                {"enabled": False, "weekday": 6, "hour_utc": 14, "last_sent_week": ""},
                sunday_15,
            )
        )

    def test_ist_precision_schedule_and_clock_helpers(self):
        # 2026-12-06 15:00 UTC == Sunday 20:30 IST
        sunday_2030_ist = _dt.datetime(2026, 12, 6, 15, 0, tzinfo=_dt.timezone.utc)
        sunday_2029_ist = _dt.datetime(2026, 12, 6, 14, 59, tzinfo=_dt.timezone.utc)
        ist_week = current_iso_week_key_ist(sunday_2030_ist)

        sched = {"enabled": True, "weekday": 6, "hour_ist": 20, "minute_ist": 30, "last_sent_week": ""}
        self.assertFalse(should_run_weekly_wrapped(sched, sunday_2029_ist))
        self.assertTrue(should_run_weekly_wrapped(sched, sunday_2030_ist))
        self.assertFalse(
            should_run_weekly_wrapped({**sched, "last_sent_week": ist_week}, sunday_2030_ist)
        )

        # Time formatting & shifting across midnight
        self.assertEqual(format_ist_time_12h(20, 30), "08:30 PM")
        self.assertEqual(format_ist_time_12h(0, 0), "12:00 AM")
        self.assertEqual(format_ist_time_12h(12, 15), "12:15 PM")
        self.assertEqual(shift_ist_time(23, 45, 30), (0, 15))
        self.assertEqual(shift_ist_time(0, 10, -15), (23, 55))

        # Next run & live clock status
        nxt = compute_next_wrapped_run_ist(6, 20, 30, now_utc=sunday_2029_ist)
        self.assertEqual((nxt.day, nxt.hour, nxt.minute), (6, 20, 30))
        nxt_after = compute_next_wrapped_run_ist(6, 20, 30, now_utc=sunday_2030_ist)
        self.assertEqual((nxt_after.day, nxt_after.hour, nxt_after.minute), (13, 20, 30))

        clock = format_clock_status_lines(sunday_2030_ist)
        self.assertIn("Sunday", clock["ist_date"])
        self.assertIn("08:30:00 PM IST", clock["ist_time"])
        self.assertIn("15:00:00 UTC", clock["utc_full"])

    def test_bot_i18n_translations_and_help_pages(self):
        all_14 = ("en", "hi", "bn", "ar", "de", "es", "fr", "ja", "my", "pa", "pt", "ru", "tr", "zh")
        self.assertEqual(tuple(bot_i18n.SUPPORTED_EXTENDED_LANGS), all_14)

        en_msg = t("en", "voteskip_disabled")
        fallback_msg = t("xx_unknown", "voteskip_disabled")
        self.assertTrue(len(en_msg) > 10)
        self.assertEqual(fallback_msg, en_msg)

        en_keys = set(bot_i18n._EXTENDED_STRINGS["en"].keys())
        for lang in all_14:
            self.assertEqual(
                set(bot_i18n._EXTENDED_STRINGS[lang].keys()),
                en_keys,
                f"Missing extended string keys for {lang}",
            )
            display_name = bot_i18n.LANGUAGE_DISPLAY_NAMES[lang]
            self.assertEqual(bot_i18n.resolve_lang_code(display_name), lang)
            labels = bot_i18n.get_help_menu_labels(display_name)
            self.assertEqual(set(labels.keys()), {"fx", "wrapped", "miniapp", "guide"})
            if lang != "en":
                self.assertNotEqual(t(lang, "voteskip_disabled"), en_msg)
                self.assertNotEqual(labels["guide"], bot_i18n.get_help_menu_labels("en")["guide"])
                for idx in range(1, 13):
                    page = f"hb{idx}"
                    text = get_localized_help_page(lang, page, "DEFAULT_FALLBACK")
                    self.assertNotEqual(text, "DEFAULT_FALLBACK", f"Missing help page {page} for {lang}")
                    self.assertTrue(len(text) > 30, f"Too short help page {page} for {lang}")

    def test_all_14_yaml_key_parity_with_en(self):
        langs_dir = os.path.join(BOT_ROOT, "strings", "langs")
        en_keys = _extract_yaml_keys(os.path.join(langs_dir, "en.yml"))
        self.assertGreater(len(en_keys), 100)

        all_14 = ("en", "hi", "bn", "ar", "de", "es", "fr", "ja", "my", "pa", "pt", "ru", "tr", "zh")
        for code in all_14:
            path = os.path.join(langs_dir, f"{code}.yml")
            self.assertTrue(os.path.isfile(path), f"Missing language YAML: {code}.yml")
            missing = en_keys - _extract_yaml_keys(path)
            self.assertEqual(missing, set(), f"Missing keys in {code}.yml: {sorted(missing)}")


if __name__ == "__main__":
    unittest.main()
