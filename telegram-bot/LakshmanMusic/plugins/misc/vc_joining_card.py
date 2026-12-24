"""
Voice Chat Joining Card Plugin (`/joiningcard on | off`).

Features:
- Disabled BY DEFAULT in every group (group admins can enable anytime via /joiningcard on).
- Works BOTH while the bot is playing music in VC (0ms instant via raw MTProto +
  PyTgCalls updates) AND when no song is playing (lightweight on-demand VC watcher
  that runs ONLY for groups with `/joiningcard on`).
- Posts a sleek HTML coated-quote joining card showing the user's clickable mention &
  group name along with colored `🎧 Join VC` (green) and `➕ Add Me` (blue) buttons.
- Uses Telegram's real MTProto `phone.ExportGroupCallInvite` link (pre-warmed in RAM)
  so `🎧 Join VC` works natively in BOTH public and private groups.
- Automatically deletes each VC Joining Card after 10 seconds to keep group chats clean.
- Per-group `/joiningcard on` and `/joiningcard off` toggle restricted strictly to that
  group's Admins (plus Bot Owner / Sudoers and 1-tap Anonymous Admin verification).
- Automatically skips bot & assistant accounts and deduplicates repeated or
  rapid-rejoin participant updates.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, Iterable, Optional, Set, Tuple

from pyrogram import filters, raw
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from LakshmanMusic import app
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.core.userbot import assistantids
from LakshmanMusic.misc import SUDOERS, db
from LakshmanMusic.utils.admin_rights import (
    is_group_anonymous_message,
    prompt_anonymous_verification,
)
from LakshmanMusic.utils.database import (
    get_assistant,
    get_vc_joining_card_enabled_chats,
    group_assistant,
    is_active_chat,
    is_vc_joining_card_enabled,
    vc_joining_card_off,
    vc_joining_card_on,
)
from LakshmanMusic.utils.font import sans_bold, small_caps
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel
from LakshmanMusic.utils.vc_invite_tracker import format_user_mention
from LakshmanMusic.utils.vc_joining_card import (
    AUTO_DELETE_JOINING_CARD_SECONDS,
    build_add_me_url,
    build_join_vc_url,
    build_joining_card_toggle_rich_payload,
    build_vc_joining_card_rich_payload,
    format_joining_card_toggle_box,
    format_vc_joining_card,
    parse_toggle_arg,
    vc_joining_card_tracker,
)
from config import BANNED_USERS

LOGGER = logging.getLogger(__name__)

_CHAT_META_TTL = 300.0
# chat_id -> (fetched_ts, title, username, invite_link)
_CHAT_META_CACHE: Dict[int, Tuple[float, str, str, str]] = {}

_USER_CACHE_TTL = 300.0
# user_id -> (fetched_ts, mention_html, is_bot)
_USER_CACHE: Dict[int, Tuple[float, str, bool]] = {}

_VC_LINK_TTL = 300.0
_VC_LINK_FAIL_TTL = 60.0
# chat_id -> (expires_at, link_str)
_VC_LINK_CACHE: Dict[int, Tuple[float, str]] = {}

# Raw InputGroupCall.id -> group chat_id (enables 0ms raw UpdateGroupCallParticipants routing)
_CALL_ID_TO_CHAT_ID: Dict[int, int] = {}

# (chat_id, message_id) -> asyncio.Task auto-deleting the joining card after 10s
_JOINING_CARD_DELETE_TASKS: Dict[Tuple[int, int], asyncio.Task] = {}

# Lightweight on-demand watcher state (only watches groups with /joiningcard on)
_ENABLED_CHATS: Set[int] = set()
_ENABLED_HYDRATED = False
_CHAT_NEXT_POLL_AT: Dict[int, float] = {}
_CHAT_HAS_LIVE_VC: Dict[int, bool] = {}
_WATCHER_ACTIVE_INTERVAL = 2.0
_WATCHER_IDLE_INTERVAL = 8.0
_WATCHER_LOOP_TICK = 1.0
_watcher_wake: Optional[asyncio.Event] = None
_watcher_task: Optional[asyncio.Task] = None


def _get_watcher_wake() -> asyncio.Event:
    global _watcher_wake
    if _watcher_wake is None:
        _watcher_wake = asyncio.Event()
    return _watcher_wake


def _wake_joining_card_watcher() -> None:
    try:
        _get_watcher_wake().set()
    except Exception:
        pass


def _build_skip_ids() -> Set[int]:
    skip_ids = {int(uid) for uid in assistantids if isinstance(uid, int)}
    bot_id = getattr(app, "id", None)
    if isinstance(bot_id, int) and bot_id > 0:
        skip_ids.add(bot_id)
    return skip_ids


def register_call_id(call_id: Any, chat_id: int) -> None:
    """Remember Telegram's raw `InputGroupCall.id -> chat_id` mapping for instant raw updates."""
    try:
        gid = int(call_id)
        cid = int(chat_id)
    except (TypeError, ValueError):
        return
    if gid <= 0:
        return
    _CALL_ID_TO_CHAT_ID[gid] = cid
    if len(_CALL_ID_TO_CHAT_ID) > 500:
        oldest = next(iter(_CALL_ID_TO_CHAT_ID))
        _CALL_ID_TO_CHAT_ID.pop(oldest, None)


def resolve_chat_id_for_call(call_id: Any) -> Optional[int]:
    """Return mapped group chat_id for a raw Telegram `InputGroupCall.id` if known."""
    try:
        gid = int(call_id)
    except (TypeError, ValueError):
        return None
    return _CALL_ID_TO_CHAT_ID.get(gid)


def prime_user_cache_from_raw_users(users: Any) -> None:
    """Populate `_USER_CACHE` directly from raw MTProto `User` objects (0ms, zero extra RPCs)."""
    if not users:
        return
    items = users.values() if isinstance(users, dict) else users
    now = time.monotonic()
    for user_obj in items:
        uid = getattr(user_obj, "id", None)
        if not isinstance(uid, int) or uid <= 0:
            continue
        is_bot = bool(getattr(user_obj, "bot", False) or getattr(user_obj, "is_bot", False))
        mention_html = format_user_mention(user_obj)
        _USER_CACHE[uid] = (now, mention_html, is_bot)
    if len(_USER_CACHE) > 1000:
        oldest_key = min(_USER_CACHE, key=lambda k: _USER_CACHE[k][0])
        _USER_CACHE.pop(oldest_key, None)


def _extract_message_id(result: Any) -> Optional[int]:
    if result is None:
        return None
    if isinstance(result, dict):
        mid = result.get("message_id")
        return int(mid) if mid else None
    mid = getattr(result, "id", None)
    return int(mid) if mid else None


def _schedule_joining_card_auto_delete(
    chat_id: int,
    message_id: int,
    delay: float = AUTO_DELETE_JOINING_CARD_SECONDS,
) -> None:
    """Auto-delete a posted VC Joining Card cleanly after `delay` seconds (10s)."""
    cid = int(chat_id)
    mid = int(message_id)
    key = (cid, mid)
    old = _JOINING_CARD_DELETE_TASKS.pop(key, None)
    if old is not None and not old.done():
        old.cancel()

    async def _delete_worker() -> None:
        try:
            await asyncio.sleep(max(1.0, float(delay)))
            await app.delete_messages(chat_id=cid, message_ids=mid)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            LOGGER.debug("Auto-delete VC joining card failed for %s/%s: %s", cid, mid, exc)
        finally:
            if _JOINING_CARD_DELETE_TASKS.get(key) is asyncio.current_task():
                _JOINING_CARD_DELETE_TASKS.pop(key, None)

    try:
        _JOINING_CARD_DELETE_TASKS[key] = asyncio.create_task(_delete_worker())
    except RuntimeError:
        pass


def _resolve_target_chat_id(chat_id: int) -> int:
    """Resolve linked group chat ID when playing via channelplay; otherwise return chat_id."""
    try:
        playing = db.get(chat_id)
        if playing and playing[0].get("chat_id"):
            return int(playing[0]["chat_id"])
    except Exception:
        pass
    return int(chat_id)


def _extract_raw_userbot(assistant_client: Any) -> Any:
    if assistant_client is None:
        return None
    for attr in ("_app", "mtproto_client", "_mtproto_client", "client"):
        candidate = getattr(assistant_client, attr, None)
        if candidate is not None and hasattr(candidate, "invoke"):
            return candidate
    if hasattr(assistant_client, "invoke"):
        return assistant_client
    return None


async def _is_group_admin_or_privileged(chat_id: int, user_id: int) -> bool:
    """Return True if user_id is a Group Admin/Owner of `chat_id`, or Bot Owner / Sudoer."""
    if not user_id:
        return False
    try:
        if getattr(config, "OWNER_ID", None) and int(user_id) == int(config.OWNER_ID):
            return True
    except Exception:
        pass
    if user_id in SUDOERS:
        return True
    try:
        member = await app.get_chat_member(chat_id, user_id)
        status = getattr(member, "status", None)
        status_name = str(getattr(status, "name", status) or "").upper()
        return status_name in ("OWNER", "CREATOR", "ADMINISTRATOR") or status in (
            ChatMemberStatus.OWNER,
            ChatMemberStatus.ADMINISTRATOR,
        )
    except Exception:
        return False


async def _get_cached_chat_meta(chat_id: int) -> Tuple[str, str, str]:
    """Return `(title, username, invite_link)` for a group with a 5-minute TTL cache."""
    cid = int(chat_id)
    now = time.monotonic()
    cached = _CHAT_META_CACHE.get(cid)
    if cached and (now - cached[0]) < _CHAT_META_TTL:
        return cached[1], cached[2], cached[3]

    title = f"Group {cid}"
    username = ""
    invite_link = ""
    try:
        chat = await asyncio.wait_for(app.get_chat(cid), timeout=2.0)
        title = str(getattr(chat, "title", None) or title).strip()
        username = str(getattr(chat, "username", None) or "").strip().lstrip("@")
        if not username:
            usernames = getattr(chat, "usernames", None)
            if isinstance(usernames, (list, tuple)):
                for item in usernames:
                    if getattr(item, "active", True) and getattr(item, "username", None):
                        username = str(item.username).strip().lstrip("@")
                        break
        invite_link = str(getattr(chat, "invite_link", None) or "").strip()
    except Exception:
        pass

    _CHAT_META_CACHE[cid] = (now, title, username, invite_link)
    if len(_CHAT_META_CACHE) > 500:
        oldest_key = min(_CHAT_META_CACHE, key=lambda k: _CHAT_META_CACHE[k][0])
        _CHAT_META_CACHE.pop(oldest_key, None)
    return title, username, invite_link


async def _resolve_group_call_object(
    chat_id: int,
    assistant_client: Any = None,
) -> Tuple[Any, Any]:
    """Fetch `(raw_userbot, InputGroupCall | None)` for `chat_id` and register `call.id`."""
    cid = int(chat_id)
    ub = _extract_raw_userbot(assistant_client)
    if ub is None:
        ub = await get_assistant(cid)
    if ub is None:
        return None, None

    try:
        peer = await asyncio.wait_for(ub.resolve_peer(cid), timeout=2.0)
    except Exception:
        _, username, _ = await _get_cached_chat_meta(cid)
        if not username:
            raise
        peer = await asyncio.wait_for(ub.resolve_peer(username), timeout=2.0)
    call = None
    if isinstance(peer, raw.types.InputPeerChannel):
        full = await asyncio.wait_for(
            ub.invoke(
                raw.functions.channels.GetFullChannel(
                    channel=raw.types.InputChannel(
                        channel_id=peer.channel_id,
                        access_hash=peer.access_hash,
                    )
                )
            ),
            timeout=2.0,
        )
        call = getattr(full.full_chat, "call", None)
    elif isinstance(peer, raw.types.InputPeerChat):
        full = await asyncio.wait_for(
            ub.invoke(raw.functions.messages.GetFullChat(chat_id=peer.chat_id)),
            timeout=2.0,
        )
        call = getattr(full.full_chat, "call", None)

    if call is not None and getattr(call, "id", None):
        register_call_id(call.id, cid)
    return ub, call


async def _get_or_fetch_real_vc_link(
    chat_id: int,
    assistant_client: Any = None,
    *,
    call_obj: Any = None,
) -> str:
    """Export Telegram's official Group Call invite URL via `phone.ExportGroupCallInvite`.

    Works natively for both public and private supergroups and caches the result
    for the active VC session so participant join cards fire with zero RPC wait.
    """
    cid = int(chat_id)
    now = time.monotonic()
    cached = _VC_LINK_CACHE.get(cid)
    if cached and now < cached[0]:
        return cached[1]

    link = ""
    try:
        ub = _extract_raw_userbot(assistant_client)
        call = call_obj
        if ub is None or call is None:
            ub, call = await _resolve_group_call_object(cid, assistant_client=assistant_client)
        if ub is not None and call is not None:
            exported = await asyncio.wait_for(
                ub.invoke(
                    raw.functions.phone.ExportGroupCallInvite(
                        call=call,
                        can_self_unmute=False,
                    )
                ),
                timeout=2.0,
            )
            candidate = str(getattr(exported, "link", None) or "").strip()
            if candidate.startswith(("https://t.me/", "http://t.me/")):
                link = candidate
    except Exception as exc:
        LOGGER.debug("ExportGroupCallInvite unavailable for chat %s: %s", cid, exc)

    ttl = _VC_LINK_TTL if link else _VC_LINK_FAIL_TTL
    _VC_LINK_CACHE[cid] = (now + ttl, link)
    if len(_VC_LINK_CACHE) > 500:
        oldest_key = min(_VC_LINK_CACHE, key=lambda k: _VC_LINK_CACHE[k][0])
        _VC_LINK_CACHE.pop(oldest_key, None)
    return link


async def prewarm_vc_joining_card(
    chat_id: int,
    assistant_client: Any = None,
) -> None:
    """Pre-warm group metadata, call_id mapping & real Join VC URL in background."""
    target_chat_id = _resolve_target_chat_id(chat_id)
    try:
        if not await is_vc_joining_card_enabled(target_chat_id):
            return
        _ENABLED_CHATS.add(target_chat_id)
        await sync_vc_joining_card_watcher_state()
        await asyncio.gather(
            _get_cached_chat_meta(target_chat_id),
            _get_or_fetch_real_vc_link(int(chat_id), assistant_client=assistant_client),
            return_exceptions=True,
        )
        _wake_joining_card_watcher()
    except Exception:
        pass


async def _resolve_user_mention_and_bot_flag(
    user_id: int,
    assistant_client: Any = None,
) -> Tuple[str, bool]:
    """Resolve `(mention_html, is_bot)` fast by racing userbot peer cache & bot client."""
    uid = int(user_id)
    now = time.monotonic()
    cached = _USER_CACHE.get(uid)
    if cached and (now - cached[0]) < _USER_CACHE_TTL:
        return cached[1], cached[2]

    user_obj = None
    raw_ub = _extract_raw_userbot(assistant_client)

    async def _try_get(client_obj):
        try:
            return await client_obj.get_users(uid)
        except Exception:
            return None

    lookups = []
    if raw_ub is not None and hasattr(raw_ub, "get_users"):
        lookups.append(asyncio.create_task(_try_get(raw_ub)))
    lookups.append(asyncio.create_task(_try_get(app)))

    try:
        pending = set(lookups)
        deadline = time.monotonic() + 1.5
        while pending and user_obj is None:
            remaining = max(0.05, deadline - time.monotonic())
            done, pending = await asyncio.wait(
                pending,
                timeout=remaining,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                break
            for task in done:
                res = task.result()
                if res is not None:
                    user_obj = res
                    break
        for task in pending:
            task.cancel()
    except Exception:
        for task in lookups:
            if not task.done():
                task.cancel()

    is_bot = bool(getattr(user_obj, "is_bot", False)) if user_obj is not None else False
    if user_obj is not None:
        mention_html = format_user_mention(user_obj)
    else:
        mention_html = f'<a href="tg://user?id={uid}"><b>{small_caps("member")}</b></a>'

    _USER_CACHE[uid] = (now, mention_html, is_bot)
    if len(_USER_CACHE) > 1000:
        oldest_key = min(_USER_CACHE, key=lambda k: _USER_CACHE[k][0])
        _USER_CACHE.pop(oldest_key, None)
    return mention_html, is_bot


def _build_joining_card_markup(
    chat_id: int,
    username: str,
    invite_link: str,
    vc_invite_link: str = "",
) -> Optional[InlineKeyboardMarkup]:
    join_url = build_join_vc_url(
        chat_id,
        username=username,
        invite_link=invite_link,
        vc_invite_link=vc_invite_link,
    )
    add_me_url = build_add_me_url(getattr(app, "username", None))

    row = []
    if join_url:
        row.append(
            styled_button(
                text="🎧 Join VC",
                style="success",
                url=join_url,
            )
        )
    if add_me_url:
        row.append(
            styled_button(
                text="➕ Add Me",
                style="primary",
                url=add_me_url,
            )
        )
    return InlineKeyboardMarkup([row]) if row else None


def _build_toggle_markup(chat_id: int, enabled: bool) -> InlineKeyboardMarkup:
    if enabled:
        btn = styled_button(
            text=f"🔕 {small_caps('turn off joining card')}",
            style="danger",
            callback_data=f"vcjcard_set|{chat_id}|off",
        )
    else:
        btn = styled_button(
            text=f"✅ {small_caps('turn on joining card')}",
            style="success",
            callback_data=f"vcjcard_set|{chat_id}|on",
        )
    return InlineKeyboardMarkup([[btn]])


def seed_vc_present_participants(chat_id: int, participants: Iterable[Any]) -> None:
    """Seed already-present VC members when the bot joins so existing listeners aren't re-announced."""
    target_chat_id = _resolve_target_chat_id(chat_id)
    uids = []
    for p in participants or []:
        uid = getattr(p, "user_id", None) if not isinstance(p, int) else p
        if isinstance(uid, int) and uid > 0:
            uids.append(uid)
    vc_joining_card_tracker.seed_present(target_chat_id, uids)


def clear_vc_joining_card_state(chat_id: int) -> None:
    """Clear tracked VC presence & exported VC link for a chat when its Voice Chat stops/ends."""
    cid = int(chat_id)
    target_chat_id = _resolve_target_chat_id(cid)
    vc_joining_card_tracker.clear_chat(cid)
    _VC_LINK_CACHE.pop(cid, None)
    _CHAT_HAS_LIVE_VC[cid] = False
    for gid in [k for k, v in _CALL_ID_TO_CHAT_ID.items() if v in (cid, target_chat_id)]:
        _CALL_ID_TO_CHAT_ID.pop(gid, None)
    if target_chat_id != cid:
        vc_joining_card_tracker.clear_chat(target_chat_id)
        _VC_LINK_CACHE.pop(target_chat_id, None)
        _CHAT_HAS_LIVE_VC[target_chat_id] = False


async def _send_joining_card_for_user(
    target_chat_id: int,
    source_chat_id: int,
    user_id: int,
    assistant_client: Any = None,
) -> None:
    """Render, post, and schedule 10s auto-delete for one confirmed VC joiner."""
    try:
        (mention_html, is_bot), (group_title, username, invite_link), vc_invite_link = (
            await asyncio.gather(
                _resolve_user_mention_and_bot_flag(
                    user_id, assistant_client=assistant_client
                ),
                _get_cached_chat_meta(target_chat_id),
                _get_or_fetch_real_vc_link(
                    int(source_chat_id), assistant_client=assistant_client
                ),
            )
        )
        if is_bot:
            return

        markup = _build_joining_card_markup(
            target_chat_id,
            username,
            invite_link,
            vc_invite_link=vc_invite_link,
        )
        rich_payload = build_vc_joining_card_rich_payload(mention_html, group_title)

        res = await send_rich_panel(
            target_chat_id,
            **rich_payload,
            action_buttons=markup.inline_keyboard if markup else None,
            disable_web_page_preview=True,
            fallback_client=app,
        )
        msg_id = _extract_message_id(res.get("result")) if res.get("ok") else None
        if not res.get("ok"):
            sent = await app.send_message(
                chat_id=target_chat_id,
                text=format_vc_joining_card(mention_html, group_title),
                reply_markup=markup,
                disable_web_page_preview=True,
            )
            msg_id = _extract_message_id(sent)
        if msg_id:
            _schedule_joining_card_auto_delete(
                target_chat_id,
                msg_id,
                delay=AUTO_DELETE_JOINING_CARD_SECONDS,
            )
    except Exception as exc:
        LOGGER.warning(
            "Failed to send VC joining card in chat %s for user %s: %s",
            target_chat_id,
            user_id,
            exc,
        )


async def notify_vc_user_left_card(chat_id: int, user_id: int) -> None:
    """Mark a participant as having left VC so a later rejoin gets a fresh card."""
    if not user_id:
        return
    target_chat_id = _resolve_target_chat_id(chat_id)
    vc_joining_card_tracker.mark_left(target_chat_id, int(user_id))
    if target_chat_id != int(chat_id):
        vc_joining_card_tracker.mark_left(int(chat_id), int(user_id))


async def notify_vc_user_joined_card(
    chat_id: int,
    user_id: int,
    assistant_client: Any = None,
) -> None:
    """Send the Voice Chat Joining Card fast when a human member joins the group's VC."""
    if not isinstance(user_id, int) or user_id <= 0:
        return

    skip_ids = _build_skip_ids()
    target_chat_id = _resolve_target_chat_id(chat_id)

    try:
        if not await is_vc_joining_card_enabled(target_chat_id):
            return
        if target_chat_id != int(chat_id) and not await is_vc_joining_card_enabled(int(chat_id)):
            return
    except Exception:
        return

    if not vc_joining_card_tracker.should_announce_join(
        target_chat_id,
        user_id,
        skip_ids=skip_ids,
    ):
        return

    await _send_joining_card_for_user(
        target_chat_id,
        int(chat_id),
        int(user_id),
        assistant_client=assistant_client,
    )


async def _fetch_live_vc_participants_for_card(
    chat_id: int,
) -> Tuple[Optional[Set[int]], Any]:
    """Fetch live VC participant user IDs for `chat_id` (works WITH or WITHOUT active music).

    Returns:
      - `(set[int], assistant_client)` when a VC is currently active.
      - `(None, None)` when no VC is active in the group.
    Raises on transient network/RPC errors so the watcher skips cleanly.
    """
    cid = int(chat_id)
    if await is_active_chat(cid):
        try:
            call_assistant = await group_assistant(Lakshman, cid)
            participants = await asyncio.wait_for(
                call_assistant.get_participants(cid),
                timeout=3.0,
            )
            if participants is not None:
                ids: Set[int] = set()
                for p in participants:
                    uid = getattr(p, "user_id", None)
                    if isinstance(uid, int) and uid > 0:
                        ids.add(uid)
                return ids, call_assistant
        except Exception:
            pass

    ub, call = await _resolve_group_call_object(cid)
    if ub is None or call is None:
        return None, None

    res = await asyncio.wait_for(
        ub.invoke(
            raw.functions.phone.GetGroupParticipants(
                call=call,
                ids=[],
                sources=[],
                offset="",
                limit=100,
            )
        ),
        timeout=3.0,
    )
    prime_user_cache_from_raw_users(getattr(res, "users", None))

    # Opportunistically warm the real VC join link if not cached yet
    if cid not in _VC_LINK_CACHE:
        asyncio.create_task(_get_or_fetch_real_vc_link(cid, assistant_client=ub, call_obj=call))

    active_ids: Set[int] = set()
    for p in getattr(res, "participants", []) or []:
        if getattr(p, "left", False):
            continue
        p_peer = getattr(p, "peer", None)
        uid = getattr(p_peer, "user_id", None)
        if isinstance(uid, int) and uid > 0:
            active_ids.add(uid)
    return active_ids, ub


async def _hydrate_enabled_chats_once() -> None:
    global _ENABLED_HYDRATED
    if _ENABLED_HYDRATED:
        return
    try:
        enabled = await get_vc_joining_card_enabled_chats()
        for cid in enabled:
            _ENABLED_CHATS.add(int(cid))
        _ENABLED_HYDRATED = True
    except Exception as exc:
        LOGGER.debug("vc_joining_card_watcher hydration deferred: %s", exc)


async def vc_joining_card_watcher() -> None:
    """Lazy on-demand watcher: runs ONLY while at least one chat has `/joiningcard on`."""
    global _watcher_task
    wake = _get_watcher_wake()
    try:
        await _hydrate_enabled_chats_once()
        while True:
            if not _ENABLED_CHATS:
                # Stop task completely when zero chats have joining card enabled
                break

            now = time.monotonic()
            skip_ids = _build_skip_ids()

            for cid in list(_ENABLED_CHATS):
                if not await is_vc_joining_card_enabled(cid):
                    _ENABLED_CHATS.discard(cid)
                    _CHAT_NEXT_POLL_AT.pop(cid, None)
                    _CHAT_HAS_LIVE_VC.pop(cid, None)
                    continue

                due_at = _CHAT_NEXT_POLL_AT.get(cid, 0.0)
                if now < due_at:
                    continue

                try:
                    live_ids, ub = await _fetch_live_vc_participants_for_card(cid)
                except Exception as exc:
                    LOGGER.debug("vc_joining_card_watcher poll skipped for %s: %s", cid, exc)
                    _CHAT_NEXT_POLL_AT[cid] = now + _WATCHER_IDLE_INTERVAL
                    continue

                if live_ids is None:
                    if _CHAT_HAS_LIVE_VC.get(cid):
                        clear_vc_joining_card_state(cid)
                    _CHAT_HAS_LIVE_VC[cid] = False
                    # Mark initialized with empty present set so when a VC starts later,
                    # even the very first member who joins gets a Joining Card!
                    vc_joining_card_tracker.mark_initialized(cid, now=now)
                    _CHAT_NEXT_POLL_AT[cid] = now + _WATCHER_IDLE_INTERVAL
                    continue

                _CHAT_HAS_LIVE_VC[cid] = True
                _CHAT_NEXT_POLL_AT[cid] = now + _WATCHER_ACTIVE_INTERVAL

                newly_joined = vc_joining_card_tracker.sync_live_participants(
                    cid,
                    live_ids,
                    skip_ids=skip_ids,
                    announce_if_uninitialized=False,
                    now=now,
                )
                for uid in newly_joined:
                    asyncio.create_task(
                        _send_joining_card_for_user(
                            cid,
                            cid,
                            uid,
                            assistant_client=ub,
                        )
                    )

            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), timeout=_WATCHER_LOOP_TICK)
            except asyncio.TimeoutError:
                pass
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        LOGGER.warning("vc_joining_card_watcher stopped after error: %s", exc)
    finally:
        if _watcher_task is asyncio.current_task():
            _watcher_task = None


async def sync_vc_joining_card_watcher_state() -> bool:
    """Start watcher ONLY if >=1 chat has /joiningcard enabled; stop it when 0 enabled."""
    global _watcher_task
    await _hydrate_enabled_chats_once()
    if _ENABLED_CHATS:
        if _watcher_task is None or _watcher_task.done():
            _watcher_task = asyncio.create_task(vc_joining_card_watcher())
        else:
            _wake_joining_card_watcher()
        return True
    task = _watcher_task
    _watcher_task = None
    if task is not None and not task.done():
        task.cancel()
    return False


async def _enable_joining_card_for_chat(chat_id: int) -> None:
    cid = int(chat_id)
    await vc_joining_card_on(cid)
    _ENABLED_CHATS.add(cid)
    _CHAT_NEXT_POLL_AT[cid] = 0.0
    await sync_vc_joining_card_watcher_state()
    asyncio.create_task(prewarm_vc_joining_card(cid))
    _wake_joining_card_watcher()


async def _disable_joining_card_for_chat(chat_id: int) -> None:
    cid = int(chat_id)
    await vc_joining_card_off(cid)
    _ENABLED_CHATS.discard(cid)
    _CHAT_NEXT_POLL_AT.pop(cid, None)
    _CHAT_HAS_LIVE_VC.pop(cid, None)
    clear_vc_joining_card_state(cid)
    await sync_vc_joining_card_watcher_state()


async def _send_joining_card_toggle_panel(
    message: Message,
    chat_id: int,
    enabled: bool,
    *,
    updated: bool,
) -> None:
    markup = _build_toggle_markup(chat_id, enabled)
    res = await send_rich_panel(
        chat_id,
        **build_joining_card_toggle_rich_payload(enabled, updated=updated),
        action_buttons=markup.inline_keyboard,
        disable_web_page_preview=True,
        reply_to_message_id=getattr(message, "id", None),
        fallback_client=app,
    )
    if not res.get("ok"):
        await message.reply_text(
            format_joining_card_toggle_box(enabled, updated=updated),
            reply_markup=markup,
            disable_web_page_preview=True,
        )


async def _execute_joining_card_toggle(client, message: Message) -> None:
    chat_id = message.chat.id
    args = list(getattr(message, "command", []) or [])
    if len(args) < 2:
        enabled = await is_vc_joining_card_enabled(chat_id)
        await _send_joining_card_toggle_panel(message, chat_id, enabled, updated=False)
        return

    parsed = parse_toggle_arg(args[1])
    if parsed is True:
        await _enable_joining_card_for_chat(chat_id)
        await _send_joining_card_toggle_panel(message, chat_id, True, updated=True)
    elif parsed is False:
        await _disable_joining_card_for_chat(chat_id)
        await _send_joining_card_toggle_panel(message, chat_id, False, updated=True)
    else:
        enabled = await is_vc_joining_card_enabled(chat_id)
        await _send_joining_card_toggle_panel(message, chat_id, enabled, updated=False)


@app.on_message(
    filters.command(["joiningcard", "vcjoin", "joincard"]) & filters.group & ~BANNED_USERS
)
async def vc_joining_card_toggle_command(client, message: Message):
    # Anonymous Group Admin -> 1-tap inline verification flow
    if is_group_anonymous_message(message):
        return await prompt_anonymous_verification(
            client,
            message,
            _execute_joining_card_toggle,
            allow_authusers=False,
        )

    from_user = getattr(message, "from_user", None)
    if not from_user:
        return

    if not await _is_group_admin_or_privileged(message.chat.id, from_user.id):
        info_html = (
            f"{small_caps('only group admins can turn')} <b>{small_caps('vc joining cards')}</b> "
            f"{small_caps('on or off in this group.')}"
        )
        res = await send_rich_panel(
            message.chat.id,
            title=f"🚫 {sans_bold('PERMISSION REQUIRED')}",
            table_rows=[(f"💡 {small_caps('info')}", info_html)],
            heading_level=3,
            rich_layout="clean",
            disable_web_page_preview=True,
            reply_to_message_id=getattr(message, "id", None),
            fallback_client=app,
        )
        if not res.get("ok"):
            return await message.reply_text(
                f"🚫 <b>{sans_bold('PERMISSION REQUIRED')}</b>\n\n"
                f"<b>💡 {small_caps('info')}</b> · {info_html}",
                disable_web_page_preview=True,
            )
        return

    await _execute_joining_card_toggle(client, message)


@app.on_callback_query(filters.regex(r"^vcjcard_set\|(-?\d+)\|(on|off)$") & ~BANNED_USERS)
async def cb_vc_joining_card_toggle(client, query: CallbackQuery):
    from_user = getattr(query, "from_user", None)
    if not from_user:
        return
    chat_id = int(query.matches[0].group(1))
    mode = query.matches[0].group(2)

    if not await _is_group_admin_or_privileged(chat_id, from_user.id):
        return await query.answer(
            small_caps("only group admins can change joining card settings."),
            show_alert=True,
        )

    if mode == "on":
        await _enable_joining_card_for_chat(chat_id)
        enabled = True
        await query.answer(small_caps("vc joining card enabled!"))
    else:
        await _disable_joining_card_for_chat(chat_id)
        enabled = False
        await query.answer(small_caps("vc joining card disabled!"))

    markup = _build_toggle_markup(chat_id, enabled)
    msg_id = getattr(getattr(query, "message", None), "id", None)
    if msg_id:
        try:
            res = await edit_rich_panel(
                chat_id,
                int(msg_id),
                **build_joining_card_toggle_rich_payload(enabled, updated=True),
                action_buttons=markup.inline_keyboard,
                disable_web_page_preview=True,
            )
            if res.get("ok"):
                return
        except Exception:
            pass

    try:
        await query.edit_message_text(
            format_joining_card_toggle_box(enabled, updated=True),
            reply_markup=markup,
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
    except Exception:
        pass


_vc_lifecycle_filter = filters.create(
    lambda _, __, m: bool(
        getattr(m, "video_chat_started", None) or getattr(m, "video_chat_ended", None)
    )
)


@app.on_message(_vc_lifecycle_filter & filters.group, group=-1)
async def _reset_joining_card_on_vc_lifecycle(client, message: Message):
    """Reset presence & wake watcher only when a chat has joining cards enabled."""
    chat = getattr(message, "chat", None)
    if not chat or not getattr(chat, "id", None):
        return
    cid = int(chat.id)
    clear_vc_joining_card_state(cid)

    if getattr(message, "video_chat_started", None):
        try:
            if await is_vc_joining_card_enabled(cid):
                _ENABLED_CHATS.add(cid)
                vc_joining_card_tracker.mark_initialized(cid)
                _CHAT_HAS_LIVE_VC[cid] = True
                _CHAT_NEXT_POLL_AT[cid] = 0.0
                await sync_vc_joining_card_watcher_state()
                _wake_joining_card_watcher()
        except Exception:
            pass
