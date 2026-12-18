"""Živý test na Macu (18. 12. 2026): model vložil status do textu odpovědi a Tvor ohlásil „Hotovo ✅“,
i když úkol nedokončil.  oprav_finish parametr vytáhne zpátky."""
import os
import sys

AGENT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent")
sys.path.insert(0, AGENT)

import agent as AG  # noqa: E402


def test_uniklý_status_se_vytahne():
    a = AG.oprav_finish({"answer": "Datum jsem nenašel.</answer>\n<parameter name=\"status\">nedokonceno",
                         "sources": []})
    assert a["answer"] == "Datum jsem nenašel."
    assert a["status"] == "nedokonceno"


def test_bez_uniku_beze_zmeny():
    a = AG.oprav_finish({"answer": "Hotovo, datum je 23. 1. 2027.", "status": "hotovo"})
    assert a == {"answer": "Hotovo, datum je 23. 1. 2027.", "status": "hotovo"}


def test_vylity_status_prebije_odpoved():
    a = AG.oprav_finish({"answer": "Nic.\n<parameter name=\"status\">nedokonceno</parameter>", "status": "odpoved"})
    assert a["status"] == "nedokonceno" and a["answer"] == "Nic."
