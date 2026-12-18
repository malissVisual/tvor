"""Sociální sítě (socialni.py): smyčka na Facebooku s pojistkami v kódu, historie, karta v Doupěti a efekt
„vysávání“ úlovků pavoukem (spider_core: absorb, trophies).  Spuštění: python3 tests/test_socialni.py [agent]"""
import json, os, sys, tempfile, time
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SRC", os.path.join(os.path.dirname(__file__), "..", "agent")))
import nocni
nocni.BASE = tempfile.mkdtemp()   # evidence běhů (dilna/beh.jsonl) do dočasné složky, ne do agent/dilna
import socialni as SO
import prodej as PR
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
    def __init__(self, stop_after=None, uc=None):
        self.overlay = FakeOverlay()
        self.socialni = None
        self.checks = 0
        self.stop_after = stop_after
        self.uc = uc                       # (task, spider) -> text pomocníka pro ovládání počítače
        self.ucalls = []
    def use_computer(self, client, task):
        self.ucalls.append(task)
        return self.uc(task, self) if self.uc else "Hotovo, je to vidět. ODESLÁNO"
    def check_quit(self):
        self.checks += 1
        if self.stop_after is not None and self.checks >= self.stop_after:
            raise TaskStopped()


SCHRANKA, OTEVRENO = [], []
SO._schranka = lambda t: SCHRANKA.append(t)
SO._otevri = lambda u, prohlizec="safari": OTEVRENO.append((u, prohlizec))


def fresh():
    SO.BASE = tempfile.mkdtemp()
    PR.BASE = SO.BASE
    SO.PAUZA_S = 0
    SO.PAUZA_ODP_S = 0
    SO.PAUZA_SLED_S = 0


# ------------------------------------------------------------------------------- příkazy
fresh()
ok(SO.prikaz("Sociální sítě") == ("start", None), "„Sociální sítě“ spustí smyčku")
ok(SO.prikaz("sítě stop") == ("stop", None), "„sítě stop“ ji vypne")
ok(SO.prikaz("sítě kolo") == ("kolo", None), "„sítě kolo“ = další kolo smyčky")
ok(SO.prikaz("sítě zpráva") == ("zprava", None), "„sítě zpráva“ = přehled")
ok(SO.prikaz("sítě odešli") == ("odesli", None), "„sítě odešli“ = odeslat, co majitel schválil")
ok(SO.prikaz("najdi na sociálních sítích recepty") is None, "běžný úkol o sítích se nezachytí")
ok(SO.prikaz("napiš příspěvek na sítě") is None, "ani „napiš příspěvek na sítě“")


def klik(p, title, okno="Facebook – HalyTexas"):
    return p.check({"kind": "click", "app": {"name": "Safari"}, "window_title": okno,
                    "target": {"role": "AXButton", "title": title}})[0]


# ------------------------------------------------------------------------------- komentář: Tvor připraví, majitel odešle
fresh()
sp = FakeSpider()
ex = SO.Extra(snimek=lambda: b"\x89PNG fake", bod=lambda: (640.0, 380.0), cekej=lambda s: None)
ok(ex.smim("https://www.facebook.com/a/posts/1", "Krásní koně, je vidět, že se o ně staráte.", sp).startswith("ANO"),
   "první komentář smí")
ok(ex.smim("https://www.facebook.com/a/posts/1", "", sp).startswith("NE"), "prázdný text ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "Mrkněte na halytexas.cz", sp).startswith("NE"), "adresa webu ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "Více na https://x.cz", sp).startswith("NE"), "odkaz ne")
ok(ex.smim("https://www.facebook.com/a/posts/9", "x" * 500, sp).startswith("NE"), "román ne")
ok("sit_komentar" in ex.names and "sit_smim" not in ex.names and "sit_odeslano" not in ex.names,
   "kolo nemá nástroj na odeslání – jen na přípravu")
ok(ex.publish is False and "NIC nepiš" in ex.system and "nic neodesíláš" in ex.system.lower(),
   "kolo nic neodesílá a model to ví")

r = ex.handle("sit_komentar", {"odkaz": "https://www.facebook.com/a/posts/1?comment_id=5", "autor": "Stáj A",
                               "o_cem": "dva vraníci", "text": "Krásní koně, je vidět, že se o ně staráte."}, sp)
q = SO.fronta()
ok(r.startswith("Připraveno") and len(q) == 1 and q[0]["stav"] == "ceka" and q[0]["prohlizec"] == "safari",
   "komentář čeká ve frontě K odeslání (%s)" % r[:30])
ok(SO.dnes_komentaru() == 0, "připravený komentář ještě není odeslaný")
ab = [m for m in sp.overlay.sent if m["cmd"] == "absorb"]
ok(ab and ab[-1].get("big") and ab[-1].get("x") == 640.0, "pavouk připravený komentář vysaje (velký, odkud pracoval)")
soc = [m for m in sp.overlay.sent if m["cmd"] == "social"]
ok(soc and soc[-1]["k_odeslani"][0]["text"].startswith("Krásní koně"), "karta SÍTĚ ho ukáže v K odeslání")
ok(ex.smim("https://www.facebook.com/a/posts/1", "Úplně jiný text o něčem jiném, pěkná fotka.", sp).startswith("NE"),
   "pod stejný příspěvek podruhé ne, ani když teprve čeká")
ok(ex.smim("https://www.facebook.com/b/posts/2", "Krásní koně, je vidět, že se o ně staráte!", sp).startswith("NE"),
   "skoro stejný text podruhé ne")
ok(ex.smim("https://www.facebook.com/b/posts/2", "Ten traktor po renovaci vypadá jako nový, pěkná práce.", sp).startswith("ANO"),
   "jiný text pod jiný příspěvek ano")
ok(ex.smim("https://www.facebook.com/a", "Úplně jiný text o něčem jiném, krásná fotka koní.", sp).startswith("NE"),
   "stejnému autorovi (jen jeho stránka) do týdne podruhé ne")
ok(SO.koren("https://www.facebook.com/groups/123/posts/456") is None and SO.koren("https://www.facebook.com/a/posts/1") ==
   "facebook.com/a", "autor se pozná z odkazu, skupina ne")

# majitel klikne na Odeslat → Tvor ho odešle jedním krokem
pol = P.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
pol.publish_task, pol.task_text = False, ""
kid = q[0]["id"]
ok(SO.z_okna({"action": "odeslat", "id": kid}, sp) == "odesli" and SO.polozka(kid)["stav"] == "schvaleno",
   "Odeslat na kartě → schváleno a Tvor ho odešle")
ok(SO.k_odeslani() is not None, "schválený je na řadě k odeslání")
seen = {}

def uc_ok(task, spider):
    seen["task"], seen["pc"] = task, getattr(spider.socialni, "pc_rules", "")
    seen["klik"] = klik(pol, "Odeslat")
    return "Komentář je pod příspěvkem vidět. ODESLÁNO"

sp = FakeSpider(uc=uc_ok)
r = SO.proved(SO.prikaz("sítě odešli"), None, sp, None, policy=pol, snimek=lambda: b"png", bod=lambda: (10.0, 20.0))
ok("Krásní koně" in seen["task"] and "sám klikl na Odeslat" in seen["task"] and "ODESLÁNO" in seen["task"],
   "ovládání dostane přesný text a ví, že ho majitel sám odeslal")
ok("přečetl a sám klikl" in seen["pc"] and "nechceš" in seen["pc"], "pravidla odeslání nechávají ovládání možnost odmítnout")
ok(seen["klik"] == P.ALLOW, "během odeslání schváleného textu tlačítko Odeslat projde")
ok(klik(pol, "Odeslat") == P.CONFIRM and pol.social_send_until == 0 and pol.social_round is False,
   "po odeslání se okno pro odesílání zase zavře")
h = SO.historie()
ok(SO.dnes_komentaru() == 1 and h[-1]["druh"] == "komentar" and h[-1].get("snimek", "").endswith(".png"),
   "odeslaný komentář se zapíše do historie se snímkem")
ok(SO.polozka(kid)["stav"] == "odeslano" and "odesláno" in r["answer"].lower(), "ve frontě je odeslaný")
ab = [m for m in sp.overlay.sent if m["cmd"] == "absorb"]
tr = [m for m in sp.overlay.sent if m["cmd"] == "trophies"]
ok(ab and ab[-1].get("big") and ab[-1].get("n") == 1 and tr and tr[-1]["n"] == 1, "pavouk ho vysaje a štos ukazuje 1")

# ovládání odmítne → nic se nepřemlouvá: text do schránky, příspěvek otevřít, odešle majitel
ex2 = SO.Extra(cekej=lambda s: None)
ex2.handle("sit_komentar", {"odkaz": "https://www.facebook.com/c/posts/3", "autor": "Farma C", "o_cem": "telátka",
                            "text": "Ta telátka jsou nádherná, ať se daří celé farmě."}, sp)
k2 = SO.cekajici()[0]["id"]
ok(SO.z_okna({"action": "odeslat", "id": k2, "text": "Ta telátka jsou nádherná, ať se jim daří!"}, sp) == "odesli",
   "majitel text před odesláním upraví")
ok(SO.polozka(k2)["text"] == "Ta telátka jsou nádherná, ať se jim daří!", "odejde upravený text")
sp = FakeSpider(uc=lambda task, s: "Tohle za tebe udělat nemůžu.")
del SCHRANKA[:], OTEVRENO[:]
r = SO.odesli(None, sp, policy=pol)
ok(SO.polozka(k2)["stav"] == "rucne" and SCHRANKA == ["Ta telátka jsou nádherná, ať se jim daří!"]
   and OTEVRENO and OTEVRENO[0][0].endswith("/c/posts/3"), "odmítnutí → text ve schránce, příspěvek otevřený")
ok(len(sp.ucalls) == 1 and "Hotovo" in r["answer"], "jen jeden pokus, žádné přeformulování; majitel dá Hotovo")
ok(SO.stav().get("odmita") == time.strftime("%Y-%m-%d"), "Tvor si pamatuje, že dnes ovládání odesílání odmítá")
ok(SO.z_okna({"action": "hotovo", "id": k2}, sp) is None and SO.polozka(k2)["stav"] == "odeslano" and SO.dnes_komentaru() == 2,
   "Hotovo → zapsáno jako odeslané (počítá se do limitu)")
ex2.pripravene = []
ex2.handle("sit_komentar", {"odkaz": "https://www.facebook.com/d/posts/4", "autor": "Ranč D",
                            "text": "Krásně upravený výběh, koně musí být spokojení."}, sp)
k3 = SO.cekajici()[0]["id"]
SO.z_okna({"action": "odeslat", "id": k3}, sp)
sp = FakeSpider()
SO.odesli(None, sp, policy=pol)
ok(sp.ucalls == [] and SO.polozka(k3)["stav"] == "rucne", "týž den už ovládání nezkouší, rovnou to dostane majitel")
ok(SO.z_okna({"action": "zahodit", "id": k3}, sp) is None and SO.polozka(k3)["stav"] == "zahozeno", "Zahodit")
SO._set(odmita="")
ex2.pripravene = []
ex2.handle("sit_komentar", {"odkaz": "https://www.facebook.com/e/posts/5", "autor": "Statek E",
                            "text": "To seno v balících vypadá parádně, letos se povedlo."}, sp)
k4 = SO.cekajici()[0]["id"]
ok(SO.z_okna({"action": "odeslat", "id": k4, "text": "Mrkněte na www.neco.cz"}, sp) is None and SO.polozka(k4)["stav"] == "ceka",
   "upravený text s odkazem neodejde")

# Esc během odesílání: zpátky k majiteli
SO.z_okna({"action": "odeslat", "id": k4}, sp)

def uc_stop(task, spider):
    raise TaskStopped("Esc")

try:
    SO.odesli(None, FakeSpider(uc=uc_stop), policy=pol)
    ok(False, "Esc projde ven")
except TaskStopped:
    ok(SO.polozka(k4)["stav"] == "ceka" and pol.social_send_until == 0, "Esc → nic neodešlo, text čeká na majitele")

# pauza mezi odesláními: čeká se tempem člověka, Stop ji přeruší
SO.z_okna({"action": "odeslat", "id": k4}, sp)
SO.PAUZA_S = 60
SO._sset("facebook", posledni_komentar=time.time())
ok(SO.k_odeslani() is None, "hned po komentáři další na řadě není")
sp2 = FakeSpider(stop_after=3)
try:
    SO.odesli(None, sp2, policy=pol, cekej=lambda s: None)
    ok(False, "pauza se dá přerušit Stopem")
except TaskStopped:
    ok(True, "pauza před dalším odesláním běží a Stop ji přeruší")
ok(any("odešlu za" in str(m.get("text", "")) for m in sp2.overlay.sent), "během pauzy je v Doupěti vidět odpočet")
SO.PAUZA_S = 0

# limit na kolo a denní limit (počítají se i připravené)
fresh()
ex = SO.Extra(cekej=lambda s: None)
ex.pripravene = [{}] * SO.NA_KOLO
ok(ex.smim("https://www.facebook.com/c/posts/3", "Pěkně upravený výběh, koně musí být spokojení.", sp).startswith("NE"),
   "víc než NA_KOLO komentářů v kole ne")
ex.pripravene = []
for i in range(SO.LIMIT_DEN):
    SO.zapis("komentar", url="https://www.facebook.com/z%d/posts/1" % i, text="text číslo %d úplně jiný obsah %s" % (i, "x" * i))
ok(ex.smim("https://www.facebook.com/d/posts/4", "Hezká farma a krásně upravený dvůr.", sp).startswith("NE"),
   "po denním limitu už nic")
ok(SO.na_rade() is None, "po denním limitu smyčka nečeká na další kolo")
ok("dnes hotovo" in SO.dalsi_cs() or "vypnuto" in SO.dalsi_cs(), "karta říká, že je dnes hotovo")
fresh()
for i in range(SO.CEKA_MAX):
    SO.pripravit("komentar", "facebook", "https://www.facebook.com/w%d/posts/1" % i, "čekající text %d %s" % (i, "q" * i))
ok("komentovat" not in SO.plan_kola("facebook"), "když majitel nestíhá odesílat, další komentáře se nepřipravují")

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
    seen["klik"] = klik(pol, "Odeslat")
    extra.handle("sit_nalez", {"odkaz": "https://www.facebook.com/g/posts/1", "autor": "Farma G", "o_cem": "krávy na pastvě"}, spider)
    extra.handle("sit_komentar", {"odkaz": "https://www.facebook.com/g/posts/1", "autor": "Farma G", "o_cem": "krávy",
                                  "text": "Krávy na pastvě v zimě, to je krásný pohled."}, spider)
    return {"answer": "Našel jsem 1 příspěvek a připravil 1 komentář."}

sp = FakeSpider()
res = SO.proved(SO.prikaz("sociální sítě"), None, sp, fake_run, policy=pol)
ok(SO.zapnuto(), "Spustit zapne smyčku")
ok(seen["round"] is True and seen["spider_soc"], "během kola běží režim SÍTĚ a ovládání o něm ví")
ok(seen["klik"] == P.CONFIRM, "v kole samotném tlačítko Odeslat neprojde (nic se neodesílá)")
ok(pol.social_round is False and sp.socialni is None, "po kole se režim zase zavře")
ok("facebook" in seen["task"].lower() and "sit_komentar" in seen["task"] and "nic nepiš" in seen["task"],
   "zadání kola mluví o Facebooku a o přípravě komentářů")
ok("HalyTexas" in seen["extra"].system and "nelajkuj" in seen["extra"].system and "nepřeformulovávej" in seen["extra"].system,
   "role zná účet, zákazy a že odmítnutí ovládání se neobchází")
ok("Krávy na pastvě" in res["answer"] and "K odeslání" in res["answer"], "shrnutí kola ukáže, co připravil a kde to odeslat")
st = SO.sst("facebook")
ok(st.get("running") is False and st.get("dalsi", 0) <= time.time() + 1, "další kolo hned, bez umělé pauzy")
ok(SO.na_rade(time.time() + 1) == "facebook", "hned po kole je na řadě další kolo")
SO._sset("facebook", dalsi=0)
ok(SO.na_rade(time.mktime(time.strptime("2026-12-17 10:00", "%Y-%m-%d %H:%M"))) == "facebook", "po pauze v pracovní době na řadě je")
ok(SO.na_rade(time.mktime(time.strptime("2026-12-17 22:30", "%Y-%m-%d %H:%M"))) is None, "v noci ne")

def stopped_run(client, spider, task, extra=None):
    raise TaskStopped("Esc")

try:
    SO.proved(("kolo", None), None, sp, stopped_run, policy=pol)
    ok(False, "Stop projde ven")
except TaskStopped:
    ok(True, "Stop/Esc během kola projde ven (úkol skončí)")
ok(not SO.zapnuto() and "zastavil" in SO.stav().get("vypnuto", ""), "Stop/Esc během kola smyčku vypne")
ok(pol.social_round is False, "a režim SÍTĚ se zavře i po Stopu")
r = SO.proved(("kolo", None), None, sp, fake_run, policy=pol)
ok("vypnut" in r["answer"], "vypnutá smyčka další kolo nepustí")

ok(SO.z_okna({"action": "start"}, sp) == "start", "Spustit z karty → start")
SO.zapni()
ok(SO.z_okna({"action": "stop"}, sp) is None and not SO.zapnuto(), "Zastavit z karty → vypnuto")
ok(SO.snimek_cesta("../../etc/passwd") is None and SO.snimek_cesta("x.sh") is None, "snímek jen ze složky snimky/")

# ------------------------------------------------------------------------------- pravidla ovládání
pol.publish_task, pol.task_text = True, ""
ok(klik(pol, "Odeslat") == P.CONFIRM, "bez SÍTÍ (a bez „Zveřejňovat bez ptaní“) se Odeslat ptá")
pol.social_round = True
ok(klik(pol, "Odeslat") == P.CONFIRM, "v kole SÍTÍ bez kliknutí majitele taky ne")
pol.social_send_until = time.time() + 60
ok(klik(pol, "Odeslat") == P.ALLOW, "po majitelově Odeslat komentář na Facebooku projde")
ok(klik(pol, "Odeslat", okno="Messenger | Facebook") == P.CONFIRM, "soukromá zpráva ani tak ne")
ok(klik(pol, "To se mi líbí") == P.CONFIRM, "lajk ani tak ne")
ok(klik(pol, "Sdílet") == P.CONFIRM, "sdílení ani tak ne")
ok(klik(pol, "Zveřejnit", okno="HalyTexas | Facebook") == P.CONFIRM, "vlastní příspěvek na Facebooku ani tak ne")
pol.social_round, pol.social_send_until = False, 0.0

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
ok(geo["trophy"] is None, "štos „N úlovků dnes“ se na ploše nekreslí (počty jsou v Doupěti)")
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
POS = {"cim_se_zabyva": "jezdecká stáj, minulý týden fotky z výcviku", "proc_k_nam": "chov koní, aktivní, Čechy"}
r = ex.handle("sit_smim_sledovat", {"odkaz": "https://www.facebook.com/stajnapoli"}, sp)
ok(r.startswith("NE") and "projdi" in r, "bez posouzení účtu sledovat nesmí")
ok(klik(pol2, "Sledovat") == P.CONFIRM, "a Sledovat pořád neprojde")
ex.adresa = lambda: ""
r = ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/stajnapoli"), sp)
ok(r.startswith("NE") and "otevři" in r, "bez otevřené stránky (jen adresa z vyhledávače) sledovat nesmí")
ex.adresa = lambda: "https://www.facebook.com/jinastranka"
r = ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/stajnapoli"), sp)
ok(r.startswith("NE") and "jiná stránka" in r, "otevřená jiná stránka: sledovat nesmí")
ok(klik(pol2, "Sledovat") == P.CONFIRM, "a Sledovat pořád neprojde")
ex.adresa = lambda: "https://www.facebook.com/stajnapoli?ref=search"
r = ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/stajnapoli"), sp)
ok(r.startswith("ANO"), "sledovat stránku z oboru po posouzení smí (%s)" % r[:40])
ok(klik(pol2, "Sledovat") == P.ALLOW, "po schválení kódem Sledovat projde")
ok(klik(pol2, "To se mi líbí") == P.CONFIRM, "lajk ani tak ne")
ok(klik(pol2, "Přidat se ke skupině") == P.CONFIRM, "přidat se do skupiny ani tak ne")
ex.handle("sit_sledovano", {"odkaz": "https://www.facebook.com/stajnapoli", "nazev": "Stáj NaPoli"}, sp)
ok(klik(pol2, "Sledovat") == P.CONFIRM, "po zápisu sledování se okno pro Sledovat zase zavře")
ok("jezdecká stáj" in (ex.sledovane[-1].get("o_cem") or "") and "chov koní" in (ex.sledovane[-1].get("proc") or ""),
   "u sledování je vidět, proč k nám sedí")
ok(SO.dnes_sledovani() == 1 and SO.dnes_prace() == 1, "sledování se počítá do dnešní práce (štos)")
ok(ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/stajnapoli"), sp).startswith("NE"), "podruhé stejný účet ne")
ok(ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/groups/konevcechach"), sp).startswith("NE"), "skupinu ne")
ok(ex.handle("sit_smim_sledovat", dict(POS, odkaz="https://example.com/x"), sp).startswith("NE"), "mimo Facebook ne")
ok(SO.LIMIT_SLED == 0 and SO.SLED_NA_KOLO == 0 and SO.PAUZA_SLED_S == 0, "sledování bez limitu a bez pauz (majitel)")
cekal = []
exr = SO.Extra(cekej=lambda s: cekal.append(s), policy=pol2)
ADR = [""]
exr.adresa = lambda: ADR[0]
for i in range(25):
    ADR[0] = "https://www.facebook.com/farma%d" % i
    r = exr.handle("sit_smim_sledovat", dict(POS, odkaz="https://www.facebook.com/farma%d" % i), sp)
    exr.handle("sit_sledovano", {"odkaz": "https://www.facebook.com/farma%d" % i}, sp)
ok(r.startswith("ANO") and len(exr.sledovane) == 25 and not cekal, "25 sledování v jednom kole, žádné čekání")
ok("sledovat" in SO.plan_kola("facebook"), "ani po 26 sledováních za den sledování z plánu nevypadne")
k = SO.karta()
ok(k["sled"] >= 26 and k["limit_sled"] == 0 and k["uctu"] >= 2, "karta ukazuje sledování (bez limitu) a účty")
ok(any(i.get("typ") == "skupina" for i in k["items"]), "skupina je v úlovcích označená")
ok("Koho sledovat" in SO.profil() and "sit_smim_sledovat" in SO.zadani(1), "profil i zadání kola počítají se sledováním")

# ------------------------------------------------------------------------------- přepínače: rozhoduje majitel
fresh()
os.makedirs(SO.BASE, exist_ok=True)
with open(os.path.join(SO.BASE, "stav.json"), "w") as f:        # stav z verze, kde byl jen Facebook
    json.dump({"zapnuto": True, "running": False, "dalsi": 123, "kol": 4, "posledni_komentar": 5.0}, f)
ok(SO.sst("facebook").get("kol") == 4 and SO.sst("facebook").get("dalsi") == 123 and SO.zapnuto(),
   "starý stav.json se načte jako stav Facebooku")
c = SO.cinnosti()
ok(c["komentovat"] and c["sledovat"] and c["facebook"] and c["odpovidat"] and not c["prispevky"] and not c["instagram"],
   "výchozí: komentuje, sleduje a odpovídá na Facebooku; příspěvky a Instagram zapne majitel")
SO.nastav_cinnost("odpovidat", False)
ok(not SO.cinnosti()["odpovidat"], "vypnuté odpovídání zůstane vypnuté (jednorázové zapnutí se neopakuje)")
sp = FakeSpider()
ok(SO.z_okna({"action": "cinnost", "co": "odpovidat", "on": True}, sp) is None and SO.cinnosti()["odpovidat"],
   "přepínač z karty zapne odpovídání")
soc = [m for m in sp.overlay.sent if m["cmd"] == "social"]
ok(soc and soc[-1]["cinnosti"]["odpovidat"] is True and "Zapnuto" in soc[-1]["note"], "karta hned ukáže nový stav přepínačů")
ok(SO.nastav_cinnost("sdilet", True) is None and "sdilet" not in SO.cinnosti(), "neznámý přepínač nic nezapne")
SO.nastav_cinnost("komentovat", False)
ok(SO.plan_kola("facebook") == ["sledovat", "lajkovat", "odpovidat"], "plán kola = jen zapnuté činnosti (%s)" % SO.plan_kola("facebook"))
ex = SO.Extra(cekej=lambda s: None, sit="facebook", plan=SO.plan_kola("facebook"))
ok("sit_komentar" not in ex.names and "sit_odpoved" in ex.names and "sit_ucet" in ex.names,
   "model dostane jen nástroje zapnutých činností")
ok(ex.handle("sit_komentar", {"odkaz": "https://www.facebook.com/x/1", "text": "Pěkný kůň."}, sp).startswith("NE"),
   "vypnuté komentování neprojde ani když se model zeptá")
ok("odpovídá na komentáře" in ex.system and "komentuje příspěvky" not in ex.system, "role mluví jen o zapnutém")
SO.nastav_cinnost("komentovat", True)
SO.nastav_cinnost("odpovidat", False)

# ------------------------------------------------------------------------------- Instagram: vlastní kola a limity
fresh()
SO.nastav_cinnost("instagram", True)
ok(SO.plan_kola("instagram") == ["komentovat", "sledovat", "lajkovat", "odpovidat"], "Instagram má stejné činnosti")
for i in range(SO.LIMIT_DEN):
    SO.zapis("komentar", sit="facebook", url="https://www.facebook.com/q/%d" % i, text="fb text %d %s" % (i, "y" * i))
ok(SO.dnes_komentaru("facebook") == SO.LIMIT_DEN and SO.dnes_komentaru("instagram") == 0, "limity se počítají po sítích")
ig = SO.Extra(cekej=lambda s: None, sit="instagram")
sp = FakeSpider()
ok(ig.smim("https://www.instagram.com/p/AbC1/", "Nádherná kobyla, ta hříva v zimním slunci!", sp).startswith("ANO"),
   "plný Facebook nebrání komentáři na Instagramu")
ok(ig.smim("https://www.facebook.com/r/posts/1", "Jiný text pod jiný příspěvek, hezké.", sp).startswith("NE"),
   "v kole Instagramu nic na Facebooku")
r = ig.handle("sit_komentar", {"odkaz": "https://www.instagram.com/p/AbC1/", "autor": "stajmorava",
                                "text": "Nádherná kobyla, ta hříva v zimním slunci!"}, sp)
ok(SO.fronta()[-1]["sit"] == "instagram" and SO._kom_dnes("instagram") == 1 and SO._kom_dnes("facebook") == SO.LIMIT_DEN,
   "komentář z Instagramu se počítá k Instagramu")
ok(ig.smim_sledovat("https://www.instagram.com/p/AbC1/", sp).startswith("NE"), "sledovat jde jen profil, ne příspěvek")
ok(ig.smim_sledovat("https://www.instagram.com/stajmorava/", sp).startswith("ANO"), "profil z oboru na Instagramu sledovat smí")
z = SO.zadani(3, "instagram", ["komentovat", "sledovat"])
ok("instagram.com/explore/tags/" in z and "sit_komentar" in z and "Instagram" in z and "facebook.com" not in z,
   "zadání kola na Instagramu vede na hashtagy")
zo = SO._zadani_odeslani(SO.fronta()[-1])
ok("Přidejte komentář" in zo and "Zveřejnit" in zo and "Instagram" in zo and "V Safari" in zo,
   "odeslání na Instagramu zná pole i tlačítko Zveřejnit")
ok("Ve svém okně Chrome" in SO._zadani_odeslani(dict(SO.fronta()[-1], prohlizec="chrome")),
   "položka z klonu se odešle v jeho okně Chrome")
SO.zapni()
t10 = time.mktime(time.strptime(time.strftime("%Y-%m-%d") + " 10:00", "%Y-%m-%d %H:%M"))
SO._sset("facebook", dalsi=t10 - 50)
SO._sset("instagram", dalsi=t10 - 100)
ok(SO.na_rade(t10) == "instagram", "na řadě je síť, která čeká nejdéle")
SO.nastav_cinnost("facebook", False)
SO.nastav_cinnost("sledovat", False)
seen = {}

def ig_run(client, spider, task, extra=None):
    seen["sit"], seen["task"] = extra.sit, task
    return {"answer": "Na Instagramu nic dalšího."}

r = SO.proved(("kolo", None), None, FakeSpider(), ig_run, policy=None)
ok(seen.get("sit") == "instagram" and "Instagram" in r["answer"], "kolo bez zadané sítě si vybere zapnutý Instagram")
ok(SO.sst("instagram").get("kol") == 1 and not SO.sst("instagram").get("running"), "Instagram má vlastní počítadlo kol")

# kdo není přihlášený, toho Tvor vypne a řekne to
ig = SO.Extra(cekej=lambda s: None, sit="instagram")
sp = FakeSpider()
ok("vypnut" in ig.handle("sit_neprihlasen", {"proc": "přihlašovací stránka"}, sp) and not SO.cinnosti()["instagram"],
   "nikdo přihlášený → síť se v SÍTÍCH vypne")
ok(SO.historie()[-1]["druh"] == "k_vyrizeni", "a majitel to uvidí v úlovcích")

# tři chyby po sobě vypnou jen tu síť
fresh()
SO.zapni()
SO.nastav_cinnost("instagram", True)

def boom(client, spider, task, extra=None):
    raise RuntimeError("safari spadlo")

for _ in range(3):
    try:
        SO.kolo(None, FakeSpider(), boom, sit="instagram")
    except RuntimeError:
        pass
ok(not SO.cinnosti()["instagram"] and SO.cinnosti()["facebook"] and SO.zapnuto(),
   "třikrát chyba na Instagramu vypne jen Instagram, Facebook běží dál")

# ------------------------------------------------------------------------------- odpovídání pod našimi příspěvky
fresh()
SO.nastav_cinnost("odpovidat", True)
sp = FakeSpider()
ex = SO.Extra(cekej=lambda s: None, sit="facebook", plan=["odpovidat"])
U = "https://www.facebook.com/HalyTexas/posts/77"
r = ex.handle("sit_odpoved", {"odkaz": U, "komu": "Jana K.", "jejich_komentar": "Krásná hala!",
                              "text": "Děkujeme moc, Jano, máme z ní radost taky!"}, sp)
ok(r.startswith("Připraveno") and SO.fronta()[-1]["druh"] == "odpoved", "odpověď na pochvalu se připraví (%s)" % r[:50])
ok(ex.smim_odpoved(U, "Petr", "Kolik stojí?", "Napište nám do zpráv nebo na halytexas.cz, pošleme nabídku.", sp).startswith("ANO"),
   "v odpovědi smí být halytexas.cz")
ok(ex.smim_odpoved(U, "Petr", "Kolik stojí?", "Mrkněte na www.jinyweb.cz", sp).startswith("NE"), "jiný web ne")
kid = SO.fronta()[-1]["id"]
SO.z_okna({"action": "odeslat", "id": kid}, sp)
seen = {}
SO.odesli(None, FakeSpider(uc=lambda task, s: seen.setdefault("t", task) and "ODESLÁNO"), policy=None)
ok("Jana K." in seen["t"] and "Odpovědět" in seen["t"] and "Krásná hala" in seen["t"], "odeslání odpovědi ví, komu odpovídá")
ok(SO.dnes_odpovedi() == 1 and SO.historie()[-1]["druh"] == "odpoved", "odeslaná odpověď se zapíše")
ok(ex.smim_odpoved(U, "Jana K.", "Krásná hala!", "Moc děkujeme za milá slova.", sp).startswith("NE"),
   "na stejný komentář podruhé ne")
ok(ex.smim_odpoved(U, "Karel", "Super práce", "Děkujeme moc, Karle, máme z ní radost taky!", sp).startswith("NE"),
   "skoro stejná odpověď podruhé ne")
ok(ex.handle("sit_k_vyrizeni", {"odkaz": U, "komu": "Petr", "co": "Kolik by stála hala 10×20?",
                                "proc": "chce cenu"}, sp) == "Zapsáno pro majitele.", "dotaz na cenu jde majiteli")
ok(ex.handle("sit_k_vyrizeni", {"odkaz": U, "komu": "Petr", "co": "Kolik by stála hala 10×20?"}, sp) == "Už to majitel má.",
   "stejná věc pro majitele jen jednou")
k = SO.karta()
ok(k["odp"] == 1 and any(i["druh"] == "k_vyrizeni" for i in k["items"]), "karta ukazuje odpovědi i co je pro majitele")
SO._sset("facebook", odp_kontrola=time.time())
ok("odpovidat" in SO.plan_kola("facebook"), "oznámení a zprávy hlídá každé kolo (lidé, kteří nám napsali)")
ok("facebook.com/me" in SO.zadani(2, "facebook", ["odpovidat"]), "zadání odpovědí vede na stránku účtu")

# ------------------------------------------------------------------------------- vlastní příspěvky: jen návrh, ven až po schválení
fresh()
SO.nastav_cinnost("prispevky", True)
ok("prispevky" in SO.plan_kola("facebook") and "prispevky" not in SO.plan_kola("instagram"), "návrhy příspěvků jen pro Facebook")
sp = FakeSpider()
ex = SO.Extra(cekej=lambda s: None, sit="facebook", plan=["prispevky"])
T = ("Nová krytá jízdárna pro stáj u Benešova je hotová. Koně teď můžou trénovat i v lijáku a v zimě.\n\n"
     "Díky za spolupráci! 🐴 #jizdarna #kone")
R = "https://www.halytexas.cz/pages/realizace-benesov"
ok(ex.handle("sit_navrh", {"tema": "jízdárna Benešov", "text": "Hala za 450 000 Kč, super cena!", "odkaz": R}, sp).startswith("NE"),
   "v příspěvku nejsou ceny")
ok(ex.handle("sit_navrh", {"tema": "x", "text": T, "odkaz": "https://jinyweb.cz/x"}, sp).startswith("NE"),
   "odkaz jen na halytexas.cz")
r = ex.handle("sit_navrh", {"tema": "jízdárna Benešov", "text": T, "odkaz": R, "proc": "čerstvá realizace"}, sp)
q = [x for x in PR.fronta() if x.get("zdroj") == "site"]
ok(r.startswith("Návrh") and len(q) == 1 and q[0]["stav"] == "ceka", "návrh čeká na majitele, sám se neschválí (%s)" % r[:40])
ok(q[0]["text"].endswith(R) and "\n\n" in q[0]["text"], "odkaz na realizaci je na konci (náhled s fotkou), odstavce zůstanou")
ok(any(m["cmd"] == "queue" for m in sp.overlay.sent), "návrh se hned objeví v Ke schválení")
ok(ex.handle("sit_navrh", {"tema": "jiná", "text": T + " a ještě", "odkaz": R}, sp).startswith("NE"), "v kole jen jeden návrh")
ok(not SO.navrh_na_rade() and "prispevky" not in SO.plan_kola("facebook"), "další návrh až po rozestupu")
ok(SO.ke_zverejneni() == [] and SO.muze_zverejnit() is None, "neschválený se nezveřejní")
it = [i for i in SO.karta()["items"] if i["druh"] == "navrh"][0]
ok(it["stav"] == "ceka", "karta ukazuje, že návrh čeká na schválení")

import permissions as PM
pol3 = PM.Policy({"publish_own": True, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
pol3.publish_task, pol3.task_text, pol3.social_round = True, "", True
ok(klik(pol3, "Zveřejnit", okno="HalyTexas | Facebook") == P.CONFIRM,
   "v kole SÍTÍ Tvor na Facebooku sám nic nezveřejní (ani se zapnutým Zveřejňovat bez ptaní)")
ok(klik(pol3, "Zveřejnit", okno="stajmorava • Instagram photos") == P.ALLOW, "komentář na Instagramu (Zveřejnit) projde")
pol3.social_round = False

ok_, veta = PR.rozhodnuti(q[0]["id"], "approve")
ok(ok_ and "zveřejní" in veta, "majitel schválí → Tvor ho zveřejní (%s)" % veta)
ok(SO.muze_zverejnit() is not None, "schválený je připravený ke zveřejnění")
seen = {}

def uc_post(task, spider):
    seen["task"], seen["round"] = task, pol3.social_round
    seen["klik"] = klik(pol3, "Zveřejnit", okno="HalyTexas | Facebook")
    seen["pc"] = getattr(spider.socialni, "pc_rules", "")
    return "Příspěvek je na stránce vidět. ZVEŘEJNĚNO"

sp = FakeSpider(uc=uc_post)
r = SO.proved(SO.prikaz("sítě zveřejni"), None, sp, None, policy=pol3, snimek=lambda: b"png")
ok(seen.get("klik") == P.ALLOW and seen.get("round") is True, "po schválení smí ovládání kliknout na Zveřejnit")
ok(T.split("\n")[0] in seen["task"] and "schválil" in seen["task"], "zadání nese přesný schválený text")
ok("schválil" in seen["pc"] and "nechceš" in seen["pc"], "ovládání ví, že jde o jeden schválený příspěvek, a smí odmítnout")
ok(PR.polozka(q[0]["id"])["stav"] == "odeslano" and SO.historie()[-1]["druh"] == "prispevek", "zveřejněný se zapíše")
ok(pol3.social_post_until == 0 and pol3.social_round is False, "po zveřejnění se okno pro Zveřejnit zase zavře")
pol3.social_round = True
ok(klik(pol3, "Zveřejnit", okno="HalyTexas | Facebook") == P.CONFIRM, "další kolo SÍTÍ už zase nic nezveřejní")
pol3.social_round = False
ok("venku" in r["answer"], "odpověď řekne, že je příspěvek venku")
ok(SO.ke_zverejneni() == [], "podruhé se nezveřejní")

# zastavení a odmítnutí: rozhodne majitel
fresh()
SO.nastav_cinnost("prispevky", True)
ex = SO.Extra(cekej=lambda s: None, sit="facebook", plan=["prispevky"])
ex.handle("sit_navrh", {"tema": "přístřešek pro koně", "text": T.replace("jízdárna", "přístřešek"), "odkaz": R + "-2"}, FakeSpider())
qid = [x for x in PR.fronta() if x.get("zdroj") == "site"][0]["id"]
PR.rozhodnuti(qid, "approve")
PR.MEZERA_S = 0
PR.LIMITY["prispevek"] = 10

def uc_stop(task, spider):
    raise TaskStopped("Esc")

try:
    SO.proved(("zverejni", None), None, FakeSpider(uc=uc_stop), None, policy=pol3)
except TaskStopped:
    pass
ok(PR.polozka(qid)["stav"] == "ceka", "Esc během zveřejňování → návrh zpátky ke schválení")
PR.rozhodnuti(qid, "approve")
del SCHRANKA[:], OTEVRENO[:]
sp = FakeSpider(uc=lambda task, s: "Tohle za tebe udělat nemůžu.")
r = SO.proved(("zverejni", None), None, sp, None, policy=pol3)
k = [x for x in SO.fronta() if x.get("druh") == "prispevek"]
ok(len(sp.ucalls) == 1 and k and k[0]["stav"] == "rucne" and SCHRANKA and "přístřešek" in SCHRANKA[0]
   and OTEVRENO and "facebook.com/me" in OTEVRENO[0][0], "odmítnutí → text ve schránce, stránka otevřená, žádné přemlouvání")
ok(SO.ke_zverejneni() == [] and SO.muze_zverejnit() is None, "automaticky to znovu nezkouší")
SO.z_okna({"action": "hotovo", "id": k[0]["id"]}, sp)
ok(PR.polozka(qid)["stav"] == "odeslano" and SO.historie()[-1]["druh"] == "prispevek", "Hotovo → příspěvek zapsaný jako venku")

# ------------------------------------------------------------------------------- TikTok a klony
fresh()
ok(not SO.cinnosti()["tiktok"] and SO.plan_kola("tiktok") == [], "TikTok je ve výchozím stavu vypnutý")
SO.nastav_cinnost("tiktok", True)
ok(SO.plan_kola("tiktok") == ["komentovat", "sledovat", "lajkovat", "odpovidat"], "po zapnutí má stejné činnosti (bez příspěvků)")
tt = SO.Extra(cekej=lambda s: None, sit="tiktok", prohlizec="chrome")
sp = FakeSpider()
ok(SO.sit_z_url("https://www.tiktok.com/@farmar/video/123") == "tiktok" and
   SO.koren("https://www.tiktok.com/@farmar/video/123") == "tiktok.com/@farmar", "TikTok se pozná z odkazu i s autorem")
r = tt.smim_sledovat("https://www.tiktok.com/@farmar/video/123", sp)
ok(r.startswith("ANO") and r.endswith("https://www.tiktok.com/@farmar"), "z odkazu na video se sleduje profil @jmeno")
tt.adresa = lambda: ""
ok(tt.smim_sledovat("https://www.tiktok.com/search?q=kone", sp).startswith("NE"), "z výsledků hledání se nesleduje")
tt.handle("sit_komentar", {"odkaz": "https://www.tiktok.com/@farmar/video/123", "autor": "farmar",
                           "text": "Ten traktor zvládl i tu bahnitou cestu, klobouk dolů."}, sp)
x = SO.fronta()[-1]
ok(x["sit"] == "tiktok" and x["prohlizec"] == "chrome", "položka fronty nese síť (sit) a prohlížeč (prohlizec)")
SO.z_okna({"action": "odeslat", "id": x["id"]}, sp)
ok(SO.k_odeslani() is None and SO.k_odeslani("chrome")["id"] == x["id"], "Tvor v Safari ji neodešle, klon v Chromu ano")
ok(SO.odesli(None, sp, prohlizec="safari")["answer"].startswith("Sociální sítě: nic"), "odesli bez prohlížeče klonu nic nedělá")
ok(SO.k_odeslani("chrome", sit="instagram") is None and SO.k_odeslani("chrome", sit="tiktok")["id"] == x["id"],
   "klon si vezme jen položky své sítě")
ok(SO.odesli(None, sp, prohlizec="chrome", sit="instagram")["answer"].startswith("Sociální sítě: nic"),
   "klon Instagramu neodešle položku z TikToku")
z = SO.zadani(2, "tiktok", ["komentovat", "sledovat"])
ok("tiktok.com/tag/" in z and "sit_komentar" in z, "zadání kola na TikToku vede na hashtagy")
ok("Zveřejnit" in SO._zadani_odeslani(x) and "Přidat komentář" in SO._zadani_odeslani(x), "odeslání na TikToku zná pole")
try:
    import klony as _KL
except ImportError:
    _KL = None
ok(SO.karta()["klony"] is (None if _KL is None else _KL.zapnute()), "přepínač Klony se ukáže, až Tvor klony umí")

# ------------------------------------------------------------------------------- komentáře u sledovaných stránek
fresh()
z0 = SO.zadani(1, "facebook", ["komentovat"])
ok("stránek, které už sledujeme" not in z0 and "30 dní" in z0, "bez sledovaných stránek: hledání; příspěvky do 30 dní")
SO.zapis("sledovani", url="https://www.facebook.com/statekvaclavice", autor="Statek Václavice")
SO.zapis("sledovani", url="https://www.facebook.com/search/pages/?q=kone", autor="z hledání")
SO.zapis("sledovani", url="https://www.facebook.com/jezdectvi.tynec", autor="Týnec")
z1 = SO.zadani(1, "facebook", ["komentovat"])
ok(z1.index("stránek, které už sledujeme") < z1.index("search/posts") and "statekvaclavice" in z1
   and "jezdectvi.tynec" in z1 and "search/pages" not in z1.split("když tam nic není")[0],
   "sledované stránky jsou první zdroj příspěvků (bez adres hledání)")
ok(len(SO.sledovane_stranky("facebook", 0, kolik=1)) == 1 and SO.sledovane_stranky("facebook", 0, kolik=1)
   != SO.sledovane_stranky("facebook", 1, kolik=1), "pokaždé jiné sledované stránky")
with open(SO.P("profil.md"), "w", encoding="utf-8") as f:
    f.write(SO.DEFAULT_PROFIL.replace("Příspěvky z posledních 30 dní (čerstvější mají přednost) od lidí a stránek",
                                      "Čerstvé příspěvky (do 14 dní) lidí a stránek"))
ok("30 dní" in SO.profil() and "do 14 dní" not in SO.profil(), "starý výchozí profil: místo 14 dní 30 dní")


# ------------------------------------------------------------------------------- odkazy přímo ze stránky (rychle)
for u in ("https://www.facebook.com/statekradihost", "https://m.facebook.com/profile.php?id=1000123",
          "https://www.facebook.com/people/Jana-Nova/1000456/", "https://www.facebook.com/jezdectvi.tynec/",
          "https://www.instagram.com/statek_cz/", "https://www.tiktok.com/@farmar"):
    ok(SO.je_ucet(u), "účet: " + u)
for u in ("https://www.facebook.com/groups/feed/", "https://www.facebook.com/watch/", "https://www.facebook.com/search/pages/?q=kone",
          "https://www.facebook.com/statek/posts/pfbid0AbC", "https://www.facebook.com/photo/?fbid=1",
          "https://l.facebook.com/l.php?u=x", "https://www.facebook.com/", "https://www.instagram.com/explore/",
          "https://www.tiktok.com/@farmar/video/1", "https://www.halytexas.cz/"):
    ok(not SO.je_ucet(u), "není účet: " + u)
ok(SO.ciste_url("https://www.facebook.com/statek/posts/pfbid0AbC?__cft__[0]=x&__tn__=R") ==
   "https://www.facebook.com/statek/posts/pfbid0AbC", "odkaz bez sledovacích parametrů, velikost písmen zůstane (pfbid)")
radky = "\n".join([
    "https://www.facebook.com/statekradihost?__cft__[0]=x\tStatek Radihošť",
    "https://www.facebook.com/statekradihost\t",
    "https://www.facebook.com/statekradihost/posts/pfbid0AbC123?__cft__=1\t3 h",
    "https://www.facebook.com/groups/55/posts/66/\t2 d",
    "https://www.facebook.com/search/posts/?q=kone\tHledat",
    "https://www.instagram.com/statek_cz/\tjiná síť"])
pr, uc = SO.odkazy_ze_stranky(radky, "facebook")
ok(pr == [("https://www.facebook.com/statekradihost/posts/pfbid0AbC123", "3 h"),
          ("https://www.facebook.com/groups/55/posts/66", "2 d")], "odkazy na příspěvky ze stránky (%s)" % pr)
ok(uc == [("https://www.facebook.com/statekradihost", "Statek Radihošť")], "účty ze stránky bez duplicit a hledání (%s)" % uc)
t = SO.odkazy_text(pr, uc)
ok("ODKAZY NA PŘÍSPĚVKY" in t and "ÚČTY NA TÉTO STRÁNCE" in t and "pfbid0AbC123" in t, "odkazy jdou hlavnímu agentovi")
ok(SO.odkazy_text([], []) == "", "bez odkazů nic navíc")
ok("ODKAZY NA PŘÍSPĚVKY" in SO.role("facebook", ["komentovat"]) and "ÚČTY NA TÉTO STRÁNCE" in SO.role(
    "facebook", ["sledovat"]), "role: číst odkazy z open_url místo procházení obrazovky")
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
if sync_playwright:
    with sync_playwright() as pw:
        b = pw.chromium.launch(); pg = b.new_page()
        pg.set_content('<div role=article><a href="https://www.facebook.com/statek?__tn__=x" role=link>Statek</a>'
                       '<a href="#" role=link id=cas>3 h</a></div><script>document.getElementById("cas").addEventListener('
                       '"focus",function(){this.setAttribute("href","https://www.facebook.com/statek/posts/pfbid0Xy")})</script>')
        pg.evaluate(SO.ODKAZY_PRIPRAV_JS)
        pr, uc = SO.odkazy_ze_stranky(pg.evaluate(SO.ODKAZY_JS), "facebook")
        b.close()
    ok(pr == [("https://www.facebook.com/statek/posts/pfbid0Xy", "3 h")] and uc == [("https://www.facebook.com/statek", "Statek")],
       "JavaScript: čas příspěvku dostane adresu po fokusu a odkazy se přečtou (%s %s)" % (pr, uc))


# ------------------------------------------------------------------------------- odpovědi na reakce a zprávy
fresh()
ok(SO.cinnosti()["odpovidat"] and "odpovidat" in SO.plan_kola("facebook"), "odpovídání je zapnuté a běží každé kolo")
with open(os.path.join(SO.BASE, "stav.json"), "w") as f:       # majitel dřív přepínal, odpovídání bylo vypnuté
    json.dump({"zapnuto": True, "cinnosti": {"komentovat": True, "sledovat": True, "odpovidat": False}}, f)
ok(SO.cinnosti()["odpovidat"] and SO.stav().get("odp_zapnuto_2"), "dřívější vypnuté odpovídání se jednou zapne (majitel o to požádal)")
z = SO.zadani(1, "facebook", ["odpovidat", "komentovat"])
ok(z.index("ODPOVĚDI") < z.index("KOMENTÁŘE") and "facebook.com/notifications" in z and "latest/inbox" in z
   and "sit_zprava" in z, "zadání: nejdřív oznámení a zprávy, pak komentování")
for u in ("https://www.facebook.com/messages/t/1000123/", "https://www.facebook.com/messages/e2ee/t/77",
          "https://business.facebook.com/latest/inbox/all?selected_item_id=1", "https://www.instagram.com/direct/t/3402/"):
    ok(SO.je_konverzace(u), "konverzace: " + u)
for u in ("https://www.facebook.com/messages/", "https://www.facebook.com/statek/posts/pfbid0A", "https://www.facebook.com/statek",
          "https://business.facebook.com/latest/inbox/all"):
    ok(not SO.je_konverzace(u), "není konverzace: " + u)
radky = "\n".join(["https://www.facebook.com/messages/t/1000123/\tJana Nová · Dobrý den, kolik stojí hala? · 5 min",
                   "https://www.facebook.com/messages/t/1000123/\t",
                   "https://www.facebook.com/statek/posts/pfbid0Ab?comment_id=55&reply_comment_id=66&notif_id=9\tPetr odpověděl na váš komentář"])
kv = SO.konverzace_ze_stranky(radky, "facebook")
pr, uc = SO.odkazy_ze_stranky(radky, "facebook")
ok(kv == [("https://www.facebook.com/messages/t/1000123", "Jana Nová · Dobrý den, kolik stojí hala? · 5 min")],
   "konverzace ze stránky zpráv (%s)" % kv)
ok(pr == [("https://www.facebook.com/statek/posts/pfbid0Ab?comment_id=55&reply_comment_id=66", "Petr odpověděl na váš komentář")],
   "odkaz z oznámení vede přímo na komentář (comment_id zůstane, notif_id ne): %s" % pr)
ok("KONVERZACE VE ZPRÁVÁCH" in SO.odkazy_text([], [], kv), "konverzace jdou hlavnímu agentovi")
ok(SO.cista_konverzace("https://business.facebook.com/latest/inbox/all?asset_id=5&selected_item_id=77&mailbox_id=x&nav_ref=y")
   == "https://business.facebook.com/latest/inbox/all?asset_id=5&selected_item_id=77",
   "schránka stránky: zůstane, která konverzace je vybraná")
ok(SO.bez_komentare("https://www.facebook.com/konetynec/posts/pfbid02MD?comment_id=121") ==
   "https://www.facebook.com/konetynec/posts/pfbid02MD", "komentář jde pod příspěvek (bez comment_id)")
exz = SO.Extra(cekej=lambda s: None, plan=["odpovidat"])
exz.adresa = lambda: ""
exz.text_stranky = lambda: ""
spz = FakeSpider()
r = exz.handle("sit_zprava", {"odkaz": "https://www.facebook.com/statek", "komu": "Jana", "jejich_zprava": "Kolik stojí hala?",
                              "text": "Dobrý den, děkujeme za zprávu, brzy se ozveme s nabídkou."}, spz)
ok(r.startswith("NE") and "konverzace" in r, "odpověď na zprávu jen s adresou konverzace")
r = exz.handle("sit_zprava", {"odkaz": "https://www.facebook.com/messages/t/1000123/", "komu": "Jana",
                              "jejich_zprava": "Kolik stojí hala?", "text": "Dobrý den, děkujeme za zprávu, brzy se ozveme s nabídkou."}, spz)
q = [x for x in SO.fronta() if x.get("druh") == "zprava"]
ok(r.startswith("Připraveno") and len(q) == 1 and q[0]["url"] == "https://www.facebook.com/messages/t/1000123"
   and q[0]["stav"] == "ceka", "odpověď na zprávu čeká v K odeslání (nic neodešle sama)")
r = exz.handle("sit_zprava", {"odkaz": "https://www.facebook.com/messages/t/1000123", "komu": "Jana",
                              "jejich_zprava": "Kolik stojí hala?", "text": "Díky, ozveme se."}, spz)
ok(r.startswith("NE") and "už odpověď" in r, "na stejnou zprávu jen jedna odpověď")
exz.adresa = lambda: "https://business.facebook.com/latest/inbox/all?asset_id=5&selected_item_id=88&nav_ref=x"
r = exz.handle("sit_zprava", {"odkaz": "https://business.facebook.com/latest/inbox/all", "komu": "Karel",
                              "jejich_zprava": "Máte volný termín v lednu?", "text": "Leden si ověříme v kalendáři a hned napíšeme."}, spz)
ok(r.startswith("Připraveno") and SO.fronta()[-1]["url"].endswith("selected_item_id=88"),
   "schránka stránky: odpověď ví, do které konverzace patří (%s)" % SO.fronta()[-1].get("url"))
exz.adresa = lambda: ""
r = exz.handle("sit_odpoved", {"odkaz": "https://www.facebook.com/statek/posts/pfbid0Ab?comment_id=55&reply_comment_id=66",
                               "komu": "Petr", "jejich_komentar": "Taky máme plachtovou halu, super!",
                               "text": "To rádi slyšíme, ať slouží!"}, spz)
ok(r.startswith("Připraveno"), "odpověď pod naším komentářem u cizího příspěvku (odkaz z oznámení)")
kz = SO._k_odeslani_karta(q[0])
ok(kz["druh"] == "zprava" and "proc" not in kz, "karta: zpráva s adresou konverzace bez upozornění")
kk = SO.pripravit("komentar", "facebook", "https://www.facebook.com/konetynec/posts/pfbid02MD?comment_id=121", "Držíme palce!")
ok("comment_id" not in SO._zadani_odeslani(kk), "starý komentář s comment_id se při odeslání otevře pod příspěvkem")
SO._fronta_set(kk["id"], stav="zahozeno")
zad = SO._zadani_odeslani(q[0])
ok("messages/t/1000123" in zad and "Enter" in zad and "ODESLÁNO" in zad and "Kolik stojí hala" in zad,
   "odeslání zprávy: otevřít konverzaci, ověřit pisatele, Enter, ODESLÁNO")
ok(SO.z_okna({"action": "odeslat", "id": q[0]["id"]}, spz) == "odesli" and SO.polozka(q[0]["id"])["stav"] == "schvaleno",
   "majitel klikne Odeslat → zpráva je schválená k odeslání")
calls = []
spz.use_computer = lambda client, task: (calls.append(task), "Napsal jsem odpověď a je vidět. ODESLÁNO")[1]
spz.socialni = None
r = SO.odesli(None, spz, prohlizec="safari")
ok(SO.polozka(q[0]["id"])["stav"] == "odeslano" and "✅ Hotovo" in r["answer"] and "Kolik stojí hala" in r["answer"]
   and SO.historie()[-1]["druh"] == "zprava", "po odeslání: hotový úkol ve feedu a zápis v historii (%s)" % r["answer"][:80])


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
ok("set host " not in SF.S_ADOPT and "u contains hledany" in SF.S_ADOPT,
   "převzetí okna nepoužívá vyhrazené slovo host (skript padal → pokaždé nové okno)")
ok("set mini to miniaturized of w" in SF.S_ADOPT, "miniaturized jen v try – okno bez té vlastnosti skript neshodí")


def safari_bez_js(nacte_po):
    """Safari bez „JavaScript z Apple Events“: nová stránka se v okně objeví až po nacte_po čteních textu."""
    st = {"url": "https://www.facebook.com/search/posts/?q=seno", "title": "seno balíky | Facebook",
          "text": "stará stránka seno", "cil": None, "cteni": 0}
    calls = []

    def run(script, *args, **kw):
        name = [k for k, v in vars(SF).items() if v is script and k.startswith("S_")][0]
        calls.append((name,) + args)
        if name == "S_OPEN":
            if st.get("pryc"):
                st["pryc"] = False
                raise SF.SafariError("okno je pryč")
            st["cil"], st["cteni"] = args[1], 0
        if name == "S_ADOPT":
            return "31,tab"
        if name == "S_NEW":
            return "99"
        if name == "S_JS":
            raise SF.SafariError("JavaScript z Apple Events je vypnutý")
        if name == "S_INFO":
            return st["url"] + "\n" + st["title"]
        if name == "S_TEXT":
            if st["cil"]:
                st["cteni"] += 1
                if st["cteni"] > nacte_po:
                    st["url"], st["title"], st["text"], st["cil"] = st["cil"], "zimní ustájení | Facebook", "nové výsledky", None
            return st["text"]
        return ""
    sf = SF.Safari(run=run, sleep=lambda s: None)
    sf.win = 31
    return sf, st, calls

sf, st, calls = safari_bez_js(nacte_po=3)
ok(sf.open("https://www.facebook.com/search/posts/?q=zimn%C3%AD", timeout=2) is True and st["text"] == "nové výsledky"
   and sf.info()[1].startswith("zimní"), "bez JavaScriptu se čeká na NOVOU stránku (ne titulek té minulé)")
sf, st, calls = safari_bez_js(nacte_po=10 ** 9)
ok(sf.open("https://www.facebook.com/search/posts/?q=zimn%C3%AD", timeout=0.3) is False and sf._fresh,
   "nová stránka se nenačetla → open vrátí False (minulá stránka se nečte jako nová)")
sf, st, calls = safari_bez_js(nacte_po=0)
st["pryc"] = True
sf.open("https://www.facebook.com/groups/feed/", timeout=0.5)
ok(not any(c[0] == "S_NEW" for c in calls) and any(c[0] == "S_ADOPT" for c in calls),
   "zavřené tvorovo okno → převezme otevřené okno Safari, nové nedělá")


# ------------------------------------------------------------------------------- odkaz musí vést na příspěvek
fresh()
H = "https://www.facebook.com/search/posts/?q=chov%20skotu&filters=abc"
ok(SO.je_hledani(H) and not SO.je_prispevek(H), "výsledky hledání nejsou příspěvek")
for u in ("https://www.facebook.com/", "https://www.facebook.com/groups/feed/", "https://www.facebook.com/hashtag/kone",
          "https://www.instagram.com/explore/tags/kone/", "https://www.tiktok.com/search?q=kone",
          "https://www.tiktok.com/tag/kone"):
    ok(SO.je_hledani(u) and not SO.je_prispevek(u), "hledání/feed: " + u)
for u in ("https://www.facebook.com/zemedelec.cz/posts/pfbid02abcDEF", "https://www.facebook.com/groups/123/posts/456/",
          "https://www.facebook.com/groups/123/permalink/456/", "https://www.facebook.com/permalink.php?story_fbid=1&id=2",
          "https://www.facebook.com/photo/?fbid=789&set=a.1", "https://www.facebook.com/watch/?v=555",
          "https://www.facebook.com/reel/987", "https://www.facebook.com/share/p/AbC12/",
          "https://www.facebook.com/farma/videos/321/", "https://www.instagram.com/p/Cx1y2/",
          "https://www.instagram.com/reel/Cx1y2/", "https://www.tiktok.com/@farma/video/7311"):
    ok(SO.je_prispevek(u) and not SO.je_hledani(u), "příspěvek: " + u)
ok(not SO.je_prispevek("https://www.facebook.com/farmaslavosov") and not SO.je_hledani(
    "https://www.facebook.com/farmaslavosov"), "stránka autora: ani příspěvek, ani hledání")
ok(SO.norm_url("https://www.facebook.com/watch/?v=1") != SO.norm_url("https://www.facebook.com/watch/?v=2"),
   "dvě videa z /watch se nepletou dohromady")
ok(SO.norm_url("https://www.facebook.com/photo/?fbid=1&set=x") == SO.norm_url("https://facebook.com/photo?fbid=1"),
   "fotka: na sledovacích parametrech nezáleží")
ok(SO.norm_url("https://www.facebook.com/f/posts/6?__cft__=x#y") == "facebook.com/f/posts/6", "balast z odkazu pryč")

ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: ""
sp = FakeSpider()
r = ex.handle("sit_nalez", {"odkaz": H, "autor": "Zemědělec", "o_cem": "redholštýnky a dojicí roboti"}, sp)
ok(r.startswith("NE") and "čas" in r and not ex.nalezy, "nález s adresou hledání se nezapíše, Tvor ví, jak to opravit")
r = ex.handle("sit_komentar", {"odkaz": H, "autor": "Zemědělec", "text": "Deset robotů, to je pořádná dojírna!"}, sp)
ok(r.startswith("NE") and not SO.fronta(), "komentář s adresou hledání nevznikne")
r = ex.handle("sit_komentar", {"odkaz": "https://www.facebook.com/zemedelec.cz", "text": "Pěkná práce!"}, sp)
ok(r.startswith("NE") and "přímo na příspěvek" in r and not SO.fronta(), "komentář jen s adresou stránky nevznikne")
r = ex.handle("sit_nalez", {"odkaz": "https://www.facebook.com/farmaslavosov", "o_cem": "koňské solárium"}, sp)
ok(r.startswith("Zapsáno"), "nález smí mít adresu stránky autora (když jinou nemá)")
r = ex.handle("sit_nalez", {"odkaz": "https://www.facebook.com/permalink.php?story_fbid=pfbid0Ab&amp;id=615",
                            "o_cem": "hříbě Brusinka"}, sp)
ok(r.startswith("Zapsáno") and ex.nalezy[-1]["url"].endswith("story_fbid=pfbid0Ab&id=615"),
   "„zahtmlený“ odkaz (&amp;) se opraví, ať vede na příspěvek, ne na domovskou stránku")

P = "https://www.facebook.com/zemedelec.cz/posts/pfbid02abcDEF"
ex.adresa = lambda: P + "?__cft__[0]=xyz"
r = ex.handle("sit_nalez", {"odkaz": H, "autor": "Zemědělec", "o_cem": "redholštýnky a dojicí roboti"}, sp)
ok(r.startswith("Zapsáno") and SO.norm_url(ex.nalezy[-1]["url"]) == SO.norm_url(P),
   "adresa se vezme z adresního řádku, když Tvor příspěvek otevřel")
r = ex.handle("sit_komentar", {"odkaz": H, "autor": "Zemědělec", "o_cem": "dojírna",
                               "text": "Deset robotů a jeden člověk na dojírně, klobouk dolů."}, sp)
ok(r.startswith("Připraveno") and SO.norm_url(SO.fronta()[-1]["url"]) == SO.norm_url(P),
   "komentář dostane odkaz přímo na příspěvek, majitel se k němu dostane")
ex.adresa = lambda: "https://www.instagram.com/p/Cx1y2/"
r = ex.handle("sit_komentar", {"odkaz": H, "text": "Krásná kobyla."}, sp)
ok(r.startswith("NE"), "adresa z jiné sítě se nepoužije")
ex.adresa = lambda: (_ for _ in ()).throw(RuntimeError("osascript"))
r = ex.handle("sit_komentar", {"odkaz": "https://www.facebook.com/groups/9/posts/10/", "text": "Hezká hříbata, ať rostou."}, sp)
ok(r.startswith("Připraveno"), "přímý odkaz na příspěvek projde i bez adresního řádku")
ok(SO.aktualni_url("neznamy") == "", "neznámý prohlížeč: žádná adresa, žádná chyba")


# ------------------------------------------------------------------------------- účty z výsledků hledání
fresh()
HS = "https://www.facebook.com/search/pages/?q=chov%20kon%C3%AD"
ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: HS
sp = FakeSpider()
for n in ("Chov koní Týnec", "Václavice", "Statek Diblíkov"):
    r = ex.handle("sit_ucet", {"odkaz": HS, "nazev": n, "typ": "stranka", "proc": "koně"}, sp)
    ok(r.startswith("Zapsáno") and "Bez odkazu" in r, "účet z výsledků hledání se zapíše bez odkazu: " + n)
ok(len(ex.ucty) == 3 and all(not z.get("url") for z in ex.ucty), "adresa hledání se k účtům neukládá, nesplynou")
ok(ex.handle("sit_ucet", {"odkaz": HS, "nazev": "Václavice", "typ": "stranka"}, sp) == "Už ho máme v úlovcích.",
   "stejný název podruhé ne")
r = ex.smim_sledovat(HS, sp)
ok(r.startswith("NE") and "název" in r, "sledovat z výsledků hledání nejde – Tvor ví, že má stránku otevřít")
ex.adresa = lambda: "https://www.facebook.com/konetynec"
r = ex.smim_sledovat(HS, sp)
ok(r.startswith("ANO") and r.endswith("https://www.facebook.com/konetynec"), "stránka otevřená: adresa z adresního řádku")
ex.adresa = lambda: HS
r = ex.handle("sit_sledovano", {"odkaz": HS, "nazev": "Chov koní Týnec"}, sp)
ok(SO.norm_url(ex.sledovane[-1]["url"]) == "facebook.com/konetynec" and "Příště" not in r,
   "sledování se zapíše pod adresou schválené stránky, ne hledání")
ok(ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/konetynec", "nazev": "Týnec"}, sp) == "Už ho máme v úlovcích.",
   "sledovaný účet se znovu nezapíše")
r = ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/dvorka/posts/77", "nazev": "Dvorka", "typ": "stranka"}, sp)
ok(r == "Zapsáno." and SO.norm_url(ex.ucty[-1]["url"]) == "facebook.com/dvorka", "z odkazu na příspěvek se vezme stránka autora")
ok(ex.handle("sit_ucet", {"odkaz": "https://www.instagram.com/stajmorava", "nazev": "Stáj Morava"}, sp).startswith("NE"),
   "účet z jiné sítě v tomhle kole ne")


# ------------------------------------------------------------------------------- staré položky s odkazem na hledání
fresh()
SO.zapni()
HQ = "https://www.facebook.com/search/posts/?q=chov%20skotu"
x = SO.pripravit("komentar", "facebook", HQ, "Deset robotů a jediný člověk na dojírně, to je změna.", autor="Zemědělec.cz",
                 o_cem="farma v Senožatech")
sp = FakeSpider()
SCHRANKA.clear(); OTEVRENO.clear()
ok(SO.z_okna({"action": "odeslat", "id": x["id"]}, sp) == "odesli", "Odeslat jde kliknout")
r = SO.odesli(None, sp)
ok(not sp.ucalls, "ovládání počítače se nespustí – příspěvek by hádalo mezi výsledky")
ok(SO.polozka(x["id"])["stav"] == "rucne" and SCHRANKA[-1].startswith("Deset robotů") and OTEVRENO[-1][0] == HQ,
   "text jde do schránky, otevře se hledání, odešle majitel")
ok("Zemědělec" in SO.polozka(x["id"]).get("proc", ""), "u položky je napsané, čí příspěvek hledat")
y = SO.pripravit("komentar", "facebook", "https://www.facebook.com/zemedelec.cz/posts/pfbid0X", "Krásná práce.")
ok(not [q for q in SO.karta()["k_odeslani"] if q["id"] == y["id"]][0].get("proc"), "s pořádným odkazem žádné upozornění")
z = SO.pripravit("komentar", "facebook", HQ, "Dojírna jak z budoucnosti.", autor="Zemědělec.cz")
w = SO.pripravit("zprava", "facebook", "https://www.facebook.com/messages/t/", "Dobrý den, ozveme se.", autor="Jan")
k = SO.karta()["k_odeslani"]
ok(z["id"] not in [q["id"] for q in k] and SO.polozka(z["id"])["stav"] == "zahozeno",
   "čekající komentář s odkazem na hledání Tvor sám zahodí – v K odeslání nemate")
ok(w["id"] not in [q["id"] for q in k], "zpráva bez konkrétní konverzace taky pryč")
ok(y["id"] in [q["id"] for q in k] and SO.polozka(x["id"])["stav"] == "rucne",
   "pořádný komentář i ten, co už majitel posílá ručně, zůstanou")
ok(SO.uklid_fronty() == 0, "úklid podruhé nic nemění")


# ------------------------------------------------------------------------------- vymyšlené zážitky a adresy
fresh()
ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: ""
P1 = "https://www.facebook.com/statekradihost/posts/pfbid0Abc"
r = ex.smim(P1, "Tohle počasí z koní dělá jednolitou hnědou partu, to znám. Aspoň že vypadají spokojeně.")
ok(r.startswith("NE") and "to znam" in r, "„to znám“ = vymyšlená zkušenost → NE")
for t in ("U nás doma je to stejné.", "Naše kobyly to mají taky tak.", "Z vlastní zkušenosti doporučuju seno.",
          "Taky to známe, bláto všude."):
    ok(ex.smim(P1, t).startswith("NE"), "vymyšlený zážitek: " + t)
for t in ("Gratulujeme k úspěšnému roku, ať se daří i dál!", "Krásné záběry, koně ve sněhu mají své kouzlo.",
          "Tohle počasí z koní dělá jednolitou hnědou partu. Aspoň že vypadají spokojeně."):
    ok(ex.smim(P1, t).startswith("ANO"), "normální komentář projde: " + t)
r = ex.handle("sit_komentar", {"odkaz": "https://www.facebook.com/statekradihost", "text": "Krásná mlha nad výběhem."},
              FakeSpider())
ok(r.startswith("NE") and "přímo na příspěvek" in r, "odhadnutá adresa stránky na komentář nestačí")
ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: "https://www.facebook.com/StatekRadihost.cz"
ex.handle("sit_sledovano", {"odkaz": "https://www.facebook.com/statekradihost", "nazev": "Statek Radihošť"}, FakeSpider())
ok(ex.sledovane[-1]["url"] == "https://www.facebook.com/StatekRadihost.cz",
   "sledování se zapíše pod adresou z adresního řádku, ne odhadnutou")


# ------------------------------------------------------------------------------- tempo a varování sítě
fresh()
SO.zapni()
ok(SO.KOLO_MIN == 0 and SO.KOLO_MAX == 0 and SO.PAUZA_S == 0, "žádné umělé pauzy mezi koly ani odesláními")
t0 = time.time()
SO.naplanuj_dalsi("facebook", t=t0)
ok(SO.sst("facebook")["dalsi"] <= t0 + 1, "další kolo hned po předchozím")
import permissions as PM
pol3 = PM.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
pol3.publish_task, pol3.task_text, pol3.social_round = True, "", True
ex = SO.Extra(cekej=lambda s: None, policy=pol3)
ex.adresa = lambda: "https://www.facebook.com/konetynec"
ex.text_stranky = lambda: "Chov koní Týnec ... Tuto funkci teď nemůžete používat. Zkuste to znovu později."
sp = FakeSpider()
r = ex.handle("sit_ucet", {"odkaz": "https://www.facebook.com/konetynec", "nazev": "Týnec"}, sp)
ok(r.startswith("STOP") and ex.varovani, "varování na stránce → hned STOP")
st = SO.stav()
ok(not st.get("zapnuto") and "varování" in st.get("vypnuto", ""), "Sítě se samy vypnou")
ok(any(z.get("druh") == "k_vyrizeni" and "varování" in (z.get("o_cem") or "") for z in SO.historie()),
   "majitel to má v Pro tebe")
ok(SO.karta()["varovani"].startswith("tuto funkci"), "karta SÍTĚ ukazuje varování")
ok(ex.handle("sit_nalez", {"odkaz": "https://www.facebook.com/a/posts/1", "o_cem": "x"}, sp).startswith("STOP"),
   "po varování už žádný nástroj nic neudělá")
sp.socialni = ex
ok(SO.na_rade() is None, "žádné další kolo")
x = SO.pripravit("komentar", "facebook", "https://www.facebook.com/a/posts/9", "Pěkné koně.")
SO._fronta_set(x["id"], stav="schvaleno")
ok(SO.k_odeslani() is None, "po varování se nic neodesílá")
SO.zapni()
ok(not SO.ma_varovani() and SO.k_odeslani() is not None, "až majitel Sítě zapne, jede se dál")
ex2 = SO.Extra(cekej=lambda s: None)
ex2.text_stranky = lambda: ""
r = ex2.handle("sit_varovani", {"co": "Váš komentář vypadá jako spam"}, sp)
ok(r.startswith("STOP") and not SO.stav().get("zapnuto"), "Tvor sám nahlásí varování → STOP a vypnuto")
ok(SO.varovani_v_textu("It looks like you were misusing this feature by going too fast") != "", "anglické varování FB")
ok(SO.varovani_v_textu("Krásné koně, zkuste to někdy u nás v Týnci, přijeďte později") == "",
   "běžný text příspěvku varování není")

fresh()
SO.zapni()
SO._sset("facebook", dalsi=round(time.time() + 1800))
SO.po_startu(FakeSpider())
ok(float(SO.sst("facebook").get("dalsi") or 0) == 0, "po restartu se kolo naplánované se starou pauzou pustí hned")

for t in ("Toto omezujeme, abychom ochránili naši komunitu", "Váš účet jsme dočasně zablokovali",
          "Některé aktivity omezujeme, abychom chránili naši komunitu", "Dočasně jsme omezili některé funkce"):
    ok(SO.varovani_v_textu(t) != "", "české varování FB: " + t)


# ------------------------------------------------------------------------------- majitel pracuje → kolo hned končí
import desktop as DK
fresh()
SO.zapni()
pol4 = PM.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
def run_majitel(client, spider, task, extra=None):
    extra.text_stranky = lambda: ""
    extra.adresa = lambda: ""
    extra.handle("sit_nalez", {"odkaz": "https://www.facebook.com/g/posts/5", "o_cem": "hříbě"}, spider)
    DK.OWNER_INPUT[0] = time.time() + 1                 # majitel začal psát
    r1 = extra.handle("sit_nalez", {"odkaz": "https://www.facebook.com/g/posts/6", "o_cem": "kobyla"}, spider)
    seen["r1"] = r1
    return {"answer": "Skončil jsem."}
sp = FakeSpider()
res = SO.kolo(None, sp, run_majitel, policy=pol4, sit="facebook")
DK.OWNER_INPUT[0] = 0.0
ok(seen["r1"].startswith("STOP") and "majitel" in seen["r1"], "po klávese majitele nástroj vrátí STOP")
st = SO.sst("facebook")
ok(SO.zapnuto() and not st.get("running"), "Sítě zůstanou zapnuté, kolo jen skončí")
ok(st.get("dalsi", 0) >= time.time() + SO.PO_MAJITELI_S - 5, "další kolo až po chvíli klidu")
ok("přerušil" in res["answer"], "shrnutí řekne, že kolo přerušil kvůli práci majitele")
ok(len([z for z in SO.historie() if z.get("druh") == "nalez"]) == 1, "druhý nález se po přerušení už nezapsal")

fresh()
SO.zapni()
x = SO.pripravit("komentar", "facebook", "https://www.facebook.com/a/posts/77", "Krásné hříbě, ať roste.")
SO._fronta_set(x["id"], stav="schvaleno")
sp = FakeSpider(uc=lambda task, s: "MAJITEL PRACUJE – majitel na Macu píše nebo kliká. Nic dalšího jsem neudělal.")
SCHRANKA.clear()
r = SO.odesli(None, sp)
ok(SO.polozka(x["id"])["stav"] == "schvaleno" and not SCHRANKA, "majitel pracuje: odeslání počká, schránku nepřepíše")
ok(sp.socialni is None, "po odeslání režim zase zavřený")

ok(SO.norm_url("www.facebook.com/search/pages/?q=kone") == "facebook.com/search/pages", "adresa bez https")
ok(SO.je_hledani("https://cs-cz.facebook.com/search/posts/?q=kone") and SO.je_hledani("m.facebook.com/search/top?q=x"),
   "hledání i na jazykové a mobilní subdoméně")
ok(SO.je_prispevek("https://mbasic.facebook.com/farma/posts/123"), "příspěvek i na mbasic")
ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: ""
ex.text_stranky = lambda: ""
P9 = "https://www.facebook.com/statek/posts/pfbid0Z"
for t in ("U nás je to úplně stejné, bláto všude.", "Taky jsme to letos zažili."):
    ok(ex.smim(P9, t).startswith("NE"), "vymyšlený zážitek: " + t)
ok(ex.smim(P9, "To znamená, že jaro je blízko. Krásné fotky!").startswith("ANO"), "„To znamená“ není zážitek")
y = SO.pripravit("komentar", "facebook", "https://www.facebook.com/statekradihost/posts/pfbid0Q", "Hnědá parta, to znám.")
kq = [q for q in SO.karta()["k_odeslani"] if q["id"] == y["id"]][0]
ok("to znam" in kq["proc"] and len(kq["proc"]) < 80, "karta krátce varuje u vymyšleného zážitku")
ex = SO.Extra(cekej=lambda s: None)
ex.adresa = lambda: "https://www.facebook.com/search/pages/?q=x"
ex.text_stranky = lambda: ""
ex.handle("sit_sledovano", {"odkaz": "https://www.facebook.com/search/pages/?q=x", "nazev": "Statek X"}, FakeSpider())
ok(not ex.sledovane[-1].get("url"), "sledování se pod adresou hledání nezapíše")

# ------------------------------------------------------------------------------- lajky (přání majitele) a ohlas u klona
import permissions as PM
fresh()
pol3 = PM.Policy({"publish_own": False, "computer_control": True, "typing": True, "see_screen": True, "confirm": "never"})
pol3.publish_task, pol3.task_text, pol3.social_round = True, "", True
sp = FakeSpider()
ok("lajkovat" in SO.plan_kola("facebook"), "lajkování je ve výchozím plánu (majitel si ho přál)")
ex = SO.Extra(cekej=lambda s: None, policy=pol3, sit="facebook", plan=SO.plan_kola("facebook"))
ex.adresa = lambda: ""
ex.text_stranky = lambda: ""
ok("sit_smim_lajk" in ex.names and "sit_lajknuto" in ex.names and "LAJKY" in ex.system, "kolo dostane nástroje i pravidla lajků")
PL = "https://www.facebook.com/stajnapoli/posts/pfbid0AbC"
ok(klik(pol3, "To se mi líbí") == PM.CONFIRM, "bez schválení kódem lajk neprojde ani v kole")
r = ex.handle("sit_smim_lajk", {"odkaz": PL}, sp)
ok(r.startswith("NE") and "sit_nalez" in r, "nezapsaný příspěvek lajknout nesmí (%s)" % r[:40])
ok(ex.handle("sit_smim_lajk", {"odkaz": "https://www.facebook.com/search/top/?q=kone"}, sp).startswith("NE"),
   "adresu hledání lajknout nesmí")
ex.handle("sit_nalez", {"odkaz": PL, "autor": "Stáj NaPoli", "o_cem": "fotky z jarního výcviku"}, sp)
r = ex.handle("sit_smim_lajk", {"odkaz": PL}, sp)
ok(r.startswith("ANO"), "zapsaný nález lajknout smí (%s)" % r[:40])
ok(klik(pol3, "To se mi líbí") == PM.ALLOW and klik(pol3, "Like") == PM.ALLOW, "po ANO kód pustí jeden klik na To se mi líbí")
ok(klik(pol3, "Sledovat") == PM.CONFIRM and klik(pol3, "Sdílet") == PM.CONFIRM, "Sledovat ani Sdílet tím neprojdou")
ok(klik(pol3, "To se mi líbí", okno="Zprávy – Seznam") == PM.CONFIRM, "mimo sociální síť lajk neprojde")
r = ex.handle("sit_lajknuto", {"odkaz": PL}, sp)
ok(r.startswith("Zapsáno") and SO.dnes_lajku() == 1 and SO.historie()[-1]["druh"] == "lajk", "lajk se zapíše jako hotový úkol")
ok(SO.historie()[-1].get("autor") == "Stáj NaPoli", "u lajku je vidět, čí příspěvek (z nálezu)")
ok(klik(pol3, "To se mi líbí") == PM.CONFIRM, "po zápisu se okno pro lajk zase zavře")
ok(ex.handle("sit_smim_lajk", {"odkaz": PL}, sp).startswith("NE"), "podruhé stejný příspěvek ne")
ok(SO.dnes_prace() == 1 and SO.karta()["lajk"] == 1 and SO.karta()["lajku"] == 1, "lajk se počítá do dnešní práce i na kartě")
ok("1 lajk" in SO.souhrn(ex), "souhrn kola lajky vyjmenuje")
SO.nastav_cinnost("lajkovat", False)
ok("lajkovat" not in SO.plan_kola("facebook"), "přepínač Lajkuje lajky vypne")
ex2 = SO.Extra(cekej=lambda s: None, policy=pol3, sit="facebook", plan=SO.plan_kola("facebook"))
ok("sit_smim_lajk" not in ex2.names and "LAJKY" not in ex2.system and "bez ANO od sit_smim_lajk" in ex2.system,
   "vypnuté lajky: žádný nástroj a v pravidlech nelajkovat")
SO.nastav_cinnost("lajkovat", True)
SO.nastav_cinnost("komentovat", False)
SO.nastav_cinnost("sledovat", False)
ok("lajkovat" not in SO.plan_kola("facebook"), "lajkuje jen u kola, které prochází příspěvky (%s)" % SO.plan_kola("facebook"))
SO.nastav_cinnost("komentovat", True)
SO.nastav_cinnost("sledovat", True)


class KlonSpider(FakeSpider):
    klon = object()


ks = KlonSpider()
ok(SO.ohlas(ks, "nalez", "Stáj NaPoli") == "◎ vytáhl jsem: Stáj NaPoli"
   and ks.overlay.sent[-1] == {"cmd": "klon", "ulovek": "◎ vytáhl jsem: Stáj NaPoli"}, "klon ohlásí úlovek štítkem u okna")
ex3 = SO.Extra(cekej=lambda s: None, sit="facebook", plan=["komentovat"])
ex3.adresa = lambda: ""
ex3.text_stranky = lambda: ""
ex3.handle("sit_nalez", {"odkaz": "https://www.facebook.com/farma/posts/pfbid0Q", "autor": "Farma Lhota",
                         "o_cem": "nové seno"}, ks)
ex3.handle("sit_komentar", {"odkaz": "https://www.facebook.com/farma/posts/pfbid0Q", "autor": "Farma Lhota",
                            "text": "Krásné seno, ať se daří!"}, ks)
ul = [m["ulovek"] for m in ks.overlay.sent if m["cmd"] == "klon"]
ok(ul[-2:] == ["◎ vytáhl jsem: Farma Lhota", "✎ komentář k odeslání: Farma Lhota"], "každá hotová věc hned štítek (%s)" % ul[-2:])
said = []
sp1 = FakeSpider()
sp1.overlay.say = lambda text, for_=None: said.append(text)
SO.ohlas(sp1, "sledovani", "Statek Radihošť")
ok(said == ["+ sleduju: Statek Radihošť"] and not [m for m in sp1.overlay.sent if m["cmd"] == "klon"],
   "jeden Tvor (bez klonů) to řekne bublinou")

print("\n%d chyb" % fails)
sys.exit(1 if fails else 0)
