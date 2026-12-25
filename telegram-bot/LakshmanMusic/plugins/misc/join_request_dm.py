"""
Production-Ready Join-Request Auto-DM Feature for LakshmanMusic.

- Listens to `on_chat_join_request` for public & private groups/channels where the bot
  has "Invite Users" admin permission.
- Non-blocking enqueue into persistent MongoDB FIFO queue (`welcome_dm_queue`) in <5ms;
  zero photo downloads, Pillow renders, or DM sends inside the event handler.
- Single sequential background worker with 10-min group metadata/PFP cache, fresh user
  PFP fetch (optional local NudeNet ONNX guard + monogram fallback), `RENDER_LOCK`,
  ~0.85s pacing, FloodWait worker-only pause, unreachable drop, 3x transient retry,
  and photo-fail -> text DM fallback.
- Exact HTML `<blockquote>` caption (<=1024 chars) + vertically stacked styled buttons
  (Row 1: Add Me To Group, Row 2+: unlimited custom link buttons, NO referral button).
"""

from __future__ import annotations

import asyncio
import html
import io
import logging
import re
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from pyrogram import enums, errors, filters
from pyrogram.types import ChatJoinRequest, ChatMemberUpdated

from LakshmanMusic import app
from LakshmanMusic.core.mongo import mongodb
from LakshmanMusic.utils.rich_ui import rich_button, send_rich_panel
from LakshmanMusic.utils.welcome_card import (
    RENDER_LOCK,
    normalize_display_text,
    render_join_request_card_png,
    scan_avatar_bytes_safe,
)

LOGGER = logging.getLogger(__name__)

# MongoDB Collections
queue_col = mongodb.welcome_dm_queue
config_col = mongodb.welcome_dm_config
cooldown_col = mongodb.welcome_dm_cooldowns
users_col = mongodb.welcome_dm_users

_CONFIG_DOC_ID = "global_config"
DEFAULT_COOLDOWN_SECONDS = 3600  # 1 hour
COOLDOWN_PRESETS: Tuple[Tuple[str, int], ...] = (
    ("Off", 0),
    ("15m", 900),
    ("1h", 3600),
    ("6h", 21600),
    ("24h", 86400),
)
_VALID_STYLES = ("primary", "success", "danger")
_SEND_PACING_SECONDS = 0.85
_MAX_ATTEMPTS = 3
_STALE_PROCESSING_SECONDS = 90.0
_GROUP_CACHE_TTL = 600.0  # 10 minutes
_MAX_CAPTION_LEN = 1024

_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_TME_RE = re.compile(r"^(?:t\.me|telegram\.me)/.+", re.IGNORECASE)

# Runtime State (memory mirrors)
_CONFIG_CACHE: Optional[Dict[str, Any]] = None
_COOLDOWN_MEM: Dict[str, float] = {}
_GROUP_META_CACHE: Dict[int, Tuple[float, Dict[str, Any]]] = {}
_GROUP_PFP_CACHE: Dict[int, Tuple[float, Optional[bytes]]] = {}

_WORKER_TASK: Optional[asyncio.Task] = None
_WORKER_EVENT: Optional[asyncio.Event] = None
_BOT_USERNAME_CACHE: str = ""


# ---------------------------------------------------------------------------
# Pure Helpers (URL Normalization, Custom Buttons Parser, Caption Builder)
# ---------------------------------------------------------------------------

def normalize_custom_url(raw: str) -> Optional[str]:
    """Normalize `@username`, `t.me/...`, `telegram.me/...`, bare username, or `http(s)://` URL."""
    value = str(raw or "").strip()
    if not value or " " in value or "\n" in value:
        return None
    if value.startswith("@"):
        handle = value[1:].strip()
        return f"https://t.me/{handle}" if _USERNAME_RE.match(handle) else None
    if _TME_RE.match(value):
        return f"https://{value}"
    try:
        parsed = urlparse(value)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return value
    except Exception:
        return None
    if _USERNAME_RE.match(value):
        return f"https://t.me/{value}"
    return None


def parse_custom_button_input(raw_text: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """
    Parse pipe-separated custom button input:
      - `Title | https://t.me/channel`
      - `Title | @username | success`
      - `Title | https://example.com | danger`
    Returns `(button_dict, error_message)`.
    """
    parts = [p.strip() for p in str(raw_text or "").split("|")]
    if len(parts) < 2 or len(parts) > 3:
        return None, "Format: Title | URL | style (optional: primary / success / danger)"
    title = parts[0].strip()[:40]
    if not title:
        return None, "Button title cannot be empty."
    url = normalize_custom_url(parts[1])
    if not url:
        return None, "Invalid link. Use https://..., t.me/..., @username, or bare username."
    style = "primary"
    if len(parts) == 3 and parts[2]:
        cand_style = parts[2].lower().strip()
        if cand_style in _VALID_STYLES:
            style = cand_style
        else:
            style = "primary"
    btn_id = secrets.token_hex(4)
    return {"id": btn_id, "title": title, "url": url, "style": style}, None


def _trim_at_word_boundary(text: str, max_len: int) -> str:
    clean = str(text or "").strip()
    if max_len <= 0:
        return ""
    if len(clean) <= max_len:
        return clean
    if max_len <= 3:
        return clean[:max_len]
    cut = clean[: max_len - 3].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0].rstrip()
    if not cut:
        cut = clean[: max_len - 3].rstrip()
    return f"{cut}..."


def build_welcome_caption_html(
    user_name: str,
    group_title: str,
    group_desc: str = "",
) -> str:
    """
    Build the exact Telegram HTML `<blockquote>` caption strictly within 1024 chars:
      <blockquote><b>Hello {escaped_user_name}</b>
      Welcome to <b>{escaped_group_title}</b>

      {escaped_group_description}</blockquote>
    Omits the blank line & description when empty.
    """
    clean_user = normalize_display_text(user_name, fallback="Friend", max_chars=64)
    clean_group = normalize_display_text(group_title, fallback="this group", max_chars=96)
    esc_user = html.escape(clean_user)
    esc_group = html.escape(clean_group)
    header = f"<blockquote><b>Hello {esc_user}</b>\nWelcome to <b>{esc_group}</b>"
    tail = "</blockquote>"

    clean_desc = str(group_desc or "").strip()
    if not clean_desc:
        return f"{header}{tail}"

    esc_full_desc = html.escape(clean_desc)
    full_caption = f"{header}\n\n{esc_full_desc}{tail}"
    if len(full_caption) <= _MAX_CAPTION_LEN:
        return full_caption

    # Trim raw description at word boundaries until the HTML-escaped caption fits <=1024 chars
    overhead = len(header) + 2 + len(tail)
    budget = _MAX_CAPTION_LEN - overhead
    if budget <= 8:
        return f"{header}{tail}"

    # Binary search longest safe raw prefix whose escaped form fits budget
    lo, hi = 0, len(clean_desc)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate_raw = _trim_at_word_boundary(clean_desc, mid)
        candidate_esc = html.escape(candidate_raw)
        if len(candidate_esc) <= budget:
            best = candidate_esc
            lo = mid + 1
        else:
            hi = mid - 1
    if not best:
        return f"{header}{tail}"
    return f"{header}\n\n{best}{tail}"


def build_welcome_buttons(
    bot_username: str,
    custom_buttons: Optional[List[Dict[str, Any]]] = None,
) -> List[List[Dict[str, Any]]]:
    """
    Build strictly vertical button rows (1 button per row, NO referral button):
      - Row 1: `➕ Add Me To Group` (`primary`)
      - Row 2+: unlimited owner/sudo custom link buttons in insertion order
    """
    clean_uname = str(bot_username or "").lstrip("@").strip()
    rows: List[List[Dict[str, Any]]] = []
    if clean_uname:
        rows.append(
            [
                rich_button(
                    "➕ Add Me To Group",
                    url=f"https://t.me/{clean_uname}?startgroup=true",
                    style="primary",
                )
            ]
        )
    for btn in custom_buttons or []:
        title = str(btn.get("title") or "").strip()[:40]
        url = str(btn.get("url") or "").strip()
        style = str(btn.get("style") or "primary").lower()
        if style not in _VALID_STYLES:
            style = "primary"
        if title and url.startswith(("http://", "https://")):
            rows.append([rich_button(title, url=url, style=style)])
    return rows


def format_cooldown_label(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    if sec == 0:
        return "Off"
    for label, val in COOLDOWN_PRESETS:
        if val == sec:
            return label
    if sec % 3600 == 0:
        return f"{sec // 3600}h"
    if sec % 60 == 0:
        return f"{sec // 60}m"
    return f"{sec}s"


# ---------------------------------------------------------------------------
# MongoDB Config & Stats Helpers
# ---------------------------------------------------------------------------

def _default_config() -> Dict[str, Any]:
    return {
        "_id": _CONFIG_DOC_ID,
        "enabled": True,
        "join_enabled": False,
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "custom_buttons": [],
    }


async def get_auto_dm_config(force_reload: bool = False) -> Dict[str, Any]:
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and not force_reload:
        return dict(_CONFIG_CACHE)
    try:
        doc = await config_col.find_one({"_id": _CONFIG_DOC_ID})
    except Exception:
        doc = None
    if not isinstance(doc, dict):
        cfg = _default_config()
    else:
        raw_btns = doc.get("custom_buttons") or []
        clean_btns: List[Dict[str, str]] = []
        for b in raw_btns:
            if not isinstance(b, dict):
                continue
            bid = str(b.get("id") or secrets.token_hex(4))
            title = str(b.get("title") or "").strip()[:40]
            url = normalize_custom_url(str(b.get("url") or ""))
            style = str(b.get("style") or "primary").lower()
            if style not in _VALID_STYLES:
                style = "primary"
            if title and url:
                clean_btns.append({"id": bid, "title": title, "url": url, "style": style})
        cfg = {
            "_id": _CONFIG_DOC_ID,
            "enabled": bool(doc.get("enabled", True)),
            "join_enabled": bool(doc.get("join_enabled", False)),
            "cooldown_seconds": max(0, int(doc.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))),
            "custom_buttons": clean_btns,
        }
    _CONFIG_CACHE = dict(cfg)
    return dict(cfg)


async def _save_auto_dm_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    global _CONFIG_CACHE
    payload = {
        "_id": _CONFIG_DOC_ID,
        "enabled": bool(cfg.get("enabled", True)),
        "join_enabled": bool(cfg.get("join_enabled", False)),
        "cooldown_seconds": max(0, int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))),
        "custom_buttons": list(cfg.get("custom_buttons") or []),
    }
    _CONFIG_CACHE = dict(payload)
    try:
        await config_col.update_one({"_id": _CONFIG_DOC_ID}, {"$set": payload}, upsert=True)
    except Exception as exc:
        LOGGER.warning("Auto-DM config save failed: %s", exc)
    return dict(payload)


async def set_auto_dm_enabled(enabled: bool) -> Dict[str, Any]:
    cfg = await get_auto_dm_config()
    cfg["enabled"] = bool(enabled)
    return await _save_auto_dm_config(cfg)


async def set_auto_dm_join_enabled(enabled: bool) -> Dict[str, Any]:
    cfg = await get_auto_dm_config()
    cfg["join_enabled"] = bool(enabled)
    return await _save_auto_dm_config(cfg)


async def set_auto_dm_cooldown(seconds: int) -> Dict[str, Any]:
    cfg = await get_auto_dm_config()
    cfg["cooldown_seconds"] = max(0, int(seconds or 0))
    return await _save_auto_dm_config(cfg)


async def add_auto_dm_button(raw_input: str) -> Tuple[bool, str, Optional[Dict[str, str]]]:
    btn, err = parse_custom_button_input(raw_input)
    if err or not btn:
        return False, err or "Invalid button input.", None
    cfg = await get_auto_dm_config()
    buttons = list(cfg.get("custom_buttons") or [])
    buttons.append(btn)
    cfg["custom_buttons"] = buttons
    await _save_auto_dm_config(cfg)
    return True, f"Added button: {btn['title']}", btn


async def delete_auto_dm_button(btn_id: str) -> bool:
    cfg = await get_auto_dm_config()
    buttons = list(cfg.get("custom_buttons") or [])
    filtered = [b for b in buttons if str(b.get("id")) != str(btn_id)]
    if len(filtered) == len(buttons):
        return False
    cfg["custom_buttons"] = filtered
    await _save_auto_dm_config(cfg)
    return True


async def get_auto_dm_stats() -> Dict[str, Any]:
    cfg = await get_auto_dm_config()
    try:
        pending = await queue_col.count_documents({"status": "pending"})
    except Exception:
        pending = 0
    try:
        reached = await users_col.count_documents({"status": "reached"})
    except Exception:
        reached = 0
    try:
        blocked = await users_col.count_documents({"status": "unreachable"})
    except Exception:
        blocked = 0
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "join_enabled": bool(cfg.get("join_enabled", False)),
        "cooldown_seconds": int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS)),
        "cooldown_label": format_cooldown_label(int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))),
        "custom_buttons": list(cfg.get("custom_buttons") or []),
        "pending_queue": pending,
        "reached_users": reached,
        "blocked_users": blocked,
    }


# ---------------------------------------------------------------------------
# Cooldown Guard (Memory Mirror + MongoDB)
# ---------------------------------------------------------------------------

async def _check_and_mark_cooldown(chat_id: int, user_id: int, cooldown_seconds: int) -> bool:
    """Return True if this `(chat_id, user_id)` is allowed to enqueue; False if in cooldown."""
    if cooldown_seconds <= 0:
        return True
    key = f"{int(chat_id)}:{int(user_id)}"
    now = time.time()

    last_mem = _COOLDOWN_MEM.get(key)
    if last_mem is not None and (now - last_mem) < cooldown_seconds:
        return False

    try:
        doc = await cooldown_col.find_one({"_id": key})
        if doc:
            last_db = float(doc.get("last_at") or 0.0)
            if (now - last_db) < cooldown_seconds:
                _COOLDOWN_MEM[key] = last_db
                return False
        await cooldown_col.update_one(
            {"_id": key},
            {"$set": {"_id": key, "chat_id": int(chat_id), "user_id": int(user_id), "last_at": now}},
            upsert=True,
        )
    except Exception:
        pass

    _COOLDOWN_MEM[key] = now
    if len(_COOLDOWN_MEM) > 50000:
        cutoff = now - max(cooldown_seconds, 86400)
        for k in list(_COOLDOWN_MEM.keys())[:10000]:
            if _COOLDOWN_MEM.get(k, 0.0) < cutoff:
                _COOLDOWN_MEM.pop(k, None)
    return True


# ---------------------------------------------------------------------------
# Media & Metadata Fetch Helpers (10-min Group Cache, Always Fresh User PFP)
# ---------------------------------------------------------------------------

async def _get_bot_username(client) -> str:
    global _BOT_USERNAME_CACHE
    if _BOT_USERNAME_CACHE:
        return _BOT_USERNAME_CACHE
    uname = str(getattr(client, "username", "") or "").strip()
    if not uname:
        me = getattr(client, "me", None)
        uname = str(getattr(me, "username", "") or "").strip()
    if not uname:
        try:
            me = await client.get_me()
            uname = str(getattr(me, "username", "") or "").strip()
        except Exception:
            uname = ""
    if uname:
        _BOT_USERNAME_CACHE = uname
    return _BOT_USERNAME_CACHE


async def _fetch_group_meta_and_pfp(
    client,
    chat_id: int,
    fallback_title: str = "",
    fallback_desc: str = "",
) -> Tuple[str, str, Optional[bytes]]:
    now = time.time()
    title = fallback_title
    desc = fallback_desc

    cached_meta = _GROUP_META_CACHE.get(chat_id)
    photo_file_id: Optional[str] = None
    if cached_meta and (now - cached_meta[0]) < _GROUP_CACHE_TTL:
        meta = cached_meta[1]
        title = str(meta.get("title") or fallback_title or "this group")
        desc = str(meta.get("desc") or fallback_desc or "")
        photo_file_id = meta.get("photo_file_id")
    else:
        try:
            chat_obj = await client.get_chat(int(chat_id))
            title = str(getattr(chat_obj, "title", "") or fallback_title or "this group")
            desc = str(getattr(chat_obj, "description", "") or fallback_desc or "")
            chat_photo = getattr(chat_obj, "photo", None)
            if chat_photo:
                photo_file_id = getattr(chat_photo, "big_file_id", None) or getattr(chat_photo, "small_file_id", None)
        except Exception as exc:
            LOGGER.debug("Auto-DM get_chat(%s) failed: %s", chat_id, exc)
        _GROUP_META_CACHE[chat_id] = (now, {"title": title, "desc": desc, "photo_file_id": photo_file_id})

    group_pfp_bytes: Optional[bytes] = None
    cached_pfp = _GROUP_PFP_CACHE.get(chat_id)
    if cached_pfp and (now - cached_pfp[0]) < _GROUP_CACHE_TTL:
        group_pfp_bytes = cached_pfp[1]
    elif photo_file_id:
        try:
            dl = await client.download_media(photo_file_id, in_memory=True)
            if isinstance(dl, io.BytesIO):
                group_pfp_bytes = dl.getvalue() or None
            elif isinstance(dl, (bytes, bytearray)):
                group_pfp_bytes = bytes(dl) or None
        except Exception as exc:
            LOGGER.debug("Auto-DM group PFP download failed for %s: %s", chat_id, exc)
        _GROUP_PFP_CACHE[chat_id] = (now, group_pfp_bytes)
    else:
        _GROUP_PFP_CACHE[chat_id] = (now, None)

    return title, desc, group_pfp_bytes


async def _fetch_fresh_user_pfp(client, user_id: int) -> Optional[bytes]:
    """Always fetch the user's current profile photo fresh (no user PFP cache)."""
    try:
        user_obj = await client.get_users(int(user_id))
        photo = getattr(user_obj, "photo", None)
        file_id = getattr(photo, "big_file_id", None) or getattr(photo, "small_file_id", None) if photo else None
        if not file_id:
            return None
        dl = await client.download_media(file_id, in_memory=True)
        raw: Optional[bytes] = None
        if isinstance(dl, io.BytesIO):
            raw = dl.getvalue() or None
        elif isinstance(dl, (bytes, bytearray)):
            raw = bytes(dl) or None
        if not raw:
            return None
        is_safe = await asyncio.to_thread(scan_avatar_bytes_safe, raw)
        if not is_safe:
            return None
        return raw
    except Exception:
        return None


async def _record_user_status(user_id: int, status: str, chat_id: int) -> None:
    try:
        await users_col.update_one(
            {"_id": int(user_id)},
            {
                "$set": {
                    "_id": int(user_id),
                    "user_id": int(user_id),
                    "status": status,
                    "last_chat_id": int(chat_id),
                    "updated_at": time.time(),
                }
            },
            upsert=True,
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Background Sequential Worker
# ---------------------------------------------------------------------------

def _get_worker_event() -> asyncio.Event:
    global _WORKER_EVENT
    if _WORKER_EVENT is None:
        _WORKER_EVENT = asyncio.Event()
    return _WORKER_EVENT


def ensure_welcome_worker_started() -> None:
    """Start the single sequential Auto-DM worker if not already running."""
    global _WORKER_TASK
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _WORKER_TASK is None or _WORKER_TASK.done():
        _WORKER_TASK = loop.create_task(_welcome_dm_worker_loop())
        LOGGER.info("Join-Request Auto-DM sequential worker started.")


async def _recover_stale_jobs(now: Optional[float] = None) -> None:
    """Re-queue any Auto-DM job stuck in 'processing' after a crash or restart."""
    ts = float(now if now is not None else time.time())
    cutoff = ts - _STALE_PROCESSING_SECONDS
    try:
        res = await queue_col.update_many(
            {"status": "processing", "started_at": {"$lte": cutoff}},
            {"$set": {"status": "pending", "next_attempt_at": ts}},
        )
        modified = int(getattr(res, "modified_count", 0) or 0)
        if modified > 0:
            LOGGER.info("Auto-DM recovered %s stale processing job(s).", modified)
    except Exception as exc:
        LOGGER.debug("Auto-DM stale recovery skipped: %s", exc)


async def _send_welcome_dm_job(client, job: Dict[str, Any]) -> Tuple[str, float]:
    """
    Execute one queued Auto-DM job.
    Returns `(outcome, wait_seconds)`:
      - `("sent", 0)`
      - `("drop", 0)` (unreachable / blocked / deactivated / invalid peer)
      - `("flood", clamp_seconds)`
      - `("retry", backoff_seconds)`
    """
    user_id = int(job["user_id"])
    primary_target_id = int(job.get("target_chat_id") or user_id)
    chat_id = int(job["chat_id"])
    source = str(job.get("source") or "join_request")
    cfg = await get_auto_dm_config()
    if source == "normal_join":
        if not cfg.get("join_enabled", False):
            LOGGER.info("Auto-DM skipped (normal join DM disabled) user=%s chat=%s", user_id, chat_id)
            return "drop", 0.0
    elif not cfg.get("enabled", True):
        LOGGER.info("Auto-DM skipped (feature disabled) user=%s chat=%s", user_id, chat_id)
        return "drop", 0.0

    group_title, group_desc, group_pfp = await _fetch_group_meta_and_pfp(
        client,
        chat_id,
        fallback_title=str(job.get("group_title") or ""),
        fallback_desc=str(job.get("group_desc") or ""),
    )
    user_name = str(job.get("user_name") or "Friend")
    user_pfp = await _fetch_fresh_user_pfp(client, user_id)

    card_bytes: Optional[bytes] = None
    async with RENDER_LOCK:
        try:
            buf = await asyncio.wait_for(
                asyncio.to_thread(
                    render_join_request_card_png,
                    user_name,
                    group_title,
                    user_pfp,
                    group_pfp,
                ),
                timeout=20.0,
            )
            if buf is not None:
                card_bytes = buf.getvalue()
        except Exception as exc:
            LOGGER.warning("Welcome card render failed for %s: %s", user_id, exc)
            card_bytes = None

    caption_html = build_welcome_caption_html(user_name, group_title, group_desc)
    bot_username = await _get_bot_username(client)
    button_rows = build_welcome_buttons(bot_username, cfg.get("custom_buttons"))

    # Try user_chat_id first, and if Telegram rejects it as chat not found / peer_id_invalid, retry direct user_id
    target_candidates: List[int] = [primary_target_id]
    if user_id and user_id != primary_target_id:
        target_candidates.append(user_id)

    _permanent_markers = (
        "bot was blocked",
        "user is deactivated",
        "user_is_blocked",
        "peer_id_invalid",
        "chat not found",
        "bot can't initiate conversation",
        "forbidden",
        "input_user_deactivated",
    )
    _stale_target_markers = ("chat not found", "peer_id_invalid")

    try:
        last_err_text = ""
        for idx, target_chat_id in enumerate(target_candidates):
            has_next_target = idx + 1 < len(target_candidates)
            # 1. Primary send: photo card + exact blockquote HTML + vertical styled buttons
            res = await send_rich_panel(
                target_chat_id,
                title=None,
                body_html=caption_html,
                buttons=button_rows,
                photo_bytes=card_bytes,
                photo_name="welcome_card.png",
                typing_effect=False,
                disable_web_page_preview=True,
                fallback_client=client,
            )
            if res.get("ok"):
                msg_res = res.get("result")
                msg_id = msg_res.get("message_id") if isinstance(msg_res, dict) else getattr(msg_res, "id", None)
                LOGGER.info(
                    "Auto-DM SENT source=%s user=%s target=%s group=%s mode=%s msg_id=%s",
                    source,
                    user_id,
                    target_chat_id,
                    chat_id,
                    res.get("mode"),
                    msg_id,
                )
                return "sent", 0.0

            err_raw = str(res.get("error") or "")
            err_text = err_raw.lower()
            last_err_text = err_text
            LOGGER.warning(
                "Auto-DM send failed source=%s user=%s target=%s group=%s error=%s",
                source,
                user_id,
                target_chat_id,
                chat_id,
                err_raw,
            )
            m_flood = re.search(r"retry after\s+(\d+)", err_text)
            if m_flood:
                n = int(m_flood.group(1))
                return "flood", max(1.5, min(120.0, float(n + 1)))

            if has_next_target and any(m in err_text for m in _stale_target_markers):
                LOGGER.info(
                    "Auto-DM retrying direct user_id=%s after target=%s error=%s",
                    user_id,
                    target_chat_id,
                    err_raw,
                )
                continue

            if any(marker in err_text for marker in _permanent_markers):
                return "drop", 0.0

            # 2. If photo send failed for a non-permanent reason, try text DM fallback with exact same caption & buttons
            if card_bytes:
                res_text = await send_rich_panel(
                    target_chat_id,
                    title=None,
                    body_html=caption_html,
                    buttons=button_rows,
                    photo_bytes=None,
                    typing_effect=False,
                    disable_web_page_preview=True,
                    fallback_client=client,
                )
                if res_text.get("ok"):
                    msg_res = res_text.get("result")
                    msg_id = msg_res.get("message_id") if isinstance(msg_res, dict) else getattr(msg_res, "id", None)
                    LOGGER.info(
                        "Auto-DM TEXT FALLBACK SENT source=%s user=%s target=%s group=%s mode=%s msg_id=%s",
                        source,
                        user_id,
                        target_chat_id,
                        chat_id,
                        res_text.get("mode"),
                        msg_id,
                    )
                    return "sent", 0.0
                err_text = str(res_text.get("error") or "").lower()
                last_err_text = err_text
                LOGGER.warning("Auto-DM text fallback failed user=%s group=%s error=%s", user_id, chat_id, err_text)
                m_flood = re.search(r"retry after\s+(\d+)", err_text)
                if m_flood:
                    n = int(m_flood.group(1))
                    return "flood", max(1.5, min(120.0, float(n + 1)))
                if has_next_target and any(m in err_text for m in _stale_target_markers):
                    continue
                if any(marker in err_text for marker in _permanent_markers):
                    return "drop", 0.0

        if any(marker in last_err_text for marker in _permanent_markers):
            return "drop", 0.0
        return "retry", 5.0

    except errors.FloodWait as fw:
        wait_s = max(1.5, min(120.0, float(getattr(fw, "value", 5) + 1)))
        return "flood", wait_s
    except (
        errors.UserIsBlocked,
        errors.InputUserDeactivated,
        errors.PeerIdInvalid,
        errors.UserIdInvalid,
        errors.ChatWriteForbidden,
    ):
        return "drop", 0.0
    except Exception as exc:
        LOGGER.debug("Auto-DM send transient error for %s: %s", user_id, exc)
        return "retry", 6.0


async def _welcome_dm_worker_loop() -> None:
    ev = _get_worker_event()
    last_recover_at = 0.0
    while True:
        try:
            now = time.time()
            if (now - last_recover_at) >= 60.0:
                await _recover_stale_jobs(now)
                last_recover_at = now
            job = await queue_col.find_one_and_update(
                {"status": "pending", "next_attempt_at": {"$lte": now}},
                {"$set": {"status": "processing", "started_at": now}},
                sort=[("created_at", 1)],
            )
            if not job:
                # Sleep until either woken by enqueue or 5s poll for deferred retries
                ev.clear()
                try:
                    await asyncio.wait_for(ev.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    pass
                continue

            job_id = job["_id"]
            user_id = int(job["user_id"])
            chat_id = int(job["chat_id"])
            attempts = int(job.get("attempts") or 0)

            outcome, wait_s = await _send_welcome_dm_job(app, job)

            if outcome == "sent":
                await queue_col.delete_one({"_id": job_id})
                await _record_user_status(user_id, "reached", chat_id)
                await asyncio.sleep(_SEND_PACING_SECONDS)
            elif outcome == "drop":
                await queue_col.delete_one({"_id": job_id})
                await _record_user_status(user_id, "unreachable", chat_id)
            elif outcome == "flood":
                # Pause ONLY this queue worker and defer/retry exact same job
                await queue_col.update_one(
                    {"_id": job_id},
                    {
                        "$set": {
                            "status": "pending",
                            "next_attempt_at": time.time() + wait_s,
                        }
                    },
                )
                LOGGER.warning("Auto-DM worker pausing %.1fs due to FloodWait.", wait_s)
                await asyncio.sleep(wait_s)
            else:
                next_attempts = attempts + 1
                if next_attempts >= _MAX_ATTEMPTS:
                    await queue_col.delete_one({"_id": job_id})
                    await _record_user_status(user_id, "unreachable", chat_id)
                else:
                    backoff = max(wait_s, float(next_attempts * 8))
                    await queue_col.update_one(
                        {"_id": job_id},
                        {
                            "$set": {
                                "status": "pending",
                                "attempts": next_attempts,
                                "next_attempt_at": time.time() + backoff,
                            }
                        },
                    )
        except asyncio.CancelledError:
            break
        except Exception as exc:
            LOGGER.warning("Auto-DM worker loop error: %s", exc)
            await asyncio.sleep(2.0)


# ---------------------------------------------------------------------------
# Fast Non-Blocking Join-Request & Normal-Join Handlers (<5ms Enqueue)
# ---------------------------------------------------------------------------

def is_normal_group_join(old_member: Any, new_member: Any) -> bool:
    """Return True strictly when a human transitions from outside a group into member status."""
    if new_member is None:
        return False
    user = getattr(new_member, "user", None)
    if not user or getattr(user, "is_bot", False):
        return False

    new_status = getattr(new_member, "status", None)
    new_is_member = bool(getattr(new_member, "is_member", False))
    joined_now = (new_status == enums.ChatMemberStatus.MEMBER) or (
        new_status == enums.ChatMemberStatus.RESTRICTED and new_is_member
    )
    if not joined_now:
        return False

    if old_member is None:
        return True
    old_status = getattr(old_member, "status", None)
    old_is_member = bool(getattr(old_member, "is_member", False))
    was_outside = old_status in (
        None,
        enums.ChatMemberStatus.LEFT,
        enums.ChatMemberStatus.BANNED,
    ) or (old_status == enums.ChatMemberStatus.RESTRICTED and not old_is_member)
    return was_outside


async def _enqueue_welcome_dm_job(
    chat: Any,
    user: Any,
    *,
    target_chat_id: Optional[int] = None,
    source: str = "join_request",
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
) -> bool:
    chat_id = int(chat.id)
    user_id = int(user.id)
    resolved_target = int(target_chat_id or user_id)
    if not await _check_and_mark_cooldown(chat_id, user_id, cooldown_seconds):
        LOGGER.info(
            "Auto-DM skipped (cooldown %ss) source=%s user=%s group=%s",
            cooldown_seconds,
            source,
            user_id,
            chat_id,
        )
        return False

    first = str(getattr(user, "first_name", "") or "").strip()
    last = str(getattr(user, "last_name", "") or "").strip()
    user_name = " ".join(p for p in (first, last) if p).strip() or "Friend"
    group_title = str(getattr(chat, "title", "") or "this group").strip()
    group_desc = str(getattr(chat, "description", "") or "").strip()
    now = time.time()
    job_id = f"{chat_id}:{user_id}"

    await queue_col.update_one(
        {"_id": job_id},
        {
            "$set": {
                "_id": job_id,
                "user_id": user_id,
                "target_chat_id": resolved_target,
                "chat_id": chat_id,
                "source": source,
                "user_name": user_name[:64],
                "group_title": group_title[:96],
                "group_desc": group_desc[:1024],
                "status": "pending",
                "attempts": 0,
                "created_at": now,
                "next_attempt_at": now,
            }
        },
        upsert=True,
    )
    LOGGER.info(
        "Auto-DM enqueued source=%s user=%s target=%s group=%s (%s)",
        source,
        user_id,
        resolved_target,
        chat_id,
        group_title,
    )
    ensure_welcome_worker_started()
    _get_worker_event().set()
    return True


@app.on_chat_join_request()
async def on_join_request_enqueue(client, req: ChatJoinRequest):
    try:
        user = req.from_user
        chat = req.chat
        if not user or not chat or getattr(user, "is_bot", False):
            return
        if chat.type not in (
            enums.ChatType.GROUP,
            enums.ChatType.SUPERGROUP,
            enums.ChatType.CHANNEL,
        ):
            return

        cfg = await get_auto_dm_config()
        if not cfg.get("enabled", True):
            return

        target_chat_id = int(getattr(req, "user_chat_id", 0) or user.id)
        cooldown_sec = int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))
        await _enqueue_welcome_dm_job(
            chat,
            user,
            target_chat_id=target_chat_id,
            source="join_request",
            cooldown_seconds=cooldown_sec,
        )
    except Exception as exc:
        LOGGER.warning("Auto-DM join-request enqueue error: %s", exc)


@app.on_chat_member_updated()
async def on_normal_join_enqueue(client, update: ChatMemberUpdated):
    try:
        chat = getattr(update, "chat", None)
        if not chat or chat.type not in (
            enums.ChatType.GROUP,
            enums.ChatType.SUPERGROUP,
        ):
            return
        old_member = getattr(update, "old_chat_member", None)
        new_member = getattr(update, "new_chat_member", None)
        if not is_normal_group_join(old_member, new_member):
            return

        cfg = await get_auto_dm_config()
        if not cfg.get("join_enabled", False):
            return

        user = new_member.user
        cooldown_sec = int(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))
        await _enqueue_welcome_dm_job(
            chat,
            user,
            target_chat_id=int(user.id),
            source="normal_join",
            cooldown_seconds=cooldown_sec,
        )
    except Exception as exc:
        LOGGER.warning("Auto-DM normal-join enqueue error: %s", exc)
