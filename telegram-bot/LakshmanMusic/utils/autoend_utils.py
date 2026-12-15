"""
Pure, unit-testable utilities for Auto-End timeout management & human-listener counting.
Kept free of Pyrogram/Motor imports so it can be tested directly with Python's unittest.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, Optional

DEFAULT_AUTOEND_SECONDS = 60
MIN_AUTOEND_SECONDS = 15
MAX_AUTOEND_SECONDS = 1800
AUTOEND_PRESETS = (15, 30, 60, 120, 180, 300, 600)

_DURATION_TOKEN_RE = re.compile(r"(\d+)\s*([hms])", re.IGNORECASE)


def clamp_autoend_seconds(raw: Any) -> int:
    """Clamp raw timeout value into [MIN_AUTOEND_SECONDS, MAX_AUTOEND_SECONDS]."""
    try:
        val = int(float(raw))
    except (TypeError, ValueError):
        return DEFAULT_AUTOEND_SECONDS
    if val < MIN_AUTOEND_SECONDS:
        return MIN_AUTOEND_SECONDS
    if val > MAX_AUTOEND_SECONDS:
        return MAX_AUTOEND_SECONDS
    return val


def parse_duration_seconds(raw: Any, *, default_unit: str = "s") -> Optional[int]:
    """Parse human duration expressions like `30`, `30s`, `2m`, `1m30s`, `1h` into seconds.

    Returns `None` if input is empty, non-positive, or contains unrecognized tokens.
    """
    text = str(raw or "").strip().lower()
    if not text:
        return None

    if text.isdigit():
        val = int(text)
        if val <= 0:
            return None
        if default_unit == "m":
            return val * 60
        if default_unit == "h":
            return val * 3600
        return val

    # Compact all spaces and verify the string consists strictly of <num><h|m|s> tokens
    compact = re.sub(r"\s+", "", text)
    pos = 0
    total = 0
    for match in _DURATION_TOKEN_RE.finditer(compact):
        if match.start() != pos:
            return None
        amount = int(match.group(1))
        unit = match.group(2).lower()
        if unit == "h":
            total += amount * 3600
        elif unit == "m":
            total += amount * 60
        else:
            total += amount
        pos = match.end()

    if pos != len(compact) or total <= 0:
        return None
    return total


def parse_autoend_seconds(raw: Any) -> Optional[int]:
    """Parse an `/autoend <duration>` argument and clamp it to the valid Auto-End range."""
    parsed = parse_duration_seconds(raw, default_unit="s")
    if parsed is None:
        return None
    return clamp_autoend_seconds(parsed)


def format_seconds_short(seconds: int) -> str:
    """Format seconds cleanly, e.g. `15s`, `1m`, `1m 30s`, `10m`, `1h 15m`."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


def extract_assistant_user_id(assistant: Any) -> Optional[int]:
    """Safely extract the assistant userbot's Telegram user ID from a PyTgCalls wrapper."""
    if assistant is None:
        return None
    candidates = [
        getattr(getattr(getattr(assistant, "_app", None), "me", None), "id", None),
        getattr(getattr(getattr(assistant, "client", None), "me", None), "id", None),
        getattr(getattr(assistant, "me", None), "id", None),
        getattr(assistant, "user_id", None),
    ]
    for cid in candidates:
        try:
            if cid is not None and int(cid) > 0:
                return int(cid)
        except (TypeError, ValueError):
            continue
    return None


def count_human_listeners(
    participants: Optional[Iterable[Any]],
    assistant_user_id: Optional[int] = None,
) -> int:
    """Count real listeners in a Telegram Voice Chat, excluding the assistant userbot itself.

    Handles both PyTgCalls v1/v2 participant objects (with `.user_id` or `.id`) and
    falls back cleanly when `assistant_user_id` cannot be determined.
    """
    if participants is None:
        return 0
    items = list(participants)
    if not items:
        return 0

    if assistant_user_id is not None and int(assistant_user_id) > 0:
        aid = int(assistant_user_id)
        seen_ids = set()
        unknown_count = 0
        for p in items:
            uid = getattr(p, "user_id", None)
            if uid is None:
                uid = getattr(p, "id", None)
            if uid is None and isinstance(p, dict):
                uid = p.get("user_id") or p.get("id")
            try:
                uid_int = int(uid) if uid is not None else None
            except (TypeError, ValueError):
                uid_int = None

            if uid_int is None:
                unknown_count += 1
            elif uid_int != aid:
                seen_ids.add(uid_int)
        return len(seen_ids) + unknown_count

    # Fallback when assistant ID is unknown: PyTgCalls usually includes assistant as 1 entry
    return max(0, len(items) - 1)


def evaluate_autoend_chat(
    chat_id: int,
    human_listeners: int,
    timers: Dict[int, datetime],
    now: Optional[datetime] = None,
    grace_seconds: int = DEFAULT_AUTOEND_SECONDS,
) -> bool:
    """Evaluate whether an active VC chat should be auto-ended for having zero listeners.

    - If `human_listeners >= 1`, cancels any active countdown and returns False.
    - If `human_listeners <= 0`, starts a countdown for `grace_seconds` if none is running;
      once expired, clears the timer and returns True.
    """
    current_time = now or datetime.now()
    safe_grace = clamp_autoend_seconds(grace_seconds)

    if int(human_listeners) >= 1:
        timers.pop(chat_id, None)
        return False

    timer = timers.get(chat_id)
    if not isinstance(timer, datetime):
        timers[chat_id] = current_time + timedelta(seconds=safe_grace)
        return False

    if current_time >= timer:
        timers.pop(chat_id, None)
        return True

    return False


def rescale_active_timers(
    timers: Dict[int, datetime],
    new_grace_seconds: int,
    now: Optional[datetime] = None,
) -> int:
    """Pull in any active auto-end deadlines that exceed the newly configured grace period."""
    current_time = now or datetime.now()
    safe_grace = clamp_autoend_seconds(new_grace_seconds)
    max_deadline = current_time + timedelta(seconds=safe_grace)
    updated = 0
    for cid, deadline in list(timers.items()):
        if isinstance(deadline, datetime) and deadline > max_deadline:
            timers[cid] = max_deadline
            updated += 1
    return updated
