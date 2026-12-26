#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio

from pyrogram.enums import ChatType
from pyrogram.types import InlineKeyboardMarkup
from LakshmanMusic.utils.inline.buttons import styled_button

from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS, db
from LakshmanMusic.utils.database import (
    get_authuser_names,
    get_cmode,
    get_lang,
    get_upvote_count,
    is_active_chat,
    is_maintenance,
    is_nonadmin_chat,
    is_skipmode,
)
from LakshmanMusic.utils.owner_links import get_safe_support_url
from config import adminlist, confirmer
from strings import get_string

from ..formatters import int_to_alpha


async def _has_live_assistant_call(chat_id: int) -> bool:
    if db.get(chat_id):
        return True
    try:
        import config as _cfg
        from LakshmanMusic.core.call import Lakshman

        for string, client in (
            (_cfg.STRING1, Lakshman.one),
            (_cfg.STRING2, Lakshman.two),
            (_cfg.STRING3, Lakshman.three),
            (_cfg.STRING4, Lakshman.four),
            (_cfg.STRING5, Lakshman.five),
        ):
            if not string or client is None:
                continue
            for attr in ("calls", "active_calls"):
                calls_obj = getattr(client, attr, None)
                if asyncio.iscoroutine(calls_obj):
                    calls_obj.close()
                    continue
                if callable(calls_obj):
                    continue
                if isinstance(calls_obj, dict) and chat_id in calls_obj:
                    return True
                if isinstance(calls_obj, (list, tuple, set)):
                    for call_item in calls_obj:
                        if call_item == chat_id or getattr(call_item, "chat_id", None) == chat_id:
                            return True
            try:
                await client.get_participants(chat_id)
                return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def AdminRightsCheck(mystic):
    async def wrapper(client, message):
        from LakshmanMusic.utils.admin_rights import (
            check_user_vc_rights,
            prompt_anonymous_verification,
        )

        if message.sender_chat:
            return await prompt_anonymous_verification(
                client,
                message,
                wrapper,
                allow_authusers=True,
            )

        if not message.from_user:
            return

        if await is_maintenance() is False:
            if message.from_user.id not in SUDOERS:
                return await message.reply_text(
                    text=f"{app.mention} ɪs ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ, ᴠɪsɪᴛ <a href={get_safe_support_url(app.username)}>sᴜᴘᴘᴏʀᴛ ᴄʜᴀᴛ</a> ғᴏʀ ᴋɴᴏᴡɪɴɢ ᴛʜᴇ ʀᴇᴀsᴏɴ.",
                    disable_web_page_preview=True,
                )

        try:
            await message.delete()
        except Exception:
            pass

        try:
            language = await get_lang(message.chat.id)
            _ = get_string(language)
        except Exception:
            _ = get_string("en")

        if message.command[0][0] == "c":
            chat_id = await get_cmode(message.chat.id)
            if chat_id is None:
                return await message.reply_text(_["setting_7"])
            try:
                await app.get_chat(chat_id)
            except Exception:
                return await message.reply_text(_["cplay_4"])
        else:
            chat_id = message.chat.id
        if not await is_active_chat(chat_id):
            cmd_name = (message.command[0] or "").lower()
            has_downloading = False
            if cmd_name in ("end", "stop", "cend", "cstop"):
                try:
                    from LakshmanMusic.utils.download_manager import has_active_chat_downloads

                    has_downloading = has_active_chat_downloads(chat_id)
                except Exception:
                    has_downloading = False
            if cmd_name in ("end", "stop", "cend", "cstop") and (
                has_downloading or await _has_live_assistant_call(chat_id)
            ):
                pass
            else:
                return await message.reply_text(_["general_5"])
        is_non_admin = await is_nonadmin_chat(message.chat.id)
        if not is_non_admin and message.from_user.id not in SUDOERS:
            has_vc_right = await check_user_vc_rights(
                message.chat.id,
                message.from_user.id,
                allow_authusers=True,
            )
            if not has_vc_right:
                if await is_skipmode(message.chat.id):
                    upvote = await get_upvote_count(chat_id)
                    text = f"""<b>ᴀᴅᴍɪɴ ʀɪɢʜᴛs ɴᴇᴇᴅᴇᴅ</b>

ʀᴇғʀᴇsʜ ᴀᴅᴍɪɴ ᴄᴀᴄʜᴇ ᴠɪᴀ : /reload

» {upvote} ᴠᴏᴛᴇs ɴᴇᴇᴅᴇᴅ ғᴏʀ ᴘᴇʀғᴏʀᴍɪɴɢ ᴛʜɪs ᴀᴄᴛɪᴏɴ."""

                    command = message.command[0]
                    if command[0] == "c":
                        command = command[1:]
                    if command == "speed":
                        return await message.reply_text(_["admin_14"])
                    MODE = command.title()
                    upl = InlineKeyboardMarkup(
                        [
                            [
                                styled_button(
                                    text="ᴠᴏᴛᴇ",
                                    style="success",
                                    callback_data=f"ADMIN  UpVote|{chat_id}_{MODE}",
                                ),
                            ]
                        ]
                    )
                    if chat_id not in confirmer:
                        confirmer[chat_id] = {}
                    try:
                        vidid = db[chat_id][0]["vidid"]
                        file = db[chat_id][0]["file"]
                    except Exception:
                        return await message.reply_text(_["admin_14"])
                    senn = await message.reply_text(text, reply_markup=upl)
                    confirmer[chat_id][senn.id] = {
                        "vidid": vidid,
                        "file": file,
                    }
                    return
                else:
                    return await message.reply_text(_["admin_14"])

        return await mystic(client, message, _, chat_id)

    return wrapper


def AdminActual(mystic):
    async def wrapper(client, message):
        from LakshmanMusic.utils.admin_rights import (
            check_user_vc_rights,
            prompt_anonymous_verification,
        )

        # Anonymous admin 1-tap verification (before message deletion)
        if message.sender_chat:
            return await prompt_anonymous_verification(
                client,
                message,
                wrapper,
                allow_authusers=False,
            )

        if not message.from_user:
            return

        if await is_maintenance() is False:
            if message.from_user.id not in SUDOERS:
                return await message.reply_text(
                    text=f"{app.mention} ɪs ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ, ᴠɪsɪᴛ <a href={get_safe_support_url(app.username)}>sᴜᴘᴘᴏʀᴛ ᴄʜᴀᴛ</a> ғᴏʀ ᴋɴᴏᴡɪɴɢ ᴛʜᴇ ʀᴇᴀsᴏɴ.",
                    disable_web_page_preview=True,
                )

        try:
            await message.delete()
        except Exception:
            pass

        try:
            language = await get_lang(message.chat.id)
            _ = get_string(language)
        except Exception:
            _ = get_string("en")

        # Strict VC management permission check (Owner / Admin with can_manage_video_chats)
        if message.from_user.id not in SUDOERS:
            has_vc_right = await check_user_vc_rights(
                message.chat.id,
                message.from_user.id,
                allow_authusers=False,
                use_cache=False,
            )
            if not has_vc_right:
                return await message.reply(_["general_4"])

        return await mystic(client, message, _)

    return wrapper


def ActualAdminCB(mystic):
    async def wrapper(client, CallbackQuery):
        from LakshmanMusic.utils.admin_rights import check_user_vc_rights

        if await is_maintenance() is False:
            if CallbackQuery.from_user.id not in SUDOERS:
                return await CallbackQuery.answer(
                    f"{app.mention} ɪs ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ, ᴠɪsɪᴛ sᴜᴘᴘᴏʀᴛ ᴄʜᴀᴛ ғᴏʀ ᴋɴᴏᴡɪɴɢ ᴛʜᴇ ʀᴇᴀsᴏɴ.",
                    show_alert=True,
                )
        try:
            language = await get_lang(CallbackQuery.message.chat.id)
            _ = get_string(language)
        except Exception:
            _ = get_string("en")
        if CallbackQuery.message.chat.type == ChatType.PRIVATE:
            return await mystic(client, CallbackQuery, _)
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            has_vc_right = await check_user_vc_rights(
                CallbackQuery.message.chat.id,
                CallbackQuery.from_user.id,
                allow_authusers=True,
            )
            if not has_vc_right:
                try:
                    return await CallbackQuery.answer(
                        _["general_4"],
                        show_alert=True,
                    )
                except Exception:
                    return
        return await mystic(client, CallbackQuery, _)

    return wrapper
