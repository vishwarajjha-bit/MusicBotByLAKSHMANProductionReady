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
from LakshmanMusic.utils.rich_ui import send_rich_receipt
from config import BANNED_USERS


@app.on_message(filters.command(["resume", "cresume"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def resume_com(cli, message: Message, _, chat_id):
    if await is_music_playing(chat_id):
        sent = await send_rich_receipt(
            message.chat.id,
            _["admin_3"],
            fallback_client=cli,
            reply_to_message_id=getattr(message, "id", None),
        )
        schedule_ephemeral_delete(sent)
        return
    await music_on(chat_id)
    await Lakshman.resume_stream(chat_id)
    sent = await send_rich_receipt(
        message.chat.id,
        _["admin_4"].format(message.from_user.mention),
        reply_markup=close_markup(_),
        fallback_client=cli,
        reply_to_message_id=getattr(message, "id", None),
    )
    schedule_ephemeral_delete(sent)


@app.on_message(filters.command(["replay", "creplay"]) & filters.group & ~BANNED_USERS)
@AdminRightsCheck
async def replay_com(cli, message: Message, _, chat_id):
    import os
    from LakshmanMusic import YouTube
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    async with get_chat_stream_lock(chat_id):
        check = db.get(chat_id)
        if not check:
            sent = await send_rich_receipt(
                message.chat.id,
                _["queue_2"],
                fallback_client=cli,
                reply_to_message_id=getattr(message, "id", None),
            )
            schedule_ephemeral_delete(sent)
            return
        head = check[0]
        raw_file = str(head.get("file") or "")
        queued = raw_file if (raw_file and (os.path.exists(raw_file) or raw_file.startswith(("http://", "https://")))) else None
        status = True if str(head.get("streamtype")) == "video" else None
        if not queued:
            vidid = str(head.get("vidid") or "")
            if vidid and vidid not in ("telegram", "soundcloud", "live"):
                try:
                    if "live_" in raw_file:
                        n, link = await YouTube.video(vidid, True)
                        queued = link if n else None
                    elif "index_" in raw_file:
                        queued = vidid
                    else:
                        queued, _direct = await YouTube.download(
                            vidid,
                            message,
                            videoid=True,
                            video=status,
                        )
                        if queued and not _direct:
                            head["stream_url"] = queued
                        elif queued:
                            head["file"] = queued
                except Exception:
                    queued = None
        if not queued:
            sent = await send_rich_receipt(
                message.chat.id,
                _["call_6"],
                fallback_client=cli,
                reply_to_message_id=getattr(message, "id", None),
            )
            schedule_ephemeral_delete(sent)
            return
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
            sent = await send_rich_receipt(
                message.chat.id,
                _["call_6"],
                fallback_client=cli,
                reply_to_message_id=getattr(message, "id", None),
            )
            schedule_ephemeral_delete(sent)
            return
        await add_active_chat(chat_id)
        await music_on(chat_id)
        sent = await send_rich_receipt(
            message.chat.id,
            f"<b>♻️ sᴛʀᴇᴀᴍ ʀᴇ-ᴘʟᴀʏᴇᴅ</b>\n└ <b>ʙʏ :</b> {message.from_user.mention}",
            reply_markup=close_markup(_),
            fallback_client=cli,
            reply_to_message_id=getattr(message, "id", None),
        )
        schedule_ephemeral_delete(sent)
