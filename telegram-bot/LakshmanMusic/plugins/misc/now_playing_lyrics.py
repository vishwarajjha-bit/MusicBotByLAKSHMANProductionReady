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

    # Direct lrclib.net lookup (zero API key needed)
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
        LOGGER.debug("LRCLIB lyrics lookup failed: %s", exc)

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
            "Lyrics not found for this track.",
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
        # User hasn't started bot DM yet -> open DM directly via Telegram URL (zero group spam!)
        token = store_pending_dm_lyrics(chunks)
        bot_username = getattr(app, "username", "") or ""
        if bot_username:
            try:
                return await query.answer(url=f"https://t.me/{bot_username}?start=ly_{token}")
            except Exception:
                pass
        await query.answer(
            "Start the bot in DM first to receive lyrics privately!",
            show_alert=True,
        )


@app.on_callback_query(filters.regex(r"^LiveLyrics\|(-?\d+)$") & ~BANNED_USERS)
async def live_lyrics_open_cb(client, query: CallbackQuery):
    import asyncio
    from LakshmanMusic.utils.live_lyrics import fetch_live_lyrics, start_live_lyrics_session

    chat_id = int(query.matches[0].group(1))
    playing = db.get(chat_id)
    if not playing:
        return await query.answer("No track is currently playing in Voice Chat.", show_alert=True)

    head = playing[0]
    raw_title = str(head.get("title") or "").strip()
    dur_sec = int(head.get("old_second") or head.get("seconds") or 0)
    vidid = str(head.get("vidid") or "").strip()
    audio_path = str(head.get("file") or "").strip()
    if not raw_title:
        return await query.answer("Track title unavailable.", show_alert=True)

    try:
        lyrics_data = await asyncio.wait_for(
            fetch_live_lyrics(
                raw_title,
                duration_sec=dur_sec,
                vidid=vidid,
                audio_path=audio_path,
            ),
            timeout=9.0,
        )
    except asyncio.TimeoutError:
        return await query.answer("Lyrics lookup timed out — try again.", show_alert=True)

    if not lyrics_data:
        return await query.answer("Lyrics not found for this track.", show_alert=True)

    # Re-check queue head in case the track changed while fetching lyrics
    current_playing = db.get(chat_id)
    if not current_playing:
        return await query.answer("Playback ended.", show_alert=True)
    current_head = current_playing[0]
    reply_msg_id = getattr(getattr(query, "message", None), "id", None)

    try:
        await query.answer(
            "🎶 Live synced lyrics opened!" if lyrics_data.synced else "📝 Lyrics opened (est. sync)!",
            show_alert=False,
        )
    except Exception:
        pass

    session = await start_live_lyrics_session(
        chat_id,
        current_head,
        lyrics_data,
        reply_to_message_id=reply_msg_id,
    )
    if session is None:
        LOGGER.warning("Could not open live lyrics Rich card in chat=%s", chat_id)


@app.on_callback_query(filters.regex(r"^LyricsRefresh\|(-?\d+)$") & ~BANNED_USERS)
async def live_lyrics_refresh_cb(client, query: CallbackQuery):
    from LakshmanMusic.utils.live_lyrics import refresh_live_lyrics_session

    chat_id = int(query.matches[0].group(1))
    ok = await refresh_live_lyrics_session(chat_id)
    if ok:
        await query.answer("🔄 Lyrics re-synced!", show_alert=False)
    else:
        await query.answer("No active live lyrics card — tap 📝 Lyrics on the player.", show_alert=True)


@app.on_callback_query(filters.regex(r"^LyricsShift\|(-?\d+)\|(-?\d+)$") & ~BANNED_USERS)
async def live_lyrics_shift_cb(client, query: CallbackQuery):
    from LakshmanMusic.utils.live_lyrics import shift_live_lyrics_offset

    chat_id = int(query.matches[0].group(1))
    delta = int(query.matches[0].group(2))
    delta = max(-5, min(5, delta))
    new_offset = await shift_live_lyrics_offset(chat_id, float(delta))
    if new_offset is None:
        return await query.answer("No active live lyrics card — tap 📝 Lyrics on the player.", show_alert=True)
    if abs(new_offset) < 0.01:
        await query.answer("✅ Sync offset reset (0s)", show_alert=False)
    else:
        await query.answer(f"🎚 Sync offset: {new_offset:+.0f}s", show_alert=False)


@app.on_callback_query(filters.regex(r"^LyricsClose\|(-?\d+)$") & ~BANNED_USERS)
async def live_lyrics_close_cb(client, query: CallbackQuery):
    from LakshmanMusic.utils.live_lyrics import stop_live_lyrics_session

    chat_id = int(query.matches[0].group(1))
    stopped = await stop_live_lyrics_session(chat_id, delete_message=True)
    if not stopped:
        # Card may already be stale/orphaned after a restart -> delete the tapped message cleanly
        msg = getattr(query, "message", None)
        if msg is not None:
            try:
                await msg.delete()
            except Exception:
                pass
    try:
        await query.answer("Closed.", show_alert=False)
    except Exception:
        pass

