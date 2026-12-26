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

from LakshmanMusic import app
from LakshmanMusic.utils.database import get_loop, set_loop
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup
from LakshmanMusic.utils.rich_ui import send_rich_receipt
from config import BANNED_USERS


@app.on_message(filters.command(["loop", "cloop"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def admins(cli, message: Message, _, chat_id):
    usage = _["admin_17"]
    reply_id = getattr(message, "id", None)
    if len(message.command) != 2:
        sent = await send_rich_receipt(
            message.chat.id, usage, fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
    state = message.text.split(None, 1)[1].strip()
    if state.isnumeric():
        state = int(state)
        if 1 <= state <= 10:
            got = await get_loop(chat_id)
            if got != 0:
                state = got + state
            if int(state) > 10:
                state = 10
            await set_loop(chat_id, state)
            sent = await send_rich_receipt(
                message.chat.id,
                _["admin_18"].format(state, message.from_user.mention),
                reply_markup=close_markup(_),
                fallback_client=cli,
                reply_to_message_id=reply_id,
            )
            schedule_ephemeral_delete(sent)
            return
        else:
            sent = await send_rich_receipt(
                message.chat.id, _["admin_17"], fallback_client=cli, reply_to_message_id=reply_id
            )
            schedule_ephemeral_delete(sent)
            return
    elif state.lower() == "enable":
        await set_loop(chat_id, 10)
        sent = await send_rich_receipt(
            message.chat.id,
            _["admin_18"].format(state, message.from_user.mention),
            reply_markup=close_markup(_),
            fallback_client=cli,
            reply_to_message_id=reply_id,
        )
        schedule_ephemeral_delete(sent)
        return
    elif state.lower() == "disable":
        await set_loop(chat_id, 0)
        sent = await send_rich_receipt(
            message.chat.id,
            _["admin_19"].format(message.from_user.mention),
            reply_markup=close_markup(_),
            fallback_client=cli,
            reply_to_message_id=reply_id,
        )
        schedule_ephemeral_delete(sent)
        return
    else:
        sent = await send_rich_receipt(
            message.chat.id, usage, fallback_client=cli, reply_to_message_id=reply_id
        )
        schedule_ephemeral_delete(sent)
        return
