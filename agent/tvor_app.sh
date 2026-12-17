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

# Tvor.app = malý nativní spouštěč (TvorApp.m): pustí start.sh, při dalším dvojkliku řekne běžícímu Tvorovi
# „otevři Doupě“ a skončí, když skončí Tvor.  Agent běží jako dítě aplikace → oprávnění patří Tvorovi.
command -v clang >/dev/null || { echo "Chybí Xcode Command Line Tools (xcode-select --install)"; exit 1; }
TMP="$(mktemp -d)/Tvor.app"
mkdir -p "$TMP/Contents/MacOS" "$TMP/Contents/Resources"
clang -O2 -fobjc-arc -mmacosx-version-min=12.0 -framework Cocoa -DTVOR_DIR="\"$DIR\"" \
  "$DIR/TvorApp.m" -o "$TMP/Contents/MacOS/Tvor"
cat > "$TMP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>cz.tvor.agent</string>
  <key>CFBundleName</key><string>Tvor</string>
  <key>CFBundleDisplayName</key><string>Tvor</string>
  <key>CFBundleExecutable</key><string>Tvor</string>
  <key>CFBundleIconFile</key><string>Tvor</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppleEventsUsageDescription</key><string>Tvor ovládá Safari a Chrome, aby za tebe hledal, četl a psal.</string>
  <key>NSScreenCaptureUsageDescription</key><string>Tvor vidí obrazovku, aby věděl, kam kliknout.</string>
</dict></plist>
PL
if [ -f "$DIR/icon.png" ]; then
  ICONSET="$(mktemp -d)/Tvor.iconset"; mkdir -p "$ICONSET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$DIR/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    sips -z $((s*2)) $((s*2)) "$DIR/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$TMP/Contents/Resources/Tvor.icns" 2>/dev/null || true
fi
# Stálý podpis: místní certifikát „Tvor (mistni)“ v Klíčence (vyrobí se jednou).  macOS pak pozná, že nová
# Tvor.app je pořád ten samý Tvor, a nechá jí Zpřístupnění i Záznam obrazovky.  Ad-hoc podpis („-“) se
# mění s každou přestavbou → macOS povolení zapomene.  Když místní certifikát nejde, zůstane ad-hoc.
IDENT="Tvor (mistni)"
if ! security find-certificate -c "$IDENT" "$HOME/Library/Keychains/login.keychain-db" >/dev/null 2>&1; then
  CT="$(mktemp -d)"
  cat > "$CT/c.cnf" <<CNF
[req]
distinguished_name=dn
x509_extensions=ext
prompt=no
[dn]
CN=$IDENT
[ext]
basicConstraints=critical,CA:false
keyUsage=critical,digitalSignature
extendedKeyUsage=critical,codeSigning
CNF
  if openssl req -x509 -newkey rsa:2048 -nodes -days 7300 -keyout "$CT/k.pem" -out "$CT/c.pem" -config "$CT/c.cnf" >/dev/null 2>&1 \
     && openssl pkcs12 -export -inkey "$CT/k.pem" -in "$CT/c.pem" -out "$CT/t.p12" -passout pass:tvor \
          $(openssl version | grep -q "^OpenSSL 3" && echo -legacy) >/dev/null 2>&1 \
     && security import "$CT/t.p12" -k "$HOME/Library/Keychains/login.keychain-db" -P tvor -T /usr/bin/codesign >/dev/null 2>&1; then
    echo "✅ Místní podpis Tvora vytvořen"
  fi
  rm -rf "$CT"
fi
SIG="-"
security find-certificate -c "$IDENT" "$HOME/Library/Keychains/login.keychain-db" >/dev/null 2>&1 && SIG="$IDENT"
# otisk = skript + ikona + podpis: když se změní něco z toho, aplikace se vyrobí znovu
{ printf '%s\n' "$DIR"; shasum "$DIR/TvorApp.m" "$DIR/tvor_app.sh" | cut -c1-40; [ -f "$DIR/icon.png" ] && shasum "$DIR/icon.png" | cut -c1-40; echo "podpis $SIG"; } \
  > "$TMP/Contents/Resources/tvor-src.txt"
if ! codesign --force --deep -s "$SIG" "$TMP" >/dev/null 2>&1; then
  codesign --force --deep -s - "$TMP" >/dev/null 2>&1 || true
fi

# stejná aplikace jako minule = nic neměnit (jinak by macOS povolení zapomněl)
same=0
if [ -d "$APP" ] && cmp -s "$TMP/Contents/Resources/tvor-src.txt" "$APP/Contents/Resources/tvor-src.txt"; then
  same=1
fi
if [ "$same" = 0 ]; then
  pkill -f "$APP/Contents/MacOS/" 2>/dev/null || true      # starý spouštěč (Tvor sám běží dál)
  rm -rf "$APP"
  mv "$TMP" "$APP"
  xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true
  echo "✅ Tvor.app vyrobena: $APP (spouští $DIR/start.sh)"
else
  echo "✅ Tvor.app už je aktuální: $APP"
fi
ln -sfn "$APP" "$HOME/Desktop/Tvor.app" 2>/dev/null || true
# i v /Applications (Launchpad, Spotlight) – odkaz, ať se aplikace nikdy nerozdvojí
[ "$APP" != "/Applications/Tvor.app" ] && [ ! -e /Applications/Tvor.app ] && ln -s "$APP" /Applications/Tvor.app 2>/dev/null
touch "$APP"                                   # Finder/Dock si načtou novou ikonu

# ikona v Docku (jen jednou)
if ! defaults read com.apple.dock persistent-apps 2>/dev/null | grep -q "Tvor.app"; then
  defaults write com.apple.dock persistent-apps -array-add \
    "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>file://$APP/</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock 2>/dev/null || true
fi

# spuštění s Macem: LaunchAgent otevře Tvor.app po přihlášení (TVOR_BEZ_AUTOSTARTU=1 = nechci)
LA="$HOME/Library/LaunchAgents/cz.tvor.agent.plist"
if [ -z "$TVOR_BEZ_AUTOSTARTU" ]; then
  mkdir -p "$(dirname "$LA")"
  cat > "$LA.new" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>cz.tvor.agent</string>
  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-g</string><string>$APP</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PL
  if cmp -s "$LA.new" "$LA"; then rm -f "$LA.new"; else mv "$LA.new" "$LA"; echo "✅ Tvor se spustí sám po přihlášení"; fi
fi
[ "$1" = "--open" ] && open "$APP"
exit 0
