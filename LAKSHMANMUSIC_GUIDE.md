# LakshmanMusic — Complete Setup, Hosting, Sync & Deployment Guide

> **A complete, beginner-friendly handbook for setting up, deploying 24/7 on a VPS, hosting the Web Mini App with a free HTTPS domain, configuring MongoDB (Cloud or Self-Hosted VPS), and syncing the Python Telegram Bot with the Web Mini App.**

---

## Table of Contents

1. [Overview & Architecture](#1-overview--architecture)
2. [How to Use the Bot (Commands Reference)](#2-how-to-use-the-bot-commands-reference)
3. [Prerequisites & Credentials Checklist](#3-prerequisites--credentials-checklist)
4. [Environment Variables (`.env`) Reference](#4-environment-variables-env-reference)
5. [MongoDB Setup — Cloud Atlas OR Self-Hosted on Your VPS](#5-mongodb-setup--cloud-atlas-or-self-hosted-on-your-vps)
   - [What Data Does LakshmanMusic Save?](#51-what-data-does-lakshmanmusic-save)
   - [Option A: Free Cloud MongoDB Atlas (Recommended for Beginners / Separate Servers)](#52-option-a-free-cloud-mongodb-atlas)
   - [Option B: Self-Hosted MongoDB Directly on Your VPS (Zero External DB Cost)](#53-option-b-self-hosted-mongodb-directly-on-your-vps)
6. [Deploying the Python Bot 24/7 on a Linux VPS](#6-deploying-the-python-bot-247-on-a-linux-vps)
7. [Deploying & Hosting the Web Mini App](#7-deploying--hosting-the-web-mini-app)
8. [Getting a Free HTTPS Domain (3 Zero-Cost Methods)](#8-getting-a-free-https-domain-3-zero-cost-methods)
   - [Method 1: DuckDNS + Nginx + Let's Encrypt SSL (Best for VPS)](#81-method-1-duckdns--nginx--lets-encrypt-ssl-recommended)
   - [Method 2: Cloudflare Tunnel (`cloudflared`) — No Open Ports Needed](#82-method-2-cloudflare-tunnel-zero-port-forwarding)
   - [Method 3: `sslip.io` / `nip.io` — Instant IP-Based Free SSL](#83-method-3-sslipio-instant-domain-without-registration)
9. [Syncing the Bot & Web Mini App](#9-syncing-the-bot--web-mini-app)
   - [Scenario A: Both Bot & Mini App on the SAME VPS](#91-scenario-a-both-bot--mini-app-on-the-same-vps)
   - [Scenario B: Bot & Mini App on SEPARATE Servers](#92-scenario-b-bot--mini-app-on-separate-servers)
   - [Registering the Mini App in @BotFather](#93-registering-the-mini-app-in-botfather)
10. [Day-to-Day Management, Logs & Updates](#10-day-to-day-management-logs--updates)
11. [Troubleshooting & Verification Checklist](#11-troubleshooting--verification-checklist)

---

## 1. Overview & Architecture

**LakshmanMusic** combines two parts that work either **together** or **independently**:

1. **Python Telegram Voice Chat Bot (`telegram-bot/LakshmanMusic`)**
   - Built with Python 3.11+, PyroFork (Pyrogram v2), Py-TgCalls 3, and FFmpeg.
   - Streams audio and video inside Telegram Group & Channel Voice Chats using a **single Music API** (`API_URL` + `API_KEY` from `.env`, zero hardcoded secrets).
2. **Web Music Player & Telegram Mini App (Root `/` — React + Vite + Express `server.ts`)**
   - A frosted liquid-glass music streaming Mini App for personal DM listening and real-time Group Voice Chat remote control (queue, skip, pause, seek, Live Audio FX, Sleep Timer, synced lyrics, and cross-device cloud playlists).

```
┌───────────────────────────┐        HTTPS (Public URL)         ┌─────────────────────────────┐
│     Telegram Users        │ ◄───────────────────────────────► │  Web Mini App (server.ts)   │
│ (DM / Group Voice Chats)  │                                   │  Port 3000 behind HTTPS     │
└─────────────┬─────────────┘                                   └──────────────┬──────────────┘
              │                                                                │
              │ Telegram MTProto                                               │ Shared BOT_BRIDGE_SECRET
              ▼                                                                │ + Shared MongoDB (LakshmanMusic)
┌───────────────────────────┐      HTTP/HTTPS Bridge Poll       ┌──────────────▼──────────────┐
│ LakshmanMusic Python Bot  │ ◄───────────────────────────────► │    MongoDB Database         │
│  python3 -m LakshmanMusic │   (127.0.0.1:3000 or HTTPS URL)   │  (Atlas OR Local VPS mongod)│
└─────────────┬─────────────┘                                   └─────────────────────────────┘
              │
              ▼
    Single Music API (API_URL + API_KEY)
```

---

## 2. How to Use the Bot (Commands Reference)

### Listener Commands (DM & Groups)
| Command | Description |
| --- | --- |
| `/start` | Start the bot in DM, launch the Mini App, or add the bot to a group |
| `/help` | Open interactive Help & Commands menu (plus TXT/PDF user guide download) |
| `/play <song or URL>` | Play audio in an active Group Voice Chat (or reply to Telegram audio/voice) |
| `/vplay <song or URL>` | Play video + audio in an active Group Video Chat |
| `/queue` | View current playing track and upcoming queue |
| `/voteskip` | Community vote to skip the current track |
| `/playlist` | Create, manage, and share cross-device cloud playlists |
| `/recents` | View and share your last 10 requested songs |
| `/grouprecents` | View and share the group's last 15 played songs |
| `/radio [mood]` | Start a 1-tap Mood Radio mix (`lofi`, `romantic`, `party`, `punjabi`, `sad`, `chill`, `workout`) |
| `/topsongs` / `/toplisteners` / `/wrapped` | Group music leaderboards and HD Wrapped photo card |
| `/qlcard` | Group Music Quiz leaderboard card |
| `/lang` | Switch bot language (English, Hindi, Bengali, etc.) |
| `/ping` / `/stats` | Check bot latency, uptime, and stats |

### Group Admin Commands
| Command | Description |
| --- | --- |
| `/pause` / `/resume` / `/replay` | Pause, resume, or restart current track |
| `/skip` / `/stop` / `/end` | Skip current song or stop playback & clear queue |
| `/playforce` / `/vplayforce` | Force-play a track immediately |
| `/seek <sec>` / `/seekback <sec>` | Seek forward or backward |
| `/speed` / `/loop [1-10\|off]` / `/shuffle` | Adjust playback speed, loop, or shuffle queue |
| `/fx`, `/slowed`, `/bass`, `/nightcore`, `/8d`, `/normal` | Apply Live Voice Chat Audio Effects |
| `/sleep [15m\|30m\|1h\|5songs\|off]` | Set Voice Chat auto-stop sleep timer |
| `/auth` / `/unauth` / `/authusers` | Grant/revoke group music admin rights |
| `/settings` / `/playmode` / `/mplay [on\|off]` | Configure group settings, play mode, or toggle music playback |
| `/queuelimit [1-25\|off]` / `/dplay [on\|off]` | Limit upcoming songs per user or toggle duplicate songs |
| `/vccard` / `/joiningcard` / `/invite` / `/quiz` | Toggle optional group VC cards & daily quiz |
| `/reload` / `/reboot` | Refresh group admin cache or reset group player |

### Owner & Sudo Commands
| Command | Scope | Description |
| --- | --- | --- |
| `/addsudo` / `/delsudo` | **Owner Only** | Add or remove Sudo users |
| `/sudolist` | Sudoers | View all Sudo users |
| `/links` / `/setupdates` / `/setsupport` / `/setcustom` | Sudoers (DM) | Manage DM `/start` external buttons (Updates & Custom names are customizable; Support name is fixed) |
| `/setstart [emoji\|reply sticker\|off\|default]` | Sudoers | Change or disable the 3-second `/start` startup emoji, Premium custom emoji, or sticker |
| `/broadcast` | Sudoers | Broadcast to served users or groups (Normal or Quoted, optional `-pin`) |
| `/ac` / `/activevoice` / `/activevideo` | Sudoers | View active voice & video chats |
| `/autoend` / `/autoleave` | Sudoers | Configure empty-VC auto-end & idle assistant auto-leave |
| `/blacklistchat` / `/whitelistchat` / `/block` / `/unblock` / `/gban` / `/ungban` | Sudoers | Chat & user moderation |
| `/clean` / `/logs` / `/logger` / `/maintenance` / `/speedtest` / `/restart` | Sudoers | Disk cleanup, runtime logs, maintenance mode, speedtest, and clean restart |

---

## 3. Prerequisites & Credentials Checklist

Before deploying, collect these values:

1. **`API_ID` & `API_HASH`** — Go to [https://my.telegram.org/apps](https://my.telegram.org/apps), sign in with your phone number, create an app, and copy both values.
2. **`BOT_TOKEN`** — Message [@BotFather](https://t.me/BotFather), send `/newbot`, and copy the token.
3. **`STRING_SESSION`** — A **Pyrogram v2** session string for a dedicated Telegram Assistant account (do **not** use your main personal account if possible). You can generate one locally with Python (`pyrofork`) or a trusted Pyrogram v2 string generator.
4. **`OWNER_ID`** — Your numeric Telegram User ID (e.g. `123456789`).
5. **`LOGGER_ID`** — A private Telegram supergroup ID starting with `-100...`:
   - Add **both your Bot and your Assistant account** to this private log group.
   - Promote **both** to Admin.
   - **Start a Voice Chat once** in the log group before booting the bot for the first time.
6. **`API_URL` & `API_KEY`** — Your single Music API base URL (e.g. `https://api.yourdomain.com`) and its API key/token.
7. **`MONGO_DB_URI`** — Either a free MongoDB Atlas URI or a local VPS MongoDB URI (`mongodb://127.0.0.1:27017/LakshmanMusic`).
8. **`BOT_BRIDGE_SECRET`** — Any random strong secret string (generate one with `openssl rand -hex 32`) used to authenticate communication between the Python Bot and the Web Mini App server.

---

## 4. Environment Variables (`.env`) Reference

### A. Python Bot `.env` (`telegram-bot/.env`)

Copy `telegram-bot/sample.env` to `telegram-bot/.env`:

```env
# ── Required Telegram Credentials ───────────────────────────────
API_ID=12345678
API_HASH=your_telegram_api_hash
BOT_TOKEN=1234567890:AAYourBotTokenHere
STRING_SESSION=your_pyrogram_v2_string_session

# ── Required Database & Admin ───────────────────────────────────
MONGO_DB_URI=mongodb://127.0.0.1:27017/LakshmanMusic
LOGGER_ID=-1001234567890
OWNER_ID=123456789

# ── Required Single Music API (No Hardcoded URLs or Keys) ───────
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key

# ── Optional DM Links ───────────────────────────────────────────
SUPPORT_CHANNEL=https://t.me/YourUpdatesChannel
SUPPORT_CHAT=https://t.me/YourSupportGroup

# ── Optional Web Mini App Bridge (Fill to Sync Mini App) ────────
MINI_APP_URL=https://music.yourdomain.duckdns.org
MINI_APP_SHORT_NAME=music
MINI_APP_SERVER_URL=http://127.0.0.1:3000
BOT_BRIDGE_SECRET=paste_same_64_char_secret_as_web_env

# ── Optional Spotify Metadata Support ───────────────────────────
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=
```

### B. Web Mini App `.env` (Repository Root `.env`)

Copy `.env.example` to `.env` in the project root:

```env
PORT=3000
BOT_TOKEN=1234567890:AAYourBotTokenHere
BOT_BRIDGE_SECRET=paste_same_64_char_secret_as_bot_env

# Single Music API (same as bot)
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key

# Shared MongoDB URI (must match telegram-bot/.env for synced playlists/saved tracks!)
MONGO_DB_URI=mongodb://127.0.0.1:27017/LakshmanMusic
MONGO_DB_NAME=LakshmanMusic
```

> **Important:** Both the Python Bot (`LakshmanMusic/core/mongo.py`) and the Web Mini App (`server/mongoPlaylists.ts`) default to the database name **`LakshmanMusic`**, so as long as both point to the same `MONGO_DB_URI`, your Saved Tracks, Custom Playlists, and Recents sync automatically!

---

## 5. MongoDB Setup — Cloud Atlas OR Self-Hosted on Your VPS

### 5.1 What Data Does LakshmanMusic Save?

The bot and Mini App store the following collections inside the `LakshmanMusic` MongoDB database:
- **Served Users & Groups** (`tgusersdb`, `chats`) — for `/stats` and `/broadcast`.
- **Playlists, Saved Tracks & Recents** (`ondine_user_playlists`, `ondine_shared_playlists`) — cross-device user playlists, saved tracks, personal recents, and group recents synced between Bot and Mini App.
- **Permissions & Moderation** (`sudoers`, `adminauth`, `authuser`, `gban`, `blockedusers`, `blacklistChat`).
- **Group Preferences** (`language`, `playmode`, `playtypedb`, `skipmode`, `autoend`, `autoleave`, `mplay_config`, `group_queue_config`, `voteskip_config`, `vccard`, `vcjoiningcard`, `vcinvite`, `wrapped_config`, `owner_links`, `start_intro`).
- **Analytics & Quiz** (`group_stats`, `quiz_config`, `quiz_scores`).

---

### 5.2 Option A: Free Cloud MongoDB Atlas

Best when deploying on free PaaS platforms or when your **Bot and Mini App are on separate servers**.

1. Create a free account at [https://www.mongodb.com/cloud/atlas](https://www.mongodb.com/cloud/atlas).
2. Click **Create Deployment** → select **M0 Free** tier → pick a region closest to your VPS → click **Create**.
3. Under **Security → Database Access**, create a database user (e.g., `lakshmanbot`) with **Read and write to any database** and a strong password (avoid special symbols like `@`, `:`, `/` in the password, or URL-encode them).
4. Under **Security → Network Access**, click **Add IP Address** → select **Allow Access from Anywhere (`0.0.0.0/0`)** (or add only your VPS IP(s) for tighter security) → **Confirm**.
5. Click **Database → Connect → Drivers (Python / Node.js)** and copy the SRV URI:
   ```
   mongodb+srv://lakshmanbot:<PASSWORD>@cluster0.xxxxx.mongodb.net/LakshmanMusic?retryWrites=true&w=majority
   ```
6. Put that exact URI into **`MONGO_DB_URI`** in both `telegram-bot/.env` and root `.env`.

---

### 5.3 Option B: Self-Hosted MongoDB Directly on Your VPS

If you run everything on one Ubuntu VPS (22.04 or 24.04) and want **zero Atlas storage limits (512 MB cap), ultra-low ~1ms latency, and 100% private local storage**, install MongoDB Community Server right on the VPS!

#### Step 1 — Install MongoDB 7.0 on Ubuntu (22.04 / 24.04)

```bash
sudo apt-get update
sudo apt-get install -y gnupg curl

# Import MongoDB 7.0 public GPG key
curl -fsSL https://www.mongodb.org/static/pgp/server-7.0.asc | \
  sudo gpg -o /usr/share/keyrings/mongodb-server-7.0.gpg --dearmor

# Add repository (for Ubuntu 22.04 jammy; on 24.04 noble, jammy repo works cleanly too)
echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-7.0.gpg ] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/7.0 multiverse" | \
  sudo tee /etc/apt/sources.list.d/mongodb-org-7.0.list

sudo apt-get update
sudo apt-get install -y mongodb-org

# Start and enable MongoDB on boot
sudo systemctl enable --now mongod
sudo systemctl status mongod --no-pager
```

#### Step 2 — Optimize RAM Usage for Small VPS (1 GB – 2 GB RAM)

By default, MongoDB reserves up to 50% of system RAM for WiredTiger cache. Limit it to `0.25` GB (256 MB) on small VPS servers so the bot & FFmpeg never run out of memory:

```bash
sudo nano /etc/mongod.conf
```

Ensure `storage:` and `net:` look like this (keeping MongoDB bound strictly to localhost `127.0.0.1` so outsiders cannot access it!):

```yaml
storage:
  dbPath: /var/lib/mongodb
  wiredTiger:
    engineConfig:
      cacheSizeGB: 0.25

net:
  port: 27017
  bindIp: 127.0.0.1
```

Restart MongoDB:

```bash
sudo systemctl restart mongod
```

#### Step 3 — (Recommended) Enable Username/Password Authentication

```bash
mongosh <<'EOF'
use admin
db.createUser({
  user: "lakshmanadmin",
  pwd: "CHANGE_THIS_STRONG_PASSWORD",
  roles: [
    { role: "readWrite", db: "LakshmanMusic" },
    { role: "dbAdmin", db: "LakshmanMusic" }
  ]
})
EOF
```

Then enable auth in `/etc/mongod.conf`:

```yaml
security:
  authorization: enabled
```

Restart MongoDB:

```bash
sudo systemctl restart mongod
```

Now set `MONGO_DB_URI` in both `.env` files:
- **With Auth enabled (recommended):**
  ```env
  MONGO_DB_URI=mongodb://lakshmanadmin:CHANGE_THIS_STRONG_PASSWORD@127.0.0.1:27017/LakshmanMusic?authSource=admin
  ```
- **Localhost-only without auth (only when `bindIp: 127.0.0.1` and single-VPS):**
  ```env
  MONGO_DB_URI=mongodb://127.0.0.1:27017/LakshmanMusic
  ```

#### Step 4 — Automatic Daily Backups on Your VPS

```bash
mkdir -p ~/mongo-backups
(crontab -l 2>/dev/null; echo "0 4 * * * mongodump --uri='mongodb://127.0.0.1:27017/LakshmanMusic' --archive=$HOME/mongo-backups/lakshman-\$(date +\%F).gz --gzip && find $HOME/mongo-backups -mtime +7 -delete") | crontab -
```

> **Note for Separate Servers:** If your Mini App is hosted on a *different* server than your VPS, either use **MongoDB Atlas (Option A)** or restrict VPS firewall (`ufw`) port `27017` strictly to the Mini App server's static IP with authentication enabled. Never expose port `27017` openly to `0.0.0.0/0` without a firewall and strong password.

---

## 6. Deploying the Python Bot 24/7 on a Linux VPS

These steps work on any Ubuntu 22.04 / 24.04 VPS (AWS EC2, DigitalOcean, Oracle Cloud Free Tier, Contabo, Hetzner, Vultr, etc.).

### Step 1 — System Packages & Swap Space (for 1 GB–2 GB VPS)

```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y python3 python3-venv python3-pip ffmpeg git curl nginx

# Optional but recommended on 1GB–2GB RAM VPS: add 2GB swap file
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi
```

### Step 2 — Clone Repository & Install Python Dependencies

```bash
cd ~
git clone <YOUR_GITHUB_REPO_URL> lakshmanmusic
cd ~/lakshmanmusic/telegram-bot

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install .
```

### Step 3 — Configure `telegram-bot/.env` and Test Boot

```bash
cp sample.env .env
nano .env
# Fill API_ID, API_HASH, BOT_TOKEN, STRING_SESSION, MONGO_DB_URI, LOGGER_ID, OWNER_ID, API_URL, API_KEY
```

Quick manual test run:

```bash
source .venv/bin/activate
python3 -m LakshmanMusic
```

When you see `Bot started successfully...`, press `Ctrl + C` and move to Step 4 to run it **24/7 permanently**.

### Step 4 — Create a 24/7 `systemd` Service (Auto-Restart & Boot on Reboot)

Replace `ubuntu` below with your Linux username (`whoami`):

```bash
sudo tee /etc/systemd/system/lakshman-bot.service > /dev/null <<EOF
[Unit]
Description=LakshmanMusic Telegram Voice Chat Bot
After=network-online.target mongod.service
Wants=network-online.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=$HOME/lakshmanmusic/telegram-bot
EnvironmentFile=$HOME/lakshmanmusic/telegram-bot/.env
ExecStart=$HOME/lakshmanmusic/telegram-bot/.venv/bin/python -m LakshmanMusic
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now lakshman-bot
sudo systemctl status lakshman-bot --no-pager
```

Now your Python bot runs **24/7 in the background**, automatically restarts if it ever crashes, and starts automatically whenever your VPS reboots!

---

## 7. Deploying & Hosting the Web Mini App

### Step 1 — Install Node.js 22 LTS

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt-get install -y nodejs
node -v && npm -v
```

### Step 2 — Configure Root `.env` & Build Production Bundle

```bash
cd ~/lakshmanmusic
cp .env.example .env
nano .env
# Fill PORT=3000, BOT_TOKEN, BOT_BRIDGE_SECRET, API_URL, API_KEY, MONGO_DB_URI, MONGO_DB_NAME=LakshmanMusic

npm install --legacy-peer-deps
npm run build
```

### Step 3 — Create a 24/7 `systemd` Service for the Web Mini App

```bash
sudo tee /etc/systemd/system/lakshman-web.service > /dev/null <<EOF
[Unit]
Description=LakshmanMusic Web Mini App Server
After=network-online.target mongod.service
Wants=network-online.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=$HOME/lakshmanmusic
Environment=NODE_ENV=production
EnvironmentFile=$HOME/lakshmanmusic/.env
ExecStart=$(which npx) tsx server.ts
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now lakshman-web
sudo systemctl status lakshman-web --no-pager
```

Verify it is running locally on port 3000:

```bash
curl -I http://127.0.0.1:3000
```

> **Alternative (Cloud PaaS Hosting for Mini App):** You can also host the root repo on **Render**, **Koyeb**, or **Railway** (Build Command: `npm install --legacy-peer-deps && npm run build`, Start Command: `npx tsx server.ts`, Port: `3000`). Those platforms give you an automatic free `https://your-app.onrender.com` HTTPS domain immediately!

---

## 8. Getting a Free HTTPS Domain (3 Zero-Cost Methods)

Telegram **strictly requires `https://`** (valid TLS certificate) for all Mini Apps — plain `http://IP:3000` will **not** open inside Telegram.

Open firewall ports `80` and `443` on your VPS (and AWS/Oracle Security Group if applicable):

```bash
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
```

---

### 8.1 Method 1: DuckDNS + Nginx + Let's Encrypt SSL (Recommended)

100% free, permanent subdomain (`https://yourname.duckdns.org`), auto-renewing HTTPS certificate.

1. Go to [https://www.duckdns.org](https://www.duckdns.org) and sign in with GitHub or Google.
2. Create a free subdomain (example: `lakshmanmusic` → `lakshmanmusic.duckdns.org`).
3. Paste your **VPS Public IPv4 address** in the `current ip` box and click **update ip**.
4. Configure Nginx on your VPS (replace `lakshmanmusic.duckdns.org` with your subdomain):

```bash
sudo tee /etc/nginx/sites-available/lakshman-web > /dev/null <<'EOF'
server {
    listen 80;
    server_name lakshmanmusic.duckdns.org;

    client_max_body_size 50M;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/lakshman-web /etc/nginx/sites-enabled/lakshman-web
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

5. Install Certbot and issue a free auto-renewing Let's Encrypt HTTPS certificate:

```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d lakshmanmusic.duckdns.org --non-interactive --agree-tos -m you@example.com --redirect
```

6. Verify automatic renewal:

```bash
sudo certbot renew --dry-run
```

Your Mini App is now live at **`https://lakshmanmusic.duckdns.org`**!

---

### 8.2 Method 2: Cloudflare Tunnel (Zero Port Forwarding)

Best if your VPS/home server blocks ports 80/443 or sits behind NAT.

- **Quick instant HTTPS test (temporary URL):**
  ```bash
  curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /tmp/cloudflared
  sudo install -m 755 /tmp/cloudflared /usr/local/bin/cloudflared
  cloudflared tunnel --url http://127.0.0.1:3000
  ```
  Cloudflare instantly prints a live `https://xxxx.trycloudflare.com` URL.
- **Permanent free HTTPS tunnel (with any domain on free Cloudflare DNS):**
  1. Go to **Cloudflare Zero Trust → Networks → Tunnels → Create a tunnel → Cloudflared**.
  2. Run the `sudo cloudflared service install <TOKEN>` command Cloudflare gives you.
  3. Add a Public Hostname (`music.yourdomain.com`) pointing to `http://127.0.0.1:3000`.
  Cloudflare automatically provides free HTTPS and DDoS protection without opening port 80/443!

---

### 8.3 Method 3: `sslip.io` (Instant Domain Without Registration)

If your VPS IP is `203.0.113.45`, the hostname `203-0-113-45.sslip.io` automatically resolves to `203.0.113.45` with zero signup!
Simply use `203-0-113-45.sslip.io` as `server_name` in Method 1's Nginx config and run `sudo certbot --nginx -d 203-0-113-45.sslip.io`.

---

## 9. Syncing the Bot & Web Mini App

Three things keep the **Python Bot** and **Web Mini App** in real-time sync:
1. **Identical `BOT_BRIDGE_SECRET`** in both `.env` files (authenticates `/api/bot/vc-state` and `/api/bot/commands`).
2. **Identical `BOT_TOKEN`** in both `.env` files (validates Telegram Mini App `initData` HMAC signatures).
3. **Identical `MONGO_DB_URI` + `LakshmanMusic` database** in both `.env` files (syncs Saved Tracks, Custom Playlists, and Recents across Telegram Bot and Mini App).

---

### 9.1 Scenario A: Both Bot & Mini App on the SAME VPS

This is the **fastest, lowest-latency setup**. The Bot talks directly to the Mini App over `127.0.0.1:3000` (localhost, ~0.5ms), while Telegram users open the Mini App over your public HTTPS domain!

**Root `.env` (Web Mini App):**
```env
PORT=3000
BOT_TOKEN=1234567890:AAYourBotToken
BOT_BRIDGE_SECRET=same_64_char_secret_here
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key
MONGO_DB_URI=mongodb://127.0.0.1:27017/LakshmanMusic
MONGO_DB_NAME=LakshmanMusic
```

**`telegram-bot/.env` (Python Bot):**
```env
BOT_TOKEN=1234567890:AAYourBotToken
BOT_BRIDGE_SECRET=same_64_char_secret_here
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key
MONGO_DB_URI=mongodb://127.0.0.1:27017/LakshmanMusic

# Public HTTPS URL opened by Telegram users:
MINI_APP_URL=https://lakshmanmusic.duckdns.org
# Direct local bridge URL (fast, never leaves the VPS):
MINI_APP_SERVER_URL=http://127.0.0.1:3000
MINI_APP_SHORT_NAME=music
```

Restart both services:

```bash
sudo systemctl restart lakshman-web lakshman-bot
```

---

### 9.2 Scenario B: Bot & Mini App on SEPARATE Servers

Example:
- **Server A (VPS)** runs the Python Voice Chat Bot (`telegram-bot`).
- **Server B (Render / Koyeb / Railway / VPS-B)** hosts the Web Mini App at `https://lakshman-miniapp.onrender.com`.

Because they are on different machines:
1. Both **must** use a shared **Cloud MongoDB Atlas** URI (Option A in Section 5.2).
2. In the Python Bot's `telegram-bot/.env`, set **BOTH** `MINI_APP_URL` and `MINI_APP_SERVER_URL` to Server B's public HTTPS URL!

**Server B (Web Mini App Environment Variables):**
```env
PORT=3000
BOT_TOKEN=1234567890:AAYourBotToken
BOT_BRIDGE_SECRET=same_64_char_secret_here
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key
MONGO_DB_URI=mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/LakshmanMusic?retryWrites=true&w=majority
MONGO_DB_NAME=LakshmanMusic
```

**Server A (`telegram-bot/.env` on Bot VPS):**
```env
BOT_TOKEN=1234567890:AAYourBotToken
BOT_BRIDGE_SECRET=same_64_char_secret_here
API_URL=https://your-music-api.example.com
API_KEY=your_music_api_key
MONGO_DB_URI=mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/LakshmanMusic?retryWrites=true&w=majority

# Both point to Server B's public HTTPS URL:
MINI_APP_URL=https://lakshman-miniapp.onrender.com
MINI_APP_SERVER_URL=https://lakshman-miniapp.onrender.com
MINI_APP_SHORT_NAME=music
```

Restart the bot on Server A (`sudo systemctl restart lakshman-bot`). The bot will immediately sync live VC state and poll remote commands over HTTPS using the `x-bot-secret` header.

> **Tip for Free Render/Koyeb Web Hosting:** Free tiers sleep after 15 minutes of inactivity. Since the LakshmanMusic bot polls `MINI_APP_SERVER_URL` every few seconds when active (and you can also add a free UptimeRobot ping every 5 minutes to `https://your-miniapp-url/api/health`), your Mini App stays awake and responsive.

---

### 9.3 Registering the Mini App in @BotFather

For **Group Direct-Link Mini App** buttons (`https://t.me/YourBot/music?startapp=vc_<chat_id>`) to open smoothly inside groups:

1. Open [@BotFather](https://t.me/BotFather) on Telegram.
2. Send `/newapp` → choose your bot.
3. Enter a Title (e.g., `LakshmanMusic`), short description, upload a 640×360 banner image, and skip GIF (`/empty`).
4. Paste your **HTTPS Web App URL** (e.g., `https://lakshmanmusic.duckdns.org`).
5. Choose a **Short Name** (e.g., `music`).
6. Put that exact short name into `telegram-bot/.env`:
   ```env
   MINI_APP_SHORT_NAME=music
   ```
7. Restart the bot (`sudo systemctl restart lakshman-bot`). The bot also automatically sets the DM Menu Button (`🎧 Mini App`) on startup when `MINI_APP_URL` starts with `https://`.

---

## 10. Day-to-Day Management, Logs & Updates

```bash
# View live Python bot logs
sudo journalctl -u lakshman-bot -f

# View live Web Mini App logs
sudo journalctl -u lakshman-web -f

# Restart services
sudo systemctl restart lakshman-bot
sudo systemctl restart lakshman-web

# Manual clean update from Git on your VPS
cd ~/lakshmanmusic
git pull
npm install --legacy-peer-deps && npm run build
cd telegram-bot && source .venv/bin/activate && pip install .
sudo systemctl restart lakshman-web lakshman-bot
```

---

## 11. Troubleshooting & Verification Checklist

| Symptom | Root Cause & Fix |
| --- | --- |
| Bot exits with `Bot has failed to access the log group/channel` | Add BOTH Bot and Assistant account to `LOGGER_ID` group, promote both as Admin, and start a Voice Chat once in the log group. |
| Music fails to play or returns API error | Verify `API_URL` (no trailing slash needed) and `API_KEY` are set in `.env` and reachable from your VPS (`curl -I "$API_URL"`). |
| Mini App opens in DM but Group VC controls don't sync | Check that `BOT_BRIDGE_SECRET` is **100% identical** in root `.env` and `telegram-bot/.env`, and verify `MINI_APP_SERVER_URL` is reachable from the bot VPS. |
| Saved tracks / playlists don't appear across Bot & Mini App | Make sure **both** root `.env` and `telegram-bot/.env` use the exact same `MONGO_DB_URI` pointing to the `LakshmanMusic` database. |
| Telegram refuses to open Mini App link | Telegram requires valid `https://` with a trusted SSL certificate (Let's Encrypt or Cloudflare). Self-signed certificates or `http://` links will not open. |
| Bot crashes on 1 GB VPS during video playback | Add a 2 GB swap file (Section 6, Step 1) and cap local MongoDB WiredTiger cache to `0.25` GB (Section 5.3, Step 2). |

---

### Quick Health Verification

```bash
# 1. Check both services are active (running)
sudo systemctl is-active lakshman-bot lakshman-web

# 2. Verify MongoDB is running (if self-hosted on VPS)
sudo systemctl is-active mongod

# 3. Verify HTTPS Mini App responds with 200 OK
curl -I https://your-domain.duckdns.org
```
