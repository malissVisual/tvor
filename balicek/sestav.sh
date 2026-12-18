#!/bin/bash
# 🕷️ Sestaví Tvor.app a Tvor.dmg pro zákazníky (spouští se na Macu s Xcode Command Line Tools).
#
#   bash balicek/sestav.sh                       → ad-hoc podpis (jen na zkoušku: oprávnění se po aktualizaci ztratí)
#   TVOR_IDENTITA="Developer ID Application: Jméno (TEAMID)" \
#   TVOR_NOTAR=tvor-notar  bash balicek/sestav.sh   → podepsaná + notarizovaná aplikace i DMG
#
# TVOR_NOTAR je jméno profilu z: xcrun notarytool store-credentials tvor-notar --apple-id … --team-id … --password …
# Pevné bundle ID cz.tvor.agent + stejný Developer ID tým = macOS si oprávnění pamatuje i po aktualizaci.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${TVOR_OUT:-$ROOT/dist}"
VERZE="${TVOR_VERZE:-$(date +%Y.%m.%d)}"
PYVER="${TVOR_PYTHON:-3.12}"
IDENT="${TVOR_IDENTITA:--}"
APP="$OUT/Tvor.app"
C="$APP/Contents"
RES="$C/Resources"

command -v uv >/dev/null || { echo "Chybí uv (curl -LsSf https://astral.sh/uv/install.sh | sh)"; exit 1; }
xcode-select -p >/dev/null 2>&1 || { echo "Chybí Xcode Command Line Tools (xcode-select --install)"; exit 1; }
[ "$IDENT" = "-" ] && echo "⚠️  Bez TVOR_IDENTITA: ad-hoc podpis. Zákazníkům posílej jen podepsanou verzi."

rm -rf "$APP"; mkdir -p "$C/MacOS" "$RES"

echo "• Python $PYVER (samostatný, bez systémového)…"
uv python install "$PYVER" >/dev/null
PYBIN="$(uv python find "$PYVER")"
PYHOME="$(cd "$(dirname "$(readlink -f "$PYBIN")")/.." && pwd)"
cp -R "$PYHOME" "$RES/python"
rm -f "$RES/python/lib/python$PYVER/EXTERNALLY-MANAGED"
PY="$RES/python/bin/python$PYVER"

echo "• knihovny…"
uv pip install --python "$PY" --break-system-packages -r "$ROOT/agent/requirements.txt" -r "$ROOT/server/requirements.txt" >/dev/null
find "$RES/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$RES/python/lib/python$PYVER/test" "$RES/python/lib/python$PYVER/idlelib" "$RES/python/share"

echo "• kód Tvora…"
rsync -a --exclude '.venv' --exclude '.env' --exclude 'settings.json' --exclude 'doupe' --exclude '*.log' \
  --exclude '.tvor.pid' --exclude '__pycache__' "$ROOT/agent/" "$RES/agent/"
cp "$ROOT/balicek/zavadec.py" "$RES/zavadec.py"
SHA="${TVOR_SHA:-$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo "")}"
VETEV="${TVOR_VETEV:-$(git -C "$ROOT" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")}"
printf '{"sha": "%s", "cas": %s, "vetev": "%s"}\n' "$SHA" "$(date +%s)" "$VETEV" > "$RES/agent/.verze.json"

echo "• spouštěč…"
INC="$("$PY" -c 'import sysconfig;print(sysconfig.get_paths()["include"])')"
LIBDIR="$RES/python/lib"
clang -O2 -mmacosx-version-min=12.0 -arch "$(uname -m)" -I"$INC" "$ROOT/balicek/launcher.c" \
  -L"$LIBDIR" -lpython"$PYVER" -Wl,-rpath,@executable_path/../Resources/python/lib -o "$C/MacOS/Tvor"
# libpython musí jít najít přes @rpath (python-build-standalone ji tak obvykle už má)
DYLIB="$LIBDIR/libpython$PYVER.dylib"
install_name_tool -id "@rpath/libpython$PYVER.dylib" "$DYLIB" 2>/dev/null || true
OLD="$(otool -L "$C/MacOS/Tvor" | awk '/libpython/{print $1; exit}')"
[ "$OLD" != "@rpath/libpython$PYVER.dylib" ] && install_name_tool -change "$OLD" "@rpath/libpython$PYVER.dylib" "$C/MacOS/Tvor"

echo "• Info.plist a ikona…"
cat > "$C/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>cz.tvor.agent</string>
  <key>CFBundleName</key><string>Tvor</string>
  <key>CFBundleDisplayName</key><string>Tvor</string>
  <key>CFBundleExecutable</key><string>Tvor</string>
  <key>CFBundleIconFile</key><string>Tvor</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERZE</string>
  <key>CFBundleVersion</key><string>$VERZE</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppleEventsUsageDescription</key><string>Tvor ovládá Safari a Chrome, aby za tebe hledal, četl a psal.</string>
  <key>NSScreenCaptureUsageDescription</key><string>Tvor vidí obrazovku, aby věděl, kam kliknout.</string>
</dict></plist>
PL
if [ -f "$ROOT/agent/icon.png" ]; then
  IS="$(mktemp -d)/Tvor.iconset"; mkdir -p "$IS"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$ROOT/agent/icon.png" --out "$IS/icon_${s}x${s}.png" >/dev/null
    sips -z $((s*2)) $((s*2)) "$ROOT/agent/icon.png" --out "$IS/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$IS" -o "$RES/Tvor.icns"
fi

echo "• podpis ($IDENT)…"
SIGN=(codesign --force --timestamp --options runtime -s "$IDENT")
[ "$IDENT" = "-" ] && SIGN=(codesign --force -s -)
# zevnitř ven: knihovny, pak spustitelné soubory Pythonu, nakonec aplikace s oprávněními
find "$RES" -type f \( -name "*.so" -o -name "*.dylib" \) -print0 | xargs -0 -n 50 "${SIGN[@]}"
# (univerzální binárky vypíše `file` i po architekturách: „cesta (for architecture x86_64)“ → jen cesta, jednou)
find "$RES" -type f -perm -u+x ! -name "*.py" ! -name "*.sh" ! -name "*.command" ! -name "*.so" ! -name "*.dylib" -print0 \
  | xargs -0 file | awk -F: '/Mach-O/{print $1}' | sed 's/ (for architecture [^)]*)$//' | sort -u | while read -r f; do "${SIGN[@]}" --entitlements "$ROOT/balicek/Tvor.entitlements" "$f"; done
"${SIGN[@]}" --entitlements "$ROOT/balicek/Tvor.entitlements" "$APP"
codesign --verify --deep --strict "$APP"

notar() {   # notar soubor
  [ -n "${TVOR_NOTAR:-}" ] && [ "$IDENT" != "-" ] || return 0
  echo "• notarizace $(basename "$1") (pár minut)…"
  xcrun notarytool submit "$1" --keychain-profile "$TVOR_NOTAR" --wait
}
if [ -n "${TVOR_NOTAR:-}" ] && [ "$IDENT" != "-" ]; then
  ZIP="$OUT/Tvor.zip"; ditto -c -k --keepParent "$APP" "$ZIP"
  notar "$ZIP" && xcrun stapler staple "$APP"; rm -f "$ZIP"
fi

echo "• DMG…"
DMG="$OUT/Tvor-$VERZE.dmg"; STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"; ln -s /Applications "$STAGE/Aplikace"
rm -f "$DMG"; hdiutil create -volname "Tvor" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG" >/dev/null
[ "$IDENT" != "-" ] && codesign --force --timestamp -s "$IDENT" "$DMG"
notar "$DMG" && { [ -z "${TVOR_NOTAR:-}" ] || xcrun stapler staple "$DMG"; }
echo "✅ $DMG"
