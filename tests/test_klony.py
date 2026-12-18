"""Klony (klony.py, cdp.py, plocha_klona.py): sítě najednou, každý klon ve svém okně Chromu s vlastní myší.
Ruce (jedna skutečná myš pro klony bez vlastní), dlaždice oken, vlastní příznaky politiky, souběh kol, volba
prohlížeče podle přihlášení, přepis „Safari“ → „své okno“.  Když je k dispozici Chrome/Chromium, i skutečné
okno: kliky a psaní jsou isTrusted, snímek jen z okna, pravidla Tvora platí i pro klona.
Spuštění: python3 tests/test_klony.py [agent]"""
import json, os, sys, tempfile, threading, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SRC", os.path.join(os.path.dirname(__file__), "..", "agent")))
import klony as KL
import cdp
import socialni as SO
import permissions as P

fails = 0
def ok(c, msg):
    global fails
    print(("ok  " if c else "FAIL"), msg)
    fails += 0 if c else 1


class TaskStopped(Exception):
    pass


# ------------------------------------------------------------------------------- příkazy a volba
KL.BASE = tempfile.mkdtemp()
ok(KL.prikaz("Klony") == ("start", None), "„klony“ pustí klony")
ok(KL.prikaz("naklonuj se") == ("start", None), "„naklonuj se“ taky")
ok(KL.prikaz("klony stop") == ("stop", None), "„klony stop“ je vypne")
ok(KL.prikaz("klony zpráva") == ("zprava", None), "„klony zpráva“ = přehled")
ok(KL.prikaz("najdi klony ovcí") is None, "běžný úkol se nezachytí")
ok(not KL.zapnute(), "výchozí stav: vypnuto")
KL.zapni()
ok(KL.zapnute(), "zapni() → zapnuto (uloží se)")
KL.vypni()
ok(not KL.zapnute(), "vypni() → vypnuto")

# ------------------------------------------------------------------------------- dlaždice
t = KL.dlazdice(3, (1512, 982))
ok(len(t) == 3 and all(r[2] >= 400 for r in t), "3 okna vedle sebe, každé aspoň 400 px široké")
ok(all(t[i][0] + t[i][2] <= t[i + 1][0] for i in range(2)), "okna se nepřekrývají")
ok(t[-1][0] + t[-1][2] <= 1512 and all(r[1] >= 60 for r in t), "vejdou se na monitor, pod lištou")
u = KL.dlazdice(3, (1024, 700))
ok(u[-1][0] + u[-1][2] <= 1024 and all(r[2] >= 400 for r in u), "úzký monitor: vějíř, ale pořád na obrazovce")
ok(KL.dlazdice(1, (1440, 900))[0][2] > 1000, "jeden klon = celá šířka")
c3 = KL.dlazdice(3, (1470, 956), min_w=KL.CHROME_MIN_W)
ok(all(r[2] >= 500 for r in c3) and c3[-1][0] + c3[-1][2] <= 1470 - 8 and c3[0][0] == 8,
   "Chrome (min. 500 px): dlaždice jsou tak široké, jak je Chrome opravdu udělá, a vejdou se na MacBook Air")

# ------------------------------------------------------------------------------- Účty (trezor) – mimo Mac v paměti
import trezor
trezor.ULOZISTE = trezor.Pamet()
ok(trezor.prehled() == {} and trezor.udaje("facebook") is None, "prázdný trezor: nic uloženo")
ok(trezor.uloz("facebook", "  pavel@example.cz ", "tajne heslo ř") is None, "uložit jméno a heslo")
ok(trezor.prehled() == {"facebook": "pavel@example.cz"} and trezor.udaje("facebook") == ("pavel@example.cz", "tajne heslo ř"),
   "přehled má jen jména, heslo jen udaje() pro psaní do přihlášení")
ok(trezor.uloz("facebook", "pavel@example.cz", "nove") is None and trezor.udaje("facebook")[1] == "nove", "změna přepíše")
ok(trezor.uloz("myspace", "a", "b") and trezor.uloz("instagram", "", "b") and trezor.uloz("instagram", "a", "x\ny"),
   "neznámá síť, prázdné jméno a heslo se zalomením se neuloží")
ok(trezor.zakryj("pavel@example.cz") == "pa…@example.cz" and trezor.zakryj("halytexas") == "hal…", "na kartu jen kousek jména")
ok(trezor.stav()[0] == {"sit": "facebook", "ulozeno": True} and not trezor.stav()[1]["ulozeno"], "stav pro průvodce")
ok(trezor.smaz("facebook") and trezor.prehled() == {}, "smazat")
src_tr = open(os.path.join(os.path.dirname(KL.__file__), "trezor.py"), encoding="utf-8").read()
ok("open(" not in src_tr and "subprocess" not in src_tr, "trezor nepíše soubory ani nevolá příkazovou řádku (heslo v ps)")

# ------------------------------------------------------------------------------- ruce
r = KL.Ruce()
poradi, drzi_naraz, lock = [], [0, 0], threading.Lock()

def prace(kdo, pauza):
    time.sleep(pauza)
    r.vezmi(kdo)
    with lock:
        drzi_naraz[0] += 1
        drzi_naraz[1] = max(drzi_naraz[1], drzi_naraz[0])
        poradi.append(kdo)
    time.sleep(0.05)
    with lock:
        drzi_naraz[0] -= 1
    r.pust(kdo)

vl = [threading.Thread(target=prace, args=(k, i * 0.01)) for i, k in enumerate(["fb", "ig", "tt"])]
[v.start() for v in vl]
[v.join(5) for v in vl]
ok(drzi_naraz[1] == 1, "ruce drží vždy jen jeden klon")
ok(poradi == ["fb", "ig", "tt"], "fronta podle příchodu (%s)" % poradi)
ok(r.predano == 3 and r.drzi is None, "3× předané a volné")

r2 = KL.Ruce()
r2.vezmi("a")
stav = {"n": 0}
def stop():
    stav["n"] += 1
    if stav["n"] > 2:
        raise TaskStopped()
chyba = None
try:
    r2.vezmi("b", stop=stop)
except TaskStopped:
    chyba = True
ok(chyba and r2.fronta() == [], "Esc při čekání na ruce: klon odejde z fronty")
r2.pust("a")
ok(r2.drzi is None, "ruce zase volné")

# ------------------------------------------------------------------------------- politika jen pro držitele
class Pol:
    social_round = False
    social_follow_until = 0.0
    social_post_until = 0.0

glob = Pol()
h = KL.Hejno(lambda k, hj: None, politika=None)
h.politika = glob
k1 = KL.Klon("facebook", (0, 0, 400, 400))
k1.politika.social_round, k1.politika.social_follow_until = True, 123.0
h.klony = [k1]
with h.drz(k1):
    ok(glob.social_round is True and glob.social_follow_until == 123.0, "držitel rukou: jeho příznaky v POLICY")
    ok(k1.stav == "ruce", "jmenovka: má myš")
ok(glob.social_round is False and glob.social_follow_until == 0.0, "po puštění rukou zase původní POLICY")

# ------------------------------------------------------------------------------- souběh kol
postaveno, zruseno = [], []

class FakeOv:
    def __init__(self):
        self.sent = []
        self.overlay_pid, self.proc = 4242, None
    def send(self, cmd, **kw):
        self.sent.append(dict(kw, cmd=cmd))

class FakeSp:
    def __init__(self, k):
        self.klon, self.overlay, self.sf = k, FakeOv(), None
    def check_quit(self):
        pass

def postav(k, hj):
    postaveno.append((k.sit, time.monotonic()))
    return FakeSp(k)

def zrus(k):
    zruseno.append(k.sit)

def kolo_fn(client, spider, run_task, policy=None, snimek=None, bod=None, sit=None):
    policy.social_round = True
    with KL.ruce_pro(spider):          # klon bez vlastní myši: počká
        time.sleep(0.05)
    time.sleep(0.3)                    # „přemýšlí a čte“ souběžně s ostatními
    return {"answer": "### Sociální sítě · %s · kolo hotové\nTvor našel 2 příspěvky.\n\nVšechno najdeš v menu" % sit}

h = KL.Hejno(postav, zrus=zrus, politika=None)
t0 = time.monotonic()
kl = h.kolo(None, None, ["instagram", "facebook", "tiktok"], kolo_fn,
            argumenty=lambda k: {"snimek": None, "bod": None})
dt = time.monotonic() - t0
ok([k.sit for k in kl] == ["facebook", "instagram", "tiktok"], "klon na každou síť, v pořadí FB, IG, TT")
ok(dt < 0.75, "kola běží najednou (%.2f s místo ~1,2 s)" % dt)
ok(all(k.stav == "hotovo" and k.vysledek for k in kl), "všichni hotovi")
ok(sorted(zruseno) == ["facebook", "instagram", "tiktok"], "po kole se klony vrátí (zruš)")
ok(len({id(k.politika) for k in kl}) == 3 and all(k.politika.social_round for k in kl),
   "každý klon má vlastní příznaky politiky")
ok(h.ruce.predano == 3, "ruce si předali 3×")
txt = KL.souhrn(h)
ok("**FACEBOOK** – Tvor našel 2 příspěvky." in txt and "**TIKTOK**" in txt and txt.count("Všechno najdeš") == 1,
   "souhrn: každá síť jednou, patička jednou")
ok(KL.vlastni_pidy() == [], "po kole žádné běžící hejno")

h = KL.Hejno(postav, zrus=zrus)
kl = h.kolo(None, None, ["facebook", "instagram"], lambda c, sp, rt, policy=None, sit=None, **kw: {"answer": "ok"},
            prohlizece={"facebook": "safari", "instagram": "prihlasit"})
ok([(k.prohlizec, k.prihlasit) for k in kl] == [("safari", False), ("chrome", True)],
   "síť bez přihlášení v Chromu dostane klona taky (okno s přihlášením, počká na majitele)")

def kolo_chyba(client, spider, run_task, policy=None, sit=None, **kw):
    if sit == "instagram":
        raise RuntimeError("Instagram spadl")
    time.sleep(0.1)
    return {"answer": "ok"}

h = KL.Hejno(postav, zrus=zrus)
kl = h.kolo(None, None, ["facebook", "instagram"], kolo_chyba)
ok(kl[0].stav == "hotovo" and kl[1].stav == "chyba", "chyba jednoho klona nezastaví ostatní")
ok("nepovedlo se: Instagram spadl" in KL.souhrn(h), "souhrn chybu ukáže")

def kolo_stop(client, spider, run_task, policy=None, sit=None, **kw):
    if sit == "facebook":
        raise TaskStopped()
    return {"answer": "ok"}

h = KL.Hejno(postav, zrus=zrus)
try:
    h.kolo(None, None, ["facebook", "instagram"], kolo_stop)
    ok(False, "Esc se předá dál")
except TaskStopped:
    ok(True, "Esc v klonu se předá dál (Tvor kolo ukončí jako zastavené)")

def kolo_bez_sit(client, spider, run_task, policy=None, snimek=None, bod=None):
    return {"answer": "fb"}

h = KL.Hejno(postav, zrus=zrus)
kl = h.kolo(None, None, ["facebook", "instagram"], kolo_bez_sit)
ok(kl[0].stav == "hotovo" and kl[1].stav == "chyba", "starší socialni bez sit: jen Facebook")

# vlastní myš (Chrome) → žádné čekání na ruce
class SfChrome:
    vlastni_mys = True
sp = FakeSp(KL.Klon("instagram", (0, 0, 1, 1)))
sp.sf = SfChrome()
hh = KL.Hejno(postav)
hh.klony = [sp.klon]
sp.klon.spider = sp
KL._AKTIVNI.append(hh)
ok(type(KL.ruce_pro(sp)).__name__ == "nullcontext", "klon s vlastní myší si ruce nepůjčuje")
sp.sf = object()
ok(type(KL.ruce_pro(sp)).__name__ != "nullcontext", "klon bez vlastní myši (Safari) ano")
ok(KL.vlastni_pidy() == [4242], "pidy overlayů klonů jsou „vlastní“ (ovládání na ně neklikne)")
KL._AKTIVNI.remove(hh)

# ------------------------------------------------------------------------------- přihlášení a prohlížeč
sus = [{"name": "c_user", "domain": ".facebook.com", "value": "x"},
       {"name": "sessionid", "domain": ".instagram.com", "value": "y"},
       {"name": "sessionid", "domain": ".evil-tiktok.com.example", "value": "z"}]
ok(KL.prihlasen(sus, "facebook") and KL.prihlasen(sus, "instagram"), "přihlášení podle sušenek")
ok(not KL.prihlasen(sus, "tiktok"), "cizí doména se nepočítá")
ok(KL.rozhodni(["facebook", "instagram", "tiktok"], sus, True) ==
   {"facebook": "chrome", "instagram": "chrome", "tiktok": "prihlasit"}, "přihlášené sítě do Chromu, jinak přihlásit")
ok(KL.rozhodni(["facebook", "instagram"], [], True) == {"facebook": "prihlasit", "instagram": "prihlasit"},
   "Facebook bez přihlášení v Chromu: přihlásit v Chromu (Safari by se zvedalo přes okna klonů)")
ok(KL.rozhodni(["facebook", "instagram"], [], False) == {"facebook": "safari", "instagram": "nejde"},
   "bez Chromu: Facebook v Safari, ostatní nejdou")

# ------------------------------------------------------------------------------- přepis „Safari“ pro Chrome
ok(KL.pro_chrome("jsi na síti Facebook v majitelově Safari za účet X") ==
   "jsi na síti Facebook ve svém okně majitelova Chromu za účet X", "role: majitelovo Safari → své okno Chromu")
ok(KL.pro_chrome("KOMENTÁŘE: v Safari otevři https://x") == "KOMENTÁŘE: Otevři https://x", "zadání: „v Safari otevři“")
ok("Safari" not in KL.pro_chrome("Okno Safari nepřepínej, v Safari nic, Safari nedávej"), "žádné Safari nezůstane")

class Ex:
    system = "REŽIM – v majitelově Safari"
seen = {}
def rt0(client, spider, task, extra=None):
    seen.update(task=task, system=extra.system)
    return {"answer": "ok"}
ex = Ex()
KL.run_task_klona(rt0, chrome=True, system_klon=KL.ROLE_KLON)(None, None, "V Safari otevři x", extra=ex)
ok("Safari" not in seen["task"] and "JSI KLON TVORA" in seen["system"] and "Safari" not in seen["system"],
   "klon v Chromu dostane zadání a roli o svém okně")
ex = Ex()
KL.run_task_klona(rt0, chrome=False)(None, None, "V Safari otevři x", extra=ex)
ok(seen["task"] == "V Safari otevři x" and seen["system"] == Ex.system, "klon v Safari nic nepřepisuje")

class KartaM:
    vlastni_mys = True
    def info(self):
        return "https://www.instagram.com/p/ABC123/", "Instagram"
class SpM:
    sf = KartaM()
ex = Ex()
ex.adresa = lambda: "https://cizi.okno/"
KL.run_task_klona(rt0, chrome=True, system_klon=KL.ROLE_KLON)(None, SpM(), "x", extra=ex)
ok(ex.adresa() == "https://www.instagram.com/p/ABC123/", "odkaz na příspěvek bere klon z adresního řádku svého okna")
ex = Ex()
ex.text_stranky = lambda: ""
KartaM.text = lambda self: "Tuto funkci teď nemůžete používat"
KL.run_task_klona(rt0, chrome=True, system_klon=KL.ROLE_KLON)(None, SpM(), "x", extra=ex)
ok(ex.text_stranky() == "Tuto funkci teď nemůžete používat", "varování sítě čte klon z textu své karty")
ex = Ex()
ex.vstup = lambda: time.time()
KL.run_task_klona(rt0, chrome=True, system_klon=KL.ROLE_KLON)(None, SpM(), "x", extra=ex)
ok(ex.vstup() == 0.0, "klon s vlastní myší pracuje vedle majitele (jeho klávesy a myš ho nezastaví)")
ex = Ex()
ex.vstup = lambda: 123.0
KL.run_task_klona(rt0, chrome=False)(None, None, "x", extra=ex)
ok(ex.vstup() == 123.0, "klon v Safari (skutečná myš) majiteli dál uhýbá")
ok("obejd" not in KL.ROLE_KLON.lower() and "odmít" not in KL.ROLE_KLON.lower(),
   "role klona nic neobchází (žádné „když odmítne“)")

# ------------------------------------------------------------------------------- sítě na řadě (socialni)
SO.BASE = tempfile.mkdtemp()
SO.zapni()
SO.nastav_cinnost("instagram", True)
ok(KL.zapnute_site(SO) == ["facebook", "instagram"], "zapnuté sítě z karty SÍTĚ")
ok(KL.site_na_rade(SO, start=True) == ["facebook", "instagram"], "Spustit: obě sítě najednou")
SO.nastav_cinnost("instagram", False)
ok(KL.zapnute_site(SO) == ["facebook"], "vypnutý Instagram → bez klona")
nove = KL.zapni_site(SO)
ok(set(nove) == {"instagram", "tiktok"} and KL.zapnute_site(SO) == ["facebook", "instagram", "tiktok"],
   "„klony“ výslovně: každá síť dostane klona (zapne Instagram a TikTok na kartě SÍTĚ)")
ok(KL.zapni_site(SO) == [], "podruhé nic nového")
SO.nastav_cinnost("instagram", False)
SO.nastav_cinnost("tiktok", False)

# ------------------------------------------------------------------------------- K odeslání: texty z klonů
ok(KL.prikaz("klony odešli") == ("odesli", None), "„klony odešli“ = odeslat odkliknutý text v okně klona")
import plocha_klona as PK0
p0 = PK0.politika_klona(P.Policy({"publish_own": True}))
ok(p0.publish_task is False and p0.social_send_until == 0.0,
   "klon nic neodesílá „na úkol“: odeslání pustí jen majitelův klik (vlastní social_send_until)")
if hasattr(SO, "pripravit"):
    class Sp:
        overlay = None
    ks = SO.pripravit("komentar", "facebook", "https://www.facebook.com/p/1", "Krásný kůň!", prohlizec="safari")
    kc = SO.pripravit("komentar", "instagram", "https://www.instagram.com/p/2", "Nádhera!", prohlizec="chrome")
    ok(KL.dalsi_k_odeslani(SO) is None and KL.k_odeslani_chrome(SO) is None, "neodkliknuté klon neodešle")
    SO.z_okna({"action": "odeslat", "id": ks["id"]}, Sp())
    ok(KL.dalsi_k_odeslani(SO) is None, "text ze Safari odesílá Tvor sám, ne klon")
    SO.z_okna({"action": "odeslat", "id": kc["id"]}, Sp())
    x = KL.dalsi_k_odeslani(SO)
    ok(x and x["id"] == kc["id"] and x["sit"] == "instagram", "odkliknutý text z klona → klon Instagramu v Chromu")
    ok((KL.k_odeslani_chrome(SO) or {}).get("id") == kc["id"], "smyčka ho pozná (po pauze na té síti)")
    volano = {}

    class SOm:
        @staticmethod
        def odesli(client, spider, policy=None, snimek=None, bod=None, cekej=None, prohlizec="safari", sit=None):
            volano.update(spider=spider, policy=policy, prohlizec=prohlizec, sit=sit)
            return {"answer": "odesláno"}
    r = KL.odesilac(SOm)("c", "sp", None, policy="pol", sit="instagram", snimek=None, bod=None, prohlizec="chrome")
    ok(r["answer"] == "odesláno" and volano == {"spider": "sp", "policy": "pol", "prohlizec": "chrome",
                                               "sit": "instagram"},
       "klon odesílá přes socialni.odesli se svou politikou, prohlížečem chrome a jen svou síť")
    kf = SO.pripravit("komentar", "facebook", "https://www.facebook.com/p/3", "Super!", prohlizec="chrome")
    SO.z_okna({"action": "odeslat", "id": kf["id"]}, Sp())
    if hasattr(SO, "zastav_varovani"):
        SO.zastav_varovani("instagram", "Tuto funkci teď nemůžete používat", Sp())
        ok(KL.dalsi_k_odeslani(SO) is None and KL.k_odeslani_chrome(SO) is None,
           "síť varovala → klony nic neodešlou, dokud majitel Sítě znovu nezapne")
        SO.zapni()
        ok(KL.dalsi_k_odeslani(SO) is not None, "po zapnutí Sítí zase odesílá")

# ------------------------------------------------------------------------------- klávesy
ok(cdp.rozloz_klavesu("cmd+a")[:2] == (4, "a"), "cmd+a → Meta + a")
ok(cdp.rozloz_klavesu("Return")[1:] == ("Enter", "Enter", 13, "\r"), "Return → Enter")
ok(cdp.rozloz_klavesu("ctrl+shift+Tab")[0] == 10, "ctrl+shift → modifikátory 2+8")
ok(cdp.rozloz_klavesu("BackSpace")[1] == "Backspace" and cdp.rozloz_klavesu("Page_Down")[1] == "PageDown",
   "názvy kláves z computer use (xdotool)")

# ------------------------------------------------------------------------------- skutečné okno klona (CGWindowList)
def W(num, owner, x, y, w, h, layer=0, pid=1):
    return {"num": num, "owner": owner, "pid": pid, "layer": layer, "x": x, "y": y, "w": w, "h": h}
DLAZ = (500, 60, 480, 800)
okna = [W(1, "Tvor", 0, 0, 1470, 956, layer=25, pid=99), W(2, "Google Chrome", 500, 60, 480, 800),
        W(3, "Safari", 20, 40, 1400, 880), W(4, "Google Chrome", 20, 60, 400, 700)]
ok(KL.okno_klona(okna, "chrome", DLAZ) == (2, (500.0, 60.0, 480.0, 800.0), True),
   "okno klona vepředu: rámeček u něj (overlay a lišta se nepočítají)")
okna2 = [W(3, "Safari", 20, 40, 1400, 880), W(2, "Google Chrome", 500, 60, 480, 800)]
ok(KL.okno_klona(okna2, "chrome", DLAZ)[2] is False, "okno klona zakryté jiným oknem → klon nic nekreslí")
okna3 = [W(2, "Google Chrome", 520, 100, 480, 800)]
num, r, vidi = KL.okno_klona(okna3, "chrome", DLAZ, num=2)
ok(num == 2 and r[:2] == (520.0, 100.0) and vidi, "majitel okno posunul → rámeček jede s ním")
ok(KL.okno_klona([W(3, "Safari", 20, 40, 1400, 880)], "chrome", DLAZ)[0] is None,
   "okno klona na obrazovce není (zavřené / minimalizované) → nic nekreslit")
ok(KL.okno_klona([W(5, "Claude", 0, 0, 900, 900), W(3, "Safari", 20, 40, 1400, 880)], "safari", DLAZ)[1:] ==
   ((20.0, 40.0, 1400.0, 880.0), False), "klon v Safari: jeho okno Safari, zakryté aplikací Claude → schovaný")
bublina = [W(7, "Google Chrome", 560, 90, 380, 330), W(2, "Google Chrome", 500, 60, 480, 800)]
ok(KL.okno_klona(bublina, "chrome", DLAZ) == (2, (500.0, 60.0, 480.0, 800.0), True),
   "bublina Chromu nad oknem klona (Správce hesel) není zakrytí → rámeček a tvor zůstanou")
cizi = [W(8, "Google Chrome", 480, 40, 520, 840), W(2, "Google Chrome", 500, 60, 480, 800)]
ok(KL.okno_klona(cizi, "chrome", DLAZ, num=2)[2] is False, "jiné velké okno Chromu přes klona → schovaný")

# ------------------------------------------------------------------------------- kola za sebou (bez čekání)
class FakeSoc:
    def __init__(self, on=True, var=False, rada="facebook"):
        self.on, self.var, self.rada = on, var, rada
    def zapnuto(self):
        return self.on
    def ma_varovani(self):
        return self.var
    def na_rade(self, t=None, sit=None):
        return self.rada if sit in (None, self.rada) else None
ok(KL.jeste_kolo(FakeSoc(), "facebook", 1000.0, 90.0, ted=10.0), "síť má co dělat, sezení běží → hned další kolo")
ok(not KL.jeste_kolo(FakeSoc(), "facebook", 1000.0, 90.0, ted=1001.0), "sezení hejna skončilo → klon jde domů")
ok(not KL.jeste_kolo(FakeSoc(var=True), "facebook", 1000.0, 90.0, ted=10.0), "varování sítě → žádné další kolo")
ok(not KL.jeste_kolo(FakeSoc(on=False), "facebook", 1000.0, 90.0, ted=10.0), "Sítě vypnuté → žádné další kolo")
ok(not KL.jeste_kolo(FakeSoc(rada=None), "facebook", 1000.0, 90.0, ted=10.0), "dnes hotovo / mimo čas → konec")
ok(not KL.jeste_kolo(FakeSoc(), "facebook", 1000.0, 5.0, ted=10.0), "podezřele krátké kolo → nezacyklit se")
ok(not KL.jeste_kolo(FakeSoc(), "facebook", None, 90.0, ted=10.0), "bez sezení (jeden Tvor) nic")

# ------------------------------------------------------------------------------- štítky úlovků u okna klona
try:
    import overlay as OV
except Exception:                            # mimo Mac (bez AppKit): jen čisté funkce štítků přímo ze zdrojáku
    import ast
    import types
    OV = types.SimpleNamespace()
    _src = open(os.path.join(os.path.dirname(KL.__file__), "overlay.py"), encoding="utf-8").read()
    for _n in ast.parse(_src).body:
        if ((isinstance(_n, ast.FunctionDef) and _n.name == "klon_ulovky_ops") or
                (isinstance(_n, ast.Assign) and any(getattr(t, "id", "") in ("ULOVEK_S", "ULOVKU") for t in _n.targets))):
            exec(compile(ast.Module([_n], []), "overlay.py", "exec"), OV.__dict__)
if True:
    kl = {"rect": [500.0, 60.0, 480.0, 800.0], "ulovky": [{"t": 1.0, "text": "◎ vytáhl jsem: Stáj NaPoli"},
                                                         {"t": 3.0, "text": "♥ lajk: Farma Lhota"}]}
    ops = OV.klon_ulovky_ops(kl, 3.1)
    txt = [o[4] for o in ops if o[0] == "text"]
    ok(txt == ["♥ lajk: Farma Lhota", "◎ vytáhl jsem: Stáj NaPoli"], "nejnovější úlovek dole, starší nad ním")
    ok(OV.klon_ulovky_ops(kl, 3.0 + OV.ULOVEK_S + 0.1) == [], "po chvíli štítky zmizí")

class FakeSp2(FakeSp):
    pass
zruseno.clear()
def kolo_rychle(client, spider, run_task, policy=None, sit=None, **kw):
    if sit == "facebook":
        return {"answer": "fb"}
    time.sleep(0.4)
    ok("facebook" in zruseno, "hotový klon zmizí hned, nečeká na ostatní")
    return {"answer": sit}
h = KL.Hejno(postav, zrus=zrus)
h.kolo(None, None, ["facebook", "instagram"], kolo_rychle)
ok(sorted(zruseno) == ["facebook", "instagram"], "každý klon se vrátí právě jednou")

LSOF = ("COMMAND     PID   USER   FD   TYPE  DEVICE SIZE/OFF NODE NAME\n"
        "Google    13346 maliss   45u  IPv4 0x1234      0t0  TCP 127.0.0.1:9222 (LISTEN)\n"
        "rapportd    500 maliss   4u   IPv4 0x1        0t0  TCP *:49152 (LISTEN)\n"
        "Google    13346 maliss   47u  IPv4 0x1236      0t0  TCP 127.0.0.1:52011 (LISTEN)\n")
ok(cdp.porty_chromu(LSOF) == [9222, 52011], "port ladění Chromu i bez čtení jeho dat (lsof)")
d0 = tempfile.mkdtemp()
ok(cdp._port_soubor(d0) == (None, None) and cdp.PORT_CHYBA[0].startswith("ladění"), "chybějící soubor = ladění vypnuté")

# ------------------------------------------------------------------------------- skutečný Chrome (když je)
exe = cdp.najdi_chrome()
if not exe:
    print("skip: Chrome/Chromium tu není – zkouška se skutečným oknem vynechána")
else:
    import http.server
    import plocha_klona as PK
    import computer_agent as CA
    PAGE = ("<!doctype html><html><head><title>Klon · Facebook</title></head><body style='margin:0'>"
            "<div id=ce contenteditable=true role=textbox aria-label='Napište komentář' "
            "style='position:absolute;left:20px;top:20px;width:300px;height:40px;border:1px solid'></div>"
            "<button id=b aria-label='Sledovat' style='position:absolute;left:20px;top:90px;width:120px;height:30px'>"
            "Sledovat</button><a href='#x' id=l style='position:absolute;left:20px;top:140px'>Komentovat</a>"
            "<button id=o aria-label='Odeslat' style='position:absolute;left:20px;top:190px;width:120px;height:30px'>"
            "Odeslat</button>"
            "<script>window.log=[];['click'].forEach(t=>document.getElementById('b').addEventListener(t,e=>log.push"
            "('sledovat:'+e.isTrusted)));document.getElementById('ce').addEventListener('beforeinput',e=>log.push"
            "('psani:'+e.isTrusted));document.getElementById('o').addEventListener('click',e=>log.push('odeslat:'+"
            "e.isTrusted));document.getElementById('l').addEventListener('click',e=>log.push('odkaz:'+"
            "e.isTrusted))</script></body></html>")

    LOGIN_PAGE = ("<!doctype html><html><head><title>Přihlášení</title></head><body>"
                  "<div id=cc><button onclick=\"document.getElementById('cc').remove();"
                  "document.getElementById('f').style.display='block'\">Odmítnout volitelné soubory cookie</button></div>"
                  "<form id=f style='display:none' onsubmit=\"event.preventDefault();var p=document.getElementById('p').value;"
                  "window.got=[document.getElementById('e').value,p,event.isTrusted];"
                  "if(location.pathname.indexOf('overeni')>=0){history.pushState(null,'','/checkpoint/');"
                  "document.body.innerText='Zadejte kód, který jsme vám poslali v SMS';}"
                  "else if(p==='spravne heslo ř'){document.cookie='c_user=1; path=/';}"
                  "else{document.body.insertAdjacentHTML('beforeend','<p>Zadali jste nesprávné heslo.</p>');}\">"
                  "<input id=e name=email type=text value='stary@x.cz'><input id=p name=pass type=password>"
                  "<button type=submit name=login>Přihlásit se</button></form></body></html>")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((LOGIN_PAGE if "prihlas" in self.path else PAGE).encode())
        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % srv.server_port
    pr = cdp.Prohlizec(tempfile.mkdtemp(), exe=exe, headless=not sys.platform == "darwin").spust()
    try:
        k = pr.nove_okno("about:blank", (10, 60, 520, 700))
        pohyby = []
        k.na_kurzor = lambda x, y, ms, akce: pohyby.append((round(x), round(y), akce))
        ok(k.open(url) and k.info()[1] == "Klon · Facebook", "okno klona otevře stránku a čte titulek")
        ok(k.rect()[:2] == (10.0, 60.0), "okno je ve své dlaždici")
        ok(k.dopredu(), "okno klona jde dopředu (Page.bringToFront)")
        d = PK.PlochaKarty(k)
        w, hgt = d.screen_size()
        png = d.screenshot(w // 2, hgt // 2)
        ok(png[:4] == b"\x89PNG", "snímek jen z okna klona")
        el = d.element_at(60, 105)
        ok(el and el["role"] == "AXButton" and el["title"] == "Sledovat", "prvek pod kurzorem jako přístupnost macOS")
        pol = PK.politika_klona(P.Policy({"see_screen": True, "computer_control": True, "typing": True,
                                          "web": True, "confirm": "never"}))
        zeptano = []
        ex = PK.ExecutorKlona(pol, desktop=d, confirm_cb=lambda q: zeptano.append(q) or False, karta=k, settle=0.05,
                              settle_max=0.2)
        ex.refresh_geometry()
        g = ex.geometry
        out = ex.execute({"action": "left_click", "coordinate": list(g.to_api(60, 105))}, screenshot_after=False)
        ok(zeptano and k.eval("log.length") == 0, "Sledovat bez schválení kódem: zeptá se majitele, neklikne")
        pol.social_round, pol.social_follow_until = True, time.time() + 60
        out = ex.execute({"action": "left_click", "coordinate": list(g.to_api(60, 105))}, screenshot_after=False)
        ok(k.eval("log").count("sledovat:true") == 1, "Sledovat schválené kódem (jen tenhle klon): klikne, isTrusted")
        zeptano.clear()
        ex.execute({"action": "left_click", "coordinate": list(g.to_api(60, 40))}, screenshot_after=False)
        ex.execute({"action": "type", "text": "Pěkný kůň"}, screenshot_after=False)
        ok(k.eval("document.getElementById('ce').innerText") == "Pěkný kůň" and "psani:true" in k.eval("log"),
           "psaní do pole: vlastní klávesnice klona, isTrusted, háčky v pořádku")
        ok(pohyby and pohyby[-1][2] == "click", "kurzor klona se hlásí overlayi (kreslí ho u okna)")
        zeptano.clear()
        pol.data["publish_own"] = True
        ex.execute({"action": "left_click", "coordinate": list(g.to_api(60, 205))}, screenshot_after=False)
        ok(zeptano and "odeslat:true" not in k.eval("log"), "Odeslat v kole klona: bez majitelova kliku se zeptá")
        pol.social_send_until = time.time() + 60
        ex.execute({"action": "left_click", "coordinate": list(g.to_api(60, 205))}, screenshot_after=False)
        ok(k.eval("log").count("odeslat:true") == 1, "Odeslat po majitelově kliku v K odeslání: klon odešle")
        pol.social_send_until = 0.0
        out = ex.run_custom("otevri_adresu", {"url": url + "?znovu"}, screenshot_after=False)
        ok(not out.is_error and k.info()[0].endswith("?znovu"), "otevri_adresu: jiná stránka v okně klona")
        out = ex.run_custom("otevri_adresu", {"url": "file:///etc/passwd"}, screenshot_after=False)
        ok(out.is_error, "otevri_adresu: jen http(s)")
        ok(ex.custom_tools() == [PK.OTEVRI_TOOL], "klon neotvírá aplikace (jen adresu ve svém okně)")
        k2 = pr.vezmi_okno("127.0.0.1", zabrane=[k.tid])
        ok(k2 is None, "okno, které už má jiný klon, si druhý nevezme")
        k3 = pr.vezmi_okno("127.0.0.1")
        ok(k3 is not None and k3.tid == k.tid, "otevřenou kartu se sítí klon převezme (nejdřív použij, co je otevřené)")
        ok(not KL.prihlasen(KL.susenky_chromu(pr), "facebook"), "čistý profil: na Facebooku nikdo přihlášený")
        k4 = pr.vezmi_okno("instagram.com", vlastni=k.tid)
        ok(k4 is not None and k4.tid == k.tid, "okno klona z minula (zapamatované) si klon vezme znovu")
        stare = pr.nove_okno(url + "login", (40, 80, 520, 600))
        zavreno = pr.zavri_duplikaty("127.0.0.1", k.tid)
        for _ in range(20):                          # zavření karty Chrome dokončí asynchronně
            if not any(t["targetId"] == stare.tid for t in pr.stranky()):
                break
            time.sleep(0.1)
        ok(zavreno == 1 and not any(t["targetId"] == stare.tid for t in pr.stranky())
           and any(t["targetId"] == k.tid for t in pr.stranky()), "staré okno s přihlášením se zavře, klonovo zůstane")
        ok(pr.zavri_duplikaty("127.0.0.1", k.tid) == 0, "jiné karty (ne přihlášení) zůstanou")
        # --- klon se přihlásí sám z Účtů (trezor): jméno, heslo (i s háčkem), odeslání; ověření a špatné heslo
        puvodni = dict(KL.LOGIN_HESLO), dict(KL.PRIHLASENI)
        try:
            KL.PRIHLASENI["facebook"] = ("127.0.0.1", "c_user")
            kp = pr.nove_okno("about:blank", (30, 70, 520, 600))
            sus = lambda: KL.susenky_chromu(pr)                                       # noqa: E731
            KL.LOGIN_HESLO["facebook"] = url + "prihlas-spatne"
            r = KL.prihlas_sam(kp, "facebook", ("pavel@example.cz", "spatne"), sus, limit_s=6)
            ok(r == "spatne", "síť heslo nevzala → „spatne“ (a znovu to sám nezkouší) (%s)" % r)
            KL.LOGIN_HESLO["facebook"] = url + "prihlas-overeni"
            r = KL.prihlas_sam(kp, "facebook", ("pavel@example.cz", "spravne heslo ř"), sus, limit_s=6)
            ok(r == "overeni", "síť chce kód z SMS → „overeni“ (dokončí majitel) (%s)" % r)
            KL.LOGIN_HESLO["facebook"] = url + "prihlas-ok"
            r = KL.prihlas_sam(kp, "facebook", ("pavel@example.cz", "spravne heslo ř"), sus, limit_s=8)
            got = kp.eval("window.got")
            ok(r == "ok" and got == ["pavel@example.cz", "spravne heslo ř", True],
               "lišta cookies pryč (jen volitelné odmítnuto), staré jméno přepsané, heslo celé, odesláno klikem "
               "(isTrusted) → přihlášeno (%s, %s)" % (r, got and got[:1]))
            ok(kp.js("document.querySelectorAll('#cc').length") == "0", "souhlas: kliklo se na Odmítnout volitelné")
        finally:
            KL.LOGIN_HESLO.clear(); KL.LOGIN_HESLO.update(puvodni[0])
            KL.PRIHLASENI.clear(); KL.PRIHLASENI.update(puvodni[1])
    finally:
        pr.ukonci()

print("\n%s – %d chyb" % ("OK" if not fails else "CHYBY", fails))
sys.exit(1 if fails else 0)
