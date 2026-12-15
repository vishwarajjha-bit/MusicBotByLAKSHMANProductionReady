"""
Group Music Quiz & Weekly HD Quiz Leaderboard Engine (Feature #7).

Pure logic + Pillow HD Leaderboard PNG generator + IST 4-slot daily scheduler
& weekly leaderboard scheduler, with zero Pyrogram runtime dependency.
"""

from __future__ import annotations

import asyncio
import datetime
import html
import io
import os
import random
import secrets
import time
from typing import Any, Optional

from LakshmanMusic.utils.wrapped_card import (
    IST_OFFSET,
    WEEKDAY_NAMES,
    current_iso_week_key_ist,
    format_ist_time_12h,
    get_now_ist as now_ist,
    normalize_display_name_for_image,
    shift_ist_time,
)

_ASSETS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets"))
_SANS_BOLD_CANDIDATES = [
    os.path.join(_ASSETS_DIR, "font2.ttf"),
    os.path.join(_ASSETS_DIR, "font.ttf"),
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_SANS_REG_CANDIDATES = [
    os.path.join(_ASSETS_DIR, "font3.ttf"),
    os.path.join(_ASSETS_DIR, "font.ttf"),
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def normalize_card_text(text: str) -> str:
    return normalize_display_name_for_image(str(text or ""), fallback="")


def _load_font(size: int, *, bold: bool = False):
    from PIL import ImageFont

    candidates = _SANS_BOLD_CANDIDATES if bold else _SANS_REG_CANDIDATES
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _measure_text(draw, text: str, font) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), str(text or ""), font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _truncate_to_width(draw, text: str, font, max_width: int) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    w, _ = _measure_text(draw, s, font)
    if w <= max_width:
        return s
    while len(s) > 1:
        s = s[:-1]
        cand = s.rstrip() + "…"
        cw, _ = _measure_text(draw, cand, font)
        if cw <= max_width:
            return cand
    return "…"

QUIZ_POINTS_PER_CORRECT = 2
QUIZ_ROUND_TTL_SECONDS = 6 * 3600  # Allow answering up to 6 hours after drop
OPTION_LETTERS = ("A", "B", "C", "D")

# Curated verified Hindi / Bollywood / Punjabi / Indie Song Bank (36 iconic tracks)
# Every entry has verified Title, Singer(s), Movie/Album & YouTube search query.
QUIZ_SONG_BANK: list[dict[str, str]] = [
    {"key": "kesariya", "title": "Kesariya", "singers": "Arijit Singh", "movie": "Brahmastra", "query": "Kesariya Brahmastra Arijit Singh audio"},
    {"key": "tum_hi_ho", "title": "Tum Hi Ho", "singers": "Arijit Singh", "movie": "Aashiqui 2", "query": "Tum Hi Ho Aashiqui 2 Arijit Singh audio"},
    {"key": "chaleya", "title": "Chaleya", "singers": "Arijit Singh & Shilpa Rao", "movie": "Jawan", "query": "Chaleya Jawan Arijit Singh audio"},
    {"key": "apna_bana_le", "title": "Apna Bana Le", "singers": "Arijit Singh", "movie": "Bhediya", "query": "Apna Bana Le Bhediya Arijit Singh audio"},
    {"key": "raataan_lambiyan", "title": "Raataan Lambiyan", "singers": "Jubin Nautiyal & Asees Kaur", "movie": "Shershaah", "query": "Raataan Lambiyan Shershaah audio"},
    {"key": "kal_ho_naa_ho", "title": "Kal Ho Naa Ho", "singers": "Sonu Nigam", "movie": "Kal Ho Naa Ho", "query": "Kal Ho Naa Ho Sonu Nigam audio"},
    {"key": "channa_mereya", "title": "Channa Mereya", "singers": "Arijit Singh", "movie": "Ae Dil Hai Mushkil", "query": "Channa Mereya Ae Dil Hai Mushkil audio"},
    {"key": "agar_tum_saath_ho", "title": "Agar Tum Saath Ho", "singers": "Alka Yagnik & Arijit Singh", "movie": "Tamasha", "query": "Agar Tum Saath Ho Tamasha audio"},
    {"key": "satranga", "title": "Satranga", "singers": "Arijit Singh", "movie": "Animal", "query": "Satranga Animal Arijit Singh audio"},
    {"key": "pehle_bhi_main", "title": "Pehle Bhi Main", "singers": "Vishal Mishra", "movie": "Animal", "query": "Pehle Bhi Main Animal Vishal Mishra audio"},
    {"key": "arjan_vailly", "title": "Arjan Vailly", "singers": "Bhupinder Babbal", "movie": "Animal", "query": "Arjan Vailly Animal audio"},
    {"key": "heeriye", "title": "Heeriye", "singers": "Jasleen Royal & Arijit Singh", "movie": "Heeriye (Single)", "query": "Heeriye Jasleen Royal Arijit Singh audio"},
    {"key": "maan_meri_jaan", "title": "Maan Meri Jaan", "singers": "King", "movie": "Champagne Talk", "query": "Maan Meri Jaan King audio"},
    {"key": "excuses", "title": "Excuses", "singers": "AP Dhillon & Gurinder Gill", "movie": "Excuses (Single)", "query": "Excuses AP Dhillon audio"},
    {"key": "brown_munde", "title": "Brown Munde", "singers": "AP Dhillon & Gurinder Gill", "movie": "Brown Munde (Single)", "query": "Brown Munde AP Dhillon audio"},
    {"key": "softly", "title": "Softly", "singers": "Karan Aujla", "movie": "Making Memories", "query": "Softly Karan Aujla audio"},
    {"key": "tauba_tauba", "title": "Tauba Tauba", "singers": "Karan Aujla", "movie": "Bad Newz", "query": "Tauba Tauba Bad Newz Karan Aujla audio"},
    {"key": "lover_diljit", "title": "Lover", "singers": "Diljit Dosanjh", "movie": "MoonChild Era", "query": "Lover Diljit Dosanjh audio"},
    {"key": "garmi_diljit", "title": "Born To Shine", "singers": "Diljit Dosanjh", "movie": "G.O.A.T.", "query": "Born To Shine Diljit Dosanjh audio"},
    {"key": "shayad", "title": "Shayad", "singers": "Arijit Singh", "movie": "Love Aaj Kal (2020)", "query": "Shayad Love Aaj Kal Arijit Singh audio"},
    {"key": "tera_ban_jaunga", "title": "Tera Ban Jaunga", "singers": "Akhil Sachdeva & Tulsi Kumar", "movie": "Kabir Singh", "query": "Tera Ban Jaunga Kabir Singh audio"},
    {"key": "bekhayali", "title": "Bekhayali", "singers": "Sachet Tandon", "movie": "Kabir Singh", "query": "Bekhayali Kabir Singh Sachet Tandon audio"},
    {"key": "tujhe_kitna", "title": "Tujhe Kitna Chahne Lage", "singers": "Arijit Singh", "movie": "Kabir Singh", "query": "Tujhe Kitna Chahne Lage Kabir Singh audio"},
    {"key": "ghungroo", "title": "Ghungroo", "singers": "Arijit Singh & Shilpa Rao", "movie": "War", "query": "Ghungroo War song audio"},
    {"key": "gerua", "title": "Gerua", "singers": "Arijit Singh & Antara Mitra", "movie": "Dilwale", "query": "Gerua Dilwale audio"},
    {"key": "kabira", "title": "Kabira", "singers": "Tochi Raina & Rekha Bhardwaj", "movie": "Yeh Jawaani Hai Deewani", "query": "Kabira Yeh Jawaani Hai Deewani audio"},
    {"key": "badtameez_dil", "title": "Badtameez Dil", "singers": "Benny Dayal & Shefali Alvares", "movie": "Yeh Jawaani Hai Deewani", "query": "Badtameez Dil Yeh Jawaani Hai Deewani audio"},
    {"key": "kun_faya_kun", "title": "Kun Faya Kun", "singers": "A.R. Rahman, Javed Ali & Mohit Chauhan", "movie": "Rockstar", "query": "Kun Faya Kun Rockstar audio"},
    {"key": "tum_se_hi", "title": "Tum Se Hi", "singers": "Mohit Chauhan", "movie": "Jab We Met", "query": "Tum Se Hi Jab We Met Mohit Chauhan audio"},
    {"key": "pehla_nasha", "title": "Pehla Nasha", "singers": "Udit Narayan & Sadhana Sargam", "movie": "Jo Jeeta Wohi Sikandar", "query": "Pehla Nasha Jo Jeeta Wohi Sikandar audio"},
    {"key": "chaiyya_chaiyya", "title": "Chaiyya Chaiyya", "singers": "Sukhwinder Singh & Sapna Awasthi", "movie": "Dil Se", "query": "Chaiyya Chaiyya Dil Se audio"},
    {"key": "tere_vaaste", "title": "Tere Vaaste", "singers": "Varun Jain & Sachin-Jigar", "movie": "Zara Hatke Zara Bachke", "query": "Tere Vaaste Zara Hatke Zara Bachke audio"},
    {"key": "o_maahi", "title": "O Maahi", "singers": "Arijit Singh", "movie": "Dunki", "query": "O Maahi Dunki Arijit Singh audio"},
    {"key": "ve_kamleya", "title": "Ve Kamleya", "singers": "Arijit Singh & Shreya Ghoshal", "movie": "Rocky Aur Rani Kii Prem Kahaani", "query": "Ve Kamleya Rocky Aur Rani audio"},
    {"key": "husn", "title": "Husn", "singers": "Anuv Jain", "movie": "Husn (Indie Single)", "query": "Husn Anuv Jain audio"},
    {"key": "aaj_ki_raat", "title": "Aaj Ki Raat", "singers": "Madhubanti Bagchi & Divya Kumar", "movie": "Stree 2", "query": "Aaj Ki Raat Stree 2 audio"},
]

_QUESTION_PROMPTS = {
    "song_name": "🎧 Listen to this clip! What is the NAME of this song?",
    "singer": "🎤 Listen carefully! Who is the SINGER of this song?",
    "movie": "🎬 Quick Quiz! Which MOVIE / ALBUM is this song from?",
}

_FIELD_BY_QTYPE = {
    "song_name": "title",
    "singer": "singers",
    "movie": "movie",
}


def generate_quiz_question(
    *,
    rng: Optional[random.Random] = None,
    exclude_keys: Optional[set[str]] = None,
    question_type: Optional[str] = None,
) -> dict[str, Any]:
    """Generate a verified 4-option quiz round with randomized question type & option order."""
    r = rng or random.Random()
    excluded = exclude_keys or set()
    pool = [s for s in QUIZ_SONG_BANK if s["key"] not in excluded]
    if not pool:
        pool = list(QUIZ_SONG_BANK)

    song = r.choice(pool)
    qtype = question_type if question_type in _QUESTION_PROMPTS else r.choice(list(_QUESTION_PROMPTS.keys()))
    field = _FIELD_BY_QTYPE[qtype]
    correct_value = song[field]

    # Collect 3 distinct distractors from the rest of the bank
    distractor_pool = list(
        {
            other[field]
            for other in QUIZ_SONG_BANK
            if other["key"] != song["key"] and other[field].lower() != correct_value.lower()
        }
    )
    r.shuffle(distractor_pool)
    distractors = distractor_pool[:3]
    options = [correct_value] + distractors
    r.shuffle(options)
    correct_idx = options.index(correct_value)

    return {
        "song_key": song["key"],
        "query": song["query"],
        "song_title": song["title"],
        "question_type": qtype,
        "question_text": _QUESTION_PROMPTS[qtype],
        "options": options,
        "correct_idx": correct_idx,
        "correct_answer": correct_value,
        "points": QUIZ_POINTS_PER_CORRECT,
    }


def format_quiz_card_html(question: dict[str, Any], *, slot_label: str = "") -> str:
    """Format a clean quoted HTML quiz card showing the question & A/B/C/D options."""
    qtext = html.escape(str(question.get("question_text") or "Guess this song!"), quote=False)
    opts = question.get("options") or []
    opt_lines = []
    for idx, opt in enumerate(opts[:4]):
        letter = OPTION_LETTERS[idx]
        opt_lines.append(f"<b>{letter})</b> {html.escape(str(opt), quote=False)}")
    slot_tag = f"  •  <code>{html.escape(slot_label, quote=False)}</code>" if slot_label else ""
    return (
        "<blockquote>"
        f"🎯 <b>ɢʀᴏᴜᴘ ᴍᴜsɪᴄ ǫᴜɪᴢ</b>{slot_tag}\n\n"
        f"❓ <b>{qtext}</b>\n\n"
        + "\n".join(opt_lines)
        + "\n\n"
        f"💎 <i>+<code>{QUIZ_POINTS_PER_CORRECT}</code> ᴘᴏɪɴᴛs ғᴏʀ ᴄᴏʀʀᴇᴄᴛ ᴀɴsᴡᴇʀ • "
        "1 ᴀᴛᴛᴇᴍᴘᴛ ᴘᴇʀ ᴜsᴇʀ • ᴘʀɪᴠᴀᴛᴇ ʀᴇsᴜʟᴛ ᴘᴏᴘᴜᴘ!</i>"
        "</blockquote>"
    )


def format_quiz_popup_result(
    *,
    already_answered: bool = False,
    expired: bool = False,
    is_correct: bool = False,
    total_points: int = 0,
    correct_count: int = 0,
    points_awarded: int = QUIZ_POINTS_PER_CORRECT,
) -> str:
    """Format the private `show_alert=True` popup text (Telegram max 200 chars)."""
    if expired:
        return "⏳ This quiz round has ended! Watch out for the next daily music quiz."
    if already_answered:
        return (
            "⚠️ You already answered this quiz!\n"
            f"🏆 Your Weekly Score: {total_points} pts ({correct_count} correct)"
        )
    if is_correct:
        return (
            f"✅ Correct Answer! (+{points_awarded} Points)\n\n"
            f"🏆 Total Points: {total_points}\n"
            f"🎯 Correct Answers: {correct_count}"
        )
    return (
        "❌ Wrong Answer! Better luck next round.\n\n"
        f"🏆 Total Points: {total_points}\n"
        f"🎯 Correct Answers: {correct_count}"
    )


class ActiveQuizStore:
    """In-memory round manager enforcing single-attempt-per-user & TTL cleanup."""

    def __init__(self, ttl_seconds: int = QUIZ_ROUND_TTL_SECONDS):
        self.ttl_seconds = int(ttl_seconds)
        self._rounds: dict[str, dict[str, Any]] = {}
        self._recent_keys_by_chat: dict[int, list[str]] = {}

    def _prune(self, now_ts: Optional[float] = None) -> None:
        now = float(now_ts if now_ts is not None else time.time())
        expired_ids = [
            rid
            for rid, data in self._rounds.items()
            if (now - float(data.get("created_at") or 0)) > self.ttl_seconds
        ]
        for rid in expired_ids:
            self._rounds.pop(rid, None)

    def recent_song_keys(self, chat_id: int) -> set[str]:
        return set(self._recent_keys_by_chat.get(int(chat_id), [])[-12:])

    def create_round(
        self,
        chat_id: int,
        question: dict[str, Any],
        *,
        now_ts: Optional[float] = None,
    ) -> str:
        self._prune(now_ts)
        rid = secrets.token_hex(4)
        cid = int(chat_id)
        self._rounds[rid] = {
            "round_id": rid,
            "chat_id": cid,
            "question": question,
            "answered_users": set(),
            "created_at": float(now_ts if now_ts is not None else time.time()),
        }
        hist = self._recent_keys_by_chat.setdefault(cid, [])
        skey = str(question.get("song_key") or "")
        if skey:
            hist.append(skey)
            if len(hist) > 16:
                del hist[:-16]
        return rid

    def submit_answer(
        self,
        round_id: str,
        user_id: int,
        chosen_idx: int,
        *,
        now_ts: Optional[float] = None,
    ) -> dict[str, Any]:
        """Validate one user's answer attempt. Enforces single attempt per user."""
        self._prune(now_ts)
        rnd = self._rounds.get(str(round_id))
        if not rnd:
            return {"status": "expired", "is_correct": False, "points": 0, "chat_id": 0}

        uid = int(user_id)
        if uid in rnd["answered_users"]:
            return {
                "status": "already_answered",
                "is_correct": False,
                "points": 0,
                "chat_id": int(rnd["chat_id"]),
            }

        rnd["answered_users"].add(uid)
        q = rnd["question"]
        is_correct = int(chosen_idx) == int(q["correct_idx"])
        pts = int(q.get("points") or QUIZ_POINTS_PER_CORRECT) if is_correct else 0
        return {
            "status": "accepted",
            "is_correct": is_correct,
            "points": pts,
            "chat_id": int(rnd["chat_id"]),
        }


# ---------------------------------------------------------------------------
# IST 4-Slot Daily Scheduler & Weekly Leaderboard Scheduler Helpers
# ---------------------------------------------------------------------------

def parse_ist_slot(slot_str: str) -> tuple[int, int]:
    """Parse 'HH:MM' into `(hour, minute)` clamped safely."""
    try:
        parts = str(slot_str or "11:00").strip().split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]) if len(parts) > 1 else 0))
        return h, m
    except Exception:
        return 11, 0


def format_slot_hhmm(hour: int, minute: int) -> str:
    return f"{int(hour) % 24:02d}:{int(minute) % 60:02d}"


def format_ist_slot_12h(slot_str: str) -> str:
    h, m = parse_ist_slot(slot_str)
    return format_ist_time_12h(h, m)


def shift_quiz_slot(slot_str: str, delta_minutes: int) -> str:
    h, m = parse_ist_slot(slot_str)
    nh, nm = shift_ist_time(h, m, delta_minutes)
    return format_slot_hhmm(nh, nm)


def due_quiz_slot_key(
    schedule: dict[str, Any],
    now_utc: Optional[datetime.datetime] = None,
    *,
    window_minutes: int = 20,
) -> Optional[tuple[str, str]]:
    """Return `(unique_date_slot_key, slot_hhmm)` if any of the 4 daily IST slots is due now.

    Matches within `[slot_time, slot_time + window_minutes]` on the current IST date and
    skips any slot already recorded in `schedule['last_sent_slots']`.
    """
    if not schedule or not schedule.get("enabled", True):
        return None
    ist_now = now_ist(now_utc)
    date_key = ist_now.strftime("%Y-%m-%d")
    now_mins = ist_now.hour * 60 + ist_now.minute
    sent_map = schedule.get("last_sent_slots") or {}
    slots = schedule.get("daily_slots") or []

    for idx, raw_slot in enumerate(slots[:4]):
        h, m = parse_ist_slot(raw_slot)
        slot_mins = h * 60 + m
        unique_key = f"{date_key}#slot{idx + 1}#{format_slot_hhmm(h, m)}"
        if sent_map.get(unique_key):
            continue
        if slot_mins <= now_mins <= (slot_mins + max(1, int(window_minutes))):
            return unique_key, format_slot_hhmm(h, m)
    return None


def should_send_weekly_quiz_board(
    schedule: dict[str, Any],
    now_utc: Optional[datetime.datetime] = None,
) -> bool:
    """Return True if the Weekly Quiz Leaderboard should auto-post right now in IST."""
    if not schedule or not schedule.get("weekly_enabled", True):
        return False
    ist_now = now_ist(now_utc)
    target_weekday = int(schedule.get("weekly_weekday", 6)) % 7
    target_hour = int(schedule.get("weekly_hour_ist", 21)) % 24
    target_minute = int(schedule.get("weekly_minute_ist", 0)) % 60
    week_key = current_iso_week_key_ist(now_utc)
    if str(schedule.get("last_sent_week") or "") == week_key:
        return False
    if ist_now.weekday() != target_weekday:
        return False
    return (ist_now.hour * 60 + ist_now.minute) >= (target_hour * 60 + target_minute)


# ---------------------------------------------------------------------------
# Audio Clip Trimmer (ffmpeg)
# ---------------------------------------------------------------------------

async def extract_quiz_audio_clip(
    source_path: str,
    *,
    start_sec: int = 35,
    duration_sec: int = 18,
    out_dir: str = "cache",
) -> Optional[str]:
    """Trim an 18-second MP3 quiz clip from `source_path` with stripped metadata tags."""
    if not source_path or not os.path.isfile(source_path):
        return None
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"quiz_clip_{secrets.token_hex(4)}.mp3")

    for seek_at in (max(0, int(start_sec)), 0):
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            str(seek_at),
            "-i",
            source_path,
            "-t",
            str(max(10, min(25, int(duration_sec)))),
            "-vn",
            "-map_metadata",
            "-1",
            "-acodec",
            "libmp3lame",
            "-b:a",
            "128k",
            out_path,
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=25)
            if proc.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 8192:
                return out_path
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# HD Quiz Leaderboard Photo Card & Tagged Top-10 Caption (Same Style as Wrapped)
# ---------------------------------------------------------------------------

def render_quiz_leaderboard_png(
    group_title: str,
    leaders: list[dict[str, Any]],
    summary: dict[str, Any],
    *,
    period_label: str = "This Week",
    bot_name: str = "Ondine Music",
) -> bytes:
    """Render a 1280x760 HD Dark Liquid-Glass Group Music Quiz Leaderboard PNG."""
    from PIL import Image, ImageDraw, ImageFilter

    W, H = 1280, 760
    base = Image.new("RGBA", (W, H), (9, 12, 26, 255))
    bd = ImageDraw.Draw(base)
    for y in range(H):
        t = y / max(1, H - 1)
        r = int(10 + 12 * t)
        g = int(14 + 6 * t)
        b = int(32 + 10 * t)
        bd.line([(0, y), (W, y)], fill=(r, g, b, 255))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([40, 20, 520, 460], fill=(250, 204, 21, 70))
    gd.ellipse([780, 320, 1280, 780], fill=(56, 189, 248, 85))
    gd.ellipse([420, 140, 880, 560], fill=(168, 85, 247, 65))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=95))
    img = Image.alpha_composite(base, glow)

    # Outer & inner glass panels
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(
        [34, 34, W - 34, H - 34],
        radius=32,
        fill=(14, 18, 36, 195),
        outline=(250, 204, 21, 95),
        width=2,
    )
    od.rounded_rectangle(
        [66, 224, W - 66, H - 72],
        radius=26,
        fill=(20, 26, 50, 180),
        outline=(148, 163, 255, 75),
        width=2,
    )
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    f_hdr = _load_font(38, bold=True)
    f_grp = _load_font(22, bold=True)
    f_stat_val = _load_font(30, bold=True)
    f_stat_lbl = _load_font(16, bold=False)
    f_row_rank = _load_font(23, bold=True)
    f_row_name = _load_font(23, bold=True)
    f_row_pts = _load_font(22, bold=True)
    f_foot = _load_font(17, bold=False)

    # Header
    draw.text((74, 58), "MUSIC QUIZ LEADERBOARD", font=f_hdr, fill=(254, 240, 138, 255))
    grp_clean = normalize_card_text(group_title) or "MUSIC GROUP"
    sub_hdr = f"{grp_clean.upper()}  •  {period_label.upper()}"
    sub_hdr = _truncate_to_width(draw, sub_hdr, f_grp, W - 160)
    draw.text((74, 108), sub_hdr, font=f_grp, fill=(186, 230, 253, 235))

    # 3 KPI Pills
    kpis = [
        ("PLAYERS", str(int(summary.get("unique_players") or len(leaders))), (56, 189, 248, 255)),
        ("CORRECT ANSWERS", str(int(summary.get("total_correct") or 0)), (74, 222, 128, 255)),
        ("TOTAL POINTS", str(int(summary.get("total_points") or 0)), (250, 204, 21, 255)),
    ]
    pill_w = 356
    for i, (lbl, val, col) in enumerate(kpis):
        x1 = 74 + i * (pill_w + 32)
        draw.rounded_rectangle(
            [x1, 146, x1 + pill_w, 208],
            radius=18,
            fill=(26, 33, 62, 210),
            outline=(*col[:3], 130),
            width=2,
        )
        draw.text((x1 + 20, 155), lbl, font=f_stat_lbl, fill=(186, 198, 232, 220))
        draw.text((x1 + 20, 174), val, font=f_stat_val, fill=col)

    # Top 8 Leaders inside main leaderboard board (2 clean columns of 4 or 1 list up to 8)
    medals = [(250, 204, 21, 255), (226, 232, 240, 255), (251, 146, 60, 255)]
    if leaders:
        top_list = leaders[:8]
        for idx, row in enumerate(top_list):
            col_idx = 0 if idx < 4 else 1
            row_in_col = idx % 4
            rx1 = 92 + col_idx * 556
            ry1 = 248 + row_in_col * 104
            rx2 = rx1 + 528
            ry2 = ry1 + 88

            accent = medals[idx] if idx < 3 else (129, 140, 248, 230)
            draw.rounded_rectangle(
                [rx1, ry1, rx2, ry2],
                radius=18,
                fill=(28, 35, 66, 215),
                outline=(*accent[:3], 125 if idx < 3 else 70),
                width=2,
            )
            # Rank badge
            rank_str = f"#{idx + 1}"
            draw.text((rx1 + 20, ry1 + 26), rank_str, font=f_row_rank, fill=accent)

            # Name
            cname = normalize_card_text(str(row.get("name") or f"User {row.get('user_id')}")) or "Player"
            cname = _truncate_to_width(draw, cname, f_row_name, 265)
            draw.text((rx1 + 78, ry1 + 16), cname, font=f_row_name, fill=(255, 255, 255, 250))

            # Correct count subtitle
            corr = int(row.get("correct_count") or 0)
            sub_txt = f"{corr} correct answer{'s' if corr != 1 else ''}"
            draw.text((rx1 + 78, ry1 + 49), sub_txt, font=f_stat_lbl, fill=(148, 163, 184, 230))

            # Points pill on right
            pts_txt = f"{int(row.get('points') or 0)} PTS"
            pw, _ = _measure_text(draw, pts_txt, f_row_pts)
            draw.text((rx2 - 22 - pw, ry1 + 27), pts_txt, font=f_row_pts, fill=(250, 204, 21, 255))
    else:
        empty_msg = "No quiz scores recorded yet — answer the next Music Quiz to claim #1!"
        ew, _ = _measure_text(draw, empty_msg, f_row_name)
        draw.text(((W - ew) // 2, 430), empty_msg, font=f_row_name, fill=(203, 213, 225, 230))

    footer = f"GROUP MUSIC QUIZ  •  {normalize_card_text(bot_name).upper() or 'MUSIC BOT'}"
    fw, _ = _measure_text(draw, footer, f_foot)
    draw.text((W - 76 - fw, H - 60), footer, font=f_foot, fill=(148, 163, 184, 195))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


def format_quiz_leaderboard_caption_html(
    group_title: str,
    leaders: list[dict[str, Any]],
    summary: dict[str, Any],
    *,
    period_label: str = "Last 7 Days",
    auto_post: bool = False,
) -> str:
    """Format Weekly Wrapped-style tagged clickable Top-10 Quiz Leaderboard caption."""
    safe_group = html.escape(group_title or "Music Group", quote=False)
    safe_period = html.escape(period_label, quote=False)
    title_line = (
        f"🏆 <b>ᴡᴇᴇᴋʟʏ ᴍᴜsɪᴄ ǫᴜɪᴢ ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ</b> — {safe_group}"
        if auto_post
        else f"🏆 <b>ɢʀᴏᴜᴘ ᴍᴜsɪᴄ ǫᴜɪᴢ ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ</b> — {safe_group}"
    )

    medal_icons = ["🥇", "🥈", "🥉"]
    lines = [
        title_line,
        f"📅 <i>{safe_period}</i>  •  "
        f"👥 <code>{int(summary.get('unique_players') or len(leaders))}</code> ᴘʟᴀʏᴇʀs  •  "
        f"💎 <code>{int(summary.get('total_points') or 0)}</code> ᴘᴛs",
        "",
    ]
    if leaders:
        lines.append("<b>👑 ᴛᴏᴘ ǫᴜɪᴢ ᴄʜᴀᴍᴘɪᴏɴs :</b>")
        for idx, row in enumerate(leaders[:10]):
            uid = int(row.get("user_id") or 0)
            name = html.escape(str(row.get("name") or f"User {uid}"), quote=False)
            pts = int(row.get("points") or 0)
            corr = int(row.get("correct_count") or 0)
            prefix = medal_icons[idx] if idx < 3 else f"<b>{idx + 1}.</b>"
            mention = f"<a href='tg://user?id={uid}'>{name}</a>" if uid > 0 else name
            lines.append(f"  {prefix} {mention} — <code>{pts} pts</code> (<i>{corr} ✅</i>)")
    else:
        lines.append("<i>ɴᴏ ǫᴜɪᴢ ᴀɴsᴡᴇʀs ʏᴇᴛ! ᴘʟᴀʏ ᴛʜᴇ ɴᴇxᴛ ᴅᴀɪʟʏ ǫᴜɪᴢ ᴛᴏ ᴛᴏᴘ ᴛʜᴇ ʙᴏᴀʀᴅ.</i>")

    return "<blockquote>" + "\n".join(lines) + "</blockquote>"
