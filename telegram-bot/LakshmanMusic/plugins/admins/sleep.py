"""
Voice-Chat Sleep Timer Plugin (`/sleep 30m`, `/sleep 1h`, `/sleep 5songs`, `/sleep off`, `/sleep`).
Admin-only (strict VC admin rights + anonymous group admin support).
"""

from __future__ import annotations

import asyncio

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import db
from LakshmanMusic.utils import AdminRightsCheck
from LakshmanMusic.utils.admin_rights import (
    check_user_vc_rights,
    resolve_display_mention,
)
from LakshmanMusic.utils.autoend_utils import format_seconds_short
from LakshmanMusic.utils.database import is_active_chat, is_nonadmin_chat
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.vc_features import parse_sleep_spec, sleep_timer_manager
from config import BANNED_USERS


def _sleep_keyboard(chat_id: int, has_active: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            styled_button(
                text=f"🌙 15m",
                style="primary",
                callback_data=f"sleep_set|{chat_id}|15m",
            ),
            styled_button(
                text=f"🌙 30m",
                style="primary",
                callback_data=f"sleep_set|{chat_id}|30m",
            ),
            styled_button(
                text=f"🌙 1h",
                style="primary",
                callback_data=f"sleep_set|{chat_id}|1h",
            ),
        ],
        [
            styled_button(
                text=f"🎵 2 {small_caps('songs')}",
                style="primary",
                callback_data=f"sleep_set|{chat_id}|2songs",
            ),
            styled_button(
                text=f"🎵 5 {small_caps('songs')}",
                style="primary",
                callback_data=f"sleep_set|{chat_id}|5songs",
            ),
        ],
    ]
    bottom = []
    if has_active:
        bottom.append(
            styled_button(
                text=f"🛑 {small_caps('cancel timer')}",
                style="danger",
                callback_data=f"sleep_set|{chat_id}|off",
            )
        )
    bottom.append(
        styled_button(
            text=f"✖️ {small_caps('close')}",
            style="danger",
            callback_data="close",
        )
    )
    rows.append(bottom)
    return InlineKeyboardMarkup(rows)


def _format_sleep_status(chat_id: int) -> str:
    status = sleep_timer_manager.get_status(chat_id)
    if not status:
        return (
            f"🌙 <b>{small_caps('voice chat sleep timer')}</b>\n\n"
            f"• <b>{small_caps('status')} :</b> <code>{small_caps('off')}</code>\n\n"
            f"<b>{small_caps('examples')} :</b>\n"
            f"» <code>/sleep 30m</code> — {small_caps('stop after 30 minutes')}\n"
            f"» <code>/sleep 1h</code> — {small_caps('stop after 1 hour')}\n"
            f"» <code>/sleep 5songs</code> — {small_caps('stop after 5 songs')}\n"
            f"» <code>/sleep off</code> — {small_caps('cancel active timer')}"
        )

    if status["mode"] == "time":
        rem = format_seconds_short(int(status["remaining_seconds"]))
        detail = f"<b>{rem}</b> {small_caps('remaining')}"
    else:
        songs = int(status["remaining_songs"])
        unit = small_caps("song") if songs == 1 else small_caps("songs")
        detail = f"<b>{songs}</b> {unit} {small_caps('remaining')}"

    by_line = f"\n• <b>{small_caps('set by')} :</b> {status['set_by']}" if status.get("set_by") else ""
    return (
        f"🌙 <b>{small_caps('voice chat sleep timer')}</b>\n\n"
        f"• <b>{small_caps('status')} :</b> ✅ <code>{small_caps('active')}</code>\n"
        f"• <b>{small_caps('countdown')} :</b> {detail}"
        f"{by_line}\n\n"
        f"» {small_caps('use')} <code>/sleep off</code> {small_caps('or tap below to adjust or cancel.')}"
    )


async def _sleep_countdown_worker(chat_id: int, seconds: int, notify_chat_id: int):
    try:
        await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        return

    # Verify this timer wasn't already cleared
    if sleep_timer_manager.get_status(chat_id) is None:
        return
    sleep_timer_manager.cancel(chat_id)

    if not await is_active_chat(chat_id):
        return

    try:
        await Lakshman.stop_stream(chat_id)
    except Exception:
        return

    try:
        from LakshmanMusic.utils.bot_i18n import t as tr
        from LakshmanMusic.utils.database import get_lang

        lang = await get_lang(notify_chat_id)
        await app.send_message(notify_chat_id, tr(lang, "sleep_done"))
    except Exception:
        pass


def _activate_sleep_timer(
    chat_id: int,
    notify_chat_id: int,
    spec_mode: str,
    spec_value: int,
    actor_mention: str,
) -> str:
    if spec_mode == "off":
        was_active = sleep_timer_manager.cancel(chat_id)
        if was_active:
            return (
                f"🛑 <b>{small_caps('sleep timer cancelled')}</b>\n\n"
                f"» {small_caps('cancelled by')} : {actor_mention}"
            )
        return f"ℹ️ {small_caps('no sleep timer is currently active in this voice chat.')}"

    if spec_mode == "songs":
        entry = sleep_timer_manager.set_song_timer(
            chat_id,
            spec_value,
            set_by=actor_mention,
            notify_chat_id=notify_chat_id,
        )
        songs = int(entry["remaining_songs"])
        unit = small_caps("song") if songs == 1 else small_caps("songs")
        return (
            f"🌙 <b>{small_caps('sleep timer set')}</b>\n\n"
            f"• <b>{small_caps('mode')} :</b> {small_caps('stop after')} <b>{songs} {unit}</b>\n"
            f"• <b>{small_caps('set by')} :</b> {actor_mention}\n\n"
            f"<i>{small_caps('vc playback will automatically stop once the scheduled songs finish.')}</i>"
        )

    entry = sleep_timer_manager.set_time_timer(
        chat_id,
        spec_value,
        set_by=actor_mention,
        notify_chat_id=notify_chat_id,
    )
    dur = int(entry["duration_sec"])
    task = asyncio.create_task(_sleep_countdown_worker(chat_id, dur, notify_chat_id))
    sleep_timer_manager.attach_task(chat_id, task)
    return (
        f"🌙 <b>{small_caps('sleep timer set')}</b>\n\n"
        f"• <b>{small_caps('mode')} :</b> {small_caps('stop after')} <b>{format_seconds_short(dur)}</b>\n"
        f"• <b>{small_caps('set by')} :</b> {actor_mention}\n\n"
        f"<i>{small_caps('vc playback will automatically stop when the timer expires.')}</i>"
    )


@app.on_message(
    filters.command(["sleep", "sleeptimer", "csleep"]) & filters.group & ~BANNED_USERS
)
@AdminRightsCheck
async def sleep_timer_command(cli, message: Message, _, chat_id):
    from LakshmanMusic.utils.rich_ui import send_rich_receipt

    reply_id = getattr(message, "id", None)
    playing = db.get(chat_id)
    if not playing and not await is_active_chat(chat_id):
        return await send_rich_receipt(
            message.chat.id, _["queue_2"], fallback_client=cli, reply_to_message_id=reply_id
        )

    if len(message.command) < 2:
        has_active = sleep_timer_manager.get_status(chat_id) is not None
        return await send_rich_receipt(
            message.chat.id,
            _format_sleep_status(chat_id),
            reply_markup=_sleep_keyboard(chat_id, has_active),
            fallback_client=cli,
            reply_to_message_id=reply_id,
        )

    raw_arg = message.text.split(None, 1)[1].strip()
    parsed = parse_sleep_spec(raw_arg)
    if not parsed:
        has_active = sleep_timer_manager.get_status(chat_id) is not None
        return await send_rich_receipt(
            message.chat.id,
            f"❌ {small_caps('invalid sleep timer format.')}\n\n{_format_sleep_status(chat_id)}",
            reply_markup=_sleep_keyboard(chat_id, has_active),
            fallback_client=cli,
            reply_to_message_id=reply_id,
        )

    actor_mention = await resolve_display_mention(message.chat.id, message.from_user)
    text = _activate_sleep_timer(
        chat_id,
        message.chat.id,
        parsed[0],
        parsed[1],
        actor_mention,
    )
    has_active = sleep_timer_manager.get_status(chat_id) is not None
    sent = await send_rich_receipt(
        message.chat.id,
        text,
        reply_markup=_sleep_keyboard(chat_id, has_active),
        fallback_client=cli,
        reply_to_message_id=reply_id,
    )
    schedule_ephemeral_delete(sent)


@app.on_callback_query(
    filters.regex(r"^sleep_set\|(-?\d+)\|([a-z0-9]+)$") & ~BANNED_USERS
)
async def sleep_timer_callback(client, query: CallbackQuery):
    chat_id = int(query.matches[0].group(1))
    raw_spec = query.matches[0].group(2)
    group_chat_id = query.message.chat.id if query.message else chat_id

    if not await is_active_chat(chat_id):
        return await query.answer(small_caps("no active voice chat."), show_alert=True)

    is_non_admin = await is_nonadmin_chat(group_chat_id)
    if not is_non_admin:
        has_rights = await check_user_vc_rights(
            group_chat_id,
            query.from_user.id if query.from_user else None,
            allow_authusers=True,
        )
        if not has_rights:
            return await query.answer(
                small_caps("only voice chat admins can set the sleep timer."),
                show_alert=True,
            )

    parsed = parse_sleep_spec(raw_spec)
    if not parsed:
        return await query.answer(small_caps("invalid option."), show_alert=True)

    actor_mention = await resolve_display_mention(group_chat_id, query.from_user)
    text = _activate_sleep_timer(
        chat_id,
        group_chat_id,
        parsed[0],
        parsed[1],
        actor_mention,
    )
    has_active = sleep_timer_manager.get_status(chat_id) is not None
    await query.answer(small_caps("sleep timer updated!"))
    try:
        from LakshmanMusic.utils.rich_ui import edit_rich_receipt

        await edit_rich_receipt(
            group_chat_id,
            query.message.id,
            text,
            reply_markup=_sleep_keyboard(chat_id, has_active),
            fallback_client=client,
            replace_if_needed=True,
        )
    except Exception:
        pass
