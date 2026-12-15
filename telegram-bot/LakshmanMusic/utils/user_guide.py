"""
Comprehensive Normal-User Guide Generator (TXT + Pure-Python PDF).

Strictly documents ONLY listener / normal-user features and commands.
Contains ZERO admin-only, moderation, sudo, or owner-only commands.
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
    clean_name = (bot_name or "Ondine Music").strip()
    handle = f"@{bot_username.lstrip('@')}" if bot_username else "the bot"
    resolved_role = normalize_guide_role(role)

    sections: List[Tuple[str, List[str]]] = [
        (
            "1. GETTING STARTED WITH THE BOT",
            [
                f"Welcome to {clean_name} ({handle}) — your high-clarity Telegram Music Bot and full-featured Liquid-Glass Music Streaming Mini App.",
                "Whether you are listening solo in DM or enjoying songs together with friends in a Group Voice Chat, this handbook walks you through every single listener feature step by step.",
                "",
                "Essential Listener Commands:",
                "  /start",
                "    Format : /start",
                "    What it does : Opens the welcome dashboard in DM with quick buttons to launch the Ondine Music Mini App, add the bot to your group, switch bot language, or open Help & Commands.",
                "",
                "  /help",
                "    Format : /help",
                "    What it does : Opens the interactive Help & Commands menu in DM, including the button to download this full User Guide in both TXT and PDF formats anytime.",
                "",
                "  /lang",
                "    Format : /lang",
                "    What it does : Switches the bot's chat language into your native language (English, Hindi / हिन्दी, Bengali / বাংলা, and more) so every menu and reply feels natural.",
                "",
                "  /ping",
                "    Format : /ping",
                "    What it does : Checks whether the bot is online and displays live response speed.",
                "",
                "  /stats",
                "    Format : /stats",
                "    What it does : Shows fun listening highlights across the bot.",
            ],
        ),
        (
            "2. PLAYING MUSIC IN GROUP VOICE CHAT (/play)",
            [
                "Start or join an active Voice Chat in your Telegram group, then send any of these formats directly in the group chat:",
                "",
                "  A) Play by Song Name & Artist (Recommended)",
                "    Format  : /play <song name> [artist name]",
                "    Example : /play Kesariya Arijit Singh",
                "    Example : /play Blinding Lights The Weeknd",
                "    Result  : Searches and streams the best matching audio straight into the Voice Chat. If a song is already playing, your track is neatly placed in the upcoming queue.",
                "",
                "  B) Play via Direct Link",
                "    Format  : /play <YouTube / Spotify / Apple Music / SoundCloud / Instagram / Facebook URL>",
                "    Example : /play https://youtu.be/BddP6PYo2gs",
                "    Example : /play https://open.spotify.com/track/...",
                "    Result  : Recognizes tracks, albums, playlists, and social links and queues them cleanly with a live quoted 0% to 100% loading bar.",
                "",
                "  C) Play a Telegram Audio File, Voice Note, or Audio Document",
                "    Format  : Reply to any audio file, voice note, or audio document in the group with /play",
                "    Result  : Downloads with a live quoted 0% to 100% transfer bar (speed, size & ETA) and streams that exact file straight into the Voice Chat.",
                "",
                "  D) Queue an Entire Shared Ondine Playlist",
                "    Format  : /play <Ondine shared playlist link>",
                "    Example : /play https://t.me/YourBot?start=pl_abc123",
                "    Result  : Group Admins can queue every track from a Personal Custom Playlist, My Recents (10), or Group Recents (15) straight into the Voice Chat queue (visible in both /queue and the Mini App Queue). Regular members can tap the Share/Open link anytime to play the full playlist natively in Mini App Personal Mode.",
                "",
                "  E) Tap Any Track Title for Instant DM Track Info",
                "    What it does : Tap the blue clickable song title on any group Now Playing card to open Bot DM with full track metadata (title, duration, views, channel, publish date, and direct YouTube watch link).",
                "",
                "  F) 1-Tap Mood Radio (/radio)",
                "    Format  : /radio   or   /radio <lofi | romantic | party | punjabi | sad | chill | workout>",
                "    Example : /radio lofi",
                "    Result  : Opens interactive 1-tap Mood Radio stations, enables Smart Autoplay automatically, plays a fresh station track, and queues matching songs seamlessly.",
            ],
        ),
        (
            "3. PLAYING MUSIC VIDEOS IN GROUP VIDEO CHAT (/vplay)",
            [
                "Want crisp video alongside high-clarity audio inside your group's Video Chat?",
                "",
                "  A) Play Video by Title or Link",
                "    Format  : /vplay <song or video name / URL>",
                "    Example : /vplay Chaleya Jawan Official Video",
                "    Example : /vplay https://youtu.be/VAdGW7QDJiU",
                "    Result  : Streams synchronized video and audio directly in the group Video Chat with a live quoted 0% to 100% progress bar.",
                "",
                "  B) Play a Telegram Video File, Video Note, or Video Document",
                "    Format  : Reply to any video message, round video note, or video file in the group with /vplay",
                "    Result  : Downloads reliably with automatic retry and streams that exact Telegram video directly into the Video Chat.",
                "",
                "  C) Smart Video & Audio Autoplay",
                "    What it does : When Autoplay is ON and you play a track with /vplay, every following Autoplay track continues automatically in video format. Playing an audio track via /play switches Autoplay smoothly back to audio format.",
            ],
        ),
        (
            "4. QUEUE, COMMUNITY VOTE-SKIP & GROUP WRAPPED CARDS",
            [
                "Every group member can participate in the listening session with these interactive commands:",
                "",
                "  /queue",
                "    Format : /queue",
                "    What it does : Displays the currently playing track plus the full upcoming queue and who requested each song.",
                "",
                "  /recents",
                "    Format : /recents",
                "    What it does : Opens your personal auto-saved Recents playlist (automatically stores your last 10 requested songs across groups and Mini App; oldest track rolls off automatically when full), with 1-tap Play All and Share Link buttons.",
                "",
                "  /grouprecents",
                "    Format : /grouprecents",
                "    What it does : Opens this group's automatic Group Recents playlist (stores the last 15 songs played in the group, rolling off oldest tracks automatically). Every member can view, tap Share, and play it natively in Mini App Personal Mode; only Group Admins can queue full playlists directly into the group Voice Chat.",
                "",
                "  /playlist",
                "    Format : /playlist   |   /playlist create <name>   |   /playlist add <name>   |   /playlist delete <name>",
                "    What it does : Manage your personal cloud-synced playlists right from Telegram — accessible from any device and shareable with any group.",
                "",
                "  /voteskip",
                "    Format : /voteskip",
                "    What it does : Lets regular group members vote together to move to the next song without waiting for anyone else. Once enough listeners tap the Vote button, the track advances automatically.",
                "",
                "  /topsongs [all]",
                "    Format : /topsongs   (Weekly)   or   /topsongs all   (All-Time)",
                "    What it does : Displays the most-played songs in your group with play counts.",
                "",
                "  /toplisteners [all]",
                "    Format : /toplisteners   (Weekly)   or   /toplisteners all   (All-Time)",
                "    What it does : Shows the top DJs and most active listeners in your group.",
                "",
                "  /wrapped  or  /wrappedcard  or  /topgroup [all]",
                "    Format : /wrapped   (Last 7 Days)   or   /wrapped all   (All-Time)",
                "    What it does : Generates and sends a High-Quality HD Photo Card featuring your group's Total Plays, Unique Tracks, Active DJs, Total Airtime, Top Listeners Leaderboard, and Top Songs — cleanly supporting stylized Unicode names and native scripts.",
            ],
        ),
        (
            "5. ONDINE MUSIC MINI APP — PERSONAL STREAMING MODE (DM)",
            [
                "Open the Ondine Music Mini App directly from the bot's DM to unlock a complete frosted liquid-glass music streaming experience right inside Telegram:",
                "",
                "  A) Home Discovery & Curated Mood Shelves:",
                "    - Category Quick-Filter Bar : Jump instantly between All, New 2025-26 Releases, Love & Romance, Trending Now, Bollywood Chill & Lo-Fi, Midnight Drive & Punjabi, Party & Dance Floor, and Global Top Hits.",
                "    - Live Search & Direct Links : Type any song name, artist, movie, or paste a music link in the search bar to stream immediately.",
                "",
                "  B) Cross-Device Cloud Crate (4 Tabs: Saved, Playlists, My Recents, Group Recents):",
                "    - Saved Tab (Cross-Device & 1-Tap Save) : Tap the 'Save' button on any group Now Playing card — or tap the Heart icon anywhere in the Mini App — to bookmark your favorite songs into your personal cloud Saved tab across all your devices (up to 200 tracks, zero group spam).",
                "    - Playlists Tab (Cross-Device Custom Playlists) : Open the Crate -> Playlists tab, enter a custom name, and tap Create. Every custom playlist syncs live to the cloud so you can access it from any phone or computer logged into your Telegram account.",
                "    - My Recents Tab (Max 10 Overall + Per-Group Personal Requests) : Every song you manually play or request in any group is saved automatically to your personal My Recents list (up to 10 tracks, oldest rolls off automatically), plus you can browse your per-group requested songs separately inside the My Recents tab.",
                "    - Group Recents Tab (Max 15 Per Group) : Each group keeps its own automatic Group Recents playlist (last 15 songs played in that group). Every member can browse, tap Share, and play it natively in Personal Mode; Group Admins can also queue the entire playlist into Voice Chat.",
                "    - 1-Tap Share -> /play <link> : Tap the Share button on any Personal Custom Playlist, My Recents, or Group Recents to generate a shareable link that works across groups and Personal Mode.",
                "    - Add Any Song Anywhere : Tap the Add-to-Playlist icon on any song card in Home, Search, Soundstage, or Crate to place it into any of your personal playlists.",
                "",
                "  C) Smart Seamless Autoplay & Lock-Screen Controls:",
                "    - Uninterrupted Autoplay : When a song finishes (or if a source is temporarily unavailable), Ondine automatically transitions to the next matching track without breaking your flow (autoplay tracks stay clean and never clutter your personal My Recents).",
                "    - Lock-Screen & Notification Player : Control Play, Pause, Next, Previous, and Seek straight from your phone's lock screen, notification shade, or Bluetooth earbuds.",
            ],
        ),
        (
            "6. ONDINE MINI APP — GROUP VOICE CHAT COMPANION",
            [
                "Tap the Mini App button on any group's Now Playing card to enter Live Group VC Companion Mode:",
                "",
                "  - Real-Time Sync & Live Listeners : See the currently playing Voice Chat track, live human listener count, high-resolution artwork, live progress bar, active Audio FX badge, and Sleep Timer countdown in sync with everyone in the group.",
                "  - 1-Tap Save from Group Now Playing : Tap the 'Save' button right on the Telegram group's Now Playing card to save or unsave the live song straight into your personal Mini App Saved tab with a private toast confirmation.",
                "  - Instant Queue Visibility : Search any song inside the Mini App and add it straight into the group's Voice Chat queue — queued songs appear immediately in the live queue (with a subtle 'Preparing...' status while downloading in the background), and Group Admins can also queue full playlists directly into Voice Chat.",
                "  - Live Queue & Position Tracker : See upcoming songs in real time and know exactly how many tracks are ahead of your request.",
            ],
        ),
        (
            "7. LIVE TIME-SYNCED LYRICS, PRIVATE DM LYRICS & RESONANCE POND",
            [
                "Sing along effortlessly without leaving Telegram — and without spamming the group chat:",
                "",
                "  - Now Playing 'Save' & 'Lyrics' Row : Every group Now Playing card features side-by-side 'Save' (instant private bookmark to your Mini App Saved tab) and 'Lyrics' (clean lyrics delivered straight to your Bot DM with zero group clutter).",
                "  - Optional Bot DM Permission (Mini App Crate) : Tap 'Allow Bot DM' inside the Mini App Crate tab to grant Telegram's official direct-message consent popup once so DM lyrics arrive instantly every time.",
                "  - Inline Stage Toggle & Dedicated Lyrics Tab : On the Soundstage screen, switch between Cover Art and Time-Synced Lyrics in one tap, or open the full Lyrics tab with the Liquid Resonance Pond.",
                "  - Tap-to-Seek & Live Sync : Tap any lyric line in Personal Mode to jump directly to that moment, or follow live synced lyrics together in Group VC Mode.",
            ],
        ),
        (
            "8. ACOUSTIC EQUALIZER, SPATIAL PROFILES & HAPTICS",
            [
                "Customize your listening acoustics inside Personal Listening Mode:",
                "",
                "  - 5-Band Equalizer : Adjust Sub/Bass, Low-Mid, Mid, Presence, and Air bands in real time.",
                "  - Instant Presets : Switch between Flat, Bass, Vocal, Night, and Acoustic sound curves, or save your own custom blend.",
                "  - Spatial Audio Profiles : Choose Pure Stereo, Glass Hall, or Warm Analog for richer depth on headphones and speakers.",
                "  - Tactile Haptics : Subtle, refined vibration feedback across likes, scrubbing, tab switches, and playback actions.",
                "  - About Studio Corner : Tap the info button in the top corner of the Mini App to explore the progressive scroll-reveal story behind Ondine.",
            ],
        ),
        (
            "9. VOICE CHAT INVITE, JOINING & SESSION CARDS",
            [
                "Stay connected with friends inside your group's active Voice Chat automatically:",
                "",
                "  A) Voice Chat Invite Cards:",
                "    - When someone invites a friend to join an active Group Voice Chat, the bot posts a clean framed invitation card tagging them so they get notified right away.",
                "    - The moment they join the Voice Chat, the invitation card cleans itself up automatically to keep the group chat neat.",
                "",
                "  B) Voice Chat Joining Cards (Optional — OFF by Default):",
                "    - When enabled in a group, whenever a member joins an active Voice Chat, the bot posts a sleek Joining Card displaying who joined and the group name, paired with 1-tap 'Join VC' and 'Add Me' buttons (auto-cleans after 10 seconds).",
                "",
                "  C) Voice Chat Start & End Summary Cards (Optional — OFF by Default):",
                "    - When enabled in a group, starting a Voice Chat posts a welcome Start Card displaying who started the Voice Chat and a 1-tap 'Join VC' button, and ending the Voice Chat posts a Session Summary Card showing who ended it, total VC duration, and songs played.",
                "    - Both Start and End cards auto-delete cleanly after 10 seconds to keep your group chat clutter-free.",
            ],
        ),
        (
            "10. QUICK TIPS FOR THE BEST LISTENING EXPERIENCE",
            [
                "  1. Make sure a Voice Chat is open in your group before sending /play or /vplay.",
                "  2. Add the artist name for popular titles (example: /play Tum Hi Ho Arijit Singh) for instant accuracy.",
                "  3. Reply directly to any Telegram audio, voice note, or video in chat with /play or /vplay to stream it.",
                "  4. Love a song playing in a group Voice Chat? Tap the 'Save' button right on the Now Playing card to bookmark it straight into your Mini App Saved tab across all devices.",
                "  5. Want private streaming with Saved Tracks, Custom Playlists, My Recents, Group Recents, Equalizer, and Lock-Screen controls? Open the Mini App from the bot's DM.",
                "  6. Use /lang in DM or your group to switch the bot into Hindi (हिन्दी), Bengali (বাংলা), or English anytime — Now Playing thumbnails and HD Wrapped cards render all Indic and international scripts crisply.",
                "  7. Run /wrapped in your group to get a shareable HD Music Wrapped Photo Card of your top DJs and songs.",
                "  8. Tap the clickable blue track title on any group Now Playing card to inspect full YouTube details and links privately in Bot DM.",
                "  9. Run /qlcard in your group to view the realtime Group Music Quiz HD Leaderboard.",
            ],
        ),
    ]

    if resolved_role in ("sudo", "owner"):
        sections.extend(
            [
                (
                    "11. GROUP VC ADMIN, AUDIO FX & SLEEP TIMER CONTROLS",
                    [
                        "Playback, Live Audio FX, Sleep Timer, and Group Management commands for Group Admins & Sudoers (prefix 'c' for linked channel play):",
                        "",
                        "  Playback & Queue Control:",
                        "    /pause  |  /resume  |  /replay  |  /skip  |  /stop  |  /end",
                        "    /seek <seconds>  |  /seekback <seconds>  |  /speed",
                        "    /loop [1-10 | off]  |  /shuffle  |  /playforce  |  /vplayforce",
                        "    /cplay <song>  |  /channelplay <username/id | disable>  |  /playmode",
                        "    Auto-Clean : Queue messages and active Now Playing cards stay visible (and repost cleanly on Pause, Resume, and Replay), while ephemeral status replies auto-delete after 18s.",
                        "",
                        "  Live VC Audio FX Studio & Sleep Timer:",
                        "    /fx  - Opens interactive Live VC Audio FX Studio",
                        "    /slowed  |  /bass  |  /nightcore  |  /8d  |  /normal",
                        "    /sleep [15m | 30m | 1h | 5songs | off]  - Auto-stop VC timer",
                        "",
                        "  Group Auth, Moderation & Toggles:",
                        "    /auth <user>  |  /unauth <user>  |  /authusers",
                        "    /queuelimit [1-25 | off]  - Cap max upcoming songs per user (applies to members & admins)",
                        "    /dplay [on | off]  - Allow or block duplicate songs already playing or in queue",
                        "    /voteskip on | off  - Toggle community vote-skip",
                        "    /wrapped auto on | off  - Toggle weekly auto-wrapped cards",
                        "    /invite on | off  - Toggle auto VC invite box",
                        "    /joiningcard [on | off]  - Toggle VC Joining Card per group (auto-deletes after 10s; OFF by default)",
                        "    /vccard [on | off]  - Toggle VC Start & End Summary Cards per group (shows real Started By / Ended By admin name, auto-deletes after 10s; OFF by default; controlled strictly by Group Admins & Bot Owner)",
                        "    /mplay [on | off]  - Enable or disable music playback (/play & /vplay) in a group (strictly requires CanChangeInfo admin permission; shows a quoted notice with the admin who turned it off while keeping VC, Joining & Invite cards active)",
                        "    /quiz [on | off | now]  - Toggle daily automated Group Music Quizzes or launch a live audio-clip quiz round immediately",
                        "    Smart Assistant Auto-Unban : If the assistant is banned in a group where the bot holds Ban Users permission, the bot silently unbans & rejoins the assistant automatically instead of showing an error.",
                        "    /settings (includes unified Group Features & VC Cards 1-tap toggle panel)  |  /reload  |  /reboot",
                    ],
                ),
                (
                    "12. SUDO MODERATION, BROADCAST & SYSTEM CONTROLS",
                    [
                        "Restricted strictly to Sudoers & Bot Owner:",
                        "",
                        "  Chat & User Restrictions:",
                        "    /blacklistchat <chat_id>  |  /whitelistchat <chat_id>  |  /blacklistedchats",
                        "    /block <user>  |  /unblock <user>  |  /blockedusers",
                        "    /gban <user>  |  /ungban <user>  |  /gbannedusers",
                        "",
                        "  Broadcast & Active Voice/Video Chats:",
                        "    /broadcast <text or reply> [-user | -group | -pin | -quoted | -normal]",
                        "    /ac  |  /activevoice  |  /activevideo",
                        "    /autoend [enable | disable | 30s | 2m | 5m]  - Empty-VC auto-leave timer",
                        "    /autoleave [enable | disable]  - Idle assistant auto-leave",
                        "",
                        "  System Diagnostics & Startup Intro:",
                        "    /setstart [emoji | reply sticker | off | default]  - Change or turn off the 3-second /start startup emoji, Premium custom emoji, or sticker splash",
                        "    /clean  - View disk usage & clean downloads/cache/temp",
                        "    /logs  |  /logger [enable | disable]  |  /maintenance [enable | disable]",
                        "    /speedtest  |  /sudolist  |  /restart (restarts the bot cleanly and clears temp cache)",
                    ],
                ),
            ]
        )

    if resolved_role == "owner":
        sections.append(
            (
                "13. OWNER MANAGEMENT & LINK BUTTONS",
                [
                    "Owner-exclusive Sudo management & DM button links:",
                    "",
                    "  Sudo Management (Owner Only):",
                    "    /addsudo <user/id/reply>  - Grant Sudo access",
                    "    /delsudo <user/id/reply>  (or /rmsudo)  - Revoke Sudo access",
                    "    /sudolist  - View the current Sudo users list",
                    "",
                    "  External Button Links (Sudoers, DM Only):",
                    "    /links  (or /setlinks)  - Open interactive DM link buttons menu",
                    "    /setupdates <Title | url | @username | off>  - Set Updates button (customizable name)",
                    "    /setcustom <Title | url | @username | off>  - Set Custom Link button (customizable name)",
                    "    /setsupport <url | @username | off>  - Set Support button link (fixed button name)",
                    "    Log Channel Cards : Automatic New/Left Group notifications with clickable actor and group buttons.",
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
            "Complete User, Group Admin & Sudo Moderation Reference",
            "Sudo Guide",
        )
    return (
        "COMPLETE USER GUIDE",
        "How to Play Music, Videos, Live Lyrics & Use the Mini App",
        "User Guide",
    )


def build_user_guide_text(
    bot_name: str = "Ondine Music",
    bot_username: str = "",
    role: str = "user",
) -> str:
    """Return a clean, readable UTF-8 plain-text guide filtered strictly by role ('user' | 'sudo' | 'owner')."""
    clean_name = (bot_name or "Ondine Music").strip()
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
    bot_name: str = "Ondine Music",
    bot_username: str = "",
    role: str = "user",
) -> bytes:
    """Generate a clean, multi-page %PDF-1.4 document filtered by role ('user' | 'sudo' | 'owner')."""
    clean_name = _ascii_safe((bot_name or "Ondine Music").strip()) or "Ondine Music"
    handle = f"@{_ascii_safe(bot_username.lstrip('@'))}" if bot_username else ""
    sections = _build_guide_sections(clean_name, bot_username, role=role)
    title_label, subtitle_label, footer_label = _guide_meta(role)

    # Represent layout items as tuples: (kind, text)
    # kind in {"title", "subtitle", "rule", "heading", "body", "code", "spacer"}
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
                stripped.startswith(("/", "Format", "Example", "What it does", "Result"))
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

    # Paginate into content streams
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
        # Avoid orphaned section headings near bottom of page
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

    # Add footer with page numbers to every page
    for idx, ops in enumerate(pages, start=1):
        footer = f"{clean_name} {footer_label}  |  Page {idx} of {total_pages}"
        ops.append("0.84 0.88 0.92 RG 0.5 w")
        ops.append(f"{_MARGIN_X} 38 m {_PAGE_WIDTH - _MARGIN_X} 38 l S")
        ops.append("0.45 0.51 0.59 rg")
        ops.append(f"BT /F1 8.5 Tf {_MARGIN_X} 26 Td ({_pdf_escape(footer)}) Tj ET")

    # Assemble valid PDF 1.4 binary with exact xref byte offsets
    # Object numbering:
    # 1: Catalog
    # 2: Pages
    # 3: Font F1 (Helvetica)
    # 4: Font F2 (Helvetica-Bold)
    # 5: Font F3 (Courier)
    # Then for each page i (0..N-1):
    #   page_obj_id = 6 + i * 2
    #   content_obj_id = 7 + i * 2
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
