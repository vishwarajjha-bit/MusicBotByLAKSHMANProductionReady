"""
Dynamic Runtime Music API Configuration (MongoDB + Memory Mirror, .env Default).

Allows Owner and Sudo users to switch the active Music Extraction & Autoplay API
(`API_URL` + `API_KEY`) live from the `/admin` DM panel with zero restart, and
reset back to the `.env` defaults in a single tap.
"""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

LOGGER = logging.getLogger(__name__)

_DOC_ID = "music_api_override"
_OVERRIDE: Optional[Dict[str, Any]] = None
_LOADED = False


def get_env_api_defaults() -> Tuple[str, str]:
    """Return `(API_URL, API_KEY)` strictly from environment / `config.py`."""
    url = (os.getenv("API_URL") or "").strip().rstrip("/")
    key = (os.getenv("API_KEY") or "").strip()
    if not url or not key:
        try:
            import config as bot_config

            if not url:
                url = str(getattr(bot_config, "API_URL", "") or "").strip().rstrip("/")
            if not key:
                key = str(getattr(bot_config, "API_KEY", "") or "").strip()
        except Exception:
            pass
    if url and not url.startswith(("http://", "https://")):
        url = ""
    return url, key


def normalize_api_url(raw_url: Any) -> Optional[str]:
    """Validate and normalize an API base URL (http/https only, no query/fragment)."""
    cleaned = str(raw_url or "").strip()
    if not cleaned:
        return None
    cleaned = cleaned.split("#", 1)[0].split("?", 1)[0].strip().rstrip("/")
    if not cleaned.startswith(("http://", "https://")):
        return None
    try:
        parsed = urlparse(cleaned)
        if not parsed.netloc or " " in cleaned:
            return None
        if parsed.scheme not in ("http", "https"):
            return None
    except Exception:
        return None
    return cleaned


def mask_api_key(key: Any) -> str:
    """Safely mask an API key for display in Telegram DM panels."""
    clean = str(key or "").strip()
    if not clean:
        return "Not set"
    if len(clean) <= 4:
        return "•" * len(clean)
    if len(clean) <= 8:
        return f"{clean[:1]}{'•' * (len(clean) - 2)}{clean[-1:]}"
    return f"{clean[:2]}••••••{clean[-4:]}"


def get_active_api_config() -> Tuple[str, str, str]:
    """Return `(api_url, api_key, source)` where `source` is `'custom'`, `'env'`, or `'none'`."""
    if _OVERRIDE and _OVERRIDE.get("api_url"):
        ov_url = str(_OVERRIDE.get("api_url") or "").strip().rstrip("/")
        ov_key = str(_OVERRIDE.get("api_key") or "").strip()
        if ov_url:
            return ov_url, ov_key, "custom"
    env_url, env_key = get_env_api_defaults()
    if env_url:
        return env_url, env_key, "env"
    return "", "", "none"


def get_active_api_url() -> str:
    url, _key, _src = get_active_api_config()
    return url


def get_active_api_key() -> str:
    _url, key, _src = get_active_api_config()
    return key


def get_api_status_snapshot() -> Dict[str, Any]:
    """Return a safe, masked snapshot for the `/admin` DM panel."""
    env_url, env_key = get_env_api_defaults()
    active_url, active_key, source = get_active_api_config()
    return {
        "source": source,
        "is_override": source == "custom",
        "active_url": active_url or "Not set",
        "active_key_masked": mask_api_key(active_key),
        "env_url": env_url or "Not set",
        "env_key_masked": mask_api_key(env_key),
        "updated_by": _OVERRIDE.get("updated_by") if _OVERRIDE else None,
        "updated_at": _OVERRIDE.get("updated_at") if _OVERRIDE else None,
    }


def _get_settings_col():
    from LakshmanMusic.core.mongo import mongodb

    return mongodb.runtime_settings


async def load_runtime_api_config() -> None:
    """Load persisted Music API override from MongoDB into memory at bot startup."""
    global _OVERRIDE, _LOADED
    try:
        col = _get_settings_col()
        doc = await col.find_one({"_id": _DOC_ID})
        if isinstance(doc, dict) and normalize_api_url(doc.get("api_url")):
            _OVERRIDE = {
                "api_url": normalize_api_url(doc.get("api_url")),
                "api_key": str(doc.get("api_key") or "").strip(),
                "updated_by": doc.get("updated_by"),
                "updated_at": doc.get("updated_at"),
            }
        else:
            _OVERRIDE = None
    except Exception as exc:
        LOGGER.warning("Failed to load runtime Music API override: %s", exc)
    finally:
        _LOADED = True


async def set_custom_api_config(
    raw_url: str,
    raw_key: str,
    *,
    updated_by: Optional[int] = None,
) -> Dict[str, Any]:
    """Validate, persist, and activate a new custom Music API URL + Key live (zero restart)."""
    global _OVERRIDE
    norm_url = normalize_api_url(raw_url)
    if not norm_url:
        return {"ok": False, "error": "Invalid API URL. Must start with http:// or https://"}
    clean_key = str(raw_key or "").strip()
    if clean_key.lower() in ("none", "off", "empty", "-"):
        clean_key = ""
    if clean_key and re.search(r"\s", clean_key):
        return {"ok": False, "error": "API Key cannot contain spaces or line breaks."}

    now_ts = int(time.time())
    doc = {
        "_id": _DOC_ID,
        "api_url": norm_url,
        "api_key": clean_key,
        "updated_by": int(updated_by) if updated_by else None,
        "updated_at": now_ts,
    }
    _OVERRIDE = {
        "api_url": norm_url,
        "api_key": clean_key,
        "updated_by": doc["updated_by"],
        "updated_at": now_ts,
    }
    try:
        col = _get_settings_col()
        await col.update_one({"_id": _DOC_ID}, {"$set": doc}, upsert=True)
    except Exception as exc:
        LOGGER.warning("Could not persist runtime API override to MongoDB: %s", exc)
        return {"ok": True, "warning": "Active in memory, but MongoDB save failed.", **get_api_status_snapshot()}
    return {"ok": True, **get_api_status_snapshot()}


async def reset_api_config_to_env() -> Dict[str, Any]:
    """Delete custom override and immediately switch back to `.env` default API settings."""
    global _OVERRIDE
    _OVERRIDE = None
    try:
        col = _get_settings_col()
        await col.delete_one({"_id": _DOC_ID})
    except Exception as exc:
        LOGGER.warning("Could not delete runtime API override from MongoDB: %s", exc)
    return {"ok": True, **get_api_status_snapshot()}


async def probe_api_health(url: str, key: str = "", timeout: float = 6.0) -> Tuple[bool, str]:
    """Lightweight connectivity probe when saving a custom API URL from `/admin`."""
    norm_url = normalize_api_url(url)
    if not norm_url:
        return False, "Invalid URL"
    try:
        import httpx

        params = {"api_key": key} if key else None
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(norm_url, params=params)
            if 200 <= resp.status_code < 500:
                return True, f"HTTP {resp.status_code}"
            return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, type(exc).__name__
