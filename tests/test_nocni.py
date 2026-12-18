# Noční směna a plánovač: trvalá evidence běhů (beh.jsonl), zámek proti souběhu, zámek po pádu, povolené okno,
# žádné dohánění zmeškaných oken (po probuzení nejvýš 1 běh), nasadit / zahodit / vrátit.
# Spuštění: python3 tests/test_nocni.py agent
import datetime as DT, json, os, subprocess, sys, tempfile, threading, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
import den_ui
import nocni as N

fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

N.BASE = tempfile.mkdtemp()
def zive():
    h, c = den_ui.current_html(N.BASE)
    return h.rstrip("\n"), c
def settings(**kw):
    json.dump(kw, open(os.path.join(N.BASE, "settings.json"), "w"))

# --- příkazy ---------------------------------------------------------------------------------------------------
ok(N.prikaz("noční směna") == ("smena", None) and N.prikaz("noční směna 3") == ("smena", 3), "příkaz noční směna")
ok(N.prikaz("nasadit") == ("nasadit", None) and N.prikaz("zahodit") == ("zahodit", None), "příkazy nasadit / zahodit")
ok(N.prikaz("nasaď mi nový web na server") is None, "běžný úkol není příkaz")

# --- evidence běhu ------------------------------------------------------------------------------------------------
r = N.beh("smena", lambda: {"answer": "hotovo 2 kola"}, spusteni="prikaz")
ok(r == {"answer": "hotovo 2 kola"}, "běh vrátí výsledek práce")
b = N.behy()
ok(len(b) == 1 and b[0]["vysledek"] == "ok" and b[0]["zacatek"] and b[0]["konec"] >= b[0]["zacatek"] and b[0]["id"],
   "evidence: začátek, konec, výsledek, id (%s)" % b)
ok(os.path.isfile(os.path.join(N.BASE, "dilna", "beh.jsonl")) and not os.path.exists(N._zamek_path("smena")),
   "beh.jsonl vedle dat noční směny, zámek po běhu uvolněný")
try:
    N.beh("smena", lambda: 1 / 0)
except ZeroDivisionError:
    pass
ok(N.behy()[-1]["vysledek"] == "chyba" and not os.path.exists(N._zamek_path("smena")), "chyba v běhu: zapsaná, zámek pryč")
class TaskStopped(Exception): pass
try:
    N.beh("smena", lambda: (_ for _ in ()).throw(TaskStopped()))
except TaskStopped:
    pass
ok(N.behy()[-1]["vysledek"] == "zastaveno", "Stop se zapíše jako zastaveno a výjimka projde dál")

# --- souběh = 1 běh --------------------------------------------------------------------------------------------
started, gate = [], threading.Event()
def prace():
    started.append(1); gate.wait(3); return "ok"
out = []
ths = [threading.Thread(target=lambda: out.append(N.beh("smena", prace))) for _ in range(5)]
for t in ths: t.start()
time.sleep(0.4); gate.set()
for t in ths: t.join(5)
ok(len(started) == 1 and out.count("ok") == 1 and sum(1 for x in out if x is N.OBSAZENO) == 4,
   "5 souběžných spuštění téže práce = 1 běh (%d)" % len(started))
gate.clear(); started.clear()
th = threading.Thread(target=lambda: N.beh("smena", prace)); th.start(); time.sleep(0.2)
res = N.proved(("nasadit", None), None, None, "m")
ok("běží noční směna" in res["answer"], "nasadit během běžící směny počká (nepřepisuje se pod ní)")
res = N.proved(("smena", 2), None, None, "m")
ok("už běží" in res["answer"], "druhá noční směna příkazem se nespustí")
gate.set(); th.join(5)

# --- zámek po pádu se uvolní ----------------------------------------------------------------------------------
p = subprocess.Popen([sys.executable, "-c", "pass"]); p.wait()          # pid procesu, který už neběží
os.makedirs(os.path.dirname(N._zamek_path("smena")), exist_ok=True)
json.dump({"pid": p.pid, "prace": "smena", "od": time.time() - 60, "id": "padly"}, open(N._zamek_path("smena"), "w"))
N.zapis_beh({"id": "padly", "udalost": "zacatek", "prace": "smena", "spusteni": "plan", "cas": time.time() - 60, "pid": p.pid})
ok(next(x for x in N.behy() if x["id"] == "padly")["vysledek"] == "preruseno", "běh bez konce po pádu = přerušený")
ok(N.beh("smena", lambda: "po pádu") == "po pádu", "zámek po pádu (mrtvý pid) se uvolní a práce poběží")
json.dump({"pid": os.getpid(), "prace": "smena", "od": time.time(), "id": "x"}, open(N._zamek_path("smena"), "w"))
ok(N.beh("smena", lambda: "stejny pid") == "stejny pid", "zámek se stejným pid, který proces nedrží (restart) = po pádu")
live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
try:
    json.dump({"pid": live.pid, "prace": "smena", "od": time.time(), "id": "zivy"}, open(N._zamek_path("smena"), "w"))
    ok(N.beh("smena", lambda: "nesmi") is N.OBSAZENO, "zámek živého procesu se nepřebírá")
    json.dump({"pid": live.pid, "prace": "smena", "od": time.time() - N.ZAMEK_MAX_S - 10, "id": "zivy"},
              open(N._zamek_path("smena"), "w"))
    ok(N.beh("smena", lambda: "stary") == "stary", "zámek starší než nejdelší směna se uvolní")
finally:
    live.kill(); live.wait()
open(N._zamek_path("smena"), "w").write("{rozbit")
os.utime(N._zamek_path("smena"), (time.time() - 60, time.time() - 60))
ok(N.beh("smena", lambda: "rozbity") == "rozbity", "rozbitý starý zámek se uvolní")

# --- povolené okno a plánovač ------------------------------------------------------------------------------------
open(os.path.join(N.BASE, "dilna", "beh.jsonl"), "w").close()
D0 = DT.datetime(2026, 12, 1)
behy = []
spust = lambda: behy.append(1) or "noc"
ok(N.nastaveni() == (False, ("01:00", "06:00")) or not os.path.exists(os.path.join(N.BASE, "settings.json")),
   "bez nastavení: výchozí okno 1:00–6:00")
ok(N.tik(now=D0.replace(hour=2), spust=spust) is None and not behy, "noční směna vypnutá → plánovač nic nespustí")
settings(nocni_smena=True)
ok(N.nastaveni() == (True, ("01:00", "06:00")), "zapnutá, bez okna → výchozí 1:00–6:00")
ok(N.tik(now=D0.replace(hour=12), spust=spust) is None and N.tik(now=D0.replace(hour=0, minute=59), spust=spust) is None
   and N.tik(now=D0.replace(hour=6), spust=spust) is None and not behy, "mimo okno nic (12:00, 0:59, 6:00)")
ok(N.tik(now=D0.replace(hour=1, minute=5), spust=spust) == "noc" and len(behy) == 1, "v okně 1 běh")
for m in (10, 30, 50):
    N.tik(now=D0.replace(hour=2, minute=m), spust=spust)
ok(len(behy) == 1, "další tiky v tomtéž okně už nic nespustí")
# Mac spal 3 noci (zmeškaná okna 2., 3. a 4. 12.) a probudí se 5. 12. ve 3:00
for h in range(3):
    N.tik(now=(D0 + DT.timedelta(days=4)).replace(hour=3, minute=h), spust=spust)
ok(len(behy) == 2, "3 zmeškaná okna se nedohánějí: po probuzení nejvýš 1 běh (%d)" % (len(behy) - 1))
N.tik(now=(D0 + DT.timedelta(days=4)).replace(hour=9), spust=spust)
N.tik(now=(D0 + DT.timedelta(days=6)).replace(hour=11), spust=spust)
ok(len(behy) == 2, "probuzení mimo okno = žádné dohánění")
plan = [x for x in N.behy() if x.get("spusteni") == "plan"]
ok(len(plan) == 2 and all(x["vysledek"] == "ok" for x in plan), "plánované běhy jsou v evidenci")
settings(nocni_smena=True, nocni_okno="22:30-04:00")
ok(N.aktualni_okno(DT.datetime(2026, 12, 10, 23, 0)) is not None and N.aktualni_okno(DT.datetime(2026, 12, 11, 3, 0))
   and N.aktualni_okno(DT.datetime(2026, 12, 11, 12, 0)) is None, "okno přes půlnoc (22:30–4:00) z nastavení")
w = N.aktualni_okno(DT.datetime(2026, 12, 11, 3, 0))
ok(w[0] == DT.datetime(2026, 12, 10, 22, 30), "ve 3:00 patří běh k oknu, které začalo včera")
N.tik(now=DT.datetime(2026, 12, 10, 23, 0), spust=spust)
N.tik(now=DT.datetime(2026, 12, 11, 3, 0), spust=spust)
ok(len(behy) == 3, "přes půlnoc: jedno okno = jeden běh")
settings(nocni_smena=True, nocni_okno="nesmysl")
ok(N.nastaveni()[1] == ("01:00", "06:00"), "neplatné okno → výchozí")
# souběh plánovače a ruční směny: plánovač při běžící směně nic nespustí
gate.clear(); started.clear()
th = threading.Thread(target=lambda: N.beh("smena", prace)); th.start(); time.sleep(0.2)
ok(N.tik(now=DT.datetime(2026, 12, 20, 2, 0), spust=spust) is None and len(behy) == 3,
   "plánovač za běžící ruční směny nespustí druhou")
gate.set(); th.join(5)
ok(N.tik(now=DT.datetime(2026, 12, 20, 2, 30), spust=spust) == "noc", "po jejím konci v okně proběhne")

# --- plánovaná směna skončí s koncem okna ------------------------------------------------------------------------
class Sp:
    def check_quit(self): pass
sm = N.Smena.__new__(N.Smena)
sm.spider, sm.tokeny, sm.t0, sm.do_okna = Sp(), 0, time.monotonic(), time.time() - 1
try:
    sm.check(); ok(False, "konec okna ukončí směnu")
except N.Konec as k:
    ok("okno" in str(k), "konec povoleného okna ukončí plánovanou směnu (%s)" % k)

# --- nasadit / zahodit / vrátit ------------------------------------------------------------------------------------
ok("není žádný návrh" in N.nasadit(), "nasadit bez návrhu")
navrh = den_ui.DEN_HTML.replace("</style>", "/* noční úprava */</style>", 1)
ok(not den_ui.check_html(den_ui.stamp(navrh)), "testovací návrh projde pravidly")
N._write(N.kandidat_path(), den_ui.stamp(navrh))
r = N.proved(("nasadit", None), None, None, "m")
ok("Nasazeno" in r["answer"] and zive() == (navrh.rstrip("\n"), True), "nasadit: návrh je živá verze")
ok("už je nasazené" in N.nasadit(), "podruhé už nasazené")
navrh2 = navrh.replace("noční úprava", "druhá úprava")
N._write(N.kandidat_path(), den_ui.stamp(navrh2))
r = N.proved(("nasadit", None), None, None, "m")
ok(any(f.startswith("den-") for f in os.listdir(os.path.join(N.BASE, "zalohy"))), "nasazení zálohuje předchozí živou verzi")
N._write(N.kandidat_path(), den_ui.stamp(navrh.replace("noční úprava", "zamítnutá")))
r = N.proved(("zahodit", None), None, None, "m")
ok("odložil" in r["answer"] and not os.path.exists(N.kandidat_path())
   and any(f.startswith("zahozeno-") for f in os.listdir(os.path.join(N.BASE, "dilna"))), "zahodit: návrh odložený, ne smazaný")
ok(zive() == (navrh2.rstrip("\n"), True), "zahozený návrh živou verzi nezměnil")
ok("V dílně nic není" in N.proved(("zahodit", None), None, None, "m")["answer"], "zahodit bez návrhu")
r = N.proved(("vratit", None), None, None, "m")
ok("Vráceno" in r["answer"] and zive() == (den_ui.DEN_HTML.rstrip("\n"), False), "vrátit: zpět tovární doupě")
ok({"nasadit", "zahodit", "vratit"} <= {x["prace"] for x in N.behy() if x["vysledek"] == "ok"},
   "nasadit / zahodit / vrátit jsou v evidenci")
ok("Zatím žádná noční směna" in N.proved(("zprava", None), None, None, "m")["answer"], "zpráva")

print("\n%s (%d chyb)" % ("VŠE OK" if not fails else "CHYBY", fails))
sys.exit(1 if fails else 0)
