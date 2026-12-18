# -*- coding: utf-8 -*-
"""Po pádu (zadání, oddíl 3): deník nevratných operací se při startu App přečte, nedořešené operace jdou do Doupěte
ke kontrole a NIKDY se nepřehrají; nový nevratný krok téhož druhu se zastaví, dokud majitel nepotvrdí kontrolu.
Navíc: karta jde do Doupěte existujícím povelem 'answer' a stažení během nástroje se ověří (soubory.over_stazeni).
Spuštění: python3 -m pytest -q tests/test_po_padu.py"""
import json
import os
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace

import pytest

AGENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent")
sys.path.insert(0, AGENT)
os.environ.setdefault("SPIDER_NO_LOG", "1")
import agent as AG  # noqa: E402
import kontakt as K  # noqa: E402
import soubory as S  # noqa: E402


class OV:
    """Falešný overlay: zaznamená povely (jako fake_overlay.py, jen v paměti)."""
    on = True

    def __init__(self):
        self.poslano = []
        self.task_active = False

    def send(self, cmd, **kw):
        self.poslano.append((cmd, kw))
        return True

    def __getattr__(self, name):                       # say/status/mood… – nic nedělají
        return lambda *a, **k: None


def app():
    a = AG.App.__new__(AG.App)
    a.overlay, a.running, a.unfinished, a.history = OV(), False, None, []
    a.spider = SimpleNamespace(mood=lambda *x: None, esc_ok=False, overlay=a.overlay)
    a.client, a.answer, a.error, a.stopped, a.tasks_done = None, None, None, False, 0
    a._esc, a._mood_reset = None, None
    return a


@pytest.fixture
def denik(monkeypatch):
    d = tempfile.mkdtemp()
    cesta = os.path.join(d, "denik-kontaktu.jsonl")
    monkeypatch.setenv("TVOR_DENIK", cesta)
    K._reset_pro_testy()
    AG.PO_PADU.clear()
    yield d, cesta
    AG.PO_PADU.clear()
    shutil.rmtree(d, ignore_errors=True)


def _zapis(cesta, *radky):
    with open(cesta, "a", encoding="utf-8") as f:
        for r in radky:
            f.write(json.dumps(r) + "\n")


def _soubory(d):
    zdroj_dir, cil_dir = os.path.join(d, "zdroj"), os.path.join(d, "cil")
    os.makedirs(zdroj_dir)
    os.makedirs(cil_dir)
    zdroj = os.path.join(zdroj_dir, "smlouva.txt")
    open(zdroj, "w").write("nová verze")
    open(os.path.join(cil_dir, "smlouva.txt"), "w").write("stará verze")
    return zdroj, cil_dir


def test_pad_karta_bez_prehrani_zastaveni_a_potvrzeni(denik):
    d, cesta = denik
    # simulovaný pád: přesun s nahrazením zahájený, nikdy neověřený; jiná operace řádně uzavřená
    _zapis(cesta, {"k": "/7/03/1", "druh": "presun_souboru", "stav": "zahajeno", "t": 1766000000.0},
           {"k": "/6/01/1", "druh": "kopie_souboru", "stav": "zahajeno", "t": 1765990000.0},
           {"k": "/6/01/1", "druh": "kopie_souboru", "stav": "overeno", "t": 1765990001.0})
    obsah_pred = open(cesta, encoding="utf-8").read()

    a = app()
    zaznamy = a._po_padu_start()                       # to, co volá App.__init__
    assert [z["k"] for z in zaznamy] == ["/7/03/1"]
    assert a.po_padu_ukaz() is True
    cmd, kw = a.overlay.poslano[-1]
    assert cmd == "answer" and len(kw["kontrola"]) == 1
    karta = kw["kontrola"][0]
    assert "Před pádem" in karta["text"] and "nevím, jestli proběhlo" in karta["text"]
    assert "Zkontroluj" in karta["text"] and re.fullmatch(r"[0-9a-f]{8}", karta["id"])
    # nic se nepřehrálo: žádný vstup přes bránu, deník beze změny
    assert K.statistika()["vydano"] == 0
    assert open(cesta, encoding="utf-8").read() == obsah_pred

    # nový nevratný krok téhož druhu → zastaven před vstupem, s jasnou hláškou
    zdroj, cil_dir = _soubory(d)
    r = S.presun(zdroj, cil_dir, prepsat=True)
    assert r["stav"] == S.ZAMITNUTO and "Zastaveno před nevratným krokem" in r["zprava"]
    assert open(os.path.join(cil_dir, "smlouva.txt")).read() == "stará verze" and os.path.exists(zdroj)
    volano = []
    vysl, why = K.provest(K.Kontakt("presun_souboru", nevratny=True), lambda: volano.append(1),
                          overlay_bezi=False)
    assert vysl == K.ZAMITNUTO and not volano and "zkontroluj" in why
    # jiný druh a vratný krok téhož druhu blokované nejsou
    jiny = K.Kontakt("kopie_souboru", nevratny=True)
    assert K.provest(jiny, lambda: "ok", overlay_bezi=False) == (K.SPLNENO, "ok")
    K.overeno(jiny, True)
    assert K.provest(K.Kontakt("presun_souboru"), lambda: "ok", overlay_bezi=False) == (K.SPLNENO, "ok")

    # majitel potvrdí kontrolu (tlačítko karty posílá text „zkontrolováno <id>“)
    cmd = AG.prikaz_po_padu("zkontrolováno " + karta["id"])
    assert cmd == ("po_padu", karta["id"])
    out = a.po_padu_prikaz(cmd)
    assert "uzavřel" in out["answer"] and out["kontrola"] == []
    assert K.nedoresene(cesta) == []                   # záznam uzavřený v deníku (kontakt.overeno)
    assert any(json.loads(x).get("stav") == "overeno" and json.loads(x)["k"] == "/7/03/1"
               for x in open(cesta, encoding="utf-8"))

    # po potvrzení stejný krok projde
    r = S.presun(zdroj, cil_dir, prepsat=True)
    assert r["stav"] == S.SPLNENO
    assert open(os.path.join(cil_dir, "smlouva.txt")).read() == "nová verze"

    # další start: nic ke kontrole, žádná karta
    b = app()
    assert b._po_padu_start() == [] and b.po_padu_ukaz() is False and b.overlay.poslano == []


def test_pad_uprostred_presunu_nechava_zaznam(denik, monkeypatch):
    """Skutečný „pád“ mezi vstupem a ověřením: provest zapíše zahajeno, ověření už nedoběhne."""
    d, cesta = denik
    zdroj, cil_dir = _soubory(d)

    class Pad(BaseException):
        pass

    def spadni(*a, **k):
        raise Pad()
    puvodni_over = K.overeno
    monkeypatch.setattr(K, "overeno", spadni)          # proces „spadne“ při kontrole výsledku
    with pytest.raises(Pad):
        S.presun(zdroj, cil_dir, prepsat=True)
    monkeypatch.setattr(K, "overeno", puvodni_over)
    ned = K.nedoresene(cesta)
    assert [x["druh"] for x in ned] == ["presun_souboru"] and ned[0]["stav"] == "zahajeno"
    assert not any(v in open(cesta, encoding="utf-8").read() for v in ("smlouva", "verze", d))   # bez obsahu
    a = app()
    a._po_padu_start()
    assert AG.po_padu_blokuje("presun_souboru")
    assert a.po_padu_prikaz(("po_padu", "vse"))["kontrola"] == []
    assert AG.po_padu_blokuje("presun_souboru") is None and K.nedoresene(cesta) == []


def test_do_task_prikazy_po_padu(denik):
    _, cesta = denik
    _zapis(cesta, {"k": "x/1/2/3", "druh": "send", "stav": "nejasne", "t": 1766000000.0})
    a = app()
    a._po_padu_start()
    a.do_task("po pádu")
    assert "odeslání zprávy" in a.answer["answer"] and len(a.answer["kontrola"]) == 1
    assert "skončil chybou" in a.answer["kontrola"][0]["text"]
    a.do_task("zkontrolováno vše")
    assert a.answer["kontrola"] == [] and K.nedoresene(cesta) == [] and not a.history


def test_serve_panel_posle_kartu_do_doupete():
    """Odpověď s kartou jde do Doupěte jako 'answer' s poli dovednosti/kontrola (povel, který overlay propouští)."""
    src_ov = open(os.path.join(AGENT, "overlay.py"), encoding="utf-8").read()
    assert '"answer"' in src_ov.split("DEN_CMDS = (")[1].split(")")[0]
    src = open(AG.__file__, encoding="utf-8").read()
    assert 'dovednosti=self.answer.get("dovednosti"), kontrola=self.answer.get("kontrola")' in src
    assert "self._po_padu_start()" in src and "self.po_padu_ukaz()" in src


def test_stazeni_overi_soubor(monkeypatch, tmp_path):
    """Playwright 'download' během nástroje → uložit do Stažených (nic nepřepsat) a ověřit over_stazeni."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Downloads").mkdir()
    (tmp_path / "Downloads" / "faktura.pdf").write_text("starý")
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"

    class Dl:
        suggested_filename = "../faktura.pdf"

        def failure(self):
            return None

        def save_as(self, p):
            open(p, "wb").write(pdf)

        def path(self):
            raise AssertionError("soubory povolené → ukládá se do Stažených")

    sp = AG.Spider.__new__(AG.Spider)
    sp.events, sp.page = [], None
    monkeypatch.setattr(AG.POLICY, "files", True, raising=False)
    sp._on_download(Dl())
    out = sp.dokonci_stazeni()
    r = json.loads(out.split("Stažení: ", 1)[1])
    assert r["stav"] == S.SPLNENO and r["cesta"].endswith("faktura (2).pdf")
    assert (tmp_path / "Downloads" / "faktura.pdf").read_text() == "starý"
    assert sp.dokonci_stazeni() == ""                    # nic dalšího nečeká
