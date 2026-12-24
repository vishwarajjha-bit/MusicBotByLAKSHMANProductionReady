"""
Pure, unit-testable Voice Chat Joining Card formatter, deep-link builder, and
anti-spam participant state tracker.

Matches the clean Premium Rich UI joining card design:
    🎙 VOICE CHAT JOINED
    👤 USER · <clickable mention>
    👥 GROUP · <group title>
    [ 🎧 Join VC (green) ]  [ ➕ Add Me (blue) ] (embedded inside Rich bubble)

Kept free of Pyrogram/Motor imports so every rule is verified cleanly via `unittest`.
"""

from __future__ import annotations

import html
import time
from typing import Any, Dict, Iterable, Optional, Set, Tuple

from LakshmanMusic.utils.font import small_caps

AUTO_DELETE_JOINING_CARD_SECONDS = 10.0
DEFAULT_REJOIN_COOLDOWN_SECONDS = 3.0
MAX_TRACKED_CHATS = 600


def build_join_vc_url(
    chat_id: int,
    username: Optional[str] = None,
    invite_link: Optional[str] = None,
    vc_invite_link: Optional[str] = None,
) -> str:
    """Build a working Telegram URL that opens the group's live Voice Chat.

    Priority order:
    1. Real MTProto `phone.ExportGroupCallInvite` URL (`vc_invite_link`) — works
       natively for BOTH public and private supergroups in 1 tap.
    2. Public group native Voice Chat deep link: `https://t.me/<username>?videochat`.
    3. Real group invite link (`https://t.me/+...`) fallback for private groups when
       group-call invite export is unavailable.
    Never emits the broken `https://t.me/c/<id>?videochat` format.
    """
    clean_vc_link = str(vc_invite_link or "").strip()
    if clean_vc_link.startswith(("https://t.me/", "http://t.me/")):
        return clean_vc_link

    clean_username = str(username or "").strip().lstrip("@")
    if clean_username:
        return f"https://t.me/{clean_username}?videochat"

    clean_invite = str(invite_link or "").strip()
    if clean_invite.startswith(("https://t.me/", "http://t.me/")):
        return clean_invite

    return ""


def build_add_me_url(bot_username: Optional[str]) -> str:
    """Build the `https://t.me/<bot>?startgroup=true` Add Me URL."""
    clean = str(bot_username or "").strip().lstrip("@")
    if not clean:
        return ""
    return f"https://t.me/{clean}?startgroup=true"


def build_vc_joining_card_rich_payload(
    user_mention_html: str,
    group_title: Optional[str],
) -> Dict[str, Any]:
    """Build clean Premium Rich UI payload for a VC Joining Card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    clean_mention = str(user_mention_html or "").strip() or f"<b>{small_caps('member')}</b>"
    safe_group = html.escape(str(group_title or "Group").strip()[:80] or "Group")
    return {
        "title": f"🎙 {sans_bold('USER JOINED VOICE CHAT')}",
        "table_rows": [
            (f"👤 {small_caps('user')}", clean_mention),
            (f"👥 {small_caps('group')}", f"<b>{safe_group}</b>"),
        ],
        "heading_level": 3,
        "rich_layout": "clean",
    }


def build_joining_card_toggle_rich_payload(
    enabled: bool,
    *,
    updated: bool = False,
) -> Dict[str, Any]:
    """Build clean Premium Rich UI payload for `/joiningcard`, `/joiningcard on`, and `/joiningcard off`."""
    from LakshmanMusic.utils.font import sans_bold

    status_icon = "✅" if enabled else "🔕"
    status_word = small_caps("enabled") if enabled else small_caps("disabled")
    if updated:
        headline = "VC JOINING CARD ENABLED" if enabled else "VC JOINING CARD DISABLED"
        detail = (
            small_caps(
                "joining cards with embedded join vc & add me buttons will post in rich ui and auto-delete in 10s."
            )
            if enabled
            else small_caps("voice chat joining cards are now turned off for this group.")
        )
        return {
            "title": f"{status_icon} {sans_bold(headline)}",
            "table_rows": [
                (f"📡 {small_caps('status')}", f"<b>{status_word}</b>"),
                (f"💡 {small_caps('info')}", detail),
                (f"⚙️ {small_caps('toggle')}", "<code>/joiningcard on</code> · <code>/joiningcard off</code>"),
            ],
            "heading_level": 3,
            "rich_layout": "clean",
        }

    return {
        "title": f"🎙 {sans_bold('VC JOINING CARD SETTINGS')}",
        "table_rows": [
            (f"📡 {small_caps('status')}", f"{status_icon} <b>{status_word}</b>"),
            (f"✅ {small_caps('enable')}", "<code>/joiningcard on</code>"),
            (f"🔕 {small_caps('disable')}", "<code>/joiningcard off</code>"),
        ],
        "heading_level": 3,
        "rich_layout": "clean",
    }


def format_vc_joining_card(
    user_mention_html: str,
    group_title: Optional[str],
) -> str:
    """Clean HTML fallback text for a Voice Chat Joining Card (no ugly blockquote box)."""
    from LakshmanMusic.utils.font import sans_bold

    clean_mention = str(user_mention_html or "").strip() or f"<b>{small_caps('member')}</b>"
    safe_group = html.escape(str(group_title or "Group").strip()[:80] or "Group")
    return (
        f"🎙 <b>{sans_bold('USER JOINED VOICE CHAT')}</b>\n\n"
        f"<b>👤 {small_caps('user')}</b> · {clean_mention}\n"
        f"<b>👥 {small_caps('group')}</b> · <b>{safe_group}</b>"
    )


def format_joining_card_toggle_box(enabled: bool, *, updated: bool = False) -> str:
    """Clean HTML fallback text for `/joiningcard`, `/joiningcard on`, and `/joiningcard off`."""
    from LakshmanMusic.utils.font import sans_bold

    status_icon = "✅" if enabled else "🔕"
    status_word = small_caps("enabled") if enabled else small_caps("disabled")
    if updated:
        headline = "VC JOINING CARD ENABLED" if enabled else "VC JOINING CARD DISABLED"
        detail = (
            small_caps(
                "joining cards with embedded join vc & add me buttons will post in rich ui and auto-delete in 10s."
            )
            if enabled
            else small_caps("voice chat joining cards are now turned off for this group.")
        )
        return (
            f"{status_icon} <b>{sans_bold(headline)}</b>\n\n"
            f"<b>📡 {small_caps('status')}</b> · <b>{status_word}</b>\n"
            f"<b>💡 {small_caps('info')}</b> · {detail}\n"
            f"<b>⚙️ {small_caps('toggle')}</b> · <code>/joiningcard on</code> · <code>/joiningcard off</code>"
        )

    return (
        f"🎙 <b>{sans_bold('VC JOINING CARD SETTINGS')}</b>\n\n"
        f"<b>📡 {small_caps('status')}</b> · {status_icon} <b>{status_word}</b>\n"
        f"<b>✅ {small_caps('enable')}</b> · <code>/joiningcard on</code>\n"
        f"<b>🔕 {small_caps('disable')}</b> · <code>/joiningcard off</code>"
    )


def parse_toggle_arg(raw_arg: Optional[str]) -> Optional[bool]:
    """Parse `/joiningcard on|off` argument into True, False, or None (invalid/missing)."""
    val = str(raw_arg or "").strip().lower()
    if val in ("on", "enable", "enabled", "yes", "true", "1"):
        return True
    if val in ("off", "disable", "disabled", "no", "false", "0"):
        return False
    return None


def is_left_participant_action(
    action_name: Optional[str],
    *,
    left_flag: bool = False,
) -> bool:
    """Return True when a participant update indicates the user left the Voice Chat."""
    if left_flag:
        return True
    norm = str(action_name or "").strip().upper()
    return "LEFT" in norm


def is_join_participant_action(action_name: Optional[str]) -> bool:
    """Return True for genuine JOINED events (including compound flags like JOINED|UPDATED)."""
    norm = str(action_name or "").strip().upper()
    if not norm or "LEFT" in norm:
        return False
    return "JOINED" in norm


class VcJoiningCardTracker:
    """Per-chat participant & anti-spam cooldown tracker for VC Joining Cards.

    Prevents duplicate cards if Telegram emits repeated participant updates or if
    a user rapidly reconnects within `cooldown_seconds`.
    """

    def __init__(
        self,
        cooldown_seconds: float = DEFAULT_REJOIN_COOLDOWN_SECONDS,
        max_chats: int = MAX_TRACKED_CHATS,
    ) -> None:
        self._cooldown = float(cooldown_seconds)
        self._max_chats = int(max_chats)
        # chat_id -> set of user_ids currently considered inside the VC
        self._present: Dict[int, Set[int]] = {}
        # chat_id -> whether baseline presence has been initialized for the current VC
        self._initialized: Set[int] = set()
        # (chat_id, user_id) -> last announced monotonic timestamp
        self._last_announced: Dict[Tuple[int, int], float] = {}
        # chat_id -> last activity timestamp for bounded eviction
        self._chat_touched: Dict[int, float] = {}

    def _now(self, now: Optional[float]) -> float:
        return time.monotonic() if now is None else float(now)

    def _evict_if_needed(self) -> None:
        overflow = len(self._chat_touched) - self._max_chats
        if overflow <= 0:
            return
        oldest = sorted(self._chat_touched.items(), key=lambda kv: kv[1])[:overflow]
        for cid, _ in oldest:
            self.clear_chat(cid)

    def is_initialized(self, chat_id: int) -> bool:
        return int(chat_id) in self._initialized

    def mark_initialized(self, chat_id: int, now: Optional[float] = None) -> None:
        cid = int(chat_id)
        self._initialized.add(cid)
        self._present.setdefault(cid, set())
        self._chat_touched[cid] = self._now(now)
        self._evict_if_needed()

    def seed_present(
        self,
        chat_id: int,
        user_ids: Iterable[int],
        now: Optional[float] = None,
    ) -> None:
        """Record users who are already in VC so existing listeners aren't re-announced."""
        cid = int(chat_id)
        now_ts = self._now(now)
        bucket = self._present.setdefault(cid, set())
        for uid in user_ids:
            if isinstance(uid, int) and uid > 0:
                bucket.add(uid)
        self._initialized.add(cid)
        self._chat_touched[cid] = now_ts
        self._evict_if_needed()

    def should_announce_join(
        self,
        chat_id: int,
        user_id: int,
        *,
        skip_ids: Optional[Set[int]] = None,
        now: Optional[float] = None,
    ) -> bool:
        """Return True iff a new VC Joining Card should be sent for `(chat_id, user_id)`."""
        if not isinstance(user_id, int) or user_id <= 0:
            return False
        if skip_ids and user_id in skip_ids:
            return False

        cid = int(chat_id)
        now_ts = self._now(now)
        bucket = self._present.setdefault(cid, set())
        self._initialized.add(cid)
        self._chat_touched[cid] = now_ts

        # Already marked present in this VC -> ignore duplicate/mute/unmute updates
        if user_id in bucket:
            return False

        key = (cid, user_id)
        last_ts = self._last_announced.get(key)
        bucket.add(user_id)
        if last_ts is not None and (now_ts - last_ts) < self._cooldown:
            return False

        self._last_announced[key] = now_ts
        self._evict_if_needed()
        return True

    def sync_live_participants(
        self,
        chat_id: int,
        live_user_ids: Iterable[int],
        *,
        skip_ids: Optional[Set[int]] = None,
        announce_if_uninitialized: bool = False,
        now: Optional[float] = None,
    ) -> list[int]:
        """Reconcile a live snapshot of VC participant IDs and return newly joined user IDs.

        - Removes users who have left since the last snapshot (so future rejoins announce).
        - If the chat has not been initialized yet and `announce_if_uninitialized` is False,
          seeds existing listeners silently and returns `[]`.
        - Otherwise announces every user newly present who passes skip & cooldown checks.
        """
        cid = int(chat_id)
        now_ts = self._now(now)
        live_clean = {int(uid) for uid in live_user_ids if isinstance(uid, int) and uid > 0}

        if cid not in self._initialized and not announce_if_uninitialized:
            self.seed_present(cid, live_clean, now=now_ts)
            return []

        self._initialized.add(cid)
        prev = self._present.setdefault(cid, set())
        self._chat_touched[cid] = now_ts

        # Mark anyone who disappeared from the live snapshot as having left
        for gone_uid in list(prev - live_clean):
            prev.discard(gone_uid)

        newly_joined: list[int] = []
        for uid in sorted(live_clean):
            if uid in prev:
                continue
            if self.should_announce_join(cid, uid, skip_ids=skip_ids, now=now_ts):
                newly_joined.append(uid)

        return newly_joined

    def mark_left(self, chat_id: int, user_id: int) -> None:
        """Mark a participant as having left the VC so future rejoins can be announced."""
        if not isinstance(user_id, int) or user_id <= 0:
            return
        cid = int(chat_id)
        bucket = self._present.get(cid)
        if bucket:
            bucket.discard(user_id)

    def clear_chat(self, chat_id: int) -> None:
        """Clear all tracked presence & cooldowns for a chat when its VC ends."""
        cid = int(chat_id)
        self._present.pop(cid, None)
        self._initialized.discard(cid)
        self._chat_touched.pop(cid, None)
        for key in [k for k in self._last_announced if k[0] == cid]:
            self._last_announced.pop(key, None)


vc_joining_card_tracker = VcJoiningCardTracker()
