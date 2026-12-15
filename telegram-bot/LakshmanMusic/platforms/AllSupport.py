#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import hashlib
import os
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import httpx

# -------------------------------------------------------------
# Configuration from all_platforms.py
# -------------------------------------------------------------
from LakshmanMusic.platforms.race_downloader import (
    _get_shared_http_client,
    get_api_key,
    get_api_url,
    get_music_api_key,
    get_music_mirrors,
    race_api_json,
    race_download_media,
)
from LakshmanMusic.utils.url_safety import is_safe_public_url

DIRECT_MEDIA_PLATFORMS = {
    "instagram",
    "tiktok",
    "twitter",
    "facebook",
    "soundcloud",
    "reddit",
    "snapchat",
    "vimeo",
    "dailymotion",
    "pinterest",
    "threads",
    "twitch",
    "kick",
    "bilibili",
    "streamable",
    "rumble",
    "bandcamp",
    "mixcloud",
    "audiomack",
    "tumblr",
    "vk",
    "coub",
    "terabox",
}


def format_duration_mmss(raw_val: Any, fallback: str = "01:00") -> str:
    """Normalize integer seconds or duration strings into MM:SS / H:MM:SS for PyTgCalls & play.py."""
    if raw_val is None:
        return fallback
    if isinstance(raw_val, (int, float)):
        sec = max(0, int(raw_val))
        if sec <= 0:
            return fallback
        m, s = divmod(sec, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    s_val = str(raw_val).strip()
    if not s_val or s_val.lower() in ("none", "unknown", "live", "0", "00:00", "0:00"):
        return fallback
    if ":" in s_val:
        parts = [p.strip() for p in s_val.split(":")]
        if all(p.isdigit() for p in parts):
            return ":".join(f"{int(p):02d}" if i > 0 or len(parts) == 2 else str(int(p)) for i, p in enumerate(parts))
    if s_val.isdigit():
        return format_duration_mmss(int(s_val), fallback=fallback)
    return fallback

API_URL = get_api_url()
API_KEY = get_api_key()
DEFAULT_API_URL = API_URL
DEFAULT_API_KEY = API_KEY

_META_CACHE_TTL_SEC = 600.0
_META_CACHE_MAX = 300
_EXTRACT_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_DETAILS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def _meta_cache_get(store: Dict[str, Tuple[float, Dict[str, Any]]], key: str) -> Optional[Dict[str, Any]]:
    item = store.get(key)
    if not item:
        return None
    exp, payload = item
    if exp <= time.monotonic():
        store.pop(key, None)
        return None
    return dict(payload)


def _meta_cache_set(store: Dict[str, Tuple[float, Dict[str, Any]]], key: str, payload: Dict[str, Any]) -> None:
    if not key or not isinstance(payload, dict) or not payload:
        return
    now = time.monotonic()
    if len(store) >= _META_CACHE_MAX:
        for k in [k for k, (exp, _) in store.items() if exp <= now]:
            store.pop(k, None)
        if len(store) >= _META_CACHE_MAX:
            store.clear()
    store[key] = (now + _META_CACHE_TTL_SEC, dict(payload))


class AllSupport:
    """
    Universal All Platforms Client API SDK.
    Consolidates 30+ supported platforms including:
    YouTube, Spotify, JioSaavn, Apple Music, SoundCloud, Instagram, TikTok,
    Twitter/X, Facebook, Deezer, Gaana, Resso, Bilibili, Pinterest, Terabox,
    Dailymotion, Tidal, Reddit, Snapchat, Twitch, Kick, Threads, Tumblr,
    Vimeo, Audiomack, Bandcamp, Boomplay, Mixcloud, and more.

    Compatible as a drop-in replacement or companion to Spotify.py and Youtube.py
    for Telegram voice chat music bots (YukkiMusic, AnonXMusic, FallenMusic, AviaxMusic).
    """

    PLATFORM_PATTERNS = [
        ("spotify", r"(?:open\.|music\.)?spotify\.com|spotify:"),
        ("applemusic", r"(?:music|itunes)\.apple\.com"),
        ("jiosaavn", r"(?:jiosaavn|saavn)\.com"),
        ("youtube", r"(?:youtube\.com|youtu\.be)"),
        ("soundcloud", r"soundcloud\.com"),
        ("instagram", r"(?:instagram\.com|instagr\.am)"),
        ("tiktok", r"(?:tiktok\.com|douyin\.com)"),
        ("twitter", r"(?:twitter\.com|(?:^|[\/\.])x\.com)"),
        ("facebook", r"(?:facebook\.com|fb\.watch)"),
        ("deezer", r"deezer\.com"),
        ("gaana", r"gaana\.com"),
        ("resso", r"resso\.(?:com|link)"),
        ("bilibili", r"(?:bilibili\.com|b23\.tv)"),
        ("pinterest", r"(?:pinterest\.com|pin\.it)"),
        ("terabox", r"(?:terabox|1024tera)"),
        ("dailymotion", r"(?:dailymotion\.com|dai\.ly)"),
        ("tidal", r"tidal\.com"),
        ("reddit", r"reddit\.com"),
        ("snapchat", r"(?:snapchat\.com|story\.snapchat\.com)"),
        ("twitch", r"twitch\.tv"),
        ("kick", r"kick\.com"),
        ("threads", r"threads\.net"),
        ("tumblr", r"tumblr\.com"),
        ("vimeo", r"vimeo\.com"),
        ("audiomack", r"audiomack\.com"),
        ("bandcamp", r"bandcamp\.com"),
        ("boomplay", r"boomplay\.com"),
        ("mixcloud", r"mixcloud\.com"),
        ("anghami", r"anghami\.com"),
        ("vk", r"vk\.com"),
        ("rumble", r"rumble\.com"),
        ("streamable", r"streamable\.com"),
        ("okru", r"ok\.ru"),
        ("coub", r"coub\.com"),
    ]

    def __init__(self, api_key: Optional[str] = None, api_url: Optional[str] = None):
        self.api_key = (
            api_key if api_key is not None else (os.environ.get("API_KEY") or get_api_key())
        ).strip()
        raw_url = (
            api_url if api_url is not None else (os.environ.get("API_URL") or get_api_url())
        )
        self.api_url = str(raw_url or "").strip().rstrip("/")

    def _get_params(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        params = {}
        if self.api_key:
            params["api_key"] = self.api_key
        if extra:
            params.update({k: v for k, v in extra.items() if v is not None})
        return params

    def detect_platform(self, url_or_query: str) -> str:
        """
        Auto-detect the platform of a given URL or query.
        Returns the platform identifier string (e.g. 'spotify', 'youtube', 'jiosaavn').
        """
        s = str(url_or_query).strip()
        if not s:
            return "generic"

        # Check for Spotify URI/id shorthand
        if s.startswith("spot_"):
            return "spotify"

        # Check 11-char YouTube Video ID
        if re.match(r"^[a-zA-Z0-9_-]{11}$", s):
            return "youtube"

        for platform, pattern in self.PLATFORM_PATTERNS:
            if re.search(pattern, s, re.IGNORECASE):
                return platform

        if "http://" in s or "https://" in s:
            return "generic"

        return "youtube"

    async def valid(self, link: str) -> bool:
        """Check if a URL or query string is valid and supported."""
        if not link or not isinstance(link, str):
            return False
        s = link.strip()
        if not s:
            return False

        # Spotify/Apple/JioSaavn/YouTube or any recognized pattern
        for _, pattern in self.PLATFORM_PATTERNS:
            if re.search(pattern, s, re.IGNORECASE):
                return True

        if s.startswith("spot_") or re.match(r"^[a-zA-Z0-9_-]{11}$", s):
            return True

        # Valid http/https URL
        if re.match(r"^https?://[^\s]+", s):
            return True

        return False

    def get_stream_url(self, query_or_id: str, dl_type: str = "audio", quality: int = 720) -> str:
        """
        Construct a direct stream / download URL with API key for music bots.
        """
        s = str(query_or_id).strip()
        # If it is an endpoint on self.api_url or direct API stream path
        if s.startswith("/api/") or s.startswith("/downloads/"):
            sep = "&" if "?" in s else "?"
            key_param = f"{sep}api_key={self.api_key}" if (self.api_key and "api_key=" not in s) else ""
            return f"{self.api_url}{s}{key_param}"

        if s.startswith("http://") or s.startswith("https://"):
            # Only treat as stream URL if it belongs to our API stream/download or direct media CDN
            if self.api_url in s:
                if self.api_key and "api_key=" not in s:
                    sep = "&" if "?" in s else "?"
                    return f"{s}{sep}api_key={self.api_key}"
                return s
            # Direct media extensions
            if any(s.split("?")[0].lower().endswith(ext) for ext in (".mp3", ".m4a", ".mp4", ".ogg", ".wav", ".flac", ".opus")):
                return s
            # Raw web pages (instagram.com, tiktok.com, saavn.com, etc.) must be queried through /download
            safe_link = urllib.parse.quote(s)
            extension = "mp3" if dl_type == "audio" else "mp4"
            if self.api_key:
                return f"{self.api_url}/download?query={safe_link}&dl_type={dl_type}&api_key={self.api_key}"
            return f"{self.api_url}/download?query={safe_link}&dl_type={dl_type}&quality={quality}"

        safe_query = urllib.parse.quote(s)
        extension = "mp3" if dl_type == "audio" else "mp4"

        # Check 11-char YouTube ID
        if re.match(r"^[a-zA-Z0-9_-]{11}$", s):
            if self.api_key:
                return f"{self.api_url}/downloads/{self.api_key}/{safe_query}.{extension}"
            return f"{self.api_url}/download?query={safe_query}&dl_type={dl_type}&quality={quality}"

        if self.api_key:
            return f"{self.api_url}/download?query={safe_query}&dl_type={dl_type}&api_key={self.api_key}"
        return f"{self.api_url}/download?query={safe_query}&dl_type={dl_type}&quality={quality}"

    async def download_track(self, link: str, chat_id: Optional[int] = None, *args, **kwargs) -> Optional[str]:
        """
        Voicechat bot helper: construct direct stream URL for a given track link or resolved direct URL.
        """
        return None

    async def download(
        self,
        link: str,
        mystic=None,
        video: bool = False,
        videoid: Optional[str] = None,
        songaudio: bool = False,
        songvideo: bool = False,
        format_id: Optional[str] = None,
        title: Optional[str] = None,
        instant: Optional[bool] = None,
        *args,
        **kwargs,
    ) -> Tuple[Optional[str], bool]:
        """
        Race configured API mirrors concurrently for any platform track.
        Returns (local_file_path, True) on first download winner, or (stream_link, False).
        """
        target = videoid or link
        dl_type = "video" if (video or songvideo) else "audio"
        ext = "mp4" if dl_type == "video" else "mp3"
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(target))[:48] or "track"
        fp = os.path.join("downloads", f"all_{safe_id}.{ext}")
        cached_meta = _meta_cache_get(_EXTRACT_CACHE, str(link or "").strip()) or {}
        direct_cdn = (
            cached_meta.get("video_url") or cached_meta.get("download_url")
            if dl_type == "video"
            else cached_meta.get("audio_url") or cached_meta.get("download_url")
        )
        exp_dur = int(kwargs.get("expected_duration_sec") or cached_meta.get("duration") or 0)
        progress_cb = kwargs.get("progress_cb")
        won_path, _src = await race_download_media(
            str(target),
            fp,
            dl_type,
            yt_url=str(link),
            expected_duration_sec=exp_dur,
            direct_url=direct_cdn if isinstance(direct_cdn, str) else None,
            progress_cb=progress_cb,
        )
        if won_path:
            return won_path, True
        stream_link = self.get_stream_url(target, dl_type=dl_type)
        return stream_link, False

    async def extract_async(self, url: str) -> Dict[str, Any]:
        """
        Fast multi-platform extractor:
        1. Returns instantly from 10-min TTL cache if recently resolved.
        2. Concurrently races /api/platform/extract and /api/get (tight 7s timeout).
        """
        clean_url = str(url or "").strip()
        if not clean_url:
            return {}
        cached = _meta_cache_get(_EXTRACT_CACHE, clean_url)
        if cached:
            return cached

        def _has_useful_payload(d: Any) -> bool:
            if not isinstance(d, dict) or not d:
                return False
            return bool(
                d.get("title")
                or d.get("audio_url")
                or d.get("video_url")
                or d.get("download_url")
                or d.get("formats")
            )

        tasks = [
            asyncio.create_task(race_api_json("/api/platform/extract", {"url": clean_url}, timeout_sec=7.0)),
            asyncio.create_task(race_api_json("/api/get", {"url": clean_url}, timeout_sec=7.0)),
        ]

        pending = set(tasks)
        best: Dict[str, Any] = {}
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for finished in done:
                    if finished.cancelled() or finished.exception() is not None:
                        continue
                    res = finished.result()
                    if _has_useful_payload(res):
                        best = res
                        for p in pending:
                            p.cancel()
                        if pending:
                            await asyncio.gather(*pending, return_exceptions=True)
                        _meta_cache_set(_EXTRACT_CACHE, clean_url, best)
                        return best
        finally:
            for p in pending:
                if not p.done():
                    p.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

        return best

    def extract(self, url: str) -> Dict[str, Any]:
        """Synchronous multi-platform extractor."""
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(
                f"{self.api_url}/api/get",
                params=self._get_params({"url": url})
            )
            resp.raise_for_status()
            return resp.json()

    async def search_async(self, query: str, limit: int = 5) -> Dict[str, Any]:
        """Search multi-platform media racing all configured mirrors."""
        data = await race_api_json("/search", {"q": query, "limit": limit}, timeout_sec=8.0)
        return data or {"result": []}

    def search(self, query: str, limit: int = 5) -> Dict[str, Any]:
        """Synchronous search wrapper."""
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            resp = client.get(
                f"{self.api_url}/search",
                params=self._get_params({"q": query, "limit": limit})
            )
            resp.raise_for_status()
            return resp.json()

    async def details_async(self, link_or_id: str) -> Dict[str, Any]:
        """Fetch track metadata details with 10-min TTL cache and snappy mirror race."""
        key = str(link_or_id or "").strip()
        cached = _meta_cache_get(_DETAILS_CACHE, key)
        if cached:
            return cached
        data = await race_api_json("/details", {"link": key}, timeout_sec=8.0)
        if isinstance(data, dict) and data:
            _meta_cache_set(_DETAILS_CACHE, key, data)
            return data
        return {}

    def details(self, link_or_id: str) -> Dict[str, Any]:
        """Synchronous details wrapper."""
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(
                f"{self.api_url}/details",
                params=self._get_params({"link": link_or_id})
            )
            resp.raise_for_status()
            return resp.json()

    async def track(self, link: str) -> Tuple[Dict[str, Any], Optional[str]]:
        """
        Resolve any platform link or query into standardized track details & track ID
        for voice chat music bot playback.
        - Direct social media platforms (Instagram Reels, TikTok, Facebook, X, SoundCloud, Vimeo, etc.)
          preserve their actual media stream URL instead of overwriting with random YouTube search matches.
        - DRM music platforms (Spotify, Apple Music, Deezer, JioSaavn, etc.) resolve metadata
          and match the best YouTube stream.
        Returns (track_details_dict, track_id).
        """
        platform = self.detect_platform(link)
        is_direct_social = platform in DIRECT_MEDIA_PLATFORMS
        title = f"{platform.title()} Media" if is_direct_social else "Track"
        vidid = None
        duration_min = "00:00"
        thumb = ""
        ytlink = ""
        query_info = link
        direct_stream_url = None
        direct_video_url = None

        if str(link).strip().lower().startswith(("http://", "https://")) and not is_safe_public_url(link):
            raise ValueError("Unsafe URL rejected")

        def _extract_urls_from_payload(payload: Dict[str, Any]) -> None:
            nonlocal direct_stream_url, direct_video_url
            if not isinstance(payload, dict):
                return
            if payload.get("audio_url") and not direct_stream_url:
                direct_stream_url = self.get_stream_url(payload["audio_url"], dl_type="audio")
            if payload.get("video_url") and not direct_video_url:
                direct_video_url = self.get_stream_url(payload["video_url"], dl_type="video")
            if payload.get("download_url"):
                dl_u = payload["download_url"]
                if not direct_stream_url:
                    direct_stream_url = self.get_stream_url(dl_u, dl_type="audio")
                if not direct_video_url:
                    direct_video_url = self.get_stream_url(dl_u, dl_type="video")
            formats = payload.get("formats")
            if isinstance(formats, list):
                for fmt in formats:
                    if not isinstance(fmt, dict):
                        continue
                    f_url = fmt.get("direct_url") or fmt.get("url")
                    if not f_url:
                        continue
                    f_type = str(fmt.get("type") or "").lower()
                    if f_type == "audio" and not direct_stream_url:
                        direct_stream_url = self.get_stream_url(f_url, dl_type="audio")
                    elif f_type == "video" and not direct_video_url:
                        direct_video_url = self.get_stream_url(f_url, dl_type="video")
                    elif not direct_stream_url:
                        direct_stream_url = self.get_stream_url(f_url, dl_type="audio")

        # 1. For direct social platforms, query /api/platform/extract FIRST; for music/YT, /details first
        if is_direct_social:
            try:
                extract_data = await self.extract_async(link)
                if extract_data:
                    if extract_data.get("title"):
                        title = str(extract_data.get("title")).strip() or title
                    raw_dur = extract_data.get("duration_string") or extract_data.get("duration")
                    duration_min = format_duration_mmss(raw_dur, fallback="01:00")
                    thumb = extract_data.get("thumbnail") or extract_data.get("thumb", "") or thumb
                    uploader = extract_data.get("uploader") or extract_data.get("author") or ""
                    query_info = f"{title} {uploader}".strip()
                    _extract_urls_from_payload(extract_data)
            except Exception:
                pass

            if not direct_stream_url:
                try:
                    data = await self.details_async(link)
                    if data:
                        if data.get("title") and title == f"{platform.title()} Media":
                            title = str(data.get("title")).strip() or title
                        if duration_min == "00:00":
                            duration_min = format_duration_mmss(
                                data.get("duration") or data.get("duration_min"), fallback="01:00"
                            )
                        thumb = thumb or data.get("thumb") or data.get("thumbnail", "")
                        _extract_urls_from_payload(data)
                except Exception:
                    pass

            # Keep the real social media track — DO NOT overwrite with random YouTube search!
            duration_min = format_duration_mmss(duration_min, fallback="01:00")
            soc_hash = hashlib.sha1(str(link).encode("utf-8", "ignore")).hexdigest()[:10]
            vidid = f"soc_{soc_hash}"
            track_details = {
                "title": title,
                "link": link,
                "original_url": link,
                "vidid": vidid,
                "duration_min": duration_min,
                "thumb": thumb,
                "query_info": query_info,
                "platform": platform,
                "stream_url": direct_stream_url or self.get_stream_url(link, dl_type="audio"),
                "video_stream_url": direct_video_url or self.get_stream_url(link, dl_type="video"),
                "direct_social": True,
            }
            return track_details, vidid

        # 2. Music / YouTube / Generic platform path
        try:
            data = await self.details_async(link)
            if data and data.get("title"):
                title = data.get("title", title)
                raw_id = data.get("id") or data.get("vidid")
                if raw_id and re.match(r"^[a-zA-Z0-9_-]{11}$", str(raw_id)):
                    vidid = str(raw_id)
                duration_min = format_duration_mmss(
                    data.get("duration", data.get("duration_min", "00:00")), fallback="00:00"
                )
                thumb = data.get("thumb") or data.get("thumbnail", "")
                ytlink = data.get("link") or (f"https://www.youtube.com/watch?v={vidid}" if vidid else "")
                query_info = f"{title} {data.get('artist', '')}".strip()
                _extract_urls_from_payload(data)
        except Exception:
            pass

        if not direct_stream_url and not vidid:
            try:
                extract_data = await self.extract_async(link)
                if extract_data and extract_data.get("title"):
                    title = extract_data.get("title", title)
                    raw_id = extract_data.get("id") or extract_data.get("vidid")
                    if raw_id and re.match(r"^[a-zA-Z0-9_-]{11}$", str(raw_id)):
                        vidid = str(raw_id)
                    duration_min = format_duration_mmss(
                        extract_data.get("duration_string", extract_data.get("duration", "00:00")),
                        fallback="00:00",
                    )
                    thumb = extract_data.get("thumbnail") or extract_data.get("thumb", "")
                    query_info = f"{title} {extract_data.get('uploader', '')}".strip()
                    _extract_urls_from_payload(extract_data)
            except Exception:
                pass

        # 3. If no vidid resolved yet (DRM music metadata -> YouTube match), search YouTube
        if not vidid:
            search_query = query_info if query_info != link else link
            try:
                search_res = await self.search_async(search_query, limit=1)
                results = search_res.get("result", [])
                if results and isinstance(results, list):
                    first = results[0]
                    vidid = first.get("id")
                    title = first.get("title", title)
                    duration_min = first.get("duration", duration_min)
                    ytlink = first.get("link", f"https://www.youtube.com/watch?v={vidid}")
                    if first.get("thumbnails"):
                        thumb = first["thumbnails"][0].get("url", thumb)
            except Exception:
                pass
            if not vidid:
                try:
                    from LakshmanMusic.platforms.Youtube import YouTube as _YT

                    yt_details, yt_vid = await _YT.track(search_query)
                    if yt_details and yt_vid:
                        vidid = yt_vid
                        title = yt_details.get("title") or title
                        duration_min = yt_details.get("duration_min") or duration_min
                        ytlink = yt_details.get("link") or f"https://www.youtube.com/watch?v={yt_vid}"
                        thumb = yt_details.get("thumb") or thumb
                except Exception:
                    pass

        if vidid and not thumb:
            thumb = f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"

        track_details = {
            "title": title,
            "link": ytlink or link,
            "vidid": vidid,
            "duration_min": duration_min,
            "thumb": thumb,
            "query_info": query_info,
            "platform": platform,
            "stream_url": direct_stream_url,
            "direct_social": False,
        }
        return track_details, vidid

    async def playlist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        """
        Fetch playlist tracks from supported platforms.
        Returns (list_of_track_names, playlist_id).
        """
        playlist_id = url.split("/")[-1].split("?")[0]
        try:
            client = _get_shared_http_client()
            resp = await client.get(
                f"{self.api_url}/playlist",
                params=self._get_params({"link": url, "limit": limit}),
                timeout=15.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                tracks = data.get("tracks") or data.get("result") or []
                if isinstance(tracks, list):
                    track_titles = []
                    for t in tracks:
                        if isinstance(t, str):
                            track_titles.append(t)
                        elif isinstance(t, dict):
                            title = t.get("title") or t.get("name")
                            artist = t.get("artist") or ""
                            if title:
                                track_titles.append(f"{title} {artist}".strip())
                    return track_titles, data.get("id", playlist_id)
        except Exception:
            pass

        return [], playlist_id

    async def album(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        """Alias to playlist() for album URLs."""
        return await self.playlist(url, limit=limit)

    async def artist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        """Alias to playlist() for artist discography / top tracks."""
        return await self.playlist(url, limit=limit)

    async def mix_async(self, query_or_id: str, limit: int = 15) -> Dict[str, Any]:
        """Fetch autoplay recommendations / artist mix tracks using /api/mix."""
        client = _get_shared_http_client()
        resp = await client.get(
            f"{self.api_url}/api/mix",
            params=self._get_params({"query": query_or_id, "limit": limit}),
            timeout=10.0,
        )
        resp.raise_for_status()
        return resp.json()

    def mix(self, query_or_id: str, limit: int = 15) -> Dict[str, Any]:
        """Synchronous mix wrapper."""
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(
                f"{self.api_url}/api/mix",
                params=self._get_params({"query": query_or_id, "limit": limit})
            )
            resp.raise_for_status()
            return resp.json()

    async def lyrics_async(self, query: str) -> Dict[str, Any]:
        """Fetch synchronized track lyrics using /api/lyrics."""
        client = _get_shared_http_client()
        resp = await client.get(
            f"{self.api_url}/api/lyrics",
            params=self._get_params({"q": query}),
            timeout=8.0,
        )
        resp.raise_for_status()
        return resp.json()

    def lyrics(self, query: str) -> Dict[str, Any]:
        """Synchronous lyrics wrapper."""
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(
                f"{self.api_url}/api/lyrics",
                params=self._get_params({"q": query})
            )
            resp.raise_for_status()
            return resp.json()


# Aliases for maximum drop-in flexibility
UniversalAPI = AllSupport
LakshmanAPI = AllSupport

# Global singleton instance for immediate use
all_support = AllSupport(api_key=API_KEY, api_url=API_URL)
