import importlib.util
import pathlib
import sys
import unittest

BOT_ROOT = pathlib.Path(__file__).resolve().parents[1]
UTILS_DIR = BOT_ROOT / "LakshmanMusic" / "utils"
PLUGIN_FILE = BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "vc_joining_card.py"
CALL_FILE = BOT_ROOT / "LakshmanMusic" / "core" / "call.py"
DB_FILE = UTILS_DIR / "database.py"
GUIDE_FILE = UTILS_DIR / "user_guide.py"


def _load_mod(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# Ensure font helper is loadable under package name
_load_mod("LakshmanMusic.utils.font", UTILS_DIR / "font.py")
vc_join = _load_mod("LakshmanMusic.utils.vc_joining_card", UTILS_DIR / "vc_joining_card.py")
user_guide = _load_mod("LakshmanMusic.utils.user_guide_vcjoin_test", GUIDE_FILE)


class TestVcJoiningCardFormattingAndLinks(unittest.TestCase):
    def test_build_join_vc_url_variants(self):
        # 1. Real MTProto ExportGroupCallInvite URL wins over everything (works for public & private!)
        self.assertEqual(
            vc_join.build_join_vc_url(
                -1002395523584,
                username="@SigmaSyndicate",
                invite_link="https://t.me/+Fallback",
                vc_invite_link="https://t.me/+PrivateHash?videochat=abc123",
            ),
            "https://t.me/+PrivateHash?videochat=abc123",
        )
        # 2. Public group -> https://t.me/<username>?videochat
        self.assertEqual(
            vc_join.build_join_vc_url(-1001234567890, username="@SigmaSyndicate"),
            "https://t.me/SigmaSyndicate?videochat",
        )
        # 3. Private supergroup without exported VC link -> never emit broken t.me/c/?videochat
        self.assertEqual(
            vc_join.build_join_vc_url(-1002395523584, username="", invite_link=""),
            "",
        )
        # 4. Private group with real invite_link fallback
        self.assertEqual(
            vc_join.build_join_vc_url(
                -1002395523584, username="", invite_link="https://t.me/+Abc123"
            ),
            "https://t.me/+Abc123",
        )

    def test_build_add_me_url(self):
        self.assertEqual(
            vc_join.build_add_me_url("@OndineMusicBot"),
            "https://t.me/OndineMusicBot?startgroup=true",
        )
        self.assertEqual(vc_join.build_add_me_url(""), "")

    def test_format_vc_joining_card_escapes_html_and_uses_blockquote(self):
        card = vc_join.format_vc_joining_card(
            '<a href="tg://user?id=42"><b>Shadow</b></a>',
            "Sigma <Syndicate> & Co",
        )
        self.assertTrue(card.startswith("<blockquote>"))
        self.assertTrue(card.endswith("</blockquote>"))
        self.assertIn("🎙", card)
        self.assertIn("👤", card)
        self.assertIn("👥", card)
        self.assertIn('tg://user?id=42', card)
        self.assertIn("Sigma &lt;Syndicate&gt; &amp; Co", card)

    def test_format_joining_card_toggle_box_and_arg_parser(self):
        status_on = vc_join.format_joining_card_toggle_box(True, updated=False)
        self.assertTrue(status_on.startswith("<blockquote>"))
        self.assertIn("/joiningcard on", status_on)
        self.assertIn("/joiningcard off", status_on)

        upd_off = vc_join.format_joining_card_toggle_box(False, updated=True)
        self.assertIn("🔕", upd_off)

        self.assertIs(vc_join.parse_toggle_arg("ON"), True)
        self.assertIs(vc_join.parse_toggle_arg("enable"), True)
        self.assertIs(vc_join.parse_toggle_arg("off"), False)
        self.assertIs(vc_join.parse_toggle_arg("disable"), False)
        self.assertIsNone(vc_join.parse_toggle_arg("maybe"))
        self.assertIsNone(vc_join.parse_toggle_arg(""))

    def test_participant_action_helpers_handle_compound_flags_and_left(self):
        self.assertTrue(vc_join.is_join_participant_action("JOINED"))
        self.assertTrue(vc_join.is_join_participant_action("Action.JOINED"))
        self.assertTrue(vc_join.is_join_participant_action("Action.JOINED|UPDATED"))
        self.assertTrue(vc_join.is_join_participant_action("Action.JOINED|MUTED"))
        self.assertFalse(vc_join.is_join_participant_action("UPDATED"))
        self.assertFalse(vc_join.is_join_participant_action("Action.LEFT"))
        self.assertFalse(vc_join.is_join_participant_action(""))

        self.assertTrue(vc_join.is_left_participant_action("Action.LEFT"))
        self.assertTrue(vc_join.is_left_participant_action("Action.LEFT|UPDATED"))
        self.assertTrue(vc_join.is_left_participant_action("", left_flag=True))
        self.assertFalse(vc_join.is_left_participant_action("Action.JOINED"))
        self.assertFalse(vc_join.is_left_participant_action("Action.UPDATED"))


class TestVcJoiningCardTracker(unittest.TestCase):
    def test_presence_dedup_seed_leave_cooldown_and_clear(self):
        self.assertEqual(vc_join.DEFAULT_REJOIN_COOLDOWN_SECONDS, 3.0)
        tracker = vc_join.VcJoiningCardTracker(cooldown_seconds=3.0)
        chat_id = -1001122334455

        # Existing listeners seeded when bot joins VC must NOT be announced
        tracker.seed_present(chat_id, [101, 102], now=100.0)
        self.assertFalse(tracker.should_announce_join(chat_id, 101, now=101.0))

        # Bot/assistant IDs are skipped
        self.assertFalse(tracker.should_announce_join(chat_id, 999, skip_ids={999}, now=102.0))

        # New user joining -> announced once
        self.assertTrue(tracker.should_announce_join(chat_id, 201, now=105.0))
        # Duplicate/mute/unmute update while still in VC -> suppressed
        self.assertFalse(tracker.should_announce_join(chat_id, 201, now=106.0))

        # Rapid leave & rejoin within 3s cooldown -> suppressed
        tracker.mark_left(chat_id, 201)
        self.assertFalse(tracker.should_announce_join(chat_id, 201, now=107.0))

        # Leave & rejoin after 3s cooldown -> announced again cleanly
        tracker.mark_left(chat_id, 201)
        self.assertTrue(tracker.should_announce_join(chat_id, 201, now=110.0))

        # Clear chat when VC ends -> resets presence & cooldown immediately
        tracker.clear_chat(chat_id)
        self.assertTrue(tracker.should_announce_join(chat_id, 101, now=111.0))
        self.assertTrue(tracker.should_announce_join(chat_id, 201, now=111.0))

    def test_sync_live_participants_for_existing_and_fresh_vcs(self):
        tracker = vc_join.VcJoiningCardTracker(cooldown_seconds=3.0)
        chat_existing = -10077771
        # Uninitialized chat with existing VC -> seeds quietly without spamming current listeners
        self.assertEqual(
            tracker.sync_live_participants(chat_existing, [10, 20], skip_ids={999}, now=10.0),
            [],
        )
        # New member 30 joins (assistant 999 ignored) -> returns [30]
        self.assertEqual(
            tracker.sync_live_participants(chat_existing, [10, 20, 30, 999], skip_ids={999}, now=12.0),
            [30],
        )
        # No change on next poll -> returns []
        self.assertEqual(
            tracker.sync_live_participants(chat_existing, [10, 20, 30], skip_ids={999}, now=14.0),
            [],
        )
        # Member 10 leaves -> removed from present
        self.assertEqual(
            tracker.sync_live_participants(chat_existing, [20, 30], skip_ids={999}, now=16.0),
            [],
        )
        # Member 10 rejoins after cooldown -> announced!
        self.assertEqual(
            tracker.sync_live_participants(chat_existing, [10, 20, 30], skip_ids={999}, now=20.0),
            [10],
        )

        # Fresh VC started after /joiningcard on -> mark_initialized with empty set announces first joiner!
        chat_fresh = -10077772
        tracker.mark_initialized(chat_fresh, now=50.0)
        self.assertEqual(
            tracker.sync_live_participants(chat_fresh, [55], skip_ids={999}, now=52.0),
            [55],
        )


class TestVcJoiningCardWiringAndGuides(unittest.TestCase):
    def test_plugin_call_and_db_wiring(self):
        plugin_src = PLUGIN_FILE.read_text(encoding="utf-8")
        call_src = CALL_FILE.read_text(encoding="utf-8")
        db_src = DB_FILE.read_text(encoding="utf-8")

        self.assertIn('"joiningcard"', plugin_src)
        self.assertIn("🎧 Join VC", plugin_src)
        self.assertIn("➕ Add Me", plugin_src)
        self.assertIn('style="success"', plugin_src)
        self.assertIn('style="primary"', plugin_src)
        self.assertIn("is_vc_joining_card_enabled", plugin_src)
        self.assertEqual(vc_join.AUTO_DELETE_JOINING_CARD_SECONDS, 10.0)
        self.assertIn("ExportGroupCallInvite", plugin_src)
        self.assertIn("prewarm_vc_joining_card", plugin_src)
        self.assertIn("_schedule_joining_card_auto_delete", plugin_src)
        self.assertIn("AUTO_DELETE_JOINING_CARD_SECONDS", plugin_src)
        self.assertIn("vc_joining_card_watcher", plugin_src)
        self.assertIn("prime_user_cache_from_raw_users", plugin_src)

        self.assertIn("UpdateGroupCallParticipants", call_src)
        self.assertIn("is_left_participant_action", call_src)
        self.assertIn("notify_vc_user_joined_card", call_src)
        self.assertIn("notify_vc_user_left_card", call_src)
        self.assertIn("seed_vc_present_participants", call_src)
        self.assertIn("clear_vc_joining_card_state", call_src)
        self.assertIn("prewarm_vc_joining_card", call_src)

        # Verify default is OFF (False) in database.py + startup hydration helper exists
        self.assertIn("async def is_vc_joining_card_enabled", db_src)
        self.assertIn("async def get_vc_joining_card_enabled_chats", db_src)
        self.assertIn("vcjoiningcard_cache[cid] = False", db_src)
        self.assertIn("default: off", vc_join.format_joining_card_toggle_box(False, updated=False).lower().translate(str.maketrans("ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ", "abcdefghijklmnopqrstuvwxyz")))

    def test_guides_include_joining_card_with_role_filtering(self):
        normal_txt = user_guide.build_user_guide_text("Ondine", "OndineBot", role="user").lower()
        sudo_txt = user_guide.build_user_guide_text("Ondine", "OndineBot", role="sudo").lower()
        owner_txt = user_guide.build_user_guide_text("Ondine", "OndineBot", role="owner").lower()

        self.assertIn("voice chat joining cards", normal_txt)
        self.assertNotIn("/joiningcard", normal_txt)

        self.assertIn("/joiningcard [on | off]", sudo_txt)
        self.assertIn("/joiningcard [on | off]", owner_txt)

        owner_pdf = user_guide.build_user_guide_pdf("Ondine", "OndineBot", role="owner")
        self.assertIn(b"/joiningcard", owner_pdf.lower())


if __name__ == "__main__":
    unittest.main()
