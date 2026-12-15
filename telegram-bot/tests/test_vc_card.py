"""Unit tests for VC Start/End Summary Cards (`/vccard`) and Live Listeners helpers."""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

BOT_ROOT = Path(__file__).resolve().parents[1]
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, BOT_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Load pure utility modules directly without triggering Pyrogram/Mongo boot in LakshmanMusic/__init__.py
if "LakshmanMusic" not in sys.modules:
    pkg = types.ModuleType("LakshmanMusic")
    pkg.__path__ = [str(BOT_ROOT / "LakshmanMusic")]
    sys.modules["LakshmanMusic"] = pkg
if "LakshmanMusic.utils" not in sys.modules:
    upkg = types.ModuleType("LakshmanMusic.utils")
    upkg.__path__ = [str(BOT_ROOT / "LakshmanMusic" / "utils")]
    sys.modules["LakshmanMusic.utils"] = upkg

font_mod = _load_module("LakshmanMusic.utils.font", "LakshmanMusic/utils/font.py")
sys.modules["LakshmanMusic.utils.font"] = font_mod

vc_card = _load_module("LakshmanMusic.utils.vc_card", "LakshmanMusic/utils/vc_card.py")
vc_listeners = _load_module("LakshmanMusic.utils.vc_listeners", "LakshmanMusic/utils/vc_listeners.py")


class VcCardTests(unittest.TestCase):
    def test_session_tracker_counts_songs_and_prefers_telegram_duration(self):
        tracker = vc_card.VcSessionSummaryTracker()
        tracker.start_session(-1001234, started_at=100.0)
        self.assertEqual(tracker.record_song(-1001234), 1)
        self.assertEqual(tracker.record_song(-1001234), 2)
        self.assertEqual(tracker.record_song(-1001234), 3)
        self.assertEqual(tracker.get_songs_played(-1001234), 3)

        dur, songs = tracker.end_session(-1001234, telegram_duration=742, ended_at=500.0)
        self.assertEqual(dur, 742)
        self.assertEqual(songs, 3)
        # Cleared after ending
        self.assertEqual(tracker.get_songs_played(-1001234), 0)

    def test_session_tracker_falls_back_to_elapsed_time(self):
        tracker = vc_card.VcSessionSummaryTracker()
        tracker.start_session(-1009999, started_at=50.0)
        tracker.record_song(-1009999)
        dur, songs = tracker.end_session(-1009999, telegram_duration=None, ended_at=185.0)
        self.assertEqual(dur, 135)
        self.assertEqual(songs, 1)

    def test_format_vc_duration(self):
        self.assertEqual(vc_card.format_vc_duration(0), "0s")
        self.assertEqual(vc_card.format_vc_duration(45), "45s")
        self.assertEqual(vc_card.format_vc_duration(125), "2m 05s")
        self.assertEqual(vc_card.format_vc_duration(3665), "1h 01m 05s")

    def test_vc_started_and_ended_cards_are_valid_html_and_escape_group(self):
        start_html = vc_card.format_vc_started_card("Night <Squad> & Co", starter_mention_html="<b>Alex</b>")
        self.assertTrue(start_html.startswith("<blockquote>"))
        self.assertTrue(start_html.endswith("</blockquote>"))
        self.assertIn("Night &lt;Squad&gt; &amp; Co", start_html)
        self.assertIn("<b>Alex</b>", start_html)
        self.assertIn("👤", start_html)

        # Even without explicit mention, Started By and Ended By rows still render cleanly
        start_fallback = vc_card.format_vc_started_card("Chill Club")
        self.assertIn("👤", start_fallback)

        end_html = vc_card.format_vc_ended_card(
            "Night <Squad>",
            duration_sec=3661,
            songs_played=9,
            ender_mention_html="<b>Sam</b>",
            starter_mention_html="<b>Alex</b>",
        )
        self.assertIn("1h 01m 01s", end_html)
        self.assertIn("<code>9</code>", end_html)
        self.assertIn("Night &lt;Squad&gt;", end_html)
        self.assertIn("<b>Alex</b>", end_html)
        self.assertIn("<b>Sam</b>", end_html)

        end_fallback = vc_card.format_vc_ended_card("Chill Club", duration_sec=60, songs_played=1)
        self.assertIn("👤", end_fallback)

    def test_resolve_vc_actor_mention_handles_user_anon_admin_channel_and_none(self):
        user_obj = SimpleNamespace(id=12345, first_name="Rohan", last_name="<DJ>", username="rohan")
        user_mention = vc_card.resolve_vc_actor_mention(from_user=user_obj, chat_id=-100999)
        self.assertEqual(user_mention, '<a href="tg://user?id=12345">Rohan &lt;DJ&gt;</a>')

        # Anonymous admin (sender_chat.id == chat.id)
        anon_chat = SimpleNamespace(id=-100999, title="My Group", username=None)
        anon_mention = vc_card.resolve_vc_actor_mention(sender_chat=anon_chat, chat_id=-100999)
        self.assertIn("ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ", anon_mention)

        # Linked channel actor (sender_chat.id != chat.id)
        channel_obj = SimpleNamespace(id=-100888, title="Music Channel", username="musicchan")
        ch_mention = vc_card.resolve_vc_actor_mention(sender_chat=channel_obj, chat_id=-100999)
        self.assertEqual(ch_mention, '<a href="https://t.me/musicchan">Music Channel</a>')

        # Neither from_user nor sender_chat provided by Telegram
        fallback = vc_card.resolve_vc_actor_mention(chat_id=-100999)
        self.assertIn("ɢʀᴏᴜᴘ ᴀᴅᴍɪɴ", fallback)

    def test_vc_card_plugin_auto_deletes_in_10_seconds_and_tracks_starter(self):
        self.assertEqual(vc_card.AUTO_DELETE_VC_CARD_SECONDS, 10.0)
        tracker = vc_card.VcSessionSummaryTracker()
        tracker.start_session(-100555, started_at=10.0, starter_mention_html="<b>Rohan</b>")
        self.assertEqual(tracker.get_session_starter(-100555), "<b>Rohan</b>")
        tracker.end_session(-100555, telegram_duration=45)
        self.assertIsNone(tracker.get_session_starter(-100555))

        plugin_src = (BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "vc_card.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("_schedule_vc_card_auto_delete", plugin_src)
        self.assertIn("resolve_vc_actor_mention", plugin_src)
        self.assertIn("_lookup_vc_actor_from_admin_log", plugin_src)
        self.assertGreaterEqual(plugin_src.count("_schedule_vc_card_auto_delete(cid, sent.id)"), 2)

    def test_extract_actor_from_admin_log(self):
        class ChannelAdminLogEventActionStartGroupCall:
            pass

        class ChannelAdminLogEventActionDiscardGroupCall:
            pass

        u1 = SimpleNamespace(id=1001, first_name="Aarav", last_name="", username="aarav")
        u2 = SimpleNamespace(id=1002, first_name="Priya", last_name="", username="priya")
        log_res = SimpleNamespace(
            users=[u1, u2],
            events=[
                SimpleNamespace(
                    action=ChannelAdminLogEventActionDiscardGroupCall(),
                    user_id=1002,
                    date=1700000100,
                ),
                SimpleNamespace(
                    action=ChannelAdminLogEventActionStartGroupCall(),
                    user_id=1001,
                    date=1700000090,
                ),
                SimpleNamespace(
                    action=ChannelAdminLogEventActionStartGroupCall(),
                    user_id=1002,
                    date=1699990000,  # stale
                ),
            ],
        )

        starter = vc_card.extract_actor_from_admin_log(log_res, is_end=False, now_unix=1700000102)
        self.assertIs(starter, u1)
        ender = vc_card.extract_actor_from_admin_log(log_res, is_end=True, now_unix=1700000102)
        self.assertIs(ender, u2)
        stale = vc_card.extract_actor_from_admin_log(log_res, is_end=False, now_unix=1700000500)
        self.assertIsNone(stale)

    def test_toggle_box_mentions_default_off_and_commands(self):
        off_box = vc_card.format_vccard_toggle_box(False)
        on_box = vc_card.format_vccard_toggle_box(True, updated=True)
        self.assertIn("/vccard on", off_box)
        self.assertIn("/vccard off", off_box)
        self.assertIn("🔕", off_box)
        self.assertIn("✅", on_box)

    def test_database_vccard_default_is_off_in_source(self):
        db_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "database.py").read_text(encoding="utf-8")
        self.assertIn("async def is_vc_card_enabled", db_src)
        idx = db_src.index("async def is_vc_card_enabled")
        fn_body = db_src[idx : idx + 450]
        self.assertIn("if not doc:", fn_body)
        self.assertIn("return False", fn_body)
        self.assertIn('doc.get("enabled", False)', fn_body)


class VcListenersTests(unittest.TestCase):
    def test_count_human_participants_excludes_bots_assistants_and_left(self):
        participants = [
            SimpleNamespace(user_id=101, left=False),
            SimpleNamespace(user_id=102, left=False),
            SimpleNamespace(user_id=102, left=False),  # duplicate
            SimpleNamespace(user_id=103, left=True),   # left VC
            SimpleNamespace(user_id=999, left=False),  # assistant
            SimpleNamespace(user_id=888, left=False),  # bot
            SimpleNamespace(peer=SimpleNamespace(user_id=104), left=False),
        ]
        count = vc_listeners.count_human_participants(participants, skip_ids={888, 999})
        self.assertEqual(count, 3)

    def test_apply_listeners_line_inserts_updates_and_removes_cleanly(self):
        base = "🎧 <b>Now Playing</b>\n🎵 Kesariya"
        with_two = vc_listeners.apply_listeners_line_to_caption(base, 2)
        self.assertIn("<code>2</code>", with_two)
        self.assertEqual(with_two.count("Lɪsᴛᴇɴᴇʀs"), 1)

        updated = vc_listeners.apply_listeners_line_to_caption(with_two, 7)
        self.assertIn("<code>7</code>", updated)
        self.assertNotIn("<code>2</code>", updated)
        self.assertEqual(updated.count("Lɪsᴛᴇɴᴇʀs"), 1)

        cleared = vc_listeners.apply_listeners_line_to_caption(updated, 0)
        self.assertEqual(cleared, base)


if __name__ == "__main__":
    unittest.main()
