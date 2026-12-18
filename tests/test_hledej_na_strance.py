"""Nález z Macu mini: když v zadání chybí slovo „vyhledej“, Tvor vyhledávací pole stránky nepoužil a úkol vzdal.

Oprava: hlavní smyčka má nástroj hledej_na_strance (klik do vlastního pole OTEVŘENÉ stránky, dotaz, odeslání,
text výsledků a odkazy) a pravidla (INSTRUKCE_TVORA, popis nástroje, prompt obrazovky) ho velí použít i bez
slova „vyhledej“. Test: skutečný run_task nad místní testovací stránkou, falešný Claude volá
open_url(index) → hledej_na_strance("dílna keramiky") → open_url(odkaz Z VÝSLEDKŮ) → finish.

Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_hledej_na_strance.py
"""
import atexit
import os
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace as NS

import pytest

AGENT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
sys.path.insert(0, AGENT)

_NASTAVENI = tempfile.mkdtemp(prefix="tvor-test-hledej-")
atexit.register(shutil.rmtree, _NASTAVENI, True)
os.environ.update({
    "SPIDER_HEADLESS": "1", "SPIDER_NO_OVERLAY": "1", "SPIDER_NO_LOG": "1", "SPIDER_PROFILE": "0",
    "SPIDER_SETTINGS": os.path.join(_NASTAVENI, "settings.json"), "SPIDER_CRAWL_DELAY": "0",
    "SPIDER_SPEED": "5", "SPIDER_NO_ARRANGE": "1",
})

from playwright.sync_api import sync_playwright        # noqa: E402

import agent as A                                      # noqa: E402
A.HEADLESS, A.CRAWL_DELAY = True, 0.0
from testovaci_rezim import data as D                  # noqa: E402
from testovaci_rezim.__main__ import spust_server      # noqa: E402

DNES = "2026-12-18"
UKOL = "Kdy je příští dílna keramiky? Pošli mi datum a odkaz."        # bez „vyhledej/hledej/najdi“
DATUM_RX = re.compile(r"Datum:\s*(\d{1,2}\. \d{1,2}\. \d{4})")


def _tu(name, inp, i):
    return NS(type="tool_use", name=name, input=inp, id=f"tu_{i}")


class FalesnyClaude:
    def __init__(self, zaklad):
        self.index = f"{zaklad}index.html?dnes={DNES}"
        self.krok, self.volani, self.prectene, self.detail = 0, [], [], None
        self.messages = NS(create=self.create)

    def create(self, **kw):
        if not kw.get("tools"):
            return NS(content=[NS(type="text", text='{"ok": true}')], stop_reason="end_turn")
        self.volani.append(kw)
        posl = kw["messages"][-1]
        if posl.get("role") == "user" and isinstance(posl.get("content"), list):
            self.prectene += [str(b.get("content") or "") for b in posl["content"]
                              if isinstance(b, dict) and b.get("type") == "tool_result"]
        self.krok += 1
        if self.krok == 1:
            return NS(content=[_tu("open_url", {"url": self.index}, 1)], stop_reason="tool_use")
        if self.krok == 2:
            return NS(content=[_tu("hledej_na_strance", {"dotaz": "dílna keramiky"}, 2)], stop_reason="tool_use")
        if self.krok == 3:
            # odkaz bere jen z výsledku hledání (nic nehádá)
            m = re.search(r"https?://\S*detail\.html\?id=glazovani\S*", self.prectene[-1])
            self.detail = m.group(0).rstrip(").,") if m else None
            if self.detail:
                return NS(content=[_tu("open_url", {"url": self.detail}, 3)], stop_reason="tool_use")
        m = next((m for m in (DATUM_RX.search(t) for t in reversed(self.prectene)) if m), None)
        ans = f"Příští dílna keramiky je {m.group(1)}. Odkaz: {self.detail}" if m else "Nenašel jsem."
        return NS(content=[_tu("finish", {"answer": ans, "sources": [self.detail or self.index],
                                          "status": "odpoved"}, self.krok)], stop_reason="tool_use")


@pytest.fixture(scope="module")
def beh():
    srv, url = spust_server()
    slozka = D.nova_slozka("hledej")
    try:
        with sync_playwright() as pw:
            host = A.BrowserHost(lambda: A.launch(pw, {"home": "<p>Tvor</p>"}))
            sp = A.Spider(host=host)
            host.ensure()
            claude = FalesnyClaude(url)
            v = A.run_task(claude, sp, UKOL)
            z = {"v": v, "claude": claude, "spider": sp,
                 "pole": sp.page.evaluate("(document.getElementById('dotaz')||{}).value || ''")
                 if "index.html" in sp.page.url else None}
            host.close()
        yield z
    finally:
        D.uklid(slozka)
        srv.shutdown()
        srv.server_close()


def test_ukol_neobsahuje_slovo_vyhledej():
    assert not re.search(r"hled|najdi", UKOL, re.I)


def test_nastroj_je_nabidnut_a_popis_rika_i_bez_vyhledej(beh):
    nastroje = {t["name"]: t for t in beh["claude"].volani[0]["tools"]}
    assert "hledej_na_strance" in nastroje
    assert "vyhledej" in nastroje["hledej_na_strance"]["description"]


def test_prompt_veli_pouzit_pole_stranky(beh):
    system = str(beh["claude"].volani[0].get("system"))
    assert "hledej_na_strance" in system and "vyhledej" in system


def test_hledani_napsalo_dotaz_do_pole_a_vratilo_vysledky(beh):
    c = beh["claude"]
    vysledek = c.prectene[1]
    assert vysledek.startswith("HLEDÁNO NA STRÁNCE"), vysledek[:300]
    assert "detail.html?id=glazovani" in vysledek
    assert any(e[1] == "typed" and e[3] == "dílna keramiky" for e in beh["spider"].events)


def test_ukol_dokoncen_s_datem_a_odkazem(beh):
    c, v = beh["claude"], beh["v"]
    assert c.detail and c.detail in v["answer"]
    assert DATUM_RX.search(c.prectene[-1]) and DATUM_RX.search(c.prectene[-1]).group(1) in v["answer"]
