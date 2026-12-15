"""
Per-Chat Download Lifecycle Manager & Safe Temp File Cleaner for LakshmanMusic.

1. Download Cancellation & Concurrency Coordination:
   - Tracks all active download tasks per `chat_id` alongside a monotonic stop generation.
   - `/end` / `/stop` / `Lakshman.stop_stream` immediately cancels every in-flight download task
     for that chat, closes live progress bars, cleans up downloading status messages, and
     guarantees cancelled downloads never join VC or enqueue afterwards.
   - Coordinates parallel downloads in the same group so a second `/play` or `/vplay` starts
     downloading immediately in parallel while preserving Song #1's VC join priority when idle.

2. Safe Temp File Cleanup (Preserving Session Recovery):
   - Sweeps stale media, thumbnails, `.part`, `.ytdl`, and `.race_*` temp files from
     `downloads/`, `cache/`, `raw_files/`, `temp/`, and loose temp files in cwd.
   - Strictly protects session recovery files (`restart_recovery_backup.json`, `*recovery*.json`,
     `*.session*`, `.env*`, `cookies.txt`, `log.txt`) and any file still referenced in active
     queues (`db`) or autoplay preloads.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Dict, Iterable, Optional, Set, Tuple

LOGGER = logging.getLogger(__name__)

# chat_id -> monotonic counter bumped on every /end, /stop, stop_stream, or stop_stream_force
_CHAT_STOP_GENERATION: Dict[int, int] = {}

# chat_id -> {token_id: {"task": Task, "mystic": Any, "progress_ctrl": Any, "label": str, "gen": int}}
_CHAT_ACTIVE_DOWNLOADS: Dict[int, Dict[int, Dict[str, Any]]] = {}

# chat_id -> Event while the first song on an idle chat is downloading/joining VC
_CHAT_PENDING_STARTERS: Dict[int, asyncio.Event] = {}

_TOKEN_SEQ = 0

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


def get_chat_stop_generation(chat_id: int) -> int:
    return int(_CHAT_STOP_GENERATION.get(int(chat_id), 0))


def bump_chat_stop_generation(chat_id: int) -> int:
    cid = int(chat_id)
    nxt = int(_CHAT_STOP_GENERATION.get(cid, 0)) + 1
    _CHAT_STOP_GENERATION[cid] = nxt
    return nxt


def is_chat_stop_stale(chat_id: int, start_gen: int) -> bool:
    return get_chat_stop_generation(chat_id) != int(start_gen)


def has_active_chat_downloads(chat_id: int) -> bool:
    cid = int(chat_id)
    entries = _CHAT_ACTIVE_DOWNLOADS.get(cid)
    if not entries:
        return False
    stale_tokens = [
        tok
        for tok, info in entries.items()
        if info.get("task") is None or info["task"].done()
    ]
    for tok in stale_tokens:
        entries.pop(tok, None)
    if not entries:
        _CHAT_ACTIVE_DOWNLOADS.pop(cid, None)
        return False
    return True


def register_chat_download(
    chat_id: int,
    task: Optional[asyncio.Task] = None,
    *,
    mystic: Any = None,
    progress_ctrl: Any = None,
    label: str = "",
) -> Tuple[int, int]:
    """Register an active download task for `chat_id`. Returns `(token_id, start_gen)`."""
    global _TOKEN_SEQ
    cid = int(chat_id)
    if task is None:
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None
    _TOKEN_SEQ += 1
    token_id = _TOKEN_SEQ
    start_gen = get_chat_stop_generation(cid)
    bucket = _CHAT_ACTIVE_DOWNLOADS.setdefault(cid, {})
    bucket[token_id] = {
        "task": task,
        "mystic": mystic,
        "progress_ctrl": progress_ctrl,
        "label": str(label or ""),
        "gen": start_gen,
    }
    return token_id, start_gen


def update_chat_download(
    chat_id: int,
    token_id: int,
    *,
    mystic: Any = None,
    progress_ctrl: Any = None,
) -> None:
    cid = int(chat_id)
    entry = (_CHAT_ACTIVE_DOWNLOADS.get(cid) or {}).get(token_id)
    if not entry:
        return
    if mystic is not None:
        entry["mystic"] = mystic
    if progress_ctrl is not None:
        entry["progress_ctrl"] = progress_ctrl


def unregister_chat_download(chat_id: int, token_id: int) -> None:
    cid = int(chat_id)
    bucket = _CHAT_ACTIVE_DOWNLOADS.get(cid)
    if not bucket:
        return
    bucket.pop(token_id, None)
    if not bucket:
        _CHAT_ACTIVE_DOWNLOADS.pop(cid, None)


def claim_pending_starter(chat_id: int) -> Tuple[bool, asyncio.Event]:
    """
    Coordinate parallel downloads on an idle chat:
    - First song returns `(True, event)` and owns the initial VC join slot.
    - Subsequent songs arriving while Song #1 is still downloading return `(False, event)` so
      they download IMMEDIATELY in parallel and then enqueue right after Song #1 joins (or join
      VC themselves if Song #1 fails).
    """
    cid = int(chat_id)
    existing = _CHAT_PENDING_STARTERS.get(cid)
    if existing is not None and not existing.is_set():
        return False, existing
    ev = asyncio.Event()
    _CHAT_PENDING_STARTERS[cid] = ev
    return True, ev


def get_pending_starter(chat_id: int) -> Optional[asyncio.Event]:
    ev = _CHAT_PENDING_STARTERS.get(int(chat_id))
    if ev is not None and not ev.is_set():
        return ev
    return None


def release_pending_starter(chat_id: int, event: Optional[asyncio.Event]) -> None:
    cid = int(chat_id)
    if event is not None:
        event.set()
    if event is None or _CHAT_PENDING_STARTERS.get(cid) is event:
        cur = _CHAT_PENDING_STARTERS.pop(cid, None)
        if cur is not None:
            cur.set()


async def _cleanup_cancelled_mystic(mystic: Any, delete_mystic: bool = True) -> None:
    if mystic is None:
        return
    if delete_mystic:
        try:
            await mystic.delete()
            return
        except Exception:
            pass
    try:
        await mystic.edit_text("🛑 <b>ᴅᴏᴡɴʟᴏᴀᴅ ᴄᴀɴᴄᴇʟʟᴇᴅ (/end).</b>")
    except Exception:
        pass


def cancel_chat_downloads(
    chat_id: int,
    *,
    reason: str = "Stopped",
    delete_mystic: bool = True,
) -> int:
    """
    Immediately abort all active/queued downloads for `chat_id` (e.g. on `/end` or `/stop`).
    Returns the number of tasks cancelled.
    """
    cid = int(chat_id)
    bump_chat_stop_generation(cid)
    release_pending_starter(cid, None)

    bucket = _CHAT_ACTIVE_DOWNLOADS.pop(cid, None)
    if not bucket:
        return 0

    try:
        current_task = asyncio.current_task()
    except RuntimeError:
        current_task = None

    cancelled_count = 0
    for info in list(bucket.values()):
        ctrl = info.get("progress_ctrl")
        if ctrl is not None:
            try:
                ctrl.close()
            except Exception:
                pass
        task = info.get("task")
        if task is not None and task is not current_task and not task.done():
            try:
                task.cancel()
                cancelled_count += 1
            except Exception:
                pass
        mystic = info.get("mystic")
        if mystic is not None:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(_cleanup_cancelled_mystic(mystic, delete_mystic=delete_mystic))
            except RuntimeError:
                pass

    if cancelled_count > 0:
        LOGGER.info(
            "Cancelled %d active download(s) for chat %s (%s)",
            cancelled_count,
            cid,
            reason,
        )
    return cancelled_count


# ---------------------------------------------------------------------------
# Safe Temp File Cleanup (Strictly Preserves Session Recovery & Active Media)
# ---------------------------------------------------------------------------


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


def collect_active_media_paths(
    db_map: Optional[Dict[int, Any]] = None,
    preloaded_map: Optional[Dict[int, Any]] = None,
) -> Set[str]:
    """Collect canonical realpaths of all local media files currently playing, queued, or preloaded."""
    active: Set[str] = set()

    if db_map is None:
        try:
            from LakshmanMusic.misc import db as _db

            db_map = _db
        except Exception:
            db_map = {}

    if preloaded_map is None:
        try:
            from LakshmanMusic.utils.autoplay_prefetch import PRELOADED_AUTOPLAY as _pre

            preloaded_map = _pre
        except Exception:
            preloaded_map = {}

    for queue_items in list((db_map or {}).values()):
        if not queue_items:
            continue
        for item in list(queue_items):
            if not isinstance(item, dict):
                continue
            for key in ("file", "fx_path"):
                val = str(item.get(key) or "").strip()
                if val and not val.startswith(("http://", "https://", "vid_", "live_", "index_")):
                    try:
                        active.add(os.path.realpath(val))
                    except Exception:
                        pass

    for entry in list((preloaded_map or {}).values()):
        if not isinstance(entry, dict):
            continue
        val = str(entry.get("file_path") or "").strip()
        if val and not val.startswith(("http://", "https://", "vid_", "live_", "index_")):
            try:
                active.add(os.path.realpath(val))
            except Exception:
                pass

    return active


def cleanup_chat_media_files(
    entries: Optional[Iterable[Dict[str, Any]]],
    *,
    other_active_paths: Optional[Set[str]] = None,
) -> int:
    """Delete local downloaded media files for a stopped chat if not referenced by any other chat."""
    if not entries:
        return 0
    keep = other_active_paths if other_active_paths is not None else collect_active_media_paths()
    deleted = 0
    seen: Set[str] = set()
    for item in list(entries):
        if not isinstance(item, dict):
            continue
        for key in ("file", "fx_path"):
            raw = str(item.get(key) or "").strip()
            if not raw or raw.startswith(("http://", "https://", "vid_", "live_", "index_")):
                continue
            if is_protected_recovery_or_session_path(raw):
                continue
            try:
                real = os.path.realpath(raw)
            except Exception:
                continue
            if real in seen or real in keep:
                continue
            seen.add(real)
            if os.path.isfile(real):
                try:
                    os.remove(real)
                    deleted += 1
                except OSError:
                    pass
    return deleted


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


async def periodic_temp_cleanup_loop(
    interval_sec: float = 900.0,
    max_age_sec: float = 600.0,
) -> None:
    """Background sweeper that periodically removes stale unreferenced temp files."""
    while True:
        try:
            await asyncio.sleep(max(60.0, float(interval_sec)))
            active = collect_active_media_paths()
            stats = await asyncio.to_thread(
                cleanup_temp_files,
                base_dir=".",
                max_age_sec=max_age_sec,
                active_paths=active,
                clean_root_temp=True,
            )
            if stats["deleted_files"] > 0:
                LOGGER.info(
                    "Auto temp cleanup removed %d stale file(s) (%.1f MB freed)",
                    stats["deleted_files"],
                    stats["freed_bytes"] / (1024.0 * 1024.0),
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.debug("Periodic temp cleanup error: %s", exc)
