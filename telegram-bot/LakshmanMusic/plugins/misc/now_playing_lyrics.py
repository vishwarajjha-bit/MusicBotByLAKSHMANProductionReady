"""
Now Playing `📝 Lyrics` Button Handler (Option B — Direct DM with zero group spam).

- Fetches lyrics via Ondine Mini App `/api/music/lyrics` with direct `lrclib.net` fallback.
- Sends lyrics straight to the tapping user's DM and shows a subtle group toast.
- If the user has not started/allowed bot DM yet, uses Telegram's native
  `CallbackQuery.answer(url="https://t.me/<bot>?start=ly_<token>")` to open DM cleanly
  without posting any clutter in the group chat.
"""

from __future__ import annotations

import logging
from typing import Optional, Tuple

import httpx
from pyrogram import filters
from pyrogram.types import CallbackQuery

import config
from LakshmanMusic import app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.lyrics_dm import (
    clean_song_title_for_lyrics,
    format_lyrics_dm_chunks,
    store_pending_dm_lyrics,
)
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)


async def _fetch_lyrics_text(title: str, artist: str = "", duration: int = 0) -> Tuple[Optional[str], str]:
    clean_title, guessed_artist = clean_song_title_for_lyrics(title)
    query_title = clean_title or title
    query_artist = artist if artist and not artist.lower().startswith("requested by") else guessed_artist

    # 1. Try Ondine Mini App multi-source lyrics endpoint first
    server_url = str(getattr(config, "MINI_APP_SERVER_URL", "") or "").rstrip("/")
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(
                    f"{server_url}/api/music/lyrics",
                    params={
                        "title": query_title,
                        "artist": query_artist,
                        "duration": max(0, int(duration or 0)),
                    },
                )
                if resp.status_code == 200:
                    data = resp.json() or {}
                    text = data.get("plainLyrics") or data.get("lyrics")
                    if not text and isinstance(data.get("lines"), list) and data["lines"]:
                        text = "\n".join(str(x.get("text") or "") for x in data["lines"] if x.get("text"))
                    if text and str(text).strip():
                        return str(text).strip(), query_artist
        except Exception as exc:
            LOGGER.debug("MiniApp lyrics lookup skipped: %s", exc)

    # 2. Direct lrclib.net fallback (zero API key needed)
    try:
        async with httpx.AsyncClient(timeout=7.0) as client:
            params = {"q": f"{query_title} {query_artist}".strip()}
            resp = await client.get("https://lrclib.net/api/search", params=params)
            if resp.status_code == 200:
                items = resp.json()
                if isinstance(items, list):
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        text = item.get("plainLyrics") or item.get("syncedLyrics")
                        if text and str(text).strip():
                            found_artist = str(item.get("artistName") or query_artist or "").strip()
                            return str(text).strip(), found_artist
    except Exception as exc:
        LOGGER.debug("LRCLIB lyrics fallback failed: %s", exc)

    return None, query_artist


@app.on_callback_query(filters.regex(r"^NPLyrics\|(-?\d+)$") & ~BANNED_USERS)
async def now_playing_lyrics_cb(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    playing = db.get(chat_id)
    if not playing:
        return await query.answer("No track is currently playing in Voice Chat.", show_alert=True)

    head = playing[0]
    raw_title = str(head.get("title") or "").strip()
    dur_sec = int(head.get("seconds") or 0)
    if not raw_title:
        return await query.answer("Track title unavailable.", show_alert=True)

    lyrics_text, resolved_artist = await _fetch_lyrics_text(raw_title, duration=dur_sec)
    if not lyrics_text:
        return await query.answer(
            "Lyrics not found for this track. Try Synced Lyrics in the Mini App!",
            show_alert=True,
        )

    chunks = format_lyrics_dm_chunks(raw_title, resolved_artist, lyrics_text)
    if not chunks:
        return await query.answer("Lyrics unavailable for this track.", show_alert=True)

    try:
        for chunk in chunks:
            await app.send_message(
                chat_id=from_user.id,
                text=chunk,
                disable_web_page_preview=True,
            )
        await query.answer("✅ Lyrics sent to your DM!", show_alert=False)
    except Exception:
        # User hasn't started bot DM or granted write access yet -> open DM directly via Telegram URL (zero group spam!)
        token = store_pending_dm_lyrics(chunks)
        bot_username = getattr(app, "username", "") or ""
        if bot_username:
            try:
                return await query.answer(url=f"https://t.me/{bot_username}?start=ly_{token}")
            except Exception:
                pass
        await query.answer(
            "Start the bot in DM first (or allow Bot DM in Mini App Crate) to receive lyrics privately!",
            show_alert=True,
        )
