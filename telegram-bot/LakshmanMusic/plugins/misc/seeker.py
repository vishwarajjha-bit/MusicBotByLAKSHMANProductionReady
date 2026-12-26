#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import time

from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import get_active_chats, is_music_playing
from LakshmanMusic.utils.playback_clock import get_stream_position


async def timer():
    next_tick = time.monotonic() + 1.0
    while True:
        delay = next_tick - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        else:
            await asyncio.sleep(0.05)
            next_tick = time.monotonic()
        next_tick += 1.0
        now_mono = time.monotonic()
        active_chats = await get_active_chats()
        for chat_id in active_chats:
            if not await is_music_playing(chat_id):
                continue
            playing = db.get(chat_id)
            if not playing:
                continue
            duration = int(playing[0]["seconds"])
            if duration == 0:
                continue
            clock_info = get_stream_position(chat_id, now_mono=now_mono)
            if clock_info is not None:
                stream_sec, _speed, paused = clock_info
                if paused:
                    continue
                target_played = min(duration, max(0, int(stream_sec)))
                db[chat_id][0]["played"] = target_played
                continue
            if db[chat_id][0]["played"] >= duration:
                continue
            db[chat_id][0]["played"] += 1


asyncio.create_task(timer())
