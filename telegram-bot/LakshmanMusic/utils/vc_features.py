"""
Pure, unit-testable utilities for advanced Telegram Bot Voice Chat features:
1. Live VC Audio FX (Slowed + Reverb, Bass Boost, Nightcore, 8D Surround, Normal)
2. Sleep Timer (duration-based & song-count-based)
3. Vote-Skip System (dynamic listener threshold & duplicate-vote protection)
4. Group Music Stats & Weekly Recap Card Formatters

Kept completely free of Pyrogram/Motor imports so all logic is verified by `unittest`.
"""

from __future__ import annotations

import hashlib
import html
import math
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# 1. Live VC Audio FX Registry & FFmpeg Filter Builder
# ---------------------------------------------------------------------------

AUDIO_FX_ORDER = ("normal", "slowed", "bass", "nightcore", "8d")

AUDIO_FX_MODES: Dict[str, Dict[str, Any]] = {
    "normal": {
        "key": "normal",
        "label": "Normal",
        "badge": "1.0x Original",
        "emoji": "🎵",
        "speed_factor": 1.0,
        "ffmpeg_filter": None,
    },
    "slowed": {
        "key": "slowed",
        "label": "Slowed + Reverb",
        "badge": "0.84x + Reverb",
        "emoji": "🌊",
        "speed_factor": 0.84,
        "ffmpeg_filter": (
            "aresample=48000,asetrate=48000*0.84,aresample=48000,volume=-1.5dB,"
            "aecho=0.8:0.88:55|85:0.28|0.18,alimiter=limit=0.89:attack=5:release=50:level=disabled"
        ),
    },
    "bass": {
        "key": "bass",
        "label": "Bass Boost",
        "badge": "+6dB Clean Bass",
        "emoji": "🔊",
        "speed_factor": 1.0,
        "ffmpeg_filter": (
            "aresample=48000,volume=-4.0dB,bass=g=6.0:f=105:w=0.6,"
            "dynaudnorm=f=150:g=11:p=0.85,alimiter=limit=0.88:attack=5:release=50:level=disabled"
        ),
    },
    "nightcore": {
        "key": "nightcore",
        "label": "Nightcore",
        "badge": "1.22x Pitch+",
        "emoji": "⚡",
        "speed_factor": 1.22,
        "ffmpeg_filter": (
            "aresample=48000,asetrate=48000*1.22,aresample=48000,"
            "volume=-2.0dB,bass=g=2.0:f=120,alimiter=limit=0.89:attack=5:release=50:level=disabled"
        ),
    },
    "8d": {
        "key": "8d",
        "label": "8D Surround",
        "badge": "360° Spatial Pan",
        "emoji": "🎧",
        "speed_factor": 1.0,
        "ffmpeg_filter": (
            "aresample=48000,volume=-2.0dB,"
            "apulsator=hz=0.14:width=1:offset_l=0:offset_r=0.5,"
            "aecho=0.8:0.88:40:0.22,alimiter=limit=0.89:attack=5:release=50:level=disabled"
        ),
    },
}

_FX_ALIASES: Dict[str, str] = {
    "normal": "normal",
    "reset": "normal",
    "off": "normal",
    "clean": "normal",
    "default": "normal",
    "original": "normal",
    "slowed": "slowed",
    "slow": "slowed",
    "reverb": "slowed",
    "slowed+reverb": "slowed",
    "lofi": "slowed",
    "bass": "bass",
    "bassboost": "bass",
    "bb": "bass",
    "nightcore": "nightcore",
    "nc": "nightcore",
    "8d": "8d",
    "8daudio": "8d",
    "surround": "8d",
    "spatial": "8d",
}


def normalize_fx_mode(raw: Any) -> Optional[str]:
    cleaned = re.sub(r"\s+", "", str(raw or "").strip().lower())
    return _FX_ALIASES.get(cleaned)


def build_fx_ffmpeg_filter(mode: str) -> Optional[str]:
    key = normalize_fx_mode(mode)
    if not key:
        return None
    return AUDIO_FX_MODES[key]["ffmpeg_filter"]


def get_fx_speed_factor(mode: str) -> float:
    key = normalize_fx_mode(mode) or "normal"
    return float(AUDIO_FX_MODES[key]["speed_factor"])


def build_fx_output_path(
    chatdir: str,
    source_path: str,
    fx_mode: str,
    vidid: str = "",
    video_mode: bool = False,
) -> str:
    """Build a safe local output file path for FFmpeg Audio FX processing."""
    key = normalize_fx_mode(fx_mode) or "normal"
    clean_vidid = re.sub(r"[^A-Za-z0-9_-]", "", str(vidid or "").strip())
    if clean_vidid and clean_vidid not in ("telegram", "soundcloud", "index_url"):
        stem = f"{clean_vidid}_{key}"
    else:
        digest = hashlib.sha1(f"{source_path}|{key}".encode("utf-8", "ignore")).hexdigest()[:14]
        stem = f"fx_{digest}_{key}"

    ext = ".mp4" if video_mode else ".m4a"
    return os.path.join(chatdir, f"{stem}{ext}")


def build_clean_stream_ffmpeg_params(existing_ffmpeg: Optional[str] = None) -> Optional[str]:
    """Return sanitized PyTgCalls ffmpeg_parameters (None unless seek/explicit flags are given)."""
    base = str(existing_ffmpeg or "").strip()
    return base or None


ANTI_CLIPPING_AUDIO_FILTER = (
    "aresample=48000,volume=-2.5dB,alimiter=limit=0.89:attack=5:release=50:level=disabled"
)
_VOLUMEDETECT_MAX_RE = re.compile(r"max_volume\s*:\s*(-?\d+(?:\.\d+)?)\s*dB", re.IGNORECASE)


def parse_volumedetect_max_db(stderr_text: str) -> Optional[float]:
    """Extract FFmpeg volumedetect `max_volume` in dBFS, or None if not found."""
    m = _VOLUMEDETECT_MAX_RE.search(str(stderr_text or ""))
    if not m:
        return None
    try:
        return float(m.group(1))
    except (TypeError, ValueError):
        return None


def needs_anti_clipping_headroom(
    max_volume_db: Optional[float],
    threshold_db: float = -0.3,
) -> bool:
    """Return True when a track peaks near/at 0 dBFS and risks inter-sample clipping in Opus VC."""
    if max_volume_db is None:
        return False
    return float(max_volume_db) >= float(threshold_db)


def build_http_reconnect_ffmpeg_params(
    source: str,
    existing_ffmpeg: Optional[str] = None,
) -> Optional[str]:
    """Add safe FFmpeg input reconnect flags for remote HTTP/HTTPS streams (never injects -af)."""
    base = build_clean_stream_ffmpeg_params(existing_ffmpeg)
    src = str(source or "").strip().lower()
    if not src.startswith(("http://", "https://")):
        return base
    if base and "-reconnect" in base:
        return base
    reconnect = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
    return f"{reconnect} {base}" if base else reconnect


# ---------------------------------------------------------------------------
# 2. Sleep Timer Parser & State Manager
# ---------------------------------------------------------------------------

MIN_SLEEP_SECONDS = 15
MAX_SLEEP_SECONDS = 12 * 3600  # 12 hours
MIN_SLEEP_SONGS = 1
MAX_SLEEP_SONGS = 50

_SONGS_RE = re.compile(r"^(\d+)\s*(?:songs?|tracks?|sngs?)$", re.IGNORECASE)
_TIME_TOKEN_RE = re.compile(r"(\d+)\s*([hms])", re.IGNORECASE)


def parse_sleep_spec(raw: Any) -> Optional[Tuple[str, int]]:
    """Parse `/sleep` argument into `("off", 0)`, `("songs", count)`, or `("time", seconds)`.

    Examples:
      - `"off"` / `"cancel"` / `"stop"` -> `("off", 0)`
      - `"5songs"` / `"3 songs"` / `"2 tracks"` -> `("songs", n)`
      - `"30m"` / `"1h"` / `"1h30m"` / `"90s"` -> `("time", sec)`
      - `"30"` (plain integer) -> `("time", 1800)` (30 minutes, natural music-player UX)
    """
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if text in ("off", "cancel", "stop", "clear", "disable", "none"):
        return ("off", 0)

    song_match = _SONGS_RE.match(text)
    if song_match:
        count = int(song_match.group(1))
        if count <= 0:
            return None
        clamped_songs = max(MIN_SLEEP_SONGS, min(MAX_SLEEP_SONGS, count))
        return ("songs", clamped_songs)

    if text.isdigit():
        mins = int(text)
        if mins <= 0:
            return None
        secs = max(MIN_SLEEP_SECONDS, min(MAX_SLEEP_SECONDS, mins * 60))
        return ("time", secs)

    compact = re.sub(r"\s+", "", text)
    pos = 0
    total_sec = 0
    for match in _TIME_TOKEN_RE.finditer(compact):
        if match.start() != pos:
            return None
        amt = int(match.group(1))
        unit = match.group(2).lower()
        if unit == "h":
            total_sec += amt * 3600
        elif unit == "m":
            total_sec += amt * 60
        else:
            total_sec += amt
        pos = match.end()

    if pos != len(compact) or total_sec <= 0:
        return None
    clamped_sec = max(MIN_SLEEP_SECONDS, min(MAX_SLEEP_SECONDS, total_sec))
    return ("time", clamped_sec)


class SleepTimerManager:
    """In-memory per-chat sleep timer coordinator supporting both time and song-count modes."""

    def __init__(self) -> None:
        self._entries: Dict[int, Dict[str, Any]] = {}

    def cancel(self, chat_id: int) -> bool:
        entry = self._entries.pop(int(chat_id), None)
        if not entry:
            return False
        task = entry.get("task")
        if task is not None:
            try:
                if not task.done():
                    task.cancel()
            except Exception:
                pass
        return True

    def set_time_timer(
        self,
        chat_id: int,
        seconds: int,
        *,
        set_by: str = "",
        notify_chat_id: Optional[int] = None,
        task: Any = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        cid = int(chat_id)
        self.cancel(cid)
        now_ts = time.monotonic() if now is None else float(now)
        safe_sec = max(MIN_SLEEP_SECONDS, min(MAX_SLEEP_SECONDS, int(seconds)))
        entry = {
            "mode": "time",
            "duration_sec": safe_sec,
            "ends_at": now_ts + safe_sec,
            "remaining_songs": None,
            "set_by": set_by,
            "notify_chat_id": int(notify_chat_id) if notify_chat_id is not None else cid,
            "task": task,
        }
        self._entries[cid] = entry
        return entry

    def attach_task(self, chat_id: int, task: Any) -> None:
        entry = self._entries.get(int(chat_id))
        if entry is not None:
            entry["task"] = task

    def set_song_timer(
        self,
        chat_id: int,
        songs: int,
        *,
        set_by: str = "",
        notify_chat_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        cid = int(chat_id)
        self.cancel(cid)
        safe_songs = max(MIN_SLEEP_SONGS, min(MAX_SLEEP_SONGS, int(songs)))
        entry = {
            "mode": "songs",
            "duration_sec": None,
            "ends_at": None,
            "remaining_songs": safe_songs,
            "initial_songs": safe_songs,
            "set_by": set_by,
            "notify_chat_id": int(notify_chat_id) if notify_chat_id is not None else cid,
            "task": None,
        }
        self._entries[cid] = entry
        return entry

    def get_status(self, chat_id: int, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        cid = int(chat_id)
        entry = self._entries.get(cid)
        if not entry:
            return None
        if entry["mode"] == "time":
            now_ts = time.monotonic() if now is None else float(now)
            rem = max(0, int(round(entry["ends_at"] - now_ts)))
            return {
                "mode": "time",
                "remaining_seconds": rem,
                "set_by": entry.get("set_by", ""),
                "notify_chat_id": entry.get("notify_chat_id", cid),
            }
        return {
            "mode": "songs",
            "remaining_songs": int(entry.get("remaining_songs") or 0),
            "set_by": entry.get("set_by", ""),
            "notify_chat_id": entry.get("notify_chat_id", cid),
        }

    def on_song_finished(self, chat_id: int) -> Tuple[bool, Optional[int], Optional[int]]:
        """Called when a track finishes playing in `chat_id`.

        Returns `(should_stop_vc, remaining_songs_after, notify_chat_id)`.
        """
        cid = int(chat_id)
        entry = self._entries.get(cid)
        if not entry or entry.get("mode") != "songs":
            return (False, None, None)

        remaining = int(entry.get("remaining_songs") or 0) - 1
        notify_id = int(entry.get("notify_chat_id", cid))
        if remaining <= 0:
            self._entries.pop(cid, None)
            return (True, 0, notify_id)
        entry["remaining_songs"] = remaining
        return (False, remaining, notify_id)


# Shared singleton used by `/sleep` plugin and `core/call.py`
sleep_timer_manager = SleepTimerManager()


# ---------------------------------------------------------------------------
# 3. Vote-Skip System
# ---------------------------------------------------------------------------

def compute_voteskip_threshold(human_listeners: Optional[int]) -> int:
    """Compute required skip votes: `max(2, min(5, ceil(human_listeners / 2)))`.

    Defaults to `3` if listener count is unavailable or zero.
    """
    if human_listeners is None:
        return 3
    try:
        count = int(human_listeners)
    except (TypeError, ValueError):
        return 3
    if count <= 0:
        return 3
    return max(2, min(5, math.ceil(count / 2)))


@dataclass
class VoteSkipResult:
    voted: int
    needed: int
    already_voted: bool
    passed: bool


class VoteSkipTracker:
    """Tracks unique member votes to skip the currently playing VC track per chat."""

    def __init__(self) -> None:
        self._state: Dict[int, Dict[str, Any]] = {}

    def reset(self, chat_id: int) -> None:
        self._state.pop(int(chat_id), None)

    def cast_vote(
        self,
        chat_id: int,
        track_key: str,
        user_id: int,
        human_listeners: Optional[int] = None,
    ) -> VoteSkipResult:
        cid = int(chat_id)
        uid = int(user_id)
        tkey = str(track_key or "").strip() or "current"
        needed = compute_voteskip_threshold(human_listeners)

        entry = self._state.get(cid)
        if not entry or entry.get("track_key") != tkey:
            entry = {"track_key": tkey, "voters": set()}
            self._state[cid] = entry

        voters: Set[int] = entry["voters"]
        if uid in voters:
            return VoteSkipResult(
                voted=len(voters),
                needed=needed,
                already_voted=True,
                passed=len(voters) >= needed,
            )

        voters.add(uid)
        voted_count = len(voters)
        passed = voted_count >= needed
        if passed:
            self._state.pop(cid, None)
        return VoteSkipResult(
            voted=voted_count,
            needed=needed,
            already_voted=False,
            passed=passed,
        )

    def get_vote_count(self, chat_id: int, track_key: str) -> int:
        entry = self._state.get(int(chat_id))
        if not entry or entry.get("track_key") != str(track_key or "").strip():
            return 0
        return len(entry.get("voters") or ())


def render_vote_progress(voted: int, needed: int) -> str:
    safe_needed = max(1, int(needed))
    filled = max(0, min(safe_needed, int(voted)))
    return ("▰" * filled) + ("▱" * (safe_needed - filled))


# Shared singleton used by `/voteskip` plugin and `core/call.py`
voteskip_tracker = VoteSkipTracker()


# ---------------------------------------------------------------------------
# 4. Group Music Stats & Weekly Recap Card Formatters
# ---------------------------------------------------------------------------

def _to_small_caps(text: str) -> str:
    """Lightweight standalone small-caps mapper (mirrors LakshmanMusic.utils.font.small_caps)."""
    table = str.maketrans(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
        "ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ",
    )
    return str(text).translate(table)


def format_listening_duration(total_seconds: int) -> str:
    sec = max(0, int(total_seconds or 0))
    hours, rem = divmod(sec, 3600)
    minutes, _ = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m"
    return f"{sec}s"


def format_top_songs_card(
    group_title: str,
    rows: List[Dict[str, Any]],
    period_label: str,
    total_plays: int,
) -> str:
    safe_group = html.escape((group_title or "This Group").strip()[:60])
    header = (
        f"🔥 <b>{_to_small_caps('top played songs')}</b> — <i>{safe_group}</i>\n"
        f"📅 <b>{_to_small_caps('period')} :</b> <code>{_to_small_caps(period_label)}</code>  |  "
        f"🎵 <b>{_to_small_caps('total plays')} :</b> <code>{int(total_plays)}</code>\n\n"
    )
    if not rows:
        return (
            header
            + f"» {_to_small_caps('no group listening data recorded for this period yet.')}\n"
            + f"» {_to_small_caps('play songs in vc using /play to build your group chart!')}"
        )

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for idx, item in enumerate(rows, start=1):
        prefix = medals[idx - 1] if idx <= 3 else f"<b>{idx}.</b>"
        title = html.escape(str(item.get("title") or "Unknown Track").strip()[:48])
        plays = int(item.get("plays") or 0)
        lines.append(f"{prefix} <b>{title}</b> — <code>{plays}</code> {_to_small_caps('plays')}")
    return header + "\n".join(lines)


def format_top_listeners_card(
    group_title: str,
    rows: List[Dict[str, Any]],
    period_label: str,
    total_plays: int,
) -> str:
    safe_group = html.escape((group_title or "This Group").strip()[:60])
    header = (
        f"👑 <b>{_to_small_caps('top music requesters')}</b> — <i>{safe_group}</i>\n"
        f"📅 <b>{_to_small_caps('period')} :</b> <code>{_to_small_caps(period_label)}</code>  |  "
        f"🎵 <b>{_to_small_caps('total requests')} :</b> <code>{int(total_plays)}</code>\n\n"
    )
    if not rows:
        return (
            header
            + f"» {_to_small_caps('no listener leaderboard data yet for this period.')}\n"
            + f"» {_to_small_caps('request songs in vc with /play to climb the board!')}"
        )

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for idx, item in enumerate(rows, start=1):
        prefix = medals[idx - 1] if idx <= 3 else f"<b>{idx}.</b>"
        raw_name = str(item.get("name") or "Listener").strip()[:36]
        is_anon = bool(item.get("is_anonymous")) or raw_name.lower() == "anonymous admin"
        uid = item.get("user_id")
        if is_anon or not uid:
            display = f"🛡 <b>{_to_small_caps('anonymous admin')}</b>"
        else:
            display = f'<a href="tg://user?id={int(uid)}">{html.escape(raw_name)}</a>'
        plays = int(item.get("plays") or 0)
        dur_str = format_listening_duration(int(item.get("duration_sec") or 0))
        lines.append(
            f"{prefix} {display} — <code>{plays}</code> {_to_small_caps('tracks')} ({dur_str})"
        )
    return header + "\n".join(lines)


def format_group_recap_card(
    group_title: str,
    recap: Dict[str, Any],
    period_label: str,
) -> str:
    safe_group = html.escape((group_title or "This Group").strip()[:60])
    total_plays = int(recap.get("total_plays") or 0)
    unique_songs = int(recap.get("unique_songs") or 0)
    unique_listeners = int(recap.get("unique_listeners") or 0)
    total_dur = format_listening_duration(int(recap.get("total_duration_sec") or 0))
    top_songs = recap.get("top_songs") or []
    top_listeners = recap.get("top_listeners") or []

    header = (
        f"✨ <b>{_to_small_caps('group music wrapped')}</b> — <i>{safe_group}</i>\n"
        f"📅 <b>{_to_small_caps('period')} :</b> <code>{_to_small_caps(period_label)}</code>\n\n"
    )
    if total_plays <= 0:
        return (
            header
            + f"» {_to_small_caps('your group has not played any tracked songs in this period yet.')}\n"
            + f"» {_to_small_caps('start a voice chat and play music to unlock your wrapped recap!')}"
        )

    summary = (
        f"📊 <b>{_to_small_caps('highlights')} :</b>\n"
        f"• {_to_small_caps('songs played')} : <code>{total_plays}</code>\n"
        f"• {_to_small_caps('unique tracks')} : <code>{unique_songs}</code>\n"
        f"• {_to_small_caps('active djs')} : <code>{unique_listeners}</code>\n"
        f"• {_to_small_caps('total vc airtime')} : <code>{total_dur}</code>\n"
    )

    songs_block = ""
    if top_songs:
        s_lines = [
            f"  {idx}. <b>{html.escape(str(s.get('title') or '')[:42])}</b> (<code>{int(s.get('plays') or 0)}x</code>)"
            for idx, s in enumerate(top_songs[:3], start=1)
        ]
        songs_block = f"\n🔥 <b>{_to_small_caps('top tracks')} :</b>\n" + "\n".join(s_lines) + "\n"

    dj_block = ""
    if top_listeners:
        d_lines = []
        for idx, u in enumerate(top_listeners[:3], start=1):
            raw_name = str(u.get("name") or "Listener").strip()[:30]
            is_anon = bool(u.get("is_anonymous")) or raw_name.lower() == "anonymous admin"
            uid = u.get("user_id")
            if is_anon or not uid:
                disp = f"🛡 <b>{_to_small_caps('anonymous admin')}</b>"
            else:
                disp = f'<a href="tg://user?id={int(uid)}">{html.escape(raw_name)}</a>'
            d_lines.append(f"  {idx}. {disp} (<code>{int(u.get('plays') or 0)}</code>)")
        dj_block = f"\n👑 <b>{_to_small_caps('top djs')} :</b>\n" + "\n".join(d_lines)

    return header + summary + songs_block + dj_block
