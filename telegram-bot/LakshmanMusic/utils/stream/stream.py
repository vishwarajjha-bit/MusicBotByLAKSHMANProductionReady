#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import html
import os
from random import randint

from pyrogram.types import InlineKeyboardMarkup, InputMediaPhoto

import config
from LakshmanMusic import Carbon, YouTube, app
from LakshmanMusic.core.call import Lakshman, delete_old_message
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import (
    add_active_chat,
    add_active_video_chat,
    is_active_chat,
    music_on,
    record_played_track,
    remove_active_video_chat,
)
from LakshmanMusic.utils.group_controls import (
    schedule_ephemeral_delete,
)
from LakshmanMusic.utils.exceptions import AssistantErr
from LakshmanMusic.utils.formatters import time_to_seconds
from LakshmanMusic.utils.inline import (
    aq_markup,
    close_markup,
    stream_markup,
    stream_markup_timer,
)
from LakshmanMusic.utils.loading_bar import (
    LoadingProgressController,
    render_loading_bar,
)
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.pastebin import LakshmanBin
from LakshmanMusic.utils.download_manager import (
    cleanup_chat_media_files,
    is_chat_stop_stale,
    register_chat_download,
    unregister_chat_download,
)
from LakshmanMusic.utils.stream.autoclear import auto_clean
from LakshmanMusic.utils.stream.queue import put_queue, put_queue_index
from LakshmanMusic.utils.thumbnails import get_thumb


_CHAT_STREAM_LOCKS: dict[int, asyncio.Lock] = {}


def get_chat_stream_lock(chat_id: int) -> asyncio.Lock:
    cid = int(chat_id)
    lock = _CHAT_STREAM_LOCKS.get(cid)
    if lock is None:
        lock = asyncio.Lock()
        _CHAT_STREAM_LOCKS[cid] = lock
    return lock


def _schedule_miniapp_sync(chat_id: int) -> None:
    try:
        from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

        schedule_next_preload(chat_id)
    except Exception:
        pass


def _stream_card_markup(_, chat_id: int, duration_min: str):
    playing = db.get(chat_id)
    has_timer = bool(playing and int(playing[0].get("seconds") or 0) > 0)
    if has_timer and duration_min and str(duration_min).lower() not in ("live track", "live", "00:00", "0:00"):
        return stream_markup_timer(_, chat_id, "00:00", duration_min)
    return stream_markup(_, chat_id)


def _build_queue_title_link(title: str, vidid: str | None = None, url: str | None = None) -> str:
    """Return a clickable HTML anchor for a queued song title."""
    safe_title = html.escape(str(title or "Track")[:36])
    href = ""
    if url and str(url).startswith(("http://", "https://")):
        href = str(url).strip()
    elif vidid and str(vidid) not in ("telegram", "soundcloud", "index_url"):
        href = f"https://t.me/{app.username}?start=info_{vidid}"
    if href:
        return f'<a href="{html.escape(href, quote=True)}">{safe_title}</a>'
    return safe_title


async def _send_rich_queue_added_card(
    original_chat_id: int,
    vc_chat_id: int,
    position: int,
    title: str,
    duration_min: str,
    user_name: str,
    *,
    token: str | None = None,
    vidid: str | None = None,
    url: str | None = None,
    mystic=None,
    progress_ctrl=None,
):
    """Send the ADDED TO QUEUE #N notice as a Rich HTML card with clickable title & embedded PLAY NOW / CLOSE buttons."""
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.inline.buttons import styled_button
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    if progress_ctrl is not None:
        try:
            progress_ctrl.close()
        except Exception:
            pass
    if mystic is not None:
        try:
            await mystic.delete()
        except Exception:
            pass

    title_html = _build_queue_title_link(title, vidid=vidid, url=url)
    safe_dur = html.escape(str(duration_min or "00:00"))
    btn_row = []
    if token:
        btn_row.append(
            styled_button(
                text=f"▶️ {small_caps('play now')}",
                style="success",
                callback_data=f"QPlayNow|{int(vc_chat_id)}|{token}",
            )
        )
    btn_row.append(
        styled_button(
            text=f"✖ {small_caps('close')}",
            style="danger",
            callback_data="close",
        )
    )

    res = await send_rich_panel(
        int(original_chat_id),
        title=f"🧾 {sans_bold(f'ADDED TO QUEUE #{position}')}",
        table_rows=[
            (f"🎵 {small_caps('Title')}", f"<b>{title_html}</b>"),
            (f"⏱ {small_caps('Duration')}", f"<code>{safe_dur}</code>"),
            (f"🥀 {small_caps('Requested By')}", str(user_name or "")),
        ],
        action_buttons=[btn_row],
        heading_level=3,
        rich_layout="clean",
        disable_web_page_preview=True,
        fallback_client=app,
    )
    if res.get("ok"):
        return res.get("result")
    return None


async def _send_card_or_text(
    original_chat_id: int,
    photo: str | None,
    caption: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    mystic=None,
):
    """Render Now Playing card as a Rich HTML bubble (embedded photo, table & RGB buttons), falling back to non-collapsible photo/text."""
    try:
        from LakshmanMusic.utils.vc_listeners import (
            apply_listeners_line_to_caption,
            get_vc_listener_count,
        )

        cached_listeners = get_vc_listener_count(original_chat_id)
        if cached_listeners > 0:
            caption = apply_listeners_line_to_caption(caption, cached_listeners)
    except Exception:
        pass

    rich_supported = True
    try:
        from LakshmanMusic.utils.rich_ui import is_rich_supported, send_rich_music_card

        rich_supported = is_rich_supported()
        rich_msg = await send_rich_music_card(
            original_chat_id,
            photo=photo,
            caption_html=caption,
            reply_markup=reply_markup,
            fallback_client=app,
            mystic=mystic,
        )
        if rich_msg is not None:
            return rich_msg
        rich_supported = is_rich_supported()
    except Exception:
        pass

    if rich_supported:
        # One last no-photo Rich retry so a loading card is never left stranded on screen
        try:
            from LakshmanMusic.utils.rich_ui import send_rich_music_card

            rich_retry = await send_rich_music_card(
                original_chat_id,
                photo=None,
                caption_html=caption,
                reply_markup=reply_markup,
                fallback_client=app,
                mystic=mystic,
            )
            if rich_retry is not None:
                return rich_retry
        except Exception:
            pass
        if mystic is not None:
            try:
                await mystic.delete()
            except Exception:
                pass
        return None
    if mystic is not None and photo:
        try:
            return await mystic.edit_media(
                media=InputMediaPhoto(photo, caption=caption),
                reply_markup=reply_markup,
            )
        except Exception:
            pass
    if photo:
        try:
            run = await app.send_photo(
                original_chat_id,
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
            )
            if mystic is not None:
                try:
                    await mystic.delete()
                except Exception:
                    pass
            return run
        except Exception:
            pass
    if mystic is not None:
        try:
            return await mystic.edit_text(
                text=caption,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        except Exception:
            try:
                await mystic.delete()
            except Exception:
                pass
    try:
        return await app.send_message(
            chat_id=original_chat_id,
            text=caption,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        return None


async def _enforce_queue_policy(
    chat_id: int,
    original_chat_id: int,
    *,
    user_id,
    user_name: str,
    vidid: str | None,
    title: str | None,
    mystic=None,
    silent: bool = False,
) -> dict | None:
    """No-op after removing /queuelimit and /dplay (standard Alone-style queue)."""
    return None


async def _join_or_force_swap(
    chat_id: int,
    original_chat_id: int,
    file_path: str,
    video: bool | str | None = None,
    image: str | None = None,
    forceplay: bool | str | None = None,
) -> bool:
    """
    Swap the active stream in-place on forceplay WITHOUT calling leave_call
    so the remaining queued tracks (db[chat_id][1:]) are preserved intact.
    """
    from LakshmanMusic.utils.mplay_guard import (
        format_mplay_disabled_notice,
        is_mplay_enabled_for_stream,
    )

    mplay_ok, mplay_status = await is_mplay_enabled_for_stream(chat_id, original_chat_id)
    if not mplay_ok:
        raise AssistantErr(format_mplay_disabled_notice(mplay_status))

    if forceplay and await is_active_chat(chat_id):
        await delete_old_message(chat_id)
        try:
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

            clear_preloaded_autoplay(chat_id)
        except Exception:
            pass
        await Lakshman.skip_stream(chat_id, file_path, video=video, image=image)
        playing = db.get(chat_id)
        old_head = playing.pop(0) if playing else None
        if old_head:
            try:
                record_played_track(chat_id, old_head.get("vidid"), old_head.get("title"))
            except Exception:
                pass
            try:
                await auto_clean(old_head, keep_file=file_path)
            except Exception:
                pass
        await add_active_chat(chat_id)
        await music_on(chat_id)
        if video:
            await add_active_video_chat(chat_id)
        else:
            await remove_active_video_chat(chat_id)
        return True

    if not forceplay:
        db[chat_id] = []
    await Lakshman.join_call(
        chat_id,
        original_chat_id,
        file_path,
        video=video,
        image=image,
    )
    return False


async def stream(
    _,
    mystic,
    user_id,
    result,
    chat_id,
    user_name,
    original_chat_id,
    video: bool | str | None = None,
    streamtype: bool | str | None = None,
    spotify: bool | str | None = None,
    forceplay: bool | str | None = None,
):
    if not result:
        return
    # Playlist and YouTube/Spotify streams download concurrently outside
    # get_chat_stream_lock(chat_id) so a second /play or /vplay starts downloading immediately
    # in parallel, then acquires get_chat_stream_lock(chat_id) only for the fast VC join/queue commit.
    if streamtype in ("playlist", "youtube"):
        return await _stream_impl(
            _,
            mystic,
            user_id,
            result,
            chat_id,
            user_name,
            original_chat_id,
            video=video,
            streamtype=streamtype,
            spotify=spotify,
            forceplay=forceplay,
        )
    # Serialize concurrent non-downloading VC commits (telegram, soundcloud, live, index)
    async with get_chat_stream_lock(chat_id):
        return await _stream_impl(
            _,
            mystic,
            user_id,
            result,
            chat_id,
            user_name,
            original_chat_id,
            video=video,
            streamtype=streamtype,
            spotify=spotify,
            forceplay=forceplay,
        )


async def _stream_impl(
    _,
    mystic,
    user_id,
    result,
    chat_id,
    user_name,
    original_chat_id,
    video: bool | str | None = None,
    streamtype: bool | str | None = None,
    spotify: bool | str | None = None,
    forceplay: bool | str | None = None,
):
    if not result:
        return
    from LakshmanMusic.utils.mplay_guard import (
        format_mplay_disabled_notice,
        is_mplay_enabled_for_stream,
    )

    mplay_ok, mplay_status = await is_mplay_enabled_for_stream(chat_id, original_chat_id)
    if not mplay_ok:
        notice = format_mplay_disabled_notice(mplay_status)
        if mystic is not None:
            try:
                await mystic.edit_text(notice, disable_web_page_preview=True)
                return
            except Exception:
                pass
        try:
            await app.send_message(
                chat_id=original_chat_id,
                text=notice,
                disable_web_page_preview=True,
            )
        except Exception:
            pass
        return
    if streamtype == "playlist":
        msg = f"{_['play_19']}\n\n"
        count = 0
        forced_first = False
        last_denial = None
        plist_token, plist_gen = register_chat_download(chat_id, mystic=mystic, label="playlist")
        try:
            for search in result:
                if is_chat_stop_stale(chat_id, plist_gen):
                    return
                if int(count) == config.PLAYLIST_FETCH_LIMIT:
                    continue
                try:
                    (
                        title,
                        duration_min,
                        duration_sec,
                        thumbnail,
                        vidid,
                    ) = await YouTube.details(search, not spotify)
                except asyncio.CancelledError:
                    return
                except Exception:
                    continue
                if is_chat_stop_stale(chat_id, plist_gen):
                    return
                if str(duration_min) == "None":
                    continue
                if duration_sec > config.DURATION_LIMIT:
                    continue
                async with get_chat_stream_lock(chat_id):
                    if is_chat_stop_stale(chat_id, plist_gen):
                        return
                    force_this = bool(forceplay and not forced_first)
                    if await is_active_chat(chat_id) and not force_this:
                        denial = await _enforce_queue_policy(
                            chat_id,
                            original_chat_id,
                            user_id=user_id,
                            user_name=user_name,
                            vidid=vidid,
                            title=title,
                            silent=True,
                        )
                        if denial is not None:
                            last_denial = denial
                            if denial["reason"] == "queuelimit":
                                break
                            continue
                        await put_queue(
                            chat_id,
                            original_chat_id,
                            f"vid_{vidid}",
                            title,
                            duration_min,
                            user_name,
                            vidid,
                            user_id,
                            "video" if video else "audio",
                        )
                        position = len(db.get(chat_id)) - 1
                        count += 1
                        msg += f"{count}. {title[:70]}\n"
                        msg += f"{_['play_20']} {position}\n\n"
                    else:
                        status = True if video else None
                        try:
                            file_path, direct = await YouTube.download(
                                vidid,
                                mystic,
                                video=status,
                                videoid=True,
                                expected_duration_sec=duration_sec,
                                expected_title=title,
                            )
                        except asyncio.CancelledError:
                            return
                        except Exception:
                            raise AssistantErr(_["play_14"])
                        if is_chat_stop_stale(chat_id, plist_gen):
                            if direct and file_path:
                                cleanup_chat_media_files([{"file": file_path}])
                            return
                        await _join_or_force_swap(
                            chat_id,
                            original_chat_id,
                            file_path,
                            video=status,
                            image=thumbnail,
                            forceplay=force_this,
                        )
                        forced_first = True
                        await put_queue(
                            chat_id,
                            original_chat_id,
                            file_path if direct else f"vid_{vidid}",
                            title,
                            duration_min,
                            user_name,
                            vidid,
                            user_id,
                            "video" if video else "audio",
                            forceplay=force_this,
                        )
                        if not direct and db.get(chat_id):
                            db[chat_id][0]["stream_url"] = file_path
                        try:
                            record_played_track(chat_id, vidid, title)
                        except Exception:
                            pass
                        try:
                            img = await get_thumb(
                                vidid,
                                title=title,
                                duration=duration_min,
                                thumb_url=thumbnail,
                            )
                        except Exception:
                            img = None
                        button = _stream_card_markup(_, chat_id, duration_min)
                        run = await _send_card_or_text(
                            original_chat_id,
                            img,
                            _["stream_1"].format(
                                f"https://t.me/{app.username}?start=info_{vidid}",
                                html.escape(title[:23]),
                                duration_min,
                                user_name,
                            ),
                            reply_markup=InlineKeyboardMarkup(button),
                        )
                        if db.get(chat_id):
                            db[chat_id][0]["mystic"] = run
                            db[chat_id][0]["markup"] = "stream"
        except asyncio.CancelledError:
            return
        finally:
            unregister_chat_download(chat_id, plist_token)
        if count == 0:
            if last_denial is not None and not forced_first:
                if last_denial["reason"] == "duplicate":
                    existing = last_denial["existing"]
                    notice = format_duplicate_blocked_notice(
                        existing.get("title") or "Track",
                        int(existing.get("position") or 0),
                        is_playing=bool(existing.get("is_playing")),
                    )
                else:
                    notice = format_queuelimit_notice(
                        int(last_denial["limit"]),
                        int(last_denial["current"]),
                        actor_mention=user_name,
                    )
                sent = None
                if mystic is not None:
                    try:
                        sent = await mystic.edit_text(notice, disable_web_page_preview=True)
                    except Exception:
                        sent = None
                if sent is None:
                    try:
                        sent = await app.send_message(
                            chat_id=original_chat_id,
                            text=notice,
                            disable_web_page_preview=True,
                        )
                    except Exception:
                        sent = None
                schedule_ephemeral_delete(sent)
            _schedule_miniapp_sync(chat_id)
            return
        else:
            link = await LakshmanBin(msg)
            lines = msg.count("\n")
            if lines >= 17:
                car = os.linesep.join(msg.split(os.linesep)[:17])
            else:
                car = msg
            carbon = None
            try:
                carbon = await Carbon.generate(car, randint(100, 10000000))
            except Exception:
                carbon = None
            upl = close_markup(_)
            _schedule_miniapp_sync(chat_id)
            return await _send_card_or_text(
                original_chat_id,
                carbon,
                _["play_21"].format(position, link),
                reply_markup=upl,
                mystic=mystic,
            )
    elif streamtype == "youtube":
        link = result["link"]
        vidid = result["vidid"]
        title = (result["title"]).title()
        duration_min = result["duration_min"]
        thumbnail = result["thumb"]
        status = True if video else None
        is_direct_social = bool(result.get("direct_social")) or str(vidid or "").startswith("soc_")

        active_now = await is_active_chat(chat_id)
        if (not forceplay) and active_now:
            denial = await _enforce_queue_policy(
                chat_id,
                original_chat_id,
                user_id=user_id,
                user_name=user_name,
                vidid=vidid,
                title=title,
                mystic=mystic,
            )
            if denial is not None:
                return

        # Parallel downloads without starter blocking:
        # When multiple /play or /vplay requests arrive while idle, ALL download concurrently.
        # Whichever finishes downloading FIRST joins VC and plays immediately; the next one
        # acquires get_chat_stream_lock(chat_id) right after, sees active VC, and queues cleanly.
        is_queue_add = (not forceplay) and active_now

        # Render Now-Playing thumbnail & pre-warm assistant VC peer in parallel when VC is idle/forceplay
        thumb_task = None
        if not is_queue_add:
            thumb_task = asyncio.create_task(
                get_thumb(
                    vidid,
                    title=title,
                    duration=duration_min,
                    thumb_url=thumbnail,
                )
            )
            try:
                asyncio.create_task(Lakshman.prewarm_vc_join(chat_id))
            except Exception:
                pass

        progress_ctrl = LoadingProgressController(mystic, min_interval=0.85)
        dl_token, start_gen = register_chat_download(
            chat_id,
            mystic=mystic,
            progress_ctrl=progress_ctrl,
            label=title,
        )
        progress_ctrl.start_auto_progress(
            start_percent=24,
            target_percent=96 if is_queue_add else 88,
            stage="Downloading video…" if status else "Downloading audio…",
            title=title,
            mode=("download_video" if status else "download_audio") if is_queue_add else ("video" if status else "audio"),
            tick_interval=0.85,
        )

        file_path = None
        direct = True
        try:
            if is_direct_social:
                file_path = (
                    result.get("video_stream_url") if status else result.get("stream_url")
                ) or result.get("stream_url")
                direct = False
            elif spotify and not vidid:
                try:
                    from LakshmanMusic import Spotify

                    file_path = await Spotify.download_track(link, chat_id)
                    direct = False
                except asyncio.CancelledError:
                    raise
                except Exception:
                    file_path = None

            if not file_path and vidid and not is_direct_social:
                try:
                    exp_sec = (
                        0
                        if result.get("duration_estimated")
                        else (int(time_to_seconds(duration_min) or 0) if duration_min else 0)
                    )
                    dl_timeout_sec = 52.0 if status else 28.0
                    file_path, direct = await asyncio.wait_for(
                        YouTube.download(
                            vidid,
                            mystic,
                            videoid=True,
                            video=status,
                            expected_duration_sec=exp_sec,
                            expected_title=result.get("title") or title,
                            progress_cb=progress_ctrl.report_bytes,
                        ),
                        timeout=dl_timeout_sec,
                    )
                except asyncio.CancelledError:
                    raise
                except asyncio.TimeoutError:
                    file_path = None
                except Exception as ex:
                    print(ex)
                    file_path = None

            if not file_path and vidid and not is_direct_social:
                try:
                    from LakshmanMusic.platforms.api_downloader import resolve_direct_stream_url

                    progress_ctrl.advance_stage(
                        "Switching to direct stream…",
                        min_percent=88,
                        target_percent=95,
                        mode="video" if status else "audio",
                    )
                    direct_fallback = await asyncio.wait_for(
                        resolve_direct_stream_url(
                            link,
                            dl_type="video" if status else "audio",
                            query_or_id=vidid,
                            timeout_sec=4.0,
                            expected_duration_sec=(
                                0
                                if result.get("duration_estimated")
                                else (int(time_to_seconds(duration_min) or 0) if duration_min else 0)
                            ),
                            expected_title=result.get("title") or title,
                        ),
                        timeout=7.0,
                    )
                    if direct_fallback:
                        file_path = direct_fallback
                        direct = False
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass

            if not file_path and result.get("stream_url"):
                file_path = result.get("stream_url")
                direct = False

            if is_chat_stop_stale(chat_id, start_gen):
                progress_ctrl.close()
                if thumb_task is not None and not thumb_task.done():
                    thumb_task.cancel()
                if direct and file_path:
                    cleanup_chat_media_files([{"file": file_path}])
                return

            if not file_path:
                progress_ctrl.close()
                if thumb_task is not None and not thumb_task.done():
                    thumb_task.cancel()
                raise AssistantErr(_["play_14"])

            _chat_lock = get_chat_stream_lock(chat_id)
            try:
                await asyncio.wait_for(_chat_lock.acquire(), timeout=15.0)
            except asyncio.TimeoutError:
                progress_ctrl.close()
                if thumb_task is not None and not thumb_task.done():
                    thumb_task.cancel()
                if direct and file_path:
                    cleanup_chat_media_files([{"file": file_path}])
                raise AssistantErr(_["play_14"])
            try:
                if is_chat_stop_stale(chat_id, start_gen):
                    progress_ctrl.close()
                    if thumb_task is not None and not thumb_task.done():
                        thumb_task.cancel()
                    if direct and file_path:
                        cleanup_chat_media_files([{"file": file_path}])
                    return

                mplay_ok_post, mplay_status_post = await is_mplay_enabled_for_stream(
                    chat_id, original_chat_id
                )
                if not mplay_ok_post:
                    progress_ctrl.close()
                    if thumb_task is not None and not thumb_task.done():
                        thumb_task.cancel()
                    notice = format_mplay_disabled_notice(mplay_status_post)
                    if mystic is not None:
                        try:
                            await mystic.edit_text(notice, disable_web_page_preview=True)
                            return
                        except Exception:
                            pass
                    try:
                        await app.send_message(
                            chat_id=original_chat_id,
                            text=notice,
                            disable_web_page_preview=True,
                        )
                    except Exception:
                        pass
                    return

                if await is_active_chat(chat_id) and not forceplay:
                    denial_post = await _enforce_queue_policy(
                        chat_id,
                        original_chat_id,
                        user_id=user_id,
                        user_name=user_name,
                        vidid=vidid,
                        title=title,
                        mystic=mystic,
                    )
                    if denial_post is not None:
                        progress_ctrl.close()
                        if thumb_task is not None and not thumb_task.done():
                            thumb_task.cancel()
                        if direct and file_path:
                            cleanup_chat_media_files([{"file": file_path}])
                        return
                    if thumb_task is not None and not thumb_task.done():
                        thumb_task.cancel()
                    q_token = await put_queue(
                        chat_id,
                        original_chat_id,
                        file_path if (direct or is_direct_social) else f"vid_{vidid}",
                        title,
                        duration_min,
                        user_name,
                        vidid,
                        user_id,
                        "video" if video else "audio",
                    )
                    position = len(db.get(chat_id)) - 1
                    info_url = (result.get("original_url") or link) if is_direct_social else None
                    await _send_rich_queue_added_card(
                        original_chat_id,
                        chat_id,
                        position,
                        title,
                        duration_min,
                        user_name,
                        token=q_token,
                        vidid=vidid,
                        url=info_url,
                        mystic=mystic,
                        progress_ctrl=progress_ctrl,
                    )
                    _schedule_miniapp_sync(chat_id)
                else:
                    if thumb_task is None:
                        thumb_task = asyncio.create_task(
                            get_thumb(
                                vidid,
                                title=title,
                                duration=duration_min,
                                thumb_url=thumbnail,
                            )
                        )
                    progress_ctrl.advance_stage(
                        "Joining voice chat…",
                        min_percent=92,
                        target_percent=98,
                        mode="video" if status else "audio",
                    )
                    try:
                        await asyncio.wait_for(
                            _join_or_force_swap(
                                chat_id,
                                original_chat_id,
                                file_path,
                                video=status,
                                image=thumbnail,
                                forceplay=forceplay,
                            ),
                            timeout=35.0,
                        )
                    except asyncio.TimeoutError:
                        progress_ctrl.close()
                        raise AssistantErr(_["play_14"])
                    except Exception:
                        progress_ctrl.close()
                        raise
                    await put_queue(
                        chat_id,
                        original_chat_id,
                        file_path if (direct or is_direct_social) else f"vid_{vidid}",
                        title,
                        duration_min,
                        user_name,
                        vidid,
                        user_id,
                        "video" if video else "audio",
                        forceplay=forceplay,
                    )
                    if not direct and db.get(chat_id):
                        db[chat_id][0]["stream_url"] = file_path
                    _schedule_miniapp_sync(chat_id)
                    try:
                        record_played_track(chat_id, vidid, result.get("title") or title)
                    except Exception:
                        pass
                    try:
                        img = await asyncio.wait_for(thumb_task, timeout=6.0)
                    except Exception:
                        img = None
                    progress_ctrl.close()
                    button = _stream_card_markup(_, chat_id, duration_min)
                    info_link = (
                        (result.get("original_url") or link)
                        if is_direct_social
                        else f"https://t.me/{app.username}?start=info_{vidid}"
                    )
                    caption = _["stream_1"].format(
                        info_link,
                        html.escape(title[:23]),
                        duration_min,
                        user_name,
                    )
                    run = await _send_card_or_text(
                        original_chat_id,
                        img,
                        caption,
                        reply_markup=InlineKeyboardMarkup(button),
                        mystic=mystic,
                    )
                    if db.get(chat_id):
                        db[chat_id][0]["mystic"] = run
                        db[chat_id][0]["markup"] = "stream"
            finally:
                if _chat_lock.locked():
                    _chat_lock.release()
        except asyncio.CancelledError:
            progress_ctrl.close()
            if thumb_task is not None and not thumb_task.done():
                thumb_task.cancel()
            if direct and file_path:
                cleanup_chat_media_files([{"file": file_path}])
            return
        finally:
            progress_ctrl.close()
            unregister_chat_download(chat_id, dl_token)
    elif streamtype == "soundcloud":
        file_path = result["filepath"]
        title = result["title"]
        duration_min = result["duration_min"]
        if await is_active_chat(chat_id) and not forceplay:
            denial = await _enforce_queue_policy(
                chat_id,
                original_chat_id,
                user_id=user_id,
                user_name=user_name,
                vidid=None,
                title=title,
                mystic=mystic,
            )
            if denial is not None:
                return
            q_token = await put_queue(
                chat_id,
                original_chat_id,
                file_path,
                title,
                duration_min,
                user_name,
                streamtype,
                user_id,
                "audio",
            )
            position = len(db.get(chat_id)) - 1
            await _send_rich_queue_added_card(
                original_chat_id,
                chat_id,
                position,
                title,
                duration_min,
                user_name,
                token=q_token,
                vidid=streamtype,
                url=result.get("link") if isinstance(result, dict) else None,
                mystic=mystic,
            )
        else:
            await _join_or_force_swap(
                chat_id,
                original_chat_id,
                file_path,
                video=None,
                forceplay=forceplay,
            )
            await put_queue(
                chat_id,
                original_chat_id,
                file_path,
                title,
                duration_min,
                user_name,
                streamtype,
                user_id,
                "audio",
                forceplay=forceplay,
            )
            button = _stream_card_markup(_, chat_id, duration_min)
            caption = _["stream_1"].format(
                get_safe_support_url(app.username), html.escape(title[:23]), duration_min, user_name
            )
            run = await _send_card_or_text(
                original_chat_id,
                config.SOUNCLOUD_IMG_URL,
                caption,
                reply_markup=InlineKeyboardMarkup(button),
                mystic=mystic,
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
    elif streamtype == "telegram":
        file_path = result["path"]
        link = result["link"]
        title = (result["title"]).title()
        duration_min = result["dur"]
        status = True if video else None
        if await is_active_chat(chat_id) and not forceplay:
            denial = await _enforce_queue_policy(
                chat_id,
                original_chat_id,
                user_id=user_id,
                user_name=user_name,
                vidid=None,
                title=title,
                mystic=mystic,
            )
            if denial is not None:
                return
            q_token = await put_queue(
                chat_id,
                original_chat_id,
                file_path,
                title,
                duration_min,
                user_name,
                streamtype,
                user_id,
                "video" if video else "audio",
            )
            position = len(db.get(chat_id)) - 1
            await _send_rich_queue_added_card(
                original_chat_id,
                chat_id,
                position,
                title,
                duration_min,
                user_name,
                token=q_token,
                vidid=streamtype,
                url=link,
                mystic=mystic,
            )
        else:
            await _join_or_force_swap(
                chat_id,
                original_chat_id,
                file_path,
                video=status,
                forceplay=forceplay,
            )
            await put_queue(
                chat_id,
                original_chat_id,
                file_path,
                title,
                duration_min,
                user_name,
                streamtype,
                user_id,
                "video" if video else "audio",
                forceplay=forceplay,
            )
            if video:
                await add_active_video_chat(chat_id)
            button = _stream_card_markup(_, chat_id, duration_min)
            img = config.TELEGRAM_VIDEO_URL if video else config.TELEGRAM_AUDIO_URL
            caption = _["stream_1"].format(link, html.escape(title[:23]), duration_min, user_name)
            run = await _send_card_or_text(
                original_chat_id,
                img,
                caption,
                reply_markup=InlineKeyboardMarkup(button),
                mystic=mystic,
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
    elif streamtype == "live":
        link = result["link"]
        vidid = result["vidid"]
        title = (result["title"]).title()
        thumbnail = result["thumb"]
        duration_min = "Live Track"
        status = True if video else None
        if await is_active_chat(chat_id) and not forceplay:
            denial = await _enforce_queue_policy(
                chat_id,
                original_chat_id,
                user_id=user_id,
                user_name=user_name,
                vidid=vidid,
                title=title,
                mystic=mystic,
            )
            if denial is not None:
                return
            q_token = await put_queue(
                chat_id,
                original_chat_id,
                f"live_{vidid}",
                title,
                duration_min,
                user_name,
                vidid,
                user_id,
                "video" if video else "audio",
            )
            position = len(db.get(chat_id)) - 1
            await _send_rich_queue_added_card(
                original_chat_id,
                chat_id,
                position,
                title,
                duration_min,
                user_name,
                token=q_token,
                vidid=vidid,
                mystic=mystic,
            )
        else:
            n, file_path = await YouTube.video(link)
            if n == 0:
                raise AssistantErr(_["str_3"])
            await _join_or_force_swap(
                chat_id,
                original_chat_id,
                file_path,
                video=status,
                image=thumbnail if thumbnail else None,
                forceplay=forceplay,
            )
            await put_queue(
                chat_id,
                original_chat_id,
                f"live_{vidid}",
                title,
                duration_min,
                user_name,
                vidid,
                user_id,
                "video" if video else "audio",
                forceplay=forceplay,
            )
            img = await get_thumb(
                vidid,
                title=title,
                duration=duration_min,
                thumb_url=thumbnail,
            )
            button = stream_markup(_, chat_id)
            caption = _["stream_1"].format(
                f"https://t.me/{app.username}?start=info_{vidid}",
                html.escape(title[:23]),
                duration_min,
                user_name,
            )
            run = await _send_card_or_text(
                original_chat_id,
                img,
                caption,
                reply_markup=InlineKeyboardMarkup(button),
                mystic=mystic,
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
    elif streamtype == "index":
        link = result
        title = "ɪɴᴅᴇx ᴏʀ ᴍ3ᴜ8 ʟɪɴᴋ"
        duration_min = "00:00"
        if await is_active_chat(chat_id) and not forceplay:
            q_token = await put_queue_index(
                chat_id,
                original_chat_id,
                "index_url",
                title,
                duration_min,
                user_name,
                link,
                "video" if video else "audio",
            )
            position = len(db.get(chat_id)) - 1
            await _send_rich_queue_added_card(
                original_chat_id,
                chat_id,
                position,
                title,
                duration_min,
                user_name,
                token=q_token,
                url=link,
                mystic=mystic,
            )
        else:
            await _join_or_force_swap(
                chat_id,
                original_chat_id,
                link,
                video=True if video else None,
                forceplay=forceplay,
            )
            await put_queue_index(
                chat_id,
                original_chat_id,
                "index_url",
                title,
                duration_min,
                user_name,
                link,
                "video" if video else "audio",
                forceplay=forceplay,
            )
            button = stream_markup(_, chat_id)
            caption = _["stream_2"].format(user_name)
            run = await _send_card_or_text(
                original_chat_id,
                config.STREAM_IMG_URL,
                caption,
                reply_markup=InlineKeyboardMarkup(button),
                mystic=mystic,
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
    _schedule_miniapp_sync(chat_id)
