"""
Per-group Music Play Toggle Plugin (`/mplay on | off`).

- Controlled strictly by Group Owner/Creator or Group Admins with `CanChangeInfo` (`can_change_info`)
  permission (plus Bot Owner), including 1-tap verification for Anonymous Group Admins.
- Regular admins without `CanChangeInfo` get a clear refusal notice.
- When turned OFF, `/play`, `/vplay`, `/cplay`, `/cvplay`, `/playforce`, `/vplayforce`, and Mini App
  play/queue actions are blocked with a premium quoted notice showing which admin disabled music and
  how to toggle it back ON/OFF.
- All other group features (VC Card, Joining Card, Invite Card, Stats, etc.) keep working normally.
"""

from __future__ import annotations

from pyrogram import filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.utils.admin_rights import (
    is_group_anonymous_message,
    prompt_anonymous_verification,
)
from LakshmanMusic.utils.database import get_mplay_status, set_mplay_status
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.mplay_guard import (
    CHANGE_INFO_DENIED_TEXT,
    check_user_change_info_rights,
    enforce_mplay_off_stop,
    format_mplay_actor_mention,
    format_mplay_permission_denied,
    format_mplay_toggle_box,
)
from LakshmanMusic.utils.vc_joining_card import parse_toggle_arg
from config import BANNED_USERS


def _build_mplay_toggle_markup(chat_id: int, enabled: bool) -> InlineKeyboardMarkup:
    if enabled:
        btn = styled_button(
            text=f"🔇 {small_caps('turn off music (/mplay off)')}",
            style="danger",
            callback_data=f"mplay_set|{chat_id}|off",
        )
    else:
        btn = styled_button(
            text=f"🎵 {small_caps('turn on music (/mplay on)')}",
            style="success",
            callback_data=f"mplay_set|{chat_id}|on",
        )
    return InlineKeyboardMarkup([[btn]])


async def _execute_mplay_toggle(client, message: Message) -> None:
    chat_id = message.chat.id
    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await check_user_change_info_rights(chat_id, getattr(from_user, "id", None)):
        await message.reply_text(
            format_mplay_permission_denied(),
            disable_web_page_preview=True,
        )
        return

    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        status = await get_mplay_status(chat_id)
        enabled = bool(status.get("enabled", True))
        await message.reply_text(
            format_mplay_toggle_box(
                enabled,
                updated=False,
                disabled_by_mention=status.get("disabled_by_mention"),
            ),
            reply_markup=_build_mplay_toggle_markup(chat_id, enabled),
            disable_web_page_preview=True,
        )
        return

    parsed = parse_toggle_arg(args[1])
    if parsed is None:
        status = await get_mplay_status(chat_id)
        enabled = bool(status.get("enabled", True))
        await message.reply_text(
            format_mplay_toggle_box(
                enabled,
                updated=False,
                disabled_by_mention=status.get("disabled_by_mention"),
            ),
            reply_markup=_build_mplay_toggle_markup(chat_id, enabled),
            disable_web_page_preview=True,
        )
        return

    actor_mention = format_mplay_actor_mention(from_user)
    actor_name = (
        "Anonymous Admin"
        if getattr(from_user, "is_anonymous_admin", False)
        else (getattr(from_user, "first_name", None) or getattr(from_user, "username", None) or "Group Admin")
    )
    await set_mplay_status(
        chat_id,
        parsed,
        actor_id=getattr(from_user, "id", None),
        actor_name=actor_name,
        actor_mention=actor_mention,
    )
    if not parsed:
        await enforce_mplay_off_stop(chat_id)
    await message.reply_text(
        format_mplay_toggle_box(
            parsed,
            updated=True,
            actor_mention=actor_mention,
            disabled_by_mention=None if parsed else actor_mention,
        ),
        reply_markup=_build_mplay_toggle_markup(chat_id, parsed),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["mplay"]) & filters.group & ~BANNED_USERS)
async def mplay_toggle_command(client, message: Message):
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_mplay_toggle,
            allow_authusers=False,
            required_right="change_info",
        )

    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await check_user_change_info_rights(message.chat.id, getattr(from_user, "id", None)):
        return await message.reply_text(
            format_mplay_permission_denied(),
            disable_web_page_preview=True,
        )

    await _execute_mplay_toggle(client, message)


@app.on_callback_query(filters.regex(r"^mplay_set\|(-?\d+)\|(on|off)$") & ~BANNED_USERS)
async def cb_mplay_toggle(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    mode = query.matches[0].group(2)

    if not await check_user_change_info_rights(chat_id, getattr(from_user, "id", None)):
        return await query.answer(
            CHANGE_INFO_DENIED_TEXT,
            show_alert=True,
        )

    enabled = mode == "on"
    actor_mention = format_mplay_actor_mention(from_user)
    actor_name = (
        getattr(from_user, "first_name", None)
        or getattr(from_user, "username", None)
        or "Group Admin"
    )
    await set_mplay_status(
        chat_id,
        enabled,
        actor_id=getattr(from_user, "id", None),
        actor_name=actor_name,
        actor_mention=actor_mention,
    )
    if not enabled:
        await enforce_mplay_off_stop(chat_id)
    await query.answer(
        small_caps("music playback enabled!") if enabled else small_caps("music playback disabled!")
    )

    try:
        await query.edit_message_text(
            format_mplay_toggle_box(
                enabled,
                updated=True,
                actor_mention=actor_mention,
                disabled_by_mention=None if enabled else actor_mention,
            ),
            reply_markup=_build_mplay_toggle_markup(chat_id, enabled),
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass
