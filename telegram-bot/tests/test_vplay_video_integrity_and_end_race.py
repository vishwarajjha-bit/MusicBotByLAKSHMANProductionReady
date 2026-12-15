import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_BOT_ROOT = Path(__file__).resolve().parents[1]
_PLATFORMS_DIR = _BOT_ROOT / "LakshmanMusic" / "platforms"

if str(_BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOT_ROOT))


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_rd = _load_module("LakshmanMusic.platforms.race_downloader", _PLATFORMS_DIR / "race_downloader.py")


class VplayMediaIntegrityTests(unittest.IsolatedAsyncioTestCase):
    def test_extract_media_url_never_returns_audio_only_for_video_requests(self):
        # 1. Payload with only audio_url must NOT be returned for video requests
        audio_only_payload = {
            "audio_url": "https://cdn.example.com/tracks/abc12345678.mp3",
            "status": "ok",
        }
        self.assertIsNone(
            _rd._extract_media_url(audio_only_payload, "https://api.example.com", dl_type="video")
        )
        self.assertEqual(
            _rd._extract_media_url(audio_only_payload, "https://api.example.com", dl_type="audio"),
            "https://cdn.example.com/tracks/abc12345678.mp3",
        )

        # 2. Payload with formats containing silent video-only + audio-only + valid muxed 720p mp4
        mixed_formats = {
            "formats": [
                {
                    "type": "video",
                    "quality": "1080p",
                    "ext": "mp4",
                    "has_audio": False,
                    "url": "https://cdn.example.com/silent_1080.mp4",
                },
                {
                    "type": "audio",
                    "quality": "128k",
                    "ext": "m4a",
                    "has_audio": True,
                    "url": "https://cdn.example.com/audio_only.m4a",
                },
                {
                    "type": "video",
                    "quality": "720p",
                    "ext": "mp4",
                    "has_audio": True,
                    "has_video": True,
                    "url": "https://cdn.example.com/muxed_720p.mp4",
                },
            ]
        }
        self.assertEqual(
            _rd._extract_media_url(mixed_formats, "https://api.example.com", dl_type="video"),
            "https://cdn.example.com/muxed_720p.mp4",
        )

        # 3. Payload with ONLY silent video-only format must return None for video
        silent_only = {
            "formats": [
                {
                    "type": "video",
                    "quality": "720p",
                    "ext": "mp4",
                    "has_audio": False,
                    "url": "https://cdn.example.com/silent_720.mp4",
                }
            ]
        }
        self.assertIsNone(
            _rd._extract_media_url(silent_only, "https://api.example.com", dl_type="video")
        )

        # 4. Direct URL ending in .mp3 / .m4a rejected for video
        mp3_link_payload = {"download_url": "https://cdn.example.com/song.mp3"}
        self.assertIsNone(
            _rd._extract_media_url(mp3_link_payload, "https://api.example.com", dl_type="video")
        )

    def test_is_audio_only_response_catches_headers_filenames_and_magic_bytes(self):
        self.assertTrue(_rd._is_audio_only_response("audio/mpeg", "", "https://cdn.example.com/dl"))
        self.assertTrue(_rd._is_audio_only_response("audio/mp4", "", "https://cdn.example.com/dl"))
        self.assertTrue(
            _rd._is_audio_only_response(
                "application/octet-stream",
                'attachment; filename="song.m4a"',
                "https://cdn.example.com/dl",
            )
        )
        self.assertTrue(
            _rd._is_audio_only_response(
                "application/octet-stream", "", "https://cdn.example.com/track.mp3"
            )
        )
        self.assertTrue(
            _rd._is_audio_only_response(
                "application/octet-stream",
                "",
                "https://cdn.example.com/dl",
                head=b"ID3\x03\x00\x00\x00\x00\x00\x00\x00\x00",
            )
        )
        self.assertTrue(
            _rd._is_audio_only_response(
                "application/octet-stream",
                "",
                "https://cdn.example.com/dl",
                head=b"\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00",
            )
        )
        # Valid MP4 video response passes
        self.assertFalse(
            _rd._is_audio_only_response(
                "video/mp4",
                'attachment; filename="clip.mp4"',
                "https://cdn.example.com/clip.mp4",
                head=b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00",
            )
        )

    async def test_validate_downloaded_media_rejects_audio_only_and_silent_video_for_vplay(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
            # Audio-only MP4 (e.g. API returned audio into .mp4) -> MUST REJECT for dl_type="video"
            audio_only_probe = {
                "duration": 210.0,
                "title": "Test Song",
                "artist": "Artist",
                "embedded_vidids": set(),
                "has_video": False,
                "has_audio": True,
            }
            with patch.object(_rd, "_probe_media_info", AsyncMock(return_value=audio_only_probe)):
                ok, reason = await _rd._validate_downloaded_media(
                    tmp.name, expected_duration_sec=210, expected_title="Test Song", dl_type="video"
                )
                self.assertFalse(ok)
                self.assertIn("missing video stream", reason)

                # Same file IS valid for audio requests
                ok_aud, _ = await _rd._validate_downloaded_media(
                    tmp.name, expected_duration_sec=210, expected_title="Test Song", dl_type="audio"
                )
                self.assertTrue(ok_aud)

            # Silent video-only MP4 (no audio track) -> MUST REJECT for dl_type="video"
            silent_video_probe = {
                "duration": 210.0,
                "title": "Test Song",
                "artist": "Artist",
                "embedded_vidids": set(),
                "has_video": True,
                "has_audio": False,
            }
            with patch.object(_rd, "_probe_media_info", AsyncMock(return_value=silent_video_probe)):
                ok_s, reason_s = await _rd._validate_downloaded_media(
                    tmp.name, dl_type="video"
                )
                self.assertFalse(ok_s)
                self.assertIn("missing audio stream", reason_s)

            # Valid muxed video+audio MP4 -> PASSES even when duration/title unknown
            valid_video_probe = {
                "duration": 210.0,
                "title": "Test Song",
                "artist": "Artist",
                "embedded_vidids": set(),
                "has_video": True,
                "has_audio": True,
            }
            with patch.object(_rd, "_probe_media_info", AsyncMock(return_value=valid_video_probe)):
                ok_v, status_v = await _rd._validate_downloaded_media(
                    tmp.name, dl_type="video"
                )
                self.assertTrue(ok_v)
                self.assertEqual(status_v, "verified")


class VplayEndRaceWiringTests(unittest.TestCase):
    def _read(self, rel_path: str) -> str:
        return (_BOT_ROOT / rel_path).read_text(encoding="utf-8")

    def test_call_py_protects_against_post_end_stale_stream_ended_and_bad_video_cache(self):
        call_src = self._read("LakshmanMusic/core/call.py")
        rd_src = self._read("LakshmanMusic/platforms/race_downloader.py")

        # 1. _clear_ supports preserve_transition_guard and stop_stream/stop_stream_force use it
        self.assertIn("preserve_transition_guard: bool = False", call_src)
        self.assertGreaterEqual(call_src.count("preserve_transition_guard=True"), 4)

        # 2. _change_stream_locked and StreamEnded handler ignore empty db (stale post-/end events)
        self.assertIn("if not db.get(update.chat_id):", call_src)
        self.assertIn("Stale StreamEnded fired after /end", call_src)

        # 3. join_call resets stale assistant call handle on fresh join and refreshes transition guard
        self.assertIn("stale_in_call = False", call_src)
        self.assertIn("_mark_stream_transition(chat_id, 3.5)", call_src)

        # 4. _ensure_playable_link probes local video files for has_video + has_audio
        self.assertIn('not info.get("has_video", False) or not info.get("has_audio", False)', call_src)

        # 5. API video downloads request HD 720p and enforce has_video + has_audio validation
        self.assertIn('"quality": "720"', rd_src)
        self.assertIn('not info.get("has_video", False)', rd_src)


class VplayHdQualityPriorityTests(unittest.IsolatedAsyncioTestCase):
    def test_video_api_candidates_try_hd_720p_and_extract_before_360p(self):
        cands = _rd._build_api_candidates(
            "https://api.example.com",
            "G8PU1HjZZj4",
            "video",
            "TESTKEY",
            yt_url="https://www.youtube.com/watch?v=G8PU1HjZZj4",
        )
        p720_idx = next(i for i, (_, p) in enumerate(cands) if isinstance(p, dict) and p.get("quality") == "720")
        extract_idx = next(i for i, (u, _) in enumerate(cands) if u.endswith("/api/platform/extract"))
        p360_idx = next(i for i, (_, p) in enumerate(cands) if isinstance(p, dict) and p.get("quality") == "360")
        self.assertLess(p720_idx, extract_idx)
        self.assertLess(extract_idx, p360_idx)

    async def test_single_api_verified_video_marks_local_cache_validated(self):
        import os

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "hd_win.mp4")

            async def fake_single(query, dl_type, part_path, **kwargs):
                with open(part_path, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x20ftypisom" + b"H" * 4096)
                _rd._record_probed_video_height(part_path, 720)
                return part_path, "https://api.example.com|verified"

            with patch.object(_rd, "_download_from_single_api", side_effect=fake_single):
                out_path, src = await _rd._run_race_download_media(
                    "G8PU1HjZZj4",
                    target,
                    dl_type="video",
                    yt_url="https://www.youtube.com/watch?v=G8PU1HjZZj4",
                )
                self.assertEqual(out_path, target)
                self.assertEqual(src, "https://api.example.com")
                self.assertTrue(_rd.is_validated_local_media(target, "video"))

    def test_api_hd_720p_upgrade_and_call_hd720p_default_with_480p_retry_fallback(self):
        rd_src = (_BOT_ROOT / "LakshmanMusic/platforms/race_downloader.py").read_text(encoding="utf-8")
        call_src = (_BOT_ROOT / "LakshmanMusic/core/call.py").read_text(encoding="utf-8")
        self.assertIn('"quality": "720"', rd_src)
        self.assertIn("sd_backup_path", rd_src)
        self.assertIn('video_quality_override=("480p"', call_src)
        self.assertIn('os.getenv("VIDEO_STREAM_QUALITY") or "720p"', call_src)


if __name__ == "__main__":
    unittest.main()
