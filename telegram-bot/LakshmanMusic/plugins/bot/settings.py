#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.
from time import time

from pyrogram import filters
from pyrogram.enums import ChatType
from pyrogram.errors import MessageNotModified
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
)
from LakshmanMusic.utils.inline.buttons import styled_button

import config
from LakshmanMusic import app
from LakshmanMusic.utils.database import (
    add_nonadmin_chat,
    get_authuser,
    get_authuser_names,
    get_playmode,
    get_playtype,
    get_queuelimit,
    get_upvote_count,
    is_dplay_enabled,
    is_group_auto_wrapped_enabled,
    is_mplay_enabled,
    is_nonadmin_chat,
    is_skipmode,
    is_vc_card_enabled,
    is_vc_invite_enabled,
    is_vc_joining_card_enabled,
    is_voteskip_enabled,
    remove_nonadmin_chat,
    set_dplay_enabled,
    set_group_auto_wrapped_enabled,
    set_mplay_status,
    set_playmode,
    set_playtype,
    set_queuelimit,
    set_upvotes,
    set_voteskip_enabled,
    skip_off,
    skip_on,
    vc_card_off,
    vc_card_on,
    vc_invite_off,
    vc_invite_on,
    vc_joining_card_off,
    vc_joining_card_on,
)
from LakshmanMusic.utils.decorators.admins import ActualAdminCB
from LakshmanMusic.utils.decorators.language import language, languageCB
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.group_controls import cycle_queuelimit_value
from LakshmanMusic.utils.inline.settings import (
    auth_users_markup,
    format_group_features_panel,
    group_features_markup,
    playmode_users_markup,
    setting_markup,
    vote_mode_markup,
)
from LakshmanMusic.utils.inline.start import private_panel
from LakshmanMusic.utils.owner_links import DEFAULT_LABELS, get_owner_links
from config import BANNED_USERS, OWNER_ID


@app.on_message(
    filters.command(["settings", "setting"]) & filters.group & ~BANNED_USERS
)
@language
async def settings_mar(client, message: Message, _):
    buttons = setting_markup(_)
    await message.reply_text(
        _["setting_1"].format(app.mention, message.chat.id, message.chat.title),
        reply_markup=InlineKeyboardMarkup(buttons),
    )


@app.on_callback_query(filters.regex("settings_helper") & ~BANNED_USERS)
@languageCB
async def settings_cb(client, CallbackQuery, _):
    try:
        await CallbackQuery.answer(_["set_cb_5"])
    except:
        pass
    buttons = setting_markup(_)
    return await CallbackQuery.edit_message_text(
        _["setting_1"].format(
            app.mention,
            CallbackQuery.message.chat.id,
            CallbackQuery.message.chat.title,
        ),
        reply_markup=InlineKeyboardMarkup(buttons),
    )


@app.on_callback_query(filters.regex("^bot_info_data$"))
async def show_bot_info(c: app, q: CallbackQuery):
    start = time()
    x = await c.send_message(q.message.chat.id, "ᴘɪɴɢ ᴘᴏɴɢ 💕..")
    delta_ping = time() - start
    await x.delete()
    txt = f"""💌 ᴘɪɴɢ ᴘᴏɴɢ ʙᴀʙʏ...

• ᴅᴀᴛᴀʙᴀsᴇ: ᴏɴʟɪɴᴇ
• ʏᴏᴜᴛᴜʙᴇ ᴀᴘɪ: ʀᴇsᴘᴏɴsɪᴠᴇ
• ʙᴏᴛ sᴇʀᴠᴇʀ: ʀᴜɴɴɪɴɢ sᴍᴏᴏᴛʜʟʏ
• ʀᴇsᴘᴏɴsᴇ ᴛɪᴍᴇ: ᴏᴘᴛɪᴍᴀʟ
• ᴀᴘɪ ᴘɪɴɢ: {delta_ping * 1000:.3f} ms   

• ᴇᴠᴇʀʏᴛʜɪɴɢ ʟᴏᴏᴋs ɢᴏᴏᴅ!
"""
    await q.answer(txt, show_alert=True)


@app.on_callback_query(filters.regex("shiv_aarumi") & ~BANNED_USERS)
@languageCB
async def support(client, CallbackQuery, _):
    links = get_owner_links()
    rows = [
        [styled_button(text="ᴅᴇᴠs", style="primary", user_id=config.OWNER_ID)],
    ]
    link_row = []
    if links.get("support_url"):
        link_row.append(
            styled_button(
                text=DEFAULT_LABELS["support"],
                style="success",
                url=links["support_url"],
            )
        )
    if links.get("updates_url"):
        link_row.append(
            styled_button(
                text=links.get("updates_label") or "ᴄʜᴀɴɴᴇʟ",
                style="primary",
                url=links["updates_url"],
            )
        )
    if link_row:
        rows.append(link_row)
    if links.get("custom_url"):
        rows.append(
            [
                styled_button(
                    text=links.get("custom_label") or "🔗 Link",
                    style="success",
                    url=links["custom_url"],
                )
            ]
        )
    rows.append(
        [styled_button(text="ʙᴀᴄᴋ", style="primary", callback_data="settingsback_helper")]
    )
    await CallbackQuery.edit_message_text(
        text="ʜᴇʀᴇ ᴀʀᴇ ꜱᴏᴍᴇ ɪᴍᴘᴏʀᴛᴀɴᴛ ʟɪɴᴋꜱ.",
        reply_markup=InlineKeyboardMarkup(rows),
    )


@app.on_callback_query(filters.regex("settingsback_helper") & ~BANNED_USERS)
@languageCB
async def settings_back_markup(client, CallbackQuery: CallbackQuery, _):
    try:
        await CallbackQuery.answer()
    except:
        pass
    if CallbackQuery.message.chat.type == ChatType.PRIVATE:
        try:
            await app.resolve_peer(OWNER_ID)
        except Exception:
            pass
        buttons = private_panel(_)
        return await CallbackQuery.edit_message_text(
            _["start_2"].format(CallbackQuery.from_user.mention, app.mention),
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    else:
        buttons = setting_markup(_)
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )


@app.on_callback_query(
    filters.regex(
        pattern=r"^(SEARCHANSWER|PLAYMODEANSWER|PLAYTYPEANSWER|AUTHANSWER|ANSWERVOMODE|VOTEANSWER|PM|AU|VM)$"
    )
    & ~BANNED_USERS
)
@languageCB
async def without_Admin_rights(client, CallbackQuery, _):
    command = CallbackQuery.matches[0].group(1)
    if command == "SEARCHANSWER":
        try:
            return await CallbackQuery.answer(_["setting_2"], show_alert=True)
        except:
            return
    if command == "PLAYMODEANSWER":
        try:
            return await CallbackQuery.answer(_["setting_5"], show_alert=True)
        except:
            return
    if command == "PLAYTYPEANSWER":
        try:
            return await CallbackQuery.answer(_["setting_6"], show_alert=True)
        except:
            return
    if command == "AUTHANSWER":
        try:
            return await CallbackQuery.answer(_["setting_3"], show_alert=True)
        except:
            return
    if command == "VOTEANSWER":
        try:
            return await CallbackQuery.answer(
                _["setting_8"],
                show_alert=True,
            )
        except:
            return
    if command == "ANSWERVOMODE":
        current = await get_upvote_count(CallbackQuery.message.chat.id)
        try:
            return await CallbackQuery.answer(
                _["setting_9"].format(current),
                show_alert=True,
            )
        except:
            return
    if command == "PM":
        try:
            await CallbackQuery.answer(_["set_cb_2"], show_alert=True)
        except:
            pass
        playmode = await get_playmode(CallbackQuery.message.chat.id)
        if playmode == "Direct":
            Direct = True
        else:
            Direct = None
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            Group = True
        else:
            Group = None
        playty = await get_playtype(CallbackQuery.message.chat.id)
        if playty == "Everyone":
            Playtype = None
        else:
            Playtype = True
        buttons = playmode_users_markup(_, Direct, Group, Playtype)
    if command == "AU":
        try:
            await CallbackQuery.answer(_["set_cb_1"], show_alert=True)
        except:
            pass
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            buttons = auth_users_markup(_, True)
        else:
            buttons = auth_users_markup(_)
    if command == "VM":
        mode = await is_skipmode(CallbackQuery.message.chat.id)
        current = await get_upvote_count(CallbackQuery.message.chat.id)
        buttons = vote_mode_markup(_, current, mode)
    try:
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    except MessageNotModified:
        return


@app.on_callback_query(filters.regex("FERRARIUDTI") & ~BANNED_USERS)
@ActualAdminCB
async def addition(client, CallbackQuery, _):
    callback_data = CallbackQuery.data.strip()
    mode = callback_data.split(None, 1)[1]
    if not await is_skipmode(CallbackQuery.message.chat.id):
        return await CallbackQuery.answer(_["setting_10"], show_alert=True)
    current = await get_upvote_count(CallbackQuery.message.chat.id)
    if mode == "M":
        final = current - 2
        print(final)
        if final == 0:
            return await CallbackQuery.answer(
                _["setting_11"],
                show_alert=True,
            )
        final = max(2, final)
        await set_upvotes(CallbackQuery.message.chat.id, final)
    else:
        final = current + 2
        print(final)
        if final == 17:
            return await CallbackQuery.answer(
                _["setting_12"],
                show_alert=True,
            )
        final = min(15, final)
        await set_upvotes(CallbackQuery.message.chat.id, final)
    buttons = vote_mode_markup(_, final, True)
    try:
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    except MessageNotModified:
        return


@app.on_callback_query(
    filters.regex(pattern=r"^(MODECHANGE|CHANNELMODECHANGE|PLAYTYPECHANGE)$")
    & ~BANNED_USERS
)
@ActualAdminCB
async def playmode_ans(client, CallbackQuery, _):
    command = CallbackQuery.matches[0].group(1)
    if command == "CHANNELMODECHANGE":
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            await add_nonadmin_chat(CallbackQuery.message.chat.id)
            Group = None
        else:
            await remove_nonadmin_chat(CallbackQuery.message.chat.id)
            Group = True
        playmode = await get_playmode(CallbackQuery.message.chat.id)
        if playmode == "Direct":
            Direct = True
        else:
            Direct = None
        playty = await get_playtype(CallbackQuery.message.chat.id)
        if playty == "Everyone":
            Playtype = None
        else:
            Playtype = True
        buttons = playmode_users_markup(_, Direct, Group, Playtype)
    if command == "MODECHANGE":
        try:
            await CallbackQuery.answer(_["set_cb_3"], show_alert=True)
        except:
            pass
        playmode = await get_playmode(CallbackQuery.message.chat.id)
        if playmode == "Direct":
            await set_playmode(CallbackQuery.message.chat.id, "Inline")
            Direct = None
        else:
            await set_playmode(CallbackQuery.message.chat.id, "Direct")
            Direct = True
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            Group = True
        else:
            Group = None
        playty = await get_playtype(CallbackQuery.message.chat.id)
        if playty == "Everyone":
            Playtype = False
        else:
            Playtype = True
        buttons = playmode_users_markup(_, Direct, Group, Playtype)
    if command == "PLAYTYPECHANGE":
        try:
            await CallbackQuery.answer(_["set_cb_3"], show_alert=True)
        except:
            pass
        playty = await get_playtype(CallbackQuery.message.chat.id)
        if playty == "Everyone":
            await set_playtype(CallbackQuery.message.chat.id, "Admin")
            Playtype = False
        else:
            await set_playtype(CallbackQuery.message.chat.id, "Everyone")
            Playtype = True
        playmode = await get_playmode(CallbackQuery.message.chat.id)
        if playmode == "Direct":
            Direct = True
        else:
            Direct = None
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            Group = True
        else:
            Group = None
        buttons = playmode_users_markup(_, Direct, Group, Playtype)
    try:
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    except MessageNotModified:
        return


@app.on_callback_query(filters.regex(pattern=r"^(AUTH|AUTHLIST)$") & ~BANNED_USERS)
@ActualAdminCB
async def authusers_mar(client, CallbackQuery, _):
    command = CallbackQuery.matches[0].group(1)
    if command == "AUTHLIST":
        _authusers = await get_authuser_names(CallbackQuery.message.chat.id)
        if not _authusers:
            try:
                return await CallbackQuery.answer(_["setting_4"], show_alert=True)
            except:
                return
        else:
            try:
                await CallbackQuery.answer(_["set_cb_4"], show_alert=True)
            except:
                pass
            j = 0
            await CallbackQuery.edit_message_text(_["auth_6"])
            msg = _["auth_7"].format(CallbackQuery.message.chat.title)
            for note in _authusers:
                _note = await get_authuser(CallbackQuery.message.chat.id, note)
                user_id = _note["auth_user_id"]
                admin_id = _note["admin_id"]
                admin_name = _note["admin_name"]
                try:
                    user = await app.get_users(user_id)
                    user = user.first_name
                    j += 1
                except:
                    continue
                msg += f"{j}➤ {user}[<code>{user_id}</code>]\n"
                msg += f"   {_['auth_8']} {admin_name}[<code>{admin_id}</code>]\n\n"
            upl = InlineKeyboardMarkup(
                [
                    [
                        styled_button(text=_["BACK_BUTTON"], style="primary", callback_data="AU"),
                        styled_button(
                            text=_["CLOSE_BUTTON"],
                            style="danger",
                            callback_data="close",
                        ),
                    ]
                ]
            )
            try:
                return await CallbackQuery.edit_message_text(msg, reply_markup=upl)
            except MessageNotModified:
                return
    try:
        await CallbackQuery.answer(_["set_cb_3"], show_alert=True)
    except:
        pass
    if command == "AUTH":
        is_non_admin = await is_nonadmin_chat(CallbackQuery.message.chat.id)
        if not is_non_admin:
            await add_nonadmin_chat(CallbackQuery.message.chat.id)
            buttons = auth_users_markup(_)
        else:
            await remove_nonadmin_chat(CallbackQuery.message.chat.id)
            buttons = auth_users_markup(_, True)
    try:
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    except MessageNotModified:
        return


@app.on_callback_query(filters.regex("VOMODECHANGE") & ~BANNED_USERS)
@ActualAdminCB
async def vote_change(client, CallbackQuery, _):
    CallbackQuery.matches[0].group(1)
    try:
        await CallbackQuery.answer(_["set_cb_3"], show_alert=True)
    except:
        pass
    mod = None
    if await is_skipmode(CallbackQuery.message.chat.id):
        await skip_off(CallbackQuery.message.chat.id)
    else:
        mod = True
        await skip_on(CallbackQuery.message.chat.id)
    current = await get_upvote_count(CallbackQuery.message.chat.id)
    buttons = vote_mode_markup(_, current, mod)

    try:
        return await CallbackQuery.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    except MessageNotModified:
        return


async def _load_group_features_state(chat_id: int) -> dict:
    return {
        "mplay": await is_mplay_enabled(chat_id),
        "dplay": await is_dplay_enabled(chat_id),
        "queuelimit": await get_queuelimit(chat_id),
        "voteskip": await is_voteskip_enabled(chat_id),
        "vccard": await is_vc_card_enabled(chat_id),
        "joiningcard": await is_vc_joining_card_enabled(chat_id),
        "invite": await is_vc_invite_enabled(chat_id),
        "wrapped": await is_group_auto_wrapped_enabled(chat_id),
    }


@app.on_callback_query(filters.regex("^GF_PANEL$") & ~BANNED_USERS)
@languageCB
async def group_features_panel_cb(client, CallbackQuery: CallbackQuery, _):
    chat = CallbackQuery.message.chat
    state = await _load_group_features_state(chat.id)
    try:
        await CallbackQuery.answer()
    except Exception:
        pass
    try:
        await CallbackQuery.edit_message_text(
            format_group_features_panel(chat.title or "This Group", state),
            reply_markup=InlineKeyboardMarkup(group_features_markup(_, state)),
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass


@app.on_callback_query(
    filters.regex(
        r"^GF_TOGGLE\|(mplay|dplay|queuelimit|voteskip|vccard|joiningcard|invite|wrapped)$"
    )
    & ~BANNED_USERS
)
@languageCB
async def group_features_toggle_cb(client, CallbackQuery: CallbackQuery, _):
    from LakshmanMusic.utils.admin_rights import check_user_vc_rights
    from LakshmanMusic.utils.mplay_guard import (
        CHANGE_INFO_DENIED_TEXT,
        check_user_change_info_rights,
        enforce_mplay_off_stop,
        format_mplay_actor_mention,
    )

    chat = CallbackQuery.message.chat
    chat_id = chat.id
    from_user = CallbackQuery.from_user
    uid = getattr(from_user, "id", None)
    key = CallbackQuery.matches[0].group(1)

    if key == "mplay":
        if not await check_user_change_info_rights(chat_id, uid):
            return await CallbackQuery.answer(CHANGE_INFO_DENIED_TEXT, show_alert=True)
        current = await is_mplay_enabled(chat_id)
        new_enabled = not current
        actor_mention = format_mplay_actor_mention(from_user)
        actor_name = (
            getattr(from_user, "first_name", None)
            or getattr(from_user, "username", None)
            or "Group Admin"
        )
        await set_mplay_status(
            chat_id,
            new_enabled,
            actor_id=uid,
            actor_name=actor_name,
            actor_mention=actor_mention,
        )
        if not new_enabled:
            await enforce_mplay_off_stop(chat_id)
        toast = (
            small_caps("music playback disabled!")
            if not new_enabled
            else small_caps("music playback enabled!")
        )
    else:
        if not await check_user_vc_rights(chat_id, uid, allow_authusers=False):
            return await CallbackQuery.answer(
                small_caps("only group voice chat admins can change group features."),
                show_alert=True,
            )

        if key == "dplay":
            cur = await is_dplay_enabled(chat_id)
            new_val = await set_dplay_enabled(chat_id, not cur)
            toast = (
                small_caps("duplicate songs allowed!")
                if new_val
                else small_caps("duplicate songs blocked!")
            )
        elif key == "queuelimit":
            cur = await get_queuelimit(chat_id)
            nxt = cycle_queuelimit_value(cur)
            saved = await set_queuelimit(chat_id, nxt)
            toast = (
                small_caps("queue limit disabled (unlimited).")
                if saved == 0
                else small_caps(f"queue limit set to {saved}/user.")
            )
        elif key == "voteskip":
            cur = await is_voteskip_enabled(chat_id)
            new_val = await set_voteskip_enabled(chat_id, not cur)
            toast = (
                small_caps("vote-skip enabled!")
                if new_val
                else small_caps("vote-skip disabled!")
            )
        elif key == "vccard":
            cur = await is_vc_card_enabled(chat_id)
            if cur:
                await vc_card_off(chat_id)
                toast = small_caps("vc start/end card turned off!")
            else:
                await vc_card_on(chat_id)
                toast = small_caps("vc start/end card turned on!")
        elif key == "joiningcard":
            cur = await is_vc_joining_card_enabled(chat_id)
            if cur:
                await vc_joining_card_off(chat_id)
                toast = small_caps("vc joining card turned off!")
            else:
                await vc_joining_card_on(chat_id)
                toast = small_caps("vc joining card turned on!")
        elif key == "invite":
            cur = await is_vc_invite_enabled(chat_id)
            if cur:
                await vc_invite_off(chat_id)
                toast = small_caps("vc invite card turned off!")
            else:
                await vc_invite_on(chat_id)
                toast = small_caps("vc invite card turned on!")
        else:  # wrapped
            cur = await is_group_auto_wrapped_enabled(chat_id)
            new_val = await set_group_auto_wrapped_enabled(chat_id, not cur)
            toast = (
                small_caps("weekly auto wrapped enabled!")
                if new_val
                else small_caps("weekly auto wrapped disabled!")
            )

    try:
        await CallbackQuery.answer(toast)
    except Exception:
        pass

    state = await _load_group_features_state(chat_id)
    try:
        await CallbackQuery.edit_message_text(
            format_group_features_panel(chat.title or "This Group", state),
            reply_markup=InlineKeyboardMarkup(group_features_markup(_, state)),
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass
