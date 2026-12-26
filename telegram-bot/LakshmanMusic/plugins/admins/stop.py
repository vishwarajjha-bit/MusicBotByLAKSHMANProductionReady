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
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.utils.database import set_autoplay, set_loop
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup
from LakshmanMusic.utils.rich_ui import send_rich_receipt
from config import BANNED_USERS


@app.on_message(
    filters.command(["end", "stop", "cend", "cstop"]) & filters.group & ~BANNED_USERS
)
@AdminRightsCheck
async def stop_music(cli, message: Message, _, chat_id):
    if len(message.command) != 1:
        return
    try:
        from LakshmanMusic.utils.download_manager import cancel_chat_downloads

        cancel_chat_downloads(chat_id, reason="/end command")
    except Exception:
        pass
    await set_autoplay(chat_id, False)
    await set_loop(chat_id, 0)
    await Lakshman.stop_stream(chat_id)
    await Lakshman.stop_stream_force(chat_id)
    sent = await send_rich_receipt(
        message.chat.id,
        _["admin_5"].format(message.from_user.mention),
        reply_markup=close_markup(_),
        fallback_client=cli,
        reply_to_message_id=getattr(message, "id", None),
    )
    schedule_ephemeral_delete(sent)
