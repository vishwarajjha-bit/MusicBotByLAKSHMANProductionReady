import asyncio
import html
import random
import string

from pyrogram import filters
from pyrogram.errors import FloodWait
from pyrogram.types import InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import get_served_chats, get_served_users
from LakshmanMusic.utils.decorators.language import language, languageCB
from LakshmanMusic.utils.inline import close_markup
from LakshmanMusic.utils.inline.buttons import styled_button

_PENDING_BROADCASTS: dict[str, dict] = {}


def _broadcast_picker_markup(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text="👤 Users · Normal",
                    style="success",
                    callback_data=f"BROADEXEC user|normal|0|{token}",
                ),
                styled_button(
                    text="💬 Users · Quoted",
                    style="primary",
                    callback_data=f"BROADEXEC user|quoted|0|{token}",
                ),
            ],
            [
                styled_button(
                    text="👥 Groups · Normal",
                    style="success",
                    callback_data=f"BROADEXEC group|normal|0|{token}",
                ),
                styled_button(
                    text="💬 Groups · Quoted",
                    style="primary",
                    callback_data=f"BROADEXEC group|quoted|0|{token}",
                ),
            ],
            [
                styled_button(
                    text="📌 Groups Normal+Pin",
                    style="primary",
                    callback_data=f"BROADEXEC group|normal|1|{token}",
                ),
                styled_button(
                    text="📌 Groups Quoted+Pin",
                    style="primary",
                    callback_data=f"BROADEXEC group|quoted|1|{token}",
                ),
            ],
            [
                styled_button(
                    text="✖ Cancel",
                    style="danger",
                    callback_data=f"BROADEXEC cancel|normal|0|{token}",
                ),
            ],
        ]
    )


async def _run_broadcast(
    status_msg: Message,
    mode: str,
    delivery_style: str = "normal",
    source_chat_id: int | None = None,
    source_msg_id: int | None = None,
    raw_text: str | None = None,
    pin_message: bool = False,
    cleanup_markup=None,
):
    sent = 0
    failed = 0

    if mode == "user":
        served = await get_served_users()
        targets = [int(u["user_id"]) for u in served if u.get("user_id")]
        label = "Users"
    else:
        served = await get_served_chats()
        targets = [int(c["chat_id"]) for c in served if c.get("chat_id")]
        label = "Groups"

    style_label = "Quoted" if delivery_style == "quoted" else "Normal"
    pinned_count = 0
    total = len(targets)
    try:
        await status_msg.edit_text(
            f"📢 <b>Starting {label} Broadcast ({style_label})...</b>\n\n"
            f"<b>Targets:</b> <code>{total}</code>"
        )
    except Exception:
        pass

    for idx, target_id in enumerate(targets, start=1):
        while True:
            try:
                copied = None
                if source_chat_id and source_msg_id:
                    if delivery_style == "quoted":
                        forwarded = await app.forward_messages(
                            chat_id=target_id,
                            from_chat_id=source_chat_id,
                            message_ids=source_msg_id,
                        )
                        copied = forwarded[0] if isinstance(forwarded, list) else forwarded
                    else:
                        copied = await app.copy_message(
                            chat_id=target_id,
                            from_chat_id=source_chat_id,
                            message_id=source_msg_id,
                        )
                else:
                    msg_text = raw_text or ""
                    if delivery_style == "quoted":
                        msg_text = f"<blockquote>{html.escape(msg_text)}</blockquote>"
                    copied = await app.send_message(target_id, text=msg_text)

                if pin_message and mode == "group" and copied:
                    try:
                        await app.pin_chat_message(
                            target_id, copied.id, disable_notification=True
                        )
                        pinned_count += 1
                    except Exception:
                        pass

                sent += 1
                await asyncio.sleep(0.15)
                break
            except FloodWait as fw:
                wait_sec = min(int(fw.value) + 1, 60)
                await asyncio.sleep(wait_sec)
            except Exception:
                failed += 1
                break

        if idx % 25 == 0:
            try:
                await status_msg.edit_text(
                    f"📢 <b>{label} Broadcast ({style_label}) Running...</b>\n\n"
                    f"<b>Progress:</b> <code>{idx}/{total}</code>\n"
                    f"<b>Sent:</b> <code>{sent}</code> · <b>Failed:</b> <code>{failed}</code>"
                )
            except Exception:
                pass

    report = (
        f"✅ <b>{label} Broadcast ({style_label}) Completed</b>\n\n"
        f"• <b>Delivered:</b> <code>{sent}</code>\n"
        f"• <b>Failed / Unreachable:</b> <code>{failed}</code>"
    )
    if pin_message and mode == "group":
        report += f"\n• <b>Pinned:</b> <code>{pinned_count}</code>"

    await status_msg.edit_text(report, reply_markup=cleanup_markup)


@app.on_message(filters.command("broadcast") & SUDOERS)
@language
async def broadcast_command(client, message: Message, _):
    raw_query = message.text.split(None, 1)[1].strip() if len(message.command) > 1 else ""
    replied = message.reply_to_message

    if not replied and not raw_query:
        return await message.reply_text(
            "<b>📢 Broadcast Usage</b>\n\n"
            "• Reply to any message or media with <code>/broadcast</code>\n"
            "• Or pass text directly: <code>/broadcast Hello everyone!</code>\n\n"
            "<i>Direct flags:</i> <code>-user</code> · <code>-group</code> · <code>-quoted</code> · <code>-normal</code> · <code>-pin</code>",
            reply_markup=close_markup(_),
        )

    tokens = raw_query.split() if raw_query else []
    flags = {t.lower() for t in tokens if t.startswith("-")}
    clean_tokens = [t for t in tokens if not t.startswith("-")]
    clean_text = " ".join(clean_tokens).strip()

    if not replied and not clean_text:
        return await message.reply_text(_["broad_8"], reply_markup=close_markup(_))

    # Direct flag shortcuts when audience is specified
    if "-user" in flags or "-group" in flags or "-pin" in flags:
        mode = "user" if "-user" in flags else "group"
        delivery_style = "quoted" if ("-quoted" in flags or "-forward" in flags) else "normal"
        pin = "-pin" in flags
        status_msg = await message.reply_text(_["broad_1"])
        return await _run_broadcast(
            status_msg=status_msg,
            mode=mode,
            delivery_style=delivery_style,
            source_chat_id=replied.chat.id if replied else None,
            source_msg_id=replied.id if replied else None,
            raw_text=clean_text,
            pin_message=pin,
            cleanup_markup=close_markup(_),
        )

    # Interactive Audience × Style (Quoted vs Normal) 3-color button picker
    token = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    _PENDING_BROADCASTS[token] = {
        "owner_id": message.from_user.id,
        "source_chat_id": replied.chat.id if replied else None,
        "source_msg_id": replied.id if replied else None,
        "raw_text": clean_text,
    }
    preview = (
        f"Replied message (<code>{replied.id}</code>)"
        if replied
        else f"<i>{html.escape(clean_text[:120])}{'...' if len(clean_text) > 120 else ''}</i>"
    )
    await message.reply_text(
        "📢 <b>Choose Broadcast Target & Style</b>\n\n"
        f"<b>Content:</b> {preview}\n\n"
        "• <b>Normal:</b> Clean copy without forward tag\n"
        "• <b>Quoted:</b> Forwarded with source / quote framing",
        reply_markup=_broadcast_picker_markup(token),
    )


@app.on_callback_query(filters.regex("^BROADEXEC ") & SUDOERS)
@languageCB
async def broadcast_callback(client, CallbackQuery, _):
    data = CallbackQuery.data.split(None, 1)[1]
    parts = data.split("|")
    if len(parts) != 4:
        return await CallbackQuery.answer("Invalid broadcast payload.", show_alert=True)
    mode, delivery_style, pin_flag, token = parts
    pending = _PENDING_BROADCASTS.get(token)
    if not pending:
        return await CallbackQuery.answer("Broadcast session expired.", show_alert=True)
    if CallbackQuery.from_user.id != pending["owner_id"]:
        return await CallbackQuery.answer("Only the initiator can run this broadcast.", show_alert=True)

    _PENDING_BROADCASTS.pop(token, None)
    await CallbackQuery.answer()

    if mode == "cancel":
        return await CallbackQuery.edit_message_text("❌ Broadcast cancelled.")

    await _run_broadcast(
        status_msg=CallbackQuery.message,
        mode=mode,
        delivery_style=delivery_style,
        source_chat_id=pending.get("source_chat_id"),
        source_msg_id=pending.get("source_msg_id"),
        raw_text=pending.get("raw_text"),
        pin_message=pin_flag == "1",
        cleanup_markup=close_markup(_),
    )


__MODULE__ = "Broadcast"
__HELP__ = """
<b><u>❖ Broadcast Module (User / Group · Quoted / Normal)</u></b>

• <b>/broadcast [text or reply]</b> — Opens 3-color buttons for <b>Users</b> vs <b>Groups</b> and <b>Normal (Clean)</b> vs <b>Quoted (Forward)</b>.
• <b>/broadcast -user -normal [text or reply]</b> — Clean copy to all served users.
• <b>/broadcast -user -quoted [text or reply]</b> — Quoted forward to all served users.
• <b>/broadcast -group -normal [-pin]</b> — Clean copy to all served groups (optional auto-pin).
• <b>/broadcast -group -quoted [-pin]</b> — Quoted forward to all served groups (optional auto-pin).
"""
