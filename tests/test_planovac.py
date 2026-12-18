"""Plánovač (zadání odd. 10): kolo obchodníka, kolo Sítí a stažení aktualizace jdou přes nocni.beh –
trvalá evidence (dilna/beh.jsonl), souběh téže práce = 1 běh, zámek se po pádu uvolní, zmeškané intervaly
se nedohánějí (po probuzení nejvýš 1 běh).  Spuštění: python3 tests/test_planovac.py [agent]"""
import json, os, subprocess, sys, tempfile, threading, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "agent"))
import nocni as N
import obchod as OB
import prodej as PR
import socialni as SO
import aktualizace as A

fails = 0


def ok(c, msg):
    global fails
    print(("ok  " if c else "FAIL"), msg)
    fails += 0 if c else 1


TMP = tempfile.mkdtemp()
N.BASE = os.path.join(TMP, "nocni")                      # evidence běhů a zámky (dilna/) jen v dočasné složce
SO.BASE = os.path.join(TMP, "socialni")
OB.BASE = PR.BASE = os.path.join(TMP, "obchod")
os.makedirs(OB.BASE, exist_ok=True)
A.LOG = os.path.join(TMP, "aktualizace.log")
A._nastaveni = lambda: {}
os.environ["TVOR_AKTUALIZACE"] = "1"


def zaznamy():
    try:
        with open(N.beh_path(), encoding="utf-8") as f:
            return [json.loads(ln) for ln in f if ln.strip()]
    except OSError:
        return []


def mrtvy_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def stary_zamek(prace):
    path = N._zamek_path(prace)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"pid": mrtvy_pid(), "prace": prace, "od": time.time() - 60, "id": "padly"}, f)
    return path


def soubeh(fn_pomalu, fn_druhy, start, hotovo):
    """fn_pomalu běží ve vlákně, dokud se nenastaví hotovo; mezitím zavolá fn_druhy.  → (výsledek 1, výsledek 2)"""
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("a", fn_pomalu()))
    th.start()
    ok(start.wait(5), "první běh se rozjel")
    out["b"] = fn_druhy()
    hotovo.set()
    th.join(10)
    return out.get("a"), out.get("b")


class Overlay:
    def send(self, *a, **kw):
        return True

    def status(self, *a):
        pass


class Spider:
    def __init__(self):
        self.overlay = Overlay()
        self.socialni = None
        self.obchod = None

    def check_quit(self):
        pass

    def stash(self, *a, **kw):
        pass


# =============================================================================================== obchod
print("-- obchod")
OB.uloz_profil(OB.profil())
start, hotovo, volani = threading.Event(), threading.Event(), []


def pomale_sezeni(client, spider, run_task, n=None):
    volani.append(n)
    start.set()
    hotovo.wait(10)
    return {"answer": "### Obchodník – 1 sezení", "sources": []}


OB.sezeni = pomale_sezeni
a, b = soubeh(lambda: OB.proved(("sezeni", 1), None, Spider(), None),
              lambda: OB.proved(("sezeni", 1), None, Spider(), None), start, hotovo)
ok(len(volani) == 1, "souběžné „obchod 1“ dvakrát = jedno sezení (%d)" % len(volani))
ok(a == {"answer": "### Obchodník – 1 sezení", "sources": []}, "první dostane výsledek sezení beze změny")
ok(b == {"answer": OB.OBSAZENO_TEXT, "sources": []}, "druhé slušně skončí (OBSAZENO)")
bb = N.behy(OB.PRACE)
ok(len(bb) == 1 and bb[0]["vysledek"] == "ok" and bb[0]["zacatek"] and bb[0]["konec"] >= bb[0]["zacatek"],
   "běh obchodníka je v beh.jsonl se začátkem, koncem a výsledkem")
ok(any(r.get("udalost") == "odmitnuto" and r.get("prace") == OB.PRACE for r in zaznamy()),
   "odmítnutý souběžný běh je zapsaný taky")
ok(not os.path.exists(N._zamek_path(OB.PRACE)), "po kole je zámek pryč")


def padle_sezeni(client, spider, run_task, n=None):
    raise RuntimeError("API spadlo")


OB.sezeni = padle_sezeni
try:
    OB.kolo(None, Spider(), None, 1)
    ok(False, "chyba sezení projde ven")
except RuntimeError:
    ok(True, "chyba sezení projde ven (jako dřív)")
ok(not os.path.exists(N._zamek_path(OB.PRACE)) and N.behy(OB.PRACE)[-1]["vysledek"] == "chyba",
   "po chybě se zámek uvolní a evidence zapíše chybu")
OB.sezeni = lambda client, spider, run_task, n=None: (volani.append(n), {"answer": "hotovo", "sources": []})[1]
stary_zamek(OB.PRACE)
ok(OB.kolo(None, Spider(), None, 1)["answer"] == "hotovo", "zámek po pádu procesu (mrtvý pid) kolo nezablokuje")
ok(any(r.get("udalost") == "zamek-uvolnen" and r.get("prace") == OB.PRACE for r in zaznamy()),
   "uvolnění starého zámku je v evidenci")

# zmeškané intervaly: poslední kolo před 10 h, interval 3 h → po probuzení jen jedno kolo
open(N.beh_path(), "w").close()
N.zapis_beh({"id": "stare", "udalost": "zacatek", "prace": OB.PRACE, "spusteni": "prikaz",
             "cas": time.time() - 10 * 3600, "pid": mrtvy_pid()})
N.zapis_beh({"id": "stare", "udalost": "konec", "prace": OB.PRACE, "cas": time.time() - 10 * 3600 + 60,
             "vysledek": "ok"})
del volani[:]
for _ in range(6):                                 # plánovač tiká několikrát po sobě po probuzení
    if OB.na_rade(3):
        OB.kolo(None, Spider(), None, 1)
ok(len(volani) == 1, "Mac spal 3 intervaly → po probuzení jedno kolo obchodníka (%d)" % len(volani))
ok(not OB.na_rade(3) and OB.na_rade(3, now=time.time() + 3 * 3600 + 1), "další kolo až za celý interval")
ok(not OB.na_rade(0), "SAM_KAZDYCH_H=0 → sám od sebe nic")

# =============================================================================================== Sítě
print("-- Sítě")
SO.OD, SO.DO = 0, 24                               # pracovní doba celý den (test nesmí záviset na hodině)
SO.KOLO_MIN = SO.KOLO_MAX = 30.0                   # plánovaná pauza mezi koly 30 min
SO.PAUZA_S = SO.PAUZA_ODP_S = SO.PAUZA_SLED_S = 0
SO.zapni()
start, hotovo, kola = threading.Event(), threading.Event(), []


def pomale_kolo(client, spider, task, extra=None):
    kola.append(extra.sit)
    start.set()
    hotovo.wait(10)
    return {"answer": "Kolo hotovo."}


a, b = soubeh(lambda: SO.kolo(None, Spider(), pomale_kolo, sit="facebook"),
              lambda: SO.kolo(None, Spider(), pomale_kolo, sit="facebook"), start, hotovo)
ok(kola == ["facebook"], "dvě souběžná kola Facebooku = jedno kolo (%s)" % kola)
ok(isinstance(a, dict) and "Kolo hotovo" in a["answer"], "první kolo vrátí běžné shrnutí")
ok(b == {"answer": SO.OBSAZENO_TEXT % "Facebook", "sources": []}, "druhé slušně skončí (OBSAZENO)")
st = SO.sst("facebook")
ok(st.get("running") is False and st.get("kol") == 1 and st.get("posledni_kolo", {}).get("veta") == "Kolo hotovo.",
   "stav sítě (running, počet kol, poslední kolo) se vede jako dřív – odmítnuté kolo ho nezměnilo")
bb = N.behy(SO.prace_site("facebook"))
ok(len(bb) == 1 and bb[0]["vysledek"] == "ok" and bb[0]["konec"] and bb[0]["spusteni"] == "prikaz",
   "kolo Sítí je v beh.jsonl (začátek, konec, výsledek)")
ok(not os.path.exists(N._zamek_path(SO.prace_site("facebook"))), "po kole je zámek sítě pryč")

# různé sítě (klony) běží souběžně dál – každá má svůj zámek
SO.nastav_cinnost("instagram", True)
start, hotovo, kola = threading.Event(), threading.Event(), []
a, b = soubeh(lambda: SO.kolo(None, Spider(), pomale_kolo, sit="facebook"),
              lambda: SO.kolo(None, Spider(), lambda c, s, t, extra=None: (kola.append(extra.sit),
                                                                          {"answer": "IG hotovo."})[1],
                              sit="instagram"), start, hotovo)
ok(sorted(kola) == ["facebook", "instagram"], "Facebook a Instagram (dva klony) se navzájem neblokují")
SO.nastav_cinnost("instagram", False)

# pád uprostřed kola: chyba projde ven, zámek se uvolní, evidence ví „chyba“
try:
    SO.kolo(None, Spider(), lambda c, s, t, extra=None: 1 / 0, sit="facebook")
    ok(False, "chyba kola projde ven")
except ZeroDivisionError:
    ok(True, "chyba kola projde ven (jako dřív)")
ok(not os.path.exists(N._zamek_path(SO.prace_site("facebook"))) and
   N.behy(SO.prace_site("facebook"))[-1]["vysledek"] == "chyba" and SO.sst("facebook").get("running") is False,
   "po chybě: zámek pryč, evidence „chyba“, síť neběží")
stary_zamek(SO.prace_site("facebook"))
SO._sset("facebook", dalsi=0, fails=0)
r = SO.kolo(None, Spider(), lambda c, s, t, extra=None: {"answer": "Po pádu."}, sit="facebook")
ok("Po pádu" in r["answer"], "zámek po pádu procesu kolo nezablokuje")

# zmeškané intervaly: další kolo mělo být před 5 h (pauza 30 min) → po probuzení jen jedno kolo
SO._sset("facebook", dalsi=round(time.time() - 5 * 3600), running=False)
kola = []
for _ in range(6):                                 # smyčka nečinnosti po probuzení (agent: _idle_tick)
    if SO.na_rade():
        SO.kolo(None, Spider(), lambda c, s, t, extra=None: (kola.append(extra.sit), {"answer": "ok"})[1])
ok(kola == ["facebook"], "Mac spal 10 intervalů → po probuzení jedno kolo Sítí (%s)" % kola)
d = float(SO.sst("facebook").get("dalsi") or 0)
ok(time.time() + 29 * 60 < d <= time.time() + 30 * 60 + 5, "další kolo se plánuje od teď, ne od zmeškaného termínu")
ok(N.behy(SO.prace_site("facebook"))[-1]["spusteni"] == "plan", "kolo ze smyčky je v evidenci jako plánované")

# =============================================================================================== aktualizace
print("-- aktualizace")
start, hotovo, stazeni, kontroly = threading.Event(), threading.Event(), [], []


def pomale_stahni(sha):
    stazeni.append(sha)
    start.set()
    hotovo.wait(10)
    return True


A.stahni = pomale_stahni
A.zkontroluj = lambda: (kontroly.append(1), "abc123def456")[1]
A._stav.update(dalsi=0, nova=None)
a, b = soubeh(lambda: A.stahni_evidovane("abc123def456"),
              lambda: A.tik(klid_s=500, bezi=False), start, hotovo)
ok(len(stazeni) == 1, "stažení + souběžný tik = jedno stažení (%d)" % len(stazeni))
ok(a is True and b is None, "první vrátí True, souběžný tik nic nestáhne ani nerestartuje")
bb = N.behy(A.PRACE)
ok(len(bb) == 1 and bb[0]["vysledek"] == "ok" and "staženo abc123" in bb[0].get("detail", "") and bb[0]["konec"],
   "stažení aktualizace je v beh.jsonl (začátek, konec, výsledek)")
ok(not os.path.exists(N._zamek_path(A.PRACE)), "po stažení je zámek pryč")

A.stahni = lambda sha: (stazeni.append(sha), True)[1]
A._stav.update(dalsi=0, nova=None)
ok(A.tik(klid_s=500, bezi=False) == "restart", "běžný tik: nová verze → stáhne → restart (návratová hodnota beze změny)")
A.stahni = lambda sha: False
A._stav.update(dalsi=0, nova=None)
ok(A.tik(klid_s=500, bezi=False) is None and N.behy(A.PRACE)[-1]["detail"].startswith("nepovedlo se"),
   "nepovedené stažení: tik nic, evidence to ví")
ok(A._stav["dalsi"] > time.time() + 5 * 3600, "po nepovedeném stažení další pokus až za 6 h (jako dřív)")

A.stahni = lambda sha: (stazeni.append(sha), True)[1]
stary_zamek(A.PRACE)
ok(A.stahni_evidovane("abc123def456") is True, "zámek po pádu procesu stažení nezablokuje")

# zmeškané intervaly: kontrola měla proběhnout před 10 intervaly → po probuzení jedna kontrola
A.zkontroluj = lambda: (kontroly.append(1), None)[1]
del kontroly[:]
A._stav.update(dalsi=time.time() - 10 * A.KAZDYCH_MIN * 60, nova=None)
for _ in range(6):
    A.tik(klid_s=500, bezi=False)
ok(len(kontroly) == 1, "Mac spal 10 intervalů → po probuzení jedna kontrola (%d)" % len(kontroly))
ok(time.time() + (A.KAZDYCH_MIN - 1) * 60 < A._stav["dalsi"] <= time.time() + A.KAZDYCH_MIN * 60 + 5,
   "další kontrola za celý interval od teď")

# evidence všech prací leží v jednom souboru a čte se i po „restartu“ (nové čtení ze souboru)
prace = {r.get("prace") for r in zaznamy()}
ok({OB.PRACE, SO.prace_site("facebook"), A.PRACE} <= prace,
   "obchod, Sítě i aktualizace mají v dilna/beh.jsonl své vlastní názvy prací")

print("\n%s – %d chyb" % ("OK" if not fails else "FAIL", fails))
sys.exit(1 if fails else 0)
