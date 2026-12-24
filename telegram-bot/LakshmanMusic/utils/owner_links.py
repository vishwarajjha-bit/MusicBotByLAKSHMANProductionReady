"""
Persistent MongoDB-backed links manager for LakshmanMusic DM & group panels.
Manages the 3 configurable link buttons with a fast in-memory cache:
  - updates: Updates channel button (customizable label + URL)
  - support: Support chat/group button (customizable label + URL)
  - custom:  Custom link / Owner button (customizable label + URL)
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import config
from LakshmanMusic.core.mongo import mongodb

_COLLECTION = mongodb.owner_links
_DOC_ID = "bot_links"

DEFAULT_LABELS = {
    "updates": "📢 ᴜᴘᴅᴀᴛᴇs",
    "support": "💬 sᴜᴘᴘᴏʀᴛ",
    "custom": "🔗 ʟɪɴᴋ",
}

# All 3 slots support optional custom titles via "Title | URL".
CUSTOMIZABLE_LABEL_SLOTS = frozenset({"updates", "support", "custom"})

# Known hardcoded upstream template handles ignored during initial env bootstrap.
_UPSTREAM_PLACEHOLDERS = (
    "thealoneteam",
    "theteamalone",
)

_CLEAR_KEYWORDS = frozenset({"off", "none", "clear", "remove", "hide", "-"})

_CACHE: Dict[str, str] = {
    "updates_url": "",
    "updates_label": DEFAULT_LABELS["updates"],
    "support_url": "",
    "support_label": DEFAULT_LABELS["support"],
    "custom_url": "",
    "custom_label": DEFAULT_LABELS["custom"],
}

_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_TME_RE = re.compile(r"^(?:t\.me|telegram\.me)/\S+$", re.IGNORECASE)


def _is_upstream_default(url: str) -> bool:
    """Return True if a bootstrapped env URL points to known upstream template repos."""
    low = (url or "").strip().lower()
    if not low:
        return False
    return any(handle in low for handle in _UPSTREAM_PLACEHOLDERS)


def slot_allows_custom_label(slot: str) -> bool:
    """Return True when the given slot permits a custom button title."""
    return slot in CUSTOMIZABLE_LABEL_SLOTS


def normalize_link(raw: str) -> Optional[str]:
    """
    Normalize a user-supplied Telegram handle, invite link, or web URL.
    Returns "" when clearing/hiding ('off', 'none', 'clear', 'remove', 'hide', '-').
    Returns None if the input is invalid.
    """
    value = (raw or "").strip()
    if not value:
        return None

    if value.lower() in _CLEAR_KEYWORDS:
        return ""

    if any(ch.isspace() for ch in value):
        return None

    if value.startswith("@"):
        handle = value[1:]
        if _USERNAME_RE.match(handle):
            return f"https://t.me/{handle}"
        return None

    if _TME_RE.match(value):
        return f"https://{value}"

    parsed = urlparse(value)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return value

    if _USERNAME_RE.match(value):
        return f"https://t.me/{value}"

    return None


def parse_label_and_url(
    raw: str,
    default_label: str,
    *,
    allow_custom_label: bool = True,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse user input for a link button:
      - 'off' / 'none' / 'clear' / 'remove' / 'hide' / '-' -> ('', default_label)
      - 'Title | https://...' -> ('https://...', 'Title'[:32]) when allow_custom_label=True
      - 'https://...' or '@handle' -> ('https://...', default_label)
    Returns (None, None) when invalid.
    """
    text = (raw or "").strip()
    if not text:
        return None, None

    if text.lower() in _CLEAR_KEYWORDS:
        return "", default_label

    if "|" in text:
        if not allow_custom_label:
            return None, None
        label_part, url_part = text.split("|", 1)
        label = label_part.strip()[:32] or default_label
        url = normalize_link(url_part.strip())
        if url is None:
            return None, None
        return url, label

    url = normalize_link(text)
    if url is None:
        return None, None
    return url, default_label


def parse_slot_input(slot: str, raw: str) -> Tuple[Optional[str], Optional[str]]:
    """Parse link (and optional custom button title) for a specific button slot."""
    if slot not in DEFAULT_LABELS:
        raise ValueError(f"Unsupported link slot: {slot}")
    return parse_label_and_url(
        raw,
        DEFAULT_LABELS[slot],
        allow_custom_label=slot_allows_custom_label(slot),
    )


def _sanitized_env_default(raw_env: Optional[str]) -> str:
    candidate = (raw_env or "").strip()
    if not candidate or _is_upstream_default(candidate):
        return ""
    return candidate


def _apply_doc(doc: Optional[Dict[str, Any]]) -> None:
    env_updates = _sanitized_env_default(getattr(config, "SUPPORT_CHANNEL", ""))
    env_support = _sanitized_env_default(getattr(config, "SUPPORT_CHAT", ""))

    doc = doc or {}

    if "updates_url" in doc:
        _CACHE["updates_url"] = str(doc.get("updates_url") or "").strip()
    else:
        _CACHE["updates_url"] = env_updates
    _CACHE["updates_label"] = str(doc.get("updates_label") or DEFAULT_LABELS["updates"]).strip()[:32] or DEFAULT_LABELS["updates"]

    if "support_url" in doc:
        _CACHE["support_url"] = str(doc.get("support_url") or "").strip()
    else:
        _CACHE["support_url"] = env_support
    _CACHE["support_label"] = str(doc.get("support_label") or DEFAULT_LABELS["support"]).strip()[:32] or DEFAULT_LABELS["support"]

    if "custom_url" in doc:
        _CACHE["custom_url"] = str(doc.get("custom_url") or "").strip()
    else:
        _CACHE["custom_url"] = ""
    _CACHE["custom_label"] = str(doc.get("custom_label") or DEFAULT_LABELS["custom"]).strip()[:32] or DEFAULT_LABELS["custom"]


async def load_owner_links() -> Dict[str, str]:
    """Load saved bot links from MongoDB once at startup into the in-memory cache."""
    try:
        doc = await _COLLECTION.find_one({"_id": _DOC_ID})
    except Exception:
        doc = None
    _apply_doc(doc)
    return dict(_CACHE)


def get_owner_links() -> Dict[str, str]:
    """Return a shallow copy of the cached links (zero DB queries per /start)."""
    return dict(_CACHE)


def get_safe_support_url(bot_username: Optional[str] = None) -> str:
    """Return a guaranteed non-empty safe fallback URL."""
    links = get_owner_links()
    for key in ("support_url", "updates_url", "custom_url"):
        val = (links.get(key) or "").strip()
        if val.startswith(("http://", "https://")):
            return val
    if bot_username:
        return f"https://t.me/{bot_username}"
    return "https://t.me"


async def set_owner_link(slot: str, url: str, label: Optional[str] = None) -> Dict[str, str]:
    """Update a single link slot in memory immediately and persist to MongoDB."""
    if slot not in DEFAULT_LABELS:
        raise ValueError(f"Unsupported link slot: {slot}")

    if label is None:
        clean_label = (_CACHE.get(f"{slot}_label") or DEFAULT_LABELS[slot]).strip()[:32] or DEFAULT_LABELS[slot]
    else:
        clean_label = label.strip()[:32] or DEFAULT_LABELS[slot]

    update_fields = {
        f"{slot}_url": (url or "").strip(),
        f"{slot}_label": clean_label,
    }
    _CACHE.update(update_fields)
    await _COLLECTION.update_one(
        {"_id": _DOC_ID},
        {"$set": update_fields},
        upsert=True,
    )
    return dict(_CACHE)


async def clear_all_owner_links() -> Dict[str, str]:
    """Hide all 3 link buttons and reset their labels to defaults."""
    update_fields = {
        "updates_url": "",
        "updates_label": DEFAULT_LABELS["updates"],
        "support_url": "",
        "support_label": DEFAULT_LABELS["support"],
        "custom_url": "",
        "custom_label": DEFAULT_LABELS["custom"],
    }
    _CACHE.update(update_fields)
    await _COLLECTION.update_one(
        {"_id": _DOC_ID},
        {"$set": update_fields},
        upsert=True,
    )
    return dict(_CACHE)
