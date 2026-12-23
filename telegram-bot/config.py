#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
# All rights reserved.

import os
import re
from os import getenv
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from pyrogram import filters

_CONFIG_DIR = Path(__file__).resolve().parent


def reload_env_files(search_dirs=None) -> None:
    """Load non-empty keys from repo-root .env and bot-dir .env (later files win, blanks never clobber)."""
    if search_dirs is None:
        raw_dirs = [_CONFIG_DIR.parent, _CONFIG_DIR, Path.cwd()]
    else:
        raw_dirs = [Path(d) for d in search_dirs]

    seen = set()
    ordered_paths = []
    for base in raw_dirs:
        try:
            env_file = (base / ".env").resolve()
        except Exception:
            continue
        if env_file in seen or not env_file.is_file():
            continue
        seen.add(env_file)
        ordered_paths.append(env_file)

    if not ordered_paths:
        load_dotenv()
        return

    for env_file in ordered_paths:
        try:
            parsed = dotenv_values(env_file)
        except Exception:
            continue
        for key, val in (parsed or {}).items():
            if not key or val is None:
                continue
            clean = str(val).strip()
            if clean:
                os.environ[key] = clean


reload_env_files()

# Get this value from my.telegram.org/apps
API_ID = int(getenv("API_ID", 0))
API_HASH = getenv("API_HASH")

# Get your token from @BotFather on Telegram.
BOT_TOKEN = getenv("BOT_TOKEN")

# Default Single Music API configuration (strictly from .env — can be overridden live via /admin)
API_URL = getenv("API_URL", "").strip().rstrip("/")
API_KEY = getenv("API_KEY", "").strip()

# Optional Bot API 10.4 rich custom emojis (enable when owner has Telegram Premium)
RICH_CUSTOM_EMOJIS = getenv("RICH_CUSTOM_EMOJIS", "false").strip().lower() in ("1", "true", "yes", "on")

# Optional Join-Request Auto-DM NSFW avatar guard (lazy-loads NudeNet ONNX only if enabled)
AUTO_DM_NSFW_GUARD = getenv("AUTO_DM_NSFW_GUARD", "false").strip().lower() in ("1", "true", "yes", "on")

# Get your mongo url from cloud.mongodb.com
MONGO_DB_URI = getenv("MONGO_DB_URI", None)

DURATION_LIMIT_MIN = int(getenv("DURATION_LIMIT", 600))

# Chat id of a group for logging bot's activities
LOGGER_ID = int(getenv("LOGGER_ID", 0))

DEBUG_IGNORE_LOG = True
# Get this value from Telegram via /id
OWNER_ID = int(getenv("OWNER_ID", 0))

SUPPORT_CHANNEL = getenv("SUPPORT_CHANNEL", "")
SUPPORT_CHAT = getenv("SUPPORT_CHAT", "")

# Set this to True if you want the assistant to automatically leave chats after an interval
AUTO_LEAVING_ASSISTANT = bool(getenv("AUTO_LEAVING_ASSISTANT", None))


# Get this credentials from https://developer.spotify.com/dashboard
SPOTIFY_CLIENT_ID = getenv("SPOTIFY_CLIENT_ID", None)
SPOTIFY_CLIENT_SECRET = getenv("SPOTIFY_CLIENT_SECRET", None)


# Maximum limit for fetching playlist's track from youtube, spotify, apple links.
PLAYLIST_FETCH_LIMIT = int(getenv("PLAYLIST_FETCH_LIMIT", 25))


# Telegram audio and video file size limit (in bytes)
TG_AUDIO_FILESIZE_LIMIT = int(getenv("TG_AUDIO_FILESIZE_LIMIT", 104857600))
TG_VIDEO_FILESIZE_LIMIT = int(getenv("TG_VIDEO_FILESIZE_LIMIT", 1073741824))
# Checkout https://www.gbmb.org/mb-to-bytes for converting mb to bytes


# Get your pyrogram v2 session from @StringFatherBot on Telegram
STRING1 = getenv("STRING_SESSION", None)
STRING2 = getenv("STRING_SESSION2", None)
STRING3 = getenv("STRING_SESSION3", None)
STRING4 = getenv("STRING_SESSION4", None)
STRING5 = getenv("STRING_SESSION5", None)


BANNED_USERS = filters.user()
adminlist = {}
lyrical = {}
votemode = {}
autoclean = []
confirmer = {}


START_IMG_URL = getenv(
    "START_IMG_URL",
    "https://files.catbox.moe/34xlvu.jpg",
)
PING_IMG_URL = getenv(
    "PING_IMG_URL",
    "https://files.catbox.moe/34xlvu.jpg",
)
PLAYLIST_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
STATS_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
TELEGRAM_AUDIO_URL = "https://files.catbox.moe/34xlvu.jpg"
TELEGRAM_VIDEO_URL = "https://files.catbox.moe/34xlvu.jpg"
STREAM_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
SOUNCLOUD_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
YOUTUBE_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
SPOTIFY_ARTIST_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
SPOTIFY_ALBUM_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"
SPOTIFY_PLAYLIST_IMG_URL = "https://files.catbox.moe/34xlvu.jpg"


def time_to_seconds(time):
    stringt = str(time)
    return sum(int(x) * 60**i for i, x in enumerate(reversed(stringt.split(":"))))


DURATION_LIMIT = int(time_to_seconds(f"{DURATION_LIMIT_MIN}:00"))


if SUPPORT_CHANNEL:
    if not re.match("(?:http|https)://", SUPPORT_CHANNEL):
        raise SystemExit(
            "[ERROR] - Your SUPPORT_CHANNEL url is wrong. Please ensure that it starts with https://"
        )

if SUPPORT_CHAT:
    if not re.match("(?:http|https)://", SUPPORT_CHAT):
        raise SystemExit(
            "[ERROR] - Your SUPPORT_CHAT url is wrong. Please ensure that it starts with https://"
        )
