"""
Fresh Direct Join-Link Utility (guarantees NO 'Request to Join' link when bot has invite rights).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from pyrogram.errors import FloodWait

LOGGER = logging.getLogger(__name__)


async def create_fresh_direct_invite_link(client: Any, chat_id: int) -> Dict[str, Any]:
    """
    Create a brand-new direct-join secondary invite link (`creates_join_request=False`).

    - Never revokes the group's primary link.
    - Bypasses "Approve New Members" even on public groups.
    - Strictly rejects and revokes if Telegram ever returns `creates_join_request=True`.
    - Retries once on short FloodWait (<= 10s).
    - Falls back to `export_chat_invite_link` ONLY if `create_chat_invite_link` raises.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            created = await client.create_chat_invite_link(
                chat_id,
                creates_join_request=False,
            )
            link = str(getattr(created, "invite_link", "") or "").strip()
            is_request = bool(getattr(created, "creates_join_request", False))
            if is_request:
                # Best-effort revoke the unexpected join-request link and reject it strictly
                if link:
                    try:
                        await client.revoke_chat_invite_link(chat_id, link)
                    except Exception:
                        pass
                return {
                    "ok": False,
                    "link": "",
                    "mode": "rejected_request_link",
                    "rejected_request_link": True,
                    "error": "Telegram returned a join-request link instead of a direct link.",
                }
            if link:
                return {
                    "ok": True,
                    "link": link,
                    "mode": "Fresh Direct Join (no request)",
                    "rejected_request_link": False,
                    "error": "",
                }
            return {
                "ok": False,
                "link": "",
                "mode": "empty",
                "rejected_request_link": False,
                "error": "Telegram returned an empty invite link.",
            }
        except FloodWait as fw:
            wait_s = int(getattr(fw, "value", 0) or 0)
            if attempt == 0 and 0 < wait_s <= 10:
                await asyncio.sleep(wait_s + 0.5)
                continue
            last_exc = fw
            break
        except Exception as exc:
            last_exc = exc
            break

    # Fallback to export_chat_invite_link ONLY when create_chat_invite_link raised
    try:
        exported = await client.export_chat_invite_link(chat_id)
        exp_link = str(exported or "").strip()
        if exp_link:
            return {
                "ok": True,
                "link": exp_link,
                "mode": "Direct Primary Link",
                "rejected_request_link": False,
                "error": "",
            }
    except Exception as exp_exc:
        LOGGER.debug("export_chat_invite_link(%s) failed: %s", chat_id, exp_exc)

    return {
        "ok": False,
        "link": "",
        "mode": "failed",
        "rejected_request_link": False,
        "error": str(last_exc or "Failed to generate invite link."),
    }


async def resolve_group_join_link(
    client: Any,
    chat_id: int,
    *,
    username: Optional[str] = None,
    existing_invite_link: Optional[str] = None,
    can_invite: bool = False,
) -> Dict[str, Any]:
    """
    Resolve best join link for a group:
    - If `can_invite`: mint a fresh direct-join link as PRIMARY (even for public groups),
      with `https://t.me/{username}` as SECONDARY if available.
    - Otherwise: fall back to `https://t.me/{username}` (and existing `invite_link` as secondary)
      with a clear note that public links may require approval if enabled.
    """
    public_url = f"https://t.me/{username.lstrip('@')}" if username else ""
    existing = str(existing_invite_link or "").strip()

    if can_invite:
        fresh = await create_fresh_direct_invite_link(client, chat_id)
        if fresh.get("ok") and fresh.get("link"):
            primary = str(fresh["link"])
            secondary = public_url if (public_url and public_url != primary) else (
                existing if (existing and existing != primary) else ""
            )
            return {
                "ok": True,
                "primary_link": primary,
                "secondary_link": secondary,
                "primary_label": "🚀 Join Group Directly",
                "secondary_label": "🌐 Open Public Group Link" if secondary == public_url else "🔑 Open Invite Link",
                "mode": str(fresh.get("mode") or "Fresh Direct Join (no request)"),
                "note": "Fresh direct invite minted — bypasses approval even on public groups.",
                "can_regenerate": True,
            }
        # If fresh mint failed, still fall back cleanly
        if fresh.get("rejected_request_link"):
            note = "Telegram forced a join-request link (revoked automatically). Falling back to existing link."
        else:
            note = f"Fresh link failed ({fresh.get('error', 'unknown')}). Showing existing link."
    else:
        note = "Bot lacks Invite Users permission; public links may ask for approval if enabled."

    if public_url:
        secondary = existing if (existing and existing != public_url) else ""
        return {
            "ok": True,
            "primary_link": public_url,
            "secondary_link": secondary,
            "primary_label": "🌐 Open Group Link",
            "secondary_label": "🔑 Open Invite Link",
            "mode": "Existing / Public Link",
            "note": note,
            "can_regenerate": can_invite,
        }
    if existing:
        return {
            "ok": True,
            "primary_link": existing,
            "secondary_link": "",
            "primary_label": "🌐 Open Group Link",
            "secondary_label": "",
            "mode": "Existing / Public Link",
            "note": note,
            "can_regenerate": can_invite,
        }
    return {
        "ok": False,
        "primary_link": "",
        "secondary_link": "",
        "primary_label": "",
        "secondary_label": "",
        "mode": "Unavailable",
        "note": "No public username or invite link available and bot lacks Invite Users permission.",
        "can_regenerate": False,
    }
