"""
1-Tap Mood Radio Plugin (`/radio [mood]`, alias `/moodradio`).

- Respects per-group `/mplay off` toggle.
- Picks fresh curated tracks for the chosen mood (`lofi`, `romantic`, `party`,
  `punjabi`, `sad`, `chill`, `workout`), turns Autoplay ON, streams Track #1
  using the standard quoted loading bar & Now Playing pipeline, and queues
  2 matching tracks in instant `vid_` pre-download state.
"""

from __future__ import annotations

import asyncio

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import YouTube, app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import (
    get_mplay_status,
    get_queuelimit,
    is_dplay_enabled,
    set_autoplay,
)
from LakshmanMusic.utils.decorators.language import language, languageCB
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.group_controls import (
    check_queue_admission,
    schedule_ephemeral_delete,
)
from LakshmanMusic.utils.inline import close_markup
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.loading_bar import render_loading_bar
from LakshmanMusic.utils.mood_radio import (
    MOOD_ORDER,
    MOOD_STATIONS,
    format_radio_picker_box,
    format_radio_tuned_box,
    get_station,
    normalize_mood_key,
    pick_station_queries,
)
from LakshmanMusic.utils.mplay_guard import format_mplay_disabled_notice
from LakshmanMusic.utils.stream.queue import put_queue
from LakshmanMusic.utils.stream.stream import stream
from config import BANNED_USERS


def _build_radio_picker_markup(chat_id: int) -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(MOOD_ORDER), 2):
        row = []
        for key in MOOD_ORDER[i : i + 2]:
            st = MOOD_STATIONS[key]
            row.append(
                styled_button(
                    text=f"{st['emoji']} {small_caps(st['label'])}",
                    style="primary",
                    callback_data=f"radio_start|{chat_id}|{key}",
                )
            )
        rows.append(row)
    rows.append(
        [
            styled_button(
                text=f"✖️ {small_caps('close')}",
                style="danger",
                callback_data="close",
            )
        ]
    )
    return InlineKeyboardMarkup(rows)


async def _launch_mood_radio(
    *,
    chat_id: int,
    original_chat_id: int,
    mood_key: str,
    user_id: int,
    user_name: str,
    status_msg: Message,
    _,
) -> None:
    station = get_station(mood_key)
    if not station:
        return

    queries = pick_station_queries(station["key"], count=5)
    resolved_tracks: list[dict] = []
    seen_vids: set[str] = set()

    for q in queries:
        if len(resolved_tracks) >= 3:
            break
        try:
            details, vidid = await asyncio.wait_for(YouTube.track(q), timeout=10.0)
        except Exception:
            continue
        if not details or not vidid or str(vidid) in seen_vids:
            continue
        if str(details.get("duration_min") or "None") == "None":
            continue
        seen_vids.add(str(vidid))
        resolved_tracks.append(details)

    if not resolved_tracks:
        try:
            sent = await status_msg.edit_text(
                f"<blockquote>⚠️ {small_caps('could not tune into')} <b>{station['emoji']} {small_caps(station['label'])}</b> {small_caps('right now. please try again.')}</blockquote>",
                reply_markup=close_markup(_),
            )
            schedule_ephemeral_delete(sent)
        except Exception:
            pass
        return

    await set_autoplay(chat_id, True)

    first = resolved_tracks[0]
    try:
        await stream(
            _,
            status_msg,
            user_id,
            first,
            chat_id,
            user_name,
            original_chat_id,
            video=False,
            streamtype="youtube",
        )
    except Exception as exc:
        err_text = str(exc) if type(exc).__name__ == "AssistantErr" else _["play_14"]
        try:
            sent = await status_msg.edit_text(err_text, reply_markup=close_markup(_))
            schedule_ephemeral_delete(sent)
        except Exception:
            pass
        return

    queued_titles: list[str] = []
    queuelimit = await get_queuelimit(chat_id)
    dplay_enabled = await is_dplay_enabled(chat_id)

    for extra in resolved_tracks[1:]:
        extra_vid = str(extra.get("vidid") or "").strip()
        extra_title = str(extra.get("title") or "Track").title()
        extra_dur = str(extra.get("duration_min") or "03:30")
        if not extra_vid:
            continue
        denial = check_queue_admission(
            db.get(chat_id),
            user_id=user_id,
            user_name=user_name,
            vidid=extra_vid,
            title=extra_title,
            queuelimit=queuelimit,
            dplay_enabled=dplay_enabled,
        )
        if denial is not None:
            if denial["reason"] == "queuelimit":
                break
            continue
        try:
            await put_queue(
                chat_id,
                original_chat_id,
                f"vid_{extra_vid}",
                extra_title,
                extra_dur,
                user_name,
                extra_vid,
                user_id,
                "audio",
                record_recents=False,
            )
            if db.get(chat_id) and extra.get("thumb"):
                db[chat_id][-1]["thumb"] = extra.get("thumb")
            queued_titles.append(extra_title)
        except Exception:
            continue

    try:
        from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload
        from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

        asyncio.create_task(sync_chat_state(chat_id))
        schedule_next_preload(chat_id)
    except Exception:
        pass

    try:
        banner = await app.send_message(
            original_chat_id,
            format_radio_tuned_box(
                station,
                first_title=str(first.get("title") or "Track"),
                queued_titles=queued_titles,
                actor_mention=user_name,
            ),
            reply_markup=close_markup(_),
            disable_web_page_preview=True,
        )
        schedule_ephemeral_delete(banner)
    except Exception:
        pass


@app.on_message(
    filters.command(["radio", "moodradio"]) & filters.group & ~BANNED_USERS
)
@language
async def mood_radio_command(client, message: Message, _):
    chat_id = message.chat.id
    mplay_status = await get_mplay_status(chat_id)
    if not mplay_status.get("enabled", True):
        return await message.reply_text(
            format_mplay_disabled_notice(mplay_status),
            disable_web_page_preview=True,
        )

    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        return await message.reply_text(
            format_radio_picker_box(),
            reply_markup=_build_radio_picker_markup(chat_id),
            disable_web_page_preview=True,
        )

    mood_key = normalize_mood_key(" ".join(args[1:]))
    if not mood_key:
        return await message.reply_text(
            format_radio_picker_box(),
            reply_markup=_build_radio_picker_markup(chat_id),
            disable_web_page_preview=True,
        )

    station = MOOD_STATIONS[mood_key]
    from_user = getattr(message, "from_user", None)
    user_id = int(getattr(from_user, "id", 0) or 0)
    user_name = (
        getattr(from_user, "mention", None)
        or getattr(from_user, "first_name", None)
        or "Group Listener"
    )
    status_msg = await message.reply_text(
        render_loading_bar(
            20,
            f"Tuning {station['emoji']} {station['label']} Radio…",
            title=f"{station['label']} Station",
            mode="audio",
        ),
        disable_web_page_preview=True,
    )
    await _launch_mood_radio(
        chat_id=chat_id,
        original_chat_id=chat_id,
        mood_key=mood_key,
        user_id=user_id,
        user_name=user_name,
        status_msg=status_msg,
        _=_,
    )


@app.on_callback_query(
    filters.regex(r"^radio_start\|(-?\d+)\|([a-z]+)$") & ~BANNED_USERS
)
@languageCB
async def mood_radio_callback(client, query: CallbackQuery, _):
    chat_id = int(query.matches[0].group(1))
    mood_key = normalize_mood_key(query.matches[0].group(2))
    if not mood_key:
        return await query.answer(small_caps("invalid station."), show_alert=True)

    mplay_status = await get_mplay_status(chat_id)
    if not mplay_status.get("enabled", True):
        await query.answer(
            small_caps("music playback is turned off in this group (/mplay off)."),
            show_alert=True,
        )
        try:
            await query.message.reply_text(
                format_mplay_disabled_notice(mplay_status),
                disable_web_page_preview=True,
            )
        except Exception:
            pass
        return

    station = MOOD_STATIONS[mood_key]
    await query.answer(f"📻 {station['emoji']} {station['label']}")

    from_user = getattr(query, "from_user", None)
    user_id = int(getattr(from_user, "id", 0) or 0)
    user_name = (
        getattr(from_user, "mention", None)
        or getattr(from_user, "first_name", None)
        or "Group Listener"
    )
    status_msg = await query.message.edit_text(
        render_loading_bar(
            20,
            f"Tuning {station['emoji']} {station['label']} Radio…",
            title=f"{station['label']} Station",
            mode="audio",
        ),
        disable_web_page_preview=True,
    )
    await _launch_mood_radio(
        chat_id=chat_id,
        original_chat_id=query.message.chat.id,
        mood_key=mood_key,
        user_id=user_id,
        user_name=user_name,
        status_msg=status_msg,
        _=_,
    )
