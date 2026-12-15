"""
Resilient, fast DM Track Info fetcher & parser for ?start=info_<vidid>.
Races lightweight YouTube watch HTML + oEmbed, primary API /details, and
safe VideosSearch fallback so clicking a group Now Playing blue title ALWAYS
displays track info + YouTube link cleanly in DM without hanging or crashing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Dict, Optional

LOGGER = logging.getLogger(__name__)

_VIDID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")
_TRACK_INFO_CACHE: Dict[str, tuple[float, Dict[str, str]]] = {}
_CACHE_TTL_SEC = 600.0
_CACHE_MAX_ITEMS = 300

_YT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def extract_clean_vidid(raw: Any) -> Optional[str]:
    """Extract an 11-character YouTube video ID from an info_/vid_/live_ token, ID, or URL."""
    text = str(raw or "").strip()
    for prefix in ("info_", "vid_", "live_"):
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
    if not text:
        return None
    if _VIDID_RE.match(text):
        return text
    m = re.search(
        r"(?:youtube\.com/(?:watch\?.*v=|shorts/|embed/|live/)|youtu\.be/)([a-zA-Z0-9_-]{11})",
        text,
    )
    if m:
        return m.group(1)
    return None


def format_duration_from_seconds(raw_sec: Any, fallback: str = "N/A") -> str:
    """Format raw seconds or duration string cleanly into MM:SS or H:MM:SS."""
    if raw_sec is None:
        return fallback
    if isinstance(raw_sec, str):
        s = raw_sec.strip()
        if not s or s.lower() in ("none", "null", "n/a", "unknown"):
            return fallback
        if ":" in s:
            return s
        if not s.isdigit():
            return s
        raw_sec = int(s)
    try:
        sec = int(float(raw_sec))
    except Exception:
        return fallback
    if sec <= 0:
        return fallback
    mins, secs = divmod(sec, 60)
    hrs, mins = divmod(mins, 60)
    return f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"


def format_compact_views(raw_views: Any) -> str:
    """Format integer or string view counts into compact human-readable form."""
    if raw_views is None:
        return "N/A"
    if isinstance(raw_views, dict):
        raw_views = raw_views.get("short") or raw_views.get("text") or raw_views.get("count")
    text = str(raw_views or "").strip()
    if not text or text.lower() in ("none", "null", "n/a"):
        return "N/A"
    digits_only = text.replace(",", "").replace(" ", "")
    if digits_only.isdigit():
        num = int(digits_only)
        if num >= 1_000_000_000:
            return f"{num / 1_000_000_000:.1f}B views"
        if num >= 1_000_000:
            return f"{num / 1_000_000:.1f}M views"
        if num >= 1_000:
            return f"{num / 1_000:.1f}K views"
        return f"{num} views"
    return text


def _unescape_json_string(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except Exception:
        return raw.replace('\\"', '"').replace("\\/", "/").replace("\\n", " ")


def parse_youtube_watch_html(html_text: str, vidid: str) -> Dict[str, str]:
    """
    Lightweight regex extractor over YouTube watch page HTML.
    Pulls title, duration, views, publish date, channel name & channel URL
    directly from watch HTML without relying on fragile scraper schemas.
    """
    if not html_text:
        return {}
    out: Dict[str, str] = {
        "link": f"https://www.youtube.com/watch?v={vidid}",
        "thumbnail": f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg",
    }

    # Prefer the videoDetails block when present so we never pick a recommended video's fields
    vd_idx = html_text.find('"videoDetails":{')
    vd_slice = html_text[vd_idx : vd_idx + 4000] if vd_idx != -1 else html_text[:25000]

    m_title = re.search(r'"title":"((?:[^"\\]|\\.)+)"', vd_slice)
    if m_title:
        t = _unescape_json_string(m_title.group(1)).strip()
        if t:
            out["title"] = t

    m_len = re.search(r'"lengthSeconds":"(\d+)"', vd_slice)
    if m_len:
        out["duration"] = format_duration_from_seconds(int(m_len.group(1)))

    m_views = re.search(r'"viewCount":"(\d+)"', vd_slice)
    if m_views:
        out["views"] = format_compact_views(m_views.group(1))

    m_author = re.search(r'"author":"((?:[^"\\]|\\.)+)"', vd_slice)
    if not m_author:
        m_author = re.search(r'"ownerChannelName":"((?:[^"\\]|\\.)+)"', html_text[:80000])
    if m_author:
        ch = _unescape_json_string(m_author.group(1)).strip()
        if ch:
            out["channel"] = ch

    m_cid = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]+)"', vd_slice)
    if not m_cid:
        m_cid = re.search(r'"externalChannelId":"(UC[a-zA-Z0-9_-]+)"', html_text[:80000])
    if m_cid:
        out["channellink"] = f"https://www.youtube.com/channel/{m_cid.group(1)}"

    m_pub = re.search(r'"publishDate":"([^"]+)"', html_text[:120000])
    if not m_pub:
        m_pub = re.search(r'"uploadDate":"([^"]+)"', html_text[:120000])
    if m_pub:
        pub = _unescape_json_string(m_pub.group(1)).strip()
        if "T" in pub:
            pub = pub.split("T", 1)[0]
        if pub:
            out["published"] = pub

    return out


def normalize_track_info_record(
    raw: Dict[str, Any],
    vidid: Optional[str],
    default_thumb: str = "",
) -> Dict[str, str]:
    """Normalize any partial metadata payload into safe, complete fields for start_6."""
    watch_url = f"https://www.youtube.com/watch?v={vidid}" if vidid else ""

    title = str(raw.get("title") or "").strip()
    if not title and vidid:
        title = f"YouTube Track ({vidid})"

    duration = format_duration_from_seconds(
        raw.get("duration") or raw.get("duration_min") or raw.get("duration_sec"),
        fallback="N/A",
    )

    views = format_compact_views(raw.get("views") or raw.get("viewCount") or raw.get("view_count"))

    published = str(
        raw.get("published")
        or raw.get("publishedTime")
        or raw.get("publish_date")
        or raw.get("upload_date")
        or "N/A"
    ).strip() or "N/A"

    channel_raw = raw.get("channel")
    if isinstance(channel_raw, dict):
        channel_name = str(channel_raw.get("name") or "").strip()
        channel_link = str(channel_raw.get("link") or "").strip()
    else:
        channel_name = str(
            channel_raw or raw.get("author") or raw.get("author_name") or raw.get("uploader") or ""
        ).strip()
        channel_link = str(
            raw.get("channellink")
            or raw.get("channel_url")
            or raw.get("author_url")
            or raw.get("uploader_url")
            or ""
        ).strip()

    if not channel_name:
        channel_name = "YouTube"
    if not channel_link or not channel_link.startswith(("http://", "https://")):
        channel_link = watch_url or "https://www.youtube.com"

    link = str(raw.get("link") or raw.get("url") or watch_url or "").strip()
    if not link.startswith(("http://", "https://")):
        link = watch_url or "https://www.youtube.com"

    thumb = ""
    raw_thumb = raw.get("thumbnail") or raw.get("thumb") or raw.get("thumbnail_url")
    if not raw_thumb and isinstance(raw.get("thumbnails"), list) and raw["thumbnails"]:
        first_t = raw["thumbnails"][0]
        if isinstance(first_t, dict):
            raw_thumb = first_t.get("url")
        elif isinstance(first_t, str):
            raw_thumb = first_t
    if isinstance(raw_thumb, str) and raw_thumb.startswith(("http://", "https://")):
        candidate = raw_thumb.split("?")[0]
        # Telegram send_photo rejects .webp URLs (e.g. YouTube vi_webp thumbnails)
        if not candidate.lower().endswith(".webp") and "/vi_webp/" not in candidate.lower():
            thumb = candidate
    if not thumb:
        thumb = (
            f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
            if vidid
            else (default_thumb or "")
        )

    return {
        "title": title,
        "duration": duration,
        "views": views,
        "published": published,
        "channellink": channel_link,
        "channel": channel_name,
        "link": link,
        "thumbnail": thumb,
    }


def build_track_info_caption(
    template: str,
    info: Dict[str, str],
    bot_mention: str,
) -> str:
    """
    Safely format the start_6 Track Information HTML caption:
    - Escapes all user/YouTube text fields.
    - Quotes the channel href so Telegram/Pyrogram HTML parser never chokes.
    - Normalizes mismatched <u><b>...</u></b> tags into valid <u><b>...</b></u>.
    """
    import html as _html

    safe_ch_link = _html.escape(str(info.get("channellink") or "https://www.youtube.com"), quote=True)
    rendered = template.format(
        _html.escape(str(info.get("title") or "Track")),
        _html.escape(str(info.get("duration") or "N/A")),
        _html.escape(str(info.get("views") or "N/A")),
        _html.escape(str(info.get("published") or "N/A")),
        f'"{safe_ch_link}"',
        _html.escape(str(info.get("channel") or "YouTube")),
        str(bot_mention or ""),
    )
    return rendered.replace("</u></b>", "</b></u>")


def _merge_track_info(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for k, v in (extra or {}).items():
        if v is None:
            continue
        cur = merged.get(k)
        s_val = str(v).strip() if not isinstance(v, dict) else v
        if not s_val or (isinstance(s_val, str) and s_val.upper() == "N/A"):
            continue
        if not cur or (isinstance(cur, str) and cur.strip().upper() in ("", "N/A", "YOUTUBE")):
            merged[k] = v
    return merged


def _cache_get(key: str) -> Optional[Dict[str, str]]:
    item = _TRACK_INFO_CACHE.get(key)
    if not item:
        return None
    exp, val = item
    if exp <= time.monotonic():
        _TRACK_INFO_CACHE.pop(key, None)
        return None
    return dict(val)


def _cache_set(key: str, val: Dict[str, str]) -> None:
    now = time.monotonic()
    if len(_TRACK_INFO_CACHE) >= _CACHE_MAX_ITEMS:
        for k in [k for k, (exp, _) in _TRACK_INFO_CACHE.items() if exp <= now]:
            _TRACK_INFO_CACHE.pop(k, None)
        if len(_TRACK_INFO_CACHE) >= _CACHE_MAX_ITEMS:
            _TRACK_INFO_CACHE.clear()
    _TRACK_INFO_CACHE[key] = (now + _CACHE_TTL_SEC, dict(val))


async def _fetch_from_watch_and_oembed(vidid: str) -> Dict[str, Any]:
    from LakshmanMusic.platforms.race_downloader import _get_shared_http_client

    client = _get_shared_http_client()
    watch_url = f"https://www.youtube.com/watch?v={vidid}"

    async def _get_html() -> Dict[str, Any]:
        try:
            r = await client.get(watch_url, headers=_YT_HEADERS, timeout=5.0)
            if r.status_code == 200 and r.text:
                return parse_youtube_watch_html(r.text, vidid)
        except Exception:
            pass
        return {}

    async def _get_oembed() -> Dict[str, Any]:
        try:
            r = await client.get(
                "https://www.youtube.com/oembed",
                params={"url": watch_url, "format": "json"},
                timeout=4.5,
            )
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict) and data.get("title"):
                    return {
                        "title": data.get("title"),
                        "channel": data.get("author_name"),
                        "channellink": data.get("author_url"),
                        "thumbnail": data.get("thumbnail_url"),
                        "link": watch_url,
                    }
        except Exception:
            pass
        return {}

    html_res, oe_res = await asyncio.gather(_get_html(), _get_oembed(), return_exceptions=True)
    merged: Dict[str, Any] = {}
    if isinstance(html_res, dict):
        merged = _merge_track_info(merged, html_res)
    if isinstance(oe_res, dict):
        merged = _merge_track_info(merged, oe_res)
    return merged


async def _fetch_from_api_details(watch_url: str) -> Dict[str, Any]:
    try:
        from LakshmanMusic.platforms.race_downloader import race_api_json

        data = await race_api_json("/details", {"link": watch_url}, timeout_sec=5.0)
        if isinstance(data, dict) and data.get("title"):
            return data
    except Exception:
        pass
    return {}


async def _fetch_from_videos_search(watch_url: str) -> Dict[str, Any]:
    search_classes = []
    try:
        from py_yt import VideosSearch as _PyYtVS

        search_classes.append(_PyYtVS)
    except Exception:
        pass
    try:
        from youtubesearchpython.__future__ import VideosSearch as _YtspVS

        search_classes.append(_YtspVS)
    except Exception:
        pass

    for cls in search_classes:
        try:
            res = await asyncio.wait_for(cls(watch_url, limit=1).next(), timeout=5.0)
            items = (res or {}).get("result") or []
            if items and isinstance(items[0], dict):
                return items[0]
        except Exception:
            continue
    return {}


async def fetch_dm_track_info(
    raw_query: str,
    default_thumb: str = "",
) -> Optional[Dict[str, str]]:
    """
    Fast, resilient track info resolver for ?start=info_<vidid>.
    Races YouTube watch HTML + oEmbed, API /details, and VideosSearch in parallel.
    """
    clean_raw = str(raw_query or "").replace("info_", "", 1).strip()
    if not clean_raw:
        return None

    vidid = extract_clean_vidid(clean_raw)
    cache_key = vidid or clean_raw
    cached = _cache_get(cache_key)
    if cached:
        return cached

    if not vidid:
        # Non-YouTube / social IDs (e.g. soc_<hash>) cannot be queried as YouTube IDs
        return None

    watch_url = f"https://www.youtube.com/watch?v={vidid}"
    tasks = [
        asyncio.create_task(_fetch_from_watch_and_oembed(vidid)),
        asyncio.create_task(_fetch_from_api_details(watch_url)),
        asyncio.create_task(_fetch_from_videos_search(watch_url)),
    ]

    merged: Dict[str, Any] = {}
    pending = set(tasks)
    try:
        # Wait up to 6.5s total; return as soon as we have title + rich metadata,
        # or give remaining fast tasks a tiny 0.45s window to enrich views/published.
        deadline = time.monotonic() + 6.5
        while pending:
            remaining = max(0.05, deadline - time.monotonic())
            if merged.get("title"):
                # Already have title; if we also have duration + views + channel, finish now!
                has_rich = (
                    merged.get("duration") or merged.get("duration_min") or merged.get("duration_sec")
                ) and (
                    merged.get("views") or merged.get("viewCount") or merged.get("view_count")
                ) and (
                    merged.get("channel") or merged.get("author")
                )
                if has_rich:
                    break
                remaining = min(remaining, 0.45)

            done, pending = await asyncio.wait(
                pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED
            )
            if not done:
                break
            for finished in done:
                if finished.cancelled() or finished.exception() is not None:
                    continue
                res = finished.result()
                if isinstance(res, dict) and res:
                    merged = _merge_track_info(merged, res)
    finally:
        for p in pending:
            if not p.done():
                p.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    normalized = normalize_track_info_record(merged, vidid, default_thumb=default_thumb)
    if normalized.get("title"):
        _cache_set(cache_key, normalized)
    return normalized
