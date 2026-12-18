# -*- coding: utf-8 -*-
"""Instrukce pro běžícího Tvora (zadání, oddíl 11) jsou ve skutečném systémovém promptu.
Spuštění: python3 tests/test_instrukce.py [cesta k agent/]"""
import os, sys
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "agent"))
import permissions as P
import agent as A

chyby = 0


def ok(c, msg):
    global chyby
    print(("ok   " if c else "FAIL ") + msg)
    if not c:
        chyby += 1


blok = open(os.path.join(os.path.dirname(A.__file__), "INSTRUKCE_TVORA.md"), encoding="utf-8").read().strip()
ok(blok.startswith("<!-- ZACATEK_INSTRUKCI_TVORA -->") and blok.endswith("<!-- KONEC_INSTRUKCI_TVORA -->"),
   "INSTRUKCE_TVORA.md: blok i s oběma značkami")
zadani = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "TVOR-JEDNO-ZADANI.md")
if os.path.exists(zadani):
    ok(blok in open(zadani, encoding="utf-8").read(), "blok je doslova ze zadání")

for nazev, pol in (("výchozí", None), ("tovární", P.Policy(dict(P.FACTORY)))):
    sp = A.system_for(pol)
    ok(sp.startswith(blok), nazev + ": blok je na začátku promptu (stabilní pravidla první)")
    ok(sp.count(blok) == 1 and sp.count("<!-- ZACATEK_INSTRUKCI_TVORA -->") == 1, nazev + ": blok je tam jen jednou")
    ok("Nejdřív se podívej. Přelez k cíli." in sp, nazev + ": „Nejdřív se podívej. Přelez k cíli.“")
    ok("Povinné potvrzení bez odpovědi znamená Ne" in sp, nazev + ": „Povinné potvrzení bez odpovědi znamená Ne“")
    ok("Nic z toho neodmítej předem" not in sp, nazev + ": žádné „Nic z toho neodmítej předem“")
    ok("zelenýma očima" not in sp, nazev + ": stará identita (pavouk se zelenýma očima) zmizela")
    ok(A.CA.dnes_cs() in sp and "Nástroje: " in sp, nazev + ": dnešní datum a seznam nástrojů zůstaly")
    ok(sp.index("Nástroje: ") > sp.index("<!-- KONEC_INSTRUKCI_TVORA -->"), nazev + ": měnící se stav až za blokem")

print("\nVŠE OK (0 chyb)" if not chyby else "\n%d chyb" % chyby)
sys.exit(1 if chyby else 0)
