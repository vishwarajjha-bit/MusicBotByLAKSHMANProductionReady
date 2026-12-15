"""Unit tests for DM Track Info, Log Channel anonymous-admin buttons, and social-media speedups."""

import importlib.util
import os
import types
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_direct(name: str, rel_path: str):
    full_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


_log_helpers = _load_direct("log_helpers_direct", "LakshmanMusic/utils/log_helpers.py")
_track_info = _load_direct("track_info_direct", "LakshmanMusic/utils/track_info.py")

build_group_url = _log_helpers.build_group_url
build_log_button_specs = _log_helpers.build_log_button_specs
format_actor_mention = _log_helpers.format_actor_mention
format_left_group_log_text = _log_helpers.format_left_group_log_text
format_new_group_log_text = _log_helpers.format_new_group_log_text
get_recent_chat_actor = _log_helpers.get_recent_chat_actor
remember_chat_actor = _log_helpers.remember_chat_actor
should_emit_log_event = _log_helpers.should_emit_log_event

build_track_info_caption = _track_info.build_track_info_caption
extract_clean_vidid = _track_info.extract_clean_vidid
format_compact_views = _track_info.format_compact_views
format_duration_from_seconds = _track_info.format_duration_from_seconds
normalize_track_info_record = _track_info.normalize_track_info_record
parse_youtube_watch_html = _track_info.parse_youtube_watch_html


class TrackInfoTests(unittest.TestCase):
    def test_extract_clean_vidid_handles_info_prefix_and_urls(self):
        self.assertEqual(extract_clean_vidid("info_dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_clean_vidid("vid_dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_clean_vidid("live_dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_clean_vidid("dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(
            extract_clean_vidid("https://youtu.be/dQw4w9WgXcQ?si=abc"),
            "dQw4w9WgXcQ",
        )
        self.assertEqual(
            extract_clean_vidid("https://www.youtube.com/shorts/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )
        self.assertIsNone(extract_clean_vidid("soc_abcdef1234"))
        self.assertIsNone(extract_clean_vidid(""))

    def test_format_compact_views_and_duration(self):
        self.assertEqual(format_compact_views("1250000"), "1.2M views")
        self.assertEqual(format_compact_views(45200), "45.2K views")
        self.assertEqual(format_compact_views({"short": "9.1M views"}), "9.1M views")
        self.assertEqual(format_compact_views(None), "N/A")
        self.assertEqual(format_duration_from_seconds(215), "03:35")
        self.assertEqual(format_duration_from_seconds(3665), "1:01:05")
        self.assertEqual(format_duration_from_seconds("04:12"), "04:12")
        self.assertEqual(format_duration_from_seconds(None), "N/A")

    def test_parse_youtube_watch_html_extracts_full_metadata(self):
        sample_html = (
            '<html><script>var ytInitialPlayerResponse = {"videoDetails":{'
            '"videoId":"dQw4w9WgXcQ","title":"Rick Astley \\"Never\\" Gonna Give You Up",'
            '"lengthSeconds":"213","channelId":"UCuAXFkgsw1L7xaCfnd5JJOw",'
            '"viewCount":"1500000000","author":"Rick Astley"},'
            '"microformat":{"playerMicroformatRenderer":{"publishDate":"2009-10-25T06:57:33Z"}}};'
            "</script></html>"
        )
        parsed = parse_youtube_watch_html(sample_html, "dQw4w9WgXcQ")
        self.assertEqual(parsed["title"], 'Rick Astley "Never" Gonna Give You Up')
        self.assertEqual(parsed["duration"], "03:33")
        self.assertEqual(parsed["views"], "1.5B views")
        self.assertEqual(parsed["channel"], "Rick Astley")
        self.assertEqual(
            parsed["channellink"],
            "https://www.youtube.com/channel/UCuAXFkgsw1L7xaCfnd5JJOw",
        )
        self.assertEqual(parsed["published"], "2009-10-25")
        self.assertEqual(parsed["link"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_normalize_track_info_survives_missing_nested_fields(self):
        # Simulates broken VideosSearch payload where viewCount/channel/publishedTime are None
        broken = {
            "title": "Kesariya <Official>",
            "duration": None,
            "viewCount": None,
            "publishedTime": None,
            "channel": None,
            "thumbnails": [],
        }
        norm = normalize_track_info_record(broken, "BddP6PYo2gs", default_thumb="https://example.com/t.jpg")
        self.assertEqual(norm["title"], "Kesariya <Official>")
        self.assertEqual(norm["duration"], "N/A")
        self.assertEqual(norm["views"], "N/A")
        self.assertEqual(norm["published"], "N/A")
        self.assertEqual(norm["channel"], "YouTube")
        self.assertEqual(norm["channellink"], "https://www.youtube.com/watch?v=BddP6PYo2gs")
        self.assertEqual(norm["link"], "https://www.youtube.com/watch?v=BddP6PYo2gs")
        self.assertEqual(norm["thumbnail"], "https://i.ytimg.com/vi/BddP6PYo2gs/hqdefault.jpg")

    def test_normalize_track_info_rejects_webp_thumbnail_for_telegram_jpeg(self):
        payload = {
            "title": "Test Song",
            "thumbnails": [{"url": "https://i.ytimg.com/vi_webp/dQw4w9WgXcQ/hqdefault.webp?sqp=123"}],
        }
        norm = normalize_track_info_record(payload, "dQw4w9WgXcQ")
        self.assertEqual(norm["thumbnail"], "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")

    def test_build_track_info_caption_quotes_href_escapes_html_and_fixes_tag_order(self):
        template = (
            "<u><b>ᴛʀᴀᴄᴋ ɪɴғᴏ</u></b>\n"
            "📌 {0} | ⏳ {1} | 👀 {2} | 📅 {3}\n"
            "📎 <a href={4}>{5}</a>\n"
            "⚡ {6}"
        )
        info = {
            "title": "A <B> & C",
            "duration": "03:33",
            "views": "1.5B views",
            "published": "2009-10-25",
            "channellink": "https://www.youtube.com/channel/UC123?a=1&b=2",
            "channel": "Rick <Official>",
        }
        rendered = build_track_info_caption(template, info, '<a href="tg://user?id=1">Bot</a>')
        self.assertIn("<u><b>ᴛʀᴀᴄᴋ ɪɴғᴏ</b></u>", rendered)
        self.assertNotIn("</u></b>", rendered)
        self.assertIn('href="https://www.youtube.com/channel/UC123?a=1&amp;b=2"', rendered)
        self.assertIn("A &lt;B&gt; &amp; C", rendered)
        self.assertIn("Rick &lt;Official&gt;", rendered)

    def test_start_pm_has_no_conditional_shadowed_imports(self):
        """Regression guard: importing styled_button/InlineKeyboardButton inside `if name.startswith('pl_')`
        turned them into unassigned local vars for `elif name[0:3] == 'inf'`, raising UnboundLocalError."""
        import ast

        start_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "bot", "start.py")
        with open(start_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=start_path)

        top_imports = set()
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    top_imports.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    top_imports.add(alias.asname or alias.name.split(".")[0])

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "start_pm":
                shadowed = []
                for sub in ast.walk(node):
                    if isinstance(sub, ast.ImportFrom):
                        for alias in sub.names:
                            local_name = alias.asname or alias.name
                            if local_name in top_imports:
                                shadowed.append(local_name)
                self.assertEqual(
                    shadowed,
                    [],
                    f"start_pm shadows top-level imports (causes UnboundLocalError): {shadowed}",
                )


class LogChannelHelperTests(unittest.TestCase):
    def test_resolved_admin_user_gets_clickable_user_button_plus_group_button(self):
        fake_user = types.SimpleNamespace(id=123456, first_name="Rohan", username="rohan")
        specs = build_log_button_specs(
            actor_user=fake_user,
            chat_title="Chill Music VC",
            chat_username="chillmusicvc",
            style="success",
        )
        self.assertEqual(len(specs), 2)
        self.assertEqual(specs[0]["user_id"], 123456)
        self.assertEqual(specs[0]["text"], "Rohan")
        self.assertEqual(specs[0]["style"], "success")
        self.assertEqual(specs[1]["url"], "https://t.me/chillmusicvc")

    def test_anonymous_admin_without_user_still_gets_clickable_group_button(self):
        specs = build_log_button_specs(
            actor_user=None,
            chat_title="Secret Squad",
            chat_username=None,
            invite_link="https://t.me/+AbCdEf123456",
            style="success",
        )
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["text"], "Secret Squad")
        self.assertEqual(specs[0]["url"], "https://t.me/+AbCdEf123456")
        self.assertEqual(specs[0]["style"], "success")

    def test_actor_cache_and_dedup_prevent_duplicate_logs(self):
        fake_admin = types.SimpleNamespace(id=777888, first_name="AnonBoss")
        remember_chat_actor("join", -1001234567890, fake_admin, now_mono=100.0)
        resolved = get_recent_chat_actor("join", -1001234567890, now_mono=105.0)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.id, 777888)
        self.assertIsNone(get_recent_chat_actor("join", -1001234567890, now_mono=130.0))

        self.assertTrue(should_emit_log_event("join", -100999888, ttl_sec=15.0, now_mono=200.0))
        self.assertFalse(should_emit_log_event("join", -100999888, ttl_sec=15.0, now_mono=205.0))
        self.assertTrue(should_emit_log_event("join", -100999888, ttl_sec=15.0, now_mono=220.0))

    def test_log_caption_escapes_html_and_handles_anonymous_mentions(self):
        txt = format_new_group_log_text(
            chat_id=-10042,
            chat_title="Rock <&_> Roll",
            chat_username=None,
            chat_members=55,
            actor_user=None,
        )
        self.assertIn("Rock &lt;&amp;_&gt; Roll", txt)
        self.assertIn("ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ", txt)
        left_txt = format_left_group_log_text(
            chat_id=-10042,
            chat_title="<b>Test</b>",
            chat_username="testgroup",
            actor_user=types.SimpleNamespace(id=99, first_name="A<B>"),
        )
        self.assertIn("&lt;b&gt;Test&lt;/b&gt;", left_txt)
        self.assertIn("@testgroup", left_txt)
        self.assertIn("tg://user?id=99", format_actor_mention(types.SimpleNamespace(id=99, first_name="A")))
        self.assertEqual(build_group_url("@mygroup"), "https://t.me/mygroup")


class SocialSpeedOptimizationTests(unittest.TestCase):
    def test_youtube_target_detection_in_single_api_downloader(self):
        try:
            from LakshmanMusic.platforms.race_downloader import _is_youtube_target
        except Exception:
            self.skipTest("httpx not installed in container python")

        self.assertFalse(_is_youtube_target("https://www.instagram.com/reel/abc123/"))
        self.assertTrue(_is_youtube_target("https://youtu.be/dQw4w9WgXcQ"))


class TelegramMediaReplyAndAntiStallTests(unittest.TestCase):
    def test_telegram_download_has_no_percentage_slice_bug_and_checks_download_ok(self):
        tg_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "Telegram.py")
        with open(tg_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        # Regression guard for the fatal `percentage[:5]` TypeError bug that broke ALL Telegram downloads
        self.assertNotIn("percentage[:5]", src)
        self.assertIn("download_ok", src)
        self.assertIn("os.path.getsize(fname) > 0", src)
        self.assertIn("video_note", src)
        self.assertIn("def classify_reply_media", src)

    def test_play_py_handles_none_size_duration_audio_docs_and_no_audio_source(self):
        play_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "play", "play.py")
        with open(play_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("classify_reply_media", src)
        self.assertIn("NoAudioSourceFound", src)
        self.assertIn('getattr(audio_telegram, "file_size", 0) or 0', src)
        self.assertIn('getattr(audio_telegram, "duration", 0) or 0', src)
        self.assertIn('getattr(video_telegram, "file_size", 0) or 0', src)

    def test_formatters_includes_audio_formats_and_ffprobe_timeout(self):
        fmt_mod = _load_direct("formatters_direct_test", "LakshmanMusic/utils/formatters.py")
        for ext in ("mp3", "m4a", "ogg", "opus", "flac", "wav", "aac", "mp4", "mkv", "mov", "webm"):
            self.assertIn(ext, fmt_mod.formats)
        fmt_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "formatters.py")
        with open(fmt_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("pipe.communicate(timeout=8)", src)

    def test_race_downloader_uses_single_api_only_without_ytdlp(self):
        rd_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "race_downloader.py")
        with open(rd_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("def _download_from_single_api", src)
        self.assertNotIn("def get_zefron_hedge_delay", src)
        self.assertNotIn("def _spawn_ytdlp", src)
        self.assertNotIn("yt-dlp", src)


if __name__ == "__main__":
    unittest.main()

