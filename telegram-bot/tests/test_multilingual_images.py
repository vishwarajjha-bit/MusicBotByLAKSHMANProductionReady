"""Unit tests for universal multilingual image text engine and thumbnail/wrapped card fixes."""

import importlib.util
import os
import sys
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_direct(name: str, rel_path: str):
    full_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_ml = _load_direct("multilingual_text_direct", "LakshmanMusic/utils/multilingual_text.py")
_wc = _load_direct("wrapped_card_ml_direct", "LakshmanMusic/utils/wrapped_card.py")


class MultilingualImageEngineTests(unittest.TestCase):
    def test_segment_mixed_english_and_bengali_keeps_bengali_phrase_intact(self):
        title = "Apon Manush Chena Boro Daay | আপন মানুষ চেনা বড় দায়"
        runs = _ml.segment_script_runs(title)
        scripts = [sc for sc, _ in runs]
        self.assertEqual(scripts, ["latin", "bengali"])
        self.assertIn("Apon Manush Chena Boro Daay", runs[0][1])
        self.assertEqual(runs[1][1], "আপন মানুষ চেনা বড় দায়")
        self.assertEqual(_ml.extract_required_scripts(title), ["bengali"])

    def test_detect_and_extract_all_major_world_scripts(self):
        samples = [
            ("तुम ही हो - Hindi", "devanagari"),
            ("সোনালী সকাল - Bengali", "bengali"),
            ("ਸਤ ਸ੍ਰੀ ਅਕਾਲ - Punjabi", "gurmukhi"),
            ("કેમ છો - Gujarati", "gujarati"),
            ("வணக்கம் - Tamil", "tamil"),
            ("నమస్కారం - Telugu", "telugu"),
            ("ನಮಸ್ಕಾರ - Kannada", "kannada"),
            ("നമസ്കാരം - Malayalam", "malayalam"),
            ("السلام علیکم - Urdu", "arabic"),
            ("สวัสดีครับ - Thai", "thai"),
            ("Привет мир - Russian", "cyrillic"),
            ("Καλημέρα - Greek", "greek"),
            ("アイドル - Japanese", "cjk_jp"),
            ("방탄소년단 - Korean", "hangul"),
            ("夜曲 - Chinese", "cjk"),
        ]
        for text, expected_script in samples:
            req = _ml.extract_required_scripts(text)
            self.assertIn(
                expected_script,
                req,
                f"Expected script {expected_script!r} for {text!r}, got {req!r}",
            )

    def test_normalize_stylized_latin_preserves_all_real_world_languages(self):
        mixed = "𝐀𝐩𝐨𝐧 𝓢𝓸𝓷𝓰 | আপন মানুষ | केसरिया | தமிழ் | اردو | 방탄소년단 | アイドル 🔥"
        cleaned = _ml.normalize_stylized_latin(mixed)
        self.assertIn("Apon Song", cleaned)
        self.assertIn("আপন মানুষ", cleaned)
        self.assertIn("केसरिया", cleaned)
        self.assertIn("தமிழ்", cleaned)
        self.assertIn("اردو", cleaned)
        self.assertIn("방탄소년단", cleaned)
        self.assertIn("アイドル", cleaned)
        self.assertNotIn("🔥", cleaned)

    def test_wrapped_card_preserves_all_world_scripts(self):
        self.assertEqual(_wc.normalize_display_name_for_image("தமிழ் பாடல்"), "தமிழ் பாடல்")
        self.assertEqual(_wc.normalize_display_name_for_image("اردو نغمہ"), "اردو نغمہ")
        self.assertEqual(_wc.normalize_display_name_for_image("방탄소년단"), "방탄소년단")
        self.assertEqual(_wc.normalize_display_name_for_image("আপন মানুষ চেনা"), "আপন মানুষ চেনা")

    def test_thumbnails_removed_white_notch_pill_uses_alpha_composite_and_multilingual(self):
        thumb_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "thumbnails.py")
        with open(thumb_path, "r", encoding="utf-8") as fh:
            src = fh.read()

        # White pill capsule bug is gone
        self.assertNotIn("fill=(255, 255, 255, 34)", src)
        # Translucent UI elements use dedicated overlay + alpha_composite
        self.assertIn("ui_overlay = Image.new(\"RGBA\", (W, H), (0, 0, 0, 0))", src)
        self.assertIn("canvas = Image.alpha_composite(canvas, ui_overlay)", src)
        # Multilingual renderer is wired
        self.assertIn("draw_multilingual_text", src)
        self.assertIn("wrap_multilingual_lines", src)
        self.assertIn("ensure_fonts_for_text_async", src)
        # Disk cache bumped so old broken thumbnails regenerate immediately
        self.assertIn("_v3.jpg", src)


if __name__ == "__main__":
    unittest.main()
