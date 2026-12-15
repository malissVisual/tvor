# -*- coding: utf-8 -*-
"""
tvorweb.py – „Nemám web → Vytvořit“: tvor postaví zákazníkovi web.

Hlavní cesta je AI ovládá AI: tvor zadá stavbu webu AI zákazníka (cizi_ai – ChatGPT, Gemini…), kód z její odpovědi
uloží do obchod/web/, ukáže náhled v Safari, nechá AI opravit, co se nepovedlo, a nakonec dá zveřejnění do fronty
Ke schválení. Po schválení se web nahraje na server Tvora (…/w/<adresa>/) a jeho adresa se zapíše do profilu.
Kód webu přitom neprochází mozkem tvora – ukládá se rovnou z odpovědi AI zákazníka (šetří to API).
Když zákazník žádnou AI nemá, napíše web mozek tvora sám.
"""
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request

import cizi_ai
import obchod
import prodej

WEB_DIR = "web"
EXTS = (".html", ".css")


def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 :]+", " ", s).split())


def prikaz(task):
    """„vytvoř web“, „vytvoř mi web: kavárna v Brně…“, „uprav web: větší logo“ → ("web", pokyny) / None"""
    raw = " ".join(str(task or "").split())
    m = re.match(r"^(vytvo[řr] (?:mi )?web|udělej (?:mi )?web|udelej (?:mi )?web|uprav web|postav (?:mi )?web)\s*:?\s*(.*)$",
                 raw, re.I)
    if not m:
        return None
    return ("web", ("ÚPRAVA: " if _norm(m.group(1)).startswith("uprav") else "") + m.group(2).strip())


def P(*parts):
    return os.path.join(obchod.BASE, obchod.OUT_DIR, WEB_DIR, *parts)


def bezpecne_html(obsah):
    """Web bez skriptů a vložených rámů – ze serveru se stejně servíruje se zákazem skriptů."""
    s = str(obsah or "")
    s = re.sub(r"<\s*script\b.*?<\s*/\s*script\s*>", "", s, flags=re.S | re.I)
    s = re.sub(r"<\s*(script|iframe|object|embed)\b[^>]*>", "", s, flags=re.I)
    s = re.sub(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s, flags=re.I)
    s = re.sub(r"javascript:", "", s, flags=re.I)
    return s


def uloz(nazev, obsah):
    nazev = str(nazev or "index.html").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}\.(html|css)", nazev):
        raise ValueError("název souboru webu: např. index.html, kontakt.html, styl.css")
    obsah = bezpecne_html(obsah) if nazev.endswith(".html") else re.sub(r"(?i)expression\(|javascript:|@import", "", str(obsah or ""))
    if len(obsah.strip()) < 20:
        raise ValueError("soubor je skoro prázdný")
    if len(obsah) > 600000:
        raise ValueError("soubor je moc velký")
    os.makedirs(P(), exist_ok=True)
    with open(P(nazev), "w", encoding="utf-8") as f:
        f.write(obsah)
    return "obchod/web/" + nazev


def soubory():
    try:
        return sorted(f for f in os.listdir(P()) if f.endswith(EXTS))
    except OSError:
        return []


# ---------------------------------------------------------------------------------------- zveřejnění
def _server():
    import ucet
    return ucet.tvor_server(), os.getenv("ANTHROPIC_API_KEY", "").strip()


def publikuj(adresa):
    """Nahraje obchod/web/ na server Tvora.  → veřejná adresa."""
    srv, key = _server()
    if not srv or not key.startswith("tvor_"):
        raise ValueError("web umím zveřejnit jen přes server Tvora (klíč tvor_…). Soubory máš ve složce obchod/web/.")
    files = {f: open(P(f), encoding="utf-8").read() for f in soubory()}
    if "index.html" not in files:
        raise ValueError("chybí index.html")
    req = urllib.request.Request(srv + "/tvor/web/" + adresa, data=json.dumps({"soubory": files}).encode("utf-8"),
                                 headers={"x-api-key": key, "content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            url = json.loads(r.read().decode("utf-8"))["url"]
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8"))["error"]["message"]
        except Exception:
            msg = "HTTP %d" % e.code
        raise ValueError(msg)
    p = obchod.profil()
    p["web"] = url
    obchod.uloz_profil(p)
    return url


def _po_schvaleni(x):
    """Hook z prodej.rozhodnuti: schválený návrh typu „web“ se hned zveřejní."""
    adresa = (x.get("adresa") or "").strip()
    try:
        url = publikuj(adresa)
        prodej._set(x["id"], stav="odeslano", odeslano=prodej.time.strftime("%Y-%m-%d %H:%M"), url=url)
        return True, "Web je venku: %s" % url
    except Exception as e:
        prodej._set(x["id"], stav="ceka")
        return False, "Web se nepovedlo zveřejnit: %s" % str(e)[:200]


prodej.PO_SCHVALENI["web"] = _po_schvaleni


# ---------------------------------------------------------------------------------------- práce na webu
ROLE = """REŽIM STAVBA WEBU
Stavíš zákazníkovi web. Pracuj takhle:
1. Zjisti, co potřebuješ (profil, jeho pokyny; když chybí podstatné – co nabízí, pro koho, kontakt – zeptej se ask_user, nejvýš 3 otázky).
2. MÁ-LI ZÁKAZNÍK SVOU AI: web nech postavit ji nástrojem zeptej_se_ai. Napiš jí úplné zadání: jedna stránka index.html, vše v jednom souboru (CSS uvnitř <style>), BEZ JavaScriptu, moderní responzivní vzhled, česky, skutečné texty (žádné lorem ipsum), sekce podle oboru, jasná výzva k akci a kontakt. Ať vrátí celý kód v jednom bloku ```html.
   Kód pak ulož nástrojem uloz_web s z_odpovedi=true – NEPŘEPISUJ ho sám (šetří to tvůj mozek).
   NEMÁ-LI AI: napiš index.html sám a ulož ho uloz_web(obsah=…).
3. Podívej se na náhled (nahled_webu) a posuď ho jako zákazník. Co je špatně, pošli AI jako konkrétní opravu („vrať celý upravený kód“) a ulož znovu. Nejvýš 3 kola.
4. Když je hotovo, zavolej zverejnit_web s krátkou adresou (např. kavarna-brno) – web jde hned ven.
5. finish: jedna věta, co je hotové a co čeká na schválení."""

TOOLS = [cizi_ai.TOOL,
         {"name": "uloz_web", "description": "Uloží soubor webu do obchod/web/. z_odpovedi=true vezme kód z poslední odpovědi AI zákazníka.",
          "input_schema": {"type": "object", "properties": {
              "nazev": {"type": "string", "description": "index.html (výchozí), kontakt.html, styl.css"},
              "z_odpovedi": {"type": "boolean"}, "obsah": {"type": "string"}}}},
         {"name": "nahled_webu", "description": "Otevře uložený web v Safari a vrátí jeho text (jak ho uvidí návštěvník).",
          "input_schema": {"type": "object", "properties": {"nazev": {"type": "string"}}}},
         {"name": "zverejnit_web", "description": "Dá zveřejnění webu do fronty Ke schválení (zákazník schválí, pak jde web ven).",
          "input_schema": {"type": "object", "required": ["adresa"], "properties": {
              "adresa": {"type": "string", "description": "3–40 znaků, a-z, 0-9, pomlčka"}}}}]


class WebExtra:
    system = ROLE
    tools = TOOLS
    names = tuple(t["name"] for t in TOOLS)
    max_steps = 30

    def __init__(self, ai_profil):
        self.ai = ai_profil
        self.posledni = ""
        self.zapsano = True

    def handle(self, name, args, spider):
        args = args if isinstance(args, dict) else {}
        if name == "zeptej_se_ai":
            self.posledni = cizi_ai.zeptej(spider, args.get("zadani"), self.ai)
            kod = cizi_ai.kod_z_odpovedi(self.posledni)
            if kod:
                mimo = self.posledni.replace(kod, "[KÓD]")[:3000]
                return ("Odpověď AI zákazníka (kód webu má %d znaků – ulož ho uloz_web(z_odpovedi=true), nepřepisuj ho):\n%s"
                        % (len(kod), mimo))
            return "Odpověď AI zákazníka:\n" + self.posledni[:12000]
        if name == "uloz_web":
            obsah = cizi_ai.kod_z_odpovedi(self.posledni) if args.get("z_odpovedi") else args.get("obsah")
            if not obsah:
                return "Chyba: v poslední odpovědi AI není kód – požádej ji o celý kód v bloku ```html."
            rel = uloz(args.get("nazev") or "index.html", obsah)
            try:
                spider.stash("Web uložen: " + rel, "", "%d znaků" % len(obsah), kind="read")
            except Exception:
                pass
            return "Uloženo: %s (%d znaků)." % (rel, len(obsah))
        if name == "nahled_webu":
            nazev = args.get("nazev") or "index.html"
            if nazev not in soubory():
                return "Soubor %s ještě není." % nazev
            u = "file://" + P(nazev)
            ok, text = spider._in_safari(lambda sf: (sf.open(u), sf.text())[1])
            if not ok:
                spider.begin()
                spider.page.goto(u)
                text = spider.page.inner_text("body")
            return "NÁHLED %s (text, jak ho uvidí návštěvník):\n%s" % (nazev, " ".join(str(text or "").split())[:6000])
        if name == "zverejnit_web":
            adresa = str(args.get("adresa") or "").strip().lower()
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,38}[a-z0-9]", adresa):
                return "Chyba: adresa 3–40 znaků, jen a-z, 0-9 a pomlčka."
            if "index.html" not in soubory():
                return "Chyba: nejdřív ulož index.html."
            x = prodej.navrh({"typ": "web", "text": "Zveřejnit web (%s) na adrese …/w/%s/" % (", ".join(soubory()), adresa),
                              "komu": adresa, "adresa": adresa, "priloha": "obchod/web/index.html",
                              "proc": "Náhled si otevři: obchod/web/index.html"})
            if x.get("stav") in ("schvaleno", "odeslano"):    # smí sám → už se nahrál v navrh()
                veta = x.get("auto") or ""
                ok = x.get("stav") == "odeslano"
                prodej._ukaz(spider, veta)
                return veta + (" Ukonči práci (finish) s adresou webu." if ok else "")
            prodej._ukaz(spider, "Web čeká na schválení")
            return "Návrh %s čeká na schválení zákazníkem. Ukonči práci (finish)." % x["id"]
        return "Neznámý nástroj " + str(name)


def vytvor(client, spider, run_task, pokyny=""):
    p = obchod.profil()
    ai_p = p.get("ai") or {}
    pokyny = pokyny or p.get("pokyny_web") or ""
    ma_ai = bool(cizi_ai.ai(ai_p.get("id")))
    zadani = ("%s\n\nPOKYNY ZÁKAZNÍKA K WEBU: %s\n\nSOUBORY WEBU: %s\n\nAI ZÁKAZNÍKA: %s\n\n%s" % (
        obchod.profil_cs(), pokyny or "(žádné – vyjdi z profilu, a co chybí, zjisti)",
        ", ".join(soubory()) or "(zatím nic)",
        ("%s (režim %s) – stavbu nech na ní" % (cizi_ai.ai(ai_p["id"])[1], ai_p.get("rezim") or "sam")) if ma_ai else "nemá – web napiš sám",
        "Uprav stávající web podle pokynů." if pokyny.startswith("ÚPRAVA") else "Postav web."))
    res = run_task(client, spider, zadani, extra=WebExtra(ai_p))
    return {"answer": "### 🌐 Web\n" + str((res or {}).get("answer") or "") +
                      ("\n\nSoubory: `obchod/web/` (%s)" % ", ".join(soubory()) if soubory() else ""),
            "sources": (res or {}).get("sources") or []}
