"""
Live Voice-Chat Audio FX Plugin (`/fx`, `/slowed`, `/bass`, `/nightcore`, `/8d`, `/normal`).
Admin-only (strict VC admin rights + anonymous group admin verification + privacy masking).
"""

from __future__ import annotations

import asyncio

from pyrogram import filters
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import db
from LakshmanMusic.utils import AdminRightsCheck
from LakshmanMusic.utils.admin_rights import (
    check_user_vc_rights,
    resolve_display_mention,
)
from LakshmanMusic.utils.database import is_active_chat, is_nonadmin_chat
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.group_controls import schedule_ephemeral_delete
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.miniapp_bridge import _resolve_playable_source
from LakshmanMusic.utils.vc_features import (
    AUDIO_FX_MODES,
    AUDIO_FX_ORDER,
    normalize_fx_mode,
)
from config import BANNED_USERS

_FX_LOCKED_CHATS: set[int] = set()


def _build_fx_keyboard(chat_id: int, current_fx: str = "normal") -> InlineKeyboardMarkup:
    cur = normalize_fx_mode(current_fx) or "normal"
    rows = []
    # Pair effect buttons 2 per row cleanly
    effect_keys = [k for k in AUDIO_FX_ORDER if k != "normal"]
    for i in range(0, len(effect_keys), 2):
        row = []
        for key in effect_keys[i : i + 2]:
            meta = AUDIO_FX_MODES[key]
            active_mark = " ✓" if key == cur else ""
            row.append(
                styled_button(
                    text=f"{meta['emoji']} {small_caps(meta['label'])}{active_mark}",
                    style="success" if key == cur else "primary",
                    callback_data=f"fx_apply|{chat_id}|{key}",
                )
            )
        rows.append(row)

    normal_active = cur == "normal"
    rows.append(
        [
            styled_button(
                text=f"🎵 {small_caps('normal (original)')}{' ✓' if normal_active else ''}",
                style="success" if normal_active else "primary",
                callback_data=f"fx_apply|{chat_id}|normal",
            ),
            styled_button(
                text=f"✖️ {small_caps('close')}",
                style="danger",
                callback_data="close",
            ),
        ]
    )
    return InlineKeyboardMarkup(rows)


def _fx_panel_text(track_title: str, current_fx: str) -> str:
    meta = AUDIO_FX_MODES.get(current_fx, AUDIO_FX_MODES["normal"])
    return (
        f"🎛 <b>{small_caps('live vc audio effects studio')}</b>\n\n"
        f"• <b>{small_caps('track')} :</b> <code>{str(track_title or 'Active Track')[:42]}</code>\n"
        f"• <b>{small_caps('active fx')} :</b> {meta['emoji']} <b>{small_caps(meta['label'])}</b> "
        f"(<code>{meta['badge']}</code>)\n\n"
        f"» {small_caps('tap any preset below or use')} <code>/slowed</code>, <code>/bass</code>, "
        f"<code>/nightcore</code>, <code>/8d</code>, <code>/normal</code>."
    )


async def _execute_fx_switch(
    chat_id: int,
    target_fx: str,
    actor_mention: str,
    status_msg: Message,
):
    playing = db.get(chat_id)
    if not playing:
        return await status_msg.edit_text(f"❌ {small_caps('nothing is currently playing in voice chat.')}")

    duration_seconds = int(playing[0].get("seconds") or 0)
    if duration_seconds == 0:
        return await status_msg.edit_text(
            f"⚠️ {small_caps('audio effects cannot be applied to live streams.')}"
        )

    file_path = await _resolve_playable_source(playing[0], prefer_original=True)
    if not file_path:
        return await status_msg.edit_text(
            f"⚠️ {small_caps('unable to locate playable audio source for this track.')}"
        )

    current_fx = normalize_fx_mode(playing[0].get("fx_mode") or "normal") or "normal"
    if current_fx == target_fx:
        meta = AUDIO_FX_MODES[target_fx]
        return await status_msg.edit_text(
            f"✅ <b>{meta['emoji']} {small_caps(meta['label'])}</b> {small_caps('is already active on this track.')}",
            reply_markup=_build_fx_keyboard(chat_id, target_fx),
        )

    if chat_id in _FX_LOCKED_CHATS:
        return await status_msg.edit_text(
            f"⏳ {small_caps('another audio effect is currently being rendered. please wait a moment.')}"
        )

    _FX_LOCKED_CHATS.add(chat_id)
    meta = AUDIO_FX_MODES[target_fx]
    from LakshmanMusic.utils.bot_i18n import t as tr
    from LakshmanMusic.utils.database import get_lang

    lang = await get_lang(chat_id)
    fx_name = f"{meta['emoji']} {meta['label']}"
    try:
        await status_msg.edit_text(
            tr(lang, "fx_applying", fx=fx_name, actor=actor_mention)
        )
        await Lakshman.apply_audio_fx(chat_id, file_path, target_fx, playing)
    except Exception:
        return await status_msg.edit_text(
            tr(lang, "fx_failed"),
            reply_markup=_build_fx_keyboard(chat_id, current_fx),
        )
    finally:
        _FX_LOCKED_CHATS.discard(chat_id)

    try:
        from LakshmanMusic.utils.miniapp_bridge import (
            ensure_now_playing_controls,
            sync_chat_state,
        )

        asyncio.create_task(ensure_now_playing_controls(chat_id))
        asyncio.create_task(sync_chat_state(chat_id))
    except Exception:
        pass

    track_title = (db.get(chat_id) or playing)[0].get("title", "Current Track")
    sent = await status_msg.edit_text(
        tr(
            lang,
            "fx_activated",
            fx=fx_name,
            track=str(track_title)[:42],
            badge=meta["badge"],
            actor=actor_mention,
        ),
        reply_markup=_build_fx_keyboard(chat_id, target_fx),
    )
    schedule_ephemeral_delete(sent)


@app.on_message(
    filters.command(["fx", "effects", "slowed", "bass", "nightcore", "8d", "normal"])
    & filters.group
    & ~BANNED_USERS
)
@AdminRightsCheck
async def vc_audio_fx_command(cli, message: Message, _, chat_id):
    playing = db.get(chat_id)
    if not playing:
        return await message.reply_text(_["queue_2"])

    cmd_name = (message.command[0] or "fx").lower().split("@", 1)[0]
    current_fx = normalize_fx_mode(playing[0].get("fx_mode") or "normal") or "normal"
    track_title = playing[0].get("title", "Current Track")

    if cmd_name in ("fx", "effects"):
        if len(message.command) >= 2:
            target = normalize_fx_mode(message.text.split(None, 1)[1])
            if not target:
                return await message.reply_text(
                    _fx_panel_text(track_title, current_fx),
                    reply_markup=_build_fx_keyboard(chat_id, current_fx),
                )
        else:
            return await message.reply_text(
                _fx_panel_text(track_title, current_fx),
                reply_markup=_build_fx_keyboard(chat_id, current_fx),
            )
    else:
        target = normalize_fx_mode(cmd_name) or "normal"

    actor_mention = await resolve_display_mention(message.chat.id, message.from_user)
    status_msg = await message.reply_text(
        f"🎛 {small_caps('preparing audio effect...')}"
    )
    await _execute_fx_switch(chat_id, target, actor_mention, status_msg)


@app.on_callback_query(filters.regex(r"^fx_apply\|(-?\d+)\|([a-z0-9]+)$") & ~BANNED_USERS)
async def vc_audio_fx_callback(client, query: CallbackQuery):
    chat_id = int(query.matches[0].group(1))
    target_fx = normalize_fx_mode(query.matches[0].group(2))
    if not target_fx:
        return await query.answer(small_caps("invalid effect."), show_alert=True)

    if not await is_active_chat(chat_id):
        return await query.answer(small_caps("no active voice chat."), show_alert=True)

    group_chat_id = query.message.chat.id if query.message else chat_id
    is_non_admin = await is_nonadmin_chat(group_chat_id)
    if not is_non_admin:
        has_rights = await check_user_vc_rights(
            group_chat_id,
            query.from_user.id if query.from_user else None,
            allow_authusers=True,
        )
        if not has_rights:
            return await query.answer(
                small_caps("only voice chat admins can change audio effects."),
                show_alert=True,
            )

    if chat_id in _FX_LOCKED_CHATS:
        return await query.answer(
            small_caps("already rendering an audio effect, please wait..."),
            show_alert=True,
        )

    await query.answer(f"{AUDIO_FX_MODES[target_fx]['emoji']} {AUDIO_FX_MODES[target_fx]['label']}")
    actor_mention = await resolve_display_mention(group_chat_id, query.from_user)
    await _execute_fx_switch(chat_id, target_fx, actor_mention, query.message)
