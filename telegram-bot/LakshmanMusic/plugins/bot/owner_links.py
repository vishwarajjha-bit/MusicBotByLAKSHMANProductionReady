"""
Sudo/Owner DM link configuration commands for the 3 external buttons:
  - Updates     (customizable button name + link)
  - Support     (fixed button name, link only)
  - Custom Link (customizable button name + link)
Uses standard LakshmanMusic SUDOERS access control without a separate Owner Panel.
"""

from typing import Dict

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import (
    DEFAULT_LABELS,
    clear_all_owner_links,
    get_owner_links,
    parse_slot_input,
    set_owner_link,
    slot_allows_custom_label,
)

# Per-user interactive link edit state: {user_id: "updates" | "support" | "custom"}
_PENDING_SLOT: Dict[int, str] = {}


def _is_sudo_user(user_id: int) -> bool:
    return user_id == config.OWNER_ID or user_id in SUDOERS


def _status_text() -> str:
    links = get_owner_links()

    def fmt(slot: str, title: str) -> str:
        url = links.get(f"{slot}_url", "")
        label = (
            DEFAULT_LABELS["support"]
            if not slot_allows_custom_label(slot)
            else small_caps(links.get(f"{slot}_label", DEFAULT_LABELS[slot]))
        )
        if url:
            return f"• <b>{small_caps(title)} :</b> <code>{label}</code> → {url}"
        return f"• <b>{small_caps(title)} :</b> <i>{small_caps('hidden (not set)')}</i>"

    return (
        f"🔗 <b>{small_caps('bot link buttons')}</b>\n\n"
        f"{fmt('updates', 'updates')}\n"
        f"{fmt('support', 'support')}\n"
        f"{fmt('custom', 'custom link')}\n\n"
        f"<i>{small_caps('commands')} :</i> <code>/setupdates</code>, <code>/setsupport</code>, <code>/setcustom</code>\n"
        f"<i>{small_caps('updates & custom')} :</i> <code>https://t.me/...</code> | <code>@username</code> | <code>{small_caps('title')} | link</code> | <code>off</code>\n"
        f"<i>{small_caps('support (fixed name)')} :</i> <code>https://t.me/...</code> | <code>@username</code> | <code>off</code>"
    )


def _manager_keyboard() -> InlineKeyboardMarkup:
    links = get_owner_links()
    on_txt = small_caps("on")
    off_txt = small_caps("off")
    rows = [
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
                text=f"🔗 {small_caps('custom link')} ({on_txt if links.get('custom_url') else off_txt})",
                style="success" if links.get("custom_url") else "danger",
                callback_data="owner_edit_custom",
            ),
        ],
        [
            styled_button(
                text=f"🗑 {small_caps('hide all links')}",
                style="danger",
                callback_data="owner_clear_links",
            ),
        ],
        [
            styled_button(
                text=f"⬅️ {small_caps('back to start menu')}",
                style="primary",
                callback_data="settingsback_helper",
            ),
        ],
    ]
    return InlineKeyboardMarkup(rows)


@app.on_message(filters.command(["links", "setlinks"]) & filters.private & SUDOERS)
async def bot_links_command(client, message: Message):
    if not message.from_user or not _is_sudo_user(message.from_user.id):
        return
    uid = message.from_user.id
    _PENDING_SLOT.pop(uid, None)
    await message.reply_text(
        _status_text(),
        reply_markup=_manager_keyboard(),
        disable_web_page_preview=True,
    )


async def _handle_quick_set(message: Message, slot: str):
    if not message.from_user or not _is_sudo_user(message.from_user.id):
        return
    parts = message.text.split(None, 1)
    allow_custom = slot_allows_custom_label(slot)
    if len(parts) < 2:
        cmd_name = parts[0].lstrip("/")
        if allow_custom:
            return await message.reply_text(
                f"» <b>{small_caps('usage')} :</b> <code>/{cmd_name} &lt;link | @username | title | link | off&gt;</code>\n"
                f"» <b>{small_caps('example')} :</b> <code>/{cmd_name} @username</code> {small_caps('or')} <code>/{cmd_name} My Channel | @username</code> {small_caps('or')} <code>/{cmd_name} off</code>"
            )
        return await message.reply_text(
            f"» <b>{small_caps('usage')} :</b> <code>/{cmd_name} &lt;link | @username | off&gt;</code>\n"
            f"» <b>{small_caps('note')} :</b> {small_caps('support button name is fixed and cannot be customized.')}\n"
            f"» <b>{small_caps('example')} :</b> <code>/{cmd_name} @supportchat</code> {small_caps('or')} <code>/{cmd_name} off</code>"
        )

    url, label = parse_slot_input(slot, parts[1])
    if url is None:
        if not allow_custom and "|" in parts[1]:
            return await message.reply_text(
                f"❌ {small_caps('support button name cannot be customized. send only a valid url, @username, or off.')}"
            )
        return await message.reply_text(
            f"❌ {small_caps('please send a valid url, @username, or off.')}"
        )

    styled_label = (
        small_caps(label or DEFAULT_LABELS[slot])
        if allow_custom
        else DEFAULT_LABELS["support"]
    )
    await set_owner_link(slot, url, styled_label)
    state_msg = (
        small_caps("button has been hidden.")
        if not url
        else f"{small_caps('updated')} : <b>{styled_label}</b> → {url}"
    )
    await message.reply_text(
        f"✅ <b>{small_caps(slot)}</b> {state_msg}",
        reply_markup=_manager_keyboard(),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["setupdates"]) & filters.private & SUDOERS)
async def cmd_set_updates(client, message: Message):
    await _handle_quick_set(message, "updates")


@app.on_message(filters.command(["setsupport"]) & filters.private & SUDOERS)
async def cmd_set_support(client, message: Message):
    await _handle_quick_set(message, "support")


@app.on_message(filters.command(["setcustom"]) & filters.private & SUDOERS)
async def cmd_set_custom(client, message: Message):
    await _handle_quick_set(message, "custom")


@app.on_callback_query(filters.regex(r"^owner_edit_(updates|support|custom)$"))
async def cb_owner_edit_slot(client, query: CallbackQuery):
    if not query.from_user or not _is_sudo_user(query.from_user.id):
        return await query.answer(small_caps("only for sudo users."), show_alert=True)
    slot = query.matches[0].group(1)
    _PENDING_SLOT[query.from_user.id] = slot
    await query.answer()
    if slot_allows_custom_label(slot):
        prompt_text = (
            f"✏️ <b>{small_caps('edit')} {small_caps(slot)} {small_caps('button')}</b>\n\n"
            f"» {small_caps('send the new url, @username, or invite link in dm :')}\n"
            f"• {small_caps('account / channel / group')} : <code>@mychannel</code> / <code>https://t.me/mygroup</code>\n"
            f"• {small_caps('with custom title')} : <code>{small_caps('my title')} | @username</code>\n"
            f"• {small_caps('to hide button')} : <code>off</code>"
        )
    else:
        prompt_text = (
            f"✏️ <b>{small_caps('edit')} {small_caps(slot)} {small_caps('button')}</b>\n\n"
            f"» {small_caps('send the new url, @username, or invite link in dm :')}\n"
            f"• {small_caps('group / channel')} : <code>@supportchat</code> / <code>https://t.me/supportchat</code>\n"
            f"• {small_caps('button name')} : <b>{DEFAULT_LABELS['support']}</b> ({small_caps('fixed')})\n"
            f"• {small_caps('to hide button')} : <code>off</code>"
        )
    await query.edit_message_text(
        prompt_text,
        reply_markup=InlineKeyboardMarkup(
            [[styled_button(text=f"❌ {small_caps('cancel')}", style="danger", callback_data="owner_cancel_edit")]]
        ),
        disable_web_page_preview=True,
    )


@app.on_callback_query(filters.regex("^owner_cancel_edit$"))
async def cb_owner_cancel_edit(client, query: CallbackQuery):
    if not query.from_user or not _is_sudo_user(query.from_user.id):
        return await query.answer(small_caps("only for sudo users."), show_alert=True)
    uid = query.from_user.id
    _PENDING_SLOT.pop(uid, None)
    await query.answer(small_caps("cancelled"))
    await query.edit_message_text(
        _status_text(),
        reply_markup=_manager_keyboard(),
        disable_web_page_preview=True,
    )


@app.on_callback_query(filters.regex("^owner_clear_links$"))
async def cb_owner_clear_links(client, query: CallbackQuery):
    if not query.from_user or not _is_sudo_user(query.from_user.id):
        return await query.answer(small_caps("only for sudo users."), show_alert=True)
    uid = query.from_user.id
    _PENDING_SLOT.pop(uid, None)
    await clear_all_owner_links()
    await query.answer(small_caps("all links have been hidden !"), show_alert=True)
    await query.edit_message_text(
        _status_text(),
        reply_markup=_manager_keyboard(),
        disable_web_page_preview=True,
    )


@app.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-2)
async def owner_pending_link_input(client, message: Message):
    if not message.from_user:
        return
    uid = message.from_user.id
    slot = _PENDING_SLOT.get(uid)
    if not slot or not _is_sudo_user(uid):
        return

    allow_custom = slot_allows_custom_label(slot)
    url, label = parse_slot_input(slot, message.text)
    if url is None:
        err_msg = (
            small_caps("support button name cannot be customized. send only a valid url, @username, or off.")
            if (not allow_custom and "|" in (message.text or ""))
            else small_caps("invalid input. send a valid url, @username, title | link, or off.")
            if allow_custom
            else small_caps("invalid input. send a valid url, @username, or off.")
        )
        await message.reply_text(
            f"❌ {err_msg}",
            reply_markup=InlineKeyboardMarkup(
                [[styled_button(text=f"❌ {small_caps('cancel')}", style="danger", callback_data="owner_cancel_edit")]]
            ),
        )
        await message.stop_propagation()
        return

    _PENDING_SLOT.pop(uid, None)
    styled_label = (
        small_caps(label or DEFAULT_LABELS[slot])
        if allow_custom
        else DEFAULT_LABELS["support"]
    )
    await set_owner_link(slot, url, styled_label)
    note = (
        small_caps("button has been hidden.")
        if not url
        else f"{small_caps('saved')} : <b>{styled_label}</b> → {url}"
    )
    await message.reply_text(
        f"✅ <b>{small_caps(slot)}</b> {small_caps('updated !')}\n{note}\n\n{_status_text()}",
        reply_markup=_manager_keyboard(),
        disable_web_page_preview=True,
    )
    await message.stop_propagation()
