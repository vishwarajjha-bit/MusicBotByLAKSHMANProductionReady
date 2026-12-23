"""
Lightweight music-only metadata & stream resolver using the active single Music API
configured via `.env` or live `/admin` override (`runtime_api_config` / `api_downloader`).
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from LakshmanMusic.platforms.api_downloader import (
    get_api_key,
    get_api_url,
    race_api_json,
)


def _format_duration(val: Any) -> str:
    if isinstance(val, str) and ":" in val:
        return val.strip()
    try:
        total = max(0, int(val or 0))
    except (TypeError, ValueError):
        return "03:00"
    if total <= 0:
        return "03:00"
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class MusicResolver:
    """Minimal resolver for Deezer, Gaana, Saavn, Tidal, and SoundCloud music links."""

    def get_stream_url(self, target: str, dl_type: str = "audio") -> Optional[str]:
        api_url = get_api_url()
        if not api_url:
            return None
        api_key = get_api_key()
        safe = urllib.parse.quote(str(target or "").strip(), safe="")
        ext = "mp4" if dl_type == "video" else "mp3"
        if api_key:
            return f"{api_url}/downloads/{api_key}/url/{safe}.{ext}"
        return f"{api_url}/download?query={safe}&dl_type={dl_type}"

    async def track(self, link: str) -> Tuple[Dict[str, Any], Optional[str]]:
        data = await race_api_json("/details", {"link": str(link or "").strip()}, timeout_sec=6.0)
        if not isinstance(data, dict) or not data.get("title"):
            return {}, None
        vidid = str(data.get("vidid") or data.get("id") or data.get("video_id") or "").strip() or None
        details = {
            "title": str(data.get("title") or "").strip(),
            "link": str(data.get("link") or link),
            "vidid": vidid or "soundcloud",
            "duration_min": _format_duration(data.get("duration") or data.get("duration_min")),
            "thumb": str(data.get("thumbnail") or data.get("thumb") or "").strip(),
            "stream_url": str(data.get("stream_url") or data.get("url") or "").strip() or None,
            "query_info": str(data.get("artist") or data.get("uploader") or "").strip(),
        }
        return details, details["vidid"]

    async def playlist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        data = await race_api_json("/playlist", {"url": str(url or "").strip()}, timeout_sec=8.0)
        items = (data or {}).get("results") or (data or {}).get("tracks") or [] if isinstance(data, dict) else []
        out: List[str] = []
        for item in items[:limit]:
            if isinstance(item, dict):
                t = str(item.get("title") or item.get("link") or "").strip()
                if t:
                    out.append(t)
            elif isinstance(item, str) and item.strip():
                out.append(item.strip())
        pid = str((data or {}).get("id") or "playlist") if isinstance(data, dict) else "playlist"
        return out, pid

    async def album(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        return await self.playlist(url, limit=limit)

    async def artist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        return await self.playlist(url, limit=limit)


music_resolver = MusicResolver()
