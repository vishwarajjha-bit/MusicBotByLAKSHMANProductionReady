"""
Live-Synced Rich Message Lyrics Engine for LakshmanMusic.

- Fetches synced LRC lyrics (with estimated plain-lyrics fallback) from `lrclib.net`
  (zero API key required), scored by sync availability, duration match, and title/artist overlap.
- Opens a crisp Bot API 10.1–10.4 Rich HTML card below the Now Playing card displaying
  4–5 bold lines with the active line highlighted (`🎤 <b><u>...</u></b>`), a smooth
  progress bar, and embedded `🔄 Sync` / `✖ Close` buttons INSIDE the Rich bubble.
- Smoothly interpolates playback time between 7s `markup_timer` updates, snaps instantly
  on `/seek` or `markup_timer` corrections, handles pause/resume/track-change/stop,
  and enforces rate-limit-safe editing (4.5s min cooldown + HTTP 429 backoff).
"""

from __future__ import annotations

import asyncio
import bisect
import html
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx

LOGGER = logging.getLogger(__name__)

_LRC_LINE_TAG_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LRC_OFFSET_RE = re.compile(r"\[offset\s*:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_LRC_META_RE = re.compile(r"^\[(?:ar|ti|al|by|length|re|ve|id|au)\s*:[^\]]*\]\s*$", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z0-9]+")
_ALT_TITLE_SPLIT_RE = re.compile(r"\s*(?:\||—|–| - |\bft\.?\b|\bfeat\.?\b|\bprod\.?\b|\bx\b)\s*", re.IGNORECASE)
_RETRY_AFTER_RE = re.compile(r"retry\s+after\s+(\d+(?:\.\d+)?)", re.IGNORECASE)
_STYLE_TAG_NOISE = ("remix", "slowed", "reverb", "lofi", "lo-fi", "karaoke", "instrumental", "8d", "nightcore", "mashup")

_CACHE_TTL_HIT = 900.0   # 15 minutes
_CACHE_TTL_MISS = 180.0  # 3 minutes
_CACHE_MAX_SIZE = 128

_MIN_EDIT_INTERVAL = 4.5
_PROGRESS_ONLY_INTERVAL = 10.0
_POLL_INTERVAL = 1.0
_ENDED_DELETE_DELAY = 12.0
_HTTP_TIMEOUT = 6.0
_USER_AGENT = "LakshmanMusicBot/1.0 (+https://t.me)"

_DEAD_MSG_MARKERS = (
    "message to edit not found",
    "message can't be edited",
    "message_id_invalid",
)

# cache_key -> (expires_at, Optional[LiveLyricsData])
_LYRICS_CACHE: Dict[str, Tuple[float, Optional["LiveLyricsData"]]] = {}


@dataclass
class LiveLyricsData:
    title: str
    artist: str
    lines: List[Tuple[float, str]]
    synced: bool
    duration_sec: int = 0
    source: str = "lrclib"


def _fmt_mmss(seconds: float) -> str:
    sec = max(0, int(seconds))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _progress_bar(elapsed: float, duration: float, width: int = 10) -> str:
    w = max(6, int(width))
    if duration <= 0:
        pos = int(elapsed // 3) % w
        return "".join("▓" if i == pos else "░" for i in range(w))
    ratio = min(1.0, max(0.0, elapsed / duration))
    filled = int(round(ratio * w))
    filled = max(0, min(w, filled))
    return ("▓" * filled) + ("░" * (w - filled))


def _norm_words(text: str) -> set[str]:
    return set(_WORD_RE.findall(str(text or "").lower()))


def parse_lrc(lrc_text: str) -> List[Tuple[float, str]]:
    """Parse LRC synced lyrics text into sorted `(timestamp_sec, line_text)` tuples.

    Supports `[mm:ss.xx]`, `[mm:ss.xxx]`, `[mm:ss]`, multiple timestamps per line,
    and `[offset:+/-ms]`.
    """
    raw = str(lrc_text or "")
    if not raw.strip():
        return []

    offset_sec = 0.0
    m_off = _LRC_OFFSET_RE.search(raw)
    if m_off:
        try:
            offset_sec = int(m_off.group(1)) / 1000.0
        except ValueError:
            offset_sec = 0.0

    entries: List[Tuple[float, str]] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or _LRC_META_RE.match(stripped):
            continue
        tags = list(_LRC_LINE_TAG_RE.finditer(stripped))
        if not tags:
            continue
        # Text after the last leading timestamp tag
        text = _LRC_LINE_TAG_RE.sub("", stripped).strip()
        if not text:
            continue
        for match in tags:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
            frac_raw = match.group(3)
            if frac_raw is None:
                frac = 0.0
            elif len(frac_raw) == 1:
                frac = int(frac_raw) / 10.0
            elif len(frac_raw) == 2:
                frac = int(frac_raw) / 100.0
            else:
                frac = int(frac_raw[:3]) / 1000.0
            ts = max(0.0, minutes * 60.0 + seconds + frac - offset_sec)
            entries.append((round(ts, 3), text))

    entries.sort(key=lambda item: item[0])
    # Deduplicate exact (timestamp, text) pairs while preserving order
    deduped: List[Tuple[float, str]] = []
    for item in entries:
        if not deduped or deduped[-1] != item:
            deduped.append(item)
    return deduped


def build_estimated_lines(plain_text: str, duration_sec: int) -> List[Tuple[float, str]]:
    """Convert plain lyrics into evenly spaced `(timestamp_sec, line_text)` entries across 4%–94% of duration."""
    raw_lines = [ln.strip() for ln in str(plain_text or "").splitlines() if ln.strip()]
    if not raw_lines:
        return []
    total_dur = max(30.0, float(duration_sec or 180))
    start_ts = total_dur * 0.04
    end_ts = total_dur * 0.94
    span = max(1.0, end_ts - start_ts)
    if len(raw_lines) == 1:
        return [(round(start_ts, 3), raw_lines[0])]
    step = span / len(raw_lines)
    return [(round(start_ts + idx * step, 3), line) for idx, line in enumerate(raw_lines)]


def score_lrclib_candidate(
    item: Dict[str, Any],
    clean_title: str,
    target_duration: int = 0,
    query_artist: str = "",
) -> float:
    """Rank an `lrclib.net` search result by sync quality, duration accuracy, and title/artist match."""
    if not isinstance(item, dict):
        return -999.0
    synced_raw = str(item.get("syncedLyrics") or "").strip()
    plain_raw = str(item.get("plainLyrics") or "").strip()
    if not synced_raw and not plain_raw:
        return -200.0
    if item.get("instrumental") and not synced_raw and not plain_raw:
        return -200.0

    score = 0.0
    if synced_raw:
        score += 100.0
    elif plain_raw:
        score += 25.0

    if item.get("instrumental"):
        score -= 80.0

    cand_dur = 0.0
    try:
        cand_dur = float(item.get("duration") or 0)
    except (TypeError, ValueError):
        cand_dur = 0.0

    if target_duration and target_duration > 0 and cand_dur > 0:
        diff = abs(cand_dur - float(target_duration))
        if diff <= 5:
            score += 50.0
        elif diff <= 15:
            score += 30.0
        elif diff <= 30:
            score += 10.0
        elif diff > 60:
            score -= 40.0

    q_words = _norm_words(clean_title)
    c_title = str(item.get("trackName") or item.get("name") or "")
    c_words = _norm_words(c_title)
    if q_words and c_words:
        overlap = len(q_words & c_words) / max(1, len(q_words))
        score += round(overlap * 45.0, 2)
        if clean_title.strip().lower() == c_title.strip().lower():
            score += 15.0

    c_artist = str(item.get("artistName") or "")
    if query_artist:
        a_q = _norm_words(query_artist)
        a_c = _norm_words(c_artist)
        if a_q and a_c:
            a_overlap = len(a_q & a_c) / max(1, len(a_q))
            score += round(a_overlap * 25.0, 2)

    q_low = clean_title.lower()
    c_low = c_title.lower()
    for tag in _STYLE_TAG_NOISE:
        if tag in c_low and tag not in q_low:
            score -= 25.0
            break

    return score


def _cache_get(key: str, *, now: Optional[float] = None) -> Tuple[bool, Optional[LiveLyricsData]]:
    ts = time.monotonic() if now is None else float(now)
    entry = _LYRICS_CACHE.get(key)
    if not entry:
        return False, None
    expires_at, data = entry
    if expires_at <= ts:
        _LYRICS_CACHE.pop(key, None)
        return False, None
    return True, data


def _cache_set(key: str, data: Optional[LiveLyricsData], *, now: Optional[float] = None) -> None:
    ts = time.monotonic() if now is None else float(now)
    if len(_LYRICS_CACHE) >= _CACHE_MAX_SIZE:
        expired = [k for k, (exp, _) in _LYRICS_CACHE.items() if exp <= ts]
        for k in expired:
            _LYRICS_CACHE.pop(k, None)
        if len(_LYRICS_CACHE) >= _CACHE_MAX_SIZE:
            oldest = min(_LYRICS_CACHE, key=lambda k: _LYRICS_CACHE[k][0])
            _LYRICS_CACHE.pop(oldest, None)
    ttl = _CACHE_TTL_HIT if data is not None else _CACHE_TTL_MISS
    _LYRICS_CACHE[key] = (ts + ttl, data)


def _clean_title_fallback(raw_title: str) -> Tuple[str, str]:
    try:
        from LakshmanMusic.utils.lyrics_dm import clean_song_title_for_lyrics

        return clean_song_title_for_lyrics(raw_title)
    except Exception:
        cleaned = re.sub(r"\s*[\(\[][^)\]]*[\)\]]\s*", " ", str(raw_title or "")).strip()
        return cleaned, ""


async def fetch_live_lyrics(
    title: str,
    artist: str = "",
    duration_sec: int = 0,
    *,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[LiveLyricsData]:
    """Fetch best synced (or estimated plain) lyrics for a track from `lrclib.net` with caching."""
    raw_title = str(title or "").strip()
    if not raw_title:
        return None

    clean_title, guessed_artist = _clean_title_fallback(raw_title)
    q_title = (clean_title or raw_title).strip()
    raw_artist = str(artist or "").strip()
    if raw_artist.lower().startswith("requested by"):
        raw_artist = ""
    q_artist = (raw_artist or guessed_artist).strip()

    cache_key = f"{q_title.lower()}|{q_artist.lower()}|{int(duration_sec or 0) // 10}"
    hit, cached = _cache_get(cache_key)
    if hit:
        return cached

    alt_parts = [p.strip() for p in _ALT_TITLE_SPLIT_RE.split(q_title) if len(p.strip()) >= 2]
    alt_title = alt_parts[0] if alt_parts else q_title

    queries: List[Dict[str, str]] = []
    seen_q: set[Tuple[Tuple[str, str], ...]] = set()

    def _add_q(params: Dict[str, str]) -> None:
        clean_params = {k: v.strip() for k, v in params.items() if v and v.strip()}
        if not clean_params:
            return
        sig = tuple(sorted(clean_params.items()))
        if sig not in seen_q:
            seen_q.add(sig)
            queries.append(clean_params)

    if q_artist:
        _add_q({"track_name": q_title, "artist_name": q_artist})
        _add_q({"q": f"{q_title} {q_artist}"})
    _add_q({"q": q_title})
    if alt_title.lower() != q_title.lower():
        _add_q({"q": alt_title})

    best_item: Optional[Dict[str, Any]] = None
    best_score = -999.0

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=_HTTP_TIMEOUT,
        headers={"User-Agent": _USER_AGENT},
        follow_redirects=True,
    )
    try:
        for params in queries:
            try:
                resp = await client.get("https://lrclib.net/api/search", params=params)
            except Exception as exc:
                LOGGER.debug("LRCLIB live lyrics request failed (%s): %s", params, exc)
                continue
            if resp.status_code != 200:
                continue
            try:
                items = resp.json()
            except Exception:
                continue
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                sc = score_lrclib_candidate(item, q_title, duration_sec, q_artist)
                if sc > best_score:
                    best_score = sc
                    best_item = item
            # Early exit if we already found a strong synced match with matching duration
            if best_item and best_score >= 150.0 and str(best_item.get("syncedLyrics") or "").strip():
                break
    finally:
        if owns_client:
            try:
                await client.aclose()
            except Exception:
                pass

    if not best_item or best_score <= 0:
        _cache_set(cache_key, None)
        return None

    synced_raw = str(best_item.get("syncedLyrics") or "").strip()
    plain_raw = str(best_item.get("plainLyrics") or "").strip()
    found_title = str(best_item.get("trackName") or q_title).strip()
    found_artist = str(best_item.get("artistName") or q_artist or "").strip()
    try:
        found_dur = int(round(float(best_item.get("duration") or 0))) or int(duration_sec or 0)
    except (TypeError, ValueError):
        found_dur = int(duration_sec or 0)

    lines: List[Tuple[float, str]] = []
    synced = False
    if synced_raw:
        lines = parse_lrc(synced_raw)
        synced = bool(lines)
    if not lines and plain_raw:
        lines = build_estimated_lines(plain_raw, found_dur or duration_sec)
        synced = False

    if not lines:
        _cache_set(cache_key, None)
        return None

    data = LiveLyricsData(
        title=found_title,
        artist=found_artist,
        lines=lines,
        synced=synced,
        duration_sec=found_dur,
        source="lrclib",
    )
    _cache_set(cache_key, data)
    return data


def get_lyrics_window(
    lines: Sequence[Tuple[float, str]],
    elapsed_sec: float,
    window_size: int = 5,
) -> Tuple[int, List[Tuple[int, str]]]:
    """Return `(active_idx, window_lines)` for the current playback position.

    - `active_idx` is `-1` during the intro before the first lyric timestamp.
    - `window_lines` contains up to `window_size` `(line_index, line_text)` pairs,
      keeping 1 context line above the active line so upcoming lines stay visible.
    """
    total = len(lines)
    if total == 0:
        return -1, []
    w = max(1, int(window_size))
    timestamps = [float(item[0]) for item in lines]
    pos = bisect.bisect_right(timestamps, max(0.0, float(elapsed_sec))) - 1
    if pos < 0:
        end = min(total, w)
        return -1, [(i, lines[i][1]) for i in range(end)]

    active_idx = min(pos, total - 1)
    if total <= w:
        start = 0
    else:
        start = max(0, min(active_idx - 1, total - w))
    end = min(total, start + w)
    return active_idx, [(i, lines[i][1]) for i in range(start, end)]


def build_live_lyrics_rich_html(
    title: str,
    artist: str,
    lines: Sequence[Tuple[float, str]],
    elapsed_sec: float,
    duration_sec: int,
    chat_id: int,
    *,
    synced: bool = True,
    paused: bool = False,
    ended_note: Optional[str] = None,
    window_size: int = 5,
    attr_mode: str = "v1",
) -> str:
    """Build a Bot API 10.1–10.4 Rich HTML Live Lyrics card with ALL buttons inside the bubble."""
    safe_title = html.escape(str(title or "Now Playing").strip()[:72], quote=False)
    safe_artist = html.escape(str(artist or "").strip()[:48], quote=False)

    if ended_note:
        badge = "ENDED"
    elif paused:
        badge = "⏸ PAUSED"
    elif synced:
        badge = "LIVE SYNC"
    else:
        badge = "EST. SYNC"

    header_lines = [f"<b>🎶 𝗟𝗜𝗩𝗘 𝗟𝗬𝗥𝗜𝗖𝗦</b> • <code>{html.escape(badge, quote=False)}</code>"]
    track_meta = f"<i>{safe_title}</i>"
    if safe_artist:
        track_meta += f" — <i>{safe_artist}</i>"
    header_lines.append(track_meta)

    parts = [f"<blockquote>{'<br>'.join(header_lines)}</blockquote>"]

    if ended_note:
        safe_note = html.escape(str(ended_note).strip(), quote=False)
        parts.append(f"<blockquote><b>{safe_note}</b></blockquote>")
    else:
        active_idx, window = get_lyrics_window(lines, elapsed_sec, window_size=window_size)
        rendered_lines: List[str] = []
        if active_idx == -1:
            rendered_lines.append("<i>🎵 Intro…</i>")
            for _, text in window[: max(1, window_size - 1)]:
                rendered_lines.append(f"<b>{html.escape(text, quote=False)}</b>")
        else:
            for idx, text in window:
                safe_line = html.escape(text, quote=False)
                if idx == active_idx:
                    rendered_lines.append(f"🎤 <b><u>{safe_line}</u></b>")
                else:
                    rendered_lines.append(f"<b>{safe_line}</b>")
        if rendered_lines:
            parts.append(f"<blockquote>{'<br>'.join(rendered_lines)}</blockquote>")

        dur_val = max(0, int(duration_sec or 0))
        cur_val = min(float(dur_val), max(0.0, float(elapsed_sec))) if dur_val > 0 else max(0.0, float(elapsed_sec))
        ts_label = f"{_fmt_mmss(cur_val)} / {_fmt_mmss(dur_val)}" if dur_val > 0 else _fmt_mmss(cur_val)
        bar = _progress_bar(cur_val, float(dur_val), width=10)
        parts.append(f"<blockquote>⏱ <code>{ts_label}</code> • <code>{bar}</code></blockquote>")

    if attr_mode == "v2":
        btn_sync = f'<tg-button style="primary" callback_data="LyricsRefresh|{int(chat_id)}">🔄 Sync</tg-button>'
        btn_close = f'<tg-button style="danger" callback_data="LyricsClose|{int(chat_id)}">✖ ᴄʟᴏsᴇ</tg-button>'
    else:
        btn_sync = f'<tg-button type="callback_data" style="primary" data="LyricsRefresh|{int(chat_id)}">🔄 Sync</tg-button>'
        btn_close = f'<tg-button type="callback_data" style="danger" data="LyricsClose|{int(chat_id)}">✖ ᴄʟᴏsᴇ</tg-button>'

    if ended_note:
        parts.append(f'<tg-button-row align="center">{btn_close}</tg-button-row>')
    else:
        parts.append(f'<tg-button-row align="center">{btn_sync}{btn_close}</tg-button-row>')

    return "\n".join(parts)


def compute_effective_elapsed(
    db_played: float,
    last_db_played: float,
    last_sync_mono: float,
    now_mono: float,
    *,
    is_playing: bool,
    duration_sec: int = 0,
) -> Tuple[float, float, float]:
    """Smoothly advance elapsed time between 7s `markup_timer` updates and snap on `/seek` or tick updates.

    Returns `(effective_elapsed, new_last_db_played, new_last_sync_mono)`.
    """
    db_val = max(0.0, float(db_played or 0.0))
    if abs(db_val - float(last_db_played)) > 0.001:
        elapsed = db_val
        new_db = db_val
        new_sync = float(now_mono)
    elif is_playing:
        elapsed = db_val + max(0.0, float(now_mono) - float(last_sync_mono))
        new_db = float(last_db_played)
        new_sync = float(last_sync_mono)
    else:
        elapsed = db_val
        new_db = float(last_db_played)
        new_sync = float(now_mono)

    if duration_sec and duration_sec > 0:
        elapsed = min(float(duration_sec), elapsed)
    return elapsed, new_db, new_sync


def _track_identity(head: Optional[Dict[str, Any]]) -> Tuple[str, str, str]:
    if not isinstance(head, dict):
        return ("", "", "")
    return (
        str(head.get("vidid") or ""),
        str(head.get("queue_token") or ""),
        str(head.get("title") or ""),
    )


def _extract_retry_after(data: Dict[str, Any], err_desc: str) -> float:
    params = data.get("parameters")
    if isinstance(params, dict):
        try:
            ra = float(params.get("retry_after") or 0)
            if ra > 0:
                return ra
        except (TypeError, ValueError):
            pass
    m = _RETRY_AFTER_RE.search(err_desc or "")
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return 5.0


@dataclass
class LiveLyricsSession:
    chat_id: int
    message_id: int
    track_key: Tuple[str, str, str]
    data: LiveLyricsData
    duration_sec: int
    last_db_played: float = 0.0
    last_sync_mono: float = field(default_factory=time.monotonic)
    last_edit_mono: float = 0.0
    last_rendered_html: str = ""
    last_active_idx: Optional[int] = None
    last_paused: Optional[bool] = None
    stopped: bool = False
    dead: bool = False
    force_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: Optional[asyncio.Task] = None


_ACTIVE_SESSIONS: Dict[int, LiveLyricsSession] = {}


def get_active_session(chat_id: int) -> Optional[LiveLyricsSession]:
    return _ACTIVE_SESSIONS.get(int(chat_id))


async def _send_rich_lyrics_html(
    chat_id: int,
    html_builder: Callable[[str], str],
    *,
    reply_to_message_id: Optional[int] = None,
) -> Tuple[Optional[int], str]:
    """Send a Rich HTML lyrics card via Bot API `sendRichMessage`, trying v1/v2 attr modes."""
    from LakshmanMusic.utils import rich_ui

    if not rich_ui.is_rich_supported():
        return None, ""

    for attr_mode in rich_ui._ordered_music_attr_modes():
        rich_html = html_builder(attr_mode)
        payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "rich_message": {"html": rich_html},
        }
        if reply_to_message_id:
            payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        ok, data = await rich_ui._bot_api_post("sendRichMessage", payload)
        if not ok:
            err_desc = str(data.get("description") or data)
            err_low = err_desc.lower()
            if rich_ui._is_permanent_peer_error(err_low):
                return None, ""
            if "method not found" in err_low:
                rich_ui._RICH_SUPPORTED = False
                return None, ""
            if any(tok in err_low for tok in rich_ui._TRANSIENT_ERR_MARKERS):
                await asyncio.sleep(0.4)
                ok, data = await rich_ui._bot_api_post("sendRichMessage", payload)
        if ok:
            rich_ui._RICH_SUPPORTED = True
            rich_ui._MUSIC_CARD_ATTR_MODE = attr_mode
            result = data.get("result") or {}
            msg_id = int(result.get("message_id") or 0)
            if msg_id:
                return msg_id, rich_html
        else:
            LOGGER.warning(
                "sendRichMessage (live_lyrics attr=%s) rejected (chat=%s): %s",
                attr_mode,
                chat_id,
                str(data.get("description") or data),
            )
    return None, ""


async def _edit_rich_lyrics_html(
    session: LiveLyricsSession,
    html_builder: Callable[[str], str],
) -> Tuple[bool, float]:
    """Edit an active Rich HTML lyrics card in-place.

    Returns `(updated_ok, backoff_seconds)`. Marks `session.dead = True` if message was deleted.
    """
    from LakshmanMusic.utils import rich_ui

    if not rich_ui.is_rich_supported():
        session.dead = True
        return False, 0.0

    for attr_mode in rich_ui._ordered_music_attr_modes():
        rich_html = html_builder(attr_mode)
        ok, data = await rich_ui._bot_api_post(
            "editMessageText",
            {
                "chat_id": int(session.chat_id),
                "message_id": int(session.message_id),
                "rich_message": {"html": rich_html},
            },
        )
        err_desc = str(data.get("description") or data)
        err_low = err_desc.lower()
        if ok or ("not modified" in err_low):
            rich_ui._RICH_SUPPORTED = True
            rich_ui._MUSIC_CARD_ATTR_MODE = attr_mode
            session.last_rendered_html = rich_html
            return True, 0.0
        if any(tok in err_low for tok in _DEAD_MSG_MARKERS):
            session.dead = True
            return False, 0.0
        if "too many requests" in err_low or "429" in err_low:
            wait_s = _extract_retry_after(data, err_desc) + 1.0
            return False, wait_s
        if "method not found" in err_low:
            rich_ui._RICH_SUPPORTED = False
            session.dead = True
            return False, 0.0
        if any(tok in err_low for tok in rich_ui._TRANSIENT_ERR_MARKERS):
            return False, 2.5
        LOGGER.debug(
            "editMessageText (live_lyrics attr=%s) rejected (chat=%s msg=%s): %s",
            attr_mode,
            session.chat_id,
            session.message_id,
            err_desc,
        )
    return False, 0.0


async def _delete_message_safe(chat_id: int, message_id: int) -> None:
    from LakshmanMusic.utils import rich_ui

    try:
        await rich_ui._bot_api_post(
            "deleteMessage",
            {"chat_id": int(chat_id), "message_id": int(message_id)},
        )
    except Exception:
        pass


def _schedule_msg_delete(chat_id: int, message_id: int, delay: float = _ENDED_DELETE_DELAY) -> None:
    async def _del() -> None:
        await asyncio.sleep(max(0.0, float(delay)))
        await _delete_message_safe(chat_id, message_id)

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_del())
    except RuntimeError:
        pass


async def stop_live_lyrics_session(chat_id: int, *, delete_message: bool = True) -> bool:
    """Cancel and clean up any active live lyrics session for `chat_id`."""
    cid = int(chat_id)
    session = _ACTIVE_SESSIONS.pop(cid, None)
    if session is None:
        return False
    session.stopped = True
    session.force_event.set()
    task = session.task
    if task is not None and task is not asyncio.current_task() and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    if delete_message and not session.dead and session.message_id:
        await _delete_message_safe(cid, session.message_id)
    return True


async def refresh_live_lyrics_session(chat_id: int) -> bool:
    """Force an immediate re-sync tick on the active live lyrics session for `chat_id`."""
    cid = int(chat_id)
    session = _ACTIVE_SESSIONS.get(cid)
    if session is None or session.stopped or session.dead:
        return False
    session.last_edit_mono = 0.0
    session.last_active_idx = None
    session.force_event.set()
    return True


async def _run_live_lyrics_loop(session: LiveLyricsSession) -> None:
    from LakshmanMusic.misc import db
    from LakshmanMusic.utils.database import is_music_playing

    cid = session.chat_id
    try:
        while not session.stopped and not session.dead:
            session.force_event.clear()
            try:
                await asyncio.wait_for(session.force_event.wait(), timeout=_POLL_INTERVAL)
            except asyncio.TimeoutError:
                pass
            if session.stopped or session.dead:
                break

            playing = db.get(cid)
            if not playing:
                ended_note = "⏹ Playback stopped — lyrics closed."
                await _edit_rich_lyrics_html(
                    session,
                    lambda m: build_live_lyrics_rich_html(
                        session.data.title,
                        session.data.artist,
                        session.data.lines,
                        session.last_db_played,
                        session.duration_sec,
                        cid,
                        synced=session.data.synced,
                        ended_note=ended_note,
                        attr_mode=m,
                    ),
                )
                if not session.dead:
                    _schedule_msg_delete(cid, session.message_id, _ENDED_DELETE_DELAY)
                break

            head = playing[0]
            if _track_identity(head) != session.track_key:
                ended_note = "⏭ Track changed — tap 📝 Lyrics"
                await _edit_rich_lyrics_html(
                    session,
                    lambda m: build_live_lyrics_rich_html(
                        session.data.title,
                        session.data.artist,
                        session.data.lines,
                        session.last_db_played,
                        session.duration_sec,
                        cid,
                        synced=session.data.synced,
                        ended_note=ended_note,
                        attr_mode=m,
                    ),
                )
                if not session.dead:
                    _schedule_msg_delete(cid, session.message_id, _ENDED_DELETE_DELAY)
                break

            now = time.monotonic()
            try:
                is_playing = bool(await is_music_playing(cid))
            except Exception:
                is_playing = True
            paused = not is_playing

            db_played = float(head.get("played") or 0.0)
            elapsed, session.last_db_played, session.last_sync_mono = compute_effective_elapsed(
                db_played,
                session.last_db_played,
                session.last_sync_mono,
                now,
                is_playing=is_playing,
                duration_sec=session.duration_sec,
            )

            active_idx, _ = get_lyrics_window(session.data.lines, elapsed, window_size=5)
            since_last = now - session.last_edit_mono
            forced = session.last_edit_mono <= 0.0

            need_edit = False
            if forced:
                need_edit = True
            elif paused != session.last_paused:
                need_edit = True
            elif active_idx != session.last_active_idx and since_last >= _MIN_EDIT_INTERVAL:
                need_edit = True
            elif not paused and since_last >= _PROGRESS_ONLY_INTERVAL:
                need_edit = True

            if not need_edit:
                continue

            # Capture values for closure
            cur_elapsed = elapsed
            cur_paused = paused
            ok, backoff = await _edit_rich_lyrics_html(
                session,
                lambda m: build_live_lyrics_rich_html(
                    session.data.title,
                    session.data.artist,
                    session.data.lines,
                    cur_elapsed,
                    session.duration_sec,
                    cid,
                    synced=session.data.synced,
                    paused=cur_paused,
                    attr_mode=m,
                ),
            )
            if session.dead:
                break
            if ok:
                session.last_edit_mono = time.monotonic()
                session.last_active_idx = active_idx
                session.last_paused = paused
            elif backoff > 0:
                await asyncio.sleep(backoff)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        LOGGER.debug("Live lyrics loop stopped (chat=%s): %s", cid, exc)
    finally:
        if _ACTIVE_SESSIONS.get(cid) is session:
            _ACTIVE_SESSIONS.pop(cid, None)


async def start_live_lyrics_session(
    chat_id: int,
    head: Dict[str, Any],
    lyrics_data: LiveLyricsData,
    *,
    reply_to_message_id: Optional[int] = None,
) -> Optional[LiveLyricsSession]:
    """Open a new live-synced Rich HTML lyrics card for `chat_id` (replacing any old one)."""
    from LakshmanMusic.utils.database import is_music_playing

    cid = int(chat_id)
    await stop_live_lyrics_session(cid, delete_message=True)

    duration_sec = int(head.get("seconds") or lyrics_data.duration_sec or 0)
    db_played = max(0.0, float(head.get("played") or 0.0))
    try:
        is_playing = bool(await is_music_playing(cid))
    except Exception:
        is_playing = True
    paused = not is_playing

    active_idx, _ = get_lyrics_window(lyrics_data.lines, db_played, window_size=5)
    msg_id, initial_html = await _send_rich_lyrics_html(
        cid,
        lambda m: build_live_lyrics_rich_html(
            lyrics_data.title,
            lyrics_data.artist,
            lyrics_data.lines,
            db_played,
            duration_sec,
            cid,
            synced=lyrics_data.synced,
            paused=paused,
            attr_mode=m,
        ),
        reply_to_message_id=reply_to_message_id,
    )
    if not msg_id:
        return None

    now = time.monotonic()
    session = LiveLyricsSession(
        chat_id=cid,
        message_id=msg_id,
        track_key=_track_identity(head),
        data=lyrics_data,
        duration_sec=duration_sec,
        last_db_played=db_played,
        last_sync_mono=now,
        last_edit_mono=now,
        last_rendered_html=initial_html,
        last_active_idx=active_idx,
        last_paused=paused,
    )
    _ACTIVE_SESSIONS[cid] = session
    session.task = asyncio.create_task(_run_live_lyrics_loop(session))
    return session
