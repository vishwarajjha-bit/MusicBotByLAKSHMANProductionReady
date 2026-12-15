#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from pyrogram.types import InlineKeyboardMarkup

from LakshmanMusic import app
from LakshmanMusic.utils.inline.buttons import styled_button

# All help categories (including Sudo/Owner reference pages) are viewable by everyone,
# matching the standard layout while command execution stays strictly SUDOERS/OWNER protected.
SUDO_ONLY_HELP_PAGES = frozenset()


def help_pannel(_, START: bool | int | None = None, is_sudo: bool = True):
    first = [styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close")]
    second = [
        styled_button(
            text=_["BACK_BUTTON"],
            style="primary",
            callback_data="settingsback_helper",
        ),
    ]
    mark = second if START else first
    from LakshmanMusic.utils.bot_i18n import get_help_menu_labels

    labels = get_help_menu_labels(str(_.get("name", "en")))
    fx_label = labels["fx"]
    wrapped_label = labels["wrapped"]
    miniapp_label = labels["miniapp"]
    guide_label = labels["guide"]

    rows = [
        [
            styled_button(text=_["H_B_1"], style="primary", callback_data="help_callback hb1"),
            styled_button(text=_["H_B_2"], style="primary", callback_data="help_callback hb2"),
            styled_button(text=_["H_B_3"], style="primary", callback_data="help_callback hb3"),
        ],
        [
            styled_button(text=_["H_B_4"], style="primary", callback_data="help_callback hb4"),
            styled_button(text=_["H_B_5"], style="primary", callback_data="help_callback hb5"),
            styled_button(text=_["H_B_6"], style="primary", callback_data="help_callback hb6"),
        ],
        [
            styled_button(text=_["H_B_7"], style="primary", callback_data="help_callback hb7"),
            styled_button(text=_["H_B_8"], style="primary", callback_data="help_callback hb8"),
            styled_button(text=_["H_B_9"], style="primary", callback_data="help_callback hb9"),
        ],
        [
            styled_button(text=fx_label, style="success", callback_data="help_callback hb10"),
            styled_button(text=wrapped_label, style="success", callback_data="help_callback hb11"),
            styled_button(text=miniapp_label, style="success", callback_data="help_callback hb12"),
        ],
    ]

    rows.append(
        [
            styled_button(
                text=guide_label,
                style="primary",
                callback_data="help_full_guide",
            ),
        ]
    )
    rows.append(mark)
    return InlineKeyboardMarkup(rows)


def help_back_markup(_):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=_["BACK_BUTTON"],
                    style="primary",
                    callback_data="settings_back_helper",
                ),
            ]
        ]
    )
    return upl


def private_help_panel(_):
    buttons = [
        [
            styled_button(
                text=_["S_B_4"],
                style="success",
                url=f"https://t.me/{app.username}?start=help",
            ),
        ],
    ]
    return buttons
