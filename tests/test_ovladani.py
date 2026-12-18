# -*- coding: utf-8 -*-
"""Nové ovládání (17. 12.): Účty a propojení, nastavení klonů (panáček a práce pro každou síť), menu Doupěte.
Spuštění: python3 tests/test_ovladani.py [cesta k agent/]"""
import json, os, re, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "agent"))
import trezor, klony as KL, socialni as SO, den_ui

chyby = 0


def ok(c, msg):
    global chyby
    print(("ok   " if c else "FAIL ") + msg)
    if not c:
        chyby += 1


# ------------------------------------------------------------------ Účty a propojení
trezor.ULOZISTE = trezor.Pamet()
tmp = tempfile.mkdtemp()
import propojeni
propojeni._cesta_vlastnich = lambda: os.path.join(tmp, "ucty.json")
ids = [k["id"] for k in trezor.katalog()]
ok({"facebook", "instagram", "tiktok", "gmail", "seznam", "linkedin", "x"} <= set(ids), "katalog: sítě i e-maily")
ok(trezor.uloz("gmail", "pavel@gmail.com", "tajne") is None, "Gmail jde uložit")
ok(trezor.udaje("gmail") == ("pavel@gmail.com", "tajne"), "Gmail: údaje zpátky jen přes udaje()")
ok(trezor.prehled().get("gmail") == "pavel@gmail.com", "přehled ukazuje login, ne heslo")
ok("tajne" not in json.dumps(trezor.prehled()), "heslo v přehledu není")
ok(trezor.uloz("neznamy", "a", "b") == "Neznámý účet.", "neznámý účet se neuloží")
wid, err = trezor.pridej_web("Shopify", "admin.shopify.com")
ok(err is None and wid == "web-shopify", "vlastní web: id %s" % wid)
ok(trezor.login_url(wid) == "https://admin.shopify.com", "vlastní web: https doplněné")
ok(trezor.uloz(wid, "obchod@firma.cz", "h") is None and trezor.login(wid) == "obchod@firma.cz", "vlastní web: přihlášení")
ok(not any("heslo" in json.dumps(v) or "obchod@firma.cz" in json.dumps(v) for v in trezor.vlastni()),
   "v souboru vlastních webů není login ani heslo")
ok(trezor.pridej_web("Zlý", "javascript:alert(1)")[1] is not None, "jiná adresa než https se nepřidá")
trezor.smaz(wid); trezor.odeber_web(wid)
ok(wid not in [k["id"] for k in trezor.katalog()] and trezor.udaje(wid) is None, "odebrat web smaže i přihlášení")
ok([u["sit"] for u in trezor.stav()] == list(trezor.SITE), "stav() pro průvodce: dál jen sítě klonů")

# ------------------------------------------------------------------ klony: každá síť svoje činnosti a panáček
SO.BASE = KL.BASE = tempfile.mkdtemp()
c0 = SO.cinnosti()
ok(SO.cinnosti("instagram")["komentovat"] == c0["komentovat"], "bez nastavení klon dělá, co je obecně zapnuté")
SO.nastav_cinnost("komentovat", False, sit="instagram")
ok(SO.cinnosti("instagram")["komentovat"] is False, "Instagram: komentování vypnuté jen pro něj")
ok(SO.cinnosti("facebook")["komentovat"] is True and SO.cinnosti()["komentovat"] is True, "Facebook a obecné beze změny")
SO.nastav_cinnost("instagram", True)
ok("komentovat" not in SO.plan_kola("instagram") and SO.plan_kola("instagram"), "plán kola Instagramu bez komentářů")
ok("komentovat" in SO.plan_kola("facebook"), "plán kola Facebooku s komentáři")
ok(SO.Extra(sit="instagram").plan and "komentovat" not in SO.Extra(sit="instagram").plan, "Extra bere činnosti sítě")
sk = KL.skiny_site()
ok(set(sk) == set(KL.SITE) and len(set(sk.values())) == len(KL.SITE), "výchozí panáčci: každá síť jiný %s" % sk)
ok(KL.nastav_skin("tiktok", "trigon-zlato") and KL.skin_site("tiktok") == "trigon-zlato", "panáček pro TikTok uložený")
ok(KL.nastav_skin("tiktok", "neexistuje") is None and KL.skin_site("tiktok") == "trigon-zlato", "neznámý skin se neuloží")
k = SO.karta()
kn = k.get("klony_nast") or {}
ok(kn.get("site", {}).get("tiktok", {}).get("skin") == "trigon-zlato", "karta SÍTĚ nese nastavení klonů")
ok(kn["site"]["instagram"]["cinnosti"]["komentovat"] is False, "karta: činnosti Instagramu")
ok(kn["site"]["facebook"]["ucet"] == "", "karta: účet bez uloženého přihlášení prázdný")


class Ov:
    def __init__(self):
        self.sent = []

    def send(self, c, **kw):
        self.sent.append((c, kw))


class Sp:
    overlay = Ov()


SO.z_okna({"action": "klon_skin", "sit": "facebook", "skin": "trigon"}, Sp())
ok(KL.skin_site("facebook") == "trigon", "z karty: panáček pro Facebook")
SO.z_okna({"action": "cinnost", "co": "lajkovat", "on": False, "sit": "facebook"}, Sp())
ok(SO.cinnosti("facebook")["lajkovat"] is False and SO.cinnosti("tiktok")["lajkovat"] is True, "z karty: lajky jen FB")

# ------------------------------------------------------------------ Doupě: menu a sekce
h = den_ui.DEN_HTML
for t in ("presets", "site", "ucty", "prefs"):
    ok('data-open="%s"' % t in h, "menu: %s" % t)
ok('data-open="klony"' not in h and "if (name === 'klony')" in h, "klony jsou v záložce Sítě a klony")
ok("Počasí" not in h and "Zprávy dne" not in h, "Teď: žádné počasí")
import re as _re
_tiles = _re.findall(r'<button class="tile"[^>]*>', h)
ok(len(_tiles) == 5 and sum(" hidden" not in t for t in _tiles) == 2, "Teď: jen 2 funkční dlaždice (Uklidit, Sítě), zbytek schovaný")
ok('id="tedQp"' in h and 'id="tedCh"' in h and "$('tedQn').textContent" in h and "$('tedChn').textContent" in h, "Teď: ke schválení + chybí")
ok("$('tedQp').addEventListener" in h and "openPart(go, true)" in h, "dlaždice a pilulky jsou klikací")
ok('id="tedQ"' not in h and h.index('id="siteQ"') < h.index('<section class="prefs"'), "Ke schválení je na Teď")
ok('details class="pokr"' in h and 'aria-label="CLOVV"' in h, "Pokročilé schované, nové logo")
ids_h = set(re.findall(r'id="([^"]+)"', h))
ok(not (set(re.findall(r"\$\('([^']+)'\)", h)) - ids_h), "každé $('id') v Doupěti existuje")
ok(h.index('class="bar"') < h.index('class="tabs menu"'), "příkazová řádka je nad menu (vždy po ruce)")
ok("Přihlásit v okně" in h and "Klíčence" in h, "Účty: přihlášení v okně a Klíčenka")
ok(not den_ui.check_html(h), "Doupě projde kontrolou %s" % den_ui.check_html(h))

# ------------------------------------------------------------------ Co ještě chybí (typ podnikání)
import doporuceni as DP
DP._cesta = lambda: os.path.join(tmp, "dop.json")
ok(DP.odhad("Stavíme haly a jízdárny pro koně, realizace po celé ČR") == "remeslo", "odhad: řemeslo (haly)")
ok(DP.odhad("Prodávám e-book a šablony přes Gumroad") == "digital", "odhad: digitální produkty")
ok(DP.odhad("Kavárna s rezervacemi") == "lokal", "odhad: místní podnik")
d = DP.karta(ulozene={"facebook": True}, vlastni=[], site={"facebook"}, obchod_ok=False, text="montáž hal")
ok(d["typ"] == "remeslo" and d["auto"], "karta: typ podle textu")
st = {p["id"]: p["hotovo"] for p in d["polozky"]}
ok(st["facebook"] and st["sit-fb"] and not st["instagram"] and not st["profil"], "karta: co je hotové %s" % st)
ok(d["hotovo"] == 2 and d["celkem"] == len(d["polozky"]), "karta: počty")
gbp = next(p for p in d["polozky"] if p["id"] == "gbp")
ok(gbp["akce"].get("web", [""])[1].startswith("https://business.google.com"), "chybějící web: tlačítko ho přidá")
d2 = DP.karta(ulozene={"web-firemni-profil-google": True}, vlastni=[{"id": "web-firemni-profil-google",
              "nazev": "Firemní profil Google", "url": "https://business.google.com/"}], site=set(), obchod_ok=True, text="haly")
ok(next(p for p in d2["polozky"] if p["id"] == "gbp")["hotovo"], "přidaný web s přihlášením = hotovo")
ok(DP.zvol("eshop") and DP.karta(ulozene={}, vlastni=[], site=set(), obchod_ok=False, text="haly")["typ"] == "eshop",
   "majitel vybral typ sám")
ok(DP.zvol("auto") and DP.zvoleny() is None and not DP.zvol("nesmysl"), "zpět na auto, neznámý typ ne")
ok("ucDop" in h and "Co ještě chybí" in h, "Doupě: Co ještě chybí v Účtech")

# ------------------------------------------------------------------ štos u Tvora: štítek místo „≡ 4“
import spider_core as SC
ok(SC.trophy_label(1) == "1 úlovek dnes" and SC.trophy_label(4) == "4 úlovky dnes" and SC.trophy_label(7) == "7 úlovků dnes",
   "štítek štosu říká, co číslo znamená")

# ------------------------------------------------------------------ Safari: zavře jen to, co Tvor sám otevřel
import safari as SF
volani = []
def run_(script, *a):
    volani.append((script, a))
    return "42,tab" if script == SF.S_ADOPT else "7"
sf = SF.Safari(run=run_, sleep=lambda *_: None)
sf.win, sf.vlastni = 42, None
ok(sf.zavri() is False and not volani, "cizí karta majitele se nezavírá")
sf.win, sf.vlastni = 7, "okno"
ok(sf.zavri() is True and volani[-1][0] == SF.S_ZAVRI_OKNO and sf.win is None, "vlastní okno Tvor po sobě zavře")
sf.win, sf.vlastni = 9, "karta"
ok(sf.zavri() is True and volani[-1][0] == SF.S_ZAVRI_KARTU, "vlastní kartu zavře, okno nechá")

# ------------------------------------------------------------------ zprávy z Doupěte se k agentovi opravdu dostanou
import agent as AG
src_ov = open(os.path.join(os.path.dirname(den_ui.__file__), "overlay.py"), encoding="utf-8").read()
emit = set(re.findall(r'emit\(\{"([a-z_]+)"', src_ov))
reader = {"ready", "confirm_reply", "reply", "hint", "stop", "quit"}       # vyřizuje _reader sám
chybi = emit - reader - set(AG.Overlay.INBOX_KEYS)
ok(not chybi, "každá zpráva z overlaye má cestu k agentovi (chybí: %s)" % sorted(chybi))
ok("self.setup =" not in src_ov, "data průvodce nepřepisují metodu Panel.setup")

# ------------------------------------------------------------------ tlačítka panelu fungují i během úkolu
import queue as _queue, time as _time
ok(set(AG.Overlay.SIDE_KEYS) <= set(AG.Overlay.INBOX_KEYS), "boční zprávy jsou i mezi známými")
ov_ = AG.Overlay.__new__(AG.Overlay)
ov_.inbox = _queue.Queue()
dosly = []
ov_.set_side_handler(lambda m: dosly.append(m) or ("setup" in m))
ov_._side_q.put({"setup": {"action": "pozdeji"}})
ov_._side_q.put({"social": {"action": "start"}})
_time.sleep(0.3)
ok(len(dosly) == 2, "boční vlákno vyřídí kliky hned (hlavní smyčka může mít rozdělaný úkol)")
ok(ov_.inbox.qsize() == 1, "co boční vlákno nevyřídí, jde do hlavní fronty")
ok("setupCard({ close: true })" in h, "průvodce jde zavřít vždy hned (Později / Hotovo)")

# záznam 17. 12.: tvor pod kurzorem chytal klik na cookie tlačítko, rámečky klonů dělaly čáry, průvodce ležel přes okna
ok("_prisel_pod_mys()" in src_ov and "def _prisel_pod_mys" in src_ov, "tvor, který přijde pod myš, klik propustí")
ok("box = [(x, y), (x + w, y)" not in src_ov and "rohy = (" in src_ov, "klon má jen rohy, žádné čáry přes okna")
ok("r[1] + r[3] + 26.0 * s" in src_ov, "maskot klona sedí pod oknem, ne přes karty")
src_ag = open(os.path.join(os.path.dirname(den_ui.__file__), "agent.py"), encoding="utf-8").read()
ok('pv["schovany"] = "klony"' in src_ag and 'self.overlay.send("uhni")' in src_ag, "při přihlašování průvodce i Doupě uhnou")
ok('"uhni"' in src_ov.split("PANEL_CMDS")[1][:400], "overlay zná povel uhni")

ok(".den.has-feed .prefs" not in h, "Nastavení se ukáže i po výsledku úkolu")
ok("klavesnice: true" in h and 'm.get("klavesnice")' in src_ov, "klik do pole Doupěte vezme klávesnici")
ok('done["nechano"] = True' in src_ov, "bez odpovědi úklid nehlásí „uklizeno“")
ok('"klony" if getattr(self, "_klony_prihlasuji", False)' in src_ag, "průvodce se neotevře přes přihlašování klonů")
# Co ještě chybí: obecné věci podle toho, co zrovna řešíš + vlastní údaje (bez hesel)
import doporuceni as DP2
_bak = None
try:
    _bak = open(DP2._cesta(), encoding="utf-8").read()
except OSError:
    pass
ok(DP2.zvol_oblast("web") and DP2.oblast() == "web", "oblast Web jde zvolit")
kw = DP2.karta(ulozene={}, vlastni=[], site=[], obchod_ok=False, text="haly")
ids = [x["id"] for x in kw["polozky"]]
ok("web_hosting" in ids and "gsc" in ids and "web_sprava" in ids, "u Webu jsou základní věci k webu")
ok(DP2.uloz_info("web_sprava", "WordPress") is None and DP2.info().get("web_sprava") == "WordPress", "údaj se uloží")
ok(DP2.uloz_info("web_sprava", "heslo: abc") is not None, "heslo do údajů nejde")
ok(DP2.uloz_info("neco", "x") is not None, "neznámá položka nejde")
ok("WordPress" in DP2.info_cs(), "Tvor údaj zná při práci")
kw = DP2.karta(ulozene={}, vlastni=[], site=[], obchod_ok=False, text="haly")
ok(next(x for x in kw["polozky"] if x["id"] == "web_sprava")["hotovo"], "vyplněný údaj je hotový")
ok(DP2.zvol("eshop") and DP2.oblast() == "web" and DP2.info().get("web_sprava"), "volba typu nesmaže oblast ani údaje")
if _bak is None:
    os.remove(DP2._cesta())
else:
    open(DP2._cesta(), "w", encoding="utf-8").write(_bak)
ok("action: 'oblast'" in h and "action: 'info'" in h, "Doupě posílá oblast a údaje")
ok('a == "oblast"' in src_ov and 'a == "info"' in src_ov, "overlay je uloží")

# „Teď dělám“: lidsky co dělá, poslední kroky, co dál
import prace as PR
_o = []
PR.posli = _o.append
PR.zacni("sítě kolo")
ok("sociální sítě" in _o[-1]["ted"], "úkol sítě = lidská věta")
PR.nastav(*PR.klony_veta([("facebook", "prihlasit"), ("tiktok", "ruce")]))
ok("přihlásíš na Facebooku" in _o[-1]["ted"] and _o[-1]["dal"], "klony čekají na přihlášení = řekne to a co bude dál")
PR.krok("Facebook: ◎ lajk: Jan")
ok(_o[-1]["kroky"][-1] == "Facebook: lajk: Jan", "krok bez technických značek")
PR.konec("Hotovo.\ndetail")
ok(_o[-1]["ted"] == "" and _o[-1]["kroky"][-1] == "Hotovo: Hotovo.", "konec ukáže výsledek")
PR.posli = None
ok("case 'prace'" in h and '"prace"' in src_ov.split("DEN_CMDS")[1][:300], "Doupě kreslí Teď dělám")

# myš jen se svolením: klik na Tvora → za 3 s; pohyb majitele → pustí
import json as _json, computer_agent as CA2
ok(CA2.Executor.ceka_na_mys is True, "běžný Tvor čeká na svolení k myši")
_tp = CA2.TORCKA_FILE          # ne natvrdo /tmp – testy nesmí přepisovat soubor běžícího Tvora
_old = open(_tp).read() if os.path.exists(_tp) else None
open(_tp, "w").write(_json.dumps({"mys": False, "t": _time.time()}))
ok(CA2.Executor._mys_svoleno() is False, "bez kliknutí na Tvora myš nemá")
open(_tp, "w").write(_json.dumps({"mys": True, "t": _time.time()}))
ok(CA2.Executor._mys_svoleno() is True, "po kliknutí ji má")
open(_tp, "w").write(_json.dumps({"mys": False, "t": _time.time() - 60}))
ok(CA2.Executor._mys_svoleno() is True, "bez běžícího overlaye nic neblokuje")
if _old is None:
    os.remove(_tp)
else:
    open(_tp, "w").write(_old)
ok("self._cekej_na_mys()" in open(CA2.__file__, encoding="utf-8").read(), "před klikem a psaním čeká na myš")
ok("o.mys_svol()" in src_ov and "self._mys_ok" in src_ov and "MYS_ODPOCET = 3.0" in src_ov, "klik na Tvora = odpočet 3 s")
import plocha_klona as PK2
ok(PK2.ExecutorKlona.ceka_na_mys is False, "klon s vlastní myší nečeká")
ok('data-key="mys_po_kliku"' in h, "v Nastavení jde vypnout")

ok("schovaný / ztlumený Tvor na myš nikdy nesahá" in src_ov and "not self._skryty()" in src_ov, "schovaný Tvor myš nebere")
ok("nikdy přes něj" in src_ov and "x = f.origin.x - 170.0 * s" in src_ov, "pavouk v rohu neleží přes otevřené Doupě")
# jen jeden Tvor naráz
import tempfile as _tf
_lk = os.path.join(_tf.mkdtemp(), "l")
ok(AG.jedina_instance(_lk) is True, "první Tvor se spustí")
import subprocess as _sp
_r = _sp.run([sys.executable, "-c", "import sys;sys.path.insert(0,%r);import fcntl;f=open(%r,'a+');\ntry:\n fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB);print('volno')\nexcept OSError:\n print('obsazeno')" % (os.path.dirname(AG.__file__), _lk)], capture_output=True, text=True)
ok(_r.stdout.strip() == "obsazeno", "druhá kopie Tvora se nespustí")

# učení: slabá místa z deníku trenéra
src_ca = open(CA2.__file__, encoding="utf-8").read()
ok("Sebe na snímcích NEHLEDEJ" in src_ca, "Tvor nehledá sám sebe na snímku")
ok("toolset_name is only accepted" in src_ca, "chyba 400 toolset_name: jednou opravit a zkusit znovu")
ok("NEZKOUŠEJ to znovu" in src_ca and "_chybi_opravneni >= 2" in src_ca, "chybějící oprávnění se neopakuje dokola")
ok('"uklid_po_startu": False' in src_ov, "úklid se po startu sám neptá (zapneš v Nastavení)")

# za myší nechodí
ok(SC.CHASE_CURSOR is False, "tvor nepřibíhá ke kurzoru")
ok("sim.set_hang(mx, my) if (user and busy" not in src_ov, "při práci nevisí pod kurzorem majitele")

ok("bezi=bool(self.running or socialni.bezi())" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "agent.py")).read(), "aktualizace nerestartuje uprostřed kola Sítí")

ok("nemám zapnutou žádnou síť" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "socialni.py")).read(), "Sítě bez zapnuté sítě řeknou proč")

import computer_agent as _CA
_h, _sc, _w = [], [{"type": "tool_use", "name": "computer", "input": {"action": "scroll", "scroll_direction": "up"}}], \
    [{"type": "tool_use", "name": "computer", "input": {"action": "wait"}}]
_r = []
for _i in range(5):
    _r.append(_CA._kruh(_h, _sc)); _CA._kruh(_h, _w)
ok(_r == [1, 2, 3, 4, 5] and _CA.KRUH_VAROVANI == 3 and _CA.KRUH_STOP == 5, "kruh: stejný skrol dokola se pozná (čekání se nepočítá)")
ok("točil jsem se v kruhu" in open(_CA.__file__).read(), "kruh: po 5 opakováních skončí")

import uceni as _U
_U._today = lambda: "2026-01-01"
_U.dnes = lambda: {"den": "2026-01-01", "tokeny": 10**12, "kola": 0}
_U.time.sleep = lambda s: None
_msgs = []
_n = [0]
def _st():
    _n[0] += 1
    return _n[0] > 2
ok(_U._do_zitrka(_st, _msgs.append) is False and "zítra" in _msgs[0], "učení bez konce: po limitu čeká na zítřek, Esc ukončí")
ok(len(_U.VYCHOZI_UKOLY) >= 8, "učení: různé druhy úkolů (web, mapy, Finder, Poznámky…)")

_src_ag = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "agent.py")).read()
ok("JEN_OBRAZOVKA[0] = True" in _src_ag and 'out = [t for t in out if t["name"] in ("use_computer"' in _src_ag, "trénink: jen přes obrazovku, ne čtení na pozadí")
_src_d = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "desktop.py")).read()
ok("dur = min(0.7, max(0.2," in _src_d, "myš jede plynule jako člověk (0,2–0,7 s), ne teleport")

_src_o = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "overlay.py")).read()
ok("SetsCursorInBackground" in _src_o and "_kurzor_skryj(True)" in _src_o and "_post_mouse_move(*kde)" in _src_o,
   "packa: při práci schová kurzor a pak ho vrátí majiteli, kde byl")
ok('data-key="packa"' in den_ui.DEN_HTML and '"packa": True' in _src_o, "packa jde vypnout v Nastavení (výchozí zapnuto)")

_src_o = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "overlay.py")).read()
ok('MYS_SAM_PO = float(os.getenv("TVOR_MYS_SAM_PO", "10")' in _src_o and ">= MYS_SAM_PO" in _src_o,
   "myš: když majitel 10 s nesahá, Tvor si ji vezme sám (učení nestojí)")

import agent as _AG
ok(_AG.bez_mysi_web("najdi na Googlu kurz eura") and not _AG.bez_mysi_web("Ve Finderu najdi soubory ve Stažených")
   and not _AG.bez_mysi_web("Otevři Poznámky a vytvoř poznámku"), "web jde do vlastního okna Chromu, aplikace Macu ne")
ok(not _AG.mac_aplikace("Podívej se na obrazovku v aplikaci Google Chrome a popiš, co je vidět")
   and _AG.mac_aplikace("Otevři aplikaci Kalkulačka") and _AG.mac_aplikace("Ve Finderu otevři Stažené")
   and not _AG.mac_aplikace("Podívej se na aktuální obrazovku a popiš, co je vidět"),
   "„v aplikaci Google Chrome“ není aplikace Macu → vlastní okno, myš majitele nebrat")
_src_ag = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent", "agent.py"), encoding="utf-8").read()
ok("i mezi koly (trenér, snímek, další úkol) myš majitele nebrat" in _src_ag
   and "celé učení: myš majitele jen pro aplikace Macu" in _src_ag and "_vrat_popredi(" in _src_ag,
   "učení drží zákaz myši i mezi koly a vrací majitelovu aplikaci dopředu")
ok("def _moje_okno" in _src_ag and "PK.SYSTEM_VLASTNI_OKNO" in open(_AG.__file__).read(), "vlastní okno: klik přes DevTools, myš majitele se nehne")

import uceni as _UC, plocha_klona as _PK
ok(_UC.je_o_poloze("Když nevidíš pavouka, zjisti jeho pozici a přesuň ho k hodnotě")
   and not _UC.je_o_poloze("Když vyskočí cookie lišta, hned ji zavři")
   and "NENÍ" in _PK.SYSTEM_VLASTNI_OKNO and "našel se na obrazovce" not in _UC.TRENER_SYS,
   "trénink: žádné hledání pavouka ve vlastním okně, lekce o jeho poloze se zahodí")

ok(_AG.finish_problem({"answer": "2:02 h", "status": "hotovo", "proof": "Trasa Praha–Brno autem 2:02 h, 209,4 km"},
                      True, ["Mapa ukazuje trasu: 2:02 h, 209,4 km"]) is None
   and _AG.finish_problem({"answer": "x", "status": "hotovo", "proof": "Trasa trvá 3:15 h"}, True, ["…"]) is not None,
   "finish: údaj, který tvor opravdu viděl, stačí jako důkaz; vymyšlený ne")
_src_ag2 = open(_AG.__file__, encoding="utf-8").read()
ok("potvrzení hned zamítnuto" in _src_ag2 and "def _moje_chrome_pidy" in _src_ag2,
   "trénink: potvrzení hned Ne, fokus zpátky majiteli i když vepředu zůstal Tvorův Chrome")

import time as _t, computer_agent as _CA
_d = _CA.dnes_cs(_t.mktime((2026, 12, 17, 12, 0, 0, 0, 0, -1)))
ok(_d.startswith("Dnes je čtvrtek 17. 12. 2026") and "pozítří sobota" in _d and _CA.dnes_cs() in _AG.system_for(),
   "tvor ví, jaký je dnes den (pozítří = sobota, ne neděle)")

_src_ag3 = open(_AG.__file__, encoding="utf-8").read()
ok(_AG._TRENINK_ZAKAZ_APP.search("Nastavení systému") and _AG._TRENINK_ZAKAZ_APP.search("Snímek obrazovky")
   and not _AG._TRENINK_ZAKAZ_APP.search("Kalkulačka")
   and "trénink NIKDY nesmí spadnout na majitelovu plochu" in _src_ag3 and "JEN_WEB[0] = BEZ_MYSI_WEB" in _src_ag3,
   "trénink: webové kolo jen ve vlastním okně (bez okna žádná plocha/Safari), Nastavení a Snímek obrazovky zakázané")
import cdp as _CDP
class _K(_CDP.Karta):
    def __init__(s): s.cap = None
    def viewport(s): return (1454, 728)
    def eval(s, js): return "[0,0,2]"
_k = _K()
class _S:
    def call(s, m, p=None, timeout=None):
        _k.cap = p; return {"data": ""}
_k.s = _S()
_k.snimek(1454, 728)
_c = _k.cap["clip"]
ok(max(_c["width"], _c["height"]) * _c["scale"] * 2 <= 2576, "snímek vlastního okna na Retině nepřekročí limit API")

_ev = ["Na obrazovce je rubrika Ekonomika na novinky.cz, první článek se jmenuje Americký Kongres schválil rozpočet"]
ok(_AG.finish_problem({"answer": "Americký Kongres…"}, True, _ev) is None
   and _AG.finish_problem({"answer": "x", "status": "hotovo", "proof": "první článek v rubrice Ekonomika: Americký Kongres"},
                          True, _ev) is None
   and _AG.finish_problem({"answer": "x", "status": "hotovo"}, True, ["…"]) is not None,
   "finish: zapomenutý status/proof doplní poslední popis obrazovky; prázdná práce dál neprojde")

ok(not _AG.mac_aplikace("najdi otevírací dobu nejbližší pošty v Praze 1 a ověř ji na dvou webech")
   and not _AG.mac_aplikace("Česká pošta Praha 1 Jindřišská, otevírací doba")
   and _AG.mac_aplikace("spočítej 23 × 47 v Kalkulačce") and _AG.mac_aplikace("Otevři Mail")
   and not _AG.mac_aplikace("najdi e-mail firmy"),
   "„pošta“ (Česká pošta) není aplikace Mail → web ve vlastním okně, ne plocha majitele")
ok("bez_tazeni = True" in open(_AG.__file__, encoding="utf-8").read() and "aktualni" in _PK.OTEVRI_TOOL["description"],
   "trénink: žádné tažení v aplikacích, adresa vlastního okna přes otevri_adresu aktualni")

import permissions as _PM
ok(not _PM.BANK_RX.search(_PM.fold("Kolik kroků denně ujít? | Fitnessrevolution.cz"))
   and _PM.BANK_RX.search(_PM.fold("Revolut – Přihlášení")) and _PM.BANK_RX.search(_PM.fold("app.revolut.com")),
   "bankovnictví: „Fitnessrevolution“ není Revolut, skutečný Revolut pořád ano")

_Z = _PK.PlochaKarty.zkratka_ok
ok(_Z("cmd+a") and _Z("cmd+f") and _Z("Page_Down") and _Z("shift+Tab") and not _Z("cmd+shift+r")
   and not _Z("cmd+Up") and not _Z("cmd+l") and not _Z("ctrl+alt+x"),
   "vlastní okno: jen bezpečné zkratky (Cmd+Shift+R a spol. propadaly do systému)")

class _BR:
    def __init__(s): s.zavrene = []
    def call(s, m, p=None, timeout=None):
        if m == "Target.getTargets":
            return {"targetInfos": [{"targetId": i, "type": "page"} for i in ("A", "B", "C")]}
        if m == "Target.closeTarget":
            s.zavrene.append(p["targetId"])
        return {}
_pr = _CDP.Prohlizec.__new__(_CDP.Prohlizec); _pr.br = _BR(); _pr.majitel = False
_pm = _CDP.Prohlizec.__new__(_CDP.Prohlizec); _pm.br = _BR(); _pm.majitel = True
ok(_pr.zavri_ostatni("B") == 2 and _pr.br.zavrene == ["A", "C"] and _pm.zavri_ostatni("B") == 0,
   "Tvorův Chrome: jedno okno, staré a karty z odkazů se zavřou; majitelův Chrome nikdy")

_quit = []
_old_b, _old_run = _AG._bezici_aplikace, _AG.subprocess.run
_AG._bezici_aplikace = lambda: {"com.apple.finder", "com.apple.calculator", "com.apple.SystemProfiler", "x.pavel"}
_AG.subprocess.run = lambda cmd, **k: _quit.append(cmd[-1])
_z = _AG._zavri_nove_aplikace({"com.apple.finder", "x.pavel"})
_AG._bezici_aplikace, _AG.subprocess.run = _old_b, _old_run
ok(_z == ["com.apple.SystemProfiler", "com.apple.calculator"] and len(_quit) == 2,
   "po kole tréninku zavře aplikace, které si Tvor otevřel; majitelovy nechá")

import spider_core as _SC
_sim = _SC.SpiderSim(1440, 900)
_sim.handle({"cmd": "zone", "rect": [260, 40, 920, 760]})
_ok_z = True
for _ in range(40):
    _sim._wander_goal()
    gx, gy = _sim.goal
    _ok_z &= 260 <= gx <= 1180 and 40 <= gy <= 800
_sim.handle({"cmd": "zone", "rect": None})
ok(_ok_z and _sim.zone is None and not _SC.SpiderSim._pick_wander_act.__code__.co_consts is None,
   "pracuje v okně: pavouk se toulá jen u něj (ne v Docku, u Koše, na jiné aplikaci)")

class _KK:
    def info(s): return ("https://radynadosah.cz/kava", "Káva")
    def kolecko(s, *a, **k): pass
_pk = _PK.PlochaKarty.__new__(_PK.PlochaKarty); _pk.k = _KK(); _pk.limit_skrolu = True
_n_ok = 0
for _ in range(_PK.PlochaKarty.SKROLU_NA_STRANKU):
    _pk.scroll(400, 400, "down", 3); _n_ok += 1
try:
    _pk.scroll(400, 400, "down", 3); _stop = False
except Exception as e:
    _stop = "prošel" in str(e)
ok(_n_ok == _PK.PlochaKarty.SKROLU_NA_STRANKU and _stop, "vlastní okno: po stejné stránce neskroluje donekonečna")

class _KK2:
    def info(s): return ("https://www.yr.no/en/details/table/2-3078610", "Brno")
    def klik(s, *a, **k): pass
    def kolecko(s, *a, **k): pass
_pk2 = _PK.PlochaKarty.__new__(_PK.PlochaKarty); _pk2.k = _KK2(); _pk2.limit_skrolu = True
_n2 = 0
try:
    for _ in range(10):
        _pk2.click(500, 300); _n2 += 1
    _st2 = False
except Exception as e:
    _st2 = "klikl" in str(e)
ok(_st2 and _n2 == _PK.PlochaKarty.STEJNY_KLIK, "vlastní okno: neklikne pořád na stejný bod grafu")
_pk3 = _PK.PlochaKarty.__new__(_PK.PlochaKarty); _pk3.k = _KK2(); _pk3.limit_skrolu = True
_n3 = 0
try:
    for i in range(200):
        _pk3.click(30 * (i % 40), 30 * (i // 40)); _n3 += 1
    _st3 = False
except Exception as e:
    _st3 = "dokonči" in str(e)
ok(_st3 and _n3 == _PK.PlochaKarty.AKCI_NA_WEB, "vlastní okno: na jednom webu se netočí donekonečna")
_pk4 = _PK.PlochaKarty.__new__(_PK.PlochaKarty); _pk4.k = _KK2(); _pk4.limit_skrolu = False
for _ in range(60): _pk4.click(500, 300)
ok(True, "mimo trénink (sítě) bez limitu kliků")
class _KK3(_KK2):
    def klavesa(s, *a, **k): pass
_pk5 = _PK.PlochaKarty.__new__(_PK.PlochaKarty); _pk5.k = _KK3(); _pk5.limit_skrolu = True
try:
    for i in range(40):
        _pk5.key("End" if i % 2 else "Home")
    _st5 = False
except Exception as e:
    _st5 = "prošel" in str(e)
ok(_st5, "vlastní okno: Home/End dokola po stejné stránce taky zastaví")

_sim2 = _SC.SpiderSim(1440, 900)
_sim2.handle({"cmd": "zone", "rect": [260, 40, 920, 760]})
_sim2.zone_pauza = True
_sim2._wander_goal()
ok(_sim2.goal[0] > 1300, "majitel pracuje nad Tvorovým oknem: pavouk uhne k okraji, nesedí mu na okně")

print("VŠE OK (0 chyb)" if not chyby else "%d chyb" % chyby)
sys.exit(1 if chyby else 0)
