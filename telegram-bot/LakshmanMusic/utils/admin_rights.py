"""
Unified Voice-Chat Admin Rights & Anonymous Admin Verification Utilities.

- Enforces strict `can_manage_video_chats` (or chat OWNER / bot OWNER_ID / SUDOERS)
  across group commands, inline buttons, and Mini App sync.
- Provides a secure, 1-tap inline verification flow for Anonymous Group Admins so they
  can run playback & VC control commands without turning off Anonymous Admin mode.
"""

from __future__ import annotations

import html
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from pyrogram.enums import ChatMembersFilter, ChatMemberStatus
from pyrogram.types import InlineKeyboardMarkup

from LakshmanMusic.utils.font import sans_bold, small_caps
from LakshmanMusic.utils.inline.buttons import styled_button

LOGGER = logging.getLogger(__name__)

_VC_RIGHTS_CACHE_TTL = 30.0
_VC_RIGHTS_CACHE: Dict[Tuple[int, int], Tuple[bool, float]] = {}
_ANON_ADMIN_CACHE: Dict[Tuple[int, int], Tuple[bool, float]] = {}

_ANON_TOKEN_TTL = 180.0
_ANON_MAX_PENDING = 500

ANON_DISPLAY_NAME = "Anonymous Admin"


def format_anonymous_mention() -> str:
    return f"<b>{small_caps('anonymous admin')}</b>"


class AnonymousDisplayUser:
    """User proxy that preserves real `.id` for rights checks while masking personal identity.

    Ensures 'Requested By' cards and admin action logs show 'Anonymous Admin' instead of
    revealing the real name or username of a Telegram anonymous group admin.
    """

    def __init__(self, real_user: Any):
        self._real = real_user
        self.id = getattr(real_user, "id", None)
        self.is_bot = bool(getattr(real_user, "is_bot", False))
        self.first_name = ANON_DISPLAY_NAME
        self.last_name = None
        self.username = None
        self.is_anonymous_admin = True

    @property
    def mention(self) -> str:
        return format_anonymous_mention()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._real, item)


@dataclass
class PendingAnonAction:
    token: str
    chat_id: int
    command_label: str
    client: Any
    message: Any
    handler: Callable[[Any, Any], Awaitable[Any]]
    allow_authusers: bool
    created_at: float
    required_right: str = "vc"


_PENDING_ANON_ACTIONS: Dict[str, PendingAnonAction] = {}


def member_has_vc_rights(status: Any, privileges: Any) -> bool:
    """Return True iff a Telegram chat member is the group Owner or an Admin with Manage Video Chats."""
    status_name = str(getattr(status, "name", status) or "").upper()
    if status_name in ("OWNER", "CREATOR") or status == ChatMemberStatus.OWNER:
        return True
    if status_name == "ADMINISTRATOR" or status == ChatMemberStatus.ADMINISTRATOR:
        return bool(getattr(privileges, "can_manage_video_chats", False))
    return False


def is_group_anonymous_message(message: Any) -> bool:
    """Return True only when a message was sent anonymously on behalf of the SAME group."""
    sender_chat = getattr(message, "sender_chat", None)
    chat = getattr(message, "chat", None)
    if not sender_chat or not chat:
        return False
    return getattr(sender_chat, "id", None) == getattr(chat, "id", None)


def extract_command_label(message: Any) -> str:
    """Build a short human-readable command label like `/play` or `/skip` for the verify card."""
    cmd = getattr(message, "command", None)
    if isinstance(cmd, list) and cmd:
        first = str(cmd[0]).strip().lstrip("/")
        if first:
            return f"/{first.split('@', 1)[0]}"
    text = str(getattr(message, "text", None) or getattr(message, "caption", None) or "").strip()
    if text.startswith("/"):
        return text.split()[0].split("@", 1)[0][:32]
    return "/command"


def build_anon_verify_prompt(command_label: str, *, required_right: str = "vc") -> str:
    """Return the anonymous-admin verification notice in the bot's integrated small-caps font."""
    safe_cmd = html.escape((command_label or "/command").strip()[:32])
    right_label = (
        small_caps("change group info (CanChangeInfo)")
        if required_right == "change_info"
        else small_caps("manage video chats")
    )
    return (
        f"🛡 <b>{small_caps('anonymous admin verification')}</b>\n\n"
        f"» {small_caps('command')} : <code>{safe_cmd}</code>\n"
        f"» {small_caps('telegram hides your user id when you send commands anonymously.')}\n\n"
        f"» {small_caps('tap')} <b>{small_caps('verify & execute')}</b> "
        f"{small_caps('below to verify your identity and')} "
        f"<b>{right_label}</b> {small_caps('permission — your command will run immediately after verification.')}"
    )


def build_anon_verify_rich_payload(command_label: str, *, required_right: str = "vc") -> Dict[str, Any]:
    """Build structured Rich HTML Table payload for the Anonymous Admin Verification card."""
    safe_cmd = html.escape((command_label or "/command").strip()[:32])
    right_label = (
        small_caps("change group info")
        if required_right == "change_info"
        else small_caps("manage video chats")
    )
    return {
        "title": f"🛡 {sans_bold('ANONYMOUS ADMIN VERIFICATION')}",
        "body_html": f"<i>{small_caps('Telegram hides your user ID when sending commands anonymously.')}</i>",
        "table_headers": [small_caps("Field"), small_caps("Details")],
        "table_rows": [
            (f"⌨️ {small_caps('Command')}", f"<code>{safe_cmd}</code>"),
            (f"🔐 {small_caps('Required')}", f"<b>{right_label}</b>"),
            (f"⚡️ {small_caps('Action')}", small_caps("Verify & run immediately")),
        ],
        "quote_html": f"💡 {small_caps('Tap Verify & Execute below to confirm your admin rights.')}",
    }


def _prune_pending_anon_actions(now: Optional[float] = None) -> None:
    now_ts = time.monotonic() if now is None else now
    expired = [
        tok
        for tok, entry in _PENDING_ANON_ACTIONS.items()
        if (now_ts - entry.created_at) > _ANON_TOKEN_TTL
    ]
    for tok in expired:
        _PENDING_ANON_ACTIONS.pop(tok, None)

    if len(_PENDING_ANON_ACTIONS) > _ANON_MAX_PENDING:
        oldest = sorted(_PENDING_ANON_ACTIONS.values(), key=lambda e: e.created_at)
        for entry in oldest[: len(_PENDING_ANON_ACTIONS) - _ANON_MAX_PENDING]:
            _PENDING_ANON_ACTIONS.pop(entry.token, None)


def create_pending_anon_action(
    *,
    chat_id: int,
    command_label: str,
    client: Any,
    message: Any,
    handler: Callable[[Any, Any], Awaitable[Any]],
    allow_authusers: bool = False,
    required_right: str = "vc",
    now: Optional[float] = None,
) -> PendingAnonAction:
    now_ts = time.monotonic() if now is None else now
    _prune_pending_anon_actions(now_ts)
    token = secrets.token_urlsafe(9)
    entry = PendingAnonAction(
        token=token,
        chat_id=int(chat_id),
        command_label=command_label,
        client=client,
        message=message,
        handler=handler,
        allow_authusers=bool(allow_authusers),
        created_at=now_ts,
        required_right=str(required_right or "vc"),
    )
    _PENDING_ANON_ACTIONS[token] = entry
    return entry


def get_pending_anon_action(
    token: str,
    chat_id: int,
    now: Optional[float] = None,
) -> Optional[PendingAnonAction]:
    """Read a pending action without consuming it (so unauthorized clicks cannot burn the token)."""
    now_ts = time.monotonic() if now is None else now
    entry = _PENDING_ANON_ACTIONS.get(token)
    if not entry:
        return None
    if (now_ts - entry.created_at) > _ANON_TOKEN_TTL:
        _PENDING_ANON_ACTIONS.pop(token, None)
        return None
    if int(entry.chat_id) != int(chat_id):
        return None
    return entry


def consume_pending_anon_action(
    token: str,
    chat_id: int,
    now: Optional[float] = None,
) -> Optional[PendingAnonAction]:
    """Atomically pop a pending action once the clicker has been verified."""
    entry = get_pending_anon_action(token, chat_id, now=now)
    if not entry:
        return None
    return _PENDING_ANON_ACTIONS.pop(token, None)


class VerifiedAnonymousMessage:
    """Shallow proxy over a Pyrogram Message after anonymous-admin identity verification.

    Exposes a privacy-masked `.from_user` (keeps real `.id` for rights checks while masking
    `.first_name` and `.mention` as 'Anonymous Admin'), clears `.sender_chat` so decorators
    pass, and falls back to `client.send_message`/`client.send_photo` if the original command
    message can no longer be replied to directly.
    """

    def __init__(self, original_message: Any, verified_user: Any, client: Any = None):
        self._original = original_message
        self.from_user = (
            verified_user
            if isinstance(verified_user, AnonymousDisplayUser)
            else AnonymousDisplayUser(verified_user)
        )
        self.sender_chat = None
        self._client = client

    def __getattr__(self, item: str) -> Any:
        return getattr(self._original, item)

    async def reply_text(self, text: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return await self._original.reply_text(text, *args, **kwargs)
        except Exception:
            sender = self._client or getattr(self._original, "_client", None)
            if sender is not None:
                safe_kwargs = {
                    k: v
                    for k, v in kwargs.items()
                    if k not in ("quote", "reply_to_message_id")
                }
                return await sender.send_message(
                    self._original.chat.id, text, *args, **safe_kwargs
                )
            raise

    async def reply(self, text: str, *args: Any, **kwargs: Any) -> Any:
        return await self.reply_text(text, *args, **kwargs)

    async def reply_photo(self, photo: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return await self._original.reply_photo(photo, *args, **kwargs)
        except Exception:
            sender = self._client or getattr(self._original, "_client", None)
            if sender is not None:
                safe_kwargs = {
                    k: v
                    for k, v in kwargs.items()
                    if k not in ("quote", "reply_to_message_id")
                }
                return await sender.send_photo(
                    self._original.chat.id, photo, *args, **safe_kwargs
                )
            raise

    async def delete(self, *args: Any, **kwargs: Any) -> Any:
        try:
            return await self._original.delete(*args, **kwargs)
        except Exception:
            return False


def invalidate_vc_rights_cache(chat_id: Optional[int] = None) -> None:
    if chat_id is None:
        _VC_RIGHTS_CACHE.clear()
        _ANON_ADMIN_CACHE.clear()
        return
    cid = int(chat_id)
    for key in [k for k in list(_VC_RIGHTS_CACHE.keys()) if k[0] == cid]:
        _VC_RIGHTS_CACHE.pop(key, None)
    for key in [k for k in list(_ANON_ADMIN_CACHE.keys()) if k[0] == cid]:
        _ANON_ADMIN_CACHE.pop(key, None)


def member_is_anonymous_admin(status: Any, privileges: Any) -> bool:
    """Return True if the member holds Telegram's `is_anonymous` admin privilege in this chat."""
    status_name = str(getattr(status, "name", status) or "").upper()
    if status_name in ("OWNER", "CREATOR", "ADMINISTRATOR") or status in (
        ChatMemberStatus.OWNER,
        ChatMemberStatus.ADMINISTRATOR,
    ):
        return bool(getattr(privileges, "is_anonymous", False))
    return False


async def is_user_anonymous_admin(
    chat_id: int,
    user_id: Optional[int],
    *,
    use_cache: bool = True,
) -> bool:
    """Check whether `user_id` currently has Anonymous Admin mode enabled in `chat_id`."""
    if not user_id or not chat_id:
        return False
    cid = int(chat_id)
    uid = int(user_id)
    now_ts = time.monotonic()
    cache_key = (cid, uid)
    if use_cache:
        cached = _ANON_ADMIN_CACHE.get(cache_key)
        if cached and (now_ts - cached[1]) < _VC_RIGHTS_CACHE_TTL:
            return cached[0]

    from LakshmanMusic import app

    is_anon = False
    try:
        member = await app.get_chat_member(cid, uid)
        status = getattr(member, "status", None)
        privs = getattr(member, "privileges", None)
        is_anon = member_is_anonymous_admin(status, privs)
        _ANON_ADMIN_CACHE[cache_key] = (is_anon, now_ts)
        _VC_RIGHTS_CACHE[cache_key] = (member_has_vc_rights(status, privs), now_ts)
    except Exception as exc:
        LOGGER.debug("is_user_anonymous_admin check failed for chat=%s user=%s: %s", cid, uid, exc)
    return is_anon


async def resolve_display_name(chat_id: int, user: Any) -> str:
    """Return 'Anonymous Admin' if user is anonymous in this chat, else user.first_name."""
    if not user:
        return ANON_DISPLAY_NAME
    if getattr(user, "is_anonymous_admin", False):
        return ANON_DISPLAY_NAME
    uid = getattr(user, "id", None)
    if uid and chat_id and int(chat_id) < 0:
        if await is_user_anonymous_admin(chat_id, uid):
            return ANON_DISPLAY_NAME
    return str(getattr(user, "first_name", None) or "Member")


async def resolve_display_mention(chat_id: int, user: Any) -> str:
    """Return styled 'Anonymous Admin' label if user is anonymous in this chat, else user.mention."""
    if not user:
        return format_anonymous_mention()
    if getattr(user, "is_anonymous_admin", False):
        return format_anonymous_mention()
    uid = getattr(user, "id", None)
    if uid and chat_id and int(chat_id) < 0:
        if await is_user_anonymous_admin(chat_id, uid):
            return format_anonymous_mention()
    return str(getattr(user, "mention", None) or getattr(user, "first_name", None) or "Member")


async def check_user_vc_rights(
    chat_id: int,
    user_id: Optional[int],
    *,
    allow_authusers: bool = False,
    use_cache: bool = True,
) -> bool:
    """Verify whether `user_id` is allowed to manage VC playback in `chat_id`.

    Strictly allows ONLY:
    - Bot OWNER_ID / SUDOERS
    - Group OWNER (creator)
    - Group ADMINISTRATOR with `can_manage_video_chats == True`
    - Chat-scoped authusers ONLY when `allow_authusers=True`
    """
    if not user_id:
        return False

    import config
    from LakshmanMusic import app
    from LakshmanMusic.misc import SUDOERS
    from LakshmanMusic.utils.database import get_authuser_names
    from LakshmanMusic.utils.formatters import int_to_alpha

    uid = int(user_id)
    cid = int(chat_id)

    if uid in SUDOERS or (getattr(config, "OWNER_ID", 0) and uid == int(config.OWNER_ID)):
        return True

    now_ts = time.monotonic()
    cache_key = (cid, uid)
    has_vc_admin = None

    if use_cache:
        cached = _VC_RIGHTS_CACHE.get(cache_key)
        if cached and (now_ts - cached[1]) < _VC_RIGHTS_CACHE_TTL:
            has_vc_admin = cached[0]

    if has_vc_admin is None:
        try:
            member = await app.get_chat_member(cid, uid)
            status = getattr(member, "status", None)
            privs = getattr(member, "privileges", None)
            has_vc_admin = member_has_vc_rights(status, privs)
            _VC_RIGHTS_CACHE[cache_key] = (has_vc_admin, now_ts)
            _ANON_ADMIN_CACHE[cache_key] = (member_is_anonymous_admin(status, privs), now_ts)
        except Exception as exc:
            LOGGER.debug("get_chat_member failed for chat=%s user=%s: %s", cid, uid, exc)
            has_vc_admin = False

    if has_vc_admin:
        return True

    if allow_authusers:
        try:
            token = await int_to_alpha(uid)
            authusers = await get_authuser_names(cid)
            if token in (authusers or []):
                return True
        except Exception:
            pass

    return False


async def refresh_vc_adminlist(chat_id: int) -> Tuple[List[int], List[int]]:
    """Fetch VC-authorized admin IDs for `chat_id` and update `config.adminlist[chat_id]`.

    Returns `(vc_only_admin_ids, combined_with_authusers)`.
    """
    import config
    from LakshmanMusic import app
    from LakshmanMusic.utils.database import get_authuser_names
    from LakshmanMusic.utils.formatters import alpha_to_int

    cid = int(chat_id)
    vc_admins: List[int] = []
    seen = set()

    async for member in app.get_chat_members(cid, filter=ChatMembersFilter.ADMINISTRATORS):
        user = getattr(member, "user", None)
        if not user or getattr(user, "is_bot", False):
            continue
        if member_has_vc_rights(
            getattr(member, "status", None),
            getattr(member, "privileges", None),
        ):
            if user.id not in seen:
                seen.add(user.id)
                vc_admins.append(int(user.id))

    combined = list(vc_admins)
    try:
        authusers = await get_authuser_names(cid)
        for token in authusers or []:
            try:
                uid = int(await alpha_to_int(token))
                if uid not in seen:
                    seen.add(uid)
                    combined.append(uid)
            except Exception:
                continue
    except Exception:
        pass

    config.adminlist[cid] = combined
    invalidate_vc_rights_cache(cid)
    return vc_admins, combined


async def prompt_anonymous_verification(
    client: Any,
    message: Any,
    wrapper_fn: Callable[[Any, Any], Awaitable[Any]],
    *,
    allow_authusers: bool = False,
    required_right: str = "vc",
) -> Any:
    """Send a 1-tap Rich HTML Table verification card with embedded RGB buttons for an anonymous group admin."""
    from LakshmanMusic.utils.rich_ui import send_rich_panel

    if not is_group_anonymous_message(message):
        res = await send_rich_panel(
            message.chat.id,
            title=f"⚠️ {sans_bold('CHANNEL SENDER NOT SUPPORTED')}",
            body_html=f"<i>{small_caps('Please send commands using your personal account or as a group anonymous admin.')}</i>",
            table_headers=[small_caps("Supported"), small_caps("Mode")],
            table_rows=[
                (f"👤 {small_caps('Personal Account')}", small_caps("Allowed")),
                (f"🛡 {small_caps('Anonymous Admin')}", small_caps("Verify & Execute")),
            ],
            heading_level=2,
            reply_to_message_id=getattr(message, "id", None),
            fallback_client=client,
        )
        if res.get("ok"):
            return res.get("result")
        return await message.reply_text(
            f"⚠️ <b>{small_caps('channel sender not supported')}</b>\n\n"
            f"» {small_caps('please send commands using your personal account or as a group anonymous admin.')}"
        )

    cmd_label = extract_command_label(message)
    entry = create_pending_anon_action(
        chat_id=message.chat.id,
        command_label=cmd_label,
        client=client,
        message=message,
        handler=wrapper_fn,
        allow_authusers=allow_authusers,
        required_right=required_right,
    )
    rich_data = build_anon_verify_rich_payload(cmd_label, required_right=required_right)
    action_row = [
        [
            styled_button(
                text=f"✅ {small_caps('verify & execute')}",
                style="success",
                callback_data=f"anon_verify|{entry.token}",
            ),
            styled_button(
                text=f"❌ {small_caps('cancel')}",
                style="danger",
                callback_data=f"anon_cancel|{entry.token}",
            ),
        ]
    ]
    res = await send_rich_panel(
        message.chat.id,
        title=rich_data["title"],
        body_html=rich_data["body_html"],
        table_headers=rich_data["table_headers"],
        table_rows=rich_data["table_rows"],
        quote_html=rich_data["quote_html"],
        control_buttons=action_row,
        heading_level=2,
        reply_to_message_id=getattr(message, "id", None),
        fallback_client=client,
    )
    if res.get("ok"):
        return res.get("result")

    prompt_text = build_anon_verify_prompt(cmd_label, required_right=required_right)
    markup = InlineKeyboardMarkup(action_row)
    return await message.reply_text(
        prompt_text,
        reply_markup=markup,
        disable_web_page_preview=True,
    )
