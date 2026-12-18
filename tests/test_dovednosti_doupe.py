# -*- coding: utf-8 -*-
"""Dovednosti v Doupěti (zadání, oddíl 10): seznam, náhled, vypnutí/zapnutí a návrat verze – textové příkazy
v do_task („dovednosti“, „dovednost vypni N“, „dovednost vrať N V“) a karta s tlačítky v Doupěti.
Spuštění: python3 -m pytest -q tests/test_dovednosti_doupe.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace


AGENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent")
sys.path.insert(0, AGENT)
os.environ.setdefault("SPIDER_NO_LOG", "1")
import agent as AG  # noqa: E402
import den_ui  # noqa: E402
import dovednosti as DV  # noqa: E402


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


def test_prikazy_dovednosti_rozpoznani():
    P = AG.prikaz_dovednosti
    assert P("dovednosti") == ("dovednosti", "seznam", None, None)
    assert P("Dovednost 2") == ("dovednosti", "nahled", "2", None)
    assert P("dovednost náhled 2") == ("dovednosti", "nahled", "2", None)
    assert P("dovednost vypni 3") == ("dovednosti", "vypni", "3", None)
    assert P("dovednost zapni 3") == ("dovednosti", "zapni", "3", None)
    assert P("dovednost vrať 1 2") == ("dovednosti", "vrat", "1", 2)
    assert P("dovednost vrať 1") == ("dovednosti", "chybi_verze", "1", None)
    assert P("dovednost smaž 1 v2") == ("dovednosti", "smaz", "1", 2)
    assert P("dovednost psaní dopisů je důležitá") is None and P("najdi kurz eura") is None


def test_dovednosti_v_doupeti(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setattr(DV, "PATH", os.path.join(d, "dovednosti.json"))
    try:
        a = app()
        a.do_task("dovednosti")
        assert a.answer["dovednosti"] == [] and "Zatím nemám" in a.answer["answer"]
        rec = DV.add("Přesuň v seznamu položku „Mléko“ před „Chléb“",
                     [{"akce": "klik", "prvek": "Mléko"}, {"akce": "tahni", "co": "Mléko", "kam": "nad Chléb"}],
                     "pořadí")
        assert DV.oprav(rec["id"], pokyn="pozor na pořadí") == 2
        a.do_task("dovednosti")
        k = a.answer["dovednosti"]
        assert len(k) == 1 and k[0]["n"] == 1 and k[0]["zapnuto"] is True and k[0]["verze"] == 2
        assert k[0]["verzi"] == [1, 2] and "1. " in a.answer["answer"]
        a.do_task("dovednost náhled 1")
        assert "verze 2 z 2" in a.answer["answer"]
        a.do_task("dovednost vypni 1")
        assert DV.seznam()[0]["zapnuto"] is False and a.answer["dovednosti"][0]["zapnuto"] is False
        assert DV.seznam(jen_zapnute=True) == []
        a.do_task("dovednost zapni 1")
        assert DV.seznam()[0]["zapnuto"] is True
        a.do_task("dovednost vrať 1 1")
        assert DV.seznam()[0]["verze"] == 1 and "verzi 1" in a.answer["answer"]
        a.do_task("dovednost vrať 1 9")
        assert a.answer["answer"].startswith("⚠️") and DV.seznam()[0]["verze"] == 1
        a.do_task("dovednost vypni 7")
        assert "neznám" in a.answer["answer"]
        a.do_task("dovednost vypni " + rec["id"])        # i podle id
        assert DV.seznam()[0]["zapnuto"] is False
        assert not a.history                             # příkazy nejdou do paměti rozhovoru
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_doupe_karta_dovednosti_a_kontroly():
    h = den_ui.DEN_HTML
    assert not den_ui.check_html(h)
    assert 'id="openSkills"' in h and "runCmd('dovednosti')" in h
    for t in ("'dovednost náhled '", "'dovednost zapni '", "'dovednost vypni '", "'dovednost vrať '",
              "'zkontrolováno '"):
        assert t in h, t
    assert "skillsList(m.dovednosti)" in h and "checkList(m.kontrola)" in h
    assert "innerHTML" not in h.split("function skillsList")[1].split("function closeAsk")[0]   # jen text
    node = shutil.which("node")
    if node:
        js = "\n".join(re.findall(r'<script nonce="doupe">(.*?)</script>', h, re.S))
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js)
        r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        assert r.returncode == 0, r.stderr
