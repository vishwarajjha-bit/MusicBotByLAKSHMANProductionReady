"""
Role-based Guide Generator (TXT + Pure-Python PDF) for LakshmanMusic.

Zero external dependencies required — builds valid multi-page PDF 1.4 directly in memory.
"""

from __future__ import annotations

import io
import textwrap
from typing import List, Tuple

_PAGE_WIDTH = 595   # A4 portrait width in pt
_PAGE_HEIGHT = 842  # A4 portrait height in pt
_MARGIN_X = 50
_MARGIN_TOP = 58
_MARGIN_BOTTOM = 54


VALID_GUIDE_ROLES = ("user", "sudo", "owner")


def normalize_guide_role(role: str | None) -> str:
    clean = str(role or "user").strip().lower()
    return clean if clean in VALID_GUIDE_ROLES else "user"


def resolve_guide_role(user_id: int | None, owner_id: int | None, sudoers) -> str:
    """Resolve guide edition strictly as 'owner', 'sudo', or 'user'."""
    if not user_id:
        return "user"
    if owner_id is not None and int(user_id) == int(owner_id):
        return "owner"
    if sudoers and user_id in sudoers:
        return "sudo"
    return "user"


def _build_guide_sections(
    bot_name: str, bot_username: str, role: str = "user"
) -> List[Tuple[str, List[str]]]:
    clean_name = (bot_name or "LakshmanMusic").strip()
    handle = f"@{bot_username.lstrip('@')}" if bot_username else "the bot"
    resolved_role = normalize_guide_role(role)

    sections: List[Tuple[str, List[str]]] = [
        (
            "1. GETTING STARTED",
            [
                f"Welcome to {clean_name} ({handle}) - a fast, lightweight Telegram Group & Channel Voice Chat Music Bot.",
                "",
                "Essential Commands:",
                "  /start  - Open the rich interactive DM welcome menu",
                "  /help   - Open Help & Commands menu and download this TXT/PDF guide",
                "  /lang   - Switch bot language",
                "  /ping   - Check bot latency, uptime and status",
                "  /stats  - View global bot statistics",
            ],
        ),
        (
            "2. PLAYING MUSIC & VIDEO IN VOICE CHAT",
            [
                "Start or join a Voice Chat in your Telegram group, then use:",
                "  /play <song name or URL>        - Stream audio in Voice Chat",
                "  /vplay <song or video URL>      - Stream video in Video Chat",
                "  /cplay / /cvplay                - Stream in a linked channel Voice Chat",
                "  /playforce / /vplayforce        - Force-play immediately (Admin)",
                "  Reply to audio/voice/video with /play or /vplay to stream Telegram media.",
                "",
                "Supported Platforms: YouTube, Spotify, Deezer, Gaana, JioSaavn, Tidal, SoundCloud, and Telegram media.",
                "Now Playing quick actions include Live DM Lyrics (no group spam) and Search Again.",
            ],
        ),
        (
            "3. PLAYBACK CONTROLS & COMMUNITY TOOLS",
            [
                "  /pause | /resume | /replay      - Pause, resume, or restart current track from 00:00",
                "  /skip | /stop (/end)            - Skip track or stop playback & clear queue",
                "  /queue                          - Show current track and upcoming queue",
                "  /loop [1-10 | enable | disable] - Loop current track",
                "  /shuffle                        - Shuffle upcoming queued tracks",
                "  /seek <sec> | /seekback <sec>   - Seek forward or backward",
                "  /speed                          - Change playback speed (0.5x - 2.0x)",
                "  /sleep [15m | 30m | 1h | 5songs | off] - Voice Chat sleep timer",
                "  /voteskip                       - Community vote-skip for all members",
                "  /settings                       - Unified group settings panel",
                "  /auth | /unauth | /authusers    - Manage authorized music controllers",
                "  /mplay [on | off]               - Enable or disable music playback in group",
                "  /invite | /joiningcard | /vccard [on | off] - Optional VC cards (default OFF)",
                "  /reload | /reboot               - Refresh admin cache or reset group player",
            ],
        ),
    ]

    if resolved_role in ("sudo", "owner"):
        sections.append(
            (
                "4. SUDO & ADMIN DM PANEL",
                [
                    "Run these commands in private DM with the bot:",
                    "  /admin (or /panel)  - Open unified Rich DM Admin Panel",
                    "    * Set New API     - Switch Music API URL & Key live (zero restart, auto-deletes raw key DM)",
                    "    * Reset API       - 1-tap reset back to default .env API settings",
                    "    * Dashboard Video - Upload MP4/GIF hero video for Admin Dashboard & optional /start",
                    "    * Live Active VCs - Inspect listeners, track, queue & force-stop any active VC remotely",
                    "    * Joined Groups   - Browse public/private groups & generate fresh direct join links",
                    "  /ownergroups | /mygroups | /groupspanel - Joined groups panel & direct invite generator",
                    "  /autodmpanel        - Manage Join-Request Auto-DM & 1080x720 Welcome Card",
                    "    * Toggle Auto-DM ON/OFF, choose cooldown (Off / 15m / 1h / 6h / 24h)",
                    "    * Add/delete unlimited custom link buttons: Title | URL | primary/success/danger",
                    "  /links | /setupdates | /setsupport | /setcustom - Manage DM /start links",
                    "  /setstart           - Change or disable 3s /start intro emoji/sticker",
                    "  /ac | /activevoice | /activevideo | /autoend | /autoleave",
                    "  /blacklistchat | /whitelistchat | /block | /unblock | /gban | /ungban",
                    "  /clean | /logs | /logger | /maintenance | /speedtest | /restart",
                ],
            )
        )

    if resolved_role == "owner":
        sections.append(
            (
                "5. OWNER-ONLY CONTROLS",
                [
                    "  /addsudo <user>     - Grant sudo access (Owner only)",
                    "  /delsudo <user>     - Remove sudo access (Owner only)",
                    "  /sudolist           - View sudo users list",
                ],
            )
        )

    return sections


def _guide_meta(role: str) -> Tuple[str, str, str]:
    resolved = normalize_guide_role(role)
    if resolved == "owner":
        return (
            "OWNER COMPLETE CONTROL HANDBOOK",
            "Complete User, Group Admin, Sudo & Owner Reference",
            "Owner Guide",
        )
    if resolved == "sudo":
        return (
            "SUDO & ADMIN COMPLETE GUIDE",
            "Complete User, Group Admin & Sudo Reference",
            "Sudo Guide",
        )
    return (
        "COMPLETE USER GUIDE",
        "How to Play Music, Videos, Live Lyrics & Group Controls",
        "User Guide",
    )


def build_user_guide_text(
    bot_name: str = "LakshmanMusic",
    bot_username: str = "",
    role: str = "user",
) -> str:
    """Return a clean, readable UTF-8 plain-text guide filtered strictly by role ('user' | 'sudo' | 'owner')."""
    clean_name = (bot_name or "LakshmanMusic").strip()
    handle = f"@{bot_username.lstrip('@')}" if bot_username else ""
    header_sub = f"{clean_name} ({handle})" if handle else clean_name
    title_label, subtitle_label, _ = _guide_meta(role)

    lines: List[str] = [
        "=" * 72,
        f"  {header_sub.upper()} — {title_label}",
        f"  {subtitle_label}",
        "=" * 72,
        "",
    ]

    for heading, body in _build_guide_sections(clean_name, bot_username, role=role):
        lines.append(heading)
        lines.append("-" * len(heading))
        lines.extend(body)
        lines.append("")

    lines.extend(
        [
            "=" * 72,
            f"  Enjoy seamless listening with {clean_name}!",
            "=" * 72,
            "",
        ]
    )
    return "\n".join(lines)


def _ascii_safe(text: str) -> str:
    """Transliterate common typographic punctuation to WinAnsi/ASCII-safe PDF strings."""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2026": "...",
        "\u00b7": "|",
    }
    out = text
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    return out.encode("latin-1", errors="ignore").decode("latin-1")


def _pdf_escape(text: str) -> str:
    safe = _ascii_safe(text)
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_user_guide_pdf(
    bot_name: str = "LakshmanMusic",
    bot_username: str = "",
    role: str = "user",
) -> bytes:
    """Generate a clean, multi-page %PDF-1.4 document filtered by role ('user' | 'sudo' | 'owner')."""
    clean_name = _ascii_safe((bot_name or "LakshmanMusic").strip()) or "LakshmanMusic"
    handle = f"@{_ascii_safe(bot_username.lstrip('@'))}" if bot_username else ""
    sections = _build_guide_sections(clean_name, bot_username, role=role)
    title_label, subtitle_label, footer_label = _guide_meta(role)

    items: List[Tuple[str, str]] = [
        ("title", f"{clean_name} - {title_label.title()}"),
        (
            "subtitle",
            f"{subtitle_label} | {clean_name} ({handle})"
            if handle
            else f"{subtitle_label} | {clean_name}",
        ),
        ("rule", ""),
        ("spacer", ""),
    ]

    for heading, body_lines in sections:
        items.append(("heading", heading))
        for raw_line in body_lines:
            if not raw_line.strip():
                items.append(("spacer", ""))
                continue
            stripped = raw_line.lstrip()
            indent_len = len(raw_line) - len(stripped)
            is_cmd = (
                stripped.startswith(("/", "*", "Format", "Example", "What it does", "Result"))
                and indent_len >= 2
            )
            wrap_width = 78 if is_cmd else 86
            prefix = "  " if indent_len >= 4 else (" " if indent_len >= 2 else "")
            wrapped = textwrap.wrap(
                stripped,
                width=wrap_width,
                subsequent_indent="  " if stripped.startswith(("-", "1.", "2.", "3.", "4.", "5.")) else "",
            ) or [stripped]
            for seg in wrapped:
                items.append(("code" if is_cmd else "body", f"{prefix}{seg}"))
        items.append(("spacer", ""))

    pages: List[List[str]] = []
    current_ops: List[str] = []
    y = _PAGE_HEIGHT - _MARGIN_TOP

    def start_new_page() -> None:
        nonlocal current_ops, y
        if current_ops:
            pages.append(current_ops)
        current_ops = []
        y = _PAGE_HEIGHT - _MARGIN_TOP

    line_heights = {
        "title": 24,
        "subtitle": 16,
        "rule": 12,
        "heading": 22,
        "body": 14,
        "code": 13.5,
        "spacer": 7,
    }

    for kind, text in items:
        needed = line_heights[kind]
        if kind == "heading" and y - (needed + 42) < _MARGIN_BOTTOM:
            start_new_page()
        elif y - needed < _MARGIN_BOTTOM:
            start_new_page()

        if kind == "title":
            current_ops.append("0.07 0.14 0.28 rg")
            current_ops.append(f"BT /F2 18 Tf {_MARGIN_X} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")
            y -= needed
        elif kind == "subtitle":
            current_ops.append("0.32 0.39 0.48 rg")
            current_ops.append(f"BT /F1 10.5 Tf {_MARGIN_X} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")
            y -= needed
        elif kind == "rule":
            current_ops.append("0.18 0.56 0.85 RG 1.2 w")
            current_ops.append(
                f"{_MARGIN_X} {y + 4:.1f} m {_PAGE_WIDTH - _MARGIN_X} {y + 4:.1f} l S"
            )
            y -= needed
        elif kind == "heading":
            y -= 4
            current_ops.append("0.08 0.34 0.62 rg")
            current_ops.append(f"BT /F2 12.5 Tf {_MARGIN_X} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")
            current_ops.append("0.80 0.87 0.94 RG 0.6 w")
            current_ops.append(
                f"{_MARGIN_X} {y - 3:.1f} m {_PAGE_WIDTH - _MARGIN_X} {y - 3:.1f} l S"
            )
            y -= needed
        elif kind == "code":
            current_ops.append("0.11 0.16 0.24 rg")
            current_ops.append(
                f"BT /F3 9.2 Tf {_MARGIN_X + 8} {y:.1f} Td ({_pdf_escape(text)}) Tj ET"
            )
            y -= needed
        elif kind == "body":
            current_ops.append("0.16 0.20 0.26 rg")
            current_ops.append(f"BT /F1 10 Tf {_MARGIN_X} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")
            y -= needed
        else:
            y -= needed

    if current_ops:
        pages.append(current_ops)

    total_pages = max(1, len(pages))
    if not pages:
        pages = [[f"BT /F1 11 Tf {_MARGIN_X} 750 Td ({_pdf_escape(clean_name)}) Tj ET"]]

    for idx, ops in enumerate(pages, start=1):
        footer = f"{clean_name} {footer_label}  |  Page {idx} of {total_pages}"
        ops.append("0.84 0.88 0.92 RG 0.5 w")
        ops.append(f"{_MARGIN_X} 38 m {_PAGE_WIDTH - _MARGIN_X} 38 l S")
        ops.append("0.45 0.51 0.59 rg")
        ops.append(f"BT /F1 8.5 Tf {_MARGIN_X} 26 Td ({_pdf_escape(footer)}) Tj ET")

    objects: List[Tuple[int, bytes]] = []
    page_ids = [6 + i * 2 for i in range(len(pages))]
    kids_ref = " ".join(f"{pid} 0 R" for pid in page_ids)

    objects.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    objects.append((2, f"<< /Type /Pages /Kids [{kids_ref}] /Count {len(pages)} >>".encode("ascii")))
    objects.append((3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
    objects.append((4, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"))
    objects.append((5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"))

    for i, ops in enumerate(pages):
        page_id = 6 + i * 2
        content_id = 7 + i * 2
        stream_bytes = ("\n".join(ops) + "\n").encode("latin-1", errors="ignore")
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_WIDTH} {_PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream"
        )
        objects.append((page_id, page_dict))
        objects.append((content_id, content_obj))

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}

    for obj_id, body in objects:
        offsets[obj_id] = buf.tell()
        buf.write(f"{obj_id} 0 obj\n".encode("ascii"))
        buf.write(body)
        buf.write(b"\nendobj\n")

    xref_pos = buf.tell()
    max_obj = max(offsets.keys())
    buf.write(f"xref\n0 {max_obj + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for obj_id in range(1, max_obj + 1):
        buf.write(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))

    buf.write(
        (
            f"trailer\n<< /Size {max_obj + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return buf.getvalue()
