#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from pyrogram.types import InlineKeyboardButton, WebAppInfo

import config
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


def private_panel(_, **_kwargs):
    buttons = []

    mini_app_url = getattr(config, "MINI_APP_URL", "").strip()
    if mini_app_url.startswith(("http://", "https://")):
        buttons.append(
            [
                styled_button(
                    text=f"🎧 {small_caps('mini app · stream music')}",
                    style="success",
                    web_app=WebAppInfo(url=mini_app_url),
                )
            ]
        )

    buttons.extend(
        [
            [
                styled_button(
                    text=f"⚡ {small_caps('add me to your group')}",
                    style="success",
                    url=f"https://t.me/{app.username}?startgroup=true",
                )
            ],
            [
                styled_button(
                    text=f"❓ {small_caps('help & commands')}",
                    style="primary",
                    callback_data="settings_back_helper",
                ),
            ],
        ]
    )

    links = get_owner_links()
    link_row = []
    if links.get("updates_url"):
        link_row.append(
            styled_button(
                text=small_caps(links.get("updates_label") or DEFAULT_LABELS["updates"]),
                style="primary",
                url=links["updates_url"],
            )
        )
    if links.get("support_url"):
        link_row.append(
            styled_button(
                text=DEFAULT_LABELS["support"],
                style="primary",
                url=links["support_url"],
            )
        )
    if link_row:
        buttons.append(link_row)

    bottom_row = [
        styled_button(
            text=f"🌐 {small_caps('language')}",
            style="primary",
            callback_data="LG",
        )
    ]
    if links.get("custom_url"):
        bottom_row.append(
            styled_button(
                text=small_caps(links.get("custom_label") or DEFAULT_LABELS["custom"]),
                style="success",
                url=links["custom_url"],
            )
        )
    buttons.append(bottom_row)

    # Colourless DEVELOPER button fixed at the very bottom row
    buttons.append(
        [
            InlineKeyboardButton(
                text="DEVELOPER",
                url="https://t.me/LakshmanX",
            )
        ]
    )

    return buttons
