"""
Telegram Bot API 10.1–10.4 Rich Messaging Engine for LakshmanMusic.

Supports:
- `sendRichMessage` / `editRichMessage` (Bot API 10.1–10.3) with structured blocks,
  `RichTextBold`, `RichTextCode`, `RichTextUrl`, optional `RichTextCustomEmoji`,
  embedded `InputRichMessageMedia`, and embedded `RichMessageButton` rows.
- `sendRichMessageDraft` / `sendMessageDraft` (Bot API 9.5–10.x) smooth live typing effect
  for DM menus (zero "edited" flicker, auto-skipped cleanly if unsupported).
- 3-color button styling (`primary` | `success` | `danger`) + default colourless button
  (for the bottom `DEVELOPER` @LakshmanX button) + optional `icon_custom_emoji_id`.
- Seamless, zero-crash fallback to standard Bot API / Pyrogram HTML `<blockquote>` +
  styled `InlineKeyboardMarkup` whenever a Telegram client, chat type, or API gateway
  rejects a rich-message method.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import httpx
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config

LOGGER = logging.getLogger(__name__)

_VALID_STYLES = ("primary", "success", "danger")
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None
_TAG_RE = re.compile(r"<[^>]+>")


def _get_bot_token() -> str:
    return str(getattr(config, "BOT_TOKEN", "") or "").strip()


def _get_http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(
            http2=True,
            timeout=httpx.Timeout(12.0, connect=5.0),
            follow_redirects=True,
        )
    return _HTTP_CLIENT


def rich_bold(text: str) -> Dict[str, Any]:
    return {"type": "bold", "text": str(text or "")}


def rich_text(text: str) -> Dict[str, Any]:
    return {"type": "text", "text": str(text or "")}


def rich_code(text: str) -> Dict[str, Any]:
    return {"type": "code", "text": str(text or "")}


def rich_link(text: str, url: str) -> Dict[str, Any]:
    return {"type": "url", "text": str(text or ""), "url": str(url or "")}


def rich_button(
    text: str,
    *,
    callback_data: Optional[str] = None,
    url: Optional[str] = None,
    style: Optional[str] = "primary",
    icon_custom_emoji_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a Bot API 10.3 `RichMessageButton` / 9.4 `InlineKeyboardButton` dict."""
    btn: Dict[str, Any] = {"text": str(text or "")}
    if url:
        btn["url"] = str(url)
    elif callback_data is not None:
        btn["callback_data"] = str(callback_data)
    if style in _VALID_STYLES:
        btn["style"] = style
    if icon_custom_emoji_id and getattr(config, "RICH_CUSTOM_EMOJIS", False):
        btn["icon_custom_emoji_id"] = str(icon_custom_emoji_id)
    return btn


def button_dict_to_pyrogram(btn: Union[Dict[str, Any], InlineKeyboardButton]) -> InlineKeyboardButton:
    """Convert a serialized button dict to a Pyrogram `InlineKeyboardButton` preserving style metadata."""
    if isinstance(btn, InlineKeyboardButton):
        return btn
    kwargs: Dict[str, Any] = {}
    if btn.get("url"):
        kwargs["url"] = btn["url"]
    elif btn.get("callback_data") is not None:
        kwargs["callback_data"] = btn["callback_data"]
    obj = InlineKeyboardButton(text=str(btn.get("text") or ""), **kwargs)
    style = btn.get("style")
    if style in _VALID_STYLES:
        try:
            setattr(obj, "_lakshman_style", style)
        except Exception:
            pass
    emoji_id = btn.get("icon_custom_emoji_id")
    if emoji_id:
        try:
            setattr(obj, "_lakshman_icon_emoji_id", str(emoji_id))
        except Exception:
            pass
    return obj


def serialize_button_rows(
    rows: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]],
) -> List[List[Dict[str, Any]]]:
    """Normalize mixed Pyrogram/dict button rows into Bot API JSON button rows."""
    if not rows:
        return []
    out: List[List[Dict[str, Any]]] = []
    for row in rows:
        if not row:
            continue
        out_row: List[Dict[str, Any]] = []
        for btn in row:
            if isinstance(btn, dict):
                out_row.append(dict(btn))
                continue
            d: Dict[str, Any] = {"text": str(getattr(btn, "text", "") or "")}
            url = getattr(btn, "url", None)
            cb = getattr(btn, "callback_data", None)
            if url:
                d["url"] = str(url)
            elif cb is not None:
                d["callback_data"] = str(cb)
            style = getattr(btn, "_lakshman_style", None) or getattr(btn, "_ondine_style", None) or getattr(btn, "style", None)
            if style in _VALID_STYLES:
                d["style"] = style
            emoji_id = (
                getattr(btn, "_lakshman_icon_emoji_id", None)
                or getattr(btn, "icon_custom_emoji_id", None)
            )
            if emoji_id and getattr(config, "RICH_CUSTOM_EMOJIS", False):
                d["icon_custom_emoji_id"] = str(emoji_id)
            out_row.append(d)
        if out_row:
            out.append(out_row)
    return out


def format_date_time_html(unix_ts: int, label: str = "", fmt: str = "r") -> str:
    """Render a Bot API 9.5 `date_time` entity or clean readable fallback."""
    safe_label = html.escape(label) if label else time_strftime_safe(unix_ts)
    return f'<tg-time unix="{int(unix_ts)}" format="{fmt}">{safe_label}</tg-time>'


def time_strftime_safe(unix_ts: int) -> str:
    import time

    try:
        return time.strftime("%d %b %Y, %H:%M UTC", time.gmtime(int(unix_ts)))
    except Exception:
        return ""


def _strip_html(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", str(text or ""))).strip()


def _html_to_rich_blocks(
    title: Optional[str],
    body_html: str,
    button_rows: Optional[List[List[Dict[str, Any]]]] = None,
    *,
    heading_level: int = 2,
    embed_buttons: bool = True,
) -> List[Dict[str, Any]]:
    """Build Bot API 10.1–10.3 `InputRichMessage` block payload from heading + HTML body + buttons."""
    blocks: List[Dict[str, Any]] = []
    if title:
        blocks.append(
            {
                "type": "heading",
                "level": heading_level,
                "text": [{"type": "bold", "text": _strip_html(title)}],
            }
        )
    plain_lines = [ln.rstrip() for ln in _strip_html(body_html).splitlines()]
    clean_body = "\n".join(plain_lines).strip()
    if clean_body:
        blocks.append(
            {
                "type": "blockquote",
                "blocks": [
                    {
                        "type": "paragraph",
                        "text": [{"type": "bold", "text": clean_body}] if not title else [rich_text(clean_body)],
                    }
                ],
            }
        )
    if embed_buttons and button_rows:
        blocks.append(
            {
                "type": "buttons",
                "rows": [
                    [
                        {
                            k: v
                            for k, v in b.items()
                            if k in ("text", "url", "callback_data", "style", "icon_custom_emoji_id")
                        }
                        for b in row
                    ]
                    for row in button_rows
                ],
            }
        )
    return blocks


def _build_html_text(title: Optional[str], body_html: str, *, expandable: bool = False) -> str:
    parts: List[str] = []
    if title:
        parts.append(f"<b>{title}</b>")
    clean = str(body_html or "").strip()
    if clean:
        if "<blockquote" in clean.lower():
            parts.append(clean)
        else:
            tag = "blockquote expandable" if expandable else "blockquote"
            parts.append(f"<{tag}>{clean}</blockquote>")
    return "\n\n".join(parts) if parts else clean


async def _bot_api_post(method: str, payload: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
    token = _get_bot_token()
    if not token:
        return False, {"description": "BOT_TOKEN missing"}
    try:
        client = _get_http_client()
        resp = await client.post(f"https://api.telegram.org/bot{token}/{method}", json=payload)
        data = resp.json() if resp.content else {}
        if resp.status_code == 200 and data.get("ok"):
            return True, data
        return False, data if isinstance(data, dict) else {"status": resp.status_code}
    except Exception as exc:
        LOGGER.debug("Bot API %s failed: %s", method, exc)
        return False, {"description": str(exc)}


async def _bot_api_post_multipart(
    method: str,
    data: Dict[str, Any],
    files: Dict[str, Any],
) -> Tuple[bool, Dict[str, Any]]:
    token = _get_bot_token()
    if not token:
        return False, {"description": "BOT_TOKEN missing"}
    try:
        client = _get_http_client()
        resp = await client.post(
            f"https://api.telegram.org/bot{token}/{method}",
            data=data,
            files=files,
        )
        parsed = resp.json() if resp.content else {}
        if resp.status_code == 200 and parsed.get("ok"):
            return True, parsed
        return False, parsed if isinstance(parsed, dict) else {"status": resp.status_code}
    except Exception as exc:
        LOGGER.debug("Bot API multipart %s failed: %s", method, exc)
        return False, {"description": str(exc)}


async def stream_typing_draft(
    chat_id: int,
    text: str,
    *,
    is_dm_only: bool = True,
    steps: int = 3,
    delay: float = 0.22,
) -> bool:
    """
    Show Telegram Bot API 9.5–10.x native typing/streaming draft effect in DM before
    sending the finalized Rich Message. Silently no-ops on unsupported clients/errors.
    """
    if is_dm_only and int(chat_id) < 0:
        return False
    clean = _strip_html(text)
    if not clean:
        return False
    draft_id = random.randint(100000, 2000000000)
    words = clean.split()
    if len(words) < 3:
        ok, _ = await _bot_api_post(
            "sendMessageDraft",
            {"chat_id": int(chat_id), "draft_id": draft_id, "text": clean},
        )
        if ok:
            await asyncio.sleep(delay)
        return ok

    sent_any = False
    total_steps = max(2, min(4, int(steps)))
    for i in range(1, total_steps + 1):
        cut = max(1, int(len(words) * (i / total_steps)))
        snippet = " ".join(words[:cut])
        if i < total_steps:
            snippet += " ▍"
        # Try Bot API 10.1 sendRichMessageDraft first, then 9.5 sendMessageDraft
        ok, _ = await _bot_api_post(
            "sendRichMessageDraft",
            {
                "chat_id": int(chat_id),
                "draft_id": draft_id,
                "rich_message": {
                    "blocks": [{"type": "paragraph", "text": [{"type": "bold", "text": snippet}]}]
                },
            },
        )
        if not ok:
            ok, _ = await _bot_api_post(
                "sendMessageDraft",
                {"chat_id": int(chat_id), "draft_id": draft_id, "text": snippet},
            )
        if not ok:
            break
        sent_any = True
        if i < total_steps:
            await asyncio.sleep(delay)
    return sent_any


async def send_rich_panel(
    chat_id: int,
    *,
    title: Optional[str] = None,
    body_html: str = "",
    buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    photo_url: Optional[str] = None,
    photo_bytes: Optional[bytes] = None,
    photo_name: str = "card.png",
    expandable: bool = False,
    typing_effect: bool = False,
    disable_web_page_preview: bool = True,
    reply_to_message_id: Optional[int] = None,
    fallback_client: Any = None,
) -> Dict[str, Any]:
    """
    Send a Bot API 10.1–10.4 Rich Message with embedded `RichMessageButton`s (and optional
    embedded media / DM typing draft). Gracefully falls back to Bot API styled HTML +
    `InlineKeyboardMarkup` (and then Pyrogram if needed) so messages never fail.
    """
    btn_rows = serialize_button_rows(buttons)
    html_text = _build_html_text(title, body_html, expandable=expandable)

    if typing_effect and int(chat_id) > 0:
        preview = f"{_strip_html(title)}\n{_strip_html(body_html)[:180]}" if title else _strip_html(body_html)[:180]
        await stream_typing_draft(int(chat_id), preview, is_dm_only=True)

    # 1. Try Bot API 10.1–10.3 sendRichMessage (embedded buttons + rich bold blocks)
    if not photo_bytes:
        blocks = _html_to_rich_blocks(
            title,
            body_html,
            btn_rows,
            embed_buttons=True,
        )
        rich_msg: Dict[str, Any] = {"blocks": blocks}
        if photo_url and str(photo_url).startswith(("http://", "https://")):
            rich_msg["media"] = [{"type": "photo", "media": str(photo_url)}]
        payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "rich_message": rich_msg,
        }
        if reply_to_message_id:
            payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        ok, data = await _bot_api_post("sendRichMessage", payload)
        if ok:
            return {"ok": True, "mode": "rich", "result": data.get("result")}

    # 2. Try Bot API 10.3 multipart photo + rich blocks (for Pillow PNG cards)
    if photo_bytes:
        blocks = _html_to_rich_blocks(title, body_html, btn_rows, embed_buttons=True)
        rich_msg = {
            "media": [{"type": "photo", "media": "attach://card_media"}],
            "blocks": blocks,
        }
        form_data: Dict[str, Any] = {
            "chat_id": str(int(chat_id)),
            "rich_message": json.dumps(rich_msg),
        }
        if reply_to_message_id:
            form_data["reply_parameters"] = json.dumps({"message_id": int(reply_to_message_id)})
        ok, data = await _bot_api_post_multipart(
            "sendRichMessage",
            form_data,
            {"card_media": (photo_name, photo_bytes, "image/png")},
        )
        if ok:
            return {"ok": True, "mode": "rich_photo", "result": data.get("result")}

    # 3. Graceful Fallback: standard Bot API sendPhoto / sendMessage with HTML blockquote + Bot API 9.4 styled buttons
    reply_markup = {"inline_keyboard": btn_rows} if btn_rows else None
    if photo_bytes:
        form_data = {
            "chat_id": str(int(chat_id)),
            "caption": html_text[:1024],
            "parse_mode": "HTML",
        }
        if reply_markup:
            form_data["reply_markup"] = json.dumps(reply_markup)
        if reply_to_message_id:
            form_data["reply_parameters"] = json.dumps({"message_id": int(reply_to_message_id)})
        ok, data = await _bot_api_post_multipart(
            "sendPhoto",
            form_data,
            {"photo": (photo_name, photo_bytes, "image/png")},
        )
        if ok:
            return {"ok": True, "mode": "photo_html", "result": data.get("result")}
    elif photo_url and str(photo_url).startswith(("http://", "https://")):
        payload = {
            "chat_id": int(chat_id),
            "photo": str(photo_url),
            "caption": html_text[:1024],
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if reply_to_message_id:
            payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        ok, data = await _bot_api_post("sendPhoto", payload)
        if ok:
            return {"ok": True, "mode": "photo_html", "result": data.get("result")}

    text_payload: Dict[str, Any] = {
        "chat_id": int(chat_id),
        "text": html_text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": bool(disable_web_page_preview)},
    }
    if reply_markup:
        text_payload["reply_markup"] = reply_markup
    if reply_to_message_id:
        text_payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
    ok, data = await _bot_api_post("sendMessage", text_payload)
    if ok:
        return {"ok": True, "mode": "html", "result": data.get("result")}

    # 4. Final fallback via Pyrogram client if provided
    if fallback_client is not None:
        try:
            markup = (
                InlineKeyboardMarkup([[button_dict_to_pyrogram(b) for b in r] for r in btn_rows])
                if btn_rows
                else None
            )
            msg = await fallback_client.send_message(
                chat_id=int(chat_id),
                text=html_text,
                reply_markup=markup,
                disable_web_page_preview=disable_web_page_preview,
            )
            return {"ok": True, "mode": "pyrogram", "result": msg}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return {"ok": False, "error": str(data.get("description") or data)}


async def edit_rich_panel(
    chat_id: int,
    message_id: int,
    *,
    title: Optional[str] = None,
    body_html: str = "",
    buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    expandable: bool = False,
    disable_web_page_preview: bool = True,
) -> Dict[str, Any]:
    """Edit an existing Rich Message in-place (with HTML + styled inline keyboard fallback)."""
    btn_rows = serialize_button_rows(buttons)
    html_text = _build_html_text(title, body_html, expandable=expandable)

    # 1. Try Bot API editRichMessage
    blocks = _html_to_rich_blocks(title, body_html, btn_rows, embed_buttons=True)
    ok, data = await _bot_api_post(
        "editRichMessage",
        {
            "chat_id": int(chat_id),
            "message_id": int(message_id),
            "rich_message": {"blocks": blocks},
        },
    )
    if ok:
        return {"ok": True, "mode": "rich", "result": data.get("result")}

    # 2. Fallback: editMessageText with HTML + styled InlineKeyboardMarkup
    payload: Dict[str, Any] = {
        "chat_id": int(chat_id),
        "message_id": int(message_id),
        "text": html_text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": bool(disable_web_page_preview)},
    }
    if btn_rows:
        payload["reply_markup"] = {"inline_keyboard": btn_rows}
    ok, data = await _bot_api_post("editMessageText", payload)
    if ok or ("not modified" in str(data.get("description") or "").lower()):
        return {"ok": True, "mode": "html", "result": data.get("result")}

    # 3. Photo-caption fallback if the original message is a photo card
    cap_payload: Dict[str, Any] = {
        "chat_id": int(chat_id),
        "message_id": int(message_id),
        "caption": html_text[:1024],
        "parse_mode": "HTML",
    }
    if btn_rows:
        cap_payload["reply_markup"] = {"inline_keyboard": btn_rows}
    ok, data = await _bot_api_post("editMessageCaption", cap_payload)
    if ok or ("not modified" in str(data.get("description") or "").lower()):
        return {"ok": True, "mode": "caption", "result": data.get("result")}

    return {"ok": False, "error": str(data.get("description") or data)}
