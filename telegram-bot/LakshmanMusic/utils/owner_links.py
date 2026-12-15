"""
Persistent MongoDB-backed links manager for LakshmanMusic DM & group panels.
Manages the 3 configurable link buttons:
  - updates: customizable label + URL
  - support: fixed non-customizable label + URL
  - custom:  customizable label + URL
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

# Only Updates and Custom Link allow customizable button titles; Support keeps its fixed label.
CUSTOMIZABLE_LABEL_SLOTS = frozenset({"updates", "custom"})

_CACHE: Dict[str, str] = {
    "updates_url": "",
    "updates_label": DEFAULT_LABELS["updates"],
    "support_url": "",
    "support_label": DEFAULT_LABELS["support"],
    "custom_url": "",
    "custom_label": DEFAULT_LABELS["custom"],
}

_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_TME_RE = re.compile(r"^(?:t\.me|telegram\.me)/.+", re.IGNORECASE)


def slot_allows_custom_label(slot: str) -> bool:
    """Return True only for slots that allow customizable button names (updates, custom)."""
    return slot in CUSTOMIZABLE_LABEL_SLOTS


def normalize_link(raw: str) -> Optional[str]:
    """
    Normalize a user-supplied Telegram handle, invite link, or web URL.
    Returns "" when clearing/hiding ('off', 'none', 'clear', 'remove', '-').
    Returns None if the input is invalid.
    """
    value = (raw or "").strip()
    if not value:
        return None

    if value.lower() in {"off", "none", "clear", "remove", "hide", "-"}:
        return ""

    if value.startswith("@"):
        handle = value[1:].strip()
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
      - 'off' / 'clear' -> ('', default_label)
      - 'Title | https://...' -> ('https://...', 'Title') when allow_custom_label=True
        (rejected when allow_custom_label=False, e.g. for Support)
      - 'https://...' or '@handle' -> ('https://...', default_label)
    """
    text = (raw or "").strip()
    if not text:
        return None, None

    if text.lower() in {"off", "none", "clear", "remove", "hide", "-"}:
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
    """Parse link (and optional title for updates/custom only) for a specific button slot."""
    if slot not in DEFAULT_LABELS:
        raise ValueError(f"Unsupported link slot: {slot}")
    return parse_label_and_url(
        raw,
        DEFAULT_LABELS[slot],
        allow_custom_label=slot_allows_custom_label(slot),
    )


def _apply_doc(doc: Optional[Dict[str, Any]]) -> None:
    env_updates = (config.SUPPORT_CHANNEL or "").strip()
    env_support = (config.SUPPORT_CHAT or "").strip()

    doc = doc or {}
    _CACHE["updates_url"] = str(doc.get("updates_url", env_updates) or "").strip()
    _CACHE["updates_label"] = str(doc.get("updates_label") or DEFAULT_LABELS["updates"]).strip()
    _CACHE["support_url"] = str(doc.get("support_url", env_support) or "").strip()
    # Support label is strictly fixed (never customizable, even if an older DB record stored one)
    _CACHE["support_label"] = DEFAULT_LABELS["support"]
    _CACHE["custom_url"] = str(doc.get("custom_url", "") or "").strip()
    _CACHE["custom_label"] = str(doc.get("custom_label") or DEFAULT_LABELS["custom"]).strip()


async def load_owner_links() -> Dict[str, str]:
    try:
        doc = await _COLLECTION.find_one({"_id": _DOC_ID})
    except Exception:
        doc = None
    _apply_doc(doc)
    return dict(_CACHE)


def get_owner_links() -> Dict[str, str]:
    data = dict(_CACHE)
    data["support_label"] = DEFAULT_LABELS["support"]
    return data


def get_safe_support_url(bot_username: Optional[str] = None) -> str:
    links = get_owner_links()
    for key in ("support_url", "updates_url", "custom_url"):
        val = (links.get(key) or "").strip()
        if val.startswith(("http://", "https://")):
            return val
    if bot_username:
        return f"https://t.me/{bot_username}"
    return "https://t.me"


async def set_owner_link(slot: str, url: str, label: Optional[str] = None) -> Dict[str, str]:
    if slot not in DEFAULT_LABELS:
        raise ValueError(f"Unsupported link slot: {slot}")

    if slot_allows_custom_label(slot):
        clean_label = (label or DEFAULT_LABELS[slot]).strip()[:32] or DEFAULT_LABELS[slot]
    else:
        clean_label = DEFAULT_LABELS[slot]

    update_fields = {
        f"{slot}_url": url.strip(),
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
