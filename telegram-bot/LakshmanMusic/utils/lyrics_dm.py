"""
Now Playing Direct-DM Lyrics helpers (Option B: zero group chat spam).

- Cleans messy YouTube titles for accurate lyrics lookup.
- Splits long lyrics into safe Telegram HTML blockquote chunks.
- Provides a short-lived token store for `/start ly_<token>` when a user hasn't
  started or allowed bot DM yet (opened via `CallbackQuery.answer(url=...)`).
"""

from __future__ import annotations

import html
import re
import secrets
import time
from typing import Dict, List, Optional, Tuple

_BRACKET_NOISE_RE = re.compile(
    r"[\(\[\{][^)\]\}]*(?:official|video|audio|lyric|lyrics|hd|4k|8k|mv|visualizer|full\s+song|status|remix|slowed|reverb|lofi|live|prod\.?|feat\.?|ft\.?)[^)\]\}]*[\)\]\}]",
    re.IGNORECASE,
)
_TRAILING_NOISE_RE = re.compile(
    r"\s*(?:\||-|–|—)\s*(?:official\s*(?:music\s*)?(?:video|audio)|lyrics?|full\s*(?:video|audio|song)|hd|4k|t-series|sony\s*music|zee\s*music|saregama|vevo).*$",
    re.IGNORECASE,
)
_MULTI_SPACE_RE = re.compile(r"\s+")
_TIMESTAMP_RE = re.compile(r"^\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]\s*")

# token -> (expires_at, chunks)
_PENDING_DM_LYRICS: Dict[str, Tuple[float, List[str]]] = {}
_PENDING_TTL_SECONDS = 600.0
_MAX_PENDING_TOKENS = 200


def clean_song_title_for_lyrics(raw_title: str) -> Tuple[str, str]:
    """Return `(clean_title, guessed_artist)` from a YouTube/VC track title."""
    text = str(raw_title or "").strip()
    if not text:
        return "", ""
    text = _BRACKET_NOISE_RE.sub(" ", text)
    text = _TRAILING_NOISE_RE.sub("", text)
    if "|" in text:
        head = text.split("|", 1)[0].strip()
        if len(head) >= 3:
            text = head
    text = _MULTI_SPACE_RE.sub(" ", text).strip(" -–—|")

    artist = ""
    title = text
    for sep in (" - ", " – ", " — "):
        if sep in text:
            left, right = text.split(sep, 1)
            if 1 < len(left.strip()) <= 45 and len(right.strip()) >= 2:
                artist = left.strip()
                title = right.strip()
                break
    return title.strip(), artist.strip()


def strip_lrc_timestamps(text: str) -> str:
    lines = []
    for raw_line in str(text or "").splitlines():
        cleaned = _TIMESTAMP_RE.sub("", raw_line).rstrip()
        lines.append(cleaned)
    return "\n".join(lines).strip()


def format_lyrics_dm_chunks(
    title: str,
    artist: str,
    lyrics_text: str,
    *,
    max_len: int = 3500,
) -> List[str]:
    """Format lyrics into 1 or more safe Telegram HTML blockquote messages."""
    clean_body = strip_lrc_timestamps(lyrics_text)
    if not clean_body:
        return []

    safe_title = html.escape(str(title or "Now Playing")[:90])
    safe_artist = html.escape(str(artist or "").strip()[:60])
    header = f"📝 <b>{safe_title}</b>"
    if safe_artist and not safe_artist.lower().startswith("requested by"):
        header += f"\n🎤 <i>{safe_artist}</i>"

    escaped_lines = [html.escape(line) for line in clean_body.splitlines()]
    chunks: List[str] = []
    buf: List[str] = []
    buf_len = 0
    budget = max(800, int(max_len) - len(header) - 80)

    for line in escaped_lines:
        add_len = len(line) + 1
        if buf and buf_len + add_len > budget:
            chunks.append("\n".join(buf))
            buf = [line]
            buf_len = add_len
        else:
            buf.append(line)
            buf_len += add_len
    if buf:
        chunks.append("\n".join(buf))

    total = len(chunks)
    formatted: List[str] = []
    for idx, body in enumerate(chunks, start=1):
        part_tag = f" ({idx}/{total})" if total > 1 else ""
        formatted.append(f"{header}{part_tag}\n\n<blockquote>{body}</blockquote>")
    return formatted


def store_pending_dm_lyrics(
    chunks: List[str],
    *,
    ttl_sec: float = _PENDING_TTL_SECONDS,
    now: Optional[float] = None,
) -> str:
    ts = time.monotonic() if now is None else float(now)
    # Prune expired
    for k in [key for key, (exp, _) in _PENDING_DM_LYRICS.items() if exp <= ts]:
        _PENDING_DM_LYRICS.pop(k, None)
    if len(_PENDING_DM_LYRICS) >= _MAX_PENDING_TOKENS:
        oldest = min(_PENDING_DM_LYRICS, key=lambda k: _PENDING_DM_LYRICS[k][0])
        _PENDING_DM_LYRICS.pop(oldest, None)

    token = re.sub(r"[^A-Za-z0-9_-]", "", secrets.token_urlsafe(8))[:12]
    _PENDING_DM_LYRICS[token] = (ts + max(30.0, float(ttl_sec)), list(chunks))
    return token


def pop_pending_dm_lyrics(token: str, *, now: Optional[float] = None) -> Optional[List[str]]:
    clean = str(token or "").strip()
    if not clean:
        return None
    ts = time.monotonic() if now is None else float(now)
    entry = _PENDING_DM_LYRICS.pop(clean, None)
    if not entry:
        return None
    exp, chunks = entry
    if exp <= ts:
        return None
    return chunks
