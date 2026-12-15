"""
Bridge synchronizing LakshmanMusic PyTgCalls Voice Chat sessions with the Ondine Mini App.
- Pushes live VC playback state, queue, group title, and verified admin IDs per chat_id.
- Polls /api/bot/commands and executes admin-verified remote controls in PyTgCalls
  with full Telegram group chat cards (Now Streaming, Queue #N, Skip/Pause/Resume/Stop).
"""

import asyncio
import html
import logging
import os
import random
import re
import time
from typing import Any, Dict, List, Optional

import httpx
from pyrogram.enums import ChatMembersFilter
from pyrogram.types import InlineKeyboardMarkup, InputMediaPhoto

import config
from LakshmanMusic import YouTube, app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import (
    add_active_chat,
    add_active_video_chat,
    get_autoplay,
    get_lang,
    get_repeat_mode,
    has_played_track,
    is_music_playing,
    music_off,
    music_on,
    record_played_track,
    remove_active_video_chat,
    set_autoplay,
    set_loop,
    set_repeat_mode,
)
from LakshmanMusic.utils.formatters import check_duration, seconds_to_min
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.thumbnails import get_thumb


_CHAT_LOCKS: Dict[int, asyncio.Lock] = {}
_ADMIN_SYNC_AT: Dict[int, float] = {}
_GROUP_TITLE_CACHE: Dict[int, tuple[str, float]] = {}
_LAST_HEARTBEAT_AT: Dict[int, float] = {}
_LAST_SYNC_WARN_AT: float = 0.0
_BRIDGE_CLIENT: Optional[httpx.AsyncClient] = None
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _normalize_bridge_server_url(raw_url: Any) -> str:
    """Normalize MINI_APP_SERVER_URL and guard against Telegram t.me links or query strings."""
    cleaned = str(raw_url or "").strip()
    if not cleaned:
        return ""
    cleaned = cleaned.split("#", 1)[0].split("?", 1)[0].strip().rstrip("/")
    if not cleaned.startswith(("http://", "https://")):
        return ""
    low = cleaned.lower()
    if low.startswith(("https://t.me/", "http://t.me/", "https://telegram.me/", "http://telegram.me/")):
        return ""
    return cleaned


def _get_chat_lock(chat_id: int) -> asyncio.Lock:
    try:
        from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

        return get_chat_stream_lock(chat_id)
    except Exception:
        lock = _CHAT_LOCKS.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            _CHAT_LOCKS[chat_id] = lock
        return lock


def _get_http_client(timeout: float = 8.0) -> httpx.AsyncClient:
    global _BRIDGE_CLIENT
    if _BRIDGE_CLIENT is None or _BRIDGE_CLIENT.is_closed:
        _BRIDGE_CLIENT = httpx.AsyncClient(timeout=timeout)
    return _BRIDGE_CLIENT


def _safe_html(value: Any) -> str:
    return html.escape(str(value or ""))


def _extract_yt_vidid(raw_vidid: Any) -> str:
    val = str(raw_vidid or "").strip()
    if val.startswith("yt-") and _YT_ID_RE.match(val[3:]):
        return val[3:]
    return val


async def _get_strings(chat_id: int):
    from strings import get_string

    try:
        lang = await get_lang(chat_id)
        return get_string(lang)
    except Exception:
        return get_string("en")


async def _send_text_safe(
    target_chat_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> Any:
    try:
        return await app.send_message(
            chat_id=target_chat_id,
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        try:
            return await app.send_message(
                chat_id=target_chat_id,
                text=re.sub(r"<[^>]+>", "", text),
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        except Exception as exc:
            logging.debug("Failed to send group message in %s: %s", target_chat_id, exc)
            return None


async def _delete_message_safe(msg: Any) -> None:
    if not msg:
        return
    try:
        await msg.delete()
    except Exception:
        pass


async def _delete_entry_mystic(chat_id: int, entry: Optional[Dict[str, Any]] = None) -> None:
    target = entry
    if target is None:
        playing = db.get(chat_id)
        if playing:
            target = playing[0]
    if not target:
        return
    old = target.get("mystic")
    target["mystic"] = None
    await _delete_message_safe(old)


async def _send_now_playing_card(
    chat_id: int,
    entry: Dict[str, Any],
    status_msg: Any = None,
) -> Any:
    from LakshmanMusic.utils.inline import stream_markup, stream_markup_timer

    target_chat_id = int(entry.get("chat_id") or chat_id)
    _ = await _get_strings(chat_id)
    title = str(entry.get("title") or "Requested Track").title()
    dur_min = str(entry.get("dur") or "03:00")
    by = str(entry.get("by") or "Mini App")
    vidid = str(entry.get("vidid") or "")
    thumb_url = entry.get("thumb") or None
    streamtype = str(entry.get("streamtype") or "audio")
    played = max(0, int(entry.get("played") or 0))
    total_sec = int(entry.get("seconds") or 0)
    if total_sec <= 0 and dur_min and dur_min.lower() not in ("live", "unknown", "00:00", "0:00"):
        try:
            parts = [int(p) for p in dur_min.split(":") if p.strip().isdigit()]
            if parts:
                total_sec = 0
                for p in parts:
                    total_sec = total_sec * 60 + p
                if total_sec > 0:
                    entry["seconds"] = max(1, total_sec - 3)
        except Exception:
            total_sec = 0

    if total_sec > 0:
        buttons = stream_markup_timer(_, chat_id, seconds_to_min(played), dur_min)
    else:
        buttons = stream_markup(_, chat_id)
    markup = InlineKeyboardMarkup(buttons)

    if vidid == "telegram":
        img = (
            config.TELEGRAM_AUDIO_URL
            if streamtype == "audio"
            else config.TELEGRAM_VIDEO_URL
        )
        info_url = get_safe_support_url(app.username)
        markup_kind = "tg"
    elif vidid == "soundcloud":
        img = (
            config.SOUNCLOUD_IMG_URL
            if streamtype == "audio"
            else config.TELEGRAM_VIDEO_URL
        )
        info_url = get_safe_support_url(app.username)
        markup_kind = "tg"
    elif "index_" in str(entry.get("file") or ""):
        img = config.STREAM_IMG_URL
        info_url = get_safe_support_url(app.username)
        markup_kind = "tg"
    else:
        img = ""
        if _YT_ID_RE.match(vidid):
            try:
                img = await get_thumb(
                    vidid,
                    title=title,
                    duration=dur_min,
                    thumb_url=thumb_url,
                )
            except Exception:
                img = ""
        if not img:
            img = config.STREAM_IMG_URL
        bot_user = getattr(app, "username", "") or ""
        info_url = (
            f"https://t.me/{bot_user}?start=info_{vidid}"
            if bot_user and _YT_ID_RE.match(vidid)
            else get_safe_support_url(bot_user)
        )
        markup_kind = "stream"

    caption = _["stream_1"].format(
        info_url,
        _safe_html(title[:23]),
        _safe_html(dur_min),
        _safe_html(by),
    )

    run = None
    if status_msg is not None and img:
        try:
            run = await status_msg.edit_media(
                media=InputMediaPhoto(img, caption=caption),
                reply_markup=markup,
            )
        except Exception:
            await _delete_message_safe(status_msg)
            run = None

    if run is None and img:
        try:
            run = await app.send_photo(
                chat_id=target_chat_id,
                photo=img,
                caption=caption,
                reply_markup=markup,
            )
        except Exception:
            run = None

    if run is None:
        run = await _send_text_safe(target_chat_id, caption, reply_markup=markup)

    if run is not None:
        entry["mystic"] = run
        entry["markup"] = markup_kind
    return run


async def _send_queued_card(
    chat_id: int,
    target_chat_id: int,
    position: int,
    title: str,
    dur_min: str,
    issued_by: str,
    status_msg: Any = None,
    play_next: bool = False,
    is_video: bool = False,
) -> Any:
    from LakshmanMusic.utils.inline import aq_markup

    _ = await _get_strings(chat_id)
    text = _["queue_4"].format(
        position,
        _safe_html(title[:27]),
        _safe_html(dur_min),
        _safe_html(issued_by),
    )
    if is_video:
        text += "\n<b>🎬 Fᴏʀᴍᴀᴛ :</b> Vɪᴅᴇᴏ (Mɪɴɪ Aᴘᴘ)"
    if play_next:
        text += "\n<b>⚡ Qᴜᴇᴜᴇ Pʀɪᴏʀɪᴛʏ :</b> Uᴘ Nᴇxᴛ (Mɪɴɪ Aᴘᴘ)"

    markup = InlineKeyboardMarkup(aq_markup(_, chat_id))
    if status_msg is not None:
        try:
            return await status_msg.edit_text(
                text=text,
                reply_markup=markup,
                disable_web_page_preview=True,
            )
        except Exception:
            await _delete_message_safe(status_msg)
    return await _send_text_safe(target_chat_id, text, reply_markup=markup)


async def _refresh_mystic_markup(chat_id: int) -> None:
    playing = db.get(chat_id)
    if not playing or not playing[0].get("mystic"):
        return
    try:
        from LakshmanMusic.utils.inline import stream_markup, stream_markup_timer

        _ = await _get_strings(chat_id)
        head = playing[0]
        if int(head.get("seconds") or 0) > 0:
            buttons = stream_markup_timer(
                _,
                chat_id,
                seconds_to_min(head.get("played") or 0),
                head.get("dur") or "03:00",
            )
        else:
            buttons = stream_markup(_, chat_id)
        await head["mystic"].edit_reply_markup(reply_markup=InlineKeyboardMarkup(buttons))
    except Exception:
        pass


async def ensure_now_playing_controls(
    chat_id: int,
    *,
    force_repost: bool = False,
) -> None:
    """Guarantee that an active track always has a live Now Playing music controls card in chat."""
    playing = db.get(chat_id)
    if not playing:
        return
    head = playing[0]
    if force_repost:
        await _delete_entry_mystic(chat_id, head)
        try:
            await _send_now_playing_card(chat_id, head)
        except Exception:
            pass
        return

    mystic = head.get("mystic")
    if mystic is not None:
        try:
            from LakshmanMusic.utils.inline import stream_markup, stream_markup_timer

            _ = await _get_strings(chat_id)
            if int(head.get("seconds") or 0) > 0:
                buttons = stream_markup_timer(
                    _,
                    chat_id,
                    seconds_to_min(head.get("played") or 0),
                    head.get("dur") or "03:00",
                )
            else:
                buttons = stream_markup(_, chat_id)
            await mystic.edit_reply_markup(reply_markup=InlineKeyboardMarkup(buttons))
            return
        except Exception as exc:
            if "MESSAGE_NOT_MODIFIED" in str(exc).upper():
                return
            head["mystic"] = None

    try:
        await _send_now_playing_card(chat_id, head)
    except Exception:
        pass


async def _fetch_group_meta(chat_id: int) -> Dict[str, Any]:
    from LakshmanMusic.misc import SUDOERS
    from LakshmanMusic.utils.admin_rights import refresh_vc_adminlist

    now_ts = time.monotonic()
    cached_title_entry = _GROUP_TITLE_CACHE.get(chat_id)
    title = cached_title_entry[0] if cached_title_entry else f"Group {chat_id}"
    admin_ids: List[int] = list(config.adminlist.get(chat_id, []))
    if not cached_title_entry or (now_ts - cached_title_entry[1]) >= 120.0:
        try:
            chat = await app.get_chat(chat_id)
            if getattr(chat, "title", None):
                title = str(chat.title)
                _GROUP_TITLE_CACHE[chat_id] = (title, now_ts)
        except Exception:
            pass

    last_sync = _ADMIN_SYNC_AT.get(chat_id, 0.0)
    if not admin_ids or (now_ts - last_sync) >= 120.0:
        try:
            _vc_only, combined = await refresh_vc_adminlist(chat_id)
            admin_ids = combined
            _ADMIN_SYNC_AT[chat_id] = now_ts
        except Exception:
            pass

    synced_admins = set(admin_ids)
    if getattr(config, "OWNER_ID", 0):
        synced_admins.add(int(config.OWNER_ID))
    for sid in SUDOERS:
        try:
            synced_admins.add(int(sid))
        except Exception:
            pass

    return {"groupTitle": title, "adminIds": list(synced_admins)}


def _headers() -> Dict[str, str]:
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if getattr(config, "BOT_BRIDGE_SECRET", ""):
        headers["x-bot-secret"] = config.BOT_BRIDGE_SECRET
    return headers


async def sync_chat_state(chat_id: int) -> None:
    global _LAST_SYNC_WARN_AT
    server_url = _normalize_bridge_server_url(getattr(config, "MINI_APP_SERVER_URL", ""))
    if not server_url:
        return

    playing = db.get(chat_id)
    meta = await _fetch_group_meta(chat_id)
    autoplay_enabled = await get_autoplay(chat_id)
    repeat_mode = await get_repeat_mode(chat_id)
    sleep_payload = None
    try:
        from LakshmanMusic.utils.vc_features import sleep_timer_manager

        st = sleep_timer_manager.get_status(chat_id)
        if st:
            sleep_payload = {
                "mode": st["mode"],
                "remainingSeconds": st.get("remaining_seconds"),
                "remainingSongs": st.get("remaining_songs"),
            }
    except Exception:
        sleep_payload = None

    listeners_count = 0
    try:
        from LakshmanMusic.utils.vc_listeners import get_vc_listener_count

        listeners_count = get_vc_listener_count(chat_id)
    except Exception:
        listeners_count = 0

    if not playing:
        payload = {
            "chatId": str(chat_id),
            "groupTitle": meta["groupTitle"],
            "isPlaying": False,
            "progress": 0,
            "duration": 0,
            "speed": 1,
            "fxMode": "normal",
            "sleepTimer": None,
            "autoplay": autoplay_enabled,
            "repeatMode": repeat_mode,
            "videoMode": False,
            "listenersCount": 0,
            "currentTrack": None,
            "queue": [],
            "adminIds": meta["adminIds"],
        }
    else:
        head = playing[0]
        is_play = await is_music_playing(chat_id)
        head_vid = str(head.get("vidid", ""))
        head_streamtype = str(head.get("streamtype", "audio"))
        head_uid_raw = head.get("user_id")
        try:
            head_uid = int(head_uid_raw) if head_uid_raw else None
        except (TypeError, ValueError):
            head_uid = None
        current_track = {
            "vidid": head_vid,
            "title": str(head.get("title", "Unknown Track")).title(),
            "artist": f"Requested by {head.get('by', 'Member')}",
            "duration": int(head.get("seconds") or 0),
            "coverUrl": head.get("thumb")
            or f"https://i.ytimg.com/vi/{head_vid}/hqdefault.jpg",
            "requestedBy": str(head.get("by", "Member")),
            "requestedByUserId": head_uid,
            "streamType": head_streamtype,
        }
        queue_items = [
            {
                "vidid": str(item.get("vidid", "")),
                "title": str(item.get("title", "Queued Track")).title(),
                "artist": f"Requested by {item.get('by', 'Member')}",
                "duration": int(item.get("seconds") or 0),
                "coverUrl": item.get("thumb")
                or f"https://i.ytimg.com/vi/{item.get('vidid', '')}/hqdefault.jpg",
                "requestedBy": str(item.get("by", "Member")),
                "requestedByUserId": int(item["user_id"])
                if str(item.get("user_id") or "").isdigit()
                else None,
                "streamType": str(item.get("streamtype", "audio")),
                "downloading": str(item.get("file") or "").startswith("vid_"),
            }
            for item in playing[1:]
        ]
        payload = {
            "chatId": str(chat_id),
            "groupTitle": meta["groupTitle"],
            "isPlaying": bool(is_play),
            "progress": int(head.get("played") or 0),
            "duration": int(head.get("seconds") or 0),
            "speed": float(head.get("speed") or 1.0),
            "fxMode": str(head.get("fx_mode") or "normal"),
            "sleepTimer": sleep_payload,
            "autoplay": autoplay_enabled,
            "repeatMode": repeat_mode,
            "videoMode": head_streamtype == "video",
            "listenersCount": listeners_count,
            "currentTrack": current_track,
            "queue": queue_items,
            "adminIds": meta["adminIds"],
        }

    try:
        client = _get_http_client(timeout=5.0)
        resp = await client.post(
            f"{server_url}/api/bot/vc-state",
            json=payload,
            headers=_headers(),
        )
        if 200 <= int(getattr(resp, "status_code", 200)) < 300:
            _LAST_HEARTBEAT_AT[chat_id] = time.monotonic()
        else:
            now_w = time.monotonic()
            if (now_w - _LAST_SYNC_WARN_AT) >= 60.0:
                _LAST_SYNC_WARN_AT = now_w
                logging.warning(
                    "MiniApp VC state sync returned HTTP %s from %s/api/bot/vc-state (check BOT_BRIDGE_SECRET / MINI_APP_SERVER_URL)",
                    getattr(resp, "status_code", "?"),
                    server_url,
                )
    except Exception as exc:
        now_w = time.monotonic()
        if (now_w - _LAST_SYNC_WARN_AT) >= 60.0:
            _LAST_SYNC_WARN_AT = now_w
            logging.warning(
                "MiniApp VC state sync failed (%s/api/bot/vc-state): %s",
                server_url,
                exc,
            )


async def _resolve_playable_source(
    entry: Dict[str, Any],
    *,
    prefer_original: bool = False,
) -> Optional[str]:
    """Return a real local file path or HTTP stream URL for seek/replay/speed (never raw vid_... token).

    When `prefer_original=True` (required for speed changes and replay), skips any previously
    generated `speed_path` so re-encoding always starts from the clean 1.0x source.
    """
    if not prefer_original:
        speed_path = str(entry.get("speed_path") or "").strip()
        if speed_path and (speed_path.startswith(("http://", "https://")) or os.path.isfile(speed_path)):
            return speed_path

    raw_file = str(entry.get("file") or "").strip()
    if raw_file:
        if raw_file.startswith(("http://", "https://")) or os.path.isfile(raw_file):
            return raw_file

    cached_url = str(entry.get("stream_url") or "").strip()
    if cached_url.startswith(("http://", "https://")):
        return cached_url

    vidid = str(entry.get("vidid") or "").strip()
    is_video = str(entry.get("streamtype") or "audio") == "video"

    if raw_file.startswith("index_") and vidid:
        return vidid
    if raw_file.startswith("live_") and vidid:
        try:
            n, link = await YouTube.video(vidid, True)
            if n and link:
                entry["stream_url"] = link
                return link
        except Exception:
            return None

    if vidid and vidid not in ("telegram", "soundcloud", "index_url"):
        try:
            exp_dur = int(entry.get("seconds") or 0)
            if exp_dur > 0:
                exp_dur += 3
            else:
                try:
                    from LakshmanMusic.utils.formatters import time_to_seconds as _tts

                    exp_dur = int(_tts(entry.get("dur")) or 0)
                except Exception:
                    exp_dur = 0
            fp, direct = await YouTube.download(
                vidid,
                None,
                videoid=True,
                video=is_video,
                expected_duration_sec=exp_dur,
                expected_title=str(entry.get("title") or "").strip(),
            )
            if fp:
                if direct:
                    entry["file"] = fp
                else:
                    entry["stream_url"] = fp
                return fp
        except Exception:
            return None
    return None


async def _prepare_and_skip_head(
    chat_id: int,
    head: Dict[str, Any],
    Lakshman: Any,
    target_chat_id: int,
) -> bool:
    queued = str(head.get("file") or "")
    title = str(head.get("title") or "Track").title()
    videoid = str(head.get("vidid") or "")
    streamtype = str(head.get("streamtype") or "audio")
    status = True if streamtype == "video" else None

    head["played"] = 0
    exis = head.get("old_dur")
    if exis:
        head["dur"] = exis
        head["seconds"] = head.get("old_second", head.get("seconds", 0))
        head["speed_path"] = None
        head["speed"] = 1.0

    _ = await _get_strings(chat_id)
    if "live_" in queued:
        n, link = await YouTube.video(videoid, True)
        if n == 0:
            await _send_text_safe(target_chat_id, _["admin_7"].format(_safe_html(title)))
            return False
        await Lakshman.skip_stream(chat_id, link, video=status)
    elif "vid_" in queued:
        from LakshmanMusic.utils.loading_bar import render_loading_bar

        loading = await _send_text_safe(
            target_chat_id,
            render_loading_bar(
                30,
                "Downloading next track…",
                title=str(head.get("title") or ""),
                mode="video" if status else "queue",
            ),
        )
        try:
            exp_dur = int(head.get("seconds") or 0)
            if exp_dur > 0:
                exp_dur += 3
            else:
                try:
                    from LakshmanMusic.utils.formatters import time_to_seconds as _tts

                    exp_dur = int(_tts(head.get("dur")) or 0)
                except Exception:
                    exp_dur = 0
            fp, _direct = await YouTube.download(
                videoid,
                loading,
                videoid=True,
                video=status,
                expected_duration_sec=exp_dur,
                expected_title=str(head.get("title") or "").strip(),
            )
            if not fp:
                raise RuntimeError("Download returned empty path")
            head["file"] = fp
            await Lakshman.skip_stream(chat_id, fp, video=status)
            await _delete_message_safe(loading)
        except Exception:
            if loading:
                try:
                    await loading.edit_text(_["call_6"])
                except Exception:
                    pass
            return False
    elif "index_" in queued:
        await Lakshman.skip_stream(chat_id, videoid, video=status)
    else:
        await Lakshman.skip_stream(chat_id, queued, video=status)

    await add_active_chat(chat_id)
    await music_on(chat_id)
    await _send_now_playing_card(chat_id, head)
    return True


def _resolve_queue_index(
    check: List[Dict[str, Any]],
    raw_index: Any,
    expected_vidid: Optional[str] = None,
) -> int:
    """Resolve 0-based Mini App queue index into 1-based db[chat_id] index.

    Safely handles index == 0 (never using `raw_index or -1`) and falls back to
    matching `expected_vidid` if the queue shifted concurrently.
    """
    idx = -1
    if raw_index is not None and not isinstance(raw_index, bool):
        try:
            parsed = int(raw_index)
            if parsed >= 0:
                idx = parsed + 1
        except (TypeError, ValueError):
            idx = -1

    exp_vid = str(expected_vidid or "").strip()
    if 1 <= idx < len(check):
        if not exp_vid or str(check[idx].get("vidid") or "").strip() == exp_vid:
            return idx

    if exp_vid:
        for i in range(1, len(check)):
            if str(check[i].get("vidid") or "").strip() == exp_vid:
                return i

    return idx if 1 <= idx < len(check) else -1


def _apply_queue_reorder(
    check: List[Dict[str, Any]],
    raw_from: Any,
    raw_to: Any,
) -> Optional[tuple]:
    """Reorder upcoming queue items inside db[chat_id] using 0-based Mini App indices.

    Index 0 in db[chat_id] is the currently playing track and is never moved.
    Returns (moved_item, from_db_idx, to_db_idx) on success, else None.
    """
    if raw_from is None or raw_to is None:
        return None
    if isinstance(raw_from, bool) or isinstance(raw_to, bool):
        return None
    try:
        from_idx = int(raw_from) + 1
        to_idx = int(raw_to) + 1
    except (TypeError, ValueError):
        return None

    if not (1 <= from_idx < len(check) and 1 <= to_idx < len(check)):
        return None
    if from_idx == to_idx:
        return None

    moved = check.pop(from_idx)
    check.insert(to_idx, moved)
    return (moved, from_idx, to_idx)


async def _run_remote_command(cmd: Dict[str, Any]) -> None:
    from LakshmanMusic.core.call import Lakshman
    from LakshmanMusic.utils.inline import close_markup
    from LakshmanMusic.utils.stream.autoclear import auto_clean
    from LakshmanMusic.utils.stream.queue import put_queue

    chat_id_raw = cmd.get("chatId")
    if not chat_id_raw:
        return
    chat_id = int(chat_id_raw)
    action = str(cmd.get("action") or "")
    payload = cmd.get("payload") or {}
    issued_by = str(cmd.get("issuedBy") or "ɢʀᴏᴜᴘ ᴀᴅᴍɪɴ")
    try:
        issued_by_uid = int(cmd.get("issuedByUserId") or 0)
    except (TypeError, ValueError):
        issued_by_uid = 0
    actor_label = f"{_safe_html(issued_by)} (ᴍɪɴɪ ᴀᴘᴘ)"

    check = db.get(chat_id)
    if not check and action not in (
        "play",
        "play_next",
        "enqueue",
        "enqueue_playlist",
        "stop",
        "autoplay",
        "repeat",
        "loop",
    ):
        return

    target_chat_id = int((check[0].get("chat_id") if check else None) or chat_id)
    _ = await _get_strings(chat_id)

    try:
        if action == "autoplay":
            enabled = bool(payload.get("enabled", True))
            await set_autoplay(chat_id, enabled)
            await _refresh_mystic_markup(chat_id)
            if enabled:
                from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

                schedule_next_preload(chat_id)

        elif action == "repeat":
            mode = str(payload.get("mode") or "off")
            await set_repeat_mode(chat_id, mode)
            if mode == "off":
                await set_loop(chat_id, 0)

        elif action == "loop":
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

            lp = max(0, min(10, int(payload.get("loop") or 0)))
            await set_loop(chat_id, lp)
            if lp > 0:
                sent = await _send_text_safe(
                    target_chat_id,
                    _["admin_18"].format(lp, actor_label),
                    reply_markup=close_markup(_),
                )
            else:
                sent = await _send_text_safe(
                    target_chat_id,
                    _["admin_19"].format(actor_label),
                    reply_markup=close_markup(_),
                )
            schedule_ephemeral_delete(sent)

        elif action == "pause":
            if await is_music_playing(chat_id):
                from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

                await music_off(chat_id)
                await Lakshman.pause_stream(chat_id)
                sent = await _send_text_safe(
                    target_chat_id,
                    _["admin_2"].format(actor_label),
                    reply_markup=close_markup(_),
                )
                schedule_ephemeral_delete(sent)
                await ensure_now_playing_controls(chat_id, force_repost=True)

        elif action == "resume":
            if not await is_music_playing(chat_id):
                from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

                await music_on(chat_id)
                await Lakshman.resume_stream(chat_id)
                sent = await _send_text_safe(
                    target_chat_id,
                    _["admin_4"].format(actor_label),
                    reply_markup=close_markup(_),
                )
                schedule_ephemeral_delete(sent)
                await ensure_now_playing_controls(chat_id, force_repost=True)

        elif action == "stop":
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

            clear_preloaded_autoplay(chat_id)
            await set_autoplay(chat_id, False)
            await set_loop(chat_id, 0)
            await Lakshman.stop_stream(chat_id)
            await Lakshman.stop_stream_force(chat_id)
            sent = await _send_text_safe(
                target_chat_id,
                _["admin_5"].format(actor_label),
                reply_markup=close_markup(_),
            )
            schedule_ephemeral_delete(sent)

        elif action == "replay":
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

            head = check[0]
            await _delete_entry_mystic(chat_id, head)
            queued = await _resolve_playable_source(head, prefer_original=True)
            if not queued:
                return
            status = True if str(head.get("streamtype")) == "video" else None
            head["played"] = 0
            exis = head.get("old_dur")
            if exis:
                head["dur"] = exis
                head["seconds"] = head.get("old_second", head.get("seconds", 0))
                head["speed_path"] = None
                head["speed"] = 1.0
            await Lakshman.skip_stream(chat_id, queued, video=status)
            await add_active_chat(chat_id)
            await music_on(chat_id)
            sent = await _send_text_safe(
                target_chat_id,
                f"➻ sᴛʀᴇᴀᴍ ʀᴇ-ᴘʟᴀʏᴇᴅ 🎄\n│ \n└ʙʏ : {actor_label} 🥀",
                reply_markup=close_markup(_),
            )
            schedule_ephemeral_delete(sent)
            await _send_now_playing_card(chat_id, head)

        elif action == "skip":
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete

            head = check[0]
            await _delete_entry_mystic(chat_id, head)
            popped = check.pop(0) if check else None
            repeat_mode = await get_repeat_mode(chat_id)
            if popped:
                record_played_track(chat_id, popped.get("vidid"), popped.get("title"))
                if repeat_mode == "all":
                    cloned = dict(popped)
                    cloned["played"] = 0
                    cloned["mystic"] = None
                    check.append(cloned)
                else:
                    await auto_clean(popped)

            if not check and popped and await get_autoplay(chat_id):
                from LakshmanMusic.utils.autoplay_prefetch import resolve_or_consume_autoplay

                if await resolve_or_consume_autoplay(chat_id, popped, target_chat_id):
                    check = db.get(chat_id)

            if not check:
                group_meta = await _fetch_group_meta(chat_id)
                await Lakshman.stop_stream(chat_id)
                sent = await _send_text_safe(
                    target_chat_id,
                    _["admin_6"].format(
                        actor_label, _safe_html(group_meta["groupTitle"])
                    ),
                    reply_markup=close_markup(_),
                )
                schedule_ephemeral_delete(sent)
            else:
                sent = await _send_text_safe(
                    target_chat_id,
                    f"➻ sᴛʀᴇᴀᴍ sᴋɪᴩᴩᴇᴅ 🎄\n│ \n└ʙʏ : {actor_label} 🥀",
                    reply_markup=close_markup(_),
                )
                schedule_ephemeral_delete(sent)
                await _prepare_and_skip_head(chat_id, check[0], Lakshman, target_chat_id)

        elif action == "seek":
            head = check[0]
            dur_sec = int(head.get("seconds") or 0)
            if dur_sec <= 0:
                return
            to_seek = max(0, min(int(payload.get("seconds") or 0), max(0, dur_sec - 2)))
            file_path = await _resolve_playable_source(head)
            if not file_path:
                logging.warning("MiniApp seek skipped: no playable media source for chat %s", chat_id)
                return
            streamtype = str(head.get("streamtype") or "audio")
            t0 = asyncio.get_running_loop().time()
            try:
                await Lakshman.seek_stream(
                    chat_id,
                    file_path,
                    seconds_to_min(to_seek),
                    seconds_to_min(dur_sec),
                    streamtype,
                )
            except Exception as seek_exc:
                logging.warning("MiniApp seek failed cleanly for chat %s: %s", chat_id, seek_exc)
                return
            elapsed = min(2, int(round(asyncio.get_running_loop().time() - t0)))
            final_pos = max(0, min(max(0, dur_sec - 1), to_seek + elapsed))
            if db.get(chat_id):
                db[chat_id][0]["played"] = final_pos
            await _refresh_mystic_markup(chat_id)

        elif action == "speed":
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
            from LakshmanMusic.utils.speed_utils import format_speed_label, normalize_speed_value

            spd_val = normalize_speed_value(payload.get("speed", 1.0))
            spd_label = format_speed_label(spd_val)
            file_path = await _resolve_playable_source(check[0], prefer_original=True)
            if not file_path:
                return
            await Lakshman.speedup_stream(chat_id, file_path, spd_val, check)
            await ensure_now_playing_controls(chat_id)
            sent = await _send_text_safe(
                target_chat_id,
                _["admin_34"].format(spd_label, actor_label),
                reply_markup=close_markup(_),
            )
            schedule_ephemeral_delete(sent)

        elif action == "set_fx":
            from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
            from LakshmanMusic.utils.vc_features import AUDIO_FX_MODES, normalize_fx_mode

            target_fx = normalize_fx_mode(payload.get("fxMode") or payload.get("fx") or "normal")
            if not target_fx:
                return
            file_path = await _resolve_playable_source(check[0], prefer_original=True)
            if not file_path:
                return
            await Lakshman.apply_audio_fx(chat_id, file_path, target_fx, check)
            await ensure_now_playing_controls(chat_id)
            meta = AUDIO_FX_MODES[target_fx]
            sent = await _send_text_safe(
                target_chat_id,
                f"🎛 <b>{meta['emoji']} {meta['label']}</b> ᴀᴄᴛɪᴠᴀᴛᴇᴅ\n<b>‣ Bʏ :</b> {actor_label}",
                reply_markup=close_markup(_),
            )
            schedule_ephemeral_delete(sent)

        elif action == "set_sleep":
            from LakshmanMusic.plugins.admins.sleep import _activate_sleep_timer
            from LakshmanMusic.utils.vc_features import parse_sleep_spec

            raw_spec = str(payload.get("spec") or "off").strip()
            parsed = parse_sleep_spec(raw_spec)
            if not parsed:
                return
            notice_text = _activate_sleep_timer(
                chat_id,
                target_chat_id,
                parsed[0],
                parsed[1],
                actor_label,
            )
            await _send_text_safe(
                target_chat_id,
                notice_text,
                reply_markup=close_markup(_),
            )

        elif action == "shuffle":
            if len(check) > 2:
                head = check.pop(0)
                random.shuffle(check)
                check.insert(0, head)
                await _send_text_safe(
                    target_chat_id,
                    _["admin_16"].format(actor_label),
                    reply_markup=close_markup(_),
                )

        elif action == "remove_queue":
            idx = _resolve_queue_index(check, payload.get("index"), payload.get("vidid"))
            if 1 <= idx < len(check):
                removed = check.pop(idx)
                await auto_clean(removed)
                await _send_text_safe(
                    target_chat_id,
                    (
                        f"🗑 <b>Rᴇᴍᴏᴠᴇᴅ ғʀᴏᴍ Qᴜᴇᴜᴇ :</b> {_safe_html(str(removed.get('title', 'Track'))[:35])}\n"
                        f"<b>‣ Bʏ :</b> {actor_label}"
                    ),
                    reply_markup=close_markup(_),
                )

        elif action == "reorder_queue":
            _apply_queue_reorder(check, payload.get("fromIndex"), payload.get("toIndex"))

        elif action == "jump_queue":
            idx = _resolve_queue_index(check, payload.get("index"), payload.get("vidid"))
            if 1 <= idx < len(check):
                target = check.pop(idx)
                old = check.pop(0)
                await _delete_entry_mystic(chat_id, old)
                record_played_track(chat_id, old.get("vidid"), old.get("title"))
                await auto_clean(old)
                check.insert(0, target)
                await _prepare_and_skip_head(chat_id, check[0], Lakshman, target_chat_id)

        elif action == "enqueue_playlist":
            from LakshmanMusic.utils.database import get_mplay_status
            from LakshmanMusic.utils.mplay_guard import format_mplay_disabled_notice
            from LakshmanMusic.utils.playlists_sync import enqueue_playlist_tracks_to_vc

            mplay_status = await get_mplay_status(chat_id)
            if not mplay_status.get("enabled", True):
                await _send_text_safe(
                    target_chat_id,
                    format_mplay_disabled_notice(mplay_status),
                    reply_markup=close_markup(_),
                )
                return

            pl_tracks = payload.get("tracks") or []
            pl_name = str(payload.get("playlistName") or "Shared Playlist")
            if not isinstance(pl_tracks, list) or not pl_tracks:
                return
            status_msg = await _send_text_safe(
                target_chat_id,
                f"⏳ <b>Qᴜᴇᴜᴇɪɴɢ {len(pl_tracks)} ᴛʀᴀᴄᴋs ғʀᴏᴍ {_safe_html(pl_name[:36])} (Mɪɴɪ Aᴘᴘ)...</b>",
            )
            await enqueue_playlist_tracks_to_vc(
                chat_id=chat_id,
                original_chat_id=target_chat_id,
                tracks=pl_tracks,
                playlist_name=pl_name,
                requester_name=issued_by,
                requester_id=issued_by_uid,
                video=False,
                status_msg=status_msg,
            )

        elif action in ("enqueue", "play", "play_next"):
            from LakshmanMusic.utils.database import get_mplay_status
            from LakshmanMusic.utils.mplay_guard import format_mplay_disabled_notice

            mplay_status = await get_mplay_status(chat_id)
            if not mplay_status.get("enabled", True):
                await _send_text_safe(
                    target_chat_id,
                    format_mplay_disabled_notice(mplay_status),
                    reply_markup=close_markup(_),
                )
                return

            track = payload.get("track") or {}
            vidid = _extract_yt_vidid(track.get("vidid"))
            title = str(track.get("title") or "Requested Track").strip()
            artist = str(track.get("artist") or "").strip()
            thumb_url = str(track.get("coverUrl") or "").strip() or None
            is_video = str(track.get("streamType") or "audio") == "video"
            dur_sec = int(track.get("duration") or 0)

            if not vidid or not _YT_ID_RE.match(vidid):
                clean_artist = (
                    artist
                    if artist
                    and not artist.lower().startswith(("requested by", "youtube", "unknown"))
                    else ""
                )
                search_query = f"{title} {clean_artist}".strip() if clean_artist else title
                try:
                    details, resolved_id = await YouTube.track(search_query)
                    if details and details.get("vidid"):
                        vidid = str(details["vidid"])
                        title = str(details.get("title") or title)
                        if not thumb_url:
                            thumb_url = details.get("thumb")
                except Exception:
                    pass

            if not vidid:
                from LakshmanMusic.utils.inline import failed_fetch_markup

                await _send_text_safe(
                    target_chat_id,
                    _["play_14"],
                    reply_markup=InlineKeyboardMarkup(failed_fetch_markup(_, chat_id)),
                )
                return

            # Instant Queue Visibility: when VC is already active and the user queues
            # a track (enqueue / play_next) from Mini App, insert it into db[chat_id]
            # immediately in pre-downloaded ("vid_<id>") state — matching /play in
            # Telegram groups — instead of blocking 5-15s on YouTube.download() first.
            # schedule_next_preload() in finally: then downloads check[1] in background.
            if check and action in ("enqueue", "play_next"):
                from LakshmanMusic.utils.database import get_queuelimit, is_dplay_enabled
                from LakshmanMusic.utils.group_controls import (
                    check_queue_admission,
                    format_duplicate_blocked_notice,
                    format_queuelimit_notice,
                    schedule_ephemeral_delete,
                )

                queuelimit = await get_queuelimit(chat_id)
                dplay_enabled = await is_dplay_enabled(chat_id)
                denial = check_queue_admission(
                    check,
                    user_id=issued_by_uid,
                    user_name=issued_by,
                    vidid=vidid,
                    title=title,
                    queuelimit=queuelimit,
                    dplay_enabled=dplay_enabled,
                )
                if denial is not None:
                    if denial["reason"] == "duplicate":
                        existing = denial["existing"]
                        notice = format_duplicate_blocked_notice(
                            existing.get("title") or title,
                            int(existing.get("position") or 0),
                            is_playing=bool(existing.get("is_playing")),
                        )
                    else:
                        notice = format_queuelimit_notice(
                            int(denial["limit"]),
                            int(denial["current"]),
                            actor_mention=actor_label,
                        )
                    sent = await _send_text_safe(
                        target_chat_id,
                        notice,
                        reply_markup=close_markup(_),
                    )
                    schedule_ephemeral_delete(sent)
                    return

                if dur_sec <= 0:
                    dur_sec = 180
                dur_min = seconds_to_min(dur_sec)
                stream_kind = "video" if is_video else "audio"
                record_played_track(chat_id, vidid, title)
                await put_queue(
                    chat_id,
                    target_chat_id,
                    f"vid_{vidid}",
                    title,
                    dur_min,
                    issued_by,
                    vidid,
                    issued_by_uid,
                    stream_kind,
                )
                if action == "play_next":
                    if len(db[chat_id]) > 2:
                        item = db[chat_id].pop(-1)
                        item["thumb"] = thumb_url
                        db[chat_id].insert(1, item)
                    elif db.get(chat_id):
                        db[chat_id][-1]["thumb"] = thumb_url
                    position = 1
                else:
                    if db.get(chat_id):
                        db[chat_id][-1]["thumb"] = thumb_url
                    position = max(1, len(db[chat_id]) - 1)
                await sync_chat_state(chat_id)
                await _send_queued_card(
                    chat_id,
                    target_chat_id,
                    position,
                    title,
                    dur_min,
                    issued_by,
                    status_msg=None,
                    play_next=(action == "play_next"),
                    is_video=is_video,
                )
                return

            from LakshmanMusic.utils.loading_bar import render_loading_bar

            status_msg = await _send_text_safe(
                target_chat_id,
                render_loading_bar(
                    35,
                    "Fetching from Mini App…",
                    title=title,
                    mode="video" if is_video else "audio",
                ),
            )

            fp, direct = await YouTube.download(
                vidid,
                status_msg,
                videoid=True,
                video=is_video,
                expected_duration_sec=(dur_sec if dur_sec > 0 and dur_sec != 180 else 0),
                expected_title=title,
            )
            if not fp:
                from LakshmanMusic.utils.inline import failed_fetch_markup

                fail_markup = InlineKeyboardMarkup(failed_fetch_markup(_, chat_id))
                if status_msg is not None:
                    try:
                        await status_msg.edit_text(_["play_14"], reply_markup=fail_markup)
                    except Exception:
                        await _send_text_safe(target_chat_id, _["play_14"], reply_markup=fail_markup)
                else:
                    await _send_text_safe(target_chat_id, _["play_14"], reply_markup=fail_markup)
                return

            if fp and os.path.isfile(fp) and (dur_sec <= 0 or dur_sec == 180):
                try:
                    probed = await asyncio.get_running_loop().run_in_executor(
                        None, check_duration, fp
                    )
                    if probed and int(probed) > 5:
                        dur_sec = int(probed)
                except Exception:
                    pass

            if dur_sec <= 0:
                dur_sec = 180
            dur_min = seconds_to_min(dur_sec)
            record_played_track(chat_id, vidid, title)
            stored_file = fp if direct else f"vid_{vidid}"
            stream_kind = "video" if is_video else "audio"

            if not check:
                from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

                clear_preloaded_autoplay(chat_id)
                await set_autoplay(chat_id, False)
                db[chat_id] = []
                try:
                    await Lakshman.join_call(
                        chat_id,
                        target_chat_id,
                        fp,
                        video=is_video,
                        image=thumb_url,
                    )
                except Exception as exc:
                    err_text = str(exc) if type(exc).__name__ == "AssistantErr" else _["call_10"]
                    if status_msg is not None:
                        try:
                            await status_msg.edit_text(err_text, reply_markup=close_markup(_))
                        except Exception:
                            await _send_text_safe(target_chat_id, err_text, reply_markup=close_markup(_))
                    else:
                        await _send_text_safe(target_chat_id, err_text, reply_markup=close_markup(_))
                    return

                await put_queue(
                    chat_id,
                    target_chat_id,
                    stored_file,
                    title,
                    dur_min,
                    issued_by,
                    vidid,
                    issued_by_uid,
                    stream_kind,
                )
                if db.get(chat_id):
                    db[chat_id][0]["thumb"] = thumb_url
                    if not direct:
                        db[chat_id][0]["stream_url"] = fp
                    await _send_now_playing_card(chat_id, db[chat_id][0], status_msg=status_msg)

            elif action == "play":
                from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

                clear_preloaded_autoplay(chat_id)
                await Lakshman.skip_stream(chat_id, fp, video=is_video, image=thumb_url)
                old = check.pop(0) if check else None
                if old:
                    await _delete_entry_mystic(chat_id, old)
                    record_played_track(chat_id, old.get("vidid"), old.get("title"))
                    await auto_clean(old, keep_file=fp)
                await add_active_chat(chat_id)
                await music_on(chat_id)
                if is_video:
                    await add_active_video_chat(chat_id)
                else:
                    await remove_active_video_chat(chat_id)
                await put_queue(
                    chat_id,
                    target_chat_id,
                    stored_file,
                    title,
                    dur_min,
                    issued_by,
                    vidid,
                    issued_by_uid,
                    stream_kind,
                    forceplay=True,
                )
                if db.get(chat_id):
                    db[chat_id][0]["thumb"] = thumb_url
                    if not direct:
                        db[chat_id][0]["stream_url"] = fp
                    await _send_now_playing_card(chat_id, db[chat_id][0], status_msg=status_msg)

            elif action == "play_next":
                await put_queue(
                    chat_id,
                    target_chat_id,
                    stored_file,
                    title,
                    dur_min,
                    issued_by,
                    vidid,
                    issued_by_uid,
                    stream_kind,
                )
                if len(db[chat_id]) > 2:
                    item = db[chat_id].pop(-1)
                    item["thumb"] = thumb_url
                    if not direct:
                        item["stream_url"] = fp
                    db[chat_id].insert(1, item)
                elif db.get(chat_id):
                    db[chat_id][-1]["thumb"] = thumb_url
                    if not direct:
                        db[chat_id][-1]["stream_url"] = fp
                await _send_queued_card(
                    chat_id,
                    target_chat_id,
                    1,
                    title,
                    dur_min,
                    issued_by,
                    status_msg=status_msg,
                    play_next=True,
                    is_video=is_video,
                )

            else:
                await put_queue(
                    chat_id,
                    target_chat_id,
                    stored_file,
                    title,
                    dur_min,
                    issued_by,
                    vidid,
                    issued_by_uid,
                    stream_kind,
                )
                if db.get(chat_id):
                    db[chat_id][-1]["thumb"] = thumb_url
                    if not direct:
                        db[chat_id][-1]["stream_url"] = fp
                position = max(1, len(db[chat_id]) - 1)
                await _send_queued_card(
                    chat_id,
                    target_chat_id,
                    position,
                    title,
                    dur_min,
                    issued_by,
                    status_msg=status_msg,
                    play_next=False,
                    is_video=is_video,
                )
    except Exception as exc:
        logging.warning("MiniApp VC command '%s' failed for %s: %s", action, chat_id, exc)
    finally:
        await sync_chat_state(chat_id)
        if db.get(chat_id):
            from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

            schedule_next_preload(chat_id)


async def _execute_remote_command(cmd: Dict[str, Any]) -> None:
    chat_id_raw = cmd.get("chatId")
    if not chat_id_raw:
        return
    chat_id = int(chat_id_raw)
    async with _get_chat_lock(chat_id):
        await _run_remote_command(cmd)


_DEAD_CALL_EXC_NAMES = {
    "NoActiveGroupCall",
    "GroupCallNotFound",
    "NotInCallError",
    "ConnectionNotFound",
}
_MISSING_CALL_STRIKES: Dict[int, int] = {}
_WATCHDOG_STARTED = False


async def _check_chat_call_alive(assistant: Any, chat_id: int) -> Optional[bool]:
    """Return False if VC is definitively closed/disconnected, True if alive, None if uncertain."""
    calls_map = getattr(assistant, "calls", None)
    if isinstance(calls_map, dict) and chat_id not in calls_map:
        try:
            await assistant.get_participants(chat_id)
            return True
        except Exception as exc:
            if type(exc).__name__ in _DEAD_CALL_EXC_NAMES:
                return False
            return False

    try:
        await assistant.get_participants(chat_id)
        return True
    except Exception as exc:
        if type(exc).__name__ in _DEAD_CALL_EXC_NAMES:
            return False
        # Transient Telegram RPC/network error: do not kill active call on uncertainty
        return None


async def vc_liveness_watchdog() -> None:
    global _WATCHDOG_STARTED
    if _WATCHDOG_STARTED:
        return
    _WATCHDOG_STARTED = True

    from LakshmanMusic.core.call import Lakshman
    from LakshmanMusic.utils.database import get_active_chats, group_assistant

    while True:
        await asyncio.sleep(5.0)
        try:
            active_chats = list(await get_active_chats())
        except Exception:
            continue

        active_set = set(active_chats)
        for stale_cid in list(_MISSING_CALL_STRIKES.keys()):
            if stale_cid not in active_set:
                _MISSING_CALL_STRIKES.pop(stale_cid, None)

        from LakshmanMusic.core.call import _is_stream_transition_active
        from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

        try:
            from LakshmanMusic.utils.download_manager import has_active_chat_downloads
        except Exception:
            has_active_chat_downloads = lambda _cid: False

        for chat_id in active_chats:
            playing = db.get(chat_id)
            busy_or_transitioning = (
                _get_chat_lock(chat_id).locked()
                or get_chat_stream_lock(chat_id).locked()
                or has_active_chat_downloads(chat_id)
                or _is_stream_transition_active(chat_id)
            )
            if busy_or_transitioning:
                # Even while downloading a queued song/video or transitioning streams,
                # keep the Mini App 10s heartbeat alive so vcStore's 25s stale sweeper
                # NEVER wipes the live VC session during a long download!
                if playing and (time.monotonic() - _LAST_HEARTBEAT_AT.get(chat_id, 0.0)) >= 10.0:
                    try:
                        await sync_chat_state(chat_id)
                    except Exception:
                        pass
                continue
            if not playing:
                # Active chat with empty db: clean and sync stopped state
                await Lakshman.stop_stream(chat_id)
                continue
            # Give newly started streams a 4-second grace period before probing
            if int(playing[0].get("played") or 0) < 4 and await is_music_playing(chat_id):
                if (time.monotonic() - _LAST_HEARTBEAT_AT.get(chat_id, 0.0)) >= 10.0:
                    try:
                        await sync_chat_state(chat_id)
                    except Exception:
                        pass
                continue

            try:
                assistant = await group_assistant(Lakshman, chat_id)
                alive = await _check_chat_call_alive(assistant, chat_id)
            except Exception:
                alive = None

            if alive is True:
                _MISSING_CALL_STRIKES.pop(chat_id, None)
                if (time.monotonic() - _LAST_HEARTBEAT_AT.get(chat_id, 0.0)) >= 10.0:
                    try:
                        await sync_chat_state(chat_id)
                    except Exception:
                        pass
            elif alive is None:
                if (time.monotonic() - _LAST_HEARTBEAT_AT.get(chat_id, 0.0)) >= 12.0:
                    try:
                        await sync_chat_state(chat_id)
                    except Exception:
                        pass
            elif alive is False:
                strikes = _MISSING_CALL_STRIKES.get(chat_id, 0) + 1
                _MISSING_CALL_STRIKES[chat_id] = strikes
                if strikes >= 2:
                    _MISSING_CALL_STRIKES.pop(chat_id, None)
                    logging.info(
                        "VC liveness watchdog detected closed VC in chat %s; stopping & syncing Mini App.",
                        chat_id,
                    )
                    await Lakshman.stop_stream(chat_id)


async def miniapp_command_worker() -> None:
    asyncio.create_task(vc_liveness_watchdog())
    server_url = _normalize_bridge_server_url(getattr(config, "MINI_APP_SERVER_URL", ""))
    if not server_url:
        logging.info(
            "MiniApp command worker inactive: MINI_APP_SERVER_URL is not configured."
        )
        return
    client = _get_http_client(timeout=8.0)
    last_poll_warn = 0.0
    while True:
        try:
            resp = await client.get(
                f"{server_url}/api/bot/commands",
                headers=_headers(),
            )
            if resp.status_code == 200:
                commands = resp.json().get("commands", [])
                for cmd in commands:
                    asyncio.create_task(_execute_remote_command(cmd))
            elif resp.status_code >= 400:
                now_p = time.monotonic()
                if (now_p - last_poll_warn) >= 60.0:
                    last_poll_warn = now_p
                    logging.warning(
                        "MiniApp command poll returned HTTP %s from %s/api/bot/commands",
                        resp.status_code,
                        server_url,
                    )
        except Exception as exc:
            now_p = time.monotonic()
            if (now_p - last_poll_warn) >= 60.0:
                last_poll_warn = now_p
                logging.warning("MiniApp command poll error (%s): %s", server_url, exc)
        await asyncio.sleep(0.75)
