#!/bin/bash
# Tvor – spuštění dvojklikem. Poprvé se zeptá na Anthropic API klíč a e-mail, pak už nic.
# Spustí lokální server Tvora (mozek) a agenta. Klíče jsou jen v .env (necommitují se).
cd "$(dirname "$0")"
ROOT="$PWD"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
SRV_ENV="$ROOT/server/.env"
AG_ENV="$ROOT/agent/.env"
PORT="${TVOR_PORT:-8080}"
ADRESA="http://127.0.0.1:$PORT"
PY="$ROOT/agent/.venv/bin/python"
umask 077

dialog() {  # dialog "otázka" [skryté]
  local hidden=""; [ -n "$2" ] && hidden="with hidden answer"
  osascript -e "text returned of (display dialog \"$1\" default answer \"\" $hidden with title \"Tvor\")" 2>/dev/null
}
klic_plati() {
  [ "$(curl -s -o /dev/null -w '%{http_code}' https://api.anthropic.com/v1/models \
       -H "x-api-key: $1" -H 'anthropic-version: 2023-06-01')" = "200" ]
}

# 1) prostředí (Python, knihovny, prohlížeč) – udělá start.sh; tady jen když ještě není
if [ ! -f agent/.venv/.ready ]; then
  echo "🕷️  První spuštění – instaluju (1–3 minuty)…"
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >/dev/null 2>&1
  (cd agent && uv venv --python 3.12 .venv >/dev/null 2>&1 \
    && uv pip install --python .venv/bin/python -r requirements.txt >/dev/null 2>&1 \
    && .venv/bin/python -m playwright install --no-shell chromium >/dev/null 2>&1 && touch .venv/.ready) \
    || { echo "Instalace selhala."; exit 1; }
fi
"$PY" -c 'import fastapi, uvicorn, httpx, dotenv' 2>/dev/null \
  || uv pip install --python "$PY" -r server/requirements.txt >/dev/null 2>&1

# 2) Anthropic API klíč pro server (jen poprvé)
KEY="$(sed -n 's/^ANTHROPIC_API_KEY=//p' "$SRV_ENV" 2>/dev/null)"
until [ -n "$KEY" ] && klic_plati "$KEY"; do
  [ -n "$KEY" ] && osascript -e 'display alert "Tvor" message "Tenhle klíč Anthropic nepřijal. Vytvoř ho na console.anthropic.com → API Keys → Create Key (začíná sk-ant-api…) a zkontroluj kredit v Billing."' >/dev/null 2>&1
  KEY="$(dialog 'Vlož Anthropic API klíč (sk-ant-api…) z console.anthropic.com:' hidden)" || exit 1
  KEY="$(printf %s "$KEY" | tr -d '[:space:]')"
done
grep -q '^ANTHROPIC_API_KEY=' "$SRV_ENV" 2>/dev/null || printf 'ANTHROPIC_API_KEY=%s\n' "$KEY" > "$SRV_ENV"

# 3) server Tvora (když ještě neběží)
if ! curl -s -o /dev/null "$ADRESA/"; then
  echo "🧠 Spouštím server Tvora na $ADRESA…"
  (cd server && TVOR_PORT="$PORT" nohup "$PY" tvor_server.py </dev/null >"$ROOT/server/server.log" 2>&1 &) >/dev/null 2>&1
  for i in $(seq 1 20); do curl -s -o /dev/null "$ADRESA/" && break; sleep 0.5; done
fi

# 4) klíč zákazníka tvor_… pro agenta (jen poprvé)
if ! grep -q '^ANTHROPIC_API_KEY=tvor_' "$AG_ENV" 2>/dev/null; then
  EMAIL="$(dialog 'Tvůj e-mail (pro účet v Tvorovi):')" || exit 1
  TK="$(cd server && "$PY" tvor_server.py pridej "$EMAIL" start | tail -1)"
  case "$TK" in tvor_*) ;; *) echo "Nepodařilo se vytvořit klíč: $TK"; exit 1;; esac
  { printf 'ANTHROPIC_API_KEY=%s\nTVOR_SERVER=%s\n' "$TK" "$ADRESA"
    grep -v -e '^ANTHROPIC_API_KEY=' -e '^TVOR_SERVER=' "$AG_ENV" 2>/dev/null || true; } > "$AG_ENV.new" && mv "$AG_ENV.new" "$AG_ENV"
fi

# 5) agent
exec "$ROOT/agent/start.sh" "$@"
