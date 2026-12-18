"""Přepínač, hodnota/datum a najetí (agent/interakce.py): falešný adaptér + skutečná stránka v headless Chromiu.
Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_interakce.py"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import interakce as I  # noqa: E402
import kontakt as K  # noqa: E402

NIC = lambda _s: None  # noqa: E731


class Falesny:
    def __init__(self, stav, reaguje=True, odezva=None):
        self.stav = dict(stav) if stav is not None else None
        self.reaguje = reaguje
        self._odezva = odezva
        self.kliky = 0
        self.nastaveni = []
        self.najeti = 0

    def precti_stav(self, prvek):
        return dict(self.stav) if self.stav is not None else None

    def klik(self, prvek):
        self.kliky += 1
        if self.reaguje:
            self.stav["checked"] = not self.stav["checked"]
        return True

    def nastav(self, prvek, hodnota):
        self.nastaveni.append(hodnota)
        if self.reaguje:
            self.stav["value"] = hodnota
        return True

    def najed(self, prvek):
        self.najeti += 1
        return True

    def odezva(self, prvek, cekej_na=None):
        return self._odezva


def setup_function(_):
    K._reset_pro_testy()


def test_prepinac_uz_ve_stavu_nula_doteku():
    f = Falesny({"checked": True, "type": "checkbox"})
    r = I.prepni(f, "#a", True, timeout=0, sleep=NIC)
    assert r["stav"] == I.BEZE_ZMENY and r["doteku"] == 0 and f.kliky == 0


def test_prepinac_jeden_dotyk_a_overeni():
    f = Falesny({"checked": False, "type": "checkbox"})
    r = I.prepni(f, "#a", True, timeout=0, sleep=NIC)
    assert r["stav"] == I.SPLNENO and r["doteku"] == 1 and f.kliky == 1 and f.stav["checked"] is True


def test_prepinac_bez_reakce_neklika_podruhe():
    f = Falesny({"checked": False, "type": "checkbox"}, reaguje=False)
    r = I.prepni(f, "#a", True, timeout=0, sleep=NIC)
    assert r["stav"] == I.NEJASNE and f.kliky == 1


def test_nejasny_stav_nula_doteku():
    for st in ({"checked": None, "type": "checkbox"}, None, {"type": "checkbox"}):
        f = Falesny(st)
        r = I.prepni(f, "#a", True, timeout=0, sleep=NIC)
        assert r["stav"] == I.NEJASNE and r["doteku"] == 0 and f.kliky == 0


def test_neaktivni_prepinac():
    f = Falesny({"checked": False, "type": "checkbox", "disabled": True})
    assert I.prepni(f, "#a", True, timeout=0, sleep=NIC)["stav"] == I.ZAMITNUTO and f.kliky == 0


def test_posuvnik_mimo_rozsah_zamitnut():
    f = Falesny({"type": "range", "value": "50", "min": "0", "max": "100", "step": "1"})
    for h in ("150", "-1", "abc"):
        r = I.nastav_hodnotu(f, "#r", h, timeout=0, sleep=NIC)
        assert r["stav"] == I.ZAMITNUTO and r["doteku"] == 0
    r = I.nastav_hodnotu(f, "#r", "60", rozsah=(0, 55), timeout=0, sleep=NIC)       # užší zadaný rozsah
    assert r["stav"] == I.ZAMITNUTO
    r = I.nastav_hodnotu(f, "#r", "12.5", timeout=0, sleep=NIC)                    # mimo krok
    assert r["stav"] == I.ZAMITNUTO
    assert f.nastaveni == []
    r = I.nastav_hodnotu(f, "#r", "70", timeout=0, sleep=NIC)
    assert r["stav"] == I.SPLNENO and f.nastaveni == ["70"]
    r = I.nastav_hodnotu(f, "#r", "70", timeout=0, sleep=NIC)
    assert r["stav"] == I.BEZE_ZMENY and f.nastaveni == ["70"]


def test_jednotka_nesedi():
    f = Falesny({"type": "range", "value": "20", "min": "0", "max": "40", "jednotka": "°C"})
    assert I.nastav_hodnotu(f, "#t", "25", jednotka="°F", timeout=0, sleep=NIC)["stav"] == I.ZAMITNUTO
    assert I.nastav_hodnotu(f, "#t", "25", jednotka="°C", timeout=0, sleep=NIC)["stav"] == I.SPLNENO


def test_datum_iso_rozsah_a_pasmo():
    f = Falesny({"type": "date", "value": "", "min": "2026-01-01", "max": "2026-12-31"})
    assert I.nastav_hodnotu(f, "#d", "24.12.2026", timeout=0, sleep=NIC)["stav"] == I.ZAMITNUTO
    assert I.nastav_hodnotu(f, "#d", "2027-01-05", timeout=0, sleep=NIC)["stav"] == I.ZAMITNUTO
    assert I.nastav_hodnotu(f, "#d", "2026-12-24", timeout=0, sleep=NIC)["stav"] == I.SPLNENO
    g = Falesny({"type": "datetime-local", "value": ""})
    assert I.nastav_hodnotu(g, "#dt", "2026-12-24T17:30:00+00:00", timeout=0, sleep=NIC)["stav"] == I.ZAMITNUTO
    r = I.nastav_hodnotu(g, "#dt", "2026-12-24T17:30:00+00:00", pasmo="Europe/Prague", timeout=0, sleep=NIC)
    assert r["stav"] == I.SPLNENO and g.nastaveni == ["2026-12-24T18:30"]


def test_najeti_bez_odezvy_zadny_klik():
    f = Falesny({"checked": False}, odezva=None)
    r = I.najed(f, "#menu", cekej_na="Nastavení", timeout=0, sleep=NIC)
    assert r["stav"] == I.BEZ_ODEZVY and f.najeti == 1 and f.kliky == 0


def test_najeti_s_popiskem():
    f = Falesny({}, odezva="Uložit dokument")
    r = I.najed(f, "#ulozit", timeout=0, sleep=NIC)
    assert r["stav"] == I.SPLNENO and r["popisek"] == "Uložit dokument" and f.kliky == 0


# ---------------------------------------------------------------------- skutečná stránka (headless Chromium)
STRANKA = """<!doctype html><html><body style="font:16px sans-serif">
<label><input type="checkbox" id="souhlas"> Souhlasím</label>
<div role="switch" id="sw" aria-checked="mixed" tabindex="0">Přepínač</div>
<input type="range" id="hlasitost" min="0" max="10" step="1" value="3" data-unit="dB">
<input type="date" id="den" min="2026-01-01" max="2026-12-31">
<button id="napoveda" aria-describedby="tip" style="margin-top:40px">?</button>
<div role="tooltip" id="tip" style="display:none">Nápověda k poli</div>
<button id="hluchy">Nic</button>
<script>
  window.zmeny = [];
  ['hlasitost', 'den'].forEach(i => document.getElementById(i).addEventListener('change', e => zmeny.push(i + '=' + e.target.value)));
  const b = document.getElementById('napoveda');
  b.addEventListener('mouseenter', () => document.getElementById('tip').style.display = 'block');
  window.kliky = 0; document.addEventListener('click', () => kliky++);
</script></body></html>"""


@pytest.fixture(scope="module")
def stranka():
    sp = pytest.importorskip("playwright.sync_api")
    with sp.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:                     # pragma: no cover – Chromium není nainstalovaný
            pytest.skip("Chromium nejde spustit: %s" % e)
        pg = b.new_page(viewport={"width": 900, "height": 700})
        pg.set_content(STRANKA)
        yield pg
        b.close()


def test_chromium_prepni_nastav_najed(stranka):
    K._reset_pro_testy()
    a = I.AdapterPlaywright(stranka)
    sel = a.najdi("Souhlasím")
    assert sel and a.precti_stav(sel)["type"] == "checkbox"
    r = I.prepni(a, sel, True)
    assert r["stav"] == I.SPLNENO and r["doteku"] == 1
    assert stranka.evaluate("document.getElementById('souhlas').checked") is True
    assert I.prepni(a, "#souhlas", True)["doteku"] == 0          # už zaškrtnuto → žádný dotyk
    kliky = stranka.evaluate("kliky")
    assert I.prepni(a, "#sw", True)["stav"] == I.NEJASNE          # aria-checked=mixed → naslepo ne
    assert stranka.evaluate("kliky") == kliky

    assert I.nastav_hodnotu(a, "#hlasitost", "11")["stav"] == I.ZAMITNUTO
    r = I.nastav_hodnotu(a, "#hlasitost", "7", jednotka="dB")
    assert r["stav"] == I.SPLNENO, r
    assert I.nastav_hodnotu(a, "#hlasitost", "5", jednotka="%")["stav"] == I.ZAMITNUTO
    assert I.nastav_hodnotu(a, "#den", "2027-02-01")["stav"] == I.ZAMITNUTO
    r = I.nastav_hodnotu(a, "#den", "2026-12-24")
    assert r["stav"] == I.SPLNENO, r
    assert stranka.evaluate("zmeny") == ["hlasitost=7", "den=2026-12-24"]

    r = I.najed(a, "#napoveda", cekej_na="Nápověda")
    assert r["stav"] == I.SPLNENO and "Nápověda k poli" in r["popisek"]
    kliky = stranka.evaluate("kliky")
    r = I.najed(a, "#hluchy", cekej_na="Podmenu", timeout=0.3)
    assert r["stav"] == I.BEZ_ODEZVY and stranka.evaluate("kliky") == kliky


def test_chromium_stop_nevyda_vstup(stranka):
    K._reset_pro_testy()
    stranka.evaluate("document.getElementById('souhlas').checked = false")
    a = I.AdapterPlaywright(stranka, stop=lambda: True)
    r = I.prepni(a, "#souhlas", True, timeout=0)
    assert r["stav"] == I.ZAMITNUTO and r["doteku"] == 0
    assert stranka.evaluate("document.getElementById('souhlas').checked") is False


# ---------------------------------------------------------------------- cdp.Karta (vlastní Chrome) se stubem CDP
class SpojeniStub:
    def __init__(self):
        self.vstupy = []
        self.cil = "menu"
        self.zapamatovano = None
        self.nastaveno = []

    def call(self, method, params=None, timeout=30.0, session=None):
        p = params or {}
        if method == "Runtime.evaluate":
            e = p.get("expression", "")
            if "innerWidth, innerHeight" in e:
                return {"result": {"value": "[800, 600]"}}
            if "window.__tvorCil = e" in e:
                self.zapamatovano = self.cil
                return {"result": {"value": 1}}
            if "const c = window.__tvorCil" in e:
                return {"result": {"value": "ok" if self.cil == self.zapamatovano else "jiny"}}
            if "getOwnPropertyDescriptor(proto, 'value')" in e:
                self.nastaveno.append(e)
                return {"result": {"value": "7"}}
            if "const tri = v =>" in e:
                return {"result": {"value": '{"type": "range", "value": "3", "min": "0", "max": "10"}'}}
            return {"result": {"value": None}}
        if method == "Input.dispatchMouseEvent":
            self.vstupy.append(p["type"])
        return {}


def _karta():
    import cdp
    s = SpojeniStub()
    return cdp.Karta(None, "T", None, None, spojeni=s, sleep=lambda _t: None), s


def test_karta_najed_jen_pohyb_bez_stisku():
    k, s = _karta()
    assert k.najed(100, 120) is True
    assert s.vstupy and set(s.vstupy) == {"mouseMoved"}
    assert K.statistika()["vydano"] == 1


def test_karta_najed_prvek_vymeneny_nic():
    import cdp
    k, s = _karta()
    orig = k._cil_over

    def vymen(x, y, kk):
        s.cil = "jiny"
        return orig(x, y, kk)
    k._cil_over = vymen
    with pytest.raises(cdp.KontaktOdmitnut):
        k.najed(100, 120)
    assert s.vstupy == []


def test_karta_najed_po_stop_nic():
    import cdp
    k, s = _karta()
    k.gen = K.generace()
    K.nova_generace()
    with pytest.raises(cdp.Prerusen):
        k.najed(10, 10)
    assert s.vstupy == []


def test_karta_stav_a_nastav_hodnotu_jeden_kontakt():
    k, s = _karta()
    assert k.stav_prvku("#r")["max"] == "10"
    assert k.nastav_hodnotu("#r", "7") == "7"
    assert len(s.nastaveno) == 1 and K.statistika()["vydano"] == 1
