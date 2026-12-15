# -*- coding: utf-8 -*-
"""ucet.py – kam Tvor posílá dotazy: server Tvora (klíč zákazníka tvor_…) nebo rovnou Anthropic (sk-ant-…)."""
import json
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def tvor_server():
    """Adresa serveru Tvora (mozek pro zákazníky): TVOR_SERVER v .env, jinak první řádek souboru server.txt."""
    u = os.getenv("TVOR_SERVER", "").strip()
    if not u:
        try:
            with open(os.path.join(HERE, "server.txt"), encoding="utf-8") as f:
                u = next((ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")), "")
        except OSError:
            u = ""
    return u.rstrip("/") if re.match(r"^https?://[^\s]+$", u) else ""



def stav():
    """Plán a vyčerpání od serveru Tvora (pro příkaz „účet“).  → text"""
    key, srv = os.getenv("ANTHROPIC_API_KEY", "").strip(), tvor_server()
    if not key.startswith("tvor_"):
        return "Používáš vlastní Anthropic klíč – spotřebu vidíš na console.anthropic.com."
    if not srv:
        return "Chybí adresa serveru Tvora (server.txt)."
    req = urllib.request.Request(srv + "/tvor/ucet", headers={"x-api-key": key})
    with urllib.request.urlopen(req, timeout=20) as r:
        u = json.loads(r.read().decode("utf-8"))
    return "Plán **%s** · tento měsíc vyčerpáno %d %% · %d dotazů%s" % (
        u.get("plan"), u.get("vycerpano_procent", 0), u.get("dotazu", 0), "" if u.get("aktivni") else " · ⚠️ pozastaveno")
