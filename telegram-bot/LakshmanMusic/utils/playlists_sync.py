"""
Cloud-synced playlist persistence & queueing helpers for LakshmanMusic + Ondine Mini App.

Features:
- User Recents playlist: auto-tracks every song a user requests (max 10, FIFO eviction from tail).
- Group Recents playlist: auto-tracks every song played in a group (max 15, FIFO eviction from tail).
- Cross-device Custom Playlists: synced between Telegram Bot (MongoDB) and Mini App Server.
- Shareable Playlist Links (`https://t.me/<bot>?start=pl_<id>`): playable in ANY group via `/play <link>`.
"""

import asyncio
import hashlib
import html
import logging
import os
import re
import secrets
import time
from typing import Any, Dict, List, Optional

import httpx

USER_RECENTS_LIMIT = 10
GROUP_RECENTS_LIMIT = 15
MAX_SAVED_TRACKS = 200
MAX_CUSTOM_PLAYLISTS = 25
MAX_CUSTOM_TRACKS = 50

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_BARE_PL_TOKEN_RE = re.compile(r"^pl_([A-Za-z0-9_-]{6,24})$")
_PARAM_PL_RE = re.compile(
    r"(?:[?&](?:start|startapp|pl)=)(?:pl_)?([A-Za-z0-9_-]{6,24})(?:[&#\s]|$)",
    re.IGNORECASE,
)
_PATH_PL_RE = re.compile(
    r"/pl/(?:pl_)?([A-Za-z0-9_-]{6,24})(?:[/?#\s]|$)",
    re.IGNORECASE,
)


def normalize_track_key(vidid: Any, title: Any) -> str:
    clean_vid = str(vidid or "").strip()
    if clean_vid.startswith("yt-"):
        clean_vid = clean_vid[3:]
    if re.match(r"^[A-Za-z0-9_-]{8,20}$", clean_vid):
        return f"vid:{clean_vid}"
    clean_title = re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()
    return f"title:{clean_title[:80]}"


def sanitize_playlist_track(raw: Any, now_ms: Optional[int] = None) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title") or "").strip()[:160]
    if not title:
        return None
    raw_vid = str(raw.get("vidid") or raw.get("id") or "").strip()[:80]
    clean_vid = raw_vid[3:] if raw_vid.startswith("yt-") else raw_vid
    if not clean_vid or clean_vid in ("telegram", "soundcloud", "index_url"):
        fallback = hashlib.sha1(title.lower().encode("utf-8")).hexdigest()[:12]
        vidid = clean_vid or fallback
    else:
        vidid = clean_vid
    track_id = str(raw.get("id") or f"yt-{vidid}").strip()[:96]
    artist = str(raw.get("artist") or "Requested Track").strip()[:120] or "Requested Track"

    dur_raw = raw.get("duration")
    if dur_raw is None:
        dur_raw = raw.get("seconds")
    try:
        duration = max(0, min(43200, int(dur_raw or 0)))
    except (TypeError, ValueError):
        duration = 0

    cover_raw = str(raw.get("coverUrl") or raw.get("thumb") or "").strip()[:500]
    if re.match(r"^https?://", cover_raw, re.IGNORECASE):
        cover_url = cover_raw
    elif _YT_ID_RE.match(vidid):
        cover_url = f"https://i.ytimg.com/vi/{vidid}/hqdefault.jpg"
    else:
        cover_url = ""

    stream_type = "video" if str(raw.get("streamType") or raw.get("streamtype") or "").lower() == "video" else "audio"
    ts = int(now_ms if now_ms is not None else time.time() * 1000)

    return {
        "id": track_id,
        "vidid": vidid,
        "title": title,
        "artist": artist,
        "duration": duration,
        "coverUrl": cover_url,
        "streamType": stream_type,
        "addedAt": int(raw.get("addedAt") or ts),
    }


def push_recent_track(
    existing: List[Dict[str, Any]],
    incoming: Dict[str, Any],
    limit: int,
) -> List[Dict[str, Any]]:
    """Prepend `incoming` (deduplicated) and evict oldest entries at the tail beyond `limit`."""
    safe_limit = max(1, int(limit))
    clean_incoming = sanitize_playlist_track(incoming)
    if not clean_incoming:
        return list(existing)[:safe_limit]
    key = normalize_track_key(clean_incoming["vidid"], clean_incoming["title"])
    deduped = [
        item
        for item in (existing or [])
        if normalize_track_key(item.get("vidid"), item.get("title")) != key
    ]
    return [clean_incoming, *deduped][:safe_limit]


def toggle_saved_track_list(
    existing: List[Dict[str, Any]],
    incoming: Dict[str, Any],
    limit: int = MAX_SAVED_TRACKS,
) -> tuple[bool, List[Dict[str, Any]]]:
    """Toggle `incoming` in a user's Saved tracks list (deduped by vidid/title, newest first)."""
    safe_limit = max(1, int(limit))
    clean_incoming = sanitize_playlist_track(incoming)
    current = list(existing or [])
    if not clean_incoming:
        return False, current[:safe_limit]
    key = normalize_track_key(clean_incoming["vidid"], clean_incoming["title"])
    already = any(
        normalize_track_key(item.get("vidid"), item.get("title")) == key
        or str(item.get("id") or "") == clean_incoming["id"]
        for item in current
    )
    if already:
        updated = [
            item
            for item in current
            if normalize_track_key(item.get("vidid"), item.get("title")) != key
            and str(item.get("id") or "") != clean_incoming["id"]
        ]
        return False, updated[:safe_limit]
    return True, [clean_incoming, *current][:safe_limit]


def extract_ondine_playlist_id(raw_text: Any) -> Optional[str]:
    """Extract share ID from `pl_<id>`, `?start=pl_<id>`, `?startapp=pl_<id>`, `?pl=<id>`, or `/pl/<id>`."""
    text = str(raw_text or "").strip()
    if not text:
        return None
    m = _BARE_PL_TOKEN_RE.match(text)
    if m:
        return m.group(1)
    m = _PARAM_PL_RE.search(text)
    if m:
        return m.group(1)
    m = _PATH_PL_RE.search(text)
    if m:
        return m.group(1)
    return None


def build_playlist_share_link(share_id: str, bot_username: str = "") -> Dict[str, str]:
    clean_id = str(share_id or "").strip()
    if clean_id.startswith("pl_"):
        clean_id = clean_id[3:]
    token = f"pl_{clean_id}"
    bot = str(bot_username or "").strip().lstrip("@")
    link = f"https://t.me/{bot}?start={token}" if bot else f"https://t.me/ondine?start={token}"
    return {
        "token": token,
        "telegramLink": link,
        "playCommand": f"/play {link}",
    }


def build_playlist_miniapp_url(
    share_id: str,
    *,
    bot_username: str = "",
    mini_app_short_name: str = "",
    mini_app_url: str = "",
    for_webapp_button: bool = False,
) -> Optional[str]:
    """Build the native Personal Mode Mini App URL for a shared playlist (`pl_<id>`)."""
    clean_id = str(share_id or "").strip()
    if not clean_id:
        return None
    if clean_id.startswith("pl_"):
        clean_id = clean_id[3:]
    token = f"pl_{clean_id}"
    base_url = str(mini_app_url or "").strip().rstrip("/")
    bot = str(bot_username or "").strip().lstrip("@")
    short = str(mini_app_short_name or "").strip().strip("/")

    if for_webapp_button and base_url.startswith(("https://", "http://")):
        sep = "&" if "?" in base_url else "?"
        return f"{base_url}{sep}pl={token}"
    if bot and short:
        return f"https://t.me/{bot}/{short}?startapp={token}"
    if base_url.startswith(("https://", "http://")):
        sep = "&" if "?" in base_url else "?"
        return f"{base_url}{sep}pl={token}"
    if bot:
        return f"https://t.me/{bot}?start={token}"
    return None


def is_vc_playlist_admin_status(
    user_id: Optional[int],
    *,
    owner_id: Optional[int] = None,
    sudoers: Optional[Any] = None,
    member_status: Optional[str] = None,
    is_auth_user: bool = False,
    is_anonymous_group_admin: bool = False,
) -> bool:
    """Pure decision helper: only Group Admins, Auth Users, Sudoers, or Bot Owner may queue full playlists into VC."""
    if is_anonymous_group_admin:
        return True
    if not user_id or int(user_id) <= 0:
        return False
    uid = int(user_id)
    if owner_id is not None and uid == int(owner_id):
        return True
    if sudoers and uid in sudoers:
        return True
    if is_auth_user:
        return True
    status_norm = str(member_status or "").strip().lower()
    if "." in status_norm:
        status_norm = status_norm.rsplit(".", 1)[-1]
    return status_norm in ("administrator", "owner", "creator")


async def can_queue_playlist_in_vc(
    client: Any,
    chat_id: int,
    user_id: Optional[int],
    *,
    sender_chat_id: Optional[int] = None,
) -> bool:
    """Verify whether `user_id` is allowed to directly play/queue a full playlist into a Group VC."""
    if sender_chat_id is not None and int(sender_chat_id) == int(chat_id):
        return True
    if not user_id:
        return False
    try:
        import config
        from LakshmanMusic.misc import SUDOERS

        owner_id = getattr(config, "OWNER_ID", None)
        sudoers = SUDOERS
    except Exception:
        owner_id = None
        sudoers = set()

    if is_vc_playlist_admin_status(user_id, owner_id=owner_id, sudoers=sudoers):
        return True

    # Check group Auth Users list
    is_auth = False
    try:
        from LakshmanMusic.utils.database import get_authuser_names
        from LakshmanMusic.utils.formatters import int_to_alpha

        auth_names = await get_authuser_names(int(chat_id))
        if auth_names and await int_to_alpha(int(user_id)) in auth_names:
            is_auth = True
    except Exception:
        is_auth = False

    if is_auth:
        return True

    # Check live Telegram group admin status
    member_status = ""
    try:
        member = await client.get_chat_member(int(chat_id), int(user_id))
        member_status = str(getattr(member, "status", "") or "")
    except Exception:
        member_status = ""

    return is_vc_playlist_admin_status(
        user_id,
        owner_id=owner_id,
        sudoers=sudoers,
        member_status=member_status,
        is_auth_user=is_auth,
    )


def _fmt_dur(seconds: Any) -> str:
    try:
        sec = max(0, int(seconds or 0))
    except (TypeError, ValueError):
        sec = 0
    if sec <= 0:
        return "03:00"
    mins, rem = divmod(sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{rem:02d}"
    return f"{mins:02d}:{rem:02d}"


def format_playlist_card_html(
    title: str,
    kind_label: str,
    tracks: List[Dict[str, Any]],
    share_link: Optional[str] = None,
    max_items: int = 15,
) -> str:
    safe_title = html.escape(str(title or "Playlist"))
    safe_kind = html.escape(str(kind_label or "Playlist"))
    count = len(tracks)
    lines = [
        f"🎵 <b>{safe_title}</b>",
        f"📂 <b>Tʏᴘᴇ :</b> {safe_kind} ({count} {'track' if count == 1 else 'tracks'})",
        "",
    ]
    if not tracks:
        lines.append("<i>Nᴏ sᴏɴɢs sᴀᴠᴇᴅ ʏᴇᴛ.</i>")
    else:
        for idx, tr in enumerate(tracks[:max_items], start=1):
            t_title = html.escape(str(tr.get("title") or "Track")[:42])
            t_dur = _fmt_dur(tr.get("duration"))
            lines.append(f"<b>{idx}.</b> {t_title} <code>[{t_dur}]</code>")
        if count > max_items:
            lines.append(f"<i>… ᴀɴᴅ {count - max_items} ᴍᴏʀᴇ sᴏɴɢs</i>")

    if share_link:
        safe_link = html.escape(share_link)
        lines.extend(
            [
                "",
                "🔗 <b>Pʟᴀʏ ɪɴ ᴀɴʏ ɢʀᴏᴜᴘ :</b>",
                f"<code>/play {safe_link}</code>",
            ]
        )

    return f"<blockquote>" + "\n".join(lines) + "</blockquote>"


# ── Database + Mini App Bridge Sync Layer ─────────────────────────────────────


def _get_bridge_config() -> tuple[str, Dict[str, str]]:
    try:
        import config

        url = str(getattr(config, "MINI_APP_SERVER_URL", "") or "").rstrip("/")
        secret = str(getattr(config, "BOT_BRIDGE_SECRET", "") or "")
    except Exception:
        url = ""
        secret = ""
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["x-bot-secret"] = secret
    return url, headers


def _get_mongo_collections():
    from LakshmanMusic.core.mongo import mongodb

    return (
        mongodb.user_recents,
        mongodb.group_recents,
        mongodb.user_custom_playlists,
        mongodb.shared_playlists,
    )


async def record_vc_song_request(
    chat_id: int,
    user_id: Optional[int],
    track: Dict[str, Any],
    group_title: Optional[str] = None,
) -> None:
    """Record a song request into User Recents (max 10) and Group Recents (max 15)."""
    clean_track = sanitize_playlist_track(track)
    if not clean_track:
        return

    resolved_group_title = (group_title or "").strip()
    if not resolved_group_title and chat_id:
        try:
            from LakshmanMusic import app

            chat_obj = await app.get_chat(int(chat_id))
            resolved_group_title = str(getattr(chat_obj, "title", "") or "").strip()
        except Exception:
            resolved_group_title = ""

    # 1. Persist in MongoDB (resilient local bot storage)
    try:
        user_col, group_col, _, _ = _get_mongo_collections()
        now_ms = int(time.time() * 1000)

        if user_id and int(user_id) > 0:
            uid = int(user_id)
            doc = await user_col.find_one({"user_id": uid}) or {}
            updated_user = push_recent_track(doc.get("tracks", []), clean_track, USER_RECENTS_LIMIT)
            await user_col.update_one(
                {"user_id": uid},
                {"$set": {"user_id": uid, "tracks": updated_user, "updated_at": now_ms}},
                upsert=True,
            )

        if chat_id:
            cid = int(chat_id)
            gdoc = await group_col.find_one({"chat_id": cid}) or {}
            updated_group = push_recent_track(gdoc.get("tracks", []), clean_track, GROUP_RECENTS_LIMIT)
            title_to_save = resolved_group_title or gdoc.get("group_title") or f"Group {cid}"
            await group_col.update_one(
                {"chat_id": cid},
                {
                    "$set": {
                        "chat_id": cid,
                        "group_title": title_to_save,
                        "tracks": updated_group,
                        "updated_at": now_ms,
                    }
                },
                upsert=True,
            )
        if chat_id and user_id and int(user_id) > 0:
            cid = int(chat_id)
            uid = int(user_id)
            from LakshmanMusic.core.mongo import mongodb

            gur_col = mongodb.group_user_recents
            gur_doc = await gur_col.find_one({"chat_id": cid, "user_id": uid}) or {}
            updated_gur = push_recent_track(
                gur_doc.get("tracks", []), clean_track, USER_RECENTS_LIMIT
            )
            title_to_save = resolved_group_title or gur_doc.get("group_title") or f"Group {cid}"
            await gur_col.update_one(
                {"chat_id": cid, "user_id": uid},
                {
                    "$set": {
                        "chat_id": cid,
                        "user_id": uid,
                        "group_title": title_to_save,
                        "tracks": updated_gur,
                        "updated_at": now_ms,
                    }
                },
                upsert=True,
            )
    except Exception as exc:
        logging.debug("MongoDB recents update skipped: %s", exc)

    # 2. Sync with Mini App Server so cross-device Mini App Crate reflects it immediately
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{server_url}/api/bot/playlists/record",
                    json={
                        "userId": int(user_id) if user_id and int(user_id) > 0 else None,
                        "chatId": str(chat_id) if chat_id else None,
                        "groupTitle": resolved_group_title or None,
                        "track": clean_track,
                    },
                    headers=headers,
                )
                if resp.status_code >= 400:
                    logging.warning(
                        "MiniApp playlist record sync returned HTTP %s", resp.status_code
                    )
        except Exception as exc:
            logging.warning("MiniApp playlist record sync failed: %s", exc)


async def get_user_recents(user_id: int) -> List[Dict[str, Any]]:
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{server_url}/api/bot/playlists/user/{int(user_id)}",
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    tracks = data.get("userRecents") or []
                    if tracks:
                        return tracks[:USER_RECENTS_LIMIT]
        except Exception:
            pass
    try:
        user_col, _, _, _ = _get_mongo_collections()
        doc = await user_col.find_one({"user_id": int(user_id)})
        if doc and isinstance(doc.get("tracks"), list):
            return doc["tracks"][:USER_RECENTS_LIMIT]
    except Exception:
        pass
    return []


async def toggle_user_saved_track(
    user_id: int,
    track: Dict[str, Any],
) -> Dict[str, Any]:
    """Toggle a track in the user's personal Saved list (MongoDB `user_saved_tracks` + Mini App bridge)."""
    if not user_id or int(user_id) <= 0:
        return {"ok": False, "saved": False, "error": "Invalid user."}
    clean_track = sanitize_playlist_track(track)
    if not clean_track:
        return {"ok": False, "saved": False, "error": "Track unavailable."}

    uid = int(user_id)
    now_ms = int(time.time() * 1000)
    saved: Optional[bool] = None
    count = 0

    # 1. Persist authoritatively in shared MongoDB `user_saved_tracks`
    try:
        from LakshmanMusic.core.mongo import mongodb

        saved_col = mongodb.user_saved_tracks
        doc = await saved_col.find_one({"user_id": uid}) or {}
        saved, updated_tracks = toggle_saved_track_list(
            doc.get("tracks", []), clean_track, MAX_SAVED_TRACKS
        )
        count = len(updated_tracks)
        await saved_col.update_one(
            {"user_id": uid},
            {"$set": {"user_id": uid, "tracks": updated_tracks, "updated_at": now_ms}},
            upsert=True,
        )
    except Exception as exc:
        logging.debug("MongoDB user_saved_tracks update skipped: %s", exc)

    # 2. Notify Mini App server idempotently so live Crate Saved tab updates immediately
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            mode = "toggle" if saved is None else ("add" if saved else "remove")
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{server_url}/api/bot/playlists/saved/toggle",
                    json={"userId": uid, "track": clean_track, "mode": mode},
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json() or {}
                    if saved is None:
                        saved = bool(data.get("saved", True))
                    count = int(data.get("savedCount", count))
        except Exception as exc:
            logging.debug("MiniApp saved track sync skipped: %s", exc)

    if saved is None:
        return {"ok": False, "saved": False, "error": "Could not save track right now."}

    return {"ok": True, "saved": saved, "count": count, "track": clean_track}


async def get_group_recents(chat_id: int) -> Dict[str, Any]:
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{server_url}/api/bot/playlists/group/{int(chat_id)}",
                    headers=headers,
                )
                if resp.status_code == 200:
                    gr = (resp.json() or {}).get("groupRecents")
                    if isinstance(gr, dict) and gr.get("tracks"):
                        return {
                            "chat_id": int(chat_id),
                            "group_title": gr.get("groupTitle") or "Group Recents",
                            "tracks": gr["tracks"][:GROUP_RECENTS_LIMIT],
                        }
        except Exception:
            pass
    try:
        _, group_col, _, _ = _get_mongo_collections()
        doc = await group_col.find_one({"chat_id": int(chat_id)})
        if doc:
            return {
                "chat_id": int(chat_id),
                "group_title": doc.get("group_title") or "Group Recents",
                "tracks": (doc.get("tracks") or [])[:GROUP_RECENTS_LIMIT],
            }
    except Exception:
        pass
    return {"chat_id": int(chat_id), "group_title": "Group Recents", "tracks": []}


async def list_user_custom_playlists(user_id: int) -> List[Dict[str, Any]]:
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{server_url}/api/bot/playlists/user/{int(user_id)}",
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    pls = data.get("customPlaylists")
                    if isinstance(pls, list):
                        return pls
        except Exception:
            pass
    try:
        _, _, custom_col, _ = _get_mongo_collections()
        doc = await custom_col.find_one({"user_id": int(user_id)})
        if doc and isinstance(doc.get("playlists"), list):
            return doc["playlists"]
    except Exception:
        pass
    return []


async def create_user_custom_playlist(user_id: int, name: str) -> Dict[str, Any]:
    clean_name = str(name or "").strip()[:48]
    if len(clean_name) < 2:
        return {"ok": False, "error": "Playlist name must be at least 2 characters."}

    playlist_obj = None
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{server_url}/api/bot/playlists/custom",
                    json={"userId": int(user_id), "op": "create", "name": clean_name},
                    headers=headers,
                )
                data = resp.json()
                if resp.status_code == 200 and data.get("ok"):
                    playlist_obj = data.get("playlist")
                elif data.get("error"):
                    return {"ok": False, "error": data["error"]}
        except Exception:
            pass

    if playlist_obj is None:
        playlist_obj = {
            "id": f"cpl_{secrets.token_urlsafe(7)[:10]}",
            "ownerId": f"tg_{int(user_id)}",
            "name": clean_name,
            "description": "Personal cloud playlist",
            "tracks": [],
            "createdAt": time.strftime("%Y-%m-%d"),
            "updatedAt": int(time.time() * 1000),
        }

    try:
        _, _, custom_col, _ = _get_mongo_collections()
        doc = await custom_col.find_one({"user_id": int(user_id)}) or {}
        existing = doc.get("playlists") or []
        if any(str(p.get("name", "")).lower() == clean_name.lower() for p in existing):
            return {"ok": False, "error": "A playlist with this name already exists."}
        if len(existing) >= MAX_CUSTOM_PLAYLISTS:
            return {"ok": False, "error": f"Maximum {MAX_CUSTOM_PLAYLISTS} custom playlists reached."}
        existing = [playlist_obj, *existing]
        await custom_col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"user_id": int(user_id), "playlists": existing}},
            upsert=True,
        )
    except Exception:
        pass

    return {"ok": True, "playlist": playlist_obj}


async def add_track_to_user_custom_playlist(
    user_id: int,
    playlist_name_or_id: str,
    track: Dict[str, Any],
) -> Dict[str, Any]:
    clean_track = sanitize_playlist_track(track)
    if not clean_track:
        return {"ok": False, "error": "Invalid track."}

    pls = await list_user_custom_playlists(user_id)
    needle = str(playlist_name_or_id or "").strip().lower()
    target = next(
        (
            p
            for p in pls
            if str(p.get("id", "")).lower() == needle or str(p.get("name", "")).lower() == needle
        ),
        None,
    )
    if not target:
        return {"ok": False, "error": f"Playlist '{playlist_name_or_id}' not found."}

    pid = str(target["id"])
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{server_url}/api/bot/playlists/custom",
                    json={"userId": int(user_id), "op": "add", "playlistId": pid, "track": clean_track},
                    headers=headers,
                )
                data = resp.json()
                if resp.status_code == 200 and data.get("ok"):
                    target = data.get("playlist") or target
                elif data.get("error"):
                    return {"ok": False, "error": data["error"]}
        except Exception:
            pass

    try:
        _, _, custom_col, _ = _get_mongo_collections()
        doc = await custom_col.find_one({"user_id": int(user_id)}) or {}
        existing = doc.get("playlists") or pls
        updated_list = []
        for p in existing:
            if p.get("id") == pid:
                tracks = list(p.get("tracks") or [])
                key = normalize_track_key(clean_track["vidid"], clean_track["title"])
                if not any(normalize_track_key(t.get("vidid"), t.get("title")) == key for t in tracks):
                    if len(tracks) >= MAX_CUSTOM_TRACKS:
                        return {"ok": False, "error": f"Playlist limit is {MAX_CUSTOM_TRACKS} songs."}
                    tracks.append(clean_track)
                p = {**p, "tracks": tracks, "updatedAt": int(time.time() * 1000)}
                target = p
            updated_list.append(p)
        await custom_col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"user_id": int(user_id), "playlists": updated_list}},
            upsert=True,
        )
    except Exception:
        pass

    return {"ok": True, "playlist": target}


async def delete_user_custom_playlist(user_id: int, playlist_name_or_id: str) -> Dict[str, Any]:
    pls = await list_user_custom_playlists(user_id)
    needle = str(playlist_name_or_id or "").strip().lower()
    target = next(
        (
            p
            for p in pls
            if str(p.get("id", "")).lower() == needle or str(p.get("name", "")).lower() == needle
        ),
        None,
    )
    if not target:
        return {"ok": False, "error": f"Playlist '{playlist_name_or_id}' not found."}

    pid = str(target["id"])
    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(
                    f"{server_url}/api/bot/playlists/custom",
                    json={"userId": int(user_id), "op": "delete", "playlistId": pid},
                    headers=headers,
                )
        except Exception:
            pass

    try:
        _, _, custom_col, _ = _get_mongo_collections()
        doc = await custom_col.find_one({"user_id": int(user_id)}) or {}
        existing = [p for p in (doc.get("playlists") or []) if p.get("id") != pid]
        await custom_col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"user_id": int(user_id), "playlists": existing}},
            upsert=True,
        )
    except Exception:
        pass

    return {"ok": True, "name": target.get("name", pid)}


async def create_shared_playlist(
    *,
    kind: str,
    name: str,
    owner_name: str,
    tracks: List[Dict[str, Any]],
    user_id: Optional[int] = None,
    playlist_id: Optional[str] = None,
    chat_id: Optional[int] = None,
    bot_username: str = "",
) -> Dict[str, Any]:
    clean_tracks = [t for t in (sanitize_playlist_track(x) for x in (tracks or [])) if t]
    if not clean_tracks:
        return {"ok": False, "error": "Playlist is empty. Add at least 1 song before sharing."}

    server_url, headers = _get_bridge_config()
    shared_record = None
    urls = None

    if server_url:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    f"{server_url}/api/bot/playlists/share",
                    json={
                        "kind": kind,
                        "name": name,
                        "ownerName": owner_name,
                        "userId": user_id,
                        "playlistId": playlist_id,
                        "chatId": str(chat_id) if chat_id else None,
                        "tracks": clean_tracks,
                        "botUsername": bot_username,
                    },
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("ok") and data.get("shared"):
                        shared_record = data["shared"]
                        urls = {
                            "token": data.get("token") or shared_record.get("token"),
                            "telegramLink": data.get("telegramLink"),
                            "playCommand": data.get("playCommand"),
                        }
        except Exception as exc:
            logging.debug("MiniApp share creation skipped: %s", exc)

    if shared_record is None:
        share_id = re.sub(r"[^A-Za-z0-9_-]", "", secrets.token_urlsafe(8))[:10]
        urls = build_playlist_share_link(share_id, bot_username)
        shared_record = {
            "id": share_id,
            "token": urls["token"],
            "kind": kind,
            "name": name,
            "ownerName": owner_name,
            "ownerId": f"tg_{user_id}" if user_id else None,
            "sourcePlaylistId": playlist_id,
            "sourceChatId": str(chat_id) if chat_id else None,
            "tracks": clean_tracks,
            "createdAt": int(time.time() * 1000),
        }

    try:
        _, _, _, shared_col = _get_mongo_collections()
        await shared_col.update_one(
            {"id": shared_record["id"]},
            {"$set": shared_record},
            upsert=True,
        )
    except Exception:
        pass

    return {"ok": True, "shared": shared_record, **(urls or build_playlist_share_link(shared_record["id"], bot_username))}


async def resolve_shared_playlist(raw_input: str) -> Optional[Dict[str, Any]]:
    share_id = extract_ondine_playlist_id(raw_input)
    if not share_id:
        return None

    server_url, headers = _get_bridge_config()
    if server_url:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(
                    f"{server_url}/api/playlists/shared/{share_id}",
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("ok") and isinstance(data.get("shared"), dict):
                        return data["shared"]
        except Exception as exc:
            logging.debug("MiniApp shared playlist lookup skipped: %s", exc)

    try:
        _, _, _, shared_col = _get_mongo_collections()
        doc = await shared_col.find_one({"id": share_id})
        if doc:
            doc.pop("_id", None)
            return doc
    except Exception:
        pass
    return None


async def enqueue_playlist_tracks_to_vc(
    *,
    chat_id: int,
    original_chat_id: int,
    tracks: List[Dict[str, Any]],
    playlist_name: str,
    requester_name: str,
    requester_id: int,
    video: bool = False,
    status_msg: Any = None,
) -> Dict[str, Any]:
    """Queue ALL tracks from a playlist into a group's active or idle Voice Chat.

    - If VC is idle: starts track #1 via Lakshman.join_call and appends tracks #2..#N to `db[chat_id]`.
    - If VC is already active: appends tracks #1..#N to `db[chat_id]`.
    - Immediately calls `sync_chat_state(chat_id)` so `/queue` and the Mini App Queue show the full playlist.
    """
    from LakshmanMusic import YouTube
    from LakshmanMusic.core.call import Lakshman
    from LakshmanMusic.misc import db
    from LakshmanMusic.utils.autoplay_prefetch import (
        clear_preloaded_autoplay,
        schedule_next_preload,
    )
    from LakshmanMusic.utils.database import set_autoplay
    from LakshmanMusic.utils.formatters import check_duration, seconds_to_min
    from LakshmanMusic.utils.miniapp_bridge import (
        _get_strings,
        _send_now_playing_card,
        _send_text_safe,
        sync_chat_state,
    )
    from LakshmanMusic.utils.inline import close_markup
    from LakshmanMusic.utils.stream.queue import put_queue

    clean_tracks = [t for t in (sanitize_playlist_track(x) for x in (tracks or [])) if t][:MAX_CUSTOM_TRACKS]
    if not clean_tracks:
        return {"ok": False, "queued": 0, "error": "Playlist has no playable songs."}

    _ = await _get_strings(chat_id)
    stream_kind = "video" if video else "audio"

    async def _resolve_track_vid(tr: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        vid = str(tr.get("vidid") or "").strip()
        title = str(tr.get("title") or "Track").strip()
        dur = int(tr.get("duration") or 0)
        thumb = str(tr.get("coverUrl") or "").strip() or None
        if not _YT_ID_RE.match(vid):
            try:
                details, resolved_vid = await YouTube.track(title)
                if details and details.get("vidid"):
                    vid = str(details["vidid"])
                    title = str(details.get("title") or title)
                    if not thumb:
                        thumb = details.get("thumb")
                    if dur <= 0 and details.get("duration_min"):
                        from config import time_to_seconds

                        try:
                            dur = int(time_to_seconds(details["duration_min"]))
                        except Exception:
                            pass
            except Exception:
                return None
        if not _YT_ID_RE.match(vid):
            return None
        return {
            "vidid": vid,
            "title": title,
            "duration": dur if dur > 0 else 180,
            "thumb": thumb or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        }

    queued_count = 0
    started_first = False
    is_idle = not db.get(chat_id)

    for idx, raw_tr in enumerate(clean_tracks):
        resolved = await _resolve_track_vid(raw_tr)
        if not resolved:
            continue
        vid = resolved["vidid"]
        title = resolved["title"]
        dur_sec = resolved["duration"]
        dur_min = seconds_to_min(dur_sec)
        thumb = resolved["thumb"]

        if is_idle and not started_first:
            fp, direct = await YouTube.download(
                vid,
                status_msg,
                videoid=True,
                video=video,
                expected_duration_sec=(dur_sec if dur_sec > 0 and dur_sec != 180 else 0),
                expected_title=title,
            )
            if not fp:
                continue
            if fp and os.path.isfile(fp) and dur_sec == 180:
                try:
                    probed = await asyncio.get_running_loop().run_in_executor(None, check_duration, fp)
                    if probed and int(probed) > 5:
                        dur_sec = int(probed)
                        dur_min = seconds_to_min(dur_sec)
                except Exception:
                    pass

            clear_preloaded_autoplay(chat_id)
            await set_autoplay(chat_id, False)
            db[chat_id] = []
            await Lakshman.join_call(
                chat_id,
                original_chat_id,
                fp,
                video=video,
                image=thumb,
            )
            stored_file = fp if direct else f"vid_{vid}"
            await put_queue(
                chat_id,
                original_chat_id,
                stored_file,
                title,
                dur_min,
                requester_name,
                vid,
                requester_id,
                stream_kind,
                record_recents=False,
            )
            if db.get(chat_id):
                db[chat_id][0]["thumb"] = thumb
                if not direct:
                    db[chat_id][0]["stream_url"] = fp
                await _send_now_playing_card(chat_id, db[chat_id][0], status_msg=status_msg)
                status_msg = None
            started_first = True
            queued_count += 1
        else:
            from LakshmanMusic.utils.database import get_queuelimit, is_dplay_enabled
            from LakshmanMusic.utils.group_controls import (
                check_queue_admission,
                format_duplicate_blocked_notice,
                format_queuelimit_notice,
                schedule_ephemeral_delete,
            )

            if not db.get(chat_id):
                db[chat_id] = []
            try:
                qlimit = await get_queuelimit(chat_id)
                dplay_ok = await is_dplay_enabled(chat_id)
            except Exception:
                qlimit, dplay_ok = 0, True
            denial = check_queue_admission(
                db.get(chat_id),
                user_id=requester_id,
                user_name=requester_name,
                vidid=vid,
                title=title,
                queuelimit=qlimit,
                dplay_enabled=dplay_ok,
            )
            if denial is not None:
                if queued_count == 0 and status_msg is not None:
                    if denial["reason"] == "duplicate":
                        ex = denial["existing"]
                        notice = format_duplicate_blocked_notice(
                            ex.get("title") or title,
                            int(ex.get("position") or 0),
                            is_playing=bool(ex.get("is_playing")),
                        )
                    else:
                        notice = format_queuelimit_notice(
                            int(denial["limit"]),
                            int(denial["current"]),
                            actor_mention=html.escape(requester_name),
                        )
                    try:
                        sent = await status_msg.edit_text(notice, reply_markup=close_markup(_))
                        schedule_ephemeral_delete(sent)
                        status_msg = None
                    except Exception:
                        pass
                if denial["reason"] == "queuelimit":
                    break
                continue
            await put_queue(
                chat_id,
                original_chat_id,
                f"vid_{vid}",
                title,
                dur_min,
                requester_name,
                vid,
                requester_id,
                stream_kind,
                record_recents=False,
            )
            if db.get(chat_id):
                db[chat_id][-1]["thumb"] = thumb
            queued_count += 1

    await sync_chat_state(chat_id)
    if db.get(chat_id):
        schedule_next_preload(chat_id)

    if queued_count == 0:
        return {"ok": False, "queued": 0, "error": "Could not load playable tracks from this playlist."}

    summary_html = (
        "<blockquote>"
        f"🎶 <b>Pʟᴀʏʟɪsᴛ Qᴜᴇᴜᴇᴅ :</b> {html.escape(playlist_name[:48])}\n"
        f"📋 <b>Tʀᴀᴄᴋs Aᴅᴅᴇᴅ :</b> <code>{queued_count}</code>\n"
        f"👤 <b>Rᴇǫᴜᴇsᴛᴇᴅ Bʏ :</b> {html.escape(requester_name)}\n"
        "💡 <i>Usᴇ /queue ᴏʀ ᴏᴘᴇɴ Mɪɴɪ Aᴘᴘ ᴛᴏ ᴠɪᴇᴡ ᴛʜᴇ ғᴜʟʟ ǫᴜᴇᴜᴇ.</i>"
        "</blockquote>"
    )
    if status_msg is not None:
        try:
            await status_msg.edit_text(summary_html, reply_markup=close_markup(_))
        except Exception:
            await _send_text_safe(original_chat_id, summary_html, reply_markup=close_markup(_))
    else:
        await _send_text_safe(original_chat_id, summary_html, reply_markup=close_markup(_))

    return {"ok": True, "queued": queued_count, "started": started_first}
