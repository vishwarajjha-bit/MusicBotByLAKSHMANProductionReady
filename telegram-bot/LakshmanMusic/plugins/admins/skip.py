#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio

from pyrogram import filters
from pyrogram.types import InlineKeyboardMarkup, Message

import config
from LakshmanMusic import YouTube, app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import get_autoplay, get_loop, record_played_track
from LakshmanMusic.utils.decorators import AdminRightsCheck
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline import close_markup, stream_markup
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.rich_ui import send_rich_receipt
from LakshmanMusic.utils.stream.autoclear import auto_clean
from LakshmanMusic.utils.thumbnails import get_thumb
from config import BANNED_USERS


def _schedule_miniapp_sync(chat_id: int) -> None:
    try:
        from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

        schedule_next_preload(chat_id)
    except Exception:
        pass


async def delete_old_message(chat_id: int):
    try:
        old = db.get(chat_id, [{}])[0].get("mystic")
        if old:
            await old.delete()
    except:
        pass


async def _reply_photo_or_text(message: Message, photo, caption: str, reply_markup):
    target_chat_id = message.chat.id
    try:
        from LakshmanMusic.utils.vc_listeners import (
            apply_listeners_line_to_caption,
            get_vc_listener_count,
        )

        cached_listeners = get_vc_listener_count(target_chat_id)
        if cached_listeners > 0:
            caption = apply_listeners_line_to_caption(caption, cached_listeners)
    except Exception:
        pass

    rich_supported = True
    try:
        from LakshmanMusic.utils.rich_ui import is_rich_supported, send_rich_music_card

        rich_supported = is_rich_supported()
        rich_msg = await send_rich_music_card(
            target_chat_id,
            photo=photo,
            caption_html=caption,
            reply_markup=reply_markup,
            fallback_client=app,
            reply_to_message_id=getattr(message, "id", None),
        )
        if rich_msg is not None:
            return rich_msg
        rich_supported = is_rich_supported()
    except Exception:
        pass

    if rich_supported:
        return None
    if photo:
        try:
            return await message.reply_photo(
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
            )
        except Exception:
            pass
    try:
        return await message.reply_text(
            text=caption,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        return None


@app.on_message(
    filters.command(["skip", "cskip", "next", "cnext"]) & filters.group & ~BANNED_USERS
)
@AdminRightsCheck
async def skip(cli, message: Message, _, chat_id):
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    async with get_chat_stream_lock(chat_id):
        return await _skip_locked(cli, message, _, chat_id)


async def _skip_locked(cli, message: Message, _, chat_id):
    await delete_old_message(chat_id)
    from LakshmanMusic.utils.mplay_guard import is_mplay_enabled_for_stream

    if not (await is_mplay_enabled_for_stream(chat_id, message.chat.id))[0]:
        await Lakshman.stop_stream_force(chat_id)
        return
    reply_id = getattr(message, "id", None)
    if not len(message.command) < 2:
        loop = await get_loop(chat_id)
        if loop != 0:
            sent = await send_rich_receipt(
                message.chat.id, _["admin_8"], fallback_client=cli, reply_to_message_id=reply_id
            )
            schedule_ephemeral_delete(sent)
            return
        state = message.text.split(None, 1)[1].strip()
        if state.isnumeric():
            state = int(state)
            check = db.get(chat_id)
            if check:
                count = len(check)
                if count > 2:
                    count = int(count - 1)
                    if 1 <= state <= count:
                        for x in range(state):
                            popped = None
                            try:
                                popped = check.pop(0)
                            except:
                                sent = await send_rich_receipt(
                                    message.chat.id, _["admin_12"], fallback_client=cli, reply_to_message_id=reply_id
                                )
                                schedule_ephemeral_delete(sent)
                                return
                            if popped:
                                await auto_clean(popped)
                            if not check:
                                try:
                                    sent = await send_rich_receipt(
                                        message.chat.id,
                                        _["admin_6"].format(
                                            message.from_user.mention,
                                            message.chat.title,
                                        ),
                                        reply_markup=close_markup(_),
                                        fallback_client=cli,
                                        reply_to_message_id=reply_id,
                                    )
                                    schedule_ephemeral_delete(sent)
                                    await Lakshman.stop_stream(chat_id)
                                except:
                                    return
                                break
                    else:
                        sent = await send_rich_receipt(
                            message.chat.id, _["admin_11"].format(count), fallback_client=cli, reply_to_message_id=reply_id
                        )
                        schedule_ephemeral_delete(sent)
                        return
                else:
                    sent = await send_rich_receipt(
                        message.chat.id, _["admin_10"], fallback_client=cli, reply_to_message_id=reply_id
                    )
                    schedule_ephemeral_delete(sent)
                    return
            else:
                sent = await send_rich_receipt(
                    message.chat.id, _["queue_2"], fallback_client=cli, reply_to_message_id=reply_id
                )
                schedule_ephemeral_delete(sent)
                return
        else:
            sent = await send_rich_receipt(
                message.chat.id, _["admin_9"], fallback_client=cli, reply_to_message_id=reply_id
            )
            schedule_ephemeral_delete(sent)
            return
    else:
        check = db.get(chat_id)
        popped = None
        try:
            popped = check.pop(0)
            if popped:
                record_played_track(chat_id, popped.get("vidid"), popped.get("title"))
                await auto_clean(popped)
            if not check and popped and await get_autoplay(chat_id):
                from LakshmanMusic.utils.autoplay_prefetch import resolve_or_consume_autoplay

                if await resolve_or_consume_autoplay(chat_id, popped, message.chat.id):
                    check = db.get(chat_id)
            if not check:
                sent = await send_rich_receipt(
                    message.chat.id,
                    _["admin_6"].format(
                        message.from_user.mention, message.chat.title
                    ),
                    reply_markup=close_markup(_),
                    fallback_client=cli,
                    reply_to_message_id=reply_id,
                )
                schedule_ephemeral_delete(sent)
                try:
                    await Lakshman.stop_stream(chat_id)
                    _schedule_miniapp_sync(chat_id)
                    return
                except:
                    return
        except:
            try:
                sent = await send_rich_receipt(
                    message.chat.id,
                    _["admin_6"].format(
                        message.from_user.mention, message.chat.title
                    ),
                    reply_markup=close_markup(_),
                    fallback_client=cli,
                    reply_to_message_id=reply_id,
                )
                schedule_ephemeral_delete(sent)
                await Lakshman.stop_stream(chat_id)
                _schedule_miniapp_sync(chat_id)
                return
            except:
                return
    queued = check[0]["file"]
    title = (check[0]["title"]).title()
    user = check[0]["by"]
    streamtype = check[0]["streamtype"]
    videoid = check[0]["vidid"]
    status = True if str(streamtype) == "video" else None
    db[chat_id][0]["played"] = 0
    exis = (check[0]).get("old_dur")
    if exis:
        db[chat_id][0]["dur"] = exis
        db[chat_id][0]["seconds"] = check[0]["old_second"]
        db[chat_id][0]["speed_path"] = None
        db[chat_id][0]["speed"] = 1.0
    if "live_" in queued:
        n, link = await YouTube.video(videoid, True)
        if n == 0:
            return await send_rich_receipt(
                message.chat.id, _["admin_7"].format(title), fallback_client=cli, reply_to_message_id=reply_id
            )
        try:
            image = await YouTube.thumbnail(videoid, True)
        except:
            image = None
        try:
            await Lakshman.skip_stream(chat_id, link, video=status, image=image)
        except:
            return await send_rich_receipt(
                message.chat.id, _["call_6"], fallback_client=cli, reply_to_message_id=reply_id
            )
        button = stream_markup(_, chat_id)
        await delete_old_message(chat_id)
        cap = _["stream_1"].format(
            f"https://t.me/{app.username}?start=info_{videoid}",
            title[:23],
            check[0]["dur"],
            user,
        )
        try:
            img = await get_thumb(
                videoid,
                title=title,
                duration=check[0]["dur"],
            )
        except Exception:
            img = None
        run = await _reply_photo_or_text(
            message,
            img,
            cap,
            InlineKeyboardMarkup(button),
        )
        db[chat_id][0]["mystic"] = run
        db[chat_id][0]["markup"] = "tg"
    elif "vid_" in queued:
        from LakshmanMusic.utils.loading_bar import render_loading_bar

        mystic = await message.reply_text(
            render_loading_bar(
                30,
                "Downloading next track…",
                title=str(check[0].get("title") or ""),
                mode="video" if status else "queue",
            ),
            disable_web_page_preview=True,
        )
        try:
            from LakshmanMusic.utils.formatters import time_to_seconds as _tts

            exp_dur = int(_tts(check[0].get("dur")) or 0) or (
                int(check[0].get("seconds") or 0) + 3 if int(check[0].get("seconds") or 0) > 0 else 0
            )
            file_path, _direct = await YouTube.download(
                videoid,
                mystic,
                videoid=True,
                video=status,
                expected_duration_sec=exp_dur,
                expected_title=str(check[0].get("title") or "").strip(),
            )
        except:
            return await mystic.edit_text(_["call_6"])
        try:
            image = await YouTube.thumbnail(videoid, True)
        except:
            image = None
        try:
            await Lakshman.skip_stream(chat_id, file_path, video=status, image=image)
        except:
            return await mystic.edit_text(_["call_6"])
        if file_path and db.get(chat_id):
            if _direct:
                db[chat_id][0]["file"] = file_path
            else:
                db[chat_id][0]["stream_url"] = file_path
        button = stream_markup(_, chat_id)
        await delete_old_message(chat_id)
        cap = _["stream_1"].format(
            f"https://t.me/{app.username}?start=info_{videoid}",
            title[:23],
            check[0]["dur"],
            user,
        )
        try:
            img = await get_thumb(
                videoid,
                title=title,
                duration=check[0]["dur"],
                thumb_url=image,
            )
        except Exception:
            img = None
        run = await _reply_photo_or_text(
            message,
            img,
            cap,
            InlineKeyboardMarkup(button),
        )
        db[chat_id][0]["mystic"] = run
        db[chat_id][0]["markup"] = "stream"
        try:
            await mystic.delete()
        except Exception:
            pass
    elif "index_" in queued:
        try:
            await Lakshman.skip_stream(chat_id, videoid, video=status)
        except:
            return await send_rich_receipt(
                message.chat.id, _["call_6"], fallback_client=cli, reply_to_message_id=reply_id
            )
        button = stream_markup(_, chat_id)
        await delete_old_message(chat_id)
        run = await _reply_photo_or_text(
            message,
            config.STREAM_IMG_URL,
            _["stream_2"].format(user),
            InlineKeyboardMarkup(button),
        )
        db[chat_id][0]["mystic"] = run
        db[chat_id][0]["markup"] = "tg"
    else:
        if videoid == "telegram" or videoid == "soundcloud":
            image = None
        else:
            try:
                image = await YouTube.thumbnail(videoid, True)
            except:
                image = None
        try:
            await Lakshman.skip_stream(chat_id, queued, video=status, image=image)
        except:
            return await send_rich_receipt(
                message.chat.id, _["call_6"], fallback_client=cli, reply_to_message_id=reply_id
            )
        if videoid == "telegram":
            button = stream_markup(_, chat_id)
            await delete_old_message(chat_id)
            run = await _reply_photo_or_text(
                message,
                (
                    config.TELEGRAM_AUDIO_URL
                    if str(streamtype) == "audio"
                    else config.TELEGRAM_VIDEO_URL
                ),
                _["stream_1"].format(
                    get_safe_support_url(app.username), title[:23], check[0]["dur"], user
                ),
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
        elif videoid == "soundcloud":
            button = stream_markup(_, chat_id)
            await delete_old_message(chat_id)
            run = await _reply_photo_or_text(
                message,
                (
                    config.SOUNCLOUD_IMG_URL
                    if str(streamtype) == "audio"
                    else config.TELEGRAM_VIDEO_URL
                ),
                _["stream_1"].format(
                    get_safe_support_url(app.username), title[:23], check[0]["dur"], user
                ),
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
        else:
            button = stream_markup(_, chat_id)
            await delete_old_message(chat_id)
            cap = _["stream_1"].format(
                f"https://t.me/{app.username}?start=info_{videoid}",
                title[:23],
                check[0]["dur"],
                user,
            )
            try:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=check[0]["dur"],
                )
            except Exception:
                img = None
            run = await _reply_photo_or_text(
                message,
                img,
                cap,
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "stream"
    _schedule_miniapp_sync(chat_id)
