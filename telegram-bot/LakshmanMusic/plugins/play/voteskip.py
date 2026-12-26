"""
Community Vote-Skip System (`/voteskip`).
Allows normal group members (no admin rights required) to vote to skip the current track.
Threshold dynamically scales with active human VC listeners (`2` to `5`).
"""

from __future__ import annotations

import asyncio
import html

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from LakshmanMusic import YouTube, app
from LakshmanMusic.core.call import Lakshman, delete_old_message
from LakshmanMusic.misc import db
from LakshmanMusic.utils.admin_rights import check_user_vc_rights
from LakshmanMusic.utils.autoend_utils import (
    count_human_listeners,
    extract_assistant_user_id,
)
from LakshmanMusic.utils.bot_i18n import t as tr
from LakshmanMusic.utils.database import (
    get_autoplay,
    get_lang,
    group_assistant,
    is_active_chat,
    is_voteskip_enabled,
    record_played_track,
    set_loop,
    set_voteskip_enabled,
)
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline import close_markup, stream_markup
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.stream.autoclear import auto_clean
from LakshmanMusic.utils.thumbnails import get_thumb
from LakshmanMusic.utils.vc_features import render_vote_progress, voteskip_tracker
from config import BANNED_USERS
from strings import get_string

_VOTESKIP_IN_FLIGHT: set[int] = set()


def _track_key_from_head(head: dict) -> str:
    return f"{head.get('vidid') or ''}|{head.get('file') or ''}|{head.get('title') or ''}"


async def _get_vc_human_count(chat_id: int) -> int | None:
    try:
        assistant = await group_assistant(Lakshman, chat_id)
        participants = await assistant.get_participants(chat_id)
        assistant_uid = extract_assistant_user_id(assistant)
        return count_human_listeners(participants, assistant_uid)
    except Exception:
        return None


async def _send_card_safe(chat_id: int, photo, caption: str, reply_markup):
    try:
        from LakshmanMusic.utils.vc_listeners import (
            apply_listeners_line_to_caption,
            get_vc_listener_count,
        )

        cached_listeners = get_vc_listener_count(chat_id)
        if cached_listeners > 0:
            caption = apply_listeners_line_to_caption(caption, cached_listeners)
    except Exception:
        pass

    rich_supported = True
    try:
        from LakshmanMusic.utils.rich_ui import is_rich_supported, send_rich_music_card

        rich_supported = is_rich_supported()
        rich_msg = await send_rich_music_card(
            chat_id,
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
            return await app.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
            )
        except Exception:
            pass
    try:
        return await app.send_message(
            chat_id=chat_id,
            text=caption,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        return None


async def _perform_community_skip(chat_id: int, notify_chat_id: int) -> str:
    """Advance the VC queue after a vote-skip passes (supports autoplay & clean stop)."""
    from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

    async with get_chat_stream_lock(chat_id):
        return await _perform_community_skip_locked(chat_id, notify_chat_id)


async def _perform_community_skip_locked(chat_id: int, notify_chat_id: int) -> str:
    language = await get_lang(notify_chat_id)
    _ = get_string(language)

    await delete_old_message(chat_id)
    await set_loop(chat_id, 0)
    check = db.get(chat_id)
    if not check:
        await Lakshman.stop_stream(chat_id)
        return tr(language, "voteskip_passed", skipped="Track", now="Queue Ended")

    popped = check.pop(0)
    if popped:
        record_played_track(chat_id, popped.get("vidid"), popped.get("title"))
        try:
            await auto_clean(popped)
        except Exception:
            pass

    if not check and popped and await get_autoplay(chat_id):
        try:
            from LakshmanMusic.utils.autoplay_prefetch import resolve_or_consume_autoplay

            if await resolve_or_consume_autoplay(chat_id, popped, notify_chat_id):
                check = db.get(chat_id)
        except Exception:
            pass

    if not check:
        await Lakshman.stop_stream(chat_id)
        return tr(
            language,
            "voteskip_passed",
            skipped=html.escape(str(popped.get("title") or "Previous Track")[:42]),
            now="—",
        )

    head = check[0]
    queued = head["file"]
    title = str(head.get("title") or "Next Track").title()
    user = head.get("by", "Listener")
    streamtype = head.get("streamtype", "audio")
    videoid = head.get("vidid", "")
    status = True if str(streamtype) == "video" else None

    head["played"] = 0
    if head.get("old_dur"):
        head["dur"] = head["old_dur"]
        head["seconds"] = head.get("old_second", head.get("seconds", 0))
        head["speed_path"] = None
        head["speed"] = 1.0

    playable_source = queued
    image = None
    if "live_" in str(queued):
        n, link = await YouTube.video(videoid, True)
        if n == 0:
            await Lakshman.stop_stream(chat_id)
            return f"⚠️ {small_caps('failed to switch to next live stream.')}"
        playable_source = link
    elif "vid_" in str(queued):
        from LakshmanMusic.utils.formatters import time_to_seconds as _tts

        exp_dur = int(_tts(head.get("dur")) or 0) or (
            int(head.get("seconds") or 0) + 3 if int(head.get("seconds") or 0) > 0 else 0
        )
        fp, direct = await YouTube.download(
            videoid,
            None,
            videoid=True,
            video=status,
            expected_duration_sec=exp_dur,
            expected_title=str(head.get("title") or "").strip(),
        )
        playable_source = fp
        if fp and db.get(chat_id):
            if direct:
                db[chat_id][0]["file"] = fp
            else:
                db[chat_id][0]["stream_url"] = fp
    elif "index_" in str(queued):
        playable_source = videoid

    if videoid not in ("telegram", "soundcloud", "index_url", ""):
        try:
            image = await YouTube.thumbnail(videoid, True)
        except Exception:
            image = None

    await Lakshman.skip_stream(chat_id, playable_source, video=status, image=image)

    button = stream_markup(_, chat_id)
    cap = _["stream_1"].format(
        f"https://t.me/{app.username}?start=info_{videoid}" if videoid else get_safe_support_url(app.username),
        title[:23],
        head.get("dur", "0:00"),
        user,
    )
    try:
        img = (
            await get_thumb(videoid, title=title, duration=head.get("dur"), thumb_url=image)
            if videoid not in ("telegram", "soundcloud", "index_url", "")
            else config.STREAM_IMG_URL
        )
    except Exception:
        img = None

    run = await _send_card_safe(notify_chat_id, img, cap, InlineKeyboardMarkup(button))
    if db.get(chat_id):
        db[chat_id][0]["mystic"] = run
        db[chat_id][0]["markup"] = "stream"

    try:
        from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

        schedule_next_preload(chat_id)
    except Exception:
        pass

    return tr(
        language,
        "voteskip_passed",
        skipped=html.escape(str(popped.get("title") or "Previous Track")[:42]),
        now=html.escape(title[:42]),
    )


def _vote_markup(chat_id: int, voted: int, needed: int, lang: str = "en") -> InlineKeyboardMarkup:
    _ = get_string(lang)
    return InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=tr(lang, "voteskip_btn", voted=voted, needed=needed),
                    style="primary",
                    callback_data=f"voteskip_cast|{chat_id}",
                ),
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ]
        ]
    )


def _vote_card_text(track_title: str, voted: int, needed: int, lang: str = "en") -> str:
    bar = render_vote_progress(voted, needed)
    remaining = max(0, needed - voted)
    return tr(
        lang,
        "voteskip_card",
        track=html.escape(str(track_title or "Current Track")[:46]),
        bar=bar,
        voted=voted,
        needed=needed,
        rem=remaining,
    )


@app.on_message(
    filters.command(["voteskip", "vskip"]) & filters.group & ~BANNED_USERS
)
async def voteskip_command(client, message: Message):
    chat_id = message.chat.id
    lang = await get_lang(chat_id)

    if len(message.command) >= 2:
        arg = message.command[1].strip().lower()
        if arg in ("on", "enable", "yes", "1", "off", "disable", "no", "0"):
            is_allowed = False
            if message.sender_chat and message.sender_chat.id == chat_id:
                is_allowed = True
            elif message.from_user:
                is_allowed = await check_user_vc_rights(chat_id, message.from_user.id, allow_authusers=False)
            if not is_allowed:
                return await message.reply_text(f"🔒 {tr(lang, 'voteskip_admin_toggle')}")
            enable = arg in ("on", "enable", "yes", "1")
            await set_voteskip_enabled(chat_id, enable)
            return await message.reply_text(
                tr(lang, "voteskip_toggled_on" if enable else "voteskip_toggled_off")
            )

    if not await is_voteskip_enabled(chat_id):
        return await message.reply_text(tr(lang, "voteskip_disabled"))

    if not message.from_user:
        return await message.reply_text(
            f"⚠️ {small_caps('please send /voteskip from a regular user account (not anonymously).')}"
        )

    if not await is_active_chat(chat_id) or not db.get(chat_id):
        return await message.reply_text(tr(lang, "voteskip_no_track"))

    head = db[chat_id][0]
    track_key = _track_key_from_head(head)
    human_listeners = await _get_vc_human_count(chat_id)
    res = voteskip_tracker.cast_vote(
        chat_id,
        track_key,
        message.from_user.id,
        human_listeners=human_listeners,
    )

    if res.already_voted and not res.passed:
        from LakshmanMusic.utils.rich_ui import send_rich_receipt

        return await send_rich_receipt(
            message.chat.id,
            tr(lang, "voteskip_already", voted=res.voted, needed=res.needed),
            reply_markup=_vote_markup(chat_id, res.voted, res.needed, lang),
            fallback_client=app,
            reply_to_message_id=getattr(message, "id", None),
        )

    if res.passed:
        if chat_id in _VOTESKIP_IN_FLIGHT:
            return
        _VOTESKIP_IN_FLIGHT.add(chat_id)
        try:
            from LakshmanMusic.utils.rich_ui import send_rich_receipt

            summary = await _perform_community_skip(chat_id, message.chat.id)
            await send_rich_receipt(
                message.chat.id,
                summary,
                reply_markup=close_markup(get_string(lang)),
                fallback_client=app,
                reply_to_message_id=getattr(message, "id", None),
            )
        finally:
            _VOTESKIP_IN_FLIGHT.discard(chat_id)
        return

    from LakshmanMusic.utils.rich_ui import send_rich_receipt

    await send_rich_receipt(
        message.chat.id,
        _vote_card_text(head.get("title", "Current Track"), res.voted, res.needed, lang),
        reply_markup=_vote_markup(chat_id, res.voted, res.needed, lang),
        fallback_client=app,
        reply_to_message_id=getattr(message, "id", None),
    )


@app.on_callback_query(filters.regex(r"^voteskip_cast\|(-?\d+)$") & ~BANNED_USERS)
async def voteskip_callback(client, query: CallbackQuery):
    chat_id = int(query.matches[0].group(1))
    lang = await get_lang(chat_id)
    if not query.from_user:
        return await query.answer(small_caps("unable to verify voter."), show_alert=True)

    if not await is_voteskip_enabled(chat_id):
        return await query.answer(small_caps("vote-skip is disabled in this group."), show_alert=True)

    if not await is_active_chat(chat_id) or not db.get(chat_id):
        return await query.answer(small_caps("no active song in voice chat."), show_alert=True)

    head = db[chat_id][0]
    track_key = _track_key_from_head(head)
    human_listeners = await _get_vc_human_count(chat_id)
    res = voteskip_tracker.cast_vote(
        chat_id,
        track_key,
        query.from_user.id,
        human_listeners=human_listeners,
    )

    if res.already_voted and not res.passed:
        return await query.answer(
            small_caps("you already voted to skip this song!"),
            show_alert=True,
        )

    if res.passed:
        if chat_id in _VOTESKIP_IN_FLIGHT:
            return await query.answer(small_caps("skipping track..."))
        _VOTESKIP_IN_FLIGHT.add(chat_id)
        await query.answer(small_caps("vote-skip passed! skipping track..."))
        try:
            from LakshmanMusic.utils.rich_ui import edit_rich_receipt, send_rich_receipt

            notify_chat = query.message.chat.id if query.message else chat_id
            summary = await _perform_community_skip(chat_id, notify_chat)
            if query.message is not None:
                await edit_rich_receipt(
                    notify_chat,
                    query.message.id,
                    summary,
                    reply_markup=close_markup(get_string(lang)),
                    fallback_client=client,
                    replace_if_needed=True,
                )
            else:
                await send_rich_receipt(
                    notify_chat,
                    summary,
                    reply_markup=close_markup(get_string(lang)),
                    fallback_client=client,
                )
        finally:
            _VOTESKIP_IN_FLIGHT.discard(chat_id)
        return

    await query.answer(f"✅ {res.voted}/{res.needed}")
    try:
        from LakshmanMusic.utils.rich_ui import edit_rich_receipt

        if query.message is not None:
            await edit_rich_receipt(
                query.message.chat.id,
                query.message.id,
                _vote_card_text(head.get("title", "Current Track"), res.voted, res.needed, lang),
                reply_markup=_vote_markup(chat_id, res.voted, res.needed, lang),
                fallback_client=client,
                replace_if_needed=True,
            )
    except Exception:
        pass
