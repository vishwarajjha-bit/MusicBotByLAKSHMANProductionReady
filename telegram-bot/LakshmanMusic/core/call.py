#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.
import asyncio
import inspect
import os
import time
from datetime import datetime, timedelta

from ntgcalls import ConnectionNotFound, TelegramServerError
from pyrogram import Client
from pyrogram.types import InlineKeyboardMarkup
from LakshmanMusic.utils.inline.buttons import styled_button
from pytgcalls import PyTgCalls, exceptions, types
from pytgcalls.pytgcalls_session import PyTgCallsSession

import config
from LakshmanMusic import LOGGER, YouTube, app
from LakshmanMusic.misc import db
from LakshmanMusic.utils.database import (
    add_active_chat,
    add_active_video_chat,
    get_autoplay,
    get_autoend_timeout,
    get_lang,
    get_loop,
    get_repeat_mode,
    group_assistant,
    has_played_track,
    is_active_chat,
    is_active_video_chat,
    is_autoend,
    music_on,
    record_played_track,
    remove_active_chat,
    remove_active_video_chat,
    set_autoplay,
    set_loop,
)
from LakshmanMusic.utils.errors import capture_internal_err
from LakshmanMusic.utils.exceptions import AssistantErr
from LakshmanMusic.utils.formatters import check_duration, seconds_to_min, speed_converter
from LakshmanMusic.utils.inline.play import stream_markup
from LakshmanMusic.utils.owner_links import get_safe_support_url
from LakshmanMusic.utils.stream.autoclear import auto_clean
from LakshmanMusic.utils.thumbnails import get_thumb
from strings import get_string


async def delete_old_message(chat_id: int):
    try:
        old = db.get(chat_id, [{}])[0].get("mystic")
        if old:
            await old.delete()
    except:
        pass


autoend = {}
counter = {}
_STREAM_TRANSITION_GUARD: dict[int, float] = {}


def _mark_stream_transition(chat_id: int, duration_sec: float = 3.0) -> None:
    _STREAM_TRANSITION_GUARD[chat_id] = time.monotonic() + max(0.5, float(duration_sec))


def _is_stream_transition_active(chat_id: int) -> bool:
    until = _STREAM_TRANSITION_GUARD.get(chat_id, 0.0)
    return until > time.monotonic()


async def _send_stream_card(
    chat_id: int,
    photo: str | None,
    caption: str,
    reply_markup: InlineKeyboardMarkup | None = None,
):
    """Send a Now Playing photo card, falling back cleanly to a text message if photos are forbidden."""
    if photo:
        try:
            return await app.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
            )
        except Exception:
            pass
    try:
        return await app.send_message(
            chat_id=chat_id,
            text=caption,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        return None


async def _clear_(chat_id: int, *, preserve_transition_guard: bool = False):
    old_entries = list(db.get(chat_id) or [])
    db[chat_id] = []
    autoend.pop(chat_id, None)
    counter.pop(chat_id, None)
    if not preserve_transition_guard:
        _STREAM_TRANSITION_GUARD.pop(chat_id, None)
    try:
        from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

        clear_preloaded_autoplay(chat_id)
    except Exception:
        pass
    try:
        from LakshmanMusic.utils.download_manager import cleanup_chat_media_files

        cleanup_chat_media_files(old_entries)
    except Exception:
        pass
    try:
        await set_autoplay(chat_id, False)
    except Exception:
        pass
    try:
        from LakshmanMusic.utils.vc_features import (
            sleep_timer_manager,
            voteskip_tracker,
        )

        sleep_timer_manager.cancel(chat_id)
        voteskip_tracker.reset(chat_id)
    except Exception:
        pass
    try:
        from LakshmanMusic.plugins.misc.vc_joining_card import clear_vc_joining_card_state

        clear_vc_joining_card_state(chat_id)
    except Exception:
        pass
    await remove_active_video_chat(chat_id)
    await remove_active_chat(chat_id)
    try:
        from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

        await asyncio.wait_for(sync_chat_state(chat_id), timeout=4.0)
    except Exception:
        pass


_PYTGCALLS_KWARGS = (
    {"cache_duration": 0}
    if "cache_duration" in inspect.signature(PyTgCalls.__init__).parameters
    else {}
)

_CLIP_SAFE_CACHE: dict[tuple[str, float, int], str] = {}


def _invalidate_pytgcalls_chat_cache(assistant, chat_id: int) -> None:
    """Drop stale PyTgCalls peer/FullChat cache entries so a newly opened VC is detected immediately."""
    if assistant is None:
        return
    for attr in ("_cache_user_peer", "_cache_local_peer", "_full_chat_cache", "_cache"):
        cache_obj = getattr(assistant, attr, None)
        if cache_obj is None:
            continue
        drop_fn = getattr(cache_obj, "drop", None) or getattr(cache_obj, "pop", None)
        if callable(drop_fn):
            try:
                drop_fn(chat_id)
            except Exception:
                try:
                    drop_fn(chat_id, None)
                except Exception:
                    pass
        elif isinstance(cache_obj, dict):
            cache_obj.pop(chat_id, None)


async def _refresh_assistant_group_call(assistant, chat_id: int) -> bool:
    """Force-refresh the assistant userbot's Telegram FullChat/GroupCall state after a mid-download VC start."""
    _invalidate_pytgcalls_chat_cache(assistant, chat_id)
    raw_ub = None
    for attr in ("_app", "mtproto_client", "_mtproto_client", "client"):
        cand = getattr(assistant, attr, None)
        if cand is not None and (hasattr(cand, "invoke") or hasattr(cand, "get_chat")):
            raw_ub = cand
            break
    if raw_ub is None:
        return False
    try:
        from pyrogram import raw as _raw

        if hasattr(raw_ub, "resolve_peer") and hasattr(raw_ub, "invoke"):
            peer = await asyncio.wait_for(raw_ub.resolve_peer(int(chat_id)), timeout=2.5)
            if isinstance(peer, _raw.types.InputPeerChannel):
                full = await asyncio.wait_for(
                    raw_ub.invoke(
                        _raw.functions.channels.GetFullChannel(
                            channel=_raw.types.InputChannel(
                                channel_id=peer.channel_id,
                                access_hash=peer.access_hash,
                            )
                        )
                    ),
                    timeout=2.5,
                )
                return bool(getattr(getattr(full, "full_chat", None), "call", None))
            if isinstance(peer, _raw.types.InputPeerChat):
                full = await asyncio.wait_for(
                    raw_ub.invoke(_raw.functions.messages.GetFullChat(chat_id=peer.chat_id)),
                    timeout=2.5,
                )
                return bool(getattr(getattr(full, "full_chat", None), "call", None))
    except Exception:
        pass
    try:
        if hasattr(raw_ub, "get_chat"):
            await asyncio.wait_for(raw_ub.get_chat(int(chat_id)), timeout=2.5)
    except Exception:
        pass
    return False


_BG_CLIP_CLEAN_INFLIGHT: set[str] = set()


def _schedule_bg_clip_clean(raw_path: str) -> None:
    """Silently pre-clean a hot local file in the background for future replays (never blocks VC join)."""
    abs_p = os.path.abspath(raw_path)
    if abs_p in _BG_CLIP_CLEAN_INFLIGHT or len(_BG_CLIP_CLEAN_INFLIGHT) >= 4:
        return
    _BG_CLIP_CLEAN_INFLIGHT.add(abs_p)

    async def _worker():
        try:
            await prepare_clip_safe_audio(raw_path, video=False, allow_encode=True)
        except Exception:
            pass
        finally:
            _BG_CLIP_CLEAN_INFLIGHT.discard(abs_p)

    try:
        asyncio.create_task(_worker())
    except Exception:
        _BG_CLIP_CLEAN_INFLIGHT.discard(abs_p)


async def prepare_clip_safe_audio(
    source: str,
    *,
    video: bool = False,
    allow_encode: bool = True,
) -> str:
    """
    Fast clip-safe audio resolver:
    - When `allow_encode=False` (live VC join / stream swap): 0ms path! Returns any already
      cached clip-safe copy immediately, otherwise returns `source` immediately so VC join
      never stalls 4-9s waiting on FFmpeg re-encoding (while pre-cleaning in background).
    - When `allow_encode=True` (background autoplay_prefetch / cache warm): probes peaks and
      renders a cached 48kHz stereo clip-safe copy with -2.5dB headroom & soft limiter.
    """
    if video:
        return source
    raw_path = str(source or "").strip()
    if (
        not raw_path
        or raw_path.startswith(("http://", "https://", "vid_", "live_", "index_"))
        or not os.path.isfile(raw_path)
    ):
        return source
    # Never re-process already generated FX/speed/clean files
    norm_lower = raw_path.replace("\\", "/").lower()
    if "/playback/fx/" in norm_lower or "/.clean/" in norm_lower or "_clean.m4a" in norm_lower:
        return source

    try:
        st = os.stat(raw_path)
        if st.st_size < 4096 or st.st_size > 80 * 1024 * 1024:
            return source
        cache_key = (os.path.abspath(raw_path), st.st_mtime, st.st_size)
    except OSError:
        return source

    cached = _CLIP_SAFE_CACHE.get(cache_key)
    if cached and os.path.isfile(cached) and os.path.getsize(cached) > 2048:
        return cached

    clean_dir = os.path.join(os.path.dirname(os.path.abspath(raw_path)), ".clean")
    stem = os.path.splitext(os.path.basename(raw_path))[0]
    clean_out = os.path.join(clean_dir, f"{stem}_clean.m4a")
    if os.path.isfile(clean_out) and os.path.getsize(clean_out) > 2048:
        _CLIP_SAFE_CACHE[cache_key] = clean_out
        return clean_out

    if not allow_encode:
        # Never delay live VC join by 4-9 seconds; warm the clean cache asynchronously instead.
        _schedule_bg_clip_clean(raw_path)
        return raw_path

    from LakshmanMusic.utils.vc_features import (
        ANTI_CLIPPING_AUDIO_FILTER,
        needs_anti_clipping_headroom,
        parse_volumedetect_max_db,
    )

    # Probe a 25s window starting at 15s (loudest chorus region) — finishes in ~60-120ms
    probe_proc = None
    max_db = None
    try:
        probe_proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-ss",
            "15",
            "-t",
            "25",
            "-i",
            raw_path,
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, err_bytes = await asyncio.wait_for(probe_proc.communicate(), timeout=2.5)
        max_db = parse_volumedetect_max_db(err_bytes.decode("utf-8", errors="ignore") if err_bytes else "")
    except Exception:
        if probe_proc and probe_proc.returncode is None:
            try:
                probe_proc.kill()
                await probe_proc.wait()
            except Exception:
                pass
        return source

    if max_db is None:
        # Short track (< 15s) -> probe from 0s
        try:
            probe_proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-nostats",
                "-t",
                "15",
                "-i",
                raw_path,
                "-vn",
                "-af",
                "volumedetect",
                "-f",
                "null",
                "-",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, err_bytes = await asyncio.wait_for(probe_proc.communicate(), timeout=2.5)
            max_db = parse_volumedetect_max_db(
                err_bytes.decode("utf-8", errors="ignore") if err_bytes else ""
            )
        except Exception:
            if probe_proc and probe_proc.returncode is None:
                try:
                    probe_proc.kill()
                    await probe_proc.wait()
                except Exception:
                    pass
            return source

    if not needs_anti_clipping_headroom(max_db):
        _CLIP_SAFE_CACHE[cache_key] = raw_path
        if len(_CLIP_SAFE_CACHE) > 400:
            _CLIP_SAFE_CACHE.clear()
        return raw_path

    clean_dir = os.path.join(os.path.dirname(os.path.abspath(raw_path)), ".clean")
    os.makedirs(clean_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(raw_path))[0]
    clean_out = os.path.join(clean_dir, f"{stem}_clean.m4a")
    tmp_out = f"{clean_out}.part.{os.getpid()}"

    if os.path.isfile(clean_out) and os.path.getsize(clean_out) > 2048:
        _CLIP_SAFE_CACHE[cache_key] = clean_out
        return clean_out

    enc_proc = None
    try:
        enc_proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            raw_path,
            "-vn",
            "-af",
            ANTI_CLIPPING_AUDIO_FILTER,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            tmp_out,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(enc_proc.communicate(), timeout=9.0)
        if enc_proc.returncode == 0 and os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 2048:
            os.replace(tmp_out, clean_out)
            _CLIP_SAFE_CACHE[cache_key] = clean_out
            if len(_CLIP_SAFE_CACHE) > 400:
                _CLIP_SAFE_CACHE.clear()
            try:
                clean_entries = [
                    os.path.join(clean_dir, name)
                    for name in os.listdir(clean_dir)
                    if name.endswith("_clean.m4a")
                ]
                if len(clean_entries) > 80:
                    clean_entries.sort(key=lambda p: os.path.getmtime(p))
                    for old_p in clean_entries[:-60]:
                        try:
                            os.remove(old_p)
                        except Exception:
                            pass
            except Exception:
                pass
            return clean_out
    except Exception:
        if enc_proc and enc_proc.returncode is None:
            try:
                enc_proc.kill()
                await enc_proc.wait()
            except Exception:
                pass
    finally:
        if os.path.exists(tmp_out):
            try:
                os.remove(tmp_out)
            except Exception:
                pass
    return source


_NOT_IN_CALL_ERRORS = tuple(
    err
    for err in (
        ConnectionNotFound,
        getattr(exceptions, "NotInCallError", None),
        getattr(exceptions, "NoActiveGroupCall", None),
    )
    if isinstance(err, type) and issubclass(err, BaseException)
)


class Call(PyTgCalls):
    def __init__(self):
        PyTgCallsSession.notice_displayed = True

        self.userbot1 = Client(
            name="LakshmanMusic1",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING1),
        )
        self.one = PyTgCalls(self.userbot1, **_PYTGCALLS_KWARGS)

        self.userbot2 = Client(
            name="LakshmanMusic2",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING2),
        )
        self.two = PyTgCalls(self.userbot2, **_PYTGCALLS_KWARGS)

        self.userbot3 = Client(
            name="LakshmanMusic3",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING3),
        )
        self.three = PyTgCalls(self.userbot3, **_PYTGCALLS_KWARGS)

        self.userbot4 = Client(
            name="LakshmanMusic4",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING4),
        )
        self.four = PyTgCalls(self.userbot4, **_PYTGCALLS_KWARGS)

        self.userbot5 = Client(
            name="LakshmanMusic5",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING5),
        )
        self.five = PyTgCalls(self.userbot5, **_PYTGCALLS_KWARGS)

    def _build_stream(
        self,
        source: str,
        video: bool,
        ffmpeg: str | None = None,
        video_quality_override: str | None = None,
    ) -> types.MediaStream:
        audio_q = getattr(
            types.AudioQuality,
            "STUDIO",
            getattr(types.AudioQuality, "HIGH", types.AudioQuality.MEDIUM),
        )
        # Default to crisp HD_720p (smooth real-time encode on 1-2 vCPU AWS servers instead of
        # overloading CPU by upscaling every video to 1080p30 raw YUV). Opt into 1080p via env.
        req_vq = (video_quality_override or os.getenv("VIDEO_STREAM_QUALITY") or "720p").strip().lower()
        if req_vq in ("480", "480p", "sd"):
            video_q = getattr(types.VideoQuality, "SD_480p", getattr(types.VideoQuality, "SD_360p", None))
        elif req_vq in ("1080", "1080p", "fhd"):
            video_q = getattr(
                types.VideoQuality,
                "FHD_1080p",
                getattr(types.VideoQuality, "HD_720p", types.VideoQuality.SD_480p),
            )
        else:
            video_q = getattr(
                types.VideoQuality,
                "HD_720p",
                getattr(types.VideoQuality, "HD_720P", types.VideoQuality.SD_480p),
            )
        if video_q is None:
            video_q = types.VideoQuality.SD_480p
        if not source:
            raise AssistantErr("Invalid or empty media source.")
        from LakshmanMusic.utils.vc_features import build_http_reconnect_ffmpeg_params

        safe_ffmpeg = build_http_reconnect_ffmpeg_params(source, ffmpeg)
        return types.MediaStream(
            media_path=source,
            audio_parameters=audio_q,
            video_parameters=video_q,
            audio_flags=types.MediaStream.Flags.REQUIRED,
            video_flags=(
                types.MediaStream.Flags.AUTO_DETECT
                if video
                else types.MediaStream.Flags.IGNORE
            ),
            ffmpeg_parameters=safe_ffmpeg,
        )

    async def _play_on_assistant(
        self,
        client: PyTgCalls,
        chat_id: int,
        stream: types.MediaStream,
    ):
        try:
            await client.play(
                chat_id=chat_id,
                stream=stream,
                config=types.GroupCallConfig(auto_start=False),
            )
        except exceptions.NoActiveGroupCall:
            raise
        except exceptions.NoAudioSourceFound:
            raise
        except (ConnectionNotFound, TelegramServerError):
            raise
        except Exception:
            raise

    @capture_internal_err
    async def pause_stream(self, chat_id: int):
        assistant = await group_assistant(self, chat_id)
        try:
            await assistant.pause(chat_id)
            return True
        except _NOT_IN_CALL_ERRORS as exc:
            LOGGER(__name__).debug(
                "Ignored pause_stream for %s (assistant not in call): %s",
                chat_id,
                exc,
            )
            if not _is_stream_transition_active(chat_id):
                try:
                    await _clear_(chat_id)
                except Exception:
                    pass
            return False

    @capture_internal_err
    async def resume_stream(self, chat_id: int):
        assistant = await group_assistant(self, chat_id)
        try:
            await assistant.resume(chat_id)
            return True
        except _NOT_IN_CALL_ERRORS as exc:
            LOGGER(__name__).debug(
                "Ignored resume_stream for %s (assistant not in call): %s",
                chat_id,
                exc,
            )
            if not _is_stream_transition_active(chat_id):
                try:
                    await _clear_(chat_id)
                except Exception:
                    pass
            return False

    async def _safe_leave_call(self, client, chat_id: int) -> bool:
        if client is None:
            return False
        try:
            await client.leave_call(chat_id, close=False)
            return True
        except TypeError:
            try:
                await client.leave_call(chat_id)
                return True
            except Exception:
                return False
        except Exception:
            return False

    @capture_internal_err
    async def stop_stream(self, chat_id: int):
        try:
            from LakshmanMusic.utils.download_manager import cancel_chat_downloads

            cancel_chat_downloads(chat_id, reason="stop_stream")
        except Exception:
            pass
        await delete_old_message(chat_id)
        try:
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

            clear_preloaded_autoplay(chat_id)
        except Exception:
            pass
        _mark_stream_transition(chat_id, 2.5)
        left_ok = False
        try:
            assistant = await group_assistant(self, chat_id)
            left_ok = await self._safe_leave_call(assistant, chat_id)
        except Exception:
            left_ok = False
        if not left_ok:
            for string, client in (
                (config.STRING1, self.one),
                (config.STRING2, self.two),
                (config.STRING3, self.three),
                (config.STRING4, self.four),
                (config.STRING5, self.five),
            ):
                if not string:
                    continue
                if await self._safe_leave_call(client, chat_id):
                    break
        try:
            await _clear_(chat_id, preserve_transition_guard=True)
        except Exception:
            pass
        _mark_stream_transition(chat_id, 3.0)

    @capture_internal_err
    async def stop_stream_force(self, chat_id: int):
        try:
            from LakshmanMusic.utils.download_manager import cancel_chat_downloads

            cancel_chat_downloads(chat_id, reason="stop_stream_force")
        except Exception:
            pass
        await delete_old_message(chat_id)
        try:
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

            clear_preloaded_autoplay(chat_id)
        except Exception:
            pass
        _mark_stream_transition(chat_id, 3.0)
        for string, client in [
            (config.STRING1, self.one),
            (config.STRING2, self.two),
            (config.STRING3, self.three),
            (config.STRING4, self.four),
            (config.STRING5, self.five),
        ]:
            if not string:
                continue
            await self._safe_leave_call(client, chat_id)
        try:
            await _clear_(chat_id, preserve_transition_guard=True)
        except Exception:
            pass
        _mark_stream_transition(chat_id, 3.0)

    @capture_internal_err
    async def speedup_stream(self, chat_id: int, file_path, speed, playing):
        from LakshmanMusic.utils.speed_utils import (
            build_speed_output_path,
            format_speed_label,
            is_normal_speed,
            normalize_speed_value,
        )

        assistant = await group_assistant(self, chat_id)
        t_start = asyncio.get_running_loop().time()
        head = playing[0]
        target_vidid = str(head.get("vidid") or "").strip()
        target_orig_file = str(head.get("file") or "").strip()
        current_speed = normalize_speed_value(head.get("speed") or 1.0)
        target_speed = normalize_speed_value(speed)
        speed_label = format_speed_label(target_speed)
        video_mode = str(head.get("streamtype") or "audio") == "video"

        # Always encode from the original 1.0x source, never re-encode an already speed-shifted file
        source_path = str(file_path or "").strip()
        prev_speed_path = str(head.get("speed_path") or "").strip()
        if prev_speed_path and source_path == prev_speed_path:
            if target_orig_file and (
                target_orig_file.startswith(("http://", "https://"))
                or os.path.isfile(target_orig_file)
            ):
                source_path = target_orig_file
            elif str(head.get("stream_url") or "").startswith(("http://", "https://")):
                source_path = str(head["stream_url"]).strip()

        if not is_normal_speed(target_speed):
            chatdir = os.path.join(os.getcwd(), "playback", speed_label)
            os.makedirs(chatdir, exist_ok=True)
            out = build_speed_output_path(
                chatdir,
                source_path,
                vidid=target_vidid,
                video_mode=video_mode,
            )
            if not (os.path.isfile(out) and os.path.getsize(out) > 1024):
                vs = round(1.0 / target_speed, 6)
                if video_mode:
                    ffmpeg_cmd = (
                        f'ffmpeg -y -i "{source_path}" -filter:v "setpts={vs}*PTS" '
                        f'-filter:a "atempo={speed_label},aresample=48000,volume=-1.5dB,alimiter=limit=0.90:attack=5:release=50:level=disabled" '
                        f'-ar 48000 -ac 2 -preset ultrafast "{out}"'
                    )
                else:
                    ffmpeg_cmd = (
                        f'ffmpeg -y -i "{source_path}" -vn '
                        f'-filter:a "atempo={speed_label},aresample=48000,volume=-1.5dB,alimiter=limit=0.90:attack=5:release=50:level=disabled" '
                        f'-ar 48000 -ac 2 "{out}"'
                    )
                proc = await asyncio.create_subprocess_shell(
                    cmd=ffmpeg_cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await proc.communicate()
                if not (os.path.isfile(out) and os.path.getsize(out) > 1024):
                    raise AssistantErr("Failed to adjust playback speed for this track.")
        else:
            out = source_path

        orig_seconds = int(head.get("old_second") or head.get("seconds") or 0)
        if is_normal_speed(target_speed) and orig_seconds > 0:
            dur = orig_seconds
        else:
            try:
                probed_dur = await asyncio.get_running_loop().run_in_executor(
                    None, check_duration, out
                )
            except Exception:
                probed_dur = None
            if isinstance(probed_dur, (int, float)) and probed_dur > 0:
                dur = int(probed_dur)
            elif orig_seconds > 0:
                dur = max(1, int(round(orig_seconds / target_speed)))
            else:
                dur = int(head.get("seconds") or 0)

        # Account for elapsed real time during ffmpeg encoding so stream resumes on beat
        elapsed_wait = asyncio.get_running_loop().time() - t_start
        effective_played = float(head.get("played") or 0) + elapsed_wait
        played, con_seconds = speed_converter(
            effective_played, target_speed, current_speed=current_speed
        )
        if dur > 2 and con_seconds >= dur:
            con_seconds = max(0, dur - 2)
            played = seconds_to_min(con_seconds)
        duration = seconds_to_min(dur)
        xx = f"-ss {played}" if con_seconds > 0 else None
        stream = self._build_stream(out, video=video_mode, ffmpeg=xx)

        def _is_same_active_track() -> bool:
            active = db.get(chat_id)
            if not active:
                return False
            cur = active[0]
            if target_vidid and str(cur.get("vidid") or "").strip() == target_vidid:
                return True
            return str(cur.get("file") or "").strip() == target_orig_file

        if _is_same_active_track():
            _mark_stream_transition(chat_id, 3.0)
            await self._play_on_assistant(assistant, chat_id, stream)
        else:
            raise AssistantErr("Active track changed while adjusting speed.")

        if _is_same_active_track():
            cur = db[chat_id][0]
            if not cur.get("old_dur"):
                cur["old_dur"] = cur["dur"]
                cur["old_second"] = cur["seconds"]
            cur["played"] = con_seconds
            if is_normal_speed(target_speed):
                cur["dur"] = cur.get("old_dur") or duration
                cur["seconds"] = int(cur.get("old_second") or dur)
                cur["speed_path"] = None
                cur["speed"] = 1.0
            else:
                cur["dur"] = duration
                cur["seconds"] = dur
                cur["speed_path"] = out
                cur["speed"] = target_speed

    @capture_internal_err
    async def apply_audio_fx(self, chat_id: int, file_path: str, fx_mode: str, playing):
        from LakshmanMusic.utils.vc_features import (
            build_fx_ffmpeg_filter,
            build_fx_output_path,
            get_fx_speed_factor,
            normalize_fx_mode,
        )

        target_fx = normalize_fx_mode(fx_mode)
        if not target_fx:
            raise AssistantErr("Unsupported audio effect mode.")

        assistant = await group_assistant(self, chat_id)
        t_start = asyncio.get_running_loop().time()
        head = playing[0]
        target_vidid = str(head.get("vidid") or "").strip()
        target_orig_file = str(head.get("file") or "").strip()
        video_mode = str(head.get("streamtype") or "audio") == "video"

        prev_fx = str(head.get("fx_mode") or "normal")
        prev_speed = float(head.get("speed") or get_fx_speed_factor(prev_fx) or 1.0)
        target_speed = get_fx_speed_factor(target_fx)

        # Always process from the original clean source (never chain-encode an FX/speed file)
        source_path = str(file_path or "").strip()
        prev_derived = {
            str(head.get("speed_path") or "").strip(),
            str(head.get("fx_path") or "").strip(),
        }
        if source_path in prev_derived:
            if target_orig_file and (
                target_orig_file.startswith(("http://", "https://"))
                or os.path.isfile(target_orig_file)
            ):
                source_path = target_orig_file
            elif str(head.get("stream_url") or "").startswith(("http://", "https://")):
                source_path = str(head["stream_url"]).strip()

        ffmpeg_filter = build_fx_ffmpeg_filter(target_fx)
        if ffmpeg_filter:
            chatdir = os.path.join(os.getcwd(), "playback", "fx", target_fx)
            os.makedirs(chatdir, exist_ok=True)
            out = build_fx_output_path(
                chatdir,
                source_path,
                target_fx,
                vidid=target_vidid,
                video_mode=video_mode,
            )
            if not (os.path.isfile(out) and os.path.getsize(out) > 1024):
                if video_mode and abs(target_speed - 1.0) > 0.01:
                    vs = round(1.0 / target_speed, 6)
                    ffmpeg_cmd = (
                        f'ffmpeg -y -i "{source_path}" -filter:v "setpts={vs}*PTS" '
                        f'-filter:a "{ffmpeg_filter}" -ar 48000 -ac 2 -preset ultrafast "{out}"'
                    )
                elif video_mode:
                    ffmpeg_cmd = (
                        f'ffmpeg -y -i "{source_path}" -c:v copy '
                        f'-filter:a "{ffmpeg_filter}" -ar 48000 -ac 2 "{out}"'
                    )
                else:
                    ffmpeg_cmd = (
                        f'ffmpeg -y -i "{source_path}" -vn -filter:a "{ffmpeg_filter}" '
                        f'-ar 48000 -ac 2 -c:a aac -b:a 192k "{out}"'
                    )
                proc = await asyncio.create_subprocess_shell(
                    cmd=ffmpeg_cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await proc.communicate()
                if not (os.path.isfile(out) and os.path.getsize(out) > 1024):
                    raise AssistantErr("Failed to apply audio effect to this track.")
        else:
            out = source_path

        orig_seconds = int(head.get("old_second") or head.get("seconds") or 0)
        if target_fx == "normal" and orig_seconds > 0:
            dur = orig_seconds
        else:
            try:
                probed_dur = await asyncio.get_running_loop().run_in_executor(
                    None, check_duration, out
                )
            except Exception:
                probed_dur = None
            if isinstance(probed_dur, (int, float)) and probed_dur > 0:
                dur = int(probed_dur)
            elif orig_seconds > 0:
                dur = max(1, int(round(orig_seconds / target_speed)))
            else:
                dur = int(head.get("seconds") or 0)

        elapsed_wait = asyncio.get_running_loop().time() - t_start
        effective_played = float(head.get("played") or 0) + elapsed_wait
        played, con_seconds = speed_converter(
            effective_played, target_speed, current_speed=prev_speed
        )
        if dur > 2 and con_seconds >= dur:
            con_seconds = max(0, dur - 2)
            played = seconds_to_min(con_seconds)
        duration = seconds_to_min(dur)
        xx = f"-ss {played}" if con_seconds > 0 else None
        stream = self._build_stream(out, video=video_mode, ffmpeg=xx)

        def _is_same_active_track() -> bool:
            active = db.get(chat_id)
            if not active:
                return False
            cur = active[0]
            if target_vidid and str(cur.get("vidid") or "").strip() == target_vidid:
                return True
            return str(cur.get("file") or "").strip() == target_orig_file

        if _is_same_active_track():
            _mark_stream_transition(chat_id, 3.0)
            await self._play_on_assistant(assistant, chat_id, stream)
        else:
            raise AssistantErr("Active track changed while applying audio effect.")

        if _is_same_active_track():
            cur = db[chat_id][0]
            if not cur.get("old_dur"):
                cur["old_dur"] = cur["dur"]
                cur["old_second"] = cur["seconds"]
            cur["played"] = con_seconds
            cur["fx_mode"] = target_fx
            if target_fx == "normal":
                cur["dur"] = cur.get("old_dur") or duration
                cur["seconds"] = int(cur.get("old_second") or dur)
                cur["fx_path"] = None
                cur["speed_path"] = None
                cur["speed"] = 1.0
            else:
                cur["dur"] = duration
                cur["seconds"] = dur
                cur["fx_path"] = out
                cur["speed"] = target_speed

    async def force_stop_stream(self, chat_id: int):
        await delete_old_message(chat_id)
        try:
            from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

            clear_preloaded_autoplay(chat_id)
        except Exception:
            pass
        try:
            check = db.get(chat_id)
            if check:
                check.pop(0)
        except Exception:
            pass
        await remove_active_video_chat(chat_id)
        if not db.get(chat_id):
            assistant = await group_assistant(self, chat_id)
            await remove_active_chat(chat_id)
            try:
                await assistant.leave_call(chat_id, close=False)
            except Exception:
                pass

    async def _ensure_playable_link(
        self,
        chat_id: int,
        link: str,
        video: bool = False,
    ) -> str:
        """Ensure link is a live HTTP URL or existing file on disk; transparently re-fetch if missing."""
        raw = str(link or "").strip()
        if raw.startswith(("http://", "https://")):
            return raw
        if raw and not raw.startswith(("vid_", "live_", "index_")) and os.path.isfile(raw):
            if video:
                try:
                    from LakshmanMusic.platforms.race_downloader import (
                        _probe_media_info,
                        is_validated_local_media,
                        mark_validated_local_media,
                    )

                    if is_validated_local_media(raw, "video"):
                        return raw
                    info = await _probe_media_info(raw)
                    if info and (not info.get("has_video", False) or not info.get("has_audio", False)):
                        LOGGER(__name__).warning(
                            "Removing invalid local video file %s (has_video=%s, has_audio=%s); re-downloading fresh",
                            raw,
                            info.get("has_video"),
                            info.get("has_audio"),
                        )
                        try:
                            os.remove(raw)
                        except Exception:
                            pass
                    else:
                        if info and info.get("has_video") and info.get("has_audio"):
                            mark_validated_local_media(raw, "video")
                        return raw
                except Exception:
                    return raw
            else:
                return raw

        # First derive vidid directly from raw link/filename so we never pick a different queued track
        vidid = ""
        if raw.startswith("vid_"):
            vidid = raw[4:].strip()
        elif raw and not raw.startswith(("live_", "index_")):
            base = os.path.splitext(os.path.basename(raw))[0]
            if len(base) == 11 and all(c.isalnum() or c in "_-" for c in base):
                vidid = base

        head = (db.get(chat_id) or [None])[0]
        if isinstance(head, dict):
            head_matches = (
                not raw
                or str(head.get("file") or "").strip() == raw
                or (vidid and str(head.get("vidid") or "").strip() == vidid)
            )
            if head_matches:
                cached_url = str(head.get("stream_url") or "").strip()
                if cached_url.startswith(("http://", "https://")):
                    return cached_url
                head_file = str(head.get("file") or "").strip()
                if head_file and os.path.isfile(head_file):
                    return head_file
                if not vidid:
                    vidid = str(head.get("vidid") or "").strip()

        if vidid and vidid not in ("telegram", "soundcloud", "index_url"):
            try:
                exp_dur = 0
                exp_title = ""
                if isinstance(head, dict) and str(head.get("vidid") or "").strip() == vidid:
                    exp_title = str(head.get("title") or "").strip()
                    sec_val = int(head.get("seconds") or 0)
                    if sec_val > 0:
                        exp_dur = sec_val + 3
                    else:
                        from LakshmanMusic.utils.formatters import time_to_seconds as _tts

                        exp_dur = int(_tts(head.get("dur")) or 0)
                fp, direct = await YouTube.download(
                    vidid,
                    None,
                    videoid=True,
                    video=video,
                    expected_duration_sec=exp_dur,
                    expected_title=exp_title,
                )
                if fp:
                    if isinstance(head, dict) and str(head.get("vidid") or "").strip() == vidid:
                        if direct:
                            head["file"] = fp
                        else:
                            head["stream_url"] = fp
                    return fp
            except Exception:
                pass

        language = await get_lang(chat_id)
        _ = get_string(language)
        raise AssistantErr(_["play_14"])

    @capture_internal_err
    async def skip_stream(
        self,
        chat_id: int,
        link: str,
        video: bool | str | None = None,
        image: bool | str | None = None,
    ):
        try:
            from LakshmanMusic.utils.vc_features import voteskip_tracker

            voteskip_tracker.reset(chat_id)
        except Exception:
            pass
        assistant = await group_assistant(self, chat_id)
        playable = await self._ensure_playable_link(chat_id, link, video=bool(video))
        playable = await prepare_clip_safe_audio(playable, video=bool(video), allow_encode=False)
        stream = self._build_stream(playable, video=bool(video))
        _mark_stream_transition(chat_id, 6.0)
        # Switching an active audio-only VC directly to video can cause ntgcalls/Telegram
        # to drop the WebRTC session; cleanly leave & rejoin under the transition guard.
        if bool(video) and not await is_active_video_chat(chat_id):
            try:
                await assistant.leave_call(chat_id, close=False)
            except Exception:
                pass
            await asyncio.sleep(0.35)
            _mark_stream_transition(chat_id, 6.0)
        try:
            await self._play_on_assistant(assistant, chat_id, stream)
        except FileNotFoundError:
            # File vanished between check and ffmpeg probe — re-fetch once cleanly
            playable = await self._ensure_playable_link(chat_id, "", video=bool(video))
            stream = self._build_stream(playable, video=bool(video))
            _mark_stream_transition(chat_id, 6.0)
            await self._play_on_assistant(assistant, chat_id, stream)
        except exceptions.NoActiveGroupCall:
            language = await get_lang(chat_id)
            _ = get_string(language)
            raise AssistantErr(_["call_8"])
        except (
            ConnectionNotFound,
            TelegramServerError,
            TimeoutError,
            asyncio.TimeoutError,
            Exception,
        ):
            # Recover cleanly from audio<->video renegotiation or stale call state
            _mark_stream_transition(chat_id, 6.0)
            try:
                await assistant.leave_call(chat_id, close=False)
            except Exception:
                pass
            await asyncio.sleep(0.45)
            _mark_stream_transition(chat_id, 6.0)
            try:
                await self._play_on_assistant(assistant, chat_id, stream)
            except exceptions.NoActiveGroupCall:
                language = await get_lang(chat_id)
                _ = get_string(language)
                raise AssistantErr(_["call_8"])
            except Exception:
                language = await get_lang(chat_id)
                _ = get_string(language)
                raise AssistantErr(_["call_10"])

        # Verify assistant actually remained joined after an in-place swap (e.g. audio -> video /vplayforce)
        active_calls = getattr(assistant, "calls", None)
        if isinstance(active_calls, dict) and chat_id not in active_calls:
            _mark_stream_transition(chat_id, 6.0)
            await asyncio.sleep(0.35)
            try:
                await self._play_on_assistant(assistant, chat_id, stream)
            except exceptions.NoActiveGroupCall:
                language = await get_lang(chat_id)
                _ = get_string(language)
                raise AssistantErr(_["call_8"])
            except Exception:
                language = await get_lang(chat_id)
                _ = get_string(language)
                raise AssistantErr(_["call_10"])

    @capture_internal_err
    async def seek_stream(self, chat_id, file_path, to_seek, duration, mode):
        assistant = await group_assistant(self, chat_id)
        safe_seek = str(to_seek or "00:00").strip()
        if safe_seek in ("-", "", "0:00"):
            safe_seek = "00:00"
        ffmpeg = f"-ss {safe_seek}" if safe_seek != "00:00" else None
        video_mode = mode == "video"
        playable = await self._ensure_playable_link(chat_id, file_path, video=video_mode)
        stream = self._build_stream(
            playable,
            video=video_mode,
            ffmpeg=ffmpeg,
        )
        _mark_stream_transition(chat_id, 3.0)
        await self._play_on_assistant(assistant, chat_id, stream)

    @capture_internal_err
    async def stream_call(self, link):
        try:
            assistant = await group_assistant(self, config.LOGGER_ID)
            stream = self._build_stream(link, video=True)
            await self._play_on_assistant(assistant, config.LOGGER_ID, stream)
            await asyncio.sleep(0.2)
            try:
                await assistant.leave_call(config.LOGGER_ID, close=False)
            except Exception:
                pass
        except (TimeoutError, asyncio.TimeoutError):
            pass
        except Exception:
            pass

    async def prewarm_vc_join(self, chat_id: int) -> None:
        """Warm assistant assignment, peer, and active group-call info in parallel during download."""
        try:
            assistant = await group_assistant(self, chat_id)
            await _refresh_assistant_group_call(assistant, chat_id)
        except Exception:
            pass

    @capture_internal_err
    async def join_call(
        self,
        chat_id: int,
        original_chat_id: int,
        link,
        video: bool | str | None = None,
        image: bool | str | None = None,
        seek_to: str | None = None,
    ):
        assistant, language, active_now = await asyncio.gather(
            group_assistant(self, chat_id),
            get_lang(chat_id),
            is_active_chat(chat_id),
        )
        _ = get_string(language)
        if not active_now:
            try:
                from LakshmanMusic.utils.autoplay_prefetch import clear_preloaded_autoplay

                clear_preloaded_autoplay(chat_id)
            except Exception:
                pass
            # Skip redundant Telegram get_chat_member RPC if play.py already verified assistant
            # membership seconds ago; NoActiveGroupCall handler still re-checks if freshly banned.
            member_cache_warm = False
            try:
                from LakshmanMusic.utils.decorators.play import _ASSISTANT_MEMBER_CACHE

                member_cache_warm = _ASSISTANT_MEMBER_CACHE.get(chat_id, 0.0) > time.monotonic()
            except Exception:
                member_cache_warm = False

            if not member_cache_warm:
                ban_status = "ok"
                ub_client = None
                try:
                    from LakshmanMusic.utils.assistant_unban import (
                        inspect_and_auto_unban_for_join,
                    )
                    from LakshmanMusic.utils.database import get_assistant

                    ub_client = await get_assistant(chat_id)
                    ban_status = await inspect_and_auto_unban_for_join(app, ub_client, chat_id)
                except Exception:
                    ban_status = "ok"
                if ban_status == "banned_no_rights" and ub_client is not None:
                    try:
                        from LakshmanMusic.utils.decorators.play import _ASSISTANT_MEMBER_CACHE

                        _ASSISTANT_MEMBER_CACHE.pop(chat_id, None)
                    except Exception:
                        pass
                    raise AssistantErr(
                        _["call_2"].format(
                            app.mention,
                            ub_client.id,
                            ub_client.name,
                            ub_client.username,
                        )
                    )
            await set_autoplay(chat_id, False)
        playable = await self._ensure_playable_link(chat_id, link, video=bool(video))
        playable = await prepare_clip_safe_audio(playable, video=bool(video), allow_encode=False)
        safe_seek = str(seek_to or "").strip()
        seek_ffmpeg = (
            f"-ss {safe_seek}"
            if safe_seek and safe_seek not in ("-", "0:00", "00:00", "00:00:00")
            else None
        )
        from LakshmanMusic.utils.mplay_guard import (
            format_mplay_disabled_notice,
            is_mplay_enabled_for_stream,
        )

        mplay_ok, mplay_status = await is_mplay_enabled_for_stream(chat_id, original_chat_id)
        if not mplay_ok:
            await _clear_(chat_id)
            raise AssistantErr(format_mplay_disabled_notice(mplay_status))

        stream = self._build_stream(playable, video=bool(video), ffmpeg=seek_ffmpeg)
        # If starting a fresh session (e.g. right after /end) while assistant still holds a stale
        # WebRTC/group-call entry, cleanly drop it first so video/audio negotiates fresh.
        if not active_now:
            stale_in_call = False
            for attr in ("calls", "active_calls"):
                calls_obj = getattr(assistant, attr, None)
                if callable(calls_obj):
                    continue
                if isinstance(calls_obj, dict) and chat_id in calls_obj:
                    stale_in_call = True
                    break
                if isinstance(calls_obj, (list, tuple, set)):
                    for c_item in calls_obj:
                        if c_item == chat_id or getattr(c_item, "chat_id", None) == chat_id:
                            stale_in_call = True
                            break
                    if stale_in_call:
                        break
            if stale_in_call:
                _mark_stream_transition(chat_id, 5.0)
                await self._safe_leave_call(assistant, chat_id)
                await asyncio.sleep(0.25)
        _invalidate_pytgcalls_chat_cache(assistant, chat_id)
        _mark_stream_transition(chat_id, 5.0)
        try:
            await self._play_on_assistant(assistant, chat_id, stream)
        except exceptions.NoActiveGroupCall:
            # 1. Check whether the assistant is actually banned without unban rights
            try:
                from LakshmanMusic.utils.assistant_unban import (
                    inspect_and_auto_unban_for_join,
                )
                from LakshmanMusic.utils.database import get_assistant

                ub_chk = await get_assistant(chat_id)
                if await inspect_and_auto_unban_for_join(app, ub_chk, chat_id) == "banned_no_rights":
                    raise AssistantErr(
                        _["call_2"].format(
                            app.mention, ub_chk.id, ub_chk.name, ub_chk.username
                        )
                    )
            except AssistantErr:
                raise
            except Exception:
                pass

            # 2. Recover cleanly when VC was started mid-download: Telegram DC / PyTgCalls
            #    can lag ~0.5-2s behind a newly opened VC before GetFullChannel exposes `call`.
            joined_after_refresh = False
            for retry_delay in (0.75, 1.35):
                await asyncio.sleep(retry_delay)
                await _refresh_assistant_group_call(assistant, chat_id)
                _mark_stream_transition(chat_id, 5.0)
                try:
                    await self._play_on_assistant(assistant, chat_id, stream)
                    joined_after_refresh = True
                    break
                except exceptions.NoActiveGroupCall:
                    continue
                except exceptions.NoAudioSourceFound:
                    raise AssistantErr(_["call_10"])
                except Exception:
                    continue
            if not joined_after_refresh:
                raise AssistantErr(_["call_8"])
        except exceptions.NoAudioSourceFound:
            if seek_ffmpeg:
                # Retry cleanly without seek offset in case source cannot be pre-seeked
                stream = self._build_stream(playable, video=bool(video), ffmpeg=None)
                _mark_stream_transition(chat_id, 5.0)
                try:
                    await self._play_on_assistant(assistant, chat_id, stream)
                except Exception:
                    raise AssistantErr(_["call_10"])
            else:
                raise AssistantErr(_["call_10"])
        except (ConnectionNotFound, TelegramServerError, TimeoutError, asyncio.TimeoutError, Exception):
            # Recover gracefully from stale call handles or transient Telegram DC hiccups
            last_exc = None
            for retry_idx, retry_delay in enumerate((0.8, 1.6)):
                try:
                    await assistant.leave_call(chat_id, close=False)
                except Exception:
                    pass
                await asyncio.sleep(retry_delay)
                await _refresh_assistant_group_call(assistant, chat_id)
                _mark_stream_transition(chat_id, 5.0)
                retry_stream = (
                    self._build_stream(
                        playable,
                        video=bool(video),
                        ffmpeg=(None if (seek_ffmpeg and retry_idx > 0) else seek_ffmpeg),
                        video_quality_override=("480p" if (bool(video) and retry_idx > 0) else None),
                    )
                    if ((seek_ffmpeg and retry_idx > 0) or (bool(video) and retry_idx > 0))
                    else stream
                )
                try:
                    await self._play_on_assistant(assistant, chat_id, retry_stream)
                    last_exc = None
                    break
                except exceptions.NoActiveGroupCall as nac_exc:
                    last_exc = nac_exc
                    continue
                except Exception as exc:
                    last_exc = exc
            if last_exc is not None:
                if isinstance(last_exc, exceptions.NoActiveGroupCall):
                    raise AssistantErr(_["call_8"])
                LOGGER(__name__).warning(
                    "join_call failed after retries in chat %s: %s: %s",
                    chat_id,
                    type(last_exc).__name__,
                    last_exc,
                )
                raise AssistantErr(_["call_10"])
        # Verify assistant actually remained joined after initial play (matches skip_stream safety check)
        active_calls = getattr(assistant, "calls", None)
        if isinstance(active_calls, dict) and chat_id not in active_calls:
            _mark_stream_transition(chat_id, 5.0)
            await asyncio.sleep(0.35)
            fallback_stream = (
                self._build_stream(playable, video=True, ffmpeg=seek_ffmpeg, video_quality_override="480p")
                if bool(video)
                else stream
            )
            try:
                await self._play_on_assistant(assistant, chat_id, fallback_stream)
            except exceptions.NoActiveGroupCall:
                raise AssistantErr(_["call_8"])
            except Exception as exc:
                LOGGER(__name__).warning(
                    "join_call post-join verify retry failed in chat %s: %s: %s",
                    chat_id,
                    type(exc).__name__,
                    exc,
                )
                raise AssistantErr(_["call_10"])
        mplay_ok_after, mplay_status_after = await is_mplay_enabled_for_stream(
            chat_id, original_chat_id
        )
        if not mplay_ok_after:
            await self.stop_stream_force(chat_id)
            raise AssistantErr(format_mplay_disabled_notice(mplay_status_after))

        _mark_stream_transition(chat_id, 3.5)
        await add_active_chat(chat_id)
        await music_on(chat_id)
        if video:
            await add_active_video_chat(chat_id)
        else:
            await remove_active_video_chat(chat_id)

        # Run post-join participant sync, auto-end seeding, and joining-card prewarm asynchronously
        # so join_call returns immediately after VC audio starts instead of blocking on Telegram RPCs.
        async def _post_join_housekeeping():
            try:
                if await is_autoend():
                    counter[chat_id] = {}
                    from LakshmanMusic.utils.autoend_utils import (
                        count_human_listeners,
                        extract_assistant_user_id,
                    )

                    participants = await assistant.get_participants(chat_id)
                    try:
                        from LakshmanMusic.plugins.misc.vc_joining_card import (
                            seed_vc_present_participants,
                        )

                        seed_vc_present_participants(chat_id, participants)
                    except Exception:
                        pass
                    assistant_uid = extract_assistant_user_id(assistant)
                    human_listeners = count_human_listeners(participants, assistant_uid)
                    if human_listeners <= 0:
                        grace_sec = await get_autoend_timeout()
                        autoend[chat_id] = datetime.now() + timedelta(seconds=grace_sec)
                    else:
                        autoend.pop(chat_id, None)
                else:
                    from LakshmanMusic.plugins.misc.vc_joining_card import (
                        seed_vc_present_participants,
                    )

                    participants = await assistant.get_participants(chat_id)
                    seed_vc_present_participants(chat_id, participants)
            except Exception:
                pass
            try:
                from LakshmanMusic.plugins.misc.vc_joining_card import (
                    prewarm_vc_joining_card,
                )

                await prewarm_vc_joining_card(chat_id, assistant)
            except Exception:
                pass

        try:
            asyncio.create_task(_post_join_housekeeping())
        except Exception:
            pass

    @capture_internal_err
    async def change_stream(self, client: PyTgCalls, chat_id: int, _skip_depth: int = 0):
        if _skip_depth == 0:
            from LakshmanMusic.utils.stream.stream import get_chat_stream_lock

            async with get_chat_stream_lock(chat_id):
                return await self._change_stream_locked(client, chat_id, _skip_depth=0)
        return await self._change_stream_locked(client, chat_id, _skip_depth=_skip_depth)

    async def _change_stream_locked(self, client: PyTgCalls, chat_id: int, _skip_depth: int = 0):
        await delete_old_message(chat_id)
        from LakshmanMusic.utils.mplay_guard import is_mplay_enabled_for_stream

        pre_queue = db.get(chat_id)
        pre_orig_chat = None
        if pre_queue:
            try:
                pre_orig_chat = int(pre_queue[0].get("chat_id") or chat_id)
            except Exception:
                pre_orig_chat = chat_id
        mplay_ok, _mplay_st = await is_mplay_enabled_for_stream(chat_id, pre_orig_chat)
        if not mplay_ok:
            await self._safe_leave_call(client, chat_id)
            await self.stop_stream_force(chat_id)
            return
        try:
            from LakshmanMusic.utils.vc_features import (
                sleep_timer_manager,
                voteskip_tracker,
            )

            voteskip_tracker.reset(chat_id)
            should_sleep_stop, _rem_songs, sleep_notify_id = (
                sleep_timer_manager.on_song_finished(chat_id)
            )
            if should_sleep_stop:
                notify_target = sleep_notify_id or chat_id
                try:
                    playing_now = db.get(chat_id)
                    if playing_now and playing_now[0].get("chat_id"):
                        notify_target = int(playing_now[0]["chat_id"])
                except Exception:
                    pass
                await _clear_(chat_id)
                try:
                    await app.send_message(
                        notify_target,
                        "🌙 <b>sʟᴇᴇᴘ ᴛɪᴍᴇʀ ᴄᴏᴍᴘʟᴇᴛᴇᴅ</b>\n\n» ᴠᴏɪᴄᴇ ᴄʜᴀᴛ ᴘʟᴀʏʙᴀᴄᴋ ʜᴀs ʙᴇᴇɴ sᴛᴏᴘᴘᴇᴅ ᴀs sᴄʜᴇᴅᴜʟᴇᴅ. ɢᴏᴏᴅ ɴɪɢʜᴛ!",
                    )
                except Exception:
                    pass
                return await self._safe_leave_call(client, chat_id)
        except Exception:
            pass
        check = db.get(chat_id)
        if not check:
            # Stale StreamEnded fired after /end or before a new stream populated db —
            # never spam "The Queue Has Finished" or kick the assistant out of a fresh VC!
            return
        popped = None
        loop = await get_loop(chat_id)
        repeat_mode = await get_repeat_mode(chat_id)
        try:
            if check and len(check) > 0:
                record_played_track(chat_id, check[0].get("vidid"), check[0].get("title"))
            if repeat_mode == "one" and check:
                check[0]["played"] = 0
            elif loop == 0:
                popped = check.pop(0) if check else None
                if repeat_mode == "all" and popped:
                    cloned = dict(popped)
                    cloned["played"] = 0
                    cloned["mystic"] = None
                    check.append(cloned)
            else:
                loop = loop - 1
                await set_loop(chat_id, loop)
            if popped and repeat_mode != "all":
                await auto_clean(popped)

            # Re-verify /mplay status before triggering Autoplay or advancing to next queued track
            orig_for_check = (
                (popped.get("chat_id") if popped else None)
                or (check[0].get("chat_id") if check else None)
                or pre_orig_chat
                or chat_id
            )
            mplay_still_ok, _ = await is_mplay_enabled_for_stream(chat_id, orig_for_check)
            if not mplay_still_ok:
                await self._safe_leave_call(client, chat_id)
                await self.stop_stream_force(chat_id)
                return

            # Smart Autoplay (consumes pre-downloaded cache immediately when available)
            if not check and popped and await get_autoplay(chat_id):
                from LakshmanMusic.utils.autoplay_prefetch import resolve_or_consume_autoplay

                orig_chat = popped.get("chat_id") or chat_id
                if await resolve_or_consume_autoplay(chat_id, popped, orig_chat):
                    check = db.get(chat_id)

            if not check:
                _mark_stream_transition(chat_id, 3.0)
                await self._safe_leave_call(client, chat_id)
                await _clear_(chat_id, preserve_transition_guard=True)
                _mark_stream_transition(chat_id, 3.0)
                try:
                    buttons = InlineKeyboardMarkup(
                        [
                            [
                                styled_button(
                                    "✙ ʌᴅᴅ ϻє вᴧʙʏ ✙",
                                    style="success",
                                    url=f"https://t.me/{app.username}?startgroup=true",
                                ),
                                styled_button(
                                    "⋞ ᴄʟᴏsє ⋟",
                                    style="danger",
                                    callback_data="close_message",
                                ),
                            ]
                        ]
                    )
                    await app.send_message(
                        chat_id,
                        "🎵 𝐓ʜᴇ 𝐐ᴜᴇᴜᴇ 𝐇ᴀs 𝐅ɪɴɪsʜᴇᴅ. 𝐔sᴇ /play 𝐓ᴏ 𝐀ᴅᴅ 𝐌ᴏʀᴇ 𝐒ᴏɴɢs!!",
                        reply_markup=buttons,
                    )
                except:
                    pass
                return
        except Exception:
            try:
                _mark_stream_transition(chat_id, 3.0)
                await self._safe_leave_call(client, chat_id)
                await _clear_(chat_id, preserve_transition_guard=True)
                _mark_stream_transition(chat_id, 3.0)
                try:
                    buttons = InlineKeyboardMarkup(
                        [
                            [
                                styled_button(
                                    "✙ ʌᴅᴅ ϻє вᴧʙʏ ✙",
                                    style="success",
                                    url=f"https://t.me/{app.username}?startgroup=true",
                                ),
                                styled_button(
                                    "⋞ ᴄʟᴏsє ⋟",
                                    style="danger",
                                    callback_data="close_message",
                                ),
                            ]
                        ]
                    )
                    await app.send_message(
                        chat_id,
                        "🎵 𝐓ʜᴇ 𝐐ᴜᴇᴜᴇ 𝐇ᴀs 𝐅ɪɴɪsʜᴇᴅ. 𝐔sᴇ /play 𝐓ᴏ 𝐀ᴅᴅ 𝐌ᴏʀᴇ 𝐒ᴏɴɢs!!",
                        reply_markup=buttons,
                    )
                except:
                    pass
                return
            except Exception:
                return
        queued = check[0]["file"]
        language = await get_lang(chat_id)
        _ = get_string(language)
        title = (check[0]["title"]).title()
        user = check[0]["by"]
        original_chat_id = check[0]["chat_id"]
        streamtype = check[0]["streamtype"]
        videoid = check[0]["vidid"]
        db[chat_id][0]["played"] = 0
        try:
            record_played_track(chat_id, videoid, check[0].get("title"))
        except Exception:
            pass
        exis = (check[0]).get("old_dur")
        if exis:
            db[chat_id][0]["dur"] = exis
            db[chat_id][0]["seconds"] = check[0]["old_second"]
            db[chat_id][0]["speed_path"] = None
            db[chat_id][0]["speed"] = 1.0
        video = str(streamtype) == "video"
        if "live_" in queued:
            n, link = await YouTube.video(videoid, True)
            if n == 0 or not link:
                try:
                    await app.send_message(
                        original_chat_id,
                        text=_["call_6"],
                    )
                except Exception:
                    pass
                if len(db.get(chat_id) or []) > 1 and _skip_depth < 3:
                    return await self.change_stream(client, chat_id, _skip_depth=_skip_depth + 1)
                return
            stream = self._build_stream(link, video=video)
            _mark_stream_transition(chat_id, 2.5)
            try:
                await self._play_on_assistant(client, chat_id, stream)
            except Exception:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            try:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=check[0]["dur"],
                )
            except Exception:
                img = None
            button = stream_markup(_, chat_id)
            run = await _send_stream_card(
                original_chat_id,
                img,
                _["stream_1"].format(
                    f"https://t.me/{app.username}?start=info_{videoid}",
                    title[:23],
                    check[0]["dur"],
                    user,
                ),
                reply_markup=InlineKeyboardMarkup(button),
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
        elif "vid_" in queued:
            mystic = None
            try:
                from LakshmanMusic.utils.loading_bar import render_loading_bar

                mystic = await app.send_message(
                    original_chat_id,
                    render_loading_bar(
                        30,
                        "Downloading next track…",
                        title=str(check[0].get("title") or ""),
                        mode="video" if video else "queue",
                    ),
                    disable_web_page_preview=True,
                )
            except Exception:
                pass
            file_path = check[0].get("stream_url")
            _direct = False
            if not file_path:
                try:
                    from LakshmanMusic.utils.formatters import time_to_seconds as _tts

                    exp_dur = int(_tts(check[0].get("dur")) or 0) or (
                        int(check[0].get("seconds") or 0) + 3 if int(check[0].get("seconds") or 0) > 0 else 0
                    )
                    file_path, _direct = await YouTube.download(
                        videoid,
                        mystic,
                        videoid=True,
                        video=video,
                        expected_duration_sec=exp_dur,
                        expected_title=str(check[0].get("title") or "").strip(),
                    )
                except Exception:
                    file_path = None
            if not file_path:
                if mystic:
                    try:
                        await mystic.edit_text(
                            _["call_6"], disable_web_page_preview=True
                        )
                    except Exception:
                        pass
                else:
                    try:
                        await app.send_message(
                            original_chat_id,
                            text=_["call_6"],
                            disable_web_page_preview=True,
                        )
                    except Exception:
                        pass
                if _skip_depth < 3:
                    if len(db.get(chat_id) or []) > 1:
                        return await self.change_stream(client, chat_id, _skip_depth=_skip_depth + 1)
                    if await get_autoplay(chat_id):
                        return await self.change_stream(client, chat_id, _skip_depth=_skip_depth + 1)
                try:
                    await _clear_(chat_id)
                    await client.leave_call(chat_id, close=False)
                except Exception:
                    pass
                return
            if not (await is_mplay_enabled_for_stream(chat_id, original_chat_id))[0]:
                if mystic:
                    try:
                        await mystic.delete()
                    except Exception:
                        pass
                await self._safe_leave_call(client, chat_id)
                await self.stop_stream_force(chat_id)
                return
            if db.get(chat_id):
                if _direct:
                    db[chat_id][0]["file"] = file_path
                else:
                    db[chat_id][0]["stream_url"] = file_path
            file_path = await prepare_clip_safe_audio(file_path, video=video, allow_encode=False)
            stream = self._build_stream(file_path, video=video)
            _mark_stream_transition(chat_id, 2.5)
            try:
                await self._play_on_assistant(client, chat_id, stream)
            except Exception:
                try:
                    await app.send_message(
                        original_chat_id,
                        text=_["call_6"],
                    )
                except Exception:
                    pass
                if _skip_depth < 3 and (len(db.get(chat_id) or []) > 1 or await get_autoplay(chat_id)):
                    return await self.change_stream(client, chat_id, _skip_depth=_skip_depth + 1)
                return
            try:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=check[0]["dur"],
                )
            except Exception:
                img = None
            button = stream_markup(_, chat_id)
            if mystic:
                try:
                    await mystic.delete()
                except Exception:
                    pass
            run = await _send_stream_card(
                original_chat_id,
                img,
                _["stream_1"].format(
                    f"https://t.me/{app.username}?start=info_{videoid}",
                    title[:23],
                    check[0]["dur"],
                    user,
                ),
                reply_markup=InlineKeyboardMarkup(button),
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "stream"

        elif "index_" in queued:
            stream = self._build_stream(videoid, video=video)
            _mark_stream_transition(chat_id, 2.5)
            try:
                await self._play_on_assistant(client, chat_id, stream)
            except Exception:
                try:
                    await app.send_message(
                        original_chat_id,
                        text=_["call_6"],
                    )
                except Exception:
                    pass
                return
            button = stream_markup(_, chat_id)
            run = await _send_stream_card(
                original_chat_id,
                config.STREAM_IMG_URL,
                _["stream_2"].format(user),
                reply_markup=InlineKeyboardMarkup(button),
            )
            if db.get(chat_id):
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
        else:
            verified_queued = await self._ensure_playable_link(chat_id, queued, video=video)
            safe_queued = await prepare_clip_safe_audio(verified_queued, video=video, allow_encode=False)
            stream = self._build_stream(safe_queued, video=video)
            _mark_stream_transition(chat_id, 4.0)
            if video and not await is_active_video_chat(chat_id):
                await self._safe_leave_call(client, chat_id)
                await asyncio.sleep(0.35)
                _mark_stream_transition(chat_id, 4.0)
            try:
                await self._play_on_assistant(client, chat_id, stream)
            except Exception:
                try:
                    await app.send_message(
                        original_chat_id,
                        text=_["call_6"],
                    )
                except Exception:
                    pass
                return
            if video:
                await add_active_video_chat(chat_id)
            else:
                await remove_active_video_chat(chat_id)
            try:
                from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

                asyncio.create_task(sync_chat_state(chat_id))
            except Exception:
                pass
            if videoid == "telegram":
                button = stream_markup(_, chat_id)
                run = await _send_stream_card(
                    original_chat_id,
                    (
                        config.TELEGRAM_AUDIO_URL
                        if str(streamtype) == "audio"
                        else config.TELEGRAM_VIDEO_URL
                    ),
                    _["stream_1"].format(
                        get_safe_support_url(app.username),
                        title[:23],
                        check[0]["dur"],
                        user,
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                if db.get(chat_id):
                    db[chat_id][0]["mystic"] = run
                    db[chat_id][0]["markup"] = "tg"
            elif videoid == "soundcloud":
                button = stream_markup(_, chat_id)
                run = await _send_stream_card(
                    original_chat_id,
                    config.SOUNCLOUD_IMG_URL,
                    _["stream_1"].format(
                        get_safe_support_url(app.username),
                        title[:23],
                        check[0]["dur"],
                        user,
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                if db.get(chat_id):
                    db[chat_id][0]["mystic"] = run
                    db[chat_id][0]["markup"] = "tg"
            else:
                try:
                    img = await get_thumb(
                        videoid,
                        title=title,
                        duration=check[0]["dur"],
                    )
                except Exception:
                    img = None
                button = stream_markup(_, chat_id)
                run = await _send_stream_card(
                    original_chat_id,
                    img,
                    _["stream_1"].format(
                        f"https://t.me/{app.username}?start=info_{videoid}",
                        title[:23],
                        check[0]["dur"],
                        user,
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                if db.get(chat_id):
                    db[chat_id][0]["mystic"] = run
                    db[chat_id][0]["markup"] = "stream"
        try:
            from LakshmanMusic.utils.miniapp_bridge import sync_chat_state

            asyncio.create_task(sync_chat_state(chat_id))
        except Exception:
            pass
        try:
            from LakshmanMusic.utils.autoplay_prefetch import schedule_next_preload

            schedule_next_preload(chat_id)
        except Exception:
            pass

    @capture_internal_err
    async def ping(self):
        pings = []
        if config.STRING1:
            pings.append(self.one.ping)
        if config.STRING2:
            pings.append(self.two.ping)
        if config.STRING3:
            pings.append(self.three.ping)
        if config.STRING4:
            pings.append(self.four.ping)
        if config.STRING5:
            pings.append(self.five.ping)
        return str(round(sum(pings) / len(pings), 3)) if pings else "0"

    @capture_internal_err
    async def start(self):
        LOGGER(__name__).info("Starting PyTgCalls Client...\n")
        if config.STRING1:
            await self.one.start()
        if config.STRING2:
            await self.two.start()
        if config.STRING3:
            await self.three.start()
        if config.STRING4:
            await self.four.start()
        if config.STRING5:
            await self.five.start()

    @capture_internal_err
    async def decorators(self):
        for string, client, raw_ub in [
            (config.STRING1, self.one, self.userbot1),
            (config.STRING2, self.two, self.userbot2),
            (config.STRING3, self.three, self.userbot3),
            (config.STRING4, self.four, self.userbot4),
            (config.STRING5, self.five, self.userbot5),
        ]:
            if not string:
                continue

            @raw_ub.on_raw_update(group=-1)
            async def _raw_vc_participant_handler(
                _ub,
                raw_update,
                users,
                chats,
                _client=client,
            ):
                if type(raw_update).__name__ != "UpdateGroupCallParticipants":
                    return
                try:
                    from LakshmanMusic.plugins.misc.vc_joining_card import (
                        notify_vc_user_joined_card,
                        notify_vc_user_left_card,
                        prime_user_cache_from_raw_users,
                        resolve_chat_id_for_call,
                    )
                    from LakshmanMusic.plugins.misc.vc_invite import (
                        notify_vc_user_joined,
                    )

                    prime_user_cache_from_raw_users(users)
                    call_obj = getattr(raw_update, "call", None)
                    call_id = getattr(call_obj, "id", None)
                    mapped_chat_id = resolve_chat_id_for_call(call_id)
                    if not mapped_chat_id:
                        return

                    for p in getattr(raw_update, "participants", None) or []:
                        p_peer = getattr(p, "peer", None)
                        uid = getattr(p_peer, "user_id", None)
                        if not isinstance(uid, int) or uid <= 0:
                            continue
                        if getattr(p, "left", False):
                            asyncio.create_task(
                                notify_vc_user_left_card(mapped_chat_id, uid)
                            )
                        else:
                            asyncio.create_task(
                                notify_vc_user_joined(mapped_chat_id, uid)
                            )
                            asyncio.create_task(
                                notify_vc_user_joined_card(
                                    mapped_chat_id, uid, _client
                                )
                            )
                except Exception:
                    pass

            @client.on_update()
            async def _update_handler(_, update: types.Update, _client=client):
                if isinstance(update, types.StreamEnded):
                    if update.stream_type == types.StreamEnded.Type.AUDIO:
                        if _is_stream_transition_active(update.chat_id):
                            return
                        if not db.get(update.chat_id):
                            return
                        await self.change_stream(_client, update.chat_id)
                elif isinstance(update, types.ChatUpdate):
                    hard_end_flags = (
                        types.ChatUpdate.Status.KICKED
                        | types.ChatUpdate.Status.LEFT_GROUP
                        | types.ChatUpdate.Status.CLOSED_VOICE_CHAT
                    )
                    discarded_flag = getattr(types.ChatUpdate.Status, "DISCARDED_CALL", None)
                    if discarded_flag is not None:
                        hard_end_flags = hard_end_flags | discarded_flag
                    left_call_flag = getattr(types.ChatUpdate.Status, "LEFT_CALL", None)

                    try:
                        matched_hard = bool(update.status & hard_end_flags)
                        matched_left_call = bool(
                            left_call_flag is not None and (update.status & left_call_flag)
                        )
                    except TypeError:
                        matched_hard = update.status in (
                            types.ChatUpdate.Status.KICKED,
                            types.ChatUpdate.Status.LEFT_GROUP,
                            types.ChatUpdate.Status.CLOSED_VOICE_CHAT,
                            discarded_flag,
                        )
                        matched_left_call = (
                            left_call_flag is not None and update.status == left_call_flag
                        )

                    if matched_hard:
                        await self.stop_stream(update.chat_id)
                        try:
                            from LakshmanMusic.plugins.misc.vc_invite import (
                                clear_vc_invite_boxes,
                            )

                            asyncio.create_task(
                                clear_vc_invite_boxes(
                                    update.chat_id, delete_messages=True
                                )
                            )
                        except Exception:
                            pass
                    elif matched_left_call and not _is_stream_transition_active(update.chat_id):
                        # Ignore delayed LEFT_CALL events from a prior call when a fresh
                        # /play or /vplay download is currently in progress on an idle chat.
                        try:
                            from LakshmanMusic.utils.download_manager import has_active_chat_downloads

                            if not await is_active_chat(update.chat_id) and has_active_chat_downloads(update.chat_id):
                                return
                        except Exception:
                            pass
                        await self.stop_stream(update.chat_id)
                else:
                    participant_update_cls = getattr(
                        types, "UpdatedGroupCallParticipant", None
                    )
                    participant = getattr(update, "participant", None)
                    if (
                        (
                            participant_update_cls is not None
                            and isinstance(update, participant_update_cls)
                        )
                        or participant is not None
                    ):
                        action = getattr(update, "action", None)
                        if action is None and participant is not None:
                            action = getattr(participant, "action", None)
                        action_name = (
                            getattr(action, "name", str(action)).upper()
                            if action is not None
                            else ""
                        )
                        left_flag = bool(getattr(participant, "left", False))
                        from LakshmanMusic.utils.vc_joining_card import (
                            is_left_participant_action,
                        )

                        uid = getattr(participant, "user_id", None)
                        chat_id = getattr(update, "chat_id", None)
                        if not (
                            isinstance(uid, int)
                            and uid > 0
                            and isinstance(chat_id, int)
                        ):
                            return

                        if is_left_participant_action(action_name, left_flag=left_flag):
                            try:
                                from LakshmanMusic.plugins.misc.vc_joining_card import (
                                    notify_vc_user_left_card,
                                )

                                asyncio.create_task(
                                    notify_vc_user_left_card(chat_id, uid)
                                )
                            except Exception:
                                pass
                        else:
                            try:
                                from LakshmanMusic.plugins.misc.vc_invite import (
                                    notify_vc_user_joined,
                                )

                                asyncio.create_task(
                                    notify_vc_user_joined(chat_id, uid)
                                )
                            except Exception:
                                pass
                            try:
                                from LakshmanMusic.plugins.misc.vc_joining_card import (
                                    notify_vc_user_joined_card,
                                )

                                asyncio.create_task(
                                    notify_vc_user_joined_card(
                                        chat_id, uid, _client
                                    )
                                )
                            except Exception:
                                pass


Lakshman = Call()
