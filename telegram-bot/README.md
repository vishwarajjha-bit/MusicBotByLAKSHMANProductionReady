# LakshmanMusic Bot

A fast, production-ready Telegram Group & Channel Voice Chat Music Bot powered by **PyroFork**, **Py-TgCalls**, **MongoDB**, a **Single Clean Music API** (`API_URL` + `API_KEY`), and optional live **Web Mini App** synchronization.

## Features

- **Audio & Video Voice Chat Streaming** (`/play`, `/vplay`, `/cplay`, `/playforce`, `/vplayforce`, Telegram media reply playback, Mood Radio)
- **Single Music API Architecture** — Clean `.env`-driven `API_URL` and `API_KEY` with zero hardcoded URLs or tokens
- **Live VC Controls & Audio FX** — `/pause`, `/resume`, `/skip`, `/stop`, `/seek`, `/speed`, `/loop`, `/shuffle`, `/fx`, `/slowed`, `/bass`, `/nightcore`, `/8d`, `/sleep`, `/voteskip`
- **Cross-Device Cloud Sync** — Saved Tracks, Custom Playlists, My Recents, and Group Recents synced with the Web Mini App via MongoDB
- **Standard Owner & Sudo Controls** — `/addsudo`, `/delsudo`, `/sudolist`, `/broadcast`, `/links`, `/ac`, `/activevoice`, `/activevideo`, `/clean`, `/logs`, `/restart`
- **Multi-Language Support** — English, Hindi, Bengali, and more via `/lang`

## Quick Start

1. Copy the environment template:
   ```bash
   cp sample.env .env
   ```
2. Fill in `API_ID`, `API_HASH`, `BOT_TOKEN`, `STRING_SESSION`, `MONGO_DB_URI`, `LOGGER_ID`, `OWNER_ID`, `API_URL`, and `API_KEY`.
3. Install dependencies and start:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --upgrade pip && pip install .
   python3 -m LakshmanMusic
   ```

## Full Setup, 24/7 VPS Hosting, Free HTTPS Domain & Mini App Sync Guide

For complete step-by-step instructions covering:
- **Bot usage & all commands**
- **24/7 Python VPS hosting (`systemd`)**
- **Web Mini App deployment & Free HTTPS domain (DuckDNS + Let's Encrypt / Cloudflare Tunnel / `sslip.io`)**
- **Syncing Bot & Mini App on the SAME VPS vs SEPARATE Servers**
- **MongoDB Atlas (Free Cloud) vs Self-Hosted MongoDB on your VPS**

See the full handbook: **[`../LAKSHMANMUSIC_GUIDE.md`](../LAKSHMANMUSIC_GUIDE.md)**
