"""Unit tests for LakshmanMusic.utils.vc_invite_tracker."""

import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

_UTILS_DIR = Path(__file__).resolve().parents[1] / "LakshmanMusic" / "utils"


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


# Register lightweight namespace packages so importing vc_invite_tracker does not trigger Pyrogram init
for _pkg in ("LakshmanMusic", "LakshmanMusic.utils"):
    if _pkg not in sys.modules:
        _m = ModuleType(_pkg)
        _m.__path__ = []  # type: ignore[attr-defined]
        sys.modules[_pkg] = _m

_load_module("LakshmanMusic.utils.font", _UTILS_DIR / "font.py")
_tracker_mod = _load_module(
    "LakshmanMusic.utils.vc_invite_tracker", _UTILS_DIR / "vc_invite_tracker.py"
)

VcInviteTracker = _tracker_mod.VcInviteTracker
format_invite_toggle_box = _tracker_mod.format_invite_toggle_box
format_user_mention = _tracker_mod.format_user_mention
format_vc_invite_box = _tracker_mod.format_vc_invite_box


class TestVcInviteFormatting(unittest.TestCase):
    def test_format_user_mention_escapes_html_injection(self):
        user = SimpleNamespace(
            id=12345,
            first_name='<b>Alex</b> & "Friends"',
            last_name="<script>x</script>",
            username="alex",
        )
        rendered = format_user_mention(user)
        self.assertIn('href="tg://user?id=12345"', rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;b&gt;Alex&lt;/b&gt; &amp; &quot;Friends&quot;", rendered)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", rendered)

    def test_format_user_mention_handles_sender_chat_and_none(self):
        chat = SimpleNamespace(id=-100999888, title="Chill <Group>")
        chat_rendered = format_user_mention(chat)
        self.assertNotIn("tg://user?id=", chat_rendered)
        self.assertEqual(chat_rendered, "<b>Chill &lt;Group&gt;</b>")

        none_rendered = format_user_mention(None)
        self.assertTrue(none_rendered.startswith("<b>"))
        self.assertTrue(none_rendered.endswith("</b>"))

    def test_format_vc_invite_box_wraps_in_blockquote(self):
        inviter = '<a href="tg://user?id=1"><b>Rohan</b></a>'
        target1 = '<a href="tg://user?id=2"><b>Priya</b></a>'
        target2 = '<a href="tg://user?id=3"><b>Aman</b></a>'

        single = format_vc_invite_box(inviter, [target1])
        self.assertTrue(single.startswith("<blockquote>"))
        self.assertTrue(single.endswith("</blockquote>"))
        self.assertIn(inviter, single)
        self.assertIn(target1, single)

        double = format_vc_invite_box(inviter, [target1, target2])
        self.assertIn(f"{target1} &amp; {target2}", double)

    def test_format_invite_toggle_box_variants(self):
        status_on = format_invite_toggle_box(True, updated=False)
        self.assertTrue(status_on.startswith("<blockquote>"))
        self.assertIn("/invite on", status_on)
        self.assertIn("/invite off", status_on)

        updated_off = format_invite_toggle_box(False, updated=True)
        self.assertTrue(updated_off.startswith("<blockquote>"))
        self.assertTrue(updated_off.endswith("</blockquote>"))
        self.assertIn("🔕", updated_off)


class TestVcInviteTracker(unittest.TestCase):
    def test_single_user_invite_deleted_when_joined(self):
        tracker = VcInviteTracker(ttl_seconds=600)
        obsolete, edits = tracker.register_invite(
            chat_id=-1001,
            message_id=501,
            inviter_html="<b>Host</b>",
            invited_users={42: "<b>Guest</b>"},
            now=100.0,
        )
        self.assertEqual(obsolete, [])
        self.assertEqual(edits, [])
        self.assertTrue(tracker.has_pending(-1001))

        # Unrelated user joins -> box remains
        to_delete, to_edit = tracker.reconcile_joined(-1001, [999], now=105.0)
        self.assertEqual(to_delete, [])
        self.assertEqual(to_edit, [])
        self.assertTrue(tracker.has_pending(-1001))

        # Invited user joins -> box auto-deleted
        to_delete, to_edit = tracker.reconcile_joined(-1001, [42], now=110.0)
        self.assertEqual(to_delete, [501])
        self.assertEqual(to_edit, [])
        self.assertFalse(tracker.has_pending(-1001))
        self.assertEqual(tracker.active_chat_ids(now=110.0), [])

    def test_multi_user_invite_edits_then_deletes(self):
        tracker = VcInviteTracker(ttl_seconds=600)
        tracker.register_invite(
            chat_id=-1002,
            message_id=601,
            inviter_html="<b>Host</b>",
            invited_users={10: "<b>UserA</b>", 20: "<b>UserB</b>"},
            now=200.0,
        )

        # UserA joins first -> edit box to show only UserB
        to_delete, to_edit = tracker.reconcile_joined(-1002, [10], now=210.0)
        self.assertEqual(to_delete, [])
        self.assertEqual(len(to_edit), 1)
        self.assertEqual(to_edit[0].message_id, 601)
        self.assertNotIn("UserA", to_edit[0].render_text())
        self.assertIn("UserB", to_edit[0].render_text())

        # UserB joins next -> delete box completely
        to_delete, to_edit = tracker.reconcile_joined(-1002, [20], now=220.0)
        self.assertEqual(to_delete, [601])
        self.assertEqual(to_edit, [])
        self.assertFalse(tracker.has_pending(-1002))

    def test_duplicate_reinvite_replaces_older_box(self):
        tracker = VcInviteTracker(ttl_seconds=600)
        tracker.register_invite(
            chat_id=-1003,
            message_id=701,
            inviter_html="<b>Host1</b>",
            invited_users={55: "<b>Target</b>"},
            now=300.0,
        )
        obsolete, edits = tracker.register_invite(
            chat_id=-1003,
            message_id=702,
            inviter_html="<b>Host2</b>",
            invited_users={55: "<b>Target</b>"},
            now=305.0,
        )
        self.assertEqual(obsolete, [701])
        self.assertEqual(edits, [])

        to_delete, _ = tracker.reconcile_joined(-1003, [55], now=310.0)
        self.assertEqual(to_delete, [702])

    def test_clear_chat_returns_all_pending_message_ids(self):
        tracker = VcInviteTracker(ttl_seconds=600)
        tracker.register_invite(-1004, 801, "<b>A</b>", {1: "<b>X</b>"}, now=10.0)
        tracker.register_invite(-1004, 802, "<b>B</b>", {2: "<b>Y</b>"}, now=11.0)
        removed = sorted(tracker.clear_chat(-1004))
        self.assertEqual(removed, [801, 802])
        self.assertFalse(tracker.has_pending(-1004))

    def test_ttl_pruning_and_max_capacity(self):
        tracker = VcInviteTracker(ttl_seconds=60, max_entries=2)
        tracker.register_invite(-1005, 901, "<b>A</b>", {1: "<b>U1</b>"}, now=0.0)
        tracker.register_invite(-1005, 902, "<b>A</b>", {2: "<b>U2</b>"}, now=10.0)
        tracker.register_invite(-1005, 903, "<b>A</b>", {3: "<b>U3</b>"}, now=20.0)

        # Max capacity 2 evicted message 901; only 902 and 903 remain
        to_delete, _ = tracker.reconcile_joined(-1005, [1], now=25.0)
        self.assertEqual(to_delete, [])

        # Advance past TTL for 902 (created at 10.0 -> expired at 71.0)
        pruned = tracker.prune_expired(now=71.0)
        self.assertEqual(pruned, 1)
        to_delete, _ = tracker.reconcile_joined(-1005, [3], now=75.0)
        self.assertEqual(to_delete, [903])

    def test_invite_card_fast_dispatch_and_no_timed_auto_delete(self):
        self.assertFalse(hasattr(_tracker_mod, "AUTO_DELETE_INVITE_SECONDS"))
        tracker = VcInviteTracker(ttl_seconds=600)
        tracker.register_invite(-1006, 1001, "<b>Host</b>", {77: "<b>Guest</b>"}, now=5.0)
        self.assertTrue(tracker.remove_message(-1006, 1001))
        self.assertFalse(tracker.remove_message(-1006, 1001))
        self.assertFalse(tracker.has_pending(-1006))

        plugin_src = (
            Path(__file__).resolve().parents[1]
            / "LakshmanMusic"
            / "plugins"
            / "misc"
            / "vc_invite.py"
        ).read_text(encoding="utf-8")
        self.assertIn("INVITE_GROUP = -1", plugin_src)
        self.assertIn("POLL_INTERVAL_SECONDS = 1.5", plugin_src)
        self.assertNotIn("_schedule_invite_auto_delete", plugin_src)


if __name__ == "__main__":
    unittest.main()
