import asyncio
import functools
import html
import inspect
import logging
import re
import weakref
from typing import Any, Optional

import httpx
from pyrogram import Client
from pyrogram.types import CallbackQuery, InlineKeyboardButton

import config

LOGGER = logging.getLogger(__name__)

_SUPPORTS_STYLE = "style" in inspect.signature(InlineKeyboardButton.__init__).parameters
_VALID_STYLES = ("primary", "success", "danger")
_HOOKED = False
_BOT_HTTP_CLIENT: Optional[httpx.AsyncClient] = None
_STYLE_REGISTRY: dict[int, str] = {}


def _remember_button_style(btn: Any, style: str) -> None:
    try:
        setattr(btn, "_ondine_style", style)
        return
    except Exception:
        pass
    bid = id(btn)
    _STYLE_REGISTRY[bid] = style
    try:
        weakref.finalize(btn, _STYLE_REGISTRY.pop, bid, None)
    except TypeError:
        # Keep registry bounded if object cannot be weak-referenced
        if len(_STYLE_REGISTRY) > 4096:
            _STYLE_REGISTRY.clear()


def _lookup_button_style(btn: Any) -> Optional[str]:
    direct = getattr(btn, "_ondine_style", None) or getattr(btn, "_lakshman_style", None)
    if direct in _VALID_STYLES:
        return direct
    reg = _STYLE_REGISTRY.get(id(btn))
    if reg in _VALID_STYLES:
        return reg
    native = getattr(btn, "style", None)
    if native in _VALID_STYLES:
        return native
    return None


def styled_button(
    text: str,
    style: str | None = "primary",
    **kwargs,
) -> InlineKeyboardButton:
    """Build an InlineKeyboardButton with Telegram's 3-color style."""
    clean_style = style if style in _VALID_STYLES else None
    if _SUPPORTS_STYLE and clean_style:
        kwargs["style"] = clean_style
    btn = InlineKeyboardButton(text=text, **kwargs)
    if clean_style:
        _remember_button_style(btn, clean_style)
    return btn


def _serialize_button(btn: Any) -> tuple[dict[str, Any], bool]:
    if isinstance(btn, dict):
        d = dict(btn)
        has_style = d.get("style") in _VALID_STYLES
        return d, has_style

    d: dict[str, Any] = {"text": str(getattr(btn, "text", "") or "")}
    style = _lookup_button_style(btn)
    has_style = style in _VALID_STYLES
    if has_style:
        d["style"] = style

    for attr in (
        "url",
        "callback_data",
        "switch_inline_query",
        "switch_inline_query_current_chat",
    ):
        val = getattr(btn, attr, None)
        if val is not None:
            d[attr] = val

    emoji_id = getattr(btn, "_lakshman_icon_emoji_id", None) or getattr(btn, "icon_custom_emoji_id", None)
    if emoji_id and getattr(config, "RICH_CUSTOM_EMOJIS", False):
        d["icon_custom_emoji_id"] = str(emoji_id)

    return d, has_style


def markup_to_bot_api_dict(reply_markup: Any) -> tuple[dict[str, Any] | None, bool]:
    """Convert InlineKeyboardMarkup to Bot API 9.4 JSON dict preserving button `style`."""
    if not reply_markup:
        return None, False

    rows = getattr(reply_markup, "inline_keyboard", None)
    if rows is None and isinstance(reply_markup, dict):
        rows = reply_markup.get("inline_keyboard")
    if not rows:
        return None, False

    out_rows = []
    any_styled = False
    for row in rows:
        out_row = []
        for btn in row:
            serialized, styled = _serialize_button(btn)
            if styled:
                any_styled = True
            out_row.append(serialized)
        out_rows.append(out_row)

    return {"inline_keyboard": out_rows}, any_styled


async def _get_bot_http_client() -> httpx.AsyncClient:
    global _BOT_HTTP_CLIENT
    if _BOT_HTTP_CLIENT is None or _BOT_HTTP_CLIENT.is_closed:
        _BOT_HTTP_CLIENT = httpx.AsyncClient(
            timeout=httpx.Timeout(8.0, connect=4.0),
            follow_redirects=True,
        )
    return _BOT_HTTP_CLIENT


async def _apply_styled_markup_http(chat_id: int | str, message_id: int, markup_dict: dict[str, Any]) -> bool:
    token = (getattr(config, "BOT_TOKEN", "") or "").strip()
    if not token or not chat_id or not message_id:
        return False
    try:
        client = await _get_bot_http_client()
        resp = await client.post(
            f"https://api.telegram.org/bot{token}/editMessageReplyMarkup",
            json={
                "chat_id": chat_id,
                "message_id": int(message_id),
                "reply_markup": markup_dict,
            },
        )
        if resp.status_code == 200:
            data = resp.json()
            return bool(data.get("ok"))
        # Ignore harmless "message is not modified"
        if resp.status_code == 400 and "not modified" in resp.text.lower():
            return True
        LOGGER.debug("Bot API styled markup edit (%s): %s", resp.status_code, resp.text[:160])
    except Exception as exc:
        LOGGER.debug("Bot API styled markup edit skipped: %s", exc)
    return False


_HREF_UNQUOTED_RE = re.compile(r'<a\s+href=([^"\'>\s]+)>', re.IGNORECASE)


def _normalize_html_links(text: str) -> str:
    return _HREF_UNQUOTED_RE.sub(r'<a href="\1">', text)


def install_styled_button_hooks() -> None:
    """
    Ensure Telegram Bot API `style` ('primary', 'success', 'danger') renders
    colored inline buttons even when running older pyrofork builds whose MTProto
    layer predates keyboardButtonStyle.
    """
    global _HOOKED
    if _HOOKED or _SUPPORTS_STYLE:
        _HOOKED = True
        return
    _HOOKED = True

    def _wrap_client_send(orig_fn):
        @functools.wraps(orig_fn)
        async def wrapper(self, *args, **kwargs):
            rm = kwargs.get("reply_markup")
            markup_dict, has_styled = markup_to_bot_api_dict(rm)
            result = await orig_fn(self, *args, **kwargs)
            if has_styled and markup_dict and result is not None:
                cid = getattr(getattr(result, "chat", None), "id", None)
                mid = getattr(result, "id", None) or getattr(result, "message_id", None)
                if cid and mid:
                    await _apply_styled_markup_http(cid, mid, markup_dict)
            return result

        return wrapper

    def _wrap_client_edit_markup(orig_fn):
        @functools.wraps(orig_fn)
        async def wrapper(self, chat_id, message_id, *args, **kwargs):
            rm = kwargs.get("reply_markup")
            if rm is None and args:
                rm = args[0]
            markup_dict, has_styled = markup_to_bot_api_dict(rm)
            if has_styled and markup_dict:
                ok = await _apply_styled_markup_http(chat_id, message_id, markup_dict)
                if ok:
                    return True
            return await orig_fn(self, chat_id, message_id, *args, **kwargs)

        return wrapper

    def _wrap_msg_send(orig_fn):
        @functools.wraps(orig_fn)
        async def wrapper(self, *args, **kwargs):
            rm = kwargs.get("reply_markup")
            markup_dict, has_styled = markup_to_bot_api_dict(rm)
            result = await orig_fn(self, *args, **kwargs)
            if has_styled and markup_dict:
                target = result if hasattr(result, "chat") else self
                cid = getattr(getattr(target, "chat", None), "id", None)
                mid = getattr(target, "id", None) or getattr(target, "message_id", None)
                if cid and mid:
                    await _apply_styled_markup_http(cid, mid, markup_dict)
            return result

        return wrapper

    def _wrap_msg_edit_markup(orig_fn):
        @functools.wraps(orig_fn)
        async def wrapper(self, *args, **kwargs):
            rm = kwargs.get("reply_markup")
            if rm is None and args:
                rm = args[0]
            markup_dict, has_styled = markup_to_bot_api_dict(rm)
            if has_styled and markup_dict:
                cid = getattr(getattr(self, "chat", None), "id", None)
                mid = getattr(self, "id", None) or getattr(self, "message_id", None)
                if cid and mid and await _apply_styled_markup_http(cid, mid, markup_dict):
                    return self
            return await orig_fn(self, *args, **kwargs)

        return wrapper

    def _wrap_cb_edit(orig_fn):
        @functools.wraps(orig_fn)
        async def wrapper(self, *args, **kwargs):
            rm = kwargs.get("reply_markup")
            if rm is None and len(args) == 1 and hasattr(args[0], "inline_keyboard"):
                rm = args[0]
            markup_dict, has_styled = markup_to_bot_api_dict(rm)
            msg = getattr(self, "message", None)
            if orig_fn.__name__ == "edit_message_reply_markup" and has_styled and markup_dict and msg:
                cid = getattr(getattr(msg, "chat", None), "id", None)
                mid = getattr(msg, "id", None) or getattr(msg, "message_id", None)
                if cid and mid and await _apply_styled_markup_http(cid, mid, markup_dict):
                    return msg
            result = await orig_fn(self, *args, **kwargs)
            if has_styled and markup_dict and msg:
                cid = getattr(getattr(msg, "chat", None), "id", None)
                mid = getattr(msg, "id", None) or getattr(msg, "message_id", None)
                if cid and mid:
                    await _apply_styled_markup_http(cid, mid, markup_dict)
            return result

        return wrapper

    for name in (
        "send_message",
        "send_photo",
        "send_video",
        "send_audio",
        "send_document",
        "edit_message_text",
        "edit_message_caption",
        "edit_message_media",
    ):
        if hasattr(Client, name):
            setattr(Client, name, _wrap_client_send(getattr(Client, name)))

    if hasattr(Client, "edit_message_reply_markup"):
        Client.edit_message_reply_markup = _wrap_client_edit_markup(Client.edit_message_reply_markup)


_ALERT_BREAK_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_ALERT_BLOCK_END_RE = re.compile(r"</(?:blockquote|p|div)>", re.IGNORECASE)
_ALERT_TAG_RE = re.compile(r"<[^>]+>")
_ALERT_MULTI_NL_RE = re.compile(r"\n{3,}")
_ALERT_HTML_HOOKED = False
_TELEGRAM_ALERT_MAX_LEN = 200


def strip_callback_alert_html(text: str) -> str:
    """Convert HTML-formatted text into clean plain text for Telegram alert popups."""
    if not isinstance(text, str) or not text:
        return text
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _ALERT_BREAK_RE.sub("\n", cleaned)
    cleaned = _ALERT_BLOCK_END_RE.sub("\n", cleaned)
    cleaned = _ALERT_TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    cleaned = _ALERT_MULTI_NL_RE.sub("\n\n", cleaned).strip()
    if len(cleaned) > _TELEGRAM_ALERT_MAX_LEN:
        cleaned = cleaned[: _TELEGRAM_ALERT_MAX_LEN - 1].rstrip() + "…"
    return cleaned


def install_callback_alert_html_hook() -> None:
    """Strip HTML tags from CallbackQuery.answer popups bot-wide without touching chat messages."""
    global _ALERT_HTML_HOOKED
    if _ALERT_HTML_HOOKED:
        return
    _ALERT_HTML_HOOKED = True

    orig_cb_answer = getattr(CallbackQuery, "answer", None)
    if orig_cb_answer is not None and not getattr(orig_cb_answer, "_lakshman_alert_html_patched", False):
        @functools.wraps(orig_cb_answer)
        async def _patched_cb_answer(self, *args, **kwargs):
            if args and isinstance(args[0], str):
                args = (strip_callback_alert_html(args[0]),) + args[1:]
            elif isinstance(kwargs.get("text"), str):
                kwargs["text"] = strip_callback_alert_html(kwargs["text"])
            return await orig_cb_answer(self, *args, **kwargs)

        _patched_cb_answer._lakshman_alert_html_patched = True  # type: ignore[attr-defined]
        CallbackQuery.answer = _patched_cb_answer

    orig_client_answer = getattr(Client, "answer_callback_query", None)
    if orig_client_answer is not None and not getattr(orig_client_answer, "_lakshman_alert_html_patched", False):
        @functools.wraps(orig_client_answer)
        async def _patched_client_answer(self, *args, **kwargs):
            if len(args) >= 2 and isinstance(args[1], str):
                args = args[:1] + (strip_callback_alert_html(args[1]),) + args[2:]
            elif isinstance(kwargs.get("text"), str):
                kwargs["text"] = strip_callback_alert_html(kwargs["text"])
            return await orig_client_answer(self, *args, **kwargs)

        _patched_client_answer._lakshman_alert_html_patched = True  # type: ignore[attr-defined]
        Client.answer_callback_query = _patched_client_answer

