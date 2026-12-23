#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import html
import logging
import random
import re
import time

from py_yt import VideosSearch
from pyrogram import filters
from pyrogram.enums import ChatType, ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from LakshmanMusic.utils.inline.buttons import styled_button

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS, _boot_
from LakshmanMusic.plugins.sudo.sudoers import sudoers_list
from LakshmanMusic.utils.database import (
    add_served_chat,
    add_served_user,
    blacklisted_chats,
    get_lang,
    is_banned_user,
    is_on_off,
)
from LakshmanMusic.utils.decorators.language import LanguageStart
from LakshmanMusic.utils.formatters import get_readable_time
from LakshmanMusic.utils.inline import help_pannel, private_panel, start_panel
from LakshmanMusic.utils.owner_links import get_owner_links, get_safe_support_url
from config import BANNED_USERS
from strings import get_string

LOGGER = logging.getLogger(__name__)
_TAG_RE = re.compile(r"<[^>]+>")

EFFECT_ID = [
    5046509860389126442,
    5107584321108051014,
    5104841245755180586,
    5159385139981059251,
]


def _safe_mention(user, fallback: str = "Friend") -> str:
    if not user:
        return html.escape(fallback)
    uid = getattr(user, "id", None)
    raw_name = (getattr(user, "first_name", None) or getattr(user, "title", None) or fallback).strip()
    escaped_name = html.escape(raw_name or fallback)
    if uid:
        return f'<a href="tg://user?id={uid}">{escaped_name}</a>'
    return escaped_name


def _strip_html(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text or ""))


async def _reply_photo_safe(
    message: Message,
    photo: str,
    caption: str,
    reply_markup=None,
    effect_id: int | None = None,
):
    if effect_id is not None:
        try:
            return await message.reply_photo(
                photo=photo,
                message_effect_id=effect_id,
                caption=caption,
                reply_markup=reply_markup,
            )
        except Exception as exc:
            LOGGER.debug("reply_photo with effect_id failed: %s", exc)
    try:
        return await message.reply_photo(
            photo=photo,
            caption=caption,
            reply_markup=reply_markup,
        )
    except Exception as exc:
        LOGGER.warning("reply_photo failed, falling back to text: %s", exc)
    try:
        return await message.reply_text(
            text=caption,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception as exc:
        LOGGER.warning("reply_text HTML failed, falling back to plain text: %s", exc)
    plain = _strip_html(caption)
    try:
        return await message.reply_text(
            text=plain,
            reply_markup=reply_markup,
            parse_mode=ParseMode.DISABLED,
            disable_web_page_preview=True,
        )
    except Exception as exc:
        LOGGER.error("reply_text plain with markup failed, retrying without markup: %s", exc)
        return await message.reply_text(
            text=plain,
            parse_mode=ParseMode.DISABLED,
            disable_web_page_preview=True,
        )


@app.on_message(filters.command(["start"]) & filters.private & ~BANNED_USERS)
@LanguageStart
async def start_pm(client, message: Message, _):
    user = message.from_user
    if user:
        try:
            await add_served_user(user.id)
        except Exception as exc:
            LOGGER.warning("add_served_user failed for %s: %s", getattr(user, "id", "?"), exc)
    try:
        await message.react("🍓", big=True)
    except Exception:
        pass

    parts = (message.text or "").split()
    if len(parts) > 1:
        name = (message.text or "").split(None, 1)[1].strip()
        if name.startswith("ly_"):
            from LakshmanMusic.utils.lyrics_dm import pop_pending_dm_lyrics

            chunks = pop_pending_dm_lyrics(name[3:])
            if chunks:
                for chunk in chunks:
                    await message.reply_text(chunk, disable_web_page_preview=True)
                return
            return await message.reply_text(
                "<blockquote>📝 <b>Lʏʀɪᴄs ʟɪɴᴋ ᴇxᴘɪʀᴇᴅ.</b>\nTᴀᴘ <b>📝 Lʏʀɪᴄs</b> ᴏɴ ᴛʜᴇ ɢʀᴏᴜᴘ Nᴏᴡ Pʟᴀʏɪɴɢ ᴄᴀʀᴅ ᴀɢᴀɪɴ — ɴᴏᴡ ᴛʜᴀᴛ ʏᴏᴜ'ᴠᴇ sᴛᴀʀᴛᴇᴅ ᴛʜᴇ ʙᴏᴛ, ɪᴛ ᴡɪʟʟ ᴀʀʀɪᴠᴇ ɪɴsᴛᴀɴᴛʟʏ ɪɴ ʏᴏᴜʀ DM!</blockquote>"
            )
        if name[0:4] == "help":
            keyboard = help_pannel(_)
            return await _reply_photo_safe(
                message,
                photo=config.START_IMG_URL,
                caption=_["help_1"].format(get_safe_support_url(app.username)),
                reply_markup=keyboard,
            )
        if name[0:3] == "sud":
            if user and (user.id in SUDOERS or user.id == config.OWNER_ID):
                await sudoers_list(client=client, message=message, _=_)
                try:
                    if await is_on_off(2):
                        return await app.send_message(
                            chat_id=config.LOGGER_ID,
                            text=f"{_safe_mention(user)} ᴊᴜsᴛ sᴛᴀʀᴛᴇᴅ ᴛʜᴇ ʙᴏᴛ ᴛᴏ ᴄʜᴇᴄᴋ <b>sᴜᴅᴏʟɪsᴛ</b>.\n\n<b>ᴜsᴇʀ ɪᴅ :</b> <code>{user.id}</code>\n<b>ᴜsᴇʀɴᴀᴍᴇ :</b> @{user.username}",
                        )
                except Exception:
                    pass
                return
            # Non-sudo users hitting ?start=sud... fall through to normal welcome panel
        elif name[0:3] == "inf":
            m = await message.reply_text("🔎")
            query = (str(name)).replace("info_", "", 1).strip()
            try:
                from LakshmanMusic.utils.track_info import (
                    build_track_info_caption,
                    extract_clean_vidid,
                    fetch_dm_track_info,
                )

                info = await fetch_dm_track_info(query, default_thumb=config.START_IMG_URL)
                if not info or not info.get("title"):
                    vid_fallback = extract_clean_vidid(query)
                    if vid_fallback:
                        info = {
                            "title": f"YouTube Track ({vid_fallback})",
                            "duration": "N/A",
                            "views": "N/A",
                            "published": "N/A",
                            "channellink": f"https://www.youtube.com/watch?v={vid_fallback}",
                            "channel": "YouTube",
                            "link": f"https://www.youtube.com/watch?v={vid_fallback}",
                            "thumbnail": f"https://i.ytimg.com/vi/{vid_fallback}/hqdefault.jpg",
                        }
                    else:
                        try:
                            await m.edit_text("» ᴄᴏᴜʟᴅ ɴᴏᴛ ғᴇᴛᴄʜ ᴛʀᴀᴄᴋ ɪɴғᴏ.")
                        except Exception:
                            await message.reply_text("» ᴄᴏᴜʟᴅ ɴᴏᴛ ғᴇᴛᴄʜ ᴛʀᴀᴄᴋ ɪɴғᴏ.")
                        return

                searched_text = build_track_info_caption(_["start_6"], info, app.mention)
                yt_link = str(info.get("link") or "").strip()
                if not yt_link.startswith(("http://", "https://")):
                    yt_link = "https://www.youtube.com"

                support_url = (get_owner_links().get("support_url") or "").strip()
                has_valid_support = support_url.startswith(("http://", "https://"))

                styled_row = [styled_button(text=_["S_B_8"], style="primary", url=yt_link)]
                plain_row = [InlineKeyboardButton(text=_["S_B_8"], url=yt_link)]
                if has_valid_support:
                    styled_row.append(styled_button(text=_["S_B_9"], style="success", url=support_url))
                    plain_row.append(InlineKeyboardButton(text=_["S_B_9"], url=support_url))

                key = InlineKeyboardMarkup([styled_row])
                plain_key = InlineKeyboardMarkup([plain_row])

                sent = None
                photo_candidates = []
                thumb_u = str(info.get("thumbnail") or "").strip()
                if thumb_u.startswith(("http://", "https://")):
                    photo_candidates.append(thumb_u)
                if config.START_IMG_URL and config.START_IMG_URL not in photo_candidates:
                    photo_candidates.append(config.START_IMG_URL)

                # 1. Exact original LakshmanMusic delivery: app.send_photo with photo + caption + buttons
                for photo_url in photo_candidates:
                    if sent is not None:
                        break
                    for markup in (key, plain_key):
                        try:
                            sent = await app.send_photo(
                                chat_id=message.chat.id,
                                photo=photo_url,
                                caption=searched_text,
                                reply_markup=markup,
                            )
                            break
                        except Exception as send_exc:
                            LOGGER.warning(
                                "[start info_] send_photo failed (photo=%s): %s",
                                photo_url[:60],
                                send_exc,
                            )

                # 2. Fallback to formatted text message if photo upload rejected
                if sent is None:
                    for markup in (key, plain_key):
                        try:
                            sent = await app.send_message(
                                chat_id=message.chat.id,
                                text=searched_text,
                                reply_markup=markup,
                                disable_web_page_preview=False,
                            )
                            break
                        except Exception as txt_exc:
                            LOGGER.warning("[start info_] send_message HTML failed: %s", txt_exc)

                # 3. Last-resort edit of the searching message with plain text + direct link
                if sent is None:
                    plain_fallback = (
                        f"📌 Title: {info.get('title', 'Track')}\n"
                        f"⏳ Duration: {info.get('duration', 'N/A')}\n"
                        f"👀 Views: {info.get('views', 'N/A')}\n"
                        f"📎 Channel: {info.get('channel', 'YouTube')}\n"
                        f"🔗 YouTube: {yt_link}"
                    )
                    try:
                        await m.edit_text(
                            plain_fallback,
                            reply_markup=plain_key,
                            parse_mode=ParseMode.DISABLED,
                        )
                    except Exception:
                        await app.send_message(
                            chat_id=message.chat.id,
                            text=plain_fallback,
                            parse_mode=ParseMode.DISABLED,
                        )
                else:
                    try:
                        await m.delete()
                    except Exception:
                        pass

                try:
                    if await is_on_off(2) and user:
                        return await app.send_message(
                            chat_id=config.LOGGER_ID,
                            text=f"{_safe_mention(user)} ᴊᴜsᴛ sᴛᴀʀᴛᴇᴅ ᴛʜᴇ ʙᴏᴛ ᴛᴏ ᴄʜᴇᴄᴋ <b>ᴛʀᴀᴄᴋ ɪɴғᴏʀᴍᴀᴛɪᴏɴ</b>.\n\n<b>ᴜsᴇʀ ɪᴅ :</b> <code>{user.id}</code>\n<b>ᴜsᴇʀɴᴀᴍᴇ :</b> @{user.username}",
                        )
                except Exception:
                    pass
                return
            except Exception as exc:
                LOGGER.exception("[start info_] unhandled error for %r: %s", name, exc)
                fallback_url = f"https://www.youtube.com/watch?v={query}" if query else "https://www.youtube.com"
                try:
                    await m.edit_text(
                        f"🎵 Track Link:\n{fallback_url}",
                        parse_mode=ParseMode.DISABLED,
                    )
                except Exception:
                    try:
                        await app.send_message(
                            chat_id=message.chat.id,
                            text=f"🎵 Track Link:\n{fallback_url}",
                            parse_mode=ParseMode.DISABLED,
                        )
                    except Exception:
                        pass
                return

    from LakshmanMusic.utils.dashboard_video import get_dashboard_video
    from LakshmanMusic.utils.database import get_active_chats
    from LakshmanMusic.utils.font import sans_bold
    from LakshmanMusic.utils.inline.start import build_start_home_payload
    from LakshmanMusic.utils.rich_ui import play_welcome_animation, send_rich_panel

    await play_welcome_animation(
        message.chat.id,
        sans_bold("WELCOME BACK!"),
        max_duration=3.0,
    )

    is_sudo_user = bool(user and (int(user.id) == int(config.OWNER_ID) or int(user.id) in SUDOERS))
    uptime_txt = get_readable_time(int(time.time() - _boot_))
    try:
        active_vc_count = len(await get_active_chats())
    except Exception:
        active_vc_count = 0

    vid = await get_dashboard_video()
    hero_id = vid["file_id"] if (vid.get("file_id") and vid.get("enabled")) else ""
    hero_kind = str(vid.get("kind") or "video")

    home = build_start_home_payload(
        _,
        user,
        is_sudo=is_sudo_user,
        uptime_txt=uptime_txt,
        active_vc_count=active_vc_count,
        hero_id=hero_id,
        hero_kind=hero_kind,
    )
    res = await send_rich_panel(
        message.chat.id,
        **home,
        typing_effect=False,
        fallback_client=client,
    )
    if not res.get("ok"):
        caption = _["start_2"].format(_safe_mention(user), app.mention)
        await _reply_photo_safe(
            message,
            photo=config.START_IMG_URL,
            effect_id=random.choice(EFFECT_ID),
            caption=caption,
            reply_markup=InlineKeyboardMarkup(home["action_buttons"] + home["control_buttons"]),
        )
    try:
        if await is_on_off(2) and user:
            return await app.send_message(
                chat_id=config.LOGGER_ID,
                text=f"{_safe_mention(user)} ᴊᴜsᴛ sᴛᴀʀᴛᴇᴅ ᴛʜᴇ ʙᴏᴛ.\n\n<b>ᴜsᴇʀ ɪᴅ :</b> <code>{user.id}</code>\n<b>ᴜsᴇʀɴᴀᴍᴇ :</b> @{user.username}",
            )
    except Exception:
        pass


@app.on_message(filters.command(["start"]) & filters.group & ~BANNED_USERS)
@LanguageStart
async def start_gp(client, message: Message, _):
    from LakshmanMusic.utils.database import get_active_chats
    from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    out = start_panel(_)
    uptime = get_readable_time(int(time.time() - _boot_))
    bot_display = (getattr(app, "name", None) or "LakshmanMusic").strip()
    try:
        vc_count = len(await get_active_chats())
    except Exception:
        vc_count = 0

    res = await send_rich_panel(
        message.chat.id,
        title=f"🎵 {sans_bold(bot_display)} ✨",
        body_html=f"<i>{sans_bold_italic('Voice Chat Music Player')} — {small_caps('Ready to stream in this group!')}</i>",
        table_headers=[small_caps("Info"), small_caps("Value")],
        table_rows=[
            (f"🟢 {small_caps('Status')}", f"<b>{small_caps('Online')}</b>"),
            (f"⏱ {small_caps('Uptime')}", f"<code>{html.escape(str(uptime))}</code>"),
            (f"🎙 {small_caps('Active VCs')}", f"<b>{vc_count}</b>"),
            (f"💬 {small_caps('Group')}", html.escape(str(message.chat.title or "Group"))),
        ],
        quote_html=f"💡 {small_caps('Start a Voice Chat & send')} <code>/play song</code> {small_caps('to listen together!')}",
        action_buttons=out,
        heading_level=1,
        fallback_client=client,
    )
    if not res.get("ok"):
        cap = _["start_1"].format(app.mention, uptime)
        await message.reply_text(
            text=cap,
            reply_markup=InlineKeyboardMarkup(out),
            disable_web_page_preview=True,
        )
    return await add_served_chat(message.chat.id)


@app.on_message(filters.new_chat_members, group=-1)
async def welcome(client, message: Message):
    from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    for member in message.new_chat_members:
        try:
            language = await get_lang(message.chat.id)
            _ = get_string(language)
            if await is_banned_user(member.id):
                try:
                    await message.chat.ban_member(member.id)
                except Exception:
                    pass
            if member.id == app.id:
                if message.chat.type != ChatType.SUPERGROUP:
                    await message.reply_text(_["start_4"])
                    return await app.leave_chat(message.chat.id)
                if message.chat.id in await blacklisted_chats():
                    await message.reply_text(
                        _["start_5"].format(
                            app.mention,
                            f"https://t.me/{app.username}?start=sudolist",
                            get_safe_support_url(app.username),
                        ),
                        disable_web_page_preview=True,
                    )
                    return await app.leave_chat(message.chat.id)

                await add_served_chat(message.chat.id)
                adder_name = (
                    message.from_user.first_name
                    if message.from_user and getattr(message.from_user, "first_name", None)
                    else (message.chat.title or "Admin")
                )
                bot_display = (getattr(app, "name", None) or "LakshmanMusic").strip()
                chat_title = html.escape(str(message.chat.title or "Group"))
                out = start_panel(_)
                res = await send_rich_panel(
                    message.chat.id,
                    title=f"🎉 {sans_bold('THANKS FOR ADDING ME!')}",
                    body_html=f"<i>{sans_bold_italic(bot_display)} — {small_caps('HD Music & Video Streaming Bot')}</i>",
                    table_headers=[small_caps("Detail"), small_caps("Info")],
                    table_rows=[
                        (f"👋 {small_caps('Added By')}", _safe_mention(message.from_user, fallback=str(adder_name))),
                        (f"💬 {small_caps('Group')}", f"<b>{chat_title}</b>"),
                        (f"🤖 {small_caps('Bot')}", app.mention),
                        (f"🟢 {small_caps('Status')}", f"<b>{small_caps('Ready to Play')}</b>"),
                    ],
                    quote_html=f"💡 {small_caps('Start a Voice Chat & use')} <code>/play</code> {small_caps('to stream music instantly!')}",
                    action_buttons=out,
                    heading_level=1,
                    fallback_client=client,
                )
                if not res.get("ok"):
                    await message.reply_text(
                        text=_["start_3"].format(
                            html.escape(str(adder_name)),
                            app.mention,
                            chat_title,
                            app.mention,
                        ),
                        reply_markup=InlineKeyboardMarkup(out),
                        disable_web_page_preview=True,
                    )
        except Exception as ex:
            print(ex)
