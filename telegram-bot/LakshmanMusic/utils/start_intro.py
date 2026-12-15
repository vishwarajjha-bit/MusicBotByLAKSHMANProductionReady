"""
Customizable /start Startup Intro (3-Second Emoji / Premium Custom Emoji / Sticker Splash).

- Displays a configurable emoji, Telegram Premium custom emoji, or sticker (regular / animated /
  video / Premium sticker) for 3 seconds on every `/start`, deletes it cleanly, and then opens the
  main menu.
- Managed by Owner & Sudoers via `/setstart` (change emoji/sticker or turn OFF).
- Persisted in MongoDB (`start_intro` collection) with an in-memory cache for zero-latency reads.
"""

from __future__ import annotations

import asyncio
import html
import logging
from typing import Any, Dict, Optional

from LakshmanMusic.core.mongo import mongodb

LOGGER = logging.getLogger(__name__)

_COLLECTION = mongodb.start_intro
_DOC_ID = "global_start_intro"

DEFAULT_START_EMOJI = "🎧"
START_INTRO_DELAY_SECONDS = 3.0

_CACHE: Dict[str, Any] = {
    "enabled": True,
    "mode": "emoji",  # "emoji" | "custom_emoji" | "sticker"
    "emoji": DEFAULT_START_EMOJI,
    "custom_emoji_id": "",
    "sticker_file_id": "",
    "sticker_emoji": "",
}


def _normalize_doc(doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raw = doc or {}
    enabled = bool(raw.get("enabled", True))
    mode = str(raw.get("mode") or "emoji").strip().lower()
    if mode not in ("emoji", "custom_emoji", "sticker"):
        mode = "emoji"
    emoji = str(raw.get("emoji") or DEFAULT_START_EMOJI).strip() or DEFAULT_START_EMOJI
    custom_emoji_id = str(raw.get("custom_emoji_id") or "").strip()
    sticker_file_id = str(raw.get("sticker_file_id") or "").strip()
    sticker_emoji = str(raw.get("sticker_emoji") or "").strip()

    if mode == "custom_emoji" and not custom_emoji_id:
        mode = "emoji"
    if mode == "sticker" and not sticker_file_id:
        mode = "emoji"

    return {
        "enabled": enabled,
        "mode": mode,
        "emoji": emoji,
        "custom_emoji_id": custom_emoji_id,
        "sticker_file_id": sticker_file_id,
        "sticker_emoji": sticker_emoji,
    }


def _apply_doc(doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    clean = _normalize_doc(doc)
    _CACHE.update(clean)
    return dict(_CACHE)


async def load_start_intro() -> Dict[str, Any]:
    try:
        doc = await _COLLECTION.find_one({"_id": _DOC_ID})
    except Exception:
        doc = None
    return _apply_doc(doc)


def get_start_intro() -> Dict[str, Any]:
    return dict(_CACHE)


async def _persist_cache() -> Dict[str, Any]:
    payload = dict(_CACHE)
    try:
        await _COLLECTION.update_one(
            {"_id": _DOC_ID},
            {"$set": payload},
            upsert=True,
        )
    except Exception as exc:
        LOGGER.warning("Failed to persist start_intro config: %s", exc)
    return payload


async def set_start_intro_enabled(enabled: bool) -> Dict[str, Any]:
    _CACHE["enabled"] = bool(enabled)
    return await _persist_cache()


async def set_start_intro_emoji(emoji: str, custom_emoji_id: str = "") -> Dict[str, Any]:
    clean_emoji = str(emoji or "").strip() or DEFAULT_START_EMOJI
    clean_cid = str(custom_emoji_id or "").strip()
    _CACHE["enabled"] = True
    _CACHE["emoji"] = clean_emoji[:16]
    if clean_cid:
        _CACHE["mode"] = "custom_emoji"
        _CACHE["custom_emoji_id"] = clean_cid
    else:
        _CACHE["mode"] = "emoji"
        _CACHE["custom_emoji_id"] = ""
    return await _persist_cache()


async def set_start_intro_sticker(file_id: str, sticker_emoji: str = "") -> Dict[str, Any]:
    clean_fid = str(file_id or "").strip()
    if not clean_fid:
        raise ValueError("Sticker file_id cannot be empty")
    _CACHE["enabled"] = True
    _CACHE["mode"] = "sticker"
    _CACHE["sticker_file_id"] = clean_fid
    _CACHE["sticker_emoji"] = str(sticker_emoji or "").strip()[:16]
    return await _persist_cache()


async def reset_start_intro() -> Dict[str, Any]:
    _apply_doc(
        {
            "enabled": True,
            "mode": "emoji",
            "emoji": DEFAULT_START_EMOJI,
            "custom_emoji_id": "",
            "sticker_file_id": "",
            "sticker_emoji": "",
        }
    )
    return await _persist_cache()


def extract_custom_emoji_from_message(message: Any, *, min_offset: int = 0) -> tuple[str, str]:
    """
    Inspect Pyrogram message entities for a Telegram Premium CUSTOM_EMOJI entity at or after
    `min_offset` (UTF-16 / codepoint offset). Returns `(fallback_glyph, custom_emoji_id)`.
    """
    text = str(getattr(message, "text", None) or getattr(message, "caption", None) or "")
    entities = getattr(message, "entities", None) or getattr(message, "caption_entities", None) or []
    for ent in entities:
        etype = getattr(ent, "type", None)
        etype_str = str(etype).lower()
        cid = getattr(ent, "custom_emoji_id", None)
        if not cid and "custom_emoji" not in etype_str:
            continue
        if not cid:
            continue
        offset = int(getattr(ent, "offset", 0) or 0)
        length = int(getattr(ent, "length", 1) or 1)
        if offset < min_offset:
            continue
        # Extract glyph safely via UTF-16 slice (Telegram entity offsets are UTF-16 code units)
        try:
            utf16 = text.encode("utf-16-le")
            glyph = utf16[offset * 2 : (offset + length) * 2].decode("utf-16-le", errors="ignore").strip()
        except Exception:
            glyph = text[offset : offset + length].strip()
        return (glyph or DEFAULT_START_EMOJI), str(cid)
    return "", ""


def render_intro_html(cfg: Dict[str, Any]) -> str:
    """Format the emoji or Telegram Premium `<emoji id=...>` HTML snippet."""
    emoji = html.escape(str(cfg.get("emoji") or DEFAULT_START_EMOJI))
    cid = str(cfg.get("custom_emoji_id") or "").strip()
    if cfg.get("mode") == "custom_emoji" and cid:
        return f'<emoji id="{html.escape(cid)}">{emoji}</emoji>'
    return emoji


def format_start_intro_status(cfg: Optional[Dict[str, Any]] = None) -> str:
    data = _normalize_doc(cfg if cfg is not None else _CACHE)
    if not data["enabled"]:
        state = "🛑 <b>OFF</b> (main menu opens immediately)"
    elif data["mode"] == "sticker":
        se = f" ({html.escape(data['sticker_emoji'])})" if data["sticker_emoji"] else ""
        state = f"✅ <b>ON · Sticker</b>{se} <i>(stays 3s before main menu)</i>"
    elif data["mode"] == "custom_emoji":
        state = f"✅ <b>ON · Premium Custom Emoji</b> {render_intro_html(data)} <i>(stays 3s)</i>"
    else:
        state = f"✅ <b>ON · Emoji</b> {html.escape(data['emoji'])} <i>(stays 3s before main menu)</i>"

    return (
        "<blockquote>"
        "✨ <b>sᴛᴀʀᴛᴜᴘ ɪɴᴛʀᴏ sᴇᴛᴛɪɴɢs (<code>/start</code>)</b>\n\n"
        f"• <b>sᴛᴀᴛᴜs :</b> {state}\n\n"
        "<b>ʜᴏᴡ ᴛᴏ ᴄʜᴀɴɢᴇ (ᴏᴡɴᴇʀ &amp; sᴜᴅᴏs) :</b>\n"
        "• <code>/setstart 🎧</code> — sᴇᴛ ᴀɴʏ ɴᴏʀᴍᴀʟ ᴏʀ ᴘʀᴇᴍɪᴜᴍ ᴄᴜsᴛᴏᴍ ᴇᴍᴏᴊɪ\n"
        "• ʀᴇᴘʟʏ ᴛᴏ ᴀɴʏ <b>sᴛɪᴄᴋᴇʀ</b> (ɴᴏʀᴍᴀʟ / ᴀɴɪᴍᴀᴛᴇᴅ / ᴘʀᴇᴍɪᴜᴍ) ᴡɪᴛʜ <code>/setstart</code>\n"
        "• ʀᴇᴘʟʏ ᴛᴏ ᴀɴ <b>ᴇᴍᴏᴊɪ / ᴘʀᴇᴍɪᴜᴍ ᴇᴍᴏᴊɪ</b> ᴍᴇssᴀɢᴇ ᴡɪᴛʜ <code>/setstart</code>\n"
        "• <code>/setstart off</code> — ᴛᴜʀɴ ᴏғғ sᴛᴀʀᴛᴜᴘ ᴇᴍᴏᴊɪ / sᴛɪᴄᴋᴇʀ\n"
        "• <code>/setstart on</code> — ᴛᴜʀɴ ʙᴀᴄᴋ ᴏɴ\n"
        "• <code>/setstart default</code> — ʀᴇsᴇᴛ ᴛᴏ ᴅᴇғᴀᴜʟᴛ (🎧)"
        "</blockquote>"
    )


async def play_start_intro(
    message: Any,
    *,
    delay_seconds: float = START_INTRO_DELAY_SECONDS,
) -> bool:
    """
    Send the configured /start startup emoji/custom-emoji/sticker, hold it for `delay_seconds`
    (3 seconds), and delete it before the main /start menu appears.
    Returns True if a splash was shown, False if disabled or failed gracefully.
    """
    cfg = get_start_intro()
    if not cfg.get("enabled"):
        return False

    sent = None
    mode = cfg.get("mode", "emoji")
    try:
        if mode == "sticker" and cfg.get("sticker_file_id"):
            try:
                sent = await message.reply_sticker(sticker=cfg["sticker_file_id"])
            except Exception as exc:
                LOGGER.warning("Startup sticker failed, falling back to emoji: %s", exc)
                sent = await message.reply_text(
                    text=str(cfg.get("emoji") or DEFAULT_START_EMOJI),
                )
        elif mode == "custom_emoji" and cfg.get("custom_emoji_id"):
            try:
                sent = await message.reply_text(text=render_intro_html(cfg))
            except Exception as exc:
                LOGGER.debug("Startup custom emoji rejected (non-premium bot?), falling back: %s", exc)
                sent = await message.reply_text(
                    text=str(cfg.get("emoji") or DEFAULT_START_EMOJI),
                )
        else:
            sent = await message.reply_text(
                text=str(cfg.get("emoji") or DEFAULT_START_EMOJI),
            )
    except Exception as exc:
        LOGGER.debug("play_start_intro send skipped: %s", exc)
        return False

    if sent is None:
        return False

    try:
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)
    finally:
        try:
            await sent.delete()
        except Exception:
            pass
    return True
