"""
Immediate Next-Track Pre-Download & Autoplay Prefetch Cache for LakshmanMusic.
The moment a song starts playing in a Group Voice Chat, the next queued track
(or the next non-repeating Autoplay track when queue has 1 song) is resolved
and downloaded into cache immediately so Skip / Next / Track-End transitions
play with zero waiting.
"""

import asyncio
import logging
import os
import re
from typing import Any, Dict, Optional, Tuple

from LakshmanMusic import YouTube
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import (
    add_active_video_chat,
    get_autoplay,
    has_played_track,
    record_played_track,
    remove_active_video_chat,
)
try:
    from LakshmanMusic.utils.database import titles_represent_same_song
except ImportError:
    def titles_represent_same_song(title_a: Optional[str], title_b: Optional[str]) -> bool:
        a = re.sub(r"[^a-z0-9]+", " ", str(title_a or "").lower()).strip()
        b = re.sub(r"[^a-z0-9]+", " ", str(title_b or "").lower()).strip()
        return bool(a and a == b)
from LakshmanMusic.utils.stream.queue import put_queue
from config import autoclean

LOGGER = logging.getLogger(__name__)

# chat_id -> {"for_vidid": str, "for_file": str, "details": dict, "file_path": str, "direct": bool}
PRELOADED_AUTOPLAY: Dict[int, Dict[str, Any]] = {}
# chat_id -> (task_key, asyncio.Task)
_PRELOAD_TASKS: Dict[int, Tuple[str, asyncio.Task]] = {}
# chat_id -> root user-requested YouTube vidid for autoplay seed tracking
_AUTOPLAY_SEEDS: Dict[int, str] = {}

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_URL_ID_RE = re.compile(
    r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})"
)
_NON_YT_VIDS = {"", "telegram", "soundcloud", "index_url"}

_COMPILATION_RE = re.compile(
    r"\b(jukebox|nonstop|non-stop|full\s+album|songs\s+collection|back\s+to\s+back|best\s+of|1\s*hour|2\s*hour|playlist|megamix)\b",
    re.IGNORECASE,
)


def resolve_autoplay_stream_mode(item: Optional[Dict[str, Any]]) -> str:
    """Return 'video' if the reference track played in video mode (/vplay), else 'audio'."""
    if not isinstance(item, dict):
        return "audio"
    raw = str(item.get("streamtype") or item.get("stream_type") or "").strip().lower()
    return "video" if raw == "video" else "audio"


def _parse_dur_seconds(dur_str: Any) -> int:
    if isinstance(dur_str, (int, float)):
        return int(dur_str)
    s = str(dur_str or "").strip()
    if not s or ":" not in s:
        return 180
    try:
        parts = [int(p) for p in s.split(":")]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
    except Exception:
        pass
    return 180


def _is_valid_autoplay_candidate(
    chat_id: int,
    details: Optional[Dict[str, Any]],
    *,
    reference_vid: str = "",
    reference_title: str = "",
) -> bool:
    if not details or not details.get("vidid"):
        return False
    vid = str(details.get("vidid") or "").strip()
    title = str(details.get("title") or "").strip()
    if not vid or not title:
        return False
    if reference_vid and vid == str(reference_vid).strip():
        return False
    if reference_title and titles_represent_same_song(title, reference_title):
        return False
    if has_played_track(chat_id, vid, title):
        return False
    for queued_item in db.get(chat_id) or []:
        if not isinstance(queued_item, dict):
            continue
        q_vid = str(queued_item.get("vidid") or "").strip()
        q_title = str(queued_item.get("title") or "").strip()
        if q_vid and q_vid == vid:
            return False
        if q_title and titles_represent_same_song(title, q_title):
            return False
    if _COMPILATION_RE.search(title):
        return False
    dur_sec = _parse_dur_seconds(details.get("duration_min"))
    if dur_sec > 900 or (0 < dur_sec < 65):
        return False
    return True


def _format_dur_mmss(dur_val: Any) -> str:
    if isinstance(dur_val, str):
        s = dur_val.strip()
        if ":" in s:
            return s
        if s.isdigit():
            dur_val = int(s)
        else:
            return "03:30"
    if isinstance(dur_val, (int, float)) and dur_val > 0:
        total = int(dur_val)
        hrs, rem = divmod(total, 3600)
        mins, secs = divmod(rem, 60)
        if hrs > 0:
            return f"{hrs}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"
    return "03:30"


def _extract_yt_id(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s or s in _NON_YT_VIDS:
        return ""
    if _YT_ID_RE.match(s):
        return s
    m = _YT_URL_ID_RE.search(s)
    return m.group(1) if m else ""


def _update_autoplay_seed(chat_id: int, item: Optional[Dict[str, Any]]) -> Optional[str]:
    """Track the original user-requested YouTube ID as seed_id so Autoplay stays on vibe."""
    if item:
        vid = _extract_yt_id(item.get("vidid"))
        by = str(item.get("by") or "").strip()
        if vid:
            if by != "ᴀᴜᴛᴏᴘʟᴀʏ" or chat_id not in _AUTOPLAY_SEEDS:
                _AUTOPLAY_SEEDS[chat_id] = vid
    return _AUTOPLAY_SEEDS.get(chat_id)


def clear_preloaded_autoplay(chat_id: int) -> None:
    _AUTOPLAY_SEEDS.pop(chat_id, None)
    entry = _PRELOAD_TASKS.pop(chat_id, None)
    if entry:
        _key, task = entry
        if not task.done():
            task.cancel()
    pre = PRELOADED_AUTOPLAY.pop(chat_id, None)
    if pre:
        fp = str(pre.get("file_path") or "")
        if fp and fp not in autoclean:
            in_queue = any(str(item.get("file") or "") == fp for item in (db.get(chat_id) or []))
            if not in_queue and os.path.exists(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass


def _is_valid_preloaded_source(fp: str) -> bool:
    if not fp:
        return False
    if fp.startswith("http://") or fp.startswith("https://"):
        return True
    try:
        return os.path.exists(fp) and os.path.getsize(fp) > 2048
    except Exception:
        return False


async def _search_multi_candidates(query: str, limit: int = 8) -> list[Dict[str, Any]]:
    """Return multiple YouTube search result dicts for robust Autoplay fallback."""
    out: list[Dict[str, Any]] = []
    try:
        from LakshmanMusic.platforms.Youtube import VideosSearch

        if VideosSearch is not None:
            vs = VideosSearch(query, limit=limit)
            res = await vs.next()
            items = (res or {}).get("result") or []
            for item in items:
                vid = str(item.get("id") or "").strip()
                title = str(item.get("title") or "").strip()
                if not vid or not title:
                    continue
                thumbs = item.get("thumbnails") or []
                thumb = (
                    thumbs[0].get("url", "").split("?")[0]
                    if isinstance(thumbs, list) and thumbs and isinstance(thumbs[0], dict)
                    else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                )
                out.append(
                    {
                        "vidid": vid,
                        "title": title,
                        "duration_min": str(item.get("duration") or "03:30"),
                        "thumb": thumb,
                    }
                )
    except Exception:
        pass
    if not out:
        try:
            d, _tid = await YouTube.track(query)
            if d and d.get("vidid"):
                out.append(d)
        except Exception:
            pass
    return out


def _build_diverse_autoplay_queries(popped_title: str) -> list[str]:
    """Build related-song discovery queries that avoid pulling duplicate uploads of popped_title itself."""
    queries: list[str] = []
    raw = str(popped_title or "").strip()
    if raw:
        # Extract secondary metadata (artist / movie / vibe) when pipe/dash separated
        parts = [p.strip() for p in re.split(r"\s*(?:\||//|•|–|—|\s-\s)\s*", raw) if p.strip()]
        artist_hint = ""
        if len(parts) >= 2:
            for seg in parts[1:]:
                low = seg.lower()
                if any(
                    bad in low
                    for bad in ("official", "video", "audio", "lyrics", "full song", "4k", "hd", "t-series", "zee music")
                ):
                    continue
                if 3 <= len(seg) <= 40:
                    artist_hint = seg
                    break
        if artist_hint:
            queries.append(f"{artist_hint} hit songs")
            queries.append(f"songs like {artist_hint}")
        short_clean = re.sub(r"[\(\[\{][^\)\]\}]*[\)\]\}]", " ", parts[0] if parts else raw).strip()
        short_clean = " ".join(short_clean.split()[:5])
        if short_clean:
            queries.append(f"songs similar to {short_clean}")
    queries.extend(
        [
            "latest trending bollywood hindi romantic songs",
            "top indie hindi punjabi chill songs",
            "trending pop hit songs playlist track",
        ]
    )
    return queries


def _parse_autoplay_api_tracks(payload: Any) -> list[Dict[str, Any]]:
    """Normalize generic `/autoplay` JSON payload into candidate track dicts."""
    raw_tracks: Any = None
    if isinstance(payload, list):
        raw_tracks = payload
    elif isinstance(payload, dict):
        for key in ("tracks", "results", "items", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                raw_tracks = val
                break
    if not isinstance(raw_tracks, list):
        return []

    out: list[Dict[str, Any]] = []
    for item in raw_tracks:
        if not isinstance(item, dict):
            continue
        vid = _extract_yt_id(
            item.get("video_id")
            or item.get("vidid")
            or item.get("id")
            or item.get("url")
            or item.get("link")
        )
        title = str(item.get("title") or "").strip()
        if not vid or not title:
            continue
        dur_raw = item.get("duration") or item.get("duration_sec") or item.get("duration_min")
        thumb = str(item.get("thumbnail") or item.get("thumb") or "").strip()
        if not thumb:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        candidate: Dict[str, Any] = {
            "vidid": vid,
            "title": title,
            "duration_min": _format_dur_mmss(dur_raw),
            "thumb": thumb,
        }
        artist = str(item.get("artist") or item.get("channel") or "").strip()
        if artist:
            candidate["artist"] = artist
        out.append(candidate)
    return out


async def _fetch_api_autoplay_candidates(
    video_id: str, seed_id: Optional[str] = None
) -> list[Dict[str, Any]]:
    """Fetch Autoplay recommendations from the active configured Music API `/autoplay` endpoint."""
    from LakshmanMusic.utils.runtime_api_config import get_active_api_config

    base_url, api_key, _source = get_active_api_config()
    clean_vid = _extract_yt_id(video_id)
    if not base_url or not clean_vid:
        return []

    params: Dict[str, str] = {"video_id": clean_vid}
    if api_key:
        params["api_key"] = api_key
    clean_seed = _extract_yt_id(seed_id)
    if clean_seed and clean_seed != clean_vid:
        params["seed_id"] = clean_seed

    url = f"{base_url.rstrip('/')}/autoplay"
    try:
        import httpx

        client = None
        close_after = False
        try:
            from LakshmanMusic.platforms.api_downloader import _get_shared_http_client

            client = _get_shared_http_client()
        except Exception:
            client = None

        if client is None:
            client = httpx.AsyncClient(timeout=8.0, follow_redirects=True)
            close_after = True

        resp = None
        try:
            for attempt in range(2):
                resp = await client.get(url, params=params, timeout=8.0)
                if resp.status_code in (408, 425, 500, 502, 503, 504) and attempt == 0:
                    await asyncio.sleep(0.5)
                    continue
                break
        finally:
            if close_after:
                await client.aclose()

        if resp is None or resp.status_code != 200:
            LOGGER.debug(
                "Active API /autoplay returned HTTP %s for %s; falling back to YouTube related",
                getattr(resp, "status_code", "?"),
                clean_vid,
            )
            return []

        return _parse_autoplay_api_tracks(resp.json())
    except Exception as exc:
        LOGGER.debug("Active API /autoplay lookup failed for %s: %s", clean_vid, exc)
        return []


async def _pick_autoplay_candidates(
    chat_id: int,
    popped_vid: str,
    popped_title: str,
    limit: int = 4,
    seed_id: Optional[str] = None,
) -> list[Dict[str, Any]]:
    candidates: list[Dict[str, Any]] = []
    seen_vids: set[str] = set()
    seen_titles: list[str] = []
    if popped_vid:
        seen_vids.add(popped_vid)

    def _accept(d: Optional[Dict[str, Any]]) -> bool:
        if not d:
            return False
        vid = str(d.get("vidid") or "").strip()
        title = str(d.get("title") or "").strip()
        if not vid or vid in seen_vids:
            return False
        if any(titles_represent_same_song(title, prev) for prev in seen_titles):
            return False
        if not _is_valid_autoplay_candidate(
            chat_id,
            d,
            reference_vid=popped_vid,
            reference_title=popped_title,
        ):
            return False
        seen_vids.add(vid)
        seen_titles.append(title)
        candidates.append(d)
        return True

    if popped_vid and popped_vid not in _NON_YT_VIDS:
        # Tier 1: Generic active Music API /autoplay recommendations with smart seed rotation
        active_seed = seed_id or _AUTOPLAY_SEEDS.get(chat_id)
        api_tracks = await _fetch_api_autoplay_candidates(popped_vid, seed_id=active_seed)
        for d in api_tracks:
            if _accept(d) and len(candidates) >= limit:
                return candidates

        if not candidates and active_seed and active_seed != popped_vid:
            fresh_tracks = await _fetch_api_autoplay_candidates(popped_vid, seed_id=None)
            found_fresh = False
            for d in fresh_tracks:
                if _accept(d):
                    found_fresh = True
                    if len(candidates) >= limit:
                        _AUTOPLAY_SEEDS[chat_id] = popped_vid
                        return candidates
            if found_fresh:
                _AUTOPLAY_SEEDS[chat_id] = popped_vid

        # Tier 2: YouTube watch-page related videos fallback
        try:
            related_ids = await YouTube.get_related_videos(popped_vid)
        except Exception:
            related_ids = []
        for rel_id in related_ids[:25]:
            if rel_id in seen_vids or has_played_track(chat_id, rel_id):
                continue
            try:
                d, _tid = await YouTube.track(rel_id, videoid=True)
                if _accept(d) and len(candidates) >= limit:
                    return candidates
            except Exception:
                continue

    for query in _build_diverse_autoplay_queries(popped_title):
        if len(candidates) >= limit:
            break
        results = await _search_multi_candidates(query, limit=10)
        for d in results:
            if _accept(d) and len(candidates) >= limit:
                break
    return candidates


async def _pick_autoplay_candidate(
    chat_id: int, popped_vid: str, popped_title: str
) -> Optional[Dict[str, Any]]:
    candidates = await _pick_autoplay_candidates(
        chat_id, popped_vid, popped_title, limit=1
    )
    return candidates[0] if candidates else None


async def _preload_worker(chat_id: int) -> None:
    try:
        check = db.get(chat_id)
        if not check:
            return
        head = check[0]
        head_orig_chat = head.get("chat_id") or chat_id
        from LakshmanMusic.utils.mplay_guard import is_mplay_enabled_for_stream

        if not (await is_mplay_enabled_for_stream(chat_id, head_orig_chat))[0]:
            PRELOADED_AUTOPLAY.pop(chat_id, None)
            return
        head_vid = str(head.get("vidid") or "")
        head_file = str(head.get("file") or "")

        # Case 1: Next song is already in the queue -> pre-download it into disk cache immediately
        if len(check) > 1:
            nxt = check[1]
            nxt_file = str(nxt.get("file") or "")
            nxt_vid = str(nxt.get("vidid") or "")
            if (
                nxt_file.startswith("vid_")
                and nxt_vid
                and nxt_vid not in ("telegram", "soundcloud", "index_url")
            ):
                is_video = str(nxt.get("streamtype") or "") == "video"
                nxt_dur_sec = _parse_dur_seconds(nxt.get("dur") or nxt.get("seconds") or 0)
                nxt_title = str(nxt.get("title") or "").strip()
                fp, direct = await YouTube.download(
                    nxt_vid,
                    None,
                    videoid=True,
                    video=is_video,
                    expected_duration_sec=nxt_dur_sec,
                    expected_title=nxt_title,
                )
                if fp and direct:
                    if not is_video:
                        try:
                            from LakshmanMusic.core.call import prepare_clip_safe_audio

                            fp = await prepare_clip_safe_audio(fp, video=False)
                        except Exception:
                            pass
                    cur_queue = db.get(chat_id) or []
                    for item in cur_queue:
                        if item is nxt or (
                            item.get("vidid") == nxt_vid
                            and str(item.get("file") or "").startswith("vid_")
                        ):
                            item["file"] = fp
                            if fp not in autoclean:
                                autoclean.append(fp)
                            break
                elif fp:
                    nxt["stream_url"] = fp
            return

        # Case 2: No queued next song & Autoplay is ON -> pick & download next Autoplay song now
        if not await get_autoplay(chat_id):
            return

        target_mode = resolve_autoplay_stream_mode(head)
        is_video_autoplay = target_mode == "video"

        existing = PRELOADED_AUTOPLAY.get(chat_id)
        if (
            existing
            and (existing.get("for_vidid") == head_vid or existing.get("for_file") == head_file)
            and str(existing.get("streamtype") or "audio") == target_mode
            and _is_valid_preloaded_source(str(existing.get("file_path") or ""))
        ):
            return

        head_title = str(head.get("title") or "")
        record_played_track(chat_id, head_vid, head_title)
        seed_id = _update_autoplay_seed(chat_id, head)

        candidates = await _pick_autoplay_candidates(
            chat_id, head_vid, head_title, limit=3, seed_id=seed_id
        )
        if not candidates:
            return

        chosen_candidate: Optional[Dict[str, Any]] = None
        fp: Optional[str] = None
        direct = True
        for cand in candidates[:2]:
            c_vid = str(cand["vidid"])
            c_dur_sec = _parse_dur_seconds(cand.get("duration_min") or 0)
            c_title = str(cand.get("title") or "").strip()
            try:
                cand_fp, cand_direct = await YouTube.download(
                    c_vid,
                    None,
                    videoid=True,
                    video=is_video_autoplay,
                    expected_duration_sec=c_dur_sec,
                    expected_title=c_title,
                )
                if cand_fp:
                    if cand_direct and not is_video_autoplay:
                        try:
                            from LakshmanMusic.core.call import prepare_clip_safe_audio

                            cand_fp = await prepare_clip_safe_audio(cand_fp, video=False)
                        except Exception:
                            pass
                    chosen_candidate = cand
                    fp = cand_fp
                    direct = bool(cand_direct)
                    break
            except Exception:
                continue

        if not chosen_candidate or not fp:
            return

        cur_queue = db.get(chat_id)
        if not cur_queue or not await get_autoplay(chat_id):
            return
        if not (await is_mplay_enabled_for_stream(chat_id, cur_queue[0].get("chat_id") or chat_id))[0]:
            PRELOADED_AUTOPLAY.pop(chat_id, None)
            return
        cur_head = cur_queue[0]
        if (
            str(cur_head.get("vidid") or "") != head_vid
            and str(cur_head.get("file") or "") != head_file
        ):
            return
        if resolve_autoplay_stream_mode(cur_head) != target_mode:
            return

        PRELOADED_AUTOPLAY[chat_id] = {
            "for_vidid": head_vid,
            "for_file": head_file,
            "details": chosen_candidate,
            "file_path": fp,
            "direct": bool(direct),
            "streamtype": target_mode,
        }
        LOGGER.debug(
            "Preloaded next Autoplay (%s) track %s for chat %s",
            target_mode,
            chosen_candidate["vidid"],
            chat_id,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        LOGGER.debug("Preload worker skipped for chat %s: %s", chat_id, exc)


def _compute_task_key(chat_id: int) -> Optional[str]:
    check = db.get(chat_id)
    if not check:
        return None
    head = check[0]
    head_vid = str(head.get("vidid") or head.get("file") or "")
    if len(check) > 1:
        nxt = check[1]
        nxt_vid = str(nxt.get("vidid") or nxt.get("file") or "")
        return f"queue:{head_vid}->{nxt_vid}"
    head_mode = resolve_autoplay_stream_mode(head)
    return f"auto:{head_vid}:{head_mode}"


def schedule_next_preload(chat_id: int) -> None:
    task_key = _compute_task_key(chat_id)
    if not task_key:
        return
    existing = _PRELOAD_TASKS.get(chat_id)
    if existing:
        old_key, old_task = existing
        if not old_task.done():
            if old_key == task_key:
                return
            old_task.cancel()
    task = asyncio.create_task(_preload_worker(chat_id))
    _PRELOAD_TASKS[chat_id] = (task_key, task)


async def resolve_or_consume_autoplay(
    chat_id: int, popped: Dict[str, Any], target_chat_id: int
) -> bool:
    from LakshmanMusic.utils.mplay_guard import is_mplay_enabled_for_stream

    # If a user already queued a track (e.g. /play near end of previous song), never preempt or wipe it!
    if db.get(chat_id):
        return True
    if not (await is_mplay_enabled_for_stream(chat_id, target_chat_id))[0]:
        PRELOADED_AUTOPLAY.pop(chat_id, None)
        return False
    popped_vid = str(popped.get("vidid") or "")
    popped_file = str(popped.get("file") or "")
    popped_title = str(popped.get("title") or "")
    target_mode = resolve_autoplay_stream_mode(popped)
    is_video_autoplay = target_mode == "video"
    record_played_track(chat_id, popped_vid, popped_title)

    # If a preload task was started for this just-finished song in the same stream mode, await it first
    running = _PRELOAD_TASKS.get(chat_id)
    if running:
        key, task = running
        if not task.done() and key == f"auto:{popped_vid or popped_file}:{target_mode}":
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=18.0)
            except Exception:
                pass

    if db.get(chat_id):
        return True

    candidate_details: Optional[Dict[str, Any]] = None
    fp: Optional[str] = None
    direct = True

    pre = PRELOADED_AUTOPLAY.pop(chat_id, None)
    if (
        pre
        and str(pre.get("streamtype") or "audio") == target_mode
        and (
            (popped_vid and pre.get("for_vidid") == popped_vid)
            or (popped_file and pre.get("for_file") == popped_file)
        )
    ):
        pre_fp = str(pre.get("file_path") or "")
        pre_details = pre.get("details")
        if (
            _is_valid_preloaded_source(pre_fp)
            and pre_details
            and not has_played_track(
                chat_id, pre_details.get("vidid"), pre_details.get("title")
            )
            and not titles_represent_same_song(pre_details.get("title"), popped_title)
        ):
            candidate_details = pre_details
            fp = pre_fp
            direct = bool(pre.get("direct", True))

    seed_id = _update_autoplay_seed(chat_id, popped)

    if not candidate_details:
        candidates = await _pick_autoplay_candidates(
            chat_id, popped_vid, popped_title, limit=4, seed_id=seed_id
        )
        if db.get(chat_id):
            return True
        for cand in candidates[:3]:
            if db.get(chat_id):
                return True
            c_vid = str(cand["vidid"])
            c_dur_sec = _parse_dur_seconds(cand.get("duration_min") or 0)
            c_title = str(cand.get("title") or "").strip()
            try:
                cand_fp, cand_direct = await YouTube.download(
                    c_vid,
                    None,
                    videoid=True,
                    video=is_video_autoplay,
                    expected_duration_sec=c_dur_sec,
                    expected_title=c_title,
                )
                if cand_fp:
                    candidate_details = cand
                    fp = cand_fp
                    direct = bool(cand_direct)
                    break
            except Exception:
                continue

    # Re-check after all awaits: if user ran /play while Autoplay was resolving, keep user's song at front!
    if db.get(chat_id):
        return True
    if not candidate_details or not fp:
        return False
    if not await get_autoplay(chat_id):
        return False

    if not (await is_mplay_enabled_for_stream(chat_id, target_chat_id))[0]:
        PRELOADED_AUTOPLAY.pop(chat_id, None)
        return False
    if db.get(chat_id):
        return True

    c_vid = str(candidate_details["vidid"])
    c_title = str(candidate_details["title"])
    c_dur = str(candidate_details.get("duration_min") or "03:30")
    record_played_track(chat_id, c_vid, c_title)
    db.setdefault(chat_id, [])
    if is_video_autoplay:
        await add_active_video_chat(chat_id)
    else:
        await remove_active_video_chat(chat_id)
    await put_queue(
        chat_id,
        target_chat_id,
        fp if direct else f"vid_{c_vid}",
        c_title,
        c_dur,
        "ᴀᴜᴛᴏᴘʟᴀʏ",
        c_vid,
        0,
        target_mode,
    )
    if db.get(chat_id):
        db[chat_id][0]["thumb"] = candidate_details.get("thumb")
        if not direct:
            db[chat_id][0]["stream_url"] = fp
    return True
