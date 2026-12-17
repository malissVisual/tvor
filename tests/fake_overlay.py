"""Fake overlay.py for tests: says ready, logs every command (JSON lines) to argv[1], acks walk/click."""
import json
import sys

log = open(sys.argv[1], "a", encoding="utf-8")
print(json.dumps({"ready": True, "screen": [1280, 800], "panel": False}), flush=True)
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    m = json.loads(line)
    log.write(json.dumps(m, ensure_ascii=False) + "\n")
    log.flush()
    c, i = m.get("cmd"), m.get("id")
    if c == "quit":
        break
    if c == "walk" and i is not None:
        print(json.dumps({"ack": i, "event": "done"}), flush=True)
    elif c == "click" and i is not None:
        print(json.dumps({"ack": i, "event": "tap"}), flush=True)
        print(json.dumps({"ack": i, "event": "done"}), flush=True)
