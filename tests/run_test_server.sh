#!/bin/bash
# Spustí test_server.py i s tím, co potřebuje: falešný Anthropic (9901) a server Tvora (9900).
cd "$(dirname "$0")/.."
P="${PY:-agent/.venv/bin/python}"
rm -rf /tmp/tvor-test.db /tmp/upstream_seen.json /tmp/tvor-test-weby
export TVOR_DB=/tmp/tvor-test.db TVOR_WEBY=/tmp/tvor-test-weby ANTHROPIC_API_KEY=sk-ant-PAVEL ANTHROPIC_BASE_URL=http://127.0.0.1:9901 TVOR_PORT=9900 \
  TVOR_PLANY='{"mini":{"strop_usd":0.000001,"modely":["claude-haiku-5-5"],"za_minutu":5,"webu":0}}'
(cd tests && exec "../$P" -m uvicorn fake_upstream:app --port 9901 --log-level warning) & UP=$!
"$P" server/tvor_server.py >/dev/null 2>&1 & SRV=$!
trap 'kill $UP $SRV 2>/dev/null' EXIT
sleep 3
"$P" tests/test_server.py server
