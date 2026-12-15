import asyncio
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

BOT_ROOT = Path(__file__).resolve().parents[1]
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_mod(name: str, rel_path: str):
    full = BOT_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(full))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


import types

if "httpx" not in sys.modules:
    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.is_closed = False

    _fake_httpx = types.ModuleType("httpx")
    _fake_httpx.Timeout = lambda *a, **kw: None
    _fake_httpx.Limits = lambda *a, **kw: None
    _fake_httpx.AsyncClient = _FakeAsyncClient
    sys.modules["httpx"] = _fake_httpx

dm = _load_mod("LakshmanMusic.utils.download_manager", "LakshmanMusic/utils/download_manager.py")
rd = _load_mod("LakshmanMusic.platforms.race_downloader", "LakshmanMusic/platforms/race_downloader.py")


class _FakeProgressCtrl:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _FakeMystic:
    def __init__(self):
        self.deleted = False
        self.edited = []

    async def delete(self):
        self.deleted = True

    async def edit_text(self, text: str, **kwargs):
        self.edited.append(text)


class DownloadCancellationAndParallelTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_chat_downloads_cancels_inflight_task_and_marks_stale(self):
        chat_id = -10099112233
        cancelled_flag = asyncio.Event()
        started_flag = asyncio.Event()
        ctrl = _FakeProgressCtrl()
        mystic = _FakeMystic()

        async def long_download():
            tok, gen = dm.register_chat_download(
                chat_id, mystic=mystic, progress_ctrl=ctrl, label="Big Episode"
            )
            try:
                started_flag.set()
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled_flag.set()
                raise
            finally:
                dm.unregister_chat_download(chat_id, tok)

        task = asyncio.create_task(long_download())
        await asyncio.wait_for(started_flag.wait(), timeout=1.0)
        gen_before = dm.get_chat_stop_generation(chat_id)
        self.assertTrue(dm.has_active_chat_downloads(chat_id))

        cancelled_count = dm.cancel_chat_downloads(chat_id, reason="/end")
        self.assertEqual(cancelled_count, 1)
        self.assertTrue(ctrl.closed)
        self.assertTrue(dm.is_chat_stop_stale(chat_id, gen_before))
        self.assertFalse(dm.has_active_chat_downloads(chat_id))

        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1.0)
        self.assertTrue(cancelled_flag.is_set())
        await asyncio.sleep(0.02)
        self.assertTrue(mystic.deleted)

    async def test_race_download_media_cancels_underlying_task_when_last_waiter_cancels(self):
        underlying_cancelled = asyncio.Event()
        underlying_started = asyncio.Event()

        async def fake_run_race(*args, **kwargs):
            underlying_started.set()
            try:
                await asyncio.sleep(20.0)
            except asyncio.CancelledError:
                underlying_cancelled.set()
                raise

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "cancel_me.mp4")
            with patch.object(rd, "_run_race_download_media", side_effect=fake_run_race):
                caller = asyncio.create_task(
                    rd.race_download_media("dQw4w9WgXcQ", target, dl_type="video")
                )
                await asyncio.wait_for(underlying_started.wait(), timeout=1.0)
                caller.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await caller
                await asyncio.wait_for(underlying_cancelled.wait(), timeout=1.0)
                self.assertTrue(underlying_cancelled.is_set())

    async def test_race_download_media_keeps_running_if_second_chat_still_waiting(self):
        underlying_started = asyncio.Event()
        release_download = asyncio.Event()

        async def fake_run_race(query, target_path, dl_type, **kwargs):
            underlying_started.set()
            await release_download.wait()
            with open(target_path, "wb") as fh:
                fh.write(b"\x00" * 4096)
            return target_path, "primary"

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "shared_track.m4a")
            with patch.object(rd, "_run_race_download_media", side_effect=fake_run_race):
                chat1 = asyncio.create_task(
                    rd.race_download_media("BddP6PYo2gs", target, dl_type="audio")
                )
                await asyncio.wait_for(underlying_started.wait(), timeout=1.0)
                chat2 = asyncio.create_task(
                    rd.race_download_media("BddP6PYo2gs", target, dl_type="audio")
                )
                await asyncio.sleep(0.02)

                # Chat 1 runs /end -> only Chat 1 cancels; Chat 2 must still succeed!
                chat1.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await chat1

                release_download.set()
                out_path, src = await asyncio.wait_for(chat2, timeout=1.0)
                self.assertEqual(out_path, target)
                self.assertEqual(src, "primary")

    async def test_parallel_downloads_first_finished_plays_first_and_second_queues(self):
        chat_id = -10088776655
        timeline = []
        commit_order = []
        active_chat = False
        commit_lock = asyncio.Lock()

        async def simulate_play(label: str, dl_sec: float):
            nonlocal active_chat
            tok, gen = dm.register_chat_download(chat_id, label=label)
            try:
                timeline.append((label, "dl_start", time.monotonic()))
                await asyncio.sleep(dl_sec)
                timeline.append((label, "dl_end", time.monotonic()))
                async with commit_lock:
                    if dm.is_chat_stop_stale(chat_id, gen):
                        return
                    if not active_chat:
                        active_chat = True
                        commit_order.append((label, "playing"))
                    else:
                        commit_order.append((label, "queued"))
            finally:
                dm.unregister_chat_download(chat_id, tok)

        t1 = asyncio.create_task(simulate_play("song1_big", 0.16))
        await asyncio.sleep(0.02)
        t2 = asyncio.create_task(simulate_play("song2_fast", 0.04))
        await asyncio.gather(t1, t2)

        ev_map = {(lbl, kind): ts for lbl, kind, ts in timeline}
        # Song #2 starts downloading while Song #1 is still downloading (parallel!)
        self.assertLess(ev_map[("song2_fast", "dl_start")], ev_map[("song1_big", "dl_end")])
        # Whichever finishes downloading FIRST plays FIRST; the second one goes into queue!
        self.assertEqual(commit_order, [("song2_fast", "playing"), ("song1_big", "queued")])


class SafeTempCleanupTests(unittest.TestCase):
    def test_cleanup_temp_files_deletes_old_temp_while_preserving_session_recovery_and_active_media(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for d in ("downloads", "cache", "raw_files", "temp"):
                os.makedirs(os.path.join(tmpdir, d), exist_ok=True)

            # Protected files that MUST NEVER be deleted
            recovery_json = os.path.join(tmpdir, "restart_recovery_backup.json")
            session_file = os.path.join(tmpdir, "LakshmanAss1.session")
            session_journal = os.path.join(tmpdir, "LakshmanAss1.session-journal")
            env_file = os.path.join(tmpdir, ".env")
            cookies_file = os.path.join(tmpdir, "cookies.txt")
            active_track = os.path.join(tmpdir, "downloads", "playing_now.mp4")

            # Stale temp files that MUST be deleted
            stale_dl = os.path.join(tmpdir, "downloads", "old_song.m4a")
            stale_part = os.path.join(tmpdir, "downloads", ".race_abc123_m0.mp4.part")
            stale_thumb = os.path.join(tmpdir, "cache", "old_thumb.png")
            stale_raw = os.path.join(tmpdir, "raw_files", "raw_clip.mp4")
            stale_tmp = os.path.join(tmpdir, "temp", "scratch.tmp")
            stale_root_img = os.path.join(tmpdir, "leftover_card.png")
            stale_root_part = os.path.join(tmpdir, ".race_deadbeef.part")

            for p in (
                recovery_json,
                session_file,
                session_journal,
                env_file,
                cookies_file,
                active_track,
                stale_dl,
                stale_part,
                stale_thumb,
                stale_raw,
                stale_tmp,
                stale_root_img,
                stale_root_part,
            ):
                with open(p, "wb") as fh:
                    fh.write(b"x" * 128)

            stats = dm.cleanup_temp_files(
                base_dir=tmpdir,
                max_age_sec=0.0,
                active_paths={active_track},
                clean_root_temp=True,
            )

            self.assertEqual(stats["deleted_files"], 7)
            # Every protected file + active playing track MUST still exist
            for keep in (
                recovery_json,
                session_file,
                session_journal,
                env_file,
                cookies_file,
                active_track,
            ):
                self.assertTrue(os.path.exists(keep), f"Protected file was deleted: {keep}")
            # Every stale temp file MUST be gone
            for gone in (
                stale_dl,
                stale_part,
                stale_thumb,
                stale_raw,
                stale_tmp,
                stale_root_img,
                stale_root_part,
            ):
                self.assertFalse(os.path.exists(gone), f"Temp file was not cleaned: {gone}")

    def test_cleanup_chat_media_files_preserves_files_shared_with_other_chats(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            only_chat1 = os.path.join(tmpdir, "only_chat1.mp4")
            shared_track = os.path.join(tmpdir, "shared.m4a")
            for p in (only_chat1, shared_track):
                with open(p, "wb") as fh:
                    fh.write(b"media")

            deleted = dm.cleanup_chat_media_files(
                [{"file": only_chat1}, {"file": shared_track}],
                other_active_paths={os.path.realpath(shared_track)},
            )
            self.assertEqual(deleted, 1)
            self.assertFalse(os.path.exists(only_chat1))
            self.assertTrue(os.path.exists(shared_track))

    def test_wiring_for_end_cancel_parallel_downloads_and_auto_cleanup(self):
        admins_src = (BOT_ROOT / "LakshmanMusic/utils/decorators/admins.py").read_text(encoding="utf-8")
        stop_src = (BOT_ROOT / "LakshmanMusic/plugins/admins/stop.py").read_text(encoding="utf-8")
        cb_src = (BOT_ROOT / "LakshmanMusic/plugins/admins/callback.py").read_text(encoding="utf-8")
        call_src = (BOT_ROOT / "LakshmanMusic/core/call.py").read_text(encoding="utf-8")
        stream_src = (BOT_ROOT / "LakshmanMusic/utils/stream/stream.py").read_text(encoding="utf-8")
        dir_src = (BOT_ROOT / "LakshmanMusic/core/dir.py").read_text(encoding="utf-8")
        restart_src = (BOT_ROOT / "LakshmanMusic/plugins/sudo/restart.py").read_text(encoding="utf-8")
        main_src = (BOT_ROOT / "LakshmanMusic/__main__.py").read_text(encoding="utf-8")

        self.assertIn("has_active_chat_downloads", admins_src)
        self.assertIn("cancel_chat_downloads", stop_src)
        self.assertIn("cancel_chat_downloads", cb_src)
        self.assertIn("cancel_chat_downloads", call_src)
        self.assertIn("cleanup_chat_media_files", call_src)
        self.assertIn('if streamtype in ("playlist", "youtube"):', stream_src)
        # First-to-finish plays first (no starter_event blocking wait in stream.py!)
        self.assertNotIn("claim_pending_starter", stream_src)
        self.assertNotIn("starter_event.wait()", stream_src)
        self.assertIn("register_chat_download", stream_src)
        self.assertIn("cleanup_temp_files", dir_src)
        # CRITICAL: dir.py runs during LakshmanMusic.__init__ BEFORE `app` exists —
        # it must NEVER import LakshmanMusic.utils (which pulls in decorators -> app)!
        import ast

        tree = ast.parse(dir_src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith("LakshmanMusic.utils"))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("LakshmanMusic.utils"))
        self.assertGreaterEqual(restart_src.count("cleanup_temp_files"), 2)
        self.assertIn("periodic_temp_cleanup_loop", main_src)
        self.assertIn("has_active_chat_downloads(update.chat_id)", call_src)

        bridge_src = (BOT_ROOT / "LakshmanMusic/utils/miniapp_bridge.py").read_text(encoding="utf-8")
        # Mini App watchdog must keep heartbeats alive even during active downloads/locks
        self.assertIn("if busy_or_transitioning:", bridge_src)
        self.assertIn("_normalize_bridge_server_url", bridge_src)
        self.assertIn("_GROUP_TITLE_CACHE", bridge_src)


class ForcedProgressStageAndMiniAppSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_force_advance_stage_cancels_inflight_edit_and_shows_joining_stage(self):
        lb = _load_mod("LakshmanMusic.utils.loading_bar", "LakshmanMusic/utils/loading_bar.py")
        first_started = asyncio.Event()
        release_first = asyncio.Event()
        edits = []

        class _SlowFirstMystic:
            async def edit_text(self, text: str, **kwargs):
                if not first_started.is_set():
                    first_started.set()
                    await release_first.wait()
                edits.append(text)

        ctrl = lb.LoadingProgressController(_SlowFirstMystic(), min_interval=0.25)
        ctrl.start_auto_progress(
            start_percent=10,
            target_percent=88,
            stage="Downloading video…",
            title="Test Video",
            mode="video",
            emit_initial=True,
        )
        await asyncio.wait_for(first_started.wait(), timeout=1.0)

        ctrl.advance_stage("Joining voice chat…", min_percent=92, force=True)
        await asyncio.sleep(0.05)
        ctrl.close()

        self.assertTrue(
            any("Joining voice chat" in e for e in edits),
            f"Expected joining stage in {edits}",
        )

    def test_normalize_bridge_server_url_strips_query_and_rejects_tme_links(self):
        bridge_src = (BOT_ROOT / "LakshmanMusic/utils/miniapp_bridge.py").read_text(encoding="utf-8")
        import ast

        tree = ast.parse(bridge_src)
        fn_node = next(
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_normalize_bridge_server_url"
        )
        ns = {"Any": object}
        exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "<bridge>", "exec"), ns)
        norm = ns["_normalize_bridge_server_url"]

        self.assertEqual(norm("https://ondine.example.com/?tab=vc#top"), "https://ondine.example.com")
        self.assertEqual(norm("http://127.0.0.1:3000/"), "http://127.0.0.1:3000")
        self.assertEqual(norm("https://t.me/MikasaMusicBot/app"), "")
        self.assertEqual(norm(""), "")


if __name__ == "__main__":
    unittest.main()
