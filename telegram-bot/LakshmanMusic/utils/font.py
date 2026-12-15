"""
Main-repo Unicode Small Caps font formatter for LakshmanMusic.
Matches the exact typography used across strings/langs/en.yml while preserving
HTML tags, URLs, @usernames, /commands, numbers, and emojis intact.
"""

from __future__ import annotations

import re

_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ",
)

# Preserve HTML tags, URLs, /commands, @handles, and format placeholders like {0}
_PROTECTED_RE = re.compile(
    r"(<[^>]+>|https?://\S+|t\.me/\S+|@[A-Za-z0-9_]+|/[A-Za-z0-9_]+|\{[^{}]*\})"
)


def small_caps(text: str) -> str:
    """Convert plain ASCII English letters to main-repo small caps safely."""
    if not text:
        return ""
    parts = _PROTECTED_RE.split(str(text))
    out = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            # Protected token (HTML tag, URL, @mention, /command, placeholder)
            out.append(part)
        else:
            out.append(part.translate(_SMALL_CAPS_MAP))
    return "".join(out)


def sc(text: str) -> str:
    """Short alias for small_caps()."""
    return small_caps(text)
