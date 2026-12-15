"""Unit tests for the quoted 0-100% progress bar and resilient Telegram media download."""

import asyncio
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from html.parser import HTMLParser

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_ROOT not in sys.path:
    sys.path.insert(0, BOT_ROOT)


def _load_direct(name: str, rel_path: str):
    full_path = os.path.join(BOT_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


_loading_bar = _load_direct("loading_bar_direct", "LakshmanMusic/utils/loading_bar.py")
render_loading_bar = _loading_bar.render_loading_bar
render_download_error = _loading_bar.render_download_error
render_download_cancelled = _loading_bar.render_download_cancelled
build_bar = _loading_bar.build_bar
clamp_percent = _loading_bar.clamp_percent
LoadingProgressController = _loading_bar.LoadingProgressController


class _StrictTagStackParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack:
            self.errors.append(f"unexpected closing </{tag}>")
            return
        top = self.stack.pop()
        if top != tag:
            self.errors.append(f"mismatched closing </{tag}> for <{top}>")


def _assert_balanced_telegram_html(test_case: unittest.TestCase, snippet: str):
    parser = _StrictTagStackParser()
    parser.feed(snippet)
    parser.close()
    test_case.assertEqual(parser.errors, [], f"HTML tag errors in {snippet!r}: {parser.errors}")
    test_case.assertEqual(parser.stack, [], f"Unclosed HTML tags in {snippet!r}: {parser.stack}")


class LoadingBarRenderingTests(unittest.TestCase):
    def test_clamp_percent_and_bar_endpoints(self):
        self.assertEqual(clamp_percent(-15), 0)
        self.assertEqual(clamp_percent(0), 0)
        self.assertEqual(clamp_percent(49.6), 50)
        self.assertEqual(clamp_percent(100), 100)
        self.assertEqual(clamp_percent(145), 100)
        self.assertEqual(clamp_percent("bad"), 0)

        self.assertEqual(build_bar(0), "▱" * 10)
        self.assertEqual(build_bar(50), "▰" * 5 + "▱" * 5)
        self.assertEqual(build_bar(100), "▰" * 10)

    def test_render_loading_bar_is_quoted_escaped_and_balanced_html(self):
        card = render_loading_bar(
            62,
            "Downloading video…",
            title='A <script> & "Remix" > Track',
            mode="download_video",
            size_done="12.4 MB",
            size_total="20.0 MB",
            speed="2.5 MB",
            eta="3s",
        )
        self.assertTrue(card.startswith("<blockquote>"))
        self.assertTrue(card.endswith("</blockquote>"))
        self.assertIn("62%", card)
        self.assertIn("&lt;script&gt;", card)
        self.assertIn("&amp;", card)
        self.assertIn("12.4 MB / 20.0 MB", card)
        self.assertIn("2.5 MB/s", card)
        self.assertIn("3s", card)
        _assert_balanced_telegram_html(self, card)

    def test_error_and_cancelled_cards_are_balanced_quoted_html(self):
        err_card = render_download_error(title="Clip <1>.mp4")
        self.assertTrue(err_card.startswith("<blockquote>"))
        self.assertIn("0%", err_card)
        self.assertIn("&lt;1&gt;", err_card)
        _assert_balanced_telegram_html(self, err_card)

        cancel_card = render_download_cancelled('<a href="tg://user?id=42">Admin</a>')
        self.assertTrue(cancel_card.startswith("<blockquote>"))
        self.assertIn("Admin", cancel_card)
        _assert_balanced_telegram_html(self, cancel_card)


class LoadingControllerRaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_controller_stops_late_edits_after_finish(self):
        edits: list[tuple[str, dict]] = []

        class FakeMystic:
            async def edit_text(self, text, **kwargs):
                await asyncio.sleep(0.02)
                edits.append((text, kwargs))

        mystic = FakeMystic()
        ctrl = LoadingProgressController(mystic, min_interval=0.01, reply_markup="CANCEL_MK")
        ctrl.schedule_text(render_loading_bar(30, "Downloading…"), percent=30, force=True)
        # Immediately finish before the 0.02s background progress edit completes
        await ctrl.finish_with_text(render_download_error(), clear_markup=True)
        # Any subsequent progress tick must be completely ignored
        scheduled_after = ctrl.schedule_text(render_loading_bar(80, "Late tick"), percent=80, force=True)
        self.assertFalse(scheduled_after)
        await asyncio.sleep(0.05)

        # Only the terminal error edit must have landed — never overwritten by progress or CANCEL_MK
        self.assertEqual(len(edits), 1)
        self.assertIn("ᴅᴏᴡɴʟᴏᴀᴅ ғᴀɪʟᴇᴅ", edits[0][0])
        self.assertNotEqual(edits[0][1].get("reply_markup"), "CANCEL_MK")


class TelegramDownloadResilienceTests(unittest.IsolatedAsyncioTestCase):
    def _load_telegram_module_with_stubs(self, fake_app, fake_config):
        """Load Telegram.py with lightweight stubs so download retry logic runs without live Pyrogram."""
        saved_modules = {}
        stub_names = [
            "pyrogram",
            "pyrogram.types",
            "config",
            "LakshmanMusic",
            "LakshmanMusic.utils",
            "LakshmanMusic.utils.inline",
            "LakshmanMusic.utils.inline.buttons",
            "LakshmanMusic.utils.owner_links",
            "LakshmanMusic.utils.loading_bar",
            "LakshmanMusic.utils.formatters",
        ]
        for k in stub_names:
            saved_modules[k] = sys.modules.get(k)

        class FakeInlineKeyboardMarkup:
            def __init__(self, inline_keyboard):
                self.inline_keyboard = inline_keyboard

        class FakeVoice:
            pass

        pyro_mod = types.ModuleType("pyrogram")
        pyro_types = types.ModuleType("pyrogram.types")
        pyro_types.InlineKeyboardMarkup = FakeInlineKeyboardMarkup
        pyro_types.Voice = FakeVoice

        lakshman_mod = types.ModuleType("LakshmanMusic")
        lakshman_mod.app = fake_app

        utils_mod = types.ModuleType("LakshmanMusic.utils")
        inline_mod = types.ModuleType("LakshmanMusic.utils.inline")
        buttons_mod = types.ModuleType("LakshmanMusic.utils.inline.buttons")
        buttons_mod.styled_button = lambda **kw: kw
        owner_mod = types.ModuleType("LakshmanMusic.utils.owner_links")
        owner_mod.get_safe_support_url = lambda u="": "https://t.me/test"

        fmt_mod = _load_direct("formatters_stub_mod", "LakshmanMusic/utils/formatters.py")

        sys.modules["pyrogram"] = pyro_mod
        sys.modules["pyrogram.types"] = pyro_types
        sys.modules["config"] = fake_config
        sys.modules["LakshmanMusic"] = lakshman_mod
        sys.modules["LakshmanMusic.utils"] = utils_mod
        sys.modules["LakshmanMusic.utils.inline"] = inline_mod
        sys.modules["LakshmanMusic.utils.inline.buttons"] = buttons_mod
        sys.modules["LakshmanMusic.utils.owner_links"] = owner_mod
        sys.modules["LakshmanMusic.utils.loading_bar"] = _loading_bar
        sys.modules["LakshmanMusic.utils.formatters"] = fmt_mod

        try:
            tg_mod = _load_direct("telegram_under_test", "LakshmanMusic/platforms/Telegram.py")
            return tg_mod, FakeInlineKeyboardMarkup
        finally:
            for k, old in saved_modules.items():
                if old is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = old

    async def test_retry_refreshes_expired_file_reference_and_normalizes_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target_fname = os.path.join(tmpdir, "vid_unique.mp4")
            alt_saved_path = os.path.join(tmpdir, "vid_unique_actual.mp4")
            calls = []
            refreshed = []

            class FakeApp:
                username = "testbot"
                mention = "@testbot"

                async def get_messages(self, chat_id, msg_id):
                    refreshed.append((chat_id, msg_id))
                    return types.SimpleNamespace(
                        id=msg_id,
                        video=types.SimpleNamespace(
                            file_unique_id="vid_unique",
                            file_name="clip.mp4",
                            duration=15,
                        ),
                        audio=None,
                        voice=None,
                        video_note=None,
                        document=None,
                    )

                async def download_media(self, msg, file_name=None, progress=None):
                    calls.append(file_name)
                    if len(calls) == 1:
                        # Simulate stale file_reference failing after writing a .temp file
                        with open(f"{file_name}.temp", "wb") as fh:
                            fh.write(b"partial")
                        raise RuntimeError("FILE_REFERENCE_EXPIRED")
                    # Attempt 2 succeeds and saves to an alternate filename
                    if progress:
                        await progress(500, 1000)
                        await progress(1000, 1000)
                    with open(alt_saved_path, "wb") as fh:
                        fh.write(b"real-video-bytes-123456")
                    return alt_saved_path

            fake_cfg = types.ModuleType("config")
            fake_cfg.lyrical = {}
            tg_mod, FakeMK = self._load_telegram_module_with_stubs(FakeApp(), fake_cfg)

            edits = []

            class FakeMystic:
                id = 999

                async def edit_text(self, text, **kwargs):
                    edits.append((text, kwargs))

            reply_msg = types.SimpleNamespace(
                id=123,
                video=types.SimpleNamespace(
                    file_unique_id="vid_unique",
                    file_name="VID_2026.05.12 19:39",
                    duration=15,
                ),
                audio=None,
                voice=None,
                video_note=None,
                document=None,
            )
            message = types.SimpleNamespace(
                chat=types.SimpleNamespace(id=-10012345),
                reply_to_message=reply_msg,
            )

            # Verify weird dotted filename is sanitized cleanly
            safe_name = tg_mod.sanitize_media_filename("uid/bad space", "12 19:39", "mp4")
            self.assertEqual(safe_name, "uid_bad_space.mp4")

            api = tg_mod.TeleAPI()
            ok = await api.download({"tg_3": "failed"}, message, FakeMystic(), target_fname)
            self.assertTrue(ok)
            self.assertEqual(len(calls), 2)
            self.assertEqual(refreshed, [(-10012345, 123)])
            self.assertTrue(os.path.isfile(target_fname))
            self.assertEqual(open(target_fname, "rb").read(), b"real-video-bytes-123456")
            self.assertFalse(os.path.exists(f"{target_fname}.temp"))
            # Terminal edit must be 100% quoted card with empty markup (Cancel stripped!)
            final_text, final_kw = edits[-1]
            self.assertIn("100%", final_text)
            self.assertTrue(final_text.startswith("<blockquote>"))
            self.assertIsNotNone(final_kw.get("reply_markup"))
            self.assertEqual(final_kw["reply_markup"].inline_keyboard, [])

    async def test_assistant_fallback_succeeds_and_permanent_failure_strips_cancel_button(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target_fname = os.path.join(tmpdir, "vid_fallback.mp4")

            class AlwaysFailApp:
                username = "testbot"
                mention = "@testbot"

                async def get_messages(self, chat_id, msg_id):
                    return None

                async def download_media(self, msg, file_name=None, progress=None):
                    return None  # Simulates Pyrogram swallowing DC error and returning None

            class GoodAssistant:
                async def get_messages(self, chat_id, msg_id):
                    return types.SimpleNamespace(
                        id=msg_id,
                        video=types.SimpleNamespace(file_unique_id="vid_fallback", file_name="v.mp4"),
                        audio=None,
                        voice=None,
                        video_note=None,
                        document=None,
                    )

                async def download_media(self, msg, file_name=None, progress=None):
                    with open(file_name, "wb") as fh:
                        fh.write(b"assistant-downloaded-video")
                    return file_name

            fake_cfg = types.ModuleType("config")
            fake_cfg.lyrical = {}
            tg_mod, FakeMK = self._load_telegram_module_with_stubs(AlwaysFailApp(), fake_cfg)

            edits = []

            class FakeMystic:
                id = 1001

                async def edit_text(self, text, **kwargs):
                    edits.append((text, kwargs))

            reply_msg = types.SimpleNamespace(
                id=55,
                video=types.SimpleNamespace(file_unique_id="vid_fallback", file_name="v.mp4"),
                audio=None,
                voice=None,
                video_note=None,
                document=None,
            )
            message = types.SimpleNamespace(
                chat=types.SimpleNamespace(id=-10099),
                reply_to_message=reply_msg,
            )

            api = tg_mod.TeleAPI()

            async def _fake_get_assistant(_chat_id):
                return GoodAssistant()

            api._get_assistant_client = _fake_get_assistant
            ok = await api.download({"tg_3": "failed"}, message, FakeMystic(), target_fname)
            self.assertTrue(ok)
            self.assertEqual(open(target_fname, "rb").read(), b"assistant-downloaded-video")

            # Now test total failure (no assistant) -> Cancel button MUST be stripped (empty markup)
            fail_fname = os.path.join(tmpdir, "vid_fail.mp4")
            edits.clear()

            async def _no_assistant(_chat_id):
                return None

            api._get_assistant_client = _no_assistant
            ok2 = await api.download({"tg_3": "failed"}, message, FakeMystic(), fail_fname)
            self.assertFalse(ok2)
            self.assertFalse(os.path.exists(fail_fname))
            final_text, final_kw = edits[-1]
            self.assertTrue(final_text.startswith("<blockquote>"))
            self.assertIn("ᴅᴏᴡɴʟᴏᴀᴅ ғᴀɪʟᴇᴅ", final_text)
            self.assertIsNotNone(final_kw.get("reply_markup"))
            self.assertEqual(final_kw["reply_markup"].inline_keyboard, [])


class PlayProgressSourceGuards(unittest.TestCase):
    def test_play_py_removed_heart_and_uses_quoted_loading_bar(self):
        play_path = os.path.join(BOT_ROOT, "LakshmanMusic", "plugins", "play", "play.py")
        with open(play_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn('LOADING_HEART = "❤️"', src)
        self.assertIn("render_loading_bar", src)

    def test_no_mismatched_underline_bold_tags_in_lang_files(self):
        langs_dir = os.path.join(BOT_ROOT, "strings", "langs")
        for fname in os.listdir(langs_dir):
            if not fname.endswith(".yml"):
                continue
            with open(os.path.join(langs_dir, fname), "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertNotIn("<u><b>", content, f"Mismatched <u><b> tag found in {fname}")
            self.assertNotIn("</b></u>", content, f"Mismatched </b></u> tag found in {fname}")


if __name__ == "__main__":
    unittest.main()
