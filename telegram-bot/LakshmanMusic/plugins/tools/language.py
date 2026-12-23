#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram import filters
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
)
from LakshmanMusic.utils.inline.buttons import styled_button

from LakshmanMusic import app
from LakshmanMusic.utils.database import get_lang, set_lang
from LakshmanMusic.utils.decorators import ActualAdminCB, language, languageCB
from config import BANNED_USERS
from strings import get_string, languages_present


def languages_keyboard(_):
    buttons = [
        styled_button(
            text=languages_present[i],
            style="primary",
            callback_data=f"languages:{i}",
        )
        for i in languages_present
    ]

    keyboard = InlineKeyboardMarkup(
        [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
        + [
            [
                styled_button(
                    text=_["BACK_BUTTON"],
                    style="primary",
                    callback_data="settingsback_helper",
                ),
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ]
        ]
    )
    return keyboard


@app.on_message(filters.command(["lang", "setlang", "language"]) & ~BANNED_USERS)
@language
async def langs_command(client, message: Message, _):
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    kb = languages_keyboard(_)
    res = await send_rich_panel(
        message.chat.id,
        title=f"🌐 {sans_bold('LANGUAGE')}",
        body_html=_["lang_1"],
        action_buttons=kb.inline_keyboard,
        quote_html=f"💡 {small_caps('Choose your preferred bot language below.')}",
        heading_level=2,
        fallback_client=client,
    )
    if not res.get("ok"):
        await message.reply_text(_["lang_1"], reply_markup=kb)


@app.on_callback_query(filters.regex("^LG") & ~BANNED_USERS)
@languageCB
async def language_cb(client, callback_query: CallbackQuery, _):
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.rich_ui import edit_rich_panel

    try:
        await callback_query.answer()
    except Exception:
        return

    kb = languages_keyboard(_)
    res = await edit_rich_panel(
        callback_query.message.chat.id,
        callback_query.message.id,
        title=f"🌐 {sans_bold('LANGUAGE')}",
        body_html=_["lang_1"],
        action_buttons=kb.inline_keyboard,
        quote_html=f"💡 {small_caps('Choose your preferred bot language below.')}",
        heading_level=2,
    )
    if not res.get("ok"):
        try:
            await callback_query.edit_message_reply_markup(reply_markup=kb)
        except Exception:
            pass


@app.on_callback_query(filters.regex(r"^languages:(.*?)") & ~BANNED_USERS)
@ActualAdminCB
async def language_markup(client, callback_query: CallbackQuery, _):
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.rich_ui import edit_rich_panel

    language_code = callback_query.data.split(":")[1]
    old = await get_lang(callback_query.message.chat.id)

    if str(old) == str(language_code):
        return await callback_query.answer(_["lang_4"], show_alert=True)

    try:
        _ = get_string(language_code)
    except KeyError:
        _ = get_string(old)
        return await callback_query.answer(_["lang_3"], show_alert=True)

    await set_lang(callback_query.message.chat.id, language_code)
    await callback_query.answer(_["lang_2"], show_alert=True)

    kb = languages_keyboard(_)
    res = await edit_rich_panel(
        callback_query.message.chat.id,
        callback_query.message.id,
        title=f"🌐 {sans_bold('LANGUAGE')}",
        body_html=_["lang_1"],
        action_buttons=kb.inline_keyboard,
        quote_html=f"💡 {small_caps('Choose your preferred bot language below.')}",
        heading_level=2,
    )
    if not res.get("ok"):
        try:
            await callback_query.edit_message_text(_["lang_1"], reply_markup=kb)
        except Exception:
            await callback_query.edit_message_reply_markup(reply_markup=kb)
