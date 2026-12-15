import ast
import importlib.util
import pathlib
import py_compile
import re
import unittest

BOT_ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGINS_DIR = BOT_ROOT / "LakshmanMusic" / "plugins"
INLINE_DIR = BOT_ROOT / "LakshmanMusic" / "utils" / "inline"
LANGS_DIR = BOT_ROOT / "strings" / "langs"
HELPERS_FILE = BOT_ROOT / "strings" / "helpers.py"
I18N_FILE = BOT_ROOT / "LakshmanMusic" / "utils" / "bot_i18n.py"
GUIDE_FILE = BOT_ROOT / "LakshmanMusic" / "utils" / "user_guide.py"

TAG_RE = re.compile(r"<(/?)([a-zA-Z0-9-]+)(?:\s+[^>]*)?>")
CMD_RE = re.compile(r"(?<![A-Za-z0-9_:/])\/([a-z][a-z0-9_]{1,31})\b")


def _validate_html(text: str) -> list[str]:
    errors: list[str] = []
    if re.search(r"(?<!<)/[a-zA-Z]+>", text):
        errors.append("Malformed closing tag missing '<'")
    stack: list[str] = []
    for match in TAG_RE.finditer(text):
        is_closing = match.group(1) == "/"
        tag = match.group(2).lower()
        if not is_closing:
            stack.append(tag)
        else:
            if not stack:
                errors.append(f"Unexpected closing </{tag}>")
            elif stack[-1] != tag:
                errors.append(f"Mismatched closing </{tag}> (expected </{stack[-1]}>)")
                if tag in stack:
                    while stack and stack[-1] != tag:
                        stack.pop()
                    if stack:
                        stack.pop()
            else:
                stack.pop()
    if stack:
        errors.append(f"Unclosed tags: {stack}")
    return errors


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _collect_registered_commands() -> set[str]:
    commands: set[str] = set()
    for py_file in PLUGINS_DIR.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "command" and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        commands.add(arg.value.lower())
                    elif isinstance(arg, (ast.List, ast.Tuple, ast.Set)):
                        for elt in arg.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                commands.add(elt.value.lower())
    return commands


class BotIntegrityTests(unittest.TestCase):
    def test_all_python_files_compile(self):
        for folder in (BOT_ROOT / "LakshmanMusic", BOT_ROOT / "strings"):
            for py_file in sorted(folder.rglob("*.py")):
                py_compile.compile(str(py_file), doraise=True)

    def test_all_help_and_guide_commands_are_registered(self):
        registered = _collect_registered_commands()
        self.assertGreater(len(registered), 90)

        helpers = _load_module("helpers_audit", HELPERS_FILE)
        i18n = _load_module("bot_i18n_audit", I18N_FILE)
        guide = _load_module("user_guide_audit", GUIDE_FILE)

        # Ignore harmless slash words inside URLs or non-command prose
        prose_ignore = {"off", "disable", "enable", "all"}

        sources: list[tuple[str, str]] = []
        for idx in range(1, 13):
            sources.append((f"helpers.HELP_{idx}", getattr(helpers, f"HELP_{idx}")))
        for lang, pages in i18n._LOCALIZED_HELP.items():
            for key, text in pages.items():
                sources.append((f"bot_i18n.{lang}.{key}", text))
        for role in ("user", "sudo", "owner"):
            sources.append((f"user_guide.{role}", guide.build_user_guide_text(role=role)))

        missing: list[tuple[str, str]] = []
        for label, text in sources:
            cleaned = re.sub(r"https?://\S+", "", text)
            cleaned = re.sub(r"</?[a-zA-Z0-9-]+[^>]*>", " ", cleaned)
            for cmd in CMD_RE.findall(cleaned):
                if cmd in prose_ignore:
                    continue
                if cmd not in registered:
                    missing.append((label, f"/{cmd}"))

        self.assertEqual(missing, [], f"Documented commands missing from plugins: {missing}")

    def test_strict_telegram_html_in_help_i18n_and_langs(self):
        helpers = _load_module("helpers_html", HELPERS_FILE)
        i18n = _load_module("bot_i18n_html", I18N_FILE)

        failures: list[tuple[str, list[str]]] = []
        for idx in range(1, 13):
            errs = _validate_html(getattr(helpers, f"HELP_{idx}"))
            if errs:
                failures.append((f"helpers.HELP_{idx}", errs))

        for lang, table in i18n._EXTENDED_STRINGS.items():
            for key, text in table.items():
                errs = _validate_html(text)
                if errs:
                    failures.append((f"bot_i18n.{lang}.{key}", errs))

        for lang, pages in i18n._LOCALIZED_HELP.items():
            for key, text in pages.items():
                errs = _validate_html(text)
                if errs:
                    failures.append((f"bot_i18n.help.{lang}.{key}", errs))

        for yml_path in sorted(LANGS_DIR.glob("*.yml")):
            raw = yml_path.read_text(encoding="utf-8")
            # Check for known broken tag sequences across all language files
            if "</b></u>" in raw:
                failures.append((yml_path.name, ["Contains reversed </b></u> tag"]))
            if "</code>{6}</code>" in raw:
                failures.append((yml_path.name, ["Contains broken </code>{6}</code> tag"]))
            if re.search(r"(?<!<)/[a-zA-Z]+>", raw):
                failures.append((yml_path.name, ["Contains closing tag missing '<'"]))

        self.assertEqual(failures, [], f"Broken Telegram HTML found: {failures}")

    def test_help_has_no_profanity_or_junk(self):
        raw = HELPERS_FILE.read_text(encoding="utf-8").lower()
        for banned in ("ᴄʜᴜᴛɪʏᴀ", "chutiya", "ᴍᴇᴀɴɪɴɢ ᴏғ ᴘᴀɪᴅ", "ᴛʜᴇsᴇ ᴛᴏᴏʟs ᴀʀᴇ ᴏғ ɴᴏ ᴜsᴇ"):
            self.assertNotIn(banned, raw)

    def test_no_wrong_decorators_on_callbacks_or_dead_playlist_buttons(self):
        wrong_decorators: list[str] = []
        for py_file in PLUGINS_DIR.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    decs = [ast.unparse(d) for d in node.decorator_list]
                    is_cb = any("on_callback_query" in d for d in decs)
                    if is_cb and any(
                        d in ("language", "AdminActual", "AdminRightsCheck") for d in decs
                    ):
                        wrong_decorators.append(f"{py_file.name}:{node.name} -> {decs}")

        self.assertEqual(wrong_decorators, [], f"Wrong decorator on callback: {wrong_decorators}")

        inline_play = (INLINE_DIR / "play.py").read_text(encoding="utf-8")
        self.assertNotIn("AnonyPlaylists", inline_play)
        self.assertIn("LakshmanPlaylists", inline_play)

    def test_key_commands_support_dm_and_singular_aliases(self):
        registered = _collect_registered_commands()
        for expected in (
            "blacklistedchat",
            "blacklistedchats",
            "blockeduser",
            "blockedusers",
            "gbanneduser",
            "gbannedusers",
            "activevoices",
            "activevideos",
            "authuser",
            "authusers",
        ):
            self.assertIn(expected, registered)

        stats_src = (PLUGINS_DIR / "tools" / "stats.py").read_text(encoding="utf-8")
        self.assertNotIn(
            'filters.command(["stats", "gstats"]) & filters.group',
            stats_src,
        )

        lang_src = (PLUGINS_DIR / "tools" / "language.py").read_text(encoding="utf-8")
        self.assertNotIn(
            'filters.command(["lang", "setlang", "language"]) & filters.group',
            lang_src,
        )

    def test_telegram_slash_command_menus_are_valid_and_registered(self):
        bot_cmds = _load_module(
            "bot_commands_audit",
            BOT_ROOT / "LakshmanMusic" / "utils" / "bot_commands.py",
        )
        registered = _collect_registered_commands()

        for name, specs in (
            ("GROUP_COMMANDS", bot_cmds.GROUP_COMMANDS),
            ("PRIVATE_COMMANDS", bot_cmds.PRIVATE_COMMANDS),
            ("OWNER_PRIVATE_COMMANDS", bot_cmds.OWNER_PRIVATE_COMMANDS),
        ):
            self.assertEqual(
                bot_cmds.validate_command_specs(specs),
                [],
                f"{name} failed Telegram BotCommand validation",
            )
            missing = [cmd for cmd, _ in specs if cmd not in registered]
            self.assertEqual(missing, [], f"{name} contains unregistered commands: {missing}")

        # Must cover core new features in Group '/' menu
        group_names = {cmd for cmd, _ in bot_cmds.GROUP_COMMANDS}
        for feat in ("play", "vplay", "fx", "slowed", "bass", "nightcore", "8d", "sleep", "voteskip", "wrapped", "topsongs", "toplisteners", "lang", "help"):
            self.assertIn(feat, group_names)

        # Must be wired in bot.py startup
        bot_py = (BOT_ROOT / "LakshmanMusic" / "core" / "bot.py").read_text(encoding="utf-8")
        self.assertIn("register_bot_commands", bot_py)

    def test_public_help_pages_hide_owner_and_sudo_commands(self):
        helpers = _load_module("helpers_roles", HELPERS_FILE)
        i18n = _load_module("bot_i18n_roles", I18N_FILE)

        sudo_only_cmds = {
            "blacklistchat",
            "whitelistchat",
            "blacklistedchats",
            "blacklistedchat",
            "block",
            "unblock",
            "blockedusers",
            "broadcast",
            "vcbroadcast",
            "clean",
            "logs",
            "logger",
            "maintenance",
            "speedtest",
            "gban",
            "ungban",
            "gbannedusers",
            "addsudo",
            "rmsudo",
            "sudolist",
            "ownerpanel",
            "ownergroups",
            "activevoice",
            "activevideo",
            "autoend",
            "autoleave",
            "update",
            "restart",
        }
        public_indices = (1, 2, 5, 6, 9, 10, 11, 12)
        leaked: list[tuple[str, str]] = []
        for idx in public_indices:
            text = getattr(helpers, f"HELP_{idx}")
            cleaned = re.sub(r"</?[a-zA-Z0-9-]+[^>]*>", " ", text)
            for cmd in CMD_RE.findall(cleaned):
                if cmd in sudo_only_cmds:
                    leaked.append((f"helpers.HELP_{idx}", f"/{cmd}"))

        for lang, pages in i18n._LOCALIZED_HELP.items():
            for key, text in pages.items():
                if key in {"hb3", "hb4", "hb7", "hb8"}:
                    continue
                cleaned = re.sub(r"</?[a-zA-Z0-9-]+[^>]*>", " ", text)
                for cmd in CMD_RE.findall(cleaned):
                    if cmd in sudo_only_cmds:
                        leaked.append((f"bot_i18n.{lang}.{key}", f"/{cmd}"))

        self.assertEqual(leaked, [], f"Owner/sudo commands leaked in public Help pages: {leaked}")

        # All 12 help categories (including sudo/owner docs) are publicly viewable like upstream
        inline_help = (INLINE_DIR / "help.py").read_text(encoding="utf-8")
        self.assertIn("SUDO_ONLY_HELP_PAGES = frozenset()", inline_help)
        for idx in range(1, 13):
            self.assertIn(f"help_callback hb{idx}", inline_help)

        plugin_help = (PLUGINS_DIR / "bot" / "help.py").read_text(encoding="utf-8")
        self.assertNotIn("if cb in SUDO_ONLY_HELP_PAGES and not _is_owner_or_sudo", plugin_help)

        plugin_start = (PLUGINS_DIR / "bot" / "start.py").read_text(encoding="utf-8")
        self.assertIn("help_pannel(_", plugin_start)


if __name__ == "__main__":
    unittest.main()
