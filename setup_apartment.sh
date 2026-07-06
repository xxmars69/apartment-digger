#!/usr/bin/env bash
# Instalare apartment-digger pe un server Linux (Ubuntu), ca serviciu separat.
# Ruleaza la fiecare 3 minute prin systemd timer.  Rulare:  bash setup_apartment.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$APP_DIR/.venv"
PYBIN="$VENV/bin/python"
RUN_USER="$(whoami)"

echo "==> Pachete + venv..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -r "$APP_DIR/requirements.txt" -q

if [ ! -f "$APP_DIR/.env" ]; then
  echo "==> Secrete (raman doar pe server, in .env):"
  read -rp "    TELEGRAM_BOT_TOKEN: " TK
  read -rp "    TELEGRAM_CHAT_ID:   " CID
  printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\n' "$TK" "$CID" > "$APP_DIR/.env"
  chmod 600 "$APP_DIR/.env"
fi

rm -f "$APP_DIR/apartment_state.json"

echo "==> systemd service + timer (la 3 min)..."
sudo tee /etc/systemd/system/apartment-bot.service >/dev/null <<EOF
[Unit]
Description=apartment-digger -> Telegram (single run)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$RUN_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$PYBIN $APP_DIR/apartment_bot.py
EOF

sudo tee /etc/systemd/system/apartment-bot.timer >/dev/null <<EOF
[Unit]
Description=Ruleaza apartment-digger la fiecare 3 minute

[Timer]
OnBootSec=1min
OnCalendar=*:0/3
Persistent=true

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now apartment-bot.timer
sudo systemctl start apartment-bot.service || true

echo ""
echo "=================================================="
echo " GATA! apartment-digger ruleaza la 3 minute."
echo "=================================================="
systemctl list-timers apartment-bot.timer --no-pager || true
echo "Loguri:  journalctl -u apartment-bot.service -n 50 --no-pager"
