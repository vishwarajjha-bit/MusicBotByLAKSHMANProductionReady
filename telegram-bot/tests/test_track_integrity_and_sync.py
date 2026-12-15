"""Regression tests preventing wrong-song playback (control panel vs VC mismatch).

Covers:
1. Tight duration validation (±4s..±8s) and embedded YouTube ID tag verification.
2. Multi-word, single-word distinctive, and same-script Unicode title matching (Hindi/Bengali/etc.)
   while allowing cross-script transliterations.
3. Preserving _MediaMismatchError across mirror endpoint retries, skipping poisoned mirrors,
   and never caching unvalidated files in _VALIDATED_LOCAL_CACHE.
4. Canonical YouTube URL passing to secondary API & rejecting mismatched /details vidids.
5. Enforcing expected_duration_sec + expected_title on ALL YouTube.download() callers and
   serializing VC transitions under get_chat_stream_lock(chat_id).
"""

import ast
import os
import re
import sys
import types
import unittest

BOT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_ROOT not in sys.path:
    sys.path.insert(0, BOT_ROOT)


def _import_race_downloader():
    """Import race_downloader cleanly even when an earlier test injected a minimal httpx stub."""
    existing = sys.modules.get("httpx")
    if existing is None or not hasattr(existing, "AsyncClient"):
        fake_httpx = existing if existing is not None else types.ModuleType("httpx")

        class _DummyTimeout:
            def __init__(self, *a, **k):
                pass

        class _DummyLimits:
            def __init__(self, *a, **k):
                pass

        class _DummyAsyncClient:
            def __init__(self, *a, **k):
                self.is_closed = False

        if not hasattr(fake_httpx, "Timeout"):
            fake_httpx.Timeout = _DummyTimeout
        if not hasattr(fake_httpx, "Limits"):
            fake_httpx.Limits = _DummyLimits
        if not hasattr(fake_httpx, "AsyncClient"):
            fake_httpx.AsyncClient = _DummyAsyncClient
        sys.modules["httpx"] = fake_httpx

    import importlib.util

    path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "race_downloader.py")
    spec = importlib.util.spec_from_file_location("race_downloader_integrity_test", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


rd = _import_race_downloader()


class MediaIntegrityValidationTests(unittest.TestCase):
    def test_tight_duration_matches_catches_poisoned_bollywood_tracks(self):
        # 3:30 (210s) song -> tolerance is ±5.25s
        self.assertTrue(rd._duration_matches(210.0, 210))
        self.assertTrue(rd._duration_matches(213.5, 210))
        self.assertTrue(rd._duration_matches(205.5, 210))
        # A 3:45 (225s) or 3:15 (195s) different song MUST be rejected (old ±16.8s tolerance missed this!)
        self.assertFalse(rd._duration_matches(225.0, 210))
        self.assertFalse(rd._duration_matches(195.0, 210))
        # 4:00 (240s) song -> tolerance ±6.0s; 15s diff MUST fail
        self.assertFalse(rd._duration_matches(255.0, 240))
        self.assertTrue(rd._duration_matches(244.0, 240))

    def test_embedded_youtube_id_mismatch_is_rejected_immediately(self):
        self.assertTrue(rd._embedded_vidid_matches({"dQw4w9WgXcQ"}, "dQw4w9WgXcQ"))
        self.assertTrue(rd._embedded_vidid_matches(set(), "dQw4w9WgXcQ"))
        # Different YouTube ID embedded in comment/purl tag MUST fail even if duration matches
        self.assertFalse(rd._embedded_vidid_matches({"BddP6PYo2gs"}, "dQw4w9WgXcQ"))

    def test_metadata_title_matches_handles_single_word_and_unicode_scripts(self):
        # Single-word distinctive title mismatch (old code required >= 2 Latin words and missed this!)
        self.assertFalse(
            rd._metadata_title_matches(
                probed_title="Tera Yaar Hoon Main",
                probed_artist="Arijit Singh",
                expected_title="Kesariya",
            )
        )
        self.assertTrue(
            rd._metadata_title_matches(
                probed_title="Kesariya (From Brahmastra)",
                probed_artist="Arijit Singh",
                expected_title="Kesariya",
            )
        )
        # Same-script non-Latin mismatch (Bengali vs different Bengali song)
        self.assertFalse(
            rd._metadata_title_matches(
                probed_title="ভালোবাসি তোমায় অনেক",
                probed_artist="",
                expected_title="আপন মানুষ চেনা বড় দায়",
            )
        )
        self.assertTrue(
            rd._metadata_title_matches(
                probed_title="আপন মানুষ চেনা বড় দায় - বাউল",
                probed_artist="",
                expected_title="আপন মানুষ চেনা বড় দায়",
            )
        )
        # Same-script Devanagari mismatch
        self.assertFalse(
            rd._metadata_title_matches(
                probed_title="तेरा यार हूँ मैं",
                probed_artist="",
                expected_title="तुम ही हो",
            )
        )
        # Cross-script transliteration MUST NOT false-reject
        self.assertTrue(
            rd._metadata_title_matches(
                probed_title="Tum Hi Ho - Aashiqui 2",
                probed_artist="Arijit Singh",
                expected_title="तुम ही हो",
            )
        )
        # Generic placeholder tags remain allowed
        self.assertTrue(
            rd._metadata_title_matches(
                probed_title="Audio",
                probed_artist="",
                expected_title="Kesariya",
            )
        )


class StructuralGuardTests(unittest.TestCase):
    def test_every_youtube_download_call_passes_expected_metadata(self):
        """Ensure NO YouTube.download() caller can silently skip poisoned-cache validation."""
        caller_files = [
            "LakshmanMusic/utils/stream/stream.py",
            "LakshmanMusic/utils/autoplay_prefetch.py",
            "LakshmanMusic/utils/miniapp_bridge.py",
            "LakshmanMusic/utils/playlists_sync.py",
            "LakshmanMusic/core/call.py",
            "LakshmanMusic/plugins/admins/skip.py",
            "LakshmanMusic/plugins/admins/callback.py",
            "LakshmanMusic/plugins/play/voteskip.py",
        ]
        missing_calls = []
        for rel in caller_files:
            full_path = os.path.join(BOT_ROOT, rel)
            with open(full_path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=full_path)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "download"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "YouTube"
                ):
                    kw_names = {kw.arg for kw in node.keywords if kw.arg}
                    if "expected_duration_sec" not in kw_names or "expected_title" not in kw_names:
                        missing_calls.append(f"{rel}:{node.lineno} missing expected metadata kwargs")
        self.assertEqual(missing_calls, [])

    def test_vc_transition_handlers_all_use_chat_stream_lock(self):
        """Ensure StreamEnded, /skip, callback Skip, and voteskip all serialize with get_chat_stream_lock."""
        required_locked_files = [
            "LakshmanMusic/utils/stream/stream.py",
            "LakshmanMusic/utils/miniapp_bridge.py",
            "LakshmanMusic/core/call.py",
            "LakshmanMusic/plugins/admins/skip.py",
            "LakshmanMusic/plugins/admins/callback.py",
            "LakshmanMusic/plugins/play/voteskip.py",
        ]
        for rel in required_locked_files:
            full_path = os.path.join(BOT_ROOT, rel)
            with open(full_path, "r", encoding="utf-8") as fh:
                src = fh.read()
            self.assertIn(
                "get_chat_stream_lock",
                src,
                f"{rel} must acquire get_chat_stream_lock to prevent control-panel vs VC desync",
            )

    def test_race_downloader_enforces_integrity_validation_and_single_api(self):
        rd_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "race_downloader.py")
        with open(rd_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"-show_streams"', src)
        self.assertIn("_embedded_vidid_matches", src)
        self.assertIn("_duration_matches", src)
        self.assertIn("_metadata_title_matches", src)
        self.assertIn('if status == "verified":', src)
        self.assertNotIn("riteshyt.in", src)

    def test_youtube_py_rejects_mismatched_details_and_resolves_ground_truth_meta(self):
        yt_path = os.path.join(BOT_ROOT, "LakshmanMusic", "platforms", "Youtube.py")
        with open(yt_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("Rejecting mismatched /details vidid", src)
        self.assertIn("await self._fetch_oembed_details(vidid)", src)
        # Ensure Spotify tracks with a resolved vidid go through validated YouTube.download
        stream_path = os.path.join(BOT_ROOT, "LakshmanMusic", "utils", "stream", "stream.py")
        with open(stream_path, "r", encoding="utf-8") as fh:
            stream_src = fh.read()
        self.assertIn("elif spotify and not vidid:", stream_src)


class AsyncMediaMismatchRejectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_mismatched_route_is_rejected_and_falls_back_to_next_single_api_route(self):
        import tempfile

        vid = "dQw4w9WgXcQ"
        rd._VALIDATED_LOCAL_CACHE.clear()

        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, f"{vid}.mp3")
            calls = []

            async def _fake_stream_to_file(_client, endpoint, _params, part_path, **_kwargs):
                calls.append(endpoint)
                with open(part_path, "wb") as fh:
                    if endpoint.endswith("/download"):
                        fh.write(b"ID3" + b"B" * 4096)
                    else:
                        fh.write(b"\x00\x00\x00\x20ftypM4A " + b"G" * 4096)
                return True

            async def _fake_validate(path, **_kwargs):
                with open(path, "rb") as fh:
                    data = fh.read(16)
                if data.startswith(b"ID3"):
                    return False, "duration mismatch: got 140.0s, expected ~213s"
                return True, "verified"

            orig_stream = rd._stream_to_file
            orig_val = rd._validate_downloaded_media
            orig_url = rd.get_api_url
            orig_key = rd.get_api_key
            try:
                rd._stream_to_file = _fake_stream_to_file
                rd._validate_downloaded_media = _fake_validate
                rd.get_api_url = lambda: "https://api.example.com"
                rd.get_api_key = lambda: "TEST_KEY"

                won_path, src = await rd._run_race_download_media(
                    vid,
                    target,
                    dl_type="audio",
                    yt_url=f"https://www.youtube.com/watch?v={vid}",
                    expected_duration_sec=213,
                    expected_title="Never Gonna Give You Up",
                )
                self.assertEqual(won_path, target)
                self.assertEqual(src, "https://api.example.com")
                self.assertEqual(
                    calls,
                    [
                        "https://api.example.com/download",
                        f"https://api.example.com/api/musicbot/play/{vid}",
                    ],
                )
                self.assertTrue(rd.is_validated_local_media(target, "audio"))
            finally:
                rd._stream_to_file = orig_stream
                rd._validate_downloaded_media = orig_val
                rd.get_api_url = orig_url
                rd.get_api_key = orig_key


if __name__ == "__main__":
    unittest.main()
