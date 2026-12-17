# Živá zkouška „Podle videa“ na Macu: stáhne přepis a snímky ze skutečného YouTube a nechá Clauda udělat plán.
# Nic na Macu neovládá a nic neprovádí (jen rozbor a plán).  Klíč bere z agent/.env.
#   agent/.venv/bin/python tests/live/navod_live.py agent "https://youtu.be/84B3GGI5WFQ" ["poznámka"]
import json, os, sys, time
AGENT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "agent")
sys.path.insert(0, AGENT)
from dotenv import load_dotenv
load_dotenv(os.path.join(os.environ.get("TVOR_ENV_DIR") or AGENT, ".env"))
import navod as N

url = sys.argv[2] if len(sys.argv) > 2 else "https://www.youtube.com/watch?v=84B3GGI5WFQ"
note = sys.argv[3] if len(sys.argv) > 3 else ""
kind, arg = N.prikaz(url + " " + note)
t0 = time.monotonic()
v = N.stahni(arg["id"], arg["url"])
print("STAŽENO za %.1f s: název=%r, délka=%ss, kapitol=%d, přepis=%s/%s (%d slov), snímků=%d" % (
    time.monotonic() - t0, v["nazev"], v["delka"], len(v["kapitoly"]), v["zdroj_prepisu"] or "-", v["jazyk"] or "-",
    sum(len(t.split()) for _, t in v["prepis"]), len(v["snimky"])))
for e in v["chyby"]:
    print("  chyba:", e)
key = os.getenv("ANTHROPIC_API_KEY", "").strip()
if not key:
    sys.exit("chybí ANTHROPIC_API_KEY v agent/.env")
from anthropic import Anthropic
if key.startswith("tvor_"):
    srv = open(os.path.join(AGENT, "server.txt")).readline().strip()
    client = Anthropic(api_key=key, base_url=srv, max_retries=3, timeout=300)
else:
    client = Anthropic(api_key=key, max_retries=3, timeout=300)
model = os.getenv("SPIDER_MODEL", "claude-sonnet-5-5")
t1 = time.monotonic()
plan = N.analyzuj(client, model, v, arg["note"])
print("\nPLÁN za %.1f s (%s):\n" % (time.monotonic() - t1, model))
print(N.karta_cs(plan))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "navod_plan.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(plan, f, ensure_ascii=False, indent=1)
print("\nuloženo:", out)
