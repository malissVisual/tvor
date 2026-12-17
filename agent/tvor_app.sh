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

# Applet zůstává otevřený (stay-open), dokud Tvor běží: macOS tak oprávnění dál přičítá „Tvorovi“.
#   spuštění / dvojklik / klik v Docku → start.sh (běží-li už Tvor, druhá kopie jen řekne „otevři Doupě“)
#   Tvor skončí → applet se sám ukončí (kontrola co 10 s)
SCRIPT="property spusteno : 0
on tvor()
	do shell script \"cd \" & quoted form of \"$DIR\" & \" && TVOR_APP=1 nohup /bin/bash start.sh </dev/null >> spider-app.log 2>&1 &\"
	set spusteno to (current date)
end tvor
on run
	tvor()
end run
on reopen
	tvor()
end reopen
on idle
	if ((current date) - spusteno) > 90 then
		try
			do shell script \"/usr/bin/pgrep -qf 'python agent.py'\"
		on error
			quit
		end try
	end if
	return 10
end idle"
TMP="$(mktemp -d)/Tvor.app"
printf '%s\n' "$SCRIPT" > "$(dirname "$TMP")/tvor.applescript"
osacompile -s -o "$TMP" "$(dirname "$TMP")/tvor.applescript" >/dev/null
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
{ printf '%s\n' "$SCRIPT"; [ -f "$DIR/icon.png" ] && shasum "$DIR/icon.png" | cut -c1-40; echo "podpis $SIG"; } \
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
