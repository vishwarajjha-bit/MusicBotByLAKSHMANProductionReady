#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import config
from LakshmanMusic import app
from LakshmanMusic.utils.database import is_autoplay_sync
from LakshmanMusic.utils.font import small_caps
from LakshmanMusic.utils.inline.buttons import styled_button


def _parse_sec(val) -> int:
    if isinstance(val, (int, float)):
        return max(0, int(val))
    clean = (
        str(val or "")
        .strip()
        .lower()
        .replace("minutes", "")
        .replace("minute", "")
        .strip()
    )
    parts = [p.strip() for p in clean.split(":") if p.strip().isdigit()]
    if not parts:
        return 0
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return max(0, total)


def _fmt_sec(sec: int) -> str:
    sec = max(0, int(sec))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _slider_text(played, dur) -> str:
    elapsed = _parse_sec(played)
    total_sec = _parse_sec(dur)
    dur_str = str(dur or "").strip()
    left_label = _fmt_sec(elapsed)
    if total_sec and total_sec > 0:
        right_label = _fmt_sec(total_sec)
    else:
        right_label = dur_str if dur_str and dur_str.lower() != "unknown" else small_caps("live")

    # Adapt bar length to timestamp width so mobile Telegram buttons never clip or overflow the card
    ts_len = len(left_label) + len(right_label)
    if ts_len <= 8:
        slots = 9
    elif ts_len <= 11:
        slots = 7
    else:
        slots = 6

    if total_sec and total_sec > 0:
        ratio = min(1.0, max(0.0, elapsed / total_sec))
        pos = min(slots - 1, int(ratio * slots))
    else:
        pos = (elapsed // 15) % slots

    bar = "".join("🔘" if i == pos else "━" for i in range(slots))
    return f"⏱ {left_label} {bar} {right_label}"


def _vc_miniapp_url(chat_id: int | str) -> str:
    short_name = getattr(config, "MINI_APP_SHORT_NAME", "").strip()
    if short_name:
        return f"https://t.me/{app.username}/{short_name}?startapp=vc_{chat_id}"
    return f"https://t.me/{app.username}?startapp=vc_{chat_id}"


def _vc_miniapp_search_url(chat_id: int | str) -> str:
    short_name = getattr(config, "MINI_APP_SHORT_NAME", "").strip()
    if short_name:
        return f"https://t.me/{app.username}/{short_name}?startapp=vcsearch_{chat_id}"
    return f"https://t.me/{app.username}?startapp=vcsearch_{chat_id}"


def _advanced_control_row(chat_id: int | str):
    return [
        styled_button(
            text=f"🎛️ {small_caps('advanced music control')}",
            style="primary",
            url=_vc_miniapp_url(chat_id),
        )
    ]


def failed_fetch_markup(_, chat_id: int | str):
    return [
        [
            styled_button(
                text=f"🔍 {small_caps('search on mini app')}",
                style="primary",
                url=_vc_miniapp_search_url(chat_id),
            )
        ]
    ]


def track_markup(_, videoid, user_id, channel, fplay):
    buttons = [
        [
            styled_button(
                text=_["P_B_1"],
                style="success",
                callback_data=f"MusicStream {videoid}|{user_id}|a|{channel}|{fplay}",
            ),
            styled_button(
                text=_["P_B_2"],
                style="primary",
                callback_data=f"MusicStream {videoid}|{user_id}|v|{channel}|{fplay}",
            ),
        ],
    ]
    return buttons


def _autoplay_button(chat_id: int | str):
    try:
        enabled = is_autoplay_sync(int(chat_id))
    except (TypeError, ValueError):
        enabled = True
    return styled_button(
        text=f"✨ {small_caps('autoplay : on')}" if enabled else f"✨ {small_caps('autoplay : off')}",
        style="success" if enabled else "danger",
        callback_data=f"ADMIN Autoplay|{chat_id}",
    )


def stream_markup_timer(_, chat_id, played, dur):
    buttons = [
        [
            styled_button(
                text=_slider_text(played, dur),
                style="primary",
                callback_data="GetTimer",
            )
        ],
        [
            styled_button(text="▷", style="success", callback_data=f"ADMIN Resume|{chat_id}"),
            styled_button(text="II", style="primary", callback_data=f"ADMIN Pause|{chat_id}"),
            styled_button(text="‣‣I", style="primary", callback_data=f"ADMIN Skip|{chat_id}"),
            styled_button(text="↻", style="success", callback_data=f"ADMIN Replay|{chat_id}"),
            styled_button(text="▢", style="danger", callback_data=f"ADMIN Stop|{chat_id}"),
        ],
        [
            styled_button(
                text=f"❤️ {small_caps('save')}",
                style="success",
                callback_data=f"NPSave|{chat_id}",
            ),
            styled_button(
                text=f"📝 {small_caps('lyrics')}",
                style="primary",
                callback_data=f"NPLyrics|{chat_id}",
            ),
        ],
        [
            _autoplay_button(chat_id),
            styled_button(text="✖ ᴄʟᴏsᴇ", style="danger", callback_data="close"),
        ],
        _advanced_control_row(chat_id),
    ]
    return buttons


def stream_markup(_, chat_id):
    buttons = [
        [
            styled_button(text="▷", style="success", callback_data=f"ADMIN Resume|{chat_id}"),
            styled_button(text="II", style="primary", callback_data=f"ADMIN Pause|{chat_id}"),
            styled_button(text="↻", style="success", callback_data=f"ADMIN Replay|{chat_id}"),
            styled_button(text="‣‣I", style="primary", callback_data=f"ADMIN Skip|{chat_id}"),
            styled_button(text="▢", style="danger", callback_data=f"ADMIN Stop|{chat_id}"),
        ],
        [
            styled_button(
                text=f"❤️ {small_caps('save')}",
                style="success",
                callback_data=f"NPSave|{chat_id}",
            ),
            styled_button(
                text=f"📝 {small_caps('lyrics')}",
                style="primary",
                callback_data=f"NPLyrics|{chat_id}",
            ),
        ],
        [
            _autoplay_button(chat_id),
            styled_button(text=_["CLOSE_BUTTON"], style="danger", callback_data="close"),
        ],
        _advanced_control_row(chat_id),
    ]
    return buttons


def playlist_markup(_, videoid, user_id, ptype, channel, fplay):
    buttons = [
        [
            styled_button(
                text=_["P_B_1"],
                style="success",
                callback_data=f"LakshmanPlaylists {videoid}|{user_id}|{ptype}|a|{channel}|{fplay}",
            ),
            styled_button(
                text=_["P_B_2"],
                style="primary",
                callback_data=f"LakshmanPlaylists {videoid}|{user_id}|{ptype}|v|{channel}|{fplay}",
            ),
        ],
        [
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data=f"forceclose {videoid}|{user_id}",
            ),
        ],
    ]
    return buttons


def livestream_markup(_, videoid, user_id, mode, channel, fplay):
    buttons = [
        [
            styled_button(
                text=_["P_B_3"],
                style="success",
                callback_data=f"LiveStream {videoid}|{user_id}|{mode}|{channel}|{fplay}",
            ),
        ],
        [
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data=f"forceclose {videoid}|{user_id}",
            ),
        ],
    ]
    return buttons


def slider_markup(_, videoid, user_id, query, query_type, channel, fplay):
    query = f"{query[:20]}"
    buttons = [
        [
            styled_button(
                text=_["P_B_1"],
                style="success",
                callback_data=f"MusicStream {videoid}|{user_id}|a|{channel}|{fplay}",
            ),
            styled_button(
                text=_["P_B_2"],
                style="primary",
                callback_data=f"MusicStream {videoid}|{user_id}|v|{channel}|{fplay}",
            ),
        ],
        [
            styled_button(
                text="◁",
                style="primary",
                callback_data=f"slider B|{query_type}|{query}|{user_id}|{channel}|{fplay}",
            ),
            styled_button(
                text=_["CLOSE_BUTTON"],
                style="danger",
                callback_data=f"forceclose {query}|{user_id}",
            ),
            styled_button(
                text="▷",
                style="primary",
                callback_data=f"slider F|{query_type}|{query}|{user_id}|{channel}|{fplay}",
            ),
        ],
    ]
    return buttons
