#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram import filters
from pyrogram.types import Message

from LakshmanMusic import YouTube, app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import db
from LakshmanMusic.utils import AdminRightsCheck, seconds_to_min
from LakshmanMusic.utils.database import music_on
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup, stream_markup_timer
from LakshmanMusic.utils.rich_ui import send_rich_receipt
from pyrogram.types import InlineKeyboardMarkup
from config import BANNED_USERS


@app.on_message(
    filters.command(["seek", "cseek", "seekback", "cseekback"])
    & filters.group
    & ~BANNED_USERS
)
@AdminRightsCheck
async def seek_comm(cli, message: Message, _, chat_id):
    reply_id = getattr(message, "id", None)
    if len(message.command) == 1:
        sent = await send_rich_receipt(
            message.chat.id, _["admin_20"], fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
    query = message.text.split(None, 1)[1].strip()
    if not query.isnumeric():
        sent = await send_rich_receipt(
            message.chat.id, _["admin_21"], fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
    playing = db.get(chat_id)
    if not playing:
        sent = await send_rich_receipt(
            message.chat.id, _["queue_2"], fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
    duration_seconds = int(playing[0]["seconds"])
    if duration_seconds == 0:
        sent = await send_rich_receipt(
            message.chat.id, _["admin_22"], fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
    file_path = playing[0]["file"]
    duration_played = int(playing[0]["played"])
    duration_to_skip = int(query)
    duration = playing[0]["dur"]
    if message.command[0][-2] == "c":
        if (duration_played - duration_to_skip) <= 5:
            to_seek = 0
        else:
            to_seek = duration_played - duration_to_skip
    else:
        if (duration_seconds - (duration_played + duration_to_skip)) <= 5:
            sent = await send_rich_receipt(
                message.chat.id,
                _["admin_23"].format(seconds_to_min(duration_played), duration),
                reply_markup=close_markup(_),
                fallback_client=cli,
                reply_to_message_id=reply_id,
            )
            schedule_ephemeral_delete(sent)
            return
        to_seek = duration_played + duration_to_skip
    mystic = await send_rich_receipt(
        message.chat.id, _["admin_24"], fallback_client=cli, reply_to_message_id=reply_id
    )
    if "vid_" in file_path:
        n, file_path = await YouTube.video(playing[0]["vidid"], True)
        if n == 0:
            schedule_ephemeral_delete(mystic)
            sent = await send_rich_receipt(
                message.chat.id, _["admin_22"], fallback_client=cli, reply_to_message_id=reply_id
            )
            schedule_ephemeral_delete(sent)
            return
    check = (playing[0]).get("speed_path")
    if check:
        file_path = check
    if "index_" in file_path:
        file_path = playing[0]["vidid"]
    import asyncio
    start_t = asyncio.get_running_loop().time()
    try:
        await Lakshman.seek_stream(
            chat_id,
            file_path,
            seconds_to_min(to_seek),
            duration,
            playing[0]["streamtype"],
        )
    except:
        if mystic is not None:
            sent = await mystic.edit_text(_["admin_26"], reply_markup=close_markup(_))
        else:
            sent = await send_rich_receipt(
                message.chat.id,
                _["admin_26"],
                reply_markup=close_markup(_),
                fallback_client=cli,
                reply_to_message_id=reply_id,
            )
        schedule_ephemeral_delete(sent)
        return
    elapsed = min(2, int(round(asyncio.get_running_loop().time() - start_t)))
    final_pos = max(0, min(duration_seconds - 1, to_seek + elapsed))
    db[chat_id][0]["played"] = final_pos
    try:
        await music_on(chat_id)
    except Exception:
        pass
    np_msg = db[chat_id][0].get("mystic")
    if np_msg is not None:
        try:
            from LakshmanMusic.plugins.admins.callback import checker as _np_checker

            if getattr(np_msg, "id", None) is not None:
                _np_checker.setdefault(chat_id, {})[np_msg.id] = True
        except Exception:
            pass
        try:
            await np_msg.edit_reply_markup(
                reply_markup=InlineKeyboardMarkup(
                    stream_markup_timer(_, chat_id, seconds_to_min(final_pos), duration)
                )
            )
        except Exception:
            pass
    receipt_text = _["admin_25"].format(seconds_to_min(final_pos), message.from_user.mention)
    if mystic is not None:
        sent = await mystic.edit_text(
            text=receipt_text,
            reply_markup=close_markup(_),
        )
    else:
        sent = await send_rich_receipt(
            message.chat.id,
            receipt_text,
            reply_markup=close_markup(_),
            fallback_client=cli,
            reply_to_message_id=reply_id,
        )
    schedule_ephemeral_delete(sent)
