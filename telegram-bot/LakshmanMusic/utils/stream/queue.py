#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import secrets

from LakshmanMusic.misc import db
from LakshmanMusic.utils.formatters import check_duration, seconds_to_min
from config import autoclean, time_to_seconds


def promote_queue_item_to_next(queue_list: list | None, *, token: str | None = None) -> tuple[int, dict | None]:
    """Move the queued item matching `token` (from index >= 1) directly to index 1.

    All remaining waiting tracks keep their exact original serial order right behind it,
    so when the promoted track finishes they play one-by-one again.
    """
    if not queue_list or len(queue_list) < 2 or not token:
        return -1, None
    tok = str(token).strip()
    target_idx = -1
    for i in range(1, len(queue_list)):
        if str(queue_list[i].get("queue_token") or "") == tok:
            target_idx = i
            break
    if target_idx < 1:
        return -1, None
    item = queue_list.pop(target_idx)
    queue_list.insert(1, item)
    return target_idx, item


async def put_queue(
    chat_id,
    original_chat_id,
    file,
    title,
    duration,
    user,
    vidid,
    user_id,
    stream,
    forceplay: bool | str | None = None,
    record_recents: bool = True,
):
    title = title.title()
    try:
        duration_in_seconds = time_to_seconds(duration) - 3
    except:
        duration_in_seconds = 0
    q_token = secrets.token_hex(4)
    put = {
        "title": title,
        "dur": duration,
        "streamtype": stream,
        "by": user,
        "user_id": user_id,
        "chat_id": original_chat_id,
        "file": file,
        "vidid": vidid,
        "seconds": duration_in_seconds,
        "played": 0,
        "queue_token": q_token,
    }
    if forceplay:
        check = db.get(chat_id)
        if check:
            check.insert(0, put)
        else:
            db[chat_id] = []
            db[chat_id].append(put)
    else:
        db.setdefault(chat_id, []).append(put)
    autoclean.append(file)
    target_stats_chat = int(original_chat_id or chat_id)
    try:
        from LakshmanMusic.utils.database import record_group_play

        asyncio.create_task(
            record_group_play(
                chat_id=target_stats_chat,
                vidid=str(vidid or ""),
                title=str(title or ""),
                user_id=user_id,
                user_name=str(user or ""),
                duration_sec=max(0, int(duration_in_seconds or 0)),
            )
        )
    except Exception:
        pass
    try:
        from LakshmanMusic.utils.vc_card import vc_session_tracker

        vc_session_tracker.record_song(target_stats_chat)
    except Exception:
        pass
    return q_token


async def put_queue_index(
    chat_id,
    original_chat_id,
    file,
    title,
    duration,
    user,
    vidid,
    stream,
    forceplay: bool | str | None = None,
):
    if "20.212.146.162" in vidid:
        try:
            dur = await asyncio.get_event_loop().run_in_executor(
                None, check_duration, vidid
            )
            duration = seconds_to_min(dur)
        except:
            duration = "ᴜʀʟ sᴛʀᴇᴀᴍ"
            dur = 0
    else:
        dur = 0
    q_token = secrets.token_hex(4)
    put = {
        "title": title,
        "dur": duration,
        "streamtype": stream,
        "by": user,
        "chat_id": original_chat_id,
        "file": file,
        "vidid": vidid,
        "seconds": dur,
        "played": 0,
        "queue_token": q_token,
    }
    if forceplay:
        check = db.get(chat_id)
        if check:
            check.insert(0, put)
        else:
            db[chat_id] = []
            db[chat_id].append(put)
    else:
        db.setdefault(chat_id, []).append(put)
    return q_token
