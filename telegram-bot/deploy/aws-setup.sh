#!/usr/bin/env bash
set -euo pipefail

# Amazon AWS EC2 (Ubuntu 22.04 / 24.04) Bootstrap for Standalone LakshmanMusic Bot
echo "==> Updating apt packages and installing system dependencies..."
sudo apt-get update -y
sudo apt-get install -y \
  python3 \
  python3-venv \
  python3-pip \
  ffmpeg \
  fonts-noto-core \
  fonts-dejavu-core \
  git \
  curl \
  unzip

BOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Setting up Python virtual environment in $BOT_DIR..."
cd "$BOT_DIR"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install . --upgrade

if [ ! -f "$BOT_DIR/.env" ] && [ -f "$BOT_DIR/sample.env" ]; then
  cp "$BOT_DIR/sample.env" "$BOT_DIR/.env"
  echo "==> Created .env from sample.env. Please fill in your credentials before starting!"
fi

echo "==> Setup complete!"
echo "Next steps:"
echo "  1. Edit $BOT_DIR/.env and fill API_ID, API_HASH, BOT_TOKEN, LOGGER_ID, OWNER_ID, MONGO_DB_URI, STRING_SESSION, API_URL, API_KEY."
echo "  2. Test once: $BOT_DIR/.venv/bin/python -m LakshmanMusic"
echo "  3. Install systemd service: sudo cp $BOT_DIR/deploy/ondine-bot.service /etc/systemd/system/lakshman-bot.service && sudo systemctl daemon-reload && sudo systemctl enable --now lakshman-bot"
