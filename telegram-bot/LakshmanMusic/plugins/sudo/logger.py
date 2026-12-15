#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram import filters

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import add_off, add_on
from LakshmanMusic.utils.decorators.language import language


@app.on_message(filters.command(["logger"]) & SUDOERS)
@language
async def logger(client, message, _):
    usage = _["log_1"]
    if len(message.command) != 2:
        return await message.reply_text(usage)
    state = message.text.split(None, 1)[1].strip().lower()
    if state in ("enable", "on"):
        await add_on(2)
        await message.reply_text(_["log_2"])
    elif state in ("disable", "off"):
        await add_off(2)
        await message.reply_text(_["log_3"])
    else:
        await message.reply_text(usage)
