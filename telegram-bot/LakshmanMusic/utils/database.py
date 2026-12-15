#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import random

from LakshmanMusic import userbot
from LakshmanMusic.core.mongo import mongodb

authdb = mongodb.adminauth
authuserdb = mongodb.authuser
autoenddb = mongodb.autoend
autoleavedb = mongodb.autoleave
assdb = mongodb.assistants
blacklist_chatdb = mongodb.blacklistChat
blockeddb = mongodb.blockedusers
chatsdb = mongodb.chats
channeldb = mongodb.cplaymode
countdb = mongodb.upcount
gbansdb = mongodb.gban
langdb = mongodb.language
onoffdb = mongodb.onoffper
playmodedb = mongodb.playmode
playtypedb = mongodb.playtypedb
skipdb = mongodb.skipmode
sudoersdb = mongodb.sudoers
usersdb = mongodb.tgusersdb
vcinvitedb = mongodb.vcinvite
vcjoiningcarddb = mongodb.vcjoiningcard
vccarddb = mongodb.vccard
group_statsdb = mongodb.group_stats
voteskip_configdb = mongodb.voteskip_config
wrapped_configdb = mongodb.wrapped_config
mplaydb = mongodb.mplay_config
group_queue_configdb = mongodb.group_queue_config
quiz_configdb = mongodb.quiz_config
quiz_scoresdb = mongodb.quiz_scores

# Shifting to memory [mongo sucks often]
active = []
activevideo = []
assistantdict = {}
autoend = {}
autoleave = {}
count = {}
channelconnect = {}
langm = {}
loop = {}
maintenance = []
nonadmin = {}
pause = {}
playmode = {}
playtype = {}
skipmode = {}
autoplay_map = {}
repeat_mode_map = {}
played_history_map = {}
vcinvite_cache = {}
vcjoiningcard_cache: dict[int, bool] = {}
vccard_cache: dict[int, bool] = {}
_autoend_timeout_cache: int | None = None
_voteskip_enabled_cache: dict[int, bool] = {}
_group_wrapped_auto_cache: dict[int, bool] = {}
mplay_cache: dict[int, dict] = {}
_queuelimit_cache: dict[int, int] = {}
_dplay_cache: dict[int, bool] = {}
_group_quiz_enabled_cache: dict[int, bool] = {}


_SONG_NOISE_WORDS = frozenset(
    {
        "official",
        "video",
        "audio",
        "song",
        "songs",
        "full",
        "lyrics",
        "lyric",
        "lyrical",
        "music",
        "hd",
        "4k",
        "8k",
        "feat",
        "ft",
        "featuring",
        "new",
        "latest",
        "status",
        "whatsapp",
        "shorts",
        "short",
        "remix",
        "version",
        "original",
        "slowed",
        "reverb",
        "lofi",
        "lo",
        "fi",
        "cover",
        "live",
        "unplugged",
        "acoustic",
        "mashup",
        "jukebox",
        "mp3",
        "mp4",
        "mv",
        "ost",
        "theme",
        "title",
        "track",
        "teaser",
        "trailer",
        "promo",
        "tseries",
        "series",
        "vevo",
        "saregama",
        "tips",
        "yrf",
        "sony",
        "zee",
        "records",
        "entertainment",
        "studios",
        "studio",
        "presents",
        "the",
        "and",
        "with",
        "from",
        "for",
        "by",
        "in",
        "of",
        "a",
    }
)
_BRACKET_TAG_RE = None
_SEP_SPLIT_RE = None
_DASH_SPLIT_RE = None
_PLAYED_HISTORY_MAX = 120


def _normalize_title_key(title: str | None) -> str:
    import re

    clean = re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()
    return " ".join(clean.split())[:80]


def _clean_song_segment(text: str) -> str:
    import re

    words = [
        w
        for w in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if w not in _SONG_NOISE_WORDS and not (len(w) == 4 and w.isdigit() and 1950 <= int(w) <= 2035)
    ]
    return " ".join(words)


def _extract_song_fingerprint(title: str | None) -> tuple[str, tuple[str, ...], frozenset[str]]:
    """
    Extract a normalized song identity from a YouTube title:
      - primary_clean: cleaned main song segment before '|' / '//' / '•' / '~'
      - dash_parts: non-empty cleaned segments split on ' - ' / ' – ' / ' — '
      - core_tokens: meaningful non-noise tokens across the primary segment
    """
    import re

    global _BRACKET_TAG_RE, _SEP_SPLIT_RE, _DASH_SPLIT_RE
    if _BRACKET_TAG_RE is None:
        _BRACKET_TAG_RE = re.compile(r"[\(\[\{【（][^\)\]\}】）]{1,80}[\)\]\}】）]")
        _SEP_SPLIT_RE = re.compile(r"\s*(?:\||//|•|·|~|｜)\s*")
        _DASH_SPLIT_RE = re.compile(r"\s+[-–—:]\s+|\s*[–—]\s*")

    raw = str(title or "").strip()
    if not raw:
        return "", (), frozenset()

    # Strip bracketed descriptors like (Official Video), [Lyrics], (From "Movie")
    stripped = _BRACKET_TAG_RE.sub(" ", raw).strip() or raw

    # Split major pipe-style metadata blocks; take first meaningful block
    major_parts = [p.strip() for p in _SEP_SPLIT_RE.split(stripped) if p.strip()]
    primary_raw = ""
    for part in major_parts:
        if _clean_song_segment(part):
            primary_raw = part
            break
    if not primary_raw:
        primary_raw = stripped

    dash_parts_list: list[str] = []
    for dp in _DASH_SPLIT_RE.split(primary_raw):
        cleaned = _clean_song_segment(dp)
        if cleaned:
            dash_parts_list.append(cleaned)

    primary_clean = _clean_song_segment(primary_raw)
    if not primary_clean:
        primary_clean = _clean_song_segment(stripped)
    core_tokens = frozenset(w for w in primary_clean.split() if len(w) >= 2)
    return primary_clean, tuple(dash_parts_list), core_tokens


def titles_represent_same_song(title_a: str | None, title_b: str | None) -> bool:
    """Return True when two YouTube titles are very likely different uploads of the same song."""
    norm_a = _normalize_title_key(title_a)
    norm_b = _normalize_title_key(title_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True

    prim_a, parts_a, tok_a = _extract_song_fingerprint(title_a)
    prim_b, parts_b, tok_b = _extract_song_fingerprint(title_b)
    if not prim_a or not prim_b:
        return False

    # Same cleaned primary title (e.g. "Kesariya (Official Video)" vs "Kesariya [Full Lyrics]")
    if prim_a == prim_b and len(prim_a) >= 4:
        return True

    # Guard against "Artist - Song A" vs "Artist - Song B" AND "Song A - Movie" vs "Song B - Movie":
    if len(parts_a) >= 2 and len(parts_b) >= 2:
        if parts_a[0] == parts_b[0] and parts_a[1] != parts_b[1]:
            if parts_a[1] in norm_b or parts_b[1] in norm_a:
                return True
            return False
        # Distinct left sides sharing the same right side (e.g. "Tum Hi Ho - Aashiqui 2" vs "Chahun Main Ya Naa - Aashiqui 2")
        # are different songs from the same movie/artist — never treat as the same song!
        if parts_a[0] != parts_b[0] and parts_a[1] == parts_b[1]:
            return False

    # Match "Song - Movie/Singer" against "Song" (or "Artist - Song" against "Song | Artist")
    if parts_a and parts_b:
        if len(parts_a) == 1 and len(parts_b) >= 2:
            if parts_a[0] in (parts_b[0], parts_b[1]) and len(parts_a[0]) >= 4:
                return True
        elif len(parts_b) == 1 and len(parts_a) >= 2:
            if parts_b[0] in (parts_a[0], parts_a[1]) and len(parts_b[0]) >= 4:
                return True

    # High token containment on core title tokens (e.g. "Heeriye Jasleen Royal Arijit" vs "Heeriye Arijit")
    if len(tok_a) >= 2 and len(tok_b) >= 2:
        shared = tok_a & tok_b
        shorter = min(len(tok_a), len(tok_b))
        if shared and (len(shared) / shorter) >= 0.8:
            # Make sure first meaningful token (usually the song's opening word) overlaps
            first_a = prim_a.split()[0]
            first_b = prim_b.split()[0]
            if first_a in tok_b or first_b in tok_a:
                return True

    return False


def is_autoplay_sync(chat_id: int) -> bool:
    val = autoplay_map.get(chat_id)
    return False if val is None else bool(val)


async def get_autoplay(chat_id: int) -> bool:
    return is_autoplay_sync(chat_id)


async def set_autoplay(chat_id: int, enabled: bool):
    autoplay_map[chat_id] = bool(enabled)


async def get_repeat_mode(chat_id: int) -> str:
    return repeat_mode_map.get(chat_id, "off")


async def set_repeat_mode(chat_id: int, mode: str):
    clean = mode if mode in ("off", "one", "all") else "off"
    repeat_mode_map[chat_id] = clean


def record_played_track(chat_id: int, vidid: str | None, title: str | None = None):
    hist = played_history_map.setdefault(
        chat_id, {"vidids": [], "titles": [], "raw_titles": []}
    )
    hist.setdefault("raw_titles", [])
    if vidid:
        vid = str(vidid).strip()
        if vid and vid not in ("telegram", "soundcloud", "index_url"):
            if vid in hist["vidids"]:
                hist["vidids"].remove(vid)
            hist["vidids"].append(vid)
            if len(hist["vidids"]) > _PLAYED_HISTORY_MAX:
                hist["vidids"] = hist["vidids"][-_PLAYED_HISTORY_MAX:]
    tkey = _normalize_title_key(title)
    if tkey:
        if tkey in hist["titles"]:
            hist["titles"].remove(tkey)
        hist["titles"].append(tkey)
        if len(hist["titles"]) > _PLAYED_HISTORY_MAX:
            hist["titles"] = hist["titles"][-_PLAYED_HISTORY_MAX:]
    raw_t = str(title or "").strip()
    if raw_t:
        if raw_t in hist["raw_titles"]:
            hist["raw_titles"].remove(raw_t)
        hist["raw_titles"].append(raw_t)
        if len(hist["raw_titles"]) > _PLAYED_HISTORY_MAX:
            hist["raw_titles"] = hist["raw_titles"][-_PLAYED_HISTORY_MAX:]


def has_played_track(chat_id: int, vidid: str | None, title: str | None = None) -> bool:
    hist = played_history_map.get(chat_id)
    if not hist:
        return False
    if vidid and str(vidid).strip() in hist.get("vidids", ()):
        return True
    tkey = _normalize_title_key(title)
    if tkey and tkey in hist.get("titles", ()):
        return True
    raw_t = str(title or "").strip()
    if raw_t:
        for past in hist.get("raw_titles", ()):
            if titles_represent_same_song(raw_t, past):
                return True
        # Backwards compatibility for callers/tests populating only hist["titles"]
        if not hist.get("raw_titles"):
            for past_key in hist.get("titles", ()):
                if titles_represent_same_song(raw_t, past_key):
                    return True
    return False


async def get_assistant_number(chat_id: int) -> str:
    assistant = assistantdict.get(chat_id)
    return assistant


async def get_client(assistant: int):
    if int(assistant) == 1:
        return userbot.one
    elif int(assistant) == 2:
        return userbot.two
    elif int(assistant) == 3:
        return userbot.three
    elif int(assistant) == 4:
        return userbot.four
    elif int(assistant) == 5:
        return userbot.five


async def set_assistant_new(chat_id, number):
    number = int(number)
    await assdb.update_one(
        {"chat_id": chat_id},
        {"$set": {"assistant": number}},
        upsert=True,
    )


async def set_assistant(chat_id):
    from LakshmanMusic.core.userbot import assistants

    ran_assistant = random.choice(assistants)
    assistantdict[chat_id] = ran_assistant
    await assdb.update_one(
        {"chat_id": chat_id},
        {"$set": {"assistant": ran_assistant}},
        upsert=True,
    )
    userbot = await get_client(ran_assistant)
    return userbot


async def get_assistant(chat_id: int) -> str:
    from LakshmanMusic.core.userbot import assistants

    assistant = assistantdict.get(chat_id)
    if not assistant:
        dbassistant = await assdb.find_one({"chat_id": chat_id})
        if not dbassistant:
            userbot = await set_assistant(chat_id)
            return userbot
        else:
            got_assis = dbassistant["assistant"]
            if got_assis in assistants:
                assistantdict[chat_id] = got_assis
                userbot = await get_client(got_assis)
                return userbot
            else:
                userbot = await set_assistant(chat_id)
                return userbot
    else:
        if assistant in assistants:
            userbot = await get_client(assistant)
            return userbot
        else:
            userbot = await set_assistant(chat_id)
            return userbot


async def set_calls_assistant(chat_id):
    from LakshmanMusic.core.userbot import assistants

    ran_assistant = random.choice(assistants)
    assistantdict[chat_id] = ran_assistant
    await assdb.update_one(
        {"chat_id": chat_id},
        {"$set": {"assistant": ran_assistant}},
        upsert=True,
    )
    return ran_assistant


async def group_assistant(self, chat_id: int) -> int:
    from LakshmanMusic.core.userbot import assistants

    assistant = assistantdict.get(chat_id)
    if not assistant:
        dbassistant = await assdb.find_one({"chat_id": chat_id})
        if not dbassistant:
            assis = await set_calls_assistant(chat_id)
        else:
            assis = dbassistant["assistant"]
            if assis in assistants:
                assistantdict[chat_id] = assis
                assis = assis
            else:
                assis = await set_calls_assistant(chat_id)
    else:
        if assistant in assistants:
            assis = assistant
        else:
            assis = await set_calls_assistant(chat_id)
    if int(assis) == 1:
        return self.one
    elif int(assis) == 2:
        return self.two
    elif int(assis) == 3:
        return self.three
    elif int(assis) == 4:
        return self.four
    elif int(assis) == 5:
        return self.five


async def is_skipmode(chat_id: int) -> bool:
    mode = skipmode.get(chat_id)
    if not mode:
        user = await skipdb.find_one({"chat_id": chat_id})
        if not user:
            skipmode[chat_id] = True
            return True
        skipmode[chat_id] = False
        return False
    return mode


async def skip_on(chat_id: int):
    skipmode[chat_id] = True
    user = await skipdb.find_one({"chat_id": chat_id})
    if user:
        return await skipdb.delete_one({"chat_id": chat_id})


async def skip_off(chat_id: int):
    skipmode[chat_id] = False
    user = await skipdb.find_one({"chat_id": chat_id})
    if not user:
        return await skipdb.insert_one({"chat_id": chat_id})


async def get_upvote_count(chat_id: int) -> int:
    mode = count.get(chat_id)
    if not mode:
        mode = await countdb.find_one({"chat_id": chat_id})
        if not mode:
            return 5
        count[chat_id] = mode["mode"]
        return mode["mode"]
    return mode


async def set_upvotes(chat_id: int, mode: int):
    count[chat_id] = mode
    await countdb.update_one(
        {"chat_id": chat_id}, {"$set": {"mode": mode}}, upsert=True
    )


async def is_autoend() -> bool:
    chat_id = 1234
    user = await autoenddb.find_one({"chat_id": chat_id})
    return bool(user)


async def autoend_on():
    chat_id = 1234
    await autoenddb.update_one(
        {"chat_id": chat_id}, {"$set": {"chat_id": chat_id}}, upsert=True
    )


async def autoend_off():
    chat_id = 1234
    await autoenddb.delete_many({"chat_id": chat_id})


async def get_autoend_timeout() -> int:
    global _autoend_timeout_cache
    from LakshmanMusic.utils.autoend_utils import (
        DEFAULT_AUTOEND_SECONDS,
        clamp_autoend_seconds,
    )

    if _autoend_timeout_cache is not None:
        return _autoend_timeout_cache
    try:
        doc = await autoenddb.find_one({"chat_id": "autoend_timeout"})
        if doc and "seconds" in doc:
            _autoend_timeout_cache = clamp_autoend_seconds(doc["seconds"])
            return _autoend_timeout_cache
    except Exception:
        pass
    _autoend_timeout_cache = DEFAULT_AUTOEND_SECONDS
    return _autoend_timeout_cache


async def set_autoend_timeout(seconds: int) -> int:
    global _autoend_timeout_cache
    from LakshmanMusic.utils.autoend_utils import clamp_autoend_seconds

    safe_sec = clamp_autoend_seconds(seconds)
    _autoend_timeout_cache = safe_sec
    await autoenddb.update_one(
        {"chat_id": "autoend_timeout"},
        {"$set": {"chat_id": "autoend_timeout", "seconds": safe_sec}},
        upsert=True,
    )
    return safe_sec


async def is_autoleave() -> bool:
    chat_id = 1234
    user = await autoleavedb.find_one({"chat_id": chat_id})
    return bool(user)


async def autoleave_on():
    chat_id = 1234
    await autoleavedb.update_one(
        {"chat_id": chat_id}, {"$set": {"chat_id": chat_id}}, upsert=True
    )


async def autoleave_off():
    chat_id = 1234
    await autoleavedb.delete_many({"chat_id": chat_id})


async def get_loop(chat_id: int) -> int:
    lop = loop.get(chat_id)
    if not lop:
        return 0
    return lop


async def set_loop(chat_id: int, mode: int):
    loop[chat_id] = mode


async def get_cmode(chat_id: int) -> int:
    mode = channelconnect.get(chat_id)
    if not mode:
        mode = await channeldb.find_one({"chat_id": chat_id})
        if not mode:
            return None
        channelconnect[chat_id] = mode["mode"]
        return mode["mode"]
    return mode


async def set_cmode(chat_id: int, mode: int):
    channelconnect[chat_id] = mode
    await channeldb.update_one(
        {"chat_id": chat_id}, {"$set": {"mode": mode}}, upsert=True
    )


async def get_playtype(chat_id: int) -> str:
    mode = playtype.get(chat_id)
    if not mode:
        mode = await playtypedb.find_one({"chat_id": chat_id})
        if not mode:
            playtype[chat_id] = "Everyone"
            return "Everyone"
        playtype[chat_id] = mode["mode"]
        return mode["mode"]
    return mode


async def set_playtype(chat_id: int, mode: str):
    playtype[chat_id] = mode
    await playtypedb.update_one(
        {"chat_id": chat_id}, {"$set": {"mode": mode}}, upsert=True
    )


async def get_playmode(chat_id: int) -> str:
    mode = playmode.get(chat_id)
    if not mode:
        mode = await playmodedb.find_one({"chat_id": chat_id})
        if not mode:
            playmode[chat_id] = "Direct"
            return "Direct"
        playmode[chat_id] = mode["mode"]
        return mode["mode"]
    return mode


async def set_playmode(chat_id: int, mode: str):
    playmode[chat_id] = mode
    await playmodedb.update_one(
        {"chat_id": chat_id}, {"$set": {"mode": mode}}, upsert=True
    )


async def get_lang(chat_id: int) -> str:
    mode = langm.get(chat_id)
    if not mode:
        lang = await langdb.find_one({"chat_id": chat_id})
        if not lang:
            langm[chat_id] = "en"
            return "en"
        langm[chat_id] = lang["lang"]
        return lang["lang"]
    return mode


async def set_lang(chat_id: int, lang: str):
    langm[chat_id] = lang
    await langdb.update_one({"chat_id": chat_id}, {"$set": {"lang": lang}}, upsert=True)


async def is_music_playing(chat_id: int) -> bool:
    mode = pause.get(chat_id)
    if not mode:
        return False
    return mode


async def music_on(chat_id: int):
    pause[chat_id] = True


async def music_off(chat_id: int):
    pause[chat_id] = False


async def get_active_chats() -> list:
    return active


async def is_active_chat(chat_id: int) -> bool:
    return chat_id in active


async def add_active_chat(chat_id: int):
    if chat_id not in active:
        active.append(chat_id)


async def remove_active_chat(chat_id: int):
    if chat_id in active:
        active.remove(chat_id)


async def get_active_video_chats() -> list:
    return activevideo


async def is_active_video_chat(chat_id: int) -> bool:
    return chat_id in activevideo


async def add_active_video_chat(chat_id: int):
    if chat_id not in activevideo:
        activevideo.append(chat_id)


async def remove_active_video_chat(chat_id: int):
    if chat_id in activevideo:
        activevideo.remove(chat_id)


async def check_nonadmin_chat(chat_id: int) -> bool:
    user = await authdb.find_one({"chat_id": chat_id})
    return user


async def is_nonadmin_chat(chat_id: int) -> bool:
    mode = nonadmin.get(chat_id)
    if not mode:
        user = await authdb.find_one({"chat_id": chat_id})
        if not user:
            nonadmin[chat_id] = False
            return False
        nonadmin[chat_id] = True
        return True
    return mode


async def add_nonadmin_chat(chat_id: int):
    nonadmin[chat_id] = True
    is_admin = await check_nonadmin_chat(chat_id)
    if is_admin:
        return
    return await authdb.insert_one({"chat_id": chat_id})


async def remove_nonadmin_chat(chat_id: int):
    nonadmin[chat_id] = False
    is_admin = await check_nonadmin_chat(chat_id)
    if not is_admin:
        return
    return await authdb.delete_one({"chat_id": chat_id})


async def is_on_off(on_off: int) -> bool:
    onoff = await onoffdb.find_one({"on_off": on_off})
    return onoff


async def add_on(on_off: int):
    is_on = await is_on_off(on_off)
    if is_on:
        return
    return await onoffdb.insert_one({"on_off": on_off})


async def add_off(on_off: int):
    is_off = await is_on_off(on_off)
    if not is_off:
        return
    return await onoffdb.delete_one({"on_off": on_off})


async def is_maintenance():
    if not maintenance:
        get = await onoffdb.find_one({"on_off": 1})
        if not get:
            maintenance.clear()
            maintenance.append(2)
            return True
        else:
            maintenance.clear()
            maintenance.append(1)
            return False
    else:
        return 1 not in maintenance


async def maintenance_off():
    maintenance.clear()
    maintenance.append(2)
    is_off = await is_on_off(1)
    if not is_off:
        return
    return await onoffdb.delete_one({"on_off": 1})


async def maintenance_on():
    maintenance.clear()
    maintenance.append(1)
    is_on = await is_on_off(1)
    if is_on:
        return
    return await onoffdb.insert_one({"on_off": 1})


async def is_served_user(user_id: int) -> bool:
    user = await usersdb.find_one({"user_id": user_id})
    return user


async def get_served_users() -> list:
    users_list = []
    async for user in usersdb.find({"user_id": {"$gt": 0}}):
        users_list.append(user)
    return users_list


async def add_served_user(user_id: int):
    is_served = await is_served_user(user_id)
    if is_served:
        return
    return await usersdb.insert_one({"user_id": user_id})


async def get_served_chats() -> list:
    chats_list = []
    async for chat in chatsdb.find({"chat_id": {"$lt": 0}}):
        chats_list.append(chat)
    return chats_list


async def is_served_chat(chat_id: int) -> bool:
    chat = await chatsdb.find_one({"chat_id": chat_id})
    return chat


async def add_served_chat(chat_id: int):
    is_served = await is_served_chat(chat_id)
    if is_served:
        return
    return await chatsdb.insert_one({"chat_id": chat_id})


async def blacklisted_chats() -> list:
    chats_list = []
    async for chat in blacklist_chatdb.find({"chat_id": {"$lt": 0}}):
        chats_list.append(chat["chat_id"])
    return chats_list


async def blacklist_chat(chat_id: int) -> bool:
    if not await blacklist_chatdb.find_one({"chat_id": chat_id}):
        await blacklist_chatdb.insert_one({"chat_id": chat_id})
        return True
    return False


async def whitelist_chat(chat_id: int) -> bool:
    if await blacklist_chatdb.find_one({"chat_id": chat_id}):
        await blacklist_chatdb.delete_one({"chat_id": chat_id})
        return True
    return False


async def _get_authusers(chat_id: int) -> dict[str, int]:
    _notes = await authuserdb.find_one({"chat_id": chat_id})
    if not _notes:
        return {}
    return _notes["notes"]


async def get_authuser_names(chat_id: int) -> list[str]:
    _notes = []
    for note in await _get_authusers(chat_id):
        _notes.append(note)
    return _notes


async def get_authuser(chat_id: int, name: str) -> bool | dict:
    name = name
    _notes = await _get_authusers(chat_id)
    if name in _notes:
        return _notes[name]
    else:
        return False


async def save_authuser(chat_id: int, name: str, note: dict):
    name = name
    _notes = await _get_authusers(chat_id)
    _notes[name] = note

    await authuserdb.update_one(
        {"chat_id": chat_id}, {"$set": {"notes": _notes}}, upsert=True
    )


async def delete_authuser(chat_id: int, name: str) -> bool:
    notesd = await _get_authusers(chat_id)
    name = name
    if name in notesd:
        del notesd[name]
        await authuserdb.update_one(
            {"chat_id": chat_id},
            {"$set": {"notes": notesd}},
            upsert=True,
        )
        return True
    return False


async def get_gbanned() -> list:
    results = []
    async for user in gbansdb.find({"user_id": {"$gt": 0}}):
        user_id = user["user_id"]
        results.append(user_id)
    return results


async def is_gbanned_user(user_id: int) -> bool:
    user = await gbansdb.find_one({"user_id": user_id})
    return user


async def add_gban_user(user_id: int):
    is_gbanned = await is_gbanned_user(user_id)
    if is_gbanned:
        return
    return await gbansdb.insert_one({"user_id": user_id})


async def remove_gban_user(user_id: int):
    is_gbanned = await is_gbanned_user(user_id)
    if not is_gbanned:
        return
    return await gbansdb.delete_one({"user_id": user_id})


async def get_sudoers() -> list:
    sudoers = await sudoersdb.find_one({"sudo": "sudo"})
    if not sudoers:
        return []
    return sudoers["sudoers"]


async def add_sudo(user_id: int) -> bool:
    sudoers = await get_sudoers()
    sudoers.append(user_id)
    await sudoersdb.update_one(
        {"sudo": "sudo"}, {"$set": {"sudoers": sudoers}}, upsert=True
    )
    return True


async def remove_sudo(user_id: int) -> bool:
    sudoers = await get_sudoers()
    sudoers.remove(user_id)
    await sudoersdb.update_one(
        {"sudo": "sudo"}, {"$set": {"sudoers": sudoers}}, upsert=True
    )
    return True


async def get_banned_users() -> list:
    results = []
    async for user in blockeddb.find({"user_id": {"$gt": 0}}):
        user_id = user["user_id"]
        results.append(user_id)
    return results


async def get_banned_count() -> int:
    users = blockeddb.find({"user_id": {"$gt": 0}})
    users = await users.to_list(length=100000)
    return len(users)


async def is_banned_user(user_id: int) -> bool:
    user = await blockeddb.find_one({"user_id": user_id})
    return user


async def add_banned_user(user_id: int):
    is_gbanned = await is_banned_user(user_id)
    if is_gbanned:
        return
    return await blockeddb.insert_one({"user_id": user_id})


async def remove_banned_user(user_id: int):
    is_gbanned = await is_banned_user(user_id)
    if not is_gbanned:
        return
    return await blockeddb.delete_one({"user_id": user_id})


async def is_vc_invite_enabled(chat_id: int) -> bool:
    cached = vcinvite_cache.get(chat_id)
    if cached is not None:
        return bool(cached)
    doc = await vcinvitedb.find_one({"chat_id": int(chat_id)})
    if not doc:
        vcinvite_cache[chat_id] = True
        return True
    enabled = bool(doc.get("enabled", True))
    vcinvite_cache[chat_id] = enabled
    return enabled


async def vc_invite_on(chat_id: int):
    vcinvite_cache[chat_id] = True
    await vcinvitedb.update_one(
        {"chat_id": int(chat_id)},
        {"$set": {"chat_id": int(chat_id), "enabled": True}},
        upsert=True,
    )


async def vc_invite_off(chat_id: int):
    vcinvite_cache[chat_id] = False
    await vcinvitedb.update_one(
        {"chat_id": int(chat_id)},
        {"$set": {"chat_id": int(chat_id), "enabled": False}},
        upsert=True,
    )


async def is_vc_joining_card_enabled(chat_id: int) -> bool:
    cid = int(chat_id)
    cached = vcjoiningcard_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await vcjoiningcarddb.find_one({"chat_id": cid})
    if not doc:
        vcjoiningcard_cache[cid] = False
        return False
    enabled = bool(doc.get("enabled", False))
    vcjoiningcard_cache[cid] = enabled
    return enabled


async def vc_joining_card_on(chat_id: int):
    cid = int(chat_id)
    vcjoiningcard_cache[cid] = True
    await vcjoiningcarddb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": True}},
        upsert=True,
    )


async def vc_joining_card_off(chat_id: int):
    cid = int(chat_id)
    vcjoiningcard_cache[cid] = False
    await vcjoiningcarddb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": False}},
        upsert=True,
    )


async def get_vc_joining_card_enabled_chats() -> list[int]:
    chats: list[int] = []
    async for doc in vcjoiningcarddb.find({"enabled": True}):
        cid = doc.get("chat_id")
        if cid is None:
            continue
        try:
            cid_int = int(cid)
            vcjoiningcard_cache[cid_int] = True
            chats.append(cid_int)
        except Exception:
            continue
    return chats


async def is_vc_card_enabled(chat_id: int) -> bool:
    """Default OFF in every group until an Admin or Bot Owner runs `/vccard on`."""
    cid = int(chat_id)
    cached = vccard_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await vccarddb.find_one({"chat_id": cid})
    if not doc:
        vccard_cache[cid] = False
        return False
    enabled = bool(doc.get("enabled", False))
    vccard_cache[cid] = enabled
    return enabled


async def vc_card_on(chat_id: int):
    cid = int(chat_id)
    vccard_cache[cid] = True
    await vccarddb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": True}},
        upsert=True,
    )


async def vc_card_off(chat_id: int):
    cid = int(chat_id)
    vccard_cache[cid] = False
    await vccarddb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": False}},
        upsert=True,
    )


async def get_mplay_status(chat_id: int) -> dict:
    """Return per-group music playback toggle status (default: enabled=True)."""
    cid = int(chat_id)
    cached = mplay_cache.get(cid)
    if cached is not None:
        return dict(cached)
    doc = await mplaydb.find_one({"chat_id": cid})
    if not doc:
        default_state = {
            "enabled": True,
            "disabled_by_id": None,
            "disabled_by_name": None,
            "disabled_by_mention": None,
            "updated_at": 0,
        }
        mplay_cache[cid] = default_state
        return dict(default_state)
    state = {
        "enabled": bool(doc.get("enabled", True)),
        "disabled_by_id": doc.get("disabled_by_id"),
        "disabled_by_name": doc.get("disabled_by_name"),
        "disabled_by_mention": doc.get("disabled_by_mention"),
        "updated_at": int(doc.get("updated_at") or 0),
    }
    mplay_cache[cid] = state
    return dict(state)


async def is_mplay_enabled(chat_id: int) -> bool:
    status = await get_mplay_status(chat_id)
    return bool(status.get("enabled", True))


async def set_mplay_status(
    chat_id: int,
    enabled: bool,
    *,
    actor_id: int | None = None,
    actor_name: str | None = None,
    actor_mention: str | None = None,
) -> dict:
    import time as _time

    cid = int(chat_id)
    is_on = bool(enabled)
    state = {
        "chat_id": cid,
        "enabled": is_on,
        "disabled_by_id": None if is_on else actor_id,
        "disabled_by_name": None if is_on else (str(actor_name or "").strip()[:64] or None),
        "disabled_by_mention": None if is_on else (str(actor_mention or "").strip() or None),
        "updated_at": int(_time.time()),
    }
    mplay_cache[cid] = {k: v for k, v in state.items() if k != "chat_id"}
    await mplaydb.update_one(
        {"chat_id": cid},
        {"$set": state},
        upsert=True,
    )
    return dict(mplay_cache[cid])


async def get_queuelimit(chat_id: int) -> int:
    """Return per-user upcoming queue cap for a group (0 = unlimited/off)."""
    cid = int(chat_id)
    cached = _queuelimit_cache.get(cid)
    if cached is not None:
        return int(cached)
    doc = await group_queue_configdb.find_one({"chat_id": cid})
    limit = 0 if not doc else max(0, int(doc.get("queuelimit") or 0))
    _queuelimit_cache[cid] = limit
    return limit


async def set_queuelimit(chat_id: int, limit: int) -> int:
    cid = int(chat_id)
    val = max(0, min(25, int(limit or 0)))
    _queuelimit_cache[cid] = val
    await group_queue_configdb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "queuelimit": val}},
        upsert=True,
    )
    return val


async def is_dplay_enabled(chat_id: int) -> bool:
    """Return whether duplicate song additions are allowed in this group (default: True)."""
    cid = int(chat_id)
    cached = _dplay_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await group_queue_configdb.find_one({"chat_id": cid})
    enabled = True if not doc else bool(doc.get("dplay_enabled", True))
    _dplay_cache[cid] = enabled
    return enabled


async def set_dplay_enabled(chat_id: int, enabled: bool) -> bool:
    cid = int(chat_id)
    val = bool(enabled)
    _dplay_cache[cid] = val
    await group_queue_configdb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "dplay_enabled": val}},
        upsert=True,
    )
    return val


async def record_group_play(
    chat_id: int,
    vidid: str,
    title: str,
    user_id: int | None,
    user_name: str,
    duration_sec: int = 0,
    is_anonymous: bool = False,
):
    """Persist a single group VC play event for /topsongs, /toplisteners, and /wrapped."""
    import re
    import time as _time

    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return
    clean_title = str(title or "").strip()[:120]
    if not clean_title:
        return

    # Strip HTML tags from Pyrogram user.mention if passed directly
    raw_name = re.sub(r"<[^>]+>", "", str(user_name or "")).strip()[:64]
    try:
        stored_uid = int(user_id) if user_id else 0
    except (TypeError, ValueError):
        stored_uid = 0

    def _is_anon_placeholder(val: str) -> bool:
        low = (val or "").strip().lower()
        return (
            not low
            or "anonymous admin" in low
            or "ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ" in low
            or low in ("anonymous", "admin", "group member", "listener")
        )

    if stored_uid > 0:
        anon_flag = False
        stored_name = raw_name
        if _is_anon_placeholder(stored_name):
            # Resolve the user's real Telegram account name instead of storing "Anonymous Admin"
            try:
                from LakshmanMusic import app as _bot_app

                u_obj = await _bot_app.get_users(stored_uid)
                full_name = " ".join(
                    p
                    for p in (
                        getattr(u_obj, "first_name", None),
                        getattr(u_obj, "last_name", None),
                    )
                    if p
                ).strip()
                uname = getattr(u_obj, "username", None)
                stored_name = (full_name or (f"@{uname}" if uname else "") or f"User {stored_uid}")[:64]
            except Exception:
                stored_name = f"User {stored_uid}"
    else:
        anon_flag = True
        stored_uid = 0
        stored_name = ""

    clean_vidid = str(vidid or "").strip()[:80] or _normalize_title_key(clean_title)
    try:
        dur = max(0, int(duration_sec or 0))
    except (TypeError, ValueError):
        dur = 0

    try:
        await group_statsdb.insert_one(
            {
                "chat_id": cid,
                "vidid": clean_vidid,
                "title": clean_title,
                "user_id": stored_uid,
                "user_name": stored_name,
                "is_anonymous": anon_flag,
                "duration_sec": dur,
                "played_at": _time.time(),
            }
        )
    except Exception:
        pass


def _stats_match_filter(chat_id: int, days: int | None = None) -> dict:
    import time as _time

    match: dict = {"chat_id": int(chat_id)}
    if days is not None and int(days) > 0:
        match["played_at"] = {"$gte": _time.time() - (int(days) * 86400)}
    return match


async def get_group_top_songs(
    chat_id: int,
    *,
    days: int | None = None,
    limit: int = 10,
) -> tuple[list[dict], int]:
    match = _stats_match_filter(chat_id, days)
    total_plays = await group_statsdb.count_documents(match)
    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": "$vidid",
                "title": {"$last": "$title"},
                "plays": {"$sum": 1},
                "duration_sec": {"$sum": "$duration_sec"},
            }
        },
        {"$sort": {"plays": -1, "duration_sec": -1}},
        {"$limit": max(1, int(limit))},
    ]
    rows = await group_statsdb.aggregate(pipeline).to_list(length=max(1, int(limit)))
    return (
        [
            {
                "vidid": r.get("_id", ""),
                "title": r.get("title", "Unknown Track"),
                "plays": int(r.get("plays") or 0),
                "duration_sec": int(r.get("duration_sec") or 0),
            }
            for r in rows
        ],
        int(total_plays),
    )


async def get_group_top_listeners(
    chat_id: int,
    *,
    days: int | None = None,
    limit: int = 10,
) -> tuple[list[dict], int]:
    match = _stats_match_filter(chat_id, days)
    total_plays = await group_statsdb.count_documents(match)
    listener_match = {**match, "user_id": {"$gt": 0}}
    pipeline = [
        {"$match": listener_match},
        {
            "$group": {
                "_id": "$user_id",
                "name": {"$last": "$user_name"},
                "plays": {"$sum": 1},
                "duration_sec": {"$sum": "$duration_sec"},
            }
        },
        {"$sort": {"plays": -1, "duration_sec": -1}},
        {"$limit": max(1, int(limit))},
    ]
    rows = await group_statsdb.aggregate(pipeline).to_list(length=max(1, int(limit)))
    result = []
    for r in rows:
        uid = int(r.get("_id") or 0)
        if uid <= 0:
            continue
        raw_name = str(r.get("name") or "").strip()
        if not raw_name or "anonymous admin" in raw_name.lower() or "ᴀɴᴏɴʏᴍᴏᴜs ᴀᴅᴍɪɴ" in raw_name.lower():
            raw_name = f"User {uid}"
        result.append(
            {
                "user_id": uid,
                "name": raw_name,
                "is_anonymous": False,
                "plays": int(r.get("plays") or 0),
                "duration_sec": int(r.get("duration_sec") or 0),
            }
        )
    return result, int(total_plays)


async def get_group_recap(chat_id: int, *, days: int | None = 7) -> dict:
    match = _stats_match_filter(chat_id, days)
    summary_pipe = [
        {"$match": match},
        {
            "$group": {
                "_id": None,
                "total_plays": {"$sum": 1},
                "total_duration_sec": {"$sum": "$duration_sec"},
                "songs": {"$addToSet": "$vidid"},
                "listeners": {"$addToSet": "$user_id"},
            }
        },
    ]
    agg = await group_statsdb.aggregate(summary_pipe).to_list(length=1)
    if not agg:
        return {
            "total_plays": 0,
            "total_duration_sec": 0,
            "unique_songs": 0,
            "unique_listeners": 0,
            "top_songs": [],
            "top_listeners": [],
        }
    row = agg[0]
    top_songs, _ = await get_group_top_songs(chat_id, days=days, limit=5)
    top_listeners, _ = await get_group_top_listeners(chat_id, days=days, limit=10)
    real_listener_ids = [
        uid for uid in (row.get("listeners") or []) if isinstance(uid, (int, float)) and int(uid) > 0
    ]
    return {
        "total_plays": int(row.get("total_plays") or 0),
        "total_duration_sec": int(row.get("total_duration_sec") or 0),
        "unique_songs": len(row.get("songs") or []),
        "unique_listeners": len(real_listener_ids),
        "top_songs": top_songs,
        "top_listeners": top_listeners,
    }


async def is_voteskip_enabled(chat_id: int) -> bool:
    cid = int(chat_id)
    cached = _voteskip_enabled_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await voteskip_configdb.find_one({"chat_id": cid})
    enabled = True if not doc else bool(doc.get("enabled", True))
    _voteskip_enabled_cache[cid] = enabled
    return enabled


async def set_voteskip_enabled(chat_id: int, enabled: bool) -> bool:
    cid = int(chat_id)
    val = bool(enabled)
    _voteskip_enabled_cache[cid] = val
    await voteskip_configdb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": val}},
        upsert=True,
    )
    return val


async def is_group_auto_wrapped_enabled(chat_id: int) -> bool:
    cid = int(chat_id)
    cached = _group_wrapped_auto_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await wrapped_configdb.find_one({"chat_id": cid})
    enabled = True if not doc else bool(doc.get("auto_enabled", True))
    _group_wrapped_auto_cache[cid] = enabled
    return enabled


async def set_group_auto_wrapped_enabled(chat_id: int, enabled: bool) -> bool:
    cid = int(chat_id)
    val = bool(enabled)
    _group_wrapped_auto_cache[cid] = val
    await wrapped_configdb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "auto_enabled": val}},
        upsert=True,
    )
    return val


async def get_wrapped_schedule() -> dict:
    doc = await wrapped_configdb.find_one({"chat_id": "global_schedule"})
    if not doc:
        return {
            "enabled": True,
            "weekday": 6,  # Sunday (0=Mon .. 6=Sun)
            "hour_ist": 20,  # 08:30 PM IST
            "minute_ist": 30,
            "hour_utc": 15,
            "auto_pin": False,
            "last_sent_week": "",
        }
    if "hour_ist" in doc:
        hour_ist = max(0, min(23, int(doc.get("hour_ist", 20))))
        minute_ist = max(0, min(59, int(doc.get("minute_ist", 30))))
    else:
        legacy_utc = max(0, min(23, int(doc.get("hour_utc", 15))))
        total_ist = (legacy_utc * 60 + 330) % 1440
        hour_ist = total_ist // 60
        minute_ist = total_ist % 60
    utc_total = (hour_ist * 60 + minute_ist - 330) % 1440
    return {
        "enabled": bool(doc.get("enabled", True)),
        "weekday": max(0, min(6, int(doc.get("weekday", 6)))),
        "hour_ist": hour_ist,
        "minute_ist": minute_ist,
        "hour_utc": utc_total // 60,
        "auto_pin": bool(doc.get("auto_pin", False)),
        "last_sent_week": str(doc.get("last_sent_week") or ""),
    }


async def set_wrapped_schedule(
    *,
    enabled: bool | None = None,
    weekday: int | None = None,
    hour_ist: int | None = None,
    minute_ist: int | None = None,
    hour_utc: int | None = None,
    auto_pin: bool | None = None,
    last_sent_week: str | None = None,
) -> dict:
    current = await get_wrapped_schedule()
    if enabled is not None:
        current["enabled"] = bool(enabled)
    if weekday is not None:
        current["weekday"] = max(0, min(6, int(weekday)))
    if hour_ist is not None:
        current["hour_ist"] = max(0, min(23, int(hour_ist)))
    if minute_ist is not None:
        current["minute_ist"] = max(0, min(59, int(minute_ist)))
    if hour_utc is not None and hour_ist is None and minute_ist is None:
        utc_h = max(0, min(23, int(hour_utc)))
        total_ist = (utc_h * 60 + 330) % 1440
        current["hour_ist"] = total_ist // 60
        current["minute_ist"] = total_ist % 60
    utc_total = (int(current["hour_ist"]) * 60 + int(current["minute_ist"]) - 330) % 1440
    current["hour_utc"] = utc_total // 60
    if auto_pin is not None:
        current["auto_pin"] = bool(auto_pin)
    if last_sent_week is not None:
        current["last_sent_week"] = str(last_sent_week)
    await wrapped_configdb.update_one(
        {"chat_id": "global_schedule"},
        {"$set": {"chat_id": "global_schedule", **current}},
        upsert=True,
    )
    return current


async def get_groups_with_recent_stats(days: int = 7) -> list[int]:
    import time as _time

    cutoff = _time.time() - (max(1, int(days)) * 86400)
    try:
        ids = await group_statsdb.distinct("chat_id", {"played_at": {"$gte": cutoff}})
        return [int(cid) for cid in ids if isinstance(cid, (int, float)) and int(cid) < 0]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Group Music Quiz & Weekly Quiz Leaderboard (Feature #7)
# ---------------------------------------------------------------------------

DEFAULT_QUIZ_SLOTS_IST = ["11:00", "15:00", "19:00", "22:00"]


async def get_quiz_schedule() -> dict:
    doc = await quiz_configdb.find_one({"chat_id": "global_quiz_schedule"})
    if not doc:
        return {
            "enabled": True,
            "daily_slots": list(DEFAULT_QUIZ_SLOTS_IST),
            "last_sent_slots": {},
            "quiz_auto_pin": False,
            "unique_per_group": True,
            "weekly_enabled": True,
            "weekly_weekday": 6,  # Sunday
            "weekly_hour_ist": 21,  # 09:00 PM IST
            "weekly_minute_ist": 0,
            "auto_pin": False,
            "last_sent_week": "",
        }
    slots = doc.get("daily_slots")
    if not isinstance(slots, list) or len(slots) != 4:
        slots = list(DEFAULT_QUIZ_SLOTS_IST)
    return {
        "enabled": bool(doc.get("enabled", True)),
        "daily_slots": [str(s) for s in slots[:4]],
        "last_sent_slots": dict(doc.get("last_sent_slots") or {}),
        "quiz_auto_pin": bool(doc.get("quiz_auto_pin", False)),
        "unique_per_group": bool(doc.get("unique_per_group", True)),
        "weekly_enabled": bool(doc.get("weekly_enabled", True)),
        "weekly_weekday": max(0, min(6, int(doc.get("weekly_weekday", 6)))),
        "weekly_hour_ist": max(0, min(23, int(doc.get("weekly_hour_ist", 21)))),
        "weekly_minute_ist": max(0, min(59, int(doc.get("weekly_minute_ist", 0)))),
        "auto_pin": bool(doc.get("auto_pin", False)),
        "last_sent_week": str(doc.get("last_sent_week") or ""),
    }


async def set_quiz_schedule(
    *,
    enabled: bool | None = None,
    daily_slots: list[str] | None = None,
    last_sent_slots: dict | None = None,
    quiz_auto_pin: bool | None = None,
    unique_per_group: bool | None = None,
    weekly_enabled: bool | None = None,
    weekly_weekday: int | None = None,
    weekly_hour_ist: int | None = None,
    weekly_minute_ist: int | None = None,
    auto_pin: bool | None = None,
    last_sent_week: str | None = None,
) -> dict:
    current = await get_quiz_schedule()
    if enabled is not None:
        current["enabled"] = bool(enabled)
    if daily_slots is not None and len(daily_slots) == 4:
        current["daily_slots"] = [str(s) for s in daily_slots]
    if last_sent_slots is not None:
        # Keep only recent 16 slot keys so document stays tiny
        trimmed = dict(list(last_sent_slots.items())[-16:])
        current["last_sent_slots"] = trimmed
    if quiz_auto_pin is not None:
        current["quiz_auto_pin"] = bool(quiz_auto_pin)
    if unique_per_group is not None:
        current["unique_per_group"] = bool(unique_per_group)
    if weekly_enabled is not None:
        current["weekly_enabled"] = bool(weekly_enabled)
    if weekly_weekday is not None:
        current["weekly_weekday"] = max(0, min(6, int(weekly_weekday)))
    if weekly_hour_ist is not None:
        current["weekly_hour_ist"] = max(0, min(23, int(weekly_hour_ist)))
    if weekly_minute_ist is not None:
        current["weekly_minute_ist"] = max(0, min(59, int(weekly_minute_ist)))
    if auto_pin is not None:
        current["auto_pin"] = bool(auto_pin)
    if last_sent_week is not None:
        current["last_sent_week"] = str(last_sent_week)

    await quiz_configdb.update_one(
        {"chat_id": "global_quiz_schedule"},
        {"$set": {"chat_id": "global_quiz_schedule", **current}},
        upsert=True,
    )
    return current


async def is_group_quiz_enabled(chat_id: int) -> bool:
    cid = int(chat_id)
    cached = _group_quiz_enabled_cache.get(cid)
    if cached is not None:
        return bool(cached)
    doc = await quiz_configdb.find_one({"chat_id": cid})
    enabled = True if not doc else bool(doc.get("enabled", True))
    _group_quiz_enabled_cache[cid] = enabled
    return enabled


async def set_group_quiz_enabled(chat_id: int, enabled: bool) -> bool:
    cid = int(chat_id)
    val = bool(enabled)
    _group_quiz_enabled_cache[cid] = val
    await quiz_configdb.update_one(
        {"chat_id": cid},
        {"$set": {"chat_id": cid, "enabled": val}},
        upsert=True,
    )
    return val


async def record_quiz_answer_score(
    chat_id: int,
    user_id: int,
    user_name: str,
    is_correct: bool,
    points: int = 2,
) -> dict:
    """Record one quiz answer event and return the user's updated weekly & all-time totals in this chat."""
    import time as _time

    cid = int(chat_id)
    uid = int(user_id)
    awarded = int(points) if is_correct else 0
    await quiz_scoresdb.insert_one(
        {
            "chat_id": cid,
            "user_id": uid,
            "user_name": str(user_name or f"User {uid}")[:64],
            "correct": 1 if is_correct else 0,
            "points": awarded,
            "answered_at": _time.time(),
        }
    )
    return await get_user_quiz_stats(cid, uid, days=7)


async def get_user_quiz_stats(chat_id: int, user_id: int, days: int | None = 7) -> dict:
    import time as _time

    match_filter: dict = {"chat_id": int(chat_id), "user_id": int(user_id)}
    if days is not None and int(days) > 0:
        match_filter["answered_at"] = {"$gte": _time.time() - (int(days) * 86400)}
    pipe = [
        {"$match": match_filter},
        {
            "$group": {
                "_id": "$user_id",
                "points": {"$sum": "$points"},
                "correct_count": {"$sum": "$correct"},
                "attempts": {"$sum": 1},
            }
        },
    ]
    rows = await quiz_scoresdb.aggregate(pipe).to_list(length=1)
    if not rows:
        return {"points": 0, "correct_count": 0, "attempts": 0}
    r = rows[0]
    return {
        "points": int(r.get("points") or 0),
        "correct_count": int(r.get("correct_count") or 0),
        "attempts": int(r.get("attempts") or 0),
    }


async def get_quiz_leaderboard(
    chat_id: int,
    *,
    days: int | None = 7,
    limit: int = 10,
) -> tuple[list[dict], dict]:
    """Return `(leaders, summary)` for a group's Music Quiz leaderboard."""
    import time as _time

    match_filter: dict = {"chat_id": int(chat_id), "user_id": {"$gt": 0}}
    if days is not None and int(days) > 0:
        match_filter["answered_at"] = {"$gte": _time.time() - (int(days) * 86400)}

    leaders_pipe = [
        {"$match": match_filter},
        {
            "$group": {
                "_id": "$user_id",
                "name": {"$last": "$user_name"},
                "points": {"$sum": "$points"},
                "correct_count": {"$sum": "$correct"},
                "attempts": {"$sum": 1},
            }
        },
        {"$sort": {"points": -1, "correct_count": -1, "attempts": 1}},
        {"$limit": int(limit)},
    ]
    summary_pipe = [
        {"$match": match_filter},
        {
            "$group": {
                "_id": None,
                "total_answers": {"$sum": 1},
                "total_correct": {"$sum": "$correct"},
                "total_points": {"$sum": "$points"},
                "players": {"$addToSet": "$user_id"},
            }
        },
    ]

    leader_rows = await quiz_scoresdb.aggregate(leaders_pipe).to_list(length=int(limit))
    summary_rows = await quiz_scoresdb.aggregate(summary_pipe).to_list(length=1)

    leaders = [
        {
            "user_id": int(r.get("_id") or 0),
            "name": str(r.get("name") or f"User {r.get('_id')}"),
            "points": int(r.get("points") or 0),
            "correct_count": int(r.get("correct_count") or 0),
            "attempts": int(r.get("attempts") or 0),
        }
        for r in leader_rows
        if int(r.get("_id") or 0) > 0
    ]

    if summary_rows:
        s = summary_rows[0]
        summary = {
            "total_answers": int(s.get("total_answers") or 0),
            "total_correct": int(s.get("total_correct") or 0),
            "total_points": int(s.get("total_points") or 0),
            "unique_players": len(s.get("players") or []),
        }
    else:
        summary = {
            "total_answers": 0,
            "total_correct": 0,
            "total_points": 0,
            "unique_players": 0,
        }
    return leaders, summary


async def get_groups_with_quiz_activity(days: int = 7) -> list[int]:
    import time as _time

    cutoff = _time.time() - (max(1, int(days)) * 86400)
    try:
        ids = await quiz_scoresdb.distinct("chat_id", {"answered_at": {"$gte": cutoff}})
        return [int(cid) for cid in ids if isinstance(cid, (int, float)) and int(cid) < 0]
    except Exception:
        return []


