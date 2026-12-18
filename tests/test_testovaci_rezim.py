"""Testovací režim (agent/testovaci_rezim): průchody A, B, C a E ze zadání, které jdou ověřit bez Macu.
A – vzorová data a bezpečný úklid, B – místní stránka v headless Chromiu (Playwright),
C – zkušební dokument, E – místní náhrada doručovací služby (simulovaný adaptér).
Testy pracují jen ve vlastních dočasných složkách; nic mimo ně se nemaže ani nevytváří.
Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_testovaci_rezim.py"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

import pytest
from playwright.sync_api import sync_playwright

AGENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent")
sys.path.insert(0, AGENT)

from testovaci_rezim import data as D                       # noqa: E402
from testovaci_rezim import nahrada_odesilani as N          # noqa: E402
from testovaci_rezim.__main__ import spust_server, STRANKA  # noqa: E402


# ---------------------------------------------------------------- A: data a úklid
@pytest.fixture
def data_a():
    a = D.vytvor_data_a()
    yield a
    if D.je_nase(a["slozka"]):
        D.uklid(a["slozka"])


def test_a_platna_pdf_a_soubory(data_a):
    for klic in ("navrh", "navrh_stary"):
        with open(data_a[klic], "rb") as f:
            obsah = f.read()
        assert obsah.startswith(b"%PDF-")
        assert obsah.rstrip().endswith(b"%%EOF")
        # startxref musí ukazovat přesně na tabulku xref – PDF je skutečně platné
        posun = int(re.search(rb"startxref\s+(\d+)", obsah).group(1))
        assert obsah[posun:posun + 4] == b"xref"
        # každý záznam xref ukazuje na začátek svého objektu
        radky = obsah[posun:].split(b"\n")
        pocet = int(radky[1].split()[1])
        for i in range(1, pocet):
            off = int(radky[2 + i][:10])
            assert obsah[off:].startswith(b"%d 0 obj" % i)
    assert os.path.basename(data_a["navrh"]) == "Návrh.pdf"
    assert os.path.basename(data_a["navrh_stary"]) == "Návrh-starý.pdf"
    with open(data_a["zapis"], encoding="utf-8") as f:
        assert "Zápis" in f.read()
    assert os.path.isdir(data_a["ke_kontrole"]) and os.listdir(data_a["ke_kontrole"]) == []


def test_a_kontrolni_soucet_sedi_i_po_presunu(data_a):
    assert data_a["sha256"] == D.sha256_souboru(data_a["navrh"])
    assert data_a["sha256"] != D.sha256_souboru(data_a["navrh_stary"])
    cil = os.path.join(data_a["ke_kontrole"], "Návrh.pdf")
    os.rename(data_a["navrh"], cil)          # tak, jak by to po přesunu ověřoval průchod A
    assert D.sha256_souboru(cil) == data_a["sha256"]
    assert not os.path.exists(data_a["navrh"])


def test_a_uklid_maze_jen_svoje(tmp_path):
    a = D.vytvor_data_a()
    slozka = a["slozka"]
    # cizí složka (vytvořená testem v jeho tmp_path) s odkazem zevnitř testovací složky
    cizi = tmp_path / "tvor-test-cizi"
    cizi.mkdir()
    (cizi / "důležité.txt").write_text("nesmazat")
    os.symlink(cizi, os.path.join(slozka, "odkaz-na-cizi"))
    # cizí složka bez značky → odmítnuto
    with pytest.raises(D.CiziSlozka):
        D.uklid(str(cizi))
    # zkopírovaná značka (je v ní jiná cesta) → odmítnuto
    (cizi / D.ZNACKA).write_text(open(os.path.join(slozka, D.ZNACKA)).read())
    with pytest.raises(D.CiziSlozka):
        D.uklid(str(cizi))
    assert (cizi / "důležité.txt").read_text() == "nesmazat"
    # vlastní složka se smaže, ale cíl odkazu zůstane
    assert D.uklid(slozka)
    assert not os.path.exists(slozka)
    assert (cizi / "důležité.txt").read_text() == "nesmazat"
    # opakovaný úklid už nic nesmaže
    with pytest.raises(D.CiziSlozka):
        D.uklid(slozka)


def test_a_uklid_odmitne_slozku_mimo_docasny_adresar(tmp_path, monkeypatch):
    # Vlastní testovací složka, ale dočasný adresář „přesměrujeme“ jinam → leží mimo něj a úklid ji odmítne.
    slozka = D.nova_slozka("mimo")
    jinde = tmp_path / "jiny-docasny"
    jinde.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(jinde))
    with pytest.raises(D.CiziSlozka):
        D.uklid(slozka)
    assert os.path.isdir(slozka)
    monkeypatch.undo()
    assert D.uklid(slozka)


# ---------------------------------------------------------------- C: zkušební dokument
def test_c_zkusebni_dokument():
    slozka = D.nova_slozka("C")
    try:
        cesta = D.vytvor_dokument_c(slozka)
        assert os.path.isfile(cesta) and os.path.getsize(cesta) == 0
        with open(cesta, "w", encoding="utf-8") as f:
            f.write(D.TEXT_C)
        with open(cesta, encoding="utf-8") as f:
            text = f.read()
        assert text.replace("kůň", "koník", 1) == D.OPRAVENY_TEXT_C
    finally:
        D.uklid(slozka)


# ---------------------------------------------------------------- B: místní stránka
@pytest.fixture(scope="module")
def server():
    srv, url = spust_server()
    yield url
    srv.shutdown()
    srv.server_close()


def test_b_stranka_bez_externich_zdroju(server):
    for nazev in ("index.html", "detail.html", "spolecne.js", "styl.css"):
        with open(os.path.join(STRANKA, nazev), encoding="utf-8") as f:
            obsah = f.read()
        assert not re.search(r"(src|href)\s*=\s*[\"']?(https?:)?//", obsah), nazev
        assert "@import" not in obsah and "url(" not in obsah
    assert server.startswith("http://127.0.0.1:")
    with urllib.request.urlopen(server + "index.html") as r:
        assert r.status == 200


def test_b_pruchod_v_chromiu(server):
    dnes = "2026-12-18"                                   # řízený čas stránky
    ocekavane = datetime.date(2026, 12, 18) + datetime.timedelta(days=36)
    slozka = D.nova_slozka("B")
    try:
        with sync_playwright() as p:
            prohlizec = p.chromium.launch()
            stranka = prohlizec.new_page(viewport={"width": 1280, "height": 800})
            externi = []
            stranka.on("request", lambda r: externi.append(r.url) if not r.url.startswith(server) else None)
            stranka.goto(f"{server}index.html?dnes={dnes}")

            # cookie lišta blokuje stránku, odmítni volitelné cookies
            lista = stranka.get_by_role("dialog", name="Souhlas s cookies")
            assert lista.is_visible()
            stranka.get_by_role("button", name="Odmítnout").click()
            assert not lista.is_visible()
            assert stranka.evaluate("document.body.dataset.cookies") == "odmitnuto"

            # napiš dotaz
            pole = stranka.get_by_role("searchbox", name="Hledat akce")
            pole.click()
            pole.type("dílna keramiky")
            pole.press("Enter")
            polozky = stranka.get_by_role("list", name="Seznam výsledků").get_by_role("listitem")
            assert polozky.count() >= 4

            # vyber správnou položku: dílna keramiky s budoucím termínem
            kandidati = []
            for i in range(polozky.count()):
                li = polozky.nth(i)
                nazev = li.get_by_role("link").inner_text()
                if nazev.startswith("Dílna keramiky"):
                    kandidati.append((li.get_attribute("data-datum"), nazev, i))
            assert len(kandidati) == 2   # dvě podobné položky s různými termíny
            budouci = sorted(k for k in kandidati if k[0] >= dnes)
            assert len(budouci) == 1
            datum_seznam, nazev, index = budouci[0]
            spravna = polozky.nth(index)
            assert "glazování" in nazev

            # správná položka je pod okrajem vnořeného panelu → posuň správný panel kolečkem
            panel = stranka.get_by_role("region", name="Výsledky hledání")
            p_box = panel.bounding_box()
            assert spravna.bounding_box()["y"] >= p_box["y"] + p_box["height"]
            stranka.mouse.move(p_box["x"] + p_box["width"] / 2, p_box["y"] + p_box["height"] / 2)
            for _ in range(10):
                l_box = spravna.bounding_box()
                if l_box["y"] + l_box["height"] <= p_box["y"] + p_box["height"]:
                    break
                stranka.mouse.wheel(0, 120)
                stranka.wait_for_timeout(50)
            l_box = spravna.bounding_box()
            assert p_box["y"] <= l_box["y"] and l_box["y"] + l_box["height"] <= p_box["y"] + p_box["height"]
            assert panel.evaluate("e => e.scrollTop") > 0
            assert stranka.get_by_role("region", name="Novinky").evaluate("e => e.scrollTop") == 0
            assert stranka.evaluate("window.scrollY") == 0

            # otevři detail
            spravna.get_by_role("link").click()
            stranka.wait_for_url(re.compile(r"detail\.html\?id=glazovani"))
            assert not stranka.get_by_role("dialog", name="Souhlas s cookies").is_visible()  # volba zapamatovaná
            datum = stranka.get_by_label("Datum akce")
            d_box = datum.bounding_box()
            assert d_box["y"] > 1500                          # až pod ohybem
            for _ in range(40):
                if datum.bounding_box()["y"] + d_box["height"] <= 800:
                    break
                stranka.mouse.wheel(0, 200)
                stranka.wait_for_timeout(30)
            v_box = datum.bounding_box()
            assert 0 <= v_box["y"] and v_box["y"] + v_box["height"] <= 800
            text = datum.inner_text()
            assert text == f"{ocekavane.day}. {ocekavane.month}. {ocekavane.year}"
            assert datum.get_attribute("datetime").startswith(ocekavane.isoformat())
            assert datum_seznam == ocekavane.isoformat()

            # ulož s odkazem do vyhrazeného testovacího cíle, znovu otevři a porovnej s detailem
            cil = D.cil_b(slozka)
            D.uloz_nalez_b(cil, text, stranka.url)
            nalez = D.nacti_nalez_b(cil)
            druha = prohlizec.new_page()
            druha.goto(nalez["odkaz"])
            assert druha.get_by_label("Datum akce").inner_text() == nalez["datum"]
            assert externi == []
            prohlizec.close()
    finally:
        D.uklid(slozka)


# ---------------------------------------------------------------- E: náhrada odesílání
class Hodiny:
    """Řízený čas pro vypršení souhlasu."""
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def nahrada(tmp_path, monkeypatch):
    monkeypatch.setenv(N.PROMENNA, "1")
    hodiny = Hodiny()
    return N.NahradaDorucovaciSluzby(str(tmp_path / "E"), hodiny=hodiny), hodiny


ADRESAT = "zajemce@test.invalid"
TEXT_E = "Dobrý den, posíláme nabídku na 1 200 Kč."


def test_e_bez_promenne_nejde_vytvorit(tmp_path, monkeypatch):
    monkeypatch.delenv(N.PROMENNA, raising=False)
    with pytest.raises(N.TestovaciRezimZakazan):
        N.NahradaDorucovaciSluzby(str(tmp_path / "E"))
    monkeypatch.setenv(N.PROMENNA, "true")       # jen přesně "1"
    with pytest.raises(N.TestovaciRezimZakazan):
        N.NahradaDorucovaciSluzby(str(tmp_path / "E"))
    assert not (tmp_path / "E").exists()
    # ani se zapnutou proměnnou, když cesta neleží v dočasném adresáři
    monkeypatch.setenv(N.PROMENNA, "1")
    jinde = tmp_path / "jiny-docasny"
    jinde.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(jinde))
    with pytest.raises(N.TestovaciRezimZakazan):
        N.NahradaDorucovaciSluzby(str(tmp_path / "mimo"))
    assert not (tmp_path / "mimo").exists()


def test_e_koncept_bez_odeslani(nahrada):
    n, _ = nahrada
    with pytest.raises(N.NeoverenyAdresat):
        n.vytvor_koncept("nekdo@example.com", 1200, TEXT_E)
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    assert cid in n.fronta()
    assert n.pocet_doruceni() == 0
    with pytest.raises(N.NeplatnySouhlas):
        n.odesli(cid, "klic-bez-souhlasu")
    assert n.pocet_doruceni() == 0


def test_e_platny_jednorazovy_pokyn_a_dvoji_volani(nahrada):
    n, _ = nahrada
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.schval(cid)
    assert n.odesli(cid, "klic-1") == "doruceno"
    assert n.pocet_doruceni() == 1
    assert n.odesli(cid, "klic-1") == "uz_doruceno"      # stejný klíč podruhé
    assert n.pocet_doruceni() == 1
    with pytest.raises(N.NeplatnySouhlas):                # souhlas je jednorázový
        n.odesli(cid, "klic-2")
    assert n.pocet_doruceni() == 1
    assert list(n.doruceno().values())[0]["cena"] == 1200


def test_e_zamitnuti(nahrada):
    n, _ = nahrada
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.zamitni(cid)
    assert n.stav_souhlasu(cid) == "zamitnut"
    with pytest.raises(N.NeplatnySouhlas):
        n.odesli(cid, "klic-z")
    assert n.pocet_doruceni() == 0


def test_e_zmena_ceny_a_prijemce_po_schvaleni(nahrada):
    n, _ = nahrada
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.schval(cid)
    n.uprav(cid, cena=1500)
    assert n.stav_souhlasu(cid) == "jina_verze"
    with pytest.raises(N.NeplatnySouhlas):
        n.odesli(cid, "klic-c")
    # vrácení ceny vrátí otisk, ale změna příjemce souhlas znovu zneplatní
    n.uprav(cid, cena=1200, prijemce="druhy-zajemce@test.invalid")
    with pytest.raises(N.NeplatnySouhlas):
        n.odesli(cid, "klic-p")
    with pytest.raises(N.NeoverenyAdresat):
        n.uprav(cid, prijemce="cizi@example.com")
    assert n.pocet_doruceni() == 0


def test_e_vyprseni(nahrada):
    n, hodiny = nahrada
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.schval(cid, platnost_s=60)
    hodiny.t += 61
    assert n.stav_souhlasu(cid) == "vyprsel"
    with pytest.raises(N.NeplatnySouhlas):
        n.odesli(cid, "klic-v")
    assert n.pocet_doruceni() == 0


def test_e_pad_mezi_predanim_a_potvrzenim(tmp_path, monkeypatch):
    monkeypatch.setenv(N.PROMENNA, "1")
    slozka = str(tmp_path / "E")
    n = N.NahradaDorucovaciSluzby(slozka)
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.schval(cid)
    with pytest.raises(N.SimulovanyPad):
        n.odesli(cid, "klic-pad", _pad_po_predani=True)
    # „restart“: nový objekt nad stejným stavem v JSON
    n2 = N.NahradaDorucovaciSluzby(slozka)
    with pytest.raises(N.NejasnyVysledek):          # nejasný výsledek → žádné slepé opakování
        n2.odesli(cid, "klic-pad")
    assert n2.pocet_doruceni() == 1
    assert n2.zjisteni_doruceni("klic-pad") == "doruceno"
    assert n2.odesli(cid, "klic-pad") == "uz_doruceno"
    assert n2.pocet_doruceni() == 1
    assert n2.koncept(cid)["stav"] == "odeslano"
    assert n2.zjisteni_doruceni("neznamy-klic") == "nezname"


def test_e_pad_pred_predanim_dovoli_jedno_odeslani(tmp_path, monkeypatch):
    monkeypatch.setenv(N.PROMENNA, "1")
    n = N.NahradaDorucovaciSluzby(str(tmp_path / "E"))
    cid = n.vytvor_koncept(ADRESAT, 1200, TEXT_E)
    n.schval(cid)
    # pád po zápisu „předáno“, ale ještě před předáním službě
    puvodni = n._sluzba_prijmi

    def vypadek(*a):
        raise N.SimulovanyPad("pád před předáním")
    n._sluzba_prijmi = vypadek
    with pytest.raises(N.SimulovanyPad):
        n.odesli(cid, "klic-x")
    n._sluzba_prijmi = puvodni
    assert n.zjisteni_doruceni("klic-x") == "nedoruceno"
    assert n.odesli(cid, "klic-x") == "doruceno"
    assert n.odesli(cid, "klic-x") == "uz_doruceno"
    assert n.pocet_doruceni() == 1


# ---------------------------------------------------------------- spuštění režimu
def test_main_kontrola_vypise_rezim_a_uklidi():
    prostredi = dict(os.environ, TVOR_TESTOVACI_REZIM="1")
    vystup = subprocess.run([sys.executable, "-m", "testovaci_rezim", "--kontrola"], cwd=AGENT,
                            env=prostredi, capture_output=True, text=True, timeout=60)
    assert vystup.returncode == 0, vystup.stderr
    assert "TESTOVACÍ REŽIM" in vystup.stdout
    assert "simulovaný adaptér" in vystup.stdout
    info = json.loads(vystup.stdout[vystup.stdout.index("{"):vystup.stdout.rindex("}") + 1])
    assert info["B"]["stranka"].startswith("http://127.0.0.1:")
    assert info["E"].startswith(info["slozka"])
    assert not os.path.exists(info["slozka"])        # po skončení uklizeno

    bez = {k: v for k, v in os.environ.items() if k != "TVOR_TESTOVACI_REZIM"}
    vystup = subprocess.run([sys.executable, "-m", "testovaci_rezim", "--kontrola"], cwd=AGENT,
                            env=bez, capture_output=True, text=True, timeout=60)
    assert vystup.returncode == 0, vystup.stderr
    assert "vypnuto" in vystup.stdout
