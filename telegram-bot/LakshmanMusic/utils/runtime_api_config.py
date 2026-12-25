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
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

LOGGER = logging.getLogger(__name__)

_DOC_ID = "music_api_override"
_OVERRIDE: Optional[Dict[str, Any]] = None
_LOADED = False

_CLEAR_KEY_WORDS = {"none", "off", "empty", "-"}
_KEY_POOL_LOCK = threading.Lock()
_KEY_RR_INDEX = 0
# key -> monotonic timestamp until which the key is temporarily skipped after HTTP 429
_KEY_COOLDOWNS: Dict[str, float] = {}
DEFAULT_RATE_LIMIT_COOLDOWN_SEC = 60.0


def parse_api_keys(raw_keys: Any) -> List[str]:
    """Parse one or more comma-separated API keys into an ordered, deduplicated list."""
    raw = str(raw_keys or "").strip()
    if not raw or raw.lower() in _CLEAR_KEY_WORDS:
        return []
    seen = set()
    out: List[str] = []
    for part in raw.split(","):
        key = part.strip()
        if not key or key.lower() in _CLEAR_KEY_WORDS:
            continue
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def _get_active_raw_key_and_source() -> Tuple[str, str, str]:
    """Return `(api_url, raw_api_key_csv, source)` without rotating."""
    if _OVERRIDE and _OVERRIDE.get("api_url"):
        ov_url = str(_OVERRIDE.get("api_url") or "").strip().rstrip("/")
        ov_key = str(_OVERRIDE.get("api_key") or "").strip()
        if ov_url:
            return ov_url, ov_key, "custom"
    env_url, env_key = get_env_api_defaults()
    if env_url:
        return env_url, env_key, "env"
    return "", "", "none"


def clear_api_key_cooldowns() -> None:
    """Reset round-robin cursor and temporary rate-limit cooldowns."""
    global _KEY_RR_INDEX
    with _KEY_POOL_LOCK:
        _KEY_RR_INDEX = 0
        _KEY_COOLDOWNS.clear()


def mark_api_key_rate_limited(
    key: Any,
    cooldown_sec: float = DEFAULT_RATE_LIMIT_COOLDOWN_SEC,
) -> None:
    """Temporarily skip a rate-limited API key so subsequent requests rotate to another key."""
    clean = str(key or "").strip()
    if not clean:
        return
    try:
        cd = max(5.0, min(600.0, float(cooldown_sec)))
    except (TypeError, ValueError):
        cd = DEFAULT_RATE_LIMIT_COOLDOWN_SEC
    now = time.monotonic()
    with _KEY_POOL_LOCK:
        # Prune expired entries first
        for k in [k for k, exp in _KEY_COOLDOWNS.items() if exp <= now]:
            _KEY_COOLDOWNS.pop(k, None)
        _KEY_COOLDOWNS[clean] = now + cd


def _select_rotating_api_key(raw_key: str) -> str:
    """Return the next healthy API key using round-robin rotation across comma-separated keys."""
    global _KEY_RR_INDEX
    keys = parse_api_keys(raw_key)
    if not keys:
        return ""
    if len(keys) == 1:
        return keys[0]

    now = time.monotonic()
    with _KEY_POOL_LOCK:
        for k in [k for k, exp in _KEY_COOLDOWNS.items() if exp <= now]:
            _KEY_COOLDOWNS.pop(k, None)
        available = [k for k in keys if _KEY_COOLDOWNS.get(k, 0.0) <= now]
        if available:
            chosen = available[_KEY_RR_INDEX % len(available)]
            _KEY_RR_INDEX = (_KEY_RR_INDEX + 1) % 1_000_000
            return chosen
        # All keys are currently cooling down -> pick the one expiring soonest
        return min(keys, key=lambda k: _KEY_COOLDOWNS.get(k, 0.0))


def _count_cooling_keys(keys: List[str]) -> int:
    if not keys:
        return 0
    now = time.monotonic()
    with _KEY_POOL_LOCK:
        return sum(1 for k in keys if _KEY_COOLDOWNS.get(k, 0.0) > now)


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


def _mask_single_key(clean: str) -> str:
    if len(clean) <= 4:
        return "•" * len(clean)
    if len(clean) <= 8:
        return f"{clean[:1]}{'•' * (len(clean) - 2)}{clean[-1:]}"
    return f"{clean[:2]}••••••{clean[-4:]}"


def mask_api_key(key: Any) -> str:
    """Safely mask a single API key or comma-separated key pool for Telegram DM panels."""
    keys = parse_api_keys(key)
    if not keys:
        return "Not set"
    if len(keys) == 1:
        return _mask_single_key(keys[0])
    return f"{len(keys)} keys ({_mask_single_key(keys[0])} …)"


def get_active_api_key_pool() -> List[str]:
    """Return all configured API keys for the active API URL."""
    _url, raw_key, _src = _get_active_raw_key_and_source()
    return parse_api_keys(raw_key)


def get_active_api_config() -> Tuple[str, str, str]:
    """Return `(api_url, rotated_api_key, source)` where `source` is `'custom'`, `'env'`, or `'none'`."""
    url, raw_key, src = _get_active_raw_key_and_source()
    if not url:
        return "", "", "none"
    return url, _select_rotating_api_key(raw_key), src


def get_active_api_url() -> str:
    url, _raw_key, _src = _get_active_raw_key_and_source()
    return url


def get_active_api_key() -> str:
    _url, key, _src = get_active_api_config()
    return key


def get_api_status_snapshot() -> Dict[str, Any]:
    """Return a safe, masked snapshot for the `/admin` DM panel."""
    env_url, env_key = get_env_api_defaults()
    active_url, active_raw_key, source = _get_active_raw_key_and_source()
    active_keys = parse_api_keys(active_raw_key)
    env_keys = parse_api_keys(env_key)
    return {
        "source": source,
        "is_override": source == "custom",
        "active_url": active_url or "Not set",
        "active_key_masked": mask_api_key(active_raw_key),
        "active_key_count": len(active_keys),
        "active_cooldown_count": _count_cooling_keys(active_keys),
        "env_url": env_url or "Not set",
        "env_key_masked": mask_api_key(env_key),
        "env_key_count": len(env_keys),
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
            norm_keys = ",".join(parse_api_keys(doc.get("api_key")))
            _OVERRIDE = {
                "api_url": normalize_api_url(doc.get("api_url")),
                "api_key": norm_keys,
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
    """Validate, persist, and activate a new custom Music API URL + key(s) live (zero restart)."""
    global _OVERRIDE
    norm_url = normalize_api_url(raw_url)
    if not norm_url:
        return {"ok": False, "error": "Invalid API URL. Must start with http:// or https://"}

    raw_text = str(raw_key or "").strip()
    if not raw_text or raw_text.lower() in _CLEAR_KEY_WORDS:
        clean_key = ""
    else:
        keys = parse_api_keys(raw_text)
        if not keys:
            return {"ok": False, "error": "No valid API key found. Send key1,key2 or none."}
        for k in keys:
            if re.search(r"\s", k):
                return {"ok": False, "error": "API Keys cannot contain spaces or line breaks."}
        clean_key = ",".join(keys)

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
    clear_api_key_cooldowns()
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
    clear_api_key_cooldowns()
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
    keys = parse_api_keys(key)
    probe_key = keys[0] if keys else ""
    try:
        import httpx

        params = {"api_key": probe_key} if probe_key else None
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(norm_url, params=params)
            if 200 <= resp.status_code < 500:
                return True, f"HTTP {resp.status_code}"
            return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, type(exc).__name__
