"""
Owner & Sudo Management for `/start` 3-Second Startup Intro (Emoji / Premium Emoji / Sticker).

Commands (SUDOERS & OWNER):
  /setstart                  — View status & interactive toggle/reset/preview panel
  /setstart <emoji>          — Set standard emoji or Telegram Premium custom emoji
  /setstart (reply sticker)  — Set any sticker (static, animated, video, or Premium sticker)
  /setstart off | disable    — Turn off the 3-second startup splash
  /setstart on | enable      — Turn on the 3-second startup splash
  /setstart default | reset  — Reset to default 🎧 emoji
"""

from __future__ import annotations

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.start_intro import (
    DEFAULT_START_EMOJI,
    extract_custom_emoji_from_message,
    format_start_intro_status,
    get_start_intro,
    play_start_intro,
    reset_start_intro,
    set_start_intro_emoji,
    set_start_intro_enabled,
    set_start_intro_sticker,
)


def _start_intro_markup(cfg: dict) -> InlineKeyboardMarkup:
    enabled = bool(cfg.get("enabled", True))
    toggle_btn = (
        styled_button(text="🛑 Turn OFF", style="danger", callback_data="STARTINTRO off")
        if enabled
        else styled_button(text="✅ Turn ON", style="success", callback_data="STARTINTRO on")
    )
    return InlineKeyboardMarkup(
        [
            [
                toggle_btn,
                styled_button(text=f"🔄 Default ({DEFAULT_START_EMOJI})", style="primary", callback_data="STARTINTRO reset"),
            ],
            [
                styled_button(text="🧪 Preview 3s", style="success", callback_data="STARTINTRO preview"),
                styled_button(text="✖ Close", style="danger", callback_data="close"),
            ],
        ]
    )


@app.on_message(filters.command(["setstart", "startintro", "starteffect", "startsticker"]) & SUDOERS)
async def cmd_set_start_intro(client, message: Message):
    parts = (message.text or "").split(None, 1)
    arg = parts[1].strip() if len(parts) > 1 else ""
    replied = message.reply_to_message

    # 1. Explicit text keywords: off / on / default
    lower = arg.lower()
    if lower in ("off", "disable", "none", "stop"):
        cfg = await set_start_intro_enabled(False)
        return await message.reply_text(
            format_start_intro_status(cfg),
            reply_markup=_start_intro_markup(cfg),
        )
    if lower in ("on", "enable"):
        cfg = await set_start_intro_enabled(True)
        return await message.reply_text(
            format_start_intro_status(cfg),
            reply_markup=_start_intro_markup(cfg),
        )
    if lower in ("default", "reset"):
        cfg = await reset_start_intro()
        return await message.reply_text(
            format_start_intro_status(cfg),
            reply_markup=_start_intro_markup(cfg),
        )

    # 2. Reply to a sticker (normal, animated, video, or Premium sticker)
    if replied and getattr(replied, "sticker", None):
        st = replied.sticker
        fid = getattr(st, "file_id", None)
        if fid:
            cfg = await set_start_intro_sticker(fid, sticker_emoji=getattr(st, "emoji", "") or "")
            return await message.reply_text(
                format_start_intro_status(cfg),
                reply_markup=_start_intro_markup(cfg),
            )

    # 3. Direct argument: check for Telegram Premium Custom Emoji first, else regular emoji
    if arg:
        cmd_prefix_len = len((message.text or "").split(None, 1)[0])
        glyph, cid = extract_custom_emoji_from_message(message, min_offset=cmd_prefix_len)
        if cid:
            cfg = await set_start_intro_emoji(glyph, custom_emoji_id=cid)
        else:
            token = arg.split()[0]
            cfg = await set_start_intro_emoji(token)
        return await message.reply_text(
            format_start_intro_status(cfg),
            reply_markup=_start_intro_markup(cfg),
        )

    # 4. Reply to a text message with emoji / Premium Custom Emoji
    if replied and (getattr(replied, "text", None) or getattr(replied, "caption", None)):
        glyph, cid = extract_custom_emoji_from_message(replied, min_offset=0)
        if cid:
            cfg = await set_start_intro_emoji(glyph, custom_emoji_id=cid)
            return await message.reply_text(
                format_start_intro_status(cfg),
                reply_markup=_start_intro_markup(cfg),
            )
        r_text = (getattr(replied, "text", None) or getattr(replied, "caption", None) or "").strip()
        if r_text:
            cfg = await set_start_intro_emoji(r_text.split()[0])
            return await message.reply_text(
                format_start_intro_status(cfg),
                reply_markup=_start_intro_markup(cfg),
            )

    # 5. No args & no reply: display interactive status panel
    cfg = get_start_intro()
    await message.reply_text(
        format_start_intro_status(cfg),
        reply_markup=_start_intro_markup(cfg),
    )


@app.on_callback_query(filters.regex(r"^STARTINTRO (on|off|reset|preview)$") & SUDOERS)
async def cb_start_intro(client, query: CallbackQuery):
    action = query.data.split(None, 1)[1].strip().lower()
    if action == "off":
        cfg = await set_start_intro_enabled(False)
        await query.answer("Startup intro turned OFF.", show_alert=False)
    elif action == "on":
        cfg = await set_start_intro_enabled(True)
        await query.answer("Startup intro turned ON.", show_alert=False)
    elif action == "reset":
        cfg = await reset_start_intro()
        await query.answer(f"Reset to default ({DEFAULT_START_EMOJI}).", show_alert=False)
    elif action == "preview":
        cfg = get_start_intro()
        if not cfg.get("enabled"):
            return await query.answer("Startup intro is currently OFF.", show_alert=True)
        await query.answer("Previewing 3s startup intro...", show_alert=False)
        if query.message:
            await play_start_intro(query.message)
        return
    else:
        return await query.answer()

    try:
        await query.edit_message_text(
            format_start_intro_status(cfg),
            reply_markup=_start_intro_markup(cfg),
        )
    except Exception:
        pass
