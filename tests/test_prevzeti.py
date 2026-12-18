"""Převzetí karty majitelem (zadání oddíl 8, Chrome): sáhne-li majitel do okna, krok se zastaví a vstup se nevydá.

Dvě poloviny:
  * Python (stub CDP s řízenými hodinami): vlastní vstup převzetí nespustí; majitelova událost mezi kroky → další
    vstup 0×, MajitelPrevzal; tah uvolní tlačítko; po klidu 3 s / uvolni_prevzeti() zase jde.
  * Stránka (headless Chromium přes Playwright, skutečné CDP): vložený hlídač ukládá jen čas a druh (žádné klávesy
    ani text), Tvorův klik přes Kartu se nezaznamená, page.mouse.click / klávesnice z testu (= majitel) ano."""
import http.server
import json
import os
import re
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import kontakt as K  # noqa: E402
import cdp  # noqa: E402

import pytest  # noqa: E402


def setup_function(_):
    K._reset_pro_testy()


class Hodiny:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class StrankaStub:
    """Stub CDP, který v Pythonu napodobí hlídač ve stránce: záznam poslední majitelovy události a okno vlastního
    vstupu (lease).  Vlastní mousePressed / klávesa v okně → nic; mimo okno → záznam jako od majitele."""

    def __init__(self, hodiny):
        self.h = hodiny
        self.vstupy = []
        self.zaznam = None
        self.lease = None
        self.skripty = []
        self.pri_pohybu = None

    def majitel(self, druh="pointerdown", z="mimo"):
        self.zaznam = {"t": self.h() * 1000.0, "druh": druh, "z": z}

    def _udalost(self, druh, x=None, y=None):
        lz = self.lease
        if lz is None:
            return self.majitel(druh, "nevi")
        if self.h() * 1000.0 > lz["do"] or druh not in lz["druhy"]:
            return self.majitel(druh, "mimo")
        if x is not None and lz["x"] is not None and ((x - lz["x"]) ** 2 + (y - lz["y"]) ** 2) ** 0.5 > 40:
            self.majitel(druh, "daleko")

    def call(self, method, params=None, timeout=30.0, session=None):
        p = params or {}
        if method == "Page.addScriptToEvaluateOnNewDocument":
            self.skripty.append(p["source"])
            return {"identifier": "1"}
        if method == "Runtime.evaluate":
            e = p.get("expression", "")
            if "/*tvor-lease*/" in e:
                a = json.loads(re.search(r"\}\)\((\{.*\})\)\s*$", e, re.S).group(1))
                self.lease = {"do": self.h() * 1000.0 + a["ms"], "druhy": a["druhy"], "x": a["x"], "y": a["y"]}
                return {"result": {"value": json.dumps(self.zaznam)}}
            if "/*tvor-cti*/" in e:
                return {"result": {"value": json.dumps(self.zaznam)}}
            if "innerWidth, innerHeight" in e:
                return {"result": {"value": "[800, 600]"}}
            return {"result": {"value": None}}
        if method == "Input.dispatchMouseEvent":
            self.vstupy.append(p["type"])
            if p["type"] == "mousePressed":
                self._udalost("pointerdown", p["x"], p["y"])
            elif p["type"] == "mouseWheel":
                self._udalost("wheel", p["x"], p["y"])
            elif p["type"] == "mouseMoved" and self.pri_pohybu:
                self.pri_pohybu()
            return {}
        if method == "Input.dispatchKeyEvent":
            self.vstupy.append(p["type"])
            if p["type"] in ("keyDown", "rawKeyDown"):
                self._udalost("keydown")
            return {}
        if method.startswith("Input."):
            self.vstupy.append(method)
            self._udalost("input")
        return {}

    def kliky(self):
        return self.vstupy.count("mousePressed")


def _karta():
    h = Hodiny()
    s = StrankaStub(h)
    k = cdp.Karta(None, "T", None, None, spojeni=s, sleep=lambda _t: None, hodiny=h)
    return k, s, h


def test_hlidac_se_vlozi_do_karty():
    k, s, h = _karta()
    assert s.skripty and "__tvorHlidac" in s.skripty[0]
    assert "pointerdown" in s.skripty[0] and "keydown" in s.skripty[0] and "isTrusted" in s.skripty[0]


def test_vlastni_vstup_neprevezme():
    k, s, h = _karta()
    assert k.klik(100, 100) is True
    h.t += 0.5
    assert k.klik(300, 200) is True                      # druhý klik daleko, ale ve vlastním novém okně
    k.pis("ahoj")
    k.klavesa("Return")
    k.kolecko(400, 300, 0, 240)
    h.t += 10
    assert k.klik(100, 100) is True                      # vlastní klik dlouho po vypršení okna – nový lease
    assert s.zaznam is None and k.majitel_prevzal() is None
    assert s.kliky() == 3


def test_majitel_mezi_kroky_dalsi_vstup_nevyda():
    k, s, h = _karta()
    assert k.klik(100, 100) is True
    h.t += 1.0
    s.majitel("pointerdown")                            # majitel kliknul do okna karty
    h.t += 0.2
    assert k.majitel_prevzal() == pytest.approx(h.t - 0.2)
    pred = list(s.vstupy)
    for akce in (lambda: k.klik(100, 100), lambda: k.pis("ahoj"), lambda: k.klavesa("Return"),
                 lambda: k.tah(1, 1, 50, 50), lambda: k.kolecko(10, 10, 0, 100), lambda: k.najed(5, 5),
                 lambda: k.vloz_text("x"), lambda: k.vloz_tajne("heslo")):
        with pytest.raises(cdp.MajitelPrevzal) as e:
            akce()
        assert isinstance(e.value, cdp.KontaktOdmitnut) and e.value.vysledek == K.PRERUSENO
        assert "Majitel sáhl do okna – krok jsem zastavil" in str(e.value) and e.value.druh == "pointerdown"
    assert s.vstupy == pred                              # ani pohyb kurzoru, ani úhoz


def test_majitel_sahne_behem_psani():
    k, s, h = _karta()
    puvodni = s._udalost
    pocet = [0]

    def udalost(druh, x=None, y=None):
        puvodni(druh, x, y)
        if druh == "keydown":
            pocet[0] += 1
            h.t += 1.0                                   # další znak po vteřině → okno se obnoví a hlídač se přečte
            if pocet[0] == 2:
                s.majitel("keydown")                     # majitel začal psát sám
    s._udalost = udalost
    with pytest.raises(cdp.MajitelPrevzal):
        k.pis("abcdefgh", cps=1)
    assert pocet[0] <= 3 and s.vstupy.count("keyDown") == s.vstupy.count("keyUp")   # nic nezůstalo držené


def test_tah_pri_prevzeti_uvolni_tlacitko():
    k, s, h = _karta()

    def pohyb():
        h.t += 0.1
        if s.kliky() and s.zaznam is None:               # tlačítko je dole, kurzor táhne
            s.majitel("mousedown")
    s.pri_pohybu = pohyb
    with pytest.raises(cdp.MajitelPrevzal):
        k.tah(10, 10, 400, 300)
    assert s.kliky() == 1 and s.vstupy[-1] == "mouseReleased" and k.tlacitka == 0


def test_klid_3_s_nebo_uvolneni():
    k, s, h = _karta()
    h.t += 1.0
    s.majitel("wheel")
    h.t += 2.0
    with pytest.raises(cdp.MajitelPrevzal):
        k.klik(100, 100)
    h.t += 0.9                                           # 2,9 s od majitelova kolečka – pořád ne
    with pytest.raises(cdp.MajitelPrevzal):
        k.klik(100, 100)
    assert s.kliky() == 0
    h.t += 0.2                                           # 3,1 s klidu → zase smí
    assert k.klik(100, 100) is True and s.kliky() == 1
    s.majitel("keydown")
    with pytest.raises(cdp.MajitelPrevzal):
        k.klavesa("Tab")
    k.uvolni_prevzeti()                                  # majitel v Doupěti řekl „pokračuj“
    assert k.majitel_prevzal() is None
    assert k.klavesa("Tab") is True


def test_majitel_prevzal_od():
    k, s, h = _karta()
    h.t += 1.0
    s.majitel("keydown")
    t = h.t
    h.t += 5
    assert k.majitel_prevzal() == pytest.approx(t)
    assert k.majitel_prevzal(od=t + 1) is None
    assert k.majitel_prevzal(od=t - 1) == pytest.approx(t)


def test_dokument_bez_okna_vlastni_vstup_neprevezme():
    """Po přechodu na novou stránku dokument okno vlastního vstupu nezná ('nevi') – rozhodne čas Tvorových vstupů."""
    k, s, h = _karta()
    assert k.klik(100, 100) is True
    h.t += 0.3
    s.majitel("keydown", z="nevi")                       # dozvuk Tvorova kliku v novém dokumentu
    h.t += 0.1
    assert k.majitel_prevzal() is None and k.klik(50, 50) is True
    h.t += 10
    s.majitel("keydown", z="nevi")                       # dlouho po Tvorově vstupu → majitel
    assert k.majitel_prevzal() is not None
    with pytest.raises(cdp.MajitelPrevzal):
        k.klik(50, 50)


# ---------------------------------------------------------------- skutečná stránka (headless Chromium)
STRANKA = ("<!doctype html><html><body style='margin:0'>"
           "<button id=b style='position:absolute;left:50px;top:50px;width:100px;height:40px'>Tlačítko</button>"
           "<input id=i style='position:absolute;left:50px;top:200px;width:200px'>"
           "<a id=a href='/dalsi' style='position:absolute;left:50px;top:300px'>dál</a></body></html>")


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(STRANKA.encode())

    def log_message(self, *a):
        pass


class SpojeniPW:
    """Karta nad CDP relací Playwrightu (stejné Input.dispatch*, jaké Karta posílá do Chromu)."""

    def __init__(self, cdps):
        self.c = cdps

    def call(self, method, params=None, timeout=30.0, session=None):
        try:
            return self.c.send(method, params or {})
        except Exception as e:      # noqa: BLE001
            raise cdp.CDPError(str(e))


@pytest.fixture(scope="module")
def chromium():
    sp = pytest.importorskip("playwright.sync_api")
    srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sp.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:      # noqa: BLE001
            pytest.skip("Chromium nejde spustit: %s" % e)
        yield b, "http://127.0.0.1:%d/" % srv.server_port
        b.close()
    srv.shutdown()


def _karta_pw(b, url):
    page = b.new_page(viewport={"width": 800, "height": 600})
    page.goto(url)
    k = cdp.Karta(None, "T", None, None, spojeni=SpojeniPW(page.context.new_cdp_session(page)),
                  sleep=lambda _t: None)
    return page, k


def _tvor_globaly(page):
    return page.evaluate("JSON.stringify(Object.keys(window).filter(k => k.startsWith('__tvor'))"
                         ".map(k => [k, window[k] && typeof window[k] === 'object' ? window[k] : String(window[k])]))"
                         " + '|' + JSON.stringify(Object.assign({}, sessionStorage))")


def test_stranka_majitel_klik_a_klavesy_jen_cas_a_druh(chromium):
    b, url = chromium
    page, k = _karta_pw(b, url)
    assert page.evaluate("window.__tvorHlidac") == 1                       # vloženo do aktuálního dokumentu
    assert page.evaluate("window.__tvorMajitel || null") is None
    page.mouse.click(100, 220)                                             # majitel klikne do pole…
    page.keyboard.type("tajneheslo")                                        # …a píše
    z = page.evaluate("window.__tvorMajitel")
    assert set(z) == {"t", "druh", "z"} and z["druh"] in ("keydown", "input") and z["z"] == "nevi"
    vse = _tvor_globaly(page)
    for kus in ("tajne", "heslo", "KeyT", '"key"', '"code"'):
        assert kus not in vse, vse                                         # žádné klávesy ani text
    assert k.majitel_prevzal() is not None
    with pytest.raises(cdp.MajitelPrevzal):
        k.klik(100, 70)
    assert page.evaluate("document.activeElement.id") == "i"               # Tvor nekliknul na tlačítko
    page.close()


def test_stranka_vlastni_klik_se_nezaznamena_majitel_ano(chromium):
    b, url = chromium
    page, k = _karta_pw(b, url)
    k.LEASE_S = 0.6
    page.evaluate("window.kliky = 0; window.log = []; document.getElementById('b').onclick = e => { window.kliky++; log.push(e.detail + ':' + e.pointerType + ':' + performance.now()) }; 1")
    k.pis("ok")
    assert k.klik(100, 70) is True                                         # Tvorův klik přes Kartu (CDP Input)
    assert page.evaluate("window.kliky") == 1, page.evaluate("log")
    assert page.evaluate("window.__tvorMajitel || null") is None and k.majitel_prevzal() is None
    page.mouse.click(600, 500)                                             # majitel v okně vlastního kliku, daleko
    z = page.evaluate("window.__tvorMajitel")
    assert z and z["druh"] in ("pointerdown", "mousedown") and z["z"] == "daleko"
    with pytest.raises(cdp.MajitelPrevzal) as e:
        k.klik(100, 70)
    assert "Majitel sáhl do okna" in str(e.value) and page.evaluate("window.kliky") == 1
    k.uvolni_prevzeti()
    assert k.klik(100, 70) is True and page.evaluate("window.kliky") == 2
    page.wait_for_timeout(700)                                             # okno vlastního vstupu vypršelo
    page.mouse.click(100, 70)                                              # majitel klikne přesně tam, kde Tvor
    assert page.evaluate("window.__tvorMajitel")["z"] == "mimo"
    assert k.majitel_prevzal() is not None
    page.close()


def test_stranka_zaznam_prezije_prechod_a_novy_dokument_ma_hlidac(chromium):
    b, url = chromium
    page, k = _karta_pw(b, url)
    page.mouse.click(60, 305)                                              # majitel klikne na odkaz → nová stránka
    page.wait_for_url("**/dalsi")
    page.wait_for_load_state()
    assert page.evaluate("window.__tvorHlidac") == 1                       # Page.addScriptToEvaluateOnNewDocument
    z = page.evaluate("window.__tvorMajitel || null")
    assert z and z["druh"] in ("pointerdown", "mousedown")
    assert k.majitel_prevzal() is not None
    page.evaluate("document.getElementById('b').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))")
    assert page.evaluate("window.__tvorMajitel.t") == z["t"]               # netrusted událost stránky se nepočítá
    page.close()
