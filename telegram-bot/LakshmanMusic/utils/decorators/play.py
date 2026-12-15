#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import time

from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import (
    ChannelPrivate,
    ChatAdminRequired,
    InviteRequestSent,
    PeerIdInvalid,
    UserAlreadyParticipant,
    UserNotParticipant,
)
from pyrogram.types import InlineKeyboardMarkup
from LakshmanMusic.utils.inline.buttons import styled_button

from LakshmanMusic import YouTube, app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import (
    get_assistant,
    get_cmode,
    get_lang,
    get_mplay_status,
    get_playmode,
    get_playtype,
    is_active_chat,
    is_maintenance,
)
from LakshmanMusic.utils.inline import botplaylist_markup
from LakshmanMusic.utils.owner_links import get_safe_support_url
from config import PLAYLIST_IMG_URL, adminlist
from strings import get_string

links = {}
_ASSISTANT_MEMBER_CACHE: dict[int, float] = {}
_ASSISTANT_MEMBER_TTL = 60.0


async def _safe_delete_msg(message) -> None:
    try:
        await message.delete()
    except Exception:
        pass


_SEEN_SERVED_CHATS: set[int] = set()


async def _ensure_served_chat(chat_id: int) -> None:
    if chat_id < 0 and chat_id not in _SEEN_SERVED_CHATS:
        _SEEN_SERVED_CHATS.add(chat_id)
        try:
            from LakshmanMusic.utils.database import add_served_chat

            await add_served_chat(chat_id)
        except Exception:
            _SEEN_SERVED_CHATS.discard(chat_id)


def PlayWrapper(command):
    async def wrapper(client, message):
        from LakshmanMusic.utils.admin_rights import (
            check_user_vc_rights,
            prompt_anonymous_verification,
        )
        from LakshmanMusic.utils.font import small_caps

        if getattr(message.chat, "id", 0) < 0:
            asyncio.create_task(_ensure_served_chat(message.chat.id))

        if message.sender_chat:
            return await prompt_anonymous_verification(
                client,
                message,
                wrapper,
                allow_authusers=True,
            )

        if not message.from_user:
            return

        language, maint_ok, playmode, playty, mplay_status = await asyncio.gather(
            get_lang(message.chat.id),
            is_maintenance(),
            get_playmode(message.chat.id),
            get_playtype(message.chat.id),
            get_mplay_status(message.chat.id),
        )
        _ = get_string(language)

        if maint_ok is False:
            if message.from_user.id not in SUDOERS:
                return await message.reply_text(
                    text=f"{app.mention} ɪs ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ, ᴠɪsɪᴛ <a href={get_safe_support_url(app.username)}>sᴜᴘᴘᴏʀᴛ ᴄʜᴀᴛ</a> ғᴏʀ ᴋɴᴏᴡɪɴɢ ᴛʜᴇ ʀᴇᴀsᴏɴ.",
                    disable_web_page_preview=True,
                )

        if not bool((mplay_status or {}).get("enabled", True)):
            from LakshmanMusic.utils.mplay_guard import format_mplay_disabled_notice

            return await message.reply_text(
                format_mplay_disabled_notice(mplay_status),
                disable_web_page_preview=True,
            )

        asyncio.create_task(_safe_delete_msg(message))

        from LakshmanMusic.platforms.Telegram import classify_reply_media

        media_kind, media_obj = classify_reply_media(message.reply_to_message)
        audio_telegram = media_obj if media_kind == "audio" else None
        video_telegram = media_obj if media_kind in ("video", "unsupported_doc") else None
        url = await YouTube.url(message)
        if audio_telegram is None and video_telegram is None and url is None:
            if len(message.command) < 2:
                if "stream" in message.command:
                    return await message.reply_text(_["str_1"])
                buttons = botplaylist_markup(_)
                return await message.reply_photo(
                    photo=PLAYLIST_IMG_URL,
                    caption=_["play_18"],
                    reply_markup=InlineKeyboardMarkup(buttons),
                )
        if message.command[0][0] == "c":
            chat_id = await get_cmode(message.chat.id)
            if chat_id is None:
                return await message.reply_text(_["setting_7"])
            try:
                chat = await app.get_chat(chat_id)
            except Exception:
                return await message.reply_text(_["cplay_4"])
            channel = chat.title
        else:
            chat_id = message.chat.id
            channel = None
        if playty != "Everyone" and message.from_user.id not in SUDOERS:
            has_vc_right = await check_user_vc_rights(
                message.chat.id,
                message.from_user.id,
                allow_authusers=True,
            )
            if not has_vc_right:
                return await message.reply_text(_["play_4"])
        if message.command[0][0] == "v":
            video = True
        else:
            if "-v" in (message.text or ""):
                video = True
            else:
                video = True if len(message.command[0]) > 1 and message.command[0][1] == "v" else None
        if message.command[0][-1] == "e":
            user_id = getattr(message.from_user, "id", None)
            has_vc_right = await check_user_vc_rights(
                message.chat.id,
                user_id,
                allow_authusers=True,
            )
            if not has_vc_right:
                return await message.reply_text(
                    f"❌ {small_caps('only group admins with manage video chats permission can use /playforce or /vplayforce.')}\n"
                    f"» {small_caps('use /play to add your song to the queue!')}"
                )
            if not await is_active_chat(chat_id):
                return await message.reply_text(_["play_16"])
            fplay = True
        else:
            fplay = None

        if not await is_active_chat(chat_id):
            now_mono = time.monotonic()
            cached_until = _ASSISTANT_MEMBER_CACHE.get(chat_id, 0.0)
            if cached_until <= now_mono:
                userbot = await get_assistant(chat_id)
                try:
                    try:
                        get = await app.get_chat_member(chat_id, userbot.id)
                    except PeerIdInvalid:
                        resolved = False
                        if getattr(userbot, "username", None):
                            try:
                                await app.resolve_peer(userbot.username)
                                get = await app.get_chat_member(chat_id, userbot.id)
                                resolved = True
                            except UserNotParticipant:
                                raise
                            except Exception:
                                pass
                        if not resolved:
                            try:
                                get = await userbot.get_chat_member(chat_id, "me")
                            except (UserNotParticipant, PeerIdInvalid, ChannelPrivate):
                                raise UserNotParticipant
                    except ChatAdminRequired:
                        return await message.reply_text(_["call_1"])
                    if (
                        get.status == ChatMemberStatus.BANNED
                        or get.status == ChatMemberStatus.RESTRICTED
                    ):
                        _ASSISTANT_MEMBER_CACHE.pop(chat_id, None)
                        from LakshmanMusic.utils.assistant_unban import (
                            try_auto_unban_assistant,
                        )

                        unbanned = await try_auto_unban_assistant(
                            app,
                            chat_id,
                            userbot.id,
                            getattr(userbot, "username", None),
                        )
                        if unbanned:
                            # Assistant was silently unbanned — let UserNotParticipant flow rejoin cleanly
                            raise UserNotParticipant
                        return await message.reply_text(
                            _["call_2"].format(
                                app.mention, userbot.id, userbot.name, userbot.username
                            )
                        )
                    _ASSISTANT_MEMBER_CACHE[chat_id] = now_mono + _ASSISTANT_MEMBER_TTL
                except UserNotParticipant:
                    _ASSISTANT_MEMBER_CACHE.pop(chat_id, None)
                    if chat_id in links:
                        invitelink = links[chat_id]
                    else:
                        if message.chat.username:
                            invitelink = message.chat.username
                            try:
                                await userbot.resolve_peer(invitelink)
                            except:
                                pass
                        else:
                            try:
                                invitelink = await app.export_chat_invite_link(chat_id)
                            except ChatAdminRequired:
                                return await message.reply_text(_["call_1"])
                            except Exception as e:
                                return await message.reply_text(
                                    _["call_3"].format(app.mention, type(e).__name__)
                                )

                    if invitelink.startswith("https://t.me/+"):
                        invitelink = invitelink.replace(
                            "https://t.me/+", "https://t.me/joinchat/"
                        )
                    myu = await message.reply_text(_["call_4"].format(app.mention))
                    try:
                        await asyncio.sleep(0.25)
                        await userbot.join_chat(invitelink)
                    except InviteRequestSent:
                        try:
                            try:
                                await app.approve_chat_join_request(chat_id, userbot.id)
                            except PeerIdInvalid:
                                if getattr(userbot, "username", None):
                                    await app.resolve_peer(userbot.username)
                                await app.approve_chat_join_request(chat_id, userbot.id)
                        except Exception as e:
                            return await message.reply_text(
                                _["call_3"].format(app.mention, type(e).__name__)
                            )
                        await asyncio.sleep(0.8)
                        await myu.edit(_["call_5"].format(app.mention))
                    except UserAlreadyParticipant:
                        pass
                    except Exception as e:
                        err_name = type(e).__name__
                        if err_name in ("ChannelPrivate", "UserBannedInChannel", "UserNotParticipant"):
                            from LakshmanMusic.utils.assistant_unban import (
                                try_auto_unban_assistant,
                            )

                            unbanned_retry = await try_auto_unban_assistant(
                                app,
                                chat_id,
                                userbot.id,
                                getattr(userbot, "username", None),
                            )
                            if unbanned_retry:
                                try:
                                    await asyncio.sleep(0.4)
                                    await userbot.join_chat(invitelink)
                                except UserAlreadyParticipant:
                                    pass
                                except Exception as retry_err:
                                    return await message.reply_text(
                                        _["call_3"].format(app.mention, type(retry_err).__name__)
                                    )
                            else:
                                await _safe_delete_msg(myu)
                                return await message.reply_text(
                                    _["call_2"].format(
                                        app.mention, userbot.id, userbot.name, userbot.username
                                    )
                                )
                        else:
                            return await message.reply_text(
                                _["call_3"].format(app.mention, err_name)
                            )

                    links[chat_id] = invitelink
                    _ASSISTANT_MEMBER_CACHE[chat_id] = time.monotonic() + _ASSISTANT_MEMBER_TTL

                    try:
                        await userbot.resolve_peer(chat_id)
                    except:
                        pass

        return await command(
            client,
            message,
            _,
            chat_id,
            video,
            channel,
            playmode,
            url,
            fplay,
        )

    return wrapper
