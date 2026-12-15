#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import logging
import os
import re
import time

from pyrogram.types import InlineKeyboardMarkup, Voice

import config
from LakshmanMusic import app
from LakshmanMusic.utils.formatters import (
    audio_formats,
    check_duration,
    convert_bytes,
    formats,
    get_readable_time,
    seconds_to_min,
)
from LakshmanMusic.utils.inline.buttons import styled_button
from LakshmanMusic.utils.loading_bar import (
    LoadingProgressController,
    render_download_error,
    render_loading_bar,
)
from LakshmanMusic.utils.owner_links import get_safe_support_url

LOGGER = logging.getLogger(__name__)

_SAFE_UID_RE = re.compile(r"[^A-Za-z0-9_-]+")
_SAFE_EXT_RE = re.compile(r"^[a-z0-9]{2,5}$")

# Total wall-clock cap per attempt & stall watchdog (kills stuck transfers, never active large videos)
_DOWNLOAD_ATTEMPT_CAP_SEC = 300.0
_DOWNLOAD_STALL_TIMEOUT_SEC = 45.0


def sanitize_media_filename(uid: str | None, ext: str | None, default_ext: str) -> str:
    """Build a strictly safe basename (<uid>.<ext>) immune to spaces, slashes, or weird Telegram names."""
    clean_uid = _SAFE_UID_RE.sub("_", str(uid or "")).strip("_")[:64]
    if not clean_uid:
        clean_uid = f"tg_{int(time.time())}"
    raw_ext = str(ext or "").strip().lower().lstrip(".")
    clean_ext = raw_ext if _SAFE_EXT_RE.match(raw_ext) else default_ext
    return f"{clean_uid}.{clean_ext}"


def cleanup_download_artifacts(fname: str | None) -> None:
    """Remove partial destination files and Pyrogram `.temp` artifacts cleanly."""
    if not fname:
        return
    for candidate in (fname, f"{fname}.temp"):
        if os.path.exists(candidate):
            try:
                os.remove(candidate)
            except Exception:
                pass


def normalize_downloaded_file(saved: str | None, fname: str) -> bool:
    """
    Ensure the downloaded file exists at `fname` and is non-empty.
    If Pyrogram saved to an alternate path (e.g. appended/changed extension),
    atomically move it onto `fname`.
    """
    if isinstance(saved, str) and saved and os.path.isfile(saved) and os.path.getsize(saved) > 0:
        try:
            if os.path.realpath(saved) != os.path.realpath(fname):
                os.makedirs(os.path.dirname(fname) or "downloads", exist_ok=True)
                os.replace(saved, fname)
        except Exception as exc:
            LOGGER.warning("Could not move downloaded Telegram file %s -> %s: %s", saved, fname, exc)
            return False
    return os.path.isfile(fname) and os.path.getsize(fname) > 0


def classify_reply_media(reply_msg):
    """
    Classify a replied Telegram message into:
      ("audio", media_obj)  for audio, voice, or audio documents (.mp3/.m4a/.ogg/.flac/.wav/etc.)
      ("video", media_obj)  for video, video_note, or video documents (.mp4/.mkv/.mov/.webm/etc.)
      ("unsupported_doc", doc_obj) for non-media documents
      (None, None)          if no playable media is attached.
    """
    if not reply_msg:
        return None, None
    audio_obj = getattr(reply_msg, "audio", None) or getattr(reply_msg, "voice", None)
    if audio_obj:
        return "audio", audio_obj
    video_obj = getattr(reply_msg, "video", None) or getattr(reply_msg, "video_note", None)
    if video_obj:
        return "video", video_obj
    doc_obj = getattr(reply_msg, "document", None)
    if doc_obj:
        mime = str(getattr(doc_obj, "mime_type", "") or "").lower()
        fname = str(getattr(doc_obj, "file_name", "") or "")
        ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if mime.startswith("audio/") or ext in audio_formats:
            return "audio", doc_obj
        if mime.startswith("video/") or ext in formats:
            return "video", doc_obj
        return "unsupported_doc", doc_obj
    return None, None


async def _run_with_stall_watchdog(
    coro,
    get_last_progress_ts,
    *,
    stall_timeout: float = _DOWNLOAD_STALL_TIMEOUT_SEC,
    total_timeout: float = _DOWNLOAD_ATTEMPT_CAP_SEC,
):
    """
    Await a download coroutine while monitoring live byte progress.
    Large videos actively transferring bytes are allowed up to `total_timeout`,
    while genuinely stalled transfers (0 progress for `stall_timeout`) abort promptly.
    """
    dl_task = asyncio.create_task(coro)
    started = time.monotonic()
    try:
        while not dl_task.done():
            now = time.monotonic()
            if (now - started) >= total_timeout:
                dl_task.cancel()
                try:
                    await dl_task
                except (asyncio.CancelledError, Exception):
                    pass
                raise asyncio.TimeoutError("Telegram media download exceeded total timeout")
            if (now - get_last_progress_ts()) >= stall_timeout:
                dl_task.cancel()
                try:
                    await dl_task
                except (asyncio.CancelledError, Exception):
                    pass
                raise asyncio.TimeoutError("Telegram media download stalled with no progress")
            done, _ = await asyncio.wait({dl_task}, timeout=1.0)
            if done:
                break
        return await dl_task
    except asyncio.CancelledError:
        if not dl_task.done():
            dl_task.cancel()
            try:
                await dl_task
            except (asyncio.CancelledError, Exception):
                pass
        raise


class TeleAPI:
    def __init__(self):
        self.chars_limit = 4096
        self.sleep = 5

    async def send_split_text(self, message, string):
        n = self.chars_limit
        out = [(string[i : i + n]) for i in range(0, len(string), n)]
        j = 0
        for x in out:
            if j <= 2:
                j += 1
                await message.reply_text(x, disable_web_page_preview=True)
        return True

    async def get_link(self, message):
        # Prefer the replied media message's link (PlayWrapper deletes the /play command itself!)
        rep = getattr(message, "reply_to_message", None)
        link = getattr(rep, "link", None) or getattr(message, "link", None)
        if link and str(link).startswith(("http://", "https://")):
            return str(link)
        return get_safe_support_url(getattr(app, "username", ""))

    async def get_filename(self, file, audio: bool | str | None = None):
        try:
            title = getattr(file, "title", None)
            performer = getattr(file, "performer", None)
            if audio and title:
                return f"{performer} - {title}".strip(" -") if performer else str(title).strip()
            file_name = getattr(file, "file_name", None)
            if file_name:
                return str(file_name).strip()
        except Exception:
            pass
        return "ᴛᴇʟᴇɢʀᴀᴍ ᴀᴜᴅɪᴏ" if audio else "ᴛᴇʟᴇɢʀᴀᴍ ᴠɪᴅᴇᴏ"

    async def get_duration(self, filex, file_path=None):
        try:
            raw_dur = getattr(filex, "duration", None)
            if raw_dur is not None and int(raw_dur) > 0:
                return seconds_to_min(int(raw_dur))
        except Exception:
            pass
        if file_path and os.path.isfile(file_path):
            try:
                loop = asyncio.get_running_loop()
                dur = await asyncio.wait_for(
                    loop.run_in_executor(None, check_duration, file_path),
                    timeout=8.5,
                )
                if dur and dur != "Unknown":
                    return seconds_to_min(int(float(dur)))
            except Exception:
                pass
        return "Unknown"

    async def get_filepath(
        self,
        audio: bool | str | None = None,
        video: bool | str | None = None,
    ):
        downloads_dir = os.path.realpath("downloads")
        os.makedirs(downloads_dir, exist_ok=True)
        file_name = None
        if audio:
            uid = getattr(audio, "file_unique_id", None) or f"tg_a_{int(time.time())}"
            try:
                raw_name = getattr(audio, "file_name", None) or ""
                if isinstance(audio, Voice):
                    ext = "ogg"
                elif "." in raw_name:
                    ext = raw_name.rsplit(".", 1)[-1].lower()
                else:
                    mime = str(getattr(audio, "mime_type", "") or "").lower()
                    ext = "mp3" if "mpeg" in mime else ("m4a" if "mp4" in mime else "ogg")
            except Exception:
                ext = "ogg"
            safe_base = sanitize_media_filename(uid, ext, "mp3")
            file_name = os.path.join(downloads_dir, safe_base)
        elif video:
            uid = getattr(video, "file_unique_id", None) or f"tg_v_{int(time.time())}"
            try:
                raw_name = getattr(video, "file_name", None) or ""
                ext = raw_name.rsplit(".", 1)[-1].lower() if "." in raw_name else "mp4"
            except Exception:
                ext = "mp4"
            safe_base = sanitize_media_filename(uid, ext, "mp4")
            file_name = os.path.join(downloads_dir, safe_base)
        return file_name

    async def _refresh_reply_message(self, client, chat_id, reply_msg):
        """Re-fetch the replied message to obtain a fresh Telegram file_reference."""
        msg_id = getattr(reply_msg, "id", None)
        if not chat_id or not msg_id:
            return reply_msg
        try:
            fresh = await asyncio.wait_for(client.get_messages(chat_id, msg_id), timeout=10.0)
            if fresh and classify_reply_media(fresh)[0] in ("audio", "video"):
                return fresh
        except Exception as exc:
            LOGGER.debug("Could not refresh reply message %s in %s: %s", msg_id, chat_id, exc)
        return reply_msg

    async def _get_assistant_client(self, chat_id):
        if not chat_id:
            return None
        try:
            from LakshmanMusic.utils.database import get_assistant

            return await get_assistant(chat_id)
        except Exception:
            return None

    async def download(self, _, message, mystic, fname):
        if not fname:
            return False
        os.makedirs(os.path.dirname(fname) or "downloads", exist_ok=True)
        # Instant cache hit only if file exists and is non-empty (> 0 bytes)
        if os.path.isfile(fname) and os.path.getsize(fname) > 0:
            return True

        reply_msg = getattr(message, "reply_to_message", None)
        media_kind, media_obj = classify_reply_media(reply_msg)
        is_video = media_kind == "video"
        dl_mode = "download_video" if is_video else "download_audio"
        media_title = await self.get_filename(media_obj, audio=(not is_video)) if media_obj else ""
        chat_id = getattr(getattr(message, "chat", None), "id", None)

        download_ok = False
        start_time = time.monotonic()
        upl = InlineKeyboardMarkup(
            [
                [
                    styled_button(
                        text="ᴄᴀɴᴄᴇʟ",
                        style="danger",
                        callback_data="stop_downloading",
                    ),
                ]
            ]
        )
        controller = LoadingProgressController(
            mystic,
            min_interval=2.2,
            reply_markup=upl,
        )

        # Immediately show crisp 0% quoted download progress card with Cancel button
        controller.schedule_text(
            render_loading_bar(
                0,
                "Connecting to Telegram…",
                title=media_title,
                mode=dl_mode,
            ),
            percent=0,
            force=True,
        )

        async def down_load():
            nonlocal download_ok
            last_progress_ts = time.monotonic()
            last_bytes = 0

            async def progress(current, total):
                nonlocal last_progress_ts, last_bytes
                try:
                    now = time.monotonic()
                    if current > last_bytes:
                        last_bytes = current
                        last_progress_ts = now
                    if not total or current >= total:
                        return
                    elapsed = max(0.1, now - start_time)
                    speed_bps = max(1.0, current / elapsed)
                    eta_sec = max(0, int((total - current) / speed_bps))
                    eta_str = get_readable_time(eta_sec) or "0s"
                    pct = min(99, max(1, int((current * 100.0) / total)))
                    card = render_loading_bar(
                        pct,
                        "Downloading media…",
                        title=media_title,
                        mode=dl_mode,
                        size_done=convert_bytes(current),
                        size_total=convert_bytes(total),
                        speed=convert_bytes(speed_bps),
                        eta=eta_str,
                    )
                    controller.schedule_text(card, percent=pct)
                except Exception:
                    # NEVER let a progress formatting glitch abort Pyrogram download_media!
                    pass

            async def _attempt_download(client_obj, target_msg, label: str) -> bool:
                nonlocal last_progress_ts, last_bytes
                cleanup_download_artifacts(fname)
                last_progress_ts = time.monotonic()
                last_bytes = 0
                saved = await _run_with_stall_watchdog(
                    client_obj.download_media(
                        target_msg,
                        file_name=fname,
                        progress=progress,
                    ),
                    lambda: last_progress_ts,
                )
                if normalize_downloaded_file(saved, fname):
                    return True
                raise RuntimeError(
                    f"{label}: downloaded Telegram media file is empty or missing (saved={saved!r})"
                )

            last_exc: Exception | None = None
            try:
                if reply_msg is None:
                    raise RuntimeError("Replied Telegram message is missing")

                # Attempt 1: Direct download via bot client
                try:
                    download_ok = await _attempt_download(app, reply_msg, "bot-direct")
                except asyncio.CancelledError:
                    raise
                except Exception as exc1:
                    last_exc = exc1
                    LOGGER.warning(
                        "Telegram.download attempt 1 (bot-direct) failed for %s: %s: %s",
                        fname,
                        type(exc1).__name__,
                        exc1,
                    )
                    # Respect short FloodWait before retrying
                    wait_sec = getattr(exc1, "value", None)
                    if isinstance(wait_sec, (int, float)) and 0 < wait_sec <= 8:
                        await asyncio.sleep(float(wait_sec) + 0.5)

                # Attempt 2: Refresh message (fixes FileReferenceExpired / stale media sessions) & retry via bot
                if not download_ok:
                    controller.schedule_text(
                        render_loading_bar(
                            5,
                            "Refreshing media reference & retrying…",
                            title=media_title,
                            mode=dl_mode,
                        ),
                        force=True,
                    )
                    try:
                        fresh_msg = await self._refresh_reply_message(app, chat_id, reply_msg)
                        download_ok = await _attempt_download(app, fresh_msg, "bot-refreshed")
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc2:
                        last_exc = exc2
                        LOGGER.warning(
                            "Telegram.download attempt 2 (bot-refreshed) failed for %s: %s: %s",
                            fname,
                            type(exc2).__name__,
                            exc2,
                        )

                # Attempt 3: Assistant userbot fallback (faster & bypasses bot DC throttling / bot file limits)
                if not download_ok:
                    userbot = await self._get_assistant_client(chat_id)
                    if userbot is not None and userbot is not app:
                        controller.schedule_text(
                            render_loading_bar(
                                10,
                                "Switching to fast mirror…",
                                title=media_title,
                                mode=dl_mode,
                            ),
                            force=True,
                        )
                        try:
                            ub_msg = await self._refresh_reply_message(userbot, chat_id, reply_msg)
                            download_ok = await _attempt_download(userbot, ub_msg, "assistant-fallback")
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc3:
                            last_exc = exc3
                            LOGGER.warning(
                                "Telegram.download attempt 3 (assistant) failed for %s: %s: %s",
                                fname,
                                type(exc3).__name__,
                                exc3,
                            )

                if download_ok:
                    elapsed_s = get_readable_time(max(1, int(time.monotonic() - start_time))) or "1s"
                    await controller.finish_with_text(
                        render_loading_bar(
                            100,
                            "Joining voice chat…",
                            title=media_title,
                            mode="ready",
                            elapsed=elapsed_s,
                        ),
                        clear_markup=True,
                    )
                    return

                raise last_exc or RuntimeError("Downloaded Telegram media file is empty or missing")
            except asyncio.CancelledError:
                download_ok = False
                controller.close()
                cleanup_download_artifacts(fname)
                raise
            except Exception as exc:
                download_ok = False
                LOGGER.warning(
                    "Telegram.download failed permanently for %s: %s: %s",
                    fname,
                    type(exc).__name__,
                    exc,
                )
                cleanup_download_artifacts(fname)
                await controller.finish_with_text(
                    render_download_error(title=media_title),
                    clear_markup=True,
                )

        task = asyncio.create_task(down_load())
        config.lyrical[mystic.id] = task
        try:
            await task
        except asyncio.CancelledError:
            return False
        finally:
            verify = config.lyrical.pop(mystic.id, None)
        if not verify or not download_ok:
            return False
        return os.path.isfile(fname) and os.path.getsize(fname) > 0
