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
from LakshmanMusic.utils.database import is_music_playing, music_off
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup
from config import BANNED_USERS


@app.on_message(filters.command(["pause", "cpause"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def pause_admin(cli, message: Message, _, chat_id):
    if not await is_music_playing(chat_id):
        sent = await message.reply_text(_["admin_1"])
        schedule_ephemeral_delete(sent)
        return
    await music_off(chat_id)
    await Lakshman.pause_stream(chat_id)
    sent = await message.reply_text(
        _["admin_2"].format(message.from_user.mention),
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
