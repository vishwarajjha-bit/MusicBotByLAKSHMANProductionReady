import asyncio
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
LOADING_BAR_PATH = REPO_ROOT / "LakshmanMusic" / "utils" / "loading_bar.py"
RACE_DL_PATH = REPO_ROOT / "LakshmanMusic" / "platforms" / "race_downloader.py"
YOUTUBE_PATH = REPO_ROOT / "LakshmanMusic" / "platforms" / "Youtube.py"
STREAM_PATH = REPO_ROOT / "LakshmanMusic" / "utils" / "stream" / "stream.py"
PLAY_PATH = REPO_ROOT / "LakshmanMusic" / "plugins" / "play" / "play.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


loading_bar = _load_module("loading_bar_prog_test", LOADING_BAR_PATH)


class _FakeMystic:
    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.edits: list[tuple[str, dict]] = []

    async def edit_text(self, text: str, **kwargs):
        if self.delay > 0:
            await asyncio.sleep(self.delay)
        self.edits.append((text, kwargs))
        return self


class TestProgressiveHelpersAndRendering(unittest.TestCase):
    def test_compute_progressive_percent_advances_monotonically_to_target(self):
        pct = 5
        seen = [pct]
        for _ in range(30):
            nxt = loading_bar.compute_progressive_percent(pct, 95)
            self.assertGreaterEqual(nxt, pct)
            self.assertLessEqual(nxt, 95)
            pct = nxt
            seen.append(pct)
            if pct == 95:
                break
        # Must visit many intermediate values (genuinely progressive, not 2-3 fixed jumps)
        self.assertGreaterEqual(len(set(seen)), 8)
        self.assertEqual(seen[-1], 95)

    def test_format_bytes_and_eta_short(self):
        self.assertEqual(loading_bar.format_bytes_short(0), "0 B")
        self.assertEqual(loading_bar.format_bytes_short(512), "512 B")
        self.assertEqual(loading_bar.format_bytes_short(2048), "2 KB")
        self.assertEqual(loading_bar.format_bytes_short(3 * 1024 * 1024), "3.0 MB")
        self.assertEqual(loading_bar.format_eta_short(12), "12s")
        self.assertEqual(loading_bar.format_eta_short(75), "1m 15s")
        self.assertEqual(loading_bar.format_eta_short(3661), "1h 1m")

    def test_render_loading_bar_unknown_total_bytes_and_balanced_html(self):
        rendered = loading_bar.render_loading_bar(
            47,
            "Downloading audio…",
            title="Kesariya <Live> & Acoustic",
            mode="download_audio",
            size_done="2.4 MB",
            size_total="",
            speed="1.2 MB",
        )
        self.assertIn("<b>47%</b>", rendered)
        self.assertIn("2.4 MB", rendered)
        self.assertIn("1.2 MB/s", rendered)
        self.assertIn("Kesariya &lt;Live&gt; &amp; Acoustic", rendered)
        for tag in ("blockquote", "b", "i", "code"):
            self.assertEqual(rendered.count(f"<{tag}>"), rendered.count(f"</{tag}>"))


class TestLoadingProgressControllerAsync(unittest.IsolatedAsyncioTestCase):
    async def test_auto_progress_smoothly_advances_and_closes_cleanly(self):
        mystic = _FakeMystic()
        ctrl = loading_bar.LoadingProgressController(mystic, min_interval=0.25)
        ctrl.start_auto_progress(
            start_percent=10,
            target_percent=60,
            stage="Searching track…",
            title="Test Song",
            tick_interval=0.35,
            emit_initial=True,
        )
        await asyncio.sleep(1.25)
        final_markup = {"inline_keyboard": [[{"text": "Queue"}]]}
        ok = await ctrl.finish_with_text("Added to queue #1", reply_markup=final_markup)
        self.assertTrue(ok)
        self.assertTrue(ctrl.is_closed)

        # Wait to confirm no stray ticks fire after finish_with_text
        edits_at_close = len(mystic.edits)
        await asyncio.sleep(0.5)
        self.assertEqual(len(mystic.edits), edits_at_close)

        # Final edit must be the terminal queue card with reply_markup preserved
        last_text, last_kwargs = mystic.edits[-1]
        self.assertEqual(last_text, "Added to queue #1")
        self.assertEqual(last_kwargs.get("reply_markup"), final_markup)

        # Verify intermediate edits actually progressed smoothly across multiple percentages
        pcts = []
        for txt, _kw in mystic.edits[:-1]:
            m = re.search(r"<b>(\d+)%</b>", txt)
            if m:
                pcts.append(int(m.group(1)))
        self.assertGreaterEqual(len(set(pcts)), 3, f"Expected multiple progressive ticks, got {pcts}")
        self.assertEqual(pcts, sorted(pcts))

    async def test_report_bytes_monotonic_and_speed_eta_telemetry(self):
        mystic = _FakeMystic()
        ctrl = loading_bar.LoadingProgressController(mystic, min_interval=0.25)
        ctrl.start_auto_progress(
            start_percent=24,
            target_percent=96,
            stage="Downloading audio…",
            title="Track One",
            mode="download_audio",
            tick_interval=2.0,
            emit_initial=True,
        )
        await asyncio.sleep(0.28)
        total = 4 * 1024 * 1024  # 4 MB
        ctrl.report_bytes(1 * 1024 * 1024, total)
        await asyncio.sleep(0.28)
        # Simulate a slower competing stream reporting fewer bytes -> must NOT regress!
        ctrl.report_bytes(256 * 1024, total)
        pct_after_slower = ctrl._current_pct
        await asyncio.sleep(0.28)
        ctrl.report_bytes(3 * 1024 * 1024, total)
        await asyncio.sleep(0.05)
        ctrl.close()

        self.assertGreaterEqual(ctrl._current_pct, pct_after_slower)
        self.assertGreaterEqual(ctrl._current_pct, 75)
        all_texts = "\n".join(txt for txt, _ in mystic.edits)
        self.assertIn("1.0 MB / 4.0 MB", all_texts)
        self.assertIn("3.0 MB / 4.0 MB", all_texts)
        self.assertIn("MB/s", all_texts)

    async def test_report_bytes_unknown_total_and_cache_hit_and_stage_advance(self):
        mystic = _FakeMystic()
        ctrl = loading_bar.LoadingProgressController(mystic, min_interval=0.25)
        ctrl.start_auto_progress(
            start_percent=24,
            target_percent=88,
            stage="Downloading audio…",
            tick_interval=2.0,
            emit_initial=False,
        )
        ctrl.report_bytes(2 * 1024 * 1024, 0)
        self.assertGreater(ctrl._current_pct, 24)
        self.assertLessEqual(ctrl._current_pct, 88)

        ctrl.advance_stage("Joining voice chat…", min_percent=92, target_percent=98)
        self.assertGreaterEqual(ctrl._current_pct, 92)
        await asyncio.sleep(0.05)
        ctrl.close()

        # Separate controller for cache-hit sentinel (1, 1)
        mystic2 = _FakeMystic()
        ctrl2 = loading_bar.LoadingProgressController(mystic2, min_interval=0.25)
        ctrl2.start_auto_progress(
            start_percent=24,
            target_percent=96,
            stage="Downloading audio…",
            tick_interval=2.0,
            emit_initial=False,
        )
        ctrl2.report_bytes(1, 1)
        self.assertEqual(ctrl2._current_pct, 96)
        ctrl2.close()


class TestRaceDownloaderProgressCallback(unittest.IsolatedAsyncioTestCase):
    async def test_stream_to_file_and_cache_hit_emit_progress_cb(self):
        race_dl = _load_module("race_downloader_prog_test", RACE_DL_PATH)
        events: list[tuple[int, int]] = []

        class _FakeResp:
            status_code = 200
            url = "https://cdn.example.com/audio.mp3"
            headers = {"content-length": "20480", "content-type": "audio/mpeg"}

            async def aiter_bytes(self, chunk_size=262144):
                yield b"\xff\xfb\x90\x00" + (b"\x00" * 10236)
                yield b"\x00" * 10240

        class _FakeStreamCtx:
            async def __aenter__(self):
                return _FakeResp()

            async def __aexit__(self, exc_type, exc, tb):
                return False

        class _FakeClient:
            def stream(self, method, url, **kwargs):
                return _FakeStreamCtx()

        with tempfile.TemporaryDirectory() as tmpdir:
            dest = os.path.join(tmpdir, "sample.mp3")
            ok = await race_dl._stream_to_file(
                _FakeClient(),
                "https://cdn.example.com/audio.mp3",
                None,
                dest,
                dl_type="audio",
                progress_cb=lambda d, t: events.append((d, t)),
            )
            self.assertTrue(ok)
            self.assertEqual(events, [(10240, 20480), (20480, 20480)])

            # Cache-hit path should immediately notify (1, 1)
            cache_events: list[tuple[int, int]] = []
            with mock.patch.object(
                race_dl,
                "is_validated_local_media",
                return_value=True,
            ):
                cached, src = await race_dl._run_race_download_media(
                    "dQw4w9WgXcQ",
                    dest,
                    dl_type="audio",
                    progress_cb=lambda d, t: cache_events.append((d, t)),
                )
            self.assertEqual(cached, dest)
            self.assertEqual(src, "cache")
            self.assertEqual(cache_events, [(1, 1)])


class TestQueueDownloadBeforeEnqueueWiring(unittest.TestCase):
    def test_stream_py_downloads_with_progress_bar_before_queuing_active_vc(self):
        src = STREAM_PATH.read_text(encoding="utf-8")

        # Must NOT skip download when VC is active
        self.assertNotIn(
            "Fast-path: when VC is already playing and not forceplay, queue YouTube tracks IMMEDIATELY",
            src,
        )
        # Inspect specifically inside the YouTube streamtype branch
        yt_branch = src[src.index('elif streamtype == "youtube":'):]
        idx_auto = yt_branch.index("progress_ctrl.start_auto_progress(")
        idx_dl = yt_branch.index("file_path, direct = await YouTube.download(")
        idx_put = yt_branch.index("if await is_active_chat(chat_id) and not forceplay:")
        self.assertLess(idx_auto, idx_dl)
        self.assertLess(idx_dl, idx_put)

        # Must pass live byte progress callback into YouTube.download
        self.assertIn("progress_cb=progress_ctrl.report_bytes", yt_branch)
        # Must use race-free finish_with_text when showing queue card
        self.assertIn("await progress_ctrl.finish_with_text(", yt_branch)
        # Must advance stage smoothly into VC join
        self.assertIsNotNone(
            re.search(r'progress_ctrl\.advance_stage\(\s*"Joining voice chat…"', yt_branch)
        )

    def test_youtube_py_forwards_progress_cb_to_race_download_media(self):
        src = YOUTUBE_PATH.read_text(encoding="utf-8")
        self.assertIn("progress_cb=None,", src)
        self.assertGreaterEqual(src.count("progress_cb=progress_cb"), 3)

    def test_play_py_uses_progressive_search_bar_from_5_percent(self):
        src = PLAY_PATH.read_text(encoding="utf-8")
        self.assertIn("LoadingProgressController", src)
        self.assertIn("start_percent=5,", src)
        self.assertIn("target_percent=23,", src)
        self.assertIn("_stop_search_progress()", src)
        self.assertIn("finally:\n        _stop_search_progress()", src)

    def test_now_playing_timer_slider_fits_mobile_button_width(self):
        inline_play_path = STREAM_PATH.parent.parent / "inline" / "play.py"
        src = inline_play_path.read_text(encoding="utf-8")
        start = src.index("def _parse_sec(")
        end = src.index("\ndef _vc_miniapp_url(")
        ns = {"small_caps": lambda s: s}
        exec(src[start:end], ns)
        slider = ns["_slider_text"]

        short_txt = slider("1:20", "3:45")
        hour_txt = slider("6:07", "1:03:53")
        both_hour_txt = slider("1:02:10", "1:03:53")

        for label in (short_txt, hour_txt, both_hour_txt):
            self.assertNotIn("▬", label)
            self.assertIn("🔘", label)
            self.assertIn("━", label)
            self.assertLessEqual(len(label), 26, msg=label)

        self.assertIn("1:03:53", hour_txt)
        self.assertIn("6:07", hour_txt)
        self.assertIn("1:02:10", both_hour_txt)


if __name__ == "__main__":
    unittest.main()
