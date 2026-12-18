# Živá zkouška „Podle videa“ na Macu: stáhne přepis a snímky ze skutečného YouTube a nechá Clauda udělat plán.
# Nic na Macu neovládá a nic neprovádí (jen rozbor a plán).  Klíč bere z agent/.env.
#   agent/.venv/bin/python tests/live/navod_live.py agent "https://youtu.be/84B3GGI5WFQ" ["poznámka"] [--safari]
# --safari: otevře video ve vlastním okně Safari (jako tvor) a zkusí i metadata, přepis a snímky ze stránky;
#           potřebuje v Safari „Vývojář → Povolit JavaScript z Apple Events“.  Okno na konci zavře.
import json, os, sys, time
SAFARI = "--safari" in sys.argv
sys.argv = [a for a in sys.argv if a != "--safari"]
AGENT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "agent")
sys.path.insert(0, AGENT)
from dotenv import load_dotenv
load_dotenv(os.path.join(os.environ.get("TVOR_ENV_DIR") or AGENT, ".env"))
import navod as N

url = sys.argv[2] if len(sys.argv) > 2 else "https://www.youtube.com/watch?v=84B3GGI5WFQ"
note = sys.argv[3] if len(sys.argv) > 3 else ""
kind, arg = N.prikaz(url + " " + note)
t0 = time.monotonic()
sp, sf = None, None
if SAFARI:
    import safari as SF
    sf = SF.Safari(rect=(80, 80, 1180, 800))
    sf.open(arg["url"], timeout=12)

    class Sp:
        def my_browser(self):
            return sf
    sp = Sp()
try:
    v = N.stahni(arg["id"], arg["url"], spider=sp)
    if sp is not None:                       # ze stránky zvlášť, ať je vidět, co funguje i bez yt-dlp
        print("stránka – metadata:", (N._meta_stranka(sp, arg["id"]) or {}).get("nazev"))
        print("stránka – přepis: %d segmentů" % len(N._prepis_stranka(sp)))
        try:
            fr = N._snimky_stranka(sp, [60.0, 600.0])
            print("stránka – snímky: %d (%s)" % (len(fr), ", ".join("%d B" % len(b) for _, b in fr)))
            if fr:
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "navod_snimek.jpg"), "wb") as f:
                    f.write(fr[-1][1])
        except Exception as e:
            print("stránka – snímky: chyba", e)
finally:
    if sf is not None and sf.win is not None:
        try:
            SF.osa('on run argv\n tell application "Safari" to close window id ((item 1 of argv) as integer)\nend run',
                   sf.win)
        except Exception as e:
            print("okno Safari nejde zavřít:", e)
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
