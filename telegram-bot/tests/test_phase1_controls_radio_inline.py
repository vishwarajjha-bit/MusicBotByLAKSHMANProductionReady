"""
Unit & structural verification tests for Phase 1 features:
1. Per-group `/queuelimit <num | off>` (members & admins) + `/dplay on | off`
2. 18s Ephemeral Auto-Clean (preserving Queue & Now Playing cards) + Pause & Replay Now Playing card restoration
3. Unified `/settings` Group Features & VC Cards 1-tap toggle panel (with CanChangeInfo guard for /mplay)
4. 1-Tap Mood Radio (`/radio [mood]`) catalog, normalization & `/mplay off` guard
"""

from __future__ import annotations

import asyncio
import importlib.util
import pathlib
import random
import sys
import unittest

BOT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, BOT_ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


group_controls = _load_module("test_group_controls", "LakshmanMusic/utils/group_controls.py")
mood_radio = _load_module("test_mood_radio", "LakshmanMusic/utils/mood_radio.py")


class TestQueueLimitAndDplay(unittest.TestCase):
    def test_parse_queuelimit_arg_valid_and_invalid(self):
        self.assertEqual(group_controls.parse_queuelimit_arg("off"), 0)
        self.assertEqual(group_controls.parse_queuelimit_arg("0"), 0)
        self.assertEqual(group_controls.parse_queuelimit_arg("unlimited"), 0)
        self.assertEqual(group_controls.parse_queuelimit_arg("1"), 1)
        self.assertEqual(group_controls.parse_queuelimit_arg("5"), 5)
        self.assertEqual(group_controls.parse_queuelimit_arg(25), 25)
        self.assertIsNone(group_controls.parse_queuelimit_arg("26"))
        self.assertIsNone(group_controls.parse_queuelimit_arg("-2"))
        self.assertIsNone(group_controls.parse_queuelimit_arg("abc"))
        self.assertIsNone(group_controls.parse_queuelimit_arg(True))

    def test_cycle_queuelimit_value(self):
        self.assertEqual(group_controls.cycle_queuelimit_value(0), 1)
        self.assertEqual(group_controls.cycle_queuelimit_value(1), 2)
        self.assertEqual(group_controls.cycle_queuelimit_value(2), 3)
        self.assertEqual(group_controls.cycle_queuelimit_value(3), 5)
        self.assertEqual(group_controls.cycle_queuelimit_value(5), 0)
        self.assertEqual(group_controls.cycle_queuelimit_value(4), 5)
        self.assertEqual(group_controls.cycle_queuelimit_value(10), 0)

    def test_count_user_queued_tracks_excludes_now_playing_and_applies_to_all_users(self):
        queue = [
            {"vidid": "aaaaaaaaaaa", "title": "Playing Now", "user_id": 101, "by": "Admin"},
            {"vidid": "bbbbbbbbbbb", "title": "Queued 1", "user_id": 101, "by": "Admin"},
            {"vidid": "ccccccccccc", "title": "Queued 2", "user_id": 202, "by": "Member"},
            {"vidid": "ddddddddddd", "title": "Queued 3", "user_id": 101, "by": "Admin"},
        ]
        # Head (index 0) is NOT counted against upcoming queue limit
        self.assertEqual(group_controls.count_user_queued_tracks(queue, 101, "Admin"), 2)
        self.assertEqual(group_controls.count_user_queued_tracks(queue, 202, "Member"), 1)
        self.assertEqual(group_controls.count_user_queued_tracks(queue, 303, "New"), 0)

    def test_find_duplicate_by_vidid_and_normalized_title(self):
        queue = [
            {"vidid": "BddP6PYo2gs", "title": "Kesariya (Official Video)", "user_id": 1},
            {"vidid": "VAdGW7QDJiU", "title": "Chaleya [Lyrics] 4K", "user_id": 2},
        ]
        dup_playing = group_controls.find_duplicate_in_queue(
            queue, vidid="vid_BddP6PYo2gs", title="Something Else"
        )
        self.assertIsNotNone(dup_playing)
        self.assertTrue(dup_playing["is_playing"])
        self.assertEqual(dup_playing["position"], 0)

        dup_title = group_controls.find_duplicate_in_queue(
            queue, vidid="zzzzzzzzzzz", title="Chaleya (Official Audio)"
        )
        self.assertIsNotNone(dup_title)
        self.assertFalse(dup_title["is_playing"])
        self.assertEqual(dup_title["position"], 1)

        no_dup = group_controls.find_duplicate_in_queue(
            queue, vidid="yyyyyyyyyyy", title="Tum Hi Ho"
        )
        self.assertIsNone(no_dup)

    def test_check_queue_admission_enforces_dplay_and_queuelimit(self):
        queue = [
            {"vidid": "aaaaaaaaaaa", "title": "Song A", "user_id": 10},
            {"vidid": "bbbbbbbbbbb", "title": "Song B", "user_id": 10},
            {"vidid": "ccccccccccc", "title": "Song C", "user_id": 10},
        ]
        # Duplicate blocked when dplay_enabled=False
        denied_dup = group_controls.check_queue_admission(
            queue,
            user_id=99,
            user_name="Other",
            vidid="bbbbbbbbbbb",
            title="Song B",
            queuelimit=5,
            dplay_enabled=False,
        )
        self.assertEqual(denied_dup["reason"], "duplicate")

        # Duplicate allowed when dplay_enabled=True
        allowed_dup = group_controls.check_queue_admission(
            queue,
            user_id=99,
            user_name="Other",
            vidid="bbbbbbbbbbb",
            title="Song B",
            queuelimit=5,
            dplay_enabled=True,
        )
        self.assertIsNone(allowed_dup)

        # User 10 already has 2 upcoming tracks -> blocked at queuelimit=2
        denied_lim = group_controls.check_queue_admission(
            queue,
            user_id=10,
            user_name="AdminUser",
            vidid="ddddddddddd",
            title="Song D",
            queuelimit=2,
            dplay_enabled=True,
        )
        self.assertEqual(denied_lim["reason"], "queuelimit")
        self.assertEqual(denied_lim["limit"], 2)
        self.assertEqual(denied_lim["current"], 2)

        # Quoted notices render cleanly
        q_notice = group_controls.format_queuelimit_notice(2, 2, "AdminUser")
        d_notice = group_controls.format_duplicate_blocked_notice("Song B", 1, is_playing=False)
        self.assertIn("<blockquote>", q_notice)
        self.assertIn("2/2", q_notice)
        self.assertIn("<blockquote>", d_notice)
        self.assertIn("#1", d_notice)


class TestEphemeralAutoCleanAndPauseReplay(unittest.TestCase):
    def test_default_delay_is_between_15_and_20_seconds(self):
        self.assertGreaterEqual(group_controls.DEFAULT_EPHEMERAL_DELETE_DELAY, 15.0)
        self.assertLessEqual(group_controls.DEFAULT_EPHEMERAL_DELETE_DELAY, 20.0)

    def test_schedule_ephemeral_delete_deletes_messages_and_ignores_errors(self):
        deleted = []

        class _FakeMsg:
            def __init__(self, mid, fail=False):
                self.id = mid
                self._fail = fail

            async def delete(self):
                if self._fail:
                    raise RuntimeError("already deleted")
                deleted.append(self.id)

        async def _run():
            task = group_controls.schedule_ephemeral_delete(
                [_FakeMsg(1), _FakeMsg(2, fail=True), None, _FakeMsg(3)],
                delay=0.01,
            )
            self.assertIsNotNone(task)
            await task

        asyncio.run(_run())
        self.assertEqual(deleted, [1, 3])

    def test_pause_resume_replay_repost_now_playing_and_autoclean_ephemeral(self):
        pause_src = (BOT_ROOT / "LakshmanMusic/plugins/admins/pause.py").read_text(encoding="utf-8")
        resume_src = (BOT_ROOT / "LakshmanMusic/plugins/admins/resume.py").read_text(encoding="utf-8")
        cb_src = (BOT_ROOT / "LakshmanMusic/plugins/admins/callback.py").read_text(encoding="utf-8")
        bridge_src = (BOT_ROOT / "LakshmanMusic/utils/miniapp_bridge.py").read_text(encoding="utf-8")
        stream_src = (BOT_ROOT / "LakshmanMusic/utils/stream/stream.py").read_text(encoding="utf-8")

        self.assertIn("force_repost=True", pause_src)
        self.assertIn("schedule_ephemeral_delete", pause_src)
        self.assertIn("force_repost=True", resume_src)
        self.assertIn('"replay"', resume_src)
        self.assertIn("force_repost=True", cb_src)
        self.assertIn("schedule_ephemeral_delete", cb_src)
        self.assertIn("force_repost: bool = False", bridge_src)
        self.assertIn("check_queue_admission", bridge_src)
        self.assertIn("check_queue_admission", stream_src)

        # Verify queue cards in stream.py (_["queue_4"]) are NEVER auto-deleted
        self.assertNotIn("schedule_ephemeral_delete(mystic)", stream_src)


class TestUnifiedSettingsPanel(unittest.TestCase):
    def test_settings_inline_and_canchangeinfo_mplay_enforcement(self):
        settings_inline_src = (BOT_ROOT / "LakshmanMusic/utils/inline/settings.py").read_text(encoding="utf-8")
        settings_plugin_src = (BOT_ROOT / "LakshmanMusic/plugins/bot/settings.py").read_text(encoding="utf-8")

        self.assertIn('callback_data="GF_PANEL"', settings_inline_src)
        for key in ("mplay", "dplay", "queuelimit", "voteskip", "vccard", "joiningcard", "invite", "wrapped"):
            self.assertIn(f"GF_TOGGLE|{key}", settings_inline_src)
        self.assertIn("check_user_change_info_rights", settings_plugin_src)
        self.assertIn("CHANGE_INFO_DENIED_TEXT", settings_plugin_src)
        self.assertIn("cycle_queuelimit_value", settings_plugin_src)


class TestMoodRadio(unittest.TestCase):
    def test_mood_normalization_and_station_picking(self):
        self.assertEqual(mood_radio.normalize_mood_key("lo-fi"), "lofi")
        self.assertEqual(mood_radio.normalize_mood_key("LOVE"), "romantic")
        self.assertEqual(mood_radio.normalize_mood_key("gym"), "workout")
        self.assertEqual(mood_radio.normalize_mood_key("bhangra"), "punjabi")
        self.assertIsNone(mood_radio.normalize_mood_key("unknown_genre_xyz"))

        for key in mood_radio.MOOD_ORDER:
            picked = mood_radio.pick_station_queries(key, count=3, rng=random.Random(42))
            self.assertEqual(len(picked), 3)
            self.assertEqual(len(set(picked)), 3)

        picker_html = mood_radio.format_radio_picker_box()
        self.assertIn("<blockquote>", picker_html)
        self.assertIn("/radio lofi", picker_html)

        tuned = mood_radio.format_radio_tuned_box(
            mood_radio.MOOD_STATIONS["lofi"],
            first_title="Kesariya Lofi",
            queued_titles=["Shayad Lofi", "Tum Hi Ho Lofi"],
            actor_mention="User",
        )
        self.assertIn("<blockquote>", tuned)
        self.assertIn("Kesariya Lofi", tuned)

        radio_plugin_src = (BOT_ROOT / "LakshmanMusic/plugins/play/radio.py").read_text(encoding="utf-8")
        self.assertIn("get_mplay_status", radio_plugin_src)
        self.assertIn("format_mplay_disabled_notice", radio_plugin_src)
        self.assertIn("set_autoplay(chat_id, True)", radio_plugin_src)


if __name__ == "__main__":
    unittest.main()
