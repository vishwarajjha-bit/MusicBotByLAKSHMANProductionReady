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


def stats_buttons(_, status):
    not_sudo = [
        styled_button(
            text=_["SA_B_1"],
            style="primary",
            callback_data="TopOverall",
        )
    ]
    sudo = [
        styled_button(
            text=_["SA_B_2"],
            style="primary",
            callback_data="bot_stats_sudo",
        ),
        styled_button(
            text=_["SA_B_3"],
            style="primary",
            callback_data="TopOverall",
        ),
    ]
    upl = InlineKeyboardMarkup(
        [
            sudo if status else not_sudo,
            [
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ],
        ]
    )
    return upl


def back_stats_buttons(_):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=_["BACK_BUTTON"],
                    style="primary",
                    callback_data="stats_back",
                ),
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ],
        ]
    )
    return upl
