"""
Telegram Bot API 10.1–10.4 Rich Messaging Engine for LakshmanMusic.

Aligned with the proven Rich HTML architecture:
- Text dashboards & admin panels use real Bot API 10.1+ `sendRichMessage` with
  `rich_message: {"html": "..."}`, semantic headings (`<h2>`), horizontal rules (`<hr>`),
  bordered striped tables (`<table bordered striped>`), quotes (`<blockquote>`),
  and embedded RGB `<tg-button-row align="center"><tg-button style="...">` rows.
- Photo cards (like `/start` and Join-Request Auto-DM) deliver via Bot API `sendPhoto`
  with crisp HTML caption (no forced full-message blockquote box) and native RGB
  `reply_markup` inline buttons (`primary` | `success` | `danger` + colourless default).
- Plain HTTP/1.1 `httpx.AsyncClient` (never crashes when optional `h2` is absent).
- Seamless fallback chain preserving button colors through Pyrogram as well.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import random
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import httpx
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config
from LakshmanMusic.utils.inline.buttons import _remember_button_style

LOGGER = logging.getLogger(__name__)

_VALID_STYLES = ("primary", "success", "danger")
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None
_TAG_RE = re.compile(r"<[^>]+>")
_HREF_UNQUOTED_RE = re.compile(r'<a(\s+[^>]*?\bhref=)([^"\'>\s]+)', re.IGNORECASE)
_RICH_SUPPORTED: Optional[bool] = None
_STYLE_SUPPORTED: Optional[bool] = None

_PERMANENT_PEER_ERRORS = (
    "bot was blocked",
    "user is deactivated",
    "user_is_blocked",
    "peer_id_invalid",
    "chat not found",
    "bot can't initiate conversation",
    "input_user_deactivated",
    "forbidden",
    "have no rights to send",
)


def _is_permanent_peer_error(err_desc: str) -> bool:
    low = str(err_desc or "").lower()
    return any(marker in low for marker in _PERMANENT_PEER_ERRORS)


def _normalize_bot_api_html(text: str) -> str:
    """Quote unquoted Pyrogram `<a href=tg://user?id=...>` links for strict Bot API HTML parser."""
    if not text:
        return ""
    return _HREF_UNQUOTED_RE.sub(r'<a\1"\2"', str(text))


def _get_bot_token() -> str:
    return str(getattr(config, "BOT_TOKEN", "") or "").strip()


def _get_http_client() -> httpx.AsyncClient:
    """Create a reliable AsyncClient without requiring optional `h2` package."""
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(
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
        _remember_button_style(obj, style)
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
            style = (
                getattr(btn, "_ondine_style", None)
                or getattr(btn, "_lakshman_style", None)
                or getattr(btn, "style", None)
            )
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


def _strip_button_styles(rows: List[List[Dict[str, Any]]]) -> List[List[Dict[str, Any]]]:
    cleaned: List[List[Dict[str, Any]]] = []
    for row in rows:
        cleaned.append([{k: v for k, v in b.items() if k not in ("style", "icon_custom_emoji_id")} for b in row])
    return cleaned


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


def _rich_button_to_html(btn: Dict[str, Any]) -> str:
    """Render a single button as Bot API 10.1+ `<tg-button>` tag."""
    label_raw = str(btn.get("text") or "")
    icon_id = btn.get("icon_custom_emoji_id")
    if icon_id and getattr(config, "RICH_CUSTOM_EMOJIS", False):
        label_html = f'<tg-emoji emoji-id="{html.escape(str(icon_id))}">✨</tg-emoji> {html.escape(label_raw)}'
    else:
        label_html = html.escape(label_raw)

    style = str(btn.get("style") or "")
    style_attr = f' style="{html.escape(style)}"' if style in _VALID_STYLES else ""

    if btn.get("url"):
        return f'<tg-button type="url"{style_attr} url="{html.escape(str(btn["url"]))}">{label_html}</tg-button>'
    cb_data = html.escape(str(btn.get("callback_data", "")))
    return f'<tg-button type="callback_data"{style_attr} data="{cb_data}">{label_html}</tg-button>'


def _table_to_rich_html(headers: Sequence[str], rows: Sequence[Tuple[str, str]]) -> str:
    parts = ["<table bordered striped>"]
    if headers:
        hdr_cells = "".join(f"<th>{h}</th>" for h in headers)
        parts.append(f"<tr>{hdr_cells}</tr>")
    for k_html, v_html in rows:
        parts.append(f"<tr><td>{k_html}</td><td>{v_html}</td></tr>")
    parts.append("</table>")
    return "".join(parts)


def _table_to_fallback_html(headers: Sequence[str], rows: Sequence[Tuple[str, str]]) -> str:
    lines: List[str] = []
    if headers:
        lines.append(" │ ".join(_strip_html(h) for h in headers))
        lines.append("─" * 28)
    for k_html, v_html in rows:
        lines.append(f"{_strip_html(k_html)} : {_strip_html(v_html)}")
    return f"<pre>{html.escape(chr(10).join(lines))}</pre>"


def _build_rich_html(
    title: Optional[str],
    body_html: str,
    button_rows: Optional[List[List[Dict[str, Any]]]] = None,
    *,
    action_rows: Optional[List[List[Dict[str, Any]]]] = None,
    control_rows: Optional[List[List[Dict[str, Any]]]] = None,
    table_headers: Optional[Sequence[str]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    hero_video_file_id: str = "",
    hero_video_kind: str = "video",
    heading_level: int = 2,
    embed_buttons: bool = True,
    align: str = "center",
) -> str:
    """Build genuine Telegram Bot API 10.1+ Rich HTML payload (supports hero video & split action/control groups)."""
    parts: List[str] = []
    if title:
        lvl = max(1, min(6, int(heading_level)))
        parts.append(f"<h{lvl}>{_normalize_bot_api_html(title)}</h{lvl}>")
    if hero_video_file_id:
        scheme = "animation" if hero_video_kind == "animation" else "video"
        parts.append(f'<video src="tg://{scheme}?id=dash_hero_video"></video>')
    clean_body = _normalize_bot_api_html(str(body_html or "").strip())
    if clean_body:
        parts.append(f"<p>{clean_body.replace(chr(10), '<br>')}</p>")
    if table_rows:
        parts.append("<hr>")
        norm_rows = [(_normalize_bot_api_html(k), _normalize_bot_api_html(v)) for k, v in table_rows]
        parts.append(_table_to_rich_html(table_headers or (), norm_rows))

    def _emit_button_rows(rows: List[List[Dict[str, Any]]]) -> None:
        for row in rows:
            if row:
                inner = "".join(_rich_button_to_html(b) for b in row)
                parts.append(f'<tg-button-row align="{html.escape(align)}">{inner}</tg-button-row>')

    if embed_buttons and action_rows:
        _emit_button_rows(action_rows)
    if quote_html:
        parts.append(f"<blockquote>{_normalize_bot_api_html(quote_html).replace(chr(10), '<br>')}</blockquote>")
    if embed_buttons:
        tail_rows = control_rows if (action_rows or control_rows) else button_rows
        if tail_rows:
            parts.append("<hr>")
            _emit_button_rows(tail_rows)
    return "\n".join(p for p in parts if p)


def _build_html_text(
    title: Optional[str],
    body_html: str,
    *,
    table_headers: Optional[Sequence[str]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    quote_body: bool = False,
    expandable: bool = False,
) -> str:
    """Build crisp standard Telegram HTML (no ugly forced blockquote box unless asked)."""
    parts: List[str] = []
    if title:
        parts.append(f"<b>{_normalize_bot_api_html(title)}</b>")
    clean = _normalize_bot_api_html(str(body_html or "").strip())
    if clean:
        if quote_body and "<blockquote" not in clean.lower():
            tag = "blockquote expandable" if expandable else "blockquote"
            parts.append(f"<{tag}>{clean}</blockquote>")
        else:
            parts.append(clean)
    if table_rows:
        parts.append(_table_to_fallback_html(table_headers or (), table_rows))
    if quote_html:
        tag = "blockquote expandable" if expandable else "blockquote"
        parts.append(f"<{tag}>{_normalize_bot_api_html(quote_html)}</blockquote>")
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
        LOGGER.warning("Bot API %s failed: %s", method, exc)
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
        LOGGER.warning("Bot API multipart %s failed: %s", method, exc)
        return False, {"description": str(exc)}


async def stream_typing_draft(
    chat_id: int,
    text: str,
    *,
    is_dm_only: bool = True,
    steps: int = 3,
    delay: float = 0.2,
) -> bool:
    """Show native Telegram Bot API 9.5+ `sendMessageDraft` streaming reveal in DM."""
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


def build_welcome_animation_frames(
    text: str,
    chars_per_step: int = 1,
    max_reveal_steps: Optional[int] = None,
) -> Tuple[List[str], List[str]]:
    """Return (reveal_frames, erase_frames) for a sleek letter-by-letter /start animation."""
    full = (text or "").strip()
    if not full:
        return [], []
    step_size = max(1, int(chars_per_step))
    raw: List[str] = []
    idx = min(step_size, len(full))
    while idx < len(full):
        chunk = full[:idx].rstrip()
        if chunk and (not raw or chunk != raw[-1]):
            raw.append(chunk)
        idx += step_size
    if not raw or raw[-1] != full:
        raw.append(full)
    if max_reveal_steps and len(raw) > max_reveal_steps:
        step = (len(raw) - 1) / max(1, max_reveal_steps - 1)
        reveal: List[str] = []
        for i in range(max_reveal_steps):
            candidate = raw[min(len(raw) - 1, int(round(i * step)))]
            if not reveal or candidate != reveal[-1]:
                reveal.append(candidate)
        reveal[-1] = full
    else:
        reveal = raw
    erase = list(reversed(reveal[:-1])) if len(reveal) > 1 else []
    return reveal, erase


async def play_welcome_animation(
    chat_id: int,
    welcome_text: str = "WELCOME BACK!",
    *,
    reveal_delay: float = 0.08,
    hold_delay: float = 0.35,
    erase_delay: float = 0.02,
    max_duration: float = 3.0,
) -> bool:
    """Animate bold welcome banner typing & erasing letter-by-letter, finishing within `max_duration` seconds."""
    if int(chat_id) < 0:
        return False
    reveal, erase = build_welcome_animation_frames(welcome_text, chars_per_step=1)
    if not reveal:
        return False
    started = time.monotonic()
    deadline = started + max(0.8, float(max_duration))
    ok, data = await _bot_api_post(
        "sendMessage",
        {
            "chat_id": int(chat_id),
            "text": f"<b>{html.escape(reveal[0])}▌</b>",
            "parse_mode": "HTML",
        },
    )
    if not ok:
        return False
    result = data.get("result") or {}
    msg_id = int(result.get("message_id") or 0)
    if not msg_id:
        return False
    try:
        # Reserve time for final clean frame, hold, and erase/delete
        reveal_cutoff = deadline - max(0.6, hold_delay + 0.35)
        for frame in reveal[1:]:
            if time.monotonic() >= reveal_cutoff:
                break
            if reveal_delay > 0:
                await asyncio.sleep(min(reveal_delay, max(0.0, reveal_cutoff - time.monotonic())))
            e_ok, _ = await _bot_api_post(
                "editMessageText",
                {
                    "chat_id": int(chat_id),
                    "message_id": msg_id,
                    "text": f"<b>{html.escape(frame)}▌</b>",
                    "parse_mode": "HTML",
                },
            )
            if not e_ok:
                break

        await _bot_api_post(
            "editMessageText",
            {
                "chat_id": int(chat_id),
                "message_id": msg_id,
                "text": f"<b>{html.escape(reveal[-1])}</b>",
                "parse_mode": "HTML",
            },
        )

        rem_hold = min(hold_delay, max(0.0, deadline - time.monotonic() - 0.35))
        if rem_hold > 0:
            await asyncio.sleep(rem_hold)

        # Erase briskly so reveal + hold + erase finishes cleanly around max_duration (3s)
        erase_frames = erase[::2] if len(erase) > 6 else erase
        if erase and (not erase_frames or erase_frames[-1] != erase[-1]):
            erase_frames = list(erase_frames) + [erase[-1]]
        delete_margin = 0.12
        for frame in erase_frames:
            if time.monotonic() >= deadline - delete_margin:
                break
            e_ok, _ = await _bot_api_post(
                "editMessageText",
                {
                    "chat_id": int(chat_id),
                    "message_id": msg_id,
                    "text": f"<b>{html.escape(frame)}▌</b>",
                    "parse_mode": "HTML",
                },
            )
            if not e_ok:
                break
            if erase_delay > 0 and time.monotonic() < deadline - delete_margin:
                await asyncio.sleep(min(erase_delay, max(0.0, deadline - delete_margin - time.monotonic())))
        return True
    except Exception as exc:
        LOGGER.debug("Welcome animation ended early: %s", exc)
        return False
    finally:
        await _bot_api_post(
            "deleteMessage",
            {"chat_id": int(chat_id), "message_id": msg_id},
        )


async def send_rich_panel(
    chat_id: int,
    *,
    title: Optional[str] = None,
    body_html: str = "",
    buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    action_buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    control_buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    table_headers: Optional[Sequence[str]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    quote_body: bool = False,
    heading_level: int = 1,
    hero_video_file_id: str = "",
    hero_video_kind: str = "video",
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
    Send a Rich HTML dashboard or clean Photo + RGB styled-button card.

    - Photo cards (`photo_url` / `photo_bytes`) go directly to Bot API `sendPhoto` so the
      hero image is ALWAYS crisp on top with clean caption + RGB inline buttons.
    - Text panels try Bot API 10.1+ `sendRichMessage` (`rich_message.html` with native
      `<table bordered striped>` and split `<tg-button-row>` groups), then seamlessly fall
      back to Bot API `sendMessage` HTML + RGB `inline_keyboard`.
    """
    global _RICH_SUPPORTED, _STYLE_SUPPORTED

    act_rows = serialize_button_rows(action_buttons)
    ctl_rows = serialize_button_rows(control_buttons)
    btn_rows = (act_rows + ctl_rows) if (act_rows or ctl_rows) else serialize_button_rows(buttons)
    html_text = _build_html_text(
        title,
        body_html,
        table_headers=table_headers,
        table_rows=table_rows,
        quote_html=quote_html,
        quote_body=quote_body,
        expandable=expandable,
    )

    if typing_effect and int(chat_id) > 0:
        preview = f"{_strip_html(title)}\n{_strip_html(body_html)[:160]}" if title else _strip_html(body_html)[:160]
        await stream_typing_draft(int(chat_id), preview, is_dm_only=True)

    # 1. Photo Cards: prioritize Bot API sendPhoto so image + clean caption + RGB buttons always render!
    if photo_bytes:
        reply_markup = {"inline_keyboard": btn_rows} if btn_rows else None
        form_data: Dict[str, Any] = {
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
        err_desc = str(data.get("description") or data)
        LOGGER.warning("sendPhoto multipart failed (chat=%s): %s", chat_id, err_desc)
        if _is_permanent_peer_error(err_desc):
            return {"ok": False, "error": err_desc}
        if reply_markup and "style" in err_desc.lower():
            form_data["reply_markup"] = json.dumps({"inline_keyboard": _strip_button_styles(btn_rows)})
            ok, data = await _bot_api_post_multipart(
                "sendPhoto",
                form_data,
                {"photo": (photo_name, photo_bytes, "image/png")},
            )
            if ok:
                return {"ok": True, "mode": "photo_html_plain_btn", "result": data.get("result")}
            err_desc2 = str(data.get("description") or data)
            if _is_permanent_peer_error(err_desc2):
                return {"ok": False, "error": err_desc2}

    elif photo_url and str(photo_url).startswith(("http://", "https://")):
        reply_markup = {"inline_keyboard": btn_rows} if btn_rows else None
        payload: Dict[str, Any] = {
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
        err_desc = str(data.get("description") or data)
        LOGGER.warning("sendPhoto URL failed (%s): %s", photo_url[:60], err_desc)
        if "parse entities" in err_desc.lower():
            payload_plain = {k: v for k, v in payload.items() if k != "parse_mode"}
            payload_plain["caption"] = _strip_html(html_text)[:1024]
            ok, data = await _bot_api_post("sendPhoto", payload_plain)
            if ok:
                return {"ok": True, "mode": "photo_plain", "result": data.get("result")}
        if reply_markup and "style" in err_desc.lower():
            payload["reply_markup"] = {"inline_keyboard": _strip_button_styles(btn_rows)}
            ok, data = await _bot_api_post("sendPhoto", payload)
            if ok:
                return {"ok": True, "mode": "photo_html_plain_btn", "result": data.get("result")}

    # 2. Text Rich Panels: Bot API 10.1+ Rich HTML with optional hero video, native tables & embedded <tg-button-row>
    if not photo_bytes and not photo_url and _RICH_SUPPORTED is not False:
        rich_html = _build_rich_html(
            title,
            body_html,
            btn_rows,
            action_rows=act_rows or None,
            control_rows=ctl_rows or None,
            table_headers=table_headers,
            table_rows=table_rows,
            quote_html=quote_html,
            hero_video_file_id=hero_video_file_id,
            hero_video_kind=hero_video_kind,
            heading_level=heading_level,
            embed_buttons=True,
        )
        rich_msg_obj: Dict[str, Any] = {"html": rich_html}
        if hero_video_file_id:
            v_kind = "animation" if hero_video_kind == "animation" else "video"
            rich_msg_obj["media"] = [{"id": "dash_hero_video", "type": v_kind, v_kind: hero_video_file_id}]
        rich_payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "rich_message": rich_msg_obj,
        }
        if reply_to_message_id:
            rich_payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        ok, data = await _bot_api_post("sendRichMessage", rich_payload)
        if ok:
            _RICH_SUPPORTED = True
            return {"ok": True, "mode": "rich_html", "result": data.get("result")}
        err_desc = str(data.get("description") or data)
        err_low = err_desc.lower()
        LOGGER.warning("sendRichMessage (rich_html) rejected (chat=%s): %s", chat_id, err_desc)
        if _is_permanent_peer_error(err_low):
            return {"ok": False, "error": err_desc}
        if hero_video_file_id and "method not found" not in err_low:
            # Retry Rich HTML without inline video tag; send video right above if rejected
            rich_no_vid = _build_rich_html(
                title,
                body_html,
                btn_rows,
                action_rows=act_rows or None,
                control_rows=ctl_rows or None,
                table_headers=table_headers,
                table_rows=table_rows,
                quote_html=quote_html,
                heading_level=heading_level,
                embed_buttons=True,
            )
            ok2, data2 = await _bot_api_post(
                "sendRichMessage",
                {"chat_id": int(chat_id), "rich_message": {"html": rich_no_vid}},
            )
            if ok2:
                _RICH_SUPPORTED = True
                return {"ok": True, "mode": "rich_html_no_video", "result": data2.get("result")}
            err2 = str(data2.get("description") or data2)
            if _is_permanent_peer_error(err2):
                return {"ok": False, "error": err2}
        if "method not found" in err_low:
            _RICH_SUPPORTED = False

    # 2b. Video/GIF caption fallback if hero_video_file_id is set and Rich HTML wasn't used
    if hero_video_file_id and not photo_bytes and not photo_url and len(html_text) <= 1024:
        is_anim = hero_video_kind == "animation"
        v_method = "sendAnimation" if is_anim else "sendVideo"
        v_key = "animation" if is_anim else "video"
        v_payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            v_key: str(hero_video_file_id),
            "caption": html_text[:1024],
            "parse_mode": "HTML",
        }
        if not is_anim:
            v_payload["supports_streaming"] = True
        if btn_rows:
            v_payload["reply_markup"] = {
                "inline_keyboard": _strip_button_styles(btn_rows) if _STYLE_SUPPORTED is False else btn_rows
            }
        v_ok, v_data = await _bot_api_post(v_method, v_payload)
        if v_ok:
            return {"ok": True, "mode": "video_html", "result": v_data.get("result")}

    # 3. Standard Bot API sendMessage with HTML + native RGB styled InlineKeyboardMarkup
    reply_markup = (
        {"inline_keyboard": _strip_button_styles(btn_rows) if _STYLE_SUPPORTED is False else btn_rows}
        if btn_rows
        else None
    )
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
        if btn_rows and _STYLE_SUPPORTED is None:
            _STYLE_SUPPORTED = True
        return {"ok": True, "mode": "html", "result": data.get("result")}

    err_desc = str(data.get("description") or data)
    err_low = err_desc.lower()
    if _is_permanent_peer_error(err_low):
        return {"ok": False, "error": err_desc}
    if btn_rows and ("style" in err_low or "button" in err_low):
        _STYLE_SUPPORTED = False
        text_payload["reply_markup"] = {"inline_keyboard": _strip_button_styles(btn_rows)}
        ok, data = await _bot_api_post("sendMessage", text_payload)
        if ok:
            return {"ok": True, "mode": "html_plain_btn", "result": data.get("result")}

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
    action_buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    control_buttons: Optional[Sequence[Sequence[Union[Dict[str, Any], InlineKeyboardButton]]]] = None,
    table_headers: Optional[Sequence[str]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    quote_body: bool = False,
    heading_level: int = 1,
    expandable: bool = False,
    disable_web_page_preview: bool = True,
) -> Dict[str, Any]:
    """Edit an existing Rich HTML panel in-place (with HTML + RGB keyboard fallback)."""
    global _RICH_SUPPORTED

    act_rows = serialize_button_rows(action_buttons)
    ctl_rows = serialize_button_rows(control_buttons)
    btn_rows = (act_rows + ctl_rows) if (act_rows or ctl_rows) else serialize_button_rows(buttons)
    html_text = _build_html_text(
        title,
        body_html,
        table_headers=table_headers,
        table_rows=table_rows,
        quote_html=quote_html,
        quote_body=quote_body,
        expandable=expandable,
    )

    # 1. Try Bot API 10.1+ editMessageText with rich_message.html
    if _RICH_SUPPORTED is not False:
        rich_html = _build_rich_html(
            title,
            body_html,
            btn_rows,
            action_rows=act_rows or None,
            control_rows=ctl_rows or None,
            table_headers=table_headers,
            table_rows=table_rows,
            quote_html=quote_html,
            heading_level=heading_level,
            embed_buttons=True,
        )
        ok, data = await _bot_api_post(
            "editMessageText",
            {
                "chat_id": int(chat_id),
                "message_id": int(message_id),
                "rich_message": {"html": rich_html},
            },
        )
        if ok or ("not modified" in str(data.get("description") or "").lower()):
            return {"ok": True, "mode": "rich_html", "result": data.get("result")}

    # 2. Fallback: editMessageText with HTML + RGB styled InlineKeyboardMarkup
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
