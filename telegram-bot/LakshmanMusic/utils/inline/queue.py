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


def queue_markup(
    _,
    DURATION,
    CPLAY,
    videoid,
    played: bool | int | None = None,
    dur: bool | int | None = None,
):
    not_dur = [
        [
            styled_button(
                text=_["QU_B_1"],
                style="primary",
                callback_data=f"GetQueued {CPLAY}|{videoid}",
            ),
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data="close",
            ),
        ]
    ]
    dur = [
        [
            styled_button(
                text=_["QU_B_2"].format(played, dur),
                style="primary",
                callback_data="GetTimer",
            )
        ],
        [
            styled_button(
                text=_["QU_B_1"],
                style="primary",
                callback_data=f"GetQueued {CPLAY}|{videoid}",
            ),
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data="close",
            ),
        ],
    ]
    upl = InlineKeyboardMarkup(not_dur if DURATION == "Unknown" else dur)
    return upl


def queue_back_markup(_, CPLAY):
    upl = InlineKeyboardMarkup(
        [
            [
                styled_button(
                    text=_["BACK_BUTTON"],
                    style="primary",
                    callback_data=f"queue_back_timer {CPLAY}",
                ),
                styled_button(
                    text=_["CLOSE_BUTTON"],
                    style="danger",
                    callback_data="close",
                ),
            ]
        ]
    )
    return upl


def aq_markup(_, chat_id):
    from LakshmanMusic.utils.inline.play import _vc_miniapp_url

    buttons = [
        [
            styled_button(
                text="🎛️ Queue & Mini App",
                style="primary",
                url=_vc_miniapp_url(chat_id),
            ),
            styled_button(text="ᴄʟᴏsᴇ", style="danger", callback_data="close"),
        ],
    ]
    return buttons
