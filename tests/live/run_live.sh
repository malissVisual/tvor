#!/bin/bash
# Živý test spolehlivosti: pustí Tvora v Terminálu s jedním úkolem, počká na výsledek (nejvýš LIMIT s), zapíše ho.
# Použití: tests/live/run_live.sh <štítek> "<úkol>" [LIMIT]
cd "$(dirname "$0")/../../agent"
LABEL="$1"; TASK="$2"; LIMIT="${3:-420}"
OUT="$PWD/../tests/live/vysledky.jsonl"
TMP="$(mktemp)"
# přes `open -a Terminal` (jako dvojklik): jen tak macOS dá Terminálu jeho oprávnění (Záznam obrazovky,
# Zpřístupnění). Skript spuštěný přes AppleScript „do script“ je dostane od toho, kdo ho poslal.
RUN="$(mktemp /tmp/tvor-live-XXXXXX).command"
cat > "$RUN" <<CMD
#!/bin/bash
cd $(printf %q "$PWD")
SPIDER_MAX_TASKS=1 SPIDER_RESULT_FILE=$(printf %q "$TMP") SPIDER_ASK_WAIT=20 ./start.sh $(printf %q "$TASK")
exit
CMD
chmod +x "$RUN"
open -a Terminal "$RUN"
t=0
while [ $t -lt "$LIMIT" ] && [ ! -s "$TMP" ]; do sleep 3; t=$((t+3)); done
if [ ! -s "$TMP" ]; then
  pkill -f "agent/.venv/bin/python agent.py" ; sleep 2
  echo "{\"task\": $(python3 -c 'import json,sys;print(json.dumps(sys.argv[1]))' "$TASK"), \"timeout\": true, \"s\": $LIMIT}" > "$TMP"
fi
sleep 3; pkill -f "\.venv/bin/python agent.py" 2>/dev/null
python3 - "$LABEL" "$TMP" >> "$OUT" <<'PY'
import json, sys
r = json.loads(open(sys.argv[2]).read().splitlines()[-1]); r["label"] = sys.argv[1]; print(json.dumps(r, ensure_ascii=False))
PY
tail -1 "$OUT" | cut -c1-300
