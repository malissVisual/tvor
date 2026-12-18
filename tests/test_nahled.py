# -*- coding: utf-8 -*-
"""Živý náhled v Doupěti (zadání, odd. 4, 10 a 11) a přepínač „Omezit pohyb“.

Headless Chromium (Playwright) + skutečný kód Spider (agent.py) + falešný overlay v paměti:
  • snímek pracovní stránky přijde do Doupěte (povel "prace" s polem nahled) s URL, názvem okna, časem pořízení
    a bodem posledního kontaktu ve správné poloze obrázku;
  • pole typu password je na snímku zamaskované (ověřeno na pixelech; kontrola: bez masky je text vidět),
    s fokusem v poli hesla se nesnímá vůbec;
  • zastaralý náhled (okno není vidět a snímek nejde pořídit) → kontaktní brána vstup nevydá;
  • přepínač omezit_pohyb ze settings.json → povel {"cmd":"omezit_pohyb","on":…} overlayi;
  • Doupě (den_ui.DEN_HTML): přepínač v Pokročilých, náhled „Živě“ / „Pozastaveno“, JS projde node --check.
Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_nahled.py
"""
import atexit
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

AGENT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
sys.path.insert(0, AGENT)

_NASTAVENI = tempfile.mkdtemp(prefix="tvor-test-nahled-")
atexit.register(shutil.rmtree, _NASTAVENI, True)
os.environ.update({
    "SPIDER_HEADLESS": "1", "SPIDER_NO_OVERLAY": "1", "SPIDER_NO_LOG": "1", "SPIDER_PROFILE": "0",
    "SPIDER_SETTINGS": os.path.join(_NASTAVENI, "settings.json"), "SPIDER_CRAWL_DELAY": "0",
    "SPIDER_SPEED": "5", "SPIDER_NO_ARRANGE": "1",
})

from playwright.sync_api import sync_playwright        # noqa: E402

import agent as A                                      # noqa: E402
A.HEADLESS, A.CRAWL_DELAY = True, 0.0                  # agent.py mohl importovat už dřívější testový soubor
import computer_agent as CA                            # noqa: E402
import den_ui                                          # noqa: E402
import kontakt                                         # noqa: E402

try:
    from PIL import Image
except ImportError:                                    # pragma: no cover
    Image = None

BASE = "http://tvor.test/"
STRANKA = """<!doctype html><html><head><meta charset="utf-8"><title>Přihlášení – test</title>
<style>body{margin:0;background:#fff;font-family:sans-serif}
#modry{position:fixed;left:%(bx)dpx;top:%(by)dpx;width:40px;height:40px;background:rgb(0,0,255)}
#heslo{position:fixed;left:300px;top:300px;width:700px;height:120px;font-size:90px;color:rgb(255,0,0);
 background:#fff;border:0;outline:0;letter-spacing:8px}
#odkaz{position:fixed;left:40px;top:600px;font-size:30px}</style></head>
<body><div id="modry"></div><input id="jmeno" type="text" value="majitel" style="position:fixed;left:40px;top:40px">
<input id="heslo" type="password" value="TAJNEHESLO">
<a id="odkaz" href="%(base)sdal" data-spider-target="1">Dál</a></body></html>"""
BX, BY = 120, 200                                      # modrý čtverec: sem „ťukne“ kontakt


class OV:
    """Falešný overlay v paměti (jako tests/fake_overlay.py): zaznamená povely; click() rovnou „ťukne“."""
    on = True
    quit_requested = False
    overlay_pid = None
    screen = (1280, 800)
    task_active = False

    def __init__(self):
        self.poslano = []
        self.kliky = []

    def send(self, cmd, ack=False, **kw):
        self.poslano.append((cmd, {k: v for k, v in kw.items() if v is not None}))
        return True

    def click(self, x, y, on_tap=None, track=None, **kw):
        self.kliky.append((x, y))
        return on_tap() if on_tap is not None else True

    def nahledy(self):
        return [kw["nahled"] for c, kw in self.poslano if c == "prace" and "nahled" in kw]

    def __getattr__(self, name):                       # say/mood/drag… – nic nedělají
        return lambda *a, **k: None


@pytest.fixture(scope="module")
def prostredi():
    pw = sync_playwright().start()
    host = A.BrowserHost(lambda: A.launch(pw, {"home": "<p>Tvor</p>"}))
    ov = OV()
    sp = A.Spider(host=host, overlay=ov)
    page = host.ensure()
    html = STRANKA % {"bx": BX, "by": BY, "base": BASE}
    page.route(BASE + "**", lambda r: r.fulfill(body=html if r.request.url.rstrip("/") == BASE.rstrip("/")
                                                 or r.request.url.endswith("/login") else "<p>dál</p>",
                                                 content_type="text/html; charset=utf-8"))
    sp.page = page
    yield pw, host, sp, ov, page
    try:
        host.close()
    finally:
        pw.stop()


@pytest.fixture()
def sp(prostredi, monkeypatch):
    pw, host, sp, ov, page = prostredi
    CA.clear_stop()
    page.goto(BASE + "login")
    page.evaluate("() => { document.activeElement && document.activeElement.blur(); }")
    monkeypatch.setenv("SPIDER_NAHLED", "1")         # majitel zapnul živý náhled (jinak jen při zakrytém okně)
    sp.busy = True
    sp._kontakt_bod = None
    sp._nahled.update(t=None, chk=0.0, aktivni=False, pozastaveno=False, duvod="", posl=None)
    ov.poslano.clear()
    ov.kliky.clear()
    yield sp
    sp.busy = False


def _obrazek(n):
    assert n["img"].startswith("data:image/jpeg;base64,")
    return Image.open(io.BytesIO(base64.b64decode(n["img"].split(",", 1)[1]))).convert("RGB")


def _cervene(img, box):
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    px = img.load()
    return sum(1 for x in range(max(0, x0), min(img.width, x1)) for y in range(max(0, y0), min(img.height, y1))
               if px[x, y][0] > 170 and px[x, y][1] < 110 and px[x, y][2] < 110)


def test_snimek_prijde_s_url_casem_a_kontaktem(sp):
    ov = sp.overlay
    sp._mouse_click(BX + 20, BY + 20)                  # skutečný klik (CDP) doprostřed modrého čtverce
    ov.poslano.clear()
    t0 = time.time() * 1000
    assert sp.nahled_tik(force=True) is True
    n = ov.nahledy()[-1]
    assert n["url"] == BASE + "login" and n["titul"] == "Přihlášení – test"
    assert t0 - 50 <= n["t"] <= time.time() * 1000 + 50 and n["pozastaveno"] is False
    assert 0 < n["w"] <= A.NAHLED_SIRKA and n["h"] > 0
    cmd, kw = [p for p in ov.poslano if p[0] == "prace"][-1]
    assert {"ted", "dal", "kroky"} <= set(kw)           # stav „Teď dělám“ jede s náhledem (nic se nesmaže)
    if Image is None:
        pytest.skip("chybí Pillow – pixely snímku nejde ověřit")
    img = _obrazek(n)
    assert img.size == (n["w"], n["h"])
    bx, by = n["bod"]
    k = n["w"] / float(sp.page.evaluate("innerWidth"))
    assert abs(bx - (BX + 20) * k) < 1 and abs(by - (BY + 20) * k) < 1
    r, g, b = img.getpixel((int(bx), int(by)))          # bod kontaktu v obrázku je opravdu na modrém čtverci
    assert b > 170 and r < 90 and g < 90, (r, g, b)
    assert sp.page.evaluate("() => !document.getElementById('__tvor_nahled_maska')")   # maska je zase pryč


def test_heslo_na_snimku_zamaskovane(sp):
    if Image is None:
        pytest.skip("chybí Pillow")
    ov = sp.overlay
    page = sp.page
    k = A.NAHLED_SIRKA / float(page.evaluate("innerWidth"))
    box = (300 * k, 300 * k, 1000 * k, 420 * k)
    bez_masky = Image.open(io.BytesIO(page.screenshot(type="png"))).convert("RGB")       # kontrola testu
    assert _cervene(bez_masky, (300, 300, 1000, 420)) > 200      # bez masky jsou tečky hesla vidět (červené)
    assert sp.nahled_tik(force=True) is True
    img = _obrazek(ov.nahledy()[-1])
    assert _cervene(img, box) == 0                     # na snímku pro Doupě z pole hesla nic není vidět
    assert page.evaluate("() => !document.getElementById('__tvor_nahled_maska')")
    # fokus v poli hesla → vůbec nesnímat, Doupě ukáže „Pozastaveno“
    page.focus("#heslo")
    ov.poslano.clear()
    sp._nahled["chk"] = 0.0
    assert sp.nahled_tik(force=True) is False
    n = ov.nahledy()[-1]
    assert n["pozastaveno"] is True and "img" not in n and "hesla" in n["duvod"]


def test_zastaraly_nahled_vstup_nevyda(sp):
    ov = sp.overlay
    page = sp.page
    assert sp.nahled_tik(force=True) is True
    sp._nahled["t"] = time.monotonic() - 5.0          # snímek je starší než 2 s …
    page.focus("#heslo")                               # … a nový nejde pořídit (fokus v poli hesla)
    vydano = []
    k = kontakt.Kontakt("click")
    assert sp._brana_web(k, lambda: vydano.append(1) or True, over=sp._nahled_over(None)) is None
    assert vydano == []
    assert ov.nahledy()[-1]["pozastaveno"] is True
    # skutečný klik na odkaz (Overlay.click → _na_dotyk → brána): nevydá se, stránka zůstane
    sp.events.clear()
    assert sp._click_target(BASE + "dal") is False
    assert not [e for e in sp.events if e[1] == "real_click"] and page.url == BASE + "login"
    # okno je zase vidět (náhled neběží) → brána vstup pustí
    page.evaluate("() => document.activeElement.blur()")
    assert sp._nahled_blok() is None                   # nový snímek jde pořídit → už není zastaralý
    k = kontakt.Kontakt("click")
    assert sp._brana_web(k, lambda: vydano.append(1) or True, over=sp._nahled_over(None)) is True
    assert vydano == [1]


def test_bez_zakryti_nahled_nebezi_a_vstup_projde(sp, monkeypatch):
    monkeypatch.delenv("SPIDER_NAHLED")
    sp._zakryto = 0.0
    assert sp.nahled_tik(force=True) is False and sp.overlay.nahledy() == []
    sp._nahled["t"] = None
    assert sp._nahled_blok() is None                   # okno je vidět → žádný náhled, nic se neblokuje
    sp._zakryto = 0.6                                  # okno zakryté jiným oknem → náhled se zapne sám
    assert sp.nahled_tik(force=True) is True
    sp._zakryto = 0.0
    sp._nahled["chk"] = 0.0
    sp.nahled_tik(force=True)                          # zase vidět → náhled z Doupěte zmizí
    assert sp.overlay.nahledy()[-1] == {"konec": True}
    sp._zakryto = 0.0


def test_omezit_pohyb_povel(monkeypatch):
    path = A.POLICY.path
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    ov = OV()
    monkeypatch.setitem(A._OMEZIT, "ov", None)
    monkeypatch.setitem(A._OMEZIT, "on", None)
    try:
        raw["omezit_pohyb"] = True
        with open(path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        A.reload_policy(force=True)                                  # (overlay ještě není přihlášený → nic)
        assert A.posli_omezit_pohyb(ov, force=True) is True          # start
        assert ov.poslano[-1] == ("omezit_pohyb", {"on": True})
        n = len(ov.poslano)
        A.posli_omezit_pohyb()                                       # beze změny → nic dalšího
        assert len(ov.poslano) == n
        raw["omezit_pohyb"] = False
        with open(path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        A.reload_policy(force=True)                                  # po načtení nastavení
        assert ov.poslano[-1] == ("omezit_pohyb", {"on": False})
    finally:
        raw.pop("omezit_pohyb", None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        A.reload_policy(force=True)


def test_doupe_prepinac_a_nahled(prostredi):
    pw, host, sp, ov, page = prostredi
    h = den_ui.DEN_HTML
    assert not den_ui.check_html(h)
    pokr = h.split('<details class="pokr">')[1].split("</details>")[0]
    assert 'data-pol="omezit_pohyb"' in pokr and "Omezit pohyb" in pokr
    node = shutil.which("node")
    if node:
        js = "\n".join(re.findall(r'<script nonce="doupe">(.*?)</script>', h, re.S))
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js)
        r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        assert r.returncode == 0, r.stderr
    # stránka Doupěte v Chromiu: náhled „Živě“, po 2 s „Pozastaveno“, konec práce → zmizí
    d = page.context.new_page()
    try:
        d.set_content(h)
        d.wait_for_function("() => window.den && window.den.handle")
        jpeg = base64.b64encode(page.screenshot(type="jpeg", quality=40)).decode()
        stav = """() => { const f = document.getElementById('nahled');
            return {skryto: f.hidden, stav: f.getAttribute('data-stav'), url: document.getElementById('nhUrl').textContent,
                    pauza: !document.getElementById('nhPauza').hidden, bod: !document.getElementById('nhBod').hidden,
                    ted: document.getElementById('liveT').textContent, src: !!document.getElementById('nhImg').getAttribute('src')}; }"""
        d.evaluate("m => window.den.handle(m)", {"cmd": "prace", "ted": "Hledám přihlášení", "kroky": [], "dal": "",
                                                 "nahled": {"img": "data:image/jpeg;base64," + jpeg, "w": 480, "h": 295,
                                                            "t": int(time.time() * 1000), "titul": "Přihlášení",
                                                            "url": BASE + "login", "bod": [50, 80],
                                                            "pozastaveno": False}})
        s = d.evaluate(stav)
        assert s == {"skryto": False, "stav": "zive", "url": BASE + "login", "pauza": False, "bod": True,
                     "ted": "Hledám přihlášení", "src": True}
        d.evaluate("m => window.den.handle(m)", {"cmd": "prace", "ted": "Dál", "kroky": ["krok"], "dal": ""})
        assert d.evaluate(stav)["skryto"] is False                    # „Teď dělám“ bez náhledu ho nesmaže
        d.wait_for_function("() => document.getElementById('nahled').getAttribute('data-stav') === 'pozastaveno'",
                            timeout=5000)                             # nic nového 2 s → Pozastaveno
        assert "Pozastaveno" in d.evaluate("() => document.getElementById('nhPauza').textContent")
        d.evaluate("m => window.den.handle(m)", {"cmd": "prace", "ted": "", "kroky": [], "dal": "",
                                                 "nahled": {"pozastaveno": True, "duvod": "kurzor je v poli hesla"}})
        assert "hesla" in d.evaluate("() => document.getElementById('nhPauza').textContent")
        d.evaluate("m => window.den.handle(m)", {"cmd": "prace", "ted": "", "kroky": [], "dal": "",
                                                 "nahled": {"konec": True}})
        assert d.evaluate(stav)["skryto"] is True
        d.evaluate("m => window.den.handle(m)", {"cmd": "prace", "nahled": {"img": "javascript:alert(1)", "t": 1}})
        assert d.evaluate(stav)["src"] is False                       # jen data:image/… – nic jiného
    finally:
        d.close()


def test_omezit_pohyb_i_kdyz_policy_klic_nezna(monkeypatch, tmp_path):
    """permissions.Policy.sanitize neznámé klíče zahazuje → agent si přepínač přečte rovnou ze souboru."""
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"version": 3, "web": True, "omezit_pohyb": "ano"}), encoding="utf-8")
    data = {k: v for k, v in A.POLICY.data.items() if k != "omezit_pohyb"}
    monkeypatch.setitem(A.POLICY.__dict__, "data", data)
    monkeypatch.setitem(A.POLICY.__dict__, "path", str(f))
    assert A.nastaveni_navic("omezit_pohyb") is True
    f.write_text("{rozbité", encoding="utf-8")
    assert A.nastaveni_navic("omezit_pohyb") is False
