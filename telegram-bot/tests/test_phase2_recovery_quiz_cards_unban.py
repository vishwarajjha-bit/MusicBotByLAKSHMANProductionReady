"""
Comprehensive unit & wiring tests for Phase 2 Features (Music Quiz & Auto-Unban):
- Group Music Quiz (song bank, 3 question types, single-attempt enforcement, +2 pts popup, 4-slot IST scheduler, weekly leaderboard IST scheduler, HD PNG card, /qlcard wiring)
- Smart Assistant Auto-Unban (ban rights detection, silent unban vs fallback, play.py & call.py wiring)
"""

import asyncio
import datetime
import importlib.util
import io
import os
import random
import sys
import unittest
from types import SimpleNamespace

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    Image = None
    HAS_PIL = False

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_module(mod_name: str, rel_path: str):
    abs_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(mod_name, abs_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


# Ensure transitive pure utils are loadable even when LakshmanMusic is stubbed in unittest discover
_load_module("LakshmanMusic.utils.loading_bar", "LakshmanMusic/utils/loading_bar.py")
_load_module("LakshmanMusic.utils.wrapped_card", "LakshmanMusic/utils/wrapped_card.py")

_unban_mod = _load_module("phase2_assistant_unban", "LakshmanMusic/utils/assistant_unban.py")
_quiz_mod = _load_module("phase2_music_quiz", "LakshmanMusic/utils/music_quiz.py")

bot_has_ban_rights = _unban_mod.bot_has_ban_rights
try_auto_unban_assistant = _unban_mod.try_auto_unban_assistant
inspect_and_auto_unban_for_join = _unban_mod.inspect_and_auto_unban_for_join

QUIZ_POINTS_PER_CORRECT = _quiz_mod.QUIZ_POINTS_PER_CORRECT
QUIZ_SONG_BANK = _quiz_mod.QUIZ_SONG_BANK
ActiveQuizStore = _quiz_mod.ActiveQuizStore
due_quiz_slot_key = _quiz_mod.due_quiz_slot_key
format_quiz_card_html = _quiz_mod.format_quiz_card_html
format_quiz_leaderboard_caption_html = _quiz_mod.format_quiz_leaderboard_caption_html
format_quiz_popup_result = _quiz_mod.format_quiz_popup_result
generate_quiz_question = _quiz_mod.generate_quiz_question
render_quiz_leaderboard_png = _quiz_mod.render_quiz_leaderboard_png
shift_quiz_slot = _quiz_mod.shift_quiz_slot
should_send_weekly_quiz_board = _quiz_mod.should_send_weekly_quiz_board


def _sample_dp_png_bytes(rgb=(244, 114, 182)) -> bytes:
    img = Image.new("RGB", (256, 256), rgb)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestSmartAssistantAutoUnban(unittest.TestCase):
    def test_bot_has_ban_rights_checks_privileges(self):
        admin_with_ban = SimpleNamespace(
            status="ADMINISTRATOR",
            privileges=SimpleNamespace(can_restrict_members=True),
        )
        admin_without_ban = SimpleNamespace(
            status="ADMINISTRATOR",
            privileges=SimpleNamespace(can_restrict_members=False),
        )
        normal_member = SimpleNamespace(status="MEMBER", privileges=None)
        owner = SimpleNamespace(status="OWNER", privileges=None)

        self.assertTrue(bot_has_ban_rights(admin_with_ban))
        self.assertTrue(bot_has_ban_rights(owner))
        self.assertFalse(bot_has_ban_rights(admin_without_ban))
        self.assertFalse(bot_has_ban_rights(normal_member))
        self.assertFalse(bot_has_ban_rights(None))

    def test_try_auto_unban_assistant_respects_ban_rights(self):
        unbanned_calls = []

        class FakeBot:
            def __init__(self, can_ban: bool):
                self.can_ban = can_ban

            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(
                    status="ADMINISTRATOR",
                    privileges=SimpleNamespace(can_restrict_members=self.can_ban),
                )

            async def unban_chat_member(self, chat_id, user_id):
                unbanned_calls.append((chat_id, user_id))

        ok_with_rights = asyncio.run(try_auto_unban_assistant(FakeBot(True), -100123, 999))
        self.assertTrue(ok_with_rights)
        self.assertEqual(unbanned_calls, [(-100123, 999)])

        unbanned_calls.clear()
        ok_without_rights = asyncio.run(try_auto_unban_assistant(FakeBot(False), -100123, 999))
        self.assertFalse(ok_without_rights)
        self.assertEqual(unbanned_calls, [])

    def test_inspect_and_auto_unban_returns_banned_no_rights_without_ban_perm(self):
        class FakeBot:
            def __init__(self, can_ban: bool, assistant_status: str = "BANNED"):
                self.can_ban = can_ban
                self.assistant_status = assistant_status
                self.unbanned = []

            async def get_chat_member(self, chat_id, user_id):
                if user_id == "me":
                    return SimpleNamespace(
                        status="ADMINISTRATOR",
                        privileges=SimpleNamespace(can_restrict_members=self.can_ban),
                    )
                return SimpleNamespace(status=self.assistant_status)

            async def unban_chat_member(self, chat_id, user_id):
                self.unbanned.append((chat_id, user_id))

            async def get_chat(self, chat_id):
                return SimpleNamespace(username="testgroup")

        class FakeUserbot:
            id = 999
            username = "test_assistant"
            joined = []

            async def join_chat(self, link):
                self.joined.append(link)

            async def resolve_peer(self, chat_id):
                pass

        # Assistant banned + bot has NO ban rights -> must return 'banned_no_rights'
        status_no_rights = asyncio.run(
            inspect_and_auto_unban_for_join(FakeBot(False, "BANNED"), FakeUserbot(), -100123)
        )
        self.assertEqual(status_no_rights, "banned_no_rights")

        # Assistant banned + bot HAS ban rights -> must silently unban & return 'unbanned'
        bot_ok = FakeBot(True, "BANNED")
        ub = FakeUserbot()
        status_unbanned = asyncio.run(inspect_and_auto_unban_for_join(bot_ok, ub, -100123))
        self.assertEqual(status_unbanned, "unbanned")
        self.assertEqual(bot_ok.unbanned, [(-100123, 999)])

        # Assistant is normal member -> 'ok'
        status_ok = asyncio.run(
            inspect_and_auto_unban_for_join(FakeBot(False, "MEMBER"), FakeUserbot(), -100123)
        )
        self.assertEqual(status_ok, "ok")

    def test_play_decorator_and_call_wired_for_auto_unban(self):
        play_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "decorators", "play.py")
        call_path = os.path.join(BOT_ROOT, "LakshmanMusic", "core", "call.py")
        with open(play_path, "r", encoding="utf-8") as fh:
            play_src = fh.read()
        with open(call_path, "r", encoding="utf-8") as fh:
            call_src = fh.read()
        self.assertIn("try_auto_unban_assistant", play_src)
        self.assertIn("raise UserNotParticipant", play_src)
        self.assertIn("inspect_and_auto_unban_for_join", call_src)
        self.assertIn("banned_no_rights", call_src)
        self.assertIn('_["call_2"]', call_src)


class TestGroupMusicQuizAndLeaderboard(unittest.TestCase):
    def test_question_generation_all_three_modes(self):
        self.assertGreaterEqual(len(QUIZ_SONG_BANK), 30)
        rng = random.Random(42)
        for qtype in ("song_name", "singer", "movie"):
            q = generate_quiz_question(rng=rng, question_type=qtype)
            self.assertEqual(q["question_type"], qtype)
            self.assertEqual(len(q["options"]), 4)
            self.assertEqual(len(set(q["options"])), 4)
            self.assertEqual(q["options"][q["correct_idx"]], q["correct_answer"])
            self.assertEqual(q["points"], QUIZ_POINTS_PER_CORRECT)

            card_html = format_quiz_card_html(q, slot_label="03:00 PM IST")
            self.assertTrue(card_html.startswith("<blockquote>"))
            self.assertIn("A)", card_html)
            self.assertIn("D)", card_html)

    def test_single_attempt_and_private_popup_scoring(self):
        store = ActiveQuizStore(ttl_seconds=3600)
        q = generate_quiz_question(rng=random.Random(7), question_type="song_name")
        rid = store.create_round(-10088, q, now_ts=1000.0)

        # User 1 answers correctly -> +2 points
        r1 = store.submit_answer(rid, 501, q["correct_idx"], now_ts=1005.0)
        self.assertEqual(r1["status"], "accepted")
        self.assertTrue(r1["is_correct"])
        self.assertEqual(r1["points"], 2)

        # User 1 tries again -> blocked as already_answered
        r1_dup = store.submit_answer(rid, 501, q["correct_idx"], now_ts=1010.0)
        self.assertEqual(r1_dup["status"], "already_answered")

        # User 2 answers wrongly -> 0 points
        wrong_idx = (q["correct_idx"] + 1) % 4
        r2 = store.submit_answer(rid, 502, wrong_idx, now_ts=1012.0)
        self.assertEqual(r2["status"], "accepted")
        self.assertFalse(r2["is_correct"])
        self.assertEqual(r2["points"], 0)

        # Verify popup texts
        pop_ok = format_quiz_popup_result(is_correct=True, total_points=14, correct_count=7)
        self.assertIn("+2 Points", pop_ok)
        self.assertIn("14", pop_ok)
        pop_wrong = format_quiz_popup_result(is_correct=False, total_points=10, correct_count=5)
        self.assertIn("Wrong", pop_wrong)
        pop_dup = format_quiz_popup_result(already_answered=True, total_points=14, correct_count=7)
        self.assertIn("already answered", pop_dup.lower())

    def test_four_slot_ist_and_weekly_leaderboard_schedulers(self):
        # 2026-12-06 is Sunday. 15:05 IST = 09:35 UTC.
        utc_dt = datetime.datetime(2026, 12, 6, 9, 35, tzinfo=datetime.timezone.utc)
        sched = {
            "enabled": True,
            "daily_slots": ["11:00", "15:00", "19:00", "22:00"],
            "last_sent_slots": {},
            "weekly_enabled": True,
            "weekly_weekday": 6,  # Sunday
            "weekly_hour_ist": 15,
            "weekly_minute_ist": 0,
            "last_sent_week": "",
        }
        due = due_quiz_slot_key(sched, utc_dt)
        self.assertIsNotNone(due)
        slot_key, hhmm = due
        self.assertEqual(hhmm, "15:00")

        # Marking it sent prevents duplicate send
        sched["last_sent_slots"][slot_key] = True
        self.assertIsNone(due_quiz_slot_key(sched, utc_dt))

        # Weekly leaderboard triggers on Sunday >= 15:00 IST
        self.assertTrue(should_send_weekly_quiz_board(sched, utc_dt))
        self.assertEqual(shift_quiz_slot("22:00", 30), "22:30")

    def test_quiz_leaderboard_hd_png_and_tagged_caption(self):
        leaders = [
            {"user_id": 11, "name": "Rohan", "points": 24, "correct_count": 12, "attempts": 14},
            {"user_id": 22, "name": "Priya", "points": 18, "correct_count": 9, "attempts": 11},
        ]
        summary = {"unique_players": 2, "total_correct": 21, "total_points": 42, "total_answers": 25}
        if HAS_PIL:
            png = render_quiz_leaderboard_png("Vibe Club", leaders, summary, period_label="Last 7 Days")
            self.assertTrue(png.startswith(b"\x89PNG"))
            im = Image.open(io.BytesIO(png))
            self.assertEqual(im.size, (1280, 760))

        cap = format_quiz_leaderboard_caption_html("Vibe Club", leaders, summary, auto_post=True)
        self.assertIn("tg://user?id=11", cap)
        self.assertIn("24 pts", cap)

    def test_owner_panel_removed_and_main_wired_for_quiz(self):
        panel_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "bot", "owner_vc_panel.py")
        main_path = os.path.join(BOT_ROOT, "LakshmanMusic", "__main__.py")
        quiz_plugin = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "tools", "music_quiz.py")
        self.assertFalse(os.path.exists(panel_path))
        with open(main_path, "r", encoding="utf-8") as fh:
            m_src = fh.read()
        with open(quiz_plugin, "r", encoding="utf-8") as fh:
            qp_src = fh.read()
        self.assertIn("group_music_quiz_scheduler_loop", m_src)
        self.assertIn("quiz_auto_pin", qp_src)
        self.assertIn("unique_per_group", qp_src)
        self.assertIn("used_keys_this_slot", qp_src)


if __name__ == "__main__":
    unittest.main()
