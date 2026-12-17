# -*- coding: utf-8 -*-
"""
propojeni.py – vlastní weby a aplikace v Účtech a propojeních (Shopify, Canva, banka…).

Tady je jen veřejná část: id, název a adresa přihlášení (doupe/ucty.json).  Jméno a heslo k nim drží jen Klíčenka
(trezor.py) – tenhle soubor je nikdy nevidí.
"""
import json
import os
import re

MAX_VLASTNICH = 20


def _cesta_vlastnich():
    """Seznam vlastních webů (jen id, název, adresa – žádná tajemství) vedle Tvora."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "doupe", "ucty.json")


def vlastni():
    """[{id, nazev, url}] – weby a aplikace, které si majitel přidal sám (Shopify, Canva, banka…)."""
    try:
        with open(_cesta_vlastnich(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for x in d if isinstance(d, list) else []:
        if isinstance(x, dict) and str(x.get("id", "")).startswith("web-") and _https(x.get("url")):
            out.append({"id": str(x["id"])[:40], "nazev": " ".join(str(x.get("nazev") or "").split())[:40],
                        "url": str(x["url"])[:300]})
    return out[:MAX_VLASTNICH]


def _https(u):
    """Jen obyčejná https adresa s doménou (žádné javascript:, file:, mezery ani uvozovky)."""
    from urllib.parse import urlsplit
    u = str(u or "")
    if not u.startswith("https://") or len(u) >= 300 or any(c in u for c in ' \n\r"<>\''):
        return False
    try:
        host = urlsplit(u).hostname or ""
    except ValueError:
        return False
    return bool(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host))


def pridej_web(nazev, url):
    """Majitel přidal vlastní web nebo aplikaci (Účty → + Přidat).  → (id, None) | (None, důvod)."""
    nazev = " ".join(str(nazev or "").split())[:40]
    url = str(url or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    if not nazev or not _https(url):
        return None, "Vyplň název a adresu webu (https://…)."
    vs = vlastni()
    if len(vs) >= MAX_VLASTNICH:
        return None, "Víc vlastních webů už nejde."
    slug = re.sub(r"[^a-z0-9]+", "-", nazev.lower().encode("ascii", "ignore").decode()).strip("-")[:24] or "web"
    wid, i = "web-" + slug, 2
    while any(v["id"] == wid for v in vs):
        wid, i = "web-%s-%d" % (slug, i), i + 1
    vs.append({"id": wid, "nazev": nazev, "url": url})
    p = _cesta_vlastnich()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(vs, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    return wid, None


def odeber_web(wid):
    vs = [v for v in vlastni() if v["id"] != wid]
    p = _cesta_vlastnich()
    try:
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(vs, f, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)
    except OSError:
        pass
