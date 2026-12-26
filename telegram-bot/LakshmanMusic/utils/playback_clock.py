"""
Millisecond-accurate monotonic playback clock for LakshmanMusic.

Anchored directly inside `core/call.py` whenever PyTgCalls actually starts,
seeks, changes speed, pauses, resumes, or stops a stream — eliminating integer
rounding and `seeker.py` loop drift so Live Lyrics stay locked to real audio.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple


@dataclass
class _ClockState:
    base_sec: float = 0.0
    anchor_mono: float = 0.0
    speed: float = 1.0
    paused: bool = False
    paused_sec: float = 0.0


_CLOCKS: Dict[int, _ClockState] = {}


def parse_seek_to_seconds(val: Any) -> float:
    """Parse seek strings like `'01:23'`, `'1:02:03'`, `'45'`, or numeric values to seconds."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    raw = str(val).strip()
    if not raw or raw in ("-", "0", "0:00", "00:00", "00:00:00"):
        return 0.0
    parts = raw.split(":")
    try:
        nums = [float(p.strip()) for p in parts]
    except ValueError:
        return 0.0
    total = 0.0
    for n in nums:
        total = total * 60.0 + max(0.0, n)
    return max(0.0, total)


def _norm_speed(speed: Any) -> float:
    try:
        val = float(speed or 1.0)
    except (TypeError, ValueError):
        return 1.0
    if val <= 0.1 or val > 4.0:
        return 1.0
    return val


def mark_stream_started(
    chat_id: int,
    *,
    base_sec: float = 0.0,
    speed: Optional[float] = None,
    now_mono: Optional[float] = None,
) -> None:
    """Record that PyTgCalls just began playing at `base_sec` (stream seconds)."""
    cid = int(chat_id)
    now = time.monotonic() if now_mono is None else float(now_mono)
    prev = _CLOCKS.get(cid)
    eff_speed = _norm_speed(speed) if speed is not None else (prev.speed if prev and prev.speed else 1.0)
    safe_base = max(0.0, float(base_sec or 0.0))
    _CLOCKS[cid] = _ClockState(
        base_sec=safe_base,
        anchor_mono=now,
        speed=eff_speed,
        paused=False,
        paused_sec=safe_base,
    )


def mark_stream_paused(chat_id: int, *, now_mono: Optional[float] = None) -> None:
    cid = int(chat_id)
    st = _CLOCKS.get(cid)
    if st is None or st.paused:
        return
    now = time.monotonic() if now_mono is None else float(now_mono)
    elapsed = st.base_sec + max(0.0, now - st.anchor_mono)
    st.paused = True
    st.paused_sec = elapsed
    st.base_sec = elapsed
    st.anchor_mono = now


def mark_stream_resumed(chat_id: int, *, now_mono: Optional[float] = None) -> None:
    cid = int(chat_id)
    st = _CLOCKS.get(cid)
    if st is None or not st.paused:
        return
    now = time.monotonic() if now_mono is None else float(now_mono)
    st.paused = False
    st.base_sec = st.paused_sec
    st.anchor_mono = now


def clear_stream_clock(chat_id: int) -> None:
    _CLOCKS.pop(int(chat_id), None)


def get_stream_position(
    chat_id: int,
    *,
    now_mono: Optional[float] = None,
) -> Optional[Tuple[float, float, bool]]:
    """Return `(stream_sec, speed, paused)` for `chat_id`, or `None` if unanchored."""
    st = _CLOCKS.get(int(chat_id))
    if st is None:
        return None
    if st.paused:
        return st.paused_sec, st.speed, True
    now = time.monotonic() if now_mono is None else float(now_mono)
    return st.base_sec + max(0.0, now - st.anchor_mono), st.speed, False


def get_original_track_position(
    chat_id: int,
    *,
    head: Optional[Dict[str, Any]] = None,
    now_mono: Optional[float] = None,
) -> Optional[Tuple[float, bool]]:
    """Return `(original_1x_track_sec, paused)` mapped back to 1.0x LRC timeline."""
    info = get_stream_position(chat_id, now_mono=now_mono)
    if info is None:
        return None
    stream_sec, clock_speed, paused = info
    eff_speed = clock_speed
    if isinstance(head, dict) and head.get("speed") is not None:
        eff_speed = _norm_speed(head.get("speed"))
    orig_sec = max(0.0, stream_sec * eff_speed)
    if isinstance(head, dict):
        orig_dur = float(head.get("old_second") or 0)
        if orig_dur <= 0:
            dur = float(head.get("seconds") or 0)
            if dur > 0:
                orig_dur = dur * eff_speed
        if orig_dur > 0:
            orig_sec = min(orig_dur, orig_sec)
    return orig_sec, paused
