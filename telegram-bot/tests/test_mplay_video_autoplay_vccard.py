import importlib.util
from pathlib import Path
import sys
import types
import unittest

_BOT_ROOT = Path(__file__).resolve().parents[1]
_UTILS_DIR = _BOT_ROOT / "LakshmanMusic" / "utils"

if str(_BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOT_ROOT))


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_mplay_guard = _load_module("LakshmanMusic.utils.mplay_guard", _UTILS_DIR / "mplay_guard.py")
_vc_card = _load_module("LakshmanMusic.utils.vc_card", _UTILS_DIR / "vc_card.py")
_font = _load_module("LakshmanMusic.utils.font", _UTILS_DIR / "font.py")


class _FakePrivileges:
    def __init__(self, can_change_info=False, can_manage_video_chats=False, is_anonymous=False):
        self.can_change_info = can_change_info
        self.can_manage_video_chats = can_manage_video_chats
        self.is_anonymous = is_anonymous


class _FakeStatus:
    def __init__(self, name: str):
        self.name = name


class _FakeUser:
    def __init__(self, uid, first_name="Alex", username=None):
        self.id = uid
        self.first_name = first_name
        self.username = username


class _FakeChat:
    def __init__(self, cid, title="Music Lounge"):
        self.id = cid
        self.title = title


class MplayGuardTests(unittest.TestCase):
    def test_can_change_info_permission_strict_check(self):
        check = _mplay_guard.member_has_change_info_right
        # Owner / Creator always allowed
        self.assertTrue(check(_FakeStatus("OWNER"), _FakePrivileges(can_change_info=False)))
        self.assertTrue(check("creator", None))
        # Admin WITH can_change_info allowed
        self.assertTrue(
            check(_FakeStatus("ADMINISTRATOR"), _FakePrivileges(can_change_info=True))
        )
        # Admin WITHOUT can_change_info DENIED (even with manage_video_chats!)
        self.assertFalse(
            check(
                _FakeStatus("ADMINISTRATOR"),
                _FakePrivileges(can_change_info=False, can_manage_video_chats=True),
            )
        )
        # Regular member DENIED
        self.assertFalse(check(_FakeStatus("MEMBER"), None))
        self.assertFalse(check(None, None))

    def test_denied_message_and_quoted_disabled_notice(self):
        denied = _mplay_guard.format_mplay_permission_denied()
        self.assertIn("You don't have CanChangeInfo permission to do this.", denied)
        self.assertIn("<blockquote>", denied)

        actor_html = _mplay_guard.format_mplay_actor_mention(_FakeUser(555111, "Rohan <Admin>"))
        self.assertIn('tg://user?id=555111', actor_html)
        self.assertIn("Rohan &lt;Admin&gt;", actor_html)

        notice = _mplay_guard.format_mplay_disabled_notice(
            {
                "enabled": False,
                "disabled_by_mention": actor_html,
                "disabled_by_name": "Rohan <Admin>",
            }
        )
        self.assertIn("<blockquote>", notice)
        self.assertIn("</blockquote>", notice)
        self.assertIn('tg://user?id=555111', notice)
        self.assertIn("Rohan &lt;Admin&gt;", notice)
        self.assertIn("/mplay on", notice)
        self.assertIn("/mplay off", notice)
        self.assertIn("CanChangeInfo", notice)

    def test_mplay_toggle_box_and_decorator_integration(self):
        box_off = _mplay_guard.format_mplay_toggle_box(
            enabled=False,
            updated=True,
            actor_mention='<a href="tg://user?id=42">Owner</a>',
        )
        self.assertIn("<blockquote>", box_off)
        self.assertIn(_font.small_caps("disabled (off)"), box_off)
        self.assertIn("/mplay on", box_off)
        self.assertIn('tg://user?id=42', box_off)
        self.assertIn(_font.small_caps("vc cards, joining cards & invite cards"), box_off)

        # Verify PlayWrapper & miniapp_bridge both wire get_mplay_status
        play_dec_src = (_BOT_ROOT / "LakshmanMusic" / "utils" / "decorators" / "play.py").read_text("utf-8")
        bridge_src = (_BOT_ROOT / "LakshmanMusic" / "utils" / "miniapp_bridge.py").read_text("utf-8")
        self.assertIn("get_mplay_status", play_dec_src)
        self.assertIn("format_mplay_disabled_notice", play_dec_src)
        self.assertIn("get_mplay_status", bridge_src)
        self.assertIn("format_mplay_disabled_notice", bridge_src)

        # Verify VC Card, Joining Card, and Invite Card are NOT blocked by mplay
        vc_plugin_src = (_BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "vc_card.py").read_text("utf-8")
        self.assertNotIn("get_mplay_status", vc_plugin_src)


class VcCardActorResolutionTests(unittest.TestCase):
    def test_same_chat_sender_does_not_falsely_show_anonymous_admin_when_disabled(self):
        # In Telegram supergroups, video_chat_started/ended messages have from_user=None
        # and sender_chat=Chat(id=chat_id) even for normal non-anonymous admins.
        res_unknown = _vc_card.resolve_vc_actor_mention(
            from_user=None,
            sender_chat=_FakeChat(-100123456, "Lounge"),
            chat_id=-100123456,
            treat_same_chat_as_anonymous=False,
        )
        self.assertEqual(res_unknown, f"<b>{_font.small_caps('group admin')}</b>")
        self.assertNotIn(_font.small_caps("anonymous admin"), res_unknown)

    def test_explicit_anonymous_admin_and_group_anon_bot_id(self):
        expected_anon = f"<b>{_font.small_caps('anonymous admin')}</b>"
        res_anon_flag = _vc_card.resolve_vc_actor_mention(
            from_user=_FakeUser(777, "Hidden Admin"),
            sender_chat=None,
            chat_id=-100123456,
            is_anonymous_actor=True,
            treat_same_chat_as_anonymous=False,
        )
        self.assertEqual(res_anon_flag, expected_anon)

        res_anon_bot = _vc_card.resolve_vc_actor_mention(
            from_user=_FakeUser(1087968824, "Group"),
            sender_chat=None,
            chat_id=-100123456,
            treat_same_chat_as_anonymous=False,
        )
        self.assertEqual(res_anon_bot, expected_anon)

    def test_non_anonymous_resolved_user_shows_real_name(self):
        res_real = _vc_card.resolve_vc_actor_mention(
            from_user=_FakeUser(998877, "Aarav"),
            sender_chat=_FakeChat(-100123456, "Lounge"),
            chat_id=-100123456,
            is_anonymous_actor=False,
            treat_same_chat_as_anonymous=False,
        )
        self.assertIn("tg://user?id=998877", res_real)
        self.assertIn("Aarav", res_real)

    def test_extract_starter_from_group_participants(self):
        extract = _vc_card.extract_starter_from_group_participants

        class _PeerUser:
            def __init__(self, user_id):
                self.user_id = user_id

        class _PeerChannel:
            def __init__(self, channel_id):
                self.channel_id = channel_id

        class _Participant:
            def __init__(self, peer, date=100, just_joined=True):
                self.peer = peer
                self.date = date
                self.just_joined = just_joined

        class _Resp:
            def __init__(self, participants, users):
                self.participants = participants
                self.users = users

        # Case 1: Normal admin joined VC (skips bot/assistant IDs)
        resp_normal = _Resp(
            participants=[
                _Participant(_PeerUser(111), date=100),  # bot/assistant
                _Participant(_PeerUser(222), date=102),  # real admin
            ],
            users=[_FakeUser(111, "Assistant"), _FakeUser(222, "Riya")],
        )
        user_obj, saw_anon = extract(resp_normal, skip_ids={111}, chat_id=-100999888)
        self.assertIsNotNone(user_obj)
        self.assertEqual(user_obj.id, 222)
        self.assertFalse(saw_anon)

        # Case 2: Anonymous admin joined as the group channel peer (-100999888 -> channel_id 999888)
        resp_anon = _Resp(
            participants=[_Participant(_PeerChannel(999888), date=105)],
            users=[],
        )
        user_obj2, saw_anon2 = extract(resp_anon, skip_ids={111}, chat_id=-100999888)
        self.assertIsNone(user_obj2)
        self.assertTrue(saw_anon2)


class VideoAudioAutoplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_autoplay_preserves_video_and_switches_back_to_audio(self):
        fake_db = {}
        download_calls = []
        put_queue_calls = []
        active_video_ops = []

        stub_misc = types.ModuleType("LakshmanMusic.misc")
        stub_misc.db = fake_db

        class _FakeYouTube:
            async def download(self, vid, *_args, **kwargs):
                download_calls.append((vid, bool(kwargs.get("video"))))
                return f"/tmp/{vid}.{'mp4' if kwargs.get('video') else 'm4a'}", True

        stub_core_pkg = types.ModuleType("LakshmanMusic")
        stub_core_pkg.YouTube = _FakeYouTube()

        stub_database = types.ModuleType("LakshmanMusic.utils.database")

        async def _get_autoplay(chat_id):
            return True

        async def _add_vid(chat_id):
            active_video_ops.append(("add", chat_id))

        async def _rm_vid(chat_id):
            active_video_ops.append(("remove", chat_id))

        stub_database.get_autoplay = _get_autoplay
        stub_database.has_played_track = lambda *a, **kw: False
        stub_database.record_played_track = lambda *a, **kw: None
        stub_database.add_active_video_chat = _add_vid
        stub_database.remove_active_video_chat = _rm_vid

        stub_queue = types.ModuleType("LakshmanMusic.utils.stream.queue")

        async def _fake_put_queue(
            chat_id, original_chat_id, file, title, duration, by, vidid, user_id, streamtype
        ):
            entry = {
                "chat_id": original_chat_id,
                "file": file,
                "title": title,
                "dur": duration,
                "by": by,
                "vidid": vidid,
                "user_id": user_id,
                "streamtype": streamtype,
            }
            fake_db.setdefault(chat_id, []).append(entry)
            put_queue_calls.append(entry)

        stub_queue.put_queue = _fake_put_queue

        stub_config = types.ModuleType("config")
        stub_config.autoclean = []

        stub_bridge = types.ModuleType("LakshmanMusic.utils.miniapp_bridge")

        async def _noop_sync(chat_id):
            return None

        stub_bridge.sync_chat_state = _noop_sync

        saved = {}
        stubs = {
            "LakshmanMusic": stub_core_pkg,
            "LakshmanMusic.misc": stub_misc,
            "LakshmanMusic.utils.database": stub_database,
            "LakshmanMusic.utils.stream.queue": stub_queue,
            "LakshmanMusic.utils.miniapp_bridge": stub_bridge,
            "config": stub_config,
        }
        try:
            for k, v in stubs.items():
                saved[k] = sys.modules.get(k)
                sys.modules[k] = v

            mod = _load_module("LakshmanMusic.utils.autoplay_prefetch_test", _UTILS_DIR / "autoplay_prefetch.py")

            async def _fake_pick_candidates(chat_id, vid, title, limit=4, seed_id=None):
                return [
                    {
                        "vidid": "nextVid1234",
                        "title": "Next Auto Song",
                        "duration_min": "03:20",
                        "thumb": "https://img/next.jpg",
                    }
                ]

            mod._pick_autoplay_candidates = _fake_pick_candidates

            # 1. Verify mode resolution & task key separation
            self.assertEqual(mod.resolve_autoplay_stream_mode({"streamtype": "video"}), "video")
            self.assertEqual(mod.resolve_autoplay_stream_mode({"streamtype": "audio"}), "audio")
            self.assertEqual(mod.resolve_autoplay_stream_mode(None), "audio")

            fake_db[101] = [{"vidid": "vidA1234567", "streamtype": "video"}]
            key_video = mod._compute_task_key(101)
            fake_db[101] = [{"vidid": "vidA1234567", "streamtype": "audio"}]
            key_audio = mod._compute_task_key(101)
            self.assertNotEqual(key_video, key_audio)
            self.assertTrue(key_video.endswith(":video"))
            self.assertTrue(key_audio.endswith(":audio"))

            # 2. After /vplay track finishes -> Autoplay MUST download & queue VIDEO
            fake_db[202] = []
            popped_video = {
                "vidid": "seedVid1111",
                "title": "Video Seed",
                "streamtype": "video",
                "chat_id": 202,
            }
            queued_video = await mod.resolve_or_consume_autoplay(202, popped_video, 202)
            self.assertTrue(queued_video)
            self.assertEqual(download_calls[-1], ("nextVid1234", True))
            self.assertEqual(put_queue_calls[-1]["streamtype"], "video")
            self.assertEqual(active_video_ops[-1], ("add", 202))

            # 3. After user plays an audio track -> Autoplay MUST switch back to AUDIO
            fake_db[202] = []
            popped_audio = {
                "vidid": "seedAud2222",
                "title": "Audio Seed",
                "streamtype": "audio",
                "chat_id": 202,
            }
            queued_audio = await mod.resolve_or_consume_autoplay(202, popped_audio, 202)
            self.assertTrue(queued_audio)
            self.assertEqual(download_calls[-1], ("nextVid1234", False))
            self.assertEqual(put_queue_calls[-1]["streamtype"], "audio")
            self.assertEqual(active_video_ops[-1], ("remove", 202))
        finally:
            for k, old in saved.items():
                if old is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = old


class MiniAppInstantQueueBridgeTests(unittest.TestCase):
    def test_bridge_inserts_predownloaded_queue_item_and_exposes_downloading_flag(self):
        bridge_src = (_BOT_ROOT / "LakshmanMusic" / "utils" / "miniapp_bridge.py").read_text("utf-8")
        self.assertIn('"downloading": str(item.get("file") or "").startswith("vid_")', bridge_src)
        self.assertIn('if check and action in ("enqueue", "play_next"):', bridge_src)
        self.assertIn('f"vid_{vidid}"', bridge_src)


if __name__ == "__main__":
    unittest.main()
