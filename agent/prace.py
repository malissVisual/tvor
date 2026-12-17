# -*- coding: utf-8 -*-
"""
prace.py – „Teď dělám“: lidsky, co Tvor zrovna dělá, pár posledních hotových kroků a co bude dál.

Jedna věta nahoře v Doupěti místo technických stavů.  Zdroje: začátek a konec úkolu (agent.do_task), stavové
hlášky během úkolu, úlovky klonů (socialni.ohlas, klony.ohlas_klona) a stav klonů v kole sítí.
Čisté Python bez AppKitu (testy kdekoli).  posli = funkce, která stav pošle do Doupěte (nastaví agent).
"""
import re
import threading
import time

KROKU = 4
_lock = threading.Lock()
_stav = {"ted": "", "dal": "", "kroky": [], "od": 0.0}
posli = None


def _cisty(t, n=140):
    t = " ".join(str(t or "").split())
    t = re.sub(r"[◎✓]\s*", "", t).strip()               # odškrtnutí kreslí Doupě samo
    return t[:n]


def _odesli():
    f = posli
    if f is None:
        return
    with _lock:
        d = {"ted": _stav["ted"], "dal": _stav["dal"], "kroky": list(_stav["kroky"])}
    try:
        f(d)
    except Exception:
        pass


def stav():
    with _lock:
        return {"ted": _stav["ted"], "dal": _stav["dal"], "kroky": list(_stav["kroky"])}


def nastav(ted=None, dal=None):
    zmena = False
    with _lock:
        if ted is not None and _cisty(ted) != _stav["ted"]:
            _stav["ted"], zmena = _cisty(ted), True
        if dal is not None and _cisty(dal) != _stav["dal"]:
            _stav["dal"], zmena = _cisty(dal), True
    if zmena:
        _odesli()


def krok(text):
    t = _cisty(text, 110)
    if not t:
        return
    with _lock:
        k = _stav["kroky"]
        if k and k[-1] == t:
            return
        k.append(t)
        del k[:-KROKU]
    _odesli()


def ukol_lidsky(task):
    """Zadání → jedna věta „co dělám“ (bez příkazových zkratek)."""
    t = " ".join(str(task or "").split())
    f = t.lower()
    if re.match(r"^(klony|s[ií]t[eě]|soci[aá]ln[ií] s[ií]t[eě])\b", f):
        return "Procházím sociální sítě a hledám lidi a příspěvky, kde můžeš pomoct svou nabídkou."
    if re.match(r"^obchod\b", f):
        return "Přemýšlím nad tvým obchodem: nápady, odpovědi zákazníkům a co zlepšit."
    if re.match(r"^u[cč] se\b", f):
        return "Učím se: zkouším úkoly a trenér mi říká, co dělat líp."
    if re.match(r"^(pr[uů]vodce)\b", f):
        return "Ukazuju průvodce prvním spuštěním."
    return "Dělám tvůj úkol: „%s“" % (t[:110] + ("…" if len(t) > 110 else ""))


def zacni(task, dal="Až to dodělám, napíšu ti výsledek tady."):
    with _lock:
        _stav.update(ted=_cisty(ukol_lidsky(task)), dal=_cisty(dal), kroky=[], od=time.time())
    _odesli()


def konec(vysledek=""):
    v = _cisty(str(vysledek or "").strip().splitlines()[0] if str(vysledek or "").strip() else "", 110)
    with _lock:
        _stav["ted"], _stav["dal"] = "", ""
        if v:
            _stav["kroky"].append("Hotovo: " + v)
            del _stav["kroky"][:-KROKU]
    _odesli()


SITE_CS = {"facebook": "Facebooku", "instagram": "Instagramu", "tiktok": "TikToku", "x": "X", "linkedin": "LinkedInu"}


def _vycet(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " a " + xs[-1]


def klony_veta(klony):
    """[(síť, stav)] → (teď, dál) pro kolo klonů."""
    cekaji = [SITE_CS.get(s, s) for s, st in klony if st == "prihlasit"]
    pracuji = [SITE_CS.get(s, s) for s, st in klony if st in ("premysli", "ruce", "ceka", "start", "prihlasuje")]
    if cekaji:
        ted = "Čekám, až se přihlásíš na %s – okna jsou otevřená na ploše." % _vycet(cekaji)
        dal = "Pak klony samy procházejí příspěvky. Komentáře ti dám ke schválení v Sítích."
    elif pracuji:
        ted = "Klony procházejí příspěvky na %s a hledají, kde můžeš pomoct." % _vycet(pracuji)
        dal = "Co najdu, ukážu v Sítích. Nic neodešlu bez tvého kliknutí."
    else:
        ted = "Klony dokončily kolo na sítích."
        dal = "Výsledky jsou v Sítích."
    return ted, dal
