#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.


import html

from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button


def setting_markup(_):
    buttons = [
        [
            styled_button(
                text=f"🎛 {small_caps('group features & cards')}",
                style="success",
                callback_data="GF_PANEL",
            ),
        ],
        [
            styled_button(text=_["ST_B_1"], style="primary", callback_data="AU"),
            styled_button(text=_["ST_B_3"], style="primary", callback_data="LG"),
        ],
        [
            styled_button(text=_["ST_B_2"], style="primary", callback_data="PM"),
        ],
        [
            styled_button(text=_["ST_B_4"], style="primary", callback_data="VM"),
        ],
        [
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
    ]
    return buttons


def format_group_features_panel(chat_title: str, state: dict) -> str:
    """Render a clean quoted HTML overview of per-group switches for /settings."""
    safe_title = html.escape(str(chat_title or "This Group")[:48], quote=False)

    def _badge(flag: bool) -> str:
        return f"✅ {small_caps('on')}" if flag else f"❌ {small_caps('off')}"

    return (
        f"<blockquote>"
        f"🎛 <b>{small_caps('group features & vc cards')}</b>\n"
        f"<b>• {small_caps('group')} :</b> <code>{safe_title}</code>\n\n"
        f"<b>🎵 {small_caps('music play (/mplay)')} :</b> {_badge(bool(state.get('mplay', True)))}\n"
        f"<b>🗳 {small_caps('vote-skip (/voteskip)')} :</b> {_badge(bool(state.get('voteskip', True)))}\n"
        f"<b>🎙 {small_caps('vc start/end card (/vccard)')} :</b> {_badge(bool(state.get('vccard', False)))}\n"
        f"<b>🪪 {small_caps('vc joining card (/joiningcard)')} :</b> {_badge(bool(state.get('joiningcard', False)))}\n"
        f"<b>📢 {small_caps('vc invite card (/invite)')} :</b> {_badge(bool(state.get('invite', False)))}\n\n"
        f"<i>{small_caps('all vc cards are off by default. tap any switch below to toggle.')}</i>"
        f"</blockquote>"
    )


def group_features_markup(_, state: dict):
    mplay_on = bool(state.get("mplay", True))
    voteskip_on = bool(state.get("voteskip", True))
    vccard_on = bool(state.get("vccard", False))
    jcard_on = bool(state.get("joiningcard", False))
    invite_on = bool(state.get("invite", False))

    return [
        [
            styled_button(
                text=f"🎵 {small_caps('music')}: {'✅' if mplay_on else '❌'}",
                style="success" if mplay_on else "danger",
                callback_data="GF_TOGGLE|mplay",
            ),
            styled_button(
                text=f"🗳 {small_caps('voteskip')}: {'✅' if voteskip_on else '❌'}",
                style="success" if voteskip_on else "danger",
                callback_data="GF_TOGGLE|voteskip",
            ),
        ],
        [
            styled_button(
                text=f"🎙 {small_caps('vc card')}: {'✅' if vccard_on else '❌'}",
                style="success" if vccard_on else "danger",
                callback_data="GF_TOGGLE|vccard",
            ),
            styled_button(
                text=f"🪪 {small_caps('join card')}: {'✅' if jcard_on else '❌'}",
                style="success" if jcard_on else "danger",
                callback_data="GF_TOGGLE|joiningcard",
            ),
        ],
        [
            styled_button(
                text=f"📢 {small_caps('invite card')}: {'✅' if invite_on else '❌'}",
                style="success" if invite_on else "danger",
                callback_data="GF_TOGGLE|invite",
            ),
        ],
        [
            styled_button(
                text=_["BACK_BUTTON"],
                style="primary",
                callback_data="settings_helper",
            ),
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data="close",
            ),
        ],
    ]


def vote_mode_markup(_, current, mode: bool | str | None = None):
    buttons = [
        [
            styled_button(text="Vᴏᴛɪɴɢ ᴍᴏᴅᴇ ➜", style="primary", callback_data="VOTEANSWER"),
            styled_button(
                text=_["ST_B_5"] if mode else _["ST_B_6"],
                style="success" if mode else "danger",
                callback_data="VOMODECHANGE",
            ),
        ],
        [
            styled_button(text="-2", style="danger", callback_data="FERRARIUDTI M"),
            styled_button(
                text=f"ᴄᴜʀʀᴇɴᴛ : {current}",
                style="primary",
                callback_data="ANSWERVOMODE",
            ),
            styled_button(text="+2", style="success", callback_data="FERRARIUDTI A"),
        ],
        [
            styled_button(
                text=_["BACK_BUTTON"],
                style="primary",
                callback_data="settings_helper",
            ),
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
    ]
    return buttons


def auth_users_markup(_, status: bool | str | None = None):
    buttons = [
        [
            styled_button(text=_["ST_B_7"], style="primary", callback_data="AUTHANSWER"),
            styled_button(
                text=_["ST_B_8"] if status else _["ST_B_9"],
                style="success" if status else "danger",
                callback_data="AUTH",
            ),
        ],
        [
            styled_button(text=_["ST_B_1"], style="primary", callback_data="AUTHLIST"),
        ],
        [
            styled_button(
                text=_["BACK_BUTTON"],
                style="primary",
                callback_data="settings_helper",
            ),
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
    ]
    return buttons


def playmode_users_markup(
    _,
    Direct: bool | str | None = None,
    Group: bool | str | None = None,
    Playtype: bool | str | None = None,
):
    buttons = [
        [
            styled_button(text=_["ST_B_10"], style="primary", callback_data="SEARCHANSWER"),
            styled_button(
                text=_["ST_B_11"] if Direct else _["ST_B_12"],
                style="success" if Direct else "primary",
                callback_data="MODECHANGE",
            ),
        ],
        [
            styled_button(text=_["ST_B_13"], style="primary", callback_data="AUTHANSWER"),
            styled_button(
                text=_["ST_B_8"] if Group else _["ST_B_9"],
                style="success" if Group else "danger",
                callback_data="CHANNELMODECHANGE",
            ),
        ],
        [
            styled_button(text=_["ST_B_14"], style="primary", callback_data="PLAYTYPEANSWER"),
            styled_button(
                text=_["ST_B_8"] if Playtype else _["ST_B_9"],
                style="success" if Playtype else "danger",
                callback_data="PLAYTYPECHANGE",
            ),
        ],
        [
            styled_button(
                text=_["BACK_BUTTON"],
                style="primary",
                callback_data="settings_helper",
            ),
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
    ]
    return buttons
