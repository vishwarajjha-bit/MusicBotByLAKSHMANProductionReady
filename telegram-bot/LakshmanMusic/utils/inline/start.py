#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from pyrogram.types import InlineKeyboardButton

from LakshmanMusic import app
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import DEFAULT_LABELS, get_owner_links


def _format_slot_button_text(raw_label: str, default_label: str) -> str:
    """Use saved slot label (preserving any leading emoji) without doubling emojis."""
    text = (raw_label or "").strip() or default_label
    return text


def start_panel(_):
    links = get_owner_links()
    row = [
        styled_button(
            text=_["S_B_1"],
            style="success",
            url=f"https://t.me/{app.username}?startgroup=true",
        ),
    ]
    if links.get("support_url"):
        support_label = _format_slot_button_text(
            links.get("support_label", ""),
            DEFAULT_LABELS["support"],
        )
        row.append(
            styled_button(
                text=support_label,
                style="primary",
                url=links["support_url"],
            )
        )
    return [row]


def private_panel_groups(_, is_sudo: bool = False):
    """Split /start buttons into (action_rows, control_rows) for Bot API 10.1+ Rich Dashboard."""
    action_rows = [
        [
            styled_button(
                text=f"⚡ {small_caps('add me to your group')}",
                style="success",
                url=f"https://t.me/{app.username}?startgroup=true",
            )
        ],
        [
            styled_button(
                text=f"❓ {small_caps('help')}",
                style="danger",
                callback_data="settings_back_helper",
            ),
            styled_button(
                text=f"🌐 {small_caps('language')}",
                style="primary",
                callback_data="LG",
            ),
        ],
    ]

    control_rows = []
    links = get_owner_links()
    link_row = []
    if links.get("updates_url"):
        link_row.append(
            styled_button(
                text=_format_slot_button_text(
                    links.get("updates_label", ""),
                    DEFAULT_LABELS["updates"],
                ),
                style="primary",
                url=links["updates_url"],
            )
        )
    if links.get("support_url"):
        link_row.append(
            styled_button(
                text=_format_slot_button_text(
                    links.get("support_label", ""),
                    DEFAULT_LABELS["support"],
                ),
                style="success",
                url=links["support_url"],
            )
        )
    if link_row:
        control_rows.append(link_row)

    if links.get("custom_url"):
        control_rows.append(
            [
                styled_button(
                    text=_format_slot_button_text(
                        links.get("custom_label", ""),
                        DEFAULT_LABELS["custom"],
                    ),
                    style="success",
                    url=links["custom_url"],
                )
            ]
        )

    if is_sudo:
        control_rows.append(
            [
                styled_button(
                    text=f"⚡ {small_caps('admin panel')}",
                    style="primary",
                    callback_data="adm_home",
                ),
                styled_button(
                    text=f"🔗 {small_caps('bot links')}",
                    style="primary",
                    callback_data="owner_links_menu",
                ),
            ]
        )

    # Colourless DEVELOPER button fixed at the very bottom row
    control_rows.append(
        [
            InlineKeyboardButton(
                text="DEVELOPER",
                url="https://t.me/LakshmanX",
            )
        ]
    )
    return action_rows, control_rows


def private_panel(_, **_kwargs):
    action_rows, control_rows = private_panel_groups(_, is_sudo=False)
    return action_rows + control_rows


def build_start_home_payload(
    _,
    user,
    *,
    is_sudo: bool = False,
    uptime_txt: str = "0s",
    active_vc_count: int = 0,
    hero_id: str = "",
    hero_kind: str = "video",
):
    """Single source of truth for the DM /start Rich HTML Table Dashboard."""
    import html as _html

    from LakshmanMusic.utils.font import sans_bold, sans_bold_italic

    bot_display = (getattr(app, "name", None) or "LakshmanMusic").strip()
    if user:
        uid = getattr(user, "id", None)
        raw_name = (getattr(user, "first_name", None) or getattr(user, "title", None) or "Friend").strip()
        esc_name = _html.escape(raw_name or "Friend")
        user_mention = f'<a href="tg://user?id={uid}">{esc_name}</a>' if uid else esc_name
    else:
        user_mention = "Friend"

    action_rows, control_rows = private_panel_groups(_, is_sudo=is_sudo)
    title = f"🎵 {sans_bold(bot_display)} ✨"
    body = (
        f"<i>{sans_bold_italic('Voice Chat Music Player')} — "
        f"{small_caps('Fast, HD audio & video streaming for Telegram groups & channels.')}</i>"
    )
    table_headers = [small_caps("Feature"), small_caps("Status")]
    table_rows = [
        (f"👋 {small_caps('Welcome')}", user_mention),
        (f"🎧 {small_caps('Streaming')}", f"<b>{small_caps('HD Audio & Video')}</b>"),
        (f"🌐 {small_caps('Sources')}", f"<code>{small_caps('YT · Spotify · More')}</code>"),
        (f"🎙 {small_caps('Active VCs')}", f"<b>{int(active_vc_count)}</b>"),
        (f"⏱ {small_caps('Uptime')}", f"<code>{_html.escape(str(uptime_txt))}</code>"),
        (f"🟢 {small_caps('Status')}", f"<b>{small_caps('Online')}</b>"),
    ]
    quote_html = (
        f"💡 {small_caps('Add me to your group, start a Voice Chat & send')} "
        f"<code>/play</code> {small_caps('to stream instantly!')}"
    )
    return {
        "title": title,
        "body_html": body,
        "table_headers": table_headers,
        "table_rows": table_rows,
        "quote_html": quote_html,
        "action_buttons": action_rows,
        "control_buttons": control_rows,
        "hero_video_file_id": str(hero_id or ""),
        "hero_video_kind": str(hero_kind or "video"),
        "heading_level": 1,
    }
