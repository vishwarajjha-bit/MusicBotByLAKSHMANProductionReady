"""
Voice Chat Invitation Coated-Box Plugin & Auto-Delete Watcher.

Features:
- Listens for Telegram `video_chat_members_invited` service messages in groups.
- Sends a stylish HTML coated quote box (`<blockquote>`) announcing who invited whom into VC.
- Automatically deletes the invitation box as soon as the invited user joins the VC (via both
  instant PyTgCalls participant updates AND a lightweight on-demand MTProto participant check
  that works even when the bot is not currently playing music in VC).
- Automatically cleans up pending invite boxes when the VC ends.
- Per-group `/invite on` and `/invite off` toggle (restricted to Group VC Admins / Owner / Sudoers,
  including seamless 1-tap verification for Anonymous Group Admins).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Iterable, Optional, Set

from pyrogram import filters, raw
from pyrogram.types import Message

from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.core.userbot import assistantids
from LakshmanMusic.utils.admin_rights import (
    check_user_vc_rights,
    is_group_anonymous_message,
    prompt_anonymous_verification,
)
from LakshmanMusic.utils.database import (
    get_assistant,
    group_assistant,
    is_active_chat,
    is_vc_invite_enabled,
    vc_invite_off,
    vc_invite_on,
)
from LakshmanMusic.utils.font import sans_bold, small_caps
from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel
from LakshmanMusic.utils.vc_invite_tracker import (
    build_invite_toggle_rich_payload,
    build_vc_invite_rich_payload,
    format_invite_toggle_box,
    format_user_mention,
    format_vc_invite_box,
    vc_invite_tracker,
)
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)

# High priority (-1) so VC invite boxes post instantly without waiting behind other group handlers
INVITE_GROUP = -1
POLL_INTERVAL_SECONDS = 1.5

_wake_event: Optional[asyncio.Event] = None
_watcher_task: Optional[asyncio.Task] = None


def _get_wake_event() -> asyncio.Event:
    global _wake_event
    if _wake_event is None:
        _wake_event = asyncio.Event()
    return _wake_event


def _wake_watcher() -> None:
    try:
        _get_wake_event().set()
    except Exception:
        pass


async def _safe_delete_messages(chat_id: int, message_ids: Iterable[int]) -> None:
    ids = [int(mid) for mid in message_ids if mid]
    if not ids:
        return
    try:
        await app.delete_messages(chat_id=chat_id, message_ids=ids)
    except Exception:
        # Fallback one-by-one in case one message was already deleted manually
        for mid in ids:
            try:
                await app.delete_messages(chat_id=chat_id, message_ids=mid)
            except Exception:
                continue


async def _apply_reconcile_actions(chat_id: int, joined_ids: Iterable[int]) -> None:
    to_delete, to_edit = vc_invite_tracker.reconcile_joined(chat_id, joined_ids)
    if to_delete:
        await _safe_delete_messages(chat_id, to_delete)
    for entry in to_edit:
        try:
            await edit_rich_panel(
                entry.chat_id,
                entry.message_id,
                **entry.render_rich_payload(),
                disable_web_page_preview=True,
            )
        except Exception:
            try:
                await app.edit_message_text(
                    chat_id=entry.chat_id,
                    message_id=entry.message_id,
                    text=entry.render_text(),
                    disable_web_page_preview=True,
                )
            except Exception:
                pass


def _extract_message_id(result) -> Optional[int]:
    if result is None:
        return None
    if isinstance(result, dict):
        mid = result.get("message_id")
        return int(mid) if mid else None
    mid = getattr(result, "id", None) or getattr(result, "message_id", None)
    return int(mid) if mid else None


async def notify_vc_user_joined(chat_id: int, user_id: int) -> None:
    """Instant hook called by PyTgCalls when a participant joins the Voice Chat."""
    if not user_id or not vc_invite_tracker.has_pending(chat_id):
        return
    try:
        await _apply_reconcile_actions(chat_id, [int(user_id)])
    except Exception as exc:
        LOGGER.debug("notify_vc_user_joined failed for chat %s: %s", chat_id, exc)


async def clear_vc_invite_boxes(chat_id: int, *, delete_messages: bool = True) -> None:
    """Clear and optionally delete all pending VC invitation boxes for a chat."""
    msg_ids = vc_invite_tracker.clear_chat(chat_id)
    if delete_messages and msg_ids:
        await _safe_delete_messages(chat_id, msg_ids)


async def _fetch_live_vc_participant_ids(chat_id: int) -> Optional[Set[int]]:
    """Fetch user IDs currently in the group's Voice Chat.

    Returns:
      - `set[int]` of participant user IDs when the VC is active.
      - `None` when the VC has definitely ended (no active call in full chat).
    Raises on transient RPC/network errors so the caller skips this poll cycle safely.
    """
    # Fast path: when music stream is active in this chat, PyTgCalls already tracks participants
    if await is_active_chat(chat_id):
        try:
            call_assistant = await group_assistant(Lakshman, chat_id)
            participants = await call_assistant.get_participants(chat_id)
            if participants is not None:
                ids: Set[int] = set()
                for p in participants:
                    uid = getattr(p, "user_id", None)
                    if isinstance(uid, int) and uid > 0:
                        ids.add(uid)
                return ids
        except Exception:
            # Fall through to raw MTProto lookup below
            pass

    # General path (works even when the bot is NOT streaming music in the VC)
    ub = await get_assistant(chat_id)
    peer = await ub.resolve_peer(chat_id)

    if isinstance(peer, raw.types.InputPeerChannel):
        full = await ub.invoke(
            raw.functions.channels.GetFullChannel(
                channel=raw.types.InputChannel(
                    channel_id=peer.channel_id,
                    access_hash=peer.access_hash,
                )
            )
        )
        call = getattr(full.full_chat, "call", None)
    elif isinstance(peer, raw.types.InputPeerChat):
        full = await ub.invoke(
            raw.functions.messages.GetFullChat(chat_id=peer.chat_id)
        )
        call = getattr(full.full_chat, "call", None)
    else:
        return set()

    if call is None:
        # Voice chat is no longer active in this group
        return None

    res = await ub.invoke(
        raw.functions.phone.GetGroupParticipants(
            call=call,
            ids=[],
            sources=[],
            offset="",
            limit=100,
        )
    )
    active_ids: Set[int] = set()
    for p in getattr(res, "participants", []) or []:
        if getattr(p, "left", False):
            continue
        p_peer = getattr(p, "peer", None)
        uid = getattr(p_peer, "user_id", None)
        if isinstance(uid, int) and uid > 0:
            active_ids.add(uid)
    return active_ids


async def vc_invite_watcher() -> None:
    """Lazy on-demand watcher: runs ONLY while at least one chat has pending VC invites."""
    global _watcher_task
    wake = _get_wake_event()
    try:
        while True:
            chat_ids = vc_invite_tracker.active_chat_ids()
            if not chat_ids:
                # Auto-stop cleanly when there are no pending invites
                break

            for cid in chat_ids:
                if not vc_invite_tracker.has_pending(cid):
                    continue
                try:
                    participant_ids = await _fetch_live_vc_participant_ids(cid)
                except Exception as exc:
                    LOGGER.debug("vc_invite_watcher poll skipped for %s: %s", cid, exc)
                    continue

                if participant_ids is None:
                    await clear_vc_invite_boxes(cid, delete_messages=True)
                elif participant_ids:
                    await _apply_reconcile_actions(cid, participant_ids)

            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), timeout=POLL_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        LOGGER.warning("vc_invite_watcher recovered from error: %s", exc)
    finally:
        if _watcher_task is asyncio.current_task():
            _watcher_task = None


def _start_invite_watcher_if_needed() -> None:
    """Start the lazy VC invite watcher ONLY when an invite box is actually active."""
    global _watcher_task
    if _watcher_task is not None and not _watcher_task.done():
        _wake_watcher()
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _watcher_task = loop.create_task(vc_invite_watcher())


def _stop_invite_watcher_if_idle() -> None:
    global _watcher_task
    if vc_invite_tracker.active_chat_ids():
        return
    task = _watcher_task
    _watcher_task = None
    if task is not None and not task.done():
        task.cancel()


async def _reply_toggle_rich(client, message: Message, enabled: bool, *, updated: bool) -> None:
    res = await send_rich_panel(
        message.chat.id,
        **build_invite_toggle_rich_payload(enabled, updated=updated),
        disable_web_page_preview=True,
        reply_to_message_id=getattr(message, "id", None),
        fallback_client=client,
    )
    if not res.get("ok"):
        await message.reply_text(
            format_invite_toggle_box(enabled, updated=updated),
            disable_web_page_preview=True,
        )


async def _execute_invite_toggle(client, message: Message) -> None:
    chat_id = message.chat.id
    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        enabled = await is_vc_invite_enabled(chat_id)
        await _reply_toggle_rich(client, message, enabled, updated=False)
        return

    state = str(args[1]).strip().lower()
    if state in ("on", "enable", "yes", "1"):
        await vc_invite_on(chat_id)
        await _reply_toggle_rich(client, message, True, updated=True)
    elif state in ("off", "disable", "no", "0"):
        await vc_invite_off(chat_id)
        await clear_vc_invite_boxes(chat_id, delete_messages=True)
        _stop_invite_watcher_if_idle()
        await _reply_toggle_rich(client, message, False, updated=True)
    else:
        enabled = await is_vc_invite_enabled(chat_id)
        await _reply_toggle_rich(client, message, enabled, updated=False)


@app.on_message(
    filters.command(["invite", "vcinvite"]) & filters.group & ~BANNED_USERS
)
async def vc_invite_toggle_command(client, message: Message):

    # Anonymous Group Admin -> 1-tap inline verification flow
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_invite_toggle,
            allow_authusers=False,
        )

    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    has_rights = await check_user_vc_rights(message.chat.id, from_user.id)
    if not has_rights:
        res = await send_rich_panel(
            message.chat.id,
            title=f"🚫 {sans_bold('PERMISSION REQUIRED')}",
            table_rows=[
                (
                    f"🔒 {small_caps('access')}",
                    f"{small_caps('only group admins with')} <b>{small_caps('manage video chats')}</b> {small_caps('can toggle vc invite cards.')}",
                )
            ],
            heading_level=3,
            rich_layout="clean",
            disable_web_page_preview=True,
            reply_to_message_id=getattr(message, "id", None),
            fallback_client=client,
        )
        if not res.get("ok"):
            await message.reply_text(
                f"🚫 <b>{sans_bold('PERMISSION REQUIRED')}</b>\n\n"
                f"<b>🔒 {small_caps('access')}</b> · {small_caps('only group admins with')} <b>{small_caps('manage video chats')}</b> "
                f"{small_caps('can toggle vc invite cards.')}",
                disable_web_page_preview=True,
            )
        return

    await _execute_invite_toggle(client, message)


_vc_invite_filter = getattr(
    filters,
    "video_chat_members_invited",
    filters.create(
        lambda _, __, m: bool(getattr(m, "video_chat_members_invited", None))
    ),
)


@app.on_message(
    _vc_invite_filter & filters.group,
    group=INVITE_GROUP,
)
async def handle_vc_members_invited(client, message: Message):
    chat_id = message.chat.id

    try:
        if not await is_vc_invite_enabled(chat_id):
            return
    except Exception:
        return

    invite_payload = getattr(message, "video_chat_members_invited", None)
    raw_users = list(getattr(invite_payload, "users", None) or [])
    if not raw_users:
        return

    skip_ids = {getattr(app, "id", None)} | set(assistantids)
    invited_map = {}
    for user in raw_users:
        uid = getattr(user, "id", None)
        if not isinstance(uid, int) or uid <= 0 or uid in skip_ids:
            continue
        invited_map[uid] = format_user_mention(user)

    if not invited_map:
        return

    inviter = getattr(message, "from_user", None) or getattr(message, "sender_chat", None)
    inviter_html = format_user_mention(inviter)
    invited_mentions = list(invited_map.values())
    rich_payload = build_vc_invite_rich_payload(inviter_html, invited_mentions)

    sent_msg_id: Optional[int] = None
    try:
        res = await send_rich_panel(
            chat_id,
            **rich_payload,
            disable_web_page_preview=True,
            fallback_client=client,
        )
        if res.get("ok"):
            sent_msg_id = _extract_message_id(res.get("result"))
    except Exception as exc:
        LOGGER.debug("Rich VC invite send failed in %s: %s", chat_id, exc)

    if not sent_msg_id:
        try:
            sent = await client.send_message(
                chat_id=chat_id,
                text=format_vc_invite_box(inviter_html, invited_mentions),
                disable_web_page_preview=True,
            )
            sent_msg_id = _extract_message_id(sent)
        except Exception as exc:
            LOGGER.debug("Failed to send VC invite card in %s: %s", chat_id, exc)
            return

    if not sent_msg_id:
        return

    obsolete_deletes, older_edits = vc_invite_tracker.register_invite(
        chat_id=chat_id,
        message_id=sent_msg_id,
        inviter_html=inviter_html,
        invited_users=invited_map,
    )

    if obsolete_deletes:
        await _safe_delete_messages(chat_id, obsolete_deletes)
    for old_entry in older_edits:
        try:
            await edit_rich_panel(
                old_entry.chat_id,
                old_entry.message_id,
                **old_entry.render_rich_payload(),
                disable_web_page_preview=True,
            )
        except Exception:
            try:
                await client.edit_message_text(
                    chat_id=old_entry.chat_id,
                    message_id=old_entry.message_id,
                    text=old_entry.render_text(),
                    disable_web_page_preview=True,
                )
            except Exception:
                pass

    _start_invite_watcher_if_needed()
