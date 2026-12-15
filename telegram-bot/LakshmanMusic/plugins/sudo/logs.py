#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
from typing import Any, Optional

from pyrogram import Client, filters
from pyrogram.enums import ChatMemberStatus, ChatType
from pyrogram.types import ChatMemberUpdated, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.utils.database import add_served_chat
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.log_helpers import (
    build_log_button_specs,
    format_left_group_log_text,
    format_new_group_log_text,
    get_recent_chat_actor,
    remember_chat_actor,
    should_emit_log_event,
)
from config import LOGGER_ID as LOG_GROUP_ID


async def new_message(chat_id: int, message: str, reply_markup=None):
    await app.send_message(
        chat_id=chat_id,
        text=message,
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )


def _specs_to_markup(specs) -> Optional[InlineKeyboardMarkup]:
    if not specs:
        return None
    row = []
    for spec in specs:
        kwargs = {"style": spec.get("style", "primary")}
        if spec.get("user_id") is not None:
            kwargs["user_id"] = spec["user_id"]
        elif spec.get("url"):
            kwargs["url"] = spec["url"]
        else:
            continue
        row.append(styled_button(spec["text"], **kwargs))
    return InlineKeyboardMarkup([row]) if row else None


async def _resolve_actor_from_event_log(
    client: Client,
    chat_id: int,
    target_bot_id: int,
) -> Optional[Any]:
    """
    When an anonymous admin adds/removes the bot, message.from_user is None.
    Try reading the last few admin log entries (works when the bot has admin rights).
    """
    try:
        async for ev in client.get_chat_event_log(chat_id, limit=6):
            ev_user = getattr(ev, "user", None)
            if not ev_user or getattr(ev_user, "is_bot", False):
                continue
            # Match any recent member-join / privilege event involving our bot
            for attr in ("new_member", "old_member", "new_administrator", "old_administrator"):
                member_obj = getattr(ev, attr, None)
                m_user = getattr(member_obj, "user", None) if member_obj else None
                if m_user and getattr(m_user, "id", None) == target_bot_id:
                    return ev_user
    except Exception:
        pass
    return None


async def _resolve_group_invite_link(client: Client, chat) -> Optional[str]:
    if getattr(chat, "username", None):
        return f"https://t.me/{str(chat.username).lstrip('@')}"
    existing = getattr(chat, "invite_link", None)
    if existing:
        return str(existing)
    try:
        full_chat = await client.get_chat(chat.id)
        if getattr(full_chat, "invite_link", None):
            return str(full_chat.invite_link)
    except Exception:
        pass
    try:
        return str(await client.export_chat_invite_link(chat.id))
    except Exception:
        return None


async def _emit_new_group_log(
    client: Client,
    chat,
    actor_user: Optional[Any],
    wait_for_my_chat_member: bool = False,
) -> None:
    chat_id = chat.id
    if actor_user and getattr(actor_user, "id", None):
        remember_chat_actor("join", chat_id, actor_user)
    elif wait_for_my_chat_member:
        # Telegram sends my_chat_member (often carrying real from_user) alongside new_chat_members
        await asyncio.sleep(0.35)
        actor_user = get_recent_chat_actor("join", chat_id)

    if not should_emit_log_event("join", chat_id):
        return

    await add_served_chat(chat_id)

    if not actor_user:
        actor_user = get_recent_chat_actor("join", chat_id)
    if not actor_user:
        actor_user = await _resolve_actor_from_event_log(client, chat_id, app.id)

    try:
        chat_members = await client.get_chat_members_count(chat_id)
    except Exception:
        chat_members = "N/A"

    invite_link = await _resolve_group_invite_link(client, chat)
    am = format_new_group_log_text(
        chat_id=chat_id,
        chat_title=getattr(chat, "title", None),
        chat_username=getattr(chat, "username", None),
        chat_members=chat_members,
        actor_user=actor_user,
    )
    specs = build_log_button_specs(
        actor_user=actor_user,
        chat_title=getattr(chat, "title", None),
        chat_username=getattr(chat, "username", None),
        invite_link=invite_link,
        style="success",
    )
    reply_markup = _specs_to_markup(specs)
    try:
        await new_message(LOG_GROUP_ID, am, reply_markup)
    except Exception:
        # If Telegram rejects a user_id button (e.g. bot hasn't interacted with that user),
        # retry with the clickable Group link button so the log never loses its button!
        try:
            fallback_specs = build_log_button_specs(
                actor_user=None,
                chat_title=getattr(chat, "title", None),
                chat_username=getattr(chat, "username", None),
                invite_link=invite_link,
                style="success",
            )
            await new_message(LOG_GROUP_ID, am, _specs_to_markup(fallback_specs))
        except Exception:
            pass


async def _emit_left_group_log(
    client: Client,
    chat,
    actor_user: Optional[Any],
    wait_for_my_chat_member: bool = False,
) -> None:
    chat_id = chat.id
    if actor_user and getattr(actor_user, "id", None):
        remember_chat_actor("leave", chat_id, actor_user)
    elif wait_for_my_chat_member:
        await asyncio.sleep(0.35)
        actor_user = get_recent_chat_actor("leave", chat_id)

    if not should_emit_log_event("leave", chat_id):
        return

    if not actor_user:
        actor_user = get_recent_chat_actor("leave", chat_id)

    ambye = format_left_group_log_text(
        chat_id=chat_id,
        chat_title=getattr(chat, "title", None),
        chat_username=getattr(chat, "username", None),
        actor_user=actor_user,
    )
    specs = build_log_button_specs(
        actor_user=actor_user,
        chat_title=getattr(chat, "title", None),
        chat_username=getattr(chat, "username", None),
        invite_link=None,
        style="danger",
    )
    reply_markup = _specs_to_markup(specs)
    try:
        await new_message(LOG_GROUP_ID, ambye, reply_markup)
    except Exception:
        try:
            fallback_specs = build_log_button_specs(
                actor_user=None,
                chat_title=getattr(chat, "title", None),
                chat_username=getattr(chat, "username", None),
                invite_link=None,
                style="danger",
            )
            await new_message(LOG_GROUP_ID, ambye, _specs_to_markup(fallback_specs))
        except Exception:
            pass


@app.on_chat_member_updated()
async def on_bot_membership_changed(client: Client, update: ChatMemberUpdated):
    """
    Captures Telegram's my_chat_member update when the bot is added or removed.
    Crucial for Anonymous Admin adds: even when the group's new_chat_members service message
    has from_user=None, my_chat_member.from_user carries the real admin who added the bot!
    """
    chat = getattr(update, "chat", None)
    if not chat or getattr(chat, "type", None) not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    old_m = getattr(update, "old_chat_member", None)
    new_m = getattr(update, "new_chat_member", None)
    target_user = getattr(new_m, "user", None) or getattr(old_m, "user", None)
    if not target_user or getattr(target_user, "id", None) != app.id:
        return

    old_status = getattr(old_m, "status", None)
    new_status = getattr(new_m, "status", None)
    inactive_statuses = {None, ChatMemberStatus.LEFT, ChatMemberStatus.BANNED}
    active_statuses = {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.OWNER,
        ChatMemberStatus.RESTRICTED,
    }

    actor = getattr(update, "from_user", None)
    if old_status in inactive_statuses and new_status in active_statuses:
        if actor and getattr(actor, "id", None):
            remember_chat_actor("join", chat.id, actor)
        await _emit_new_group_log(client, chat, actor, wait_for_my_chat_member=False)
    elif old_status in active_statuses and new_status in inactive_statuses:
        if actor and getattr(actor, "id", None):
            remember_chat_actor("leave", chat.id, actor)
        await _emit_left_group_log(client, chat, actor, wait_for_my_chat_member=False)


@app.on_message(filters.new_chat_members, group=2)
async def on_new_chat_members(client: Client, message: Message):
    if app.id in [user.id for user in message.new_chat_members]:
        await _emit_new_group_log(
            client,
            message.chat,
            message.from_user,
            wait_for_my_chat_member=(message.from_user is None),
        )


@app.on_message(filters.left_chat_member, group=2)
async def on_left_chat_member(client: Client, message: Message):
    if app.id == message.left_chat_member.id:
        await _emit_left_group_log(
            client,
            message.chat,
            message.from_user,
            wait_for_my_chat_member=(message.from_user is None),
        )
