"""
Pure helper logic for Log Channel group join/leave notifications:
- Resolves real admin user info even when Telegram sends an anonymous-admin service message.
- Always produces a clickable button specification (user profile button when user is resolved,
  and/or clickable group link button when anonymous admin hides user_id).
- Deduplicates dual Pyrogram events (my_chat_member + new_chat_members) cleanly.
"""

from __future__ import annotations

import html
import time
from typing import Any, Dict, List, Optional, Tuple


_DEDUP_EVENTS: Dict[Tuple[str, int], float] = {}
_RECENT_ACTOR_BY_CHAT: Dict[Tuple[str, int], Tuple[Any, float]] = {}


def remember_chat_actor(
    event_kind: str,
    chat_id: int,
    user: Any,
    now_mono: Optional[float] = None,
) -> None:
    """Cache the real actor User from my_chat_member so new_chat_members can read it."""
    if not user or not getattr(user, "id", None):
        return
    now = time.monotonic() if now_mono is None else now_mono
    _RECENT_ACTOR_BY_CHAT[(event_kind, int(chat_id))] = (user, now + 20.0)
    if len(_RECENT_ACTOR_BY_CHAT) > 300:
        for k in [k for k, (_, exp) in _RECENT_ACTOR_BY_CHAT.items() if exp <= now]:
            _RECENT_ACTOR_BY_CHAT.pop(k, None)


def get_recent_chat_actor(
    event_kind: str,
    chat_id: int,
    now_mono: Optional[float] = None,
) -> Optional[Any]:
    now = time.monotonic() if now_mono is None else now_mono
    entry = _RECENT_ACTOR_BY_CHAT.get((event_kind, int(chat_id)))
    if not entry:
        return None
    user, exp = entry
    if exp <= now:
        _RECENT_ACTOR_BY_CHAT.pop((event_kind, int(chat_id)), None)
        return None
    return user


def should_emit_log_event(
    event_kind: str,
    chat_id: int,
    ttl_sec: float = 15.0,
    now_mono: Optional[float] = None,
) -> bool:
    """Return True once per (event_kind, chat_id) within ttl_sec to prevent duplicate log posts."""
    now = time.monotonic() if now_mono is None else now_mono
    key = (event_kind, int(chat_id))
    exp = _DEDUP_EVENTS.get(key, 0.0)
    if exp > now:
        return False
    _DEDUP_EVENTS[key] = now + ttl_sec
    if len(_DEDUP_EVENTS) > 500:
        for k in [k for k, v in _DEDUP_EVENTS.items() if v <= now]:
            _DEDUP_EVENTS.pop(k, None)
    return True


def build_group_url(
    chat_username: Optional[str] = None,
    invite_link: Optional[str] = None,
) -> Optional[str]:
    """Return a clickable Telegram group URL from @username or exported invite link."""
    uname = str(chat_username or "").strip().lstrip("@")
    if uname:
        return f"https://t.me/{uname}"
    inv = str(invite_link or "").strip()
    if inv.startswith(("https://t.me/", "http://t.me/", "tg://")):
        return inv
    return None


def build_log_button_specs(
    actor_user: Any = None,
    chat_title: Optional[str] = None,
    chat_username: Optional[str] = None,
    invite_link: Optional[str] = None,
    style: str = "success",
) -> List[Dict[str, Any]]:
    """
    Build clickable button specs for Log Channel messages.
    - When actor_user is resolved (including via my_chat_member or event log for anonymous admins):
      shows the exact same clickable user profile button (user_id=actor_user.id), plus a
      clickable Group link button if available.
    - When Telegram completely hides the anonymous admin (no actor_user available):
      falls back to a clickable Group link button so the Log Channel entry STILL has
      a clickable button like normal adds!
    """
    buttons: List[Dict[str, Any]] = []
    if actor_user and getattr(actor_user, "id", None):
        actor_label = (
            getattr(actor_user, "first_name", None)
            or getattr(actor_user, "username", None)
            or "User"
        )
        buttons.append(
            {
                "text": str(actor_label).strip()[:40] or "User",
                "style": style,
                "user_id": int(actor_user.id),
            }
        )

    group_url = build_group_url(chat_username=chat_username, invite_link=invite_link)
    if group_url:
        if not buttons:
            # Anonymous admin fallback: use group title as the primary clickable button
            label = str(chat_title or "Open Group").strip()[:40] or "Open Group"
            buttons.append(
                {
                    "text": label,
                    "style": style,
                    "url": group_url,
                }
            )
        else:
            buttons.append(
                {
                    "text": "ɢʀᴏᴜᴘ",
                    "style": "primary",
                    "url": group_url,
                }
            )

    return buttons


def format_actor_mention(actor_user: Any = None, fallback_label: str = "ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ") -> str:
    """Format safe HTML mention for a resolved user, or fallback label when hidden."""
    if not actor_user or not getattr(actor_user, "id", None):
        return fallback_label
    mention = getattr(actor_user, "mention", None)
    if mention:
        return str(mention)
    name = html.escape(str(getattr(actor_user, "first_name", None) or "User"))
    return f'<a href="tg://user?id={int(actor_user.id)}">{name}</a>'


def format_new_group_log_text(
    chat_id: int,
    chat_title: Optional[str],
    chat_username: Optional[str],
    chat_members: Any,
    actor_user: Any = None,
) -> str:
    added_by = format_actor_mention(actor_user)
    safe_title = html.escape(str(chat_title or "Private Group"))
    uname = str(chat_username or "").strip().lstrip("@")
    username_str = f"@{uname}" if uname else "ᴘʀɪᴠᴀᴛᴇ"
    return (
        f"✫ <b><u>ɴᴇᴡ ɢʀᴏᴜᴘ</u></b> :\n\n"
        f"ᴄʜᴀᴛ ɪᴅ : <code>{chat_id}</code>\n"
        f"ᴄʜᴀᴛ ᴜsᴇʀɴᴀᴍᴇ : {username_str}\n"
        f"ᴄʜᴀᴛ ᴛɪᴛʟᴇ : {safe_title}\n"
        f"ᴛᴏᴛᴀʟ ᴄʜᴀᴛ ᴍᴇᴍʙᴇʀꜱ : {chat_members}\n\n"
        f"ᴀᴅᴅᴇᴅ ʙʏ : {added_by}"
    )


def format_left_group_log_text(
    chat_id: int,
    chat_title: Optional[str],
    chat_username: Optional[str],
    actor_user: Any = None,
) -> str:
    removed_by = format_actor_mention(actor_user)
    safe_title = html.escape(str(chat_title or "Private Group"))
    uname = str(chat_username or "").strip().lstrip("@")
    username_str = f"@{uname}" if uname else "ᴘʀɪᴠᴀᴛᴇ"
    return (
        f"✫ <b><u>ʟᴇғᴛ ɢʀᴏᴜᴘ</u></b> :\n\n"
        f"ᴄʜᴀᴛ ɪᴅ : <code>{chat_id}</code>\n"
        f"ᴄʜᴀᴛ ᴜsᴇʀɴᴀᴍᴇ : {username_str}\n"
        f"ᴄʜᴀᴛ ᴛɪᴛʟᴇ : {safe_title}\n\n"
        f"ʀᴇᴍᴏᴠᴇᴅ ʙʏ : {removed_by}"
    )
