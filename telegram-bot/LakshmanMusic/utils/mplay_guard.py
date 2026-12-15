"""
Per-group Music Play Toggle (`/mplay on | off`) — pure helpers & CanChangeInfo permission checks.

- Default ON in every group.
- Strictly restricted to Group Creator/Owner or Group Admins with `can_change_info` (`CanChangeInfo`)
  permission (plus Bot Owner). Regular admins without `CanChangeInfo` receive a clear refusal notice.
- When disabled in a group, `/play`, `/vplay`, `/cplay`, `/cvplay`, `/playforce`, `/vplayforce` and
  Mini App play/queue actions refuse playback with a premium quoted notice showing which admin
  disabled music and how to toggle it back on/off.
- Non-music group features (VC Card, Joining Card, Invite Card, Stats, etc.) continue working normally.
"""

from __future__ import annotations

import html
from typing import Any, Dict, Optional

from LakshmanMusic.utils.font import small_caps

CHANGE_INFO_DENIED_TEXT = "You don't have CanChangeInfo permission to do this."


def member_has_change_info_right(status: Any, privileges: Any) -> bool:
    """Return True iff the chat member is the group Owner/Creator or an Admin with `can_change_info`."""
    status_name = str(getattr(status, "name", status) or "").upper()
    if status_name in ("OWNER", "CREATOR"):
        return True
    if status_name == "ADMINISTRATOR":
        return bool(getattr(privileges, "can_change_info", False))
    return False


async def check_user_change_info_rights(chat_id: int, user_id: Optional[int]) -> bool:
    """Live Telegram check: Bot Owner, Group Owner, or Group Admin with `can_change_info`."""
    if not user_id:
        return False
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False

    try:
        import config

        if getattr(config, "OWNER_ID", None) and uid == int(config.OWNER_ID):
            return True
    except Exception:
        pass

    try:
        from LakshmanMusic import app

        member = await app.get_chat_member(int(chat_id), uid)
        return member_has_change_info_right(
            getattr(member, "status", None),
            getattr(member, "privileges", None),
        )
    except Exception:
        return False


def format_mplay_actor_mention(user: Any) -> str:
    """Build a safe HTML mention for the admin who toggled `/mplay`."""
    if user is None:
        return f"<b>{small_caps('group admin')}</b>"
    if getattr(user, "is_anonymous_admin", False):
        return f"<b>{small_caps('anonymous admin')}</b>"
    uid = getattr(user, "id", None)
    first = str(getattr(user, "first_name", None) or "").strip()
    last = str(getattr(user, "last_name", None) or "").strip()
    username = str(getattr(user, "username", None) or "").strip()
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


def format_mplay_permission_denied() -> str:
    """Premium quoted refusal notice when a member/admin lacks `CanChangeInfo`."""
    return (
        f"<blockquote>🚫 <b>{small_caps('permission denied')}</b>\n\n"
        f"» <b>{CHANGE_INFO_DENIED_TEXT}</b>\n"
        f"» {small_caps('only group admins with')} <b>{small_caps('change group info')}</b> "
        f"(<code>CanChangeInfo</code>) {small_caps('permission can toggle music playback in this group.')}</blockquote>"
    )


def format_mplay_disabled_notice(status: Optional[Dict[str, Any]] = None) -> str:
    """Premium quoted notice shown when someone runs `/play` or `/vplay` while `/mplay off` is active."""
    info = status or {}
    disabled_by = str(info.get("disabled_by_mention") or "").strip()
    if not disabled_by:
        raw_name = str(info.get("disabled_by_name") or "").strip()
        disabled_by = (
            f"<b>{html.escape(raw_name[:64])}</b>"
            if raw_name
            else f"<b>{small_caps('group admin')}</b>"
        )
    return (
        f"<blockquote>🔇 <b>{small_caps('music playback is currently off')}</b>\n\n"
        f"» <b>{small_caps('disabled by')} :</b> {disabled_by}\n"
        f"» <b>{small_caps('how to enable / disable')} :</b> <code>/mplay on</code> | <code>/mplay off</code>\n\n"
        f"<i>{small_caps('an admin with')} <code>CanChangeInfo</code> "
        f"{small_caps('permission can run')} <code>/mplay on</code> "
        f"{small_caps('to resume music in this group.')}</i></blockquote>"
    )


def format_mplay_toggle_box(
    enabled: bool,
    *,
    updated: bool = False,
    actor_mention: Optional[str] = None,
    disabled_by_mention: Optional[str] = None,
) -> str:
    """Premium quoted status/confirmation card for `/mplay [on | off]`."""
    state_emoji = "🎵" if enabled else "🔇"
    state_word = small_caps("enabled (on)") if enabled else small_caps("disabled (off)")
    heading = (
        small_caps("group music playback updated")
        if updated
        else small_caps("group music playback control")
    )
    lines = [
        f"{state_emoji} <b>{heading}</b>",
        "",
        f"<b>» {small_caps('status')} :</b> <code>{state_word}</code>",
    ]
    if updated and actor_mention:
        label = small_caps("enabled by") if enabled else small_caps("disabled by")
        lines.append(f"<b>» {label} :</b> {actor_mention}")
    elif not enabled and disabled_by_mention:
        lines.append(f"<b>» {small_caps('disabled by')} :</b> {disabled_by_mention}")
    lines.append(f"<b>» {small_caps('controls')} :</b> <code>/mplay on</code> | <code>/mplay off</code>")
    lines.append(
        f"<b>» {small_caps('required right')} :</b> <code>CanChangeInfo</code> ({small_caps('change group info')})"
    )
    lines.append("")
    if enabled:
        lines.append(
            f"<i>{small_caps('members can now play audio & video tracks using /play and /vplay.')}</i>"
        )
    else:
        lines.append(
            f"<i>{small_caps('music playback (/play & /vplay) is paused in this group. vc cards, joining cards & invite cards will keep working normally.')}</i>"
        )
    return "<blockquote>" + "\n".join(lines) + "</blockquote>"


async def is_mplay_enabled_for_stream(
    chat_id: int,
    original_chat_id: Optional[int] = None,
) -> tuple[bool, Optional[Dict[str, Any]]]:
    """Return (True, None) iff music playback is enabled for both stream chat and originating group."""
    try:
        from LakshmanMusic.utils.database import get_mplay_status
    except Exception:
        return True, None

    checked: list[int] = []
    for raw_cid in (chat_id, original_chat_id):
        if raw_cid is None:
            continue
        try:
            cid = int(raw_cid)
        except (TypeError, ValueError):
            continue
        if cid in checked:
            continue
        checked.append(cid)
        try:
            status = await get_mplay_status(cid)
        except Exception:
            continue
        if not bool(status.get("enabled", True)):
            return False, status
    return True, None


async def enforce_mplay_off_stop(chat_id: int) -> list[int]:
    """
    Immediately stop any active VC stream, clear pending queue & autoplay prefetch,
    and force-disconnect all assistant clients for this group (and its linked cmode channel).
    """
    cid_root = int(chat_id)
    targets: list[int] = [cid_root]

    try:
        from LakshmanMusic.utils.database import get_cmode

        linked = await get_cmode(cid_root)
        if linked is not None:
            linked_int = int(linked)
            if linked_int not in targets:
                targets.append(linked_int)
    except Exception:
        pass

    try:
        from LakshmanMusic.misc import db

        for active_cid, queue_items in list(db.items()):
            if not queue_items:
                continue
            try:
                head_orig = int(queue_items[0].get("chat_id") or 0)
            except Exception:
                head_orig = 0
            if head_orig == cid_root:
                active_int = int(active_cid)
                if active_int not in targets:
                    targets.append(active_int)
    except Exception:
        pass

    for target_cid in targets:
        try:
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

            clear_preloaded_autoplay(target_cid)
        except Exception:
            pass
        try:
            from LakshmanMusic.utils.database import set_autoplay, set_loop

            await set_autoplay(target_cid, False)
            await set_loop(target_cid, 0)
        except Exception:
            pass
        try:
            from LakshmanMusic.core.call import Lakshman

            await Lakshman.stop_stream(target_cid)
            await Lakshman.stop_stream_force(target_cid)
        except Exception:
            pass
        try:
            from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

            await sync_chat_state(target_cid)
        except Exception:
            pass

    return targets

