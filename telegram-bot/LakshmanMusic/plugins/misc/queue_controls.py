"""
Group Queue Moderation Plugin:
- `/queuelimit <number | off>` (alias `/qlimit`) — Cap upcoming songs per user (applies to normal members & admins).
- `/dplay on | off` (alias `/dupplay`) — Allow or block adding duplicate songs already playing/queued in the group.

Admin-only (strict VC admin rights + 1-tap anonymous group admin verification).
"""

from __future__ import annotations

from pyrogram import filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.utils.admin_rights import (
    check_user_vc_rights,
    is_group_anonymous_message,
    prompt_anonymous_verification,
    resolve_display_mention,
)
from LakshmanMusic.utils.database import (
    get_queuelimit,
    is_dplay_enabled,
    set_dplay_enabled,
    set_queuelimit,
)
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.group_controls import (
    format_dplay_toggle_box,
    format_queuelimit_toggle_box,
    parse_queuelimit_arg,
)
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.vc_joining_card import parse_toggle_arg
from config import BANNED_USERS


def _queuelimit_markup(chat_id: int, current_limit: int) -> InlineKeyboardMarkup:
    presets = [1, 2, 3, 5]
    row1 = [
        styled_button(
            text=f"{'✅ ' if current_limit == val else ''}{val}",
            style="success" if current_limit == val else "primary",
            callback_data=f"qlimit_set|{chat_id}|{val}",
        )
        for val in presets
    ]
    row2 = [
        styled_button(
            text=f"{'✅ ' if current_limit == 0 else '🔓 '}{small_caps('off (unlimited)')}",
            style="success" if current_limit == 0 else "danger",
            callback_data=f"qlimit_set|{chat_id}|0",
        ),
        styled_button(
            text=f"✖️ {small_caps('close')}",
            style="danger",
            callback_data="close",
        ),
    ]
    return InlineKeyboardMarkup([row1, row2])


def _dplay_markup(chat_id: int, enabled: bool) -> InlineKeyboardMarkup:
    if enabled:
        toggle_btn = styled_button(
            text=f"🚫 {small_caps('block duplicates (/dplay off)')}",
            style="danger",
            callback_data=f"dplay_set|{chat_id}|off",
        )
    else:
        toggle_btn = styled_button(
            text=f"✅ {small_caps('allow duplicates (/dplay on)')}",
            style="success",
            callback_data=f"dplay_set|{chat_id}|on",
        )
    return InlineKeyboardMarkup(
        [
            [toggle_btn],
            [
                styled_button(
                    text=f"✖️ {small_caps('close')}",
                    style="danger",
                    callback_data="close",
                )
            ],
        ]
    )


async def _execute_queuelimit(client, message: Message) -> None:
    chat_id = message.chat.id
    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await check_user_vc_rights(chat_id, getattr(from_user, "id", None), allow_authusers=False):
        return await message.reply_text(
            f"<blockquote>🚫 {small_caps('only group voice chat admins can change /queuelimit.')}</blockquote>",
            disable_web_page_preview=True,
        )

    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        current = await get_queuelimit(chat_id)
        return await message.reply_text(
            format_queuelimit_toggle_box(current, updated=False),
            reply_markup=_queuelimit_markup(chat_id, current),
            disable_web_page_preview=True,
        )

    parsed = parse_queuelimit_arg(args[1])
    if parsed is None:
        current = await get_queuelimit(chat_id)
        return await message.reply_text(
            f"<blockquote>⚠️ {small_caps('please enter a number between 1 and 25, or off.')}\n"
            f"<b>{small_caps('example')} :</b> <code>/queuelimit 2</code> · <code>/queuelimit off</code></blockquote>",
            reply_markup=_queuelimit_markup(chat_id, current),
            disable_web_page_preview=True,
        )

    saved = await set_queuelimit(chat_id, parsed)
    actor = await resolve_display_mention(chat_id, from_user)
    await message.reply_text(
        format_queuelimit_toggle_box(saved, updated=True, actor_mention=actor),
        reply_markup=_queuelimit_markup(chat_id, saved),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["queuelimit", "qlimit"]) & filters.group & ~BANNED_USERS)
async def queuelimit_command(client, message: Message):
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_queuelimit,
            allow_authusers=False,
        )
    await _execute_queuelimit(client, message)


@app.on_callback_query(filters.regex(r"^qlimit_set\|(-?\d+)\|(\d+)$") & ~BANNED_USERS)
async def cb_queuelimit_set(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    val = parse_queuelimit_arg(query.matches[0].group(2))
    if val is None:
        return await query.answer(small_caps("invalid queue limit."), show_alert=True)

    if not await check_user_vc_rights(chat_id, getattr(from_user, "id", None), allow_authusers=False):
        return await query.answer(
            small_caps("only group voice chat admins can change queue limit."),
            show_alert=True,
        )

    saved = await set_queuelimit(chat_id, val)
    actor = await resolve_display_mention(chat_id, from_user)
    await query.answer(
        small_caps("queue limit disabled (unlimited).")
        if saved == 0
        else small_caps(f"queue limit set to {saved} per user.")
    )
    try:
        await query.edit_message_text(
            format_queuelimit_toggle_box(saved, updated=True, actor_mention=actor),
            reply_markup=_queuelimit_markup(chat_id, saved),
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass


async def _execute_dplay(client, message: Message) -> None:
    chat_id = message.chat.id
    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await check_user_vc_rights(chat_id, getattr(from_user, "id", None), allow_authusers=False):
        return await message.reply_text(
            f"<blockquote>🚫 {small_caps('only group voice chat admins can change /dplay.')}</blockquote>",
            disable_web_page_preview=True,
        )

    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        enabled = await is_dplay_enabled(chat_id)
        return await message.reply_text(
            format_dplay_toggle_box(enabled, updated=False),
            reply_markup=_dplay_markup(chat_id, enabled),
            disable_web_page_preview=True,
        )

    parsed = parse_toggle_arg(args[1])
    if parsed is None:
        enabled = await is_dplay_enabled(chat_id)
        return await message.reply_text(
            format_dplay_toggle_box(enabled, updated=False),
            reply_markup=_dplay_markup(chat_id, enabled),
            disable_web_page_preview=True,
        )

    saved = await set_dplay_enabled(chat_id, parsed)
    actor = await resolve_display_mention(chat_id, from_user)
    await message.reply_text(
        format_dplay_toggle_box(saved, updated=True, actor_mention=actor),
        reply_markup=_dplay_markup(chat_id, saved),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["dplay", "dupplay"]) & filters.group & ~BANNED_USERS)
async def dplay_command(client, message: Message):
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_dplay,
            allow_authusers=False,
        )
    await _execute_dplay(client, message)


@app.on_callback_query(filters.regex(r"^dplay_set\|(-?\d+)\|(on|off)$") & ~BANNED_USERS)
async def cb_dplay_set(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    enabled = query.matches[0].group(2) == "on"

    if not await check_user_vc_rights(chat_id, getattr(from_user, "id", None), allow_authusers=False):
        return await query.answer(
            small_caps("only group voice chat admins can change duplicate play."),
            show_alert=True,
        )

    saved = await set_dplay_enabled(chat_id, enabled)
    actor = await resolve_display_mention(chat_id, from_user)
    await query.answer(
        small_caps("duplicate songs allowed!") if saved else small_caps("duplicate songs blocked!")
    )
    try:
        await query.edit_message_text(
            format_dplay_toggle_box(saved, updated=True, actor_mention=actor),
            reply_markup=_dplay_markup(chat_id, saved),
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass
