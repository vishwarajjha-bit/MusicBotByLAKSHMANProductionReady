"""
Now Playing `❤️ Save` Button Handler (One-Tap Personal Save → Mini App Saved Tab).

- Any group member or admin can tap `❤️ Save` on the Now Playing card.
- Toggles the currently playing track in that user's personal MongoDB `user_saved_tracks`
  collection and syncs immediately to the Ondine Mini App Crate → Saved tab.
- Responds via a clean private Telegram toast (zero group chat spam).
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from pyrogram import filters
from pyrogram.types import CallbackQuery

from LakshmanMusic import app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.playlists_sync import toggle_user_saved_track
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)


def build_saved_track_payload_from_queue_head(head: Dict[str, Any]) -> Dict[str, Any]:
    """Extract a clean Saved-track payload from the active VC queue head entry."""
    vidid = str(head.get("vidid") or "").strip()
    title = str(head.get("title") or "").strip()
    by_user = str(head.get("by") or "").strip()
    artist = str(head.get("artist") or "").strip()
    if not artist:
        artist = f"Saved from VC" if not by_user else f"Requested by {by_user}"
    try:
        seconds = max(0, int(head.get("seconds") or 0))
    except (TypeError, ValueError):
        seconds = 0
    thumb = str(head.get("thumb") or "").strip()
    stream_type = "video" if str(head.get("streamtype") or "").lower() == "video" else "audio"
    return {
        "id": f"yt-{vidid}" if vidid else "",
        "vidid": vidid,
        "title": title,
        "artist": artist,
        "duration": seconds,
        "coverUrl": thumb,
        "streamType": stream_type,
    }


@app.on_callback_query(filters.regex(r"^NPSave\|(-?\d+)$") & ~BANNED_USERS)
async def now_playing_save_cb(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user or not getattr(from_user, "id", None):
        return

    chat_id = int(query.matches[0].group(1))
    playing = db.get(chat_id)
    if not playing:
        return await query.answer("No track is currently playing in Voice Chat.", show_alert=True)

    head = playing[0]
    track_payload = build_saved_track_payload_from_queue_head(head)
    if not track_payload.get("title"):
        return await query.answer("Track details unavailable right now.", show_alert=True)

    try:
        result = await toggle_user_saved_track(int(from_user.id), track_payload)
    except Exception as exc:
        LOGGER.warning("NPSave handler failed for user %s: %s", from_user.id, exc)
        return await query.answer("Could not save track right now. Please try again.", show_alert=True)

    if not result.get("ok"):
        return await query.answer(
            str(result.get("error") or "Could not save track right now."),
            show_alert=True,
        )

    short_title = track_payload["title"][:40]
    if result.get("saved"):
        await query.answer(
            f"❤️ Saved \"{short_title}\" to your Mini App Crate!",
            show_alert=False,
        )
    else:
        await query.answer(
            f"💔 Removed \"{short_title}\" from your Saved tracks.",
            show_alert=False,
        )
