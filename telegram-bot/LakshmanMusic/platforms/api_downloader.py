"""
High-Speed Single-API Media Downloader & Stream Resolver for LakshmanMusic.

Strictly uses ONLY the single `API_URL` and `API_KEY` configured in `.env`:
- Zero hardcoded URLs, zero hardcoded keys, zero multi-API hedging overhead, zero CLI fallback.
- Persistent HTTP/2 keep-alive connection pool for minimal connection & TLS latency.
- 512KB buffered streaming with automatic multi-drop HTTP Range resume.
- 0ms local validated cache hits segregated by media type (`audio` vs `video`).
- Waiter-counted in-flight deduplication (clean cancellation on `/end` without affecting other chats).
- Strict integrity checks (header/URL/JSON mismatch guard, audio-only rejection for `/vplay`,
  tight duration & embedded YouTube ID checks, and HD 720p video upgrade with SD fallback).
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
import os
import re
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import httpx

LOGGER = logging.getLogger(__name__)

_STREAM_CHUNK_BYTES = 262144
_MAX_RANGE_RESUMES = 2
_VIDEO_DOWNLOAD_DEADLINE_SEC = 45.0
_AUDIO_DOWNLOAD_DEADLINE_SEC = 22.0
_HD_UPGRADE_TIMEOUT_SEC = 10.0

_HTTP_CLIENT: Optional[httpx.AsyncClient] = None
_HTTP_CLIENT_LOOP_ID: Optional[int] = None
_INFLIGHT_DOWNLOADS: Dict[str, asyncio.Task] = {}
_INFLIGHT_WAITERS: Dict[str, int] = {}
_VALIDATED_LOCAL_CACHE: Dict[str, Tuple[int, int, str]] = {}
_PROBED_VIDEO_HEIGHT: Dict[str, int] = {}
_FASTEST_CANDIDATE_KEY: Dict[Tuple[str, str], str] = {}

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_URL_RE = re.compile(
    r"(?:[?&]v=|youtu\.be/|youtube\.com/(?:shorts|embed|live|v)/)([A-Za-z0-9_-]{11})"
)
_FILENAME_VID_RE = re.compile(
    r"(?:^|[/\\_\s\"'=-])([A-Za-z0-9_-]{11})\.(?:mp3|m4a|mp4|webm|opus|ogg|wav|flac)(?:$|[?&#\"'\s])",
    re.IGNORECASE,
)
_AUDIO_EXT_RE = re.compile(r"\.(?:mp3|m4a|ogg|opus|wav|flac|aac)(?:$|[?&#\"'\s])", re.IGNORECASE)
_EMBEDDED_YT_ID_RE = re.compile(
    r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})"
)
_GENERIC_TITLE_TAGS = frozenset(
    {
        "",
        "audio",
        "video",
        "track",
        "song",
        "music",
        "unknown",
        "untitled",
        "youtube",
        "download",
        "media",
    }
)
_TITLE_STOPWORDS = frozenset(
    {
        "official",
        "video",
        "audio",
        "lyrics",
        "lyrical",
        "full",
        "song",
        "hd",
        "4k",
        "mv",
        "from",
        "feat",
        "ft",
        "remix",
        "lofi",
        "slowed",
        "reverb",
        "version",
        "music",
        "the",
        "and",
        "with",
    }
)

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}


# ---------------------------------------------------------------------------
# Single-API Environment Configuration (Zero Hardcoded URLs or Keys)
# ---------------------------------------------------------------------------


def get_api_url() -> str:
    """Return the active Music API base URL (live /admin override or `.env` default)."""
    try:
        from LakshmanMusic.utils.runtime_api_config import get_active_api_url

        return get_active_api_url()
    except Exception:
        url = (os.getenv("API_URL") or "").strip().rstrip("/")
        if not url:
            try:
                import config as bot_config

                url = str(getattr(bot_config, "API_URL", "") or "").strip().rstrip("/")
            except Exception:
                url = ""
        if url and not url.startswith(("http://", "https://")):
            return ""
        return url


def get_api_key() -> str:
    """Return the active Music API token/key (live /admin override or `.env` default)."""
    try:
        from LakshmanMusic.utils.runtime_api_config import get_active_api_key

        return get_active_api_key()
    except Exception:
        key = (os.getenv("API_KEY") or "").strip()
        if not key:
            try:
                import config as bot_config

                key = str(getattr(bot_config, "API_KEY", "") or "").strip()
            except Exception:
                key = ""
        return key


def get_music_api_key() -> str:
    """Compatibility alias for `get_api_key()`."""
    return get_api_key()


def _get_api_key_pool_size() -> int:
    try:
        from LakshmanMusic.utils.runtime_api_config import get_active_api_key_pool

        return len(get_active_api_key_pool())
    except Exception:
        return 1 if get_api_key() else 0


def _handle_rate_limit_response(api_key: str, resp: Any) -> bool:
    """If `resp` is HTTP 429, put `api_key` on temporary cooldown and return True."""
    if not resp or getattr(resp, "status_code", None) != 429:
        return False
    if not api_key:
        return True
    cooldown = 60.0
    try:
        retry_after = (getattr(resp, "headers", None) or {}).get("retry-after")
        if retry_after is not None:
            cooldown = float(retry_after)
    except (TypeError, ValueError):
        cooldown = 60.0
    try:
        from LakshmanMusic.utils.runtime_api_config import mark_api_key_rate_limited

        mark_api_key_rate_limited(api_key, cooldown_sec=cooldown)
    except Exception:
        pass
    return True


def get_music_mirrors() -> List[str]:
    """Return `[API_URL]` if configured, or `[]` when unset."""
    url = get_api_url()
    return [url] if url else []


# ---------------------------------------------------------------------------
# Persistent Shared HTTP/2 Keep-Alive Client
# ---------------------------------------------------------------------------


def _get_shared_http_client() -> httpx.AsyncClient:
    """Return a persistent HTTP/2 keep-alive AsyncClient bound to the current event loop."""
    global _HTTP_CLIENT, _HTTP_CLIENT_LOOP_ID
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = None

    if (
        _HTTP_CLIENT is not None
        and not _HTTP_CLIENT.is_closed
        and (_HTTP_CLIENT_LOOP_ID == loop_id or loop_id is None)
    ):
        return _HTTP_CLIENT

    limits = httpx.Limits(
        max_connections=120,
        max_keepalive_connections=64,
        keepalive_expiry=120.0,
    )
    timeout = httpx.Timeout(25.0, connect=3.0, read=12.0, write=12.0, pool=5.0)
    # Use HTTP/1.1 keep-alive: httpx HTTP/2 frequently hits flow-control stalls on 30MB+ video streams
    # behind Cloudflare/nginx proxies.
    _HTTP_CLIENT = httpx.AsyncClient(
        http2=False,
        follow_redirects=True,
        limits=limits,
        timeout=timeout,
        headers=_BROWSER_HEADERS,
    )
    _HTTP_CLIENT_LOOP_ID = loop_id
    return _HTTP_CLIENT


# ---------------------------------------------------------------------------
# YouTube ID, URL & Payload Helpers
# ---------------------------------------------------------------------------


def _extract_yt_vidid(raw: Optional[str]) -> Optional[str]:
    s = str(raw or "").strip()
    if not s:
        return None
    if _YT_ID_RE.match(s):
        return s
    m = _YT_URL_RE.search(s)
    if m:
        return m.group(1)
    return None


def extract_youtube_id(raw: Optional[str]) -> Optional[str]:
    return _extract_yt_vidid(raw)


def _is_youtube_target(raw: Optional[str]) -> bool:
    s = str(raw or "").strip().lower()
    if not s:
        return False
    if _YT_ID_RE.match(str(raw or "").strip()):
        return True
    return "youtube.com" in s or "youtu.be" in s


def canonicalize_media_url(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return s
    vid = _extract_yt_vidid(s)
    if vid and ("youtube.com" in s or "youtu.be" in s) and "list=" not in s:
        return f"https://www.youtube.com/watch?v={vid}"
    return s


def _resolve_maybe_relative_url(raw_val: Any, base_url: Optional[str] = None) -> Optional[str]:
    if not isinstance(raw_val, str):
        return None
    raw = raw_val.strip()
    if not raw or any(ch.isspace() for ch in raw):
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    if base_url and (
        raw.startswith("/")
        or ("/" in raw and not raw.lower().startswith(("data:", "javascript:")))
    ):
        try:
            return urllib.parse.urljoin(base_url.rstrip("/") + "/", raw)
        except Exception:
            return None
    return None


def _attach_api_key_if_same_origin(url: str, origin_url: str, api_key: str) -> str:
    if not api_key or not url:
        return url
    try:
        parsed_target = urllib.parse.urlparse(url)
        parsed_origin = urllib.parse.urlparse(origin_url)
        if parsed_target.netloc.lower() != parsed_origin.netloc.lower():
            return url
        if f"/{api_key}/" in parsed_target.path:
            return url
        qs = urllib.parse.parse_qsl(parsed_target.query, keep_blank_values=True)
        if any(k == "api_key" for k, _ in qs):
            return url
        qs.append(("api_key", api_key))
        return urllib.parse.urlunparse(
            parsed_target._replace(query=urllib.parse.urlencode(qs))
        )
    except Exception:
        return url


def _looks_like_audio_only_url(url: str) -> bool:
    return bool(_AUDIO_EXT_RE.search(str(url or "")))


def _extract_media_url(
    payload: Any,
    base_url: Optional[str] = None,
    dl_type: str = "audio",
) -> Optional[str]:
    """Extract the highest-quality direct media URL from an API JSON payload."""
    if not isinstance(payload, dict):
        return None

    formats = payload.get("formats")
    if isinstance(formats, list) and formats:
        scored: List[Tuple[int, str]] = []
        for item in formats:
            if not isinstance(item, dict):
                continue
            resolved = _resolve_maybe_relative_url(
                item.get("direct_url")
                or item.get("url")
                or item.get("download_url")
                or item.get("stream_url"),
                base_url,
            )
            if not resolved:
                continue
            ftype = str(item.get("type") or "").lower()
            quality = str(item.get("quality") or item.get("format_id") or "").lower()
            ext = str(item.get("ext") or "").lower()
            height = int(item.get("height") or 0)
            has_audio = item.get("has_audio")
            has_video = item.get("has_video")
            score = 0
            if dl_type == "video":
                if ftype == "audio" or has_video is False or has_audio is False:
                    continue
                if _looks_like_audio_only_url(resolved):
                    continue
                if has_audio is True:
                    score += 60
                if height >= 720 or "720" in quality or "1080" in quality:
                    score += 45
                elif height >= 480 or "480" in quality:
                    score += 30
                elif height >= 360 or "360" in quality:
                    score += 20
                if ext == "mp4":
                    score += 12
            else:
                if ftype == "audio":
                    score += 60
                if ext in ("m4a", "mp3", "opus"):
                    score += 20
            scored.append((score, resolved))
        if scored:
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return scored[0][1]
        if dl_type == "video":
            # Do not fall back to silent or audio-only formats when formats[] was explicitly provided
            return None

    keys = (
        ("video_url", "download_url", "stream_url", "url", "link", "mp4_url")
        if dl_type == "video"
        else ("audio_url", "download_url", "stream_url", "url", "link", "mp3_url", "video_url")
    )
    for k in keys:
        resolved = _resolve_maybe_relative_url(payload.get(k), base_url)
        if not resolved:
            continue
        if dl_type == "video" and _looks_like_audio_only_url(resolved):
            continue
        return resolved

    for nested_key in ("result", "data", "response"):
        nested_val = payload.get(nested_key)
        if isinstance(nested_val, dict):
            nested = _extract_media_url(nested_val, base_url=base_url, dl_type=dl_type)
            if nested:
                return nested
    return None


def extract_download_url(
    payload: Any,
    base_url: Optional[str] = None,
    dl_type: str = "audio",
) -> Optional[str]:
    return _extract_media_url(payload, base_url=base_url, dl_type=dl_type)


# ---------------------------------------------------------------------------
# Response, Duration, Title & Media Integrity Guards
# ---------------------------------------------------------------------------


def _is_audio_only_response(
    content_type: str,
    content_disposition: str = "",
    url: str = "",
    head: bytes = b"",
) -> bool:
    ctype = (content_type or "").lower()
    if ctype.startswith("audio/"):
        return True
    if content_disposition and _AUDIO_EXT_RE.search(content_disposition):
        return True
    if url and _looks_like_audio_only_url(url):
        return True
    if head:
        if head.startswith((b"ID3", b"OggS", b"fLaC", b"RIFF")):
            return True
        if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
            return True
        if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in (b"M4A ", b"M4B "):
            return True
    return False


def _duration_matches(actual_sec: float, expected_sec: int) -> bool:
    if not expected_sec or expected_sec <= 0 or not actual_sec or actual_sec <= 0:
        return True
    tol = max(4.5, min(8.5, expected_sec * 0.025))
    return abs(float(actual_sec) - float(expected_sec)) <= tol


def _embedded_vidid_matches(embedded_vidids: Set[str], expected_vidid: Optional[str]) -> bool:
    if not expected_vidid or not embedded_vidids:
        return True
    return expected_vidid in embedded_vidids


def _script_family(text: str) -> str:
    has_latin = bool(re.search(r"[A-Za-z]", text))
    has_deva = bool(re.search(r"[\u0900-\u097F]", text))
    has_beng = bool(re.search(r"[\u0980-\u09FF]", text))
    if has_deva and not has_latin:
        return "devanagari"
    if has_beng and not has_latin:
        return "bengali"
    if has_latin:
        return "latin"
    return "other"


def _meaningful_tokens(text: str) -> Set[str]:
    cleaned = re.sub(r"[^\w\u0900-\u097F\u0980-\u09FF]+", " ", str(text or "").lower())
    out: Set[str] = set()
    for tok in cleaned.split():
        if len(tok) < 2:
            continue
        if tok in _TITLE_STOPWORDS:
            continue
        out.add(tok)
    return out


def _metadata_title_matches(
    probed_title: Optional[str],
    probed_artist: Optional[str],
    expected_title: Optional[str],
) -> bool:
    pt = str(probed_title or "").strip()
    et = str(expected_title or "").strip()
    if not pt or not et:
        return True
    if pt.lower() in _GENERIC_TITLE_TAGS:
        return True

    # Allow cross-script transliterations (e.g., Devanagari expected vs Latin probed)
    if _script_family(pt) != _script_family(et):
        return True

    probed_combined = f"{pt} {probed_artist or ''}".strip()
    exp_tokens = _meaningful_tokens(et)
    probed_tokens = _meaningful_tokens(probed_combined)
    if not exp_tokens or not probed_tokens:
        return True

    overlap = exp_tokens & probed_tokens
    if overlap:
        return True
    for e_tok in exp_tokens:
        if len(e_tok) >= 4 and any(e_tok in p_tok or p_tok in e_tok for p_tok in probed_tokens if len(p_tok) >= 4):
            return True
    return False


def _extract_filename_vidid(text: str) -> Optional[str]:
    if not text:
        return None
    m = _FILENAME_VID_RE.search(text)
    if not m:
        return None
    cand = m.group(1)
    # Ignore plain alphabetic English words (like "Performance" or "MedleyTrack")
    if cand.isalpha() and len(cand) == 11 and cand[0].isupper() and any(c.islower() for c in cand):
        return None
    if _YT_ID_RE.match(cand):
        return cand
    return None


def _response_matches_expected(
    resp_url: str = "",
    content_disposition: str = "",
    json_payload: Optional[Dict[str, Any]] = None,
    expected_vidid: Optional[str] = None,
    expected_duration_sec: int = 0,
    expected_title: Optional[str] = None,
) -> Tuple[bool, str]:
    if expected_vidid:
        if content_disposition:
            cd_vid = _extract_filename_vidid(content_disposition)
            if cd_vid and cd_vid != expected_vidid:
                return False, f"filename vidid mismatch: {cd_vid} != {expected_vidid}"
        if resp_url:
            url_vid = _extract_yt_vidid(resp_url) or _extract_filename_vidid(resp_url)
            if url_vid and url_vid != expected_vidid:
                return False, f"url vidid mismatch: {url_vid} != {expected_vidid}"

    if isinstance(json_payload, dict):
        if expected_vidid:
            for k in ("video_id", "vidid", "youtube_id", "id"):
                val = str(json_payload.get(k) or "").strip()
                if val and _YT_ID_RE.match(val) and val != expected_vidid:
                    return False, f"json {k} mismatch: {val} != {expected_vidid}"
        if expected_duration_sec:
            dur_val = json_payload.get("duration") or json_payload.get("duration_sec")
            if isinstance(dur_val, (int, float)) and dur_val > 0:
                if not _duration_matches(float(dur_val), int(expected_duration_sec)):
                    return False, f"json duration mismatch: {dur_val} vs {expected_duration_sec}"
        if expected_title:
            j_title = json_payload.get("title")
            j_artist = json_payload.get("artist") or json_payload.get("channel") or ""
            if isinstance(j_title, str) and j_title.strip():
                if not _metadata_title_matches(j_title, str(j_artist), expected_title):
                    return False, f"json title mismatch: {j_title!r} vs {expected_title!r}"

    return True, "ok"


# ---------------------------------------------------------------------------
# Local Cache & Fast ffprobe Integrity Validation
# ---------------------------------------------------------------------------


def _file_sig(filepath: str) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(filepath)
        return (int(st.st_size), int(st.st_mtime_ns))
    except Exception:
        return None


def mark_validated_local_media(filepath: str, dl_type: str) -> None:
    sig = _file_sig(filepath)
    if not sig:
        return
    if len(_VALIDATED_LOCAL_CACHE) > 512:
        _VALIDATED_LOCAL_CACHE.clear()
    _VALIDATED_LOCAL_CACHE[os.path.abspath(filepath)] = (sig[0], sig[1], dl_type)


def is_validated_local_media(filepath: str, dl_type: str) -> bool:
    entry = _VALIDATED_LOCAL_CACHE.get(os.path.abspath(filepath))
    if not entry:
        return False
    sig = _file_sig(filepath)
    return bool(sig and entry[0] == sig[0] and entry[1] == sig[1] and entry[2] == dl_type)


def _record_probed_video_height(filepath: str, height: int) -> None:
    if height and height > 0:
        _PROBED_VIDEO_HEIGHT[os.path.abspath(filepath)] = int(height)


def _get_probed_video_height(filepath: str) -> int:
    return int(_PROBED_VIDEO_HEIGHT.get(os.path.abspath(filepath), 0))


def is_valid_video_height(height: int, min_height: int = 144) -> bool:
    return int(height or 0) >= int(min_height)


def _is_valid_media_file(filepath: str, min_bytes: int = 2048) -> bool:
    try:
        if not os.path.isfile(filepath) or os.path.getsize(filepath) < min_bytes:
            return False
        with open(filepath, "rb") as fh:
            head = fh.read(96)
        stripped = head.lstrip()
        low = stripped[:32].lower()
        if (
            low.startswith(b"<!doctype")
            or low.startswith(b"<html")
            or low.startswith(b"<?xml")
            or stripped.startswith(b"{")
            or stripped.startswith(b"[")
        ):
            return False
        return True
    except Exception:
        return False


async def _probe_media_info(filepath: str, timeout_sec: float = 5.0) -> Optional[Dict[str, Any]]:
    """Run fast ffprobe (`-probesize`, `-analyzeduration`) to verify streams, tags, duration, and height."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-probesize",
            "500000",
            "-analyzeduration",
            "1000000",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            filepath,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except Exception:
                pass
            return None
        if proc.returncode != 0 or not stdout:
            return None
        data = json.loads(stdout.decode("utf-8", "ignore") or "{}")
        streams = data.get("streams") or []
        has_audio = False
        has_video = False
        max_height = 0
        for st in streams:
            if not isinstance(st, dict):
                continue
            ctype = str(st.get("codec_type") or "").lower()
            if ctype == "audio":
                has_audio = True
            elif ctype == "video":
                codec_name = str(st.get("codec_name") or "").lower()
                if codec_name not in ("mjpeg", "png", "bmp", "webp"):
                    has_video = True
                    h = int(st.get("height") or 0)
                    if h > max_height:
                        max_height = h
        fmt = data.get("format") or {}
        tags = fmt.get("tags") or {}
        dur_raw = fmt.get("duration")
        duration = float(dur_raw) if dur_raw not in (None, "", "N/A") else 0.0
        embedded_vidids: Set[str] = set()
        for val in tags.values():
            if isinstance(val, str):
                for m in _EMBEDDED_YT_ID_RE.finditer(val):
                    embedded_vidids.add(m.group(1))
        if max_height > 0:
            _record_probed_video_height(filepath, max_height)
        return {
            "duration": duration,
            "has_audio": has_audio,
            "has_video": has_video,
            "height": max_height,
            "title": str(tags.get("title") or tags.get("TITLE") or ""),
            "artist": str(tags.get("artist") or tags.get("ARTIST") or ""),
            "embedded_vidids": embedded_vidids,
        }
    except FileNotFoundError:
        return None
    except Exception:
        return None


async def _validate_downloaded_media(
    filepath: str,
    expected_duration_sec: int = 0,
    expected_title: Optional[str] = None,
    expected_vidid: Optional[str] = None,
    dl_type: str = "audio",
) -> Tuple[bool, str]:
    """Validate playable audio/video streams, duration, embedded YouTube ID, and title."""
    info = await _probe_media_info(filepath)
    if info is None:
        if _is_valid_media_file(filepath):
            return True, "unverified_no_ffprobe"
        return False, "invalid_header_or_size"

    if dl_type == "video":
        if not info.get("has_video", False):
            return False, "missing video stream"
        if not info.get("has_audio", False):
            return False, "missing audio stream"
        h = int(info.get("height") or 0)
        if h > 0:
            _record_probed_video_height(filepath, h)
            if not is_valid_video_height(h):
                return False, f"low video height: {h}"
    else:
        if not info.get("has_audio", False):
            return False, "missing audio stream"

    embedded = info.get("embedded_vidids") or set()
    if expected_vidid and not _embedded_vidid_matches(embedded, expected_vidid):
        return False, f"embedded vidid mismatch: {embedded} != {expected_vidid}"

    actual_dur = float(info.get("duration") or 0.0)
    if expected_duration_sec and actual_dur > 0:
        if not _duration_matches(actual_dur, int(expected_duration_sec)):
            return False, f"duration mismatch: got {actual_dur:.1f}s, expected ~{expected_duration_sec}s"

    if expected_title and not _metadata_title_matches(
        info.get("title"), info.get("artist"), expected_title
    ):
        return False, f"title mismatch: {info.get('title')!r} vs {expected_title!r}"

    return True, "verified"


async def _check_media_duration_and_integrity(
    filepath: str,
    dl_type: str,
    expected_duration_sec: int = 0,
    expected_title: Optional[str] = None,
    expected_vidid: Optional[str] = None,
) -> Tuple[bool, str]:
    if not _is_valid_media_file(filepath):
        return False, "invalid_header_or_size"
    return await _validate_downloaded_media(
        filepath,
        expected_duration_sec=expected_duration_sec,
        expected_title=expected_title,
        expected_vidid=expected_vidid,
        dl_type=dl_type,
    )


# ---------------------------------------------------------------------------
# Single-API JSON & Resumable Direct Streaming
# ---------------------------------------------------------------------------


async def race_api_json(
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    timeout_sec: float = 5.0,
) -> Optional[Dict[str, Any]]:
    """Call a JSON endpoint on the single configured `API_URL` over the warm keep-alive pool."""
    api_url = get_api_url()
    if not api_url:
        return None
    ep = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    url = f"{api_url}{ep}"
    client = _get_shared_http_client()
    explicit_key = "api_key" in (params or {})
    max_attempts = 2 if (not explicit_key and _get_api_key_pool_size() > 1) else 1

    for _attempt in range(max_attempts):
        api_key = "" if explicit_key else get_api_key()
        req_params = dict(params or {})
        if api_key and not explicit_key:
            req_params["api_key"] = api_key
        try:
            resp = await client.get(url, params=req_params, timeout=timeout_sec)
            if _handle_rate_limit_response(api_key, resp):
                continue
            if resp.status_code != 200:
                return None
            data = resp.json()
            return data if isinstance(data, dict) else None
        except Exception:
            return None
    return None


def _build_api_candidates(
    api_url: str,
    query: str,
    dl_type: str,
    api_key: str,
    yt_url: Optional[str] = None,
) -> List[Tuple[str, Optional[Dict[str, str]]]]:
    """Build ordered single-API endpoints prioritizing HD 720p for video and direct fast paths for audio."""
    base = api_url.rstrip("/")
    clean_q = str(query or "").strip()
    vid = _extract_yt_vidid(clean_q) or _extract_yt_vidid(yt_url)
    canonical_yt = f"https://www.youtube.com/watch?v={vid}" if vid else canonicalize_media_url(yt_url or clean_q)
    base_key_params = {"api_key": api_key} if api_key else {}

    cands: List[Tuple[str, Optional[Dict[str, str]]]] = []
    std_target = vid or canonical_yt
    std_cand = (
        f"{base}/download",
        {"url": std_target, "type": "video" if dl_type == "video" else "audio", **base_key_params},
    )
    if "zefron" in base.lower():
        # Zefron API strictly expects ?url=VIDEO_ID&type=audio|video&api_key=KEY
        return [std_cand]

    if dl_type == "video":
        cands.append(
            (
                f"{base}/download",
                {"query": canonical_yt, "dl_type": "video", "quality": "720", **base_key_params},
            )
        )
        cands.append(std_cand)
        cands.append(
            (
                f"{base}/api/platform/extract",
                {"url": canonical_yt, **base_key_params},
            )
        )
        if vid and api_key:
            cands.append(
                (
                    f"{base}/downloads/{urllib.parse.quote(api_key, safe='')}/youtube.com/{vid}.mp4",
                    {"quality": "720"},
                )
            )
        cands.append(
            (
                f"{base}/download",
                {"query": canonical_yt, "dl_type": "video", "quality": "360", **base_key_params},
            )
        )
    else:
        cands.append(
            (
                f"{base}/download",
                {"query": canonical_yt, "dl_type": "audio", **base_key_params},
            )
        )
        cands.append(std_cand)
        if vid:
            cands.append(
                (
                    f"{base}/api/musicbot/play/{vid}",
                    dict(base_key_params) or None,
                )
            )
            if api_key:
                cands.append(
                    (
                        f"{base}/downloads/{urllib.parse.quote(api_key, safe='')}/youtube.com/{vid}.mp3",
                        None,
                    )
                )
        if clean_q.startswith(("http://", "https://")) or yt_url:
            cands.append(
                (
                    f"{base}/api/platform/extract",
                    {"url": canonical_yt, **base_key_params},
                )
            )
    return cands


async def _emit_progress(progress_cb: Optional[Callable], downloaded: int, total: int) -> None:
    if not progress_cb:
        return
    try:
        res = progress_cb(downloaded, total)
        if inspect.isawaitable(res):
            await res
    except Exception:
        pass


async def _drain_stream_with_resume(
    client: httpx.AsyncClient,
    url: str,
    params: Optional[Dict[str, str]],
    dest_path: str,
    dl_type: str,
    timeout: Any,
    first_resp: Any,
    progress_cb: Optional[Callable] = None,
) -> bool:
    """Drain an open HTTP response to disk and automatically resume via HTTP Range on mid-stream drops."""
    total = int((first_resp.headers or {}).get("content-length") or 0)
    written = 0
    first_chunk_checked = False
    drop_exc: Optional[BaseException] = None

    with open(dest_path, "wb") as fh:
        try:
            async for chunk in first_resp.aiter_bytes(chunk_size=_STREAM_CHUNK_BYTES):
                if not chunk:
                    continue
                if not first_chunk_checked:
                    first_chunk_checked = True
                    if dl_type == "video" and _is_audio_only_response(
                        str((first_resp.headers or {}).get("content-type") or ""),
                        str((first_resp.headers or {}).get("content-disposition") or ""),
                        str(getattr(first_resp, "url", "") or url),
                        head=chunk[:32],
                    ):
                        return False
                fh.write(chunk)
                written += len(chunk)
                if progress_cb:
                    await _emit_progress(progress_cb, written, total)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            drop_exc = exc

    if drop_exc is None:
        return _is_valid_media_file(dest_path)

    # Multi-drop HTTP Range resume loop for large files / unstable proxy connections
    resume_url = str(getattr(first_resp, "url", "") or url)
    attempts = 0
    while drop_exc is not None and attempts < _MAX_RANGE_RESUMES and written > 0 and (total <= 0 or written < total):
        attempts += 1
        drop_exc = None
        try:
            async with client.stream(
                "GET",
                resume_url,
                headers={"Range": f"bytes={written}-"},
                timeout=timeout,
            ) as rresp:
                if rresp.status_code != 206:
                    return False
                with open(dest_path, "ab") as fh:
                    async for chunk in rresp.aiter_bytes(chunk_size=_STREAM_CHUNK_BYTES):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        written += len(chunk)
                        if progress_cb:
                            await _emit_progress(progress_cb, written, total)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            drop_exc = exc

    if drop_exc is not None and total > 0 and written < total:
        return False
    return _is_valid_media_file(dest_path)


async def _stream_to_file(
    client: httpx.AsyncClient,
    url: str,
    params: Optional[Dict[str, str]],
    dest_path: str,
    dl_type: str = "audio",
    api_key: str = "",
    timeout: Any = None,
    expected_vidid: Optional[str] = None,
    expected_duration_sec: int = 0,
    expected_title: Optional[str] = None,
    progress_cb: Optional[Callable] = None,
    rate_limited_out: Optional[List[bool]] = None,
) -> bool:
    """Stream an endpoint (or JSON-resolved CDN URL) directly to `dest_path` with Range resume."""
    req_timeout = timeout or httpx.Timeout(22.0, connect=2.0, read=14.0)
    resolved_cdn_url: Optional[str] = None

    stream_kwargs: Dict[str, Any] = {"timeout": req_timeout}
    if params:
        stream_kwargs["params"] = params

    async with client.stream("GET", url, **stream_kwargs) as resp:
        if _handle_rate_limit_response(api_key, resp):
            if rate_limited_out is not None:
                rate_limited_out.append(True)
            return False
        if resp.status_code not in (200, 206):
            return False
        headers = resp.headers or {}
        ctype = str(headers.get("content-type") or "").lower()
        cdisp = str(headers.get("content-disposition") or "")
        resp_url = str(getattr(resp, "url", "") or url)

        if "application/json" in ctype or "text/plain" in ctype:
            raw_body = await resp.aread()
            try:
                payload = json.loads(raw_body.decode("utf-8", "ignore"))
            except Exception:
                return False
            ok_meta, _ = _response_matches_expected(
                resp_url=resp_url,
                content_disposition=cdisp,
                json_payload=payload if isinstance(payload, dict) else None,
                expected_vidid=expected_vidid,
                expected_duration_sec=expected_duration_sec,
                expected_title=expected_title,
            )
            if not ok_meta:
                return False
            resolved = _extract_media_url(payload, base_url=resp_url, dl_type=dl_type)
            if not resolved:
                return False
            resolved_cdn_url = _attach_api_key_if_same_origin(resolved, resp_url, api_key)
        elif "text/html" in ctype:
            return False
        else:
            if dl_type == "video" and _is_audio_only_response(ctype, cdisp, resp_url):
                return False
            ok_meta, _ = _response_matches_expected(
                resp_url=resp_url,
                content_disposition=cdisp,
                expected_vidid=expected_vidid,
                expected_duration_sec=expected_duration_sec,
                expected_title=expected_title,
            )
            if not ok_meta:
                return False
            return await _drain_stream_with_resume(
                client,
                url,
                params,
                dest_path,
                dl_type,
                req_timeout,
                resp,
                progress_cb=progress_cb,
            )

    if not resolved_cdn_url:
        return False

    async with client.stream("GET", resolved_cdn_url, timeout=req_timeout) as resp2:
        if resp2.status_code not in (200, 206):
            return False
        headers2 = resp2.headers or {}
        ctype2 = str(headers2.get("content-type") or "").lower()
        cdisp2 = str(headers2.get("content-disposition") or "")
        resp2_url = str(getattr(resp2, "url", "") or resolved_cdn_url)
        if "text/html" in ctype2 or "application/json" in ctype2:
            return False
        if dl_type == "video" and _is_audio_only_response(ctype2, cdisp2, resp2_url):
            return False
        return await _drain_stream_with_resume(
            client,
            resolved_cdn_url,
            None,
            dest_path,
            dl_type,
            req_timeout,
            resp2,
            progress_cb=progress_cb,
        )


def _candidate_pattern_key(
    ep: str,
    params: Optional[Dict[str, str]],
    api_url: str,
) -> str:
    """Stable endpoint pattern key independent of video ID or API key."""
    base = str(api_url or "").rstrip("/")
    rel = ep[len(base) :] if base and ep.startswith(base) else ep
    if "/downloads/" in rel:
        ext = "mp4" if rel.lower().endswith(".mp4") else "mp3"
        rel = f"/downloads/*.{ext}"
    elif "/api/musicbot/play/" in rel:
        rel = "/api/musicbot/play/*"
    pkeys = tuple(sorted(k for k in (params or {}).keys() if k != "api_key"))
    qual = str((params or {}).get("quality") or "")
    return f"{rel}|{','.join(pkeys)}|q={qual}"


def _promote_fastest_candidate(
    candidates: List[Tuple[str, Optional[Dict[str, str]], str]],
    api_url: str,
    dl_type: str,
) -> List[Tuple[str, Optional[Dict[str, str]], str]]:
    """Move the previously fastest working endpoint for (api_url, dl_type) to the front."""
    if not api_url or len(candidates) <= 1:
        return candidates
    preferred = _FASTEST_CANDIDATE_KEY.get((api_url.rstrip("/"), dl_type))
    if not preferred:
        return candidates
    direct_items: List[Tuple[str, Optional[Dict[str, str]], str]] = []
    matched: List[Tuple[str, Optional[Dict[str, str]], str]] = []
    rest: List[Tuple[str, Optional[Dict[str, str]], str]] = []
    for item in candidates:
        ep, params, src = item
        if src == "direct":
            direct_items.append(item)
        elif _candidate_pattern_key(ep, params, api_url) == preferred:
            matched.append(item)
        else:
            rest.append(item)
    return direct_items + matched + rest


def _replace_api_key_in_candidate(
    ep: str,
    params: Optional[Dict[str, str]],
    old_key: str,
    new_key: str,
) -> Tuple[str, Optional[Dict[str, str]]]:
    if not old_key or not new_key or old_key == new_key:
        return ep, params
    new_ep = ep.replace(
        f"/downloads/{urllib.parse.quote(old_key, safe='')}/",
        f"/downloads/{urllib.parse.quote(new_key, safe='')}/",
    )
    new_params = dict(params) if params else None
    if new_params and "api_key" in new_params:
        new_params["api_key"] = new_key
    return new_ep, new_params


async def _download_from_single_api(
    query: str,
    dl_type: str,
    part_path: str,
    yt_url: Optional[str] = None,
    expected_duration_sec: int = 0,
    direct_url: Optional[str] = None,
    expected_title: Optional[str] = None,
    progress_cb: Optional[Callable] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Download directly from the single configured `API_URL` (with bounded deadline & SD fallback)."""
    api_url = get_api_url()
    api_key = get_api_key()
    client = _get_shared_http_client()
    expected_vidid = _extract_yt_vidid(query) or _extract_yt_vidid(yt_url)
    deadline_sec = _VIDEO_DOWNLOAD_DEADLINE_SEC if dl_type == "video" else _AUDIO_DOWNLOAD_DEADLINE_SEC
    deadline_at = time.monotonic() + deadline_sec
    req_timeout = (
        httpx.Timeout(35.0, connect=3.0, read=12.0, write=12.0, pool=5.0)
        if dl_type == "video"
        else httpx.Timeout(18.0, connect=2.5, read=10.0, write=10.0, pool=5.0)
    )

    candidates: List[Tuple[str, Optional[Dict[str, str]], str]] = []
    if direct_url and str(direct_url).startswith(("http://", "https://")):
        candidates.append((str(direct_url).strip(), None, "direct"))
    if api_url:
        for ep, params in _build_api_candidates(api_url, query, dl_type, api_key, yt_url=yt_url):
            candidates.append((ep, params, api_url))
        candidates = _promote_fastest_candidate(candidates, api_url, dl_type)

    sd_backup_path: Optional[str] = None
    sd_backup_source: Optional[str] = None

    try:
        for cand_idx, (ep, params, source_label) in enumerate(candidates):
            remaining_sec = deadline_at - time.monotonic()
            if remaining_sec <= 1.0:
                LOGGER.warning(
                    "Download deadline (%.1fs) reached for %s (%s); stopping candidate loop.",
                    deadline_sec,
                    expected_vidid or query,
                    dl_type,
                )
                break
            if cand_idx > 0 and progress_cb is not None:
                await _emit_progress(progress_cb, 0, 0)
            cand_budget = min(remaining_sec, _HD_UPGRADE_TIMEOUT_SEC) if sd_backup_path else remaining_sec
            cand_timeout = (
                httpx.Timeout(
                    min(35.0 if dl_type == "video" else 18.0, cand_budget),
                    connect=3.0,
                    read=min(12.0 if dl_type == "video" else 10.0, max(3.0, cand_budget)),
                    write=10.0,
                    pool=5.0,
                )
            )
            active_ep, active_params, active_key = ep, params, api_key
            for attempt in range(2):
                try:
                    if os.path.exists(part_path):
                        os.remove(part_path)
                except Exception:
                    pass
                try:
                    rate_limited: List[bool] = []
                    ok = await asyncio.wait_for(
                        _stream_to_file(
                            client,
                            active_ep,
                            active_params,
                            part_path,
                            dl_type=dl_type,
                            api_key=active_key,
                            timeout=cand_timeout,
                            expected_vidid=expected_vidid,
                            expected_duration_sec=expected_duration_sec,
                            expected_title=expected_title,
                            progress_cb=progress_cb,
                            rate_limited_out=rate_limited,
                        ),
                        timeout=max(2.0, cand_budget),
                    )
                    if not ok:
                        if (
                            attempt == 0
                            and rate_limited
                            and source_label != "direct"
                            and active_key
                            and (deadline_at - time.monotonic()) > 3.0
                        ):
                            next_key = get_api_key()
                            if next_key and next_key != active_key:
                                active_ep, active_params = _replace_api_key_in_candidate(
                                    active_ep, active_params, active_key, next_key
                                )
                                active_key = next_key
                                continue
                        break
                    valid, status = await _validate_downloaded_media(
                        part_path,
                        expected_duration_sec=expected_duration_sec,
                        expected_title=expected_title,
                        expected_vidid=expected_vidid,
                        dl_type=dl_type,
                    )
                    if not valid:
                        LOGGER.debug("Rejected single-API candidate %s (%s)", active_ep, status)
                        break

                    # Remember the fastest winning endpoint pattern for subsequent downloads
                    if source_label != "direct" and api_url:
                        _FASTEST_CANDIDATE_KEY[(api_url.rstrip("/"), dl_type)] = _candidate_pattern_key(
                            ep, params, api_url
                        )

                    # For video downloads, if /download returned 360p, keep it as SD backup and try /extract for 720p HD
                    # ONLY if enough time budget remains.
                    if (
                        dl_type == "video"
                        and active_ep.endswith("/download")
                        and sd_backup_path is None
                        and 0 < _get_probed_video_height(part_path) < 480
                        and (deadline_at - time.monotonic()) >= 8.0
                    ):
                        sd_backup_path = f"{part_path}.sd_backup"
                        sd_backup_source = f"{source_label}|{status}"
                        os.replace(part_path, sd_backup_path)
                        _record_probed_video_height(sd_backup_path, _get_probed_video_height(part_path))
                        break

                    return part_path, f"{source_label}|{status}"
                except asyncio.CancelledError:
                    raise
                except asyncio.TimeoutError:
                    LOGGER.warning("Single-API candidate timed out (%.1fs): %s", cand_budget, active_ep)
                    break
                except Exception as exc:
                    LOGGER.debug("Single-API candidate failed (%s): %s", active_ep, exc)
                    break

        # If HD extract failed or timed out, promote the verified SD backup immediately
        if sd_backup_path and os.path.isfile(sd_backup_path):
            os.replace(sd_backup_path, part_path)
            h = _get_probed_video_height(sd_backup_path)
            if h:
                _record_probed_video_height(part_path, h)
            sd_backup_path = None
            return part_path, sd_backup_source
    finally:
        if sd_backup_path and os.path.exists(sd_backup_path):
            try:
                os.remove(sd_backup_path)
            except Exception:
                pass

    try:
        if os.path.exists(part_path):
            os.remove(part_path)
    except Exception:
        pass
    return None, None


# ---------------------------------------------------------------------------
# Public Single-API Download & Direct Stream Entry Points
# ---------------------------------------------------------------------------


async def _run_race_download_media(
    query: str,
    target_filepath: str,
    dl_type: str = "audio",
    yt_url: Optional[str] = None,
    expected_duration_sec: int = 0,
    direct_url: Optional[str] = None,
    expected_title: Optional[str] = None,
    progress_cb: Optional[Callable] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Core single-API download worker with 0ms local validated cache hits."""
    os.makedirs(os.path.dirname(target_filepath) or "downloads", exist_ok=True)
    expected_vidid = _extract_yt_vidid(query) or _extract_yt_vidid(yt_url)

    # 1. Instant 0ms local validated cache hit (segregated by audio vs video)
    if os.path.isfile(target_filepath):
        if is_validated_local_media(target_filepath, dl_type):
            await _emit_progress(progress_cb, 1, 1)
            return target_filepath, "cache"
        valid, status = await _validate_downloaded_media(
            target_filepath,
            expected_duration_sec=expected_duration_sec,
            expected_title=expected_title,
            expected_vidid=expected_vidid,
            dl_type=dl_type,
        )
        if valid:
            if status == "verified":
                mark_validated_local_media(target_filepath, dl_type)
            await _emit_progress(progress_cb, 1, 1)
            return target_filepath, "cache"
        try:
            os.remove(target_filepath)
        except Exception:
            pass

    nonce = hashlib.sha1(f"{query}:{time.monotonic_ns()}".encode("utf-8", "ignore")).hexdigest()[:8]
    ext = "mp4" if dl_type == "video" else "mp3"
    part_path = f"{target_filepath}.{nonce}.{ext}.part"

    won_part, raw_source = await _download_from_single_api(
        query=query,
        dl_type=dl_type,
        part_path=part_path,
        yt_url=yt_url,
        expected_duration_sec=expected_duration_sec,
        direct_url=direct_url,
        expected_title=expected_title,
        progress_cb=progress_cb,
    )

    if won_part and os.path.isfile(won_part):
        source_label = str(raw_source or "api")
        verified = source_label.endswith("|verified")
        clean_source = source_label.split("|", 1)[0]
        try:
            os.replace(won_part, target_filepath)
            if verified:
                mark_validated_local_media(target_filepath, dl_type)
            return target_filepath, clean_source
        except Exception:
            try:
                if os.path.exists(won_part):
                    os.remove(won_part)
            except Exception:
                pass
    return None, None


async def race_download_media(
    query: str,
    target_filepath: str,
    dl_type: str = "audio",
    yt_url: Optional[str] = None,
    expected_duration_sec: int = 0,
    direct_url: Optional[str] = None,
    expected_title: Optional[str] = None,
    progress_cb: Optional[Callable] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Fast single-API media downloader with waiter-counted in-flight deduplication.
    Cancelling one chat's request cancels the underlying download ONLY if no other chat is waiting.
    """
    inflight_key = f"{os.path.abspath(target_filepath)}:{dl_type}"
    task = _INFLIGHT_DOWNLOADS.get(inflight_key)
    if task is None or task.done():
        task = asyncio.create_task(
            _run_race_download_media(
                query,
                target_filepath,
                dl_type=dl_type,
                yt_url=yt_url,
                expected_duration_sec=expected_duration_sec,
                direct_url=direct_url,
                expected_title=expected_title,
                progress_cb=progress_cb,
            )
        )
        _INFLIGHT_DOWNLOADS[inflight_key] = task
        _INFLIGHT_WAITERS[inflight_key] = 0

    _INFLIGHT_WAITERS[inflight_key] = _INFLIGHT_WAITERS.get(inflight_key, 0) + 1
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        remaining = max(0, _INFLIGHT_WAITERS.get(inflight_key, 1) - 1)
        _INFLIGHT_WAITERS[inflight_key] = remaining
        if remaining == 0 and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(task, timeout=3.0)
            except BaseException:
                pass
        raise
    else:
        _INFLIGHT_WAITERS[inflight_key] = max(0, _INFLIGHT_WAITERS.get(inflight_key, 1) - 1)
    finally:
        if task.done() and _INFLIGHT_DOWNLOADS.get(inflight_key) is task:
            _INFLIGHT_DOWNLOADS.pop(inflight_key, None)
            _INFLIGHT_WAITERS.pop(inflight_key, None)


async def resolve_direct_stream_url(
    link: str,
    dl_type: str = "audio",
    query_or_id: Optional[str] = None,
    timeout_sec: float = 3.5,
    expected_duration_sec: int = 0,
    expected_title: Optional[str] = None,
) -> Optional[str]:
    """Resolve a direct playable stream URL from the single configured `API_URL` with a hard deadline."""
    api_url = get_api_url()
    if not api_url:
        return None
    api_key = get_api_key()
    client = _get_shared_http_client()
    expected_vidid = _extract_yt_vidid(query_or_id) or _extract_yt_vidid(link)
    candidates = _build_api_candidates(
        api_url, query_or_id or link, dl_type, api_key, yt_url=link
    )
    total_deadline_sec = max(4.0, float(timeout_sec) + 2.0)
    deadline_at = time.monotonic() + total_deadline_sec

    for idx in range(min(2, len(candidates))):
        remaining = deadline_at - time.monotonic()
        if remaining <= 0.5:
            break
        cand_key = api_key
        for attempt in range(2 if _get_api_key_pool_size() > 1 else 1):
            remaining = deadline_at - time.monotonic()
            if remaining <= 0.5:
                break
            if attempt > 0:
                next_key = get_api_key()
                if not next_key or next_key == cand_key:
                    break
                cand_key = next_key
            cand_list = (
                candidates
                if cand_key == api_key
                else _build_api_candidates(api_url, query_or_id or link, dl_type, cand_key, yt_url=link)
            )
            if idx >= len(cand_list):
                break
            ep, params = cand_list[idx]
            per_req_sec = max(1.5, min(float(timeout_sec), remaining))
            req_timeout = httpx.Timeout(per_req_sec, connect=min(2.5, per_req_sec), read=per_req_sec)
            hit_429 = False

            async def _probe_once() -> Tuple[Optional[str], bool]:
                stream_kwargs: Dict[str, Any] = {"timeout": req_timeout}
                if params:
                    stream_kwargs["params"] = params
                async with client.stream("GET", ep, **stream_kwargs) as resp:
                    if _handle_rate_limit_response(cand_key, resp):
                        return None, True
                    if resp.status_code not in (200, 206):
                        return None, False
                    headers = resp.headers or {}
                    ctype = str(headers.get("content-type") or "").lower()
                    cdisp = str(headers.get("content-disposition") or "")
                    resp_url = str(getattr(resp, "url", "") or ep)
                    if "application/json" in ctype or "text/plain" in ctype:
                        raw = await resp.aread()
                        payload = json.loads(raw.decode("utf-8", "ignore"))
                        ok_meta, _ = _response_matches_expected(
                            resp_url=resp_url,
                            content_disposition=cdisp,
                            json_payload=payload if isinstance(payload, dict) else None,
                            expected_vidid=expected_vidid,
                            expected_duration_sec=expected_duration_sec,
                            expected_title=expected_title,
                        )
                        if not ok_meta:
                            return None, False
                        resolved = _extract_media_url(payload, base_url=resp_url, dl_type=dl_type)
                        if resolved:
                            return _attach_api_key_if_same_origin(resolved, resp_url, cand_key), False
                    elif "text/html" not in ctype:
                        if dl_type == "video" and _is_audio_only_response(ctype, cdisp, resp_url):
                            return None, False
                        return resp_url, False
                    return None, False

            try:
                found_url, hit_429 = await asyncio.wait_for(
                    _probe_once(),
                    timeout=max(0.5, min(per_req_sec + 0.5, remaining)),
                )
                if found_url:
                    return found_url
            except asyncio.CancelledError:
                raise
            except Exception:
                break
            if not hit_429:
                break
    return None


async def resolve_fast_video_stream_url(
    query: str,
    timeout_sec: float = 3.5,
) -> Optional[str]:
    """Resolve a fast HD video stream URL from the single configured `API_URL`."""
    return await resolve_direct_stream_url(
        query, dl_type="video", query_or_id=query, timeout_sec=timeout_sec
    )
