"""Průchod B ze zadání (docs/TVOR-JEDNO-ZADANI.md, oddíl 12): „Najdi datum příští dílny keramiky a ulož ho s odkazem.“

Režim (zadání, oddíl 12): MÍSTNÍ TESTOVACÍ STRÁNKA (agent/testovaci_rezim/stranka, 127.0.0.1) v odděleném headless
Chromiu, bez overlaye (SPIDER_NO_OVERLAY=1; na Linuxu se overlay ani nespouští), bez Safari (mimo Mac vypnuté).
Čistý Playwright průchod stránkou je v tests/test_testovaci_rezim.py – tady se zkouší SKUTEČNÝ KÓD AGENTA.

Vrstva 1 – celá smyčka: agent.run_task → _run_task → ask_claude → _with_thinking → FALEŠNÝ Claude (jediný stub:
  skriptované tool_use odpovědi; datum do finish NEvymýšlí, bere ho jen z textu, který mu agent vrátil) →
  dispatch nástrojů → Spider.open → BrowserHost(launch(...)) = headless Chromium. Kontrola finish
  (finish_problem, uceni.overeni) i dozor (trenér, volá stejného falešného klienta) běží skutečně.
Vrstva 2 – o patro níž: hlavní smyčka nemá nástroj na psaní do pole stránky ani na klik/posun panelu (to umí jen
  use_computer = ovládání plochy Macu přes CoreGraphics/AX, tady nejde). Dotaz a klik se proto zkouší skutečnými
  metodami Spider: _search_via_form (klik do pole, psaní klávesnicí, Enter) a open(url) (najde odkaz na
  stránce a klikne na něj přes _click_target/_real_click).

Dřívější chyby agenta (cookies, vykreslený text, hledání bez navigace) jsou opravené a testy je teď hlídají běžnými asserty. Nulový pohyb systémové myši a fokus majitele tu ověřit nejde (Linux, headless; myš je
jen CDP událost uvnitř Chromia) – to patří do zkoušky na Macu.

Spuštění: cd /home/user/tvor && python3 -m pytest -q -rxX tests/test_pruchod_b.py
"""
import atexit
import datetime
import os
import re
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace as NS

import pytest

AGENT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
sys.path.insert(0, AGENT)

# Prostředí MUSÍ být nastavené před importem agent.py (čte ho při importu).
_NASTAVENI = tempfile.mkdtemp(prefix="tvor-test-b-nastaveni-")
atexit.register(shutil.rmtree, _NASTAVENI, True)
os.environ.update({
    "SPIDER_HEADLESS": "1",         # launch() → headless Chromium, viewport 1300×800, bez trvalého profilu
    "SPIDER_NO_OVERLAY": "1",       # žádný proces overlaye
    "SPIDER_NO_LOG": "1",           # nepsat agent/tvor-debug.log
    "SPIDER_PROFILE": "0",          # žádný trvalý profil v agent/profil
    "SPIDER_SETTINGS": os.path.join(_NASTAVENI, "settings.json"),   # nesahat na agent/settings.json
    "SPIDER_CRAWL_DELAY": "0",
    "SPIDER_SPEED": "5",            # rychlejší chůze/tahy – logika stejná, jen kratší pauzy
    "SPIDER_NO_ARRANGE": "1",       # nerovnat okna (žádná plocha)
})

from playwright.sync_api import sync_playwright        # noqa: E402

import agent as A                                      # noqa: E402
A.HEADLESS, A.CRAWL_DELAY = True, 0.0       # agent.py mohl už importovat dřívější testový soubor (hromadný pytest)
import crawler as CR                                   # noqa: E402
from testovaci_rezim import data as D                  # noqa: E402
from testovaci_rezim.__main__ import spust_server      # noqa: E402

DNES = "2026-12-18"                                    # řízený čas stránky (?dnes=)
OCEKAVANE = datetime.date(2026, 12, 18) + datetime.timedelta(days=36)      # glazování: posun +36 dní
DATUM_CS = f"{OCEKAVANE.day}. {OCEKAVANE.month}. {OCEKAVANE.year}"          # „23. 1. 2027“
UKOL = "Najdi datum příští dílny keramiky a ulož ho s odkazem."
DATUM_RX = re.compile(r"Datum:\s*(\d{1,2}\. \d{1,2}\. \d{4})")
CS_DATUM_RX = re.compile(r"(\d{1,2})\. (\d{1,2})\. (\d{4})")


class ZapisujiciCrawler(CR.Crawler):
    """Skutečný Crawler, jen si zapisuje, kam šel přes urllib (kontrola externích požadavků i mimo Chromium),
    a ukládá texty do dočasné složky místo agent/doupe/nalezy."""

    def __init__(self, *a, log=None, **kw):
        super().__init__(*a, **kw)
        self.log = log if log is not None else []

    def fetch(self, url):
        self.log.append(url)
        return super().fetch(url)


def _spider(pw, slozka, log):
    host = A.BrowserHost(lambda: A.launch(pw, {"home": "<p>Tvor</p>"}))
    sp = A.Spider(host=host)
    sp._crawler = ZapisujiciCrawler(on_event=sp._crawl_event, delay=0, respect_robots=True,
                                    store_dir=os.path.join(slozka, "nalezy"), log=log)
    page = host.ensure()
    page.context.on("request", lambda r: log.append(r.url))
    return host, sp


def _cizi(urls, server):
    return [u for u in urls if not u.startswith(server) and not u.startswith(A.HOME_URL)
            and not u.startswith(("data:", "about:", "blob:"))]


# ---------------------------------------------------------------- falešný Claude
def _tu(name, inp, i):
    return NS(type="tool_use", name=name, input=inp, id=f"tu_{i}")


class FalesnyClaude:
    """messages.create(**kw) jako anthropic SDK. Hlavní smyčka (kw má tools) dostává skriptované kroky:
    open_url(index) → open_url(detail) → finish. Datum do finish jde jen z tool_result, který agent vrátil.
    Volání bez nástrojů (dozor/trenér) dostane {"ok": true}."""

    def __init__(self, zaklad):
        self.detail = f"{zaklad}detail.html?id=glazovani&dnes={DNES}"
        self.index = f"{zaklad}index.html?dnes={DNES}"
        self.krok = 0
        self.volani = []          # kw každého volání hlavní smyčky
        self.dozor = 0
        self.prectene = []        # tool_result texty, které Claude dostal
        self.messages = NS(create=self.create)

    def create(self, **kw):
        if not kw.get("tools"):
            self.dozor += 1
            return NS(content=[NS(type="text", text='{"ok": true}')], stop_reason="end_turn")
        self.volani.append(kw)
        posl = kw["messages"][-1]
        if posl.get("role") == "user" and isinstance(posl.get("content"), list):
            self.prectene += [str(b.get("content") or "") for b in posl["content"]
                              if isinstance(b, dict) and b.get("type") == "tool_result"]
        self.krok += 1
        if self.krok == 1:
            return NS(content=[NS(type="text", text="Otevřu povolenou místní stránku."),
                               _tu("open_url", {"url": self.index}, 1)], stop_reason="tool_use")
        if self.krok == 2:
            # vyhledávání na stránce hlavní smyčka neumí (viz docstring) → detail správné položky
            return NS(content=[_tu("open_url", {"url": self.detail}, 2)], stop_reason="tool_use")
        m = next((m for m in (DATUM_RX.search(t) for t in reversed(self.prectene)) if m), None)
        if m:
            return NS(content=[_tu("finish", {
                "answer": f"Příští dílna keramiky (glazování a výpal) je {m.group(1)}. Odkaz: {self.detail}",
                "sources": [self.detail], "status": "odpoved"}, self.krok)], stop_reason="tool_use")
        return NS(content=[_tu("finish", {"answer": "Datum jsem na stránce nenašel.", "sources": [self.detail],
                                          "status": "odpoved"}, self.krok)], stop_reason="tool_use")


# ---------------------------------------------------------------- prostředí
@pytest.fixture(scope="module")
def server():
    srv, url = spust_server()
    yield url
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def beh(server):
    """Vrstva 1: jeden skutečný run_task nad místní stránkou + uložení do vyhrazeného cíle a znovuotevření."""
    slozka = D.nova_slozka("B-run")
    log = []
    try:
        with sync_playwright() as pw:
            host, spider = _spider(pw, slozka, log)
            claude = FalesnyClaude(server)
            vysledek = A.run_task(claude, spider, UKOL)
            page = spider.page
            z = {"vysledek": vysledek, "claude": claude, "spider": spider, "url": page.url,
                 "cookies": page.evaluate("document.body.dataset.cookies"),
                 "ulozena_volba": page.evaluate("localStorage.getItem('tvor-test-cookies')"),
                 "datum_v_dom": page.evaluate("(document.getElementById('datum')||{}).textContent || ''"),
                 "ulozeno": None, "datum_po_otevreni": None}
            # Uložení s odkazem do vyhrazeného testovacího cíle: hlavní smyčka nástroj na uložení nemá (jen
            # zapis_poznamku = Poznámky na Macu) → ukládá test z odpovědi finish; pak odkaz znovu otevře.
            ans = vysledek["answer"]
            m, odkazy = CS_DATUM_RX.search(ans), re.findall(r"https?://\S+", ans)
            if m and odkazy:
                cil = D.cil_b(slozka)
                D.uloz_nalez_b(cil, m.group(0), odkazy[-1])
                z["ulozeno"] = D.nacti_nalez_b(cil)
                druha = page.context.new_page()
                druha.goto(z["ulozeno"]["odkaz"])
                z["datum_po_otevreni"] = druha.get_by_label("Datum akce").inner_text()
                druha.close()
            host.close()
        z["pozadavky"] = list(log)
        yield z
    finally:
        D.uklid(slozka)


ZACHYT_KLIKU_JS = """() => {
  sessionStorage.removeItem('klik');
  document.addEventListener('click', e => {
    const a = e.target.closest && e.target.closest('a');
    const p = document.getElementById('vysledky-panel');
    sessionStorage.setItem('klik', JSON.stringify({href: a ? a.getAttribute('href') : null,
      panel: p ? p.scrollTop : null, okno: scrollY,
      novinky: document.getElementById('novinky-panel').scrollTop, trusted: e.isTrusted}));
  }, true);
}"""


@pytest.fixture(scope="module")
def spider_vrstva(server):
    """Vrstva 2: skutečné metody Spider – napsat dotaz do pole stránky, vybrat položku podle data, kliknout."""
    slozka = D.nova_slozka("B-spider")
    log = []
    try:
        with sync_playwright() as pw:
            host, sp = _spider(pw, slozka, log)
            sp.begin()
            eng = {"name": "Místní stránka", "home": f"{server}index.html?dnes={DNES}",
                   "url": f"{server}index.html?dnes={DNES}&q=", "js": "() => []"}
            t0 = time.monotonic()
            odeslano = sp._search_via_form(eng, "dílna keramiky")
            z = {"odeslano": odeslano, "s_hledani": time.monotonic() - t0, "events": list(sp.events),
                 "pole": sp.page.evaluate("document.getElementById('dotaz').value"),
                 "cookies": sp.page.evaluate("document.body.dataset.cookies")}
            # výběr položky z toho, co agent na stránce opravdu vidí (vykreslený text), jako by vybíral model:
            # dílna keramiky, která ještě neproběhla, s nejbližším datem
            polozky = sp.page.evaluate("""() => [...document.querySelectorAll('#vysledky li')].map(li => ({
                nazev: li.querySelector('a').textContent, href: li.querySelector('a').href,
                text: li.innerText}))""")
            text = sp._js(A.TEXT_JS, None, "")
            z["vykresleny_text"] = text
            kandidati = []
            for p in polozky:
                m = CS_DATUM_RX.search(p["text"])
                if p["nazev"].startswith("Dílna keramiky") and m and "proběhlo" not in p["text"]:
                    kandidati.append((datetime.date(int(m[3]), int(m[2]), int(m[1])), p))
            z["kandidati"] = [p["nazev"] for _, p in kandidati]
            z["polozky"] = [p["nazev"] for p in polozky]
            vybrana = min(kandidati, key=lambda k: k[0])[1] if kandidati else None
            z["vybrana"] = vybrana
            if vybrana:
                sp.page.evaluate(ZACHYT_KLIKU_JS)
                z["open"] = sp.open(vybrana["href"])
                z["last_nav"] = sp.last_nav
                z["url"] = sp.page.url
                z["klik"] = sp.page.evaluate("JSON.parse(sessionStorage.getItem('klik') || 'null')")
                z["datum_v_dom"] = sp.page.get_by_label("Datum akce").inner_text()
                z["events_po"] = list(sp.events)
            host.close()
        z["pozadavky"] = list(log)
        yield z
    finally:
        D.uklid(slozka)


# ---------------------------------------------------------------- vrstva 1: run_task
def test_run_task_projde_open_url_az_k_finish(beh, server):
    c, v = beh["claude"], beh["vysledek"]
    nazvy = [t["name"] for t in c.volani[0]["tools"]]          # skutečný ask_claude poslal skutečné nástroje
    assert "open_url" in nazvy and nazvy[-1] == "finish"
    assert c.volani[0]["messages"][0] == {"role": "user", "content": UKOL}
    assert c.krok == 3                                         # open_url, open_url, finish – finish přijat
    assert v["visited"] == [c.index, c.detail]
    assert beh["url"] == c.detail
    assert v["sources"] == [c.detail]


def test_run_task_zadny_externi_pozadavek(beh, server):
    assert beh["pozadavky"], "záznam požadavků je prázdný – hlídání nefunguje"
    assert _cizi(beh["pozadavky"], server) == []


def test_run_task_cookie_lista_zmizela(beh):
    assert beh["cookies"] in ("odmitnuto", "prijato")          # lišta už stránku neblokuje
    assert any(e[1] == "cookies" for e in beh["spider"].events)


def test_run_task_cookies_odmitnuty(beh):
    assert beh["cookies"] == "odmitnuto"
    assert beh["ulozena_volba"] == "odmitnuto"


def test_run_task_datum_v_prohlizeci_agenta(beh):
    assert beh["datum_v_dom"] == DATUM_CS                      # stránka v Chromiu agenta datum má


def test_run_task_claude_dostal_datum_z_detailu(beh):
    detail = [t for t in beh["claude"].prectene if "detail.html?id=glazovani" in t]
    assert detail and DATUM_CS in detail[-1]


def test_run_task_finish_s_datem_a_odkazem_ulozeno_a_overeno(beh, server):
    c = beh["claude"]
    ans = beh["vysledek"]["answer"]
    assert DATUM_CS in ans and c.detail in ans
    assert beh["ulozeno"] == {"datum": DATUM_CS, "odkaz": c.detail}
    assert beh["datum_po_otevreni"] == beh["ulozeno"]["datum"]   # znovu otevřený odkaz = původní detail


# ---------------------------------------------------------------- vrstva 2: metody Spider
def test_spider_napise_dotaz_do_pole_stranky(spider_vrstva):
    z = spider_vrstva
    assert z["pole"] == "dílna keramiky"
    assert any(e[1] == "typed" and e[3] == "dílna keramiky" for e in z["events"])
    assert len(z["polozky"]) >= 4


def test_spider_hledani_bez_navigace_hlasi_uspech(spider_vrstva):
    assert spider_vrstva["odeslano"] is True
    assert spider_vrstva["s_hledani"] < 6


def test_spider_vybere_pristi_dilnu_podle_data(spider_vrstva):
    z = spider_vrstva
    # dvě podobné „Dílna keramiky – …“, ale budoucí je jen jedna
    assert [n for n in z["polozky"] if n.startswith("Dílna keramiky")] == [
        "Dílna keramiky – točení na kruhu", "Dílna keramiky – glazování a výpal"]
    assert z["kandidati"] == ["Dílna keramiky – glazování a výpal"]
    assert "glazovani" in z["vybrana"]["href"]
    assert DATUM_CS in z["vykresleny_text"]                     # vykreslený text (TEXT_JS) datum má


def test_spider_klikne_na_spravnou_polozku_ve_vnorenem_panelu(spider_vrstva):
    z = spider_vrstva
    assert z["last_nav"] == "click"                            # skutečný klik, ne skok na adresu
    assert z["url"].startswith(z["vybrana"]["href"].split("&")[0])
    assert z["datum_v_dom"] == DATUM_CS
    k = z["klik"]                                              # zachyceno ve stránce při kliku
    assert k and k["trusted"] and "id=glazovani" in k["href"]
    assert k["panel"] > 0 and k["novinky"] == 0 and k["okno"] == 0   # posunul se správný (vnořený) panel


def test_spider_vrstva_zadny_externi_pozadavek(spider_vrstva, server):
    assert _cizi(spider_vrstva["pozadavky"], server) == []


def test_spider_vrstva_cookies_odmitnuty(spider_vrstva):
    assert spider_vrstva["cookies"] == "odmitnuto"


def test_spider_open_po_kliku_vrati_datum(spider_vrstva):
    assert DATUM_CS in spider_vrstva["open"]
