"""
Smart Assistant Auto-Unban Utility (Feature #9).

If the music assistant account is banned or restricted in a group:
- Checks whether the bot itself has `can_restrict_members` (Ban/Unban Users) permission.
- If YES: silently unbans the assistant so it can rejoin via invite link and play music immediately
  without showing an "Assistant Banned" error message.
- If NO: returns False so the caller displays the standard assistant-banned notice.
"""

from __future__ import annotations

from typing import Any


def bot_has_ban_rights(bot_member: Any) -> bool:
    """Return True if the bot ChatMember object has permission to unban/restrict members."""
    if bot_member is None:
        return False

    status = getattr(bot_member, "status", None)
    status_name = str(getattr(status, "name", status) or "").upper()
    if status_name in ("OWNER", "CREATOR"):
        return True

    if status_name in ("ADMINISTRATOR", "ADMIN"):
        priv = getattr(bot_member, "privileges", None)
        if priv is not None:
            return bool(getattr(priv, "can_restrict_members", False))
        # Legacy Pyrogram attribute fallback
        return bool(getattr(bot_member, "can_restrict_members", False))

    return False


async def try_auto_unban_assistant(
    bot_client: Any,
    chat_id: int,
    assistant_id: int,
    assistant_username: str | None = None,
) -> bool:
    """Attempt to silently unban `assistant_id` from `chat_id` if the bot has ban rights.

    Returns True if the unban succeeded, False if the bot lacks `can_restrict_members`
    or if Telegram rejects the unban request.
    """
    if bot_client is None or not chat_id or not assistant_id:
        return False

    try:
        bot_member = await bot_client.get_chat_member(chat_id, "me")
    except Exception:
        return False

    if not bot_has_ban_rights(bot_member):
        return False

    try:
        await bot_client.unban_chat_member(chat_id, assistant_id)
        return True
    except Exception:
        # Resolve peer via username once if PeerIdInvalid occurred
        if assistant_username:
            try:
                await bot_client.resolve_peer(assistant_username)
                await bot_client.unban_chat_member(chat_id, assistant_id)
                return True
            except Exception:
                return False
        return False


async def inspect_and_auto_unban_for_join(
    bot_client: Any,
    userbot_client: Any,
    chat_id: int,
) -> str:
    """Inspect whether the assistant is banned/restricted before a direct VC join.

    Returns one of:
    - ``"ok"``: assistant is not banned/restricted (or cannot be confirmed banned).
    - ``"unbanned"``: assistant was banned/restricted, bot had ban rights, and
      assistant was silently unbanned & rejoined via invite link.
    - ``"banned_no_rights"``: assistant IS banned/restricted in ``chat_id`` and
      the bot does NOT have ban rights (or unban failed). Caller MUST show the
      standard Assistant Banned (``_["call_2"]``) message instead of trying to
      join VC and hitting ``NoActiveGroupCall``.
    """
    if bot_client is None or userbot_client is None or not chat_id:
        return "ok"

    assistant_id = getattr(userbot_client, "id", None)
    assistant_username = getattr(userbot_client, "username", None)
    if not assistant_id:
        return "ok"

    member = None
    try:
        member = await bot_client.get_chat_member(chat_id, assistant_id)
    except Exception:
        if assistant_username:
            try:
                await bot_client.resolve_peer(assistant_username)
                member = await bot_client.get_chat_member(chat_id, assistant_id)
            except Exception:
                member = None

    if member is None:
        return "ok"

    status = getattr(member, "status", None)
    status_name = str(getattr(status, "name", status) or "").upper()
    if status_name not in ("BANNED", "KICKED", "RESTRICTED"):
        return "ok"

    unbanned = await try_auto_unban_assistant(
        bot_client,
        chat_id,
        assistant_id,
        assistant_username,
    )
    if not unbanned:
        return "banned_no_rights"

    # Rejoin via chat username or exported invite link
    try:
        chat = await bot_client.get_chat(chat_id)
        invitelink = getattr(chat, "username", None)
        if not invitelink:
            invitelink = await bot_client.export_chat_invite_link(chat_id)
        if isinstance(invitelink, str) and invitelink.startswith("https://t.me/+"):
            invitelink = invitelink.replace("https://t.me/+", "https://t.me/joinchat/")
        if invitelink:
            try:
                await userbot_client.join_chat(invitelink)
            except Exception:
                try:
                    await bot_client.approve_chat_join_request(chat_id, assistant_id)
                except Exception:
                    pass
        try:
            await userbot_client.resolve_peer(chat_id)
        except Exception:
            pass
    except Exception:
        pass
    return "unbanned"


async def ensure_assistant_unbanned_for_direct_join(
    bot_client: Any,
    userbot_client: Any,
    chat_id: int,
) -> bool:
    """Backwards-compatible boolean wrapper around ``inspect_and_auto_unban_for_join``."""
    return (await inspect_and_auto_unban_for_join(bot_client, userbot_client, chat_id)) == "unbanned"
