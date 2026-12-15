"""
Per-group queue moderation controls & ephemeral message auto-clean utilities.

Features:
1. `/queuelimit <number | off>` — Caps how many upcoming songs a single user
   (applies to both normal members AND admins) can hold in the active queue.
2. `/dplay on | off` — Duplicate Play toggle (default ON = duplicates allowed;
   OFF = blocks adding tracks already playing or queued in the group VC).
3. `schedule_ephemeral_delete(...)` — Auto-deletes ephemeral control status
   messages (skip, pause, resume, seek, speed, loop, shuffle, fx, sleep, stop)
   after 18 seconds while leaving Queue cards and Now Playing cards untouched.
"""

from __future__ import annotations

import asyncio
import html
import re
from typing import Any, Iterable, Sequence

from LakshmanMusic.utils.font import small_caps

DEFAULT_EPHEMERAL_DELETE_DELAY: float = 18.0
MIN_QUEUELIMIT: int = 1
MAX_QUEUELIMIT: int = 25
QUEUELIMIT_CYCLE: tuple[int, ...] = (0, 1, 2, 3, 5)

_IGNORED_VIDIDS = frozenset(
    {
        "",
        "none",
        "null",
        "telegram",
        "soundcloud",
        "index_url",
        "file",
        "live",
        "local",
        "stream",
    }
)
_BRACKET_NOISE_RE = re.compile(
    r"[\(\[\{][^)\]\}]*(official|video|audio|lyrics?|hd|4k|full\s*song|mv|visualizer|music\s*video|status)[^)\]\}]*[\)\]\}]",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _safe_html(val: Any) -> str:
    return html.escape(str(val or ""), quote=False)


def _strip_tags(val: Any) -> str:
    return _HTML_TAG_RE.sub("", str(val or "")).strip().lower()


def parse_queuelimit_arg(raw: str | int | None) -> int | None:
    """Parse `/queuelimit` argument -> 0 (off), 1..25 (limit), or None if invalid."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        if raw == 0:
            return 0
        if MIN_QUEUELIMIT <= raw <= MAX_QUEUELIMIT:
            return raw
        return None
    token = str(raw).strip().lower()
    if not token:
        return None
    if token in ("off", "0", "disable", "disabled", "none", "unlimited", "false", "no", "clear"):
        return 0
    if token.isdigit():
        num = int(token)
        if MIN_QUEUELIMIT <= num <= MAX_QUEUELIMIT:
            return num
    return None


def cycle_queuelimit_value(current: int | None) -> int:
    """Cycle queue limit cleanly in unified /settings: Off -> 1 -> 2 -> 3 -> 5 -> Off."""
    try:
        cur = max(0, int(current or 0))
    except (TypeError, ValueError):
        cur = 0
    if cur in QUEUELIMIT_CYCLE:
        idx = QUEUELIMIT_CYCLE.index(cur)
        return QUEUELIMIT_CYCLE[(idx + 1) % len(QUEUELIMIT_CYCLE)]
    for candidate in QUEUELIMIT_CYCLE:
        if candidate > cur:
            return candidate
    return 0


_TRAILING_NOISE_WORDS = frozenset(
    {
        "official",
        "video",
        "audio",
        "lyrics",
        "lyric",
        "hd",
        "uhd",
        "4k",
        "8k",
        "mv",
        "visualizer",
    }
)


def normalize_track_dedup_key(
    vidid: str | None = None,
    title: str | None = None,
) -> tuple[str, str]:
    """Return `(clean_vidid, normalized_title)` for reliable duplicate detection."""
    raw_vid = str(vidid or "").strip()
    for prefix in ("vid_", "live_"):
        if raw_vid.startswith(prefix):
            raw_vid = raw_vid[len(prefix) :]
    clean_vid = raw_vid if raw_vid.lower() not in _IGNORED_VIDIDS else ""

    raw_title = str(title or "").strip()
    cleaned = _BRACKET_NOISE_RE.sub(" ", raw_title)
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned.lower()).strip()
    tokens = cleaned.split()
    while len(tokens) > 1 and tokens[-1] in _TRAILING_NOISE_WORDS:
        tokens.pop()
    norm_title = " ".join(tokens)[:80]
    return clean_vid, norm_title


def count_user_queued_tracks(
    queue_list: Sequence[dict] | None,
    user_id: int | None,
    user_name: str | None = None,
) -> int:
    """
    Count how many upcoming songs (excluding currently playing head at index 0)
    belong to `user_id` (applies to normal members AND admins equally).
    """
    if not queue_list or len(queue_list) <= 1:
        return 0
    try:
        uid = int(user_id or 0)
    except (TypeError, ValueError):
        uid = 0
    norm_name = _strip_tags(user_name)

    total = 0
    for entry in queue_list[1:]:
        if not isinstance(entry, dict):
            continue
        try:
            entry_uid = int(entry.get("user_id") or 0)
        except (TypeError, ValueError):
            entry_uid = 0
        if uid > 0 and entry_uid > 0:
            if entry_uid == uid:
                total += 1
        elif uid <= 0 and norm_name:
            entry_by = _strip_tags(entry.get("by"))
            if entry_by and entry_by == norm_name:
                total += 1
    return total


def find_duplicate_in_queue(
    queue_list: Sequence[dict] | None,
    vidid: str | None = None,
    title: str | None = None,
) -> dict | None:
    """
    Check if a track is already playing (position 0) or waiting in queue (position >= 1).
    Matches on canonical video ID OR normalized title.
    """
    if not queue_list:
        return None
    target_vid, target_title = normalize_track_dedup_key(vidid, title)
    if not target_vid and not target_title:
        return None

    for idx, entry in enumerate(queue_list):
        if not isinstance(entry, dict):
            continue
        entry_vid, entry_title = normalize_track_dedup_key(
            entry.get("vidid") or entry.get("file"),
            entry.get("title"),
        )
        if target_vid and entry_vid and target_vid == entry_vid:
            return {
                "position": idx,
                "is_playing": idx == 0,
                "title": str(entry.get("title") or title or "Track"),
                "vidid": entry_vid,
            }
        if target_title and entry_title and target_title == entry_title:
            return {
                "position": idx,
                "is_playing": idx == 0,
                "title": str(entry.get("title") or title or "Track"),
                "vidid": entry_vid,
            }
    return None


def check_queue_admission(
    queue_list: Sequence[dict] | None,
    *,
    user_id: int | None,
    user_name: str | None,
    vidid: str | None,
    title: str | None,
    queuelimit: int = 0,
    dplay_enabled: bool = True,
) -> dict | None:
    """
    Evaluate group queue policies before enqueueing a new track.

    Returns `None` when allowed, or a structured denial dict:
    - `{"reason": "duplicate", "existing": {...}}`
    - `{"reason": "queuelimit", "limit": int, "current": int}`
    """
    if not dplay_enabled:
        dup = find_duplicate_in_queue(queue_list, vidid=vidid, title=title)
        if dup is not None:
            return {"reason": "duplicate", "existing": dup}

    try:
        cap = max(0, int(queuelimit or 0))
    except (TypeError, ValueError):
        cap = 0
    if cap > 0:
        current = count_user_queued_tracks(queue_list, user_id, user_name)
        if current >= cap:
            return {"reason": "queuelimit", "limit": cap, "current": current}

    return None


def format_queuelimit_notice(
    limit: int,
    current_count: int,
    actor_mention: str | None = None,
) -> str:
    """Premium quoted notice when a user hits the group's per-user queue limit."""
    who = f"\n<b>• {small_caps('user')} :</b> {actor_mention}" if actor_mention else ""
    unit = small_caps("song") if int(limit) == 1 else small_caps("songs")
    return (
        f"<blockquote>"
        f"🚫 <b>{small_caps('queue limit reached')}</b>\n\n"
        f"{small_caps('you already have')} <b>{int(current_count)}/{int(limit)}</b> "
        f"{small_caps('upcoming')} {unit} {small_caps('in this group queue.')}{who}\n"
        f"<b>• {small_caps('rule')} :</b> {small_caps('max')} <b>{int(limit)}</b> "
        f"{unit} {small_caps('per user (members & admins).')}\n"
        f"<i>{small_caps('wait for one of your tracks to start playing before requesting another.')}</i>"
        f"</blockquote>"
    )


def format_duplicate_blocked_notice(
    title: str,
    existing_pos: int,
    is_playing: bool = False,
) -> str:
    """Premium quoted notice when `/dplay off` blocks a duplicate track."""
    safe_title = _safe_html(str(title or "This Track")[:48])
    if is_playing or existing_pos == 0:
        where = small_caps("currently playing in voice chat")
    else:
        where = f"{small_caps('already in queue at position')} <b>#{int(existing_pos)}</b>"
    return (
        f"<blockquote>"
        f"♻️ <b>{small_caps('duplicate song blocked')}</b>\n\n"
        f"<b>• {small_caps('track')} :</b> <code>{safe_title}</code>\n"
        f"<b>• {small_caps('status')} :</b> {where}\n"
        f"<i>{small_caps('duplicate play is turned off in this group (/dplay off).')}</i>"
        f"</blockquote>"
    )


def format_queuelimit_toggle_box(
    limit: int,
    *,
    updated: bool = False,
    actor_mention: str | None = None,
) -> str:
    cap = max(0, int(limit or 0))
    if cap > 0:
        unit = small_caps("song") if cap == 1 else small_caps("songs")
        status_line = f"✅ <b>{cap} {unit} / {small_caps('user')}</b>"
        desc = (
            f"{small_caps('each member and admin can hold at most')} <b>{cap}</b> "
            f"{small_caps('upcoming')} {unit} {small_caps('in queue at a time.')}"
        )
    else:
        status_line = f"🔓 <b>{small_caps('off (unlimited)')}</b>"
        desc = small_caps("no per-user queue limit is currently active in this group.")

    header = (
        small_caps("group queue limit updated")
        if updated
        else small_caps("group queue limit control")
    )
    by_line = f"\n<b>• {small_caps('updated by')} :</b> {actor_mention}" if actor_mention else ""
    return (
        f"<blockquote>"
        f"📊 <b>{header}</b>\n\n"
        f"<b>• {small_caps('limit')} :</b> {status_line}{by_line}\n"
        f"{desc}\n\n"
        f"<b>{small_caps('usage')} :</b> <code>/queuelimit 2</code> · <code>/queuelimit off</code>"
        f"</blockquote>"
    )


def format_dplay_toggle_box(
    enabled: bool,
    *,
    updated: bool = False,
    actor_mention: str | None = None,
) -> str:
    if enabled:
        status_line = f"✅ <b>{small_caps('on (duplicates allowed)')}</b>"
        desc = small_caps("users can queue the same song multiple times in this group.")
    else:
        status_line = f"🚫 <b>{small_caps('off (duplicates blocked)')}</b>"
        desc = small_caps("songs already playing or waiting in queue cannot be added again.")

    header = (
        small_caps("duplicate play updated")
        if updated
        else small_caps("duplicate play control")
    )
    by_line = f"\n<b>• {small_caps('updated by')} :</b> {actor_mention}" if actor_mention else ""
    return (
        f"<blockquote>"
        f"♻️ <b>{header}</b>\n\n"
        f"<b>• {small_caps('status')} :</b> {status_line}{by_line}\n"
        f"{desc}\n\n"
        f"<b>{small_caps('usage')} :</b> <code>/dplay on</code> · <code>/dplay off</code>"
        f"</blockquote>"
    )


async def _delete_after_delay(messages: list[Any], delay: float) -> None:
    try:
        if delay > 0:
            await asyncio.sleep(delay)
    except asyncio.CancelledError:
        return
    for msg in messages:
        if msg is None:
            continue
        delete_fn = getattr(msg, "delete", None)
        if not callable(delete_fn):
            continue
        try:
            await delete_fn()
        except Exception:
            pass


def schedule_ephemeral_delete(
    target: Any,
    delay: float = DEFAULT_EPHEMERAL_DELETE_DELAY,
) -> asyncio.Task | None:
    """
    Auto-delete one or more ephemeral status messages after `delay` seconds (default 18s).
    Never raises; safe to call on `None` or outside an active event loop.
    """
    if target is None:
        return None
    if isinstance(target, (list, tuple, set)):
        msgs = [m for m in target if m is not None]
    else:
        msgs = [target]
    if not msgs:
        return None
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    safe_delay = max(0.0, float(delay))
    return loop.create_task(_delete_after_delay(msgs, safe_delay))
