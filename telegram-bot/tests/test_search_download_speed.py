import asyncio
import importlib.util
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RACE_DL_PATH = ROOT / "LakshmanMusic" / "platforms" / "race_downloader.py"
YOUTUBE_PATH = ROOT / "LakshmanMusic" / "platforms" / "Youtube.py"
CALL_PATH = ROOT / "LakshmanMusic" / "core" / "call.py"
PLAY_PATH = ROOT / "LakshmanMusic" / "plugins" / "play" / "play.py"


def _load_race_downloader():
    if "LakshmanMusic.platforms.race_downloader" in sys.modules:
        return sys.modules["LakshmanMusic.platforms.race_downloader"]
    if "LakshmanMusic" not in sys.modules:
        pkg = types.ModuleType("LakshmanMusic")
        pkg.__path__ = [str(ROOT / "LakshmanMusic")]
        sys.modules["LakshmanMusic"] = pkg
    if "LakshmanMusic.platforms" not in sys.modules:
        ppkg = types.ModuleType("LakshmanMusic.platforms")
        ppkg.__path__ = [str(ROOT / "LakshmanMusic" / "platforms")]
        sys.modules["LakshmanMusic.platforms"] = ppkg
    if "httpx" not in sys.modules:
        fake_httpx = types.ModuleType("httpx")

        class _FakeTimeout:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs

        class _FakeLimits:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs

        class _FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                self.is_closed = False
                self.kwargs = kwargs

        fake_httpx.Timeout = _FakeTimeout
        fake_httpx.Limits = _FakeLimits
        fake_httpx.AsyncClient = _FakeAsyncClient
        sys.modules["httpx"] = fake_httpx

    spec = importlib.util.spec_from_file_location("LakshmanMusic.platforms.race_downloader", RACE_DL_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["LakshmanMusic.platforms.race_downloader"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestSearchDownloadSpeed(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rd = _load_race_downloader()
        self.rd._VALIDATED_LOCAL_CACHE.clear()
        self.rd._INFLIGHT_DOWNLOADS.clear()
        self.rd._INFLIGHT_WAITERS.clear()

    def tearDown(self):
        self.rd._VALIDATED_LOCAL_CACHE.clear()
        self.rd._INFLIGHT_DOWNLOADS.clear()
        self.rd._INFLIGHT_WAITERS.clear()

    async def test_validated_local_cache_skips_ffprobe_and_segregates_dl_type(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media_path = os.path.join(tmpdir, "dQw4w9WgXcQ.mp4")
            with open(media_path, "wb") as fh:
                fh.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 4096)

            self.rd.mark_validated_local_media(media_path, "audio")
            self.assertTrue(self.rd.is_validated_local_media(media_path, "audio"))
            # Audio validation must NEVER bypass video validation!
            self.assertFalse(self.rd.is_validated_local_media(media_path, "video"))

            validate_mock = mock.AsyncMock(return_value=(True, "verified"))
            with mock.patch.object(self.rd, "_validate_downloaded_media", validate_mock):
                # Audio cache hit -> 0 ffprobe / validation calls
                out_path, src = await self.rd.race_download_media("dQw4w9WgXcQ", media_path, dl_type="audio")
                self.assertEqual(out_path, media_path)
                self.assertEqual(src, "cache")
                validate_mock.assert_not_awaited()

                # Video request on same path MUST run video validation once, then cache for future video hits
                out_path_v, src_v = await self.rd.race_download_media("dQw4w9WgXcQ", media_path, dl_type="video")
                self.assertEqual(out_path_v, media_path)
                self.assertEqual(src_v, "cache")
                self.assertEqual(validate_mock.await_count, 1)
                self.assertEqual(validate_mock.await_args.kwargs.get("dl_type"), "video")

                # Subsequent video hit is instant 0ms cache hit
                out_path_v2, src_v2 = await self.rd.race_download_media("dQw4w9WgXcQ", media_path, dl_type="video")
                self.assertEqual(out_path_v2, media_path)
                self.assertEqual(src_v2, "cache")
                self.assertEqual(validate_mock.await_count, 1)

    async def test_single_api_download_completes_directly_without_hedge_overhead(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "winner.m4a")

            async def _fast_single(query, dl_type, part_path, **kwargs):
                with open(part_path, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x20ftypM4A " + b"A" * 4096)
                await asyncio.sleep(0.01)
                return part_path, "https://api.example.com|verified"

            with mock.patch.object(self.rd, "_download_from_single_api", side_effect=_fast_single):
                t0 = time.monotonic()
                out_path, src = await self.rd._run_race_download_media("dQw4w9WgXcQ", target, dl_type="audio")
                elapsed = time.monotonic() - t0

            self.assertEqual(out_path, target)
            self.assertEqual(src, "https://api.example.com")
            self.assertLess(elapsed, 0.25)
            self.assertTrue(self.rd.is_validated_local_media(target, "audio"))

    def test_source_optimizations_in_place(self):
        race_src = RACE_DL_PATH.read_text(encoding="utf-8")
        yt_src = YOUTUBE_PATH.read_text(encoding="utf-8")
        call_src = CALL_PATH.read_text(encoding="utf-8")
        play_src = PLAY_PATH.read_text(encoding="utf-8")

        # Fast ffprobe container probe, 512KB resumable streaming chunks, & larger keepalive pool
        self.assertIn('"-probesize"', race_src)
        self.assertIn('"-analyzeduration"', race_src)
        self.assertIn("_STREAM_CHUNK_BYTES = 524288", race_src)
        self.assertIn("async def _drain_stream_with_resume(", race_src)
        self.assertIn("max_keepalive_connections=32", race_src)

        # YouTube search: non-blocking cancel drain, faster API hedge (0.12s), deferred HTML (0.25s), keepalive limits
        self.assertIn("def _drain_cancelled_search_tasks(", yt_src)
        self.assertIn("await asyncio.sleep(0.12)", yt_src)
        self.assertIn("await asyncio.sleep(0.25)", yt_src)
        self.assertIn("max_keepalive_connections=25", yt_src)
        self.assertIn('self._set_cached_details(first["vidid"], first)', yt_src)

        # call.py skips redundant ffprobe when local video is already validated
        self.assertIn('if is_validated_local_media(raw, "video"):', call_src)

        # play.py pre-warms VC assistant peer in parallel with song search
        self.assertIn("await Lakshman.prewarm_vc_join(chat_id)", play_src)

    async def test_mid_stream_drop_auto_resumes_via_http_range(self):
        payload = b"\x00\x00\x00\x20ftypisom" + (b"V" * (160 * 1024))
        split_at = 80 * 1024
        seen_ranges: list[str] = []

        class _DroppingResp:
            status_code = 200
            url = "https://cdn.example.com/video.mp4"
            headers = {
                "content-length": str(len(payload)),
                "content-type": "video/mp4",
                "accept-ranges": "bytes",
            }

            async def aiter_bytes(self, chunk_size=524288):
                yield payload[:split_at]
                raise ConnectionResetError("peer closed connection mid-stream")

        class _ResumeResp:
            status_code = 206
            url = "https://cdn.example.com/video.mp4"
            headers = {
                "content-length": str(len(payload) - split_at),
                "content-type": "video/mp4",
                "accept-ranges": "bytes",
            }

            async def aiter_bytes(self, chunk_size=524288):
                yield payload[split_at:]

        class _Ctx:
            def __init__(self, r):
                self._r = r

            async def __aenter__(self):
                return self._r

            async def __aexit__(self, *args):
                return False

        class _Client:
            def stream(self, method, url, **kwargs):
                hdrs = kwargs.get("headers") or {}
                if "Range" in hdrs:
                    seen_ranges.append(hdrs["Range"])
                    return _Ctx(_ResumeResp())
                return _Ctx(_DroppingResp())

        progress_events: list[tuple[int, int]] = []
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "resumed.mp4")
            ok = await self.rd._stream_to_file(
                _Client(),
                "https://cdn.example.com/video.mp4",
                None,
                dest,
                dl_type="video",
                progress_cb=lambda d, t: progress_events.append((d, t)),
            )
            self.assertTrue(ok)
            self.assertEqual(seen_ranges, [f"bytes={split_at}-"])
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), payload)
            self.assertEqual(progress_events[-1], (len(payload), len(payload)))

    async def test_multi_drop_large_video_resumes_to_completion(self):
        # Simulates a large video dropping 4 times mid-transfer (every 80 KB) and resuming cleanly
        seg = 80 * 1024
        payload = b"\x00\x00\x00\x20ftypisom" + (b"X" * (5 * seg - 16))
        seen_ranges: list[str] = []

        class _ChunkResp:
            def __init__(self, start: int, end: int, status: int):
                self._start = start
                self._end = end
                self.status_code = status
                self.url = "https://cdn.example.com/episode.mp4"
                self.headers = {
                    "content-length": str(len(payload) if status == 200 else (len(payload) - start)),
                    "content-type": "video/mp4",
                    "accept-ranges": "bytes",
                }

            async def aiter_bytes(self, chunk_size=524288):
                yield payload[self._start:self._end]
                if self._end < len(payload):
                    raise ConnectionResetError("proxy segment disconnect")

        class _Ctx:
            def __init__(self, r):
                self._r = r

            async def __aenter__(self):
                return self._r

            async def __aexit__(self, *args):
                return False

        class _Client:
            def stream(self, method, url, **kwargs):
                hdrs = kwargs.get("headers") or {}
                if "Range" in hdrs:
                    seen_ranges.append(hdrs["Range"])
                    start = int(hdrs["Range"].split("=", 1)[1].rstrip("-"))
                    end = min(len(payload), start + seg)
                    return _Ctx(_ChunkResp(start, end, 206))
                return _Ctx(_ChunkResp(0, seg, 200))

        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "episode.mp4")
            ok = await self.rd._stream_to_file(
                _Client(),
                "https://cdn.example.com/episode.mp4",
                None,
                dest,
                dl_type="video",
            )
            self.assertTrue(ok)
            self.assertEqual(len(seen_ranges), 4)
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), payload)


if __name__ == "__main__":
    unittest.main()
