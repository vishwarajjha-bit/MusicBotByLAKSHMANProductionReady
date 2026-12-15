#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram import filters
from pyrogram.types import InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import add_active_chat, is_music_playing, music_on
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup
from config import BANNED_USERS


@app.on_message(filters.command(["resume", "cresume"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def resume_com(cli, message: Message, _, chat_id):
    if await is_music_playing(chat_id):
        sent = await message.reply_text(_["admin_3"])
        schedule_ephemeral_delete(sent)
        return
    await music_on(chat_id)
    await Lakshman.resume_stream(chat_id)
    sent = await message.reply_text(
        _["admin_4"].format(message.from_user.mention),
        reply_markup=close_markup(_),
    )
    schedule_ephemeral_delete(sent)
    try:
        from LakshmanMusic.utils.miniapp_bridge import (
            ensure_now_playing_controls,
            sync_chat_state,
        )

        await ensure_now_playing_controls(chat_id, force_repost=True)
        await sync_chat_state(chat_id)
    except Exception:
        pass


@app.on_message(filters.command(["replay", "creplay"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def replay_com(cli, message: Message, _, chat_id):
    from LakshmanMusic.utils.miniapp_bridge import (
        _resolve_playable_source,
        ensure_now_playing_controls,
        sync_chat_state,
    )
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    async with get_chat_stream_lock(chat_id):
        check = db.get(chat_id)
        if not check:
            sent = await message.reply_text(_["queue_2"])
            schedule_ephemeral_delete(sent)
            return
        head = check[0]
        queued = await _resolve_playable_source(head, prefer_original=True)
        if not queued:
            sent = await message.reply_text(_["call_6"])
            schedule_ephemeral_delete(sent)
            return
        status = True if str(head.get("streamtype")) == "video" else None
        head["played"] = 0
        exis = head.get("old_dur")
        if exis:
            head["dur"] = exis
            head["seconds"] = head.get("old_second", head.get("seconds", 0))
            head["speed_path"] = None
            head["speed"] = 1.0
        try:
            await Lakshman.skip_stream(chat_id, queued, video=status)
        except Exception:
            sent = await message.reply_text(_["call_6"])
            schedule_ephemeral_delete(sent)
            return
        await add_active_chat(chat_id)
        await music_on(chat_id)
        sent = await message.reply_text(
            f"➻ sᴛʀᴇᴀᴍ ʀᴇ-ᴘʟᴀʏᴇᴅ 🎄\n│ \n└ʙʏ : {message.from_user.mention} 🥀",
            reply_markup=close_markup(_),
        )
        schedule_ephemeral_delete(sent)
        await ensure_now_playing_controls(chat_id, force_repost=True)
        try:
            await sync_chat_state(chat_id)
        except Exception:
            pass
