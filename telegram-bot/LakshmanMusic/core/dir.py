#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from __future__ import annotations

import os
import time
from typing import Dict, Optional, Set, Tuple

from ..log import LOGGER

TEMP_DIRS: Tuple[str, ...] = ("downloads", "cache", "raw_files", "temp")

# Files that MUST NEVER be deleted by temp cleanup (session recovery, Pyrogram sessions, config)
PROTECTED_FILENAMES: Set[str] = {
    "restart_recovery_backup.json",
    ".env",
    ".env.local",
    ".env.production",
    ".env.example",
    "cookies.txt",
    "log.txt",
    "config.py",
    "requirements.txt",
    "package.json",
    "package-lock.json",
}

PROTECTED_EXTENSIONS: Tuple[str, ...] = (
    ".session",
    ".session-journal",
    ".session-wal",
    ".session-shm",
)

PROTECTED_DIR_NAMES: Set[str] = {
    ".git",
    "lakshmansession",
    "cookies",
    "lakshmanmusic",
    "strings",
    "tests",
    "assets",
    "venv",
    ".venv",
    "node_modules",
}

ROOT_TEMP_EXTENSIONS: Tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".part",
    ".ytdl",
    ".tmp",
)


def is_protected_recovery_or_session_path(path: str) -> bool:
    """Return True if `path` belongs to session recovery, Pyrogram sessions, config, or source."""
    if not path:
        return True
    norm = os.path.normpath(str(path))
    base = os.path.basename(norm)
    low_base = base.lower()

    if low_base in PROTECTED_FILENAMES:
        return True
    if low_base.endswith(PROTECTED_EXTENSIONS):
        return True
    # Protect any restart/session recovery JSON/SQLite snapshot file anywhere
    if (
        ("recovery" in low_base or "session" in low_base)
        and low_base.endswith((".json", ".db", ".sqlite", ".sqlite3", ".bak"))
    ):
        return True

    parts = [p.lower() for p in norm.replace("\\", "/").split("/") if p]
    for seg in parts[:-1]:
        if seg in PROTECTED_DIR_NAMES:
            return True
    return False


def cleanup_temp_files(
    *,
    base_dir: str = ".",
    max_age_sec: float = 0.0,
    active_paths: Optional[Set[str]] = None,
    clean_root_temp: bool = True,
) -> Dict[str, int]:
    """
    Delete stale temporary files across temp folders (`downloads/`, `cache/`, `raw_files/`,
    `temp/`) and stray root-level temp artifacts, while strictly preserving:
      - Session recovery snapshots (`restart_recovery_backup.json`, `*recovery*.json`, etc.)
      - Pyrogram session files (`*.session*`)
      - Config/auth files (`.env*`, `cookies.txt`, `log.txt`)
      - Any media file currently active/queued/preloaded in `active_paths`.
    """
    keep_paths: Set[str] = set()
    if active_paths:
        for p in active_paths:
            try:
                keep_paths.add(os.path.realpath(p))
            except Exception:
                pass

    now_ts = time.time()
    deleted_files = 0
    freed_bytes = 0

    def _try_remove_file(fpath: str, age_limit: float) -> None:
        nonlocal deleted_files, freed_bytes
        if is_protected_recovery_or_session_path(fpath):
            return
        try:
            real = os.path.realpath(fpath)
        except Exception:
            return
        if real in keep_paths:
            return
        try:
            st = os.stat(fpath)
        except OSError:
            return
        if age_limit > 0.0 and (now_ts - st.st_mtime) < age_limit:
            return
        try:
            os.remove(fpath)
            deleted_files += 1
            freed_bytes += int(st.st_size or 0)
        except OSError:
            pass

    for folder_name in TEMP_DIRS:
        folder_path = os.path.join(base_dir, folder_name)
        if not os.path.isdir(folder_path):
            continue
        for root, dirs, files in os.walk(folder_path, topdown=False):
            for fname in files:
                fpath = os.path.join(root, fname)
                low_name = fname.lower()
                is_partial = (
                    low_name.startswith(".race_")
                    or low_name.endswith((".part", ".ytdl", ".tmp"))
                )
                age_limit = (
                    min(max_age_sec, 300.0)
                    if (is_partial and max_age_sec > 0.0)
                    else max_age_sec
                )
                _try_remove_file(fpath, age_limit)
            for dname in dirs:
                dpath = os.path.join(root, dname)
                if dname.lower() in PROTECTED_DIR_NAMES:
                    continue
                try:
                    if not os.listdir(dpath):
                        os.rmdir(dpath)
                except OSError:
                    pass

    # Ensure required working temp folders always exist
    for required in ("downloads", "cache"):
        req_path = os.path.join(base_dir, required)
        try:
            os.makedirs(req_path, exist_ok=True)
        except OSError:
            pass

    # Clean stray root-level temp artifacts (thumbnails, .race_*, .part, .ytdl, .tmp)
    # while NEVER touching restart_recovery_backup.json, *.session*, .env*, cookies, or code.
    if clean_root_temp and os.path.isdir(base_dir):
        try:
            for entry in os.listdir(base_dir):
                fpath = os.path.join(base_dir, entry)
                if not os.path.isfile(fpath):
                    continue
                low = entry.lower()
                if is_protected_recovery_or_session_path(fpath):
                    continue
                if low.startswith(".race_") or low.endswith(ROOT_TEMP_EXTENSIONS):
                    _try_remove_file(fpath, max_age_sec)
        except OSError:
            pass

    return {"deleted_files": deleted_files, "freed_bytes": freed_bytes}


def dirr():
    """Startup directory initializer & stale temp cleaner (stdlib-only, safe before app init)."""
    stats = cleanup_temp_files(base_dir=".", max_age_sec=0.0, clean_root_temp=True)
    LOGGER(__name__).info(
        "Directories Updated (cleaned %d stale temp file(s), session recovery preserved).",
        stats.get("deleted_files", 0),
    )
