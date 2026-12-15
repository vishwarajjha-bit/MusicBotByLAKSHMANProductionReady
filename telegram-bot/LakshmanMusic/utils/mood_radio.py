"""
Curated 1-Tap Mood Radio station catalog and pure helpers for `/radio [mood]`.

Zero Pyrogram/Mongo imports so unit tests can validate station lookup,
query picking, and formatting in complete isolation.
"""

from __future__ import annotations

import html
import random
from typing import Any

from LakshmanMusic.utils.font import small_caps

MOOD_ORDER: tuple[str, ...] = (
    "lofi",
    "romantic",
    "party",
    "punjabi",
    "sad",
    "chill",
    "workout",
)

MOOD_STATIONS: dict[str, dict[str, Any]] = {
    "lofi": {
        "key": "lofi",
        "emoji": "🌙",
        "label": "Lofi & Study",
        "tagline": "Late-night slowed & reverb Indian lofi beats",
        "aliases": ("lo-fi", "study", "slowed", "night"),
        "queries": (
            "Kesariya lofi slowed reverb",
            "Tum Hi Ho lofi remix",
            "Shayad lofi slowed reverb",
            "Raataan Lambiyan lofi slowed reverb",
            "Agar Tum Saath Ho lofi slowed",
            "Channa Mereya lofi remix",
            "Pehla Pyaar lofi slowed reverb",
            "Tera Ban Jaunga lofi slowed",
            "Hawayein lofi slowed reverb",
            "Khairiyat lofi slowed reverb",
        ),
    },
    "romantic": {
        "key": "romantic",
        "emoji": "❤️",
        "label": "Romantic",
        "tagline": "Timeless Hindi & Bollywood love melodies",
        "aliases": ("love", "romance", "pyar", "ishq"),
        "queries": (
            "Tum Se Hi Jab We Met official audio",
            "Raabta Agent Vinod Arijit Singh audio",
            "Pee Loon Once Upon A Time In Mumbaai audio",
            "Janam Janam Dilwale Arijit Singh audio",
            "Tera Hone Laga Hoon Atif Aslam audio",
            "Zaalima Raees Arijit Singh audio",
            "Kaise Hua Kabir Singh Vishal Mishra audio",
            "Ranjha Shershaah B Praak audio",
            "Apna Bana Le Bhediya Arijit Singh audio",
            "Ve Kamleya Arijit Singh Shreya Ghoshal audio",
        ),
    },
    "party": {
        "key": "party",
        "emoji": "🔥",
        "label": "Party & Club",
        "tagline": "High-energy Bollywood & club dance anthems",
        "aliases": ("dance", "club", "dj", "bollywood"),
        "queries": (
            "Kala Chashma Baar Baar Dekho audio",
            "Kar Gayi Chull Kapoor and Sons audio",
            "Badtameez Dil Yeh Jawaani Hai Deewani audio",
            "London Thumakda Queen audio",
            "Aankh Marey Simmba audio",
            "Bom Diggy Diggy Zack Knight audio",
            "Ghungroo War Arijit Singh audio",
            "Abhi Toh Party Shuru Hui Hai Badshah audio",
            "Tauba Tauba Karan Aujla Bad Newz audio",
            "Nashe Si Chadh Gayi Befikre audio",
        ),
    },
    "punjabi": {
        "key": "punjabi",
        "emoji": "🥁",
        "label": "Punjabi Vibes",
        "tagline": "Top Punjabi chartbusters & smooth basslines",
        "aliases": ("bhangra", "punjab", "desi", "hiphop"),
        "queries": (
            "Excuses AP Dhillon Gurinder Gill audio",
            "Softly Karan Aujla Ikky audio",
            "Lover Diljit Dosanjh audio",
            "Cheques Shubh official audio",
            "Brown Munde AP Dhillon audio",
            "With You AP Dhillon audio",
            "295 Sidhu Moose Wala audio",
            "52 Bars Karan Aujla audio",
            "Hass Hass Diljit Dosanjh Sia audio",
            "Elevated Shubh official audio",
        ),
    },
    "sad": {
        "key": "sad",
        "emoji": "🌧",
        "label": "Sad & Soulful",
        "tagline": "Deep emotional & heartbreak ballads",
        "aliases": ("heartbreak", "emotional", "broken", "dukhi"),
        "queries": (
            "Channa Mereya Ae Dil Hai Mushkil audio",
            "Agar Tum Saath Ho Tamasha audio",
            "Hamari Adhuri Kahani Arijit Singh audio",
            "Phir Bhi Tumko Chaahunga Arijit Singh audio",
            "Bekhayali Kabir Singh Sachet Tandon audio",
            "Tujhe Bhula Diya Anjaana Anjaani audio",
            "Kabira Yeh Jawaani Hai Deewani audio",
            "Banjaara Ek Villain Mohammed Irfan audio",
            "Judaai Badlapur Arijit Singh audio",
            "Mann Bharryaa 2.0 B Praak audio",
        ),
    },
    "chill": {
        "key": "chill",
        "emoji": "☁️",
        "label": "Chill & Acoustic",
        "tagline": "Indie acoustic, unplugged & sunset road-trip vibes",
        "aliases": ("acoustic", "indie", "unplugged", "relax", "calm"),
        "queries": (
            "Kasoor Prateek Kuhad official audio",
            "Alag Aasmaan Anuv Jain official audio",
            "Baarishein Anuv Jain official audio",
            "Choo Lo The Local Train official audio",
            "Husn Anuv Jain official audio",
            "Kho Gaye Hum Kahan Jasleen Royal audio",
            "Ilahi Yeh Jawaani Hai Deewani audio",
            "Safarnama Tamasha Lucky Ali audio",
            "O Sanam Lucky Ali official audio",
            "Shaam Aisha Amit Trivedi audio",
        ),
    },
    "workout": {
        "key": "workout",
        "emoji": "💪",
        "label": "Workout & Gym",
        "tagline": "Adrenaline-pumping gym, phonk & motivation beats",
        "aliases": ("gym", "pump", "motivation", "phonk", "energy"),
        "queries": (
            "Zinda Bhaag Milkha Bhaag official audio",
            "Sultan Title Track Sukhwinder Singh audio",
            "Kar Har Maidaan Fateh Sanju audio",
            "Brothers Anthem Vishal Dadlani audio",
            "Aarambh Hai Prachand Gulaal audio",
            "Believer Imagine Dragons official audio",
            "Till I Collapse Eminem official audio",
            "Chak De India Sukhwinder Singh audio",
            "Dangal Title Track Daler Mehndi audio",
            "Metamorphosis Interworld phonk audio",
        ),
    },
}

_ALIAS_MAP: dict[str, str] = {}
for _k, _meta in MOOD_STATIONS.items():
    _ALIAS_MAP[_k] = _k
    for _alias in _meta.get("aliases", ()):
        _ALIAS_MAP[str(_alias).lower()] = _k


def normalize_mood_key(raw: str | None) -> str | None:
    """Resolve a user-supplied mood name or alias to a canonical station key."""
    token = str(raw or "").strip().lower()
    if not token:
        return None
    token = token.replace("_", "").replace(" ", "")
    if token in _ALIAS_MAP:
        return _ALIAS_MAP[token]
    # Also try matching without hyphens
    no_dash = token.replace("-", "")
    if no_dash in _ALIAS_MAP:
        return _ALIAS_MAP[no_dash]
    return None


def get_station(mood_key: str | None) -> dict[str, Any] | None:
    canonical = normalize_mood_key(mood_key)
    if not canonical:
        return None
    return MOOD_STATIONS.get(canonical)


def pick_station_queries(
    mood_key: str,
    *,
    count: int = 3,
    rng: random.Random | None = None,
) -> list[str]:
    """Return `count` distinct randomly selected seed queries for a mood station."""
    station = get_station(mood_key)
    if not station:
        return []
    pool = list(station["queries"])
    chooser = rng if rng is not None else random
    chooser.shuffle(pool)
    return pool[: max(1, min(len(pool), int(count)))]


def format_radio_picker_box() -> str:
    """Render the quoted 1-tap Mood Radio station directory."""
    lines = [
        f"<blockquote>",
        f"📻 <b>{small_caps('1-tap mood radio stations')}</b>\n",
        f"{small_caps('pick a vibe below to start instant non-stop music + autoplay in voice chat!')}\n",
    ]
    for key in MOOD_ORDER:
        st = MOOD_STATIONS[key]
        lines.append(
            f"{st['emoji']} <b>{small_caps(st['label'])}</b> — <code>/radio {key}</code>"
        )
    lines.append(
        f"\n<i>{small_caps('auto-queues matching tracks and turns on smart autoplay automatically.')}</i>"
        f"</blockquote>"
    )
    return "\n".join(lines)


def format_radio_tuned_box(
    station: dict[str, Any],
    *,
    first_title: str,
    queued_titles: list[str],
    actor_mention: str,
) -> str:
    """Render confirmation card when a Mood Radio station is tuned in."""
    safe_first = html.escape(str(first_title or "Station Track")[:48], quote=False)
    lines = [
        "<blockquote>",
        f"📻 <b>{station['emoji']} {small_caps(station['label'])} {small_caps('radio live')}</b>\n",
        f"<b>• {small_caps('now tuning')} :</b> <code>{safe_first}</code>",
    ]
    if queued_titles:
        up_next = ", ".join(
            html.escape(str(t)[:26], quote=False) for t in queued_titles[:3]
        )
        lines.append(f"<b>• {small_caps('up next')} :</b> {up_next}")
    lines.append(f"<b>• {small_caps('autoplay')} :</b> ✅ <code>{small_caps('on')}</code>")
    lines.append(f"<b>• {small_caps('started by')} :</b> {actor_mention}")
    lines.append("</blockquote>")
    return "\n".join(lines)
