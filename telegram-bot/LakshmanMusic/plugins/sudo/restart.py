#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

import asyncio
import html
import json
import os
import shutil
import sys
import time
from pathlib import Path

from pyrogram import filters

import config
from LakshmanMusic import app
from LakshmanMusic.misc import SUDOERS
from LakshmanMusic.utils.database import (
    get_active_chats,
    remove_active_chat,
    remove_active_video_chat,
)
from LakshmanMusic.utils.decorators.language import language
from LakshmanMusic.utils.font import sans_bold, small_caps
from LakshmanMusic.utils.rich_ui import edit_rich_panel, send_rich_panel

_RESTART_MARKER = Path(".restart_msg.json")


def _is_owner_or_sudo(user_id: int | None) -> bool:
    if not user_id:
        return False
    owner_id = getattr(config, "OWNER_ID", None)
    if isinstance(owner_id, (list, tuple, set)):
        if user_id in owner_id:
            return True
    elif owner_id and int(user_id) == int(owner_id):
        return True
    return user_id in SUDOERS


async def _run_cmd(cmd: list[str], cwd: str | None = None, timeout: float = 90.0) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except Exception:
            pass
        return 124, "", f"Command timed out after {int(timeout)}s"
    return (
        int(proc.returncode or 0),
        (out_b or b"").decode("utf-8", errors="replace").strip(),
        (err_b or b"").decode("utf-8", errors="replace").strip(),
    )


async def _cleanup_before_restart(*, notify_chats: bool = True) -> None:
    from LakshmanMusic.core.call import Lakshman

    chats = list(await get_active_chats())
    for x in chats:
        if notify_chats:
            try:
                await app.send_message(
                    int(x),
                    "<blockquote>"
                    f"🛠 <b>{app.mention} ɪs ʀᴇsᴛᴀʀᴛɪɴɢ</b>\n\n"
                    "• ʙᴏᴛ ɪs ʀᴇsᴛᴀʀᴛɪɴɢ ғᴏʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ / ᴜᴘᴅᴀᴛᴇ.\n"
                    "• ʏᴏᴜ ᴄᴀɴ sᴛᴀʀᴛ ᴘʟᴀʏɪɴɢ ᴀɢᴀɪɴ ɪɴ 10–15 sᴇᴄᴏɴᴅs."
                    "</blockquote>",
                )
            except Exception:
                pass
        try:
            await asyncio.wait_for(Lakshman.stop_stream_force(int(x)), timeout=2.5)
        except Exception:
            pass
        try:
            await remove_active_chat(x)
            await remove_active_video_chat(x)
        except Exception:
            pass

    try:
        from LakshmanMusic.utils.download_manager import cleanup_temp_files

        cleanup_temp_files(base_dir=".", max_age_sec=0.0, clean_root_temp=True)
    except Exception:
        for folder in ("downloads", "raw_files", "cache"):
            if os.path.exists(folder):
                shutil.rmtree(folder, ignore_errors=True)


async def _extract_status_msg_id(res: dict) -> int:
    result = res.get("result")
    if isinstance(result, dict):
        return int(result.get("message_id") or 0)
    return int(getattr(result, "id", 0) or 0)


async def notify_post_update_status() -> None:
    """After /update restarts the bot, update/send a crisp Rich confirmation in the same DM or group."""
    if not _RESTART_MARKER.exists():
        return
    try:
        data = json.loads(_RESTART_MARKER.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    try:
        _RESTART_MARKER.unlink(missing_ok=True)
    except Exception:
        pass

    chat_id = int(data.get("chat_id") or 0)
    msg_id = int(data.get("message_id") or 0)
    old_h = str(data.get("old_head") or "")[:7]
    new_h = str(data.get("new_head") or "")[:7]
    commits = str(data.get("commits") or "").strip()
    started_at = float(data.get("ts") or 0.0)
    elapsed = max(1, int(time.time() - started_at)) if started_at else 0

    if not chat_id:
        return

    rows = [
        (f"🔖 {small_caps('Revision')}", f"<code>{html.escape(old_h)}</code> → <code>{html.escape(new_h)}</code>"),
        (f"⏱ {small_caps('Boot Time')}", f"<code>{elapsed}s</code>" if elapsed else small_caps("Online")),
        (f"✨ {small_caps('Status')}", f"<b>{small_caps('Online & Ready')}</b>"),
    ]
    quote = f"📝 {html.escape(commits[:320])}" if commits else None

    if msg_id:
        res = await edit_rich_panel(
            chat_id,
            msg_id,
            title=f"✅ {sans_bold('UPDATE COMPLETE')}",
            body_html=f"<i>{small_caps('Latest code pulled and bot restarted cleanly.')}</i>",
            table_headers=[small_caps("Field"), small_caps("Value")],
            table_rows=rows,
            quote_html=quote,
            heading_level=2,
        )
        if res.get("ok"):
            return

    await send_rich_panel(
        chat_id,
        title=f"✅ {sans_bold('UPDATE COMPLETE')}",
        body_html=f"<i>{small_caps('Latest code pulled and bot restarted cleanly.')}</i>",
        table_headers=[small_caps("Field"), small_caps("Value")],
        table_rows=rows,
        quote_html=quote,
        heading_level=2,
        fallback_client=app,
    )


# ---------------- LOGS ----------------
@app.on_message(filters.command(["getlog", "logs", "getlogs"]) & SUDOERS)
@language
async def log_(client, message, _):
    try:
        await message.reply_document("log.txt")
    except Exception:
        await message.reply_text(_["server_1"])


# ---------------- UPDATE (AUTO GIT PULL + RESTART) ----------------
@app.on_message(filters.command(["update", "gitpull"]))
async def update_bot_(client, message):
    user = getattr(message, "from_user", None)
    if not _is_owner_or_sudo(getattr(user, "id", None)):
        return

    chat_id = message.chat.id
    res = await send_rich_panel(
        chat_id,
        title=f"🔄 {sans_bold('CHECKING UPDATES')}",
        body_html=f"<i>{small_caps('Fetching latest commits from GitHub...')}</i>",
        table_headers=[small_caps("Step"), small_caps("Status")],
        table_rows=[
            (f"📦 {small_caps('Repository')}", small_caps("Checking...")),
            (f"🚀 {small_caps('Restart')}", small_caps("Pending")),
        ],
        heading_level=2,
        reply_to_message_id=getattr(message, "id", None),
        fallback_client=app,
    )
    msg_id = await _extract_status_msg_id(res)

    async def _set_status(title: str, body: str, rows: list[tuple[str, str]], quote: str | None = None) -> None:
        if msg_id:
            await edit_rich_panel(
                chat_id,
                msg_id,
                title=title,
                body_html=body,
                table_headers=[small_caps("Step"), small_caps("Status")],
                table_rows=rows,
                quote_html=quote,
                heading_level=2,
            )
        else:
            await send_rich_panel(
                chat_id,
                title=title,
                body_html=body,
                table_headers=[small_caps("Step"), small_caps("Status")],
                table_rows=rows,
                quote_html=quote,
                heading_level=2,
                fallback_client=app,
            )

    rc, repo_root, err = await _run_cmd(["git", "rev-parse", "--show-toplevel"])
    if rc != 0 or not repo_root:
        return await _set_status(
            f"❌ {sans_bold('UPDATE FAILED')}",
            f"<i>{small_caps('Could not locate git repository.')}</i>",
            [(f"⚠️ {small_caps('Error')}", f"<code>{html.escape((err or 'not a git repo')[:180])}</code>")],
        )

    rc, branch, _ = await _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    branch = branch.strip() if rc == 0 and branch.strip() and branch.strip() != "HEAD" else "main"

    _, old_head, _ = await _run_cmd(["git", "rev-parse", "HEAD"], cwd=repo_root)
    old_short = (old_head or "")[:7]

    rc, fetch_out, fetch_err = await _run_cmd(["git", "fetch", "origin", branch], cwd=repo_root, timeout=60.0)
    if rc != 0:
        return await _set_status(
            f"❌ {sans_bold('FETCH FAILED')}",
            f"<i>{small_caps('Failed to fetch from origin.')}</i>",
            [
                (f"🌿 {small_caps('Branch')}", f"<code>{html.escape(branch)}</code>"),
                (f"⚠️ {small_caps('Error')}", f"<code>{html.escape((fetch_err or fetch_out)[:200])}</code>"),
            ],
        )

    rc, pull_out, pull_err = await _run_cmd(["git", "pull", "--ff-only", "origin", branch], cwd=repo_root, timeout=90.0)
    if rc != 0:
        return await _set_status(
            f"❌ {sans_bold('GIT PULL FAILED')}",
            f"<i>{small_caps('Manual conflict check needed on server.')}</i>",
            [
                (f"🌿 {small_caps('Branch')}", f"<code>{html.escape(branch)}</code>"),
                (f"🔖 {small_caps('Current')}", f"<code>{html.escape(old_short)}</code>"),
            ],
            quote=f"⚠️ {html.escape((pull_err or pull_out)[:320])}",
        )

    _, new_head, _ = await _run_cmd(["git", "rev-parse", "HEAD"], cwd=repo_root)
    new_short = (new_head or "")[:7]

    if old_head and new_head and old_head == new_head:
        _, last_log, _ = await _run_cmd(["git", "log", "-1", "--oneline"], cwd=repo_root)
        return await _set_status(
            f"✅ {sans_bold('ALREADY UP TO DATE')}",
            f"<i>{small_caps('No new commits found — bot is running the latest code.')}</i>",
            [
                (f"🌿 {small_caps('Branch')}", f"<code>{html.escape(branch)}</code>"),
                (f"🔖 {small_caps('Commit')}", f"<code>{html.escape(new_short)}</code>"),
            ],
            quote=f"📝 {html.escape(last_log[:220])}" if last_log else None,
        )

    _, commits, _ = await _run_cmd(
        ["git", "log", "--oneline", "-n", "5", f"{old_head}..{new_head}"],
        cwd=repo_root,
    )
    _, changed_files, _ = await _run_cmd(
        ["git", "diff", "--name-only", old_head, new_head],
        cwd=repo_root,
    )

    pip_status = small_caps("Not needed")
    if "requirements.txt" in (changed_files or ""):
        req_path = os.path.join(repo_root, "telegram-bot", "requirements.txt")
        if not os.path.isfile(req_path):
            req_path = os.path.join(repo_root, "requirements.txt")
        if os.path.isfile(req_path):
            await _set_status(
                f"📦 {sans_bold('INSTALLING DEPENDENCIES')}",
                f"<i>{small_caps('requirements.txt changed — updating packages...')}</i>",
                [
                    (f"🔖 {small_caps('Revision')}", f"<code>{html.escape(old_short)}</code> → <code>{html.escape(new_short)}</code>"),
                    (f"📦 {small_caps('Pip')}", small_caps("Installing...")),
                ],
                quote=f"📝 {html.escape((commits or '')[:260])}" if commits else None,
            )
            p_rc, _, _ = await _run_cmd(
                [sys.executable, "-m", "pip", "install", "-r", req_path, "-q"],
                cwd=os.path.dirname(req_path),
                timeout=180.0,
            )
            pip_status = small_caps("Updated") if p_rc == 0 else small_caps("Check logs")

    try:
        _RESTART_MARKER.write_text(
            json.dumps(
                {
                    "chat_id": int(chat_id),
                    "message_id": int(msg_id),
                    "old_head": old_head,
                    "new_head": new_head,
                    "commits": commits,
                    "ts": time.time(),
                }
            ),
            encoding="utf-8",
        )
    except Exception:
        pass

    await _set_status(
        f"🚀 {sans_bold('RESTARTING BOT')}",
        f"<i>{small_caps('Pull succeeded — rebooting now (back in ~10s)...')}</i>",
        [
            (f"🔖 {small_caps('Revision')}", f"<code>{html.escape(old_short)}</code> → <code>{html.escape(new_short)}</code>"),
            (f"📦 {small_caps('Pip')}", pip_status),
            (f"🔄 {small_caps('Restart')}", f"<b>{small_caps('In progress')}</b>"),
        ],
        quote=f"📝 {html.escape((commits or '')[:260])}" if commits else None,
    )

    await _cleanup_before_restart(notify_chats=True)
    os.execv(sys.executable, [sys.executable, "-m", "LakshmanMusic"])


# ---------------- RESTART ----------------
@app.on_message(filters.command(["restart"]))
async def restart_(_, message):
    user = getattr(message, "from_user", None)
    if not _is_owner_or_sudo(getattr(user, "id", None)):
        return
    response = await message.reply_text("ʀᴇsᴛᴀʀᴛɪɴɢ...")
    await _cleanup_before_restart(notify_chats=True)
    await response.edit(
        "» ʀᴇsᴛᴀʀᴛ ᴘʀᴏᴄᴇss sᴛᴀʀᴛᴇᴅ, ᴘʟᴇᴀsᴇ ᴡᴀɪᴛ ғᴏʀ ғᴇᴡ sᴇᴄᴏɴᴅs..."
    )
    os.execv(sys.executable, [sys.executable, "-m", "LakshmanMusic"])
