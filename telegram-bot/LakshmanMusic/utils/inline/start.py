#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from pyrogram.types import InlineKeyboardButton

from LakshmanMusic import app
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import DEFAULT_LABELS, get_owner_links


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
        row.append(
            styled_button(
                text=_["S_B_2"],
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
                text=f"📢 {small_caps(links.get('updates_label') or DEFAULT_LABELS['updates'])}",
                style="primary",
                url=links["updates_url"],
            )
        )
    if links.get("support_url"):
        link_row.append(
            styled_button(
                text=f"💬 {small_caps(DEFAULT_LABELS['support'])}",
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
                    text=f"✨ {small_caps(links.get('custom_label') or DEFAULT_LABELS['custom'])}",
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
                )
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
