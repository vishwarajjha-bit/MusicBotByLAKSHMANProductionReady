"""
Owner/Sudo DM Link Manager with Bot API 10.1+ Rich HTML UI.

Manages the 3 dynamic URL button slots stored in MongoDB (`mongodb.owner_links`):
  - Updates     (customizable label + URL)
  - Support     (customizable label + URL)
  - Custom Link (customizable label + URL — e.g. 👤 Owner | @username)

Zero `.env` edits, zero bot restarts, zero DB queries per `/start`.
"""

from __future__ import annotations

import html
from typing import Dict, List, Optional, Tuple

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import (
    DEFAULT_LABELS,
    clear_all_owner_links,
    get_owner_links,
    parse_label_and_url,
    set_owner_link,
)
from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel

# Per-user interactive link edit state: {user_id: "updates" | "support" | "custom"}
# Exposed so other private text listeners can yield when _PENDING_SLOT.get(user_id) is set.
_PENDING_SLOT: Dict[int, str] = {}

_SLOT_TITLES = {
    "updates": ("📢", "updates"),
    "support": ("💬", "support"),
    "custom": ("🔗", "custom button"),
}


def _is_owner_or_sudo(user_id: Optional[int]) -> bool:
    if not user_id:
        return False
    return int(user_id) == int(config.OWNER_ID) or int(user_id) in SUDOERS


def _clear_competing_admin_state(user_id: int) -> None:
    try:
        from LakshmanMusic.plugins.bot.admin_panel import clear_admin_pending_state

        clear_admin_pending_state(user_id)
    except Exception:
        pass


def _status_text() -> str:
    links = get_owner_links()

    def fmt(slot: str, title: str) -> str:
        url = (links.get(f"{slot}_url") or "").strip()
        label = (links.get(f"{slot}_label") or DEFAULT_LABELS[slot]).strip()
        if url:
            return f"• <b>{small_caps(title)} :</b> <code>{html.escape(label)}</code> → {html.escape(url)}"
        return f"• <b>{small_caps(title)} :</b> <i>{small_caps('hidden (not set)')}</i>"

    return (
        f"🔗 <b>{sans_bold('BOT LINK BUTTONS')}</b>\n\n"
        f"{fmt('updates', 'updates')}\n"
        f"{fmt('support', 'support')}\n"
        f"{fmt('custom', 'custom button')}\n\n"
        f"<i>{small_caps('formats')} :</i> <code>https://t.me/...</code> | <code>@username</code> | "
        f"<code>Title | URL</code> | <code>off</code>\n"
        f"<i>{small_caps('quick commands')} :</i> <code>/setupdates</code> · "
        f"<code>/setsupport</code> · <code>/setcustom</code>"
    )


def _panel_payload() -> Tuple[str, str, List[str], List[Tuple[str, str]], str, list, list]:
    links = get_owner_links()
    table_rows = [
        (
            f"{emoji} {small_caps(label_key)}",
            (
                f"<code>{html.escape((links.get(f'{slot}_label') or DEFAULT_LABELS[slot]).strip())}</code> → "
                f"<a href=\"{html.escape(links[f'{slot}_url'].strip(), quote=True)}\">"
                f"{html.escape(links[f'{slot}_url'].strip())}</a>"
                if (links.get(f"{slot}_url") or "").strip()
                else f"<i>{small_caps('hidden (not set)')}</i>"
            ),
        )
        for slot, (emoji, label_key) in _SLOT_TITLES.items()
    ]

    on_txt = small_caps("on")
    off_txt = small_caps("off")
    action_buttons = [
        [
            styled_button(
                text=f"📢 {small_caps('updates')} ({on_txt if links.get('updates_url') else off_txt})",
                style="success" if links.get("updates_url") else "danger",
                callback_data="owner_edit_updates",
            ),
            styled_button(
                text=f"💬 {small_caps('support')} ({on_txt if links.get('support_url') else off_txt})",
                style="success" if links.get("support_url") else "danger",
                callback_data="owner_edit_support",
            ),
        ],
        [
            styled_button(
                text=f"🔗 {small_caps('custom button')} ({on_txt if links.get('custom_url') else off_txt})",
                style="success" if links.get("custom_url") else "danger",
                callback_data="owner_edit_custom",
            ),
        ],
    ]
    control_buttons = [
        [
            styled_button(
                text=f"🗑 {small_caps('hide all links')}",
                style="danger",
                callback_data="owner_clear_links",
            ),
            styled_button(
                text=f"🔄 {small_caps('refresh')}",
                style="primary",
                callback_data="owner_links_menu",
            ),
        ],
        [
            styled_button(
                text=f"⚡ {small_caps('admin panel')}",
                style="primary",
                callback_data="adm_home",
            ),
            styled_button(
                text=f"⬅️ {small_caps('start menu')}",
                style="primary",
                callback_data="settingsback_helper",
            ),
        ],
    ]

    title = f"🔗 {sans_bold('Owner Links Manager')}"
    body_html = (
        f"<i>{sans_bold_italic('Live Buttons')} — "
        f"{small_caps('Edit, rename or hide /start links with zero restarts.')}</i>"
    )
    table_headers = [small_caps("Slot"), small_caps("Button & URL")]
    quote_html = (
        f"💡 {small_caps('Formats')} : <code>https://t.me/...</code> · <code>@username</code> · "
        f"<code>Title | URL</code> · <code>off</code>\n"
        f"⚡ {small_caps('Commands')} : <code>/setupdates</code> · <code>/setsupport</code> · "
        f"<code>/setcustom 👤 Owner | @username</code>"
    )
    return title, body_html, table_headers, table_rows, quote_html, action_buttons, control_buttons


def _manager_keyboard() -> InlineKeyboardMarkup:
    _, _, _, _, _, action_buttons, control_buttons = _panel_payload()
    return InlineKeyboardMarkup(action_buttons + control_buttons)


def _cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[styled_button(text=f"❌ {small_caps('cancel')}", style="danger", callback_data="owner_cancel_edit")]]
    )


async def _send_manager_panel(client, message: Message, *, notice_html: str = "") -> None:
    title, body_html, table_headers, table_rows, quote_html, action_buttons, control_buttons = _panel_payload()
    merged_body = f"{notice_html}\n{body_html}" if notice_html else body_html
    res = await send_rich_panel(
        message.chat.id,
        title=title,
        body_html=merged_body,
        table_headers=table_headers,
        table_rows=table_rows,
        quote_html=quote_html,
        action_buttons=action_buttons,
        control_buttons=control_buttons,
        heading_level=1,
        typing_effect=False,
        fallback_client=client,
    )
    if not res.get("ok"):
        prefix = f"{notice_html}\n\n" if notice_html else ""
        await message.reply_text(
            f"{prefix}{_status_text()}",
            reply_markup=_manager_keyboard(),
            disable_web_page_preview=True,
        )


async def _edit_manager_panel(query: CallbackQuery, *, notice_html: str = "") -> None:
    title, body_html, table_headers, table_rows, quote_html, action_buttons, control_buttons = _panel_payload()
    merged_body = f"{notice_html}\n{body_html}" if notice_html else body_html
    res = await edit_rich_panel(
        query.message.chat.id,
        query.message.id,
        title=title,
        body_html=merged_body,
        table_headers=table_headers,
        table_rows=table_rows,
        quote_html=quote_html,
        action_buttons=action_buttons,
        control_buttons=control_buttons,
        heading_level=1,
    )
    if not res.get("ok"):
        prefix = f"{notice_html}\n\n" if notice_html else ""
        await query.edit_message_text(
            f"{prefix}{_status_text()}",
            reply_markup=_manager_keyboard(),
            disable_web_page_preview=True,
        )


def _format_saved_notice(slot: str, url: str, label: str) -> str:
    _, slot_title = _SLOT_TITLES[slot]
    if not url:
        return f"✅ <b>{sans_bold(slot_title.upper())}</b> — <i>{small_caps('button has been hidden.')}</i>"
    return (
        f"✅ <b>{sans_bold(slot_title.upper())} {small_caps('updated')}</b> — "
        f"<code>{html.escape(label)}</code> → {html.escape(url)}"
    )


def _edit_prompt_payload(slot: str) -> Tuple[str, str, str]:
    emoji, slot_title = _SLOT_TITLES[slot]
    example_label = "👤 Owner | @username" if slot == "custom" else ("My Updates | @mychannel" if slot == "updates" else "Help Chat | @supportchat")
    title = f"✏️ {sans_bold(f'Edit {slot_title.title()} Button')}"
    body_html = (
        f"{emoji} {small_caps('Send the new link or username in DM right now:')}\n\n"
        f"• {small_caps('Link / Handle')} : <code>@mychannel</code> · <code>https://t.me/mygroup</code>\n"
        f"• {small_caps('With Custom Title')} : <code>{html.escape(example_label)}</code>\n"
        f"• {small_caps('Hide Button')} : <code>off</code>"
    )
    quote_html = f"💡 {small_caps('Updates apply live across /start, group panels & settings with zero restart.')}"
    return title, body_html, quote_html


# ---------------------------------------------------------------------------
# Commands (Private, Owner / Sudo only — unauthorized silently ignored)
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["links", "ownersettings", "setlinks", "ownerpanel"]) & filters.private)
async def bot_links_command(client, message: Message):
    if not message.from_user or not _is_owner_or_sudo(message.from_user.id):
        return
    uid = int(message.from_user.id)
    _PENDING_SLOT.pop(uid, None)
    _clear_competing_admin_state(uid)
    await _send_manager_panel(client, message)


async def _handle_quick_set(client, message: Message, slot: str):
    if not message.from_user or not _is_owner_or_sudo(message.from_user.id):
        return
    uid = int(message.from_user.id)
    _PENDING_SLOT.pop(uid, None)
    _clear_competing_admin_state(uid)

    parts = (message.text or "").split(None, 1)
    if len(parts) < 2:
        cmd_name = parts[0].lstrip("/") if parts else f"set{slot}"
        title = f"ℹ️ {sans_bold(f'/{cmd_name} Usage')}"
        body_html = (
            f"» <b>{small_caps('syntax')} :</b> <code>/{html.escape(cmd_name)} &lt;url | @username | Title | URL | off&gt;</code>\n"
            f"» <b>{small_caps('examples')} :</b>\n"
            f"  • <code>/{html.escape(cmd_name)} @mychannel</code>\n"
            f"  • <code>/{html.escape(cmd_name)} 👤 Owner | @username</code>\n"
            f"  • <code>/{html.escape(cmd_name)} off</code>"
        )
        res = await send_rich_panel(
            message.chat.id,
            title=title,
            body_html=body_html,
            action_buttons=[
                [styled_button(text=f"🔗 {small_caps('open links manager')}", style="primary", callback_data="owner_links_menu")]
            ],
            heading_level=2,
            typing_effect=False,
            fallback_client=client,
        )
        if not res.get("ok"):
            await message.reply_text(
                f"<b>{title}</b>\n\n{body_html}",
                disable_web_page_preview=True,
            )
        return

    url, label = parse_label_and_url(parts[1], DEFAULT_LABELS[slot])
    if url is None:
        title = f"❌ {sans_bold('Invalid Link Format')}"
        body_html = (
            f"{small_caps('Please send a valid URL, @username,')} "
            f"<code>Title | URL</code> {small_caps('or')} <code>off</code>."
        )
        res = await send_rich_panel(
            message.chat.id,
            title=title,
            body_html=body_html,
            heading_level=2,
            typing_effect=False,
            fallback_client=client,
        )
        if not res.get("ok"):
            await message.reply_text(f"<b>{title}</b>\n\n{body_html}")
        return

    clean_label = (label or DEFAULT_LABELS[slot]).strip()[:32] or DEFAULT_LABELS[slot]
    await set_owner_link(slot, url, clean_label)
    await _send_manager_panel(client, message, notice_html=_format_saved_notice(slot, url, clean_label))


@app.on_message(filters.command(["setupdates"]) & filters.private)
async def cmd_set_updates(client, message: Message):
    await _handle_quick_set(client, message, "updates")


@app.on_message(filters.command(["setsupport"]) & filters.private)
async def cmd_set_support(client, message: Message):
    await _handle_quick_set(client, message, "support")


@app.on_message(filters.command(["setcustom"]) & filters.private)
async def cmd_set_custom(client, message: Message):
    await _handle_quick_set(client, message, "custom")


# ---------------------------------------------------------------------------
# Callback Handlers (Owner / Sudo only — alert shown to unauthorized users)
# ---------------------------------------------------------------------------

@app.on_callback_query(filters.regex(r"^owner_links_menu$"))
async def cb_owner_links_menu(client, query: CallbackQuery):
    if not query.from_user or not _is_owner_or_sudo(query.from_user.id):
        return await query.answer(small_caps("owner/sudo only."), show_alert=True)
    uid = int(query.from_user.id)
    _PENDING_SLOT.pop(uid, None)
    _clear_competing_admin_state(uid)
    await query.answer()
    await _edit_manager_panel(query)


@app.on_callback_query(filters.regex(r"^owner_edit_(updates|support|custom)$"))
async def cb_owner_edit_slot(client, query: CallbackQuery):
    if not query.from_user or not _is_owner_or_sudo(query.from_user.id):
        return await query.answer(small_caps("owner/sudo only."), show_alert=True)
    uid = int(query.from_user.id)
    slot = query.matches[0].group(1)
    _clear_competing_admin_state(uid)
    _PENDING_SLOT[uid] = slot
    await query.answer()

    title, body_html, quote_html = _edit_prompt_payload(slot)
    cancel_rows = _cancel_keyboard().inline_keyboard
    res = await edit_rich_panel(
        query.message.chat.id,
        query.message.id,
        title=title,
        body_html=body_html,
        quote_html=quote_html,
        action_buttons=cancel_rows,
        heading_level=2,
    )
    if not res.get("ok"):
        await query.edit_message_text(
            f"<b>{title}</b>\n\n{body_html}",
            reply_markup=_cancel_keyboard(),
            disable_web_page_preview=True,
        )


@app.on_callback_query(filters.regex(r"^owner_cancel_edit$"))
async def cb_owner_cancel_edit(client, query: CallbackQuery):
    if not query.from_user or not _is_owner_or_sudo(query.from_user.id):
        return await query.answer(small_caps("owner/sudo only."), show_alert=True)
    uid = int(query.from_user.id)
    _PENDING_SLOT.pop(uid, None)
    await query.answer(small_caps("cancelled"))
    await _edit_manager_panel(query)


@app.on_callback_query(filters.regex(r"^owner_clear_links$"))
async def cb_owner_clear_links(client, query: CallbackQuery):
    if not query.from_user or not _is_owner_or_sudo(query.from_user.id):
        return await query.answer(small_caps("owner/sudo only."), show_alert=True)
    uid = int(query.from_user.id)
    _PENDING_SLOT.pop(uid, None)
    await clear_all_owner_links()
    await query.answer(small_caps("all links have been hidden !"), show_alert=True)
    await _edit_manager_panel(
        query,
        notice_html=f"🗑 <i>{small_caps('All link buttons have been hidden and labels reset.')}</i>",
    )


# ---------------------------------------------------------------------------
# Interactive DM Text Input Capture (group=-2, yields nothing when active)
# ---------------------------------------------------------------------------

@app.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-2)
async def owner_pending_link_input(client, message: Message):
    if not message.from_user:
        return
    uid = int(message.from_user.id)
    slot = _PENDING_SLOT.get(uid)
    if not slot:
        return
    if not _is_owner_or_sudo(uid):
        _PENDING_SLOT.pop(uid, None)
        return

    url, label = parse_label_and_url(message.text or "", DEFAULT_LABELS[slot])
    if url is None:
        title = f"❌ {sans_bold('Invalid Input')}"
        body_html = (
            f"{small_caps('Could not parse that link. Please send:')}\n"
            f"• <code>https://t.me/...</code>\n"
            f"• <code>@username</code>\n"
            f"• <code>Title | URL</code>\n"
            f"• <code>off</code> ({small_caps('to hide this button')})"
        )
        res = await send_rich_panel(
            message.chat.id,
            title=title,
            body_html=body_html,
            action_buttons=_cancel_keyboard().inline_keyboard,
            heading_level=2,
            typing_effect=False,
            fallback_client=client,
        )
        if not res.get("ok"):
            await message.reply_text(
                f"<b>{title}</b>\n\n{body_html}",
                reply_markup=_cancel_keyboard(),
                disable_web_page_preview=True,
            )
        await message.stop_propagation()
        return

    _PENDING_SLOT.pop(uid, None)
    clean_label = (label or DEFAULT_LABELS[slot]).strip()[:32] or DEFAULT_LABELS[slot]
    await set_owner_link(slot, url, clean_label)
    await _send_manager_panel(client, message, notice_html=_format_saved_notice(slot, url, clean_label))
    await message.stop_propagation()
