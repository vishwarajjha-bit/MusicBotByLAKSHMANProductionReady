#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

import asyncio
import os
import shutil
import sys

from pyrogram import filters

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import (
    get_active_chats,
    remove_active_chat,
    remove_active_video_chat,
)
from LakshmanMusic.utils.decorators.language import language


# ---------------- LOGS ----------------
@app.on_message(filters.command(["getlog", "logs", "getlogs"]) & SUDOERS)
@language
async def log_(client, message, _):
    try:
        await message.reply_document("log.txt")
    except Exception:
        await message.reply_text(_["server_1"])


# ---------------- RESTART ----------------
@app.on_message(filters.command(["restart"]) & SUDOERS)
async def restart_(_, message):
    response = await message.reply_text("ʀᴇsᴛᴀʀᴛɪɴɢ...")

    from LakshmanMusic.core.call import Lakshman

    chats = list(await get_active_chats())
    for x in chats:
        try:
            await app.send_message(
                int(x),
                "<blockquote>"
                f"🛠 <b>{app.mention} ɪs ʀᴇsᴛᴀʀᴛɪɴɢ</b>\n\n"
                "• ʙᴏᴛ ɪs ʀᴇsᴛᴀʀᴛɪɴɢ ғᴏʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ.\n"
                "• ʏᴏᴜ ᴄᴀɴ sᴛᴀʀᴛ ᴘʟᴀʏɪɴɢ ᴀɢᴀɪɴ ɪɴ 10–15 sᴇᴄᴏɴᴅs."
                "</blockquote>",
            )
        except Exception:
            pass
        try:
            await asyncio.wait_for(Lakshman.stop_stream_force(int(x)), timeout=2.5)
        except Exception:
            pass
        try:
            await remove_active_chat(x)
            await remove_active_video_chat(x)
        except Exception:
            pass

    try:
        from LakshmanMusic.utils.download_manager import cleanup_temp_files

        cleanup_temp_files(base_dir=".", max_age_sec=0.0, clean_root_temp=True)
    except Exception:
        for folder in ("downloads", "raw_files", "cache"):
            if os.path.exists(folder):
                shutil.rmtree(folder, ignore_errors=True)

    await response.edit(
        "» ʀᴇsᴛᴀʀᴛ ᴘʀᴏᴄᴇss sᴛᴀʀᴛᴇᴅ, ᴘʟᴇᴀsᴇ ᴡᴀɪᴛ ғᴏʀ ғᴇᴡ sᴇᴄᴏɴᴅs..."
    )
    os.execv(sys.executable, [sys.executable, "-m", "LakshmanMusic"])
