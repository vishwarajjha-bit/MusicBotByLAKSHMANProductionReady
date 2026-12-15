"""Pure, unit-testable playback speed helpers shared across PyTgCalls, /speed, and Mini App."""

from __future__ import annotations

import hashlib
import os
import re

MIN_SPEED = 0.5
MAX_SPEED = 2.0
_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def normalize_speed_value(raw_speed) -> float:
    """Parse and clamp playback speed into [0.5, 2.0], snapping near-1.0 to exact 1.0."""
    try:
        val = float(str(raw_speed).strip().rstrip("xX"))
    except (TypeError, ValueError):
        return 1.0
    if val != val:  # NaN guard
        return 1.0
    clamped = max(MIN_SPEED, min(MAX_SPEED, round(val, 2)))
    if abs(clamped - 1.0) < 0.01:
        return 1.0
    return clamped


def is_normal_speed(speed) -> bool:
    """Return True when the normalized speed represents normal 1.0x playback."""
    return abs(normalize_speed_value(speed) - 1.0) < 0.01


def format_speed_label(speed) -> str:
    """Format speed cleanly for directory names and UI captions (e.g. '1.0', '0.75', '1.5', '2.0')."""
    val = normalize_speed_value(speed)
    if val == int(val):
        return f"{val:.1f}"
    return f"{val:g}"


def build_speed_output_path(
    chatdir: str,
    file_path: str,
    vidid: str = "",
    video_mode: bool = False,
) -> str:
    """Return a deterministic, filesystem-safe ffmpeg output path for local files AND HTTP URLs."""
    raw = str(file_path or "").strip()
    is_url = raw.startswith(("http://", "https://"))
    default_ext = ".mp4" if video_mode else ".m4a"

    if not is_url and raw:
        base = os.path.basename(raw)
        stem, ext = os.path.splitext(base)
        clean_stem = _SAFE_TOKEN_RE.sub("_", stem).strip("._")[:64] or "track"
        clean_ext = ext.lower() if ext and len(ext) <= 6 and ext[1:].isalnum() else default_ext
        # Avoid containers that fail fast re-muxing if unexpected
        if clean_ext in (".part", ".tmp"):
            clean_ext = default_ext
        return os.path.join(chatdir, f"{clean_stem}{clean_ext}")

    # HTTP stream URL or empty path: hash source + vidid into a clean filename
    clean_vid = _SAFE_TOKEN_RE.sub("_", str(vidid or "").strip())[:32]
    digest = hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:10]
    prefix = f"{clean_vid}_{digest}" if clean_vid else f"stream_{digest}"
    return os.path.join(chatdir, f"{prefix}{default_ext}")
