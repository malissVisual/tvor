"""Opakovatelný testovací režim Tvora pro průchody ze zadání (oddíl 12), které jdou ověřit bez Macu.

- data.py              – vzorová data pro průchod A (Finder) a C (zkušební dokument) v dočasné složce
- stranka/             – místní testovací stránka pro průchod B (vyhledávání, cookies, vnořený seznam, detail)
- nahrada_odesilani.py – simulovaný adaptér doručovací služby pro průchod E (jen s TVOR_TESTOVACI_REZIM=1)
- __main__.py          – `python3 -m testovaci_rezim` (spouštěj ze složky agent/)

Nic z toho nemění ochrany běžné verze: modul se nikde v provozním kódu nenačítá
a náhradu odesílání nelze vytvořit bez proměnné prostředí a cesty do dočasné složky.
"""

# Pro každý průchod pravdivě uvádíme, proti čemu se zkouší (zadání, oddíl 12).
REZIMY = {
    "A": "skutečná aplikace (Finder na Macu) nad vzorovými daty z data.py; bez Macu jen data a kontrolní součty",
    "B": "místní testovací stránka (stranka/index.html) na 127.0.0.1 v odděleném Chromiu",
    "C": "zkušební textový dokument z data.py; editor je skutečná aplikace jen na Macu",
    "D": "jen na Macu – tady se nezkouší",
    "E": "simulovaný adaptér – místní náhrada doručovací služby (nahrada_odesilani.py)",
    "F": "jen na Macu – tady se nezkouší",
}
