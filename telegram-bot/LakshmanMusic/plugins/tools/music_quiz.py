"""
Group Music Quiz Plugin, Realtime `/qlcard` Leaderboard & Automated 4-Slot Scheduler (Feature #7).

Commands:
- `/qlcard [all]` — Instantly generates & posts the realtime HD Music Quiz Leaderboard photo card + tagged Top-10 list.
- `/quiz on | off` — Group admin toggle for daily automated Music Quizzes in this group.
- `/quiz now` — Group admin instant live Music Quiz round with audio clip + 4 options.

Background Task:
- `group_music_quiz_scheduler_loop()` — Checks Owner Panel 4 daily IST quiz slots AND
  the Weekly Quiz Leaderboard IST schedule every 45 seconds.
"""

from __future__ import annotations

import asyncio
import datetime
import io
import os
from typing import Optional, Tuple

from pyrogram import filters
from pyrogram.errors import FloodWait
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import LOGGER, YouTube, app
from LakshmanMusic.utils.admin_rights import check_user_vc_rights
from LakshmanMusic.utils.database import (
    get_groups_with_quiz_activity,
    get_quiz_leaderboard,
    get_quiz_schedule,
    get_served_chats,
    get_user_quiz_stats,
    is_group_quiz_enabled,
    record_quiz_answer_score,
    set_group_quiz_enabled,
    set_quiz_schedule,
)
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.music_quiz import (
    OPTION_LETTERS,
    QUIZ_POINTS_PER_CORRECT,
    ActiveQuizStore,
    due_quiz_slot_key,
    extract_quiz_audio_clip,
    format_ist_slot_12h,
    format_quiz_card_html,
    format_quiz_leaderboard_caption_html,
    format_quiz_popup_result,
    generate_quiz_question,
    render_quiz_leaderboard_png,
    should_send_weekly_quiz_board,
)
from LakshmanMusic.utils.wrapped_card import current_iso_week_key_ist
from config import BANNED_USERS

QUIZ_STORE = ActiveQuizStore()


def _quiz_answer_markup(round_id: str, options: list[str]) -> InlineKeyboardMarkup:
    """Build 4 inline option buttons directly below the quiz clip."""
    row1 = [
        styled_button(
            text=f"{OPTION_LETTERS[i]}) {str(options[i])[:24]}",
            style="primary",
            callback_data=f"quiz_ans|{round_id}|{i}",
        )
        for i in range(min(2, len(options)))
    ]
    row2 = [
        styled_button(
            text=f"{OPTION_LETTERS[i]}) {str(options[i])[:24]}",
            style="primary",
            callback_data=f"quiz_ans|{round_id}|{i}",
        )
        for i in range(2, min(4, len(options)))
    ]
    return InlineKeyboardMarkup([row1, row2])


def _qlcard_markup(days_flag: int, chat_id: int) -> InlineKeyboardMarkup:
    other = 0 if days_flag == 7 else 7
    other_lbl = f"🏆 {small_caps('all time board')}" if other == 0 else f"📅 {small_caps('weekly board')}"
    return InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=other_lbl,
                    style="primary",
                    callback_data=f"qlcard_view|{other}|{int(chat_id)}",
                ),
                styled_button(
                    text=f"✖️ {small_caps('close')}",
                    style="danger",
                    callback_data="close",
                ),
            ]
        ]
    )


async def _enrich_quiz_leaders(rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    uids = sorted({int(r.get("user_id") or 0) for r in rows if int(r.get("user_id") or 0) > 0})
    live: dict[int, str] = {}
    if uids:
        try:
            users = await app.get_users(uids)
            if not isinstance(users, list):
                users = [users]
            for u in users:
                uid = int(getattr(u, "id", 0) or 0)
                if uid <= 0:
                    continue
                full = " ".join(
                    p for p in (getattr(u, "first_name", None), getattr(u, "last_name", None)) if p
                ).strip()
                uname = getattr(u, "username", None)
                resolved = full or (f"@{uname}" if uname else "")
                if resolved:
                    live[uid] = resolved[:64]
        except Exception:
            pass
    return [
        {**r, "name": live.get(int(r.get("user_id") or 0)) or str(r.get("name") or f"User {r.get('user_id')}")}
        for r in rows
    ]


async def _prepare_quiz_clip_for_question(question: dict) -> tuple[Optional[str], Optional[str]]:
    """Download the quiz song and extract an 18s audio clip. Returns `(clip_path, raw_path)`."""
    query = str(question.get("query") or question.get("song_title") or "")
    if not query:
        return None, None
    raw_path = None
    try:
        details = await YouTube.details(query)
        # details returns: title, duration_min, duration_sec, thumbnail, vidid
        if details and len(details) >= 5:
            dl_title, _dur_min, dur_sec, _thumb, vidid = details[:5]
            file_path, _direct = await YouTube.download(
                vidid,
                mystic=None,
                video=False,
                videoid=True,
                expected_duration_sec=int(dur_sec or 0) or None,
                expected_title=str(dl_title or question.get("song_title") or "") or None,
            )
            if file_path and os.path.isfile(file_path):
                raw_path = file_path
                start_offset = 35 if int(dur_sec or 0) > 75 else 10
                clip_path = await extract_quiz_audio_clip(
                    file_path,
                    start_sec=start_offset,
                    duration_sec=18,
                )
                return clip_path, raw_path
    except Exception as exc:
        LOGGER(__name__).debug("Quiz audio clip prep fallback for '%s': %s", query, exc)
    return None, raw_path


def _cleanup_files(*paths: Optional[str]) -> None:
    for p in paths:
        if p and os.path.isfile(p):
            try:
                os.remove(p)
            except Exception:
                pass


async def send_quiz_round_to_chat(
    chat_id: int,
    *,
    slot_label: str = "",
    prepped_question: Optional[dict] = None,
    prepped_clip_path: Optional[str] = None,
    auto_pin: Optional[bool] = None,
) -> bool:
    """Send a Music Quiz audio clip + 4 inline answer buttons to `chat_id` (optionally auto-pinned)."""
    cid = int(chat_id)
    if auto_pin is None:
        try:
            sched = await get_quiz_schedule()
            auto_pin = bool(sched.get("quiz_auto_pin", False))
        except Exception:
            auto_pin = False

    question = prepped_question or generate_quiz_question(
        exclude_keys=QUIZ_STORE.recent_song_keys(cid)
    )
    round_id = QUIZ_STORE.create_round(cid, question)
    caption = format_quiz_card_html(question, slot_label=slot_label)
    markup = _quiz_answer_markup(round_id, question["options"])

    own_clip = None
    own_raw = None
    clip_to_send = prepped_clip_path
    if not clip_to_send:
        own_clip, own_raw = await _prepare_quiz_clip_for_question(question)
        clip_to_send = own_clip

    sent_msg = None
    try:
        if clip_to_send and os.path.isfile(clip_to_send):
            sent_msg = await app.send_audio(
                chat_id=cid,
                audio=clip_to_send,
                caption=caption,
                title="Guess The Track 🎧",
                performer="Music Quiz",
                reply_markup=markup,
            )
        else:
            sent_msg = await app.send_message(
                chat_id=cid,
                text=caption,
                reply_markup=markup,
                disable_web_page_preview=True,
            )
    except FloodWait as fw:
        await asyncio.sleep(int(getattr(fw, "value", 5)) + 1)
        try:
            sent_msg = await app.send_message(chat_id=cid, text=caption, reply_markup=markup)
        except Exception:
            sent_msg = None
    except Exception:
        sent_msg = None
    finally:
        if own_clip or own_raw:
            _cleanup_files(own_clip, own_raw)

    if sent_msg is None:
        return False

    if auto_pin and getattr(sent_msg, "id", None):
        try:
            await app.pin_chat_message(cid, sent_msg.id, disable_notification=True)
        except Exception:
            pass
    return True


async def send_quiz_leaderboard_card(
    chat_id: int,
    *,
    days_flag: int = 7,
    group_title: Optional[str] = None,
    reply_to_message: Optional[Message] = None,
    auto_post: bool = False,
    auto_pin: bool = False,
) -> bool:
    """Generate & send the HD Quiz Leaderboard PNG + tagged Top-10 list."""
    cid = int(chat_id)
    if not group_title:
        try:
            chat_obj = await app.get_chat(cid)
            group_title = getattr(chat_obj, "title", None) or "Music Group"
        except Exception:
            group_title = "Music Group"

    days = 7 if days_flag == 7 else None
    period_label = "Last 7 Days" if days == 7 else "All Time"
    leaders, summary = await get_quiz_leaderboard(cid, days=days, limit=10)
    if auto_post and not leaders:
        return False

    leaders = await _enrich_quiz_leaders(leaders)
    bot_name = getattr(app, "name", None) or "Ondine Music"

    png_bytes = await asyncio.to_thread(
        render_quiz_leaderboard_png,
        group_title,
        leaders,
        summary,
        period_label=period_label,
        bot_name=bot_name,
    )
    caption = format_quiz_leaderboard_caption_html(
        group_title,
        leaders,
        summary,
        period_label=period_label,
        auto_post=auto_post,
    )

    photo_io = io.BytesIO(png_bytes)
    photo_io.name = f"quiz_leaderboard_{cid}.png"
    markup = _qlcard_markup(days_flag, cid)

    try:
        if reply_to_message is not None:
            sent = await reply_to_message.reply_photo(
                photo=photo_io,
                caption=caption,
                reply_markup=markup,
            )
        else:
            sent = await app.send_photo(
                chat_id=cid,
                photo=photo_io,
                caption=caption,
                reply_markup=markup,
            )
        if auto_pin and getattr(sent, "id", None):
            try:
                await app.pin_chat_message(cid, sent.id, disable_notification=True)
            except Exception:
                pass
        return True
    except Exception:
        return False


async def dispatch_daily_quiz_to_all_groups(*, slot_label: str = "") -> Tuple[int, int]:
    """Broadcast a fresh Music Quiz round to all opted-in groups.

    When `unique_per_group` is True (default), EVERY group receives its own unique random
    song clip & random question (no two groups get the same song in the same slot).
    """
    try:
        served = await get_served_chats()
        chat_ids = [int(c["chat_id"]) for c in served if isinstance(c, dict) and int(c.get("chat_id") or 0) < 0]
    except Exception:
        chat_ids = []

    if not chat_ids:
        return 0, 0

    sched = await get_quiz_schedule()
    quiz_auto_pin = bool(sched.get("quiz_auto_pin", False))
    unique_per_group = bool(sched.get("unique_per_group", True))

    sent = 0
    skipped = 0

    if unique_per_group:
        used_keys_this_slot: set[str] = set()
        for cid in chat_ids:
            try:
                if not await is_group_quiz_enabled(cid):
                    skipped += 1
                    continue
                recent = QUIZ_STORE.recent_song_keys(cid)
                combined_exclude = recent | used_keys_this_slot
                question = generate_quiz_question(exclude_keys=combined_exclude)
                if question.get("song_key"):
                    used_keys_this_slot.add(str(question["song_key"]))
                ok = await send_quiz_round_to_chat(
                    cid,
                    slot_label=slot_label,
                    prepped_question=question,
                    auto_pin=quiz_auto_pin,
                )
                if ok:
                    sent += 1
                else:
                    skipped += 1
                await asyncio.sleep(0.45)
            except Exception:
                skipped += 1
        return sent, skipped

    # Optional shared mode (only if owner explicitly toggles unique_per_group OFF)
    shared_question = generate_quiz_question()
    clip_path, raw_path = await _prepare_quiz_clip_for_question(shared_question)
    try:
        for cid in chat_ids:
            try:
                if not await is_group_quiz_enabled(cid):
                    skipped += 1
                    continue
                ok = await send_quiz_round_to_chat(
                    cid,
                    slot_label=slot_label,
                    prepped_question=shared_question,
                    prepped_clip_path=clip_path,
                    auto_pin=quiz_auto_pin,
                )
                if ok:
                    sent += 1
                else:
                    skipped += 1
                await asyncio.sleep(0.45)
            except Exception:
                skipped += 1
    finally:
        _cleanup_files(clip_path, raw_path)

    return sent, skipped


async def dispatch_weekly_quiz_leaderboard_to_all_groups(
    auto_pin: Optional[bool] = None,
) -> Tuple[int, int]:
    """Send Weekly HD Quiz Leaderboard cards to all active quiz groups."""
    if auto_pin is None:
        sched = await get_quiz_schedule()
        auto_pin = bool(sched.get("auto_pin", False))

    chat_ids = await get_groups_with_quiz_activity(days=7)
    sent = 0
    skipped = 0
    for cid in chat_ids:
        try:
            if not await is_group_quiz_enabled(cid):
                skipped += 1
                continue
            ok = await send_quiz_leaderboard_card(
                cid,
                days_flag=7,
                auto_post=True,
                auto_pin=bool(auto_pin),
            )
            if ok:
                sent += 1
            else:
                skipped += 1
            await asyncio.sleep(0.5)
        except Exception:
            skipped += 1
    return sent, skipped


async def group_music_quiz_scheduler_loop():
    """Background loop running 4 daily IST Music Quiz slots + Weekly HD Leaderboard."""
    await asyncio.sleep(20)
    while True:
        try:
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            sched = await get_quiz_schedule()

            # 1. Check the 4 Daily IST Quiz Slots
            due = due_quiz_slot_key(sched, now_utc)
            if due:
                slot_key, slot_hhmm = due
                sent_map = dict(sched.get("last_sent_slots") or {})
                sent_map[slot_key] = True
                await set_quiz_schedule(last_sent_slots=sent_map)
                sent, skipped = await dispatch_daily_quiz_to_all_groups(
                    slot_label=f"{format_ist_slot_12h(slot_hhmm)} IST"
                )
                LOGGER(__name__).info(
                    "Daily Music Quiz slot %s dispatched: %s sent, %s skipped.",
                    slot_key,
                    sent,
                    skipped,
                )

            # 2. Check Weekly HD Quiz Leaderboard schedule
            if should_send_weekly_quiz_board(sched, now_utc):
                week_key = current_iso_week_key_ist(now_utc)
                await set_quiz_schedule(last_sent_week=week_key)
                sent, skipped = await dispatch_weekly_quiz_leaderboard_to_all_groups(
                    auto_pin=bool(sched.get("auto_pin", False))
                )
                LOGGER(__name__).info(
                    "Weekly Quiz Leaderboard (%s) dispatched: %s sent, %s skipped.",
                    week_key,
                    sent,
                    skipped,
                )
        except Exception as exc:
            LOGGER(__name__).debug("Quiz scheduler loop tick error: %s", exc)
        await asyncio.sleep(45)


# ---------------------------------------------------------------------------
# Private Popup Answer Callback (`quiz_ans|{round_id}|{choice_idx}`)
# ---------------------------------------------------------------------------

@app.on_callback_query(filters.regex(r"^quiz_ans\|([0-9a-f]+)\|([0-3])$") & ~BANNED_USERS)
async def cb_quiz_answer(client, query: CallbackQuery):
    user = query.from_user
    if not user:
        return await query.answer("Unable to identify user.", show_alert=True)

    round_id = query.matches[0].group(1)
    chosen_idx = int(query.matches[0].group(2))
    chat_id = query.message.chat.id if query.message and query.message.chat else 0

    res = QUIZ_STORE.submit_answer(round_id, user.id, chosen_idx)
    status = res["status"]

    if status == "expired":
        return await query.answer(
            format_quiz_popup_result(expired=True),
            show_alert=True,
        )

    effective_chat_id = int(res.get("chat_id") or chat_id)
    if status == "already_answered":
        stats = await get_user_quiz_stats(effective_chat_id, user.id, days=7)
        return await query.answer(
            format_quiz_popup_result(
                already_answered=True,
                total_points=stats["points"],
                correct_count=stats["correct_count"],
            ),
            show_alert=True,
        )

    user_name = " ".join(
        p for p in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if p
    ).strip() or (f"@{user.username}" if getattr(user, "username", None) else f"User {user.id}")

    updated = await record_quiz_answer_score(
        effective_chat_id,
        user.id,
        user_name,
        bool(res["is_correct"]),
        points=QUIZ_POINTS_PER_CORRECT,
    )
    popup_text = format_quiz_popup_result(
        is_correct=bool(res["is_correct"]),
        total_points=updated["points"],
        correct_count=updated["correct_count"],
        points_awarded=QUIZ_POINTS_PER_CORRECT,
    )
    await query.answer(popup_text, show_alert=True)


# ---------------------------------------------------------------------------
# Realtime `/qlcard` Command & Period Switch Callback
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["qlcard"]) & filters.group & ~BANNED_USERS)
async def cmd_qlcard(client, message: Message):
    parts = (message.text or "").split(None, 1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""
    days_flag = 0 if arg in ("all", "alltime", "all-time", "total") else 7

    status = await message.reply_text(
        f"<blockquote>🏆 <b>{small_caps('generating realtime quiz leaderboard card...')}</b></blockquote>"
    )
    ok = await send_quiz_leaderboard_card(
        message.chat.id,
        days_flag=days_flag,
        group_title=getattr(message.chat, "title", None),
        reply_to_message=message,
        auto_post=False,
    )
    if ok:
        try:
            await status.delete()
        except Exception:
            pass
    else:
        try:
            await status.edit_text(
                f"<blockquote>⚠️ <b>{small_caps('could not render quiz leaderboard right now.')}</b></blockquote>"
            )
        except Exception:
            pass


@app.on_callback_query(filters.regex(r"^qlcard_view\|(0|7)\|(-?\d+)$") & ~BANNED_USERS)
async def cb_qlcard_switch(client, query: CallbackQuery):
    days_flag = int(query.matches[0].group(1))
    chat_id = int(query.matches[0].group(2))
    await query.answer(f"🏆 {small_caps('loading leaderboard...')}")
    if query.message:
        await send_quiz_leaderboard_card(
            chat_id,
            days_flag=days_flag,
            group_title=getattr(query.message.chat, "title", None),
            auto_post=False,
        )


# ---------------------------------------------------------------------------
# Group Admin `/quiz [on | off | now]` Control Command
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["quiz"]) & filters.group & ~BANNED_USERS)
async def cmd_group_quiz_control(client, message: Message):
    parts = (message.text or "").split(None, 1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""
    enabled = await is_group_quiz_enabled(message.chat.id)
    sched = await get_quiz_schedule()
    slots_fmt = "  •  ".join(format_ist_slot_12h(s) for s in sched.get("daily_slots", []))

    if not arg:
        badge = f"🟢 {small_caps('enabled')}" if enabled else f"🔴 {small_caps('disabled')}"
        return await message.reply_text(
            "<blockquote>"
            f"🎯 <b>{small_caps('group music quiz')}</b>\n\n"
            f"• <b>{small_caps('status')} :</b> <b>{badge}</b>\n"
            f"• <b>{small_caps('daily 4 slots (ist)')} :</b> <code>{slots_fmt}</code>\n"
            f"• <b>{small_caps('scoring')} :</b> <code>+{QUIZ_POINTS_PER_CORRECT} pts</code> {small_caps('per correct answer (private popup)')}\n\n"
            f"• <code>/quiz on</code> / <code>/quiz off</code> — {small_caps('admin toggle')}\n"
            f"• <code>/quiz now</code> — {small_caps('start an instant quiz round')}\n"
            f"• <code>/qlcard</code> — {small_caps('realtime hd quiz leaderboard')}"
            "</blockquote>"
        )

    ok_rights, _ = await check_user_vc_rights(client, message.chat.id, message.from_user)
    if not ok_rights:
        return await message.reply_text(
            f"<blockquote>🚫 <b>{small_caps('only group admins can change quiz settings or launch /quiz now.')}</b></blockquote>"
        )

    if arg in ("on", "enable", "1", "true"):
        await set_group_quiz_enabled(message.chat.id, True)
        return await message.reply_text(
            f"<blockquote>🎯 <b>{small_caps('daily group music quiz enabled!')}</b>\n"
            f"<i>{small_caps('daily slots (ist)')} :</i> <code>{slots_fmt}</code></blockquote>"
        )

    if arg in ("off", "disable", "0", "false"):
        await set_group_quiz_enabled(message.chat.id, False)
        return await message.reply_text(
            f"<blockquote>🛑 <b>{small_caps('daily group music quiz disabled for this group.')}</b>\n"
            f"<i>{small_caps('re-enable anytime with')} <code>/quiz on</code>.</i></blockquote>"
        )

    if arg in ("now", "start", "play"):
        status = await message.reply_text(
            f"<blockquote>🎧 <b>{small_caps('preparing a live music quiz clip...')}</b></blockquote>"
        )
        ok = await send_quiz_round_to_chat(message.chat.id, slot_label="Live Round")
        try:
            await status.delete()
        except Exception:
            pass
        if not ok:
            await message.reply_text(
                f"<blockquote>⚠️ <b>{small_caps('could not start quiz right now. try again!')}</b></blockquote>"
            )
        return

    await message.reply_text(
        f"<blockquote>💡 <b>{small_caps('usage')} :</b> <code>/quiz on</code> | <code>/quiz off</code> | <code>/quiz now</code> | <code>/qlcard</code></blockquote>"
    )
