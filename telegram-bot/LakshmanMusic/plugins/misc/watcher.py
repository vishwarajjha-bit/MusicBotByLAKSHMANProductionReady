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
from LakshmanMusic.utils.database import get_assistant

welcome = 20
close = 30


async def handle_vc_started_event(chat_id: int) -> bool:
    """
    Guard against the race where a user sends `/play` while VC is OFF and then starts
    the VC mid-download (or Telegram delivers `video_chat_started` right after `join_call`).
    Returns True if stale state was cleaned up, False if skipped to protect an active/in-progress play.
    """
    from LakshmanMusic.core.call import (
        _invalidate_pytgcalls_chat_cache,
        _is_stream_transition_active,
    )
    from LakshmanMusic.misc import db
    from LakshmanMusic.utils.database import group_assistant, is_active_chat
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    # Always invalidate any cached "no active VC" state on the assistant so join_call sees the new VC immediately
    try:
        assistant = await group_assistant(Lakshman, chat_id)
        _invalidate_pytgcalls_chat_cache(assistant, chat_id)
    except Exception:
        pass

    # Never interrupt an active /play download/join or freshly joined stream!
    try:
        if get_chat_stream_lock(chat_id).locked():
            return False
    except Exception:
        pass
    try:
        from LakshmanMusic.utils.download_manager import has_active_chat_downloads

        if has_active_chat_downloads(chat_id):
            return False
    except Exception:
        pass
    if _is_stream_transition_active(chat_id):
        return False
    try:
        if not await is_active_chat(chat_id):
            return False
    except Exception:
        return False
    try:
        queue = db.get(chat_id)
        if queue and int(queue[0].get("played") or 0) < 15:
            return False
    except Exception:
        pass

    await Lakshman.stop_stream(chat_id)
    return True


@app.on_message(filters.video_chat_started, group=welcome)
async def on_vc_started(_, message: Message):
    await handle_vc_started_event(message.chat.id)


@app.on_message(filters.video_chat_ended, group=close)
async def on_vc_ended(_, message: Message):
    await Lakshman.stop_stream(message.chat.id)
    try:
        from LakshmanMusic.plugins.misc.vc_invite import clear_vc_invite_boxes

        await clear_vc_invite_boxes(message.chat.id, delete_messages=True)
    except Exception:
        pass


@app.on_message(filters.left_chat_member, group=69)
async def bot_kick(_, msg: Message):
    if msg.left_chat_member.id == app.id:
        try:
            await Lakshman.stop_stream(msg.chat.id)
        except Exception:
            pass
        try:
            from LakshmanMusic.plugins.misc.vc_invite import clear_vc_invite_boxes

            await clear_vc_invite_boxes(msg.chat.id, delete_messages=False)
        except Exception:
            pass
        ub = await get_assistant(msg.chat.id)
        try:
            await ub.leave_chat(msg.chat.id)
        except Exception:
            pass
