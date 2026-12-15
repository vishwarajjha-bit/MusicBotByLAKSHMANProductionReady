"""
1-Tap Inline Verification Callback Handler for Anonymous Group Admins.
"""

from __future__ import annotations

import logging

from pyrogram import filters
from pyrogram.types import CallbackQuery

from LakshmanMusic import app
from LakshmanMusic.utils.admin_rights import (
    VerifiedAnonymousMessage,
    check_user_vc_rights,
    consume_pending_anon_action,
    get_pending_anon_action,
)
from LakshmanMusic.utils.font import small_caps
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)


@app.on_callback_query(filters.regex(r"^anon_verify\|([A-Za-z0-9_-]+)$") & ~BANNED_USERS)
async def cb_anon_verify(client, query: CallbackQuery):
    if not query.from_user or not query.message or not query.message.chat:
        return

    token = query.matches[0].group(1)
    chat_id = query.message.chat.id

    entry = get_pending_anon_action(token, chat_id)
    if not entry:
        try:
            await query.answer(
                small_caps("verification expired or already used. please send the command again."),
                show_alert=True,
            )
        except Exception:
            pass
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    # Always perform a live Telegram rights check on the clicking admin
    req_right = getattr(entry, "required_right", "vc")
    if req_right == "change_info":
        from LakshmanMusic.utils.mplay_guard import (
            CHANGE_INFO_DENIED_TEXT,
            check_user_change_info_rights,
        )

        authorized = await check_user_change_info_rights(chat_id, query.from_user.id)
        if not authorized:
            try:
                await query.answer(CHANGE_INFO_DENIED_TEXT, show_alert=True)
            except Exception:
                pass
            return
    else:
        authorized = await check_user_vc_rights(
            chat_id,
            query.from_user.id,
            allow_authusers=entry.allow_authusers,
            use_cache=False,
        )
        if not authorized:
            try:
                await query.answer(
                    small_caps(
                        "only group admins with manage video chats permission can verify this command."
                    ),
                    show_alert=True,
                )
            except Exception:
                pass
            return

    # Atomically consume token to prevent double execution on rapid taps
    consumed = consume_pending_anon_action(token, chat_id)
    if not consumed:
        try:
            await query.answer(small_caps("already verified and executing."), show_alert=False)
        except Exception:
            pass
        return

    try:
        await query.answer(
            f"✅ {small_caps('verified! running')} {consumed.command_label}...",
            show_alert=False,
        )
    except Exception:
        pass

    try:
        await query.message.delete()
    except Exception:
        pass

    verified_msg = VerifiedAnonymousMessage(
        consumed.message,
        query.from_user,
        client=consumed.client or client,
    )
    try:
        await consumed.handler(consumed.client or client, verified_msg)
    except Exception as exc:
        LOGGER.warning(
            "Anonymous verified command %s failed in chat %s: %s",
            consumed.command_label,
            chat_id,
            exc,
        )


@app.on_callback_query(filters.regex(r"^anon_cancel\|([A-Za-z0-9_-]+)$") & ~BANNED_USERS)
async def cb_anon_cancel(client, query: CallbackQuery):
    if not query.from_user or not query.message or not query.message.chat:
        return

    token = query.matches[0].group(1)
    chat_id = query.message.chat.id

    entry = get_pending_anon_action(token, chat_id)
    if not entry:
        try:
            await query.answer(small_caps("already closed."), show_alert=False)
        except Exception:
            pass
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    req_right = getattr(entry, "required_right", "vc")
    if req_right == "change_info":
        from LakshmanMusic.utils.mplay_guard import (
            CHANGE_INFO_DENIED_TEXT,
            check_user_change_info_rights,
        )

        authorized = await check_user_change_info_rights(chat_id, query.from_user.id)
        if not authorized:
            try:
                await query.answer(CHANGE_INFO_DENIED_TEXT, show_alert=True)
            except Exception:
                pass
            return
    else:
        authorized = await check_user_vc_rights(
            chat_id,
            query.from_user.id,
            allow_authusers=entry.allow_authusers,
            use_cache=False,
        )
        if not authorized:
            try:
                await query.answer(
                    small_caps("only group admins with manage video chats permission can cancel this."),
                    show_alert=True,
                )
            except Exception:
                pass
            return

    consume_pending_anon_action(token, chat_id)
    try:
        await query.answer(small_caps("cancelled."), show_alert=False)
    except Exception:
        pass
    try:
        await query.message.delete()
    except Exception:
        pass
