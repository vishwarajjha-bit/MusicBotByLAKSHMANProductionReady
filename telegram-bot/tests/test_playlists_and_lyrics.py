"""Unit tests for Cloud Playlists (User Recents 10, Group Recents 15, share links) & DM Lyrics helpers."""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path

BOT_ROOT = Path(__file__).resolve().parents[1]
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, BOT_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if "LakshmanMusic" not in sys.modules:
    pkg = types.ModuleType("LakshmanMusic")
    pkg.__path__ = [str(BOT_ROOT / "LakshmanMusic")]
    sys.modules["LakshmanMusic"] = pkg
if "LakshmanMusic.utils" not in sys.modules:
    upkg = types.ModuleType("LakshmanMusic.utils")
    upkg.__path__ = [str(BOT_ROOT / "LakshmanMusic" / "utils")]
    sys.modules["LakshmanMusic.utils"] = upkg

# Provide a lightweight stub for httpx only if unavailable in test interpreter
if "httpx" not in sys.modules:
    try:
        import httpx  # noqa: F401
    except ImportError:
        sys.modules["httpx"] = types.ModuleType("httpx")

playlists_sync = _load_module("LakshmanMusic.utils.playlists_sync", "LakshmanMusic/utils/playlists_sync.py")
lyrics_dm = _load_module("LakshmanMusic.utils.lyrics_dm", "LakshmanMusic/utils/lyrics_dm.py")


class PlaylistsSyncTests(unittest.TestCase):
    def _track(self, n: int) -> dict:
        return {
            "id": f"yt-vid{n:08d}",
            "vidid": f"vid{n:08d}",
            "title": f"Song Number {n}",
            "artist": f"Artist {n}",
            "duration": 180 + n,
        }

    def test_user_recents_strict_10_fifo_eviction_and_dedup(self):
        self.assertEqual(playlists_sync.USER_RECENTS_LIMIT, 10)
        recents = []
        for i in range(1, 14):
            recents = playlists_sync.push_recent_track(recents, self._track(i), playlists_sync.USER_RECENTS_LIMIT)

        self.assertEqual(len(recents), 10)
        # Most recent at index 0, oldest (1, 2, 3) evicted from tail
        self.assertEqual(recents[0]["title"], "Song Number 13")
        self.assertEqual(recents[-1]["title"], "Song Number 4")

        # Re-requesting Song Number 6 moves it to the top without creating duplicates
        recents = playlists_sync.push_recent_track(recents, self._track(6), playlists_sync.USER_RECENTS_LIMIT)
        self.assertEqual(len(recents), 10)
        self.assertEqual(recents[0]["title"], "Song Number 6")
        titles = [t["title"] for t in recents]
        self.assertEqual(titles.count("Song Number 6"), 1)

    def test_group_recents_strict_15_fifo_eviction(self):
        self.assertEqual(playlists_sync.GROUP_RECENTS_LIMIT, 15)
        recents = []
        for i in range(1, 21):
            recents = playlists_sync.push_recent_track(recents, self._track(i), playlists_sync.GROUP_RECENTS_LIMIT)

        self.assertEqual(len(recents), 15)
        self.assertEqual(recents[0]["title"], "Song Number 20")
        self.assertEqual(recents[-1]["title"], "Song Number 6")

    def test_extract_ondine_playlist_id_supports_all_share_formats(self):
        self.assertEqual(playlists_sync.extract_ondine_playlist_id("pl_Abc123XyZ"), "Abc123XyZ")
        self.assertEqual(
            playlists_sync.extract_ondine_playlist_id("https://t.me/OndineMusicBot?start=pl_9xK2mP7q"),
            "9xK2mP7q",
        )
        self.assertEqual(
            playlists_sync.extract_ondine_playlist_id("https://t.me/OndineMusicBot/app?startapp=pl_HelloWorld9"),
            "HelloWorld9",
        )
        self.assertEqual(
            playlists_sync.extract_ondine_playlist_id("https://ondine.example.com/?pl=MyShareId1"),
            "MyShareId1",
        )
        self.assertEqual(
            playlists_sync.extract_ondine_playlist_id("/play https://t.me/OndineBot?start=pl_Share7788"),
            "Share7788",
        )
        self.assertIsNone(playlists_sync.extract_ondine_playlist_id("https://youtu.be/dQw4w9WgXcQ"))
        self.assertIsNone(playlists_sync.extract_ondine_playlist_id("Kesariya Arijit Singh"))

    def test_build_share_link_and_format_card(self):
        urls = playlists_sync.build_playlist_share_link("pl_Mix9988", bot_username="@OndineBot")
        self.assertEqual(urls["token"], "pl_Mix9988")
        self.assertEqual(urls["telegramLink"], "https://t.me/OndineBot?start=pl_Mix9988")
        self.assertEqual(urls["playCommand"], "/play https://t.me/OndineBot?start=pl_Mix9988")

        card = playlists_sync.format_playlist_card_html(
            "Late Night <Drive>",
            "Custom Playlist",
            [self._track(1), self._track(2)],
            share_link=urls["telegramLink"],
        )
        self.assertIn("Late Night &lt;Drive&gt;", card)
        self.assertIn("/play https://t.me/OndineBot?start=pl_Mix9988", card)
        self.assertTrue(card.startswith("<blockquote>") and card.endswith("</blockquote>"))

    def test_personal_mode_miniapp_url_and_admin_only_vc_playlist_gate(self):
        # Personal Mode Mini App URL generation (startapp in groups, ?pl= for DM WebApp button)
        self.assertEqual(
            playlists_sync.build_playlist_miniapp_url(
                "Mix9988",
                bot_username="@OndineBot",
                mini_app_short_name="app",
                mini_app_url="https://ondine.example.com",
            ),
            "https://t.me/OndineBot/app?startapp=pl_Mix9988",
        )
        self.assertEqual(
            playlists_sync.build_playlist_miniapp_url(
                "pl_Mix9988",
                bot_username="@OndineBot",
                mini_app_short_name="app",
                mini_app_url="https://ondine.example.com",
                for_webapp_button=True,
            ),
            "https://ondine.example.com?pl=pl_Mix9988",
        )

        # Normal group member CANNOT directly play/queue full playlists into VC
        self.assertFalse(
            playlists_sync.is_vc_playlist_admin_status(
                1001,
                owner_id=9999,
                sudoers={8888},
                member_status="ChatMemberStatus.MEMBER",
                is_auth_user=False,
            )
        )
        # Group Admin, Owner, Sudoer, Auth User, and Anonymous Group Admin CAN
        self.assertTrue(
            playlists_sync.is_vc_playlist_admin_status(
                1002,
                owner_id=9999,
                sudoers={8888},
                member_status="ChatMemberStatus.ADMINISTRATOR",
            )
        )
        self.assertTrue(
            playlists_sync.is_vc_playlist_admin_status(
                1003,
                owner_id=9999,
                sudoers={8888},
                member_status="ChatMemberStatus.MEMBER",
                is_auth_user=True,
            )
        )
        self.assertTrue(
            playlists_sync.is_vc_playlist_admin_status(
                9999,
                owner_id=9999,
                sudoers={8888},
                member_status="ChatMemberStatus.MEMBER",
            )
        )
        self.assertTrue(
            playlists_sync.is_vc_playlist_admin_status(
                None,
                is_anonymous_group_admin=True,
            )
        )

    def test_toggle_saved_track_list_adds_dedups_toggles_off_and_caps(self):
        saved_flag, items = playlists_sync.toggle_saved_track_list([], self._track(1), limit=3)
        self.assertTrue(saved_flag)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Song Number 1")

        # Add more tracks up to cap=3
        saved_flag, items = playlists_sync.toggle_saved_track_list(items, self._track(2), limit=3)
        self.assertTrue(saved_flag)
        saved_flag, items = playlists_sync.toggle_saved_track_list(items, self._track(3), limit=3)
        self.assertTrue(saved_flag)
        saved_flag, items = playlists_sync.toggle_saved_track_list(items, self._track(4), limit=3)
        self.assertTrue(saved_flag)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["title"], "Song Number 4")

        # Tapping Save again on Song Number 4 toggles it OFF
        saved_flag, items = playlists_sync.toggle_saved_track_list(items, self._track(4), limit=3)
        self.assertFalse(saved_flag)
        self.assertEqual(len(items), 2)
        self.assertTrue(all(x["title"] != "Song Number 4" for x in items))

    def test_now_playing_play_markup_contains_save_and_lyrics_callbacks(self):
        src = (BOT_ROOT / "LakshmanMusic/utils/inline/play.py").read_text(encoding="utf-8")
        self.assertIn('callback_data=f"NPSave|{chat_id}"', src)
        self.assertIn('callback_data=f"NPLyrics|{chat_id}"', src)
        save_plugin = (BOT_ROOT / "LakshmanMusic/plugins/misc/now_playing_save.py").read_text(encoding="utf-8")
        self.assertIn(r'^NPSave\|(-?\d+)$', save_plugin)
        self.assertIn("toggle_user_saved_track", save_plugin)


class LyricsDmTests(unittest.TestCase):
    def test_clean_song_title_strips_youtube_noise_and_splits_artist(self):
        title, artist = lyrics_dm.clean_song_title_for_lyrics(
            "Arijit Singh - Kesariya (Official Video) | Brahmastra | T-Series"
        )
        self.assertEqual(artist, "Arijit Singh")
        self.assertEqual(title, "Kesariya")

        title2, artist2 = lyrics_dm.clean_song_title_for_lyrics(
            "Blinding Lights [Official Music Video] (4K)"
        )
        self.assertEqual(title2, "Blinding Lights")
        self.assertEqual(artist2, "")

    def test_format_lyrics_dm_chunks_strips_lrc_and_splits_long_text(self):
        lrc = "\n".join(f"[00:{i % 60:02d}.00] Lyric line number {i} <love & echo>" for i in range(1, 90))
        chunks = lyrics_dm.format_lyrics_dm_chunks("Kesariya", "Arijit Singh", lrc, max_len=1200)
        self.assertGreater(len(chunks), 1)
        for ch in chunks:
            self.assertNotIn("[00:", ch)
            self.assertIn("&lt;love &amp; echo&gt;", ch)
            self.assertIn("<blockquote>", ch)
            self.assertIn("</blockquote>", ch)

    def test_pending_dm_lyrics_one_time_and_expiry(self):
        token = lyrics_dm.store_pending_dm_lyrics(["<blockquote>Line 1</blockquote>"], ttl_sec=60.0, now=1000.0)
        self.assertTrue(len(token) >= 6)
        # Valid read consumes token
        chunks = lyrics_dm.pop_pending_dm_lyrics(token, now=1010.0)
        self.assertEqual(chunks, ["<blockquote>Line 1</blockquote>"])
        # Second read returns None
        self.assertIsNone(lyrics_dm.pop_pending_dm_lyrics(token, now=1011.0))

        # Expired token returns None
        expired_tok = lyrics_dm.store_pending_dm_lyrics(["<blockquote>Old</blockquote>"], ttl_sec=30.0, now=2000.0)
        self.assertIsNone(lyrics_dm.pop_pending_dm_lyrics(expired_tok, now=2050.0))


if __name__ == "__main__":
    unittest.main()
