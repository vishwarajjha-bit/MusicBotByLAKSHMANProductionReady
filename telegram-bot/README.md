# LakshmanMusic Bot

A fast, ultra-lightweight, standalone Telegram Group & Channel Voice Chat Music Bot powered by **PyroFork**, **Py-TgCalls**, **MongoDB**, and a **single generic Music API** (`API_URL` + `API_KEY`) — with **Bot API 10.1–10.4 Rich Messaging**, **Live Admin API Switcher (`/admin`)**, **Smart Autoplay**, and **Join-Request Auto-DM (`/autodmpanel`)**.

## Core Features

- **Audio & Video Voice Chat Streaming** (`/play`, `/vplay`, `/cplay`, `/playforce`, `/vplayforce`, YouTube, Spotify, Deezer, Gaana, JioSaavn, Tidal, SoundCloud & Telegram media replies)
- **Bot API 10.4 Rich UI** — Rich messages with typing draft effects in DM, embedded styled buttons, clean bold typography, and graceful HTML/inline fallback
- **Live Admin & API Switcher (`/admin` / `/panel`)** — Owner & Sudo DM panel to switch `API_URL` & `API_KEY` live (zero restart, MongoDB-persisted, masked key display, auto-delete key DM) or 1-tap reset back to `.env`
- **Join-Request Auto-DM (`/autodmpanel`)** — Persistent MongoDB FIFO queue, per-`(chat_id, user_id)` cooldown guard, `1080×720` frosted-glass Pillow Welcome Card, `<blockquote>` HTML caption, and unlimited pipe-parsed custom buttons
- **Smart Autoplay** — Active API `/autoplay` endpoint with seed rotation and YouTube related fallback
- **Lazy VC Cards** — `/invite`, `/joiningcard`, and `/vccard` default OFF; background watchers stay completely stopped until enabled in ≥1 chat
- **Playback & Group Controls** — `/pause`, `/resume`, `/replay`, `/skip`, `/stop`, `/queue`, `/loop`, `/shuffle`, `/seek`, `/seekback`, `/speed`, `/sleep`, `/voteskip`, `/mplay`, `/auth`, `/settings`, `/lang`

## AWS EC2 Ubuntu Quick Start

1. Run the bootstrap script:
   ```bash
   bash deploy/aws-setup.sh
   ```
2. Edit `.env` with `API_ID`, `API_HASH`, `BOT_TOKEN`, `STRING_SESSION`, `MONGO_DB_URI`, `LOGGER_ID`, `OWNER_ID`, `API_URL`, and `API_KEY`.
3. Test once:
   ```bash
   .venv/bin/python -m LakshmanMusic
   ```
4. Enable 24/7 `systemd` service:
   ```bash
   sudo cp deploy/ondine-bot.service /etc/systemd/system/lakshman-bot.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now lakshman-bot
   ```
