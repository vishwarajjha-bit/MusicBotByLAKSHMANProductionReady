#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#
"""
Feature A: Active VC Checker & Live Active VCs Rich Dashboard (Owner/Sudo Only).

Commands:
- /ac
- /activevc, /activevoice, /activevoices
- /activev, /activevideo, /activevideos

Callbacks:
- owner_live_vcs
- owner_vc_inspect|{chat_id}
- owner_vc_stop|{chat_id}
"""

from __future__ import annotations

import html
import logging
from typing import Any, Dict, List, Optional, Tuple

from pyrogram import filters
from pyrogram.types import CallbackQuery, Message
from unidecode import unidecode

import config
from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.core.userbot import assistantids
from LakshmanMusic.misc import SUDOERS, db
from LakshmanMusic.utils.database import (
    get_active_chats,
    get_active_video_chats,
    group_assistant,
    is_active_video_chat,
    remove_active_chat,
    remove_active_video_chat,
)
from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
from LakshmanMusic.utils.rich_ui import edit_rich_panel, rich_button, send_rich_panel
from LakshmanMusic.utils.vc_features import sleep_timer_manager

LOGGER = logging.getLogger(__name__)
_MAX_DASHBOARD_ROWS = 15


def is_owner_or_sudo(user_id: Optional[int]) -> bool:
    if not user_id:
        return False
    return int(user_id) == int(config.OWNER_ID) or int(user_id) in SUDOERS


def _extract_public_username(chat: Any) -> Optional[str]:
    uname = getattr(chat, "username", None)
    if uname:
        return str(uname).lstrip("@")
    usernames = getattr(chat, "usernames", None) or []
    for entry in usernames:
        if getattr(entry, "active", True) and getattr(entry, "username", None):
            return str(entry.username).lstrip("@")
    return None


def _short_title(title: str, max_len: int = 22) -> str:
    clean = (title or "Unknown").replace("\n", " ").strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def _format_sleep_info(chat_id: int) -> Optional[str]:
    try:
        st = sleep_timer_manager.get_status(chat_id)
    except Exception:
        return None
    if not st:
        return None
    if st.get("mode") == "time":
        rem = max(0, int(st.get("remaining_seconds") or 0))
        mins, secs = divmod(rem, 60)
        hrs, mins = divmod(mins, 60)
        if hrs:
            return f"{hrs}h {mins}m left"
        return f"{mins}m {secs}s left"
    songs = int(st.get("remaining_songs") or 0)
    return f"{songs} song(s) left"


async def _get_human_listener_count(chat_id: int) -> str:
    """Count active VC participants excluding our assistant userbot account(s)."""
    try:
        assistant = await group_assistant(Lakshman, chat_id)
        if assistant is None or not hasattr(assistant, "get_participants"):
            return "?"
        participants = await assistant.get_participants(chat_id)
        if participants is None:
            return "?"
        own_ids = {int(x) for x in assistantids if x}
        count = 0
        for p in participants:
            uid = getattr(p, "user_id", None)
            if uid is not None and int(uid) in own_ids:
                continue
            count += 1
        return str(count)
    except Exception:
        return "?"


async def _collect_vc_snapshot(chat_id: int) -> Optional[Dict[str, Any]]:
    try:
        chat = await app.get_chat(chat_id)
        group_title = str(getattr(chat, "title", None) or chat_id)
    except Exception:
        await remove_active_chat(chat_id)
        await remove_active_video_chat(chat_id)
        return None

    queue = db.get(chat_id) or []
    cur = queue[0] if queue else {}
    track_title = str(cur.get("title") or "Live Stream").strip()
    duration = str(cur.get("dur") or "Live").strip()
    requester = str(cur.get("by") or "Unknown").strip()
    queue_len = max(0, len(queue) - 1)
    is_video = bool(await is_active_video_chat(chat_id))
    listeners = await _get_human_listener_count(chat_id)
    sleep_info = _format_sleep_info(chat_id)

    return {
        "chat_id": int(chat_id),
        "group_title": group_title,
        "username": _extract_public_username(chat),
        "track_title": track_title,
        "duration": duration,
        "requester": requester,
        "queue_len": queue_len,
        "is_video": is_video,
        "listeners": listeners,
        "sleep_info": sleep_info,
    }


async def build_live_vcs_dashboard() -> Tuple[str, str, List[str], List[Tuple[str, str]], str, List[List[Dict[str, Any]]], List[List[Dict[str, Any]]]]:
    raw_ids = list(dict.fromkeys(await get_active_chats()))
    snapshots: List[Dict[str, Any]] = []
    for cid in raw_ids:
        snap = await _collect_vc_snapshot(int(cid))
        if snap is not None:
            snapshots.append(snap)

    total = len(snapshots)
    title = f"🎙 {sans_bold(f'LIVE ACTIVE VOICE CHATS ({total})')}"

    if not snapshots:
        body = f"<i>{sans_bold_italic('Voice Chat Monitor')} — {small_caps('No active voice chats running')}</i>"
        t_hdr = [small_caps("Status"), small_caps("Value")]
        t_rows = [(f"🎵 {small_caps('Active VCs')}", "<code>0</code>")]
        quote_h = "No active voice chats running right now. Tap Refresh to scan again."
        act_btns: List[List[Dict[str, Any]]] = []
        ctl_btns = [
            [
                rich_button(f"🔄 {small_caps('Refresh')}", callback_data="owner_live_vcs", style="success"),
                rich_button(f"⬅️ {small_caps('Owner Panel')}", callback_data="adm_home", style="primary"),
            ]
        ]
        return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns

    shown = snapshots[:_MAX_DASHBOARD_ROWS]
    summary_lines: List[str] = []
    t_rows: List[Tuple[str, str]] = []
    act_btns = []

    for idx, s in enumerate(shown, start=1):
        mode_icon = "🎬" if s["is_video"] else "🎵"
        safe_gtitle = html.escape(s["group_title"])
        safe_track = html.escape(_short_title(s["track_title"], 30))
        summary_lines.append(
            f"<b>{idx}.</b> {mode_icon} {safe_gtitle} (<code>{s['listeners']}</code> 👥)\n"
            f"   ♪ {safe_track} [<code>+{s['queue_len']}</code> queued]"
        )
        t_rows.append(
            (
                f"{idx}. {mode_icon} {html.escape(_short_title(s['group_title'], 20))}",
                f"👥 <b>{s['listeners']}</b> · +{s['queue_len']} q",
            )
        )
        act_btns.append(
            [
                rich_button(
                    f"{idx}. {mode_icon} {_short_title(s['group_title'], 20)}",
                    callback_data=f"owner_vc_inspect|{s['chat_id']}",
                    style="primary",
                ),
                rich_button(
                    "🛑 Stop",
                    callback_data=f"owner_vc_stop|{s['chat_id']}",
                    style="danger",
                ),
            ]
        )

    body = "\n".join(summary_lines)
    t_hdr = [small_caps("Group"), small_caps("Live")]
    quote_h = (
        f"Showing first <b>{len(shown)}</b> of <b>{total}</b> active VCs. Tap a group to inspect or Stop to end remotely."
        if total > _MAX_DASHBOARD_ROWS
        else "Tap a group row to inspect live details, or Stop to end the stream remotely."
    )
    ctl_btns = [
        [
            rich_button(f"🔄 {small_caps('Refresh')}", callback_data="owner_live_vcs", style="success"),
            rich_button(f"⬅️ {small_caps('Owner Panel')}", callback_data="adm_home", style="primary"),
        ]
    ]
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


async def build_vc_inspector_view(chat_id: int) -> Optional[Tuple[str, str, List[str], List[Tuple[str, str]], str, List[List[Dict[str, Any]]], List[List[Dict[str, Any]]]]]:
    active_ids = set(await get_active_chats())
    if int(chat_id) not in active_ids:
        return None
    snap = await _collect_vc_snapshot(int(chat_id))
    if not snap:
        return None

    mode_label = "video stream" if snap["is_video"] else "audio stream"
    mode_icon = "🎬" if snap["is_video"] else "🎵"
    title = f"{mode_icon} {sans_bold('Live VC Inspector')}"
    body = f"<i>{sans_bold_italic(snap['group_title'][:40])}</i>"

    t_hdr = [small_caps("Field"), small_caps("Value")]
    t_rows: List[Tuple[str, str]] = [
        (f"🏷 {small_caps('Group')}", f"<b>{html.escape(snap['group_title'])}</b>"),
        (f"🆔 {small_caps('Chat ID')}", f"<code>{snap['chat_id']}</code>"),
        (f"{mode_icon} {small_caps('Mode')}", f"<b>{mode_label}</b>"),
        (f"👥 {small_caps('Listeners')}", f"<b>{snap['listeners']}</b>"),
        (f"♪ {small_caps('Now Playing')}", html.escape(_short_title(snap["track_title"], 44))),
        (f"⏱ {small_caps('Duration')}", f"<code>{html.escape(snap['duration'])}</code>"),
        (f"🙋 {small_caps('Requested By')}", html.escape(_short_title(snap["requester"], 28))),
        (f"📜 {small_caps('Up Next')}", f"<code>+{snap['queue_len']}</code> track(s)"),
    ]
    if snap.get("sleep_info"):
        t_rows.append((f"😴 {small_caps('Sleep Timer')}", f"<code>{html.escape(snap['sleep_info'])}</code>"))

    quote_h = "Use Force Stop below to immediately end the Voice Chat and notify the group."
    act_btns = [
        [
            rich_button(
                f"🛑 {small_caps('Force Stop This VC')}",
                callback_data=f"owner_vc_stop|{snap['chat_id']}",
                style="danger",
            ),
        ]
    ]
    ctl_btns = [
        [
            rich_button(f"🔄 {small_caps('Refresh')}", callback_data=f"owner_vc_inspect|{snap['chat_id']}", style="primary"),
            rich_button(f"⬅️ {small_caps('All Live VCs')}", callback_data="owner_live_vcs", style="primary"),
        ]
    ]
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


# ---------------------------------------------------------------------------
# Owner / Sudo Text Commands (silently ignore unauthorized users)
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["ac"]))
async def active_vc_count(_, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not is_owner_or_sudo(uid):
        return
    achats = len(await get_active_chats())
    vchats = len(await get_active_video_chats())
    await message.reply_text(
        f"<b>» {small_caps('active voice chats')}:</b>\n\n"
        f"🎙 {small_caps('voice')}: <code>{achats}</code>\n"
        f"🎬 {small_caps('video')}: <code>{vchats}</code>",
        reply_markup=None,
    )


@app.on_message(filters.command(["activevc", "activevoice", "activevoices"]))
async def activevc(client, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not is_owner_or_sudo(uid):
        return
    mystic = await message.reply_text("» ɢᴇᴛᴛɪɴɢ ᴀᴄᴛɪᴠᴇ ᴠᴏɪᴄᴇ ᴄʜᴀᴛs ʟɪsᴛ...")
    served_chats = list(await get_active_chats())
    text = ""
    j = 0
    for x in served_chats:
        try:
            chat = await app.get_chat(x)
            title = chat.title or str(x)
            uname = _extract_public_username(chat)
        except Exception:
            await remove_active_chat(x)
            continue
        safe_title = html.escape(unidecode(title).upper())
        if uname:
            text += f'<b>{j + 1}.</b> <a href="https://t.me/{uname}">{safe_title}</a> [<code>{x}</code>]\n'
        else:
            text += f"<b>{j + 1}.</b> {safe_title} [<code>{x}</code>]\n"
        j += 1
    if not text:
        await mystic.edit_text(f"» ɴᴏ ᴀᴄᴛɪᴠᴇ ᴠᴏɪᴄᴇ ᴄʜᴀᴛs ᴏɴ {app.mention}.")
    else:
        await mystic.edit_text(
            f"<b>» {small_caps('list of currently active voice chats')} ({j}):</b>\n\n{text}",
            disable_web_page_preview=True,
        )


@app.on_message(filters.command(["activev", "activevideo", "activevideos"]))
async def activevi_(client, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not is_owner_or_sudo(uid):
        return
    mystic = await message.reply_text("» ɢᴇᴛᴛɪɴɢ ᴀᴄᴛɪᴠᴇ ᴠɪᴅᴇᴏ ᴄʜᴀᴛs ʟɪsᴛ...")
    served_chats = list(await get_active_video_chats())
    text = ""
    j = 0
    for x in served_chats:
        try:
            chat = await app.get_chat(x)
            title = chat.title or str(x)
            uname = _extract_public_username(chat)
        except Exception:
            await remove_active_video_chat(x)
            continue
        safe_title = html.escape(unidecode(title).upper())
        if uname:
            text += f'<b>{j + 1}.</b> <a href="https://t.me/{uname}">{safe_title}</a> [<code>{x}</code>]\n'
        else:
            text += f"<b>{j + 1}.</b> {safe_title} [<code>{x}</code>]\n"
        j += 1
    if not text:
        await mystic.edit_text(f"» ɴᴏ ᴀᴄᴛɪᴠᴇ ᴠɪᴅᴇᴏ ᴄʜᴀᴛs ᴏɴ {app.mention}.")
    else:
        await mystic.edit_text(
            f"<b>» {small_caps('list of currently active video chats')} ({j}):</b>\n\n{text}",
            disable_web_page_preview=True,
        )


# ---------------------------------------------------------------------------
# Owner / Sudo Inline Callbacks
# ---------------------------------------------------------------------------

@app.on_callback_query(filters.regex(r"^owner_(live_vcs|vc_inspect\|.+|vc_stop\|.+)$"))
async def cb_owner_live_vcs(client, query: CallbackQuery):
    uid = query.from_user.id if query.from_user else None
    if not is_owner_or_sudo(uid):
        return await query.answer("Restricted to Bot Owner & Sudo users.", show_alert=True)

    data = str(query.data or "")
    chat_id = query.message.chat.id
    msg_id = query.message.id

    if data == "owner_live_vcs":
        await query.answer()
        t, b, t_hdr, t_rows, q_h, act, ctl = await build_live_vcs_dashboard()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=q_h,
            action_buttons=act,
            control_buttons=ctl,
        )

    if data.startswith("owner_vc_inspect|"):
        raw_cid = data.split("|", 1)[1]
        try:
            target_cid = int(raw_cid)
        except ValueError:
            return await query.answer("Invalid chat ID.", show_alert=True)
        view = await build_vc_inspector_view(target_cid)
        if view is None:
            await query.answer("That Voice Chat has already ended.", show_alert=True)
            t, b, t_hdr, t_rows, q_h, act, ctl = await build_live_vcs_dashboard()
            return await edit_rich_panel(
                chat_id,
                msg_id,
                title=t,
                body_html=b,
                table_headers=t_hdr,
                table_rows=t_rows,
                quote_html=q_h,
                action_buttons=act,
                control_buttons=ctl,
            )
        await query.answer()
        t, b, t_hdr, t_rows, q_h, act, ctl = view
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=q_h,
            action_buttons=act,
            control_buttons=ctl,
        )

    if data.startswith("owner_vc_stop|"):
        raw_cid = data.split("|", 1)[1]
        try:
            target_cid = int(raw_cid)
        except ValueError:
            return await query.answer("Invalid chat ID.", show_alert=True)
        try:
            await Lakshman.stop_stream(target_cid)
        except Exception as exc:
            LOGGER.debug("Remote stop_stream(%s) skipped: %s", target_cid, exc)
        await remove_active_chat(target_cid)
        await remove_active_video_chat(target_cid)
        try:
            await app.send_message(
                target_cid,
                "🛑 <b>Stream ended remotely by the bot owner.</b>",
                disable_web_page_preview=True,
            )
        except Exception:
            pass
        await query.answer(f"Stopped VC {target_cid} ✅", show_alert=True)
        t, b, t_hdr, t_rows, q_h, act, ctl = await build_live_vcs_dashboard()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=q_h,
            action_buttons=act,
            control_buttons=ctl,
        )
