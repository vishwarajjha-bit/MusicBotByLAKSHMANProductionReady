#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import random

from pyrogram import filters
from pyrogram.types import Message

from LakshmanMusic import app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup
from config import BANNED_USERS


@app.on_message(
    filters.command(["shuffle", "cshuffle"]) & filters.group & ~BANNED_USERS
)
@AdminRightsCheck
async def admins(Client, message: Message, _, chat_id):
    check = db.get(chat_id)
    if not check:
        sent = await message.reply_text(_["queue_2"])
        schedule_ephemeral_delete(sent)
        return
    try:
        popped = check.pop(0)
    except:
        sent = await message.reply_text(_["admin_15"], reply_markup=close_markup(_))
        schedule_ephemeral_delete(sent)
        return
    check = db.get(chat_id)
    if not check:
        check.insert(0, popped)
        sent = await message.reply_text(_["admin_15"], reply_markup=close_markup(_))
        schedule_ephemeral_delete(sent)
        return
    random.shuffle(check)
    check.insert(0, popped)
    try:
        from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

        await sync_chat_state(chat_id)
    except Exception:
        pass
    sent = await message.reply_text(
        _["admin_16"].format(message.from_user.mention), reply_markup=close_markup(_)
    )
    schedule_ephemeral_delete(sent)
