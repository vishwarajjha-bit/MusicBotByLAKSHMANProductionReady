#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, Optional

from pyrogram.enums import ChatType

import config
from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman, autoend
from LakshmanMusic.misc import db
from LakshmanMusic.utils.autoend_utils import (
    DEFAULT_AUTOEND_SECONDS,
    count_human_listeners,
    evaluate_autoend_chat,
    extract_assistant_user_id,
    format_seconds_short,
)
from LakshmanMusic.utils.database import (
    get_active_chats,
    get_autoend_timeout,
    get_client,
    group_assistant,
    is_active_chat,
    is_autoend,
)


async def auto_leave():
    if config.AUTO_LEAVING_ASSISTANT:
        while not await asyncio.sleep(1800):
            from LakshmanMusic.core.userbot import assistants

            for num in assistants:
                client = await get_client(num)
                left = 0
                try:
                    async for i in client.get_dialogs():
                        if i.chat.type in [
                            ChatType.SUPERGROUP,
                            ChatType.GROUP,
                            ChatType.CHANNEL,
                        ] and (
                            i.chat.id != config.LOGGER_ID
                            and i.chat.id != -1002395523584
                        ):
                            if left == 25:
                                continue
                            if not await is_active_chat(i.chat.id):
                                try:
                                    await client.leave_chat(i.chat.id)
                                    left += 1
                                    await asyncio.sleep(5)
                                except Exception:
                                    continue
                except Exception:
                    pass


asyncio.create_task(auto_leave())


AUTOEND_GRACE_SECONDS = DEFAULT_AUTOEND_SECONDS


async def auto_end():
    while True:
        await asyncio.sleep(5)
        try:
            ender = await is_autoend()
            if not ender:
                if autoend:
                    autoend.clear()
                continue

            grace_seconds = await get_autoend_timeout()
            active_chats = list(await get_active_chats())
            active_set = set(active_chats)

            # Prune stale timers safely (never mutate dict during direct iteration)
            for stale_chat_id in list(autoend.keys()):
                if stale_chat_id not in active_set:
                    autoend.pop(stale_chat_id, None)

            for chat_id in active_chats:
                try:
                    if not await is_active_chat(chat_id):
                        autoend.pop(chat_id, None)
                        continue

                    assistant = await group_assistant(Lakshman, chat_id)
                    participants = await assistant.get_participants(chat_id)
                    assistant_uid = extract_assistant_user_id(assistant)
                    human_listeners = count_human_listeners(participants, assistant_uid)
                except Exception:
                    # Skip transient RPC errors; vc_liveness_watchdog handles closed calls
                    continue

                should_end = evaluate_autoend_chat(
                    chat_id,
                    human_listeners,
                    autoend,
                    now=datetime.now(),
                    grace_seconds=grace_seconds,
                )
                if not should_end:
                    continue

                # Capture linked/group chat ID before stop_stream clears db[chat_id]
                notify_chat_id = chat_id
                try:
                    playing = db.get(chat_id)
                    if playing and playing[0].get("chat_id"):
                        notify_chat_id = int(playing[0]["chat_id"])
                except Exception:
                    notify_chat_id = chat_id

                try:
                    await Lakshman.stop_stream(chat_id)
                except Exception as exc:
                    logging.warning("auto_end stop_stream failed for %s: %s", chat_id, exc)
                    continue

                try:
                    await app.send_message(
                        notify_chat_id,
                        f"» ʙᴏᴛ ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ ʟᴇғᴛ ᴠɪᴅᴇᴏᴄʜᴀᴛ ʙᴇᴄᴀᴜsᴇ ɴᴏ ᴏɴᴇ ᴡᴀs ʟɪsᴛᴇɴɪɴɢ ғᴏʀ {format_seconds_short(grace_seconds)}.",
                    )
                except Exception:
                    continue
        except Exception as exc:
            logging.warning("auto_end loop recovered from error: %s", exc)


asyncio.create_task(auto_end())
