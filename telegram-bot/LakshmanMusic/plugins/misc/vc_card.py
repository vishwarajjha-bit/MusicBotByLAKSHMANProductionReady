"""
Voice Chat Start & End Summary Card Plugin (`/vccard on | off`).

- Default OFF in every group.
- Controlled strictly by Group Admins, Bot Owner, and Sudoers (+ 1-tap Anonymous Admin verification).
- On `video_chat_started`: posts a sleek coated quote card with `🎧 Join VC` & `➕ Add Me`.
- On `video_chat_ended`: posts a summary card showing VC duration & total songs played.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional, Tuple

from pyrogram import filters
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.plugins.misc.vc_joining_card import (
    _build_joining_card_markup,
    _get_cached_chat_meta,
    _get_or_fetch_real_vc_link,
)
from LakshmanMusic.utils.admin_rights import (
    is_group_anonymous_message,
    prompt_anonymous_verification,
)
from LakshmanMusic.utils.database import (
    get_assistant,
    is_vc_card_enabled,
    vc_card_off,
    vc_card_on,
)
from LakshmanMusic.utils.font import sans_bold, small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel
from LakshmanMusic.utils.vc_card import (
    AUTO_DELETE_VC_CARD_SECONDS,
    GROUP_ANONYMOUS_BOT_ID,
    build_vc_ended_rich_payload,
    build_vc_started_rich_payload,
    build_vccard_toggle_rich_payload,
    extract_actor_from_admin_log,
    extract_starter_from_group_participants,
    format_vc_ended_card,
    format_vc_started_card,
    format_vccard_toggle_box,
    resolve_vc_actor_mention,
    vc_session_tracker,
)
from LakshmanMusic.utils.vc_joining_card import parse_toggle_arg
from LakshmanMusic.utils.vc_listeners import clear_vc_listener_count
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)

# Active 10-second auto-delete tasks keyed by (chat_id, message_id)
_VC_CARD_DELETE_TASKS: Dict[Tuple[int, int], asyncio.Task] = {}


def _extract_message_id(result: Any) -> Optional[int]:
    if result is None:
        return None
    if isinstance(result, dict):
        mid = result.get("message_id")
        return int(mid) if mid else None
    mid = getattr(result, "id", None)
    return int(mid) if mid else None


def _schedule_vc_card_auto_delete(
    chat_id: int,
    message_id: int,
    delay: float = AUTO_DELETE_VC_CARD_SECONDS,
) -> None:
    """Auto-delete a posted VC Start/End card cleanly after `delay` seconds (default 10s)."""
    cid = int(chat_id)
    mid = int(message_id)
    key = (cid, mid)
    old = _VC_CARD_DELETE_TASKS.pop(key, None)
    if old is not None and not old.done():
        old.cancel()

    async def _delete_worker() -> None:
        try:
            await asyncio.sleep(max(1.0, float(delay)))
            await app.delete_messages(chat_id=cid, message_ids=mid)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            LOGGER.debug("Auto-delete VC card failed for %s/%s: %s", cid, mid, exc)
        finally:
            if _VC_CARD_DELETE_TASKS.get(key) is asyncio.current_task():
                _VC_CARD_DELETE_TASKS.pop(key, None)

    try:
        _VC_CARD_DELETE_TASKS[key] = asyncio.create_task(_delete_worker())
    except RuntimeError:
        pass


async def _is_group_admin_or_owner(chat_id: int, user_id: int) -> bool:
    if not user_id:
        return False
    try:
        if getattr(config, "OWNER_ID", None) and int(user_id) == int(config.OWNER_ID):
            return True
    except Exception:
        pass
    if user_id in SUDOERS:
        return True
    try:
        member = await app.get_chat_member(chat_id, user_id)
        status = getattr(member, "status", None)
        status_name = str(getattr(status, "name", status) or "").upper()
        return status_name in ("OWNER", "CREATOR", "ADMINISTRATOR") or status in (
            ChatMemberStatus.OWNER,
            ChatMemberStatus.ADMINISTRATOR,
        )
    except Exception:
        return False


def _build_vccard_toggle_markup(chat_id: int, enabled: bool) -> InlineKeyboardMarkup:
    if enabled:
        btn = styled_button(
            text=f"🔕 {small_caps('turn off vc cards')}",
            style="danger",
            callback_data=f"vccard_set|{chat_id}|off",
        )
    else:
        btn = styled_button(
            text=f"✅ {small_caps('turn on vc cards')}",
            style="success",
            callback_data=f"vccard_set|{chat_id}|on",
        )
    return InlineKeyboardMarkup([[btn]])


async def _send_vccard_toggle_panel(
    message: Message,
    chat_id: int,
    enabled: bool,
    *,
    updated: bool,
) -> None:
    markup = _build_vccard_toggle_markup(chat_id, enabled)
    res = await send_rich_panel(
        chat_id,
        **build_vccard_toggle_rich_payload(enabled, updated=updated),
        action_buttons=markup.inline_keyboard,
        disable_web_page_preview=True,
        reply_to_message_id=getattr(message, "id", None),
        fallback_client=app,
    )
    if not res.get("ok"):
        await message.reply_text(
            format_vccard_toggle_box(enabled, updated=updated),
            reply_markup=markup,
            disable_web_page_preview=True,
        )


async def _execute_vccard_toggle(client, message: Message) -> None:
    chat_id = message.chat.id
    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        enabled = await is_vc_card_enabled(chat_id)
        await _send_vccard_toggle_panel(message, chat_id, enabled, updated=False)
        return

    parsed = parse_toggle_arg(args[1])
    if parsed is True:
        await vc_card_on(chat_id)
        await _send_vccard_toggle_panel(message, chat_id, True, updated=True)
    elif parsed is False:
        await vc_card_off(chat_id)
        await _send_vccard_toggle_panel(message, chat_id, False, updated=True)
    else:
        enabled = await is_vc_card_enabled(chat_id)
        await _send_vccard_toggle_panel(message, chat_id, enabled, updated=False)


@app.on_message(filters.command(["vccard", "vccards"]) & filters.group & ~BANNED_USERS)
async def vc_card_toggle_command(client, message: Message):
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_vccard_toggle,
            allow_authusers=False,
        )

    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await _is_group_admin_or_owner(message.chat.id, from_user.id):
        info_html = (
            f"{small_caps('only group admins or bot owner can turn')} <b>{small_caps('vc start/end cards')}</b> "
            f"{small_caps('on or off in this group.')}"
        )
        res = await send_rich_panel(
            message.chat.id,
            title=f"🚫 {sans_bold('PERMISSION REQUIRED')}",
            table_rows=[(f"💡 {small_caps('info')}", info_html)],
            heading_level=3,
            rich_layout="clean",
            disable_web_page_preview=True,
            reply_to_message_id=getattr(message, "id", None),
            fallback_client=app,
        )
        if not res.get("ok"):
            return await message.reply_text(
                f"🚫 <b>{sans_bold('PERMISSION REQUIRED')}</b>\n\n"
                f"<b>💡 {small_caps('info')}</b> · {info_html}",
                disable_web_page_preview=True,
            )
        return

    await _execute_vccard_toggle(client, message)


@app.on_callback_query(filters.regex(r"^vccard_set\|(-?\d+)\|(on|off)$") & ~BANNED_USERS)
async def cb_vc_card_toggle(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    mode = query.matches[0].group(2)

    if not await _is_group_admin_or_owner(chat_id, from_user.id):
        return await query.answer(
            small_caps("only group admins or bot owner can change vc card settings."),
            show_alert=True,
        )

    if mode == "on":
        await vc_card_on(chat_id)
        enabled = True
        await query.answer(small_caps("vc start/end cards enabled!"))
    else:
        await vc_card_off(chat_id)
        enabled = False
        await query.answer(small_caps("vc start/end cards disabled!"))

    markup = _build_vccard_toggle_markup(chat_id, enabled)
    msg_id = getattr(getattr(query, "message", None), "id", None)
    if msg_id:
        try:
            res = await edit_rich_panel(
                chat_id,
                int(msg_id),
                **build_vccard_toggle_rich_payload(enabled, updated=True),
                action_buttons=markup.inline_keyboard,
                disable_web_page_preview=True,
            )
            if res.get("ok"):
                return
        except Exception:
            pass

    try:
        await query.edit_message_text(
            format_vccard_toggle_box(enabled, updated=True),
            reply_markup=markup,
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass


_vc_start_end_filter = filters.create(
    lambda _, __, m: bool(
        getattr(m, "video_chat_started", None) or getattr(m, "video_chat_ended", None)
    )
)


async def _lookup_vc_actor_from_admin_log(chat_id: int, *, is_end: bool):
    """Best-effort lookup of real VC starter/ender in supergroups where Telegram omits from_user."""
    try:
        from pyrogram import raw

        ub = await get_assistant(chat_id)
        if ub is None:
            return None

        async def _query():
            peer = await ub.resolve_peer(int(chat_id))
            return await ub.invoke(
                raw.functions.channels.GetAdminLog(
                    channel=peer,
                    q="",
                    max_id=0,
                    min_id=0,
                    limit=5,
                    events_filter=raw.types.ChannelAdminLogEventsFilter(group_call=True),
                )
            )

        for attempt in range(2):
            if attempt > 0:
                await asyncio.sleep(0.4)
            log_res = await asyncio.wait_for(_query(), timeout=1.5)
            actor = extract_actor_from_admin_log(log_res, is_end=is_end)
            if actor is not None:
                return actor
        return None
    except Exception as exc:
        LOGGER.debug("Admin log VC actor lookup skipped for %s: %s", chat_id, exc)
        return None


async def _lookup_vc_starter_from_group_call(chat_id: int) -> Tuple[Optional[object], bool]:
    """Identify the VC starter from live Group Call participants (works even when assistant is NOT admin)."""
    try:
        from pyrogram import raw
        from LakshmanMusic.core.userbot import assistantids

        ub = await get_assistant(chat_id)
        if ub is None:
            return None, False

        async def _query():
            peer = await ub.resolve_peer(int(chat_id))
            full = await ub.invoke(raw.functions.channels.GetFullChannel(channel=peer))
            call = getattr(getattr(full, "full_chat", None), "call", None)
            if call is None:
                return None
            return await ub.invoke(
                raw.functions.phone.GetGroupParticipants(
                    call=call,
                    ids=[],
                    sources=[],
                    offset="",
                    limit=8,
                )
            )

        res = await asyncio.wait_for(_query(), timeout=1.8)
        skip = set(assistantids or [])
        if getattr(app, "id", None):
            skip.add(int(app.id))
        if getattr(ub, "id", None):
            skip.add(int(ub.id))
        user_obj, saw_anon_peer = extract_starter_from_group_participants(
            res,
            skip_ids=skip,
            chat_id=chat_id,
        )
        if user_obj is not None:
            # Verify the resolved first participant is actually an admin/owner in this group
            try:
                member = await app.get_chat_member(int(chat_id), int(user_obj.id))
                status = getattr(member, "status", None)
                status_name = str(getattr(status, "name", status) or "").upper()
                if status_name in ("OWNER", "CREATOR", "ADMINISTRATOR"):
                    return user_obj, False
            except Exception:
                return user_obj, False
        return None, saw_anon_peer
    except Exception as exc:
        LOGGER.debug("Group call participant VC starter lookup skipped for %s: %s", chat_id, exc)
        return None, False


async def _is_user_anonymous_admin_in_chat(chat_id: int, user_id: Optional[int]) -> bool:
    """Return True strictly when `user_id` actually has Telegram's `is_anonymous` admin flag enabled."""
    if not user_id:
        return False
    try:
        uid = int(user_id)
        if uid == GROUP_ANONYMOUS_BOT_ID:
            return True
        member = await app.get_chat_member(int(chat_id), uid)
        privs = getattr(member, "privileges", None)
        return bool(getattr(privs, "is_anonymous", False))
    except Exception:
        return False


@app.on_message(_vc_start_end_filter & filters.group, group=-2)
async def vc_start_end_card_listener(client, message: Message):
    chat = getattr(message, "chat", None)
    if not chat or not getattr(chat, "id", None):
        return
    cid = int(chat.id)
    group_title = getattr(chat, "title", None) or f"Group {cid}"

    is_started = bool(getattr(message, "video_chat_started", None))
    ended = getattr(message, "video_chat_ended", None)
    if not is_started and not ended:
        return

    from_user = getattr(message, "from_user", None)
    sender_chat = getattr(message, "sender_chat", None)
    is_anonymous_actor = False

    if from_user is not None:
        if getattr(from_user, "id", None) == GROUP_ANONYMOUS_BOT_ID:
            is_anonymous_actor = True
            from_user = None
    else:
        from_user = await _lookup_vc_actor_from_admin_log(cid, is_end=bool(ended))
        if from_user is None and is_started:
            from_user, is_anonymous_actor = await _lookup_vc_starter_from_group_call(cid)

    if from_user is not None and not is_anonymous_actor:
        is_anonymous_actor = await _is_user_anonymous_admin_in_chat(cid, getattr(from_user, "id", None))

    # In supergroups Telegram ALWAYS sets sender_chat=group on VC start/end service messages even for
    # non-anonymous admins, so never assume same-chat sender_chat means Anonymous Admin.
    actor_mention = resolve_vc_actor_mention(
        from_user=from_user,
        sender_chat=sender_chat,
        chat_id=cid,
        is_anonymous_actor=is_anonymous_actor,
        treat_same_chat_as_anonymous=False,
    )

    if is_started:
        vc_session_tracker.start_session(cid, starter_mention_html=actor_mention)
        try:
            if not await is_vc_card_enabled(cid):
                return
            _, username, invite_link = await _get_cached_chat_meta(cid)
            vc_invite_link = await _get_or_fetch_real_vc_link(cid)
            markup = _build_joining_card_markup(
                cid,
                username,
                invite_link,
                vc_invite_link=vc_invite_link,
            )
            res = await send_rich_panel(
                cid,
                **build_vc_started_rich_payload(group_title, actor_mention),
                action_buttons=markup.inline_keyboard if markup else None,
                disable_web_page_preview=True,
                fallback_client=app,
            )
            msg_id = _extract_message_id(res.get("result")) if res.get("ok") else None
            if not res.get("ok"):
                sent = await app.send_message(
                    chat_id=cid,
                    text=format_vc_started_card(group_title, actor_mention),
                    reply_markup=markup,
                    disable_web_page_preview=True,
                )
                msg_id = _extract_message_id(sent)
            if msg_id:
                _schedule_vc_card_auto_delete(cid, msg_id)
        except Exception as exc:
            LOGGER.debug("Failed to send VC started card in %s: %s", cid, exc)
        return

    if ended:
        clear_vc_listener_count(cid)
        starter_mention = vc_session_tracker.get_session_starter(cid)
        tg_dur = getattr(ended, "duration", None)
        dur_sec, songs_played = vc_session_tracker.end_session(
            cid,
            telegram_duration=tg_dur,
        )
        try:
            if not await is_vc_card_enabled(cid):
                return
            res = await send_rich_panel(
                cid,
                **build_vc_ended_rich_payload(
                    group_title,
                    dur_sec,
                    songs_played,
                    ender_mention_html=actor_mention,
                    starter_mention_html=starter_mention,
                ),
                disable_web_page_preview=True,
                fallback_client=app,
            )
            msg_id = _extract_message_id(res.get("result")) if res.get("ok") else None
            if not res.get("ok"):
                sent = await app.send_message(
                    chat_id=cid,
                    text=format_vc_ended_card(
                        group_title,
                        dur_sec,
                        songs_played,
                        ender_mention_html=actor_mention,
                        starter_mention_html=starter_mention,
                    ),
                    disable_web_page_preview=True,
                )
                msg_id = _extract_message_id(sent)
            if msg_id:
                _schedule_vc_card_auto_delete(cid, msg_id)
        except Exception as exc:
            LOGGER.debug("Failed to send VC ended summary card in %s: %s", cid, exc)
