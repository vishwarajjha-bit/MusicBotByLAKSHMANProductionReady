##
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import html

from pyrogram import filters
from pyrogram.types import InlineKeyboardMarkup
from LakshmanMusic.utils.inline.buttons import styled_button

import config
from LakshmanMusic import YouTube, app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import SUDOERS, db
from LakshmanMusic.utils.database import (
    get_active_chats,
    get_autoplay,
    get_lang,
    get_upvote_count,
    is_active_chat,
    is_music_playing,
    is_nonadmin_chat,
    music_off,
    music_on,
    record_played_track,
    set_autoplay,
    set_loop,
)
from LakshmanMusic.utils.decorators.language import languageCB
from LakshmanMusic.utils.formatters import seconds_to_min
from LakshmanMusic.utils.inline import close_markup, stream_markup, stream_markup_timer
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.rich_ui import edit_rich_receipt, send_rich_receipt
from LakshmanMusic.utils.stream.autoclear import auto_clean
from LakshmanMusic.utils.thumbnails import get_thumb
from config import (
    BANNED_USERS,
    SOUNCLOUD_IMG_URL,
    STREAM_IMG_URL,
    TELEGRAM_AUDIO_URL,
    TELEGRAM_VIDEO_URL,
    adminlist,
    confirmer,
    votemode,
)
from strings import get_string

checker = {}
upvoters = {}


async def _cb_reply_photo_or_text(message, photo, caption: str, reply_markup):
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


@app.on_callback_query(filters.regex("ADMIN") & ~BANNED_USERS)
@languageCB
async def del_back_playlist(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    callback_request = callback_data.split(None, 1)[1]
    command, chat = callback_request.split("|")
    if "_" in str(chat):
        bet = chat.split("_")
        chat = bet[0]
        counter = bet[1]
    chat_id = int(chat)
    if not await is_active_chat(chat_id):
        allow_desynced_stop = False
        if command in ("Stop", "End"):
            from LakshmanMusic.utils.decorators.admins import _has_live_assistant_call

            allow_desynced_stop = await _has_live_assistant_call(chat_id)
        if not allow_desynced_stop:
            return await CallbackQuery.answer(_["general_5"], show_alert=True)
    from LakshmanMusic.utils.admin_rights import resolve_display_mention

    mention = await resolve_display_mention(CallbackQuery.message.chat.id, CallbackQuery.from_user)
    if command == "UpVote":
        if chat_id not in votemode:
            votemode[chat_id] = {}
        if chat_id not in upvoters:
            upvoters[chat_id] = {}

        voters = (upvoters[chat_id]).get(CallbackQuery.message.id)
        if not voters:
            upvoters[chat_id][CallbackQuery.message.id] = []

        vote = (votemode[chat_id]).get(CallbackQuery.message.id)
        if not vote:
            votemode[chat_id][CallbackQuery.message.id] = 0

        if CallbackQuery.from_user.id in upvoters[chat_id][CallbackQuery.message.id]:
            (upvoters[chat_id][CallbackQuery.message.id]).remove(
                CallbackQuery.from_user.id
            )
            votemode[chat_id][CallbackQuery.message.id] -= 1
        else:
            (upvoters[chat_id][CallbackQuery.message.id]).append(
                CallbackQuery.from_user.id
            )
            votemode[chat_id][CallbackQuery.message.id] += 1
        upvote = await get_upvote_count(chat_id)
        get_upvotes = int(votemode[chat_id][CallbackQuery.message.id])
        if get_upvotes >= upvote:
            votemode[chat_id][CallbackQuery.message.id] = upvote
            try:
                exists = confirmer[chat_id][CallbackQuery.message.id]
                current = db[chat_id][0]
            except:
                return await CallbackQuery.edit_message_text("ғᴀɪʟᴇᴅ.")
            try:
                if current["vidid"] != exists["vidid"]:
                    return await CallbackQuery.edit_message.text(_["admin_35"])
                if current["file"] != exists["file"]:
                    return await CallbackQuery.edit_message.text(_["admin_35"])
            except:
                return await CallbackQuery.edit_message_text(_["admin_36"])
            try:
                await CallbackQuery.edit_message_text(_["admin_37"].format(upvote))
            except:
                pass
            command = counter
            mention = "ᴜᴘᴠᴏᴛᴇs"
        else:
            if (
                CallbackQuery.from_user.id
                in upvoters[chat_id][CallbackQuery.message.id]
            ):
                await CallbackQuery.answer(_["admin_38"], show_alert=True)
            else:
                await CallbackQuery.answer(_["admin_39"], show_alert=True)
            upl = InlineKeyboardMarkup(
                [
                    [
                        styled_button(
                            text=f"👍 {get_upvotes}",
                            style="success",
                            callback_data=f"ADMIN  UpVote|{chat_id}_{counter}",
                        )
                    ]
                ]
            )
            await CallbackQuery.answer(_["admin_40"], show_alert=True)
            return await CallbackQuery.edit_message_reply_markup(reply_markup=upl)
    else:
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin and CallbackQuery.from_user.id not in SUDOERS:
            from LakshmanMusic.utils.admin_rights import check_user_vc_rights

            has_vc_right = await check_user_vc_rights(
                CallbackQuery.message.chat.id,
                CallbackQuery.from_user.id,
                allow_authusers=True,
            )
            if not has_vc_right:
                return await CallbackQuery.answer(_["admin_14"], show_alert=True)
    if command in ("Skip", "Replay", "Stop", "End"):
        from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

        async with get_chat_stream_lock(chat_id):
            return await _execute_admin_cb_command(
                client, CallbackQuery, _, chat_id, command, mention
            )
    return await _execute_admin_cb_command(
        client, CallbackQuery, _, chat_id, command, mention
    )


async def _execute_admin_cb_command(client, CallbackQuery, _, chat_id, command, mention):
    from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

    if command in ("Skip", "Replay", "Resume", "Autoplay"):
        from LakshmanMusic.utils.mplay_guard import is_mplay_enabled_for_stream

        mplay_ok, _mplay_st = await is_mplay_enabled_for_stream(
            chat_id, getattr(getattr(CallbackQuery, "message", None), "chat", None).id
            if getattr(getattr(CallbackQuery, "message", None), "chat", None)
            else None,
        )
        if not mplay_ok:
            await Lakshman.stop_stream_force(chat_id)
            return await CallbackQuery.answer(
                "🔇 Music playback is OFF in this group (/mplay on to enable).",
                show_alert=True,
            )

    if command == "Pause":
        if not await is_music_playing(chat_id):
            return await CallbackQuery.answer(_["admin_1"], show_alert=True)
        await CallbackQuery.answer()
        await music_off(chat_id)
        await Lakshman.pause_stream(chat_id)
        sent = await send_rich_receipt(
            CallbackQuery.message.chat.id,
            _["admin_2"].format(mention),
            reply_markup=close_markup(_),
            fallback_client=client,
        )
        schedule_ephemeral_delete(sent)
    elif command == "Resume":
        if await is_music_playing(chat_id):
            return await CallbackQuery.answer(_["admin_3"], show_alert=True)
        await CallbackQuery.answer()
        await music_on(chat_id)
        await Lakshman.resume_stream(chat_id)
        sent = await send_rich_receipt(
            CallbackQuery.message.chat.id,
            _["admin_4"].format(mention),
            reply_markup=close_markup(_),
            fallback_client=client,
        )
        schedule_ephemeral_delete(sent)
    elif command == "Autoplay":
        current = await get_autoplay(chat_id)
        new_state = not current
        await set_autoplay(chat_id, new_state)
        await CallbackQuery.answer(
            "✨ ᴀᴜᴛᴏᴘʟᴀʏ : ᴏɴ" if new_state else "✨ ᴀᴜᴛᴏᴘʟᴀʏ : ᴏғғ",
            show_alert=False,
        )
        playing = db.get(chat_id)
        try:
            if playing and int(playing[0].get("seconds") or 0) > 0:
                buttons = stream_markup_timer(
                    _,
                    chat_id,
                    seconds_to_min(playing[0].get("played") or 0),
                    playing[0].get("dur") or "03:00",
                )
            else:
                buttons = stream_markup(_, chat_id)
            markup = InlineKeyboardMarkup(buttons)
            mystic = playing[0].get("mystic") if playing else None
            cb_msg = getattr(CallbackQuery, "message", None)
            cb_msg_id = getattr(cb_msg, "id", None)
            if (
                mystic is not None
                and getattr(mystic, "is_rich_card", False)
                and cb_msg_id is not None
                and mystic.id == cb_msg_id
            ):
                await mystic.edit_reply_markup(reply_markup=markup)
                if not getattr(mystic, "_last_edit_ok", True):
                    await CallbackQuery.edit_message_reply_markup(reply_markup=markup)
            elif mystic is not None and getattr(mystic, "is_rich_card", False):
                await mystic.edit_reply_markup(reply_markup=markup)
            elif cb_msg is not None and getattr(cb_msg, "reply_markup", None) is not None:
                await CallbackQuery.edit_message_reply_markup(reply_markup=markup)
        except Exception:
            pass
        if new_state:
            try:
                from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

                schedule_next_preload(chat_id)
            except Exception:
                pass
    elif command == "Stop" or command == "End":
        await CallbackQuery.answer()
        try:
            from LakshmanMusic.utils.download_manager import cancel_chat_downloads

            cancel_chat_downloads(chat_id, reason="Stop button")
        except Exception:
            pass
        await set_autoplay(chat_id, False)
        await set_loop(chat_id, 0)
        await Lakshman.stop_stream(chat_id)
        await Lakshman.stop_stream_force(chat_id)
        sent = await send_rich_receipt(
            CallbackQuery.message.chat.id,
            _["admin_5"].format(mention),
            reply_markup=close_markup(_),
            fallback_client=client,
        )
        schedule_ephemeral_delete(sent)
        try:
            await CallbackQuery.message.delete()
        except Exception:
            pass
    elif command == "Skip" or command == "Replay":
        check = db.get(chat_id)
        if command == "Skip":
            txt = f"<b>⏭ sᴛʀᴇᴀᴍ sᴋɪᴘᴘᴇᴅ</b>\n└ <b>ʙʏ :</b> {mention}"
            popped = None
            try:
                popped = check.pop(0)
                if popped:
                    record_played_track(chat_id, popped.get("vidid"), popped.get("title"))
                    await auto_clean(popped)
                if not check and popped and await get_autoplay(chat_id):
                    from LakshmanMusic.utils.autoplay_prefetch import resolve_or_consume_autoplay

                    if await resolve_or_consume_autoplay(
                        chat_id, popped, CallbackQuery.message.chat.id
                    ):
                        check = db.get(chat_id)
                if not check:
                    sent = await send_rich_receipt(
                        CallbackQuery.message.chat.id,
                        _["admin_6"].format(
                            mention, CallbackQuery.message.chat.title
                        ),
                        reply_markup=close_markup(_),
                        fallback_client=client,
                    )
                    try:
                        await CallbackQuery.message.delete()
                    except Exception:
                        pass
                    schedule_ephemeral_delete(sent)
                    try:
                        await Lakshman.stop_stream(chat_id)
                        return
                    except:
                        return
            except:
                try:
                    sent = await send_rich_receipt(
                        CallbackQuery.message.chat.id,
                        _["admin_6"].format(
                            mention, CallbackQuery.message.chat.title
                        ),
                        reply_markup=close_markup(_),
                        fallback_client=client,
                    )
                    try:
                        await CallbackQuery.message.delete()
                    except Exception:
                        pass
                    schedule_ephemeral_delete(sent)
                    await Lakshman.stop_stream(chat_id)
                    return
                except:
                    return
        else:
            txt = f"<b>♻️ sᴛʀᴇᴀᴍ ʀᴇ-ᴘʟᴀʏᴇᴅ</b>\n└ <b>ʙʏ :</b> {mention}"
            if not check:
                return await CallbackQuery.answer(_["queue_2"], show_alert=True)
            await CallbackQuery.answer()
            head = check[0]
            old_mystic = head.get("mystic")
            if old_mystic is not None and getattr(old_mystic, "id", None) != getattr(CallbackQuery.message, "id", None):
                try:
                    await old_mystic.delete()
                except Exception:
                    pass
                head["mystic"] = None
            queued_src = str(head.get("file") or head.get("stream_url") or "").strip()
            if str(queued_src).startswith("vid_") and head.get("vidid"):
                fp, _direct = await YouTube.download(
                    head["vidid"],
                    None,
                    videoid=True,
                    video=(str(head.get("streamtype")) == "video"),
                )
                queued_src = fp
            if not queued_src:
                sent = await send_rich_receipt(
                    CallbackQuery.message.chat.id, _["call_6"], fallback_client=client
                )
                schedule_ephemeral_delete(sent)
                return
            status = True if str(head.get("streamtype")) == "video" else None
            head["played"] = 0
            exis = head.get("old_dur")
            if exis:
                head["dur"] = exis
                head["seconds"] = head.get("old_second", head.get("seconds", 0))
                head["speed_path"] = None
                head["speed"] = 1.0
            try:
                await Lakshman.skip_stream(chat_id, queued_src, video=status)
            except Exception:
                sent = await send_rich_receipt(
                    CallbackQuery.message.chat.id, _["call_6"], fallback_client=client
                )
                schedule_ephemeral_delete(sent)
                return
            await music_on(chat_id)
            title_r = str(head.get("title") or "Track").title()
            dur_r = str(head.get("dur") or "00:00")
            user_r = str(head.get("by") or mention)
            vid_r = str(head.get("vidid") or "")
            if vid_r == "telegram":
                img_r = TELEGRAM_AUDIO_URL if str(head.get("streamtype")) == "audio" else TELEGRAM_VIDEO_URL
                link_r = get_safe_support_url(app.username)
            elif vid_r == "soundcloud":
                img_r = SOUNCLOUD_IMG_URL
                link_r = get_safe_support_url(app.username)
            elif str(head.get("file") or "").startswith("index_"):
                img_r = STREAM_IMG_URL
                link_r = ""
            else:
                link_r = f"https://t.me/{app.username}?start=info_{vid_r}" if vid_r else get_safe_support_url(app.username)
                try:
                    img_r = await get_thumb(vid_r, title=title_r, duration=dur_r)
                except Exception:
                    img_r = None
            if str(head.get("file") or "").startswith("index_"):
                cap_r = _["stream_2"].format(user_r)
                btn_r = stream_markup(_, chat_id)
            else:
                cap_r = _["stream_1"].format(
                    link_r,
                    html.escape(title_r[:23]),
                    dur_r,
                    user_r,
                )
                if int(head.get("seconds") or 0) > 0 and dur_r.lower() not in ("live track", "live", "00:00", "0:00"):
                    btn_r = stream_markup_timer(_, chat_id, "00:00", dur_r)
                else:
                    btn_r = stream_markup(_, chat_id)
            run = await _cb_reply_photo_or_text(
                CallbackQuery.message,
                img_r,
                cap_r,
                InlineKeyboardMarkup(btn_r),
            )
            try:
                await CallbackQuery.message.delete()
            except Exception:
                pass
            if run is not None:
                head["mystic"] = run
                head["markup"] = "stream" if int(head.get("seconds") or 0) > 0 else "tg"
                head["_last_listeners_shown"] = None
            else:
                head["mystic"] = None
            try:
                sent = await send_rich_receipt(
                    CallbackQuery.message.chat.id,
                    txt,
                    reply_markup=close_markup(_),
                    fallback_client=client,
                )
                schedule_ephemeral_delete(sent)
            except Exception:
                pass
            return
        await CallbackQuery.answer()
        queued = check[0]["file"]
        title = (check[0]["title"]).title()
        user = check[0]["by"]
        duration = check[0]["dur"]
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
                    CallbackQuery.message.chat.id,
                    _["admin_7"].format(title),
                    reply_markup=close_markup(_),
                    fallback_client=client,
                )
            try:
                image = await YouTube.thumbnail(videoid, True)
            except:
                image = None
            try:
                await Lakshman.skip_stream(chat_id, link, video=status, image=image)
            except:
                return await send_rich_receipt(
                    CallbackQuery.message.chat.id, _["call_6"], fallback_client=client
                )
            button = stream_markup(_, chat_id)
            cap = _["stream_1"].format(
                f"https://t.me/{app.username}?start=info_{videoid}",
                html.escape(title[:23]),
                duration,
                user,
            )
            try:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=duration,
                )
            except Exception:
                img = None
            run = await _cb_reply_photo_or_text(
                CallbackQuery.message,
                img,
                cap,
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
            try:
                receipt = await edit_rich_receipt(
                    CallbackQuery.message.chat.id,
                    CallbackQuery.message.id,
                    txt,
                    reply_markup=close_markup(_),
                    fallback_client=client,
                    replace_if_needed=True,
                )
                schedule_ephemeral_delete(receipt)
            except Exception:
                pass
        elif "vid_" in queued:
            from LakshmanMusic.utils.loading_bar import render_loading_bar

            mystic = await CallbackQuery.message.reply_text(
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

                exp_dur = int(_tts(duration) or 0) or (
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
            cap = _["stream_1"].format(
                f"https://t.me/{app.username}?start=info_{videoid}",
                html.escape(title[:23]),
                duration,
                user,
            )
            try:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=duration,
                    thumb_url=image,
                )
            except Exception:
                img = None
            run = await _cb_reply_photo_or_text(
                CallbackQuery.message,
                img,
                cap,
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "stream"
            try:
                receipt = await edit_rich_receipt(
                    CallbackQuery.message.chat.id,
                    CallbackQuery.message.id,
                    txt,
                    reply_markup=close_markup(_),
                    fallback_client=client,
                    replace_if_needed=True,
                )
                schedule_ephemeral_delete(receipt)
            except Exception:
                pass
            try:
                await mystic.delete()
            except Exception:
                pass
        elif "index_" in queued:
            try:
                await Lakshman.skip_stream(chat_id, videoid, video=status)
            except:
                return await send_rich_receipt(
                    CallbackQuery.message.chat.id, _["call_6"], fallback_client=client
                )
            button = stream_markup(_, chat_id)
            run = await _cb_reply_photo_or_text(
                CallbackQuery.message,
                STREAM_IMG_URL,
                _["stream_2"].format(user),
                InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
            try:
                receipt = await edit_rich_receipt(
                    CallbackQuery.message.chat.id,
                    CallbackQuery.message.id,
                    txt,
                    reply_markup=close_markup(_),
                    fallback_client=client,
                    replace_if_needed=True,
                )
                schedule_ephemeral_delete(receipt)
            except Exception:
                pass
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
                    CallbackQuery.message.chat.id, _["call_6"], fallback_client=client
                )
            if videoid == "telegram":
                button = stream_markup(_, chat_id)
                run = await _cb_reply_photo_or_text(
                    CallbackQuery.message,
                    (
                        TELEGRAM_AUDIO_URL
                        if str(streamtype) == "audio"
                        else TELEGRAM_VIDEO_URL
                    ),
                    _["stream_1"].format(
                        get_safe_support_url(app.username), html.escape(title[:23]), duration, user
                    ),
                    InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
            elif videoid == "soundcloud":
                button = stream_markup(_, chat_id)
                run = await _cb_reply_photo_or_text(
                    CallbackQuery.message,
                    (
                        SOUNCLOUD_IMG_URL
                        if str(streamtype) == "audio"
                        else TELEGRAM_VIDEO_URL
                    ),
                    _["stream_1"].format(
                        get_safe_support_url(app.username), html.escape(title[:23]), duration, user
                    ),
                    InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
            else:
                button = stream_markup(_, chat_id)
                cap = _["stream_1"].format(
                    f"https://t.me/{app.username}?start=info_{videoid}",
                    html.escape(title[:23]),
                    duration,
                    user,
                )
                try:
                    img = await get_thumb(
                        videoid,
                        title=title,
                        duration=duration,
                    )
                except Exception:
                    img = None
                run = await _cb_reply_photo_or_text(
                    CallbackQuery.message,
                    img,
                    cap,
                    InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "stream"
            try:
                receipt = await edit_rich_receipt(
                    CallbackQuery.message.chat.id,
                    CallbackQuery.message.id,
                    txt,
                    reply_markup=close_markup(_),
                    fallback_client=client,
                    replace_if_needed=True,
                )
                schedule_ephemeral_delete(receipt)
            except Exception:
                pass
        try:
            from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

            schedule_next_preload(chat_id)
        except Exception:
            pass


async def markup_timer():
    while not await asyncio.sleep(7):
        active_chats = await get_active_chats()
        for chat_id in active_chats:
            try:
                if not await is_music_playing(chat_id):
                    continue
                playing = db.get(chat_id)
                if not playing:
                    continue
                duration_seconds = int(playing[0]["seconds"])
                if duration_seconds == 0:
                    continue
                try:
                    mystic = playing[0].get("mystic")
                except Exception:
                    continue
                if not mystic:
                    continue
                try:
                    check = checker[chat_id][mystic.id]
                    if check is False:
                        continue
                except Exception:
                    pass
                try:
                    language = await get_lang(chat_id)
                    _ = get_string(language)
                except Exception:
                    _ = get_string("en")
                try:
                    dur_label = playing[0].get("dur") or seconds_to_min(duration_seconds)
                    buttons = stream_markup_timer(
                        _,
                        chat_id,
                        seconds_to_min(playing[0].get("played") or 0),
                        dur_label,
                    )
                    markup = InlineKeyboardMarkup(buttons)

                    # Refresh live human listeners count (excluding bot & assistant accounts)
                    listeners_changed = False
                    live_listeners = None
                    try:
                        from LakshmanMusic.core.userbot import assistantids
                        from LakshmanMusic.utils.database import group_assistant
                        from LakshmanMusic.utils.vc_listeners import (
                            apply_listeners_line_to_caption,
                            count_human_participants,
                            set_vc_listener_count,
                        )

                        call_assistant = await group_assistant(Lakshman, chat_id)
                        participants = await asyncio.wait_for(
                            call_assistant.get_participants(chat_id),
                            timeout=2.5,
                        )
                        skip_ids = {int(uid) for uid in assistantids if isinstance(uid, int)}
                        if isinstance(getattr(app, "id", None), int):
                            skip_ids.add(int(app.id))
                        live_listeners = set_vc_listener_count(
                            chat_id,
                            count_human_participants(participants, skip_ids=skip_ids),
                        )
                        if playing[0].get("_last_listeners_shown") != live_listeners:
                            listeners_changed = True
                    except Exception:
                        pass

                    if listeners_changed and live_listeners is not None:
                        try:
                            if getattr(mystic, "caption", None):
                                base_cap = getattr(mystic.caption, "html", None) or str(mystic.caption)
                                new_cap = apply_listeners_line_to_caption(base_cap, live_listeners)
                                await mystic.edit_caption(caption=new_cap, reply_markup=markup)
                                playing[0]["_last_listeners_shown"] = live_listeners
                            elif getattr(mystic, "text", None):
                                base_txt = getattr(mystic.text, "html", None) or str(mystic.text)
                                new_txt = apply_listeners_line_to_caption(base_txt, live_listeners)
                                await mystic.edit_text(
                                    text=new_txt,
                                    reply_markup=markup,
                                    disable_web_page_preview=True,
                                )
                                playing[0]["_last_listeners_shown"] = live_listeners
                            else:
                                await mystic.edit_reply_markup(reply_markup=markup)
                        except Exception:
                            await mystic.edit_reply_markup(reply_markup=markup)
                    else:
                        await mystic.edit_reply_markup(reply_markup=markup)
                except Exception:
                    pass
            except:
                continue


@app.on_callback_query(filters.regex(r"^SearchAgain\|(-?\d+)$") & ~BANNED_USERS)
async def search_again_cb(client, query):
    await query.answer(
        "Use /play <song name or link> to search again!",
        show_alert=True,
    )


@app.on_callback_query(filters.regex(r"^QPlayNow\|(-?\d+)\|([a-fA-F0-9]+)$") & ~BANNED_USERS)
async def queue_play_now_cb(client, query):
    import html as _html

    from LakshmanMusic.utils.database import get_loop, group_assistant
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.rich_ui import edit_rich_panel
    from LakshmanMusic.utils.stream.queue import promote_queue_item_to_next
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    chat_id = int(query.matches[0].group(1))
    token = query.matches[0].group(2)
    msg_chat_id = query.message.chat.id if query.message and query.message.chat else chat_id

    try:
        lang = await get_lang(msg_chat_id)
        _ = get_string(lang)
    except Exception:
        _ = get_string("en")

    is_non_admin = await is_nonadmin_chat(msg_chat_id)
    if not is_non_admin and query.from_user.id not in SUDOERS:
        from LakshmanMusic.utils.admin_rights import check_user_vc_rights

        has_vc_right = await check_user_vc_rights(
            msg_chat_id,
            query.from_user.id,
            allow_authusers=True,
        )
        if not has_vc_right:
            return await query.answer(_["admin_14"], show_alert=True)

    async with get_chat_stream_lock(chat_id):
        queue_list = db.get(chat_id)
        if not queue_list or len(queue_list) < 2:
            return await query.answer(
                "⚠️ This track is no longer waiting in the queue.",
                show_alert=True,
            )
        old_idx, item = promote_queue_item_to_next(queue_list, token=token)
        if item is None:
            return await query.answer(
                "⚠️ This track is already playing or no longer in the queue.",
                show_alert=True,
            )

        await query.answer("▶️ Playing now! Remaining queue stays in order.", show_alert=False)

        # Ensure loop doesn't replay the interrupted track instead of advancing to index 1
        try:
            loop_val = await get_loop(chat_id)
            if loop_val and int(loop_val) > 0:
                await set_loop(chat_id, 0)
        except Exception:
            pass

        old_mystic = queue_list[0].get("mystic")
        if old_mystic is not None:
            try:
                await old_mystic.delete()
            except Exception:
                pass
            queue_list[0]["mystic"] = None

        assistant = await group_assistant(Lakshman, chat_id)
        try:
            await music_on(chat_id)
        except Exception:
            pass
        await Lakshman.change_stream(assistant, chat_id)

        # Update the ADDED TO QUEUE Rich card cleanly to PLAYING NOW
        title_str = str(item.get("title") or "Track")[:36]
        vidid = str(item.get("vidid") or "")
        safe_title = _html.escape(title_str)
        if vidid and vidid not in ("telegram", "soundcloud", "index_url"):
            title_html = f'<a href="https://t.me/{app.username}?start=info_{vidid}">{safe_title}</a>'
        else:
            title_html = safe_title
        try:
            if query.message:
                await edit_rich_panel(
                    query.message.chat.id,
                    query.message.id,
                    title=f"▶️ {sans_bold('PLAYING NOW')}",
                    table_rows=[
                        (f"🎵 {small_caps('Title')}", f"<b>{title_html}</b>"),
                        (f"🔁 {small_caps('Queue')}", small_caps("Remaining tracks stay in serial order")),
                    ],
                    action_buttons=[[styled_button(f"✖ {small_caps('close')}", style="danger", callback_data="close")]],
                    heading_level=3,
                    rich_layout="clean",
                    disable_web_page_preview=True,
                )
        except Exception:
            pass


asyncio.create_task(markup_timer())
