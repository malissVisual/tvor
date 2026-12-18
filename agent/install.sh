#!/bin/bash
# 🕷️ Instalace tvora: zkopíruje ho do ~/Applications/Tvor, vytvoří ikonu "Tvor"
# na Ploše a v Docku a rovnou ho spustí. Další spuštění = jedno kliknutí na ikonu.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Applications/Tvor"
APP="$HOME/Applications/Tvor.app"

echo "🕷️  Instaluju tvora…"
mkdir -p "$HOME/Applications"

# --- běží už starší kopie? ukončit ji (jinak by po obrazovce chodili dva tvorové) ---
if [ -f "$DEST/.tvor.pid" ]; then
  OLD="$(cat "$DEST/.tvor.pid" 2>/dev/null)"
  if [ -n "$OLD" ] && ps -p "$OLD" -o command= 2>/dev/null | grep -q "agent.py"; then
    kill "$OLD" 2>/dev/null || true
  fi
fi
pkill -f "\.venv/bin/python agent\.py" 2>/dev/null || true     # starší verze bez .tvor.pid
sleep 1.5                                                       # agent při ukončení zavře i tvora
pkill -f "$DEST/overlay.py" 2>/dev/null || true
if [ "$SRC" != "$DEST" ]; then
  mkdir -p "$DEST"
  # zachovat .venv a .env z případné předchozí instalace
  rsync -a --exclude '.venv' --exclude '.env' "$SRC"/ "$DEST"/
fi
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true
chmod +x "$DEST/start.sh" "$DEST/Pavouk.command" "$DEST/tvor_app.sh"

# --- aplikace Tvor.app: vlastní identita, aby macOS povolení dával „Tvorovi“ a nezapomínal je ---
TVOR_APP_PATH="$APP" bash "$DEST/tvor_app.sh"

# --- ikona v Docku (jen jednou) ---
if ! defaults read com.apple.dock persistent-apps 2>/dev/null | grep -q "Applications/Tvor.app"; then
  defaults write com.apple.dock persistent-apps -array-add \
    "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>file://$APP/</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock 2>/dev/null || true
fi

echo "✅ Hotovo. Tvor má ikonu na Ploše a v Docku – příště stačí na ni kliknout."
echo "   Teď ho spouštím…"
open "$APP"
