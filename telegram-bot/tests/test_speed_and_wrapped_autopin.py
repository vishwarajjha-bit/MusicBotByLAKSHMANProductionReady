"""Unit tests for safe search/download speedups, Weekly Wrapped Auto-Pin, and updated guides."""

import importlib.util
import os
import sys
import types
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_ROOT not in sys.path:
    sys.path.insert(0, BOT_ROOT)


def _load_direct(name: str, rel_path: str):
    full_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class SpeedOptimizationTests(unittest.TestCase):
    def test_innertube_parser_and_query_cache_in_youtube_api(self):
        yt_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "Youtube.py")
        with open(yt_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("def _parse_innertube_search_json", src)
        self.assertIn("async def _innertube_search_yt", src)
        self.assertIn("self._query_cache", src)
        self.assertIn("self._preferred_search_param", src)

        # Load YouTubeAPI with lightweight stubs so we can execute the pure parser & query cache directly
        saved = {}
        stub_names = [
            "yt_dlp",
            "httpx",
            "LakshmanMusic.platforms.race_downloader",
            "LakshmanMusic.utils.database",
            "LakshmanMusic.utils.formatters",
        ]
        for k in stub_names:
            saved[k] = sys.modules.get(k)

        rd_stub = types.ModuleType("LakshmanMusic.platforms.race_downloader")
        rd_stub.get_api_url = lambda: "https://api.example.com"
        rd_stub.get_api_key = lambda: ""
        rd_stub.get_music_api_key = lambda: ""
        rd_stub.get_music_mirrors = lambda: ["https://api.example.com"]
        rd_stub.race_api_json = lambda *a, **k: None
        rd_stub.race_download_media = lambda *a, **k: (None, None)
        rd_stub.resolve_direct_stream_url = lambda *a, **k: None
        rd_stub.resolve_fast_video_stream_url = lambda *a, **k: None

        httpx_stub = types.ModuleType("httpx")

        class _DummyClient:
            def __init__(self, *a, **k):
                pass

        httpx_stub.AsyncClient = _DummyClient
        httpx_stub.Client = _DummyClient
        httpx_stub.post = lambda *a, **k: None
        httpx_stub.get = lambda *a, **k: None
        httpx_stub.Limits = lambda *a, **k: None

        sys.modules["yt_dlp"] = types.ModuleType("yt_dlp")
        sys.modules["httpx"] = httpx_stub
        sys.modules["LakshmanMusic.platforms.race_downloader"] = rd_stub
        try:
            yt_mod = _load_direct("youtube_speed_test", "LakshmanMusic/platforms/Youtube.py")
        finally:
            for k, old in saved.items():
                if old is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = old

        sample_innertube = {
            "contents": {
                "twoColumnSearchResultsRenderer": {
                    "primaryContents": {
                        "sectionListRenderer": {
                            "contents": [
                                {
                                    "itemSectionRenderer": {
                                        "contents": [
                                            {
                                                "videoRenderer": {
                                                    "videoId": "BddP6PYo2gs",
                                                    "title": {"runs": [{"text": "Kesariya - Brahmastra"}]},
                                                    "lengthText": {"simpleText": "4:28"},
                                                    "thumbnail": {
                                                        "thumbnails": [
                                                            {"url": "https://i.ytimg.com/vi/BddP6PYo2gs/hqdefault.jpg?sqp=1"}
                                                        ]
                                                    },
                                                }
                                            }
                                        ]
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }
        parsed = yt_mod.YouTubeAPI._parse_innertube_search_json(sample_innertube, limit=5)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["vidid"], "BddP6PYo2gs")
        self.assertEqual(parsed[0]["title"], "Kesariya - Brahmastra")
        self.assertEqual(parsed[0]["duration_min"], "4:28")
        self.assertEqual(parsed[0]["thumb"], "https://i.ytimg.com/vi/BddP6PYo2gs/hqdefault.jpg")

        api = yt_mod.YouTubeAPI()
        api._set_cached_query("  Kesariya   Arijit  ", parsed[0])
        hit = api._get_cached_query("kesariya arijit")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["vidid"], "BddP6PYo2gs")

    def test_race_downloader_single_api_and_play_wrapper_parallel_gather(self):
        rd_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "race_downloader.py")
        with open(rd_path, "r", encoding="utf-8") as fh:
            rd_src = fh.read()
        self.assertIn("def get_api_url(", rd_src)
        self.assertIn("def get_api_key(", rd_src)
        self.assertIn("_validate_downloaded_media", rd_src)
        self.assertNotIn("get_secondary_hedge_delay", rd_src)

        pw_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "decorators", "play.py")
        with open(pw_path, "r", encoding="utf-8") as fh:
            pw_src = fh.read()
        self.assertIn("await asyncio.gather(", pw_src)


class WeeklyWrappedAutoPinTests(unittest.TestCase):
    def test_database_and_group_stats_wire_auto_pin_without_owner_panel(self):
        db_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "database.py")
        panel_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "bot", "owner_vc_panel.py")
        gs_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "tools", "group_stats.py")

        self.assertFalse(os.path.exists(panel_path))
        db_src = open(db_path, "r", encoding="utf-8").read()
        gs_src = open(gs_path, "r", encoding="utf-8").read()

        self.assertIn('"auto_pin": False', db_src)
        self.assertIn("auto_pin: bool | None = None", db_src)

        self.assertIn("async def _safe_pin_wrapped_message", gs_src)
        self.assertIn("app.pin_chat_message(chat_id, msg_id, disable_notification=True)", gs_src)
        self.assertIn("auto_pin: bool = False", gs_src)
        self.assertIn("auto_pin=should_pin", gs_src)

    def test_guides_document_progress_bar_and_role_isolation(self):
        guide_mod = _load_direct("user_guide_autopin_test", "LakshmanMusic/utils/user_guide.py")
        user_txt = guide_mod.build_user_guide_text("Ondine Music", "OndineMusicBot", role="user").lower()
        owner_txt = guide_mod.build_user_guide_text("Ondine Music", "OndineMusicBot", role="owner").lower()
        owner_pdf = guide_mod.build_user_guide_pdf("Ondine Music", "OndineMusicBot", role="owner")

        self.assertIn("0% to 100%", user_txt)
        self.assertIn("dm track info", user_txt)
        self.assertNotIn("/addsudo", user_txt)
        self.assertIn("/addsudo", owner_txt)
        self.assertIn("/addsudo", owner_pdf.decode("latin-1", errors="ignore").lower())


if __name__ == "__main__":
    unittest.main()
