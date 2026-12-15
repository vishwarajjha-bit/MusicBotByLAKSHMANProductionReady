"""
Commands for Personal Recents (10), Group Recents (15), and Cross-Device Custom Playlists.
"""

import html
from pyrogram import filters
from pyrogram.enums import ChatType
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

import config
from LakshmanMusic import app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.decorators.language import language
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.playlists_sync import (
    add_track_to_user_custom_playlist,
    build_playlist_miniapp_url,
    can_queue_playlist_in_vc,
    create_shared_playlist,
    create_user_custom_playlist,
    delete_user_custom_playlist,
    enqueue_playlist_tracks_to_vc,
    format_playlist_card_html,
    get_group_recents,
    get_user_recents,
    list_user_custom_playlists,
)
from config import BANNED_USERS


@app.on_message(filters.command(["recents", "myrecents", "recent"]) & ~BANNED_USERS)
@language
async def user_recents_cmd(client, message: Message, _):
    user = message.from_user
    if not user:
        return
    tracks = await get_user_recents(user.id)
    is_group = message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)
    owner_name = user.first_name or user.username or "User"
    text = format_playlist_card_html(
        f"{owner_name}'s Recents",
        "Personal Recents · Max 10",
        tracks,
        max_items=10,
    )
    rows = []
    if tracks:
        action_row = []
        if is_group:
            action_row.append(
                styled_button(
                    text="▶️ Pʟᴀʏ Aʟʟ",
                    callback_data=f"pl_play|user_recents|{user.id}",
                    style="success",
                )
            )
        action_row.append(
            styled_button(
                text="🔗 Sʜᴀʀᴇ Lɪɴᴋ",
                callback_data=f"pl_share|user_recents|{user.id}",
                style="primary",
            )
        )
        rows.append(action_row)
    rows.append([styled_button(text=_["CLOSE_BUTTON"], callback_data="close", style="danger")])
    await message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(rows),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["grouprecents", "grecents", "grouprecent"]) & filters.group & ~BANNED_USERS)
@language
async def group_recents_cmd(client, message: Message, _):
    data = await get_group_recents(message.chat.id)
    tracks = data.get("tracks") or []
    gtitle = message.chat.title or data.get("group_title") or "Group"
    text = format_playlist_card_html(
        f"{gtitle} · Group Recents",
        "Group Recents · Max 15",
        tracks,
        max_items=15,
    )
    rows = []
    if tracks:
        rows.append(
            [
                styled_button(
                    text="▶️ Pʟᴀʏ ɪɴ VC (Aᴅᴍɪɴ)",
                    callback_data=f"pl_play|group_recents|{message.chat.id}",
                    style="success",
                ),
                styled_button(
                    text="🔗 Sʜᴀʀᴇ / Pᴇʀsᴏɴᴀʟ",
                    callback_data=f"pl_share|group_recents|{message.chat.id}",
                    style="primary",
                ),
            ]
        )
    rows.append([styled_button(text=_["CLOSE_BUTTON"], callback_data="close", style="danger")])
    await message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(rows),
        disable_web_page_preview=True,
    )


@app.on_message(filters.command(["playlist", "playlists", "myplaylists"]) & ~BANNED_USERS)
@language
async def custom_playlist_cmd(client, message: Message, _):
    user = message.from_user
    if not user:
        return
    parts = (message.text or "").split(None, 2)
    sub = parts[1].strip().lower() if len(parts) > 1 else ""
    arg = parts[2].strip() if len(parts) > 2 else ""

    if sub in ("create", "new"):
        if not arg:
            return await message.reply_text(
                "<blockquote>🎵 <b>Usᴀɢᴇ :</b> <code>/playlist create My Mix</code></blockquote>"
            )
        res = await create_user_custom_playlist(user.id, arg)
        if not res.get("ok"):
            return await message.reply_text(f"❌ {html.escape(str(res.get('error', 'Failed')))}")
        pl = res["playlist"]
        return await message.reply_text(
            "<blockquote>"
            f"✅ <b>Pʟᴀʏʟɪsᴛ Cʀᴇᴀᴛᴇᴅ :</b> {html.escape(pl['name'])}\n"
            "☁️ <i>Sʏɴᴄᴇᴅ ᴀᴄʀᴏss ᴀʟʟ ʏᴏᴜʀ ᴅᴇᴠɪᴄᴇs &amp; Mɪɴɪ Aᴘᴘ.</i>\n"
            f"➕ Usᴇ <code>/playlist add {html.escape(pl['name'])}</code> ᴡʜɪʟᴇ ᴀ sᴏɴɢ ɪs ᴘʟᴀʏɪɴɢ ᴛᴏ sᴀᴠᴇ ɪᴛ."
            "</blockquote>"
        )

    if sub in ("add", "save"):
        if not arg:
            return await message.reply_text(
                "<blockquote>➕ <b>Usᴀɢᴇ :</b> <code>/playlist add My Mix</code> (sᴀᴠᴇs ᴄᴜʀʀᴇɴᴛ VC sᴏɴɢ)</blockquote>"
            )
        playing = db.get(message.chat.id)
        if not playing:
            return await message.reply_text("❌ Nᴏ sᴏɴɢ ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴘʟᴀʏɪɴɢ ɪɴ ᴛʜɪs ɢʀᴏᴜᴘ VC.")
        head = playing[0]
        res = await add_track_to_user_custom_playlist(
            user.id,
            arg,
            {
                "vidid": head.get("vidid"),
                "title": head.get("title"),
                "artist": f"Requested by {head.get('by', 'Member')}",
                "duration": head.get("seconds") or 0,
                "coverUrl": head.get("thumb") or "",
                "streamType": head.get("streamtype") or "audio",
            },
        )
        if not res.get("ok"):
            return await message.reply_text(f"❌ {html.escape(str(res.get('error', 'Failed')))}")
        pl = res["playlist"]
        return await message.reply_text(
            "<blockquote>"
            f"✅ <b>Aᴅᴅᴇᴅ ᴛᴏ {html.escape(pl['name'])} :</b> {html.escape(str(head.get('title', 'Track'))[:48])}\n"
            f"📋 <b>Tᴏᴛᴀʟ Tʀᴀᴄᴋs :</b> <code>{len(pl.get('tracks') or [])}</code>"
            "</blockquote>"
        )

    if sub in ("delete", "del", "remove"):
        if not arg:
            return await message.reply_text(
                "<blockquote>🗑 <b>Usᴀɢᴇ :</b> <code>/playlist delete My Mix</code></blockquote>"
            )
        res = await delete_user_custom_playlist(user.id, arg)
        if not res.get("ok"):
            return await message.reply_text(f"❌ {html.escape(str(res.get('error', 'Not found')))}")
        return await message.reply_text(
            f"<blockquote>🗑 <b>Dᴇʟᴇᴛᴇᴅ Pʟᴀʏʟɪsᴛ :</b> {html.escape(str(res.get('name', arg)))}</blockquote>"
        )

    # Default: list user's cross-device custom playlists
    pls = await list_user_custom_playlists(user.id)
    is_group = message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)
    lines = [
        f"☁️ <b>{html.escape(user.first_name or 'Your')} — Cʟᴏᴜᴅ Pʟᴀʏʟɪsᴛs</b>",
        "",
    ]
    rows = []
    if not pls:
        lines.append("<i>Nᴏ ᴄᴜsᴛᴏᴍ ᴘʟᴀʏʟɪsᴛs ʏᴇᴛ.</i>")
    else:
        for idx, pl in enumerate(pls[:8], start=1):
            pname = str(pl.get("name") or "Playlist")
            tcount = len(pl.get("tracks") or [])
            lines.append(f"<b>{idx}.</b> {html.escape(pname)} — <code>{tcount} tracks</code>")
            pid = str(pl.get("id") or "")
            if pid and tcount > 0:
                btn_row = []
                if is_group:
                    btn_row.append(
                        styled_button(
                            text=f"▶️ {pname[:14]}",
                            callback_data=f"pl_play|custom|{user.id}|{pid}",
                            style="success",
                        )
                    )
                btn_row.append(
                    styled_button(
                        text=f"🔗 Sʜᴀʀᴇ {pname[:12]}",
                        callback_data=f"pl_share|custom|{user.id}|{pid}",
                        style="primary",
                    )
                )
                rows.append(btn_row)

    lines.extend(
        [
            "",
            "• <code>/playlist create &lt;name&gt;</code> — Cʀᴇᴀᴛᴇ ᴄʟᴏᴜᴅ ᴘʟᴀʏʟɪsᴛ",
            "• <code>/playlist add &lt;name&gt;</code> — Sᴀᴠᴇ ᴄᴜʀʀᴇɴᴛ VC sᴏɴɢ",
            "• <code>/recents</code> — Yᴏᴜʀ 10 ʀᴇᴄᴇɴᴛ sᴏɴɢs",
            "• <code>/grouprecents</code> — Gʀᴏᴜᴘ's 15 ʀᴇᴄᴇɴᴛ sᴏɴɢs",
        ]
    )
    rows.append([styled_button(text=_["CLOSE_BUTTON"], callback_data="close", style="danger")])
    await message.reply_text(
        "<blockquote>" + "\n".join(lines) + "</blockquote>",
        reply_markup=InlineKeyboardMarkup(rows),
        disable_web_page_preview=True,
    )


@app.on_callback_query(filters.regex(r"^pl_(play|share)\|") & ~BANNED_USERS)
async def playlist_callback_handler(client, query: CallbackQuery):
    parts = (query.data or "").split("|")
    if len(parts) < 3:
        return await query.answer("Invalid playlist action.", show_alert=True)

    action = parts[0]  # pl_play or pl_share
    kind = parts[1]
    target_id = parts[2]
    extra_id = parts[3] if len(parts) > 3 else ""

    tracks = []
    name = "Playlist"
    owner_name = query.from_user.first_name or "Listener"
    owner_uid = query.from_user.id

    if kind == "user_recents":
        try:
            uid = int(target_id)
        except ValueError:
            uid = owner_uid
        tracks = await get_user_recents(uid)
        name = f"{owner_name}'s Recents"
        owner_uid = uid
    elif kind == "group_recents":
        try:
            cid = int(target_id)
        except ValueError:
            cid = query.message.chat.id
        gr = await get_group_recents(cid)
        tracks = gr.get("tracks") or []
        name = f"{gr.get('group_title') or 'Group'} · Group Recents"
    elif kind == "custom":
        try:
            uid = int(target_id)
        except ValueError:
            uid = owner_uid
        pls = await list_user_custom_playlists(uid)
        found = next((p for p in pls if str(p.get("id")) == extra_id), None)
        if found:
            tracks = found.get("tracks") or []
            name = str(found.get("name") or "Custom Playlist")
            owner_uid = uid

    if not tracks:
        return await query.answer("This playlist is empty.", show_alert=True)

    if action == "pl_share":
        await query.answer("Generating share link...")
        shared = await create_shared_playlist(
            kind=kind,
            name=name,
            owner_name=owner_name,
            tracks=tracks,
            user_id=owner_uid if kind != "group_recents" else None,
            playlist_id=extra_id or None,
            chat_id=int(target_id) if kind == "group_recents" else None,
            bot_username=getattr(app, "username", "") or "",
        )
        if not shared.get("ok"):
            return await query.answer(str(shared.get("error", "Could not share.")), show_alert=True)
        link = shared.get("telegramLink") or ""
        share_id = str((shared.get("shared") or {}).get("id") or shared.get("token") or "")
        is_private = query.message.chat.type == ChatType.PRIVATE
        miniapp_url = build_playlist_miniapp_url(
            share_id,
            bot_username=getattr(app, "username", "") or "",
            mini_app_short_name=str(getattr(config, "MINI_APP_SHORT_NAME", "") or ""),
            mini_app_url=str(getattr(config, "MINI_APP_URL", "") or ""),
            for_webapp_button=is_private,
        )
        card = format_playlist_card_html(
            name,
            "Shareable Playlist Link",
            tracks,
            share_link=link,
            max_items=10,
        )
        reply_rows = []
        if miniapp_url:
            if is_private and str(getattr(config, "MINI_APP_URL", "") or "").startswith(("https://", "http://")):
                reply_rows.append(
                    [
                        InlineKeyboardButton(
                            text="🎧 Pʟᴀʏ ɪɴ Mɪɴɪ Aᴘᴘ (Pᴇʀsᴏɴᴀʟ)",
                            web_app=WebAppInfo(url=miniapp_url),
                        )
                    ]
                )
            else:
                reply_rows.append(
                    [
                        styled_button(
                            text="🎧 Pʟᴀʏ ɪɴ Mɪɴɪ Aᴘᴘ (Pᴇʀsᴏɴᴀʟ)",
                            url=miniapp_url,
                            style="success",
                        )
                    ]
                )
        reply_rows.append([styled_button(text="✕ Cʟᴏsᴇ", callback_data="close", style="danger")])
        return await query.message.reply_text(
            card,
            reply_markup=InlineKeyboardMarkup(reply_rows),
            disable_web_page_preview=True,
        )

    # pl_play (group VC full queue — strictly Group Admins / Auth Users / Owner)
    if query.message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return await query.answer("Use /play <share link> inside a group to play in VC!", show_alert=True)

    is_allowed_vc = await can_queue_playlist_in_vc(
        client,
        query.message.chat.id,
        query.from_user.id,
    )
    if not is_allowed_vc:
        return await query.answer(
            "🔒 Only Group Admins can play full playlists directly in VC! Tap Share / Personal to listen natively in your Mini App.",
            show_alert=True,
        )

    await query.answer(f"Queueing {len(tracks)} songs into VC...")
    status = await query.message.reply_text(
        f"⏳ <b>Qᴜᴇᴜᴇɪɴɢ {len(tracks)} ᴛʀᴀᴄᴋs ғʀᴏᴍ {html.escape(name[:36])}...</b>"
    )
    res = await enqueue_playlist_tracks_to_vc(
        chat_id=query.message.chat.id,
        original_chat_id=query.message.chat.id,
        tracks=tracks,
        playlist_name=name,
        requester_name=owner_name,
        requester_id=query.from_user.id,
        video=False,
        status_msg=status,
    )
    if not res.get("ok"):
        try:
            await status.edit_text(f"❌ {html.escape(str(res.get('error', 'Failed to queue playlist')))}")
        except Exception:
            pass
