"""Kontaktní brána na webu: cdp.Karta (klony, vlastní okno Chromu) a Spider (Playwright, Safari přes JS).

Stop mezi pohybem a klikem = 0 kliků, prvek vyměněný = 0 kliků, normální = 1 klik, dvojí událost = 1 klik."""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import kontakt as K  # noqa: E402
import cdp  # noqa: E402

import pytest  # noqa: E402


def setup_function(_):
    K._reset_pro_testy()


class FalesneSpojeni:
    """Stub CDP: sleduje Input.* a simuluje stránku – elementFromPoint pro zapamatování / kontrolu cíle."""

    def __init__(self):
        self.vstupy = []
        self.cil = "tlacitko"          # co je teď v bodě kliku
        self.zapamatovano = None
        self.pri_pohybu = None         # callback po každém mouseMoved (Stop / výměna prvku uprostřed pohybu)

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
            return {"result": {"value": None}}
        if method == "Input.dispatchMouseEvent":
            self.vstupy.append(p["type"])
            if p["type"] == "mouseMoved" and self.pri_pohybu:
                self.pri_pohybu()
            return {}
        if method.startswith("Input."):
            self.vstupy.append(method)
        return {}

    def kliky(self):
        return self.vstupy.count("mousePressed")


def _karta(s=None):
    s = s or FalesneSpojeni()
    return cdp.Karta(None, "T", None, None, spojeni=s, sleep=lambda _t: None), s


def test_normalni_klik_projde_jednou():
    k, s = _karta()
    assert k.klik(100, 100) is True
    assert s.kliky() == 1 and s.vstupy.count("mouseReleased") == 1


def test_stop_mezi_pohybem_a_klikem_nic_neklikne():
    k, s = _karta()
    s.pri_pohybu = lambda: K.nova_generace()            # Stop přijde, když kurzor jede k cíli
    with pytest.raises(cdp.Prerusen):
        k.klik(100, 100)
    assert s.kliky() == 0


def test_stop_po_dojezdu_tesne_pred_stiskem():
    k, s = _karta()
    puvodni = k.sleep

    def spanek(t):                                       # pauza mezi dojezdem a stiskem
        if s.vstupy and s.vstupy[-1] == "mouseMoved":
            K.nova_generace()
        puvodni(t)
    k.sleep = spanek
    with pytest.raises(cdp.Prerusen):
        k.klik(100, 100)
    assert s.kliky() == 0


def test_vymeneny_prvek_nic_neklikne():
    k, s = _karta()

    def vymen():
        s.cil = "reklama"                                # stránka se překreslila, v bodě je jiný prvek
    s.pri_pohybu = vymen
    with pytest.raises(cdp.KontaktOdmitnut) as e:
        k.klik(100, 100)
    assert s.kliky() == 0 and e.value.vysledek == K.ZAMITNUTO
    assert "nový snímek" in str(e.value)


def test_dvoji_udalost_jeden_klik():
    k, s = _karta()
    kt = K.Kontakt("click", step="07")
    assert k.klik(100, 100, kontakt_=kt) is True
    assert k.klik(100, 100, kontakt_=kt) is None         # stejný kontakt podruhé → nic
    assert s.kliky() == 1


def test_generace_ukolu_zachycena_na_zacatku():
    """Karta.gen = generace úkolu (use_computer): po Stop už ani nový klik ze starého kola neprojde."""
    k, s = _karta()
    k.gen = K.generace()
    K.nova_generace()
    with pytest.raises(cdp.Prerusen):
        k.klik(10, 10)
    with pytest.raises(cdp.Prerusen):
        k.pis("ahoj")
    with pytest.raises(cdp.Prerusen):
        k.klavesa("Return")
    with pytest.raises(cdp.Prerusen):
        k.tah(1, 1, 50, 50)
    assert s.vstupy.count("Input.dispatchKeyEvent") == 0 and s.kliky() == 0
    k.gen = None                                         # nový úkol: generace se zachytí znovu
    assert k.klik(10, 10) is True and s.kliky() == 1


def test_pis_po_stopu_dalsi_znak_nenapise():
    k, s = _karta()
    n = [0]

    def spanek(_t):
        n[0] += 1
        if n[0] == 3:
            K.nova_generace()
    k.sleep = spanek
    with pytest.raises(cdp.Prerusen):
        k.pis("abcdef")
    assert 0 < s.vstupy.count("Input.dispatchKeyEvent") < 12


def test_tah_pusti_tlacitko_i_po_stopu():
    k, s = _karta()
    stav = {"dolu": False}

    def pohyb():
        if s.vstupy.count("mousePressed") and not stav["dolu"]:
            stav["dolu"] = True
            K.nova_generace()                            # Stop uprostřed tažení
    s.pri_pohybu = pohyb
    with pytest.raises(cdp.Prerusen):
        k.tah(10, 10, 300, 300)
    assert s.vstupy.count("mousePressed") == 1 and s.vstupy[-1] == "mouseReleased" and k.tlacitka == 0


def test_chyba_spojeni_projde_beze_zmeny():
    k, s = _karta()

    def call(method, params=None, timeout=30.0, session=None):
        if method == "Input.dispatchMouseEvent" and params["type"] == "mousePressed":
            raise cdp.Zavreno("okno zavřené")
        return FalesneSpojeni.call(s, method, params, timeout, session)
    s.call = call
    with pytest.raises(cdp.Zavreno):
        k.klik(5, 5)


def test_bez_elementfrompoint_klik_projde():
    """Stránka bez JS (eval nic nevrátí) → kontrola se vynechá jako dřív."""
    class S(FalesneSpojeni):
        def call(self, method, params=None, timeout=30.0, session=None):
            if method == "Runtime.evaluate" and "__tvorCil" in (params or {}).get("expression", ""):
                return {"result": {"value": None}}
            return super().call(method, params, timeout, session)
    k, s = _karta(S())
    assert k.klik(5, 5) is True and s.kliky() == 1


# ----------------------------------------------------------------- Spider (agent.py): Playwright a Safari
def _spider():
    try:
        import agent as AG
    except Exception as e:                               # noqa: BLE001
        pytest.skip("agent.py nejde importovat: %s" % e)
    sp = AG.Spider.__new__(AG.Spider)
    sp.overlay = type("O", (), {"quit_requested": False, "on": False})()
    return AG, sp


def test_spider_brana_web_stop_a_dvoji_udalost():
    AG, sp = _spider()
    cit = []
    k = K.Kontakt("click")
    assert sp._brana_web(k, lambda: cit.append(1) or True) is True
    assert sp._brana_web(k, lambda: cit.append(1) or True) is None       # dvojí událost
    k2 = K.Kontakt("click")
    K.nova_generace()                                                    # Stop po začátku akce
    with pytest.raises(AG.TaskStopped):
        sp._brana_web(k2, lambda: cit.append(1))
    assert cit == [1]


def test_spider_brana_web_vymeneny_prvek():
    AG, sp = _spider()
    cit = []
    assert sp._brana_web(K.Kontakt("click"), lambda: cit.append(1), over=lambda: "prvek už není na místě") is None
    assert cit == []


def test_spider_na_dotyk_hlida_generaci_ze_zacatku():
    AG, sp = _spider()
    cit = []
    k = K.Kontakt("click")
    tap = sp._na_dotyk(k, lambda: cit.append(1) or "ok")
    assert tap() == "ok"
    tap2 = sp._na_dotyk(K.Kontakt("click"), lambda: cit.append(1) or "ok", over=lambda: "jiný prvek")
    assert tap2() is None
    k3 = K.Kontakt("click")
    K.nova_generace()
    assert sp._na_dotyk(k3, lambda: cit.append(1))() is None
    assert cit == [1]


def test_spider_safari_bez_overlaye_po_stopu_neklikne():
    """_sf_click_link, okno není vidět (JS klik): Stop mezi nalezením odkazu a klikem → žádný klik."""
    AG, sp = _spider()
    kliky = []

    class SF:
        js_ok = True

        def js(self, code):
            if "data-tvor-target" in code and "click()" in code:
                kliky.append(1)
                return "1"
            K.nova_generace()                            # Stop přijde, když se hledá odkaz
            return '{"x": 10, "y": 10, "w": 5, "h": 5}'

        def info(self):
            return "https://a.cz/", ""
    sp.last_results = {}
    sp.say = lambda *_a, **_k: None
    sp._sf_shown = lambda _sf: False
    with pytest.raises(AG.TaskStopped):
        sp._sf_click_link(SF(), "https://b.cz/")
    assert kliky == []


def test_spider_real_click_vede_branou_a_kontroluje_prvek():
    """_click_target bez overlaye: prvek pod bodem vyměněný → page.mouse.click se nezavolá; jinak právě jednou."""
    AG, sp = _spider()
    kliky = []
    stav = {"na_miste": True}

    class Mouse:
        def click(self, x, y):
            kliky.append((x, y))

    class Page:
        mouse = Mouse()
        url = "https://a.cz/"

        def evaluate(self, expr, arg=None):
            if expr == AG.PW_CIL_JS:
                return stav["na_miste"]
            return None

        def wait_for_timeout(self, _ms):
            pass
    sp.page = Page()
    sp.vw, sp.vh = 800, 600
    sp.events, sp._popups = [], []
    sp.keep_visible = lambda: None
    sp._reveal = lambda _s: {"left": 10, "top": 10, "width": 50, "height": 20}
    sp.say = lambda *_a, **_k: None
    sp._walk = lambda *_a: None
    stary = AG.CLICK_NAV_WAIT
    AG.CLICK_NAV_WAIT = 0
    try:
        stav["na_miste"] = False
        assert sp._click_target("https://b.cz/") is False and kliky == []
        stav["na_miste"] = True
        sp._click_target("https://b.cz/")
        assert len(kliky) == 1
    finally:
        AG.CLICK_NAV_WAIT = stary
