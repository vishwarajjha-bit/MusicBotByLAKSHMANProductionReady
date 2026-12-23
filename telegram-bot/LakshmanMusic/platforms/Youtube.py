"""
YouTube.py — Compact YouTube platform for LakshmanMusic
Original: LakshmanMusic/LakshmanMusic (GNU v3.0)
"""

import asyncio
import json
import logging
import os
import re
import time
import urllib.parse

import httpx


# ── Patch httpx 0.28+ proxies parameter for compatibility with youtubesearchpython
def _normalize_proxies(kwargs):
    if "proxies" in kwargs:
        p = kwargs.pop("proxies")
        if "proxy" not in kwargs and p:
            if isinstance(p, dict):
                kwargs["proxy"] = (
                    p.get("all://")
                    or p.get("https://")
                    or p.get("http://")
                    or next(iter(p.values()), None)
                )
            else:
                kwargs["proxy"] = p


_orig_async_client_init = httpx.AsyncClient.__init__


def _patched_async_client_init(self, *args, **kwargs):
    _normalize_proxies(kwargs)
    return _orig_async_client_init(self, *args, **kwargs)


_orig_client_init = httpx.Client.__init__


def _patched_client_init(self, *args, **kwargs):
    _normalize_proxies(kwargs)
    return _orig_client_init(self, *args, **kwargs)


_orig_post = httpx.post


def _patched_post(*args, **kwargs):
    _normalize_proxies(kwargs)
    return _orig_post(*args, **kwargs)


_orig_get = httpx.get


def _patched_get(*args, **kwargs):
    _normalize_proxies(kwargs)
    return _orig_get(*args, **kwargs)


httpx.AsyncClient.__init__ = _patched_async_client_init
httpx.Client.__init__ = _patched_client_init
httpx.post = _patched_post
httpx.get = _patched_get

# ── Config (strictly from environment) ───────────────────────
from LakshmanMusic.platforms.api_downloader import (
    get_api_key,
    get_api_url,
    get_music_api_key,
    get_music_mirrors,
    race_api_json,
    race_download_media,
    resolve_direct_stream_url,
    resolve_fast_video_stream_url,
)

API_URL = get_api_url()
API_KEY = get_api_key()

# ── Dynamic imports with graceful fallbacks ───────────────────
try:
    from pyrogram.enums import MessageEntityType
    from pyrogram.types import Message
except ImportError:

    class MessageEntityType:
        URL = "url"
        TEXT_LINK = "text_link"

    class Message:
        pass


try:
    from py_yt import VideosSearch as PyYtVideosSearch
except ImportError:
    PyYtVideosSearch = None

try:
    from youtubesearchpython.__future__ import Playlist, VideosSearch
except ImportError:
    VideosSearch = PyYtVideosSearch
    Playlist = None

try:
    from LakshmanMusic.utils.database import is_on_off
except ImportError:

    async def is_on_off(*a, **k):
        return True


try:
    from LakshmanMusic.utils.formatters import time_to_seconds
except ImportError:

    def time_to_seconds(s):
        if not s:
            return 0
        try:
            p = list(map(int, s.split(":")))
            return (
                (p[0] * 3600 + p[1] * 60 + p[2])
                if len(p) == 3
                else (p[0] * 60 + p[1]) if len(p) == 2 else p[0]
            )
        except Exception:
            return 0


# ── Utility helpers ───────────────────────────────────────────
def extract_vidid(q):
    if not q:
        return None
    q = str(q).strip()
    if re.match(r"^[a-zA-Z0-9_-]{11}$", q):
        return q
    try:
        parsed = urllib.parse.urlparse(q)
        if parsed.scheme in ("http", "https"):
            qs = urllib.parse.parse_qs(parsed.query)
            if qs.get("v"):
                cand = qs["v"][0].strip()
                if re.match(r"^[a-zA-Z0-9_-]{11}$", cand):
                    return cand
    except Exception:
        pass
    m = re.search(
        r'(?:(?:www\.|m\.|music\.)?youtube\.com/(?:[^/]+/.+/|(?:v|e(?:mbed)?|shorts|live)\/|.*[?&]v=)|youtu\.be/)([a-zA-Z0-9_-]{11})',
        q,
    )
    return m.group(1) if m else None


async def check_file_size(link):
    return None


async def download_assistant(query, dl_type):
    safe, ext = urllib.parse.quote(query), "mp3" if dl_type == "audio" else "mp4"
    api_url = get_api_url()
    api_key = get_api_key()
    if not api_url:
        return ""
    if api_key:
        if dl_type == "video":
            return f"{api_url}/downloads/{api_key}/youtube.com/{safe}.mp4?quality=720"
        return f"{api_url}/downloads/{api_key}/youtube.com/{safe}.{ext}"
    return f"{api_url}/download?query={safe}&dl_type={dl_type}"


# ── YouTubeAPI ────────────────────────────────────────────────
class YouTubeAPI:
    def __init__(self):
        self.base = "https://www.youtube.com/watch?v="
        self.listbase = "https://youtube.com/playlist?list="
        self.regex = r"(?:youtube\.com|youtu\.be)"
        self.status = "https://www.youtube.com/oembed?url="
        self.reg = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
        self._client = None
        self._recent_prefetches = {}
        self._known_meta = {}
        self._details_cache = {}
        self._query_cache = {}
        self._preferred_search_param = "q"

    @staticmethod
    def _normalize_query_key(query: str) -> str:
        return " ".join(str(query or "").strip().lower().split())

    def _get_cached_query(self, query: str):
        key = self._normalize_query_key(query)
        if not key:
            return None
        entry = self._query_cache.get(key)
        if not entry:
            return None
        exp, data = entry
        if exp <= time.monotonic():
            self._query_cache.pop(key, None)
            return None
        return dict(data)

    def _set_cached_query(self, query: str, data: dict):
        key = self._normalize_query_key(query)
        if not key or not isinstance(data, dict) or not data.get("vidid"):
            return
        now = time.monotonic()
        if len(self._query_cache) >= 500:
            for k in [k for k, (exp, _) in self._query_cache.items() if exp <= now]:
                self._query_cache.pop(k, None)
            if len(self._query_cache) >= 500:
                self._query_cache.clear()
        self._query_cache[key] = (now + 900.0, dict(data))

    def _get_cached_details(self, key: str):
        if not key:
            return None
        entry = self._details_cache.get(key)
        if not entry:
            return None
        exp, data = entry
        if exp <= time.monotonic():
            self._details_cache.pop(key, None)
            return None
        return dict(data)

    def _set_cached_details(self, key: str, data: dict):
        if not key or not isinstance(data, dict) or not data.get("vidid"):
            return
        now = time.monotonic()
        if len(self._details_cache) >= 500:
            for k in [k for k, (exp, _) in self._details_cache.items() if exp <= now]:
                self._details_cache.pop(k, None)
            if len(self._details_cache) >= 500:
                self._details_cache.clear()
        self._details_cache[key] = (now + 600.0, dict(data))

    def _remember_meta(self, vidid, duration_val=None, title=None):
        vid = extract_vidid(vidid) or (str(vidid).strip() if vidid else "")
        if not vid:
            return
        dur_sec = 0
        if isinstance(duration_val, (int, float)):
            dur_sec = int(duration_val)
        elif isinstance(duration_val, str) and duration_val not in ("None", ""):
            dur_sec = int(time_to_seconds(duration_val) or 0)
        clean_title = str(title or "").strip()
        prev_dur, prev_title = self._known_meta.get(vid, (0, ""))
        self._known_meta[vid] = (dur_sec or prev_dur, clean_title or prev_title)
        if len(self._known_meta) > 500:
            for k in list(self._known_meta.keys())[:100]:
                self._known_meta.pop(k, None)

    async def related(self, videoid):
        import re

        try:
            client = await self.get_client()
            r = await client.get("https://www.youtube.com/watch?v=" + videoid)
            video_ids = re.findall(r"watch\?v=([a-zA-Z0-9_-]{11})", r.text)
            # filter out self
            related_ids = []
            for vid in video_ids:
                if vid != videoid and vid not in related_ids:
                    related_ids.append(vid)
            if related_ids:
                return related_ids[0]
        except Exception:
            pass
        return None

    async def get_related_videos(self, videoid):
        import re

        try:
            client = await self.get_client()
            r = await client.get("https://www.youtube.com/watch?v=" + videoid)
            video_ids = re.findall(r"watch\?v=([a-zA-Z0-9_-]{11})", r.text)
            # filter out self
            related_ids = []
            for vid in video_ids:
                if vid != videoid and vid not in related_ids:
                    related_ids.append(vid)
            return related_ids
        except Exception:
            return []

    async def get_client(self):
        if self._client is None or self._client.is_closed:
            limits = (
                httpx.Limits(max_keepalive_connections=25, max_connections=60, keepalive_expiry=60.0)
                if hasattr(httpx, "Limits")
                else None
            )
            kwargs = {
                "timeout": httpx.Timeout(600.0, connect=2.5),
                "follow_redirects": True,
            }
            if limits is not None:
                kwargs["limits"] = limits
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    _BG_SEARCH_CLEANUP: set = set()

    @classmethod
    def _drain_cancelled_search_tasks(cls, tasks) -> None:
        """Cancel losing search tasks and drain them in the background so the winner returns in 0ms."""
        to_drain = []
        for t in (tasks or ()):
            if t is None:
                continue
            if t.done():
                if not t.cancelled():
                    try:
                        t.exception()
                    except Exception:
                        pass
                continue
            t.cancel()
            to_drain.append(t)
        if not to_drain:
            return

        async def _bg_drain():
            try:
                await asyncio.gather(*to_drain, return_exceptions=True)
            except Exception:
                pass

        try:
            bg_task = asyncio.create_task(_bg_drain())
            cls._BG_SEARCH_CLEANUP.add(bg_task)
            bg_task.add_done_callback(cls._BG_SEARCH_CLEANUP.discard)
        except RuntimeError:
            pass

    async def exists(self, link, videoid: bool | str | None = None):
        if videoid:
            link = self.base + link
        return bool(re.search(self.regex, link))

    async def url(self, message_1):
        msgs = [message_1] + (
            [message_1.reply_to_message] if getattr(message_1, "reply_to_message", None) else []
        )
        for m in msgs:
            for attr, text_val in (
                ("entities", getattr(m, "text", None)),
                ("caption_entities", getattr(m, "caption", None)),
            ):
                ents = getattr(m, attr, None)
                if not ents:
                    continue
                for e in ents:
                    if e.type == MessageEntityType.TEXT_LINK and getattr(e, "url", None):
                        return e.url
                    if e.type == MessageEntityType.URL and text_val:
                        return text_val[e.offset : e.offset + e.length]
        return None

    def _clean_link(self, link):
        if not link:
            return ""
        raw = str(link).strip()
        if "list=" in raw and "playlist" in raw:
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
                if qs.get("list"):
                    return f"https://www.youtube.com/playlist?list={qs['list'][0]}"
            except Exception:
                pass
        vid = extract_vidid(raw)
        if vid and raw.startswith(("http://", "https://", "youtube.com", "youtu.be", "www.", "m.", "music.")):
            return f"https://www.youtube.com/watch?v={vid}"
        return raw

    async def _fetch_innertube_video_details(self, vidid: str):
        """Fast ground-truth YouTube InnerTube /player metadata (~150-350ms, exact title & lengthSeconds)."""
        if not vidid or not re.match(r"^[a-zA-Z0-9_-]{11}$", str(vidid)):
            return None
        try:
            client = await self.get_client()
            resp = await client.post(
                "https://www.youtube.com/youtubei/v1/player",
                params={"prettyPrint": "false"},
                json={
                    "context": {
                        "client": {
                            "clientName": "WEB",
                            "clientVersion": "2.20250401.00.00",
                            "hl": "en",
                            "gl": "IN",
                        }
                    },
                    "videoId": vidid,
                },
                headers={
                    "Content-Type": "application/json",
                    "Origin": "https://www.youtube.com",
                    "Referer": f"https://www.youtube.com/watch?v={vidid}",
                },
                timeout=3.0,
            )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            vd = payload.get("videoDetails") if isinstance(payload, dict) else None
            if not isinstance(vd, dict):
                return None
            returned_id = extract_vidid(vd.get("videoId"))
            if returned_id and returned_id != vidid:
                return None
            title = str(vd.get("title") or "").strip()
            if not title:
                return None
            raw_len = vd.get("lengthSeconds")
            dur_sec = int(raw_len) if str(raw_len or "").isdigit() else 0
            dur_min = self._format_duration_sec(dur_sec) or "03:30"
            thumbs = (vd.get("thumbnail") or {}).get("thumbnails") or []
            thumb = (
                thumbs[-1]["url"].split("?")[0]
                if thumbs and isinstance(thumbs[-1], dict) and thumbs[-1].get("url")
                else f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
            )
            watch_url = f"https://www.youtube.com/watch?v={vidid}"
            return {
                "title": title,
                "link": watch_url,
                "vidid": vidid,
                "duration_min": dur_min,
                "duration_sec": dur_sec,
                "duration_estimated": dur_sec <= 0,
                "thumbnail": thumb,
                "thumb": thumb,
            }
        except Exception:
            return None

    async def _fetch_oembed_details(self, vidid: str):
        if not vidid:
            return None
        try:
            client = await self.get_client()
            watch_url = f"https://www.youtube.com/watch?v={vidid}"

            async def _get_oe():
                return await client.get(
                    "https://www.youtube.com/oembed",
                    params={"url": watch_url, "format": "json"},
                    timeout=3.2,
                )

            async def _get_page():
                return await client.get(watch_url, timeout=3.2)

            resp, page = await asyncio.gather(_get_oe(), _get_page(), return_exceptions=True)
            if isinstance(resp, Exception) or resp.status_code != 200:
                return None
            data = resp.json()
            title = data.get("title")
            if not title:
                return None
            dur_sec = 0
            dur_min = "03:30"
            if not isinstance(page, Exception) and page.status_code == 200:
                m = re.search(r'"lengthSeconds":"(\d+)"', page.text)
                if m:
                    dur_sec = int(m.group(1))
                    mins, secs = divmod(dur_sec, 60)
                    hrs, mins = divmod(mins, 60)
                    dur_min = f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"
            if dur_sec <= 0 and title:
                # On cloud IPs YouTube watch HTML can return LOGIN_REQUIRED; recover exact duration
                # via InnerTube /search matching exact videoId == vidid (~250ms, works without cookies).
                try:
                    sr = await asyncio.wait_for(self._innertube_search_yt(title, limit=6), timeout=2.2)
                    for item in sr or []:
                        if extract_vidid(item.get("vidid")) == vidid:
                            found_dur = int(time_to_seconds(item.get("duration_min")) or 0)
                            if found_dur > 0:
                                dur_sec = found_dur
                                dur_min = str(item.get("duration_min") or dur_min)
                            break
                except Exception:
                    pass
            thumb = data.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
            return {
                "title": title,
                "link": watch_url,
                "vidid": vidid,
                "duration_min": dur_min,
                "duration_sec": dur_sec,
                "duration_estimated": dur_sec <= 0,
                "thumbnail": thumb,
                "thumb": thumb,
            }
        except Exception:
            return None

    async def _fetch_details(self, link):
        link = self._clean_link(link)
        vid = extract_vidid(link)
        cache_key = vid or link
        cached = self._get_cached_details(cache_key)
        if cached:
            return cached
        res = await race_api_json("/details", {"link": link}, timeout_sec=3.0)
        if isinstance(res, dict) and res.get("vidid"):
            d_vid = extract_vidid(res.get("vidid")) or str(res.get("vidid")).strip()
            if vid and d_vid != vid:
                logging.warning(
                    "Rejecting mismatched /details vidid %s for requested YouTube ID %s",
                    d_vid,
                    vid,
                )
                return None
            self._set_cached_details(d_vid, res)
        return res

    async def details(self, link, videoid=None):
        if videoid:
            link = self.base + str(link)
        link = self._clean_link(link)
        vid = extract_vidid(link)
        if vid:
            # Race API /details and InnerTube /player concurrently for sub-second URL metadata
            t_api = asyncio.create_task(self._fetch_details(link))
            t_it = asyncio.create_task(self._fetch_innertube_video_details(vid))
            pending = {t_api, t_it}
            try:
                while pending:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for finished in done:
                        if finished.cancelled() or finished.exception() is not None:
                            continue
                        d = finished.result()
                        if not isinstance(d, dict) or not d.get("vidid") or not d.get("title"):
                            continue
                        d_vid = extract_vidid(d.get("vidid")) or str(d.get("vidid")).strip()
                        if d_vid != vid:
                            continue
                        losers = list(pending) + [t for t in done if t is not finished]
                        if losers:
                            self._drain_cancelled_search_tasks(losers)
                        pending.clear()
                        dur_sec = int(d.get("duration_sec") or 0) or int(time_to_seconds(d.get("duration_min")) or 0)
                        self._remember_meta(d_vid, dur_sec, d.get("title"))
                        self._set_cached_details(d_vid, d)
                        return (
                            d.get("title"),
                            d.get("duration_min") or "03:30",
                            dur_sec,
                            d.get("thumbnail") or d.get("thumb"),
                            d_vid,
                        )
            finally:
                if pending:
                    self._drain_cancelled_search_tasks(pending)
                    pending.clear()
            oe = await self._fetch_oembed_details(vid)
            if oe:
                self._remember_meta(vid, oe["duration_sec"], oe["title"])
                return oe["title"], oe["duration_min"], oe["duration_sec"], oe["thumbnail"], vid
        else:
            d = await self._fetch_details(link)
            if d and d.get("vidid"):
                d_vid = extract_vidid(d.get("vidid")) or str(d.get("vidid")).strip()
                dur_sec = int(d.get("duration_sec") or 0) or int(time_to_seconds(d.get("duration_min")) or 0)
                self._remember_meta(d_vid, dur_sec, d.get("title"))
                return (
                    d.get("title"),
                    d.get("duration_min"),
                    dur_sec,
                    d.get("thumbnail"),
                    d_vid,
                )
        for search_cls in (PyYtVideosSearch, VideosSearch):
            if not search_cls:
                continue
            try:
                res = await asyncio.wait_for(search_cls(link, limit=3 if vid else 1).next(), timeout=6.0)
                if res and res.get("result"):
                    candidates = res["result"]
                    chosen = None
                    if vid:
                        for cand in candidates:
                            if extract_vidid(cand.get("id")) == vid:
                                chosen = cand
                                break
                    else:
                        chosen = candidates[0]
                    if chosen:
                        dur_sec = (
                            int(time_to_seconds(chosen["duration"]))
                            if chosen["duration"] not in (None, "None")
                            else 0
                        )
                        self._remember_meta(chosen["id"], dur_sec, chosen["title"])
                        return (
                            chosen["title"],
                            chosen["duration"],
                            dur_sec,
                            chosen["thumbnails"][0]["url"].split("?")[0],
                            chosen["id"],
                        )
            except Exception as e:
                logging.debug(f"VideosSearch fallback failed in details: {e}")
        return None, None, 0, None, None

    async def title(self, link, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        if get_api_url():
            d = await self._fetch_details(link)
            if d and d.get("title"):
                return d["title"]
        if VideosSearch:
            try:
                res = await VideosSearch(link, limit=1).next()
                if res and res.get("result"):
                    return res["result"][0]["title"]
            except Exception as e:
                logging.warning(f"Local VideosSearch fallback failed in title: {e}")
        return None

    async def duration(self, link, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        if get_api_url():
            d = await self._fetch_details(link)
            if d and d.get("duration_min"):
                return d["duration_min"]
        if VideosSearch:
            try:
                res = await VideosSearch(link, limit=1).next()
                if res and res.get("result"):
                    return res["result"][0]["duration"]
            except Exception as e:
                logging.warning(f"Local VideosSearch fallback failed in duration: {e}")
        return None

    async def thumbnail(self, link, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        if get_api_url():
            d = await self._fetch_details(link)
            if d and d.get("thumbnail"):
                return d["thumbnail"]
        if VideosSearch:
            try:
                res = await VideosSearch(link, limit=1).next()
                if res and res.get("result"):
                    return res["result"][0]["thumbnails"][0]["url"].split("?")[0]
            except Exception as e:
                logging.warning(f"Local VideosSearch fallback failed in thumbnail: {e}")
        return None

    async def video(self, link, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        try:
            res = await self.download(link, None, video=True)
            if res and isinstance(res, tuple) and res[0]:
                return 1, res[0]
        except Exception as e:
            logging.warning(f"Downloading API video locally failed: {e}")
        try:
            vidid = extract_vidid(link) or link
            direct = await resolve_direct_stream_url(link, dl_type="video", query_or_id=vidid)
            if direct:
                return 1, direct
        except Exception as e:
            return 0, str(e)
        return 0, "Video stream unavailable from configured APIs"

    async def playlist(self, link, limit, user_id, videoid=None):
        if videoid:
            link = self.listbase + link
        link = self._clean_link(link)
        params = {"link": link, "limit": limit}
        api_url = get_api_url()
        api_key = get_api_key()
        if not api_url:
            return None
        if api_key:
            params["api_key"] = api_key
        try:
            r = await (await self.get_client()).get(
                f"{api_url}/playlist", params=params
            )
            if r.status_code == 200:
                return r.json().get("videos")
            LOGGER(__name__).error(f"API Playlist Error ({r.status_code}): {r.text}")
        except Exception as e:
            LOGGER(__name__).error(f"Error fetching playlist from API: {e}")
        return None

    @staticmethod
    def _format_duration_sec(dur_sec) -> str | None:
        try:
            sec = int(float(dur_sec))
        except Exception:
            return None
        if sec <= 0:
            return None
        m, s = divmod(sec, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    @staticmethod
    def _extract_thumb(item: dict, vidid: str) -> str:
        thumbs = item.get("thumbnails") or item.get("thumbnail")
        if isinstance(thumbs, list) and thumbs:
            first = thumbs[0]
            if isinstance(first, dict) and first.get("url"):
                return str(first["url"]).split("?")[0]
            if isinstance(first, str) and first.startswith("http"):
                return first.split("?")[0]
        elif isinstance(thumbs, str) and thumbs.startswith("http"):
            return thumbs.split("?")[0]
        return f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"

    @classmethod
    def _extract_search_items(cls, payload) -> list[dict]:
        if not payload:
            return []
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if not isinstance(payload, dict):
            return []
        for key in ("result", "results", "videos", "tracks", "items", "data"):
            val = payload.get(key)
            if isinstance(val, list) and val:
                return [x for x in val if isinstance(x, dict)]
        return []

    @classmethod
    def _normalize_search_item(cls, item: dict) -> dict | None:
        if not isinstance(item, dict):
            return None
        raw_id = item.get("vidid") or item.get("id") or item.get("videoId") or item.get("url") or item.get("link")
        vidid = extract_vidid(raw_id) if raw_id else None
        if not vidid:
            return None
        title = (item.get("title") or item.get("name") or "").strip()
        if not title:
            return None
        dur = (
            item.get("duration_min")
            or item.get("duration")
            or cls._format_duration_sec(item.get("duration_sec") or item.get("durationSec"))
            or "03:30"
        )
        if str(dur).isdigit():
            dur = cls._format_duration_sec(int(str(dur))) or "03:30"
        return {
            "title": title,
            "link": f"https://www.youtube.com/watch?v={vidid}",
            "vidid": vidid,
            "duration_min": str(dur),
            "thumb": cls._extract_thumb(item, vidid),
        }

    async def _html_search_yt(self, query: str, limit: int = 5) -> list[dict]:
        try:
            client = await self.get_client()
            resp = await client.get(
                "https://www.youtube.com/results",
                params={"search_query": query, "sp": "EgIQAQ%3D%3D"},
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/125.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=6.0,
            )
            if resp.status_code != 200 or not resp.text:
                return []
            m = re.search(r"var ytInitialData\s*=\s*(\{.+?\});\s*</script>", resp.text)
            if not m:
                m = re.search(r"ytInitialData\s*=\s*(\{.+?\});", resp.text)
            if not m:
                return []
            data = json.loads(m.group(1))
            sections = (
                data.get("contents", {})
                .get("twoColumnSearchResultsRenderer", {})
                .get("primaryContents", {})
                .get("sectionListRenderer", {})
                .get("contents", [])
            )
            items_out: list[dict] = []
            for sec in sections:
                contents = sec.get("itemSectionRenderer", {}).get("contents", [])
                for entry in contents:
                    vr = entry.get("videoRenderer")
                    if not isinstance(vr, dict):
                        continue
                    vidid = extract_vidid(vr.get("videoId"))
                    if not vidid:
                        continue
                    runs = vr.get("title", {}).get("runs") or []
                    title = "".join(r.get("text", "") for r in runs).strip() or vr.get("title", {}).get("simpleText", "").strip()
                    if not title:
                        continue
                    dur_txt = vr.get("lengthText", {}).get("simpleText") or "03:30"
                    thumbs = vr.get("thumbnail", {}).get("thumbnails") or []
                    thumb = (
                        thumbs[-1]["url"].split("?")[0]
                        if thumbs and isinstance(thumbs[-1], dict) and thumbs[-1].get("url")
                        else f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
                    )
                    items_out.append(
                        {
                            "title": title,
                            "link": f"https://www.youtube.com/watch?v={vidid}",
                            "vidid": vidid,
                            "duration_min": dur_txt,
                            "thumb": thumb,
                        }
                    )
                    if len(items_out) >= limit:
                        return items_out
            return items_out
        except Exception as exc:
            logging.debug(f"YouTube HTML search failed: {exc}")
            return []

    @classmethod
    def _parse_innertube_search_json(cls, data: dict, limit: int = 5) -> list[dict]:
        """Parse compact YouTube InnerTube search JSON into normalized track dicts."""
        if not isinstance(data, dict):
            return []
        sections = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        items_out: list[dict] = []
        for sec in sections:
            contents = sec.get("itemSectionRenderer", {}).get("contents", [])
            for entry in contents:
                vr = entry.get("videoRenderer")
                if not isinstance(vr, dict):
                    continue
                vidid = extract_vidid(vr.get("videoId"))
                if not vidid:
                    continue
                runs = vr.get("title", {}).get("runs") or []
                title = (
                    "".join(r.get("text", "") for r in runs).strip()
                    or str(vr.get("title", {}).get("simpleText") or "").strip()
                )
                if not title:
                    continue
                dur_txt = vr.get("lengthText", {}).get("simpleText") or "03:30"
                thumbs = vr.get("thumbnail", {}).get("thumbnails") or []
                thumb = (
                    thumbs[-1]["url"].split("?")[0]
                    if thumbs and isinstance(thumbs[-1], dict) and thumbs[-1].get("url")
                    else f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
                )
                items_out.append(
                    {
                        "title": title,
                        "link": f"https://www.youtube.com/watch?v={vidid}",
                        "vidid": vidid,
                        "duration_min": dur_txt,
                        "thumb": thumb,
                    }
                )
                if len(items_out) >= limit:
                    return items_out
        return items_out

    async def _innertube_search_yt(self, query: str, limit: int = 5) -> list[dict]:
        """Lightweight YouTube InnerTube JSON search (~150-350ms, skips 400KB HTML parsing)."""
        try:
            client = await self.get_client()
            resp = await client.post(
                "https://www.youtube.com/youtubei/v1/search",
                params={"prettyPrint": "false"},
                json={
                    "context": {
                        "client": {
                            "clientName": "WEB",
                            "clientVersion": "2.20250401.00.00",
                            "hl": "en",
                            "gl": "IN",
                        }
                    },
                    "query": query,
                    "params": "EgIQAQ%3D%3D",
                },
                headers={
                    "Content-Type": "application/json",
                    "Origin": "https://www.youtube.com",
                    "Referer": "https://www.youtube.com/",
                },
                timeout=3.5,
            )
            if resp.status_code != 200:
                return []
            return self._parse_innertube_search_json(resp.json(), limit=limit)
        except Exception as exc:
            logging.debug(f"YouTube InnerTube search failed: {exc}")
            return []

    async def _api_search_tracks(self, query: str, limit: int = 5) -> list[dict]:
        def _has_items(payload) -> bool:
            for item in self._extract_search_items(payload):
                if self._normalize_search_item(item):
                    return True
            return False

        order = ("q", "query") if self._preferred_search_param == "q" else ("query", "q")
        for param_key in order:
            sr = await race_api_json(
                "/search",
                {param_key: query, "limit": limit},
                timeout_sec=2.4,
                validator=_has_items,
            )
            normalized = [
                n
                for n in (self._normalize_search_item(x) for x in self._extract_search_items(sr))
                if n is not None
            ]
            if normalized:
                self._preferred_search_param = param_key
                return normalized
        return []

    async def _videos_search_tracks(self, query: str, limit: int = 5) -> list[dict]:
        seen_classes = []
        for search_cls in (PyYtVideosSearch, VideosSearch):
            if not search_cls or search_cls in seen_classes:
                continue
            seen_classes.append(search_cls)
            try:
                res = await asyncio.wait_for(search_cls(query, limit=limit).next(), timeout=6.5)
                out = []
                for x in (res or {}).get("result") or []:
                    norm = self._normalize_search_item(x)
                    if norm:
                        out.append(norm)
                if out:
                    return out
            except Exception as exc:
                logging.debug(f"VideosSearch track fallback failed: {exc}")
        return []

    async def track(self, link, videoid=None):
        if videoid:
            link = self.base + str(link)
        link = self._clean_link(link)
        vid = extract_vidid(link)
        is_url_or_id = bool(vid or link.startswith(("http://", "https://")))

        # 1. URL / Video ID path: instant cache -> parallel InnerTube /player + API /details + hedged oEmbed
        if is_url_or_id:
            if vid:
                cached = self._get_cached_details(vid)
                if cached and cached.get("title"):
                    return (
                        {
                            "title": cached.get("title"),
                            "link": cached.get("link") or f"https://www.youtube.com/watch?v={vid}",
                            "vidid": vid,
                            "duration_min": cached.get("duration_min") or "03:30",
                            "duration_estimated": bool(cached.get("duration_estimated")),
                            "thumb": cached.get("thumbnail") or cached.get("thumb") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        },
                        vid,
                    )

            async def _hedged_oembed():
                await asyncio.sleep(0.15)
                return await self._fetch_oembed_details(vid)

            url_tasks = [asyncio.create_task(self._fetch_details(link))]
            if vid:
                url_tasks.append(asyncio.create_task(self._fetch_innertube_video_details(vid)))
                url_tasks.append(asyncio.create_task(_hedged_oembed()))

            url_pending = set(url_tasks)
            estimated_fallback = None
            try:
                while url_pending:
                    wait_to = 0.5 if estimated_fallback is not None else None
                    done, url_pending = await asyncio.wait(
                        url_pending,
                        timeout=wait_to,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if not done:
                        break
                    for finished in done:
                        if finished.cancelled() or finished.exception() is not None:
                            continue
                        d = finished.result()
                        if not isinstance(d, dict) or not d.get("vidid") or not d.get("title"):
                            continue
                        d_vid = extract_vidid(d.get("vidid")) or str(d.get("vidid")).strip()
                        if vid and d_vid != vid:
                            logging.warning(
                                "Ignoring mismatched /details vidid %s for requested YouTube ID %s",
                                d_vid,
                                vid,
                            )
                            continue
                        is_est = bool(d.get("duration_estimated"))
                        if is_est and url_pending:
                            # Keep as fast fallback while briefly giving InnerTube / /details a chance for exact duration
                            if estimated_fallback is None:
                                estimated_fallback = (d, d_vid)
                            continue
                        losers = list(url_pending) + [t for t in done if t is not finished]
                        if losers:
                            self._drain_cancelled_search_tasks(losers)
                        url_pending.clear()
                        real_dur = 0 if is_est else (d.get("duration_sec") or d.get("duration_min"))
                        self._remember_meta(d_vid, real_dur, d.get("title"))
                        self._set_cached_details(d_vid, d)
                        return (
                            {
                                "title": d.get("title"),
                                "link": d.get("link") or f"https://www.youtube.com/watch?v={d_vid}",
                                "vidid": d_vid,
                                "duration_min": d.get("duration_min") or "03:30",
                                "duration_estimated": is_est,
                                "thumb": d.get("thumbnail") or d.get("thumb") or f"https://i.ytimg.com/vi/{d_vid}/hqdefault.jpg",
                            },
                            d_vid,
                        )
            finally:
                if url_pending:
                    self._drain_cancelled_search_tasks(url_pending)
                    url_pending.clear()

            if estimated_fallback is not None:
                d, d_vid = estimated_fallback
                self._remember_meta(d_vid, 0, d.get("title"))
                return (
                    {
                        "title": d.get("title"),
                        "link": d.get("link") or f"https://www.youtube.com/watch?v={d_vid}",
                        "vidid": d_vid,
                        "duration_min": d.get("duration_min") or "03:30",
                        "duration_estimated": True,
                        "thumb": d.get("thumbnail") or d.get("thumb") or f"https://i.ytimg.com/vi/{d_vid}/hqdefault.jpg",
                    },
                    d_vid,
                )

            if vid:
                fallback_thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                return (
                    {
                        "title": f"YouTube Track ({vid})",
                        "link": f"https://www.youtube.com/watch?v={vid}",
                        "vidid": vid,
                        "duration_min": "03:30",
                        "duration_estimated": True,
                        "thumb": fallback_thumb,
                    },
                    vid,
                )
            return None, None

        # 2. Text song name path: instant normalized query cache -> lightweight InnerTube JSON
        #    + VideosSearch at t=0, fast API /search hedge at 0.12s, heavy HTML search deferred to 0.25s
        #    so InnerTube gets clean bandwidth/TLS slots and returns in ~150-250ms.
        cached_q = self._get_cached_query(link)
        if cached_q and cached_q.get("vidid"):
            self._remember_meta(
                cached_q.get("vidid"),
                cached_q.get("duration_min"),
                cached_q.get("title"),
            )
            return cached_q, cached_q["vidid"]

        async def _delayed_api_search():
            await asyncio.sleep(0.12)
            return await self._api_search_tracks(link, limit=5)

        async def _delayed_html_search():
            await asyncio.sleep(0.25)
            return await self._html_search_yt(link, limit=5)

        tasks = [
            asyncio.create_task(self._innertube_search_yt(link, limit=5)),
            asyncio.create_task(self._videos_search_tracks(link, limit=5)),
            asyncio.create_task(_delayed_api_search()),
            asyncio.create_task(_delayed_html_search()),
        ]
        pending = set(tasks)
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for finished in done:
                    if finished.cancelled() or finished.exception() is not None:
                        continue
                    items = finished.result()
                    if items:
                        first = items[0]
                        self._remember_meta(
                            first.get("vidid"),
                            first.get("duration_min"),
                            first.get("title"),
                        )
                        self._set_cached_query(link, first)
                        if first.get("vidid"):
                            self._set_cached_details(first["vidid"], first)
                        losers = list(pending) + [t for t in done if t is not finished]
                        if losers:
                            self._drain_cancelled_search_tasks(losers)
                        pending.clear()
                        return first, first["vidid"]
        finally:
            if pending:
                self._drain_cancelled_search_tasks(pending)
                pending.clear()

        return None, None

    async def formats(self, link, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        api_url = get_api_url() or API_URL
        api_key = get_api_key() or API_KEY
        if api_url:
            params = {"link": link}
            if api_key:
                params["api_key"] = api_key
            try:
                r = await (await self.get_client()).get(
                    f"{api_url}/formats", params=params
                )
                if r.status_code == 200:
                    f = r.json().get("formats", [])
                    for x in f:
                        x["yturl"] = link
                    return f, link
            except Exception as e:
                logging.warning(f"Error fetching formats from API: {e}")
        return [], link

    async def slider(self, link, query_type, videoid=None):
        if videoid:
            link = self.base + link
        link = self._clean_link(link)
        items = await self._api_search_tracks(link, limit=10)
        if not items or len(items) <= query_type:
            items = await self._html_search_yt(link, limit=10)
        if not items or len(items) <= query_type:
            items = await self._videos_search_tracks(link, limit=10)
        if items and len(items) > query_type:
            t = items[query_type]
            self._remember_meta(t.get("vidid"), t.get("duration_min"), t.get("title"))
            return t["title"], t["duration_min"], t["thumb"], t["vidid"]
        return None, None, None, None

    async def prefetch(self, link, video=False):
        api_url = get_api_url() or API_URL
        api_key = get_api_key() or API_KEY
        if not api_url:
            return False
        dl_type = "video" if video else "audio"
        link = self._clean_link(link)
        now = time.time()
        vidid = extract_vidid(link) or link
        ck = f"{vidid}_{dl_type}"
        if ck in self._recent_prefetches and now - self._recent_prefetches[ck] < 30:
            return True
        self._recent_prefetches[ck] = now
        if len(self._recent_prefetches) > 100:
            self._recent_prefetches = {
                k: v for k, v in self._recent_prefetches.items() if now - v < 300
            }
        params = {"query": link, "dl_type": dl_type, "prefetch": "true"}
        if api_key:
            params["api_key"] = api_key
        try:
            await (await self.get_client()).get(f"{api_url}/download", params=params)
            return True
        except Exception as e:
            logging.warning(f"Prefetch failed for {link}: {e}")
        return False

    async def prefetch_queue(self, queries, video=False):
        api_url = get_api_url() or API_URL
        api_key = get_api_key() or API_KEY
        if not api_url or not queries:
            return False
        params = {}
        if api_key:
            params["api_key"] = api_key
        try:
            await (await self.get_client()).post(
                f"{api_url}/prefetch_bulk",
                json={"queries": queries, "dl_type": "video" if video else "audio"},
                params=params,
            )
            return True
        except Exception as e:
            logging.warning(f"Bulk prefetch failed: {e}")
        return False

    async def download(
        self,
        link,
        mystic,
        video=None,
        videoid=None,
        songaudio=None,
        songvideo=None,
        format_id=None,
        title=None,
        expected_duration_sec=None,
        expected_title=None,
        progress_cb=None,
    ):
        if videoid:
            link = self.base + link

        dt = "video" if (video or songvideo) else "audio"
        link = self._clean_link(link)
        vidid = extract_vidid(link) or link
        ext = "mp4" if dt == "video" else "mp3"
        cached_dur, cached_title = self._known_meta.get(vidid, (0, ""))
        exp_dur = int(expected_duration_sec or 0) or cached_dur
        exp_title = str(expected_title or title or cached_title or "").strip()
        if (exp_dur < 20 or not exp_title) and re.match(r"^[a-zA-Z0-9_-]{11}$", str(vidid or "")):
            det = self._get_cached_details(vidid)
            if det:
                if exp_dur < 20 and not det.get("duration_estimated"):
                    exp_dur = int(det.get("duration_sec") or 0) or int(
                        time_to_seconds(det.get("duration_min")) or 0
                    )
                if not exp_title:
                    exp_title = str(det.get("title") or "").strip()
            if not exp_title:
                # Only run network metadata fallback when title is missing (avoid wasting 4-6s
                # re-fetching InnerTube/oEmbed on cloud IPs when track() already resolved title).
                it = await self._fetch_innertube_video_details(vidid)
                if it:
                    if exp_dur < 20 and int(it.get("duration_sec") or 0) >= 20:
                        exp_dur = int(it["duration_sec"])
                    if not exp_title and it.get("title"):
                        exp_title = str(it["title"]).strip()
                    if it.get("title") and not it.get("duration_estimated"):
                        self._set_cached_details(vidid, it)
                if not exp_title:
                    oe = await self._fetch_oembed_details(vidid)
                    if oe:
                        if exp_dur < 20 and int(oe.get("duration_sec") or 0) >= 20:
                            exp_dur = int(oe["duration_sec"])
                        if not exp_title and oe.get("title"):
                            exp_title = str(oe["title"]).strip()
            if exp_dur > 0 or exp_title:
                self._remember_meta(vidid, exp_dur, exp_title)
        if songvideo:
            fp = f"downloads/{title}.mp4"
            won_path, _src = await race_download_media(
                vidid,
                fp,
                "video",
                yt_url=link,
                expected_duration_sec=exp_dur,
                expected_title=exp_title,
                progress_cb=progress_cb,
            )
            return won_path
        elif songaudio:
            fp = f"downloads/{title}.mp3"
            won_path, _src = await race_download_media(
                vidid,
                fp,
                "audio",
                yt_url=link,
                expected_duration_sec=exp_dur,
                expected_title=exp_title,
                progress_cb=progress_cb,
            )
            return won_path
        else:
            fp = f"downloads/{vidid}.{ext}"
            won_path, _src = await race_download_media(
                vidid,
                fp,
                dt,
                yt_url=link,
                expected_duration_sec=exp_dur,
                expected_title=exp_title,
                progress_cb=progress_cb,
            )
            if won_path:
                return won_path, True
            direct_url = await resolve_direct_stream_url(
                link,
                dl_type=dt,
                query_or_id=vidid,
                expected_duration_sec=exp_dur,
                expected_title=exp_title,
            )
            if direct_url:
                return direct_url, False
            return None, False

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()


YouTube = YouTubeAPI()
