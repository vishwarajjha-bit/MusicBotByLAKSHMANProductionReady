#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
# All rights reserved.

import asyncio
import random
import string

from pyrogram import filters
from pyrogram.types import InlineKeyboardMarkup, InputMediaPhoto, Message
from pytgcalls.exceptions import NoActiveGroupCall

import config
from LakshmanMusic import (
    AllSupport,
    Apple,
    Deezer,
    Gaana,
    Resso,
    Saavn,
    SoundCloud,
    Spotify,
    Telegram,
    YouTube,
    app,
)
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.utils import seconds_to_min, time_to_seconds
from LakshmanMusic.utils.channelplay import get_channeplayCB
from LakshmanMusic.utils.decorators.language import languageCB
from LakshmanMusic.utils.decorators.play import PlayWrapper
from LakshmanMusic.utils.formatters import formats
from LakshmanMusic.utils.inline import (
    botplaylist_markup,
    failed_fetch_markup,
    livestream_markup,
    playlist_markup,
    slider_markup,
    track_markup,
)
from LakshmanMusic.utils.loading_bar import (
    LoadingProgressController,
    render_loading_bar,
)
from LakshmanMusic.utils.logger import play_logs
from LakshmanMusic.utils.stream.stream import stream
from config import BANNED_USERS, lyrical


async def _edit_failed_fetch(mystic, _, chat_id, text=None):
    try:
        from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

        asyncio.create_task(sync_chat_state(int(chat_id)))
    except Exception:
        pass
    markup = InlineKeyboardMarkup(failed_fetch_markup(_, chat_id))
    return await mystic.edit_text(text or _["play_3"], reply_markup=markup)


async def _edit_stream_error(mystic, _, chat_id, exc):
    ex_type = type(exc).__name__
    if ex_type == "AssistantErr":
        err = str(exc)
        if err == _["play_14"] or err == _["play_3"] or "fetch" in err.lower():
            return await _edit_failed_fetch(mystic, _, chat_id, err)
        return await mystic.edit_text(err)
    if ex_type == "NoActiveGroupCall":
        return await mystic.edit_text(_["call_8"])
    if ex_type == "NoAudioSourceFound":
        return await mystic.edit_text(
            "❌ <b>Tʜɪs ᴍᴇᴅɪᴀ ʜᴀs ɴᴏ ᴘʟᴀʏᴀʙʟᴇ ᴀᴜᴅɪᴏ ᴛʀᴀᴄᴋ.</b>\n"
            "» <i>Sᴇɴᴅ ᴀ ᴠɪᴅᴇᴏ/ᴀᴜᴅɪᴏ ᴡɪᴛʜ sᴏᴜɴᴅ ᴀɴᴅ ᴛʀʏ ᴀɢᴀɪɴ.</i>"
        )
    # Never expose raw Python exception names (e.g. FileNotFoundError) in group chats
    return await _edit_failed_fetch(mystic, _, chat_id, _["play_14"])


@app.on_message(
    filters.command(
        [
            "play",
            "vplay",
            "cplay",
            "cvplay",
            "playforce",
            "vplayforce",
            "cplayforce",
            "cvplayforce",
        ]
    )
    & filters.group
    & ~BANNED_USERS
)
@PlayWrapper
async def play_commnd(
    client,
    message: Message,
    _,
    chat_id,
    video,
    channel,
    playmode,
    url,
    fplay,
):
    from LakshmanMusic.platforms.Telegram import classify_reply_media

    media_kind, media_obj = classify_reply_media(message.reply_to_message)
    audio_telegram = media_obj if media_kind == "audio" else None
    video_telegram = media_obj if media_kind == "video" else None

    if media_kind in ("audio", "video"):
        status_text = render_loading_bar(
            0,
            "Preparing Telegram media…",
            mode="download_video" if media_kind == "video" else "download_audio",
            channel=channel,
        )
    else:
        status_text = render_loading_bar(
            5,
            "Searching track…",
            mode="video" if video else "audio",
            channel=channel,
        )

    search_progress = None
    search_progress_stopped = False

    def _stop_search_progress():
        nonlocal search_progress_stopped
        search_progress_stopped = True
        if search_progress is not None:
            search_progress.close()

    async def _send_mystic():
        nonlocal search_progress
        try:
            msg = await app.send_message(
                message.chat.id, status_text, disable_web_page_preview=True
            )
        except Exception:
            msg = await message.reply_text(status_text, disable_web_page_preview=True)
        if (
            media_kind not in ("audio", "video", "unsupported_doc")
            and not search_progress_stopped
        ):
            ctrl = LoadingProgressController(msg, min_interval=0.8)
            search_progress = ctrl
            ctrl.start_auto_progress(
                start_percent=5,
                target_percent=23,
                stage="Searching track…",
                mode="video" if video else "audio",
                channel=channel,
                tick_interval=0.8,
                emit_initial=False,
            )
        return msg

    mystic_task = asyncio.create_task(_send_mystic())
    mystic = None

    # Overlap VC assistant peer/call pre-warming with track search so join_call is instant once media is ready
    async def _early_vc_prewarm():
        try:
            from LakshmanMusic.utils.database import is_active_chat

            if not await is_active_chat(chat_id):
                await Lakshman.prewarm_vc_join(chat_id)
        except Exception:
            pass

    asyncio.create_task(_early_vc_prewarm())

    async def _get_mystic(stop_search: bool = False):
        nonlocal mystic
        if stop_search:
            _stop_search_progress()
        if mystic is None:
            mystic = await mystic_task
        if stop_search:
            _stop_search_progress()
        return mystic

    async def _stop_and_fail(text=None):
        msg = await _get_mystic(stop_search=True)
        return await _edit_failed_fetch(msg, _, chat_id, text)

    plist_id = None
    slider = None
    plist_type = None
    spotify = None
    user_id = message.from_user.id
    user_name = message.from_user.first_name
    if media_kind == "unsupported_doc":
        mystic = await _get_mystic()
        return await mystic.edit_text(_["play_7"].format(f"{' | '.join(formats)}"))
    if audio_telegram:
        mystic = await _get_mystic()
        audio_size = int(getattr(audio_telegram, "file_size", 0) or 0)
        if audio_size > 104857600:
            return await mystic.edit_text(_["play_5"])
        audio_dur = int(getattr(audio_telegram, "duration", 0) or 0)
        if audio_dur > 0:
            seconds_to_min(audio_dur)
            if audio_dur > config.DURATION_LIMIT:
                return await mystic.edit_text(
                    _["play_6"].format(config.DURATION_LIMIT_MIN, app.mention)
                )
        file_path = await Telegram.get_filepath(audio=audio_telegram)
        from LakshmanMusic.utils.download_manager import (
            cleanup_chat_media_files,
            is_chat_stop_stale,
            register_chat_download,
            unregister_chat_download,
        )

        tg_token, tg_gen = register_chat_download(chat_id, mystic=mystic, label="telegram_audio")
        try:
            tg_ok = await Telegram.download(_, message, mystic, file_path)
        except asyncio.CancelledError:
            cleanup_chat_media_files([{"file": file_path}])
            return
        finally:
            unregister_chat_download(chat_id, tg_token)
        if is_chat_stop_stale(chat_id, tg_gen):
            cleanup_chat_media_files([{"file": file_path}])
            return
        if tg_ok:
            message_link = await Telegram.get_link(message)
            file_name = await Telegram.get_filename(audio_telegram, audio=True)
            dur = await Telegram.get_duration(audio_telegram, file_path)
            details = {
                "title": file_name,
                "link": message_link,
                "path": file_path,
                "dur": dur,
            }

            try:
                await stream(
                    _,
                    mystic,
                    user_id,
                    details,
                    chat_id,
                    user_name,
                    message.chat.id,
                    video=False,
                    streamtype="telegram",
                    forceplay=fplay,
                )
            except asyncio.CancelledError:
                return
            except Exception as e:
                return await _edit_stream_error(mystic, _, chat_id, e)
            return
        return
    elif video_telegram:
        mystic = await _get_mystic()
        video_size = int(getattr(video_telegram, "file_size", 0) or 0)
        if video_size > config.TG_VIDEO_FILESIZE_LIMIT:
            return await mystic.edit_text(_["play_8"])
        video_dur = int(getattr(video_telegram, "duration", 0) or 0)
        if video_dur > config.DURATION_LIMIT:
            return await mystic.edit_text(
                _["play_6"].format(config.DURATION_LIMIT_MIN, app.mention)
            )
        file_path = await Telegram.get_filepath(video=video_telegram)
        from LakshmanMusic.utils.download_manager import (
            cleanup_chat_media_files,
            is_chat_stop_stale,
            register_chat_download,
            unregister_chat_download,
        )

        tg_token, tg_gen = register_chat_download(chat_id, mystic=mystic, label="telegram_video")
        try:
            tg_ok = await Telegram.download(_, message, mystic, file_path)
        except asyncio.CancelledError:
            cleanup_chat_media_files([{"file": file_path}])
            return
        finally:
            unregister_chat_download(chat_id, tg_token)
        if is_chat_stop_stale(chat_id, tg_gen):
            cleanup_chat_media_files([{"file": file_path}])
            return
        if tg_ok:
            message_link = await Telegram.get_link(message)
            file_name = await Telegram.get_filename(video_telegram)
            dur = await Telegram.get_duration(video_telegram, file_path)
            details = {
                "title": file_name,
                "link": message_link,
                "path": file_path,
                "dur": dur,
            }
            try:
                await stream(
                    _,
                    mystic,
                    user_id,
                    details,
                    chat_id,
                    user_name,
                    message.chat.id,
                    video=True,
                    streamtype="telegram",
                    forceplay=fplay,
                )
            except asyncio.CancelledError:
                return
            except Exception as e:
                return await _edit_stream_error(mystic, _, chat_id, e)
            return
        return
    else:
        raw_pl_input = url or (
            message.text.split(None, 1)[1].strip()
            if message.text and len(message.text.split()) > 1
            else ""
        )
        from LakshmanMusic.utils.playlists_sync import (
            build_playlist_miniapp_url,
            can_queue_playlist_in_vc,
            enqueue_playlist_tracks_to_vc,
            extract_ondine_playlist_id,
            resolve_shared_playlist,
        )
        from LakshmanMusic.utils.inline.buttons import styled_button

        ondine_pl_id = extract_ondine_playlist_id(raw_pl_input)
        if ondine_pl_id:
            mystic = await _get_mystic(stop_search=True)
            shared_pl = await resolve_shared_playlist(ondine_pl_id)
            if not shared_pl or not shared_pl.get("tracks"):
                return await mystic.edit_text(
                    "❌ <b>Sʜᴀʀᴇᴅ ᴘʟᴀʏʟɪsᴛ ɴᴏᴛ ғᴏᴜɴᴅ ᴏʀ ᴇᴍᴘᴛʏ.</b>\n"
                    "Gᴇɴᴇʀᴀᴛᴇ ᴀ ғʀᴇsʜ Sʜᴀʀᴇ ʟɪɴᴋ ғʀᴏᴍ ᴛʜᴇ Mɪɴɪ Aᴘᴘ ᴏʀ <code>/playlist</code>."
                )
            pl_name = str(shared_pl.get("name") or "Shared Playlist")
            is_allowed_vc = await can_queue_playlist_in_vc(
                client,
                message.chat.id,
                user_id,
                sender_chat_id=getattr(message.sender_chat, "id", None),
            )
            if not is_allowed_vc:
                miniapp_url = build_playlist_miniapp_url(
                    str(shared_pl.get("id") or ondine_pl_id),
                    bot_username=getattr(app, "username", "") or "",
                    mini_app_short_name=str(getattr(config, "MINI_APP_SHORT_NAME", "") or ""),
                    mini_app_url=str(getattr(config, "MINI_APP_URL", "") or ""),
                )
                rows = []
                if miniapp_url:
                    rows.append(
                        [
                            styled_button(
                                text="🎧 Pʟᴀʏ ɪɴ Mɪɴɪ Aᴘᴘ (Pᴇʀsᴏɴᴀʟ)",
                                url=miniapp_url,
                                style="success",
                            )
                        ]
                    )
                rows.append([styled_button(text=_["CLOSE_BUTTON"], callback_data="close", style="danger")])
                import html as _html

                return await mystic.edit_text(
                    "<blockquote>"
                    f"🔒 <b>Aᴅᴍɪɴ Oɴʟʏ — Vᴄ Pʟᴀʏʟɪsᴛ Qᴜᴇᴜᴇ</b>\n\n"
                    f"🎵 <b>Pʟᴀʏʟɪsᴛ :</b> {_html.escape(pl_name[:44])} (<code>{len(shared_pl['tracks'])} tracks</code>)\n"
                    "Oɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ ǫᴜᴇᴜᴇ ᴀ ғᴜʟʟ ᴘʟᴀʏʟɪsᴛ ᴅɪʀᴇᴄᴛʟʏ ɪɴᴛᴏ Vᴏɪᴄᴇ Cʜᴀᴛ.\n\n"
                    "🎧 <i>Tᴀᴘ ʙᴇʟᴏᴡ ᴛᴏ ᴘʟᴀʏ ᴛʜɪs ᴘʟᴀʏʟɪsᴛ ɴᴀᴛɪᴠᴇʟʏ ɪɴ ʏᴏᴜʀ Oɴᴅɪɴᴇ Mɪɴɪ Aᴘᴘ (Pᴇʀsᴏɴᴀʟ Mᴏᴅᴇ)!</i>"
                    "</blockquote>",
                    reply_markup=InlineKeyboardMarkup(rows),
                    disable_web_page_preview=True,
                )
            try:
                await mystic.edit_text(
                    render_loading_bar(
                        35,
                        f"Queueing {len(shared_pl['tracks'])} tracks…",
                        title=pl_name,
                        mode="playlist",
                        channel=channel,
                    ),
                    disable_web_page_preview=True,
                )
            except Exception:
                pass
            try:
                res = await enqueue_playlist_tracks_to_vc(
                    chat_id=chat_id,
                    original_chat_id=message.chat.id,
                    tracks=shared_pl["tracks"],
                    playlist_name=pl_name,
                    requester_name=user_name,
                    requester_id=user_id,
                    video=bool(video),
                    status_msg=mystic,
                )
                if not res.get("ok"):
                    return await mystic.edit_text(f"❌ {res.get('error', 'Could not queue playlist.')}")
            except Exception as e:
                return await _edit_stream_error(mystic, _, chat_id, e)
            return

    try:
        if url:
            is_yt_url = await YouTube.exists(url)
            if not is_yt_url:
                mystic = await _get_mystic()
            if is_yt_url:
                if "playlist" in url:
                    try:
                        details = await YouTube.playlist(
                            url,
                            config.PLAYLIST_FETCH_LIMIT,
                            message.from_user.id,
                        )
                    except:
                        return await _stop_and_fail()
                    mystic = await _get_mystic(stop_search=True)
                    streamtype = "playlist"
                    plist_type = "yt"
                    import urllib.parse as _urlparse
                    _qs = _urlparse.parse_qs(_urlparse.urlparse(url).query)
                    plist_id = (_qs.get("list") or [url.split("=")[-1].split("&")[0]])[0]
                    cap = _["play_9"]
                else:
                    try:
                        details, track_id = await YouTube.track(url)
                    except:
                        return await _stop_and_fail()
                    mystic = await _get_mystic(stop_search=True)
                    if not details:
                        return await _stop_and_fail()
                    streamtype = "youtube"
                    details["thumb"]
                    cap = _["play_10"].format(
                        details["title"],
                        details["duration_min"],
                    )
            elif await Spotify.valid(url):
                spotify = True
                if "track" in url:
                    try:
                        details, track_id = await Spotify.track(url)
                    except:
                        return await _stop_and_fail()
                    streamtype = "youtube"
                    details["thumb"]
                    cap = _["play_10"].format(details["title"], details["duration_min"])
                elif "playlist" in url:
                    try:
                        details, plist_id = await Spotify.playlist(url)
                    except Exception:
                        return await _stop_and_fail()
                    streamtype = "playlist"
                    plist_type = "spplay"
                    cap = _["play_11"].format(app.mention, message.from_user.mention)
                elif "album" in url:
                    try:
                        details, plist_id = await Spotify.album(url)
                    except:
                        return await _stop_and_fail()
                    streamtype = "playlist"
                    plist_type = "spalbum"
                    cap = _["play_11"].format(app.mention, message.from_user.mention)
                elif "artist" in url:
                    try:
                        details, plist_id = await Spotify.artist(url)
                    except:
                        return await _stop_and_fail()
                    streamtype = "playlist"
                    plist_type = "spartist"
                    cap = _["play_11"].format(message.from_user.first_name)
                else:
                    _stop_search_progress()
                    return await mystic.edit_text(_["play_15"])
            elif await Apple.valid(url):
                if "album" in url:
                    try:
                        details, track_id = await Apple.track(url)
                    except:
                        return await _stop_and_fail()
                    streamtype = "youtube"
                    details["thumb"]
                    cap = _["play_10"].format(details["title"], details["duration_min"])
                elif "playlist" in url:
                    spotify = True
                    try:
                        details, plist_id = await Apple.playlist(url)
                    except:
                        return await _stop_and_fail()
                    streamtype = "playlist"
                    plist_type = "apple"
                    cap = _["play_12"].format(app.mention, message.from_user.mention)
                else:
                    return await _stop_and_fail()
            elif await Saavn.valid(url):
                try:
                    details, track_id = await Saavn.track(url)
                except:
                    return await _stop_and_fail()
                streamtype = "youtube"
                details["thumb"]
                cap = _["play_10"].format(details["title"], details["duration_min"])
            elif await Deezer.valid(url):
                try:
                    details, track_id = await Deezer.track(url)
                except:
                    return await _stop_and_fail()
                streamtype = "youtube"
                details["thumb"]
                cap = _["play_10"].format(details["title"], details["duration_min"])
            elif await Gaana.valid(url):
                try:
                    details, track_id = await Gaana.track(url)
                except:
                    return await _stop_and_fail()
                streamtype = "youtube"
                details["thumb"]
                cap = _["play_10"].format(details["title"], details["duration_min"])
            elif await Resso.valid(url):
                try:
                    details, track_id = await Resso.track(url)
                except:
                    return await _stop_and_fail()
                streamtype = "youtube"
                details["thumb"]
                cap = _["play_10"].format(details["title"], details["duration_min"])
            elif await SoundCloud.valid(url):
                try:
                    details, _track_path = await SoundCloud.download(url)
                except:
                    return await _stop_and_fail()
                _stop_search_progress()
                duration_sec = details["duration_sec"]
                if duration_sec > config.DURATION_LIMIT:
                    return await mystic.edit_text(
                        _["play_6"].format(
                            config.DURATION_LIMIT_MIN,
                            app.mention,
                        )
                    )
                try:
                    await stream(
                        _,
                        mystic,
                        user_id,
                        details,
                        chat_id,
                        user_name,
                        message.chat.id,
                        streamtype="soundcloud",
                        forceplay=fplay,
                    )
                except Exception as e:
                    return await _edit_stream_error(mystic, _, chat_id, e)
                return
            elif await AllSupport.valid(url):
                from LakshmanMusic.utils.url_safety import is_safe_public_url

                if not is_safe_public_url(url):
                    return await _stop_and_fail()
                try:
                    details, track_id = await AllSupport.track(url)
                except Exception:
                    return await _stop_and_fail()
                streamtype = "youtube"
                details.get("thumb")
                cap = _["play_10"].format(details["title"], details["duration_min"])
            else:
                try:
                    await Lakshman.stream_call(url)
                except NoActiveGroupCall:
                    _stop_search_progress()
                    await mystic.edit_text(_["black_9"])
                    return await app.send_message(
                        chat_id=config.LOGGER_ID,
                        text=_["play_17"],
                    )
                except Exception:
                    return await _stop_and_fail(_["play_14"])
                _stop_search_progress()
                await mystic.edit_text(_["str_2"])
                try:
                    await stream(
                        _,
                        mystic,
                        message.from_user.id,
                        url,
                        chat_id,
                        message.from_user.first_name,
                        message.chat.id,
                        video=video,
                        streamtype="index",
                        forceplay=fplay,
                    )
                except Exception as e:
                    return await _edit_stream_error(mystic, _, chat_id, e)
                return await play_logs(message, streamtype="M3u8 or Index Link")
        else:
            if len(message.command) < 2:
                mystic = await _get_mystic(stop_search=True)
                buttons = botplaylist_markup(_)
                return await mystic.edit_text(
                    _["play_18"],
                    reply_markup=InlineKeyboardMarkup(buttons),
                )
            slider = True
            query = message.text.split(None, 1)[1]
            if "-v" in query:
                query = query.replace("-v", "")
            try:
                details, track_id = await YouTube.track(query)
            except Exception as ex:
                print(ex)
                return await _stop_and_fail()
            mystic = await _get_mystic(stop_search=True)
            if not details:
                return await _stop_and_fail()
            streamtype = "youtube"
        mystic = await _get_mystic(stop_search=True)
        if str(playmode) == "Direct":
            if not plist_type:
                if details.get("duration_min"):
                    duration_sec = time_to_seconds(details["duration_min"])
                    if duration_sec > config.DURATION_LIMIT:
                        return await mystic.edit_text(
                            _["play_6"].format(config.DURATION_LIMIT_MIN, app.mention)
                        )
                else:
                    buttons = livestream_markup(
                        _,
                        track_id,
                        user_id,
                        "v" if video else "a",
                        "c" if channel else "g",
                        "f" if fplay else "d",
                    )
                    return await mystic.edit_text(
                        _["play_13"],
                        reply_markup=InlineKeyboardMarkup(buttons),
                    )
            try:
                await stream(
                    _,
                    mystic,
                    user_id,
                    details,
                    chat_id,
                    user_name,
                    message.chat.id,
                    video=video,
                    streamtype=streamtype,
                    spotify=spotify,
                    forceplay=fplay,
                )
            except Exception as e:
                return await _edit_stream_error(mystic, _, chat_id, e)
            return await play_logs(message, streamtype=streamtype)
        else:
            if plist_type:
                ran_hash = "".join(
                    random.choices(string.ascii_uppercase + string.digits, k=10)
                )
                lyrical[ran_hash] = plist_id
                buttons = playlist_markup(
                    _,
                    ran_hash,
                    message.from_user.id,
                    plist_type,
                    "c" if channel else "g",
                    "f" if fplay else "d",
                )
                await mystic.edit_text(
                    text=cap,
                    reply_markup=InlineKeyboardMarkup(buttons),
                )
                return await play_logs(message, streamtype=f"Playlist : {plist_type}")
            else:
                if slider:
                    buttons = slider_markup(
                        _,
                        track_id,
                        message.from_user.id,
                        query,
                        0,
                        "c" if channel else "g",
                        "f" if fplay else "d",
                    )
                    await mystic.edit_text(
                        text=_["play_10"].format(
                            details["title"].title(),
                            details["duration_min"],
                        ),
                        reply_markup=InlineKeyboardMarkup(buttons),
                    )
                    return await play_logs(message, streamtype="Searched on Youtube")
                else:
                    buttons = track_markup(
                        _,
                        track_id,
                        message.from_user.id,
                        "c" if channel else "g",
                        "f" if fplay else "d",
                    )
                    await mystic.edit_text(
                        text=cap,
                        reply_markup=InlineKeyboardMarkup(buttons),
                    )
                    return await play_logs(message, streamtype="URL Searched Inline")
    finally:
        _stop_search_progress()


@app.on_callback_query(filters.regex("MusicStream") & ~BANNED_USERS)
@languageCB
async def play_music(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    callback_request = callback_data.split(None, 1)[1]
    vidid, user_id, mode, cplay, fplay = callback_request.split("|")
    if CallbackQuery.from_user.id != int(user_id):
        try:
            return await CallbackQuery.answer(_["playcb_1"], show_alert=True)
        except:
            return
    try:
        chat_id, channel = await get_channeplayCB(_, cplay, CallbackQuery)
    except:
        return
    from LakshmanMusic.utils.admin_rights import resolve_display_name

    user_name = await resolve_display_name(CallbackQuery.message.chat.id, CallbackQuery.from_user)
    try:
        await CallbackQuery.answer()
    except:
        pass
    cb_loading_text = render_loading_bar(
        8,
        "Loading track…",
        mode="video" if mode == "v" else "audio",
        channel=channel,
    )
    try:
        mystic = await CallbackQuery.edit_message_text(
            cb_loading_text, disable_web_page_preview=True
        )
    except:
        mystic = await CallbackQuery.message.reply_text(
            cb_loading_text, disable_web_page_preview=True
        )
    cb_progress = LoadingProgressController(mystic, min_interval=0.8)
    cb_progress.start_auto_progress(
        start_percent=8,
        target_percent=23,
        stage="Loading track…",
        mode="video" if mode == "v" else "audio",
        channel=channel,
        tick_interval=0.8,
        emit_initial=False,
    )
    try:
        try:
            details, track_id = await YouTube.track(vidid, True)
        except:
            cb_progress.close()
            return await _edit_failed_fetch(mystic, _, chat_id)
    finally:
        cb_progress.close()
    if not details:
        return await _edit_failed_fetch(mystic, _, chat_id)
    if details.get("duration_min"):
        duration_sec = time_to_seconds(details["duration_min"])
        if duration_sec > config.DURATION_LIMIT:
            return await mystic.edit_text(
                _["play_6"].format(config.DURATION_LIMIT_MIN, app.mention)
            )
    else:
        buttons = livestream_markup(
            _,
            track_id,
            CallbackQuery.from_user.id,
            mode,
            "c" if cplay == "c" else "g",
            "f" if fplay else "d",
        )
        return await mystic.edit_text(
            _["play_13"],
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    video = True if mode == "v" else None
    ffplay = True if fplay == "f" else None
    try:
        await stream(
            _,
            mystic,
            CallbackQuery.from_user.id,
            details,
            chat_id,
            user_name,
            CallbackQuery.message.chat.id,
            video,
            streamtype="youtube",
            forceplay=ffplay,
        )
    except Exception as e:
        return await _edit_stream_error(mystic, _, chat_id, e)
    return


@app.on_callback_query(filters.regex("AnonymousAdmin") & ~BANNED_USERS)
async def anonymous_check(client, CallbackQuery):
    try:
        await CallbackQuery.answer(
            "» ʀᴇᴠᴇʀᴛ ʙᴀᴄᴋ ᴛᴏ ᴜsᴇʀ ᴀᴄᴄᴏᴜɴᴛ :\n\nᴏᴘᴇɴ ʏᴏᴜʀ ɢʀᴏᴜᴘ sᴇᴛᴛɪɴɢs.\n-> ᴀᴅᴍɪɴɪsᴛʀᴀᴛᴏʀs\n-> ᴄʟɪᴄᴋ ᴏɴ ʏᴏᴜʀ ɴᴀᴍᴇ\n-> ᴜɴᴄʜᴇᴄᴋ ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ ᴘᴇʀᴍɪssɪᴏɴs.",
            show_alert=True,
        )
    except:
        pass


@app.on_callback_query(filters.regex(r"^(Lakshman|Anony)Playlists") & ~BANNED_USERS)
@languageCB
async def play_playlists_command(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    callback_request = callback_data.split(None, 1)[1]
    (
        videoid,
        user_id,
        ptype,
        mode,
        cplay,
        fplay,
    ) = callback_request.split("|")
    if CallbackQuery.from_user.id != int(user_id):
        try:
            return await CallbackQuery.answer(_["playcb_1"], show_alert=True)
        except:
            return
    try:
        chat_id, channel = await get_channeplayCB(_, cplay, CallbackQuery)
    except:
        return
    from LakshmanMusic.utils.admin_rights import resolve_display_name

    user_name = await resolve_display_name(CallbackQuery.message.chat.id, CallbackQuery.from_user)
    try:
        await CallbackQuery.answer()
    except:
        pass
    pl_loading_text = render_loading_bar(
        8,
        "Loading playlist…",
        mode="playlist",
        channel=channel,
    )
    try:
        mystic = await CallbackQuery.edit_message_text(
            pl_loading_text, disable_web_page_preview=True
        )
    except:
        mystic = await CallbackQuery.message.reply_text(
            pl_loading_text, disable_web_page_preview=True
        )
    pl_progress = LoadingProgressController(mystic, min_interval=0.8)
    pl_progress.start_auto_progress(
        start_percent=8,
        target_percent=23,
        stage="Loading playlist…",
        mode="playlist",
        channel=channel,
        tick_interval=0.8,
        emit_initial=False,
    )
    videoid = lyrical.get(videoid)
    video = True if mode == "v" else None
    ffplay = True if fplay == "f" else None
    spotify = True
    try:
        if ptype == "yt":
            spotify = False
            try:
                result = await YouTube.playlist(
                    videoid,
                    config.PLAYLIST_FETCH_LIMIT,
                    CallbackQuery.from_user.id,
                    True,
                )
            except:
                pl_progress.close()
                return await _edit_failed_fetch(mystic, _, chat_id)
        if ptype == "spplay":
            try:
                result, spotify_id = await Spotify.playlist(videoid)
            except:
                pl_progress.close()
                return await _edit_failed_fetch(mystic, _, chat_id)
        if ptype == "spalbum":
            try:
                result, spotify_id = await Spotify.album(videoid)
            except:
                pl_progress.close()
                return await _edit_failed_fetch(mystic, _, chat_id)
        if ptype == "spartist":
            try:
                result, _spotify_id = await Spotify.artist(videoid)
            except:
                pl_progress.close()
                return await _edit_failed_fetch(mystic, _, chat_id)
        if ptype == "apple":
            try:
                result, _apple_id = await Apple.playlist(videoid, True)
            except:
                pl_progress.close()
                return await _edit_failed_fetch(mystic, _, chat_id)
    finally:
        pl_progress.close()
    try:
        await stream(
            _,
            mystic,
            user_id,
            result,
            chat_id,
            user_name,
            CallbackQuery.message.chat.id,
            video,
            streamtype="playlist",
            spotify=spotify,
            forceplay=ffplay,
        )
    except Exception as e:
        return await _edit_stream_error(mystic, _, chat_id, e)
    return


@app.on_callback_query(filters.regex("slider") & ~BANNED_USERS)
@languageCB
async def slider_queries(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    callback_request = callback_data.split(None, 1)[1]
    (
        what,
        rtype,
        query,
        user_id,
        cplay,
        fplay,
    ) = callback_request.split("|")
    if CallbackQuery.from_user.id != int(user_id):
        try:
            return await CallbackQuery.answer(_["playcb_1"], show_alert=True)
        except:
            return
    what = str(what)
    rtype = int(rtype)
    if what == "F":
        if rtype == 9:
            query_type = 0
        else:
            query_type = int(rtype + 1)
        try:
            await CallbackQuery.answer(_["playcb_2"])
        except:
            pass
        title, duration_min, thumbnail, vidid = await YouTube.slider(query, query_type)
        buttons = slider_markup(_, vidid, user_id, query, query_type, cplay, fplay)
        med = InputMediaPhoto(
            media=thumbnail,
            caption=_["play_10"].format(
                title.title(),
                duration_min,
            ),
        )
        return await CallbackQuery.edit_message_media(
            media=med, reply_markup=InlineKeyboardMarkup(buttons)
        )
    if what == "B":
        if rtype == 0:
            query_type = 9
        else:
            query_type = int(rtype - 1)
        try:
            await CallbackQuery.answer(_["playcb_2"])
        except:
            pass
        title, duration_min, thumbnail, vidid = await YouTube.slider(query, query_type)
        buttons = slider_markup(_, vidid, user_id, query, query_type, cplay, fplay)
        med = InputMediaPhoto(
            media=thumbnail,
            caption=_["play_10"].format(
                title.title(),
                duration_min,
            ),
        )
        return await CallbackQuery.edit_message_media(
            media=med, reply_markup=InlineKeyboardMarkup(buttons)
        )
