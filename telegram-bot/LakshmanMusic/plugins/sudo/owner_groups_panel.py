#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#
"""
Feature B: Active Joined Groups Panel (Public & Private) & Fresh Direct Join-Link Generator.

Owner & Sudo ONLY (silently ignores unauthorized commands, show_alert=True on callbacks).
"""

from __future__ import annotations

import asyncio
import html
import logging
import math
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from pyrogram import filters
from pyrogram.enums import ChatMemberStatus, ChatType
from pyrogram.errors import FloodWait, MessageNotModified
from pyrogram.types import CallbackQuery, ChatMemberUpdated, Message

import config
from LakshmanMusic import app, userbot
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import add_served_chat, get_active_chats, get_served_chats
from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
from LakshmanMusic.utils.invite_links import resolve_group_join_link
from LakshmanMusic.utils.rich_ui import edit_rich_panel, rich_button, send_rich_panel

LOGGER = logging.getLogger(__name__)

_PAGE_SIZE = 8
_CACHE_TTL_SECONDS = 90.0
_SCAN_LOCK = asyncio.Lock()
_CACHE_TS: float = 0.0
_CACHE_GROUPS: List[Dict[str, Any]] = []
_CACHE_DB_COUNT: int = 0
_KNOWN_SERVED_CHATS: Set[int] = set()

_ACTIVE_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.OWNER,
    ChatMemberStatus.RESTRICTED,
}
_ADMIN_STATUSES = {
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.OWNER,
}


def is_owner_or_sudo(user_id: Optional[int]) -> bool:
    if not user_id:
        return False
    return int(user_id) == int(config.OWNER_ID) or int(user_id) in SUDOERS


def invalidate_groups_cache() -> None:
    global _CACHE_TS
    _CACHE_TS = 0.0


def _extract_public_username(chat: Any) -> Optional[str]:
    uname = getattr(chat, "username", None)
    if uname:
        return str(uname).lstrip("@")
    for entry in (getattr(chat, "usernames", None) or []):
        if getattr(entry, "active", True) and getattr(entry, "username", None):
            return str(entry.username).lstrip("@")
    return None


def _short(text: str, max_len: int = 28) -> str:
    clean = (text or "Group").replace("\n", " ").strip()
    return clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Real-Time & Passive Group Discovery Trackers
# ---------------------------------------------------------------------------

@app.on_chat_member_updated(filters.group)
async def track_bot_membership_update(_, event: ChatMemberUpdated):
    try:
        new_m = getattr(event, "new_chat_member", None)
        if not new_m or not getattr(new_m, "user", None):
            return
        if int(new_m.user.id) != int(app.id):
            return
        status = getattr(new_m, "status", None)
        cid = int(event.chat.id)
        if status in _ACTIVE_STATUSES:
            _KNOWN_SERVED_CHATS.add(cid)
            await add_served_chat(cid)
            invalidate_groups_cache()
        elif status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
            _KNOWN_SERVED_CHATS.discard(cid)
            invalidate_groups_cache()
    except Exception as exc:
        LOGGER.debug("track_bot_membership_update skipped: %s", exc)


@app.on_message(filters.group, group=99)
async def passive_group_tracker(_, message: Message):
    try:
        cid = int(message.chat.id)
        if cid in _KNOWN_SERVED_CHATS:
            return
        _KNOWN_SERVED_CHATS.add(cid)
        await add_served_chat(cid)
        invalidate_groups_cache()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Multi-Source Scanner & Power Classification
# ---------------------------------------------------------------------------

def _get_started_assistants() -> List[Any]:
    clients = []
    for attr in ("one", "two", "three", "four", "five"):
        cfg_key = "STRING1" if attr == "one" else f"STRING{('two','three','four','five').index(attr)+2}"
        if getattr(config, cfg_key, None):
            ub = getattr(userbot, attr, None)
            if ub is not None and getattr(ub, "is_connected", False):
                clients.append(ub)
    return clients


async def _inspect_single_group(chat_id: int) -> Optional[Dict[str, Any]]:
    for attempt in range(2):
        try:
            chat = await app.get_chat(chat_id)
            if getattr(chat, "type", None) not in (ChatType.GROUP, ChatType.SUPERGROUP):
                return None
            member = await app.get_chat_member(chat_id, app.id)
            status = getattr(member, "status", None)
            if status not in _ACTIVE_STATUSES:
                return None

            is_owner = status == ChatMemberStatus.OWNER
            is_admin = status in _ADMIN_STATUSES
            priv = getattr(member, "privileges", None)
            can_vc = bool(is_owner or getattr(priv, "can_manage_video_chats", False))
            can_invite = bool(is_owner or getattr(priv, "can_invite_users", False))
            can_delete = bool(is_owner or getattr(priv, "can_delete_messages", False))

            username = _extract_public_username(chat)
            is_public = bool(username)
            existing_invite = str(getattr(chat, "invite_link", "") or "").strip()
            has_powers = bool(is_admin and can_vc and (can_invite or is_public))
            can_get_link = bool(can_invite or is_public or existing_invite)
            members_count = int(getattr(chat, "members_count", 0) or 0)
            title = str(getattr(chat, "title", None) or chat_id)

            return {
                "chat_id": int(chat_id),
                "title": title,
                "username": username,
                "is_public": is_public,
                "is_admin": is_admin,
                "can_vc": can_vc,
                "can_invite": can_invite,
                "can_delete": can_delete,
                "has_necessary_powers": has_powers,
                "can_get_join_link": can_get_link,
                "existing_invite_link": existing_invite,
                "members_count": members_count,
            }
        except FloodWait as fw:
            wait_s = int(getattr(fw, "value", 0) or 0)
            if attempt == 0 and 0 < wait_s <= 20:
                await asyncio.sleep(wait_s + 0.5)
                continue
            return None
        except Exception:
            return None
    return None


async def _scan_served_groups(force_refresh: bool = False) -> Tuple[List[Dict[str, Any]], int]:
    global _CACHE_TS, _CACHE_GROUPS, _CACHE_DB_COUNT

    now = time.monotonic()
    if not force_refresh and _CACHE_GROUPS and (now - _CACHE_TS) < _CACHE_TTL_SECONDS:
        return list(_CACHE_GROUPS), _CACHE_DB_COUNT

    async with _SCAN_LOCK:
        now = time.monotonic()
        if not force_refresh and _CACHE_GROUPS and (now - _CACHE_TS) < _CACHE_TTL_SECONDS:
            return list(_CACHE_GROUPS), _CACHE_DB_COUNT

        db_chats = await get_served_chats()
        db_ids: Set[int] = set()
        for row in db_chats:
            cid = row.get("chat_id") if isinstance(row, dict) else row
            if cid:
                db_ids.add(int(cid))
        _KNOWN_SERVED_CHATS.update(db_ids)

        candidate_ids: Set[int] = set(db_ids)
        try:
            candidate_ids.update(int(x) for x in await get_active_chats() if x)
        except Exception:
            pass

        # Backfill from assistant userbot dialogs (public + private groups)
        logger_id = int(getattr(config, "LOGGER_ID", 0) or 0)
        for ub in _get_started_assistants():
            try:
                async for dialog in ub.get_dialogs(limit=250):
                    d_chat = getattr(dialog, "chat", None)
                    if not d_chat:
                        continue
                    if getattr(d_chat, "type", None) not in (ChatType.GROUP, ChatType.SUPERGROUP):
                        continue
                    dcid = int(d_chat.id)
                    if logger_id and dcid == logger_id:
                        continue
                    candidate_ids.add(dcid)
            except Exception as exc:
                LOGGER.debug("Assistant dialog scan skipped: %s", exc)

        sem = asyncio.Semaphore(8)

        async def _guarded(cid: int) -> Optional[Dict[str, Any]]:
            async with sem:
                return await _inspect_single_group(cid)

        results = await asyncio.gather(*(_guarded(cid) for cid in candidate_ids), return_exceptions=True)
        groups: List[Dict[str, Any]] = []
        for item in results:
            if isinstance(item, dict):
                groups.append(item)
                if item["chat_id"] not in db_ids:
                    try:
                        await add_served_chat(item["chat_id"])
                        db_ids.add(item["chat_id"])
                        _KNOWN_SERVED_CHATS.add(item["chat_id"])
                    except Exception:
                        pass

        # Sort: full-power first, link-capable second, higher members_count, alphabetical
        groups.sort(
            key=lambda g: (
                0 if g["has_necessary_powers"] else 1,
                0 if g["can_get_join_link"] else 1,
                -int(g["members_count"]),
                g["title"].lower(),
            )
        )

        _CACHE_GROUPS = groups
        _CACHE_DB_COUNT = len(db_ids)
        _CACHE_TS = time.monotonic()
        return list(groups), _CACHE_DB_COUNT


# ---------------------------------------------------------------------------
# Rich HTML View Builders
# ---------------------------------------------------------------------------

async def build_groups_overview(page: int = 0, force_refresh: bool = False):
    groups, db_count = await _scan_served_groups(force_refresh=force_refresh)
    total = len(groups)
    total_pages = max(1, math.ceil(total / _PAGE_SIZE)) if total else 1
    page = max(0, min(page, total_pages - 1))

    full_power = sum(1 for g in groups if g["has_necessary_powers"])
    admin_count = sum(1 for g in groups if g["is_admin"])
    public_count = sum(1 for g in groups if g["is_public"])
    private_count = total - public_count
    link_ready = sum(1 for g in groups if g["can_get_join_link"])

    title = f"🌐 {sans_bold(f'Joined Groups ({total})')}"
    body = f"<i>{sans_bold_italic('Group Discovery')} — {small_caps('Public, private & direct join-link manager')}</i>"
    t_hdr = [small_caps("Metric"), small_caps("Count")]
    t_rows = [
        (f"⚡ {small_caps('Full Powers')}", f"<b>{full_power}</b>"),
        (f"🛡 {small_caps('Bot Admin')}", f"<b>{admin_count}</b>"),
        (f"🌐 {small_caps('Public / Private')}", f"<b>{public_count}</b> / <b>{private_count}</b>"),
        (f"🔗 {small_caps('Join Link Ready')}", f"<b>{link_ready}</b>"),
        (f"🗄 {small_caps('Active / DB')}", f"<code>{total}</code> / <code>{db_count}</code>"),
    ]
    quote_h = f"🌐 = Public | 🔗 = Private Link | 🔒 = No Invite Power | Page <b>{page + 1}/{total_pages}</b>"

    slice_groups = groups[page * _PAGE_SIZE : (page + 1) * _PAGE_SIZE]
    act_btns: List[List[Dict[str, Any]]] = []
    for g in slice_groups:
        icon = "🌐" if g["is_public"] else ("🔗" if g["can_get_join_link"] else "🔒")
        act_btns.append(
            [
                rich_button(
                    f"{icon} {_short(g['title'], 28)}",
                    callback_data=f"owner_group_info|{g['chat_id']}|{page}",
                    style="success" if g["can_get_join_link"] else "primary",
                )
            ]
        )

    prev_page = (page - 1) % total_pages
    next_page = (page + 1) % total_pages
    ctl_btns = [
        [
            rich_button("⬅️ Prev", callback_data=f"owner_groups_page|{prev_page}", style="primary"),
            rich_button(f"{page + 1} / {total_pages}", callback_data=f"owner_groups_page|{page}", style="primary"),
            rich_button("Next ➡️", callback_data=f"owner_groups_page|{next_page}", style="primary"),
        ],
        [
            rich_button(f"🔄 {small_caps('Refresh List')}", callback_data="owner_groups_refresh", style="success"),
            rich_button(f"⚙️ {small_caps('Owner Panel')}", callback_data="adm_home", style="primary"),
        ],
    ]
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


async def build_group_inspector_view(chat_id: int, page: int = 0):
    g = await _inspect_single_group(chat_id)
    if not g:
        return None
    yn = lambda ok: "✅ Yes" if ok else "❌ No"
    g_type = "Public" if g["is_public"] else "Private"
    title = f"{'🌐' if g['is_public'] else '🔒'} {sans_bold('Group Inspector')}"
    body = f"<i>{sans_bold_italic(g['title'][:42])}</i>"
    t_hdr = [small_caps("Field"), small_caps("Status")]
    t_rows = [
        (f"🏷 {small_caps('Title')}", f"<b>{html.escape(g['title'])}</b>"),
        (f"📂 {small_caps('Type')}", f"<b>{g_type}</b>"),
        (f"🆔 {small_caps('Chat ID')}", f"<code>{g['chat_id']}</code>"),
    ]
    if g["username"]:
        t_rows.append((f"🔗 {small_caps('Username')}", f"@{html.escape(g['username'])}"))
    t_rows.extend(
        [
            (f"👥 {small_caps('Members')}", f"<code>{g['members_count']}</code>"),
            (f"🛡 {small_caps('Admin Status')}", yn(g["is_admin"])),
            (f"🎙 {small_caps('Manage VCs')}", yn(g["can_vc"])),
            (f"➕ {small_caps('Invite / Add')}", yn(g["can_invite"])),
            (f"🗑 {small_caps('Delete Msgs')}", yn(g["can_delete"])),
        ]
    )
    act_btns: List[List[Dict[str, Any]]] = []
    if g["can_get_join_link"]:
        label = "🔗 Create Fresh Direct Link" if g["can_invite"] else "🔗 Get Group Link"
        act_btns.append(
            [
                rich_button(
                    label,
                    callback_data=f"owner_group_link|{g['chat_id']}|{page}",
                    style="success",
                )
            ]
        )
        quote_h = (
            "Fresh direct link bypasses 'Approve New Members' without revoking the group's primary link."
            if g["can_invite"]
            else "Bot lacks Invite Users permission — public/existing link will be shown."
        )
    else:
        quote_h = "Bot lacks Invite Users permission in this private group, so no join link can be generated."

    ctl_btns = [
        [
            rich_button(f"⬅️ {small_caps('Back to Groups')}", callback_data=f"owner_groups_page|{page}", style="primary"),
        ]
    ]
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


async def build_group_link_view(chat_id: int, page: int = 0):
    g = await _inspect_single_group(chat_id)
    if not g:
        return None
    link_info = await resolve_group_join_link(
        app,
        chat_id,
        username=g["username"],
        existing_invite_link=g["existing_invite_link"],
        can_invite=g["can_invite"],
    )
    g_type = "Public" if g["is_public"] else "Private"
    title = f"🔗 {sans_bold('Group Join Link')}"
    body = f"<i>{sans_bold_italic(g['title'][:42])}</i>"
    t_hdr = [small_caps("Field"), small_caps("Value")]
    t_rows = [
        (f"🏷 {small_caps('Group')}", f"<b>{html.escape(g['title'])}</b>"),
        (f"📂 {small_caps('Type')}", f"<b>{g_type}</b>"),
        (f"🆔 {small_caps('Chat ID')}", f"<code>{g['chat_id']}</code>"),
        (f"⚡ {small_caps('Link Mode')}", f"<b>{html.escape(link_info['mode'])}</b>"),
    ]
    if link_info["primary_link"]:
        t_rows.append((f"🔗 {small_caps('Primary')}", f"<code>{html.escape(link_info['primary_link'])}</code>"))
    if link_info["secondary_link"]:
        t_rows.append((f"🌐 {small_caps('Secondary')}", f"<code>{html.escape(link_info['secondary_link'])}</code>"))

    quote_h = html.escape(str(link_info.get("note") or ""))
    act_btns: List[List[Dict[str, Any]]] = []
    if link_info["primary_link"]:
        act_btns.append(
            [
                rich_button(
                    link_info["primary_label"],
                    url=link_info["primary_link"],
                    style="success",
                )
            ]
        )
    if link_info["secondary_link"]:
        act_btns.append(
            [
                rich_button(
                    link_info["secondary_label"],
                    url=link_info["secondary_link"],
                    style="primary",
                )
            ]
        )
    ctl_btns: List[List[Dict[str, Any]]] = []
    if link_info.get("can_regenerate"):
        ctl_btns.append(
            [
                rich_button(
                    "🔄 Generate New Fresh Link",
                    callback_data=f"owner_group_link|{g['chat_id']}|{page}",
                    style="primary",
                )
            ]
        )
    ctl_btns.append(
        [
            rich_button(f"⬅️ {small_caps('Back to Groups')}", callback_data=f"owner_groups_page|{page}", style="primary"),
        ]
    )
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


# ---------------------------------------------------------------------------
# Commands & Callback Router
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["ownergroups", "mygroups", "groupspanel"]) & filters.private)
async def cmd_owner_groups(client, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not is_owner_or_sudo(uid):
        return
    wait = await message.reply_text("🔎 Scanning active public & private groups...")
    t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=0, force_refresh=False)
    try:
        await wait.delete()
    except Exception:
        pass
    await send_rich_panel(
        message.chat.id,
        title=t,
        body_html=b,
        table_headers=t_hdr,
        table_rows=t_rows,
        quote_html=q_h,
        action_buttons=act,
        control_buttons=ctl,
        fallback_client=client,
    )


@app.on_callback_query(
    filters.regex(r"^owner_(groups_open|groups_refresh|groups_page\|.+|group_info\|.+|group_link\|.+)$")
)
async def cb_owner_groups(client, query: CallbackQuery):
    uid = query.from_user.id if query.from_user else None
    if not is_owner_or_sudo(uid):
        return await query.answer("Restricted to Bot Owner & Sudo users.", show_alert=True)

    data = str(query.data or "")
    chat_id = query.message.chat.id
    msg_id = query.message.id

    try:
        if data == "owner_groups_open":
            await query.answer("Loading groups...")
            t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=0, force_refresh=False)
            return await edit_rich_panel(
                chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
                table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
            )

        if data == "owner_groups_refresh":
            await query.answer("Scanning all groups live...")
            t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=0, force_refresh=True)
            return await edit_rich_panel(
                chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
                table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
            )

        if data.startswith("owner_groups_page|"):
            page_s = data.split("|", 1)[1]
            page = int(page_s) if page_s.isdigit() else 0
            await query.answer()
            t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=page, force_refresh=False)
            return await edit_rich_panel(
                chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
                table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
            )

        if data.startswith("owner_group_info|"):
            _, cid_s, page_s = data.split("|", 2)
            target_cid = int(cid_s)
            page = int(page_s) if page_s.isdigit() else 0
            view = await build_group_inspector_view(target_cid, page=page)
            if view is None:
                await query.answer("Group is no longer accessible.", show_alert=True)
                invalidate_groups_cache()
                t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=page, force_refresh=False)
            else:
                await query.answer()
                t, b, t_hdr, t_rows, q_h, act, ctl = view
            return await edit_rich_panel(
                chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
                table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
            )

        if data.startswith("owner_group_link|"):
            _, cid_s, page_s = data.split("|", 2)
            target_cid = int(cid_s)
            page = int(page_s) if page_s.isdigit() else 0
            await query.answer("Generating direct link...")
            view = await build_group_link_view(target_cid, page=page)
            if view is None:
                await query.answer("Group is no longer accessible.", show_alert=True)
                invalidate_groups_cache()
                t, b, t_hdr, t_rows, q_h, act, ctl = await build_groups_overview(page=page, force_refresh=False)
            else:
                t, b, t_hdr, t_rows, q_h, act, ctl = view
            return await edit_rich_panel(
                chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
                table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
            )
    except MessageNotModified:
        pass
    except Exception as exc:
        LOGGER.warning("cb_owner_groups(%s) failed: %s", data, exc)
        try:
            await query.answer("Action failed — check bot logs.", show_alert=True)
        except Exception:
            pass
