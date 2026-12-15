import asyncio
import html
import io
import logging
import os
import random
import re
import shutil
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

import aiohttp
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)
from pyrogram import Client as PyroClient
from pyrogram.errors import UserAlreadyParticipant
from pytgcalls import PyTgCalls, filters as tg_filters
from pytgcalls.types import AudioQuality, MediaStream

try:
    from pytgcalls.types import VideoQuality
except Exception:
    VideoQuality = None

try:
    import yt_dlp
except Exception:
    yt_dlp = None

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("music_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
ASSISTANT_SESSION_STRING = os.getenv("ASSISTANT_SESSION_STRING", "")
MUSIC_API_KEY = os.getenv("MUSIC_API_KEY", "").strip()
SUPPORT_URL = os.getenv("SUPPORT_URL", "").strip()
ENABLE_YTDLP = os.getenv("ENABLE_YTDLP", "true").strip().lower() in ("1", "true", "yes", "on")
YTDLP_COOKIES_FILE = os.getenv("YTDLP_COOKIES_FILE", "").strip()

MAX_FILES_PER_VC = 3
MIN_AUDIO_BYTES = 200_000
MIN_VIDEO_BYTES = 300_000
AUTOPLAY_MAX_DURATION_SEC = 20 * 60

BEST_AUDIO_QUALITY = getattr(AudioQuality, "STUDIO", AudioQuality.HIGH)

API_MIRRORS = [
    "https://api.riteshyt.in",
    "https://yt.riteshyt.in",
    "https://web.riteshyt.in",
    "https://www.riteshyt.in",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"
}

DOWNLOAD_DIR = Path("downloads")
DOWNLOAD_DIR.mkdir(exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN missing in .env")
if not MUSIC_API_KEY:
    raise RuntimeError("MUSIC_API_KEY missing in .env")
if not (API_ID and API_HASH and ASSISTANT_SESSION_STRING):
    raise RuntimeError("Assistant not configured! Pehle 'python setup_assistant.py' chalao.")

bot_instance: Bot | None = None
bot_username: str = ""
bot_title: str = "MUSIC BOT"
assistant: PyroClient | None = None
call_py: PyTgCalls | None = None
router = Router()

_IKB_FIELDS = getattr(InlineKeyboardButton, "model_fields", {}) or {}
_SUPPORTS_STYLE = "style" in _IKB_FIELDS


class _YtdlpCancelled(Exception):
    pass


def _make_btn(
    text: str,
    *,
    callback_data: Optional[str] = None,
    url: Optional[str] = None,
    style: Optional[str] = None,
) -> InlineKeyboardButton:
    kwargs: dict = {"text": text}
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    if url is not None:
        kwargs["url"] = url
    if style and _SUPPORTS_STYLE:
        kwargs["style"] = style
    return InlineKeyboardButton(**kwargs)


async def vc_pause(chat_id: int) -> None:
    if hasattr(call_py, "pause"):
        await call_py.pause(chat_id)
    elif hasattr(call_py, "pause_stream"):
        await call_py.pause_stream(chat_id)
    else:
        raise RuntimeError("Pause method not supported by installed PyTgCalls version.")


async def vc_resume(chat_id: int) -> None:
    if hasattr(call_py, "resume"):
        await call_py.resume(chat_id)
    elif hasattr(call_py, "resume_stream"):
        await call_py.resume_stream(chat_id)
    else:
        raise RuntimeError("Resume method not supported by installed PyTgCalls version.")


def _extract_youtube_id(text: str) -> Optional[str]:
    if not text:
        return None
    patterns = [
        r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/|youtube\.com/embed/|music\.youtube\.com/watch\?v=)([A-Za-z0-9_-]{6,15})",
        r"^([A-Za-z0-9_-]{11})$",
    ]
    for pat in patterns:
        m = re.search(pat, text.strip())
        if m:
            return m.group(1)
    return None


def _normalize_song_title(title: str) -> str:
    head = re.split(r"[|\-–—]", title)[0]
    t = head.lower()
    t = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", t)
    t = re.sub(
        r"\b(official|video|audio|lyrics|lyrical|full|hd|4k|8k|song|songs|music|remix|lofi|slowed|reverb|status|version|live|cover|feat|ft|views)\b",
        " ",
        t,
    )
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    tokens = [w for w in t.split() if len(w) > 1]
    return " ".join(tokens[:3])


def _parse_duration_sec(dur_str: Optional[str]) -> Optional[int]:
    if not dur_str:
        return None
    clean = dur_str.strip().lower().replace("minutes", "").replace("minute", "").strip()
    parts = [p.strip() for p in clean.split(":") if p.strip().isdigit()]
    if not parts:
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total if total > 0 else None


def _fmt_sec(sec: int) -> str:
    sec = max(0, int(sec))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _sec_to_human(sec_val: Optional[object]) -> str:
    try:
        total = int(float(sec_val))
        if total > 0:
            return _fmt_sec(total)
    except Exception:
        pass
    return "Unknown"


@dataclass
class Track:
    vidid: str
    title: str
    duration: str
    youtube_url: str
    thumbnail_url: str
    requested_by_id: int
    requested_by_name: str
    views: str = "N/A"
    published: str = "N/A"
    channel: str = "YouTube"
    is_video: bool = False
    is_autoplay: bool = False
    preferred_mirror: str = "https://api.riteshyt.in"
    file_path: Optional[str] = None
    prefetch_task: Optional[asyncio.Task] = None


@dataclass
class GroupState:
    chat_id: int
    current: Optional[Track] = None
    queue: List[Track] = field(default_factory=list)
    history: List[Track] = field(default_factory=list)
    played_norm_titles: Set[str] = field(default_factory=set)
    is_paused: bool = False
    loop_current: bool = False
    autoplay: bool = False
    autoplay_started_at: float = 0.0
    autoplay_track: Optional[Track] = None
    autoplay_task: Optional[asyncio.Task] = None
    started_at: float = 0.0
    paused_elapsed: float = 0.0
    play_token: int = 0
    card_msg_id: Optional[int] = None
    progress_task: Optional[asyncio.Task] = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


GROUP_STATES: Dict[int, GroupState] = {}
TRACK_CACHE: Dict[str, dict] = {}


def get_state(chat_id: int) -> GroupState:
    if chat_id not in GROUP_STATES:
        GROUP_STATES[chat_id] = GroupState(chat_id=chat_id)
    return GROUP_STATES[chat_id]


def _remember_played_song(state: GroupState, track: Track) -> None:
    norm = _normalize_song_title(track.title)
    if norm:
        state.played_norm_titles.add(norm)
        if len(state.played_norm_titles) > 60:
            oldest = next(iter(state.played_norm_titles))
            state.played_norm_titles.discard(oldest)


def _elapsed_seconds(state: GroupState) -> int:
    if state.current is None:
        return 0
    if state.is_paused:
        return max(0, int(state.paused_elapsed))
    if state.started_at <= 0:
        return max(0, int(state.paused_elapsed))
    return max(0, int(state.paused_elapsed + (time.monotonic() - state.started_at)))


def _progress_ratio(state: GroupState) -> float:
    track = state.current
    if not track:
        return 0.0
    elapsed = _elapsed_seconds(state)
    total_sec = _parse_duration_sec(track.duration)
    if total_sec and total_sec > 0:
        return min(1.0, max(0.0, elapsed / total_sec))
    return ((elapsed // 15) % 14) / 14.0


def _progress_bar_button_text(state: GroupState) -> str:
    track = state.current
    if not track:
        return "🎧 00:00 ─────────── 0:00"
    elapsed = _elapsed_seconds(state)
    total_sec = _parse_duration_sec(track.duration)
    slots = 14
    if total_sec and total_sec > 0:
        ratio = min(1.0, max(0.0, elapsed / total_sec))
        pos = min(slots - 1, int(ratio * slots))
        right_label = track.duration.strip()
    else:
        pos = (elapsed // 15) % slots
        right_label = track.duration.strip() or "LIVE"

    bar = "".join("🔘" if i == pos else "▬" for i in range(slots))
    return f"⏱ {_fmt_sec(elapsed)} {bar} {right_label}"


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


def _is_path_protected(state: GroupState, path_str: str) -> bool:
    try:
        target = str(Path(path_str).resolve()).lower()
    except Exception:
        target = path_str.lower()

    for t in _allowed_tracks_for_chat(state):
        if t.file_path:
            try:
                allowed = str(Path(t.file_path).resolve()).lower()
            except Exception:
                allowed = t.file_path.lower()
            if allowed == target:
                return True
    return False


async def _delete_file_with_retry(chat_id: int, path_str: str) -> None:
    state = get_state(chat_id)
    p = Path(path_str)
    for _ in range(3):
        if _is_path_protected(state, path_str):
            return
        try:
            if p.exists():
                p.unlink()
                logger.info("🗑️ Deleted unused/finished track file: %s", p.name)
            return
        except PermissionError:
            await asyncio.sleep(2.0)
        except Exception:
            return


def cleanup_track_file(chat_id: int, track: Optional[Track]) -> None:
    if track and track.prefetch_task and not track.prefetch_task.done():
        track.prefetch_task.cancel()
        track.prefetch_task = None
    if track and track.file_path:
        path_str = track.file_path
        track.file_path = None
        state = get_state(chat_id)
        if not _is_path_protected(state, path_str):
            asyncio.create_task(_delete_file_with_retry(chat_id, path_str))


def _cleanup_chat_temp_files(chat_id: int) -> None:
    prefix = f".tmp_{abs(chat_id)}_"
    yt_prefix = f".ytdlp_{abs(chat_id)}_"
    for item in DOWNLOAD_DIR.iterdir():
        if item.name.startswith((prefix, yt_prefix)):
            _safe_unlink(item)


def _allowed_tracks_for_chat(state: GroupState) -> List[Track]:
    picked: List[Track] = []
    if state.current:
        picked.append(state.current)
    for q_t in state.queue[:2]:
        if q_t not in picked:
            picked.append(q_t)
    if state.autoplay and state.autoplay_track and state.autoplay_track not in picked:
        picked.append(state.autoplay_track)
    return picked[:MAX_FILES_PER_VC]


def enforce_chat_file_budget(state: GroupState) -> None:
    allowed_tracks = _allowed_tracks_for_chat(state)
    allowed_resolved: Set[str] = set()
    for t in allowed_tracks:
        if t.file_path:
            try:
                allowed_resolved.add(str(Path(t.file_path).resolve()).lower())
            except Exception:
                allowed_resolved.add(t.file_path.lower())

    for extra_t in state.queue[2:]:
        if extra_t.prefetch_task and not extra_t.prefetch_task.done():
            extra_t.prefetch_task.cancel()
            extra_t.prefetch_task = None
        if extra_t.file_path:
            cleanup_track_file(state.chat_id, extra_t)

    chat_prefix = f"{abs(state.chat_id)}_"
    for item in DOWNLOAD_DIR.iterdir():
        if item.name.startswith((f".tmp_{chat_prefix}", f".ytdlp_{chat_prefix}")):
            _safe_unlink(item)
            continue
        if item.name.startswith(chat_prefix):
            res_item = str(item.resolve()).lower()
            if res_item not in allowed_resolved:
                asyncio.create_task(_delete_file_with_retry(state.chat_id, str(item.resolve())))


def stop_progress_updater(state: GroupState) -> None:
    if state.progress_task and not state.progress_task.done():
        state.progress_task.cancel()
    state.progress_task = None


def cancel_autoplay_prep(state: GroupState, delete_file: bool = True) -> None:
    if state.autoplay_task and not state.autoplay_task.done():
        state.autoplay_task.cancel()
    state.autoplay_task = None
    old_auto = state.autoplay_track
    state.autoplay_track = None
    if delete_file and old_auto:
        cleanup_track_file(state.chat_id, old_auto)
    if delete_file:
        _cleanup_chat_temp_files(state.chat_id)
        enforce_chat_file_budget(state)


def push_history(state: GroupState, track: Track) -> None:
    _remember_played_song(state, track)
    saved = Track(
        vidid=track.vidid,
        title=track.title,
        duration=track.duration,
        youtube_url=track.youtube_url,
        thumbnail_url=track.thumbnail_url,
        requested_by_id=track.requested_by_id,
        requested_by_name=track.requested_by_name,
        views=track.views,
        published=track.published,
        channel=track.channel,
        is_video=track.is_video,
        is_autoplay=track.is_autoplay,
        preferred_mirror=track.preferred_mirror,
        file_path=None,
    )
    state.history.append(saved)
    if len(state.history) > 5:
        state.history.pop(0)


def _promote_to_final_file(win_path: Path, final_path: Path, min_bytes: int = MIN_AUDIO_BYTES) -> Optional[str]:
    try:
        if not win_path.exists():
            return None
        _safe_unlink(final_path)
        shutil.move(str(win_path), str(final_path))
        if final_path.exists() and final_path.stat().st_size >= min_bytes:
            return str(final_path.resolve())
    except Exception as exc:
        logger.warning("⚠️ Move to final path failed (%s), trying copy: %s", final_path.name, exc)
        try:
            shutil.copy2(str(win_path), str(final_path))
            _safe_unlink(win_path)
            if final_path.exists() and final_path.stat().st_size >= min_bytes:
                return str(final_path.resolve())
        except Exception:
            pass
    return None


async def _race_first_success(coros, cancel_event: Optional[threading.Event] = None) -> Optional[object]:
    tasks = [asyncio.create_task(c) for c in coros]
    winner = None
    pending = set(tasks)
    try:
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                try:
                    res = t.result()
                    if res is not None:
                        winner = res
                        break
                except Exception:
                    pass
            if winner is not None:
                break
    finally:
        if cancel_event is not None:
            cancel_event.set()
        for p in pending:
            p.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    return winner


def _extract_meta_fields(item: dict, vidid: str) -> dict:
    title = item.get("title") or "Unknown Track"
    duration = item.get("duration") or item.get("duration_min") or "Unknown"
    yt_url = item.get("link") or f"https://www.youtube.com/watch?v={vidid}"
    thumbs = item.get("thumbnails") or []
    thumb_url = (
        item.get("thumbnail")
        or (thumbs[-1].get("url") if thumbs else None)
        or f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
    )

    view_obj = item.get("viewCount") or item.get("views")
    if isinstance(view_obj, dict):
        views = str(view_obj.get("short") or view_obj.get("text") or "N/A")
    elif view_obj:
        views = str(view_obj)
    else:
        views = "N/A"

    published = str(item.get("publishedTime") or item.get("published") or "N/A")

    ch_obj = item.get("channel")
    if isinstance(ch_obj, dict):
        channel = str(ch_obj.get("name") or "YouTube")
    elif ch_obj:
        channel = str(ch_obj)
    else:
        channel = "YouTube"

    return {
        "title": title,
        "duration": duration,
        "youtube_url": yt_url,
        "thumbnail_url": thumb_url,
        "views": views,
        "published": published,
        "channel": channel,
    }


async def _search_single_mirror(
    session: aiohttp.ClientSession, base: str, query: str, limit: int = 1
) -> Optional[tuple[str, List[dict]]]:
    try:
        async with session.get(
            f"{base}/search",
            params={"q": query, "limit": limit, "api_key": MUSIC_API_KEY},
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json(content_type=None)
            results = [r for r in (data.get("result") or []) if r.get("id")]
            if results:
                logger.info("⚡ Search winner: %s", base)
                return base, results
    except Exception:
        pass
    return None


async def _fetch_vidid_from_mirrors(vidid: str) -> Optional[tuple[str, dict]]:
    timeout = aiohttp.ClientTimeout(total=8, connect=3, sock_read=6)
    async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
        for base in API_MIRRORS:
            try:
                async with session.get(
                    f"{base}/details",
                    params={"link": vidid, "api_key": MUSIC_API_KEY},
                ) as resp:
                    if resp.status == 200:
                        d = await resp.json(content_type=None)
                        if isinstance(d, dict) and (d.get("title") or d.get("result")):
                            raw = d.get("result")[0] if isinstance(d.get("result"), list) and d.get("result") else d
                            item = dict(raw)
                            item["id"] = raw.get("id") or vidid
                            item["link"] = raw.get("link") or f"https://www.youtube.com/watch?v={vidid}"
                            return base, item
            except Exception:
                continue
    return None


def _item_to_track(
    winner_mirror: str,
    item: dict,
    user_id: int,
    user_name: str,
    is_video: bool = False,
    is_autoplay: bool = False,
) -> Optional[Track]:
    vidid = item.get("id")
    if not vidid:
        return None
    meta = _extract_meta_fields(item, vidid)
    TRACK_CACHE[vidid] = dict(meta)
    return Track(
        vidid=vidid,
        title=meta["title"],
        duration=meta["duration"],
        youtube_url=meta["youtube_url"],
        thumbnail_url=meta["thumbnail_url"],
        requested_by_id=user_id,
        requested_by_name=user_name,
        views=meta["views"],
        published=meta["published"],
        channel=meta["channel"],
        is_video=is_video,
        is_autoplay=is_autoplay,
        preferred_mirror=winner_mirror,
    )


# ---------------------------------------------------------
# yt-dlp Parallel Participant (Clean Abort + Silent Progress)
# ---------------------------------------------------------
def _ytdlp_base_opts() -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "geo_bypass": True,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }
    if YTDLP_COOKIES_FILE and Path(YTDLP_COOKIES_FILE).exists():
        opts["cookiefile"] = YTDLP_COOKIES_FILE
    return opts


def _ytdlp_search_sync(query: str, limit: int = 1) -> List[dict]:
    if not ENABLE_YTDLP or yt_dlp is None:
        return []
    vidid_direct = _extract_youtube_id(query)
    if vidid_direct:
        target = f"https://www.youtube.com/watch?v={vidid_direct}"
    elif query.startswith(("http://", "https://")):
        target = query
    else:
        target = f"ytsearch{limit}:{query}"

    opts = _ytdlp_base_opts()
    opts["extract_flat"] = "in_playlist"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)
        entries = info.get("entries") if isinstance(info, dict) and "entries" in info else [info]
        out: List[dict] = []
        for e in entries or []:
            if not isinstance(e, dict):
                continue
            eid = e.get("id") or vidid_direct
            if not eid:
                continue
            views_num = e.get("view_count")
            views_str = f"{views_num:,}" if isinstance(views_num, (int, float)) and views_num > 0 else "N/A"
            out.append({
                "id": eid,
                "title": e.get("title") or "Unknown Track",
                "duration": _sec_to_human(e.get("duration")),
                "link": e.get("webpage_url") or e.get("url") or f"https://www.youtube.com/watch?v={eid}",
                "thumbnail": e.get("thumbnail") or f"https://i.ytimg.com/vi/{eid}/hqdefault.jpg",
                "views": views_str,
                "published": e.get("upload_date") or "N/A",
                "channel": e.get("channel") or e.get("uploader") or "YouTube",
            })
        return out
    except Exception:
        return []


async def _ytdlp_search_race_item(
    query: str, is_video: bool = False, is_autoplay: bool = False, user_id: int = 0, user_name: str = "User"
) -> Optional[Track]:
    items = await asyncio.to_thread(_ytdlp_search_sync, query, 1)
    if not items:
        return None
    logger.info("⚡ Search winner: yt-dlp")
    return _item_to_track("yt-dlp", items[0], user_id, user_name, is_video=is_video, is_autoplay=is_autoplay)


def _ytdlp_download_sync(
    url: str, out_tmpl: str, is_video: bool, cancel_event: Optional[threading.Event] = None
) -> Optional[str]:
    if not ENABLE_YTDLP or yt_dlp is None:
        return None
    if cancel_event and cancel_event.is_set():
        return None

    def _hook(_d):
        if cancel_event and cancel_event.is_set():
            raise _YtdlpCancelled()

    opts = _ytdlp_base_opts()
    opts["outtmpl"] = out_tmpl
    opts["overwrites"] = True
    opts["progress_hooks"] = [_hook]
    opts["format"] = "best[height<=720]/best" if is_video else "bestaudio[abr>=160]/bestaudio/best"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if cancel_event and cancel_event.is_set():
                return None
            if isinstance(info, dict):
                prep = info.get("requested_downloads") or []
                if prep and prep[0].get("filepath"):
                    p = Path(prep[0]["filepath"])
                    if p.exists():
                        return str(p.resolve())
        parent = Path(out_tmpl).parent
        stem = Path(out_tmpl).stem.replace(".%(ext)s", "")
        for f in parent.iterdir():
            if f.name.startswith(stem) and not f.name.endswith(".part"):
                return str(f.resolve())
    except _YtdlpCancelled:
        parent = Path(out_tmpl).parent
        stem = Path(out_tmpl).stem.replace(".%(ext)s", "")
        for f in parent.iterdir():
            if f.name.startswith(stem):
                _safe_unlink(f)
        return None
    except Exception:
        return None
    return None


async def _download_with_ytdlp_temp(
    chat_id: int, track: Track, temp_stem: str, cancel_event: Optional[threading.Event] = None
) -> Optional[Path]:
    if not ENABLE_YTDLP or yt_dlp is None:
        return None
    min_bytes = MIN_VIDEO_BYTES if track.is_video else MIN_AUDIO_BYTES
    tmp_tmpl = str(DOWNLOAD_DIR / f"{temp_stem}.%(ext)s")
    raw_file = await asyncio.to_thread(_ytdlp_download_sync, track.youtube_url, tmp_tmpl, track.is_video, cancel_event)
    if not raw_file:
        return None
    rp = Path(raw_file)
    try:
        if cancel_event and cancel_event.is_set():
            _safe_unlink(rp)
            return None
        if rp.exists() and rp.stat().st_size >= min_bytes:
            logger.info("🚀 Download winner (%d KB): yt-dlp", rp.stat().st_size // 1024)
            return rp
    except asyncio.CancelledError:
        if cancel_event:
            cancel_event.set()
        _safe_unlink(rp)
        raise
    except Exception:
        pass
    _safe_unlink(rp)
    return None


async def search_track_meta(
    query: str, user_id: int, user_name: str, is_video: bool = False, is_autoplay: bool = False
) -> Optional[Track]:
    extracted_id = _extract_youtube_id(query)
    if extracted_id:
        detail = await _fetch_vidid_from_mirrors(extracted_id)
        if detail:
            m_base, item = detail
            return _item_to_track(m_base, item, user_id, user_name, is_video=is_video, is_autoplay=is_autoplay)
        yt_trk = await _ytdlp_search_race_item(
            f"https://www.youtube.com/watch?v={extracted_id}",
            is_video=is_video,
            is_autoplay=is_autoplay,
            user_id=user_id,
            user_name=user_name,
        )
        if yt_trk:
            return yt_trk
        return Track(
            vidid=extracted_id,
            title="YouTube Track",
            duration="Unknown",
            youtube_url=f"https://www.youtube.com/watch?v={extracted_id}",
            thumbnail_url=f"https://i.ytimg.com/vi/{extracted_id}/hqdefault.jpg",
            requested_by_id=user_id,
            requested_by_name=user_name,
            is_video=is_video,
            is_autoplay=is_autoplay,
        )

    async def _mirror_search_one() -> Optional[Track]:
        timeout = aiohttp.ClientTimeout(total=10, connect=4, sock_read=8)
        async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
            res = await _race_first_success(
                [_search_single_mirror(session, base, query, limit=1) for base in API_MIRRORS]
            )
        if not res:
            return None
        winner_mirror, items = res
        return _item_to_track(
            winner_mirror, items[0], user_id, user_name, is_video=is_video, is_autoplay=is_autoplay
        )

    coros = [_mirror_search_one()]
    if ENABLE_YTDLP and yt_dlp is not None:
        coros.append(
            _ytdlp_search_race_item(
                query, is_video=is_video, is_autoplay=is_autoplay, user_id=user_id, user_name=user_name
            )
        )
    winner = await _race_first_success(coros)
    return winner if isinstance(winner, Track) else None


async def search_next_autoplay_track(state: GroupState, seed_track: Track) -> Optional[Track]:
    seen_ids: Set[str] = {seed_track.vidid}
    seen_titles: Set[str] = set()

    def _add_known(trk: Optional[Track]) -> None:
        if not trk:
            return
        seen_ids.add(trk.vidid)
        nt = _normalize_song_title(trk.title)
        if nt:
            seen_titles.add(nt)

    _add_known(seed_track)
    _add_known(state.current)
    for h in state.history:
        _add_known(h)
    for q_t in state.queue:
        _add_known(q_t)
    for nt in state.played_norm_titles:
        seen_titles.add(nt)

    seed_norm = _normalize_song_title(seed_track.title)
    base_phrase = seed_norm or seed_track.title
    queries = [
        f"{base_phrase} trending song",
        f"{base_phrase} related music",
        f"{seed_track.channel} popular songs"
        if seed_track.channel and seed_track.channel.lower() != "youtube"
        else f"{base_phrase} hits",
    ]

    def _pick_unique(winner_mirror: str, items: List[dict]) -> Optional[Track]:
        for item in items:
            iid = item.get("id")
            if not iid or iid in seen_ids:
                continue
            cand_norm = _normalize_song_title(item.get("title") or "")
            if not cand_norm or cand_norm in seen_titles:
                continue
            trk = _item_to_track(
                winner_mirror,
                item,
                user_id=seed_track.requested_by_id,
                user_name="✨ Autoplay",
                is_video=seed_track.is_video,
                is_autoplay=True,
            )
            if trk:
                return trk
        return None

    timeout = aiohttp.ClientTimeout(total=10, connect=4, sock_read=8)
    async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
        for q in queries:
            res = await _race_first_success(
                [_search_single_mirror(session, base, q, limit=12) for base in API_MIRRORS]
            )
            if res:
                winner_mirror, items = res
                picked = _pick_unique(winner_mirror, items)
                if picked:
                    return picked

        if ENABLE_YTDLP and yt_dlp is not None:
            yt_items = await asyncio.to_thread(_ytdlp_search_sync, queries[0], 12)
            picked_yt = _pick_unique("yt-dlp", yt_items)
            if picked_yt:
                return picked_yt

    return None


async def fetch_track_details_for_dm(vidid: str) -> dict:
    cached = dict(TRACK_CACHE.get(vidid) or {})
    timeout = aiohttp.ClientTimeout(total=8, connect=3, sock_read=6)
    async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
        for base in API_MIRRORS:
            try:
                async with session.get(
                    f"{base}/details",
                    params={"link": vidid, "api_key": MUSIC_API_KEY},
                ) as resp:
                    if resp.status == 200:
                        d = await resp.json(content_type=None)
                        if isinstance(d, dict) and (d.get("title") or d.get("result")):
                            raw = d.get("result")[0] if isinstance(d.get("result"), list) and d.get("result") else d
                            meta = _extract_meta_fields(raw, vidid)
                            for k, v in meta.items():
                                if v not in ("", "N/A", "Unknown") or k not in cached:
                                    cached[k] = v
                            TRACK_CACHE[vidid] = cached
                            return cached
            except Exception:
                continue

    if cached:
        return cached
    return {
        "title": "YouTube Track",
        "duration": "Unknown",
        "youtube_url": f"https://www.youtube.com/watch?v={vidid}",
        "thumbnail_url": f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg",
        "views": "N/A",
        "published": "N/A",
        "channel": "YouTube",
    }


async def _download_single_url(
    session: aiohttp.ClientSession, url: str, params: Optional[dict], temp_path: Path, min_bytes: int
) -> Optional[Path]:
    try:
        async with session.get(url, params=params, allow_redirects=True) as resp:
            if resp.status != 200:
                _safe_unlink(temp_path)
                return None
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in ctype or "application/json" in ctype:
                _safe_unlink(temp_path)
                return None
            with open(temp_path, "wb") as f:
                async for chunk in resp.content.iter_chunked(65536):
                    f.write(chunk)
        if temp_path.exists() and temp_path.stat().st_size >= min_bytes:
            logger.info("🚀 Download winner (%d KB): %s", temp_path.stat().st_size // 1024, url)
            return temp_path
    except asyncio.CancelledError:
        _safe_unlink(temp_path)
        raise
    except Exception:
        pass
    _safe_unlink(temp_path)
    return None


async def download_track_media(chat_id: int, track: Track) -> Optional[str]:
    """5-way parallel race: 4 API mirrors + yt-dlp (with clean thread abort)."""
    min_bytes = MIN_VIDEO_BYTES if track.is_video else MIN_AUDIO_BYTES
    if track.file_path and Path(track.file_path).exists() and Path(track.file_path).stat().st_size >= min_bytes:
        return track.file_path

    ext = "mp4" if track.is_video else "mp3"
    final_path = DOWNLOAD_DIR / f"{abs(chat_id)}_{track.vidid}.{ext}"
    ordered_mirrors = [track.preferred_mirror] + [m for m in API_MIRRORS if m != track.preferred_mirror]

    tmp_files: List[Path] = []
    yt_stem = f".ytdlp_{abs(chat_id)}_{track.vidid}"
    cancel_evt = threading.Event()

    timeout_sec = 35 if track.is_video else 20
    timeout = aiohttp.ClientTimeout(total=timeout_sec, connect=5, sock_read=18)
    async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
        coros = []
        for idx, base in enumerate(ordered_mirrors):
            if track.is_video:
                url = f"{base}/download"
                params = {"query": track.vidid, "dl_type": "video", "quality": 720, "api_key": MUSIC_API_KEY}
            else:
                url = f"{base}/api/musicbot/play/{track.vidid}"
                params = {"api_key": MUSIC_API_KEY}
            tmp = DOWNLOAD_DIR / f".tmp_{abs(chat_id)}_{track.vidid}_{idx}.{ext}"
            _safe_unlink(tmp)
            tmp_files.append(tmp)
            coros.append(_download_single_url(session, url, params, tmp, min_bytes))

        if ENABLE_YTDLP and yt_dlp is not None:
            coros.append(_download_with_ytdlp_temp(chat_id, track, yt_stem, cancel_evt))

        res = await _race_first_success(coros, cancel_event=cancel_evt)
        winner_path = res if isinstance(res, Path) else None

    for tmp in tmp_files:
        if tmp != winner_path:
            _safe_unlink(tmp)
    for leftover in DOWNLOAD_DIR.iterdir():
        if leftover.name.startswith(yt_stem) and (winner_path is None or leftover != winner_path):
            _safe_unlink(leftover)

    if not winner_path or not winner_path.exists():
        return None

    promoted = _promote_to_final_file(winner_path, final_path, min_bytes=min_bytes)
    if promoted:
        track.file_path = promoted
        return track.file_path

    return None


async def _prefetch_queued_track(chat_id: int, track: Track) -> None:
    state = get_state(chat_id)
    try:
        if track not in state.queue[:2]:
            return
        path = await download_track_media(chat_id, track)
        if path and track in state.queue[:2]:
            logger.info("✅ Pre-downloaded track: %s", track.title)
            enforce_chat_file_budget(state)
        else:
            cleanup_track_file(chat_id, track)
    except asyncio.CancelledError:
        _cleanup_chat_temp_files(chat_id)
        raise
    except Exception as exc:
        logger.warning("⚠️ Pre-download failed for %s: %s", track.title, exc)


def schedule_prefetch_for_chat(chat_id: int) -> None:
    state = get_state(chat_id)
    enforce_chat_file_budget(state)
    for q_t in state.queue[:2]:
        if not q_t.file_path and (q_t.prefetch_task is None or q_t.prefetch_task.done()):
            q_t.prefetch_task = asyncio.create_task(_prefetch_queued_track(chat_id, q_t))


async def _prepare_autoplay_worker(chat_id: int, seed_track: Track) -> None:
    state = get_state(chat_id)
    try:
        if not state.autoplay:
            return
        next_trk = await search_next_autoplay_track(state, seed_track)
        if not next_trk or not state.autoplay:
            return
        path = await download_track_media(chat_id, next_trk)
        if path and state.autoplay:
            state.autoplay_track = next_trk
            logger.info("🎧 Autoplay ready (pre-downloaded): %s", next_trk.title)
            enforce_chat_file_budget(state)
        else:
            cleanup_track_file(chat_id, next_trk)
    except asyncio.CancelledError:
        _cleanup_chat_temp_files(chat_id)
        raise
    except Exception as exc:
        logger.warning("⚠️ Autoplay prep failed: %s", exc)


def schedule_autoplay_if_needed(chat_id: int, seed_track: Track) -> None:
    state = get_state(chat_id)
    if not state.autoplay:
        return
    if state.autoplay_track and state.autoplay_track.file_path and Path(state.autoplay_track.file_path).exists():
        return
    if state.autoplay_task and not state.autoplay_task.done():
        return
    state.autoplay_task = asyncio.create_task(_prepare_autoplay_worker(chat_id, seed_track))


async def ensure_track_downloaded(chat_id: int, track: Track) -> Optional[str]:
    if track.file_path and Path(track.file_path).exists():
        return track.file_path
    if track.prefetch_task and not track.prefetch_task.done():
        try:
            await track.prefetch_task
        except asyncio.CancelledError:
            return None
        except Exception:
            pass
    return await download_track_media(chat_id, track)


async def search_and_download_race(
    query: str, chat_id: int, user_id: int, user_name: str, is_video: bool = False
) -> tuple[Optional[Track], Optional[str]]:
    """5 sources (4 API mirrors + yt-dlp) par ek saath search + download race with instant abort."""
    extracted_id = _extract_youtube_id(query)
    if extracted_id:
        trk = await search_track_meta(query, user_id, user_name, is_video=is_video, is_autoplay=False)
        if trk:
            fp = await download_track_media(chat_id, trk)
            if fp:
                return trk, fp
        return None, None

    ext = "mp4" if is_video else "mp3"
    min_bytes = MIN_VIDEO_BYTES if is_video else MIN_AUDIO_BYTES
    all_tmp_files: List[Path] = []
    yt_stems: List[str] = []
    cancel_evt = threading.Event()

    async def _mirror_pipeline_for_base(base: str, idx: int) -> Optional[tuple[Track, str]]:
        timeout = aiohttp.ClientTimeout(total=26, connect=5, sock_read=18)
        async with aiohttp.ClientSession(timeout=timeout, headers=HEADERS) as session:
            s_res = await _search_single_mirror(session, base, query, limit=1)
            if not s_res:
                return None
            w_mirror, items = s_res
            trk = _item_to_track(w_mirror, items[0], user_id, user_name, is_video=is_video, is_autoplay=False)
            if not trk:
                return None

            if is_video:
                dl_url = f"{base}/download"
                dl_params = {"query": trk.vidid, "dl_type": "video", "quality": 720, "api_key": MUSIC_API_KEY}
            else:
                dl_url = f"{base}/api/musicbot/play/{trk.vidid}"
                dl_params = {"api_key": MUSIC_API_KEY}

            tmp = DOWNLOAD_DIR / f".tmp_{abs(chat_id)}_{trk.vidid}_m{idx}.{ext}"
            _safe_unlink(tmp)
            all_tmp_files.append(tmp)

            win_p = await _download_single_url(session, dl_url, dl_params, tmp, min_bytes)
            if not win_p or not win_p.exists():
                return None

            final_p = DOWNLOAD_DIR / f"{abs(chat_id)}_{trk.vidid}.{ext}"
            promoted = _promote_to_final_file(win_p, final_p, min_bytes=min_bytes)
            if promoted:
                trk.file_path = promoted
                return trk, promoted
            return None

    async def _ytdlp_full_pipeline() -> Optional[tuple[Track, str]]:
        if not ENABLE_YTDLP or yt_dlp is None:
            return None
        trk = await _ytdlp_search_race_item(
            query, is_video=is_video, is_autoplay=False, user_id=user_id, user_name=user_name
        )
        if not trk or cancel_evt.is_set():
            return None
        stem = f".ytdlp_{abs(chat_id)}_{trk.vidid}"
        yt_stems.append(stem)
        win_p = await _download_with_ytdlp_temp(chat_id, trk, stem, cancel_evt)
        if not win_p or not win_p.exists():
            return None
        final_p = DOWNLOAD_DIR / f"{abs(chat_id)}_{trk.vidid}.{ext}"
        promoted = _promote_to_final_file(win_p, final_p, min_bytes=min_bytes)
        if promoted:
            trk.file_path = promoted
            return trk, promoted
        return None

    coros = [_mirror_pipeline_for_base(base, idx) for idx, base in enumerate(API_MIRRORS)]
    if ENABLE_YTDLP and yt_dlp is not None:
        coros.append(_ytdlp_full_pipeline())

    try:
        winner = await _race_first_success(coros, cancel_event=cancel_evt)
        if isinstance(winner, tuple) and len(winner) == 2:
            return winner[0], winner[1]
    finally:
        cancel_evt.set()
        for tmp in all_tmp_files:
            if tmp.exists():
                _safe_unlink(tmp)
        for st in yt_stems:
            for item in DOWNLOAD_DIR.iterdir():
                if item.name.startswith(st):
                    _safe_unlink(item)

    return None, None


# ---------------------------------------------------------
# Multi-Language Font + iPhone Control Center Banner Renderer
# ---------------------------------------------------------
def _has_indic_or_non_latin(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x0DFF:  # Devanagari, Bengali, Gurmukhi, Gujarati, Tamil, Telugu, etc.
            return True
    return False


def _clean_display_text(text: str) -> str:
    """Fancy mathematical/styled Unicode (e.g. 𝐒𝐡𝐚𝐝𝐨𝐰) ko normal readable text mein convert karta hai,
    jabki Bengali/Hindi/Indic letters ko intact rakhta hai."""
    if not text:
        return ""
    out = []
    for ch in text:
        cp = ord(ch)
        # Convert Mathematical Alphanumeric Symbols & Fullwidth forms via NFKC
        if (0x1D400 <= cp <= 0x1D7FF) or (0xFF00 <= cp <= 0xFFEF) or (0x2460 <= cp <= 0x24FF):
            out.append(unicodedata.normalize("NFKC", ch))
        else:
            out.append(ch)
    cleaned = "".join(out)
    # Remove variation selectors / zero-width joiners that can cause tofu boxes in basic Pillow
    cleaned = re.sub(r"[\uFE00-\uFE0F\u200B-\u200D]", "", cleaned)
    return cleaned.strip()


def _load_smart_font(size: int, text: str = "", bold: bool = False) -> ImageFont.ImageFont:
    win_fonts = Path("C:/Windows/Fonts")
    use_indic = _has_indic_or_non_latin(text)

    if use_indic:
        candidates = (
            [
                win_fonts / "NirmalaB.ttf",
                win_fonts / "Nirmala.ttf",
                win_fonts / "vrindab.ttf",
                win_fonts / "vrinda.ttf",
                win_fonts / "mangalb.ttf",
                "NirmalaB.ttf",
                "Nirmala.ttf",
                "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
                "DejaVuSans-Bold.ttf",
            ]
            if bold
            else [
                win_fonts / "Nirmala.ttf",
                win_fonts / "NirmalaB.ttf",
                win_fonts / "vrinda.ttf",
                win_fonts / "mangal.ttf",
                "Nirmala.ttf",
                "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                "DejaVuSans.ttf",
            ]
        )
    else:
        candidates = (
            [
                win_fonts / "segoeuib.ttf",
                win_fonts / "NirmalaB.ttf",
                win_fonts / "arialbd.ttf",
                "segoeuib.ttf",
                "NirmalaB.ttf",
                "arialbd.ttf",
                "DejaVuSans-Bold.ttf",
            ]
            if bold
            else [
                win_fonts / "segoeui.ttf",
                win_fonts / "Nirmala.ttf",
                win_fonts / "arial.ttf",
                "segoeui.ttf",
                "Nirmala.ttf",
                "arial.ttf",
                "DejaVuSans.ttf",
            ]
        )

    for c in candidates:
        try:
            return ImageFont.truetype(str(c), size)
        except Exception:
            continue
    return ImageFont.load_default()


def _fit_zoomed_out(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Zoom-out cover art with soft blurred background fill (no harsh black bars)."""
    rgb = img.convert("RGB")
    bg_fill = rgb.resize((target_w, target_h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=18))
    bg_fill = Image.blend(bg_fill, Image.new("RGB", (target_w, target_h), (12, 14, 20)), 0.35)
    fitted = ImageOps.contain(rgb, (target_w, target_h), Image.Resampling.LANCZOS)
    ox = (target_w - fitted.width) // 2
    oy = (target_h - fitted.height) // 2
    bg_fill.paste(fitted, (ox, oy))
    return bg_fill


def _paste_glass_tile(
    canvas: Image.Image,
    box: list[int],
    radius: int = 38,
    tint: tuple[int, int, int, int] = (28, 30, 38, 155),
    border_alpha: int = 75,
) -> None:
    x0, y0, x1, y1 = box
    crop = canvas.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(radius=24))
    frosted = Image.alpha_composite(crop, Image.new("RGBA", crop.size, tint))
    mask = Image.new("L", crop.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, crop.size[0], crop.size[1]], radius=radius, fill=255)
    canvas.paste(frosted, (x0, y0), mask)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(box, radius=radius, outline=(255, 255, 255, border_alpha), width=2)
    canvas.alpha_composite(overlay)


async def get_user_pfp_bytes(bot: Bot, user_id: int) -> Optional[bytes]:
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if photos.total_count > 0:
            file_id = photos.photos[0][-1].file_id
            tg_file = await bot.get_file(file_id)
            buf = io.BytesIO()
            await bot.download_file(tg_file.file_path, destination=buf)
            return buf.getvalue()
    except Exception:
        pass
    return None


def _render_player_banner(
    thumb_bytes: Optional[bytes],
    pfp_bytes: Optional[bytes],
    title: str,
    requester: str,
    elapsed_sec: int,
    duration_str: str,
    channel: str,
    views: str,
    ratio: float,
) -> bytes:
    W, H = 1280, 720
    if thumb_bytes:
        try:
            src = Image.open(io.BytesIO(thumb_bytes)).convert("RGB")
        except Exception:
            src = Image.new("RGB", (W, H), (16, 18, 26))
    else:
        src = Image.new("RGB", (W, H), (16, 18, 26))

    clean_title = _clean_display_text(title) or "Unknown Track"
    clean_req = _clean_display_text(requester) or "User"
    clean_chan = _clean_display_text(channel) or "YouTube"

    # 1. iPhone Control Center Blurred Wallpaper Backdrop
    bg = src.resize((W, H), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=52))
    canvas = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (8, 10, 16, 145)))

    # 2. Left Column: iPhone Control Center Connectivity 2x2 Tile + Focus/Quick Tiles
    _paste_glass_tile(canvas, [48, 56, 308, 316], radius=44, tint=(24, 26, 34, 160))
    _paste_glass_tile(canvas, [48, 342, 168, 462], radius=34, tint=(24, 26, 34, 160))
    _paste_glass_tile(canvas, [188, 342, 308, 462], radius=34, tint=(24, 26, 34, 160))
    _paste_glass_tile(canvas, [48, 488, 308, 664], radius=40, tint=(24, 26, 34, 160))

    # 3. Center Hero: iPhone Control Center Now Playing Glass Widget
    np_box = [338, 56, 1044, 664]
    _paste_glass_tile(canvas, np_box, radius=52, tint=(24, 26, 36, 165), border_alpha=95)

    # 4. Right Column: iPhone Control Center Brightness & Volume Vertical Pill Sliders
    bri_box = [1074, 56, 1148, 462]
    vol_box = [1166, 56, 1240, 462]
    _paste_glass_tile(canvas, bri_box, radius=37, tint=(24, 26, 34, 160))
    _paste_glass_tile(canvas, vol_box, radius=37, tint=(24, 26, 34, 160))
    # Bottom-right Focus/Audio Pill
    _paste_glass_tile(canvas, [1074, 488, 1240, 664], radius=40, tint=(24, 26, 34, 160))

    draw = ImageDraw.Draw(canvas, "RGBA")

    # --- Draw 2x2 Connectivity Circles (Airplane, Cellular, Wi-Fi, Bluetooth) ---
    circles = [
        (114, 122, (255, 255, 255, 42)),      # Airplane (off)
        (242, 122, (48, 209, 88, 235)),       # Cellular (iOS green)
        (114, 250, (10, 132, 255, 240)),      # Wi-Fi (iOS blue)
        (242, 250, (10, 132, 255, 240)),      # Bluetooth (iOS blue)
    ]
    for cx, cy, col in circles:
        draw.ellipse([cx - 42, cy - 42, cx + 42, cy + 42], fill=col)

    # Minimal vector icons inside connectivity circles
    # Wi-Fi arcs
    for r_arc in (12, 22, 32):
        draw.arc([114 - r_arc, 258 - r_arc, 114 + r_arc, 258 + r_arc], 225, 315, fill=(255, 255, 255, 245), width=4)
    draw.ellipse([110, 260, 118, 268], fill=(255, 255, 255, 245))
    # Cellular bars
    for i, bh in enumerate((12, 20, 28, 36)):
        bx = 222 + i * 11
        draw.rounded_rectangle([bx, 140 - bh, bx + 6, 140], radius=2, fill=(255, 255, 255, 245))
    # Bluetooth 'B' rune
    draw.line([(242, 228), (242, 272)], fill=(255, 255, 255, 245), width=4)
    draw.line([(242, 228), (256, 240), (232, 260)], fill=(255, 255, 255, 245), width=4)
    draw.line([(242, 272), (256, 260), (232, 240)], fill=(255, 255, 255, 245), width=4)
    # Airplane cross
    draw.line([(98, 122), (130, 122)], fill=(255, 255, 255, 220), width=5)
    draw.line([(114, 104), (114, 140)], fill=(255, 255, 255, 220), width=5)

    # Small square tiles icons (Lock & Moon)
    draw.ellipse([86, 380, 130, 424], outline=(255, 255, 255, 210), width=4)
    draw.rounded_rectangle([99, 396, 117, 412], radius=3, fill=(255, 255, 255, 210))
    draw.ellipse([226, 380, 270, 424], fill=(175, 130, 255, 230))
    draw.ellipse([240, 376, 276, 412], fill=(28, 30, 38, 230))

    # Bottom-Left Tile: Requester PFP & Name (iOS AirDrop / User Pill)
    pfp_size = 76
    pfp_x, pfp_y = 72, 538
    if pfp_bytes:
        try:
            pfp_src = Image.open(io.BytesIO(pfp_bytes)).convert("RGB")
        except Exception:
            pfp_src = None
    else:
        pfp_src = None

    if pfp_src is None:
        pfp_src = Image.new("RGB", (pfp_size, pfp_size), (10, 132, 255))
        d_init = ImageDraw.Draw(pfp_src)
        d_init.text((pfp_size // 2 - 10, pfp_size // 2 - 14), (clean_req[:1] or "U").upper(), fill=(255, 255, 255))

    pfp_art = _fit_zoomed_out(pfp_src, pfp_size, pfp_size)
    pfp_mask = Image.new("L", (pfp_size, pfp_size), 0)
    ImageDraw.Draw(pfp_mask).ellipse([0, 0, pfp_size, pfp_size], fill=255)
    canvas.paste(pfp_art, (pfp_x, pfp_y), pfp_mask)
    draw.ellipse([pfp_x - 2, pfp_y - 2, pfp_x + pfp_size + 2, pfp_y + pfp_size + 2], outline=(255, 255, 255, 180), width=2)

    font_lbl_sm = _load_smart_font(18, "REQUESTED BY", bold=True)
    font_req = _load_smart_font(22, clean_req, bold=True)
    draw.text((164, 546), "REQUESTED BY", fill=(185, 190, 205, 210), font=font_lbl_sm)
    draw.text((164, 574), clean_req[:12], fill=(255, 255, 255, 250), font=font_req)

    # --- Right Column: Vertical Brightness & Volume Sliders ---
    # Brightness fill (70%)
    draw.rounded_rectangle([1076, 185, 1146, 460], radius=35, fill=(255, 255, 255, 225))
    draw.ellipse([1100, 405, 1122, 427], fill=(40, 42, 50, 210))
    # Volume fill (82%)
    draw.rounded_rectangle([1168, 130, 1238, 460], radius=35, fill=(255, 255, 255, 225))
    draw.polygon([(1192, 412), (1204, 412), (1214, 402), (1214, 430), (1204, 420), (1192, 420)], fill=(40, 42, 50, 210))

    # Bottom-Right Tile: Studio Audio Badge
    font_studio = _load_smart_font(19, "STUDIO", bold=True)
    draw.ellipse([1125, 520, 1189, 584], fill=(10, 132, 255, 220))
    draw.rounded_rectangle([1145, 536, 1152, 568], radius=3, fill=(255, 255, 255, 250))
    draw.rounded_rectangle([1156, 528, 1163, 576], radius=3, fill=(255, 255, 255, 250))
    draw.rounded_rectangle([1167, 540, 1174, 564], radius=3, fill=(255, 255, 255, 250))
    draw.text((1116, 604), "STUDIO", fill=(235, 240, 250, 235), font=font_studio)

    # --- Center Hero: iPhone Control Center Now Playing Widget ---
    art_size = 240
    art_x, art_y = 384, 102
    art_img = _fit_zoomed_out(src, art_size, art_size)
    art_mask = Image.new("L", (art_size, art_size), 0)
    ImageDraw.Draw(art_mask).rounded_rectangle([0, 0, art_size, art_size], radius=30, fill=255)
    canvas.paste(art_img, (art_x, art_y), art_mask)
    draw.rounded_rectangle([art_x, art_y, art_x + art_size, art_y + art_size], radius=30, outline=(255, 255, 255, 85), width=2)

    # Top-right AirPlay / Audio Waves Icon inside Now Playing Widget
    ap_cx, ap_cy = 980, 126
    draw.ellipse([ap_cx - 28, ap_cy - 28, ap_cx + 28, ap_cy + 28], fill=(10, 132, 255, 55))
    for r_ap in (10, 18):
        draw.arc([ap_cx - r_ap, ap_cy - r_ap, ap_cx + r_ap, ap_cy + r_ap], 200, 340, fill=(10, 132, 255, 255), width=3)
    draw.polygon([(ap_cx, ap_cy + 4), (ap_cx - 10, ap_cy + 16), (ap_cx + 10, ap_cy + 16)], fill=(10, 132, 255, 255))

    # Title & Channel right of Album Art
    tx = 652
    font_title = _load_smart_font(34, clean_title, bold=True)
    font_sub = _load_smart_font(24, clean_chan, bold=False)
    font_time = _load_smart_font(22, "00:00", bold=False)

    line1 = clean_title[:20]
    line2 = clean_title[20:40] + ("..." if len(clean_title) > 40 else "")
    draw.text((tx, 168), line1, fill=(255, 255, 255, 255), font=font_title)
    if line2:
        draw.text((tx, 216), line2, fill=(240, 242, 248, 240), font=font_title)
        sub_y = 274
    else:
        sub_y = 224

    sub_text = f"{clean_chan[:22]} • {views}" if views and views != "N/A" else clean_chan[:28]
    draw.text((tx, sub_y), sub_text, fill=(205, 210, 222, 215), font=font_sub)

    # iPhone Control Center Progress Bar
    clamped = min(1.0, max(0.0, ratio))
    bar_x0, bar_x1, bar_y = 388, 994, 424
    knob_x = int(bar_x0 + (bar_x1 - bar_x0) * clamped)

    draw.rounded_rectangle([bar_x0, bar_y - 6, bar_x1, bar_y + 6], radius=6, fill=(255, 255, 255, 58))
    if knob_x > bar_x0 + 4:
        draw.rounded_rectangle([bar_x0, bar_y - 6, knob_x, bar_y + 6], radius=6, fill=(255, 255, 255, 240))
    draw.ellipse([knob_x - 11, bar_y - 11, knob_x + 11, bar_y + 11], fill=(255, 255, 255, 255))

    draw.text((bar_x0, bar_y + 20), _fmt_sec(elapsed_sec), fill=(215, 220, 232, 215), font=font_time)
    dur_lbl = (duration_str or "0:00")[:8]
    draw.text((bar_x1 - 66, bar_y + 20), dur_lbl, fill=(215, 220, 232, 215), font=font_time)

    # Classic iOS Control Center Media Buttons (Prev | Pause | Next)
    ctrl_cx, ctrl_cy = (bar_x0 + bar_x1) // 2, 554
    # Center Pause
    draw.rounded_rectangle([ctrl_cx - 18, ctrl_cy - 28, ctrl_cx - 5, ctrl_cy + 28], radius=4, fill=(255, 255, 255, 245))
    draw.rounded_rectangle([ctrl_cx + 5, ctrl_cy - 28, ctrl_cx + 18, ctrl_cy + 28], radius=4, fill=(255, 255, 255, 245))
    # Left Rewind (<<)
    draw.polygon([(ctrl_cx - 135, ctrl_cy), (ctrl_cx - 102, ctrl_cy - 20), (ctrl_cx - 102, ctrl_cy + 20)], fill=(255, 255, 255, 220))
    draw.polygon([(ctrl_cx - 105, ctrl_cy), (ctrl_cx - 72, ctrl_cy - 20), (ctrl_cx - 72, ctrl_cy + 20)], fill=(255, 255, 255, 220))
    # Right Forward (>>)
    draw.polygon([(ctrl_cx + 135, ctrl_cy), (ctrl_cx + 102, ctrl_cy - 20), (ctrl_cx + 102, ctrl_cy + 20)], fill=(255, 255, 255, 220))
    draw.polygon([(ctrl_cx + 105, ctrl_cy), (ctrl_cx + 72, ctrl_cy - 20), (ctrl_cx + 72, ctrl_cy + 20)], fill=(255, 255, 255, 220))

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="JPEG", quality=92)
    return out.getvalue()


async def build_player_banner(bot: Bot, track: Track, state: GroupState) -> bytes:
    thumb_bytes = None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.get(track.thumbnail_url) as r:
                if r.status == 200:
                    thumb_bytes = await r.read()
    except Exception:
        pass
    pfp_bytes = await get_user_pfp_bytes(bot, track.requested_by_id)
    elapsed = _elapsed_seconds(state)
    ratio = _progress_ratio(state)
    return await asyncio.to_thread(
        _render_player_banner,
        thumb_bytes,
        pfp_bytes,
        track.title,
        track.requested_by_name,
        elapsed,
        track.duration,
        track.channel,
        track.views,
        ratio,
    )


def player_keyboard(state: GroupState) -> InlineKeyboardMarkup:
    play_btn = _make_btn("▷", callback_data="vc:resume", style="success")
    pause_btn = (
        _make_btn("▷", callback_data="vc:resume", style="success")
        if state.is_paused
        else _make_btn("II", callback_data="vc:pause", style="primary")
    )
    loop_label = f"🔁 LOOP: {'ON' if state.loop_current else 'OFF'}"
    autoplay_label = f"✨ AUTOPLAY: {'ON' if state.autoplay else 'OFF'}"
    autoplay_style = "success" if state.autoplay else "danger"
    add_group_url = f"https://t.me/{bot_username}?startgroup=true" if bot_username else "https://t.me"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                play_btn,
                pause_btn,
                _make_btn(">>I", callback_data="vc:skip", style="primary"),
                _make_btn("□", callback_data="vc:stop", style="danger"),
            ],
            [
                _make_btn(_progress_bar_button_text(state), callback_data="vc:progress"),
            ],
            [
                _make_btn(
                    loop_label,
                    callback_data="vc:loop",
                    style="success" if state.loop_current else "primary",
                ),
                _make_btn(
                    "🔂 REPLAY",
                    callback_data="vc:replay",
                    style="primary",
                ),
                _make_btn(
                    autoplay_label,
                    callback_data="vc:autoplay",
                    style=autoplay_style,
                ),
            ],
            [
                _make_btn("➕ ADD TO YOUR GROUP +", url=add_group_url, style="success"),
            ],
        ]
    )


def queue_added_keyboard(state: GroupState) -> InlineKeyboardMarkup:
    pause_btn = (
        _make_btn("▷", callback_data="vc:resume", style="success")
        if state.is_paused
        else _make_btn("II", callback_data="vc:pause", style="primary")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _make_btn("▷", callback_data="vc:resume", style="success"),
                pause_btn,
                _make_btn(">>I", callback_data="vc:skip", style="primary"),
                _make_btn("□", callback_data="vc:stop", style="danger"),
            ]
        ]
    )


def dm_track_keyboard(youtube_url: str) -> InlineKeyboardMarkup:
    support_target = SUPPORT_URL if SUPPORT_URL else (f"https://t.me/{bot_username}" if bot_username else "https://t.me")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _make_btn("🎬 YOUTUBE ↗", url=youtube_url, style="primary"),
                _make_btn("💬 SUPPORT ↗", url=support_target, style="success"),
            ]
        ]
    )


def format_queue_added_text(track: Track, position: int) -> str:
    deep_link = f"https://t.me/{bot_username}?start=track_{track.vidid}"
    safe_title = html.escape(track.title)
    safe_dur = html.escape(track.duration or "Unknown")
    safe_requester = html.escape(track.requested_by_name)
    return (
        f"↪ <b>ADDED TO QUEUE AT #{position}</b> 🎶\n\n"
        f"✨ <b>TITLE :</b> <a href=\"{deep_link}\">{safe_title}</a>\n"
        f"⏱ <b>DURATION :</b> {safe_dur} MINUTES\n"
        f"🥀 <b>REQUESTED BY :</b> {safe_requester}"
    )


def _now_playing_caption(track: Track) -> str:
    deep_link = f"https://t.me/{bot_username}?start=track_{track.vidid}"
    safe_title = html.escape(track.title)
    safe_requester = html.escape(track.requested_by_name)
    safe_dur = html.escape(track.duration or "Unknown")
    return (
        f"<blockquote>🎶 <b>STARTED STREAMING</b> ✨</blockquote>\n"
        f"<blockquote>✨ <b>TITLE :</b> <a href=\"{deep_link}\">{safe_title}</a>\n"
        f"⏱ <b>DURATION :</b> {safe_dur} MINUTES\n"
        f"🥀 <b>REQUESTED BY :</b> {safe_requester}</blockquote>"
    )


async def _refresh_player_markup(bot: Bot, state: GroupState) -> None:
    if not state.card_msg_id or not state.current:
        return
    try:
        await bot.edit_message_reply_markup(
            chat_id=state.chat_id,
            message_id=state.card_msg_id,
            reply_markup=player_keyboard(state),
        )
    except Exception:
        pass


async def _sync_banner_and_progress(bot: Bot, state: GroupState) -> None:
    if not state.card_msg_id or not state.current:
        return
    try:
        img_bytes = await build_player_banner(bot, state.current, state)
        media = InputMediaPhoto(
            media=BufferedInputFile(img_bytes, filename=f"{state.current.vidid}.jpg"),
            caption=_now_playing_caption(state.current),
            parse_mode="HTML",
        )
        await bot.edit_message_media(
            chat_id=state.chat_id,
            message_id=state.card_msg_id,
            media=media,
            reply_markup=player_keyboard(state),
        )
    except Exception:
        await _refresh_player_markup(bot, state)


async def _progress_loop(bot: Bot, chat_id: int, token: int) -> None:
    try:
        while True:
            await asyncio.sleep(15)
            state = get_state(chat_id)
            if state.play_token != token or state.current is None or state.card_msg_id is None:
                return
            if not state.is_paused:
                await _sync_banner_and_progress(bot, state)
    except asyncio.CancelledError:
        return


def start_progress_updater(bot: Bot, state: GroupState) -> None:
    stop_progress_updater(state)
    state.progress_task = asyncio.create_task(_progress_loop(bot, state.chat_id, state.play_token))


async def send_now_playing_card(bot: Bot, chat_id: int, track: Track, state: GroupState) -> None:
    img_bytes = await build_player_banner(bot, track, state)
    sent = await bot.send_photo(
        chat_id=chat_id,
        photo=BufferedInputFile(img_bytes, filename=f"{track.vidid}.jpg"),
        caption=_now_playing_caption(track),
        reply_markup=player_keyboard(state),
        parse_mode="HTML",
    )
    state.card_msg_id = sent.message_id
    start_progress_updater(bot, state)


async def send_dm_track_info(bot: Bot, chat_id: int, vidid: str) -> None:
    info = await fetch_track_details_for_dm(vidid)
    safe_title = html.escape(info.get("title") or "YouTube Track")
    safe_dur = html.escape(info.get("duration") or "Unknown")
    safe_views = html.escape(info.get("views") or "N/A")
    safe_pub = html.escape(info.get("published") or "N/A")
    safe_chan = html.escape(info.get("channel") or "YouTube")
    safe_bot = html.escape(bot_title or bot_username or "MUSIC BOT")
    yt_url = info.get("youtube_url") or f"https://www.youtube.com/watch?v={vidid}"
    thumb_url = info.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"

    caption = (
        f"🎧 <b>TRACK INFORMATION</b> 🎧\n\n"
        f"📌 <b>TITLE :</b> {safe_title}\n"
        f"⏳ <b>DURATION :</b> {safe_dur} MINUTES\n"
        f"👀 <b>VIEWS :</b> {safe_views}\n"
        f"🕒 <b>PUBLISHED ON :</b> {safe_pub}\n"
        f"📎 <b>CHANNEL :</b> {safe_chan}\n\n"
        f"🥀 <b>SEARCH POWERED BY {safe_bot}</b>"
    )
    kb = dm_track_keyboard(yt_url)
    try:
        await bot.send_photo(
            chat_id=chat_id,
            photo=thumb_url,
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        await bot.send_message(
            chat_id=chat_id,
            text=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )


async def ensure_assistant_in_group(bot: Bot, chat_id: int) -> bool:
    try:
        await assistant.get_chat(chat_id)
        return True
    except Exception:
        pass
    try:
        invite_link = await bot.export_chat_invite_link(chat_id)
        await assistant.join_chat(invite_link)
        return True
    except UserAlreadyParticipant:
        return True
    except Exception as exc:
        logger.warning("⚠️ Assistant join failed in %s: %s", chat_id, exc)
        return False


def _build_media_stream(file_path: str, is_video: bool) -> MediaStream:
    if is_video and VideoQuality is not None:
        vq = getattr(VideoQuality, "HD_720p", None) or getattr(VideoQuality, "MEDIUM", None)
        if vq is not None:
            return MediaStream(
                file_path,
                audio_parameters=BEST_AUDIO_QUALITY,
                video_parameters=vq,
            )
    return MediaStream(
        file_path,
        audio_parameters=BEST_AUDIO_QUALITY,
        video_flags=MediaStream.Flags.IGNORE,
    )


async def _stop_and_leave_vc_locked(state: GroupState, reason: str = "⏹️ Queue khatam ho gaya.") -> str:
    state.play_token += 1
    stop_progress_updater(state)
    cancel_autoplay_prep(state, delete_file=True)
    if state.current:
        push_history(state, state.current)
        cleanup_track_file(state.chat_id, state.current)
        state.current = None
    for q_track in state.queue:
        cleanup_track_file(state.chat_id, q_track)
    state.queue.clear()
    state.is_paused = False
    state.loop_current = False
    state.autoplay = False
    state.autoplay_started_at = 0.0
    state.paused_elapsed = 0.0
    state.started_at = 0.0
    state.card_msg_id = None
    enforce_chat_file_budget(state)
    try:
        await call_py.leave_call(state.chat_id)
    except Exception:
        pass
    return reason


async def start_track_in_vc(bot: Bot, chat_id: int, track: Track, keep_card: bool = False) -> bool:
    state = get_state(chat_id)
    file_path = await ensure_track_downloaded(chat_id, track)
    if not file_path or not Path(file_path).exists():
        return False

    state.play_token += 1

    for attempt in range(2):
        try:
            logger.info("🎶 Playing in %s (attempt %d): %s", chat_id, attempt + 1, file_path)
            await call_py.play(
                int(chat_id),
                _build_media_stream(file_path, track.is_video),
            )
            state.current = track
            _remember_played_song(state, track)
            state.is_paused = False
            state.paused_elapsed = 0.0
            state.started_at = time.monotonic()
            enforce_chat_file_budget(state)

            if state.queue:
                schedule_prefetch_for_chat(chat_id)
            elif state.autoplay:
                schedule_autoplay_if_needed(chat_id, track)

            if not keep_card:
                await send_now_playing_card(bot, chat_id, track, state)
            else:
                start_progress_updater(bot, state)
                await _sync_banner_and_progress(bot, state)
            return True
        except Exception as exc:
            logger.warning("⚠️ call_py.play attempt %d failed in %s: %r", attempt + 1, chat_id, exc)
            if attempt == 0:
                await asyncio.sleep(1.5)

    stop_progress_updater(state)
    cleanup_track_file(chat_id, track)
    enforce_chat_file_budget(state)
    return False


async def replay_current_track(bot: Bot, chat_id: int) -> bool:
    state = get_state(chat_id)
    async with state.lock:
        if not state.current:
            return False
        track = state.current
        file_path = await ensure_track_downloaded(chat_id, track)
        if not file_path or not Path(file_path).exists():
            return False
        state.play_token += 1
        try:
            await call_py.play(
                int(chat_id),
                _build_media_stream(file_path, track.is_video),
            )
            state.is_paused = False
            state.paused_elapsed = 0.0
            state.started_at = time.monotonic()
            enforce_chat_file_budget(state)
            start_progress_updater(bot, state)
            await _sync_banner_and_progress(bot, state)
            return True
        except Exception as exc:
            logger.warning("⚠️ Replay failed in %s: %r", chat_id, exc)
            return False


async def handle_play_command(message: Message, is_video: bool = False, force: bool = False) -> None:
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("😕 Song not found")
        return

    try:
        await message.delete()
    except Exception:
        pass

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("😕 Song not found")
        return

    query = parts[1].strip()
    loader_msg = await message.answer("🎵")

    async def _fail_not_found() -> None:
        try:
            await loader_msg.edit_text("😕 Song not found")
        except Exception:
            await message.answer("😕 Song not found")

    ok = await ensure_assistant_in_group(message.bot, message.chat.id)
    if not ok:
        await _fail_not_found()
        return

    state = get_state(message.chat.id)
    if state.current is not None and not force:
        track = await search_track_meta(
            query,
            user_id=message.from_user.id,
            user_name=message.from_user.first_name or "User",
            is_video=is_video,
            is_autoplay=False,
        )
        if not track:
            await _fail_not_found()
            return
        async with state.lock:
            if state.autoplay:
                state.autoplay_started_at = time.monotonic()
            cancel_autoplay_prep(state, delete_file=True)
            state.queue.append(track)
            position = len(state.queue) + 1
            schedule_prefetch_for_chat(message.chat.id)
        try:
            await loader_msg.edit_text(
                format_queue_added_text(track, position),
                reply_markup=queue_added_keyboard(state),
                parse_mode="HTML",
            )
        except Exception:
            await message.answer(
                format_queue_added_text(track, position),
                reply_markup=queue_added_keyboard(state),
                parse_mode="HTML",
            )
        return

    track, file_path = await search_and_download_race(
        query=query,
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        user_name=message.from_user.first_name or "User",
        is_video=is_video,
    )
    if not track or not file_path:
        await _fail_not_found()
        return

    async with state.lock:
        if state.current is None:
            state.autoplay = False
            state.autoplay_started_at = 0.0
        elif state.autoplay:
            state.autoplay_started_at = time.monotonic()

        if force and state.current is not None:
            stop_progress_updater(state)
            cancel_autoplay_prep(state, delete_file=False)
            old = state.current
            push_history(state, old)
            cleanup_track_file(message.chat.id, old)
            state.current = None
            state.card_msg_id = None

        played = await start_track_in_vc(message.bot, message.chat.id, track)
        if played:
            try:
                await loader_msg.delete()
            except Exception:
                pass
        else:
            await _fail_not_found()


async def play_next_in_group(bot: Bot, chat_id: int) -> str:
    state = get_state(chat_id)
    async with state.lock:
        if state.current is not None and state.started_at > 0 and (time.monotonic() - state.started_at) < 3.0:
            return "🎶 Playing"

        stop_progress_updater(state)
        old = state.current
        if old:
            if state.loop_current:
                ok = await start_track_in_vc(bot, chat_id, old, keep_card=True)
                return "🔁 Looping current track." if ok else "😕 Song not found"
            push_history(state, old)
            state.current = None
            state.card_msg_id = None

        if state.queue:
            cancel_autoplay_prep(state, delete_file=True)
            next_track = state.queue.pop(0)
            ok = await start_track_in_vc(bot, chat_id, next_track)
            if old:
                cleanup_track_file(chat_id, old)
            schedule_prefetch_for_chat(chat_id)
            return f"🎶 {next_track.title}" if ok else "😕 Song not found"

        if not state.autoplay:
            cancel_autoplay_prep(state, delete_file=True)
            if old:
                cleanup_track_file(chat_id, old)
            return await _stop_and_leave_vc_locked(state, "⏹️ Queue khatam, VC se leave kar diya.")

        if state.autoplay_started_at <= 0:
            state.autoplay_started_at = time.monotonic()
        if (time.monotonic() - state.autoplay_started_at) >= AUTOPLAY_MAX_DURATION_SEC:
            if old:
                cleanup_track_file(chat_id, old)
            return await _stop_and_leave_vc_locked(
                state, "⏹️ 20 minute tak koi naya command nahi aaya, streaming band kar di."
            )

        if state.autoplay_task and not state.autoplay_task.done():
            try:
                await state.autoplay_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
        state.autoplay_task = None

        auto_track = state.autoplay_track
        state.autoplay_track = None
        if not auto_track and old:
            auto_track = await search_next_autoplay_track(state, old)

        if auto_track:
            auto_track.is_autoplay = True
            ok = await start_track_in_vc(bot, chat_id, auto_track)
            if old:
                cleanup_track_file(chat_id, old)
            return f"✨ {auto_track.title}" if ok else "😕 Song not found"

        if old:
            cleanup_track_file(chat_id, old)
        return await _stop_and_leave_vc_locked(state, "⏹️ Queue khatam, VC se leave kar diya.")


async def play_previous_in_group(bot: Bot, chat_id: int) -> str:
    state = get_state(chat_id)
    async with state.lock:
        if not state.history:
            return "📭 No previous track."
        stop_progress_updater(state)
        cancel_autoplay_prep(state, delete_file=True)
        prev_track = state.history.pop()
        if state.current:
            old = state.current
            state.queue.insert(0, old)
            state.current = None
            state.card_msg_id = None

        ok = await start_track_in_vc(bot, chat_id, prev_track)
        enforce_chat_file_budget(state)
        return f"⏮️ {prev_track.title}" if ok else "😕 Song not found"


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    args = (command.args or "").strip()
    if message.chat.type == "private" and args.startswith("track_"):
        vidid = args.replace("track_", "", 1).strip()
        await send_dm_track_info(message.bot, message.chat.id, vidid)
        return

    await message.answer(
        "🎶 <b>Music Bot Ready!</b>\n"
        "➕ Group mein add karke Admin banao aur <code>/play &lt;song name ya link&gt;</code> bhejo.",
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "🎧 <b>Available Commands:</b>\n"
        "▶️ /play &lt;song or YouTube link&gt; - Play audio or queue\n"
        "🎬 /vplay &lt;song or YouTube link&gt; - Play video in VC or queue\n"
        "⚡ /playforce &lt;song or YouTube link&gt; - Force play audio immediately\n"
        "🎥 /vplayforce &lt;song or YouTube link&gt; - Force play video immediately\n"
        "⏸️ /pause - Pause playback\n"
        "▶️ /resume - Resume playback\n"
        "⏭️ /skip - Skip to next track\n"
        "⏮️ /prev - Play previous track (last 5 history)\n"
        "⏹️ /stop or /end - Stop & leave VC\n"
        "📜 /queue - Show current queue\n"
        "🎶 /np - Now playing track\n"
        "🧹 /clear - Clear queue\n"
        "🔀 /shuffle - Shuffle queue\n"
        "🔁 /loop - Toggle loop for current track",
        parse_mode="HTML",
    )


@router.message(Command("play"))
async def cmd_play(message: Message):
    await handle_play_command(message, is_video=False, force=False)


@router.message(Command("vplay"))
async def cmd_vplay(message: Message):
    await handle_play_command(message, is_video=True, force=False)


@router.message(Command("playforce"))
async def cmd_playforce(message: Message):
    await handle_play_command(message, is_video=False, force=True)


@router.message(Command("vplayforce"))
async def cmd_vplayforce(message: Message):
    await handle_play_command(message, is_video=True, force=True)


@router.message(Command("pause"))
async def cmd_pause(message: Message):
    state = get_state(message.chat.id)
    try:
        await vc_pause(message.chat.id)
        if not state.is_paused and state.started_at > 0:
            state.paused_elapsed += max(0.0, time.monotonic() - state.started_at)
        state.is_paused = True
        await _refresh_player_markup(message.bot, state)
        await message.answer("⏸️ Playback paused.")
    except Exception as exc:
        await message.answer(f"⚠️ Pause error: {exc}")


@router.message(Command("resume"))
async def cmd_resume(message: Message):
    state = get_state(message.chat.id)
    try:
        await vc_resume(message.chat.id)
        state.is_paused = False
        state.started_at = time.monotonic()
        await _refresh_player_markup(message.bot, state)
        await message.answer("▶️ Playback resumed.")
    except Exception as exc:
        await message.answer(f"⚠️ Resume error: {exc}")


@router.message(Command("skip"))
async def cmd_skip(message: Message):
    msg = await play_next_in_group(message.bot, message.chat.id)
    await message.answer(msg)


@router.message(Command("prev"))
async def cmd_prev(message: Message):
    msg = await play_previous_in_group(message.bot, message.chat.id)
    await message.answer(msg)


@router.message(Command("stop", "end"))
async def cmd_stop(message: Message):
    state = get_state(message.chat.id)
    async with state.lock:
        msg = await _stop_and_leave_vc_locked(state, "⏹️ Playback stopped & queue cleared.")
    await message.answer(msg)


@router.message(Command("queue"))
async def cmd_queue(message: Message):
    state = get_state(message.chat.id)
    lines = ["📜 <b>GROUP QUEUE</b>\n"]
    if state.current:
        lines.append(f"🎶 <b>Now:</b> {html.escape(state.current.title)} ({html.escape(state.current.duration)})")
    else:
        lines.append("🎶 <b>Now:</b> Nothing playing")

    if not state.queue:
        lines.append("\n📭 Queue khali hai.")
    else:
        lines.append("")
        for i, t in enumerate(state.queue[:15], 1):
            ready = " ✅" if t.file_path else " ⏳"
            lines.append(f"{i}. {html.escape(t.title)} ({html.escape(t.duration)}){ready}")

    if state.autoplay and state.autoplay_track:
        a_ready = " ✅" if state.autoplay_track.file_path else " ⏳"
        lines.append(
            f"\n✨ <b>Autoplay Next:</b> {html.escape(state.autoplay_track.title)} "
            f"({html.escape(state.autoplay_track.duration)}){a_ready}"
        )
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("np"))
async def cmd_np(message: Message):
    state = get_state(message.chat.id)
    if not state.current:
        await message.answer("🎶 Abhi kuch nahi baj raha.")
        return
    await send_now_playing_card(message.bot, message.chat.id, state.current, state)


@router.message(Command("clear"))
async def cmd_clear(message: Message):
    state = get_state(message.chat.id)
    count = len(state.queue)
    for q_track in state.queue:
        cleanup_track_file(message.chat.id, q_track)
    state.queue.clear()
    enforce_chat_file_budget(state)
    await message.answer(f"🧹 Queue cleared ({count} tracks removed).")


@router.message(Command("shuffle"))
async def cmd_shuffle(message: Message):
    state = get_state(message.chat.id)
    if len(state.queue) < 2:
        await message.answer("🔀 Shuffle ke liye queue mein kam se kam 2 gaane hone chahiye.")
        return
    random.shuffle(state.queue)
    schedule_prefetch_for_chat(message.chat.id)
    await message.answer("🔀 Queue shuffled!")


@router.message(Command("loop"))
async def cmd_loop(message: Message):
    state = get_state(message.chat.id)
    state.loop_current = not state.loop_current
    await _refresh_player_markup(message.bot, state)
    await message.answer(f"🔁 Loop mode: {'ON ✅' if state.loop_current else 'OFF ❌'}")


@router.callback_query(F.data.startswith("vc:"))
async def cb_vc_controls(callback: CallbackQuery):
    action = callback.data.split(":", 1)[1]
    chat_id = callback.message.chat.id
    state = get_state(chat_id)

    if action == "pause":
        try:
            await vc_pause(chat_id)
            if not state.is_paused and state.started_at > 0:
                state.paused_elapsed += max(0.0, time.monotonic() - state.started_at)
            state.is_paused = True
            await _refresh_player_markup(callback.bot, state)
            await callback.answer("⏸️ Paused")
        except Exception as exc:
            await callback.answer(f"⚠️ Error: {exc}", show_alert=True)

    elif action == "resume":
        try:
            await vc_resume(chat_id)
            state.is_paused = False
            state.started_at = time.monotonic()
            await _refresh_player_markup(callback.bot, state)
            await callback.answer("▶️ Resumed")
        except Exception as exc:
            await callback.answer(f"⚠️ Error: {exc}", show_alert=True)

    elif action == "progress":
        await callback.answer(_progress_bar_button_text(state), show_alert=False)

    elif action == "loop":
        state.loop_current = not state.loop_current
        await _refresh_player_markup(callback.bot, state)
        await callback.answer(f"🔁 Loop: {'ON' if state.loop_current else 'OFF'}", show_alert=True)

    elif action == "autoplay":
        async with state.lock:
            state.autoplay = not state.autoplay
            if state.autoplay:
                state.autoplay_started_at = time.monotonic()
                if state.current:
                    schedule_autoplay_if_needed(chat_id, state.current)
                status_txt = "ON"
            else:
                state.autoplay_started_at = 0.0
                cancel_autoplay_prep(state, delete_file=True)
                status_txt = "OFF"
            enforce_chat_file_budget(state)
            await _refresh_player_markup(callback.bot, state)
        await callback.answer(f"✨ Autoplay: {status_txt}", show_alert=True)

    elif action == "replay":
        await callback.answer("🔂 Replaying...")
        ok = await replay_current_track(callback.bot, chat_id)
        if not ok:
            await callback.message.answer("😕 Song not found")

    elif action == "skip":
        await callback.answer("⏭️ Skipping...")
        msg = await play_next_in_group(callback.bot, chat_id)
        if "Queue khatam" in msg or "20 minute" in msg or "Song not found" in msg:
            await callback.message.answer(msg)

    elif action == "stop":
        async with state.lock:
            msg = await _stop_and_leave_vc_locked(state, "⏹️ Playback stopped & left voice chat.")
        await callback.answer("⏹️ Stopped")
        await callback.message.answer(msg)


async def main():
    global assistant, call_py, bot_instance, bot_username, bot_title

    assistant = PyroClient(
        name="music_assistant",
        api_id=API_ID,
        api_hash=API_HASH,
        session_string=ASSISTANT_SESSION_STRING,
        in_memory=True,
    )
    call_py = PyTgCalls(assistant)

    @call_py.on_update(tg_filters.stream_end())
    async def on_stream_end(_, update):
        chat_id = getattr(update, "chat_id", None)
        if chat_id is not None and bot_instance is not None:
            logger.info("🎶 Stream ended in %s -> Next/Autoplay", chat_id)
            await play_next_in_group(bot_instance, chat_id)

    logger.info("🎧 Starting Assistant Voice Client...")
    await call_py.start()
    me_asst = await assistant.get_me()
    logger.info("✅ Assistant Connected: %s (ID: %s)", me_asst.first_name, me_asst.id)

    bot_instance = Bot(token=BOT_TOKEN)
    me_bot = await bot_instance.get_me()
    bot_username = me_bot.username or ""
    bot_title = me_bot.first_name or "MUSIC BOT"

    await bot_instance.set_my_commands(
        [
            BotCommand(command="play", description="Play audio or add to queue"),
            BotCommand(command="vplay", description="Play video in VC or add to queue"),
            BotCommand(command="playforce", description="Force play audio immediately"),
            BotCommand(command="vplayforce", description="Force play video immediately"),
            BotCommand(command="pause", description="Pause current track"),
            BotCommand(command="resume", description="Resume playback"),
            BotCommand(command="skip", description="Skip to next track"),
            BotCommand(command="prev", description="Play previous track (last 5 history)"),
            BotCommand(command="stop", description="Stop playback & leave voice chat"),
            BotCommand(command="end", description="End voice chat playback"),
            BotCommand(command="queue", description="Show current group queue"),
            BotCommand(command="np", description="Show currently playing track"),
            BotCommand(command="clear", description="Clear all queued tracks"),
            BotCommand(command="shuffle", description="Shuffle queued tracks"),
            BotCommand(command="loop", description="Toggle loop for current track"),
            BotCommand(command="help", description="Show all commands"),
        ]
    )

    dp = Dispatcher()
    dp.include_router(router)
    await bot_instance.delete_webhook(drop_pending_updates=True)

    logger.info("🚀 Bot @%s polling started...", bot_username)
    try:
        await dp.start_polling(bot_instance)
    finally:
        await assistant.stop()
        await bot_instance.session.close()


if __name__ == "__main__":
    asyncio.run(main())
