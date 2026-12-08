#!/usr/bin/env bash
# Installiert oder aktualisiert das Energiedashboard auf dem Raspberry Pi.
# Beliebig oft ausführbar. Aufruf als normaler Benutzer (nicht root) im Projektordner:
#
#   ./deploy/install.sh
#
# Optional: ENERGIE_PORT=5001 (Standard), ENERGIE_USER=<benutzer> (Standard: aktueller)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BENUTZER="${ENERGIE_USER:-$(id -un)}"
PORT="${ENERGIE_PORT:-5001}"
DATEN="$DIR/data"
UNITS=(energiedashboard.service energiedashboard-tasks.service energiedashboard-tasks.timer)

schritt() { printf '\n\033[1m→ %s\033[0m\n' "$*"; }
fehler() { printf '\033[31mFehler: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fehler "bitte ohne sudo starten – sudo wird nur für systemd verwendet."
cd "$DIR"

schritt "Python prüfen"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || fehler "Python ≥ 3.11 nötig (Raspberry Pi OS Bookworm oder neuer)."
if ! python3 -c 'import ensurepip' 2>/dev/null; then
  echo "python3-venv fehlt – wird installiert."
  sudo apt-get update -qq && sudo apt-get install -y python3-venv
fi
python3 --version

mkdir -p "$DATEN/backups"
if [ -f "$DATEN/energie.db" ]; then
  schritt "Sicherung vor dem Update"
  ziel="$DATEN/backups/vor-update-$(date +%Y-%m-%d-%H%M%S).db"
  python3 - "$DATEN/energie.db" "$ziel" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as quelle, sqlite3.connect(sys.argv[2]) as ziel:
    quelle.backup(ziel)
PY
  echo "$ziel"
  # nur die letzten 5 Update-Sicherungen behalten (die täglichen räumt `flask backup` auf)
  ls -1t "$DATEN"/backups/vor-update-*.db 2>/dev/null | tail -n +6 | xargs -r rm -- || true
fi

schritt "Virtuelle Umgebung und Abhängigkeiten"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check --upgrade pip
.venv/bin/pip install --quiet --disable-pip-version-check .
rm -rf build ./*.egg-info

schritt "Datenbank migrieren (übernimmt beim ersten Mal data/verbrauch.json)"
ENERGIE_DATA_DIR="$DATEN" .venv/bin/flask --app energie status

schritt "systemd-Units installieren (sudo)"
for unit in "${UNITS[@]}"; do
  sed -e "s|@DIR@|$DIR|g" -e "s|@USER@|$BENUTZER|g" -e "s|@PORT@|$PORT|g" "deploy/$unit" \
    | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --quiet energiedashboard.service energiedashboard-tasks.timer
sudo systemctl restart energiedashboard.service
sudo systemctl start energiedashboard-tasks.timer

schritt "Erreichbarkeit prüfen"
for _ in $(seq 1 30); do
  if python3 -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$PORT/api/eingabe-info', timeout=2)" 2>/dev/null; then
    ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
    echo "Läuft: http://${ip:-$(hostname).local}:$PORT  (Ablesen: /eingabe)"
    systemctl list-timers --no-pager energiedashboard-tasks.timer | head -2 || true
    exit 0
  fi
  sleep 1
done
sudo systemctl status --no-pager energiedashboard.service || true
fehler "Dienst antwortet nicht – Log: journalctl -u energiedashboard -n 50"
