#!/bin/bash
# 🕷️ Web Spider – spouštěč (Mac). Nepotřebuje nainstalovaný Python.
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
LOG="$PWD/spider.log"
PY=.venv/bin/python

echo "🕷️  Web Spider se probouzí…"

ensure_uv() {
  command -v uv >/dev/null 2>&1 && return 0
  curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >>"$LOG" 2>&1
  command -v uv >/dev/null 2>&1
}

if [ ! -x "$PY" ] || [ ! -f .venv/.ready ]; then
  echo "   První spuštění – připravuju vše potřebné (1–3 minuty, jen jednou)…"
  if ! ensure_uv; then
    osascript -e 'display alert "Web Spider" message "Nepodařilo se stáhnout instalátor (uv). Je Mac online?"' 2>/dev/null
    echo "Nepodařilo se stáhnout instalátor (uv)."; exit 1
  fi
  echo "   • Python…"
  # nefunkční .venv (např. smazaný Python) zahodit; </dev/null = uv se nesmí na nic ptát (výstup jde do logu)
  [ -x "$PY" ] || { rm -rf .venv; uv venv --python 3.12 .venv </dev/null >>"$LOG" 2>&1; } \
    || { echo "Chyba – viz spider.log"; exit 1; }
  echo "   • knihovny…"
  uv pip install --python "$PY" -r requirements.txt </dev/null >>"$LOG" 2>&1 || { echo "Chyba – viz spider.log"; exit 1; }
  echo "   • prohlížeč pro pavouka…"
  "$PY" -m playwright install --no-shell chromium >>"$LOG" 2>&1 || { echo "Chyba – viz spider.log"; exit 1; }
  touch .venv/.ready
  echo "   ✅ Hotovo."
else
  # existující prostředí: doinstalovat, co přibylo (levné kontroly)
  if [ requirements.txt -nt .venv/.ready ]; then
    echo "   • aktualizuju knihovny…"
    ensure_uv && uv pip install --python "$PY" -r requirements.txt >>"$LOG" 2>&1 && touch .venv/.ready
    # nová verze Playwrightu = jiný build prohlížeče (když už je stažený, nic se nestahuje)
    "$PY" -m playwright install --no-shell chromium >>"$LOG" 2>&1 \
      || "$PY" -m playwright install chromium >>"$LOG" 2>&1
  fi
  if [ "$(uname)" = "Darwin" ] && ! "$PY" -c 'import AppKit' >/dev/null 2>&1; then
    echo "   • pavouk na plochu (pyobjc)…"
    ensure_uv && uv pip install --python "$PY" pyobjc-framework-Cocoa >>"$LOG" 2>&1 \
      || echo "   (pavouk na plochu se nenainstaloval – poběží jen v prohlížeči, viz spider.log)"
  fi
  # doupě (okno tvora) je stránka ve WKWebView; bez něj tvor použije jednoduché nativní okno
  if [ "$(uname)" = "Darwin" ] && "$PY" -c 'import AppKit' >/dev/null 2>&1 \
     && ! "$PY" -c 'import WebKit' >/dev/null 2>&1; then
    echo "   • doupě tvora (pyobjc WebKit)…"
    ensure_uv && uv pip install --python "$PY" pyobjc-framework-WebKit >>"$LOG" 2>&1 \
      || echo "   (doupě se nenainstalovalo – tvor použije jednoduché okno, viz spider.log)"
  fi
fi

# macOS (od verze 26) připisuje Zpřístupnění / Záznam obrazovky přímo Pythonu tvora.  .venv proto musí ukazovat na
# PŘESNOU verzi Pythonu (cpython-3.12.16-…), ne na „cpython-3.12-…“, kterou uv při aktualizaci přesměruje na nový
# soubor – jinak by macOS po každé aktualizaci povolení „zapomněl“.
if [ "$(uname)" = "Darwin" ] && [ -L .venv/bin/python ]; then
  real="$(readlink -f .venv/bin/python 2>/dev/null)"
  if [ -n "$real" ] && [ -x "$real" ] && [ "$(readlink .venv/bin/python)" != "$real" ]; then
    ln -sfn "$real" .venv/bin/python
  fi
fi

# místní server Tvora (mozek): když na něj agent ukazuje (TVOR_SERVER=http://127.0.0.1:…) a neběží, pustit ho na pozadí
# – Tvor.app pak běží úplně bez Terminálu i po restartu Macu
SRV_URL="$(sed -n 's/^TVOR_SERVER=//p' .env 2>/dev/null | tail -1)"
case "$SRV_URL" in
  http://127.0.0.1:*|http://localhost:*)
    if [ -f ../server/tvor_server.py ] && [ -f ../server/.env ] && ! curl -s -o /dev/null "$SRV_URL/"; then
      SRV_PORT="${SRV_URL##*:}"; SRV_PORT="${SRV_PORT%%/*}"
      (cd ../server && TVOR_PORT="$SRV_PORT" nohup "../agent/$PY" tvor_server.py </dev/null >>server.log 2>&1 &) >/dev/null 2>&1
      for i in $(seq 1 20); do curl -s -o /dev/null "$SRV_URL/" && break; sleep 0.5; done
    fi ;;
esac

echo $$ > .tvor.pid       # instalátor podle toho pozná a ukončí starou běžící kopii
exec "$PY" agent.py "$@"
