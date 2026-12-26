#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio

from pyrogram import filters
from pyrogram.types import Message

from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import SUDOERS, db
from LakshmanMusic.utils import AdminRightsCheck
from LakshmanMusic.utils.admin_rights import resolve_display_mention
from LakshmanMusic.utils.database import is_active_chat, is_nonadmin_chat
from LakshmanMusic.utils.decorators.language import languageCB
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
import os

from LakshmanMusic import YouTube
from LakshmanMusic.utils.inline import close_markup, speed_markup
from LakshmanMusic.utils.rich_ui import edit_rich_receipt, send_rich_receipt


async def _resolve_speed_source(item: dict) -> str | None:
    if not item:
        return None
    for key in ("file", "stream_url"):
        val = str(item.get(key) or "").strip()
        if val and (os.path.exists(val) or val.startswith(("http://", "https://"))):
            return val
    vidid = str(item.get("vidid") or "").strip()
    if vidid and vidid not in ("telegram", "soundcloud", "live"):
        try:
            is_video = str(item.get("streamtype") or "") == "video"
            path, _direct = await YouTube.download(vidid, None, videoid=True, video=is_video)
            if path:
                item["file" if _direct else "stream_url"] = path
                return path
        except Exception:
            pass
    return None
from LakshmanMusic.utils.speed_utils import (
    format_speed_label,
    is_normal_speed,
    normalize_speed_value,
)
from config import BANNED_USERS, adminlist

checker = []


@app.on_message(
    filters.command(["cspeed", "speed", "cslow", "slow", "playback", "cplayback"])
    & filters.group
    & ~BANNED_USERS
)
@AdminRightsCheck
async def playback(cli, message: Message, _, chat_id):
    reply_id = getattr(message, "id", None)
    playing = db.get(chat_id)
    if not playing:
        return await send_rich_receipt(
            message.chat.id, _["queue_2"], fallback_client=cli, reply_to_message_id=reply_id
        )
    duration_seconds = int(playing[0]["seconds"])
    if duration_seconds == 0:
        return await send_rich_receipt(
            message.chat.id, _["admin_27"], fallback_client=cli, reply_to_message_id=reply_id
        )
    file_path = await _resolve_speed_source(playing[0])
    if not file_path:
        return await send_rich_receipt(
            message.chat.id, _["admin_27"], fallback_client=cli, reply_to_message_id=reply_id
        )
    upl = speed_markup(_, chat_id)
    return await send_rich_receipt(
        message.chat.id,
        _["admin_28"].format(app.mention),
        reply_markup=upl,
        fallback_client=cli,
        reply_to_message_id=reply_id,
    )


@app.on_callback_query(filters.regex("SpeedUP") & ~BANNED_USERS)
@languageCB
async def del_back_playlist(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    callback_request = callback_data.split(None, 1)[1]
    chat, speed = callback_request.split("|")
    chat_id = int(chat)
    if not await is_active_chat(chat_id):
        return await CallbackQuery.answer(_["general_5"], show_alert=True)
    is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
    if not is_non_admin and CallbackQuery.from_user.id not in SUDOERS:
        admins = adminlist.get(CallbackQuery.message.chat.id)
        if not admins:
            return await CallbackQuery.answer(_["admin_13"], show_alert=True)
        else:
            if CallbackQuery.from_user.id not in admins:
                return await CallbackQuery.answer(_["admin_14"], show_alert=True)
    playing = db.get(chat_id)
    if not playing:
        return await CallbackQuery.answer(_["queue_2"], show_alert=True)
    duration_seconds = int(playing[0]["seconds"])
    if duration_seconds == 0:
        return await CallbackQuery.answer(_["admin_27"], show_alert=True)
    file_path = await _resolve_speed_source(playing[0])
    if not file_path:
        return await CallbackQuery.answer(_["admin_27"], show_alert=True)
    target_speed = normalize_speed_value(speed)
    speed_label = format_speed_label(target_speed)
    current_speed = normalize_speed_value((playing[0]).get("speed") or 1.0)
    if is_normal_speed(target_speed) and is_normal_speed(current_speed):
        return await CallbackQuery.answer(
            _["admin_29"],
            show_alert=True,
        )
    if chat_id in checker:
        return await CallbackQuery.answer(
            _["admin_30"],
            show_alert=True,
        )
    else:
        checker.append(chat_id)
    try:
        await CallbackQuery.answer(
            _["admin_31"],
        )
    except Exception:
        pass
    actor_mention = await resolve_display_mention(
        CallbackQuery.message.chat.id, CallbackQuery.from_user
    )
    cb_chat_id = CallbackQuery.message.chat.id
    cb_msg_id = CallbackQuery.message.id
    mystic = await edit_rich_receipt(
        cb_chat_id,
        cb_msg_id,
        _["admin_32"].format(actor_mention),
        fallback_client=client,
        replace_if_needed=True,
    )
    target_mid = getattr(mystic, "id", cb_msg_id)
    try:
        await Lakshman.speedup_stream(
            chat_id,
            file_path,
            target_speed,
            playing,
        )
    except Exception:
        if chat_id in checker:
            checker.remove(chat_id)
        sent = await edit_rich_receipt(
            cb_chat_id,
            target_mid,
            _["admin_33"],
            reply_markup=close_markup(_),
            fallback_client=client,
            replace_if_needed=True,
        )
        schedule_ephemeral_delete(sent)
        return
    if chat_id in checker:
        checker.remove(chat_id)
    sent = await edit_rich_receipt(
        cb_chat_id,
        target_mid,
        _["admin_34"].format(speed_label, actor_mention),
        reply_markup=close_markup(_),
        fallback_client=client,
        replace_if_needed=True,
    )
    schedule_ephemeral_delete(sent)
