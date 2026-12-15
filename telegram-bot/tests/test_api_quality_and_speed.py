"""Tests for permanent yt-dlp removal, HD video quality upgrades, faster hedges, and VPS cleanup script."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BOT_ROOT = Path(__file__).resolve().parents[1]
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))


def _load_rd():
    path = BOT_ROOT / "LakshmanMusic" / "platforms" / "race_downloader.py"
    spec = importlib.util.spec_from_file_location("test_api_quality_speed_rd", str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["test_api_quality_speed_rd"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestPermanentYtdlpRemovalAndCleanup(unittest.TestCase):
    def test_zero_ytdlp_imports_or_cli_references_in_runtime_code(self):
        pattern = re.compile(r"\bimport\s+yt_dlp\b|\bfrom\s+yt_dlp\b|yt-dlp|ytdlp", re.IGNORECASE)
        offenders = []
        for py_file in (BOT_ROOT / "LakshmanMusic").rglob("*.py"):
            txt = py_file.read_text(encoding="utf-8", errors="ignore")
            for idx, line in enumerate(txt.splitlines(), 1):
                if pattern.search(line):
                    offenders.append(f"{py_file.relative_to(BOT_ROOT)}:{idx}: {line.strip()}")
        self.assertEqual(offenders, [], f"Found lingering yt-dlp references:\n" + "\n".join(offenders))

        pyproject = (BOT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn("yt-dlp", pyproject.lower())

    def test_legacy_warp_and_ytdlp_scripts_are_removed(self):
        old_setup = BOT_ROOT / "scripts" / "setup_ytdlp_warp_pot.sh"
        cleanup = BOT_ROOT / "scripts" / "cleanup_warp_pot_ytdlp.sh"
        self.assertFalse(old_setup.exists(), "setup_ytdlp_warp_pot.sh must be removed")
        self.assertFalse(cleanup.exists(), "cleanup_warp_pot_ytdlp.sh must be removed")


class TestHdVideoQualityAndSpeed(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.rd = _load_rd()

    def tearDown(self):
        self.rd._PROBED_VIDEO_HEIGHT.clear()
        self.rd._VALIDATED_LOCAL_CACHE.clear()

    async def test_single_api_upgrades_360p_download_to_hd_via_extract(self):
        called_endpoints = []

        async def _fake_stream_to_file(_client, endpoint, params, part_path, **_kwargs):
            called_endpoints.append((endpoint, dict(params or {})))
            if endpoint.endswith("/download"):
                with open(part_path, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x20ftypisom" + b"S" * 4096)
                self.rd._record_probed_video_height(part_path, 360)
                return True
            if endpoint.endswith("/api/platform/extract"):
                with open(part_path, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x20ftypisom" + b"H" * 4096)
                self.rd._record_probed_video_height(part_path, 720)
                return True
            return False

        with tempfile.TemporaryDirectory() as tmp:
            part = os.path.join(tmp, "single_hd.mp4.part")
            with (
                patch.object(self.rd, "get_api_url", return_value="https://api.example.com"),
                patch.object(self.rd, "get_api_key", return_value="TEST_KEY"),
                patch.object(self.rd, "_stream_to_file", side_effect=_fake_stream_to_file),
                patch.object(self.rd, "_validate_downloaded_media", AsyncMock(return_value=(True, "verified"))),
            ):
                out, src = await self.rd._download_from_single_api(
                    "G8PU1HjZZj4",
                    "video",
                    part,
                    yt_url="https://www.youtube.com/watch?v=G8PU1HjZZj4",
                )
                self.assertEqual(out, part)
                self.assertIn("verified", str(src))
                with open(part, "rb") as fh:
                    self.assertIn(b"HHHH", fh.read())
                self.assertEqual(self.rd._get_probed_video_height(part), 720)

        self.assertTrue(any(ep.endswith("/api/platform/extract") for ep, _ in called_endpoints))

    async def test_single_api_restores_sd_backup_if_hd_extract_fails(self):
        async def _fake_stream_to_file(_client, endpoint, params, part_path, **_kwargs):
            if endpoint.endswith("/download") and (params or {}).get("quality") == "720":
                with open(part_path, "wb") as fh:
                    fh.write(b"\x00\x00\x00\x20ftypisom" + b"S" * 4096)
                self.rd._record_probed_video_height(part_path, 360)
                return True
            raise RuntimeError("extract unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            part = os.path.join(tmp, "single_sd_fallback.mp4.part")
            with (
                patch.object(self.rd, "get_api_url", return_value="https://api.example.com"),
                patch.object(self.rd, "get_api_key", return_value="TEST_KEY"),
                patch.object(self.rd, "_stream_to_file", side_effect=_fake_stream_to_file),
                patch.object(self.rd, "_validate_downloaded_media", AsyncMock(return_value=(True, "verified"))),
            ):
                out, src = await self.rd._download_from_single_api(
                    "G8PU1HjZZj4",
                    "video",
                    part,
                    yt_url="https://www.youtube.com/watch?v=G8PU1HjZZj4",
                )
                self.assertEqual(out, part)
                self.assertIn("verified", str(src))
                with open(part, "rb") as fh:
                    self.assertIn(b"SSSS", fh.read())
                self.assertEqual(self.rd._get_probed_video_height(part), 360)


if __name__ == "__main__":
    unittest.main()
