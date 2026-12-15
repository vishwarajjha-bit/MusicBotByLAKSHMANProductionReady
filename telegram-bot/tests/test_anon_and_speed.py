import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest

_UTILS_DIR = Path(__file__).resolve().parents[1] / "LakshmanMusic" / "utils"


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


# Provide minimal pyrogram stubs if pyrogram is not installed in the sandbox
if "pyrogram" not in sys.modules:
    pyro = types.ModuleType("pyrogram")
    enums_mod = types.ModuleType("pyrogram.enums")
    types_mod = types.ModuleType("pyrogram.types")

    class _ChatMemberStatus:
        OWNER = "OWNER"
        ADMINISTRATOR = "ADMINISTRATOR"
        MEMBER = "MEMBER"

    class _ChatMembersFilter:
        ADMINISTRATORS = "ADMINISTRATORS"

    class _InlineKeyboardButton:
        def __init__(self, text, **kwargs):
            self.text = text
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _InlineKeyboardMarkup:
        def __init__(self, inline_keyboard):
            self.inline_keyboard = inline_keyboard

    enums_mod.ChatMemberStatus = _ChatMemberStatus
    enums_mod.ChatMembersFilter = _ChatMembersFilter
    types_mod.InlineKeyboardButton = _InlineKeyboardButton
    types_mod.InlineKeyboardMarkup = _InlineKeyboardMarkup

    sys.modules["pyrogram"] = pyro
    sys.modules["pyrogram.enums"] = enums_mod
    sys.modules["pyrogram.types"] = types_mod

for _pkg in ("LakshmanMusic", "LakshmanMusic.utils", "LakshmanMusic.utils.inline"):
    if _pkg not in sys.modules:
        _m = types.ModuleType(_pkg)
        _m.__path__ = []  # type: ignore[attr-defined]
        sys.modules[_pkg] = _m

_load_module("LakshmanMusic.utils.font", _UTILS_DIR / "font.py")
_buttons_stub = types.ModuleType("LakshmanMusic.utils.inline.buttons")
_buttons_stub.styled_button = lambda text, **kwargs: {"text": text, **kwargs}
sys.modules["LakshmanMusic.utils.inline.buttons"] = _buttons_stub
_admin_mod = _load_module("LakshmanMusic.utils.admin_rights", _UTILS_DIR / "admin_rights.py")
_speed_mod = _load_module("LakshmanMusic.utils.speed_utils", _UTILS_DIR / "speed_utils.py")

ANON_DISPLAY_NAME = _admin_mod.ANON_DISPLAY_NAME
AnonymousDisplayUser = _admin_mod.AnonymousDisplayUser
VerifiedAnonymousMessage = _admin_mod.VerifiedAnonymousMessage
member_is_anonymous_admin = _admin_mod.member_is_anonymous_admin

build_speed_output_path = _speed_mod.build_speed_output_path
format_speed_label = _speed_mod.format_speed_label
is_normal_speed = _speed_mod.is_normal_speed
normalize_speed_value = _speed_mod.normalize_speed_value


class FakeUser:
    def __init__(self, uid: int, first_name: str, username: str):
        self.id = uid
        self.first_name = first_name
        self.last_name = "SecretLast"
        self.username = username
        self.is_bot = False

    @property
    def mention(self) -> str:
        return f'<a href="tg://user?id={self.id}">{self.first_name}</a>'


class FakeMessage:
    def __init__(self):
        self.chat = types.SimpleNamespace(id=-100123456)
        self.sender_chat = self.chat
        self.from_user = None
        self.text = "/play Kesariya"


class AnonAndSpeedTests(unittest.TestCase):
    def test_verified_anonymous_message_masks_identity_while_keeping_real_id(self):
        real_admin = FakeUser(998877, "LakshmanRealName", "lakshman_secret")
        msg = VerifiedAnonymousMessage(FakeMessage(), real_admin)

        self.assertIsInstance(msg.from_user, AnonymousDisplayUser)
        # Real numeric ID preserved for rights/sudo/owner verification
        self.assertEqual(msg.from_user.id, 998877)
        # Public display attributes strictly masked
        self.assertEqual(msg.from_user.first_name, ANON_DISPLAY_NAME)
        self.assertIsNone(msg.from_user.last_name)
        self.assertIsNone(msg.from_user.username)
        self.assertNotIn("LakshmanRealName", msg.from_user.mention)
        self.assertNotIn("998877", msg.from_user.mention)
        self.assertIsNone(msg.sender_chat)

    def test_member_is_anonymous_admin_detection(self):
        anon_priv = types.SimpleNamespace(is_anonymous=True)
        normal_priv = types.SimpleNamespace(is_anonymous=False)
        self.assertTrue(member_is_anonymous_admin("ADMINISTRATOR", anon_priv))
        self.assertTrue(member_is_anonymous_admin("OWNER", anon_priv))
        self.assertFalse(member_is_anonymous_admin("ADMINISTRATOR", normal_priv))
        self.assertFalse(member_is_anonymous_admin("MEMBER", anon_priv))

    def test_speed_utils_normalization_and_roundtrip_slowdown(self):
        self.assertEqual(normalize_speed_value(1), 1.0)
        self.assertEqual(normalize_speed_value("1.0"), 1.0)
        self.assertEqual(normalize_speed_value("1.5x"), 1.5)
        self.assertEqual(normalize_speed_value(0.75), 0.75)
        self.assertEqual(normalize_speed_value(0.2), 0.5)
        self.assertEqual(normalize_speed_value(5.0), 2.0)

        self.assertTrue(is_normal_speed(1))
        self.assertTrue(is_normal_speed("1.0"))
        self.assertFalse(is_normal_speed(1.5))
        self.assertFalse(is_normal_speed(0.75))

        self.assertEqual(format_speed_label(1), "1.0")
        self.assertEqual(format_speed_label(1.5), "1.5")
        self.assertEqual(format_speed_label(0.75), "0.75")
        self.assertEqual(format_speed_label(2), "2.0")

    def test_build_speed_output_path_handles_local_and_http_urls(self):
        local_out = build_speed_output_path("/tmp/playback/0.75", "downloads/abc12345678.webm", "abc12345678", False)
        self.assertEqual(local_out, "/tmp/playback/0.75/abc12345678.webm")

        url_out = build_speed_output_path(
            "/tmp/playback/0.75",
            "https://example.com/stream?id=abc12345678&token=xyz/foo",
            "abc12345678",
            False,
        )
        self.assertTrue(url_out.startswith("/tmp/playback/0.75/abc12345678_"))
        self.assertTrue(url_out.endswith(".m4a"))
        self.assertNotIn("?", os.path.basename(url_out))


if __name__ == "__main__":
    unittest.main()
