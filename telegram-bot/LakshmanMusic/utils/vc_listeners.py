"""
Live Voice Chat Listeners counter & Now Playing caption formatter.

- Excludes bot & assistant accounts from listener count.
- Formats/updates the `🎧 Listeners : N` line cleanly without duplicating it.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Optional, Set

_LISTENER_COUNTS: Dict[int, int] = {}
_LISTENER_LINE_RE = re.compile(r"\n?🎧\s*<b>.*?</b>\s*<code>\d+</code>", re.IGNORECASE)


def count_human_participants(participants: Iterable[Any], skip_ids: Optional[Set[int]] = None) -> int:
    skip = skip_ids or set()
    human_ids: Set[int] = set()
    for p in participants or []:
        if isinstance(p, int):
            uid = p
        else:
            if getattr(p, "left", False):
                continue
            uid = getattr(p, "user_id", None)
            if uid is None:
                peer = getattr(p, "peer", None)
                uid = getattr(peer, "user_id", None)
        if isinstance(uid, int) and uid > 0 and uid not in skip:
            human_ids.add(uid)
    return len(human_ids)


def set_vc_listener_count(chat_id: int, count: int) -> int:
    cid = int(chat_id)
    val = max(0, int(count or 0))
    _LISTENER_COUNTS[cid] = val
    return val


def get_vc_listener_count(chat_id: int) -> int:
    return int(_LISTENER_COUNTS.get(int(chat_id), 0))


def clear_vc_listener_count(chat_id: int) -> None:
    _LISTENER_COUNTS.pop(int(chat_id), None)


def apply_listeners_line_to_caption(caption: str, count: int) -> str:
    """Insert or update the live listeners line on a Now Playing Telegram caption."""
    base = str(caption or "").rstrip()
    clean_base = _LISTENER_LINE_RE.sub("", base).rstrip()
    # Unwrap accidental blockquote on music card captions so Telegram never collapses them
    if clean_base.lower().startswith("<blockquote>") and clean_base.lower().endswith("</blockquote>"):
        clean_base = clean_base[len("<blockquote>") : -len("</blockquote>")].strip()
    n = max(0, int(count or 0))
    if n <= 0:
        return clean_base
    return f"{clean_base}\n🎧 <b>ʟɪsᴛᴇɴᴇʀs :</b> <code>{n}</code>"
