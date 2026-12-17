"""Naučené dovednosti: co majitel tvorovi ukázal během pauzy (mezerník) – příště to tvor udělá stejně.

Soubor agent/dovednosti.json (jen na majitelově Macu, do gitu nejde). Záznam:
    {"task": zadání, "note": co majitel řekl, "steps": [kroky, které ukázal], "at": čas, "used": kolikrát}
Kroky obsahují jen kliknutí (aplikace + prvek) a klávesové zkratky; obyčejné psaní se ukládá jen jako
„psaní (N znaků)“ – žádná hesla ani texty se neukládají.
"""

import json
import os
import re
import threading
import time
import unicodedata

PATH = os.environ.get("TVOR_DOVEDNOSTI") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "dovednosti.json")
MAX_SKILLS = 200
_LOCK = threading.Lock()
_STOP = {"a", "i", "o", "u", "v", "z", "s", "k", "na", "do", "se", "si", "to", "ten", "ta", "je", "mi", "me", "mne",
         "jak", "pro", "po", "od", "za", "the", "and", "udelej", "prosim", "muj", "moje", "nejaky", "nejakou",
         # obecná slovesa a místa – podle nich se postupy nepodobají (jinak se k úkolu na Facebooku přimíchá cnb.cz)
         "najdi", "najit", "vyhledej", "hledej", "otevri", "otevrit", "klikni", "kliknout", "napis", "napsat", "zjisti",
         "ukaz", "dej", "jdi", "nech", "zkontroluj", "over", "pak", "potom", "nebo", "kde", "kdy", "co", "ktery",
         "ktera", "ktere", "safari", "web", "webu", "stranka", "stranku", "strance", "okno", "okne", "aplikace",
         "aplikaci", "mac", "macu", "obrazovka", "obrazovce", "prohlizec", "prohlizeci", "tam", "tady", "ted", "jen",
         "vsechno", "nic", "chci", "potrebuji", "muzes", "bude", "byt", "jsi", "jsem", "ze", "aby", "ale", "kdyz",
         "nejdriv", "nejdrive", "potom", "hotovo", "krok", "kroky", "ukol"}
_DOMAIN_RX = re.compile(r"\b([a-z0-9-]+\.(?:cz|sk|com|org|net|eu|io|de|uk|gov|info|app))\b")
_SITES = ("facebook", "instagram", "linkedin", "youtube", "tiktok", "gmail", "google", "seznam", "gumroad", "shopify",
          "etsy", "twitter", "whatsapp", "messenger", "finder", "mail", "zpravy", "kalendar", "poznamky", "terminal")


def _words(text):
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]{2,}", t) if w not in _STOP}


def load(path=None):
    try:
        with open(path or PATH, encoding="utf-8") as f:
            data = json.load(f)
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items, path=None):
    path = path or PATH
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[-MAX_SKILLS:], f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def add(task, steps=(), note="", path=None):
    """Uloží ukázku. Bez kroků i bez pokynu se nic neuloží. Vrací uložený záznam | None."""
    steps = [" ".join(str(s).split())[:200] for s in (steps or []) if str(s).strip()][:40]
    note = " ".join(str(note or "").split())[:600]
    task = " ".join(str(task or "").split())[:300]
    if not steps and not note:
        return None
    rec = {"task": task, "note": note, "steps": steps, "at": time.strftime("%Y-%m-%d %H:%M"), "used": 0}
    with _LOCK:
        items = load(path)
        items = [d for d in items if not (d.get("task") == task and d.get("steps") == steps and d.get("note") == note)]
        items.append(rec)
        _save(items, path)
    return rec


def _mista(text):
    """Weby a aplikace, o kterých text mluví (cnb.cz, facebook, finder…) – bez diakritiky, malými písmeny."""
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    out = {m.split(".")[-2] if m.count(".") else m for m in _DOMAIN_RX.findall(t)}
    out |= {s for s in _SITES if re.search(r"\b%s" % s, t)}
    return out


def relevant(task, k=3, path=None):
    """Nejpodobnější ukázky k zadání (shoda slov bez diakritiky; aspoň 2 společná věcná slova, nebo 1 u krátkých).
    Ukázka z jiného webu / jiné aplikace (cnb.cz × Facebook) se nepřimíchá, ani když se slova shodují."""
    want = _words(task)
    if not want:
        return []
    kde = _mista(task)
    scored = []
    for i, d in enumerate(load(path)):
        have = _words(d.get("task", "")) | _words(d.get("note", ""))
        common = len(want & have)
        need = 1 if min(len(want), len(have)) <= 2 else 2
        jeho = _mista(" ".join([d.get("task", ""), d.get("note", "")] + [str(x) for x in d.get("steps") or []]))
        if jeho and kde and not (jeho & kde):
            continue                               # jiný web / jiná aplikace
        if common >= need:
            scored.append((common, i, d))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [d for _, _, d in scored[:k]]


def prompt_text(task, path=None):
    """Blok do systémového promptu computer use – nebo "" když se nic nehodí."""
    hits = relevant(task, path=path)
    if not hits:
        return ""
    out = ["\n\nNAUČENÉ OD MAJITELE – takhle ti to majitel dřív sám ukázal; dělej to stejně (jen když obrazovka "
           "odpovídá, jinak se přizpůsob):"]
    for d in hits:
        out.append("• Úkol: „%s“" % d.get("task", ""))
        if d.get("note"):
            out.append("  Řekl: „%s“" % d["note"])
        for s in d.get("steps") or []:
            out.append("  - " + s)
    return "\n".join(out)
