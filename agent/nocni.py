# -*- coding: utf-8 -*-
"""
nocni.py – noční směna: tvor jako kontrolor sám vylepšuje své doupě.

Jedno kolo:
  1. PROHLÍDKA  – tvor si v prohlížeči otevře „dílnu“ (své doupě vedle návrhu), projde ho v několika
                  stavech a v DOM najde konkrétní vady (přetečení, oříznutý text, slabý kontrast, malé cíle…).
  2. ZADÁNÍ     – kontrolor (Claude přes API) podle PŘEDLOHY, nálezů a snímků vybere JEDNO vylepšení
                  a napíše zadání.
  3. PRÁCE      – stavitel (Claude přes API) upraví HTML návrhu (jen přesnou náhradou textu).
  4. KONTROLA   – pevná pravidla, smlouva s oknem (ohlášení, Enter → úkol, Stop, otázka, klíč, cizí text
                  zůstává textem, okno samo nic neposílá), DOM audit nesmí být horší a kontrolor porovná
                  snímky před a po.
  5. ROZHODNUTÍ – přijato → návrh je nový základ; jinak jedna oprava a pak se změna zahodí.

Běžící verze se nemění: návrh žije v dilna/den.html a majitel ho přijme příkazem „nasadit“ (nebo „zahodit“).
Mění se takhle jediná věc – jedna HTML stránka v okně bez sítě.  Žádný kód v Pythonu, žádná pravidla,
žádná oprávnění.  Co má tvor zlepšovat, říká PREDLOHA.md (majitel ji může přepsat).

Příkazy (píšou se do doupěte jako úkol):  noční směna [počet kol] · nasadit · zahodit · vrátit · zpráva
"""
import base64
import contextlib
import datetime
import difflib
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid

import den_ui

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = HERE                                   # kde leží PREDLOHA.md, den.html, dilna/ a zalohy/ (testy přepisují)


def _num(name, default, lo, hi):
    try:
        return max(lo, min(hi, float(os.getenv(name) or default)))
    except ValueError:
        return default


MAX_KOL = int(_num("NOC_KOL", 8, 1, 40))                    # nejvýš kol za směnu
MAX_HODIN = _num("NOC_HODIN", 8, 0.05, 14)                  # nejvýš hodin
MAX_TOKENU = int(_num("NOC_TOKENU", 3000000, 20000, 50000000))   # strop spotřeby API (vstup + výstup)
MAX_TAHU = 14                                               # nejvýš kroků stavitele na jedno zadání
FRAME = (400, 600)                                          # velikost okna v dílně
NARROW = (340, 420)                                         # nejmenší okno (jen audit)
RETRY = (5, 25, 90)                                         # pauzy (s) před dalším pokusem, když je API přetížené
STOP_NAMES = ("TaskStopped", "UserQuit", "BrowserClosed")   # výjimky agenta, které se nesmí spolknout

PREDLOHA_NAME = "PREDLOHA.md"
DEFAULT_PREDLOHA = """# Zlepšovací předloha tvora

Tohle je zadání pro noční směnu: na co se má tvor dívat a co zlepšovat.
Klidně ji přepiš – platí to, co je tady napsané.

## Co majitel chce (od nejdůležitějšího)
1. Tvor má být vidět, jak pracuje. Nic schovaného, žádné stání na místě.
2. Pracuje plynule a mluví málo. Krátké texty, žádné zbytečné řeči.
3. Doupě je krásné okno, ne terminál. Dobře se v něm čte i píše.
4. Všechno je jednoduché. Nic se nemusí vysvětlovat ani nastavovat.
5. Česky, lidsky, bez technických slov.

## Na co se v doupěti dívat
- Čitelnost: velikost písma, kontrast, řádkování, délka řádků.
- Co se nevejde: dlouhé názvy, dlouhé adresy, dlouhá slova, úzké okno.
- Pořádek: rozestupy, zarovnání, stejné věci vypadají stejně.
- Stavy: prázdné doupě, práce, otázka, odpověď, klíč, chyba. Každý musí být jasný na první pohled.
- Ovládání: je vidět, kam psát, co je Stop a co se právě děje.
- Pohyb: jemné animace, nic neposkakuje a nebliká.
- Texty: krátké, česky, bez překlepů.

## Jak vybírat
- Vždy JEDNA malá, konkrétní změna, která je vidět nebo jde změřit.
- Nejdřív vady nalezené v DOM (přetečení, oříznutý text, slabý kontrast), potom vzhled.
- Neopakuj, co je v deníku jako zamítnuté, pokud nemáš jiný postup.
- Když už není co zlepšit, skonči. Změna pro změnu je chyba.

## Co se nesmí
- Měnit, jak okno mluví s tvorem (zprávy, prvky #input, #send, #gear, #shop, pole pro klíč .key-i, karta Obchod).
- Cokoli načítat ze sítě, vkládat cizí text jako HTML, cokoli ukládat nebo sledovat.
- Měnit styl: doupě zůstává tmavé sklo se zelenou.
- Přidávat funkce, které majitel nechtěl.

## Nápady majitele
(sem si piš, co chceš zlepšit – vezmu to jako první)

## Deník
"""

# ---------------------------------------------------------------------------------------- příkazy
def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s).split())


def prikaz(task):
    """Je to příkaz noční směny?  → ("smena", kol | None) / ("nasadit", None) / … / None (běžný úkol).
    Bere jen krátké přesné tvary, ať nesebere běžný úkol, který ta slova jen obsahuje."""
    t = _norm(task)
    m = re.fullmatch(r"(?:nocni smena|nocni smenu|vylepsuj se|zlepsuj se|vylepsi se)(?: (\d{1,2}))?(?: kol\w*)?", t)
    if m:
        return ("smena", int(m.group(1)) if m.group(1) else None)
    for name, forms in (("nasadit", ("nasadit", "nasad", "nasad to", "nasadit doupe")),
                        ("zahodit", ("zahodit", "zahod", "zahod to", "zahodit navrh")),
                        ("vratit", ("vratit", "vrat doupe", "vratit doupe", "puvodni doupe", "tovarni doupe")),
                        ("zprava", ("zprava", "nocni zprava", "co jsi udelal v noci"))):
        if t in forms:
            return (name, None)
    return None


# ---------------------------------------------------------------------------------------- soubory
def P(*parts):
    return os.path.join(BASE, *parts)


def _read(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return default


def _write(path, data):
    """Zápis přes dočasný soubor: výpadek proudu uprostřed noci nenechá půlku souboru."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    if isinstance(data, bytes):
        with open(tmp, "wb") as f:
            f.write(data)
    else:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
    os.replace(tmp, path)


def zajisti_predlohu():
    """PREDLOHA.md vedle kódu (při prvním spuštění se vytvoří; majitelovu verzi nikdy nepřepíše)."""
    path = P(PREDLOHA_NAME)
    try:
        if not os.path.isfile(path):
            _write(path, DEFAULT_PREDLOHA)
    except Exception:
        pass
    return path


def predloha():
    return _read(zajisti_predlohu()) or DEFAULT_PREDLOHA


def zapis_do_deniku(line):
    try:
        text = predloha().rstrip("\n")
        if "## Deník" not in text:
            text += "\n\n## Deník"
        _write(P(PREDLOHA_NAME), text + "\n- " + " ".join(str(line).split())[:300] + "\n")
    except Exception:
        pass


def kandidat_path():
    return P("dilna", "den.html")


def nacti_kandidata():
    """Rozpracovaný návrh z dílny (když patří k téhle verzi tvora a projde pravidly), jinak None."""
    html = _read(kandidat_path())
    if not html or den_ui.base_of(html) != den_ui.factory_id() or den_ui.check_html(html):
        return None
    return den_ui.unstamp(html)


def _stamp():
    return time.strftime("%Y-%m-%d-%H%M%S")


# ---------------------------------------------------------------------------------------- dílna (stránka)
MIRROR_HTML = """<!doctype html><html lang="cs"><head><meta charset="utf-8"><title>Dílna tvora</title><style>
html,body{margin:0;min-height:100%;background:#0b0f14;color:#d8f5e6;font:14px -apple-system,system-ui,"Segoe UI",sans-serif}
#bar{padding:14px 24px 4px;font-weight:600}#faze{font-weight:400;opacity:.75;margin-left:12px}
#row{display:flex;flex-wrap:wrap;gap:26px;justify-content:center;padding:10px 20px 30px}
figure{margin:0}figcaption{opacity:.7;padding:0 2px 8px;font-size:12px;text-transform:uppercase;letter-spacing:.08em}
iframe{display:block;border:1px solid #1f3a34;border-radius:14px;background:#07090b;width:400px;height:600px}
</style></head><body><div id="bar">Dílna tvora<span id="faze"></span></div><div id="row">
<figure><figcaption>teď</figcaption><iframe name="ted" id="ted" title="teď"></iframe></figure>
<figure><figcaption>návrh</figcaption><iframe name="navrh" id="navrh" title="návrh"></iframe></figure>
</div></body></html>"""

AUDIT_JS = r"""() => {
  const out = [], seen = new Set(), W = innerWidth, H = innerHeight;
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > 0 && r.top < H; };
  const name = e => { let p = e.tagName.toLowerCase();
    if (e.id) p += '#' + e.id;
    else if (typeof e.className === 'string' && e.className.trim()) p += '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.');
    return p; };
  const where = e => { const a = [];
    for (let n = e; n && n.nodeType === 1 && n !== document.body && a.length < 3; n = n.parentElement) a.unshift(name(n));
    return a.join(' > '); };
  const add = (kind, e, detail) => { const w = where(e), k = kind + '|' + w;
    if (seen.has(k) || out.length >= 30) return; seen.add(k);
    const r = e.getBoundingClientRect();
    out.push({kind: kind, where: w, detail: detail,
              text: (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 60),
              x: Math.round(Math.min(W - 4, Math.max(4, r.left + r.width / 2))),
              y: Math.round(Math.min(H - 4, Math.max(4, r.top + r.height / 2)))}); };
  const rgba = s => { const m = /rgba?\(([^)]+)\)/.exec(s || ''); if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat);
    return p.length < 3 || p.some(isNaN) ? null : [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (top, base) => [0, 1, 2].map(i => top[i] * top[3] + base[i] * (1 - top[3])).concat([1]);
  const lum = c => { const a = [0, 1, 2].map(i => { const v = c[i] / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]; };
  const hasText = e => { for (const n of e.childNodes) if (n.nodeType === 3 && n.nodeValue.trim().length > 1) return true; return false; };
  const sideScroll = e => { for (let n = e.parentElement; n && n !== document.body; n = n.parentElement) {
    const o = getComputedStyle(n).overflowX; if (o === 'auto' || o === 'scroll') return true; } return false; };
  const root = document.documentElement;
  if (root.scrollWidth > W + 1) add('posuv-do-stran', document.body, 'celé okno jde posouvat do stran o ' + (root.scrollWidth - W) + ' px');
  if (root.scrollHeight > H + 1) add('okno-ujizdi', document.body, 'celé okno se posouvá o ' + (root.scrollHeight - H) + ' px (má se posouvat jen rozhovor)');
  const inp = document.getElementById('input');
  if (inp) { const r = inp.getBoundingClientRect(); if (r.width < 1 || r.left < -1 || r.right > W + 1 || r.top < -1 || r.bottom > H + 1) add('pole-neni-videt', inp, 'pole pro psaní není celé vidět'); }
  for (const e of document.body.querySelectorAll('*')) {
    if (!vis(e) || e.closest('[id^="__"]')) continue;     // cizí vrstvy (značky tvora) nejsou doupě
    const s = getComputedStyle(e), r = e.getBoundingClientRect();
    if (r.right > W + 1.5 && r.left < W && r.width <= W * 3 && (hasText(e) || e.matches('button,input,textarea,a')) && !sideScroll(e))
      add('pretece', e, 'sahá ' + Math.round(r.right - W) + ' px za pravý okraj okna');
    if (hasText(e)) {
      const fs = parseFloat(s.fontSize) || 0;
      if (fs && fs < 11) add('male-pismo', e, fs.toFixed(1) + ' px (má být aspoň 11)');
      const col = rgba(s.color);
      if (col) {
        let bg = [7, 9, 11, 1], op = 1; const chain = [];
        for (let n = e; n && n.nodeType === 1; n = n.parentElement) chain.unshift(n);
        for (const n of chain) { const cs = getComputedStyle(n), c = rgba(cs.backgroundColor);
          if (c && c[3] > 0) bg = over(c, bg); op *= parseFloat(cs.opacity); }
        if (op > 0.2) {
          const fg = over([col[0], col[1], col[2], col[3] * op], bg), a = lum(fg), b = lum(bg);
          const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), big = fs >= 18 || (fs >= 14 && parseInt(s.fontWeight, 10) >= 600);
          if (ratio < (big ? 3 : 4.5)) add('kontrast', e, 'poměr ' + ratio.toFixed(1) + ':1 (má být aspoň ' + (big ? '3' : '4,5') + ':1)');
        }
      }
      if (s.display !== 'inline' && e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 2) {
        if (s.overflowX === 'visible') add('text-pretika', e, 'obsah je o ' + (e.scrollWidth - e.clientWidth) + ' px širší než jeho rámeček');
        else if (s.textOverflow !== 'ellipsis' && (s.overflowX === 'hidden' || s.overflowX === 'clip')) add('oriznuty-text', e, 'text je oříznutý bez výpustky');
      }
    }
    if (e.matches('button, a[href], [role="button"], input, textarea, select, summary')) {
      if (r.width < 23.5 || r.height < 23.5) add('maly-cil', e, Math.round(r.width) + '×' + Math.round(r.height) + ' px (má být aspoň 24×24)');
      if (e.matches('button, [role="button"]') && !(e.innerText || '').trim() && !e.getAttribute('aria-label') && !e.getAttribute('title'))
        add('bez-popisku', e, 'tlačítko bez textu a bez popisku');
    }
  }
  return out;
}"""

WEIGHT = {"posuv-do-stran": 5, "pole-neni-videt": 5, "pretece": 5, "okno-ujizdi": 4, "text-pretika": 4,
          "oriznuty-text": 3, "kontrast": 2, "male-pismo": 2, "maly-cil": 2, "bez-popisku": 1}
KIND_CS = {"posuv-do-stran": "okno jde posouvat do stran", "pole-neni-videt": "pole pro psaní není vidět",
           "pretece": "přetéká přes okraj", "okno-ujizdi": "okno ujíždí", "text-pretika": "text přetéká",
           "oriznuty-text": "oříznutý text", "kontrast": "slabý kontrast", "male-pismo": "malé písmo",
           "maly-cil": "malé tlačítko", "bez-popisku": "tlačítko bez popisku"}
QUIET = ("ready", "pong", "log")              # co smí okno poslat samo od sebe


def sceny():
    """Stavy doupěte, ve kterých se prohlíží: (klíč, popis, povely pro okno)."""
    q = "Kolik nohou má pavouk a proč jich není šest?"
    notes = [{"cmd": "note", "kind": "found", "title": "Kolik nohou má pavouk? | ABC", "url": "https://www.abicko.cz/clanek/pavouk",
              "snippet": "Na rozdíl od hmyzu mají pavouci čtyři páry nohou."},
             {"cmd": "note", "kind": "found", "title": "Pavoukovci: stavba těla", "url": "https://priroda.cz/pavoukovci",
              "snippet": "Stavba těla pavoukovců se od hmyzu liší v několika věcech."},
             {"cmd": "note", "kind": "read", "title": "Pavouci – Wikipedie", "url": "https://cs.wikipedia.org/wiki/Pavouci",
              "snippet": "Pavouci jsou řád členovců z třídy pavoukovců. Na hlavohrudi nesou čtyři páry kráčivých končetin."}]
    start = [{"cmd": "user", "text": q}, {"cmd": "busy", "on": True}]
    answer = ("## Pavouk má osm nohou\n\nPavouci patří mezi **pavoukovce**, ne mezi hmyz. Na hlavohrudi nesou "
              "*čtyři páry* kráčivých nohou.\n\n- hmyz: 3 páry nohou, tykadla, často křídla\n"
              "- pavouci: 4 páry nohou, klepítka a makadla\n\nPodrobnosti najdeš na [Wikipedii](https://cs.wikipedia.org/wiki/Pavouci).")
    src = [{"title": "Pavouci – Wikipedie", "url": "https://cs.wikipedia.org/wiki/Pavouci"},
           {"title": "Kolik nohou má pavouk?", "url": "https://www.abicko.cz/clanek/pavouk"}]
    longw = "Nejneobhospodařovávatelnějšími" * 3
    return [
        ("prazdne", "prázdné doupě", []),
        ("prace", "při práci", start + [{"cmd": "status", "text": "Čtu: Pavouci – Wikipedie"}] + notes),
        ("otazka", "otázka tvora", start + notes[:1] + [{"cmd": "ask", "id": "q1",
                                                          "question": "Chceš jen stručnou odpověď, nebo i vysvětlení, jak se pavouci liší od hmyzu?"}]),
        ("odpoved", "hotová odpověď", start + notes + [{"cmd": "answer", "text": answer, "sources": src},
                                                       {"cmd": "busy", "on": False}, {"cmd": "status", "text": "Hotovo ✅"}]),
        ("klic", "vložení klíče", [{"cmd": "need_key", "error": "401 – špatný klíč"}]),
        ("obchod", "karta Obchod", [{"cmd": "biz", "profile": {"web": "https://muj-web.cz", "about": "Stříhám videa a dělám šablony",
                                                              "apps": [{"id": "gumroad", "name": "Gumroad", "ok": True},
                                                                       {"id": "shopify", "name": "Shopify", "ok": False},
                                                                       {"id": "etsy", "name": "Etsy", "ok": False},
                                                                       {"id": "instagram", "name": "Instagram", "ok": False},
                                                                       {"id": "tiktok", "name": "TikTok", "ok": False}]}}]),
        ("chyba", "chyba", start + [{"cmd": "answer", "text": "⚠️ Stránka se nenačetla, zkus to prosím znovu.", "sources": []},
                                    {"cmd": "busy", "on": False}]),
        ("dlouhe", "dlouhé texty", [{"cmd": "user", "text": "Najdi mi prosím " + longw + " a k tomu ještě všechno, co se dá zjistit o tom, "
                                                             "jak dlouhá slova a adresy zalamovat v úzkém okně, ať nic nepřetéká."},
                                    {"cmd": "busy", "on": True},
                                    {"cmd": "status", "text": "Čtu: " + "Velmi dlouhý název stránky, který se do řádku určitě nevejde " * 2},
                                    {"cmd": "note", "kind": "read", "title": "Velmi dlouhý název stránky, který se do jednoho řádku určitě nevejde – " + longw,
                                     "url": "https://www.velmi-dlouha-adresa-webu-bez-mezer.example.cz/cesta/ktera/nikdy/nekonci/" + "x" * 60,
                                     "snippet": longw + " " + "a ještě delší úryvek textu. " * 4},
                                    {"cmd": "answer", "text": "Tady je " + longw + ".\n\n| sloupec | druhý sloupec | třetí |\n|---|---|---|\n| a | b | c |\n\n"
                                                              "`" + "kod_bez_mezer_" * 6 + "`", "sources": src * 3},
                                    {"cmd": "busy", "on": False}]),
    ]


class Zrcadlo:
    """Stránka v prohlížeči tvora: jeho doupě („teď“) vedle návrhu, obojí v rámečku velikosti okna."""

    def __init__(self, page):
        self.page = page
        self.problems = []
        self._handlers = []

    def open(self):
        p = self.page
        p.set_content(MIRROR_HTML, wait_until="domcontentloaded")
        try:
            p.emulate_media(reduced_motion="reduce")       # snímky a měření v klidu, ne uprostřed animace
        except Exception:
            pass

        def on_console(m):
            try:
                if m.type == "error":
                    self.problems.append("chyba v okně: " + str(m.text)[:200])
            except Exception:
                pass

        def on_error(e):
            self.problems.append("chyba skriptu: " + str(e)[:200])

        def on_request(r):
            try:
                if not str(r.url).startswith(("data:", "about:", "blob:")):
                    self.problems.append("okno něco načítá ze sítě: " + str(r.url)[:120])
            except Exception:
                pass
        for ev, fn in (("console", on_console), ("pageerror", on_error), ("request", on_request)):
            p.on(ev, fn)
            self._handlers.append((ev, fn))

    def close(self):
        for ev, fn in self._handlers:
            try:
                self.page.remove_listener(ev, fn)
            except Exception:
                pass
        self._handlers = []
        try:
            self.page.emulate_media(reduced_motion=None)
        except Exception:
            pass

    def faze(self, text):
        try:
            self.page.evaluate("t => { const e = document.getElementById('faze'); if (e) e.textContent = t; }", " · " + text)
        except Exception:
            pass

    def frame(self, name):
        f = self.page.frame(name=name)
        if f is None:
            raise RuntimeError("dílna nemá rámeček " + name)
        return f

    def size(self, name, w, h):
        self.page.evaluate("([n, w, h]) => { const f = document.getElementById(n); f.style.width = w + 'px'; f.style.height = h + 'px'; }",
                           [name, w, h])

    def load(self, name, html, timeout=5.0):
        """Nahraje stránku do rámečku a počká, až se ohlásí ({ready:true}).  False = neohlásila se."""
        self.page.evaluate("([n, h]) => { document.getElementById(n).srcdoc = h; }", [name, html])
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if self.frame(name).evaluate("() => !!(window.den && window.__denOut && window.__denOut.some(m => m && m.ready))"):
                    return True
            except Exception:
                pass                                       # rámeček se právě přepisuje
            time.sleep(0.05)
        return False

    def send(self, name, *msgs):
        fr = self.frame(name)
        for m in msgs:
            if fr.evaluate("m => window.den.handle(m)", m) is not True:
                raise RuntimeError("okno nepřijalo povel „%s“" % m.get("cmd"))

    def take(self, name):
        try:
            return self.frame(name).evaluate("() => (window.__denOut || []).splice(0)") or []
        except Exception:
            return []

    def audit(self, name):
        return self.frame(name).evaluate(AUDIT_JS) or []

    def shot(self, name):
        return self.page.locator("#" + name).screenshot(animations="disabled", timeout=8000)

    def rect(self, name):
        return self.page.evaluate("n => { const r = document.getElementById(n).getBoundingClientRect(); return {x: r.left, y: r.top}; }", name)

    # --- prohlídka ---------------------------------------------------------------------------------
    def projdi(self, name, html, stop=None, on_scene=None):
        """Všechny stavy v jednom rámečku.  → {"sceny": {klíč: {"vady": [...], "png": bytes}}, "problemy": [...]}"""
        res = {"sceny": {}, "problemy": []}
        for key, label, cmds in sceny():
            if stop:
                stop()
            mark = len(self.problems)
            self.size(name, *FRAME)
            if not self.load(name, html):
                res["problemy"].append("okno se ve stavu „%s“ neohlásilo" % label)
                continue
            self.take(name)
            try:
                self.send(name, *cmds)
            except Exception as e:
                res["problemy"].append("stav „%s“: povel shodil okno (%s)" % (label, str(e)[:120]))
            time.sleep(0.3)
            vady = [dict(v, sirka=FRAME[0]) for v in self.audit(name)]
            png = self.shot(name)
            if on_scene:
                on_scene(key, label, vady)
            self.size(name, *NARROW)
            time.sleep(0.15)
            known = {(v["kind"], v["where"]) for v in vady}
            vady += [dict(v, sirka=NARROW[0]) for v in self.audit(name) if (v["kind"], v["where"]) not in known]
            self.size(name, *FRAME)
            for m in self.take(name):
                if not (isinstance(m, dict) and any(k in m for k in QUIET)):
                    res["problemy"].append("okno ve stavu „%s“ samo poslalo: %s" % (label, str(m)[:100]))
            res["problemy"] += self.problems[mark:]
            res["sceny"][key] = {"popis": label, "vady": vady, "png": png}
        return res

    # --- smlouva s oknem ---------------------------------------------------------------------------
    def smlouva(self, name, html):
        """Chová se stránka k tvorovi pořád stejně?  → seznam porušení (prázdný = v pořádku)."""
        bad = []
        mark = len(self.problems)
        fr = lambda: self.frame(name)                      # noqa: E731

        def fresh(*cmds):
            if not self.load(name, html):
                raise RuntimeError("okno se neohlásilo")
            self.take(name)
            if cmds:
                self.send(name, *cmds)

        def step(label, fn):
            try:
                why = fn()
                if why:
                    bad.append("%s: %s" % (label, why))
            except Exception as e:
                bad.append("%s: %s" % (label, " ".join(str(e).split())[:160]))

        def t_ping():
            fresh({"cmd": "ping"})
            return None if {"pong": True} in self.take(name) else "okno neodpovědělo na ping"

        def t_task():
            fresh()
            fr().locator("#input").fill("Ahoj tvore", timeout=3000)
            fr().locator("#input").press("Enter", timeout=3000)
            out = self.take(name)
            return None if out == [{"task": "Ahoj tvore"}] else "Enter má poslat právě jeden úkol, poslalo se %s" % str(out)[:120]

        def t_stop():
            fresh({"cmd": "user", "text": "úkol"}, {"cmd": "busy", "on": True})
            fr().locator("#send").click(timeout=3000)
            out = self.take(name)
            return None if out == [{"stop": True}] else "tlačítko při práci má poslat Stop, poslalo se %s" % str(out)[:120]

        def t_ask():
            fresh({"cmd": "user", "text": "úkol"}, {"cmd": "busy", "on": True}, {"cmd": "ask", "id": "q7", "question": "Kterou?"})
            fr().locator("#input").fill("Tu druhou", timeout=3000)
            fr().locator("#input").press("Enter", timeout=3000)
            out = self.take(name)
            return None if out == [{"reply": "q7", "text": "Tu druhou"}] else "odpověď na otázku se neposlala správně: %s" % str(out)[:120]

        def t_key():
            fresh({"cmd": "need_key"})
            fr().locator(".key-i").fill("sk-ant-zkouska", timeout=3000)
            fr().locator(".key-i").press("Enter", timeout=3000)
            out = self.take(name)
            return None if out == [{"key": "sk-ant-zkouska"}] else "klíč se neposlal správně"

        def t_gear():
            fresh()
            fr().locator("#gear").click(timeout=3000)
            return None if self.take(name) == [{"settings": True}] else "ozubené kolo neotevírá nastavení"

        def t_text():
            evil = '<img src=x onerror="window.__pwn=1"><script>window.__pwn=2</script><b onclick="window.__pwn=3">x</b>'
            fresh({"cmd": "user", "text": evil}, {"cmd": "busy", "on": True}, {"cmd": "status", "text": evil},
                  {"cmd": "note", "title": evil, "url": "https://example.cz/", "snippet": evil},
                  {"cmd": "ask", "id": 1, "question": evil}, {"cmd": "ask_close"},
                  {"cmd": "answer", "text": evil + "\n\n[odkaz](javascript:window.__pwn=4)", "sources": [{"title": evil, "url": "javascript:window.__pwn=5"}]},
                  {"cmd": "busy", "on": False})
            time.sleep(0.25)
            got = fr().evaluate("() => [window.__pwn === undefined, document.querySelectorAll('img[src=\"x\"], b[onclick], a[href^=\"javascript\"]').length]")
            return None if got == [True, 0] else "cizí text se dostal do stránky jako HTML"

        def t_biz():
            fresh()
            fr().locator("#shop").click(timeout=3000)
            if self.take(name) != [{"biz": {"open": True}}]:
                return "tlačítko Obchod si nevyžádalo kartu"
            self.send(name, {"cmd": "biz", "profile": {"web": "", "about": "", "apps": [{"id": "gumroad", "name": "Gumroad", "ok": False}]}})
            fr().locator(".biz .biz-i").first.fill("muj-web.cz", timeout=3000)
            fr().locator(".biz .biz-app").first.click(timeout=3000)
            fr().locator(".biz .biz-go").click(timeout=3000)
            out = self.take(name)
            want = [{"biz": {"web": "muj-web.cz", "about": "", "connect": "gumroad"}}, {"biz": {"web": "muj-web.cz", "about": "", "start": True}}]
            return None if out == want else "karta Obchod neposlala, co měla: %s" % str(out)[:160]

        for label, fn in (("ohlášení", t_ping), ("úkol", t_task), ("Stop", t_stop), ("otázka", t_ask), ("klíč", t_key),
                          ("nastavení", t_gear), ("obchod", t_biz), ("cizí text", t_text)):
            step(label, fn)
        bad += self.problems[mark:]
        return bad


def skore(res):
    return sum(WEIGHT.get(v["kind"], 1) for s in res["sceny"].values() for v in s["vady"])


def vady_set(res):
    return {(k, v["kind"], v["where"]) for k, s in res["sceny"].items() for v in s["vady"]}


def vady_text(res, limit=40):
    lines = []
    for key, s in res["sceny"].items():
        for v in s["vady"]:
            lines.append("- [%s] %s: %s – %s%s%s" % (key, KIND_CS.get(v["kind"], v["kind"]), v["where"], v["detail"],
                                                    (" („%s“)" % v["text"]) if v.get("text") else "",
                                                    " [jen v úzkém okně %d px]" % v["sirka"] if v.get("sirka") == NARROW[0] else ""))
    return "\n".join(lines[:limit]) or "(žádné vady nenalezeny)"


# ---------------------------------------------------------------------------------------- Claude (API)
KONTROLOR_SYS = """Jsi tvor – osmichapadlový pomocník na Macu – a v noční směně vylepšuješ své vlastní okno „Doupě“.
Teď jsi KONTROLOR: díváš se na snímky doupěte v několika stavech a na vady, které jsi našel v DOM.
Podle předlohy majitele vyber JEDNO vylepšení a napiš zadání pro stavitele (jiný Claude, který upraví HTML/CSS/JS té stránky).
Zadání musí být konkrétní a malé: co přesně změnit, kde (prvek, stav), a podle čeho se pozná, že je hotovo.
Stavitel nevidí snímky ani předlohu – napiš mu všechno, co potřebuje.
Zavolej nástroj „zadani“. Když už nic nestojí za změnu, zavolej „hotovo“. Nepiš žádný jiný text."""

STAVITEL_SYS = """Jsi STAVITEL. Upravuješ jednu HTML stránku – okno „Doupě“ (HTML, CSS a JS v jednom souboru), ve kterém si majitel píše s tvorem.
Dostaneš celý soubor a zadání od kontrolora. Udělej jen to, co zadání říká: malou, čistou změnu.

Pravidla, která se kontrolují strojově (porušení = změna se zahodí):
- Nesmí se změnit, jak stránka mluví s tvorem: window.den.handle, zprávy posílané funkcí post(), prvky #input, #send, #gear, #shop, pole pro klíč .key-i a karta Obchod (.biz, .biz-i, .biz-app, .biz-go). Nepřidávej žádné nové volání post().
- Řádek <meta http-equiv="Content-Security-Policy" …> musí zůstat přesně tak, jak je.
- Nic ze sítě: žádné src=, url(), @import, odkazy na http(s), <link>, <iframe>, <img>, fetch a podobně.
- Cizí text jen jako text (textContent, textové uzly) – žádné innerHTML ani jeho obdoby.
- Žádné ukládání (localStorage, cookies). Texty česky. Styl zůstává tmavé sklo se zelenou.
- Stránka musí fungovat i v okně širokém 340 px a nesmí hlásit chyby v konzoli.

Pracuj nástrojem „uprav“: přesná náhrada textu, „old“ musí být v souboru právě jednou (včetně mezer a odsazení). Klidně ho použij víckrát.
Až je hotovo, zavolej „hotovo“ se shrnutím jednou větou. Nepiš žádný jiný text."""

VERDIKT_SYS = """Jsi tvor v roli KONTROLORA. Stavitel upravil tvé okno „Doupě“ podle zadání. Porovnej snímky PŘED a PO.
Buď přísný: když rozdíl není vidět, zadání není splněné, nebo se něco zhoršilo (čitelnost, zarovnání, něco zmizelo, něco přetéká), není to lepší.
Když se na pohled nic nezměnilo, ale zadání bylo o vadě v DOM a bodů za vady ubylo, lepší to je.
Zavolej nástroj „verdikt“. Nepiš žádný jiný text."""

T_ZADANI = {"name": "zadani", "description": "Jedno vylepšení doupěte pro stavitele.",
            "input_schema": {"type": "object", "required": ["nazev", "proc", "zadani"], "properties": {
                "nazev": {"type": "string", "description": "Krátký název změny česky (do 70 znaků)."},
                "proc": {"type": "string", "description": "Jedna věta: co tím majitel získá."},
                "zadani": {"type": "string", "description": "Přesné zadání pro stavitele: co změnit, kde, jak poznat, že je hotovo."},
                "stavy": {"type": "array", "items": {"type": "string"},
                          "description": "Klíče 1–3 stavů, na kterých bude změna nejlíp vidět (např. odpoved, prace)."}}}}
T_HOTOVO_K = {"name": "hotovo", "description": "Už není co zlepšovat.",
              "input_schema": {"type": "object", "required": ["duvod"], "properties": {"duvod": {"type": "string"}}}}
T_UPRAV = {"name": "uprav", "description": "Nahradí v souboru přesný text „old“ textem „new“. „old“ musí být v souboru právě jednou.",
           "input_schema": {"type": "object", "required": ["old", "new"],
                            "properties": {"old": {"type": "string"}, "new": {"type": "string"}}}}
T_HOTOVO_S = {"name": "hotovo", "description": "Změna je hotová.",
              "input_schema": {"type": "object", "required": ["shrnuti"], "properties": {"shrnuti": {"type": "string"}}}}
T_VERDIKT = {"name": "verdikt", "description": "Je stav PO lepší než PŘED?",
             "input_schema": {"type": "object", "required": ["lepsi", "duvod"],
                              "properties": {"lepsi": {"type": "boolean"}, "duvod": {"type": "string", "description": "Jedna věta česky."}}}}


def _img(png):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode("ascii")}}


def _uses(resp):
    return [b for b in (getattr(resp, "content", None) or []) if getattr(b, "type", "") == "tool_use"]


def _is_stop(e):
    return type(e).__name__ in STOP_NAMES


class Konec(Exception):
    """Směna končí (rozpočet, čas, opakované chyby) – s důvodem pro majitele."""


class Smena:
    def __init__(self, client, spider, model, kol=None):
        self.client, self.spider, self.model = client, spider, model
        self.kol_max = max(1, min(40, int(kol))) if kol else MAX_KOL
        self.t0 = time.monotonic()
        self.tokeny = 0
        self.kola = []                         # záznamy kol (pro zprávu)
        self.duvod = ""
        self.stamp = _stamp()
        self.ted = den_ui.current_html(BASE)[0]            # co majitel vidí teď
        self.kandidat = nacti_kandidata() or self.ted      # rozpracovaný návrh z minulé noci, jinak dnešní doupě
        self.start = self.kandidat
        self.Z = None
        self._cache = None                     # (html, výsledek prohlídky) – přijatý návrh se neprohlíží dvakrát
        self._awake = None

    # --- drobnosti ---------------------------------------------------------------------------------
    def check(self):
        self.spider.check_quit()               # Stop / Esc / konec aplikace → výjimka agenta
        if self.tokeny >= MAX_TOKENU:
            raise Konec("došel rozpočet (%s)" % tokeny_cs(self.tokeny))
        if time.monotonic() - self.t0 > MAX_HODIN * 3600:
            raise Konec("vypršel čas (%g h)" % MAX_HODIN)
        do = getattr(self, "do_okna", None)            # plánovaný běh: konec povoleného nočního okna
        if do is not None and time.time() >= do:
            raise Konec("skončilo povolené noční okno")

    def stav(self, text):
        try:
            self.spider.overlay.status(("Noční směna · " + text)[:200])
            if self.Z:
                self.Z.faze(text)
        except Exception:
            pass

    def karta(self, title, snippet="", kind="found"):
        try:
            self.spider.stash(title, "", snippet, kind=kind)
        except Exception:
            pass

    def ukaz(self, name, vada):
        """Tvor ťukne chapadlem na místo vady v dílně (jen ukázání – nic se tím nemačká)."""
        try:
            r = self.Z.rect(name)
            sx, sy = self.spider.to_screen(r["x"] + vada["x"], r["y"] + vada["y"])
            self.spider.overlay.click(sx, sy, cmd="tap")
        except Exception as e:
            if _is_stop(e):
                raise

    def api(self, **kw):
        """Jedno volání Clauda; přetížení a výpadky sítě se zkouší znovu (noc je dlouhá)."""
        self.check()
        for pause in tuple(RETRY) + (None,):
            try:
                self.spider.thinking(True)
                try:
                    r = self.client.messages.create(model=self.model, **kw)
                finally:
                    self.spider.thinking(False)
                u = getattr(r, "usage", None)
                for f in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                    self.tokeny += int(getattr(u, f, 0) or 0)
                return r
            except Exception as e:
                if _is_stop(e):
                    raise
                code = getattr(e, "status_code", None)
                name = type(e).__name__
                flaky = code in (408, 409, 429, 500, 502, 503, 504, 529) or any(
                    k in name for k in ("Connection", "Timeout", "Overloaded", "RateLimit", "InternalServer"))
                if not flaky or pause is None:
                    raise
                end = time.monotonic() + pause
                while time.monotonic() < end:
                    self.spider.check_quit()
                    time.sleep(0.25)

    # --- 1 + 2: prohlídka a zadání ---------------------------------------------------------------
    def prohlidka(self, html, ukazuj=False):
        if self._cache and self._cache[0] == html:
            return self._cache[1]
        shown = []

        def on_scene(key, label, vady):
            self.stav("prohlížím: " + label)
            if ukazuj:
                for v in vady:
                    if len(shown) < 3 and (v["kind"], v["where"]) not in shown:
                        shown.append((v["kind"], v["where"]))
                        self.ukaz("navrh", v)
                        self.karta("Nález: " + KIND_CS.get(v["kind"], v["kind"]), "%s – %s" % (v["where"], v["detail"]))
        res = self.Z.projdi("navrh", html, stop=self.spider.check_quit, on_scene=on_scene)
        self._cache = (html, res)
        return res

    def kontrolor(self, res):
        denik = [e["zapis"] for e in self.kola]
        head, _, tail = predloha().partition("## Deník")
        old = [ln for ln in tail.splitlines() if ln.strip().startswith("-") and ln.strip()[2:] not in denik][-30:]
        content = [{"type": "text", "text":
                    "PŘEDLOHA MAJITELE:\n" + head.strip()[:5000] +
                    "\n\nDENÍK Z MINULÝCH NOCÍ (✓ přijato, ✗ zamítnuto):\n" + ("\n".join(old) or "(prázdný)") +
                    "\n\nDNES UŽ PROBĚHLO:\n" + ("\n".join("- " + d for d in denik) or "(nic)") +
                    "\n\nVADY NALEZENÉ V DOM (stav, druh, prvek, podrobnost):\n" + vady_text(res) +
                    "\n\nNásledují snímky doupěte. Klíče stavů: " + ", ".join("%s = %s" % (k, s["popis"]) for k, s in res["sceny"].items())}]
        for key, s in res["sceny"].items():
            content += [{"type": "text", "text": "Stav „%s“ (%s):" % (key, s["popis"])}, _img(s["png"])]
        r = self.api(system=KONTROLOR_SYS, max_tokens=1500, tools=[T_ZADANI, T_HOTOVO_K], tool_choice={"type": "any"},
                     messages=[{"role": "user", "content": content}])
        for b in _uses(r):
            inp = b.input if isinstance(b.input, dict) else {}
            if b.name == "zadani" and str(inp.get("zadani") or "").strip():
                stavy = [s for s in (inp.get("stavy") or []) if s in res["sceny"]][:3]
                return {"nazev": " ".join(str(inp.get("nazev") or "Vylepšení doupěte").split())[:70],
                        "proc": " ".join(str(inp.get("proc") or "").split())[:240],
                        "zadani": str(inp["zadani"]).strip()[:4000], "stavy": stavy or ["odpoved", "prace"]}
            if b.name == "hotovo":
                raise Konec("už nevidím nic, co by stálo za změnu (%s)" % " ".join(str(inp.get("duvod") or "").split())[:160])
        raise Konec("kontrolor nedal žádné zadání")

    # --- 3: práce ------------------------------------------------------------------------------------
    def stavitel(self, base, z, vady=None):
        html = base
        ask = "ZADÁNÍ OD KONTROLORA – %s\n\n%s" % (z["nazev"], z["zadani"])
        if vady:
            ask += "\n\nMinulý pokus o tohle zadání NEPROŠEL kontrolou:\n" + "\n".join("- " + v for v in vady[:8]) + \
                   "\nUdělej to znovu a líp (soubor je zase v původním stavu)."
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": "Soubor den.html:\n\n" + base, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": ask}]}]
        for _ in range(MAX_TAHU):
            r = self.api(system=STAVITEL_SYS, max_tokens=8000, tools=[T_UPRAV, T_HOTOVO_S], tool_choice={"type": "any"}, messages=msgs)
            uses = _uses(r)
            if not uses:
                break
            msgs.append({"role": "assistant", "content": r.content})
            results, done = [], None
            for b in uses:
                inp = b.input if isinstance(b.input, dict) else {}
                if b.name == "uprav":
                    old, new = str(inp.get("old") or ""), str(inp.get("new") or "")
                    n = html.count(old) if old else 0
                    if n == 1:
                        html, out = html.replace(old, new, 1), "OK"
                    elif n == 0:
                        out = "CHYBA: text „old“ v souboru není (musí sedět přesně, včetně mezer). Nic se nezměnilo."
                    else:
                        out = "CHYBA: text „old“ je v souboru %d×. Přidej kus okolí, ať je jednoznačný. Nic se nezměnilo." % n
                elif b.name == "hotovo":
                    done, out = " ".join(str(inp.get("shrnuti") or "").split())[:300], "OK"
                else:
                    out = "CHYBA: neznámý nástroj."
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
            msgs.append({"role": "user", "content": results})
            if done is not None:
                return html, done
        return html, ""

    # --- 4: kontrola ---------------------------------------------------------------------------------
    def zkontroluj(self, base, html, pred, z):
        """→ (důvody zamítnutí – prázdné = přijato, výsledek prohlídky nového návrhu | None, slovo kontrolora)"""
        if html == base:
            return ["stavitel v souboru nic nezměnil"], None, ""
        bad = den_ui.check_html(html)
        if bad:
            return bad, None, ""
        self.stav("zkouším, jestli okno pořád poslouchá")
        bad = self.Z.smlouva("navrh", html)
        if bad:
            return bad, None, ""
        self.stav("prohlížím návrh")
        po = self.Z.projdi("navrh", html, stop=self.spider.check_quit)
        if po["problemy"]:
            return po["problemy"][:6], po, ""
        nove = sorted(vady_set(po) - vady_set(pred))
        if skore(po) > skore(pred):
            return ["přibyly vady v DOM: " + "; ".join("%s – %s (%s)" % (k, KIND_CS.get(kind, kind), w) for k, kind, w in nove[:5])], po, ""
        zmena = [k for k in po["sceny"] if k in pred["sceny"] and po["sceny"][k]["png"] != pred["sceny"][k]["png"]]
        if not zmena:
            if skore(po) < skore(pred):
                return [], po, "vad v DOM ubylo (na pohled se nic nezměnilo)"
            return ["na snímcích není žádná změna"], po, ""
        stavy = [s for s in z["stavy"] if s in zmena] or zmena[:2]
        self.stav("porovnávám před a po")
        try:                                               # „teď“ vlevo ukáže stav před změnou
            cmds = dict((k, c) for k, _, c in sceny())[stavy[0]]
            self.Z.load("ted", base)
            self.Z.send("ted", *cmds)
        except Exception as e:
            if _is_stop(e):
                raise
        content = [{"type": "text", "text": "ZADÁNÍ – %s\n%s\n\nVad v DOM před: %d bodů, po: %d bodů (méně je lépe)." %
                    (z["nazev"], z["zadani"], skore(pred), skore(po))}]
        for k in stavy[:3]:
            content += [{"type": "text", "text": "PŘED – stav „%s“:" % pred["sceny"][k]["popis"]}, _img(pred["sceny"][k]["png"]),
                        {"type": "text", "text": "PO – stav „%s“:" % po["sceny"][k]["popis"]}, _img(po["sceny"][k]["png"])]
        r = self.api(system=VERDIKT_SYS, max_tokens=600, tools=[T_VERDIKT], tool_choice={"type": "any"},
                     messages=[{"role": "user", "content": content}])
        for b in _uses(r):
            inp = b.input if isinstance(b.input, dict) else {}
            if b.name == "verdikt":
                why = " ".join(str(inp.get("duvod") or "").split())[:240]
                return ([] if inp.get("lepsi") is True else ["kontrolor: " + (why or "není to lepší")]), po, why
        return ["kontrolor nedal verdikt"], po, ""

    # --- jedno kolo ----------------------------------------------------------------------------------
    def kolo(self, n):
        self.check()
        self.spider.begin()
        if self.Z is None or self.Z.page is not self.spider.page:
            self.Z = Zrcadlo(self.spider.page)
            self.Z.open()
            self.spider._offset_dirty = True
            self.Z.load("ted", self.ted)
        base = self.kandidat
        self.stav("kolo %d z %d · prohlížím doupě" % (n, self.kol_max))
        try:
            self.spider.say("Prohlížím své doupě…")
        except Exception as e:
            if _is_stop(e):
                raise
        pred = self.prohlidka(base, ukazuj=True)
        self.stav("kolo %d · vybírám, co zlepšit" % n)
        z = self.kontrolor(pred)
        self.karta("Zadání pro Claude: " + z["nazev"], z["zadani"], kind="read")
        rec = {"n": n, "nazev": z["nazev"], "proc": z["proc"], "zadani": z["zadani"], "ok": False, "duvod": "", "shrnuti": "",
               "dir": "%s-%02d" % (self.stamp, n), "stavy": []}
        vady, po, html, slovo = None, None, base, ""
        for pokus in (1, 2):
            self.stav("kolo %d · Claude pracuje%s" % (n, " (oprava)" if pokus == 2 else ""))
            html, rec["shrnuti"] = self.stavitel(base, z, vady)
            vady, po, slovo = self.zkontroluj(base, html, pred, z)
            if not vady:
                break
        rec["ok"] = not vady
        rec["duvod"] = slovo if rec["ok"] else "; ".join(vady[:3])[:400]
        self.uloz_kolo(rec, base, html, pred, po, z)
        if rec["ok"]:
            self.kandidat = html
            self._cache = (html, po)
            _write(kandidat_path(), den_ui.stamp(html))
            rec["zapis"] = "%s ✓ %s" % (time.strftime("%d. %m. %Y"), z["nazev"])
            self.karta("✓ Přijato: " + z["nazev"], rec["shrnuti"] or rec["duvod"], kind="read")
            try:
                self.spider.mood("happy")
            except Exception:
                pass
        else:
            rec["zapis"] = "%s ✗ %s – %s" % (time.strftime("%d. %m. %Y"), z["nazev"], rec["duvod"][:160])
            self.karta("✗ Zamítnuto: " + z["nazev"], rec["duvod"])
            try:
                self.Z.load("navrh", base)
            except Exception:
                pass
        zapis_do_deniku(rec["zapis"])
        self.kola.append(rec)
        self.zprava()
        return rec

    def uloz_kolo(self, rec, base, html, pred, po, z):
        try:
            d = P("dilna", "kola", rec["dir"])
            _write(os.path.join(d, "zadani.md"), "# %s\n\n%s\n\n%s\n\nShrnutí stavitele: %s\nVýsledek: %s\n" % (
                z["nazev"], z["proc"], z["zadani"], rec["shrnuti"] or "–", ("přijato – " if rec["ok"] else "zamítnuto – ") + rec["duvod"]))
            diff = "".join(difflib.unified_diff(base.splitlines(True), html.splitlines(True), "pred/den.html", "po/den.html", n=2))
            _write(os.path.join(d, "zmena.diff"), diff or "(beze změny)\n")
            if po:
                for k in [s for s in z["stavy"] if s in po["sceny"] and s in pred["sceny"]][:2]:
                    _write(os.path.join(d, "pred-%s.png" % k), pred["sceny"][k]["png"])
                    _write(os.path.join(d, "po-%s.png" % k), po["sceny"][k]["png"])
                    rec["stavy"].append(k)
        except Exception:
            pass

    # --- zpráva --------------------------------------------------------------------------------------
    def shrnuti(self):
        ok = [r for r in self.kola if r["ok"]]
        ne = [r for r in self.kola if not r["ok"]]
        mins = int((time.monotonic() - self.t0) / 60)
        cas = ("%d h %d min" % divmod(mins, 60)) if mins >= 60 else "%d min" % max(1, mins)
        lines = ["### Noční směna – " + ("zastavena" if self.duvod == "zastavil jsi mě" else "hotovo"),
                 "Kol: %d · přijato %d · zamítnuto %d · %s · %s" % (len(self.kola), len(ok), len(ne), cas, tokeny_cs(self.tokeny))]
        if self.duvod:
            lines.append("Skončil jsem, protože " + self.duvod + ".")
        if ok:
            lines += ["", "**Přijato**"] + ["- %s%s" % (r["nazev"], (" – " + r["proc"]) if r["proc"] else "") for r in ok]
        if ne:
            lines += ["", "**Zamítnuto**"] + ["- %s – %s" % (r["nazev"], r["duvod"][:140]) for r in ne]
        lines.append("")
        if self.kandidat != self.ted:
            lines.append("Nové doupě čeká v dílně. Napiš **nasadit** (uvidíš ho po restartu tvora), nebo **zahodit**. "
                         "Zprávu s obrázky před a po mám otevřenou v prohlížeči.")
        else:
            lines.append("V doupěti se nic nezměnilo.")
        return "\n".join(lines)

    def zprava(self):
        """dilna/zprava.md + dilna/zprava.html (obrázky před/po) – přepisuje se po každém kole."""
        try:
            text = self.shrnuti()
            _write(P("dilna", "zprava.md"), text + "\n")
            e = html_mod.escape
            rows = []
            for r in self.kola:
                imgs = "".join('<figure><figcaption>před – %s</figcaption><img src="kola/%s/pred-%s.png"></figure>'
                               '<figure><figcaption>po – %s</figcaption><img src="kola/%s/po-%s.png"></figure>' %
                               (e(k), r["dir"], k, e(k), r["dir"], k) for k in r["stavy"])
                rows.append('<section class="%s"><h2>%s Kolo %d: %s</h2><p class="proc">%s</p><p><b>Zadání pro Claude:</b> %s</p>'
                            '<p><b>Výsledek:</b> %s</p><div class="imgs">%s</div></section>' % (
                                "ok" if r["ok"] else "ne", "✓" if r["ok"] else "✗", r["n"], e(r["nazev"]), e(r["proc"]),
                                e(r["zadani"]).replace("\n", "<br>"), e(("přijato – " if r["ok"] else "zamítnuto – ") + r["duvod"]), imgs))
            page = ('<!doctype html><html lang="cs"><head><meta charset="utf-8"><title>Noční směna tvora</title><style>'
                    'body{margin:0;padding:28px;background:#0b0f14;color:#e6f4ec;font:15px/1.5 -apple-system,system-ui,sans-serif}'
                    'h1{margin:0 0 4px}h2{font-size:17px;margin:0 0 6px}.sum{opacity:.8;margin-bottom:22px;white-space:pre-line}'
                    'section{border:1px solid #1f3a34;border-radius:14px;padding:18px 20px;margin:0 0 18px;background:#0e141a}'
                    'section.ne{opacity:.75}.proc{opacity:.8;margin:0 0 8px}.imgs{display:flex;flex-wrap:wrap;gap:16px;margin-top:12px}'
                    'figure{margin:0}figcaption{font-size:12px;opacity:.7;margin-bottom:6px;text-transform:uppercase;letter-spacing:.06em}'
                    'img{width:300px;border-radius:10px;border:1px solid #1f3a34;display:block}</style></head><body>'
                    '<h1>Noční směna tvora</h1><div class="sum">%s</div>%s</body></html>' % (
                        e(re.sub(r"[*#]+ ?", "", text)), "".join(rows) or "<p>Zatím žádné kolo.</p>"))
            _write(P("dilna", "zprava.html"), page)
        except Exception:
            pass

    # --- celá směna ----------------------------------------------------------------------------------
    def bez_spanku(self, on):
        """Mac přes noc neuspí (caffeinate hlídá jen tenhle proces a skončí s ním)."""
        try:
            if on and sys.platform == "darwin" and shutil.which("caffeinate"):
                self._awake = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            elif not on and self._awake is not None:
                self._awake.terminate()
                self._awake = None
        except Exception:
            self._awake = None

    def run(self):
        zajisti_predlohu()
        self.bez_spanku(True)
        zle = fails = 0
        try:
            for n in range(1, self.kol_max + 1):
                try:
                    rec = self.kolo(n)
                    fails = 0
                    zle = 0 if rec["ok"] else zle + 1
                    if zle >= 3:
                        raise Konec("se mi třikrát po sobě nic nepovedlo a nechci zbytečně utrácet")
                except Konec:
                    raise
                except Exception as e:
                    if _is_stop(e):
                        raise
                    fails += 1
                    self.stav("kolo %d se nepovedlo (%s)" % (n, type(e).__name__))
                    try:
                        sys.stderr.write("[noční směna] kolo %d: %s: %s\n" % (n, type(e).__name__, " ".join(str(e).split())[:300]))
                    except Exception:
                        pass
                    if self.Z is not None:                 # dílnu otevřít znovu
                        self.Z.close()
                        self.Z = None
                    if getattr(e, "status_code", None) in (400, 401, 403, 404):
                        raise Konec("Claude odmítl požadavek (%s)" % " ".join(str(e).split())[:120])
                    if fails >= 2:
                        raise Konec("se dvakrát po sobě něco pokazilo (%s)" % type(e).__name__)
            else:
                self.duvod = self.duvod or "je hotový plný počet kol"
        except Konec as k:
            self.duvod = str(k)
        except Exception as e:
            if type(e).__name__ != "TaskStopped":
                self.uklid()
                raise                                      # konec aplikace / zavřený prohlížeč řeší agent
            self.duvod = "zastavil jsi mě"
        self.uklid()
        self.zprava()
        if self.kola:
            try:                                           # ráno: zpráva s obrázky v prohlížeči
                self.spider.page.goto("file://" + P("dilna", "zprava.html"), wait_until="domcontentloaded", timeout=8000)
                self.spider._offset_dirty = True
            except Exception:
                pass
        return {"answer": self.shrnuti(), "sources": []}

    def uklid(self):
        self.bez_spanku(False)
        if self.Z is not None:
            self.Z.close()


def tokeny_cs(n):
    if n >= 1000000:
        return ("%.1f mil. tokenů" % (n / 1000000.0)).replace(".", ",")
    return "%d tis. tokenů" % round(n / 1000.0)


# ---------------------------------------------------------------------------------------- příkazy majitele
def nasadit():
    html = nacti_kandidata()
    if not html:
        return "V dílně není žádný návrh. Napiš **noční směna** a nechám si na něm záležet."
    if html == den_ui.current_html(BASE)[0]:
        return "Tohle doupě už je nasazené."
    live = P(den_ui.CUSTOM_NAME)
    if os.path.isfile(live):
        os.makedirs(P("zalohy"), exist_ok=True)
        shutil.copyfile(live, P("zalohy", "den-%s.html" % _stamp()))
    _write(live, den_ui.stamp(html))
    return ("Nasazeno ✅ Nové doupě uvidíš po restartu tvora (zavři ho a pusť znovu). "
            "Kdyby se ti nelíbilo, napiš **vrátit** a bude zase to původní.")


def zahodit():
    path = kandidat_path()
    if not os.path.isfile(path):
        return "V dílně nic není."
    os.replace(path, P("dilna", "zahozeno-%s.html" % _stamp()))
    return "Návrh jsem odložil. Příští noční směna začne od doupěte, které máš teď."


def vratit():
    live = P(den_ui.CUSTOM_NAME)
    if not os.path.isfile(live):
        return "Máš původní doupě – není co vracet."
    os.makedirs(P("zalohy"), exist_ok=True)
    os.replace(live, P("zalohy", "den-vraceno-%s.html" % _stamp()))
    return "Vráceno. Po restartu tvora bude zase původní doupě. (Noční verzi jsem schoval do složky zalohy.)"


def posledni_zprava():
    return _read(P("dilna", "zprava.md")) or "Zatím žádná noční směna neproběhla. Napiš **noční směna**."


def proved(cmd, client, spider, model):
    """Vykoná příkaz z prikaz().  → {"answer": text, "sources": []} jako běžný úkol."""
    name, arg = cmd
    if name == "smena":
        r = beh("smena", lambda: Smena(client, spider, model, kol=arg).run(), spusteni="prikaz")
        if r is OBSAZENO:
            return {"answer": "Noční směna už běží – druhou souběžně nespustím.", "sources": []}
        return r
    fn = {"nasadit": nasadit, "zahodit": zahodit, "vratit": vratit, "zprava": posledni_zprava}[name]
    try:
        if name == "zprava":
            return {"answer": fn(), "sources": []}
        r = beh(name, fn, spusteni="prikaz")          # nasadit / zahodit / vrátit: evidence + ne během směny
        if r is OBSAZENO:
            return {"answer": "Teď běží noční směna – počkej, až doběhne (nebo ji zastav).", "sources": []}
        return {"answer": r, "sources": []}
    except Exception as e:
        return {"answer": "⚠️ Nepovedlo se to: %s" % " ".join(str(e).split())[:200], "sources": []}


# ---------------------------------------------------------------------------------------- plánovač
# Trvalá evidence běhů (dilna/beh.jsonl), zámek proti souběhu (dilna/<práce>.lock s pid), povolené okno a žádné
# dohánění: po probuzení / dlouhém vypnutí proběhne v aktuálním okně nejvýš JEDEN běh, zmeškaná okna se nedohánějí.
# Stejný zámek drží i směna spuštěná příkazem a nasadit / zahodit / vrátit (nic se nepřepisuje pod běžící směnou).
OBSAZENO = object()                         # beh() → práce už běží (zámek drží někdo jiný)
VYCHOZI_OKNO = ("01:00", "06:00")
ZAMEK_MAX_S = (MAX_HODIN + 1) * 3600        # zámek starší než nejdelší možná směna je po pádu (i když pid žije)
_DRZIM = set()                              # zámky drží tenhle proces (kvůli vláknům se stejným pid)
_DRZIM_LOCK = threading.Lock()
_ZAMEK_PRACE = {"smena": "smena", "nasadit": "smena", "zahodit": "smena", "vratit": "smena"}


def beh_path():
    return P("dilna", "beh.jsonl")


def _zamek_path(prace):
    return P("dilna", "%s.lock" % _ZAMEK_PRACE.get(prace, re.sub(r"[^a-z0-9_-]", "", str(prace)) or "prace"))


def _pid_zije(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _cti_zamek(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.loads(f.read() or "{}")
    except (OSError, ValueError):
        return None


def _zamek_je_stary(path, info, now=None):
    """Zámek po pádu: proces už neběží, nebo je zámek starší než nejdelší směna, nebo je rozbitý."""
    now = time.time() if now is None else now
    if not isinstance(info, dict):
        try:                                       # rozbitý zámek: chvilku počkat (může se právě zapisovat)
            return now - os.path.getmtime(path) > 5
        except OSError:
            return True
    if info.get("pid") == os.getpid():
        with _DRZIM_LOCK:
            return path not in _DRZIM              # stejný pid, ale tenhle proces ho nedrží → zbyl po pádu
    if not _pid_zije(info.get("pid")):
        return True
    return now - float(info.get("od") or 0) > ZAMEK_MAX_S


def zamkni(prace, beh_id=""):
    """Zamkne práci (O_EXCL).  Starý zámek po pádu uvolní.  → cesta k zámku | None (už běží)."""
    path = _zamek_path(prace)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for _ in range(3):
        # zámek vznikne i s obsahem NARAZ (dočasný soubor + os.link): jinak by souběžný čekatel mohl přečíst
        # ještě prázdný zámek, vzít ho za rozbitý („starý“) a smazat ho
        tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), "prace": prace, "od": time.time(), "id": beh_id}))
        try:
            os.link(tmp, path)
        except FileExistsError:
            info = _cti_zamek(path)
            if not _zamek_je_stary(path, info):
                return None
            try:
                stale = path + ".stale-%d" % os.getpid()
                os.replace(path, stale)            # atomicky: ze dvou čekatelů uvolní jen jeden
                os.remove(stale)
                zapis_beh({"id": (info or {}).get("id") or "", "udalost": "zamek-uvolnen", "prace": prace,
                           "pid": (info or {}).get("pid"), "cas": time.time()})
            except OSError:
                pass
            continue
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        with _DRZIM_LOCK:
            _DRZIM.add(path)
        return path
    return None


def odemkni(path):
    with _DRZIM_LOCK:
        _DRZIM.discard(path)
    try:
        os.remove(path)
    except OSError:
        pass


def zapis_beh(rec):
    """Jeden řádek do dilna/beh.jsonl (append – přežije pád i restart)."""
    try:
        path = beh_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        pass


def behy(prace=None):
    """Evidence běhů: [{"id", "prace", "spusteni", "zacatek", "konec", "vysledek", "pid"}] od nejstaršího.
    Běh bez konce, jehož proces už neběží, má vysledek „preruseno“ (pád / vypnutí uprostřed)."""
    out, by = [], {}
    try:
        with open(beh_path(), encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        lines = []
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(r, dict) or not r.get("id"):
            continue
        if r.get("udalost") == "zacatek":
            d = {"id": r["id"], "prace": r.get("prace"), "spusteni": r.get("spusteni"), "zacatek": r.get("cas"),
                 "konec": None, "vysledek": None, "pid": r.get("pid")}
            by[r["id"]] = d
            out.append(d)
        elif r.get("udalost") == "konec" and r["id"] in by:
            by[r["id"]].update(konec=r.get("cas"), vysledek=r.get("vysledek"), detail=r.get("detail", ""))
    for d in out:
        if d["konec"] is None and not (d.get("pid") == os.getpid() or _pid_zije(d.get("pid"))):
            d["vysledek"] = "preruseno"
    return [d for d in out if prace is None or d.get("prace") == prace]


def _vysledek(r):
    if isinstance(r, dict):
        r = r.get("answer", "")
    return " ".join(str(r or "").split())[:200]


def beh(prace, fn, spusteni="prikaz", do_okna=None, cas=None):
    """Spustí fn() jako evidovaný běh pod zámkem.  → výsledek fn | OBSAZENO (stejná práce už běží).
    cas = čas začátku (epoch) – plánovač ho předá podle svých hodin; jinak teď."""
    bid = uuid.uuid4().hex[:12]
    zamek = zamkni(prace, bid)
    if zamek is None:
        zapis_beh({"id": bid, "udalost": "odmitnuto", "prace": prace, "spusteni": spusteni, "cas": time.time(),
                   "duvod": "už běží"})
        return OBSAZENO
    t0 = time.time() if cas is None else float(cas)
    zapis_beh({"id": bid, "udalost": "zacatek", "prace": prace, "spusteni": spusteni, "cas": t0,
               "pid": os.getpid(), "do_okna": do_okna})
    vysledek, detail = "chyba", ""
    t1 = time.time()
    try:
        r = fn()
        vysledek, detail = "ok", _vysledek(r)
        return r
    except BaseException as e:
        vysledek = "zastaveno" if type(e).__name__ in STOP_NAMES else "chyba"
        detail = "%s: %s" % (type(e).__name__, " ".join(str(e).split())[:160])
        raise
    finally:
        zapis_beh({"id": bid, "udalost": "konec", "prace": prace, "cas": t0 + (time.time() - t1),
                   "trvani_s": round(time.time() - t1, 2), "vysledek": vysledek,
                   "detail": detail})
        odemkni(zamek)


# ------------------------------------------------------------------- povolené okno
def _settings_path():
    return P("settings.json")


def nastaveni():
    """→ (noční směna zapnutá?, (od, do) "HH:MM").  Ze settings.json (klíče „nocni_smena“, „nocni_okno“:
    "01:00-06:00" nebo {"od", "do"}).  Bez nastavení: vypnuto a okno 1:00–6:00."""
    try:
        with open(_settings_path(), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    if not isinstance(st, dict):
        st = {}
    zap = bool(st.get("nocni_smena", False))
    ok = st.get("nocni_okno")
    okno = VYCHOZI_OKNO
    if isinstance(ok, str) and re.fullmatch(r"\s*\d{1,2}:\d{2}\s*[-–]\s*\d{1,2}:\d{2}\s*", ok):
        a, b = re.split(r"[-–]", ok)
        okno = (a.strip(), b.strip())
    elif isinstance(ok, dict) and ok.get("od") and ok.get("do"):
        okno = (str(ok["od"]), str(ok["do"]))
    elif isinstance(ok, (list, tuple)) and len(ok) == 2:
        okno = (str(ok[0]), str(ok[1]))
    try:
        for x in okno:
            h, m = map(int, x.split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
    except (ValueError, AssertionError):
        okno = VYCHOZI_OKNO
    return zap, okno


def _hm(x):
    h, m = map(int, x.split(":"))
    return datetime.time(h, m)


def aktualni_okno(now=None, okno=None):
    """→ (začátek, konec) jako datetime, když `now` leží v povoleném okně, jinak None.  Okno smí přes půlnoc."""
    now = now or datetime.datetime.now()
    od, do = _hm((okno or nastaveni()[1])[0]), _hm((okno or nastaveni()[1])[1])
    if od == do:
        return None
    t, den = now.time(), now.date()
    if od < do:
        if od <= t < do:
            return datetime.datetime.combine(den, od), datetime.datetime.combine(den, do)
        return None
    if t >= od:                                    # např. 22:00–05:00, teď 23:30
        return datetime.datetime.combine(den, od), datetime.datetime.combine(den + datetime.timedelta(days=1), do)
    if t < do:                                     # teď 03:00 → okno začalo včera
        return datetime.datetime.combine(den - datetime.timedelta(days=1), od), datetime.datetime.combine(den, do)
    return None


def ma_bezet(now=None):
    """Má teď plánovač spustit noční směnu?  → (ano?, důvod, okno | None)."""
    zap, okno = nastaveni()
    if not zap:
        return False, "noční směna je vypnutá", None
    w = aktualni_okno(now, okno)
    if w is None:
        return False, "mimo povolené okno %s–%s" % okno, None
    od_ts = time.mktime(w[0].timetuple())
    for d in behy("smena"):
        if d.get("spusteni") == "plan" and float(d.get("zacatek") or 0) >= od_ts:
            return False, "v tomhle okně už běžela", w   # zmeškaná okna se nedohánějí, v okně nejvýš 1 běh
    return True, "", w


def tik(client=None, spider=None, model=None, now=None, spust=None):
    """Plánovač (volat z nečinnosti agenta, třeba každou minutu): v povoleném okně spustí noční směnu nejvýš
    jednou za okno; mimo okno, vypnutá nebo už běžící = nic.  spust() → výsledek (testy); jinak Smena(...).run().
    → výsledek běhu | None (nic se nespustilo)."""
    ano, _why, w = ma_bezet(now)
    if not ano:
        return None
    konec = time.mktime(w[1].timetuple())
    t0 = time.mktime((now or datetime.datetime.now()).timetuple())

    def go():
        if spust is not None:
            return spust()
        sm = Smena(client, spider, model)
        sm.do_okna = konec
        return sm.run()
    r = beh("smena", go, spusteni="plan", do_okna=konec, cas=t0 if now is not None else None)
    return None if r is OBSAZENO else r
