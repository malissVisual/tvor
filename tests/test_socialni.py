"""Sociální sítě (socialni.py): smyčka na Facebooku s pojistkami v kódu, historie, karta v Doupěti a efekt
„vysávání“ úlovků pavoukem (spider_core: absorb, trophies).  Spuštění: python3 tests/test_socialni.py [agent]"""
import json, os, sys, tempfile, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SRC", os.path.join(os.path.dirname(__file__), "..", "agent")))
import socialni as SO
import permissions as P
import spider_core as sc
import skins

fails = 0
def ok(c, msg):
    global fails
    print(("ok  " if c else "FAIL"), msg)
    fails += 0 if c else 1


class TaskStopped(Exception):
    pass


class FakeOverlay:
    def __init__(self):
        self.sent = []
    def send(self, cmd, **kw):
        self.sent.append(dict(kw, cmd=cmd))
        return True
    def status(self, text):
        self.sent.append({"cmd": "status", "text": text})


class FakeSpider:
    def __init__(self, stop_after=None):
        self.overlay = FakeOverlay()
        self.socialni = None
        self.checks = 0
        self.stop_after = stop_after
    def check_quit(self):
        self.checks += 1
        if self.stop_after is not None and self.checks >= self.stop_after:
            raise TaskStopped()


def fresh():
    SO.BASE = tempfile.mkdtemp()
    SO.PAUZA_S = 0


# ------------------------------------------------------------------------------- příkazy
fresh()
ok(SO.prikaz("Sociální sítě") == ("start", None), "„Sociální sítě“ spustí smyčku")
ok(SO.prikaz("sítě stop") == ("stop", None), "„sítě stop“ ji vypne")
ok(SO.prikaz("sítě kolo") == ("kolo", None), "„sítě kolo“ = další kolo smyčky")
ok(SO.prikaz("sítě zpráva") == ("zprava", None), "„sítě zpráva“ = přehled")
ok(SO.prikaz("najdi na sociálních sítích recepty") is None, "běžný úkol o sítích se nezachytí")
ok(SO.prikaz("napiš příspěvek na sítě") is None, "ani „napiš příspěvek na sítě“")

# ------------------------------------------------------------------------------- pojistky v sit_smim
fresh()
sp = FakeSpider()
ex = SO.Extra(snimek=lambda: b"\x89PNG fake", bod=lambda: (640.0, 380.0), cekej=lambda s: None)
ok(ex.smim("https://www.facebook.com/a/posts/1", "Krásní koně, je vidět, že se o ně staráte.", sp).startswith("ANO"),
   "první komentář smí")
ok(ex.smim("https://www.facebook.com/a/posts/1", "", sp).startswith("NE"), "prázdný text ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "Mrkněte na halytexas.cz", sp).startswith("NE"), "adresa webu ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "Více na https://x.cz", sp).startswith("NE"), "odkaz ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "x" * 500, sp).startswith("NE"), "román ne")

out = ex.handle("sit_odeslano", {"odkaz": "https://www.facebook.com/a/posts/1?comment_id=5", "autor": "Stáj A",
                                 "o_cem": "dva vraníci", "text": "Krásní koně, je vidět, že se o ně staráte."}, sp)
ok(out.startswith("Zapsáno") and "1/" in out, "odeslaný komentář se zapíše a počítá (%s)" % out)
ok(SO.dnes_komentaru() == 1, "dnes 1 komentář")
h = SO.historie()
ok(h[-1]["druh"] == "komentar" and h[-1].get("snimek", "").endswith(".png"), "v historii je i snímek obrazovky")
ok(os.path.exists(os.path.join(SO.BASE, "snimky", h[-1]["snimek"])), "snímek leží ve složce snimky/")
ab = [m for m in sp.overlay.sent if m["cmd"] == "absorb"]
ok(ab and ab[-1].get("big") and ab[-1].get("n") == 1 and ab[-1].get("x") == 640.0, "pavouk komentář vysaje (velký, n=1, odkud psal)")
tr = [m for m in sp.overlay.sent if m["cmd"] == "trophies"]
ok(tr and tr[-1]["n"] == 1, "štos vedle pavouka ukazuje 1")
soc = [m for m in sp.overlay.sent if m["cmd"] == "social"]
ok(soc and soc[-1]["items"][0]["text"].startswith("Krásní koně") and soc[-1]["items"][0].get("snimek") is True,
   "karta SÍTĚ v Doupěti dostane nový komentář (nejnovější nahoře, se snímkem)")

ok(ex.smim("https://www.facebook.com/a/posts/1", "Úplně jiný text o něčem jiném, pěkná fotka.", sp).startswith("NE"),
   "pod stejný příspěvek podruhé ne (i s jiným parametrem v odkazu)")
ok(ex.smim("https://www.facebook.com/b/posts/2", "Krásní koně, je vidět, že se o ně staráte!", sp).startswith("NE"),
   "skoro stejný text podruhé ne")
ok(ex.smim("https://www.facebook.com/b/posts/2", "Ten traktor po renovaci vypadá jako nový, pěkná práce.", sp).startswith("ANO"),
   "jiný text pod jiný příspěvek ano")

# limit na kolo
ex.odeslane = [{}] * SO.NA_KOLO
ok(ex.smim("https://www.facebook.com/c/posts/3", "Pěkně upravený výběh, koně musí být spokojení.", sp).startswith("NE"),
   "víc než NA_KOLO komentářů v kole ne")
ex.odeslane = []

# denní limit
for i in range(SO.LIMIT_DEN):
    SO.zapis("komentar", url="https://www.facebook.com/z/%d" % i, text="text číslo %d úplně jiný obsah %s" % (i, "x" * i))
ok(ex.smim("https://www.facebook.com/d/posts/4", "Hezká farma a krásně upravený dvůr.", sp).startswith("NE"),
   "po denním limitu už nic")
ok(SO.na_rade() is False, "po denním limitu smyčka nečeká na další kolo")
ok("dnes hotovo" in SO.dalsi_cs() or "vypnuto" in SO.dalsi_cs(), "karta říká, že je dnes hotovo")

# pauza mezi komentáři: čeká se v nástroji, Stop ji přeruší
fresh()
SO.PAUZA_S = 60
SO._set(posledni_komentar=time.time())
naps = []
ex2 = SO.Extra(cekej=lambda s: naps.append(s) or time.sleep(0))
sp2 = FakeSpider(stop_after=3)
try:
    ex2.smim("https://www.facebook.com/e/posts/5", "Krásný kůň, gratuluju k hříběti.", sp2)
    ok(False, "pauza se dá přerušit Stopem")
except TaskStopped:
    ok(True, "pauza před dalším komentářem běží v nástroji a Stop ji přeruší")
ok(any("pauza" in str(m.get("text", "")) for m in sp2.overlay.sent), "během pauzy je v Doupěti vidět odpočet")
SO.PAUZA_S = 0

# ------------------------------------------------------------------------------- nález
fresh()
sp = FakeSpider()
ex = SO.Extra(bod=lambda: (100.0, 200.0))
r = ex.handle("sit_nalez", {"odkaz": "https://www.facebook.com/f/posts/6", "autor": "JK Březina", "o_cem": "zimní trénink"}, sp)
ok(r.startswith("Zapsáno"), "nález se zapíše")
ok(ex.handle("sit_nalez", {"odkaz": "https://www.facebook.com/f/posts/6", "o_cem": "zimní trénink"}, sp) == "Už zapsaný.",
   "stejný nález dvakrát ne")
ab = [m for m in sp.overlay.sent if m["cmd"] == "absorb"]
ok(len(ab) == 1 and not ab[0].get("big") and ab[0]["x"] == 100.0, "nález pavouk vysaje (malý)")

# ------------------------------------------------------------------------------- kolo a smyčka
fresh()
pol = P.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
seen = {}

def fake_run(client, spider, task, extra=None):
    seen["task"], seen["round"], seen["extra"] = task, pol.social_round, extra
    seen["spider_soc"] = spider.socialni is extra
    extra.handle("sit_nalez", {"odkaz": "https://www.facebook.com/g/1", "autor": "Farma G", "o_cem": "krávy na pastvě"}, spider)
    extra.handle("sit_smim", {"odkaz": "https://www.facebook.com/g/1", "text": "Krávy na pastvě v zimě, to je krásný pohled."}, spider)
    extra.handle("sit_odeslano", {"odkaz": "https://www.facebook.com/g/1", "autor": "Farma G", "o_cem": "krávy",
                                  "text": "Krávy na pastvě v zimě, to je krásný pohled."}, spider)
    return {"answer": "Našel jsem 1 příspěvek a napsal 1 komentář."}

sp = FakeSpider()
res = SO.proved(SO.prikaz("sociální sítě"), None, sp, fake_run, policy=pol)
ok(SO.zapnuto(), "Spustit zapne smyčku")
ok(seen["round"] is True and seen["spider_soc"], "během kola smí komentovat (policy.social_round) a ovládání ví o režimu")
ok(pol.social_round is False and sp.socialni is None, "po kole se režim zase zavře")
ok("facebook" in seen["task"].lower() and "sit_smim" in seen["task"], "zadání kola mluví o Facebooku a pojistkách")
ok("HalyTexas" in seen["extra"].system and "nelajkuj" in seen["extra"].system, "role zná účet a zákazy")
ok(getattr(seen["extra"], "publish", False) is True, "kolo se počítá jako zveřejnění, o které majitel požádal")
ok("Krávy na pastvě" in res["answer"] and "1/" in res["answer"], "shrnutí kola ukáže, co napsal")
st = SO.stav()
ok(st.get("running") is False and st.get("dalsi", 0) > time.time() + 60 * (SO.KOLO_MIN - 1), "další kolo až po pauze")
ok(SO.na_rade() is False, "hned po kole další kolo není na řadě")
SO._set(dalsi=0)
ok(SO.na_rade(time.mktime(time.strptime("2026-12-17 10:00", "%Y-%m-%d %H:%M"))) is True, "po pauze v pracovní době na řadě je")
ok(SO.na_rade(time.mktime(time.strptime("2026-12-17 22:30", "%Y-%m-%d %H:%M"))) is False, "v noci ne")

def stopped_run(client, spider, task, extra=None):
    raise TaskStopped("Esc")

try:
    SO.proved(("kolo", None), None, sp, stopped_run, policy=pol)
    ok(False, "Stop projde ven")
except TaskStopped:
    ok(True, "Stop/Esc během kola projde ven (úkol skončí)")
ok(not SO.zapnuto() and "zastavil" in SO.stav().get("vypnuto", ""), "Stop/Esc během kola smyčku vypne")
ok(pol.social_round is False, "a režim komentování se zavře i po Stopu")
r = SO.proved(("kolo", None), None, sp, fake_run, policy=pol)
ok("vypnut" in r["answer"], "vypnutá smyčka další kolo nepustí")

ok(SO.z_okna({"action": "start"}, sp) == "start", "Spustit z karty → start")
SO.zapni()
ok(SO.z_okna({"action": "stop"}, sp) is None and not SO.zapnuto(), "Zastavit z karty → vypnuto")
ok(SO.snimek_cesta("../../etc/passwd") is None and SO.snimek_cesta("x.sh") is None, "snímek jen ze složky snimky/")

# ------------------------------------------------------------------------------- pravidla ovládání
def klik(p, title, okno="Facebook – HalyTexas"):
    return p.check({"kind": "click", "app": {"name": "Safari"}, "window_title": okno,
                    "target": {"role": "AXButton", "title": title}})[0]
pol.publish_task, pol.task_text = True, ""
ok(klik(pol, "Odeslat") == P.CONFIRM, "bez kola Sociálních sítí (a bez „Zveřejňovat bez ptaní“) se Odeslat ptá")
pol.social_round = True
ok(klik(pol, "Odeslat") == P.ALLOW, "v kole Sociálních sítí komentář na Facebooku projde")
ok(klik(pol, "Odeslat", okno="Messenger | Facebook") == P.CONFIRM, "soukromá zpráva ani v kole ne")
ok(klik(pol, "To se mi líbí") == P.CONFIRM, "lajk ani v kole ne")
ok(klik(pol, "Sdílet") == P.CONFIRM, "sdílení ani v kole ne")
pol.social_round = False

# ------------------------------------------------------------------------------- pavouk vysává úlovky
sim = sc.SpiderSim(1440, 900, size=1.0, seed=2)
for _ in range(30):
    sim.update(1 / 60)
sim.handle({"cmd": "trophies", "n": 2})
ok(sim.trophies == 2, "štos se dá nastavit (trophies)")
sim.handle({"cmd": "absorb", "x": 300, "y": 200, "big": True, "n": 3})
sim.update(0.5)
geo = sim.geometry()
ok(len(geo["souls"]) == 1 and geo["souls"][0]["card"] is not None, "letí duše s kartou příspěvku")
ok(sim.trophies == 2, "štos se zvětší až po spolknutí, ne hned")
ops = sc.paint_ops(geo)
bb = geo["bbox"]
hx, hy = geo["souls"][0]["head"]
ok(bb[0] <= hx <= bb[2] and bb[1] <= hy <= bb[3], "duše je uvnitř překreslované oblasti")
for _ in range(240):
    sim.update(1 / 60)
geo = sim.geometry()
ok(not sim.souls and sim.trophies == 3, "po spolknutí je ve štosu 3")
ok(geo["trophy"] is not None and geo["trophy"][2] == 3, "štos se kreslí vedle pavouka")
ok(len(sc.soul_ops(geo)) > 0, "štos má co kreslit")
sim.handle({"cmd": "absorb", "x": 300, "y": 200})
sim.update(0.4)
geo = sim.geometry()
tri = skins.painter("trigon")(geo)
ok(any(o[0] == "circle" and abs(o[1] - geo["souls"][0]["head"][0]) < 0.01 for o in tri),
   "i skin Trigon kreslí duši")
sim.handle({"cmd": "absorb"})
ok(len(sim.souls) == 1, "absorb bez místa nic nedělá (overlay ho doplní)")
sim.handle({"cmd": "trophies", "n": 0})
ok(sim.geometry()["trophy"] is None, "0 = štos zmizí")

# ------------------------------------------------------------------------------- růst dosahu: účty a sledování
fresh()
SO.PAUZA_SLED_S = 0
pol2 = P.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
pol2.publish_task, pol2.task_text, pol2.social_round = True, "", True
sp = FakeSpider()
ex = SO.Extra(cekej=lambda s: None, policy=pol2)
ok(ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/stajnapoli", "nazev": "Stáj NaPoli", "typ": "stranka",
                          "proc": "jezdecká stáj, přidává každý týden"}, sp).startswith("Zapsáno"), "účet z oboru se zapíše")
ok(ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/stajnapoli/", "nazev": "Stáj NaPoli", "typ": "stranka"}, sp)
   == "Už ho máme v úlovcích.", "stejný účet podruhé ne")
ok("nepřidávej" in ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/groups/konevcechach", "nazev": "Koně v Čechách",
                                         "typ": "skupina"}, sp), "skupina se jen doporučí")
ok(klik(pol2, "Sledovat") == P.CONFIRM, "bez schválení kódem Sledovat neprojde ani v kole")
r = ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/stajnapoli"}, sp)
ok(r.startswith("ANO"), "sledovat stránku z oboru smí (%s)" % r[:40])
ok(klik(pol2, "Sledovat") == P.ALLOW, "po schválení kódem Sledovat projde")
ok(klik(pol2, "To se mi líbí") == P.CONFIRM, "lajk ani tak ne")
ok(klik(pol2, "Přidat se ke skupině") == P.CONFIRM, "přidat se do skupiny ani tak ne")
ex.handle("sit_sledovano", {"odkaz": "https://www.facebook.com/stajnapoli", "nazev": "Stáj NaPoli"}, sp)
ok(klik(pol2, "Sledovat") == P.CONFIRM, "po zápisu sledování se okno pro Sledovat zase zavře")
ok(SO.dnes_sledovani() == 1 and SO.dnes_prace() == 1, "sledování se počítá do dnešní práce (štos)")
ok(ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/stajnapoli"}, sp).startswith("NE"), "podruhé stejný účet ne")
ok(ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/groups/konevcechach"}, sp).startswith("NE"), "skupinu ne")
ok(ex.handle("sit_smim_sledovat", {"odkaz": "https://example.com/x"}, sp).startswith("NE"), "mimo Facebook ne")
ex.sledovane = [{}] * SO.SLED_NA_KOLO
ok(ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/farmaA"}, sp).startswith("NE"), "víc než SLED_NA_KOLO v kole ne")
ex.sledovane = []
for i in range(SO.LIMIT_SLED):
    SO.zapis("sledovani", url="https://www.facebook.com/f%d" % i)
ok(ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/farmaB"}, sp).startswith("NE"), "po denním limitu sledování ne")
k = SO.karta()
ok(k["sled"] >= SO.LIMIT_SLED and k["limit_sled"] == SO.LIMIT_SLED and k["uctu"] >= 2, "karta ukazuje sledování a účty")
ok(any(i.get("typ") == "skupina" for i in k["items"]), "skupina je v úlovcích označená")
ok("Koho sledovat" in SO.profil() and "sit_smim_sledovat" in SO.zadani(1), "profil i zadání kola počítají se sledováním")

# ------------------------------------------------------------------------------- Safari: žádná zbytečná okna
import safari as SF

def fake_safari(adopt_out):
    calls = []
    def run(script, *args, **kw):
        name = [k for k, v in vars(SF).items() if v is script and k.startswith("S_")][0]
        calls.append((name,) + args)
        if name == "S_ADOPT":
            return adopt_out
        if name == "S_NEW":
            return "99"
        if name == "S_JS":
            return "1"
        if name == "S_TEXT":
            return "text"
        return ""
    sf = SF.Safari(run=run, sleep=lambda s: None)
    sf.js_ok = False
    return sf, calls

sf, calls = fake_safari("17,tab")
sf.open("https://www.facebook.com/groups/feed/", timeout=0.01)
ok(sf.win == 17 and not any(c[0] == "S_NEW" for c in calls), "otevřený Facebook: pracuje v jeho kartě, žádné nové okno")
ok(any(c[0] == "S_ADOPT" and c[1] == "facebook.com" for c in calls), "karta se hledá podle webu (facebook.com)")
ok(any(c[0] == "S_OPEN" and c[1] == 17 for c in calls), "adresa se otevře v nalezeném okně")
sf, calls = fake_safari("23,new")
sf.open("https://www.seznam.cz/", timeout=0.01)
ok(sf.win == 23 and not any(c[0] == "S_NEW" for c in calls), "jiný web: nová karta v otevřeném okně, ne nové okno")
sf, calls = fake_safari("")
sf.open("https://www.seznam.cz/", timeout=0.01)
ok(sf.win == 99 and any(c[0] == "S_NEW" for c in calls), "Safari bez oken: teprve pak nové okno")
calls.clear()
sf.open("https://www.facebook.com/", timeout=0.01)
ok(not any(c[0] in ("S_ADOPT", "S_NEW") for c in calls), "jednou nalezené okno se používá dál")

print("\n%d chyb" % fails)
sys.exit(1 if fails else 0)
