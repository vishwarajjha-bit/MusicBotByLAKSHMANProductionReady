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


def speed_markup(_, chat_id):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text="🕒 0.5x",
                    style="primary",
                    callback_data=f"SpeedUP {chat_id}|0.5",
                ),
                styled_button(
                    text="🕓 0.75x",
                    style="primary",
                    callback_data=f"SpeedUP {chat_id}|0.75",
                ),
            ],
            [
                styled_button(
                    text=_["P_B_4"],
                    style="success",
                    callback_data=f"SpeedUP {chat_id}|1.0",
                ),
            ],
            [
                styled_button(
                    text="🕤 1.5x",
                    style="primary",
                    callback_data=f"SpeedUP {chat_id}|1.5",
                ),
                styled_button(
                    text="🕛 2.0x",
                    style="primary",
                    callback_data=f"SpeedUP {chat_id}|2.0",
                ),
            ],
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
