#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.


from pyrogram import filters, types
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardMarkup, Message

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils import help_pannel
from LakshmanMusic.utils.database import get_lang
from LakshmanMusic.utils.decorators.language import LanguageStart, languageCB
from LakshmanMusic.utils.inline.help import (
    SUDO_ONLY_HELP_PAGES,
    help_back_markup,
    private_help_panel,
)
from config import BANNED_USERS, OWNER_ID, START_IMG_URL
from strings import get_string, helpers


def _is_owner_or_sudo(user) -> bool:
    if not user:
        return False
    return user.id == OWNER_ID or user.id in SUDOERS


@app.on_message(filters.command(["help"]) & filters.private & ~BANNED_USERS)
@app.on_callback_query(filters.regex("settings_back_helper") & ~BANNED_USERS)
async def helper_private(client: app, update: types.Message | types.CallbackQuery):
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.owner_links import get_safe_support_url
    from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel

    is_callback = isinstance(update, types.CallbackQuery)
    is_sudo = _is_owner_or_sudo(update.from_user)
    if is_callback:
        try:
            await update.answer()
        except Exception:
            pass
        chat_id = update.message.chat.id
        language = await get_lang(chat_id)
        _ = get_string(language)
        keyboard = help_pannel(_, True, is_sudo=is_sudo)
        body = _["help_1"].format(get_safe_support_url(app.username))
        res = await edit_rich_panel(
            chat_id,
            update.message.id,
            title=f"❓ {sans_bold('HELP CENTER')}",
            body_html=body,
            table_headers=[small_caps("Section"), small_caps("Access")],
            table_rows=[
                (f"🎵 {small_caps('Music & Playback')}", f"<b>{small_caps('All Users')}</b>"),
                (f"🎛 {small_caps('Group Controls')}", f"<b>{small_caps('Admins')}</b>"),
                (f"📘 {small_caps('Guide (TXT & PDF)')}", f"<b>{small_caps('Available')}</b>"),
            ],
            quote_html=f"💡 {small_caps('Tap any button below to open its commands.')}",
            action_buttons=keyboard.inline_keyboard,
            heading_level=1,
        )
        if not res.get("ok"):
            try:
                await update.edit_message_text(body, reply_markup=keyboard)
            except MessageNotModified:
                pass
    else:
        try:
            await update.delete()
        except Exception:
            pass
        language = await get_lang(update.chat.id)
        _ = get_string(language)
        keyboard = help_pannel(_, is_sudo=is_sudo)
        body = _["help_1"].format(get_safe_support_url(app.username))
        res = await send_rich_panel(
            update.chat.id,
            title=f"❓ {sans_bold('HELP CENTER')}",
            body_html=body,
            table_headers=[small_caps("Section"), small_caps("Access")],
            table_rows=[
                (f"🎵 {small_caps('Music & Playback')}", f"<b>{small_caps('All Users')}</b>"),
                (f"🎛 {small_caps('Group Controls')}", f"<b>{small_caps('Admins')}</b>"),
                (f"📘 {small_caps('Guide (TXT & PDF)')}", f"<b>{small_caps('Available')}</b>"),
            ],
            quote_html=f"💡 {small_caps('Tap any button below to open its commands.')}",
            action_buttons=keyboard.inline_keyboard,
            heading_level=1,
            typing_effect=False,
            fallback_client=client,
        )
        if not res.get("ok"):
            await update.reply_text(
                text=body,
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )


@app.on_message(filters.command(["help"]) & filters.group & ~BANNED_USERS)
@LanguageStart
async def help_com_group(client, message: Message, _):
    from LakshmanMusic.utils.font import sans_bold, small_caps
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    keyboard = private_help_panel(_)
    res = await send_rich_panel(
        message.chat.id,
        title=f"❓ {sans_bold('HELP DESK')}",
        body_html=_["help_2"],
        quote_html=f"💡 {small_caps('Opens the full Rich Help Center in your DM.')}",
        action_buttons=keyboard,
        heading_level=2,
        fallback_client=client,
    )
    if not res.get("ok"):
        await message.reply_text(_["help_2"], reply_markup=InlineKeyboardMarkup(keyboard))


@app.on_callback_query(filters.regex("help_callback") & ~BANNED_USERS)
@languageCB
async def helper_cb(client, CallbackQuery, _):
    from LakshmanMusic.utils.bot_i18n import get_localized_help_page
    from LakshmanMusic.utils.font import sans_bold
    from LakshmanMusic.utils.rich_ui import edit_rich_panel

    callback_data = CallbackQuery.data.strip()
    cb = callback_data.split(None, 1)[1]
    is_sudo = _is_owner_or_sudo(CallbackQuery.from_user)
    if cb in SUDO_ONLY_HELP_PAGES and not is_sudo:
        return await CallbackQuery.answer(
            "This section is restricted to Bot Owner & Sudo users.",
            show_alert=True,
        )

    keyboard = help_back_markup(_)
    lang = await get_lang(CallbackQuery.message.chat.id)

    page_map = {
        "hb1": helpers.HELP_1,
        "hb2": helpers.HELP_2,
        "hb3": helpers.HELP_3,
        "hb4": helpers.HELP_4,
        "hb5": helpers.HELP_5,
        "hb6": helpers.HELP_6,
        "hb7": helpers.HELP_7,
        "hb8": helpers.HELP_8,
        "hb9": helpers.HELP_9,
        "hb10": helpers.HELP_10,
        "hb11": helpers.HELP_11 if is_sudo else helpers.HELP_11_USER,
    }
    if cb in page_map:
        localized = get_localized_help_page(lang, cb, page_map[cb])
        res = await edit_rich_panel(
            CallbackQuery.message.chat.id,
            CallbackQuery.message.id,
            title=f"📖 {sans_bold('COMMANDS GUIDE')}",
            body_html=localized,
            control_buttons=keyboard.inline_keyboard,
            heading_level=2,
        )
        if not res.get("ok"):
            try:
                await CallbackQuery.edit_message_text(localized, reply_markup=keyboard)
            except MessageNotModified:
                pass


@app.on_callback_query(filters.regex("^help_full_guide$") & ~BANNED_USERS)
async def send_full_user_guide(client, CallbackQuery: types.CallbackQuery):
    import io

    from LakshmanMusic.utils.font import small_caps
    from LakshmanMusic.utils.user_guide import (
        build_user_guide_pdf,
        build_user_guide_text,
        resolve_guide_role,
    )

    chat_id = CallbackQuery.message.chat.id if CallbackQuery.message else CallbackQuery.from_user.id
    user_id = CallbackQuery.from_user.id if CallbackQuery.from_user else None
    role = resolve_guide_role(user_id, OWNER_ID, SUDOERS)

    role_meta = {
        "owner": (
            "LakshmanMusic_Owner_Guide",
            "complete owner guide (txt)",
            "complete owner guide (pdf)",
            "full user, group admin, sudo & owner control handbook.",
        ),
        "sudo": (
            "LakshmanMusic_Sudo_Guide",
            "complete sudo guide (txt)",
            "complete sudo guide (pdf)",
            "full user, group admin & sudo moderation handbook.",
        ),
        "user": (
            "LakshmanMusic_User_Guide",
            "complete user guide (txt)",
            "complete user guide (pdf)",
            "all listener commands, formats, live lyrics & autoplay features.",
        ),
    }
    file_prefix, txt_title, pdf_title, subtitle = role_meta[role]

    try:
        await CallbackQuery.answer(
            small_caps("preparing your full guide (txt & pdf)..."),
            show_alert=False,
        )
    except Exception:
        pass

    bot_name = getattr(app, "name", None) or "LakshmanMusic"
    bot_username = getattr(app, "username", None) or ""

    txt_content = build_user_guide_text(bot_name=bot_name, bot_username=bot_username, role=role)
    pdf_bytes = build_user_guide_pdf(bot_name=bot_name, bot_username=bot_username, role=role)

    txt_file = io.BytesIO(txt_content.encode("utf-8"))
    txt_file.name = f"{file_prefix}.txt"

    pdf_file = io.BytesIO(pdf_bytes)
    pdf_file.name = f"{file_prefix}.pdf"

    await client.send_document(
        chat_id=chat_id,
        document=txt_file,
        caption=(
            f"📄 <b>{small_caps(txt_title)}</b>\n"
            f"» {small_caps(subtitle)}"
        ),
    )
    await client.send_document(
        chat_id=chat_id,
        document=pdf_file,
        caption=(
            f"📘 <b>{small_caps(pdf_title)}</b>\n"
            f"» {small_caps(subtitle)}"
        ),
    )
