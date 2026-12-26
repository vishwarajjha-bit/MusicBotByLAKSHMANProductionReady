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
_RICH_PREFERRED_VARIANT: Dict[str, str] = {}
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


def is_rich_supported() -> bool:
    """Return True unless the Bot API server explicitly rejected sendRichMessage."""
    return _RICH_SUPPORTED is not False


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
            timeout=httpx.Timeout(25.0, connect=8.0),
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


def _rich_button_to_html(btn: Dict[str, Any], *, attr_mode: str = "v1") -> str:
    """Render a single button as Bot API 10.1–10.3 `<tg-button>` tag."""
    label_raw = str(btn.get("text") or "")
    icon_id = btn.get("icon_custom_emoji_id")
    if icon_id and getattr(config, "RICH_CUSTOM_EMOJIS", False):
        label_html = f'<tg-emoji emoji-id="{html.escape(str(icon_id))}">✨</tg-emoji> {html.escape(label_raw)}'
    else:
        label_html = html.escape(label_raw)

    style = str(btn.get("style") or "")
    style_attr = f' style="{html.escape(style)}"' if style in _VALID_STYLES else ""

    if btn.get("url"):
        u = html.escape(str(btn["url"]), quote=True)
        if attr_mode == "v2":
            return f'<tg-button{style_attr} url="{u}">{label_html}</tg-button>'
        return f'<tg-button type="url"{style_attr} url="{u}">{label_html}</tg-button>'
    cb_data = html.escape(str(btn.get("callback_data", "")), quote=True)
    if attr_mode == "v2":
        return f'<tg-button{style_attr} callback_data="{cb_data}">{label_html}</tg-button>'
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
    """Render sleek key-value HTML lines (no ugly <pre> copy box or ASCII dashes)."""
    lines: List[str] = []
    for k_html, v_html in rows:
        k_norm = _escape_stray_html_chars(_normalize_bot_api_html(k_html).strip())
        v_norm = _escape_stray_html_chars(_normalize_bot_api_html(v_html).strip())
        lines.append(f"<b>{k_norm}</b> · {v_norm}")
    return "\n".join(lines)


def _table_to_clean_rich_html(rows: Sequence[Tuple[str, str]]) -> str:
    """Render sleek open-canvas Rich UI key-value lines (no <pre>, no <blockquote>, no <table>)."""
    lines: List[str] = []
    for k_html, v_html in rows:
        k_norm = _escape_stray_html_chars(_normalize_bot_api_html(k_html).strip())
        v_norm = _escape_stray_html_chars(_normalize_bot_api_html(v_html).strip())
        lines.append(f"<b>{k_norm}</b> · {v_norm}")
    return f"<p>{'<br>'.join(lines)}</p>" if lines else ""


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
    use_table: bool = True,
    include_hr: bool = True,
) -> str:
    """Build genuine Telegram Bot API 10.1+ Rich HTML payload (supports hero video, native tables, clean cards & split action/control groups)."""
    parts: List[str] = []
    if title:
        lvl = max(1, min(6, int(heading_level)))
        safe_title = _escape_stray_html_chars(_normalize_bot_api_html(title).strip())
        parts.append(f"<h{lvl}>{safe_title}</h{lvl}>")
    if hero_video_file_id:
        scheme = "animation" if hero_video_kind == "animation" else "video"
        parts.append(f'<video src="tg://{scheme}?id=dash_hero_video"></video>')
    clean_body = _escape_stray_html_chars(_normalize_bot_api_html(str(body_html or "").strip()))
    if clean_body:
        parts.append(f"<p>{clean_body.replace(chr(10), '<br>')}</p>")
    if table_rows:
        if include_hr:
            parts.append("<hr>")
        if use_table:
            norm_headers = [_escape_stray_html_chars(_normalize_bot_api_html(h).strip()) for h in (table_headers or ())]
            norm_rows = [
                (
                    _escape_stray_html_chars(_normalize_bot_api_html(k).strip()),
                    _escape_stray_html_chars(_normalize_bot_api_html(v).strip()),
                )
                for k, v in table_rows
            ]
            parts.append(_table_to_rich_html(norm_headers, norm_rows))
        else:
            parts.append(_table_to_clean_rich_html(table_rows))

    def _emit_button_rows(rows: List[List[Dict[str, Any]]]) -> None:
        for row in rows:
            if row:
                inner = "".join(_rich_button_to_html(b) for b in row)
                parts.append(f'<tg-button-row align="{html.escape(align)}">{inner}</tg-button-row>')

    if embed_buttons and action_rows:
        _emit_button_rows(action_rows)
    if quote_html:
        safe_quote = _escape_stray_html_chars(_normalize_bot_api_html(quote_html).strip())
        parts.append(f"<blockquote>{safe_quote.replace(chr(10), '<br>')}</blockquote>")
    if embed_buttons:
        tail_rows = control_rows if (action_rows or control_rows) else button_rows
        if tail_rows:
            if include_hr and (action_rows or quote_html or (use_table and table_rows)):
                parts.append("<hr>")
            _emit_button_rows(tail_rows)
    return "\n".join(p for p in parts if p)


def _build_proven_rich_html(
    title: Optional[str],
    body_html: str,
    button_rows: Optional[List[List[Dict[str, Any]]]] = None,
    *,
    action_rows: Optional[List[List[Dict[str, Any]]]] = None,
    control_rows: Optional[List[List[Dict[str, Any]]]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    align: str = "center",
    attr_mode: str = "v1",
) -> str:
    """Build Rich HTML using strictly the Music-Card-proven subset of tags:
    <b>, <i>, <code>, <a>, <br>, <blockquote>, <tg-button-row>, <tg-button>.
    No <h1>-<h6>, no <p>, no <hr>, no <table> — maximum Bot API 10.1–10.4 compatibility!
    """
    parts: List[str] = []
    if title:
        safe_title = _escape_stray_html_chars(_normalize_bot_api_html(title).strip())
        # Avoid double <b> if caller already wrapped in <b>
        parts.append(safe_title if safe_title.startswith("<b>") else f"<b>{safe_title}</b>")
    clean_body = _escape_stray_html_chars(_normalize_bot_api_html(str(body_html or "").strip()))
    if clean_body:
        parts.append(clean_body.replace("\n", "<br>"))
    if table_rows:
        kv_lines: List[str] = []
        for k_html, v_html in table_rows:
            k_norm = _escape_stray_html_chars(_normalize_bot_api_html(k_html).strip())
            v_norm = _escape_stray_html_chars(_normalize_bot_api_html(v_html).strip())
            kv_lines.append(f"<b>{k_norm}</b> · {v_norm}")
        parts.append("<br>".join(kv_lines))

    def _emit_button_rows(rows: List[List[Dict[str, Any]]]) -> None:
        for row in rows:
            if row:
                inner = "".join(_rich_button_to_html(b, attr_mode=attr_mode) for b in row)
                parts.append(f'<tg-button-row align="{html.escape(align)}">{inner}</tg-button-row>')

    if action_rows:
        _emit_button_rows(action_rows)
    if quote_html:
        safe_quote = _escape_stray_html_chars(_normalize_bot_api_html(quote_html).strip())
        parts.append(f"<blockquote>{safe_quote.replace(chr(10), '<br>')}</blockquote>")
    tail_rows = control_rows if (action_rows or control_rows) else button_rows
    if tail_rows:
        _emit_button_rows(tail_rows)
    return "\n".join(p for p in parts if p)


_INLINE_TOKEN_RE = re.compile(
    r"(</?(?:b|strong|i|em|code|a|br)\b[^>]*>)",
    re.IGNORECASE,
)
_HREF_EXTRACT_RE = re.compile(r'href\s*=\s*["\']?([^"\'\s>]+)["\']?', re.IGNORECASE)


def _html_to_rich_text_nodes(raw_html: str) -> Union[str, List[Dict[str, Any]]]:
    """Convert simple inline HTML into Bot API 10.1+ RichText nodes (plain/bold/italic/code/url)."""
    src = _normalize_bot_api_html(str(raw_html or ""))
    tokens = _INLINE_TOKEN_RE.split(src)
    nodes: List[Dict[str, Any]] = []
    bold = False
    italic = False
    code = False
    href: Optional[str] = None

    for tok in tokens:
        if not tok:
            continue
        low = tok.lower()
        if low.startswith("<br"):
            nodes.append({"type": "plain", "text": "\n"})
        elif low in ("<b>", "<strong>"):
            bold = True
        elif low in ("</b>", "</strong>"):
            bold = False
        elif low in ("<i>", "<em>"):
            italic = True
        elif low in ("</i>", "</em>"):
            italic = False
        elif low == "<code>":
            code = True
        elif low == "</code>":
            code = False
        elif low.startswith("<a "):
            m = _HREF_EXTRACT_RE.search(tok)
            href = html.unescape(m.group(1)) if m else None
        elif low == "</a>":
            href = None
        else:
            txt = html.unescape(tok)
            if not txt:
                continue
            if href:
                nodes.append({"type": "url", "text": txt, "url": href})
            elif code:
                nodes.append({"type": "code", "text": txt})
            elif bold:
                nodes.append({"type": "bold", "text": txt})
            elif italic:
                nodes.append({"type": "italic", "text": txt})
            else:
                nodes.append({"type": "plain", "text": txt})

    if not nodes:
        return ""
    if len(nodes) == 1 and nodes[0]["type"] == "plain":
        return nodes[0]["text"]
    return nodes


def _build_rich_blocks(
    title: Optional[str],
    body_html: str,
    button_rows: Optional[List[List[Dict[str, Any]]]] = None,
    *,
    action_rows: Optional[List[List[Dict[str, Any]]]] = None,
    control_rows: Optional[List[List[Dict[str, Any]]]] = None,
    table_rows: Optional[Sequence[Tuple[str, str]]] = None,
    quote_html: Optional[str] = None,
    heading_level: int = 2,
    align: str = "center",
) -> List[Dict[str, Any]]:
    """Build native Bot API 10.1–10.3 `InputRichMessage.blocks` JSON (zero HTML parser risk)."""
    blocks: List[Dict[str, Any]] = []
    if title:
        blocks.append(
            {
                "type": "heading",
                "size": max(1, min(6, int(heading_level))),
                "text": _strip_html(title),
            }
        )
    if body_html and body_html.strip():
        blocks.append({"type": "paragraph", "text": _html_to_rich_text_nodes(body_html)})
    if table_rows:
        for k_html, v_html in table_rows:
            row_nodes: List[Dict[str, Any]] = []
            k_txt = _strip_html(k_html)
            if k_txt:
                row_nodes.append({"type": "bold", "text": k_txt})
                row_nodes.append({"type": "plain", "text": " · "})
            v_nodes = _html_to_rich_text_nodes(v_html)
            if isinstance(v_nodes, str):
                if v_nodes:
                    row_nodes.append({"type": "plain", "text": v_nodes})
            else:
                row_nodes.extend(v_nodes)
            if row_nodes:
                blocks.append({"type": "paragraph", "text": row_nodes})

    def _emit_btn_blocks(rows: List[List[Dict[str, Any]]]) -> None:
        for row in rows:
            if not row:
                continue
            rich_btns: List[Dict[str, Any]] = []
            for b in row:
                rb: Dict[str, Any] = {"text": str(b.get("text") or "")}
                if b.get("url"):
                    rb["url"] = str(b["url"])
                elif b.get("callback_data") is not None:
                    rb["callback_data"] = str(b["callback_data"])
                style = str(b.get("style") or "")
                if style in _VALID_STYLES:
                    rb["style"] = style
                rich_btns.append(rb)
            if rich_btns:
                blocks.append({"type": "buttons", "align": align, "buttons": rich_btns})

    if action_rows:
        _emit_btn_blocks(action_rows)
    if quote_html and quote_html.strip():
        blocks.append({"type": "blockquote", "text": _html_to_rich_text_nodes(quote_html)})
    tail_rows = control_rows if (action_rows or control_rows) else button_rows
    if tail_rows:
        _emit_btn_blocks(tail_rows)
    return blocks


def _build_rich_variants(
    title: Optional[str],
    body_html: str,
    btn_rows: List[List[Dict[str, Any]]],
    *,
    act_rows: List[List[Dict[str, Any]]],
    ctl_rows: List[List[Dict[str, Any]]],
    table_headers: Optional[Sequence[str]],
    table_rows: Optional[Sequence[Tuple[str, str]]],
    quote_html: Optional[str],
    hero_video_file_id: str = "",
    hero_video_kind: str = "video",
    heading_level: int = 2,
    rich_layout: str = "table",
) -> List[Tuple[str, Dict[str, Any]]]:
    """Return ordered (variant_name, rich_message_dict) candidates for sendRichMessage / editMessageText."""
    variants: Dict[str, Dict[str, Any]] = {}

    if rich_layout != "clean":
        rich_msg_table: Dict[str, Any] = {
            "html": _build_rich_html(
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
                use_table=True,
                include_hr=True,
            )
        }
        if hero_video_file_id:
            v_kind = "animation" if hero_video_kind == "animation" else "video"
            rich_msg_table["media"] = [
                {"id": "dash_hero_video", "media": {"type": v_kind, "media": hero_video_file_id}}
            ]
        variants["html_table"] = rich_msg_table

    variants["html_proven_v1"] = {
        "html": _build_proven_rich_html(
            title,
            body_html,
            btn_rows,
            action_rows=act_rows or None,
            control_rows=ctl_rows or None,
            table_rows=table_rows,
            quote_html=quote_html,
            attr_mode="v1",
        )
    }
    variants["html_proven_v2"] = {
        "html": _build_proven_rich_html(
            title,
            body_html,
            btn_rows,
            action_rows=act_rows or None,
            control_rows=ctl_rows or None,
            table_rows=table_rows,
            quote_html=quote_html,
            attr_mode="v2",
        )
    }
    variants["blocks"] = {
        "blocks": _build_rich_blocks(
            title,
            body_html,
            btn_rows,
            action_rows=act_rows or None,
            control_rows=ctl_rows or None,
            table_rows=table_rows,
            quote_html=quote_html,
            heading_level=heading_level,
        )
    }

    preferred = _RICH_PREFERRED_VARIANT.get(rich_layout)
    ordered_keys = list(variants.keys())
    if preferred and preferred in variants:
        ordered_keys.remove(preferred)
        ordered_keys.insert(0, preferred)
    return [(k, variants[k]) for k in ordered_keys]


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
    rich_layout: str = "table",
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

    # 2. Text Rich Panels: Try all Bot API 10.1–10.4 Rich variants so RGB buttons stay INSIDE the bubble!
    if not photo_bytes and not photo_url and _RICH_SUPPORTED is not False:
        candidates = _build_rich_variants(
            title,
            body_html,
            btn_rows,
            act_rows=act_rows,
            ctl_rows=ctl_rows,
            table_headers=table_headers,
            table_rows=table_rows,
            quote_html=quote_html,
            hero_video_file_id=hero_video_file_id,
            hero_video_kind=hero_video_kind,
            heading_level=heading_level,
            rich_layout=rich_layout,
        )
        for v_name, rich_msg_obj in candidates:
            rich_payload: Dict[str, Any] = {
                "chat_id": int(chat_id),
                "rich_message": rich_msg_obj,
            }
            if reply_to_message_id:
                rich_payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
            ok, data = await _bot_api_post("sendRichMessage", rich_payload)
            if not ok:
                err_desc_try = str(data.get("description") or data)
                if any(tok in err_desc_try.lower() for tok in _TRANSIENT_ERR_MARKERS):
                    await asyncio.sleep(0.35)
                    ok, data = await _bot_api_post("sendRichMessage", rich_payload)
            if ok:
                _RICH_SUPPORTED = True
                if not hero_video_file_id:
                    _RICH_PREFERRED_VARIANT[rich_layout] = v_name
                return {"ok": True, "mode": f"rich_{v_name}", "result": data.get("result")}
            err_desc = str(data.get("description") or data)
            err_low = err_desc.lower()
            LOGGER.warning("sendRichMessage (%s) rejected (chat=%s): %s", v_name, chat_id, err_desc)
            if _is_permanent_peer_error(err_low):
                return {"ok": False, "error": err_desc}
            if "method not found" in err_low:
                _RICH_SUPPORTED = False
                break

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
    rich_layout: str = "table",
    disable_web_page_preview: bool = True,
) -> Dict[str, Any]:
    """Edit an existing Rich HTML panel in-place (with clean Rich retry + HTML fallback)."""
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

    # 1. Try all Bot API 10.1–10.4 editMessageText(rich_message=...) variants so buttons stay INSIDE the bubble!
    if _RICH_SUPPORTED is not False:
        candidates = _build_rich_variants(
            title,
            body_html,
            btn_rows,
            act_rows=act_rows,
            ctl_rows=ctl_rows,
            table_headers=table_headers,
            table_rows=table_rows,
            quote_html=quote_html,
            heading_level=heading_level,
            rich_layout=rich_layout,
        )
        for v_name, rich_msg_obj in candidates:
            ok, data = await _bot_api_post(
                "editMessageText",
                {
                    "chat_id": int(chat_id),
                    "message_id": int(message_id),
                    "rich_message": rich_msg_obj,
                },
            )
            if not ok:
                err_try = str(data.get("description") or "").lower()
                if any(tok in err_try for tok in _TRANSIENT_ERR_MARKERS):
                    await asyncio.sleep(0.35)
                    ok, data = await _bot_api_post(
                        "editMessageText",
                        {
                            "chat_id": int(chat_id),
                            "message_id": int(message_id),
                            "rich_message": rich_msg_obj,
                        },
                    )
            err_desc = str(data.get("description") or "")
            err_low = err_desc.lower()
            if ok or ("not modified" in err_low):
                _RICH_PREFERRED_VARIANT[rich_layout] = v_name
                return {"ok": True, "mode": f"rich_{v_name}", "result": data.get("result")}
            LOGGER.warning("editMessageText rich (%s) rejected (chat=%s msg=%s): %s", v_name, chat_id, message_id, err_desc)
            if "method not found" in err_low:
                _RICH_SUPPORTED = False
                break
            if "there is no text in the message to edit" in err_low or "message to edit not found" in err_low:
                break

    # 2. Only fall back to non-Rich editMessageText when Bot API does not support sendRichMessage
    edit_err_low = ""
    if _RICH_SUPPORTED is False:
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
        edit_err_low = str(data.get("description") or "").lower()

    # 3. Photo-caption fallback only when the target message is a photo (or Rich unsupported)
    if _RICH_SUPPORTED is False or "there is no text in the message to edit" in edit_err_low or "no text in the message" in str(data.get("description") or "").lower():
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


_TREE_PREFIX_RE = re.compile(r"^[├└│»•▸►›\-\s]+")
_SPLIT_COLON_OUTSIDE_TAG_RE = re.compile(r":(?![^<]*>)")
_OUTER_BLOCKQUOTE_RE = re.compile(r"^\s*<blockquote(?:\s+[^>]*)?>([\s\S]*?)</blockquote>\s*$", re.IGNORECASE)
_HTML_IMG_EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class _RichCaptionStr(str):
    """String subclass exposing `.html` so Pyrogram callers like callback.py can read HTML captions."""

    @property
    def html(self) -> str:
        return str(self)


class _RichChat:
    __slots__ = ("id",)

    def __init__(self, chat_id: int) -> None:
        self.id = int(chat_id)


def _strip_outer_blockquote(text: str) -> str:
    s = str(text or "").strip()
    while True:
        m = _OUTER_BLOCKQUOTE_RE.match(s)
        if not m:
            break
        s = m.group(1).strip()
    return s


def _split_music_card_kv(line: str) -> Optional[Tuple[str, str]]:
    """Split a music card HTML line like `├ <b>ᴛɪᴛʟᴇ :</b> <a href=\"...\">Song</a>` into (key_html, val_html)."""
    cleaned = _TREE_PREFIX_RE.sub("", line).strip()
    if not cleaned:
        return None
    # Match `<b>KEY :</b> VALUE` or `🎧 <b>KEY :</b> VALUE`
    m = re.match(r"^(.*?<b>[^<]*?)\s*:\s*(</b>)(.*)$", cleaned, re.IGNORECASE)
    if m:
        key_part = (m.group(1) + m.group(2)).strip()
        val_part = m.group(3).strip()
        if _strip_html(key_part) and val_part:
            return key_part, val_part
    # Generic split on first colon outside HTML tags
    parts = _SPLIT_COLON_OUTSIDE_TAG_RE.split(cleaned, maxsplit=1)
    if len(parts) == 2:
        key_part = parts[0].strip()
        val_part = parts[1].strip()
        if _strip_html(key_part) and val_part:
            return key_part, val_part
    return None


def parse_music_card_caption(caption_html: str) -> Dict[str, Any]:
    """Parse existing Now Playing / Queue HTML caption into heading + structured table rows."""
    raw = _strip_outer_blockquote(_normalize_bot_api_html(caption_html))
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    heading = "🎵 <b>𝗦𝗧𝗔𝗥𝗧𝗘𝗗 𝗦𝗧𝗥𝗘𝗔𝗠𝗜𝗡𝗚</b>"
    table_rows: List[Tuple[str, str]] = []
    extra_lines: List[str] = []

    for idx, ln in enumerate(lines):
        kv = _split_music_card_kv(ln)
        if idx == 0 and kv is None:
            heading = ln
            continue
        if kv is not None:
            k_html, v_html = kv
            k_plain = _strip_html(k_html).lower()
            if "🎧" not in k_html and ("listener" in k_plain or "ʟɪsᴛᴇɴᴇʀ" in k_plain):
                k_html = f"🎧 {k_html}"
            table_rows.append((k_html, v_html))
        else:
            extra_lines.append(ln)

    heading_plain = _strip_html(heading).lower()
    is_live = (
        any(tok in heading_plain for tok in ("live", "ʟɪᴠᴇ", "𝗟𝗜𝗩𝗘".lower(), "🔴"))
        or any(
            any(tok in _strip_html(v).lower() for tok in ("live stream", "ʟɪᴠᴇ sᴛʀᴇᴀᴍ"))
            for _, v in table_rows
        )
    )
    return {
        "heading": heading,
        "table_rows": table_rows,
        "extra_html": "<br>".join(extra_lines) if extra_lines else "",
        "is_live": is_live,
    }


def _extract_markup_rows(reply_markup: Any) -> List[List[Dict[str, Any]]]:
    """Extract Bot API JSON button rows from an InlineKeyboardMarkup or raw button list."""
    if not reply_markup:
        return []
    inline_kb = getattr(reply_markup, "inline_keyboard", None)
    if inline_kb is not None:
        return serialize_button_rows(inline_kb)
    if isinstance(reply_markup, (list, tuple)):
        return serialize_button_rows(reply_markup)
    return []


def _find_photo_file_id_recursive(obj: Any, depth: int = 0) -> str:
    """Recursively locate a reusable Telegram photo file_id in a Bot API Rich Message response."""
    if depth > 6:
        return ""
    if isinstance(obj, dict):
        if obj.get("file_id") and isinstance(obj["file_id"], str):
            val = obj["file_id"].strip()
            if val and not val.startswith(("http://", "https://", "attach://")):
                return val
        photos = obj.get("photo")
        if isinstance(photos, list) and photos:
            last = photos[-1]
            if isinstance(last, dict) and isinstance(last.get("file_id"), str) and last["file_id"].strip():
                return last["file_id"].strip()
        for key in ("rich_message", "media", "blocks", "items", "photo"):
            if key in obj:
                found = _find_photo_file_id_recursive(obj[key], depth + 1)
                if found:
                    return found
        for val in obj.values():
            if isinstance(val, (dict, list)):
                found = _find_photo_file_id_recursive(val, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_photo_file_id_recursive(item, depth + 1)
            if found:
                return found
    return ""


def _extract_photo_file_id_from_result(result: Any) -> str:
    """Best-effort extract of a reusable Telegram photo file_id from a sendRichMessage response."""
    if not isinstance(result, dict):
        return ""
    photos = result.get("photo")
    if isinstance(photos, list) and photos:
        last = photos[-1]
        if isinstance(last, dict) and last.get("file_id"):
            return str(last["file_id"])
    rm = result.get("rich_message")
    if isinstance(rm, dict):
        media = rm.get("media")
        if isinstance(media, list):
            for item in media:
                if isinstance(item, dict):
                    nested = item.get("media")
                    if isinstance(nested, dict):
                        if isinstance(nested.get("file_id"), str) and nested["file_id"].strip():
                            return nested["file_id"].strip()
                        if isinstance(nested.get("media"), str):
                            cand = nested["media"].strip()
                            if cand and not cand.startswith(("http://", "https://", "attach://")):
                                return cand
                    for key in ("file_id", "photo"):
                        val = item.get(key)
                        if isinstance(val, str) and val and not val.startswith(("http://", "https://", "attach://")):
                            return val
                        if isinstance(val, dict) and val.get("file_id"):
                            return str(val["file_id"])
    return _find_photo_file_id_recursive(result)


def _music_row_icon(key_html: str) -> str:
    """Assign sleek matching emoji icons for Rich Music Card detail lines."""
    if any(em in key_html for em in ("🎧", "✨", "⏱", "🥀", "🎵", "🔴", "📡")):
        return key_html
    plain = _strip_html(key_html).lower()
    if "title" in plain or "ᴛɪᴛʟᴇ" in plain or "stream" in plain or "sᴛʀᴇᴀᴍ" in plain:
        return f"✨ {key_html}"
    if "dur" in plain or "ᴅᴜʀ" in plain:
        return f"⏱ {key_html}"
    if "req" in plain or "ʀᴇǫ" in plain:
        return f"🥀 {key_html}"
    if "listener" in plain or "ʟɪsᴛᴇɴᴇʀ" in plain:
        return f"🎧 {key_html}"
    if "type" in plain or "ᴛʏᴘᴇ" in plain:
        return f"📡 {key_html}"
    return f"▸ {key_html}"


_GROUP_TITLE_CACHE: Dict[int, Tuple[str, float]] = {}
_GROUP_TITLE_TTL = 300.0
_VALID_HTML_TAG_RE = re.compile(
    r"(</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|blockquote|a|br|hr|p|h[1-6]|table|tr|th|td|tg-button|tg-button-row|tg-emoji|tg-time|img|video|tg-spoiler)\b[^>]*>)",
    re.IGNORECASE,
)
_STRAY_AMP_RE = re.compile(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);)")
_TRANSIENT_ERR_MARKERS = (
    "timeout",
    "timed out",
    "connection",
    "reset by peer",
    "too many requests",
    "429",
    "502",
    "503",
    "504",
    "internal server error",
    "bad gateway",
    "temporarily unavailable",
)


def _escape_stray_html_chars(text: str) -> str:
    """Escape unescaped &, <, > in text nodes while keeping valid Telegram HTML tags intact."""
    if not text:
        return ""
    parts = _VALID_HTML_TAG_RE.split(str(text))
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if seg:
            seg = _STRAY_AMP_RE.sub("&amp;", seg)
            seg = seg.replace("<", "&lt;").replace(">", "&gt;")
            parts[i] = seg
    return "".join(parts)


async def _get_cached_group_title(client: Any, chat_id: int) -> str:
    cid = int(chat_id)
    if cid >= 0:
        return ""
    now = time.monotonic()
    cached = _GROUP_TITLE_CACHE.get(cid)
    if cached and (now - cached[1]) < _GROUP_TITLE_TTL:
        return cached[0]
    if client is None:
        return ""
    try:
        chat = await asyncio.wait_for(client.get_chat(cid), timeout=3.0)
        title = str(getattr(chat, "title", "") or "").strip()
        if title:
            _GROUP_TITLE_CACHE[cid] = (title, now)
            return title
    except Exception:
        pass
    return cached[0] if cached else ""


_MUSIC_CARD_ATTR_MODE: Optional[str] = None
_RICH_ALLOWS_REPLY_MARKUP: Optional[bool] = None


def _ordered_music_attr_modes() -> List[str]:
    if _MUSIC_CARD_ATTR_MODE == "v2":
        return ["v2", "v1"]
    return ["v1", "v2"]


def _split_external_full_width_rows(
    button_rows: Sequence[Sequence[Dict[str, Any]]],
) -> Tuple[List[List[Dict[str, Any]]], List[List[Dict[str, Any]]]]:
    """Separate single-button `startgroup=true` URL rows so Telegram renders them edge-to-edge via `reply_markup`."""
    embedded: List[List[Dict[str, Any]]] = []
    external: List[List[Dict[str, Any]]] = []
    for row in button_rows or []:
        if not row:
            continue
        if (
            len(row) == 1
            and isinstance(row[0], dict)
            and "startgroup=" in str(row[0].get("url") or "").lower()
        ):
            external.append(list(row))
        else:
            embedded.append(list(row))
    return embedded, external


def _is_reply_markup_conflict_error(err_low: str) -> bool:
    return any(
        tok in err_low
        for tok in (
            "reply_markup",
            "cannot be combined",
            "can't be combined",
            "can't be used with",
            "cannot be used with",
            "conflict",
        )
    )


def _build_music_card_rich_html(
    heading: str,
    table_rows: Sequence[Tuple[str, str]],
    button_rows: Sequence[Sequence[Dict[str, Any]]],
    *,
    group_name: str = "",
    extra_html: str = "",
    has_photo: bool = False,
    heading_level: int = 2,
    align: str = "center",
    attr_mode: str = "v1",
) -> str:
    """Build Bot API 10.2+ Rich HTML music card:
    1. Top quote: bold STARTED STREAMING
    2. Thumbnail photo
    3. Below thumbnail: bold group name in same Sans-Bold font
    4. Details quote: Title, Duration, Requested By, Listeners
    5. Embedded pill-shaped RGB buttons inside the bubble
    """
    from LakshmanMusic.utils.font import sans_bold

    parts: List[str] = []
    clean_heading = _escape_stray_html_chars(_normalize_bot_api_html(heading).strip())
    if clean_heading:
        parts.append(f"<blockquote>{clean_heading}</blockquote>")
    if has_photo:
        parts.append('<img src="tg://photo?id=np_thumb">')
    clean_group = str(group_name or "").strip()
    if clean_group:
        safe_group = html.escape(clean_group[:48])
        parts.append(f"<blockquote>👥 <b>{sans_bold(safe_group)}</b></blockquote>")
    detail_lines: List[str] = []
    for k_html, v_html in table_rows:
        k_norm = _music_row_icon(_escape_stray_html_chars(_normalize_bot_api_html(k_html).strip()))
        v_norm = _escape_stray_html_chars(_normalize_bot_api_html(v_html).strip())
        detail_lines.append(f"{k_norm} <b>:</b> {v_norm}")
    if extra_html:
        detail_lines.append(_escape_stray_html_chars(_normalize_bot_api_html(extra_html).strip()))
    if detail_lines:
        parts.append(f"<blockquote>{'<br>'.join(detail_lines)}</blockquote>")
    if button_rows:
        for row in button_rows:
            if row:
                inner = "".join(_rich_button_to_html(b, attr_mode=attr_mode) for b in row)
                parts.append(f'<tg-button-row align="{html.escape(align)}">{inner}</tg-button-row>')
    return "\n".join(parts)


def _guess_image_mime(path: str) -> str:
    low = str(path or "").lower()
    for ext, mime in _HTML_IMG_EXT_MIME.items():
        if low.endswith(ext):
            return mime
    return "image/png"


class _RichMessageProxy:
    """Lightweight message-compatible proxy for a sent Bot API 10.1+ Rich HTML music card.

    Exposes `.id`, `.message_id`, `.chat`, `.caption` (with `.html`), `.text`,
    `edit_reply_markup`, `edit_caption`, `edit_text`, and `delete` so existing
    timer/listener/queue/skip code updates buttons & listeners INSIDE the Rich bubble.
    """

    def __init__(
        self,
        *,
        chat_id: int,
        message_id: int,
        caption_html: str,
        heading: str,
        table_rows: List[Tuple[str, str]],
        button_rows: List[List[Dict[str, Any]]],
        extra_html: str = "",
        group_name: str = "",
        has_photo: bool = False,
        photo_file_id: str = "",
        photo_url: str = "",
        photo_bytes: Optional[bytes] = None,
        photo_name: str = "thumb.png",
        photo_mime: str = "image/png",
        heading_level: int = 2,
    ) -> None:
        self.id = int(message_id)
        self.message_id = int(message_id)
        self.chat = _RichChat(chat_id)
        self.caption: Optional[_RichCaptionStr] = _RichCaptionStr(_strip_outer_blockquote(caption_html))
        self.text: Optional[_RichCaptionStr] = None
        self.is_rich_card = True
        self._heading = heading
        self._table_rows = list(table_rows)
        self._button_rows = list(button_rows)
        self._extra_html = extra_html
        self._group_name = str(group_name or "")
        self._has_photo = bool(has_photo)
        self._photo_file_id = str(photo_file_id or "")
        self._photo_url = str(photo_url or "")
        self._photo_bytes = photo_bytes
        self._photo_name = photo_name or "thumb.png"
        self._photo_mime = photo_mime or "image/png"
        self._heading_level = int(heading_level)
        self._edit_lock: Optional[asyncio.Lock] = None
        self._message_dead: bool = False
        self._last_edit_ok: bool = True
        self._can_edit_with_photo: Optional[bool] = True

    def _get_edit_lock(self) -> asyncio.Lock:
        if self._edit_lock is None:
            self._edit_lock = asyncio.Lock()
        return self._edit_lock

    async def _push_edit(self) -> bool:
        """Edit the Rich HTML card in-place with serialization, v1/v2 retry, and zero permanent latch on transient errors."""
        global _MUSIC_CARD_ATTR_MODE, _RICH_ALLOWS_REPLY_MARKUP
        if self._message_dead:
            return False

        async with self._get_edit_lock():
            if self._message_dead:
                return False

            use_photo = bool(self._has_photo and (self._photo_file_id or self._photo_url or self._photo_bytes))
            embedded_rows, external_rows = _split_external_full_width_rows(self._button_rows)
            ext_modes = [True, False] if (external_rows and _RICH_ALLOWS_REPLY_MARKUP is not False) else [False]
            last_err = ""

            for use_ext_markup in ext_modes:
                active_embedded = embedded_rows if use_ext_markup else self._button_rows
                active_external = external_rows if use_ext_markup else []
                rm_conflict = False

                for attr_mode in _ordered_music_attr_modes():
                    rich_html = _build_music_card_rich_html(
                        self._heading,
                        self._table_rows,
                        active_embedded,
                        group_name=self._group_name,
                        extra_html=self._extra_html,
                        has_photo=use_photo,
                        heading_level=self._heading_level,
                        attr_mode=attr_mode,
                    )
                    rich_msg: Dict[str, Any] = {"html": rich_html}
                    ok = False
                    data: Dict[str, Any] = {}

                    if use_photo and not self._photo_file_id and not self._photo_url and self._photo_bytes:
                        rich_msg["media"] = [
                            {"id": "np_thumb", "media": {"type": "photo", "media": "attach://np_thumb"}}
                        ]
                        form_data: Dict[str, Any] = {
                            "chat_id": str(self.chat.id),
                            "message_id": str(self.id),
                            "rich_message": json.dumps(rich_msg),
                        }
                        if active_external:
                            form_data["reply_markup"] = json.dumps({"inline_keyboard": active_external})
                        ok, data = await _bot_api_post_multipart(
                            "editMessageText",
                            form_data,
                            {"np_thumb": (self._photo_name, self._photo_bytes, self._photo_mime)},
                        )
                    else:
                        if use_photo:
                            media_ref = self._photo_file_id or self._photo_url
                            rich_msg["media"] = [
                                {"id": "np_thumb", "media": {"type": "photo", "media": media_ref}}
                            ]
                        req_payload: Dict[str, Any] = {
                            "chat_id": self.chat.id,
                            "message_id": self.id,
                            "rich_message": rich_msg,
                        }
                        if active_external:
                            req_payload["reply_markup"] = {"inline_keyboard": active_external}
                        ok, data = await _bot_api_post("editMessageText", req_payload)

                    err_desc = str(data.get("description") or data)
                    err_low = err_desc.lower()
                    if ok or ("not modified" in err_low):
                        _MUSIC_CARD_ATTR_MODE = attr_mode
                        if use_ext_markup:
                            _RICH_ALLOWS_REPLY_MARKUP = True
                        self._last_edit_ok = True
                        if ok and use_photo and not self._photo_file_id:
                            found_id = _extract_photo_file_id_from_result(data.get("result"))
                            if found_id:
                                self._photo_file_id = found_id
                                self._photo_bytes = None
                        return True

                    last_err = err_desc
                    if use_ext_markup and _is_reply_markup_conflict_error(err_low):
                        _RICH_ALLOWS_REPLY_MARKUP = False
                        rm_conflict = True
                        break
                    # Permanently deleted or uneditable message -> stop polling
                    if any(tok in err_low for tok in ("message to edit not found", "message can't be edited", "message_id_invalid")):
                        self._message_dead = True
                        self._last_edit_ok = False
                        return False

                    # Expired/invalid file_id -> drop it and fall back to URL or bytes cleanly
                    if use_photo and self._photo_file_id and any(tok in err_low for tok in ("wrong file", "file_id", "failed to get")):
                        self._photo_file_id = ""
                        if not self._photo_url and not self._photo_bytes:
                            use_photo = False
                        continue

                    # Transient rate limit / timeout -> never permanently latch editing off!
                    if any(tok in err_low for tok in _TRANSIENT_ERR_MARKERS):
                        LOGGER.debug("editMessageText Rich music card transient error (chat=%s msg=%s): %s", self.chat.id, self.id, err_desc)
                        self._last_edit_ok = False
                        return False

                if rm_conflict:
                    continue
                break

            LOGGER.warning(
                "editMessageText on Rich music card rejected (chat=%s msg=%s use_photo=%s): %s",
                self.chat.id,
                self.id,
                use_photo,
                last_err,
            )
            self._last_edit_ok = False
            return False

    async def edit_reply_markup(self, reply_markup: Any = None, **kwargs: Any) -> "_RichMessageProxy":
        self._button_rows = _extract_markup_rows(reply_markup)
        await self._push_edit()
        return self

    async def edit_caption(
        self,
        caption: Optional[str] = None,
        reply_markup: Any = None,
        **kwargs: Any,
    ) -> "_RichMessageProxy":
        if caption is not None:
            parsed = parse_music_card_caption(caption)
            self._heading = parsed["heading"]
            self._table_rows = list(parsed["table_rows"])
            self._extra_html = parsed["extra_html"]
            self.caption = _RichCaptionStr(_strip_outer_blockquote(caption))
        if reply_markup is not None:
            self._button_rows = _extract_markup_rows(reply_markup)
        await self._push_edit()
        return self

    async def edit_text(
        self,
        text: Optional[str] = None,
        reply_markup: Any = None,
        **kwargs: Any,
    ) -> "_RichMessageProxy":
        if text is not None:
            parsed = parse_music_card_caption(text)
            self._heading = parsed["heading"]
            self._table_rows = list(parsed["table_rows"])
            self._extra_html = parsed["extra_html"]
            self.caption = _RichCaptionStr(_strip_outer_blockquote(text))
        if reply_markup is not None:
            self._button_rows = _extract_markup_rows(reply_markup)
        await self._push_edit()
        return self

    async def delete(self) -> bool:
        ok, _ = await _bot_api_post(
            "deleteMessage",
            {"chat_id": self.chat.id, "message_id": self.id},
        )
        return ok


async def send_rich_music_card(
    chat_id: int,
    photo: Optional[str],
    caption_html: str,
    reply_markup: Any = None,
    *,
    group_name: str = "",
    fallback_client: Any = None,
    mystic: Any = None,
    reply_to_message_id: Optional[int] = None,
    heading_level: int = 2,
) -> Any:
    """Send a Now Playing Music Card as a true Bot API 10.2+ Rich HTML bubble:
    STARTED STREAMING above thumbnail, bold group name below thumbnail, song details,
    and embedded RGB pill buttons. Hardened with HTML escaping, retry, and URL-to-multipart fallback.
    """
    global _RICH_SUPPORTED, _MUSIC_CARD_ATTR_MODE, _RICH_ALLOWS_REPLY_MARKUP
    import os

    clean_caption = _escape_stray_html_chars(_strip_outer_blockquote(_normalize_bot_api_html(caption_html)))
    parsed = parse_music_card_caption(clean_caption)
    heading = parsed["heading"]
    table_rows = list(parsed["table_rows"])
    extra_html = parsed["extra_html"]
    button_rows = _extract_markup_rows(reply_markup)
    embedded_rows, external_rows = _split_external_full_width_rows(button_rows)

    resolved_group = str(group_name or "").strip()
    if not resolved_group and int(chat_id) < 0 and fallback_client is not None:
        resolved_group = await _get_cached_group_title(fallback_client, int(chat_id))

    photo_str = str(photo).strip() if photo else ""
    is_url = photo_str.startswith(("http://", "https://"))
    is_local = bool(photo_str and not is_url and os.path.isfile(photo_str))
    has_photo = bool(is_url or is_local)

    async def _send_mp(
        p_bytes: bytes,
        p_name: str,
        p_mime: str,
        html_body: str,
        ext_rows: Optional[List[List[Dict[str, Any]]]] = None,
    ) -> Tuple[bool, Dict[str, Any]]:
        rich_msg_obj = {
            "html": html_body,
            "media": [{"id": "np_thumb", "media": {"type": "photo", "media": "attach://np_thumb"}}],
        }
        form_data: Dict[str, Any] = {
            "chat_id": str(int(chat_id)),
            "rich_message": json.dumps(rich_msg_obj),
        }
        if ext_rows:
            form_data["reply_markup"] = json.dumps({"inline_keyboard": ext_rows})
        if reply_to_message_id:
            form_data["reply_parameters"] = json.dumps({"message_id": int(reply_to_message_id)})
        return await _bot_api_post_multipart(
            "sendRichMessage",
            form_data,
            {"np_thumb": (p_name, p_bytes, p_mime)},
        )

    # 1. Try true Bot API 10.2+ sendRichMessage across v1/v2 attr modes (NEVER drop out of Rich UI unless unsupported)
    if _RICH_SUPPORTED is not False:
        photo_bytes_local: Optional[bytes] = None
        photo_name_local = os.path.basename(photo_str) or "thumb.png"
        photo_mime_local = _guess_image_mime(photo_str)
        if is_local:
            try:
                with open(photo_str, "rb") as fp:
                    photo_bytes_local = fp.read()
            except Exception as exc:
                LOGGER.warning("sendRichMessage music card local photo read failed (%s): %s", photo_str, exc)
                photo_bytes_local = None

        ok = False
        data: Dict[str, Any] = {}
        final_has_photo = bool(has_photo and (photo_bytes_local is not None or is_url))

        for try_with_photo in ([True, False] if final_has_photo else [False]):
            ext_modes = [True, False] if (external_rows and _RICH_ALLOWS_REPLY_MARKUP is not False) else [False]
            for use_ext_markup in ext_modes:
                active_embedded = embedded_rows if use_ext_markup else button_rows
                active_external = external_rows if use_ext_markup else []
                rm_conflict = False
                for attr_mode in _ordered_music_attr_modes():
                    rich_html = _build_music_card_rich_html(
                        heading,
                        table_rows,
                        active_embedded,
                        group_name=resolved_group,
                        extra_html=extra_html,
                        has_photo=try_with_photo,
                        heading_level=heading_level,
                        attr_mode=attr_mode,
                    )
                    if try_with_photo and photo_bytes_local is not None:
                        ok, data = await _send_mp(
                            photo_bytes_local,
                            photo_name_local,
                            photo_mime_local,
                            rich_html,
                            ext_rows=active_external,
                        )
                    else:
                        rich_msg_obj: Dict[str, Any] = {"html": rich_html}
                        if try_with_photo and is_url:
                            rich_msg_obj["media"] = [{"id": "np_thumb", "media": {"type": "photo", "media": photo_str}}]
                        payload: Dict[str, Any] = {
                            "chat_id": int(chat_id),
                            "rich_message": rich_msg_obj,
                        }
                        if active_external:
                            payload["reply_markup"] = {"inline_keyboard": active_external}
                        if reply_to_message_id:
                            payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
                        ok, data = await _bot_api_post("sendRichMessage", payload)

                    if not ok:
                        err_desc = str(data.get("description") or data)
                        err_low = err_desc.lower()
                        if _is_permanent_peer_error(err_low):
                            return None
                        if "method not found" in err_low:
                            _RICH_SUPPORTED = False
                            break
                        if use_ext_markup and _is_reply_markup_conflict_error(err_low):
                            _RICH_ALLOWS_REPLY_MARKUP = False
                            rm_conflict = True
                            break
                        if try_with_photo and is_url and photo_bytes_local is None and any(
                            tok in err_low for tok in ("http url", "wrong file", "failed to get", "image_process")
                        ):
                            try:
                                resp = await _get_http_client().get(photo_str)
                                if resp.status_code == 200 and resp.content:
                                    photo_bytes_local = resp.content
                                    photo_name_local = "thumb.png"
                                    photo_mime_local = resp.headers.get("content-type", "image/png").split(";")[0].strip() or "image/png"
                                    ok, data = await _send_mp(
                                        photo_bytes_local,
                                        photo_name_local,
                                        photo_mime_local,
                                        rich_html,
                                        ext_rows=active_external,
                                    )
                            except Exception as dl_exc:
                                LOGGER.debug("External thumb download retry failed: %s", dl_exc)
                        elif any(tok in err_low for tok in _TRANSIENT_ERR_MARKERS):
                            await asyncio.sleep(0.45)
                            if try_with_photo and photo_bytes_local is not None:
                                ok, data = await _send_mp(
                                    photo_bytes_local,
                                    photo_name_local,
                                    photo_mime_local,
                                    rich_html,
                                    ext_rows=active_external,
                                )
                            else:
                                retry_payload: Dict[str, Any] = {"chat_id": int(chat_id), "rich_message": {"html": rich_html}}
                                if try_with_photo and is_url:
                                    retry_payload["rich_message"]["media"] = [{"id": "np_thumb", "media": {"type": "photo", "media": photo_str}}]
                                if active_external:
                                    retry_payload["reply_markup"] = {"inline_keyboard": active_external}
                                if reply_to_message_id:
                                    retry_payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
                                ok, data = await _bot_api_post("sendRichMessage", retry_payload)

                    if ok:
                        _RICH_SUPPORTED = True
                        _MUSIC_CARD_ATTR_MODE = attr_mode
                        if use_ext_markup:
                            _RICH_ALLOWS_REPLY_MARKUP = True
                        result = data.get("result") or {}
                        msg_id = int(result.get("message_id") or 0)
                        if msg_id:
                            if mystic is not None:
                                try:
                                    await mystic.delete()
                                except Exception:
                                    pass
                            photo_file_id = _extract_photo_file_id_from_result(result) if try_with_photo else ""
                            return _RichMessageProxy(
                                chat_id=int(chat_id),
                                message_id=msg_id,
                                caption_html=clean_caption,
                                heading=heading,
                                table_rows=table_rows,
                                button_rows=button_rows,
                                extra_html=extra_html,
                                group_name=resolved_group,
                                has_photo=try_with_photo,
                                photo_file_id=photo_file_id,
                                photo_url=photo_str if (try_with_photo and is_url and photo_bytes_local is None) else "",
                                photo_bytes=None if photo_file_id else (photo_bytes_local if try_with_photo else None),
                                photo_name=photo_name_local,
                                photo_mime=photo_mime_local,
                                heading_level=heading_level,
                            )
                        break
                    LOGGER.warning(
                        "sendRichMessage (music_card attr=%s photo=%s ext=%s) rejected (chat=%s): %s",
                        attr_mode,
                        try_with_photo,
                        use_ext_markup,
                        chat_id,
                        str(data.get("description") or data),
                    )
                if _RICH_SUPPORTED is False:
                    break
                if rm_conflict:
                    continue
                break
            if _RICH_SUPPORTED is False:
                break

    # 2. Only fall back to non-Rich photo card if the Bot API server itself does not support sendRichMessage
    if _RICH_SUPPORTED is False and fallback_client is not None and has_photo:
        try:
            run = await fallback_client.send_photo(
                chat_id=int(chat_id),
                photo=photo_str,
                caption=clean_caption,
                reply_markup=reply_markup,
            )
            if mystic is not None:
                try:
                    await mystic.delete()
                except Exception:
                    pass
            return run
        except Exception:
            pass

    return None


def parse_receipt_html(text_html: str) -> Tuple[str, str]:
    """Split a status/receipt HTML message into (heading_html, body_html) with outer blockquote stripped."""
    cleaned = _escape_stray_html_chars(_strip_outer_blockquote(_normalize_bot_api_html(text_html)))
    cleaned = re.sub(r"<br\s*/?>", "\n", cleaned, flags=re.IGNORECASE)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if not lines:
        return "", ""
    heading = lines[0]
    body = "\n".join(lines[1:]) if len(lines) > 1 else ""
    return heading, body


def _build_receipt_rich_html(
    text_html: str,
    button_rows: Sequence[Sequence[Dict[str, Any]]],
    *,
    align: str = "center",
    attr_mode: str = "v1",
) -> str:
    """Build a compact Bot API 10.1–10.4 Rich HTML receipt card with buttons embedded inside the bubble."""
    heading, body = parse_receipt_html(text_html)
    quote_lines: List[str] = []
    if heading:
        quote_lines.append(heading)
    if body:
        quote_lines.append(body.replace("\n", "<br>"))
    parts: List[str] = []
    if quote_lines:
        parts.append(f"<blockquote>{'<br>'.join(quote_lines)}</blockquote>")
    for row in button_rows:
        if row:
            inner = "".join(_rich_button_to_html(b, attr_mode=attr_mode) for b in row)
            parts.append(f'<tg-button-row align="{html.escape(align)}">{inner}</tg-button-row>')
    return "\n".join(parts)


class _RichReceiptProxy:
    """Message-compatible proxy for a sent Rich HTML receipt card (supports edit_text, edit_reply_markup, delete)."""

    def __init__(
        self,
        *,
        chat_id: int,
        message_id: int,
        text_html: str,
        button_rows: List[List[Dict[str, Any]]],
        align: str = "center",
    ) -> None:
        self.id = int(message_id)
        self.message_id = int(message_id)
        self.chat = _RichChat(chat_id)
        self.text: Optional[_RichCaptionStr] = _RichCaptionStr(_strip_outer_blockquote(text_html))
        self.caption: Optional[_RichCaptionStr] = None
        self.is_rich_receipt = True
        self.is_rich_card = False
        self._text_html = str(text_html or "")
        self._button_rows = list(button_rows)
        self._align = align

    async def edit_text(
        self,
        text: str,
        reply_markup: Any = None,
        **kwargs: Any,
    ) -> "_RichReceiptProxy":
        new_rows = self._button_rows if reply_markup is None else _extract_markup_rows(reply_markup)
        updated = await edit_rich_receipt(
            self.chat.id,
            self.id,
            text,
            reply_markup=new_rows,
            align=self._align,
            replace_if_needed=False,
        )
        if updated is not None:
            self._text_html = str(text or "")
            self._button_rows = list(new_rows)
            self.text = _RichCaptionStr(_strip_outer_blockquote(text))
            return updated if isinstance(updated, _RichReceiptProxy) else self
        return self

    async def edit_reply_markup(
        self,
        reply_markup: Any = None,
        **kwargs: Any,
    ) -> "_RichReceiptProxy":
        new_rows = _extract_markup_rows(reply_markup)
        updated = await edit_rich_receipt(
            self.chat.id,
            self.id,
            self._text_html,
            reply_markup=new_rows,
            align=self._align,
            replace_if_needed=False,
        )
        if updated is not None:
            self._button_rows = list(new_rows)
        return self

    async def delete(self) -> bool:
        ok, _ = await _bot_api_post(
            "deleteMessage",
            {"chat_id": self.chat.id, "message_id": self.id},
        )
        return ok


async def send_rich_receipt(
    chat_id: int,
    text_html: str,
    reply_markup: Any = None,
    *,
    fallback_client: Any = None,
    reply_to_message_id: Optional[int] = None,
    align: str = "center",
    disable_web_page_preview: bool = True,
) -> Any:
    """Send a compact action receipt (Skipped/Paused/Resumed/Seeked/Stopped/Loop/Shuffle/Speed/Sleep/Voteskip)
    as a true Bot API 10.1+ Rich HTML message with inline buttons embedded inside the bubble.
    """
    global _RICH_SUPPORTED, _MUSIC_CARD_ATTR_MODE

    button_rows = _extract_markup_rows(reply_markup)

    if _RICH_SUPPORTED is not False:
        for attr_mode in _ordered_music_attr_modes():
            rich_html = _build_receipt_rich_html(
                text_html,
                button_rows,
                align=align,
                attr_mode=attr_mode,
            )
            payload: Dict[str, Any] = {
                "chat_id": int(chat_id),
                "rich_message": {"html": rich_html},
            }
            if reply_to_message_id:
                payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
            ok, data = await _bot_api_post("sendRichMessage", payload)
            if not ok:
                err_desc = str(data.get("description") or data)
                err_low = err_desc.lower()
                if _is_permanent_peer_error(err_low):
                    return None
                if "method not found" in err_low:
                    _RICH_SUPPORTED = False
                    break
                if any(tok in err_low for tok in _TRANSIENT_ERR_MARKERS):
                    await asyncio.sleep(0.35)
                    ok, data = await _bot_api_post("sendRichMessage", payload)
            if ok:
                _RICH_SUPPORTED = True
                _MUSIC_CARD_ATTR_MODE = attr_mode
                result = data.get("result") or {}
                msg_id = int(result.get("message_id") or 0)
                if msg_id:
                    return _RichReceiptProxy(
                        chat_id=int(chat_id),
                        message_id=msg_id,
                        text_html=text_html,
                        button_rows=button_rows,
                        align=align,
                    )
            else:
                LOGGER.warning(
                    "sendRichMessage (receipt attr=%s) rejected (chat=%s): %s",
                    attr_mode,
                    chat_id,
                    str(data.get("description") or data),
                )

    if _RICH_SUPPORTED is False:
        clean_html = _normalize_bot_api_html(str(text_html or ""))
        if fallback_client is not None:
            try:
                markup_obj = (
                    reply_markup
                    if hasattr(reply_markup, "inline_keyboard")
                    else (
                        InlineKeyboardMarkup([[button_dict_to_pyrogram(b) for b in r] for r in button_rows])
                        if button_rows
                        else None
                    )
                )
                return await fallback_client.send_message(
                    chat_id=int(chat_id),
                    text=clean_html,
                    reply_markup=markup_obj,
                    reply_to_message_id=reply_to_message_id,
                    disable_web_page_preview=disable_web_page_preview,
                )
            except Exception as exc:
                LOGGER.debug("Receipt Pyrogram fallback failed: %s", exc)
        text_payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "text": clean_html,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": bool(disable_web_page_preview)},
        }
        if button_rows:
            text_payload["reply_markup"] = {"inline_keyboard": button_rows}
        if reply_to_message_id:
            text_payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        ok, data = await _bot_api_post("sendMessage", text_payload)
        if ok:
            res = data.get("result") or {}
            mid = int(res.get("message_id") or 0)
            if mid:
                return _RichReceiptProxy(
                    chat_id=int(chat_id),
                    message_id=mid,
                    text_html=clean_html,
                    button_rows=button_rows,
                    align=align,
                )
    return None


async def edit_rich_receipt(
    chat_id: int,
    message_id: int,
    text_html: str,
    reply_markup: Any = None,
    *,
    fallback_client: Any = None,
    align: str = "center",
    replace_if_needed: bool = False,
    disable_web_page_preview: bool = True,
) -> Any:
    """Edit a message in-place into a Rich HTML receipt card with buttons embedded inside the bubble.
    If `replace_if_needed=True` and the original message cannot be edited into a Rich text card,
    sends a fresh Rich receipt and deletes the old message.
    """
    global _RICH_SUPPORTED, _MUSIC_CARD_ATTR_MODE

    button_rows = _extract_markup_rows(reply_markup)
    last_err_low = ""

    if _RICH_SUPPORTED is not False:
        for attr_mode in _ordered_music_attr_modes():
            rich_html = _build_receipt_rich_html(
                text_html,
                button_rows,
                align=align,
                attr_mode=attr_mode,
            )
            ok, data = await _bot_api_post(
                "editMessageText",
                {
                    "chat_id": int(chat_id),
                    "message_id": int(message_id),
                    "rich_message": {"html": rich_html},
                },
            )
            err_desc = str(data.get("description") or data)
            err_low = err_desc.lower()
            if not ok and any(tok in err_low for tok in _TRANSIENT_ERR_MARKERS):
                await asyncio.sleep(0.35)
                ok, data = await _bot_api_post(
                    "editMessageText",
                    {
                        "chat_id": int(chat_id),
                        "message_id": int(message_id),
                        "rich_message": {"html": rich_html},
                    },
                )
                err_desc = str(data.get("description") or data)
                err_low = err_desc.lower()
            if ok or ("not modified" in err_low):
                _RICH_SUPPORTED = True
                _MUSIC_CARD_ATTR_MODE = attr_mode
                return _RichReceiptProxy(
                    chat_id=int(chat_id),
                    message_id=int(message_id),
                    text_html=text_html,
                    button_rows=button_rows,
                    align=align,
                )
            last_err_low = err_low
            LOGGER.warning(
                "editMessageText (receipt attr=%s) rejected (chat=%s msg=%s): %s",
                attr_mode,
                chat_id,
                message_id,
                err_desc,
            )
            if "method not found" in err_low:
                _RICH_SUPPORTED = False
                break
            if any(
                tok in err_low
                for tok in (
                    "there is no text in the message to edit",
                    "no text in the message",
                    "message to edit not found",
                    "message can't be edited",
                )
            ):
                break

    if replace_if_needed and _RICH_SUPPORTED is not False:
        sent = await send_rich_receipt(
            chat_id,
            text_html,
            reply_markup=button_rows,
            fallback_client=fallback_client,
            align=align,
            disable_web_page_preview=disable_web_page_preview,
        )
        if sent is not None:
            try:
                await _bot_api_post(
                    "deleteMessage",
                    {"chat_id": int(chat_id), "message_id": int(message_id)},
                )
            except Exception:
                pass
            return sent

    if _RICH_SUPPORTED is False:
        clean_html = _normalize_bot_api_html(str(text_html or ""))
        payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "message_id": int(message_id),
            "text": clean_html,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": bool(disable_web_page_preview)},
        }
        if button_rows:
            payload["reply_markup"] = {"inline_keyboard": button_rows}
        ok, data = await _bot_api_post("editMessageText", payload)
        if ok or ("not modified" in str(data.get("description") or "").lower()):
            return _RichReceiptProxy(
                chat_id=int(chat_id),
                message_id=int(message_id),
                text_html=clean_html,
                button_rows=button_rows,
                align=align,
            )
        if replace_if_needed and "no text" in last_err_low:
            return await send_rich_receipt(
                chat_id,
                clean_html,
                reply_markup=button_rows,
                fallback_client=fallback_client,
                align=align,
                disable_web_page_preview=disable_web_page_preview,
            )
    return None


