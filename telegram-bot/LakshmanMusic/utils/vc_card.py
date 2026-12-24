"""
Pure helpers for Voice Chat Start & End Summary Cards (`/vccard on | off`).

- Default OFF in every group.
- Controlled strictly by Group Admins, Bot Owner, and Sudoers.
- Tracks VC session start time and total songs played per chat for the VC End summary card.
"""

from __future__ import annotations

import html
import time
from typing import Any, Dict, Optional, Tuple

from LakshmanMusic.utils.font import small_caps

AUTO_DELETE_VC_CARD_SECONDS = 10.0


class VcSessionSummaryTracker:
    """In-memory per-group VC session tracker (start timestamp, starter, & songs played count)."""

    def __init__(self) -> None:
        # chat_id -> {"started_at": float, "songs": int, "starter": Optional[str]}
        self._sessions: Dict[int, Dict[str, Any]] = {}

    def start_session(
        self,
        chat_id: int,
        *,
        started_at: Optional[float] = None,
        starter_mention_html: Optional[str] = None,
    ) -> None:
        cid = int(chat_id)
        ts = time.monotonic() if started_at is None else float(started_at)
        self._sessions[cid] = {
            "started_at": ts,
            "songs": 0,
            "starter": starter_mention_html,
        }

    def get_session_starter(self, chat_id: int) -> Optional[str]:
        session = self._sessions.get(int(chat_id))
        if not session:
            return None
        val = session.get("starter")
        return str(val) if val else None

    def record_song(self, chat_id: int, *, now: Optional[float] = None) -> int:
        cid = int(chat_id)
        session = self._sessions.get(cid)
        if session is None:
            ts = time.monotonic() if now is None else float(now)
            session = {"started_at": ts, "songs": 0, "starter": None}
            self._sessions[cid] = session
        session["songs"] = int(session.get("songs", 0)) + 1
        return int(session["songs"])

    def end_session(
        self,
        chat_id: int,
        *,
        telegram_duration: Optional[int] = None,
        ended_at: Optional[float] = None,
    ) -> Tuple[int, int]:
        """Finalize and clear the session, returning `(duration_sec, songs_played)`."""
        cid = int(chat_id)
        session = self._sessions.pop(cid, None)
        songs = int(session.get("songs", 0)) if session else 0

        dur_sec = 0
        if telegram_duration is not None:
            try:
                dur_sec = max(0, int(telegram_duration))
            except (TypeError, ValueError):
                dur_sec = 0
        if dur_sec <= 0 and session is not None:
            ts = time.monotonic() if ended_at is None else float(ended_at)
            dur_sec = max(0, int(round(ts - float(session.get("started_at", ts)))))
        return dur_sec, songs

    def get_songs_played(self, chat_id: int) -> int:
        session = self._sessions.get(int(chat_id))
        return int(session.get("songs", 0)) if session else 0


vc_session_tracker = VcSessionSummaryTracker()


GROUP_ANONYMOUS_BOT_ID = 1087968824


def resolve_vc_actor_mention(
    from_user: Any = None,
    sender_chat: Any = None,
    chat_id: Optional[int] = None,
    *,
    is_anonymous_actor: bool = False,
    treat_same_chat_as_anonymous: bool = True,
) -> str:
    """Resolve who started/ended a VC into a safe HTML mention (real user, channel, Anonymous Admin, or Group Admin)."""
    if is_anonymous_actor:
        return f"<b>{small_caps('anonymous admin')}</b>"

    if from_user is not None:
        uid = getattr(from_user, "id", None)
        try:
            if uid is not None and int(uid) == GROUP_ANONYMOUS_BOT_ID:
                return f"<b>{small_caps('anonymous admin')}</b>"
        except (TypeError, ValueError):
            pass
        first = str(getattr(from_user, "first_name", None) or "").strip()
        last = str(getattr(from_user, "last_name", None) or "").strip()
        username = str(getattr(from_user, "username", None) or "").strip()
        raw_name = " ".join(part for part in (first, last) if part)
        if not raw_name and username:
            raw_name = f"@{username}"
        if not raw_name:
            raw_name = "Group Admin"
        safe_name = html.escape(raw_name[:64])
        if uid is not None:
            try:
                uid_int = int(uid)
                if uid_int > 0:
                    return f'<a href="tg://user?id={uid_int}">{safe_name}</a>'
            except (TypeError, ValueError):
                pass
        return f"<b>{safe_name}</b>"

    if sender_chat is not None:
        sc_id = getattr(sender_chat, "id", None)
        try:
            if chat_id is not None and sc_id is not None and int(sc_id) == int(chat_id):
                if treat_same_chat_as_anonymous:
                    return f"<b>{small_caps('anonymous admin')}</b>"
                return f"<b>{small_caps('group admin')}</b>"
        except (TypeError, ValueError):
            pass
        title = str(getattr(sender_chat, "title", None) or "").strip()
        username = str(getattr(sender_chat, "username", None) or "").strip()
        safe_title = html.escape((title or (f"@{username}" if username else "Group Admin"))[:64])
        if username:
            safe_u = html.escape(username.lstrip("@"))
            return f'<a href="https://t.me/{safe_u}">{safe_title}</a>'
        return f"<b>{safe_title}</b>"

    return f"<b>{small_caps('group admin')}</b>"


def extract_starter_from_group_participants(
    participants_result: Any,
    *,
    skip_ids: Optional[set[int]] = None,
    chat_id: Optional[int] = None,
) -> Tuple[Optional[Any], bool]:
    """Identify the VC starter from a `phone.GetGroupParticipants` result.

    Returns `(user_obj, is_anonymous_group_peer)`:
    - If a participant joined as the group itself (`PeerChannel` matching `chat_id`), returns `(None, True)`.
    - Otherwise returns the earliest non-bot/non-assistant `PeerUser` in the freshly-started VC.
    """
    if participants_result is None:
        return None, False

    skip = set(skip_ids or set())
    participants = getattr(participants_result, "participants", None) or []
    users = getattr(participants_result, "users", None) or []
    users_by_id: Dict[int, Any] = {}
    for u in users:
        uid = getattr(u, "id", None)
        if uid is not None:
            try:
                users_by_id[int(uid)] = u
            except (TypeError, ValueError):
                pass

    bare_channel_id: Optional[int] = None
    if chat_id is not None:
        try:
            cid_str = str(int(chat_id))
            if cid_str.startswith("-100"):
                bare_channel_id = int(cid_str[4:])
            else:
                bare_channel_id = abs(int(chat_id))
        except (TypeError, ValueError):
            bare_channel_id = None

    user_candidates: list[Tuple[int, Any]] = []
    saw_group_peer = False

    for p in participants:
        if getattr(p, "left", False):
            continue
        peer = getattr(p, "peer", None)
        if peer is None:
            continue

        peer_ch_id = getattr(peer, "channel_id", None)
        if peer_ch_id is not None:
            try:
                if bare_channel_id is not None and int(peer_ch_id) == bare_channel_id:
                    saw_group_peer = True
            except (TypeError, ValueError):
                pass
            continue

        peer_uid = getattr(peer, "user_id", None)
        if peer_uid is None:
            continue
        try:
            uid_int = int(peer_uid)
        except (TypeError, ValueError):
            continue
        if uid_int in skip or uid_int == GROUP_ANONYMOUS_BOT_ID:
            continue
        user_obj = users_by_id.get(uid_int)
        if user_obj is None or getattr(user_obj, "bot", False) or getattr(user_obj, "is_bot", False):
            continue
        joined_date = int(getattr(p, "date", 0) or 0)
        user_candidates.append((joined_date, user_obj))

    if user_candidates:
        user_candidates.sort(key=lambda item: item[0])
        return user_candidates[0][1], False

    if saw_group_peer:
        return None, True

    return None, False


def extract_actor_from_admin_log(
    log_result: Any,
    *,
    is_end: bool,
    now_unix: Optional[float] = None,
    max_age_sec: float = 30.0,
) -> Optional[Any]:
    """Return the raw Telegram User object who started/ended the VC from a GetAdminLog response."""
    if log_result is None:
        return None
    events = getattr(log_result, "events", None) or []
    users = getattr(log_result, "users", None) or []
    users_by_id = {}
    for u in users:
        uid = getattr(u, "id", None)
        if uid is not None:
            try:
                users_by_id[int(uid)] = u
            except (TypeError, ValueError):
                pass

    target_keyword = "discardgroupcall" if is_end else "startgroupcall"
    now_ts = time.time() if now_unix is None else float(now_unix)

    for ev in events:
        action = getattr(ev, "action", None)
        if action is None:
            continue
        cls_name = type(action).__name__.lower()
        if target_keyword not in cls_name:
            continue
        ev_date = getattr(ev, "date", None)
        if ev_date is not None:
            try:
                if abs(now_ts - float(ev_date)) > max_age_sec:
                    continue
            except (TypeError, ValueError):
                pass
        ev_uid = getattr(ev, "user_id", None)
        if ev_uid is not None:
            try:
                matched = users_by_id.get(int(ev_uid))
                if matched is not None:
                    return matched
            except (TypeError, ValueError):
                pass
    return None


def format_vc_duration(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}h {mins:02d}m {rem:02d}s"
    return f"{mins}m {rem:02d}s"


def build_vc_started_rich_payload(
    group_title: str,
    starter_mention_html: Optional[str] = None,
) -> Dict[str, Any]:
    """Build clean Premium Rich UI payload for a VC Started card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    safe_group = html.escape(str(group_title or "Group").strip()[:72] or "Group")
    starter = (starter_mention_html or "").strip() or f"<b>{small_caps('group admin')}</b>"
    return {
        "title": f"🎙 {sans_bold('VOICE CHAT STARTED')}",
        "table_rows": [
            (f"👥 {small_caps('group')}", f"<b>{safe_group}</b>"),
            (f"👤 {small_caps('started by')}", starter),
            (f"🎶 {small_caps('status')}", f"<i>{small_caps('join now and enjoy non-stop music!')}</i>"),
        ],
        "heading_level": 3,
        "rich_layout": "clean",
    }


def build_vc_ended_rich_payload(
    group_title: str,
    duration_sec: int,
    songs_played: int,
    ender_mention_html: Optional[str] = None,
    starter_mention_html: Optional[str] = None,
) -> Dict[str, Any]:
    """Build clean Premium Rich UI payload for a VC Ended summary card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    safe_group = html.escape(str(group_title or "Group").strip()[:72] or "Group")
    dur_label = format_vc_duration(duration_sec)
    songs_n = max(0, int(songs_played or 0))
    ender = (ender_mention_html or "").strip() or f"<b>{small_caps('group admin')}</b>"
    rows = [(f"👥 {small_caps('group')}", f"<b>{safe_group}</b>")]
    if starter_mention_html and str(starter_mention_html).strip():
        rows.append((f"🎙 {small_caps('started by')}", str(starter_mention_html).strip()))
    rows.extend(
        [
            (f"👤 {small_caps('ended by')}", ender),
            (f"⏱ {small_caps('duration')}", f"<code>{html.escape(dur_label)}</code>"),
            (f"🎵 {small_caps('songs played')}", f"<code>{songs_n}</code>"),
            (f"✨ {small_caps('note')}", f"<i>{small_caps('thanks for listening with us!')}</i>"),
        ]
    )
    return {
        "title": f"🔇 {sans_bold('VOICE CHAT ENDED')}",
        "table_rows": rows,
        "heading_level": 3,
        "rich_layout": "clean",
    }


def build_vccard_toggle_rich_payload(enabled: bool, *, updated: bool = False) -> Dict[str, Any]:
    """Build clean Premium Rich UI payload for `/vccard`, `/vccard on`, and `/vccard off`."""
    from LakshmanMusic.utils.font import sans_bold

    state_emoji = "✅" if enabled else "🔕"
    state_word = small_caps("enabled") if enabled else small_caps("disabled")
    if updated:
        headline = "VC CARDS ENABLED" if enabled else "VC CARDS DISABLED"
        note = (
            small_caps("vc start & end summary cards will post in rich ui and auto-delete in 10s.")
            if enabled
            else small_caps("vc start & end summary cards are turned off for this group.")
        )
        return {
            "title": f"{state_emoji} {sans_bold(headline)}",
            "table_rows": [
                (f"📡 {small_caps('status')}", f"<b>{state_word}</b>"),
                (f"💡 {small_caps('info')}", note),
                (f"⚙️ {small_caps('toggle')}", "<code>/vccard on</code> · <code>/vccard off</code>"),
            ],
            "heading_level": 3,
            "rich_layout": "clean",
        }

    return {
        "title": f"🎙 {sans_bold('VC START / END CARDS')}",
        "table_rows": [
            (f"📡 {small_caps('status')}", f"{state_emoji} <b>{state_word}</b>"),
            (f"✅ {small_caps('enable')}", "<code>/vccard on</code>"),
            (f"🔕 {small_caps('disable')}", "<code>/vccard off</code>"),
        ],
        "heading_level": 3,
        "rich_layout": "clean",
    }


def format_vc_started_card(
    group_title: str,
    starter_mention_html: Optional[str] = None,
) -> str:
    """Clean HTML fallback text for a VC Started card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    safe_group = html.escape(str(group_title or "Group").strip()[:72] or "Group")
    starter = (starter_mention_html or "").strip() or f"<b>{small_caps('group admin')}</b>"
    return (
        f"🎙 <b>{sans_bold('VOICE CHAT STARTED')}</b>\n\n"
        f"<b>👥 {small_caps('group')}</b> · <b>{safe_group}</b>\n"
        f"<b>👤 {small_caps('started by')}</b> · {starter}\n"
        f"<b>🎶 {small_caps('status')}</b> · <i>{small_caps('join now and enjoy non-stop music!')}</i>"
    )


def format_vc_ended_card(
    group_title: str,
    duration_sec: int,
    songs_played: int,
    ender_mention_html: Optional[str] = None,
    starter_mention_html: Optional[str] = None,
) -> str:
    """Clean HTML fallback text for a VC Ended summary card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    safe_group = html.escape(str(group_title or "Group").strip()[:72] or "Group")
    dur_label = format_vc_duration(duration_sec)
    songs_n = max(0, int(songs_played or 0))
    ender = (ender_mention_html or "").strip() or f"<b>{small_caps('group admin')}</b>"
    lines = [
        f"🔇 <b>{sans_bold('VOICE CHAT ENDED')}</b>\n",
        f"<b>👥 {small_caps('group')}</b> · <b>{safe_group}</b>",
    ]
    if starter_mention_html and str(starter_mention_html).strip():
        lines.append(f"<b>🎙 {small_caps('started by')}</b> · {str(starter_mention_html).strip()}")
    lines.extend(
        [
            f"<b>👤 {small_caps('ended by')}</b> · {ender}",
            f"<b>⏱ {small_caps('duration')}</b> · <code>{html.escape(dur_label)}</code>",
            f"<b>🎵 {small_caps('songs played')}</b> · <code>{songs_n}</code>",
            f"<b>✨ {small_caps('note')}</b> · <i>{small_caps('thanks for listening with us!')}</i>",
        ]
    )
    return "\n".join(lines)


def format_vccard_toggle_box(enabled: bool, *, updated: bool = False) -> str:
    """Clean HTML fallback text for `/vccard`, `/vccard on`, and `/vccard off`."""
    from LakshmanMusic.utils.font import sans_bold

    state_emoji = "✅" if enabled else "🔕"
    state_word = small_caps("enabled") if enabled else small_caps("disabled")
    if updated:
        headline = "VC CARDS ENABLED" if enabled else "VC CARDS DISABLED"
        note = (
            small_caps("vc start & end summary cards will post in rich ui and auto-delete in 10s.")
            if enabled
            else small_caps("vc start & end summary cards are turned off for this group.")
        )
        return (
            f"{state_emoji} <b>{sans_bold(headline)}</b>\n\n"
            f"<b>📡 {small_caps('status')}</b> · <b>{state_word}</b>\n"
            f"<b>💡 {small_caps('info')}</b> · {note}\n"
            f"<b>⚙️ {small_caps('toggle')}</b> · <code>/vccard on</code> · <code>/vccard off</code>"
        )

    return (
        f"🎙 <b>{sans_bold('VC START / END CARDS')}</b>\n\n"
        f"<b>📡 {small_caps('status')}</b> · {state_emoji} <b>{state_word}</b>\n"
        f"<b>✅ {small_caps('enable')}</b> · <code>/vccard on</code>\n"
        f"<b>🔕 {small_caps('disable')}</b> · <code>/vccard off</code>"
    )
