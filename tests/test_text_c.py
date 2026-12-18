"""Průchod C (oddíl 12) a oddíl 7 „Psát a opravovat“, „Označit úsek“, „Pracovat s dlouhým textem“:
agent/interakce.py – napis, nahrad_slovo, uloz_kopii – nad místní stránkou testovaci_rezim/stranka/editor.html
v headless Chromiu (Playwright) + jednotkové testy dělení grafémů a hledání slova.
Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_text_c.py"""
import os
import pathlib
import sys

import pytest

AGENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent")
sys.path.insert(0, AGENT)
import interakce as I  # noqa: E402
import kontakt as K  # noqa: E402
from testovaci_rezim import data  # noqa: E402

NIC = lambda _s: None  # noqa: E731
RODINA = "\U0001F469\u200d\U0001F469\u200d\U0001F467"      # 👩‍👩‍👧
PALEC = "\U0001F44D\U0001F3FD"                              # 👍🏽
A_CARKA = "a\u0301"                                         # á složené z a + U+0301


def setup_function(_):
    K._reset_pro_testy()


# ---------------------------------------------------------------------------------------- grafémy
@pytest.mark.parametrize("vlastni", [False, True])
def test_grafemy_nerozdeli_slozene_znaky(vlastni):
    for g in (RODINA, PALEC, A_CARKA, "\U0001F1E8\U0001F1FF", "1\ufe0f\u20e3", "\r\n", "\u2764\ufe0f",
              "\U0001F3F4\U000E0067\U000E0062\U000E0073\U000E0063\U000E0074\U000E007F", "\u1100\u1161\u11a8"):
        assert I.grafemy(g, vlastni=vlastni) == [g], repr(g)
    t = "Ž" + A_CARKA + RODINA + " " + PALEC + "\n" + "\U0001F1E8\U0001F1FF\U0001F1E9\U0001F1EA" + "x"
    assert I.grafemy(t, vlastni=vlastni) == ["Ž", A_CARKA, RODINA, " ", PALEC, "\n", "\U0001F1E8\U0001F1FF",
                                             "\U0001F1E9\U0001F1EA", "x"]
    assert "".join(I.grafemy(data.TEXT_C, vlastni=vlastni)) == data.TEXT_C
    assert len(I.grafemy(data.TEXT_C, vlastni=vlastni)) == len(data.TEXT_C)   # vše předsložené (NFC)


def test_grafemy_vlastni_shoda_s_regex_pokud_je():
    regex = pytest.importorskip("regex")
    for t in (data.TEXT_C, RODINA + PALEC + A_CARKA, "a\r\nb\u0308\u0301c\U0001F1E8\U0001F1FF\U0001F1E8"):
        assert I.grafemy(t, vlastni=True) == regex.findall(r"\X", t)


def test_najdi_slovo_hranice_unicode():
    t = data.TEXT_C
    assert I.najdi_slovo(t, "kůň") == [(17, 20)] and t[17:20] == "kůň"
    assert I.najdi_slovo("koníček kůňa kůň_x", "kůň") == []
    assert I.najdi_slovo("Kůň, kůň! (kůň)", "kůň") == [(5, 8), (11, 14)]
    assert I.najdi_slovo("kůň\u0301", "kůň") == []                 # neuřízne kombinační znaménko
    assert I.najdi_slovo("úpěl", "pěl") == []


def test_zasah_mimo_muj_text():
    # můj úsek „ABC“ na [3, 6) v „xx ABC yy“ → zásah před ním posune začátek, za ním nechá, uvnitř/u kurzoru None
    x = "xx ABC yy"
    assert I._zasah_mimo(x, "Mxx ABC yy", 3, 6) == 4
    assert I._zasah_mimo(x, "xx ABC yyM", 3, 6) == 3
    assert I._zasah_mimo(x, "xx AMBC yy", 3, 6) is None
    assert I._zasah_mimo(x, "xx ABCM yy", 3, 6) is None                # přesně u kurzoru → nejasné
    assert I._zasah_mimo(x, "xx MABC yy", 3, 6) == 4                     # těsně před mým textem
    assert I._zasah_mimo(x, "xx ABC", 3, 6) == 3                       # smazal něco za mým textem


# ---------------------------------------------------------------------------------------- Chromium
EDITOR = pathlib.Path(AGENT, "testovaci_rezim", "stranka", "editor.html").resolve().as_uri()


@pytest.fixture(scope="module")
def prohlizec():
    sp = pytest.importorskip("playwright.sync_api")
    with sp.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:                     # pragma: no cover – Chromium není nainstalovaný
            pytest.skip("Chromium nejde spustit: %s" % e)
        yield b
        b.close()


@pytest.fixture
def stranka(prohlizec):
    pg = prohlizec.new_page(viewport={"width": 900, "height": 800})
    pg.goto(EDITOR)
    yield pg
    pg.close()


POLE = ["#ta", "#ce"]


def obsah(pg, sel):
    return I.AdapterPlaywright(pg).precti_text(sel)["text"]


class Sledovany(I.AdapterPlaywright):
    """Adaptér, který si zapisuje každý vložený kus a po n-tém vložení zavolá po_vlozeni(n)."""

    def __init__(self, page, po_vlozeni=None, po_vyberu=None, **kw):
        super().__init__(page, **kw)
        self.kusy = []
        self.po_vlozeni = po_vlozeni
        self.po_vyberu = po_vyberu

    def vloz_text(self, prvek, text, over=None, gen=None):
        ok = super().vloz_text(prvek, text, over=over, gen=gen)
        if ok:
            self.kusy.append(text)
            if self.po_vlozeni:
                self.po_vlozeni(len(self.kusy))
        return ok

    def vyber_rozsah(self, prvek, a, b, gen=None, over=None):
        ok = super().vyber_rozsah(prvek, a, b, gen=gen, over=over)
        if ok and self.po_vyberu and a != b:
            self.po_vyberu()
        return ok


def vloz_majitel(pg, sel, text, kde="zacatek"):
    """Ruční úprava majitele mimo Tvora: textarea přes setRangeText (kurzor se posune s textem),
    contenteditable vložením textového uzlu (výběr zůstane)."""
    pg.evaluate("""([sel, t, kde]) => {
      const e = document.querySelector(sel);
      if (e.tagName === 'TEXTAREA') {
        const at = kde === 'zacatek' ? 0 : e.value.length;
        e.setRangeText(t, at, at, 'preserve');
        return;
      }
      const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
      const first = w.nextNode();
      const r = document.createRange();
      if (kde === 'zacatek') r.setStart(first, 0); else { r.selectNodeContents(e); r.collapse(false); }
      r.insertNode(document.createTextNode(t));
    }""", [sel, text, kde])


@pytest.mark.parametrize("sel", POLE)
def test_c_veta_kun_na_konik_a_kopie(stranka, sel):
    a = Sledovany(stranka)
    r = I.napis(a, sel, data.TEXT_C, sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert obsah(stranka, sel) == data.TEXT_C
    assert a.kusy == I.grafemy(data.TEXT_C)                    # po grafémech, každý jeden kontakt
    assert not [u for u in stranka.evaluate("udalosti") if "Paste" in u]   # bez schránky majitele

    vybrano = []
    a.po_vyberu = lambda: vybrano.append(stranka.evaluate(
        "s => { const e = document.querySelector(s); return e.tagName === 'TEXTAREA' ? "
        "e.value.substring(e.selectionStart, e.selectionEnd) : String(window.getSelection()); }", sel))
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert vybrano == ["kůň"]                                   # výběr v prohlížeči = přesně slovo
    assert r["vyber"] == [17, 20] and r["vybrano"] == "kůň" and r["doteku"] == 2
    assert obsah(stranka, sel) == data.OPRAVENY_TEXT_C          # zbytek beze změny
    assert a.kusy[-1] == "koník"                                # nahrazení jedním kontaktem

    slozka = data.nova_slozka("C")
    try:
        doc = data.vytvor_dokument_c(slozka)
        u = I.uloz_kopii(a, sel, original=doc)
        assert u["stav"] == I.SPLNENO, u
        assert u["cil"] == os.path.join(slozka, "Zkušební dokument (kopie).txt")
        assert open(u["cil"], encoding="utf-8").read() == data.OPRAVENY_TEXT_C
        assert open(doc, encoding="utf-8").read() == ""                     # originál nepřepsán
        u2 = I.uloz_kopii(a, sel, cil=u["cil"])
        assert u2["stav"] == I.KOLIZE and open(u["cil"], encoding="utf-8").read() == data.OPRAVENY_TEXT_C
        assert I.cesta_kopie(doc).endswith("Zkušební dokument (kopie 2).txt")
    finally:
        data.uklid(slozka)


@pytest.mark.parametrize("sel", POLE)
def test_c_vice_radku(stranka, sel):
    t = "První řádek\nDruhý: " + data.TEXT_C + "\n\nČtvrtý řádek – konec."
    a = I.AdapterPlaywright(stranka)
    r = I.napis(a, sel, t, sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert obsah(stranka, sel) == t
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert obsah(stranka, sel) == t.replace("kůň", "koník")
    # dopsání doprostřed (pozice) – zbytek zůstane
    p = obsah(stranka, sel).index("Čtvrtý")
    r = I.napis(a, sel, "Třetí 🙂\n", pozice=p, sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert obsah(stranka, sel) == t.replace("kůň", "koník").replace("Čtvrtý", "Třetí 🙂\nČtvrtý")


@pytest.mark.parametrize("sel", POLE)
def test_c_emoji_a_slozene_znaky_se_nerozdeli(stranka, sel):
    t = "Rodina " + RODINA + ", palec " + PALEC + ", " + A_CARKA + "no, kůň 🐴."
    a = Sledovany(stranka)
    r = I.napis(a, sel, t, sleep=NIC)
    assert r["stav"] == I.SPLNENO, r
    assert RODINA in a.kusy and PALEC in a.kusy and A_CARKA in a.kusy
    assert "a" not in a.kusy[a.kusy.index(A_CARKA) - 1:a.kusy.index(A_CARKA)]   # „a“ zvlášť nikdy
    assert obsah(stranka, sel) == t
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.SPLNENO and obsah(stranka, sel) == t.replace("kůň", "koník")


@pytest.mark.parametrize("sel", POLE)
def test_c_rucni_uprava_majitele_se_nesmaze_zastavi(stranka, sel):
    kusy = I.grafemy(data.TEXT_C)
    a = Sledovany(stranka, po_vlozeni=lambda n: n == 5 and vloz_majitel(stranka, sel, "[MAJITEL] "))
    r = I.napis(a, sel, data.TEXT_C, sleep=NIC)
    assert r["stav"] == I.PRERUSENO_MAJITELEM, r
    assert len(a.kusy) == 5                                    # po zásahu žádný další znak
    assert obsah(stranka, sel) == "[MAJITEL] " + "".join(kusy[:5])
    assert r["napsano"] == "".join(kusy[:5]) and r["zbyva"] == "".join(kusy[5:])


@pytest.mark.parametrize("sel", POLE)
def test_c_rucni_uprava_majitele_pokracuj_za_svym_textem(stranka, sel):
    a = Sledovany(stranka, po_vlozeni=lambda n: n == 7 and vloz_majitel(stranka, sel, "[MAJITEL] "))
    r = I.napis(a, sel, data.TEXT_C, pri_zasahu="pokracuj", sleep=NIC)
    assert r["stav"] == I.SPLNENO and r["zasahu"] == 1, r
    assert obsah(stranka, sel) == "[MAJITEL] " + data.TEXT_C   # úprava zůstala, můj text celý a za ní
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.SPLNENO and obsah(stranka, sel) == "[MAJITEL] " + data.OPRAVENY_TEXT_C


@pytest.mark.parametrize("sel", ["#ta"])
def test_c_zasah_do_meho_textu_pokracuj_stejne_zastavi(stranka, sel):
    def zasah(n):
        if n == 6:
            stranka.evaluate("s => { const e = document.querySelector(s); e.setRangeText('M', 2, 2, 'preserve'); }",
                             sel)
    a = Sledovany(stranka, po_vlozeni=zasah)
    r = I.napis(a, sel, data.TEXT_C, pri_zasahu="pokracuj", sleep=NIC)
    assert r["stav"] == I.PRERUSENO_MAJITELEM, r
    assert len(a.kusy) == 6 and obsah(stranka, sel) == "Př" + "M" + "íliš"[0:4]


@pytest.mark.parametrize("sel", POLE)
def test_c_majitel_zmeni_text_mezi_vyberem_a_nahrazenim(stranka, sel):
    a = Sledovany(stranka)
    assert I.napis(a, sel, data.TEXT_C, sleep=NIC)["stav"] == I.SPLNENO
    a.po_vyberu = lambda: vloz_majitel(stranka, sel, " (ručně)", kde="konec")
    n = len(a.kusy)
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.PRERUSENO_MAJITELEM, r
    assert len(a.kusy) == n                                    # nic nenahrazeno
    assert obsah(stranka, sel) == data.TEXT_C + " (ručně)"


@pytest.mark.parametrize("sel", POLE)
def test_c_dvoji_a_zadny_vyskyt_nic(stranka, sel):
    t = "kůň stál a druhý kůň běžel."
    a = Sledovany(stranka)
    assert I.napis(a, sel, t, sleep=NIC)["stav"] == I.SPLNENO
    n = len(a.kusy)
    vyd = K.statistika()["vydano"]
    t2 = t
    r = I.nahrad_slovo(a, sel, "kůň", "koník", sleep=NIC)
    assert r["stav"] == I.NEJASNE and r["vyskytu"] == 2 and r["doteku"] == 0
    r = I.nahrad_slovo(a, sel, "osel", "mezek", sleep=NIC)
    assert r["stav"] == I.NEJASNE and r["vyskytu"] == 0 and r["doteku"] == 0
    assert obsah(stranka, sel) == t2 and len(a.kusy) == n and K.statistika()["vydano"] == vyd
    r = I.nahrad_slovo(a, sel, "kůň", "koník", vyskyt=2, sleep=NIC)          # výslovně druhý výskyt
    assert r["stav"] == I.SPLNENO and obsah(stranka, sel) == "kůň stál a druhý koník běžel."


@pytest.mark.parametrize("sel", POLE)
def test_c_stop_zadny_dalsi_znak(stranka, sel):
    kusy = I.grafemy(data.TEXT_C)
    a = Sledovany(stranka, po_vlozeni=lambda n: n == 3 and K.nova_generace())
    gen = K.generace()
    r = I.napis(a, sel, data.TEXT_C, sleep=NIC)
    assert r["stav"] == I.PRERUSENO, r
    assert len(a.kusy) == 3 and obsah(stranka, sel) == "".join(kusy[:3])
    # opožděný kontakt staré generace už nic nevydá
    assert a.vloz_text(sel, "X", gen=gen) is False
    assert obsah(stranka, sel) == "".join(kusy[:3])


def test_c_stop_pres_stop_funkci(stranka):
    a = Sledovany(stranka, stop=lambda: True)
    r = I.napis(a, "#ta", "abc", sleep=NIC)
    assert r["stav"] in (I.ZAMITNUTO, I.PRERUSENO) and a.kusy == []
    assert obsah(stranka, "#ta") == ""


def test_c_jednoradkove_pole_a_dlouhy_blok(stranka):
    a = Sledovany(stranka)
    assert I.napis(a, "#radek", "a\nb", sleep=NIC)["stav"] == I.ZAMITNUTO
    assert a.kusy == []
    dlouhy = ("Dlouhý odstavec – " + data.TEXT_C + " " + RODINA + "\n") * 40
    r = I.napis(a, "#ta", dlouhy, najednou=True, sleep=NIC)
    assert r["stav"] == I.SPLNENO and a.kusy == [dlouhy] and obsah(stranka, "#ta") == dlouhy


def test_c_najdi_contenteditable_podle_popisku(stranka):
    a = I.AdapterPlaywright(stranka)
    sel = a.najdi("Formátovaný text (contenteditable)")
    assert sel and a.precti_text(sel)["druh"] == "contenteditable"


# ---------------------------------------------------------------------------------------- cdp.Karta se stubem
class SpojeniStub:
    def __init__(self):
        self.volani = []

    def call(self, method, params=None, timeout=30.0, session=None):
        self.volani.append((method, dict(params or {})))
        if method == "Runtime.evaluate":
            return {"result": {"value": '{"text": "", "vyber": [0, 0], "aktivni": true, "druh": "textarea"}'}}
        return {}


def test_karta_vloz_text_grafem_vcelku_a_stop():
    import cdp
    s = SpojeniStub()
    k = cdp.Karta(None, "T", None, None, spojeni=s, sleep=NIC)
    a = I.AdapterKarta(k)
    assert a.vloz_text("#ta", A_CARKA) is True
    assert [p["text"] for m, p in s.volani if m == "Input.insertText"] == [A_CARKA]
    assert a.vloz_text("#ta", RODINA) is True
    assert [p["text"] for m, p in s.volani if m == "Input.insertText"] == [A_CARKA, RODINA]
    s.volani.clear()
    assert a.vloz_text("#ta", "k") is True
    assert [p["type"] for m, p in s.volani if m == "Input.dispatchKeyEvent"] == ["keyDown", "keyUp"]
    assert a.precti_text("#ta")["druh"] == "textarea"
    assert a.vyber_rozsah("#ta", 0, 0) is True
    gen = K.generace()
    K.nova_generace()
    s.volani.clear()
    assert a.vloz_text("#ta", "x", gen=gen) is False                      # Stop: stará generace nic nevydá
    assert not [m for m, _ in s.volani if m.startswith("Input.")]
    assert a.vloz_text("#ta", "x", over=lambda: "jiny text") is False       # kontrola před vstupem
    assert not [m for m, _ in s.volani if m.startswith("Input.")]
