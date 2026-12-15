"""
Regression tests for the 4 production playback reliability fixes:
1. Autoplay song repeat prevention (core-song deduplication, seed rotation, diverse queries, queue exclusion).
2. YouTube audio fetch reliability for underscore/hyphen IDs & long uncached videos (e.g. _uuyYBexVqI).
3. Audio clipping elimination (alimiter level=disabled, volumedetect headroom normalization, HTTP reconnect flags).
4. Mid-download VC start playback recovery (watcher video_chat_started guard, cache_duration=0, join_call retry + FullChat refresh).
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, patch

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_ROOT not in sys.path:
    sys.path.insert(0, BOT_ROOT)


def _load_module(name: str, rel_path: str):
    path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestAutoplayNoRepeats(unittest.TestCase):
    def _load_db_helpers(self):
        # Extract pure song-dedupe & history functions cleanly from database.py without Mongo connection
        src_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "database.py")
        with open(src_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        start = src.index("_SONG_NOISE_WORDS = frozenset(")
        end = src.index("async def get_assistant_number(")
        ns = {
            "autoplay_map": {},
            "repeat_mode_map": {},
            "played_history_map": {},
        }
        exec(src[start:end], ns)
        return ns

    def test_same_song_different_youtube_uploads_detected(self):
        ns = self._load_db_helpers()
        same = ns["titles_represent_same_song"]

        self.assertTrue(
            same(
                "Kesariya - Brahmastra | Ranbir Kapoor | Alia Bhatt | Pritam | Arijit Singh",
                "Kesariya (Full Lyrics) | Arijit Singh",
            )
        )
        self.assertTrue(
            same(
                "Kesariya [Official Video] 4K",
                "Kesariya - Official Audio",
            )
        )
        self.assertTrue(
            same(
                "Heeriye (Official Video) Jasleen Royal ft Arijit Singh",
                "Heeriye - Arijit Singh | Lyrical",
            )
        )
        self.assertTrue(
            same(
                "Arijit Singh - Chaleya (Lyrics)",
                "Chaleya | Jawan | Shah Rukh Khan | Arijit Singh",
            )
        )

    def test_different_songs_same_artist_or_movie_not_blocked(self):
        ns = self._load_db_helpers()
        same = ns["titles_represent_same_song"]

        self.assertFalse(
            same(
                "Arijit Singh - Kesariya (Official Video)",
                "Arijit Singh - Tum Hi Ho (Official Video)",
            )
        )
        self.assertFalse(
            same(
                "Tum Hi Ho - Aashiqui 2 | Arijit Singh",
                "Chahun Main Ya Naa - Aashiqui 2 | Arijit Singh",
            )
        )
        self.assertFalse(
            same(
                "Deva Deva | Brahmastra | Arijit Singh",
                "Kesariya | Brahmastra | Arijit Singh",
            )
        )

    def test_played_history_catches_reuploads_and_keeps_120_items(self):
        ns = self._load_db_helpers()
        record = ns["record_played_track"]
        has_played = ns["has_played_track"]

        chat_id = -1009911
        record(chat_id, "BddP6PYo2gs", "Kesariya - Brahmastra | Ranbir Kapoor | Arijit Singh")
        self.assertTrue(has_played(chat_id, "BddP6PYo2gs"))
        # Different vidid, same song lyrical upload -> must be blocked!
        self.assertTrue(has_played(chat_id, "XYZ98765432", "Kesariya (Lyrics) | Arijit Singh"))
        # Completely different song -> allowed!
        self.assertFalse(has_played(chat_id, "ABC12345678", "Apna Bana Le | Bhediya | Arijit Singh"))

        # Verify expanded 120-song retention (way beyond old 35 cap)
        for i in range(60):
            record(chat_id, f"vid{i:08d}", f"Unique Track Title Number {i}")
        self.assertTrue(has_played(chat_id, "BddP6PYo2gs"))
        self.assertTrue(has_played(chat_id, "vid00000000"))

    def test_diverse_autoplay_queries_never_search_exact_song_reupload(self):
        src_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "autoplay_prefetch.py")
        with open(src_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn('f"{popped_title} song"', src)
        self.assertIn("_build_diverse_autoplay_queries", src)
        self.assertIn("titles_represent_same_song", src)
        self.assertIn("_update_autoplay_seed", src)


class TestAudioFetchAndLongVideoResilience(unittest.TestCase):
    def setUp(self):
        # Provide lightweight httpx shim if not installed in unit-test container
        if "httpx" not in sys.modules:
            fake_httpx = types.ModuleType("httpx")

            class _Timeout:
                def __init__(self, timeout=None, connect=None, read=None):
                    self.timeout = timeout
                    self.connect = connect
                    self.read = read

            class _Limits:
                def __init__(self, **kwargs):
                    self.kwargs = kwargs

            class _AsyncClient:
                is_closed = False

                def __init__(self, **kwargs):
                    self.kwargs = kwargs

            fake_httpx.Timeout = _Timeout
            fake_httpx.Limits = _Limits
            fake_httpx.AsyncClient = _AsyncClient
            sys.modules["httpx"] = fake_httpx

        self.rd = _load_module("race_downloader_test_fix", "LakshmanMusic/platforms/race_downloader.py")

    def test_underscore_and_hyphen_vidids_parsed_and_validated(self):
        url = "https://youtu.be/_uuyYBexVqI?si=HqRm0HycF1J9t2rO"
        self.assertEqual(self.rd._extract_yt_vidid(url), "_uuyYBexVqI")

        # Underscore-leading ID in Content-Disposition (both bare and prefixed)
        for header in (
            'attachment; filename="_uuyYBexVqI.mp3"',
            'attachment; filename="song__uuyYBexVqI.mp3"',
            "attachment; filename*=UTF-8''_uuyYBexVqI.mp3",
        ):
            ok, reason = self.rd._response_matches_expected(
                content_disposition=header,
                expected_vidid="_uuyYBexVqI",
            )
            self.assertTrue(ok, f"Failed for {header}: {reason}")

        # Hyphen-leading 11-char ID mismatch MUST still be caught
        ok_bad, reason_bad = self.rd._response_matches_expected(
            content_disposition='attachment; filename="-WrongId123.mp3"',
            expected_vidid="_uuyYBexVqI",
        )
        self.assertFalse(ok_bad)
        self.assertIn("mismatch", reason_bad.lower())

        # Normal human-readable title filename without an embedded vidid must NOT false-fail
        ok_title, _ = self.rd._response_matches_expected(
            content_disposition='attachment; filename="SoulfulMedleyPerformance.mp3"',
            expected_vidid="_uuyYBexVqI",
        )
        self.assertTrue(ok_title)

    def test_cold_conversion_timeouts_and_zero_ytdlp(self):
        src_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "race_downloader.py")
        with open(src_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        # Generous cold conversion read timeouts (>= 22s) with fast 2.5s connect so long videos don't time out
        self.assertIn("httpx.Timeout(28.0, connect=2.5, read=22.0)", src)
        self.assertIn("httpx.Timeout(30.0, connect=2.5, read=24.0)", src)
        # Single-API only (zero multi-API hedges, zero yt-dlp)
        self.assertNotIn("get_secondary_hedge_delay", src)
        self.assertNotIn("get_shruti_hedge_delay", src)
        self.assertNotIn("yt_dlp", src)
        self.assertNotIn("yt-dlp", src)

    def test_single_api_falls_back_across_endpoints_on_400_for_underscore_id(self):
        seen_endpoints = []

        async def _fake_stream(_client, endpoint, params, part_path, **_kwargs):
            seen_endpoints.append(endpoint)
            if endpoint.endswith("/download"):
                return False
            with open(part_path, "wb") as fh:
                fh.write(b"ID3" + b"\x00" * 4096)
            return True

        async def _run():
            with tempfile.TemporaryDirectory() as tmp:
                part_path = os.path.join(tmp, "out.mp3.part")
                with (
                    patch.object(self.rd, "get_api_url", return_value="https://api.example.com"),
                    patch.object(self.rd, "get_api_key", return_value="test-key"),
                    patch.object(self.rd, "_stream_to_file", side_effect=_fake_stream),
                    patch.object(self.rd, "_validate_downloaded_media", AsyncMock(return_value=(True, "verified"))),
                ):
                    res_path, src = await self.rd._download_from_single_api(
                        "_uuyYBexVqI",
                        "audio",
                        part_path,
                        yt_url="https://www.youtube.com/watch?v=_uuyYBexVqI",
                    )
                    self.assertEqual(res_path, part_path)
                    self.assertIn("verified", str(src))

        asyncio.run(_run())
        self.assertEqual(
            seen_endpoints,
            ["https://api.example.com/download", "https://api.example.com/api/musicbot/play/_uuyYBexVqI"],
        )


class TestAntiClippingAudio(unittest.TestCase):
    def setUp(self):
        self.vf = _load_module("vc_features_clip_test", "LakshmanMusic/utils/vc_features.py")

    def test_fx_presets_disable_alimiter_autolevel(self):
        for mode in ("slowed", "bass", "nightcore", "8d"):
            flt = self.vf.build_fx_ffmpeg_filter(mode)
            self.assertIn("alimiter=", flt)
            self.assertIn("level=disabled", flt, f"{mode} must set alimiter level=disabled to prevent clipping")

    def test_volumedetect_parser_and_http_reconnect_params(self):
        sample_err = "[Parsed_volumedetect_0 @ 0x1] mean_volume: -9.2 dB\n[Parsed_volumedetect_0 @ 0x1] max_volume: 0.0 dB\n"
        self.assertEqual(self.vf.parse_volumedetect_max_db(sample_err), 0.0)
        self.assertTrue(self.vf.needs_anti_clipping_headroom(0.0))
        self.assertTrue(self.vf.needs_anti_clipping_headroom(-0.2))
        self.assertFalse(self.vf.needs_anti_clipping_headroom(-2.5))
        self.assertFalse(self.vf.needs_anti_clipping_headroom(None))

        # Local files stay clean (no -reconnect, no -af)
        self.assertIsNone(self.vf.build_http_reconnect_ffmpeg_params("downloads/abc.mp3", None))
        self.assertEqual(
            self.vf.build_http_reconnect_ffmpeg_params("downloads/abc.mp3", "-ss 00:45"),
            "-ss 00:45",
        )
        # HTTP streams get safe input reconnect flags (and still NEVER -af)
        http_params = self.vf.build_http_reconnect_ffmpeg_params("https://cdn.example.com/a.mp3", None)
        self.assertIn("-reconnect 1", http_params)
        self.assertNotIn("-af", http_params)

    def test_ffmpeg_anti_clipping_filter_reduces_0db_hot_audio_below_clip_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            hot_wav = os.path.join(tmp, "hot.wav")
            clean_m4a = os.path.join(tmp, "clean.m4a")
            # Generate a 0 dBFS hot-clipped sine tone
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-af", "volume=24dB",
                    hot_wav,
                ],
                check=True,
            )
            p_hot = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", hot_wav, "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                check=True,
            )
            hot_peak = self.vf.parse_volumedetect_max_db(p_hot.stderr)
            self.assertTrue(self.vf.needs_anti_clipping_headroom(hot_peak))

            # Apply ANTI_CLIPPING_AUDIO_FILTER
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", hot_wav,
                    "-vn",
                    "-af", self.vf.ANTI_CLIPPING_AUDIO_FILTER,
                    "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
                    clean_m4a,
                ],
                check=True,
            )
            p_clean = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", clean_m4a, "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                check=True,
            )
            clean_peak = self.vf.parse_volumedetect_max_db(p_clean.stderr)
            self.assertIsNotNone(clean_peak)
            self.assertLess(clean_peak, -0.8, f"Expected clip-safe peak < -0.8 dB, got {clean_peak} dB")


class TestMidDownloadVcStartRecovery(unittest.TestCase):
    def test_call_and_watcher_source_invariants(self):
        call_src = open(os.path.join(BOT_ROOT, "LakshmanMusic", "core", "call.py"), encoding="utf-8").read()
        watcher_src = open(
            os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "misc", "watcher.py"), encoding="utf-8"
        ).read()

        # PyTgCalls cache_duration must be 0 so stale "no active VC" isn't cached for 100s
        self.assertIn('{"cache_duration": 0}', call_src)
        self.assertNotIn('{"cache_duration": 100}', call_src)

        # join_call must refresh FullChat and retry on NoActiveGroupCall
        self.assertIn("await _refresh_assistant_group_call(assistant, chat_id)", call_src)
        self.assertIn("joined_after_refresh = True", call_src)

        # watcher.py must guard video_chat_started against active /play lock & stream transitions
        self.assertIn("async def handle_vc_started_event(chat_id: int)", watcher_src)
        self.assertIn("get_chat_stream_lock(chat_id).locked()", watcher_src)
        self.assertIn("_is_stream_transition_active(chat_id)", watcher_src)

    def test_handle_vc_started_event_skips_when_download_lock_held(self):
        # Test the exact guard logic in watcher.handle_vc_started_event
        chat_id = -100777
        lock = asyncio.Lock()
        stop_mock = AsyncMock()
        dropped = []

        class _FakeCache:
            def drop(self, cid):
                dropped.append(cid)

        class _FakeAssistant:
            _cache_user_peer = _FakeCache()

        # Inject minimal stub modules so watcher.handle_vc_started_event executes directly
        watcher_src = open(
            os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "misc", "watcher.py"), encoding="utf-8"
        ).read()
        start = watcher_src.index("async def handle_vc_started_event(")
        end = watcher_src.index("@app.on_message(filters.video_chat_started")

        fake_call = types.ModuleType("LakshmanMusic.core.call")
        fake_call._invalidate_pytgcalls_chat_cache = lambda a, cid: a._cache_user_peer.drop(cid)
        fake_call._is_stream_transition_active = lambda cid: False

        fake_misc = types.ModuleType("LakshmanMusic.misc")
        fake_misc.db = {chat_id: [{"played": 0}]}

        fake_db = types.ModuleType("LakshmanMusic.utils.database")
        fake_db.group_assistant = AsyncMock(return_value=_FakeAssistant())
        fake_db.is_active_chat = AsyncMock(return_value=True)

        fake_stream = types.ModuleType("LakshmanMusic.utils.stream.stream")
        fake_stream.get_chat_stream_lock = lambda cid: lock

        ns = {"Lakshman": types.SimpleNamespace(stop_stream=stop_mock)}
        exec(watcher_src[start:end], ns)
        handle_fn = ns["handle_vc_started_event"]

        async def _run():
            with patch.dict(
                sys.modules,
                {
                    "LakshmanMusic.core.call": fake_call,
                    "LakshmanMusic.misc": fake_misc,
                    "LakshmanMusic.utils.database": fake_db,
                    "LakshmanMusic.utils.stream.stream": fake_stream,
                },
            ):
                # 1. While /play download holds lock -> MUST NOT stop_stream, MUST drop cache!
                async with lock:
                    cleaned = await handle_fn(chat_id)
                    self.assertFalse(cleaned)
                    stop_mock.assert_not_awaited()
                    self.assertIn(chat_id, dropped)

                # 2. Right after join_call (played < 15s) -> MUST NOT stop_stream!
                cleaned_fresh = await handle_fn(chat_id)
                self.assertFalse(cleaned_fresh)
                stop_mock.assert_not_awaited()

                # 3. Genuine stale old session (unlocked, not transitioning, active, played >= 15s) -> cleans up
                fake_misc.db[chat_id] = [{"played": 120}]
                cleaned_stale = await handle_fn(chat_id)
                self.assertTrue(cleaned_stale)
                stop_mock.assert_awaited_once_with(chat_id)

        asyncio.run(_run())


class TestRestartRecoveryReliability(unittest.TestCase):
    def test_put_queue_initializes_missing_chat_list_after_restart(self):
        """Regression guard: after restart db is {}, so put_queue must NEVER throw KeyError."""
        queue_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "stream", "queue.py")
        fake_misc = types.ModuleType("LakshmanMusic.misc")
        fake_misc.db = {}
        fake_formatters = types.ModuleType("LakshmanMusic.utils.formatters")
        fake_formatters.check_duration = lambda _: 180
        fake_formatters.seconds_to_min = lambda s: f"{s // 60}:{s % 60:02d}"
        fake_config = types.ModuleType("config")
        fake_config.autoclean = []
        fake_config.time_to_seconds = lambda d: 200

        with patch.dict(
            sys.modules,
            {
                "LakshmanMusic.misc": fake_misc,
                "LakshmanMusic.utils.formatters": fake_formatters,
                "config": fake_config,
            },
        ):
            qmod = _load_module("test_queue_restart_mod", queue_path)

            async def _run():
                await qmod.put_queue(
                    -1009911,
                    -1009911,
                    "downloads/song.m4a",
                    "kesariya",
                    "03:20",
                    "User",
                    "BddP6PYo2gs",
                    12345,
                    "audio",
                    record_recents=False,
                )
                self.assertIn(-1009911, fake_misc.db)
                self.assertEqual(len(fake_misc.db[-1009911]), 1)
                self.assertEqual(fake_misc.db[-1009911][0]["vidid"], "BddP6PYo2gs")

                await qmod.put_queue_index(
                    -1009922,
                    -1009922,
                    "https://example.com/live.m3u8",
                    "Radio",
                    "Live",
                    "User",
                    "index_url",
                    "audio",
                )
                self.assertIn(-1009922, fake_misc.db)
                self.assertEqual(len(fake_misc.db[-1009922]), 1)

            asyncio.run(_run())

    def test_join_direct_seek_watchdog_guard_and_clean_shutdown(self):
        with open(os.path.join(BOT_ROOT, "LakshmanMusic", "core", "call.py"), encoding="utf-8") as fh:
            call_src = fh.read()
        with open(
            os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "miniapp_bridge.py"),
            encoding="utf-8",
        ) as fh:
            bridge_src = fh.read()
        with open(
            os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "sudo", "restart.py"),
            encoding="utf-8",
        ) as fh:
            restart_src = fh.read()

        # 1. join_call supports direct seek_to without playing 0:00 for 1s first
        self.assertIn("seek_to: str | None = None", call_src)
        self.assertIn("ffmpeg=seek_ffmpeg", call_src)

        # 2. vc_liveness_watchdog imports get_chat_stream_lock from stream.py and guards transitions
        self.assertIn("from LakshmanMusic.utils.stream.stream import get_chat_stream_lock", bridge_src)
        self.assertIn("get_chat_stream_lock(chat_id).locked()", bridge_src)
        self.assertIn("_is_stream_transition_active(chat_id)", bridge_src)

        # 3. /restart gracefully leaves active VCs before os.execv
        self.assertIn("Lakshman.stop_stream_force", restart_src)
        self.assertIn('"-m", "LakshmanMusic"', restart_src)


if __name__ == "__main__":
    unittest.main()
