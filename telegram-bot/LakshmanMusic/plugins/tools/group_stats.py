"""
Group Music Stats, HD Photo Wrapped Cards, Group Auto-Wrapped Toggle & Weekly Scheduler.

Commands:
- `/topsongs [all]` — Top played songs in this group
- `/toplisteners [all]` — Top DJs / listeners in this group
- `/topgroup [all]` | `/wrapped [all]` | `/wrappedcard [all]` | `/topcard [all]` —
  Sends a High-Quality HD Photo Card with Top Listeners & Top Songs (with full custom
  Unicode font & Indic script normalization) + interactive text breakdown fallback.
- `/wrapped auto on | off` — Group admin toggle for Weekly Auto-Wrapped posts.

Background Task:
- `weekly_auto_wrapped_loop()` — Checks Owner Panel schedule (weekday + enabled flag)
  and automatically sends Weekly HD Wrapped Photo Cards to opted-in active groups.
"""

from __future__ import annotations

import asyncio
import datetime
import html
import io
from typing import Optional, Tuple

from pyrogram import filters
from pyrogram.errors import FloodWait
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import LOGGER, app
from LakshmanMusic.utils.admin_rights import check_user_vc_rights
from LakshmanMusic.utils.bot_i18n import t as tr
from LakshmanMusic.utils.database import (
    get_group_recap,
    get_group_top_listeners,
    get_group_top_songs,
    get_groups_with_recent_stats,
    get_lang,
    get_wrapped_schedule,
    is_group_auto_wrapped_enabled,
    set_group_auto_wrapped_enabled,
    set_wrapped_schedule,
)
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.vc_features import (
    format_group_recap_card,
    format_top_listeners_card,
    format_top_songs_card,
)
from LakshmanMusic.utils.wrapped_card import (
    current_iso_week_key_ist,
    format_wrapped_caption_html,
    render_wrapped_card_png,
    should_run_weekly_wrapped,
)
from config import BANNED_USERS


def _stats_keyboard(kind: str, active_days: int, chat_id: int) -> InlineKeyboardMarkup:
    is_week = active_days == 7
    return InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=f"📅 {small_caps('last 7 days')}{' ✓' if is_week else ''}",
                    style="success" if is_week else "primary",
                    callback_data=f"gstats|{kind}|7|{chat_id}",
                ),
                styled_button(
                    text=f"🏆 {small_caps('all time')}{' ✓' if not is_week else ''}",
                    style="success" if not is_week else "primary",
                    callback_data=f"gstats|{kind}|0|{chat_id}",
                ),
            ],
            [
                styled_button(
                    text=f"🔥 {small_caps('songs')}",
                    style="success" if kind == "songs" else "primary",
                    callback_data=f"gstats|songs|{active_days}|{chat_id}",
                ),
                styled_button(
                    text=f"👑 {small_caps('djs')}",
                    style="success" if kind == "listeners" else "primary",
                    callback_data=f"gstats|listeners|{active_days}|{chat_id}",
                ),
                styled_button(
                    text=f"✨ {small_caps('wrapped')}",
                    style="success" if kind == "recap" else "primary",
                    callback_data=f"gstats|recap|{active_days}|{chat_id}",
                ),
            ],
            [
                styled_button(
                    text=f"🖼 {small_caps('hd photo card')}",
                    style="success",
                    callback_data=f"gstats_card|{active_days}|{chat_id}",
                ),
                styled_button(
                    text=f"✖️ {small_caps('close')}",
                    style="danger",
                    callback_data="close",
                ),
            ],
        ]
    )


def _photo_card_keyboard(active_days: int, chat_id: int) -> InlineKeyboardMarkup:
    other_days = 0 if active_days == 7 else 7
    other_lbl = "🏆 " + small_caps("all time card") if other_days == 0 else "📅 " + small_caps("weekly card")
    return InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=other_lbl,
                    style="primary",
                    callback_data=f"gstats_card|{other_days}|{chat_id}",
                ),
                styled_button(
                    text=f"📊 {small_caps('full text stats')}",
                    style="primary",
                    callback_data=f"gstats_txt|{active_days}|{chat_id}",
                ),
            ],
            [
                styled_button(
                    text=f"✖️ {small_caps('close')}",
                    style="danger",
                    callback_data="close",
                )
            ],
        ]
    )


async def _enrich_listeners_with_account_names(rows: list[dict]) -> list[dict]:
    """Fetch each listener's real live Telegram account name by user_id (never 'Anonymous Admin')."""
    if not rows:
        return []
    uids = sorted({int(r.get("user_id") or 0) for r in rows if int(r.get("user_id") or 0) > 0})
    live_names: dict[int, str] = {}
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
                    live_names[uid] = resolved[:64]
        except Exception:
            for uid in uids:
                try:
                    u = await app.get_users(uid)
                    full = " ".join(
                        p for p in (getattr(u, "first_name", None), getattr(u, "last_name", None)) if p
                    ).strip()
                    uname = getattr(u, "username", None)
                    resolved = full or (f"@{uname}" if uname else "")
                    if resolved:
                        live_names[uid] = resolved[:64]
                except Exception:
                    pass

    enriched: list[dict] = []
    for r in rows:
        uid = int(r.get("user_id") or 0)
        if uid <= 0:
            continue
        stored_name = str(r.get("name") or "").strip()
        if "anonymous admin" in stored_name.lower() or "ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ" in stored_name.lower():
            stored_name = ""
        final_name = live_names.get(uid) or stored_name or f"User {uid}"
        enriched.append(
            {
                **r,
                "user_id": uid,
                "name": final_name,
                "is_anonymous": False,
            }
        )
    return enriched


async def _render_stats_view(kind: str, days_flag: int, chat_id: int, group_title: str) -> str:
    days = 7 if days_flag == 7 else None
    period_label = "Last 7 Days" if days == 7 else "All Time"

    if kind == "songs":
        rows, total = await get_group_top_songs(chat_id, days=days, limit=10)
        return format_top_songs_card(group_title, rows, period_label, total)
    if kind == "listeners":
        rows, total = await get_group_top_listeners(chat_id, days=days, limit=10)
        rows = await _enrich_listeners_with_account_names(rows)
        return format_top_listeners_card(group_title, rows, period_label, total)

    recap = await get_group_recap(chat_id, days=days)
    recap["top_listeners"] = await _enrich_listeners_with_account_names(recap.get("top_listeners") or [])
    return format_group_recap_card(group_title, recap, period_label)


async def _safe_pin_wrapped_message(chat_id: int, sent_msg) -> bool:
    """Safely pin a sent Weekly Wrapped card in a group without failing if bot lacks pin rights."""
    msg_id = getattr(sent_msg, "id", None)
    if not msg_id:
        return False
    try:
        await app.pin_chat_message(chat_id, msg_id, disable_notification=True)
        return True
    except Exception:
        return False


async def send_group_wrapped_photo(
    chat_id: int,
    days_flag: int = 7,
    group_title: Optional[str] = None,
    reply_to_message: Optional[Message] = None,
    auto_post: bool = False,
    auto_pin: bool = False,
) -> bool:
    """Generate and send the High-Quality HD Group Music Wrapped Photo Card."""
    lang = await get_lang(chat_id)
    if not group_title:
        try:
            chat_obj = await app.get_chat(chat_id)
            group_title = getattr(chat_obj, "title", None) or "Music Group"
        except Exception:
            group_title = "Music Group"

    days = 7 if days_flag == 7 else None
    period_label = "Last 7 Days" if days == 7 else "All Time"
    recap = await get_group_recap(chat_id, days=days)

    if auto_post and int(recap.get("total_plays") or 0) == 0:
        return False

    recap["top_listeners"] = await _enrich_listeners_with_account_names(recap.get("top_listeners") or [])

    bot_name = getattr(app, "name", None) or "Ondine Music"
    png_bytes = await asyncio.to_thread(
        render_wrapped_card_png,
        group_title,
        recap,
        period_label,
        bot_name,
    )

    caption = format_wrapped_caption_html(
        group_title=group_title,
        recap=recap,
        period_label=period_label,
        auto_post=auto_post,
    )

    kb = _photo_card_keyboard(days_flag, chat_id)

    if png_bytes:
        photo_io = io.BytesIO(png_bytes)
        photo_io.name = f"wrapped_{abs(chat_id)}.png"
        try:
            if reply_to_message:
                sent_msg = await reply_to_message.reply_photo(
                    photo=photo_io,
                    caption=caption,
                    reply_markup=kb,
                )
            else:
                sent_msg = await app.send_photo(
                    chat_id=chat_id,
                    photo=photo_io,
                    caption=caption,
                    reply_markup=kb,
                )
            if auto_pin:
                await _safe_pin_wrapped_message(chat_id, sent_msg)
            return True
        except Exception:
            pass

    fallback_text = format_group_recap_card(group_title, recap, period_label)
    try:
        if reply_to_message:
            sent_msg = await reply_to_message.reply_text(
                fallback_text,
                reply_markup=_stats_keyboard("recap", days_flag, chat_id),
                disable_web_page_preview=True,
            )
        else:
            sent_msg = await app.send_message(
                chat_id=chat_id,
                text=fallback_text,
                reply_markup=_stats_keyboard("recap", days_flag, chat_id),
                disable_web_page_preview=True,
            )
        if auto_pin:
            await _safe_pin_wrapped_message(chat_id, sent_msg)
        return True
    except Exception:
        return False


async def dispatch_weekly_wrapped_to_all_groups(auto_pin: Optional[bool] = None) -> Tuple[int, int]:
    """Send Weekly HD Wrapped Photo Cards to all active groups that haven't disabled it."""
    if auto_pin is None:
        try:
            sched = await get_wrapped_schedule()
            should_pin = bool(sched.get("auto_pin", False))
        except Exception:
            should_pin = False
    else:
        should_pin = bool(auto_pin)

    group_ids = await get_groups_with_recent_stats(days=7)
    sent = 0
    skipped = 0
    for cid in group_ids:
        try:
            if not await is_group_auto_wrapped_enabled(cid):
                skipped += 1
                continue
            ok = await send_group_wrapped_photo(
                cid, days_flag=7, auto_post=True, auto_pin=should_pin
            )
            if ok:
                sent += 1
            else:
                skipped += 1
        except FloodWait as fw:
            await asyncio.sleep(min(int(fw.value), 12))
            skipped += 1
        except Exception:
            skipped += 1
        await asyncio.sleep(0.35)
    return sent, skipped


async def weekly_auto_wrapped_loop():
    """Background task checking Owner Panel Weekly Auto-Wrapped IST schedule every 60 seconds."""
    await asyncio.sleep(30)
    while True:
        try:
            schedule = await get_wrapped_schedule()
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            if should_run_weekly_wrapped(schedule, now_utc):
                week_key = current_iso_week_key_ist(now_utc)
                await set_wrapped_schedule(last_sent_week=week_key)
                sent, skipped = await dispatch_weekly_wrapped_to_all_groups()
                LOGGER("LakshmanMusic.wrapped").info(
                    f"Weekly Auto-Wrapped ({week_key}) complete: sent={sent}, skipped={skipped}"
                )
        except Exception as exc:
            LOGGER("LakshmanMusic.wrapped").warning(f"Weekly Auto-Wrapped loop error: {exc}")
        await asyncio.sleep(60)


@app.on_message(
    filters.command(["topsongs", "toplisteners", "topgroup", "wrapped", "wrappedcard", "topcard"])
    & filters.group
    & ~BANNED_USERS
)
async def group_stats_command(client, message: Message):
    chat_id = message.chat.id
    lang = await get_lang(chat_id)
    cmd = (message.command[0] or "topsongs").lower().split("@", 1)[0]

    if cmd in ("wrapped", "topgroup") and len(message.command) >= 2:
        sub = message.command[1].strip().lower()
        if sub == "auto" and len(message.command) >= 3:
            toggle_arg = message.command[2].strip().lower()
            if toggle_arg in ("on", "enable", "yes", "1", "off", "disable", "no", "0"):
                is_allowed = False
                if message.sender_chat and message.sender_chat.id == chat_id:
                    is_allowed = True
                elif message.from_user:
                    is_allowed = await check_user_vc_rights(chat_id, message.from_user.id, allow_authusers=False)
                if not is_allowed:
                    return await message.reply_text(
                        f"🔒 {small_caps('only voice chat admins can toggle weekly auto-wrapped.')}"
                    )
                enable = toggle_arg in ("on", "enable", "yes", "1")
                await set_group_auto_wrapped_enabled(chat_id, enable)
                return await message.reply_text(
                    tr(lang, "wrapped_auto_on" if enable else "wrapped_auto_off")
                )

    days_flag = 7
    if len(message.command) >= 2:
        arg = message.command[1].strip().lower()
        if arg in ("all", "alltime", "total", "overall"):
            days_flag = 0

    group_title = message.chat.title or "This Group"

    if cmd in ("wrapped", "topgroup", "wrappedcard", "topcard"):
        await send_group_wrapped_photo(
            chat_id=chat_id,
            days_flag=days_flag,
            group_title=group_title,
            reply_to_message=message,
            auto_post=False,
        )
        return

    kind = "songs" if cmd == "topsongs" else "listeners"
    text = await _render_stats_view(kind, days_flag, chat_id, group_title)
    await message.reply_text(
        text,
        reply_markup=_stats_keyboard(kind, days_flag, chat_id),
        disable_web_page_preview=True,
    )


@app.on_callback_query(
    filters.regex(r"^gstats\|(songs|listeners|recap)\|(0|7)\|(-?\d+)$") & ~BANNED_USERS
)
async def group_stats_callback(client, query: CallbackQuery):
    kind = query.matches[0].group(1)
    days_flag = int(query.matches[0].group(2))
    chat_id = int(query.matches[0].group(3))

    if query.message and query.message.chat.id != chat_id:
        return await query.answer(small_caps("chat mismatch."), show_alert=True)

    group_title = (query.message.chat.title if query.message else None) or "This Group"
    await query.answer()
    text = await _render_stats_view(kind, days_flag, chat_id, group_title)
    try:
        await query.edit_message_text(
            text,
            reply_markup=_stats_keyboard(kind, days_flag, chat_id),
            disable_web_page_preview=True,
        )
    except Exception:
        pass


@app.on_callback_query(
    filters.regex(r"^gstats_card\|(0|7)\|(-?\d+)$") & ~BANNED_USERS
)
async def group_stats_card_callback(client, query: CallbackQuery):
    days_flag = int(query.matches[0].group(1))
    chat_id = int(query.matches[0].group(2))
    lang = await get_lang(chat_id)
    if query.message and query.message.chat.id != chat_id:
        return await query.answer(small_caps("chat mismatch."), show_alert=True)

    await query.answer(tr(lang, "wrapped_card_generating"))
    group_title = (query.message.chat.title if query.message else None) or "This Group"
    await send_group_wrapped_photo(
        chat_id=chat_id,
        days_flag=days_flag,
        group_title=group_title,
        reply_to_message=None,
        auto_post=False,
    )


@app.on_callback_query(
    filters.regex(r"^gstats_txt\|(0|7)\|(-?\d+)$") & ~BANNED_USERS
)
async def group_stats_text_callback(client, query: CallbackQuery):
    days_flag = int(query.matches[0].group(1))
    chat_id = int(query.matches[0].group(2))
    if query.message and query.message.chat.id != chat_id:
        return await query.answer(small_caps("chat mismatch."), show_alert=True)

    await query.answer()
    group_title = (query.message.chat.title if query.message else None) or "This Group"
    text = await _render_stats_view("recap", days_flag, chat_id, group_title)
    await app.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=_stats_keyboard("recap", days_flag, chat_id),
        disable_web_page_preview=True,
    )
