#!/usr/bin/env bash
# Überträgt den aktuellen Stand vom Mac auf den Pi und installiert ihn dort.
#
#   ./deploy/deploy.sh [benutzer@host] [ordner]
#
# Standard: pi@raspberrypi.local und ~/Energiedashboard (oder ENERGIE_PI / ENERGIE_ORDNER).
# data/ (Datenbank, Backups, alte verbrauch.json), .venv/ und .git/ am Pi bleiben unangetastet.
# OHNE_TESTS=1 überspringt die Tests, PROBELAUF=1 zeigt nur, was rsync ändern würde.
set -euo pipefail

ZIEL="${1:-${ENERGIE_PI:-pi@raspberrypi.local}}"
ORDNER="${2:-${ENERGIE_ORDNER:-Energiedashboard}}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

if [ -z "${OHNE_TESTS:-}" ] && command -v uv >/dev/null; then
  echo "→ Tests"
  uv run --quiet pytest -q
fi

AUSNAHMEN=(
  --exclude '/data/' --exclude '/.venv/' --exclude '/.git/'
  --exclude '__pycache__/' --exclude '.pytest_cache/' --exclude '.ruff_cache/'
  --exclude '/build/' --exclude '*.egg-info/' --exclude '.DS_Store' --exclude '.vscode/'
)

if [ -n "${PROBELAUF:-}" ]; then
  rsync -az --delete --dry-run --itemize-changes "${AUSNAHMEN[@]}" "$DIR/" "$ZIEL:$ORDNER/"
  exit 0
fi

echo "→ Übertragen nach $ZIEL:$ORDNER"
ssh "$ZIEL" "mkdir -p '$ORDNER'"
# --delete entfernt am Pi alte Programmdateien (app.py, templates/ …); ausgenommene Pfade
# wie data/ werden dabei nie gelöscht.
rsync -az --delete "${AUSNAHMEN[@]}" "$DIR/" "$ZIEL:$ORDNER/"

echo "→ Installation am Pi"
ssh -t "$ZIEL" "cd '$ORDNER' && ./deploy/install.sh"
