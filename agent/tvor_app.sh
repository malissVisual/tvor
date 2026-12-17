#!/bin/bash
# 🕷️ Vyrobí ~/Applications/Tvor.app – vlastní aplikaci s pevnou identitou (cz.tvor.agent).
# macOS pak dává Zpřístupnění a Záznam obrazovky přímo „Tvorovi“, ať ho spustí kdokoli (ikona, Dock,
# `open -a Tvor`, vzdálená správa).  Povolení se zapne JEDNOU a drží: aplikace se nemění, když se mění kód
# tvora (spouští start.sh z této složky) ani když uv aktualizuje Python.
#   bash tvor_app.sh            → vyrobí aplikaci pro složku, kde leží tenhle skript
#   bash tvor_app.sh --open     → … a rovnou tvora spustí
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP="${TVOR_APP_PATH:-$HOME/Applications/Tvor.app}"
mkdir -p "$(dirname "$APP")"

SCRIPT="do shell script \"cd \" & quoted form of \"$DIR\" & \" && TVOR_APP=1 nohup /bin/bash start.sh >> spider-app.log 2>&1 &\""
TMP="$(mktemp -d)/Tvor.app"
osacompile -o "$TMP" -e "$SCRIPT" >/dev/null
/usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string cz.tvor.agent" "$TMP/Contents/Info.plist" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier cz.tvor.agent" "$TMP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleName Tvor" "$TMP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$TMP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSAppleEventsUsageDescription string 'Tvor ovládá Safari, aby za tebe hledal a četl.'" \
  "$TMP/Contents/Info.plist" 2>/dev/null || true
if [ -f "$DIR/icon.png" ]; then
  ICONSET="$(mktemp -d)/Tvor.iconset"; mkdir -p "$ICONSET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$DIR/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    sips -z $((s*2)) $((s*2)) "$DIR/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$TMP/Contents/Resources/applet.icns" 2>/dev/null || true
fi
printf '%s\n' "$SCRIPT" > "$TMP/Contents/Resources/tvor-src.txt"
codesign --force --deep -s - "$TMP" >/dev/null 2>&1 || true

# stejná aplikace jako minule = nic neměnit (jinak by macOS povolení zapomněl)
same=0
if [ -d "$APP" ] && cmp -s "$TMP/Contents/Resources/tvor-src.txt" "$APP/Contents/Resources/tvor-src.txt"; then
  same=1
fi
if [ "$same" = 0 ]; then
  rm -rf "$APP"
  mv "$TMP" "$APP"
  xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true
  echo "✅ Tvor.app vyrobena: $APP (spouští $DIR/start.sh)"
else
  echo "✅ Tvor.app už je aktuální: $APP"
fi
ln -sfn "$APP" "$HOME/Desktop/Tvor.app" 2>/dev/null || true
[ "$1" = "--open" ] && open "$APP"
exit 0
