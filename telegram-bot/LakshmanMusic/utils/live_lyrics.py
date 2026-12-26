"""
Live-Synced Rich Message Lyrics Engine for LakshmanMusic.

Precision sync architecture:
- Uses `playback_clock.get_original_track_position()` anchored in `core/call.py`
  (millisecond-accurate, speed-scaled, `/seek`/`/pause`/`/resume` aware) with smooth
  fallback interpolation when a track predates a hot reload.
- Exact beat-scheduled wake-ups (`next_line_ts - effective_pos - lead_sec`) instead
  of coarse 1s polling.
- Dynamic edit RTT lead compensation (`ema_rtt * 0.5`) so each line renders right
  on the singer's beat.
- Adaptive sliding-window edit rate limiter (up to 18 edits/60s, 1.55s min gap,
  soft throttling + HTTP 429 `retry_after` backoff) — crisp fast choruses without
  flooding Telegram.
- 1-tap `⏪ -2s` / `+2s ⏩` live offset nudge buttons INSIDE the Rich bubble
  (remembered per `vidid`) to lock any YouTube MV intro or live recording.
"""

from __future__ import annotations

import asyncio
import bisect
import collections
import html
import logging
import os
import re
import time
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple

import httpx

LOGGER = logging.getLogger(__name__)

_LRC_LINE_TAG_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LRC_OFFSET_RE = re.compile(r"\[offset\s*:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_LRC_META_RE = re.compile(r"^\[(?:ar|ti|al|by|length|re|ve|id|au)\s*:[^\]]*\]\s*$", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z0-9]+")
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_BRACKET_RE = re.compile(r"(\([^)]*\)|\[[^\]]*\]|\{[^}]*\})")
_PIPE_SPLIT_RE = re.compile(r"\s*[|｜•]\s*")
_SEP_SPLIT_RE = re.compile(r"\s+(?:-|–|—|:)\s+")
_LEADING_QUOTED_RE = re.compile(r'^["“”\'‘’]([^"“”\'‘’]{2,80})["“”\'‘’]\s*(.*)$')
_TRAILING_FEAT_RE = re.compile(r"\s+(?:ft\.?|feat\.?|featuring)\s+.+$", re.IGNORECASE)
_TRAILING_TOPIC_RE = re.compile(r"\s*-\s*topic\s*$", re.IGNORECASE)
_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)")
_RETRY_AFTER_RE = re.compile(r"retry\s+after\s+(\d+(?:\.\d+)?)", re.IGNORECASE)

_BRACKET_NOISE_KEYWORDS = (
    "official", "video", "audio", "lyric", "lyrical", "full song", "full video",
    "hd", "4k", "8k", "uhd", "visualizer", "music video", "mv", "slowed",
    "reverb", "lofi", "lo-fi", "remix", "mashup", "status", "ringtone",
    "karaoke", "unplugged", "live", "cover", "explicit", "clean", "prod.",
    "feat.", "ft.", "starring", 'from "', "from '", "hindi", "punjabi", "tamil",
    "telugu", "malayalam", "kannada", "bengali", "bhojpuri", "english",
    "version", "extended", "original", "soundtrack", "ost", "bonus",
    "remastered", "animated", "8d", "bass boosted",
)

_BARE_NOISE_PHRASES_RE = re.compile(
    r"\b(?:"
    r"official\s+(?:music\s+|lyric(?:al)?\s+)?(?:video|audio|visualizer|mv)|"
    r"lyrical?\s+(?:video|audio|song)|"
    r"full\s+(?:audio|video|song|hd\s+video|4k\s+video)|"
    r"with\s+lyrics|slowed\s*[\+&/]\s*reverb|lofi\s+remix|lo-fi\s+remix|"
    r"whatsapp\s+status|(?:4k|8k|hd|uhd)\s+video|8d\s+audio|bass\s+boosted|"
    r"music\s+video|audio\s+song|video\s+song|visualizer"
    r")\b",
    re.IGNORECASE,
)

_LABEL_NOISE_RE = re.compile(
    r"\b(?:"
    r"t-?series|sony\s+music(?:\s+india)?|zee\s+music(?:\s+company)?|"
    r"yrf|yash\s+raj\s+films|saregama(?:\s+music)?|tips(?:\s+official|\s+music)?|"
    r"speed\s+records|desi\s+music\s+factory|white\s+hill\s+music|"
    r"times\s+music|eros\s+now|dharma\s+productions|vevo|"
    r"coke\s+studio|mtv\s+unplugged|youtube\s+audio"
    r")\b",
    re.IGNORECASE,
)

_INVALID_ARTIST_PREFIXES = ("requested by", "youtube", "unknown", "group ")
_MOVIE_RIGHT_RE = re.compile(r"^(?:from|movie|film|ost|season|album)\b", re.IGNORECASE)
_STYLE_TAG_NOISE = ("remix", "lofi", "lo-fi", "slowed", "karaoke", "instrumental", "cover")
_TEMPO_VARIANT_RE = re.compile(
    r"\b(?:slowed|reverb|lofi|lo-fi|nightcore|sped\s+up|speed\s+up|8d|chopped|screwed)\b",
    re.IGNORECASE,
)

_CACHE_TTL_HIT = 1800.0  # 30 minutes
_CACHE_TTL_MISS = 45.0   # 45 seconds (fast recovery after transient errors)
_CACHE_MAX_SIZE = 400

_MIN_EDIT_GAP = 1.55
_SOFT_EDIT_GAP = 2.8
_RATE_WINDOW_SEC = 60.0
_MAX_EDITS_PER_WINDOW = 18
_SOFT_THRESHOLD = 14
_PROGRESS_ONLY_INTERVAL = 14.0
_MAX_WAKE_SLEEP = 0.85
_MIN_WAKE_SLEEP = 0.08
_ENDED_DELETE_DELAY = 12.0
_HTTP_TIMEOUT = 4.8
_EXACT_GET_TIMEOUT = 3.5
_OVH_TIMEOUT = 3.8
_SPONSORBLOCK_TIMEOUT = 1.3
_FFMPEG_SILENCE_TIMEOUT = 1.4
_OFFSET_MIN = -30.0
_OFFSET_MAX = 30.0
_USER_AGENT = "LakshmanMusicBot/1.0 (+https://t.me)"

_DEAD_MSG_MARKERS = (
    "message to edit not found",
    "message can't be edited",
    "message_id_invalid",
)

# cache_key -> (expires_at, Optional[LiveLyricsData])
_LYRICS_CACHE: Dict[str, Tuple[float, Optional["LiveLyricsData"]]] = {}
# vidid -> user-tuned sync offset in seconds (bounded LRU-like dict)
_TRACK_OFFSET_CACHE: Dict[str, float] = {}
_OFFSET_CACHE_MAX = 150


@dataclass
class CleanedTrackMeta:
    track_name: str
    artist_name: str
    alternate_track_names: List[str] = field(default_factory=list)
    pipe_artist_hints: List[str] = field(default_factory=list)
    queries: List[str] = field(default_factory=list)


@dataclass
class LiveLyricsData:
    title: str
    artist: str
    lines: List[Tuple[float, str]]
    synced: bool
    duration_sec: int = 0
    source: str = "lrclib"
    auto_offset_sec: float = 0.0
    auto_tempo_ratio: float = 1.0
    auto_sync_reason: str = "exact"


class _EditRateLimiter:
    """Adaptive sliding-window limiter allowing crisp chorus bursts while staying safely under Telegram 429."""

    def __init__(
        self,
        *,
        min_gap: float = _MIN_EDIT_GAP,
        soft_gap: float = _SOFT_EDIT_GAP,
        window_sec: float = _RATE_WINDOW_SEC,
        max_per_window: int = _MAX_EDITS_PER_WINDOW,
        soft_threshold: int = _SOFT_THRESHOLD,
    ) -> None:
        self.min_gap = float(min_gap)
        self.soft_gap = float(soft_gap)
        self.window_sec = float(window_sec)
        self.max_per_window = int(max_per_window)
        self.soft_threshold = int(soft_threshold)
        self._stamps: Deque[float] = collections.deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_sec
        while self._stamps and self._stamps[0] <= cutoff:
            self._stamps.popleft()

    def can_edit_in(self, now: float) -> float:
        """Return seconds until next edit is allowed (`0.0` means ready right now)."""
        self._prune(now)
        if not self._stamps:
            return 0.0
        gap = self.soft_gap if len(self._stamps) >= self.soft_threshold else self.min_gap
        wait_gap = (self._stamps[-1] + gap) - now
        wait_win = 0.0
        if len(self._stamps) >= self.max_per_window:
            wait_win = (self._stamps[0] + self.window_sec) - now
        return max(0.0, wait_gap, wait_win)

    def record(self, now: float) -> None:
        self._prune(now)
        self._stamps.append(now)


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


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _strip_symbols_and_zw(text: str) -> str:
    s = _ZERO_WIDTH_RE.sub("", str(text or ""))
    # Keep letters (all scripts), combining marks, digits, whitespace, and useful punctuation
    cleaned_chars: List[str] = []
    for ch in s:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "M", "N", "Z") or ch in " -–—:|｜•'\"“”‘’()[]{},.&+!?/":
            cleaned_chars.append(ch)
        else:
            cleaned_chars.append(" ")
    return re.sub(r"\s+", " ", "".join(cleaned_chars)).strip()


def _norm_words(text: str) -> set[str]:
    ascii_low = _strip_accents(text).lower()
    return {tok for tok in _WORD_RE.findall(ascii_low) if len(tok) >= 2}


def _token_overlap(a: str, b: str) -> float:
    ta = _norm_words(a)
    tb = _norm_words(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(max(len(ta), len(tb)))


def _strip_noise_segments(text: str) -> str:
    def _replace_bracket(match: re.Match) -> str:
        inner = match.group(0)[1:-1].lower()
        if any(kw in inner for kw in _BRACKET_NOISE_KEYWORDS):
            return " "
        return match.group(0)

    out = _BRACKET_RE.sub(_replace_bracket, str(text or ""))
    out = _BARE_NOISE_PHRASES_RE.sub(" ", out)
    out = _LABEL_NOISE_RE.sub(" ", out)
    out = re.sub(r'["“”]+', '"', out)
    out = re.sub(r"\s+", " ", out).strip(" -–—:|｜•,.")
    return out


def _clean_artist(raw_artist: str) -> str:
    a = _strip_symbols_and_zw(raw_artist)
    a = _TRAILING_TOPIC_RE.sub("", a).strip()
    a = _LABEL_NOISE_RE.sub(" ", a)
    a = re.sub(r"\s+", " ", a).strip(" -–—:|｜•,.")
    low = a.lower()
    if not a or low == "member" or any(low.startswith(p) for p in _INVALID_ARTIST_PREFIXES):
        return ""
    return a


def clean_track_metadata(raw_title: str, raw_artist: str = "") -> CleanedTrackMeta:
    """Clean noisy YouTube/Bollywood titles and build up to 6 ordered lyric search queries."""
    base = _strip_symbols_and_zw(raw_title)
    artist_name = _clean_artist(raw_artist)
    alternate_names: List[str] = []
    pipe_artist_hints: List[str] = []

    def _add_alt(val: str) -> None:
        v = _strip_noise_segments(val).strip(" '\"“”‘’-–—:|｜•,.")
        if len(v) >= 2 and v.lower() != track_name.lower():
            if not any(v.lower() == x.lower() for x in alternate_names):
                alternate_names.append(v)

    def _add_hint(val: str) -> None:
        v = _LABEL_NOISE_RE.sub(" ", val).strip(" '\"“”‘’-–—:|｜•,.")
        if len(v) < 3 or len(v) > 32:
            return
        if v.isdigit():
            return
        low = v.lower()
        if any(kw in low for kw in _BRACKET_NOISE_KEYWORDS):
            return
        if not any(low == h.lower() for h in pipe_artist_hints) and len(pipe_artist_hints) < 3:
            pipe_artist_hints.append(v)

    # Extract pipe artist hints from trailing `|`, `｜`, `•` segments (reverse scan)
    pipe_parts = [p.strip() for p in _PIPE_SPLIT_RE.split(base) if p.strip()]
    if len(pipe_parts) > 1:
        for seg in reversed(pipe_parts[1:]):
            clean_seg = _strip_noise_segments(seg)
            if not clean_seg:
                continue
            for sub in re.split(r"\s*[,&]\s*", clean_seg):
                _add_hint(sub)
        primary_raw = pipe_parts[0]
    else:
        primary_raw = base

    # Check leading quoted title e.g. `"Tum Hi Ho" Aashiqui 2 Full Song` -> `Tum Hi Ho`
    quoted_title = ""
    m_quote = _LEADING_QUOTED_RE.match(primary_raw.strip())
    if m_quote:
        quoted_title = _strip_noise_segments(m_quote.group(1)).strip(" '\"“”‘’")

    primary = _strip_noise_segments(primary_raw)
    track_name = primary

    # Handle `A - B` / `A – B` / `A — B` / `A : B`
    sep_parts = [p.strip() for p in _SEP_SPLIT_RE.split(primary, maxsplit=1) if p.strip()]
    if len(sep_parts) == 2:
        left, right = sep_parts
        left_clean = _strip_noise_segments(left)
        right_clean = _strip_noise_segments(right)
        if left_clean and right_clean:
            left_words = _norm_words(left_clean)
            right_words = _norm_words(right_clean)
            artist_words = _norm_words(artist_name)
            if not artist_name and _MOVIE_RIGHT_RE.match(right_clean):
                track_name = left_clean
            elif artist_words and (left_words and left_words == artist_words or _token_overlap(left_clean, artist_name) >= 0.7):
                track_name = right_clean
            elif artist_words and (right_words and right_words == artist_words or _token_overlap(right_clean, artist_name) >= 0.7):
                track_name = left_clean
            elif not artist_name:
                # Keep both halves so Western "Artist - Song" AND Bollywood "Song - Movie" work
                artist_name = _clean_artist(left_clean)
                track_name = right_clean
                _add_alt(left_clean)
            else:
                track_name = left_clean
                _add_alt(right_clean)

    # Strip trailing ft./feat./featuring from track_name (keep stripped form as alternate if changed)
    stripped_feat = _TRAILING_FEAT_RE.sub("", track_name).strip(" -–—:|｜•,.")
    if stripped_feat and stripped_feat.lower() != track_name.lower():
        if len(stripped_feat) >= 2:
            old_track = track_name
            track_name = stripped_feat
            _add_alt(old_track)

    # Promote leading quoted title if primary is noisy/longer
    if quoted_title and len(quoted_title) >= 2:
        q_low = quoted_title.lower()
        t_unquoted = re.sub(r'["“”\'‘’]', "", track_name).strip()
        t_low = t_unquoted.lower()
        if (t_low.startswith(q_low) and len(t_unquoted) > len(quoted_title) + 2) or (
            not t_low and quoted_title
        ):
            old_long = t_unquoted
            track_name = quoted_title
            _add_alt(old_long)
        elif q_low != t_low:
            _add_alt(quoted_title)

    # Fallback if aggressive cleaning left an empty title
    if not track_name:
        track_name = _strip_symbols_and_zw(raw_title).strip(" '\"“”‘’") or str(raw_title or "").strip()

    # Build up to 6 unique ordered search queries
    queries: List[str] = []
    seen_q: set[str] = set()

    def _add_query(q: str) -> None:
        qn = re.sub(r"\s+", " ", str(q or "")).strip()
        if len(qn) < 2:
            return
        low = qn.lower()
        if low not in seen_q and len(queries) < 6:
            seen_q.add(low)
            queries.append(qn)

    if artist_name:
        _add_query(f"{track_name} {artist_name}")
    if alternate_names:
        alt0 = alternate_names[0]
        if pipe_artist_hints:
            _add_query(f"{alt0} {pipe_artist_hints[0]}")
        _add_query(alt0)
    if pipe_artist_hints:
        _add_query(f"{track_name} {pipe_artist_hints[0]}")
    _add_query(track_name)
    words = track_name.split()
    if len(words) > 4:
        _add_query(" ".join(words[:4]))

    return CleanedTrackMeta(
        track_name=track_name,
        artist_name=artist_name,
        alternate_track_names=alternate_names,
        pipe_artist_hints=pipe_artist_hints,
        queries=queries,
    )


def parse_lrc(lrc_text: str) -> List[Tuple[float, str]]:
    """Parse LRC synced lyrics text into sorted `(timestamp_sec, line_text)` tuples.

    Supports `[mm:ss.xx]`, `[mm:ss.xxx]`, `[mm:ss]`, multiple timestamps per line,
    and guarded `[offset:+/-ms]` (`|ms| <= 60000`).
    """
    raw = str(lrc_text or "")
    if not raw.strip():
        return []

    offset_sec = 0.0
    m_off = _LRC_OFFSET_RE.search(raw)
    if m_off:
        try:
            offset_ms = int(m_off.group(1))
            if abs(offset_ms) <= 60000:
                # +ms shifts lyrics earlier, -ms delays later
                offset_sec = -(offset_ms / 1000.0)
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
            ts = max(0.0, minutes * 60.0 + seconds + frac + offset_sec)
            entries.append((round(ts, 2), text))

    entries.sort(key=lambda item: item[0])
    deduped: List[Tuple[float, str]] = []
    for item in entries:
        if deduped and abs(deduped[-1][0] - item[0]) < 0.05 and deduped[-1][1] == item[1]:
            continue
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
        return [(round(start_ts, 2), raw_lines[0])]
    step = span / len(raw_lines)
    return [(round(start_ts + idx * step, 2), line) for idx, line in enumerate(raw_lines)]


def score_lrclib_candidate(
    item: Dict[str, Any],
    clean_title: str,
    target_duration: int = 0,
    query_artist: str = "",
    *,
    alternate_titles: Sequence[str] = (),
    pipe_artist_hints: Sequence[str] = (),
) -> float:
    """Rank an `lrclib.net` candidate using accent-normalized overlap, duration fit, and stub filtering."""
    if not isinstance(item, dict) or item.get("instrumental"):
        return -999.0

    synced_raw = str(item.get("syncedLyrics") or "").strip()
    plain_raw = str(item.get("plainLyrics") or "").strip()
    parsed_synced = parse_lrc(synced_raw) if synced_raw else []
    has_synced = len(parsed_synced) >= 3
    has_plain = len(plain_raw) > 20
    if not has_synced and not has_plain:
        return -200.0

    c_title = str(item.get("trackName") or item.get("name") or "").strip()
    c_artist = str(item.get("artistName") or "").strip()

    title_candidates = [clean_title, *alternate_titles]
    title_ov = max((_token_overlap(t, c_title) for t in title_candidates if t), default=0.0)

    artist_candidates = [query_artist, *pipe_artist_hints]
    artist_ov = max((_token_overlap(a, c_artist) for a in artist_candidates if a), default=0.0)

    if title_ov == 0.0 and artist_ov == 0.0:
        return -150.0

    score = 100.0 if has_synced else 42.0
    if has_synced and len(parsed_synced) < 6:
        score -= 40.0
    elif has_synced and len(parsed_synced) >= 12:
        score += 8.0

    score += title_ov * 55.0
    score += artist_ov * 28.0

    t_low = clean_title.lower()
    c_low = c_title.lower()
    if any(tag in c_low and tag not in t_low for tag in _STYLE_TAG_NOISE):
        score -= 16.0

    try:
        cand_dur = float(item.get("duration") or 0)
    except (TypeError, ValueError):
        cand_dur = 0.0

    if target_duration and target_duration > 10 and cand_dur > 10:
        diff = abs(cand_dur - float(target_duration))
        if diff <= 4:
            score += 36.0
        elif diff <= 10:
            score += 22.0
        elif diff <= 20:
            score += 8.0
        elif diff > 75:
            score -= 32.0
        elif diff > 35:
            score -= 14.0

    return round(score, 2)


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


def _remember_track_offset(vidid: str, offset_sec: float) -> None:
    key = str(vidid or "").strip()
    if not key or key in ("telegram", "soundcloud", "live"):
        return
    if abs(offset_sec) < 0.01:
        _TRACK_OFFSET_CACHE.pop(key, None)
        return
    if len(_TRACK_OFFSET_CACHE) >= _OFFSET_CACHE_MAX and key not in _TRACK_OFFSET_CACHE:
        _TRACK_OFFSET_CACHE.pop(next(iter(_TRACK_OFFSET_CACHE)), None)
    _TRACK_OFFSET_CACHE[key] = round(float(offset_sec), 2)


def _get_saved_track_offset(vidid: str) -> float:
    key = str(vidid or "").strip()
    if not key:
        return 0.0
    return float(_TRACK_OFFSET_CACHE.get(key, 0.0))


async def fetch_sponsorblock_intro(
    vidid: str,
    http_client: httpx.AsyncClient,
) -> Optional[float]:
    """Return non-music intro end timestamp (seconds) from SponsorBlock, or None."""
    vid = str(vidid or "").strip()
    if not _YT_ID_RE.match(vid):
        return None
    try:
        resp = await http_client.get(
            "https://sponsor.ajay.app/api/skipSegments",
            params={"videoID": vid, "category": "music_offtopic"},
            timeout=_SPONSORBLOCK_TIMEOUT,
        )
        if resp.status_code != 200:
            return None
        segs = resp.json()
        if not isinstance(segs, list):
            return None
        for seg in segs:
            if not isinstance(seg, dict):
                continue
            bounds = seg.get("segment")
            if isinstance(bounds, list) and len(bounds) >= 2:
                start = float(bounds[0] or 0.0)
                end = float(bounds[1] or 0.0)
                if start <= 4.0 and 1.5 <= end <= 75.0:
                    return round(end, 2)
    except Exception as exc:
        LOGGER.debug("SponsorBlock intro check failed (%s): %s", vid, exc)
    return None


async def detect_leading_silence(audio_path: str) -> Optional[float]:
    """Detect leading audio silence (seconds) via ffmpeg silencedetect on a local cached file."""
    path = str(audio_path or "").strip()
    if not path or not os.path.isfile(path):
        return None
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-hide_banner",
            "-t", "28",
            "-i", path,
            "-af", "silencedetect=n=-38dB:d=1.4",
            "-f", "null",
            "-",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=_FFMPEG_SILENCE_TIMEOUT)
        text = stderr.decode("utf-8", errors="ignore")
        m_start = _SILENCE_START_RE.search(text)
        m_end = _SILENCE_END_RE.search(text)
        if m_start and m_end:
            start = float(m_start.group(1))
            end = float(m_end.group(1))
            if start <= 1.2 and 1.8 <= end <= 25.0:
                return round(end, 2)
    except asyncio.TimeoutError:
        if proc is not None:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
    except Exception as exc:
        LOGGER.debug("FFmpeg leading silence detection skipped (%s): %s", path, exc)
    return None


def compute_auto_alignment(
    raw_title: str,
    lines: Sequence[Tuple[float, str]],
    playing_dur: int,
    matched_dur: int,
    intro_end: Optional[float] = None,
    silence_end: Optional[float] = None,
) -> Tuple[float, float, str]:
    """Compute `(auto_offset_sec, auto_tempo_ratio, auto_sync_reason)` for synced lyrics."""
    if not lines:
        return 0.0, 1.0, "exact"

    p_dur = float(playing_dur or 0)
    m_dur = float(matched_dur or 0)
    first_lyric = float(lines[0][0])

    # 1. Tempo variant (slowed/reverb/lofi/nightcore/sped up/8d)
    if _TEMPO_VARIANT_RE.search(str(raw_title or "")) and p_dur > 45 and m_dur > 45:
        ratio = m_dur / p_dur
        if (0.62 <= ratio <= 0.94) or (1.06 <= ratio <= 1.48):
            return 0.0, round(ratio, 4), "tempo"

    # 2. SponsorBlock non-music intro
    if intro_end is not None and intro_end >= 1.5:
        if p_dur == 0 or (first_lyric + intro_end < p_dur - 15.0):
            return -round(intro_end, 1), 1.0, "intro"

    # 3. FFmpeg leading silence
    if silence_end is not None and silence_end >= 1.8:
        extra_vs_studio = (p_dur - m_dur) if (p_dur > 0 and m_dur > 0) else silence_end
        if extra_vs_studio >= silence_end - 2.0:
            return -round(silence_end, 1), 1.0, "silence"

    return 0.0, 1.0, "exact"


async def _fetch_lyrics_ovh(
    http_client: httpx.AsyncClient,
    pairs: Sequence[Tuple[str, str]],
) -> Optional[Tuple[str, str, str]]:
    """Fallback plain lyrics fetch from api.lyrics.ovh. Returns `(lyrics, title, artist)`."""
    seen: set[Tuple[str, str]] = set()
    for artist, title in pairs:
        a = str(artist or "").strip()
        t = str(title or "").strip()
        if not a or not t:
            continue
        sig = (a.lower(), t.lower())
        if sig in seen:
            continue
        seen.add(sig)
        if len(seen) > 2:
            break
        url = f"https://api.lyrics.ovh/v1/{urllib.parse.quote(a, safe='')}/{urllib.parse.quote(t, safe='')}"
        try:
            resp = await http_client.get(url, timeout=_OVH_TIMEOUT)
            if resp.status_code != 200:
                continue
            payload = resp.json()
            text = str((payload or {}).get("lyrics") or "").strip()
            if len(text) > 25:
                return text, t, a
        except Exception as exc:
            LOGGER.debug("Lyrics.ovh fallback failed (%s - %s): %s", a, t, exc)
    return None


def _lrclib_dedupe_key(item: Dict[str, Any]) -> str:
    rid = item.get("id")
    if rid is not None:
        return f"id:{rid}"
    return (
        f"{str(item.get('trackName') or item.get('name') or '').strip().lower()}|"
        f"{str(item.get('artistName') or '').strip().lower()}|"
        f"{int(round(float(item.get('duration') or 0)))}"
    )


async def fetch_live_lyrics(
    title: str,
    artist: str = "",
    duration_sec: int = 0,
    *,
    vidid: str = "",
    audio_path: str = "",
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[LiveLyricsData]:
    """Multi-source lyrics waterfall (LRCLIB exact + parallel fuzzy -> Lyrics.ovh) with auto-alignment."""
    raw_title = str(title or "").strip()
    if not raw_title:
        return None

    meta = clean_track_metadata(raw_title, artist)
    q_title = meta.track_name
    q_artist = meta.artist_name
    alt0 = meta.alternate_track_names[0] if meta.alternate_track_names else ""
    vid = str(vidid or "").strip()

    # queue.py subtracts 3s from track duration; add back 3s for exact LRCLIB duration match
    target_dur = int(duration_sec or 0)
    match_dur = (target_dur + 3) if target_dur > 10 else target_dur

    cache_key = (
        f"{vid}|{q_title.lower()}|{q_artist.lower()}|"
        f"{alt0.lower()}|{round(match_dur / 10)}"
    )
    hit, cached = _cache_get(cache_key)
    if hit:
        return cached

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=_HTTP_TIMEOUT,
        headers={"User-Agent": _USER_AGENT},
        follow_redirects=True,
    )
    try:
        # Start non-blocking auto-alignment checks concurrently with lyrics lookup
        align_tasks: List[asyncio.Future] = []
        intro_task = (
            asyncio.create_task(fetch_sponsorblock_intro(vid, client))
            if _YT_ID_RE.match(vid)
            else None
        )
        silence_task = (
            asyncio.create_task(detect_leading_silence(audio_path))
            if audio_path and os.path.isfile(audio_path)
            else None
        )
        if intro_task:
            align_tasks.append(intro_task)
        if silence_task:
            align_tasks.append(silence_task)

        exact_record: Optional[Dict[str, Any]] = None
        if q_artist:
            try:
                exact_params: Dict[str, Any] = {
                    "track_name": q_title,
                    "artist_name": q_artist,
                }
                if match_dur > 10:
                    exact_params["duration"] = match_dur
                resp = await client.get(
                    "https://lrclib.net/api/get",
                    params=exact_params,
                    timeout=_EXACT_GET_TIMEOUT,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, dict) and not data.get("instrumental"):
                        s_raw = str(data.get("syncedLyrics") or "").strip()
                        p_raw = str(data.get("plainLyrics") or "").strip()
                        if len(parse_lrc(s_raw)) >= 3 or len(p_raw) > 20:
                            exact_record = data
            except Exception as exc:
                LOGGER.debug("LRCLIB exact get failed (%s - %s): %s", q_artist, q_title, exc)

        exact_is_good_synced = False
        if exact_record:
            s_ok = len(parse_lrc(str(exact_record.get("syncedLyrics") or ""))) >= 3
            try:
                edur = float(exact_record.get("duration") or 0)
            except (TypeError, ValueError):
                edur = 0.0
            dur_ok = (match_dur <= 10 or edur <= 10 or abs(edur - match_dur) <= 8)
            exact_is_good_synced = s_ok and dur_ok

        best_item: Optional[Dict[str, Any]] = exact_record
        if not exact_is_good_synced:
            search_calls: List[Tuple[str, Dict[str, str]]] = []
            for q in meta.queries[:4]:
                search_calls.append(("https://lrclib.net/api/search", {"q": q}))
            search_calls.append(("https://lrclib.net/api/search", {"track_name": q_title}))
            if alt0:
                search_calls.append(("https://lrclib.net/api/search", {"track_name": alt0}))

            async def _do_search(url: str, params: Dict[str, str]) -> List[Dict[str, Any]]:
                try:
                    r = await client.get(url, params=params, timeout=_HTTP_TIMEOUT)
                    if r.status_code != 200:
                        return []
                    body = r.json()
                    return [x for x in body if isinstance(x, dict)] if isinstance(body, list) else []
                except Exception as exc:
                    LOGGER.debug("LRCLIB search failed (%s): %s", params, exc)
                    return []

            gathered = await asyncio.gather(
                *(_do_search(u, p) for u, p in search_calls),
                return_exceptions=True,
            )

            merged: Dict[str, Dict[str, Any]] = {}
            if exact_record:
                merged[_lrclib_dedupe_key(exact_record)] = exact_record
            for batch in gathered:
                if not isinstance(batch, list):
                    continue
                for item in batch:
                    merged.setdefault(_lrclib_dedupe_key(item), item)

            top_item: Optional[Dict[str, Any]] = None
            top_score = -999.0
            for item in merged.values():
                sc = score_lrclib_candidate(
                    item,
                    q_title,
                    match_dur,
                    q_artist,
                    alternate_titles=meta.alternate_track_names,
                    pipe_artist_hints=meta.pipe_artist_hints,
                )
                if sc > top_score:
                    top_score = sc
                    top_item = item

            if top_item is not None and top_score > 0:
                top_synced = len(parse_lrc(str(top_item.get("syncedLyrics") or ""))) >= 3
                if not exact_record or top_synced:
                    best_item = top_item

        # Stage 2: Plain lyrics fallback via Lyrics.ovh if LRCLIB missed completely
        ovh_result: Optional[Tuple[str, str, str]] = None
        if not best_item:
            ovh_pairs: List[Tuple[str, str]] = []
            if q_artist:
                ovh_pairs.append((q_artist, q_title))
            if meta.pipe_artist_hints:
                ovh_pairs.append((meta.pipe_artist_hints[0], alt0 or q_title))
            if ovh_pairs:
                ovh_result = await _fetch_lyrics_ovh(client, ovh_pairs)

        # Gather background alignment results (never block long)
        intro_end: Optional[float] = None
        silence_end: Optional[float] = None
        if align_tasks:
            done_align = await asyncio.gather(*align_tasks, return_exceptions=True)
            idx = 0
            if intro_task:
                val = done_align[idx]
                intro_end = val if isinstance(val, (int, float)) else None
                idx += 1
            if silence_task:
                val = done_align[idx]
                silence_end = val if isinstance(val, (int, float)) else None
    finally:
        if owns_client:
            try:
                await client.aclose()
            except Exception:
                pass

    lines: List[Tuple[float, str]] = []
    synced = False
    found_title = q_title
    found_artist = q_artist
    found_dur = match_dur
    source = "none"

    if best_item:
        synced_raw = str(best_item.get("syncedLyrics") or "").strip()
        plain_raw = str(best_item.get("plainLyrics") or "").strip()
        found_title = str(best_item.get("trackName") or best_item.get("name") or q_title).strip()
        found_artist = str(best_item.get("artistName") or q_artist or "").strip()
        try:
            found_dur = int(round(float(best_item.get("duration") or 0))) or match_dur
        except (TypeError, ValueError):
            found_dur = match_dur
        if synced_raw:
            parsed = parse_lrc(synced_raw)
            if len(parsed) >= 3:
                lines = parsed
                synced = True
        if not lines and plain_raw:
            lines = build_estimated_lines(plain_raw, found_dur or match_dur)
            synced = False
        source = "lrclib"
    elif ovh_result:
        plain_text, ovh_title, ovh_artist = ovh_result
        found_title = ovh_title
        found_artist = ovh_artist
        found_dur = match_dur
        lines = build_estimated_lines(plain_text, match_dur)
        synced = False
        source = "lyrics_ovh"

    if not lines:
        _cache_set(cache_key, None)
        return None

    auto_offset_sec = 0.0
    auto_tempo_ratio = 1.0
    auto_sync_reason = "exact"
    if synced:
        auto_offset_sec, auto_tempo_ratio, auto_sync_reason = compute_auto_alignment(
            raw_title,
            lines,
            match_dur,
            found_dur,
            intro_end=intro_end,
            silence_end=silence_end,
        )

    result_data = LiveLyricsData(
        title=found_title,
        artist=found_artist,
        lines=lines,
        synced=synced,
        duration_sec=found_dur,
        source=source,
        auto_offset_sec=auto_offset_sec,
        auto_tempo_ratio=auto_tempo_ratio,
        auto_sync_reason=auto_sync_reason,
    )
    _cache_set(cache_key, result_data)
    return result_data


def get_lyrics_window(
    lines: Sequence[Tuple[float, str]],
    elapsed_sec: float,
    window_size: int = 5,
) -> Tuple[int, List[Tuple[int, str]]]:
    """Return `(active_idx, window_lines)` for the current playback position."""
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


def compute_next_wake_delay(
    lines: Sequence[Tuple[float, str]],
    effective_pos: float,
    *,
    paused: bool = False,
    min_sleep: float = _MIN_WAKE_SLEEP,
    max_sleep: float = _MAX_WAKE_SLEEP,
) -> float:
    """Calculate exact sleep duration until the next lyric line transition."""
    if paused or not lines:
        return float(max_sleep)
    timestamps = [float(item[0]) for item in lines]
    next_idx = bisect.bisect_right(timestamps, max(0.0, float(effective_pos)))
    if next_idx >= len(timestamps):
        return float(max_sleep)
    delta = timestamps[next_idx] - max(0.0, float(effective_pos))
    return max(float(min_sleep), min(float(max_sleep), delta))


def compute_lead_seconds(ema_rtt: float) -> float:
    """Estimate half-RTT network lead so edits land right as the singer starts the line."""
    return max(0.12, min(0.70, float(ema_rtt) * 0.5))


def _format_offset_badge(offset_sec: float) -> str:
    val = int(round(float(offset_sec or 0.0)))
    if val == 0:
        return ""
    return f" • {val:+d}s"


def _format_sync_badge(
    synced: bool,
    paused: bool,
    offset_sec: float,
    auto_offset_sec: float = 0.0,
    auto_tempo_ratio: float = 1.0,
    auto_sync_reason: str = "exact",
) -> str:
    if paused:
        base = "⏸ PAUSED"
    elif synced:
        base = "LIVE SYNC"
    else:
        base = "EST. SYNC"
    user_off = _format_offset_badge(offset_sec)
    if user_off:
        return f"{base}{user_off}"
    if auto_sync_reason == "tempo" and abs(auto_tempo_ratio - 1.0) >= 0.02:
        return f"{base} • {auto_tempo_ratio:.2f}x"
    if auto_sync_reason in ("intro", "silence") and abs(auto_offset_sec) >= 1.0:
        return f"{base} • AUTO {auto_offset_sec:+.0f}s"
    return base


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
    offset_sec: float = 0.0,
    auto_offset_sec: float = 0.0,
    auto_tempo_ratio: float = 1.0,
    auto_sync_reason: str = "exact",
    clock_sec: Optional[float] = None,
    ended_note: Optional[str] = None,
    window_size: int = 5,
    attr_mode: str = "v1",
) -> str:
    """Build a Bot API 10.1–10.4 Rich HTML Live Lyrics card with ALL buttons inside the bubble."""
    safe_title = html.escape(str(title or "Now Playing").strip()[:72], quote=False)
    safe_artist = html.escape(str(artist or "").strip()[:48], quote=False)

    if ended_note:
        badge = "ENDED"
    else:
        badge = _format_sync_badge(
            synced,
            paused,
            offset_sec,
            auto_offset_sec=auto_offset_sec,
            auto_tempo_ratio=auto_tempo_ratio,
            auto_sync_reason=auto_sync_reason,
        )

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
        raw_clock = elapsed_sec if clock_sec is None else clock_sec
        cur_val = min(float(dur_val), max(0.0, float(raw_clock))) if dur_val > 0 else max(0.0, float(raw_clock))
        ts_label = f"{_fmt_mmss(cur_val)} / {_fmt_mmss(dur_val)}" if dur_val > 0 else _fmt_mmss(cur_val)
        bar = _progress_bar(cur_val, float(dur_val), width=10)
        parts.append(f"<blockquote>⏱ <code>{ts_label}</code> • <code>{bar}</code></blockquote>")

    cid = int(chat_id)
    if attr_mode == "v2":
        btn_back = f'<tg-button style="primary" callback_data="LyricsShift|{cid}|-2">⏪ -2s</tg-button>'
        btn_sync = f'<tg-button style="success" callback_data="LyricsRefresh|{cid}">🔄</tg-button>'
        btn_fwd = f'<tg-button style="primary" callback_data="LyricsShift|{cid}|2">+2s ⏩</tg-button>'
        btn_close = f'<tg-button style="danger" callback_data="LyricsClose|{cid}">✖</tg-button>'
    else:
        btn_back = f'<tg-button type="callback_data" style="primary" data="LyricsShift|{cid}|-2">⏪ -2s</tg-button>'
        btn_sync = f'<tg-button type="callback_data" style="success" data="LyricsRefresh|{cid}">🔄</tg-button>'
        btn_fwd = f'<tg-button type="callback_data" style="primary" data="LyricsShift|{cid}|2">+2s ⏩</tg-button>'
        btn_close = f'<tg-button type="callback_data" style="danger" data="LyricsClose|{cid}">✖</tg-button>'

    if ended_note:
        parts.append(f'<tg-button-row align="center">{btn_close}</tg-button-row>')
    else:
        parts.append(f'<tg-button-row align="center">{btn_back}{btn_sync}{btn_fwd}{btn_close}</tg-button-row>')

    return "\n".join(parts)


def compute_effective_elapsed(
    db_played: float,
    last_db_played: float,
    last_sync_mono: float,
    now_mono: float,
    *,
    is_playing: bool,
    duration_sec: int = 0,
    speed: float = 1.0,
) -> Tuple[float, float, float]:
    """Fallback smooth elapsed estimator when `playback_clock` has no anchor for a chat."""
    db_val = max(0.0, float(db_played or 0.0))
    if abs(db_val - float(last_db_played)) > 0.001:
        stream_sec = db_val
        new_db = db_val
        new_sync = float(now_mono)
    elif is_playing:
        stream_sec = db_val + max(0.0, float(now_mono) - float(last_sync_mono))
        new_db = float(last_db_played)
        new_sync = float(last_sync_mono)
    else:
        stream_sec = db_val
        new_db = float(last_db_played)
        new_sync = float(now_mono)

    eff_speed = float(speed or 1.0)
    if eff_speed <= 0.1 or eff_speed > 4.0:
        eff_speed = 1.0
    orig_sec = stream_sec * eff_speed
    if duration_sec and duration_sec > 0:
        orig_sec = min(float(duration_sec), orig_sec)
    return orig_sec, new_db, new_sync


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
    offset_sec: float = 0.0
    ema_rtt: float = 0.30
    last_db_played: float = 0.0
    last_sync_mono: float = field(default_factory=time.monotonic)
    last_edit_mono: float = 0.0
    last_rendered_html: str = ""
    last_active_idx: Optional[int] = None
    last_paused: Optional[bool] = None
    last_offset_rendered: Optional[float] = None
    force_immediate: bool = False
    stopped: bool = False
    dead: bool = False
    limiter: _EditRateLimiter = field(default_factory=_EditRateLimiter)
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
) -> Tuple[Optional[int], str, float]:
    """Send a Rich HTML lyrics card via Bot API `sendRichMessage`. Returns `(msg_id, html, rtt)`."""
    from LakshmanMusic.utils import rich_ui

    if not rich_ui.is_rich_supported():
        return None, "", 0.30

    for attr_mode in rich_ui._ordered_music_attr_modes():
        rich_html = html_builder(attr_mode)
        payload: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "rich_message": {"html": rich_html},
        }
        if reply_to_message_id:
            payload["reply_parameters"] = {"message_id": int(reply_to_message_id)}
        t0 = time.monotonic()
        ok, data = await rich_ui._bot_api_post("sendRichMessage", payload)
        rtt = max(0.05, time.monotonic() - t0)
        if not ok:
            err_desc = str(data.get("description") or data)
            err_low = err_desc.lower()
            if rich_ui._is_permanent_peer_error(err_low):
                return None, "", rtt
            if "method not found" in err_low:
                rich_ui._RICH_SUPPORTED = False
                return None, "", rtt
            if "message to be replied not found" in err_low and "reply_parameters" in payload:
                payload.pop("reply_parameters", None)
                reply_to_message_id = None
                t0 = time.monotonic()
                ok, data = await rich_ui._bot_api_post("sendRichMessage", payload)
                rtt = max(0.05, time.monotonic() - t0)
                if not ok:
                    err_desc = str(data.get("description") or data)
                    err_low = err_desc.lower()
            if not ok and any(tok in err_low for tok in rich_ui._TRANSIENT_ERR_MARKERS):
                await asyncio.sleep(0.4)
                t0 = time.monotonic()
                ok, data = await rich_ui._bot_api_post("sendRichMessage", payload)
                rtt = max(0.05, time.monotonic() - t0)
        if ok:
            rich_ui._RICH_SUPPORTED = True
            rich_ui._MUSIC_CARD_ATTR_MODE = attr_mode
            result = data.get("result") or {}
            msg_id = int(result.get("message_id") or 0)
            if msg_id:
                return msg_id, rich_html, rtt
        else:
            LOGGER.warning(
                "sendRichMessage (live_lyrics attr=%s) rejected (chat=%s): %s",
                attr_mode,
                chat_id,
                str(data.get("description") or data),
            )
    return None, "", 0.30


async def _edit_rich_lyrics_html(
    session: LiveLyricsSession,
    html_builder: Callable[[str], str],
) -> Tuple[bool, float]:
    """Edit an active Rich HTML lyrics card in-place and update RTT EMA. Returns `(ok, backoff_sec)`."""
    from LakshmanMusic.utils import rich_ui

    if not rich_ui.is_rich_supported():
        session.dead = True
        return False, 0.0

    for attr_mode in rich_ui._ordered_music_attr_modes():
        rich_html = html_builder(attr_mode)
        if rich_html == session.last_rendered_html:
            return True, 0.0
        t0 = time.monotonic()
        ok, data = await rich_ui._bot_api_post(
            "editMessageText",
            {
                "chat_id": int(session.chat_id),
                "message_id": int(session.message_id),
                "rich_message": {"html": rich_html},
            },
        )
        rtt = max(0.05, min(2.0, time.monotonic() - t0))
        err_desc = str(data.get("description") or data)
        err_low = err_desc.lower()
        if ok or ("not modified" in err_low):
            rich_ui._RICH_SUPPORTED = True
            rich_ui._MUSIC_CARD_ATTR_MODE = attr_mode
            session.last_rendered_html = rich_html
            session.ema_rtt = 0.65 * session.ema_rtt + 0.35 * rtt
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
    session.force_immediate = True
    session.last_active_idx = None
    session.force_event.set()
    return True


async def shift_live_lyrics_offset(chat_id: int, delta_sec: float) -> Optional[float]:
    """Adjust the live lyrics sync offset by `delta_sec` (clamped to ±30s) and re-render immediately."""
    cid = int(chat_id)
    session = _ACTIVE_SESSIONS.get(cid)
    if session is None or session.stopped or session.dead:
        return None
    new_offset = max(_OFFSET_MIN, min(_OFFSET_MAX, round(session.offset_sec + float(delta_sec), 1)))
    session.offset_sec = new_offset
    _remember_track_offset(session.track_key[0], new_offset)
    session.force_immediate = True
    session.last_active_idx = None
    session.force_event.set()
    return new_offset


def _read_playback_pos(
    chat_id: int,
    head: Dict[str, Any],
    session: LiveLyricsSession,
    now_mono: float,
    is_playing_db: bool,
) -> Tuple[float, bool]:
    """Return `(orig_1x_track_sec, paused)` using `playback_clock` first, falling back to `db['played']`."""
    try:
        from LakshmanMusic.utils.playback_clock import get_original_track_position

        clock_res = get_original_track_position(chat_id, head=head, now_mono=now_mono)
    except Exception:
        clock_res = None

    if clock_res is not None:
        orig_sec, clock_paused = clock_res
        paused = bool(clock_paused or not is_playing_db)
        session.last_db_played = float(head.get("played") or 0.0)
        session.last_sync_mono = now_mono
        return orig_sec, paused

    speed = float(head.get("speed") or 1.0)
    db_played = float(head.get("played") or 0.0)
    orig_sec, session.last_db_played, session.last_sync_mono = compute_effective_elapsed(
        db_played,
        session.last_db_played,
        session.last_sync_mono,
        now_mono,
        is_playing=is_playing_db,
        duration_sec=session.duration_sec,
        speed=speed,
    )
    return orig_sec, (not is_playing_db)


async def _run_live_lyrics_loop(session: LiveLyricsSession) -> None:
    from LakshmanMusic.misc import db
    from LakshmanMusic.utils.database import is_music_playing

    cid = session.chat_id
    next_sleep = _MIN_WAKE_SLEEP
    try:
        while not session.stopped and not session.dead:
            session.force_event.clear()
            try:
                await asyncio.wait_for(session.force_event.wait(), timeout=next_sleep)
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

            track_pos, paused = _read_playback_pos(cid, head, session, now, is_playing)
            lead_sec = 0.0 if paused else compute_lead_seconds(session.ema_rtt)
            display_pos = max(
                0.0,
                track_pos * session.data.auto_tempo_ratio
                + session.data.auto_offset_sec
                + session.offset_sec,
            )
            sync_pos = max(0.0, display_pos + lead_sec)

            active_idx, _ = get_lyrics_window(session.data.lines, sync_pos, window_size=5)
            since_last = now - session.last_edit_mono
            forced = session.force_immediate
            session.force_immediate = False

            need_edit = False
            if forced:
                need_edit = True
            elif paused != session.last_paused:
                need_edit = True
            elif session.offset_sec != session.last_offset_rendered:
                need_edit = True
            elif active_idx != session.last_active_idx:
                need_edit = True
            elif not paused and since_last >= _PROGRESS_ONLY_INTERVAL:
                need_edit = True

            if not need_edit:
                next_sleep = compute_next_wake_delay(session.data.lines, sync_pos, paused=paused)
                continue

            wait_rate = 0.0 if forced else session.limiter.can_edit_in(now)
            if wait_rate > 0.0:
                next_sleep = min(_MAX_WAKE_SLEEP, max(_MIN_WAKE_SLEEP, wait_rate))
                continue

            # Highlight line using sync_pos (tempo + auto + manual + RTT lead), show honest clock
            cur_sync_pos = sync_pos
            cur_paused = paused
            cur_offset = session.offset_sec
            cur_show_ts = max(0.0, min(float(session.duration_sec), track_pos)) if session.duration_sec > 0 else max(0.0, track_pos)
            ok, backoff = await _edit_rich_lyrics_html(
                session,
                lambda m: build_live_lyrics_rich_html(
                    session.data.title,
                    session.data.artist,
                    session.data.lines,
                    cur_sync_pos,
                    session.duration_sec,
                    cid,
                    synced=session.data.synced,
                    paused=cur_paused,
                    offset_sec=cur_offset,
                    auto_offset_sec=session.data.auto_offset_sec,
                    auto_tempo_ratio=session.data.auto_tempo_ratio,
                    auto_sync_reason=session.data.auto_sync_reason,
                    clock_sec=cur_show_ts,
                    attr_mode=m,
                ),
            )
            if session.dead:
                break
            done_mono = time.monotonic()
            if ok:
                session.limiter.record(done_mono)
                session.last_edit_mono = done_mono
                session.last_active_idx = active_idx
                session.last_paused = paused
                session.last_offset_rendered = cur_offset
                next_sleep = compute_next_wake_delay(
                    session.data.lines,
                    max(
                        0.0,
                        cur_show_ts * session.data.auto_tempo_ratio
                        + session.data.auto_offset_sec
                        + cur_offset
                        + (0.0 if paused else compute_lead_seconds(session.ema_rtt)),
                    ),
                    paused=paused,
                )
            elif backoff > 0:
                next_sleep = _MIN_WAKE_SLEEP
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

    head_dur = int(head.get("old_second") or head.get("seconds") or 0)
    if head_dur > 0 and lyrics_data.duration_sec > 0 and abs(lyrics_data.duration_sec - head_dur) <= 10:
        duration_sec = lyrics_data.duration_sec
    else:
        duration_sec = head_dur or lyrics_data.duration_sec or 0

    try:
        is_playing = bool(await is_music_playing(cid))
    except Exception:
        is_playing = True

    vidid = str(head.get("vidid") or "")
    saved_offset = _get_saved_track_offset(vidid)
    now0 = time.monotonic()

    dummy = LiveLyricsSession(
        chat_id=cid,
        message_id=0,
        track_key=_track_identity(head),
        data=lyrics_data,
        duration_sec=duration_sec,
        offset_sec=saved_offset,
        last_db_played=max(0.0, float(head.get("played") or 0.0)),
        last_sync_mono=now0,
    )
    track_pos, paused = _read_playback_pos(cid, head, dummy, now0, is_playing)
    init_display = max(
        0.0,
        track_pos * lyrics_data.auto_tempo_ratio
        + lyrics_data.auto_offset_sec
        + saved_offset,
    )
    active_idx, _ = get_lyrics_window(lyrics_data.lines, init_display, window_size=5)

    msg_id, initial_html, send_rtt = await _send_rich_lyrics_html(
        cid,
        lambda m: build_live_lyrics_rich_html(
            lyrics_data.title,
            lyrics_data.artist,
            lyrics_data.lines,
            init_display,
            duration_sec,
            cid,
            synced=lyrics_data.synced,
            paused=paused,
            offset_sec=saved_offset,
            auto_offset_sec=lyrics_data.auto_offset_sec,
            auto_tempo_ratio=lyrics_data.auto_tempo_ratio,
            auto_sync_reason=lyrics_data.auto_sync_reason,
            clock_sec=track_pos,
            attr_mode=m,
        ),
        reply_to_message_id=reply_to_message_id,
    )
    if not msg_id:
        return None

    done_now = time.monotonic()
    session = LiveLyricsSession(
        chat_id=cid,
        message_id=msg_id,
        track_key=_track_identity(head),
        data=lyrics_data,
        duration_sec=duration_sec,
        offset_sec=saved_offset,
        ema_rtt=max(0.10, min(1.5, send_rtt)),
        last_db_played=dummy.last_db_played,
        last_sync_mono=dummy.last_sync_mono,
        last_edit_mono=done_now,
        last_rendered_html=initial_html,
        last_active_idx=active_idx,
        last_paused=paused,
        last_offset_rendered=saved_offset,
    )
    # Record the initial send lightly so immediate beat change can still fire quickly
    _ACTIVE_SESSIONS[cid] = session
    session.task = asyncio.create_task(_run_live_lyrics_loop(session))
    return session
