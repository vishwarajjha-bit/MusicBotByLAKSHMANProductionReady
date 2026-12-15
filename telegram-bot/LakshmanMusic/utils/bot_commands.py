"""
Telegram Slash-Command Menu Definitions & Startup Registration.
Registers clean, categorized '/' command lists for Groups, Group Admins,
Private DMs, and Owner DM so tapping Telegram's '/' button or typing '/'
immediately shows all available bot commands.
"""

from __future__ import annotations

import re
from typing import Iterable, Sequence, Tuple

COMMAND_NAME_RE = re.compile(r"^[a-z0-9_]{1,32}$")

# Shown when tapping '/' or typing '/' inside any Group chat (and Default scope)
GROUP_COMMANDS: Tuple[Tuple[str, str], ...] = (
    ("play", "Play audio song in Voice Chat"),
    ("vplay", "Play video stream in Voice Chat"),
    ("playforce", "Force-play a track immediately (Admin)"),
    ("vplayforce", "Force-play a video immediately (Admin)"),
    ("pause", "Pause current Voice Chat playback"),
    ("resume", "Resume paused track & restore controls"),
    ("skip", "Skip to the next song in queue"),
    ("stop", "Stop playback and clear the queue"),
    ("queue", "Show current playing & upcoming queue"),
    ("fx", "Open Live VC Audio FX Studio"),
    ("slowed", "Apply Slowed + Reverb audio effect"),
    ("bass", "Apply Deep Bass Boost audio effect"),
    ("nightcore", "Apply Nightcore audio effect"),
    ("8d", "Apply 8D Spatial Surround audio effect"),
    ("normal", "Reset Live Audio FX back to Normal"),
    ("sleep", "Set VC Sleep Timer (15m / 1h / 5songs / off)"),
    ("speed", "Change playback speed (0.5x – 2.0x)"),
    ("seek", "Seek forward by given seconds"),
    ("seekback", "Seek backward by given seconds"),
    ("loop", "Loop current track (1-10 or off)"),
    ("shuffle", "Shuffle upcoming queued tracks"),
    ("voteskip", "Vote to skip current track (or on/off)"),
    ("wrapped", "Generate HD Group Music Wrapped photo card"),
    ("qlcard", "Show realtime HD Group Music Quiz leaderboard"),
    ("quiz", "Toggle daily Music Quiz or start a live round (Admin)"),
    ("radio", "Start 1-tap Mood Radio non-stop mix in VC"),
    ("topsongs", "Show group's most played songs"),
    ("toplisteners", "Show group's top DJs & listeners"),
    ("playlist", "Manage & share cross-device cloud playlists"),
    ("recents", "View & share your auto-saved 10 recent songs"),
    ("grouprecents", "View & share group's 15 recent songs"),
    ("mplay", "Enable or disable music playback in group (Admin)"),
    ("queuelimit", "Cap max upcoming songs per user (Admin)"),
    ("dplay", "Allow or block duplicate songs in queue (Admin)"),
    ("invite", "Toggle auto VC invite box (on/off)"),
    ("joiningcard", "Toggle Voice Chat joining card (on/off)"),
    ("vccard", "Toggle VC start & end summary cards (on/off)"),
    ("playmode", "Change group play mode (Direct/Inline/Admin)"),
    ("channelplay", "Link a channel for channel VC play"),
    ("auth", "Grant music admin rights to a user"),
    ("unauth", "Remove a user from group auth list"),
    ("authusers", "Show group's authorized music users"),
    ("settings", "Open interactive group music settings"),
    ("lang", "Change bot language (English / Hindi / Bengali)"),
    ("reload", "Refresh group admin cache"),
    ("reboot", "Reboot bot player for this group"),
    ("ping", "Check bot latency, uptime & status"),
    ("stats", "View global bot statistics"),
    ("help", "Open Help & Commands menu + full guide"),
)

# Shown in Private DM for regular users
PRIVATE_COMMANDS: Tuple[Tuple[str, str], ...] = (
    ("start", "Start bot & launch Music Mini App"),
    ("help", "Open Help & Commands menu + TXT/PDF guide"),
    ("playlist", "Manage & share cross-device cloud playlists"),
    ("recents", "View & share your auto-saved 10 recent songs"),
    ("lang", "Change bot language (English / Hindi / Bengali)"),
    ("ping", "Check bot latency, uptime & status"),
    ("stats", "View global bot statistics"),
)

# Shown in Private DM for the Bot Owner (standard LakshmanMusic Sudo & Owner controls)
OWNER_PRIVATE_COMMANDS: Tuple[Tuple[str, str], ...] = PRIVATE_COMMANDS + (
    ("setstart", "Change or disable 3s /start emoji or sticker"),
    ("links", "Manage Updates, Support & Custom button links"),
    ("broadcast", "Broadcast message to users or groups"),
    ("activevoice", "List active Voice Chats"),
    ("activevideo", "List active Video Chats"),
    ("ac", "Quick count of active Voice & Video Chats"),
    ("autoend", "Configure empty-VC auto-end timer"),
    ("autoleave", "Toggle idle assistant auto-leave"),
    ("blacklistedchats", "View blacklisted chats list"),
    ("blockedusers", "View blocked users list"),
    ("gbannedusers", "View globally banned users list"),
    ("clean", "View disk usage & clean cache folders"),
    ("logs", "Fetch bot runtime log file"),
    ("maintenance", "Toggle bot maintenance mode"),
    ("speedtest", "Run server speedtest"),
    ("addsudo", "Add a sudo user (Owner only)"),
    ("delsudo", "Remove a sudo user (Owner only)"),
    ("sudolist", "View sudo users list"),
    ("restart", "Restart the bot cleanly"),
)


def validate_command_specs(specs: Sequence[Tuple[str, str]]) -> list[str]:
    """Validate Telegram BotCommand constraints (format, uniqueness, length)."""
    errors: list[str] = []
    if len(specs) > 100:
        errors.append(f"Too many commands ({len(specs)} > 100)")
    seen: set[str] = set()
    for cmd, desc in specs:
        if not COMMAND_NAME_RE.match(cmd):
            errors.append(f"Invalid command name: {cmd!r}")
        if cmd in seen:
            errors.append(f"Duplicate command: {cmd!r}")
        seen.add(cmd)
        if not desc or not (1 <= len(desc) <= 256):
            errors.append(f"Invalid description length for /{cmd}: {len(desc)}")
    return errors


def _to_bot_commands(specs: Iterable[Tuple[str, str]]):
    from pyrogram.types import BotCommand

    return [BotCommand(command=cmd, description=desc) for cmd, desc in specs]


async def register_bot_commands(client, owner_id: int | None = None, logger=None) -> dict[str, bool]:
    """Register Telegram '/' slash-command menus across group, admin, private, and owner scopes."""
    from pyrogram.types import (
        BotCommandScopeAllChatAdministrators,
        BotCommandScopeAllGroupChats,
        BotCommandScopeAllPrivateChats,
        BotCommandScopeChat,
        BotCommandScopeDefault,
    )

    group_cmds = _to_bot_commands(GROUP_COMMANDS)
    private_cmds = _to_bot_commands(PRIVATE_COMMANDS)
    owner_cmds = _to_bot_commands(OWNER_PRIVATE_COMMANDS)

    targets = [
        ("default", BotCommandScopeDefault(), group_cmds),
        ("all_group_chats", BotCommandScopeAllGroupChats(), group_cmds),
        ("all_chat_admins", BotCommandScopeAllChatAdministrators(), group_cmds),
        ("all_private_chats", BotCommandScopeAllPrivateChats(), private_cmds),
    ]
    if owner_id:
        try:
            targets.append(("owner_private", BotCommandScopeChat(chat_id=int(owner_id)), owner_cmds))
        except (TypeError, ValueError):
            pass

    results: dict[str, bool] = {}
    for name, scope, cmds in targets:
        try:
            await client.set_bot_commands(cmds, scope=scope)
            results[name] = True
        except Exception as exc:
            results[name] = False
            if logger is not None:
                logger.warning(f"set_bot_commands ({name}) skipped: {exc}")
    return results
