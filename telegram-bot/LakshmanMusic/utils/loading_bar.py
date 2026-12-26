"""
Premium quoted Telegram HTML 0% -> 100% progress bar renderer & rate-limit-safe controller.

Pure rendering helpers have zero Pyrogram runtime dependency so they can be
unit-tested directly in isolation.
"""

from __future__ import annotations

import asyncio
import html
import time
from typing import Any

BAR_LENGTH = 10
FILLED_BLOCK = "▰"
EMPTY_BLOCK = "▱"

_MODE_HEADERS = {
    "audio": "🎧 ʟᴏᴀᴅɪɴɢ ᴀᴜᴅɪᴏ",
    "video": "🎬 ʟᴏᴀᴅɪɴɢ ᴠɪᴅᴇᴏ",
    "download_audio": "📥 ᴅᴏᴡɴʟᴏᴀᴅɪɴɢ ᴀᴜᴅɪᴏ",
    "download_video": "📥 ᴅᴏᴡɴʟᴏᴀᴅɪɴɢ ᴠɪᴅᴇᴏ",
    "download": "📥 ᴅᴏᴡɴʟᴏᴀᴅɪɴɢ ᴍᴇᴅɪᴀ",
    "playlist": "📑 ʟᴏᴀᴅɪɴɢ ᴘʟᴀʏʟɪsᴛ",
    "queue": "⏭ ʟᴏᴀᴅɪɴɢ ɴᴇxᴛ ᴛʀᴀᴄᴋ",
    "live": "📡 ᴄᴏɴɴᴇᴄᴛɪɴɢ ʟɪᴠᴇ sᴛʀᴇᴀᴍ",
    "ready": "✅ ᴍᴇᴅɪᴀ ʀᴇᴀᴅʏ",
    "error": "⚠️ ᴅᴏᴡɴʟᴏᴀᴅ ғᴀɪʟᴇᴅ",
    "cancelled": "✖️ ᴅᴏᴡɴʟᴏᴀᴅ ᴄᴀɴᴄᴇʟʟᴇᴅ",
}

_MODE_TITLE_ICONS = {
    "audio": "♪",
    "video": "🎬",
    "download_audio": "♪",
    "download_video": "🎬",
    "download": "📦",
    "playlist": "📑",
    "queue": "♪",
    "live": "📡",
    "ready": "♪",
}


def clamp_percent(percent: float | int) -> int:
    """Clamp a raw percentage value cleanly into [0, 100]."""
    try:
        val = float(percent)
    except (TypeError, ValueError):
        return 0
    if val != val:  # NaN
        return 0
    if val <= 0:
        return 0
    if val >= 100:
        return 100
    return int(round(val))


def build_bar(percent: float | int, length: int = BAR_LENGTH) -> str:
    """Build a crisp fixed-width 10-segment progress bar string."""
    pct = clamp_percent(percent)
    seg = max(4, int(length))
    filled = int(round((pct / 100.0) * seg))
    filled = max(0, min(seg, filled))
    return (FILLED_BLOCK * filled) + (EMPTY_BLOCK * (seg - filled))


def _truncate(text: str, max_len: int = 44) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def format_bytes_short(num_bytes: float | int) -> str:
    """Format byte counts concisely for progress telemetry (e.g. 512 KB, 4.2 MB)."""
    try:
        val = float(num_bytes)
    except (TypeError, ValueError):
        return "0 B"
    if val <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB")
    idx = 0
    while val >= 1024.0 and idx < len(units) - 1:
        val /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(val)} B"
    if idx == 1:
        return f"{val:.0f} KB"
    return f"{val:.1f} {units[idx]}"


def format_eta_short(seconds: float | int) -> str:
    """Format remaining/elapsed duration concisely (e.g. 3s, 1m 12s)."""
    try:
        sec = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    if sec <= 0:
        return ""
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m {rem}s" if rem else f"{mins}m"
    hrs, mins = divmod(mins, 60)
    return f"{hrs}h {mins}m"


def compute_progressive_percent(
    current_pct: int,
    target_pct: int,
    *,
    step_floor: int = 1,
) -> int:
    """
    Compute the next smooth progressive percentage moving monotonically from `current_pct`
    toward `target_pct` without freezing at static numbers or overshooting `target_pct`.
    """
    cur = clamp_percent(current_pct)
    tgt = clamp_percent(target_pct)
    if cur >= tgt:
        return cur
    remaining = tgt - cur
    # Fast initial stride, gentle asymptotic crawl as we near target_pct
    if remaining >= 45:
        delta = max(step_floor, min(11, int(round(remaining * 0.22))))
    elif remaining >= 20:
        delta = max(step_floor, min(7, int(round(remaining * 0.20))))
    elif remaining >= 8:
        delta = max(step_floor, min(4, int(round(remaining * 0.25))))
    else:
        delta = max(step_floor, 1)
    return min(tgt, cur + delta)


def render_loading_bar(
    percent: float | int = 0,
    stage: str = "Initializing…",
    *,
    title: str = "",
    mode: str = "audio",
    channel: str | None = None,
    size_done: str = "",
    size_total: str = "",
    speed: str = "",
    eta: str = "",
    elapsed: str = "",
    header: str = "",
) -> str:
    """
    Render a sleek, strictly balanced Telegram HTML <blockquote> progress card
    showing 0% -> 100% progress, current stage, and optional track / transfer telemetry.
    """
    pct = clamp_percent(percent)
    bar = build_bar(pct)
    hdr_text = header.strip() if header else _MODE_HEADERS.get(mode, _MODE_HEADERS["audio"])
    if channel and not header:
        hdr_text = f"{hdr_text} • ᴄʜᴀɴɴᴇʟ"

    lines = [
        f"<b>{html.escape(hdr_text, quote=False)}</b>",
        f"<code>{bar}</code> <b>{pct}%</b>",
    ]

    if title:
        icon = _MODE_TITLE_ICONS.get(mode, "♪")
        safe_title = html.escape(_truncate(title, 46), quote=False)
        lines.append(f"<i>{icon} {safe_title}</i>")

    if channel:
        safe_ch = html.escape(_truncate(channel, 36), quote=False)
        lines.append(f"<b>ᴄʜᴀɴɴᴇʟ :</b> {safe_ch}")

    if size_done and size_total:
        meta_parts = [
            f"<code>{html.escape(str(size_done), quote=False)} / {html.escape(str(size_total), quote=False)}</code>"
        ]
        if speed:
            meta_parts.append(f"<code>{html.escape(str(speed), quote=False)}/s</code>")
        if eta:
            meta_parts.append(f"<b>ᴇᴛᴀ</b> <code>{html.escape(str(eta), quote=False)}</code>")
        lines.append(" • ".join(meta_parts))
    elif size_done:
        meta_parts = [f"<code>{html.escape(str(size_done), quote=False)}</code>"]
        if speed:
            meta_parts.append(f"<code>{html.escape(str(speed), quote=False)}/s</code>")
        if stage:
            safe_stage = html.escape(_truncate(stage, 44), quote=False)
            lines.append(f"<b>sᴛᴀɢᴇ :</b> {safe_stage} • " + " • ".join(meta_parts))
        else:
            lines.append(" • ".join(meta_parts))
    elif stage:
        safe_stage = html.escape(_truncate(stage, 64), quote=False)
        if elapsed:
            safe_elapsed = html.escape(str(elapsed), quote=False)
            lines.append(f"<b>sᴛᴀɢᴇ :</b> {safe_stage} • <code>{safe_elapsed}</code>")
        else:
            lines.append(f"<b>sᴛᴀɢᴇ :</b> {safe_stage}")

    return "<blockquote>" + "\n".join(lines) + "</blockquote>"


def render_download_error(reason: str = "", *, title: str = "") -> str:
    """Render a clean quoted error card for failed media downloads."""
    msg = (
        reason.strip()
        if reason and reason.strip()
        else "Failed to download media from Telegram. Please try again."
    )
    return render_loading_bar(
        0,
        msg,
        title=title,
        mode="error",
    )


def render_download_cancelled(actor_mention_html: str = "") -> str:
    """Render a clean quoted cancellation card (actor_mention_html may contain Telegram <a> mention)."""
    bar = build_bar(0)
    lines = [
        f"<b>{_MODE_HEADERS['cancelled']}</b>",
        f"<code>{bar}</code> <b>0%</b>",
    ]
    if actor_mention_html:
        lines.append(f"<b>ʙʏ :</b> {actor_mention_html}")
    else:
        lines.append("<b>sᴛᴀɢᴇ :</b> Cancelled by admin")
    return "<blockquote>" + "\n".join(lines) + "</blockquote>"


def empty_inline_markup():
    """Return an explicit empty InlineKeyboardMarkup so Telegram strips old buttons (e.g. Cancel)."""
    try:
        from pyrogram.types import InlineKeyboardMarkup

        return InlineKeyboardMarkup([])
    except Exception:
        return None


async def safe_edit_loading(
    mystic: Any,
    percent: float | int,
    stage: str,
    *,
    title: str = "",
    mode: str = "audio",
    channel: str | None = None,
    reply_markup: Any = None,
    clear_markup: bool = False,
) -> bool:
    """Best-effort, never-raising edit of a loading message with the quoted progress bar."""
    if mystic is None:
        return False
    text = render_loading_bar(
        percent,
        stage,
        title=title,
        mode=mode,
        channel=channel,
    )
    kwargs: dict[str, Any] = {"disable_web_page_preview": True}
    if clear_markup:
        mk = empty_inline_markup()
        if mk is not None:
            kwargs["reply_markup"] = mk
    elif reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    try:
        await mystic.edit_text(text, **kwargs)
        return True
    except Exception:
        return False


class LoadingProgressController:
    """
    Rate-limit-safe, race-free async progress updater for a single Telegram status message.

    Guarantees:
    - Once `close()` is called (on completion, error, or cancel), NO late background edit
      can overwrite the final message or re-attach a Cancel button.
    - Edits are throttled (`min_interval`) and deduplicated so Telegram never rate-limits
      a download or slows down playback.
    """

    def __init__(
        self,
        mystic: Any,
        *,
        min_interval: float = 2.0,
        reply_markup: Any = None,
    ):
        self.mystic = mystic
        self.min_interval = max(0.25, float(min_interval))
        self.reply_markup = reply_markup
        self._closed = False
        self._last_edit_ts = 0.0
        self._last_text = ""
        self._last_pct = -1
        self._pending_task: asyncio.Task | None = None
        self._ticker_task: asyncio.Task | None = None
        # Live progressive state
        self._started_at: float = time.monotonic()
        self._stage: str = "Loading…"
        self._title: str = ""
        self._mode: str = "audio"
        self._channel: str | None = None
        self._range_start: int = 0
        self._target_pct: int = 95
        self._current_pct: int = 0
        self._best_bytes_done: int = 0
        self._best_bytes_total: int = 0
        self._bytes_started_at: float = 0.0
        self._last_bytes_ts: float = 0.0

    @property
    def is_closed(self) -> bool:
        return self._closed

    def _render_live_card(self) -> str:
        now = time.monotonic()
        size_done = ""
        size_total = ""
        speed = ""
        eta = ""
        elapsed = ""

        stage_text = self._stage
        if self._best_bytes_done > 0:
            size_done = format_bytes_short(self._best_bytes_done)
            dt = max(0.2, now - (self._bytes_started_at or self._started_at))
            bps = self._best_bytes_done / dt
            stalled = self._last_bytes_ts > 0 and (now - self._last_bytes_ts) > 4.0
            if stalled:
                # Stream stopped delivering bytes; show honest stalled/retry status instead of frozen ETA
                size_done = ""
                size_total = ""
                elapsed = format_eta_short(int(now - self._started_at))
                stage_text = "Retrying stream…"
            else:
                if bps >= 1024:
                    speed = format_bytes_short(bps)
                if self._best_bytes_total > 0:
                    size_total = format_bytes_short(max(self._best_bytes_done, self._best_bytes_total))
                    rem_bytes = max(0, self._best_bytes_total - self._best_bytes_done)
                    if bps > 0 and rem_bytes > 0:
                        eta = format_eta_short(rem_bytes / bps)
        else:
            sec_elapsed = int(now - self._started_at)
            if sec_elapsed >= 1:
                elapsed = format_eta_short(sec_elapsed)

        return render_loading_bar(
            self._current_pct,
            stage_text,
            title=self._title,
            mode=self._mode,
            channel=self._channel,
            size_done=size_done,
            size_total=size_total,
            speed=speed,
            eta=eta,
            elapsed=elapsed,
        )

    def start_auto_progress(
        self,
        *,
        start_percent: int = 5,
        target_percent: int = 95,
        stage: str = "Loading…",
        title: str = "",
        mode: str = "audio",
        channel: str | None = None,
        tick_interval: float = 0.9,
        emit_initial: bool = True,
    ) -> None:
        """
        Start a smooth progressive background ticker that continuously advances the bar
        (and seamlessly switches to real byte telemetry whenever `report_bytes()` fires).
        """
        if self._closed or self.mystic is None:
            return
        self._started_at = time.monotonic()
        self._stage = stage
        self._title = title
        self._mode = mode
        self._channel = channel
        self._range_start = clamp_percent(start_percent)
        self._target_pct = max(self._range_start, clamp_percent(target_percent))
        self._current_pct = max(self._current_pct, self._range_start)
        self._best_bytes_done = 0
        self._best_bytes_total = 0
        self._bytes_started_at = 0.0
        self._last_bytes_ts = 0.0

        if emit_initial:
            self.schedule_text(self._render_live_card(), percent=self._current_pct, force=True)

        if self._ticker_task is not None and not self._ticker_task.done():
            self._ticker_task.cancel()

        step_sleep = max(0.35, float(tick_interval))

        async def _tick_loop() -> None:
            try:
                while not self._closed:
                    await asyncio.sleep(step_sleep)
                    if self._closed:
                        break
                    now = time.monotonic()
                    # If real byte telemetry with known Content-Length arrived very recently,
                    # let real byte progress drive the percentage; otherwise smoothly advance.
                    recent_known_bytes = (
                        self._best_bytes_total > 0
                        and self._last_bytes_ts > 0
                        and (now - self._last_bytes_ts) < max(1.5, step_sleep * 1.6)
                    )
                    if not recent_known_bytes and self._current_pct < self._target_pct:
                        self._current_pct = compute_progressive_percent(
                            self._current_pct,
                            self._target_pct,
                        )
                    self.schedule_text(self._render_live_card(), percent=self._current_pct)
            except asyncio.CancelledError:
                return
            except Exception:
                return

        try:
            self._ticker_task = asyncio.create_task(_tick_loop())
        except RuntimeError:
            self._ticker_task = None

    def report_bytes(
        self,
        downloaded: int,
        total: int = 0,
        *,
        stage: str | None = None,
    ) -> None:
        """
        Feed real byte transfer progress from HTTP streams. Monotonically tracks the leading
        stream across concurrent races so the bar never jumps backward.
        """
        if self._closed:
            return
        try:
            done_b = max(0, int(downloaded))
            tot_b = max(0, int(total))
        except (TypeError, ValueError):
            return
        if done_b == 0 and tot_b == 0:
            # Explicit candidate-switch reset sentinel so retry streams never freeze at old bytes/ETA
            self._best_bytes_done = 0
            self._best_bytes_total = 0
            self._bytes_started_at = 0.0
            self._last_bytes_ts = 0.0
            self._stage = stage or "Retrying stream…"
            self.schedule_text(self._render_live_card(), percent=self._current_pct, force=True)
            return
        if done_b <= 0:
            return
        now = time.monotonic()
        if self._bytes_started_at <= 0:
            self._bytes_started_at = now
        if stage:
            self._stage = stage

        # Cache hit sentinel (1, 1) -> jump smoothly to target_pct
        if done_b == 1 and tot_b == 1 and self._best_bytes_done == 0:
            self._current_pct = max(self._current_pct, self._target_pct)
            self._last_bytes_ts = now
            self.schedule_text(self._render_live_card(), percent=self._current_pct)
            return

        if tot_b > 0:
            ratio = min(1.0, done_b / float(tot_b))
            span = max(1, self._target_pct - self._range_start)
            mapped_pct = clamp_percent(self._range_start + ratio * span)
            cur_ratio = (
                (self._best_bytes_done / float(self._best_bytes_total))
                if self._best_bytes_total > 0
                else -1.0
            )
            if ratio >= cur_ratio or (tot_b == self._best_bytes_total and done_b > self._best_bytes_done):
                self._best_bytes_done = done_b
                self._best_bytes_total = tot_b
                self._current_pct = max(self._current_pct, min(self._target_pct, mapped_pct))
                self._last_bytes_ts = now
        elif done_b > self._best_bytes_done:
            self._best_bytes_done = done_b
            self._last_bytes_ts = now
            # Unknown Content-Length: smoothly advance based on MB received (e.g. ~5MB typical audio)
            mb_done = done_b / (1024.0 * 1024.0)
            est_ratio = min(0.95, mb_done / (mb_done + 2.5))
            span = max(1, self._target_pct - self._range_start)
            mapped_pct = clamp_percent(self._range_start + est_ratio * span)
            self._current_pct = max(self._current_pct, min(self._target_pct, mapped_pct))

        self.schedule_text(self._render_live_card(), percent=self._current_pct)

    def advance_stage(
        self,
        stage: str,
        *,
        min_percent: int | None = None,
        target_percent: int | None = None,
        title: str | None = None,
        mode: str | None = None,
        force: bool = True,
    ) -> None:
        """Move cleanly into the next stage (e.g., Downloading -> Joining VC) without resetting bytes/progress."""
        if self._closed:
            return
        self._stage = stage
        if title is not None:
            self._title = title
        if mode is not None:
            self._mode = mode
        if target_percent is not None:
            self._target_pct = max(self._target_pct, clamp_percent(target_percent))
        if min_percent is not None:
            self._current_pct = max(self._current_pct, clamp_percent(min_percent))
        # Clear transfer byte display once entering post-download stages (e.g. Joining VC)
        self._best_bytes_done = 0
        self._best_bytes_total = 0
        self._last_bytes_ts = 0.0
        self.schedule_text(self._render_live_card(), percent=self._current_pct, force=force)

    def schedule_text(
        self,
        text: str,
        *,
        percent: int | None = None,
        force: bool = False,
    ) -> bool:
        """Fire-and-forget throttled edit; returns True if an edit task was scheduled."""
        if self._closed or self.mystic is None:
            return False
        now = time.monotonic()
        if not force:
            if text == self._last_text:
                return False
            if self._last_edit_ts > 0 and (now - self._last_edit_ts) < self.min_interval:
                return False
            if percent is not None and percent < self._last_pct:
                return False
        self._last_edit_ts = now
        self._last_text = text
        if percent is not None:
            self._last_pct = max(self._last_pct, percent)

        # If a previous edit is still in flight, skip queuing a pileup unless forced or stalled > 8s
        if self._pending_task is not None and not self._pending_task.done():
            pending_age = now - getattr(self, "_pending_started_ts", now)
            if not force and pending_age < 8.0:
                return False
            self._pending_task.cancel()

        self._pending_started_ts = now

        async def _do_edit():
            if self._closed or self.mystic is None:
                return
            try:
                kwargs: dict[str, Any] = {"disable_web_page_preview": True}
                if self.reply_markup is not None:
                    kwargs["reply_markup"] = self.reply_markup
                await asyncio.wait_for(self.mystic.edit_text(text, **kwargs), timeout=6.0)
            except asyncio.TimeoutError:
                return
            except Exception as exc:
                # Dynamically back off if Telegram signals FloodWait
                wait_sec = getattr(exc, "value", None)
                if isinstance(wait_sec, (int, float)) and wait_sec > 0:
                    self.min_interval = min(5.0, max(self.min_interval, float(wait_sec) + 0.5))

        try:
            self._pending_task = asyncio.create_task(_do_edit())
            return True
        except RuntimeError:
            return False

    def _cancel_ticker(self) -> None:
        ticker = self._ticker_task
        self._ticker_task = None
        if ticker is not None and not ticker.done():
            ticker.cancel()

    async def finish_with_text(
        self,
        text: str,
        *,
        clear_markup: bool = True,
        reply_markup: Any = None,
    ) -> bool:
        """
        Permanently close the controller, cancel any pending progress edit/ticker, and apply
        a final terminal edit (applying `reply_markup` if given, or stripping markup when `clear_markup=True`).
        """
        self._closed = True
        self._cancel_ticker()
        pending = self._pending_task
        self._pending_task = None
        if pending is not None and not pending.done():
            pending.cancel()
            try:
                await pending
            except (asyncio.CancelledError, Exception):
                pass
        if self.mystic is None:
            return False
        kwargs: dict[str, Any] = {"disable_web_page_preview": True}
        if reply_markup is not None:
            kwargs["reply_markup"] = reply_markup
        elif clear_markup:
            mk = empty_inline_markup()
            if mk is not None:
                kwargs["reply_markup"] = mk
        try:
            await self.mystic.edit_text(text, **kwargs)
            return True
        except Exception:
            return False

    def close(self) -> None:
        """Stop all future edits and background ticker immediately without sending a Telegram edit."""
        self._closed = True
        self._cancel_ticker()
        pending = self._pending_task
        self._pending_task = None
        if pending is not None and not pending.done():
            pending.cancel()
