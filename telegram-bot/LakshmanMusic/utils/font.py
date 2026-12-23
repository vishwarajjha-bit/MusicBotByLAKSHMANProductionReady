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


_SANS_BOLD_MAP = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
    "𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞𝗟𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵",
)

_SANS_BOLD_ITALIC_MAP = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
    "𝘼𝘽𝘾𝘿𝙀𝙁𝙂𝙃𝙄𝙅𝙆𝙇𝙈𝙉𝙊𝙋𝙌𝙍𝙎𝙏𝙐𝙑𝙒𝙓𝙔𝙕𝙖𝙗𝙘𝙙𝙚𝙛𝙜𝙝𝙞𝙟𝙠𝙡𝙢𝙣𝙤𝙥𝙦𝙧𝙨𝙩𝙪𝙫𝙬𝙭𝙮𝙯",
)


def _translate_safe(text: str, table: dict[int, str]) -> str:
    if not text:
        return ""
    parts = _PROTECTED_RE.split(str(text))
    return "".join(part if idx % 2 == 1 else part.translate(table) for idx, part in enumerate(parts))


def sans_bold(text: str) -> str:
    """Convert ASCII letters/digits to bold geometric sans-serif display font."""
    return _translate_safe(text, _SANS_BOLD_MAP)


def sans_bold_italic(text: str) -> str:
    """Convert ASCII letters to bold italic geometric sans-serif display font."""
    return _translate_safe(text, _SANS_BOLD_ITALIC_MAP)


def sc(text: str) -> str:
    """Short alias for small_caps()."""
    return small_caps(text)
