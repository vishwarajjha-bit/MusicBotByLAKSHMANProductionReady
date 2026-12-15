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
from LakshmanMusic.core.call import autoend
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.autoend_utils import (
    MAX_AUTOEND_SECONDS,
    MIN_AUTOEND_SECONDS,
    format_seconds_short,
    parse_autoend_seconds,
    rescale_active_timers,
)
from LakshmanMusic.utils.database import (
    autoend_off,
    autoend_on,
    autoleave_off,
    autoleave_on,
    get_autoend_timeout,
    is_autoend,
    is_autoleave,
    set_autoend_timeout,
)
from LakshmanMusic.utils.font import small_caps


@app.on_message(filters.command("autoend") & SUDOERS)
async def auto_end_stream(_, message: Message):
    zerostate = await is_autoend()
    timeout_sec = await get_autoend_timeout()
    state_label = small_caps("on") if zerostate else small_caps("off")
    usage = (
        f"⏱ <b>{small_caps('auto-end stream settings')}</b>\n\n"
        f"• <b>{small_caps('status')} :</b> <code>{state_label}</code>\n"
        f"• <b>{small_caps('timeout')} :</b> <code>{format_seconds_short(timeout_sec)}</code> "
        f"(<code>{timeout_sec}s</code>)\n\n"
        f"<b>{small_caps('usage')} :</b>\n"
        f"» <code>/autoend enable</code> | <code>/autoend disable</code>\n"
        f"» <code>/autoend 30s</code> | <code>/autoend 2m</code> | <code>/autoend 5m</code>\n"
        f"<i>{small_caps('allowed range')} : {MIN_AUTOEND_SECONDS}s – {format_seconds_short(MAX_AUTOEND_SECONDS)}</i>"
    )
    if len(message.command) < 2:
        return await message.reply_text(usage)
    state = message.text.split(None, 1)[1].strip().lower()
    if state in ["enable", "on", "yes"]:
        await autoend_on()
        await message.reply_text(
            f"✅ <b>{small_caps('auto-end stream enabled')}</b>\n\n"
            f"» {small_caps('assistant will automatically leave the empty voice chat after')} "
            f"<b>{format_seconds_short(timeout_sec)}</b>."
        )
    elif state in ["disable", "off", "no"]:
        await autoend_off()
        autoend.clear()
        await message.reply_text(f"🛑 <b>{small_caps('auto-end stream disabled.')}</b>")
    else:
        parsed_sec = parse_autoend_seconds(state)
        if parsed_sec is None:
            return await message.reply_text(usage)
        saved = await set_autoend_timeout(parsed_sec)
        rescale_active_timers(autoend, saved)
        await message.reply_text(
            f"⏱ <b>{small_caps('auto-end timer updated')}</b>\n\n"
            f"» {small_caps('new idle timeout')} : <b>{format_seconds_short(saved)}</b> (<code>{saved}s</code>)\n"
            f"» {small_caps('current status')} : <code>{state_label}</code>"
        )


@app.on_message(filters.command("autoleave") & SUDOERS)
async def auto_leave_chat(_, message: Message):
    zerostate = await is_autoleave()
    usage = f"<b>ᴇxᴀᴍᴘʟᴇ :</b>\n\n/autoleave [ᴇɴᴀʙʟᴇ | ᴅɪsᴀʙʟᴇ]\n\n Current state : {zerostate}"
    if len(message.command) != 2:
        return await message.reply_text(usage)
    state = message.text.split(None, 1)[1].strip().lower()
    if state in ["enable", "on", "yes"]:
        await autoleave_on()
        await message.reply_text(
            "» ᴀᴜᴛᴏ leave chat ᴇɴᴀʙʟᴇᴅ.\n\nᴀssɪsᴛᴀɴᴛ ᴡɪʟʟ ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ ʟᴇᴀᴠᴇ ᴛʜᴇ ᴠɪᴅᴇᴏᴄʜᴀᴛ ᴀғᴛᴇʀ ғᴇᴡ ᴍɪɴs ᴡʜᴇɴ ɴᴏ ᴏɴᴇ ɪs ʟɪsᴛᴇɴɪɴɢ."
        )
    elif state in ["disable", "off", "no"]:
        await autoleave_off()
        await message.reply_text("» ᴀᴜᴛᴏ leave chat ᴅɪsᴀʙʟᴇᴅ.")
    else:
        await message.reply_text(usage)
