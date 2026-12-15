#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

from pyrogram.types import InlineKeyboardMarkup

from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.owner_links import get_safe_support_url


def _support_url() -> str:
    from LakshmanMusic import app

    return get_safe_support_url(getattr(app, "username", None))


def botplaylist_markup(_):
    buttons = [
        [
            styled_button(text=_["S_B_9"], style="success", url=_support_url()),
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
    ]
    return buttons


def close_markup(_):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ]
        ]
    )
    return upl


def supp_markup(_):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=_["S_B_9"],
                    style="success",
                    url=_support_url(),
                ),
            ]
        ]
    )
    return upl
