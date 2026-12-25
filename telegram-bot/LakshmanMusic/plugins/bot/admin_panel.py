"""
Unified DM Admin Panel (`/admin`, `/panel`, `/autodmpanel`) for Owner & Sudo.

- Bot API 10.1–10.4 Rich Messaging UI with DM typing draft effect (`sendRichMessageDraft`).
- Live Music API Manager (`Set New API` 2-step DM prompt + 1-tap `Reset API` to `.env`,
  MongoDB-persisted, zero restart, masked key display, auto-deletes user's key message).
- Full Join-Request Auto-DM Manager (`/autodmpanel`):
  - ON/OFF kill switch
  - Live pending queue count & reached/blocked stats
  - Cooldown presets (Off, 15m, 1h, 6h, 24h)
  - Unlimited custom buttons manager (`Title | URL | style` pipe parser + individual delete)
- Quick Owner/Sudo controls overview (Active VCs, Maintenance, AutoEnd, AutoLeave,
  Sudoers [add/del strictly Owner-only], Start Intro, Bot Links, Broadcast, Restart).
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

from pyrogram import filters
from pyrogram.types import CallbackQuery, Message

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.plugins.misc.join_request_dm import (
    COOLDOWN_PRESETS,
    add_auto_dm_button,
    delete_auto_dm_button,
    get_auto_dm_stats,
    set_auto_dm_cooldown,
    set_auto_dm_enabled,
    set_auto_dm_join_enabled,
)
from LakshmanMusic.utils.dashboard_video import (
    clear_dashboard_video,
    get_dashboard_video,
    set_dashboard_video,
    toggle_dashboard_video,
)
from LakshmanMusic.utils.database import (
    get_active_chats,
    get_active_video_chats,
    is_autoend,
    is_autoleave,
    is_maintenance,
)
from LakshmanMusic.utils.font import sans_bold, sans_bold_italic, small_caps
from LakshmanMusic.utils.rich_ui import edit_rich_panel, rich_button, send_rich_panel
from LakshmanMusic.utils.runtime_api_config import (
    get_api_status_snapshot,
    normalize_api_url,
    probe_api_health,
    reset_api_config_to_env,
    set_custom_api_config,
)

# Interactive DM state: {user_id: {"step": "api_url"|"api_key"|"autodm_add_btn", "url": str}}
_PENDING_ACTION: Dict[int, Dict[str, Any]] = {}


def _is_admin_user(user_id: Optional[int]) -> bool:
    if not user_id:
        return False
    return int(user_id) == int(config.OWNER_ID) or int(user_id) in SUDOERS


def clear_admin_pending_state(user_id: int) -> None:
    _PENDING_ACTION.pop(int(user_id), None)


def _clear_owner_link_pending(user_id: int) -> None:
    try:
        from LakshmanMusic.plugins.bot.owner_links import _PENDING_SLOT

        _PENDING_SLOT.pop(int(user_id), None)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# View Builders (Pure Rich HTML + Button Rows)
# ---------------------------------------------------------------------------

async def _build_admin_home_view(user_id: int):
    api = get_api_status_snapshot()
    dm_stats = await get_auto_dm_stats()
    active_audio = len(await get_active_chats())
    active_video = len(await get_active_video_chats())
    maint_off = await is_maintenance()  # True means maintenance is OFF (normal mode)
    autoend_on = await is_autoend()
    autoleave_on = await is_autoleave()

    role_label = "OWNER" if int(user_id) == int(config.OWNER_ID) else "SUDO"
    api_badge = "Custom Override" if api["is_override"] else ("Default (.env)" if api["source"] == "env" else "Not Set")
    dm_badge = "ON" if dm_stats["enabled"] else "OFF"
    maint_badge = "OFF" if maint_off else "ON"

    vid = await get_dashboard_video()
    vid_active = bool(vid.get("file_id") and vid.get("enabled"))
    vid_badge = f"ON ({'GIF' if vid.get('kind') == 'animation' else 'MP4'})" if vid_active else ("Saved (OFF)" if vid.get("file_id") else "Not Set")

    title = f"⚡ {sans_bold('Lakshman Control Center')} · {sans_bold(role_label)}"
    body = f"<i>{sans_bold_italic('Control Center')} — {small_caps('Standalone Voice Chat Music Bot')}</i>"
    table_headers = [small_caps("Metric"), small_caps("Status")]
    table_rows = [
        (f"🔑 {small_caps('API Source')}", f"<b>{html.escape(api_badge)}</b>"),
        (f"🌐 {small_caps('API URL')}", f"<code>{html.escape(str(api['active_url']))}</code>"),
        (f"🛡 {small_caps('API Key')}", f"<code>{html.escape(str(api['active_key_masked']))}</code>"),
        (f"🎬 {small_caps('Hero Video')}", f"<b>{vid_badge}</b>"),
        (f"📨 {small_caps('Auto-DM')}", f"<b>{dm_badge}</b> · {small_caps('Queue')}: <code>{dm_stats['pending_queue']}</code>"),
        (f"📊 {small_caps('DM Stats')}", f"<code>{dm_stats['reached_users']}</code> ok · <code>{dm_stats['blocked_users']}</code> fail"),
        (f"🎵 {small_caps('Active VCs')}", f"<b>{active_audio}</b> Audio / <b>{active_video}</b> Video"),
        (f"⚙ {small_caps('System')}", f"Maint: <b>{maint_badge}</b> · AutoEnd: <b>{'ON' if autoend_on else 'OFF'}</b>"),
    ]
    quote_html = f"💡 Cooldown: <code>{html.escape(str(dm_stats['cooldown_label']))}</code> · AutoLeave: <b>{'ON' if autoleave_on else 'OFF'}</b> · Secrets stay safe in <code>.env</code>."
    action_buttons = [
        [
            rich_button(f"🔑 {small_caps('Music API')}", callback_data="adm_api", style="primary"),
            rich_button(
                f"📨 {small_caps('Auto-DM Panel')}",
                callback_data="adm_dm",
                style="success" if dm_stats["enabled"] else "danger",
            ),
        ],
        [
            rich_button(f"🎙 {small_caps('Live VCs')} ({active_audio})", callback_data="owner_live_vcs", style="success"),
            rich_button(f"🌐 {small_caps('Joined Groups')}", callback_data="owner_groups_open", style="primary"),
        ],
    ]
    control_buttons = [
        [
            rich_button(
                f"🎬 {small_caps('Dashboard Video')}",
                callback_data="adm_video",
                style="success" if vid_active else "primary",
            ),
            rich_button(f"🎛 {small_caps('Sudo Controls')}", callback_data="adm_controls", style="primary"),
        ],
        [
            rich_button(f"🔗 {small_caps('Links & Intro')}", callback_data="adm_links", style="primary"),
            rich_button(f"🔄 {small_caps('Refresh')}", callback_data="adm_home", style="success"),
        ],
        [
            rich_button(f"✖ {small_caps('Close')}", callback_data="adm_close", style="danger"),
        ],
    ]
    return title, body, table_headers, table_rows, quote_html, action_buttons, control_buttons


async def _build_video_menu_view():
    vid = await get_dashboard_video()
    has_vid = bool(vid.get("file_id"))
    is_on = bool(has_vid and vid.get("enabled"))
    kind_label = "GIF / Animation" if vid.get("kind") == "animation" else "MP4 Video"

    title = f"🎬 {sans_bold('Dashboard Hero Video')}"
    body = f"<i>{sans_bold_italic('Admin Panel Media')} — {small_caps('Displayed right below dashboard headline')}</i>"
    t_hdr = [small_caps("Setting"), small_caps("Value")]
    t_rows = [
        (f"🎬 {small_caps('Media')}", "<b>Set</b>" if has_vid else "<b>Not Set</b>"),
        (f"🟢 {small_caps('Display')}" if is_on else f"🔴 {small_caps('Display')}", "<b>ON</b>" if is_on else "<b>OFF</b>"),
        (f"✨ {small_caps('Format')}", f"<b>{kind_label if has_vid else '—'}</b>"),
    ]
    quote_h = "Upload any MP4 video or GIF in DM. Bot API 10.1+ embeds it inside the Rich card; older clients fall back cleanly."
    act_btns = [
        [
            rich_button(f"📤 {small_caps('Upload Video / GIF')}", callback_data="adm_video_upload", style="success"),
            rich_button(
                small_caps(f"Display: {'ON' if is_on else 'OFF'}"),
                callback_data="adm_video_toggle",
                style="success" if is_on else "danger",
            ),
        ],
    ]
    ctl_btns = [
        [
            rich_button(f"🗑 {small_caps('Remove Video')}", callback_data="adm_video_clear", style="danger"),
            rich_button(f"⬅️ {small_caps('Dashboard')}", callback_data="adm_home", style="primary"),
        ],
    ]
    return title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns


async def _build_api_manager_view():
    api = get_api_status_snapshot()
    source_txt = "Custom Override (MongoDB)" if api["is_override"] else ("Default (.env)" if api["source"] == "env" else "Not Configured")
    title = f"🔑 {sans_bold('Music API Manager')}"
    body = f"<i>{sans_bold_italic('Live Switcher')} — {small_caps('Zero restart extraction & autoplay API')}</i>"
    table_headers = [small_caps("Setting"), small_caps("Value")]
    key_val = f"<code>{html.escape(str(api['active_key_masked']))}</code>"
    if int(api.get("active_key_count", 0)) > 1:
        cd_n = int(api.get("active_cooldown_count", 0))
        extra = f" · {cd_n} cooldown" if cd_n > 0 else " · round-robin"
        key_val = f"{key_val} <i>({extra.lstrip(' · ')})</i>"
    table_rows = [
        (f"📦 {small_caps('Source')}", f"<b>{html.escape(source_txt)}</b>"),
        (f"🌐 {small_caps('Active URL')}", f"<code>{html.escape(str(api['active_url']))}</code>"),
        (f"🛡 {small_caps('Active Key')}", key_val),
        (f"♻ {small_caps('.env URL')}", f"<code>{html.escape(str(api['env_url']))}</code>"),
        (f"🔐 {small_caps('.env Key')}", f"<code>{html.escape(str(api['env_key_masked']))}</code>"),
    ]
    quote_html = "Tip: Send multiple keys separated by commas (key1,key2,key3) to rotate per request. Messages are auto-deleted after saving."
    action_buttons = [
        [
            rich_button(f"✨ {small_caps('Set New API')}", callback_data="adm_api_set", style="success"),
            rich_button(f"♻ {small_caps('Reset (.env)')}", callback_data="adm_api_reset", style="danger"),
        ],
    ]
    control_buttons = [
        [
            rich_button(f"🩺 {small_caps('Test API')}", callback_data="adm_api_probe", style="primary"),
            rich_button(f"⬅ {small_caps('Dashboard')}", callback_data="adm_home", style="primary"),
        ],
    ]
    return title, body, table_headers, table_rows, quote_html, action_buttons, control_buttons


async def _build_auto_dm_view():
    st = await get_auto_dm_stats()
    status_txt = "ENABLED" if st["enabled"] else "DISABLED"
    join_enabled = bool(st.get("join_enabled", False))
    join_txt = "ENABLED" if join_enabled else "DISABLED"
    custom_btns = st["custom_buttons"]
    btn_lines = []
    for idx, b in enumerate(custom_btns, start=1):
        btn_lines.append(
            f"{idx}. <b>{html.escape(b['title'])}</b> [{b['style']}] → <code>{html.escape(b['url'][:40])}</code>"
        )
    btn_note = "\n".join(btn_lines) if btn_lines else "<i>No custom buttons added yet. Row 1 is always Add Me To Group.</i>"

    title = f"📨 {sans_bold('Auto-DM Panel')}"
    body = f"<i>{sans_bold_italic('Join Requests & Joins')} — {small_caps('Automated frosted-glass welcome card')}</i>"
    table_headers = [small_caps("Metric"), small_caps("Status")]
    table_rows = [
        (f"🟢 {small_caps('Request DM')}" if st["enabled"] else f"🔴 {small_caps('Request DM')}", f"<b>{status_txt}</b>"),
        (f"🟢 {small_caps('Normal Join DM')}" if join_enabled else f"🔴 {small_caps('Normal Join DM')}", f"<b>{join_txt}</b>"),
        (f"⏳ {small_caps('Pending Queue')}", f"<code>{st['pending_queue']}</code>"),
        (f"⏱ {small_caps('Cooldown')}", f"<code>{st['cooldown_label']}</code>"),
        (f"✅ {small_caps('Reached')}", f"<code>{st['reached_users']}</code>"),
        (f"🚫 {small_caps('Blocked')}", f"<code>{st['blocked_users']}</code>"),
        (f"🔗 {small_caps('Custom Buttons')}", f"<b>{len(custom_btns)}</b>"),
    ]
    quote_html = btn_note
    action_buttons = [
        [
            rich_button(
                small_caps(f"Request DM: {'ON' if st['enabled'] else 'OFF'}"),
                callback_data="adm_dm_toggle",
                style="success" if st["enabled"] else "danger",
            ),
            rich_button(
                small_caps(f"Join DM: {'ON' if join_enabled else 'OFF'}"),
                callback_data="adm_dm_join_toggle",
                style="success" if join_enabled else "danger",
            ),
        ],
        [
            rich_button(
                small_caps(f"Cooldown: {st['cooldown_label']}"),
                callback_data="adm_dm_cd_menu",
                style="primary",
            ),
        ],
    ]
    control_buttons = [
        [
            rich_button(f"➕ {small_caps('Add Button')}", callback_data="adm_dm_btn_add", style="success"),
            rich_button(f"🗑 {small_caps(f'Manage ({len(custom_btns)})')}", callback_data="adm_dm_btn_list", style="danger"),
        ],
        [
            rich_button(f"🔄 {small_caps('Refresh')}", callback_data="adm_dm", style="primary"),
            rich_button(f"⬅ {small_caps('Dashboard')}", callback_data="adm_home", style="primary"),
        ],
    ]
    return title, body, table_headers, table_rows, quote_html, action_buttons, control_buttons


async def _build_cooldown_menu_view():
    st = await get_auto_dm_stats()
    cur = int(st["cooldown_seconds"])
    title = f"⏱ {small_caps('auto-dm cooldown guard')}"
    body = (
        f"Current cooldown per <code>(user_id, chat_id)</code> : <b>{st['cooldown_label']}</b>\n\n"
        f"Repeat join requests within this window are ignored to prevent spam."
    )
    row1 = []
    row2 = []
    for idx, (label, sec) in enumerate(COOLDOWN_PRESETS):
        is_active = sec == cur
        btn = rich_button(
            f"{'✅ ' if is_active else ''}{label}",
            callback_data=f"adm_dm_cd_{sec}",
            style="success" if is_active else "primary",
        )
        (row1 if idx < 3 else row2).append(btn)
    buttons = [row1, row2, [rich_button("⬅ Back to Auto-DM", callback_data="adm_dm", style="primary")]]
    return title, body, buttons


async def _build_custom_buttons_list_view():
    st = await get_auto_dm_stats()
    custom_btns = st["custom_buttons"]
    title = f"🗑 {small_caps('manage custom buttons')}"
    if not custom_btns:
        body = "No custom buttons configured yet. Tap <b>Add Custom Button</b> to add unlimited link buttons."
    else:
        body = f"Tap any button below to delete it individually. ({len(custom_btns)} total)"
    rows: List[List[Dict[str, Any]]] = []
    for b in custom_btns[:25]:
        rows.append(
            [
                rich_button(
                    f"❌ {b['title'][:28]} ({b['style']})",
                    callback_data=f"adm_dm_btn_del_{b['id']}",
                    style="danger",
                )
            ]
        )
    rows.append(
        [
            rich_button("➕ Add Button", callback_data="adm_dm_btn_add", style="success"),
            rich_button("⬅ Back", callback_data="adm_dm", style="primary"),
        ]
    )
    return title, body, rows


def _build_controls_view(user_id: int):
    is_owner = int(user_id) == int(config.OWNER_ID)
    sudo_note = (
        "• <code>/addsudo</code> / <code>/delsudo</code> — Add or remove sudoers <i>(Owner Only)</i>\n"
        if is_owner
        else "• <code>/sudolist</code> — View sudoers <i>(add/del Owner Only)</i>\n"
    )
    title = f"🎛 {small_caps('sudo & owner commands')}"
    body = (
        f"• <code>/activevc</code> / <code>/activev</code> — Active voice & video chats\n"
        f"• <code>/maintenance enable|disable</code> — Toggle maintenance mode\n"
        f"• <code>/autoend enable|disable</code> — Auto-end empty voice chats\n"
        f"• <code>/autoleave enable|disable</code> — Auto-leave inactive chats\n"
        f"• <code>/logger enable|disable</code> — Activity logging\n"
        f"• <code>/broadcast</code> — Broadcast message to chats/users\n"
        f"• <code>/gban</code> / <code>/ungban</code> / <code>/blchat</code> — Moderation\n"
        f"• <code>/logs</code> / <code>/restart</code> / <code>/stats</code> — Diagnostics & reboot\n"
        f"{sudo_note}"
    )
    buttons = [[rich_button("⬅ Back to Admin", callback_data="adm_home", style="primary")]]
    return title, body, buttons


def _build_links_intro_view():
    title = f"🔗 {small_caps('bot links & start intro')}"
    body = (
        f"• <code>/links</code> · <code>/ownersettings</code> — Manage Updates, Support & Custom buttons\n"
        f"• <code>/setupdates</code> / <code>/setsupport</code> / <code>/setcustom</code>\n"
        f"• <code>/startintro</code> — Configure 3s /start intro emoji/sticker\n"
        f"• Bottom <b>DEVELOPER</b> button stays fixed & colourless."
    )
    buttons = [
        [rich_button(f"🔗 {small_caps('Manage Bot Links')}", callback_data="owner_links_menu", style="success")],
        [rich_button("⬅ Back to Admin", callback_data="adm_home", style="primary")],
    ]
    return title, body, buttons


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@app.on_message(filters.command(["admin", "panel"]) & filters.private)
async def cmd_admin_panel(client, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not _is_admin_user(uid):
        return await message.reply_text("⛔ This command is restricted to Owner and Sudo users.")
    clear_admin_pending_state(uid)
    vid = await get_dashboard_video()
    hero_id = vid["file_id"] if (vid.get("file_id") and vid.get("enabled")) else ""
    hero_kind = str(vid.get("kind") or "video")
    title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_admin_home_view(uid)
    await send_rich_panel(
        message.chat.id,
        title=title,
        body_html=body,
        table_headers=t_hdr,
        table_rows=t_rows,
        quote_html=quote_h,
        action_buttons=act_btns,
        control_buttons=ctl_btns,
        hero_video_file_id=hero_id,
        hero_video_kind=hero_kind,
        typing_effect=not bool(hero_id),
        fallback_client=client,
    )


@app.on_message(filters.command(["autodmpanel"]) & filters.private)
async def cmd_auto_dm_panel(client, message: Message):
    uid = message.from_user.id if message.from_user else None
    if not _is_admin_user(uid):
        return await message.reply_text("⛔ This command is restricted to Owner and Sudo users.")
    clear_admin_pending_state(uid)
    title, body, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_auto_dm_view()
    await send_rich_panel(
        message.chat.id,
        title=title,
        body_html=body,
        table_headers=t_hdr,
        table_rows=t_rows,
        quote_html=quote_h,
        action_buttons=act_btns,
        control_buttons=ctl_btns,
        typing_effect=True,
        fallback_client=client,
    )


# ---------------------------------------------------------------------------
# Callback Router
# ---------------------------------------------------------------------------

@app.on_callback_query(filters.regex(r"^adm_"))
async def cb_admin_router(client, query: CallbackQuery):
    uid = query.from_user.id if query.from_user else None
    if not _is_admin_user(uid):
        return await query.answer("Only Owner & Sudo users can access this panel.", show_alert=True)

    data = str(query.data or "")
    chat_id = query.message.chat.id
    msg_id = query.message.id

    if data == "adm_close":
        clear_admin_pending_state(uid)
        await query.answer("Closed")
        try:
            await query.message.delete()
        except Exception:
            pass
        return

    if data == "adm_home":
        clear_admin_pending_state(uid)
        await query.answer()
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_admin_home_view(uid)
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_api":
        clear_admin_pending_state(uid)
        await query.answer()
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_api_manager_view()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_api_set":
        _clear_owner_link_pending(uid)
        _PENDING_ACTION[int(uid)] = {"step": "api_url"}
        await query.answer()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=f"✨ {small_caps('set new music api')} (1/2)",
            body_html=(
                "Send the new Music API base URL in DM.\n"
                "Example: <code>https://your-music-api.example.com</code>\n\n"
                "<i>Next step will ask for the API Key (auto-deleted after saving).</i>"
            ),
            buttons=[[rich_button("❌ Cancel", callback_data="adm_api", style="danger")]],
        )

    if data == "adm_api_reset":
        clear_admin_pending_state(uid)
        await reset_api_config_to_env()
        await query.answer("API reset to .env defaults!", show_alert=True)
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_api_manager_view()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_api_probe":
        api = get_api_status_snapshot()
        active_url = str(api["active_url"])
        if not active_url.startswith(("http://", "https://")):
            return await query.answer("No API URL configured!", show_alert=True)
        from LakshmanMusic.utils.runtime_api_config import get_active_api_key

        ok, detail = await probe_api_health(active_url, get_active_api_key())
        await query.answer(
            f"{'Reachable ✅' if ok else 'Failed ❌'}: {detail}",
            show_alert=True,
        )
        return

    if data == "adm_dm":
        clear_admin_pending_state(uid)
        await query.answer()
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_auto_dm_view()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_dm_toggle":
        st = await get_auto_dm_stats()
        await set_auto_dm_enabled(not st["enabled"])
        await query.answer(f"Request Auto-DM turned {'OFF' if st['enabled'] else 'ON'}!")
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_auto_dm_view()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_dm_join_toggle":
        st = await get_auto_dm_stats()
        cur_join = bool(st.get("join_enabled", False))
        await set_auto_dm_join_enabled(not cur_join)
        await query.answer(f"Normal Join Auto-DM turned {'OFF' if cur_join else 'ON'}!")
        t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_auto_dm_view()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=t,
            body_html=b,
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
        )

    if data == "adm_dm_cd_menu":
        await query.answer()
        t, b, btns = await _build_cooldown_menu_view()
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data.startswith("adm_dm_cd_"):
        sec_str = data.replace("adm_dm_cd_", "", 1)
        if sec_str.isdigit():
            await set_auto_dm_cooldown(int(sec_str))
            await query.answer("Cooldown updated!")
        t, b, btns = await _build_cooldown_menu_view()
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data == "adm_dm_btn_list":
        await query.answer()
        t, b, btns = await _build_custom_buttons_list_view()
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data.startswith("adm_dm_btn_del_"):
        btn_id = data.replace("adm_dm_btn_del_", "", 1)
        removed = await delete_auto_dm_button(btn_id)
        await query.answer("Button deleted!" if removed else "Button not found.")
        t, b, btns = await _build_custom_buttons_list_view()
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data == "adm_dm_btn_add":
        _clear_owner_link_pending(uid)
        _PENDING_ACTION[int(uid)] = {"step": "autodm_add_btn"}
        await query.answer()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=f"➕ {small_caps('add custom auto-dm button')}",
            body_html=(
                "Send a button in DM using pipe format:\n\n"
                "• <code>Title | https://t.me/channel</code>\n"
                "• <code>Title | @username | success</code>\n"
                "• <code>Title | https://example.com | danger</code>\n\n"
                "<i>Styles:</i> <code>primary</code> (default) | <code>success</code> | <code>danger</code>"
            ),
            buttons=[[rich_button("❌ Cancel", callback_data="adm_dm", style="danger")]],
        )

    if data == "adm_controls":
        await query.answer()
        t, b, btns = _build_controls_view(uid)
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data == "adm_links":
        await query.answer()
        t, b, btns = _build_links_intro_view()
        return await edit_rich_panel(chat_id, msg_id, title=t, body_html=b, buttons=btns)

    if data == "adm_video":
        clear_admin_pending_state(uid)
        await query.answer()
        t, b, t_hdr, t_rows, q_h, act, ctl = await _build_video_menu_view()
        return await edit_rich_panel(
            chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
            table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
        )

    if data == "adm_video_upload":
        _clear_owner_link_pending(uid)
        _PENDING_ACTION[int(uid)] = {"step": "dashboard_video"}
        await query.answer()
        return await edit_rich_panel(
            chat_id,
            msg_id,
            title=f"📤 {sans_bold('Upload Dashboard Video / GIF')}",
            body_html="Send any <b>MP4 video</b> or <b>GIF / Animation</b> in DM right now.\n<i>It will be saved as the Admin Dashboard hero media.</i>",
            buttons=[[rich_button("❌ Cancel", callback_data="adm_video", style="danger")]],
        )

    if data == "adm_video_toggle":
        vid = await get_dashboard_video()
        if not vid.get("file_id"):
            return await query.answer("Upload a video or GIF first!", show_alert=True)
        updated = await toggle_dashboard_video()
        await query.answer(f"Dashboard video turned {'ON' if updated['enabled'] else 'OFF'}!")
        t, b, t_hdr, t_rows, q_h, act, ctl = await _build_video_menu_view()
        return await edit_rich_panel(
            chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
            table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
        )

    if data == "adm_video_clear":
        await clear_dashboard_video()
        await query.answer("Dashboard video removed!", show_alert=True)
        t, b, t_hdr, t_rows, q_h, act, ctl = await _build_video_menu_view()
        return await edit_rich_panel(
            chat_id, msg_id, title=t, body_html=b, table_headers=t_hdr,
            table_rows=t_rows, quote_html=q_h, action_buttons=act, control_buttons=ctl,
        )

    await query.answer()


# ---------------------------------------------------------------------------
# Private DM Text Input Interceptor (runs before owner_links.py group=-2)
# ---------------------------------------------------------------------------

@app.on_message(filters.private & filters.text & ~filters.regex(r"^/"), group=-3)
async def admin_panel_text_input(client, message: Message):
    if not message.from_user:
        return
    uid = int(message.from_user.id)
    state = _PENDING_ACTION.get(uid)
    if not state or not _is_admin_user(uid):
        return
    try:
        from LakshmanMusic.plugins.bot.owner_links import _PENDING_SLOT

        if _PENDING_SLOT.get(uid):
            return
    except Exception:
        pass

    step = state.get("step")
    text = str(message.text or "").strip()

    if step == "api_url":
        norm_url = normalize_api_url(text)
        if not norm_url:
            await send_rich_panel(
                message.chat.id,
                title="❌ Invalid URL",
                body_html="URL must start with <code>http://</code> or <code>https://</code>.",
                buttons=[[rich_button("❌ Cancel", callback_data="adm_api", style="danger")]],
                fallback_client=client,
            )
            await message.stop_propagation()
            return
        _PENDING_ACTION[uid] = {"step": "api_key", "url": norm_url}
        await send_rich_panel(
            message.chat.id,
            title=f"🔑 {small_caps('set new music api')} (2/2)",
            body_html=(
                f"URL saved: <code>{html.escape(norm_url)}</code>\n\n"
                "Now send the <b>API Key</b> (or send <code>none</code> if no key is required).\n"
                "For rotation across multiple keys, separate them with commas:\n"
                "<code>key1,key2,key3</code>\n\n"
                "<i>Your message will be auto-deleted right after saving for safety.</i>"
            ),
            buttons=[[rich_button("❌ Cancel", callback_data="adm_api", style="danger")]],
            fallback_client=client,
        )
        await message.stop_propagation()
        return

    if step == "api_key":
        saved_url = str(state.get("url") or "")
        clear_admin_pending_state(uid)
        # Auto-delete the user's raw key message for security
        try:
            await message.delete()
        except Exception:
            pass
        res = await set_custom_api_config(saved_url, text, updated_by=uid)
        if not res.get("ok"):
            await send_rich_panel(
                message.chat.id,
                title="❌ API Save Failed",
                body_html=html.escape(str(res.get("error") or "Invalid API configuration.")),
                buttons=[[rich_button("⬅ API Manager", callback_data="adm_api", style="primary")]],
                fallback_client=client,
            )
            await message.stop_propagation()
            return
        probe_ok, probe_msg = await probe_api_health(saved_url, "" if text.lower() in ("none", "off", "empty", "-") else text)
        _t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_api_manager_view()
        key_count = int(res.get("active_key_count", 0))
        pool_note = f"🔁 <b>{key_count} keys</b> rotating round-robin\n" if key_count > 1 else ""
        probe_note = f"✅ Health check: <code>{html.escape(probe_msg)}</code>" if probe_ok else f"⚠️ Health check: <code>{html.escape(probe_msg)}</code> (saved anyway)"
        await send_rich_panel(
            message.chat.id,
            title=f"✅ {sans_bold('New API Activated Live!')}",
            body_html=f"{pool_note}{probe_note}\n{b}",
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
            fallback_client=client,
        )
        await message.stop_propagation()
        return

    if step == "autodm_add_btn":
        ok, msg, _btn = await add_auto_dm_button(text)
        if not ok:
            await send_rich_panel(
                message.chat.id,
                title="❌ Invalid Button Format",
                body_html=(
                    f"{html.escape(msg)}\n\n"
                    "Example: <code>Updates | @mychannel | success</code>"
                ),
                buttons=[[rich_button("❌ Cancel", callback_data="adm_dm", style="danger")]],
                fallback_client=client,
            )
            await message.stop_propagation()
            return
        clear_admin_pending_state(uid)
        _t, b, t_hdr, t_rows, quote_h, act_btns, ctl_btns = await _build_auto_dm_view()
        await send_rich_panel(
            message.chat.id,
            title=f"✅ {sans_bold('Custom Button Added')}",
            body_html=f"{html.escape(msg)}\n{b}",
            table_headers=t_hdr,
            table_rows=t_rows,
            quote_html=quote_h,
            action_buttons=act_btns,
            control_buttons=ctl_btns,
            fallback_client=client,
        )
        await message.stop_propagation()
        return


# ---------------------------------------------------------------------------
# Private DM Video / GIF Upload Interceptor (Dashboard Hero Video)
# ---------------------------------------------------------------------------

@app.on_message(filters.private & (filters.video | filters.animation), group=-3)
async def admin_panel_video_input(client, message: Message):
    if not message.from_user:
        return
    uid = int(message.from_user.id)
    state = _PENDING_ACTION.get(uid)
    if not state or state.get("step") != "dashboard_video" or not _is_admin_user(uid):
        return

    media = message.animation or message.video
    if not media or not getattr(media, "file_id", None):
        return
    kind = "animation" if message.animation else "video"
    clear_admin_pending_state(uid)
    await set_dashboard_video(str(media.file_id), kind=kind, enabled=True)

    t, b, t_hdr, t_rows, q_h, act, ctl = await _build_video_menu_view()
    await send_rich_panel(
        message.chat.id,
        title=f"✅ {sans_bold('Dashboard Video Saved!')}",
        body_html=b,
        table_headers=t_hdr,
        table_rows=t_rows,
        quote_html=q_h,
        action_buttons=act,
        control_buttons=ctl,
        hero_video_file_id=str(media.file_id),
        hero_video_kind=kind,
        fallback_client=client,
    )
    await message.stop_propagation()
