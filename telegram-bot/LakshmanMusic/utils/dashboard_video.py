"""
Dashboard Hero Video / GIF persistence helper for LakshmanMusic Admin Panel.
Stores Telegram file_id, kind ('video' | 'animation'), and enabled state in MongoDB.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from LakshmanMusic.core.mongo import mongodb

LOGGER = logging.getLogger(__name__)

_COL = mongodb.bot_settings
_DOC_ID = "dashboard_video"
_DEFAULT_STATE: Dict[str, Any] = {
    "file_id": "",
    "kind": "video",
    "enabled": False,
}
_MEM_CACHE: Dict[str, Any] = dict(_DEFAULT_STATE)


def _normalize(raw: Dict[str, Any] | None) -> Dict[str, Any]:
    data = dict(_DEFAULT_STATE)
    if isinstance(raw, dict):
        data["file_id"] = str(raw.get("file_id") or "").strip()
        kind = str(raw.get("kind") or "video").strip().lower()
        data["kind"] = "animation" if kind == "animation" else "video"
        data["enabled"] = bool(raw.get("enabled", False))
    return data


async def get_dashboard_video() -> Dict[str, Any]:
    global _MEM_CACHE
    try:
        doc = await _COL.find_one({"_id": _DOC_ID})
        if doc:
            _MEM_CACHE = _normalize(doc)
    except Exception as exc:
        LOGGER.debug("get_dashboard_video fallback to cache: %s", exc)
    return dict(_MEM_CACHE)


async def set_dashboard_video(
    file_id: str,
    kind: str = "video",
    enabled: bool = True,
) -> Dict[str, Any]:
    global _MEM_CACHE
    clean = _normalize({"file_id": file_id, "kind": kind, "enabled": enabled})
    _MEM_CACHE = dict(clean)
    try:
        await _COL.update_one({"_id": _DOC_ID}, {"$set": clean}, upsert=True)
    except Exception as exc:
        LOGGER.warning("set_dashboard_video DB write failed: %s", exc)
    return dict(clean)


async def toggle_dashboard_video() -> Dict[str, Any]:
    cur = await get_dashboard_video()
    if not cur.get("file_id"):
        return cur
    return await set_dashboard_video(cur["file_id"], cur["kind"], not cur["enabled"])


async def clear_dashboard_video() -> Dict[str, Any]:
    global _MEM_CACHE
    clean = dict(_DEFAULT_STATE)
    _MEM_CACHE = dict(clean)
    try:
        await _COL.update_one({"_id": _DOC_ID}, {"$set": clean}, upsert=True)
    except Exception as exc:
        LOGGER.warning("clear_dashboard_video DB write failed: %s", exc)
    return dict(clean)
