import importlib.util
import os
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_module(name: str, rel_path: str):
    abs_path = os.path.join(ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, abs_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


autoend_utils = _load_module("autoend_utils", "LakshmanMusic/utils/autoend_utils.py")
vc_features = _load_module("vc_features", "LakshmanMusic/utils/vc_features.py")


class TestAutoEndUtils(unittest.TestCase):
    def test_clamp_and_parse_durations(self):
        self.assertEqual(autoend_utils.clamp_autoend_seconds(5), 15)
        self.assertEqual(autoend_utils.clamp_autoend_seconds(9999), 1800)
        self.assertEqual(autoend_utils.clamp_autoend_seconds("bad"), 60)

        self.assertEqual(autoend_utils.parse_autoend_seconds("30s"), 30)
        self.assertEqual(autoend_utils.parse_autoend_seconds("2m"), 120)
        self.assertEqual(autoend_utils.parse_autoend_seconds("1m30s"), 90)
        self.assertEqual(autoend_utils.parse_autoend_seconds("120"), 120)
        self.assertIsNone(autoend_utils.parse_autoend_seconds("enable"))
        self.assertIsNone(autoend_utils.parse_autoend_seconds("0"))

        self.assertEqual(autoend_utils.format_seconds_short(15), "15s")
        self.assertEqual(autoend_utils.format_seconds_short(60), "1m")
        self.assertEqual(autoend_utils.format_seconds_short(90), "1m 30s")

    def test_count_human_listeners_excludes_assistant(self):
        assistant_id = 777001
        only_assistant = [SimpleNamespace(user_id=assistant_id)]
        self.assertEqual(
            autoend_utils.count_human_listeners(only_assistant, assistant_id), 0
        )

        # Even if PyTgCalls omits self and returns 1 human listener
        one_human_only = [SimpleNamespace(user_id=999002)]
        self.assertEqual(
            autoend_utils.count_human_listeners(one_human_only, assistant_id), 1
        )

        # Assistant + 2 distinct humans + duplicate entry
        mixed = [
            SimpleNamespace(user_id=assistant_id),
            SimpleNamespace(user_id=101),
            SimpleNamespace(user_id=102),
            SimpleNamespace(user_id=102),
        ]
        self.assertEqual(autoend_utils.count_human_listeners(mixed, assistant_id), 2)

        # Fallback without assistant_id
        self.assertEqual(autoend_utils.count_human_listeners(only_assistant, None), 0)
        self.assertEqual(
            autoend_utils.count_human_listeners(
                [SimpleNamespace(user_id=1), SimpleNamespace(user_id=2)], None
            ),
            1,
        )

    def test_evaluate_autoend_and_rescale(self):
        timers = {}
        t0 = datetime(2026, 1, 1, 12, 0, 0)

        # Empty VC starts timer for 180s
        self.assertFalse(
            autoend_utils.evaluate_autoend_chat(
                -1001, 0, timers, now=t0, grace_seconds=180
            )
        )
        self.assertIn(-1001, timers)
        self.assertEqual(timers[-1001], t0 + timedelta(seconds=180))

        # Owner lowers timer to 30s -> rescale pulls deadline in immediately
        updated = autoend_utils.rescale_active_timers(
            timers, 30, now=t0 + timedelta(seconds=10)
        )
        self.assertEqual(updated, 1)
        self.assertEqual(timers[-1001], t0 + timedelta(seconds=40))

        # Before 40s -> still waiting
        self.assertFalse(
            autoend_utils.evaluate_autoend_chat(
                -1001, 0, timers, now=t0 + timedelta(seconds=35), grace_seconds=30
            )
        )
        # At 40s -> triggers auto-end!
        self.assertTrue(
            autoend_utils.evaluate_autoend_chat(
                -1001, 0, timers, now=t0 + timedelta(seconds=40), grace_seconds=30
            )
        )
        self.assertNotIn(-1001, timers)

        # Human listener joining clears timer immediately
        autoend_utils.evaluate_autoend_chat(-1002, 0, timers, now=t0, grace_seconds=60)
        self.assertIn(-1002, timers)
        self.assertFalse(
            autoend_utils.evaluate_autoend_chat(
                -1002, 1, timers, now=t0 + timedelta(seconds=20), grace_seconds=60
            )
        )
        self.assertNotIn(-1002, timers)


class TestVcFeatures(unittest.TestCase):
    def test_audio_fx_registry_and_paths(self):
        self.assertEqual(vc_features.normalize_fx_mode("SLOWED"), "slowed")
        self.assertEqual(vc_features.normalize_fx_mode("bassboost"), "bass")
        self.assertEqual(vc_features.normalize_fx_mode("nc"), "nightcore")
        self.assertEqual(vc_features.normalize_fx_mode("8D"), "8d")
        self.assertEqual(vc_features.normalize_fx_mode("off"), "normal")
        self.assertIsNone(vc_features.normalize_fx_mode("unknown_fx"))

        self.assertIsNone(vc_features.build_fx_ffmpeg_filter("normal"))
        for mode in ("slowed", "bass", "nightcore", "8d"):
            flt = vc_features.build_fx_ffmpeg_filter(mode)
            self.assertIn("aresample=48000", flt)
            self.assertIn("alimiter=", flt)
        self.assertIn("aecho", vc_features.build_fx_ffmpeg_filter("slowed"))
        self.assertIn("bass=", vc_features.build_fx_ffmpeg_filter("bass"))
        self.assertIn("apulsator", vc_features.build_fx_ffmpeg_filter("8d"))

        # PyTgCalls MediaStream must never inject -af into ffmpeg_parameters
        self.assertIsNone(vc_features.build_clean_stream_ffmpeg_params(None))
        self.assertEqual(vc_features.build_clean_stream_ffmpeg_params("-ss 01:15"), "-ss 01:15")

        out = vc_features.build_fx_output_path(
            "/tmp/fx", "https://cdn.example.com/audio?id=123", "slowed", vidid="abc12345678"
        )
        self.assertTrue(out.endswith("abc12345678_slowed.m4a"))
        out_vid = vc_features.build_fx_output_path(
            "/tmp/fx", "https://cdn.example.com/vid", "8d", vidid="", video_mode=True
        )
        self.assertTrue(out_vid.endswith("_8d.mp4"))

    def test_sleep_timer_parser_and_song_countdown(self):
        self.assertEqual(vc_features.parse_sleep_spec("off"), ("off", 0))
        self.assertEqual(vc_features.parse_sleep_spec("30m"), ("time", 1800))
        self.assertEqual(vc_features.parse_sleep_spec("1h"), ("time", 3600))
        self.assertEqual(vc_features.parse_sleep_spec("25"), ("time", 1500))
        self.assertEqual(vc_features.parse_sleep_spec("5songs"), ("songs", 5))
        self.assertEqual(vc_features.parse_sleep_spec("3 tracks"), ("songs", 3))
        self.assertIsNone(vc_features.parse_sleep_spec("nonsense"))

        mgr = vc_features.SleepTimerManager()
        mgr.set_song_timer(-1005, 2, set_by="Admin", notify_chat_id=-1005)
        self.assertEqual(mgr.get_status(-1005)["remaining_songs"], 2)

        stop1, rem1, _ = mgr.on_song_finished(-1005)
        self.assertFalse(stop1)
        self.assertEqual(rem1, 1)

        stop2, rem2, notify2 = mgr.on_song_finished(-1005)
        self.assertTrue(stop2)
        self.assertEqual(rem2, 0)
        self.assertEqual(notify2, -1005)
        self.assertIsNone(mgr.get_status(-1005))

    def test_voteskip_tracker(self):
        self.assertEqual(vc_features.compute_voteskip_threshold(None), 3)
        self.assertEqual(vc_features.compute_voteskip_threshold(2), 2)
        self.assertEqual(vc_features.compute_voteskip_threshold(5), 3)
        self.assertEqual(vc_features.compute_voteskip_threshold(8), 4)
        self.assertEqual(vc_features.compute_voteskip_threshold(20), 5)

        tracker = vc_features.VoteSkipTracker()
        # 5 listeners -> needs 3 votes
        r1 = tracker.cast_vote(-1009, "trackA", 111, human_listeners=5)
        self.assertEqual((r1.voted, r1.needed, r1.already_voted, r1.passed), (1, 3, False, False))

        # Duplicate vote from same user is rejected
        r_dup = tracker.cast_vote(-1009, "trackA", 111, human_listeners=5)
        self.assertTrue(r_dup.already_voted)
        self.assertEqual(r_dup.voted, 1)

        r2 = tracker.cast_vote(-1009, "trackA", 222, human_listeners=5)
        self.assertFalse(r2.passed)
        self.assertEqual(r2.voted, 2)

        # Track changes -> votes reset cleanly
        r_new = tracker.cast_vote(-1009, "trackB", 333, human_listeners=2)
        self.assertEqual((r_new.voted, r_new.needed, r_new.passed), (1, 2, False))

        # Second unique voter passes threshold of 2
        r_pass = tracker.cast_vote(-1009, "trackB", 444, human_listeners=2)
        self.assertTrue(r_pass.passed)
        self.assertEqual(r_pass.voted, 2)
        self.assertEqual(tracker.get_vote_count(-1009, "trackB"), 0)

    def test_group_stats_cards_mask_anonymous_admins(self):
        card = vc_features.format_top_listeners_card(
            "Chill <Group>",
            [
                {"user_id": 0, "name": "Anonymous Admin", "is_anonymous": True, "plays": 9, "duration_sec": 1800},
                {"user_id": 4242, "name": "Riya", "is_anonymous": False, "plays": 5, "duration_sec": 900},
            ],
            "Last 7 Days",
            14,
        )
        self.assertIn("Chill &lt;Group&gt;", card)
        self.assertIn("ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ", card)
        self.assertNotIn("tg://user?id=0", card)
        self.assertIn('tg://user?id=4242', card)

        recap_card = vc_features.format_group_recap_card(
            "Night Vibes",
            {
                "total_plays": 20,
                "unique_songs": 12,
                "unique_listeners": 4,
                "total_duration_sec": 5400,
                "top_songs": [{"title": "Kesariya", "plays": 4}],
                "top_listeners": [{"user_id": 0, "name": "Anonymous Admin", "is_anonymous": True, "plays": 7}],
            },
            "Last 7 Days",
        )
        self.assertIn("Kesariya", recap_card)
        self.assertIn("1h 30m", recap_card)
        self.assertNotIn("tg://user?id=0", recap_card)


if __name__ == "__main__":
    unittest.main()
