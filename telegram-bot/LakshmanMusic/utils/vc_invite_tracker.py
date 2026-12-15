"""
Pure, unit-testable state tracker and HTML coated-box formatter for Voice Chat invitations.

Responsibilities:
- Format safe, stylish Telegram HTML `<blockquote>` coated invitation cards using the bot's
  integrated small-caps font (`LakshmanMusic.utils.font.small_caps`) with strict `html.escape`.
- Track pending invited users per group chat & message ID.
- Reconcile joined VC participants so invitation boxes auto-delete immediately once invited
  users join (or update cleanly if multiple users were invited in one action).
- Prune stale entries cleanly so memory stays bounded.
"""

from __future__ import annotations

import html
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from LakshmanMusic.utils.font import small_caps

DEFAULT_INVITE_TTL_SECONDS = 1200.0  # 20 minutes
MAX_TRACKED_INVITES = 500


def format_user_mention(user: Any) -> str:
    """Return a safe HTML clickable mention for a Pyrogram User or Chat object."""
    if user is None:
        return f"<b>{small_caps('someone')}</b>"

    uid = getattr(user, "id", None)
    first = str(getattr(user, "first_name", None) or "").strip()
    last = str(getattr(user, "last_name", None) or "").strip()
    title = str(getattr(user, "title", None) or "").strip()
    username = str(getattr(user, "username", None) or "").strip()

    raw_name = " ".join(part for part in (first, last) if part) or title
    if not raw_name and username:
        raw_name = f"@{username}"
    if not raw_name:
        raw_name = "Member"

    safe_name = html.escape(raw_name[:64])

    # Group/channel sender_chat (negative ID) cannot use tg://user?id=
    if isinstance(uid, int) and uid > 0:
        return f'<a href="tg://user?id={uid}"><b>{safe_name}</b></a>'
    return f"<b>{safe_name}</b>"


def _join_mentions(mentions: List[str]) -> str:
    clean = [m for m in mentions if m]
    if not clean:
        return f"<b>{small_caps('a member')}</b>"
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} &amp; {clean[1]}"
    return f"{', '.join(clean[:-1])} &amp; {clean[-1]}"


def format_vc_invite_box(inviter_html: str, invited_mentions: List[str]) -> str:
    """Build a stylish Telegram HTML coated quote box (`<blockquote>`) for a VC invitation."""
    targets = _join_mentions(invited_mentions)
    return (
        f"<blockquote>🎙 <b>{small_caps('voice chat invitation')}</b>\n\n"
        f"✨ {inviter_html} {small_caps('invited')} {targets} {small_caps('to join the vc!')}\n\n"
        f"🎧 <i>{small_caps('join now — this box auto-deletes once you join.')}</i></blockquote>"
    )


def format_invite_toggle_box(enabled: bool, *, updated: bool = False) -> str:
    """Build a stylish coated quote box for `/invite`, `/invite on`, and `/invite off`."""
    status_icon = "✅" if enabled else "🔕"
    status_word = small_caps("enabled") if enabled else small_caps("disabled")
    if updated:
        headline = (
            small_caps("vc invite cards enabled")
            if enabled
            else small_caps("vc invite cards disabled")
        )
        detail = (
            small_caps(
                "now whenever anyone invites someone to vc, a coated invite box will appear and auto-delete once they join."
            )
            if enabled
            else small_caps(
                "vc invitation boxes are now turned off for this group."
            )
        )
        return (
            f"<blockquote>{status_icon} <b>{headline}</b>\n\n"
            f"» {detail}\n"
            f"» {small_caps('use')} <code>/invite on</code> {small_caps('or')} <code>/invite off</code> {small_caps('anytime.')}</blockquote>"
        )

    return (
        f"<blockquote>🎙 <b>{small_caps('vc invite notifications')}</b>\n\n"
        f"» {small_caps('current status')} : {status_icon} <b>{status_word}</b>\n\n"
        f"» <code>/invite on</code> — {small_caps('enable vc invite boxes in this group')}\n"
        f"» <code>/invite off</code> — {small_caps('disable vc invite boxes in this group')}</blockquote>"
    )


@dataclass
class PendingInviteEntry:
    chat_id: int
    message_id: int
    inviter_html: str
    invited_users: Dict[int, str] = field(default_factory=dict)
    created_at: float = 0.0

    def render_text(self) -> str:
        return format_vc_invite_box(self.inviter_html, list(self.invited_users.values()))


class VcInviteTracker:
    """In-memory tracker mapping pending VC invitation boxes to invited user IDs."""

    def __init__(
        self,
        ttl_seconds: float = DEFAULT_INVITE_TTL_SECONDS,
        max_entries: int = MAX_TRACKED_INVITES,
    ) -> None:
        self._ttl = float(ttl_seconds)
        self._max_entries = int(max_entries)
        # chat_id -> {message_id -> PendingInviteEntry}
        self._by_chat: Dict[int, Dict[int, PendingInviteEntry]] = {}

    def _now(self, now: Optional[float]) -> float:
        return time.monotonic() if now is None else float(now)

    def _total_entries(self) -> int:
        return sum(len(bucket) for bucket in self._by_chat.values())

    def register_invite(
        self,
        chat_id: int,
        message_id: int,
        inviter_html: str,
        invited_users: Dict[int, str],
        now: Optional[float] = None,
    ) -> Tuple[List[int], List[PendingInviteEntry]]:
        """Register a new VC invite message.

        If any of the newly invited user IDs were already pending in an older invite box
        in the same group, removes those user IDs from the older box to avoid duplicates.

        Returns `(obsolete_msg_ids_to_delete, older_entries_to_edit)`.
        """
        now_ts = self._now(now)
        self.prune_expired(now=now_ts)

        cid = int(chat_id)
        mid = int(message_id)
        clean_users = {int(uid): str(mention) for uid, mention in invited_users.items() if int(uid) > 0}
        if not clean_users:
            return [], []

        bucket = self._by_chat.setdefault(cid, {})
        obsolete_deletes: List[int] = []
        older_edits: List[PendingInviteEntry] = []

        # Deduplicate overlapping pending users in earlier invite messages for the same chat
        new_uids = set(clean_users.keys())
        for old_mid in list(bucket.keys()):
            if old_mid == mid:
                continue
            old_entry = bucket[old_mid]
            overlap = new_uids.intersection(old_entry.invited_users.keys())
            if not overlap:
                continue
            for uid in overlap:
                old_entry.invited_users.pop(uid, None)
            if not old_entry.invited_users:
                bucket.pop(old_mid, None)
                obsolete_deletes.append(old_mid)
            else:
                older_edits.append(old_entry)

        bucket[mid] = PendingInviteEntry(
            chat_id=cid,
            message_id=mid,
            inviter_html=inviter_html,
            invited_users=clean_users,
            created_at=now_ts,
        )

        # Enforce global cap (evict oldest entries first)
        overflow = self._total_entries() - self._max_entries
        if overflow > 0:
            all_entries = sorted(
                (entry for b in self._by_chat.values() for entry in b.values()),
                key=lambda e: e.created_at,
            )
            for victim in all_entries[:overflow]:
                b = self._by_chat.get(victim.chat_id)
                if b:
                    b.pop(victim.message_id, None)
                    if not b:
                        self._by_chat.pop(victim.chat_id, None)

        return obsolete_deletes, older_edits

    def reconcile_joined(
        self,
        chat_id: int,
        joined_user_ids: Iterable[int],
        now: Optional[float] = None,
    ) -> Tuple[List[int], List[PendingInviteEntry]]:
        """Process a set of user IDs currently present in a chat's VC.

        Returns `(msg_ids_to_delete, entries_to_edit)`:
        - `msg_ids_to_delete`: invite boxes where all invited users have now joined.
        - `entries_to_edit`: multi-user invite boxes where some users joined and others remain.
        """
        now_ts = self._now(now)
        self.prune_expired(now=now_ts)

        cid = int(chat_id)
        bucket = self._by_chat.get(cid)
        if not bucket:
            return [], []

        joined_set: Set[int] = {int(uid) for uid in joined_user_ids if isinstance(uid, int) or str(uid).isdigit()}
        if not joined_set:
            return [], []

        to_delete: List[int] = []
        to_edit: List[PendingInviteEntry] = []

        for mid in list(bucket.keys()):
            entry = bucket[mid]
            matched = joined_set.intersection(entry.invited_users.keys())
            if not matched:
                continue
            for uid in matched:
                entry.invited_users.pop(uid, None)
            if not entry.invited_users:
                bucket.pop(mid, None)
                to_delete.append(mid)
            else:
                to_edit.append(entry)

        if not bucket:
            self._by_chat.pop(cid, None)

        return to_delete, to_edit

    def remove_message(self, chat_id: int, message_id: int) -> bool:
        """Remove a single tracked invite box by message ID. Returns True if it existed."""
        cid = int(chat_id)
        mid = int(message_id)
        bucket = self._by_chat.get(cid)
        if not bucket or mid not in bucket:
            return False
        bucket.pop(mid, None)
        if not bucket:
            self._by_chat.pop(cid, None)
        return True

    def clear_chat(self, chat_id: int) -> List[int]:
        """Remove all tracked invite boxes for a chat and return their message IDs."""
        bucket = self._by_chat.pop(int(chat_id), None)
        if not bucket:
            return []
        return list(bucket.keys())

    def prune_expired(self, now: Optional[float] = None) -> int:
        """Drop expired tracking entries without deleting messages. Returns count dropped."""
        now_ts = self._now(now)
        removed = 0
        for cid in list(self._by_chat.keys()):
            bucket = self._by_chat[cid]
            for mid in list(bucket.keys()):
                if (now_ts - bucket[mid].created_at) > self._ttl:
                    bucket.pop(mid, None)
                    removed += 1
            if not bucket:
                self._by_chat.pop(cid, None)
        return removed

    def active_chat_ids(self, now: Optional[float] = None) -> List[int]:
        """Return chat IDs that currently have at least one pending invite box."""
        self.prune_expired(now=now)
        return list(self._by_chat.keys())

    def has_pending(self, chat_id: Optional[int] = None) -> bool:
        if chat_id is None:
            return bool(self._by_chat)
        return bool(self._by_chat.get(int(chat_id)))


vc_invite_tracker = VcInviteTracker()
