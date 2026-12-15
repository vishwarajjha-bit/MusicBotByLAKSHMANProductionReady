#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram.enums import MessageEntityType
from pyrogram.types import Message, User

from LakshmanMusic import app


async def extract_user(m: Message) -> User | None:
    if m.reply_to_message:
        return m.reply_to_message.from_user
    if not m.command or len(m.command) < 2:
        return None
    entities = m.entities or []
    target_entity = None
    if m.text and m.text.startswith("/"):
        if len(entities) > 1:
            target_entity = entities[1]
    elif len(entities) > 0:
        target_entity = entities[0]

    raw_arg = m.command[1].strip()
    if target_entity and target_entity.type == MessageEntityType.TEXT_MENTION and target_entity.user:
        target = target_entity.user.id
    elif raw_arg.lstrip("-").isdecimal():
        target = int(raw_arg)
    else:
        target = raw_arg.lstrip("@")
    try:
        return await app.get_users(target)
    except Exception:
        return None
