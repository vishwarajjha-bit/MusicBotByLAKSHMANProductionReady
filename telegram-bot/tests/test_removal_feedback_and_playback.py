"""Unit tests for Single-API playback endpoint failover and wrong-audio header/JSON guards."""

import importlib.util
import os
import sys
import tempfile
import types
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_ROOT not in sys.path:
    sys.path.insert(0, BOT_ROOT)


def _load_module(name: str, rel_path: str):
    full_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_race_downloader():
    existing = sys.modules.get("httpx")
    if existing is None or not hasattr(existing, "AsyncClient"):
        fake_httpx = existing if existing is not None else types.ModuleType("httpx")

        class _DummyTimeout:
            def __init__(self, *a, **k):
                pass

        class _DummyLimits:
            def __init__(self, *a, **k):
                pass

        class _DummyAsyncClient:
            def __init__(self, *a, **k):
                self.is_closed = False

        if not hasattr(fake_httpx, "Timeout"):
            fake_httpx.Timeout = _DummyTimeout
        if not hasattr(fake_httpx, "Limits"):
            fake_httpx.Limits = _DummyLimits
        if not hasattr(fake_httpx, "AsyncClient"):
            fake_httpx.AsyncClient = _DummyAsyncClient
        sys.modules["httpx"] = fake_httpx

    return _load_module("race_downloader_3api_test", "LakshmanMusic/platforms/race_downloader.py")


rd = _load_race_downloader()


class PlaybackIntegrityAndSingleApiTests(unittest.TestCase):
    def test_extract_vidid_and_canonical_api_candidates(self):
        dirty_url = "https://youtu.be/dQw4w9WgXcQ?si=tracking123&t=42"
        self.assertEqual(rd._extract_yt_vidid(dirty_url), "dQw4w9WgXcQ")
        self.assertEqual(
            rd._extract_yt_vidid("https://music.youtube.com/watch?si=abc&v=BddP6PYo2gs"),
            "BddP6PYo2gs",
        )
        self.assertEqual(
            rd._extract_yt_vidid("https://www.youtube.com/shorts/kJQP7kiw5Fk?feature=share"),
            "kJQP7kiw5Fk",
        )

        cands = rd._build_api_candidates(
            "https://api.example.com",
            dirty_url,
            "audio",
            "TESTKEY",
            yt_url=dirty_url,
        )
        # /download query must be canonical YouTube watch URL; path endpoints must carry strict 11-char vidid
        self.assertEqual(cands[0][1]["query"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertTrue(cands[1][0].endswith("/api/musicbot/play/dQw4w9WgXcQ"))
        self.assertTrue(cands[2][0].endswith("/downloads/TESTKEY/youtube.com/dQw4w9WgXcQ.mp3"))

    def test_response_matches_expected_blocks_wrong_song_headers_and_json(self):
        ok, _ = rd._response_matches_expected(
            resp_url="https://api.example.com/files/dQw4w9WgXcQ.mp3",
            content_disposition='attachment; filename="dQw4w9WgXcQ.mp3"',
            expected_vidid="dQw4w9WgXcQ",
        )
        self.assertTrue(ok)

        # Wrong video ID in Content-Disposition filename -> rejected immediately!
        ok_cd, reason_cd = rd._response_matches_expected(
            content_disposition='attachment; filename="BddP6PYo2gs.mp3"',
            expected_vidid="dQw4w9WgXcQ",
        )
        self.assertFalse(ok_cd)
        self.assertIn("filename", reason_cd)

        # Wrong video ID in redirected URL -> rejected immediately!
        ok_url, _ = rd._response_matches_expected(
            resp_url="https://cdn.example.com/cache/BddP6PYo2gs.mp3",
            expected_vidid="dQw4w9WgXcQ",
        )
        self.assertFalse(ok_url)

        # Wrong video_id or title or duration in JSON payload -> rejected immediately!
        ok_json_id, _ = rd._response_matches_expected(
            json_payload={"video_id": "BddP6PYo2gs", "url": "https://cdn.example.com/a.mp3"},
            expected_vidid="dQw4w9WgXcQ",
        )
        self.assertFalse(ok_json_id)

        ok_json_dur, _ = rd._response_matches_expected(
            json_payload={"duration": 140, "url": "https://cdn.example.com/a.mp3"},
            expected_vidid="dQw4w9WgXcQ",
            expected_duration_sec=213,
        )
        self.assertFalse(ok_json_dur)

        ok_json_title, _ = rd._response_matches_expected(
            json_payload={"title": "Tera Yaar Hoon Main", "url": "https://cdn.example.com/a.mp3"},
            expected_vidid="dQw4w9WgXcQ",
            expected_title="Kesariya",
        )
        self.assertFalse(ok_json_title)

    def test_youtube_and_stream_guard_estimated_placeholder_duration(self):
        yt_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "Youtube.py")
        with open(yt_path, "r", encoding="utf-8") as fh:
            yt_src = fh.read()
        self.assertIn("_fetch_innertube_video_details", yt_src)
        self.assertIn("duration_estimated", yt_src)

        stream_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "stream", "stream.py")
        with open(stream_path, "r", encoding="utf-8") as fh:
            stream_src = fh.read()
        self.assertIn('result.get("duration_estimated")', stream_src)


class AsyncSingleApiFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_api_endpoint_fallback_recovers_when_primary_route_fails(self):
        vid = "BddP6PYo2gs"
        rd._VALIDATED_LOCAL_CACHE.clear()

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, f"{vid}.mp3")
            tried = []

            async def _fake_stream(_client, endpoint, _params, part_path, **_kw):
                tried.append(endpoint)
                if endpoint.endswith("/download"):
                    raise RuntimeError("502 on /download")
                with open(part_path, "wb") as fh:
                    fh.write(b"ID3" + b"\x00" * 4096)
                return True

            async def _fake_validate(_path, **_kw):
                return True, "verified"

            orig_stream = rd._stream_to_file
            orig_val = rd._validate_downloaded_media
            orig_url = rd.get_api_url
            orig_key = rd.get_api_key
            try:
                rd._stream_to_file = _fake_stream
                rd._validate_downloaded_media = _fake_validate
                rd.get_api_url = lambda: "https://api.example.com"
                rd.get_api_key = lambda: "TEST_KEY"

                won_path, src = await rd._run_race_download_media(
                    f"https://youtu.be/{vid}?si=abc",
                    target,
                    dl_type="audio",
                    yt_url=f"https://youtu.be/{vid}?si=abc",
                    expected_duration_sec=268,
                    expected_title="Kesariya",
                )
                self.assertEqual(won_path, target)
                self.assertEqual(src, "https://api.example.com")
                self.assertEqual(
                    tried,
                    [
                        "https://api.example.com/download",
                        f"https://api.example.com/api/musicbot/play/{vid}",
                    ],
                )
            finally:
                rd._stream_to_file = orig_stream
                rd._validate_downloaded_media = orig_val
                rd.get_api_url = orig_url
                rd.get_api_key = orig_key


if __name__ == "__main__":
    unittest.main()
