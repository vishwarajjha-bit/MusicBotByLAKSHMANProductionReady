"""Production cleanup verification tests:
1. Single API_URL + API_KEY only (zero hardcoded URLs or keys in code).
2. Owner Control Panel, Active Groups & Join Links, and API Preference completely removed.
3. Standard LakshmanMusic Sudo & Owner model restored.
4. Support button label is strictly fixed (not customizable), while Updates & Custom Link labels are customizable.
5. Help, slash commands, and user guide are cleanly updated with zero stale removed commands.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

BOT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BOT_ROOT.parent
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_direct(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestSingleApiAndZeroHardcodedSecrets(unittest.TestCase):
    def test_race_downloader_returns_empty_when_env_unset_and_reads_single_api(self):
        rd = _load_direct(
            "prod_cleanup_rd", BOT_ROOT / "LakshmanMusic" / "platforms" / "race_downloader.py"
        )
        fake_cfg = types.ModuleType("config")
        fake_cfg.API_URL = ""
        fake_cfg.API_KEY = ""
        with (
            patch.dict(sys.modules, {"config": fake_cfg}),
            patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("API_URL", None)
            os.environ.pop("API_KEY", None)
            self.assertEqual(rd.get_api_url(), "")
            self.assertEqual(rd.get_api_key(), "")
            self.assertEqual(rd.get_music_mirrors(), [])

        with (
            patch.dict(sys.modules, {"config": fake_cfg}),
            patch.dict(
                os.environ,
                {"API_URL": "https://music.example.com/", "API_KEY": "secret-token-123"},
                clear=False,
            ),
        ):
            self.assertEqual(rd.get_api_url(), "https://music.example.com")
            self.assertEqual(rd.get_api_key(), "secret-token-123")
            self.assertEqual(rd.get_music_mirrors(), ["https://music.example.com"])

    def test_sample_env_and_config_expose_only_single_api_url_and_key(self):
        for env_file in (REPO_ROOT / ".env.example", BOT_ROOT / "sample.env"):
            txt = env_file.read_text(encoding="utf-8")
            self.assertIn("API_URL=", txt)
            self.assertIn("API_KEY=", txt)
            for forbidden in (
                "MUSIC_API_URLS",
                "SECONDARY_API",
                "SHRUTI_API",
                "ZEFRON_API",
                "riteshyt",
                "alonemusic",
                "shrutibots",
                "sslip.io",
            ):
                self.assertNotIn(forbidden, txt, f"{forbidden} leaked in {env_file}")

        cfg_src = (BOT_ROOT / "config.py").read_text(encoding="utf-8")
        self.assertIn('API_URL = getenv("API_URL", "").strip().rstrip("/")', cfg_src)
        self.assertIn('API_KEY = getenv("API_KEY", "").strip()', cfg_src)
        self.assertIn('OWNER_ID = int(getenv("OWNER_ID", 0))', cfg_src)
        for forbidden in ("riteshyt", "alonemusic", "shrutibots", "sslip.io", "MUSIC_API_URLS", "SECONDARY_", "UPSTREAM_REPO", "GIT_TOKEN"):
            self.assertNotIn(forbidden, cfg_src)


class TestRemovedFeaturesAndStandardSudoModel(unittest.TestCase):
    def test_removed_feature_modules_do_not_exist(self):
        removed = [
            BOT_ROOT / "LakshmanMusic" / "plugins" / "bot" / "owner_vc_panel.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "bot" / "owner_groups.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "direct_invite.py",
            REPO_ROOT / "server" / "secondaryApi.ts",
        ]
        for path in removed:
            self.assertFalse(path.exists(), f"Removed file still exists: {path}")

    def test_api_preference_removed_from_database_and_main(self):
        db_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "database.py").read_text(encoding="utf-8")
        main_src = (BOT_ROOT / "LakshmanMusic" / "__main__.py").read_text(encoding="utf-8")
        for sym in ("get_api_preference", "set_api_preference", "VALID_API_PREFERENCES"):
            self.assertNotIn(sym, db_src)
            self.assertNotIn(sym, main_src)

    def test_help_commands_and_guide_exclude_removed_features(self):
        helpers_src = (BOT_ROOT / "strings" / "helpers.py").read_text(encoding="utf-8")
        cmds_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "bot_commands.py").read_text(encoding="utf-8")
        guide_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "user_guide.py").read_text(encoding="utf-8")

        for removed_cmd in ("ownerpanel", "ownergroups", "vcbroadcast", "apipref", "owner_vc_panel", "owner_groups"):
            self.assertNotIn(removed_cmd, helpers_src.lower())
            self.assertNotIn(removed_cmd, cmds_src.lower())
            self.assertNotIn(removed_cmd, guide_src.lower())

        # Standard LakshmanMusic sudo/owner commands must be present
        self.assertIn("/addsudo", helpers_src)
        self.assertIn("/delsudo", helpers_src)
        self.assertIn("/links", helpers_src)
        self.assertIn("addsudo", cmds_src)
        self.assertIn("delsudo", cmds_src)
        self.assertIn("links", cmds_src)


class TestThreeButtonsRuleSupportFixedName(unittest.TestCase):
    def test_support_label_is_locked_while_updates_and_custom_are_customizable(self):
        fake_cfg = types.ModuleType("config")
        fake_cfg.SUPPORT_CHANNEL = "https://t.me/updates_demo"
        fake_cfg.SUPPORT_CHAT = "https://t.me/support_demo"

        fake_mongo = types.ModuleType("LakshmanMusic.core.mongo")
        fake_mongo.mongodb = types.SimpleNamespace(owner_links=None)

        with patch.dict(
            sys.modules,
            {"config": fake_cfg, "LakshmanMusic.core.mongo": fake_mongo},
        ):
            ol = _load_direct("prod_cleanup_owner_links", BOT_ROOT / "LakshmanMusic" / "utils" / "owner_links.py")

        self.assertTrue(ol.slot_allows_custom_label("updates"))
        self.assertTrue(ol.slot_allows_custom_label("custom"))
        self.assertFalse(ol.slot_allows_custom_label("support"))

        # Updates & Custom Link accept custom "Title | URL"
        u_url, u_lbl = ol.parse_slot_input("updates", "My Channel | https://t.me/my_updates")
        self.assertEqual(u_lbl, "My Channel")
        self.assertEqual(u_url, "https://t.me/my_updates")

        c_url, c_lbl = ol.parse_slot_input("custom", "Join VIP | @vip_club")
        self.assertEqual(c_lbl, "Join VIP")
        self.assertEqual(c_url, "https://t.me/vip_club")

        # Support MUST reject custom title syntax ("Title | URL") and keep fixed label on URL-only input
        s_url_bad, s_lbl_bad = ol.parse_slot_input("support", "Custom Name | https://t.me/my_support")
        self.assertIsNone(s_lbl_bad)
        self.assertIsNone(s_url_bad)

        s_url_ok, s_lbl_ok = ol.parse_slot_input("support", "https://t.me/my_support")
        self.assertEqual(s_lbl_ok, ol.DEFAULT_LABELS["support"])
        self.assertEqual(s_url_ok, "https://t.me/my_support")

        # Even if a legacy MongoDB doc had a custom support_label, _apply_doc forces fixed default label
        ol._apply_doc(
            {
                "updates": "https://t.me/u1",
                "updates_label": "News Hub",
                "support": "https://t.me/s1",
                "support_label": "Hacked Custom Support",
                "custom": "https://t.me/c1",
                "custom_label": "VIP Zone",
            }
        )
        self.assertEqual(ol._CACHE["updates_label"], "News Hub")
        self.assertEqual(ol._CACHE["custom_label"], "VIP Zone")
        self.assertEqual(ol._CACHE["support_label"], ol.DEFAULT_LABELS["support"])

    def test_private_panel_omits_owner_panel_and_active_groups_and_locks_support_label(self):
        start_inline_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "inline" / "start.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("owner_links_menu", start_inline_src)
        self.assertNotIn("owner_groups_open", start_inline_src)
        self.assertNotIn("support_label", start_inline_src)
        self.assertIn("updates_label", start_inline_src)
        self.assertIn("custom_label", start_inline_src)


class TestRebrandAndUpdateRecoveryRemoval(unittest.TestCase):
    def test_lakshmanmusic_rebrand_and_zero_copied_branding(self):
        self.assertTrue((BOT_ROOT / "LakshmanMusic").is_dir())
        self.assertFalse((BOT_ROOT / "AloneMusic").exists())

        key_files = [
            BOT_ROOT / "LakshmanMusic" / "__init__.py",
            BOT_ROOT / "LakshmanMusic" / "__main__.py",
            BOT_ROOT / "LakshmanMusic" / "core" / "bot.py",
            BOT_ROOT / "LakshmanMusic" / "core" / "mongo.py",
            BOT_ROOT / "LakshmanMusic" / "core" / "call.py",
            BOT_ROOT / "pyproject.toml",
            REPO_ROOT / "server" / "mongoPlaylists.ts",
        ]
        for fp in key_files:
            txt = fp.read_text(encoding="utf-8")
            self.assertNotIn("AloneMusic", txt, f"Old brand found in {fp}")
            self.assertNotIn("TheAloneTeam", txt, f"Old org found in {fp}")

    def test_update_and_restart_recovery_completely_removed(self):
        for removed in (
            BOT_ROOT / "LakshmanMusic" / "core" / "git.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "restart_recovery.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "restart_recovery.py",
        ):
            self.assertFalse(removed.exists(), f"Should be deleted: {removed}")

        restart_src = (BOT_ROOT / "LakshmanMusic" / "plugins" / "sudo" / "restart.py").read_text(encoding="utf-8")
        self.assertNotIn('"update"', restart_src)
        self.assertNotIn('"gitpull"', restart_src)
        self.assertNotIn("save_active_sessions_snapshot", restart_src)
        self.assertIn('"restart"', restart_src)

        main_src = (BOT_ROOT / "LakshmanMusic" / "__main__.py").read_text(encoding="utf-8")
        self.assertNotIn("dispatch_restart_recovery_notices", main_src)

        db_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "database.py").read_text(encoding="utf-8")
        self.assertNotIn("restart_recoverydb", db_src)

        bridge_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "miniapp_bridge.py").read_text(encoding="utf-8")
        self.assertNotIn("_RECOVERING_CHATS", bridge_src)

    def test_public_documentation_guide_covers_all_deployment_modes(self):
        guide = (REPO_ROOT / "LAKSHMANMUSIC_GUIDE.md").read_text(encoding="utf-8")
        for required_topic in (
            "LakshmanMusic",
            "systemd",
            "MongoDB Atlas",
            "Self-Hosted MongoDB",
            "DuckDNS",
            "Cloudflare Tunnel",
            "SAME VPS",
            "SEPARATE Servers",
            "BOT_BRIDGE_SECRET",
            "API_URL",
            "API_KEY",
        ):
            self.assertIn(required_topic, guide, f"Missing topic in guide: {required_topic}")


class TestStartIntroAndLatestCleanup(unittest.TestCase):
    def _load_start_intro_with_fake_mongo(self):
        saved_docs = []

        class _FakeCollection:
            async def find_one(self, _filt):
                return saved_docs[-1] if saved_docs else None

            async def update_one(self, _filt, update, upsert=False):
                saved_docs.append(dict(update.get("$set") or {}))

        fake_mongo = types.ModuleType("LakshmanMusic.core.mongo")
        fake_mongo.mongodb = types.SimpleNamespace(start_intro=_FakeCollection())

        with patch.dict(sys.modules, {"LakshmanMusic.core.mongo": fake_mongo}):
            mod = _load_direct(
                "prod_cleanup_start_intro",
                BOT_ROOT / "LakshmanMusic" / "utils" / "start_intro.py",
            )
        return mod, saved_docs

    def test_start_intro_emoji_premium_custom_emoji_sticker_and_toggle(self):
        import asyncio

        mod, saved_docs = self._load_start_intro_with_fake_mongo()
        self.assertEqual(mod.START_INTRO_DELAY_SECONDS, 3.0)
        self.assertEqual(mod.get_start_intro()["emoji"], "🎧")
        self.assertTrue(mod.get_start_intro()["enabled"])

        # 1. Extract Telegram Premium custom emoji from message entity
        fake_msg = types.SimpleNamespace(
            text="/setstart 🔥",
            entities=[
                types.SimpleNamespace(
                    type="MessageEntityType.CUSTOM_EMOJI",
                    offset=10,
                    length=2,
                    custom_emoji_id="5368324170671202286",
                )
            ],
        )
        glyph, cid = mod.extract_custom_emoji_from_message(fake_msg, min_offset=9)
        self.assertEqual(glyph, "🔥")
        self.assertEqual(cid, "5368324170671202286")

        asyncio.run(mod.set_start_intro_emoji(glyph, custom_emoji_id=cid))
        cfg = mod.get_start_intro()
        self.assertEqual(cfg["mode"], "custom_emoji")
        self.assertEqual(
            mod.render_intro_html(cfg),
            '<emoji id="5368324170671202286">🔥</emoji>',
        )

        # 2. Sticker mode + 3-second splash play & auto-delete
        asyncio.run(mod.set_start_intro_sticker("CAACAgUAAxkBAA_sticker_id", "🎵"))
        self.assertEqual(mod.get_start_intro()["mode"], "sticker")
        self.assertEqual(len(saved_docs), 2)

        events = []

        class _SentMsg:
            async def delete(self):
                events.append("deleted")

        class _IncomingMsg:
            async def reply_sticker(self, sticker):
                events.append(("sticker", sticker))
                return _SentMsg()

            async def reply_text(self, text):
                events.append(("text", text))
                return _SentMsg()

        async def _fake_sleep(sec):
            events.append(("sleep", sec))

        with patch.object(mod.asyncio, "sleep", side_effect=_fake_sleep):
            shown = asyncio.run(mod.play_start_intro(_IncomingMsg()))
        self.assertTrue(shown)
        self.assertEqual(
            events,
            [("sticker", "CAACAgUAAxkBAA_sticker_id"), ("sleep", 3.0), "deleted"],
        )

        # 3. Turn OFF -> play_start_intro skips cleanly without sleeping or sending
        events.clear()
        asyncio.run(mod.set_start_intro_enabled(False))
        with patch.object(mod.asyncio, "sleep", side_effect=_fake_sleep):
            shown_off = asyncio.run(mod.play_start_intro(_IncomingMsg()))
        self.assertFalse(shown_off)
        self.assertEqual(events, [])

        # 4. Reset back to default
        asyncio.run(mod.reset_start_intro())
        self.assertTrue(mod.get_start_intro()["enabled"])
        self.assertEqual(mod.get_start_intro()["mode"], "emoji")
        self.assertEqual(mod.get_start_intro()["emoji"], "🎧")

    def test_colourless_developer_button_and_removed_features(self):
        # Verify removed files are completely gone
        removed_paths = [
            BOT_ROOT / "LakshmanMusic" / "plugins" / "tools" / "music_cards.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "music_cards.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "bot" / "media_downloader.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "removal_feedback.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "removal_feedback.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "bot" / "inline.py",
            BOT_ROOT / "LakshmanMusic" / "plugins" / "misc" / "inline_search.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "inline_search_helper.py",
            BOT_ROOT / "LakshmanMusic" / "utils" / "inlinequery.py",
            BOT_ROOT / ".github" / "FUNDING.yml",
        ]
        for p in removed_paths:
            self.assertFalse(p.exists(), f"Removed file still exists: {p}")

        # Verify Daily Music Quiz is still kept intact
        self.assertTrue((BOT_ROOT / "LakshmanMusic" / "plugins" / "tools" / "music_quiz.py").exists())
        self.assertTrue((BOT_ROOT / "LakshmanMusic" / "utils" / "music_quiz.py").exists())

        # Verify /start menu ends with a colourless DEVELOPER button linking to @LakshmanX
        start_inline_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "inline" / "start.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("dm_dl_start", start_inline_src)
        self.assertIn('InlineKeyboardButton(\n                text="DEVELOPER",\n                url="https://t.me/LakshmanX",\n            )', start_inline_src)

        # Verify serialization via markup_to_bot_api_dict omits `style` on colourless InlineKeyboardButton
        fake_pyrogram = types.ModuleType("pyrogram")
        fake_pyrogram.Client = type("Client", (), {})
        fake_pyro_types = types.ModuleType("pyrogram.types")

        class _FakeIKB:
            def __init__(self, text, **kwargs):
                self.text = text
                for k, v in kwargs.items():
                    setattr(self, k, v)

        class _FakeIKM:
            def __init__(self, inline_keyboard):
                self.inline_keyboard = inline_keyboard

        fake_pyro_types.InlineKeyboardButton = _FakeIKB
        fake_pyro_types.InlineKeyboardMarkup = _FakeIKM
        fake_pyro_enums = types.ModuleType("pyrogram.enums")
        fake_pyro_enums.ParseMode = types.SimpleNamespace(HTML="html", MARKDOWN="md", DISABLED="disabled")
        fake_pyrogram.types = fake_pyro_types
        fake_pyrogram.enums = fake_pyro_enums

        fake_cfg = types.ModuleType("config")
        fake_cfg.BOT_TOKEN = ""

        with patch.dict(
            sys.modules,
            {
                "config": fake_cfg,
                "pyrogram": fake_pyrogram,
                "pyrogram.types": fake_pyro_types,
                "pyrogram.enums": fake_pyro_enums,
            },
        ):
            buttons_mod = _load_direct(
                "prod_cleanup_buttons", BOT_ROOT / "LakshmanMusic" / "utils" / "inline" / "buttons.py"
            )
            dev_btn = _FakeIKB(text="DEVELOPER", url="https://t.me/LakshmanX")
            styled_btn = buttons_mod.styled_button(text="HELP", style="primary", callback_data="x")
            kb_dict, has_styled = buttons_mod.markup_to_bot_api_dict(_FakeIKM([[styled_btn], [dev_btn]]))

        self.assertTrue(has_styled)
        self.assertEqual(kb_dict["inline_keyboard"][0][0].get("style"), "primary")
        self.assertEqual(kb_dict["inline_keyboard"][1][0]["text"], "DEVELOPER")
        self.assertEqual(kb_dict["inline_keyboard"][1][0]["url"], "https://t.me/LakshmanX")
        self.assertNotIn("style", kb_dict["inline_keyboard"][1][0])

        # Verify removed commands absent & /setstart present across helpers, commands, and TXT/PDF guide
        helpers_src = (BOT_ROOT / "strings" / "helpers.py").read_text(encoding="utf-8")
        cmds_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "bot_commands.py").read_text(encoding="utf-8")
        guide_src = (BOT_ROOT / "LakshmanMusic" / "utils" / "user_guide.py").read_text(encoding="utf-8")
        for old_cmd in ("/mycard", "/matchfind", "/match", "/dl"):
            self.assertNotIn(old_cmd, helpers_src)
            self.assertNotIn(old_cmd, guide_src)
        for old_name in ('"mycard"', '"matchfind"', '"match"', '"dl"'):
            self.assertNotIn(old_name, cmds_src)
        self.assertIn("/setstart", helpers_src)
        self.assertIn("/setstart", guide_src)
        self.assertIn('"setstart"', cmds_src)

        # Verify README, CHANGELOG, and CODEOWNERS have zero Alone/old-repo leftovers
        for doc_path in (
            BOT_ROOT / "README.md",
            BOT_ROOT / "CHANGELOG.md",
            BOT_ROOT / ".github" / "CODEOWNERS",
        ):
            txt = doc_path.read_text(encoding="utf-8")
            self.assertNotIn("TheAloneTeam", txt, f"Old org leaked in {doc_path}")
            self.assertNotIn("AloneMusic", txt, f"Old repo leaked in {doc_path}")
            self.assertNotIn("AloneXBots", txt, f"Old channel leaked in {doc_path}")

    def test_dev_shell_commands_locked_strictly_to_env_owner_id(self):
        import ast
        import asyncio

        dev_path = BOT_ROOT / "LakshmanMusic" / "plugins" / "tools" / "dev.py"
        dev_src = dev_path.read_text(encoding="utf-8")
        self.assertIn("MAIN_OWNER_ONLY", dev_src)
        self.assertNotIn("etype=", dev_src)
        tree = ast.parse(dev_src, filename=str(dev_path))
        referenced_names = {
            node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
        } | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        self.assertNotIn("SUDOERS", referenced_names)

        class _DummyFilter:
            def __and__(self, other):
                return self

            def __invert__(self):
                return self

        class _DummyApp:
            def on_message(self, *_a, **_k):
                return lambda fn: fn

            def on_edited_message(self, *_a, **_k):
                return lambda fn: fn

            def on_callback_query(self, *_a, **_k):
                return lambda fn: fn

        fake_filters = types.SimpleNamespace(
            command=lambda *_a, **_k: _DummyFilter(),
            forwarded=_DummyFilter(),
            via_bot=_DummyFilter(),
            regex=lambda *_a, **_k: _DummyFilter(),
            create=lambda fn, **_k: fn,
        )
        fake_pyro = types.ModuleType("pyrogram")
        fake_pyro.filters = fake_filters
        fake_pyro_types = types.ModuleType("pyrogram.types")
        fake_pyro_types.InlineKeyboardMarkup = object
        fake_pyro_types.Message = object
        fake_lm = types.ModuleType("LakshmanMusic")
        fake_lm.app = _DummyApp()
        fake_btns = types.ModuleType("LakshmanMusic.utils.inline.buttons")
        fake_btns.styled_button = lambda *a, **k: None
        fake_cfg = types.ModuleType("config")
        fake_cfg.OWNER_ID = 777000111

        with patch.dict(
            sys.modules,
            {
                "pyrogram": fake_pyro,
                "pyrogram.types": fake_pyro_types,
                "LakshmanMusic": fake_lm,
                "LakshmanMusic.utils.inline.buttons": fake_btns,
                "config": fake_cfg,
            },
        ):
            dev_mod = _load_direct("prod_cleanup_dev_lock", dev_path)
            owner_user = types.SimpleNamespace(id=777000111, is_bot=False)
            sudo_or_other = types.SimpleNamespace(id=999888777, is_bot=False)
            bot_spoof = types.SimpleNamespace(id=777000111, is_bot=True)

            # Exact .env OWNER_ID allowed
            self.assertTrue(dev_mod.is_main_owner_user(owner_user))
            self.assertTrue(
                asyncio.run(
                    dev_mod._main_owner_filter(
                        None, None, types.SimpleNamespace(from_user=owner_user, sender_chat=None)
                    )
                )
            )
            # Sudo / other users, bots, None, and anonymous sender_chat strictly blocked
            self.assertFalse(dev_mod.is_main_owner_user(sudo_or_other))
            self.assertFalse(dev_mod.is_main_owner_user(bot_spoof))
            self.assertFalse(dev_mod.is_main_owner_user(None))
            self.assertFalse(
                asyncio.run(
                    dev_mod._main_owner_filter(
                        None,
                        None,
                        types.SimpleNamespace(from_user=owner_user, sender_chat=types.SimpleNamespace(id=-1001)),
                    )
                )
            )
            # Fail-closed if OWNER_ID is 0 / unset in .env
            fake_cfg.OWNER_ID = 0
            self.assertFalse(dev_mod.is_main_owner_user(types.SimpleNamespace(id=0, is_bot=False)))
            self.assertFalse(dev_mod.is_main_owner_user(owner_user))

    def test_dead_heroku_paas_and_legacy_files_removed(self):
        dead_files = [
            BOT_ROOT / "app.json",
            BOT_ROOT / "heroku.yml",
            BOT_ROOT / "Procfile",
            BOT_ROOT / "render.yaml",
            BOT_ROOT / "koyeb.yaml",
            BOT_ROOT / "sourcery.yaml",
            BOT_ROOT / "AWS_AND_MINIAPP_GUIDE.md",
            BOT_ROOT / "setup",
            BOT_ROOT / "scripts" / "cleanup_warp_pot_ytdlp.sh",
        ]
        for path in dead_files:
            self.assertFalse(path.exists(), f"Dead file still exists: {path}")

        cfg_src = (BOT_ROOT / "config.py").read_text(encoding="utf-8")
        misc_src = (BOT_ROOT / "LakshmanMusic" / "misc.py").read_text(encoding="utf-8")
        init_src = (BOT_ROOT / "LakshmanMusic" / "__init__.py").read_text(encoding="utf-8")
        pyproj_src = (BOT_ROOT / "pyproject.toml").read_text(encoding="utf-8")

        for sym in ("HEROKU_API_KEY", "HEROKU_APP_NAME", "ADS_MODE"):
            self.assertNotIn(sym, cfg_src)
        for sym in ("heroku3", "is_heroku", "HAPP", "def heroku("):
            self.assertNotIn(sym, misc_src)
        self.assertNotIn("heroku(", init_src)
        self.assertNotIn("heroku3", pyproj_src)


if __name__ == "__main__":
    unittest.main()
