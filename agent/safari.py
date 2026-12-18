# -*- coding: utf-8 -*-
"""
safari.py – tvor pracuje v majitelově Safari (jeho přihlášení, jeho účty), ne ve vlastním prohlížeči.

Ovládá se přes AppleScript (osascript).  Tvor má v Safari vlastní OKNO – ostatní okna a karty majitele nechává
být – a v něm otevírá adresy a čte text i zdroj stránky.  Klikání a psaní na stránkách dělá nástroj use_computer.

Co musí povolit majitel (tvor to za něj nedělá):
  * macOS se poprvé zeptá, jestli smí Terminál ovládat Safari (Automatizace).  Bez toho → NotAllowed a tvor
    pracuje dál ve svém okně.
  * Posouvání stránky, zavírání cookie lišt a přesné souřadnice chtějí JavaScript z Apple Events
    (Safari → Nastavení → Pokročilé → „Zobrazit funkce pro vývojáře webu“ → Vývojář → „Povolit JavaScript
    z Apple Events“).  Bez toho se dá otevírat a číst, jen se stránka sama neposouvá.
"""
import html as html_mod
import os
import re
import subprocess
import time
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = HERE
CHOICE_NAME = "prohlizec.txt"                 # volba majitele: safari | chromium (příkazy „pracuj v safari“ …)
SAFARI_ID = "com.apple.safari"
SETTLE = (0.3, 0.3)                           # čekání na načtení: první pauza a krok kontroly (s)
ENGINES = (("DuckDuckGo", "https://html.duckduckgo.com/html/?q={q}", "duckduckgo.com"),
           ("Bing", "https://www.bing.com/search?q={q}", "bing.com"))


LOG = None                                    # agent sem dá svůj dlog (záznam do logu)


def log(*parts):
    try:
        if LOG is not None:
            LOG(*parts)
    except Exception:
        pass


def _bez_schematu(u):
    """Adresa bez https:// a www. a bez lomítka na konci – stejná stránka = stejný text."""
    u = re.sub(r"^[a-z]+://", "", str(u or "").strip().lower())
    return (u[4:] if u.startswith("www.") else u).rstrip("/")


class SafariError(Exception):
    """Safari neudělalo, co mělo (zavřené okno, chyba skriptu, vypršel čas)."""


def js_vypnuty(err):
    """Chyba Safari říká, že je vypnuté „Povolit JavaScript z Apple Events“."""
    t = str(err or "").lower()
    return "javascript" in t and ("apple event" in t or "událost" in t or "udalost" in t or "develop" in t
                                  or "vývoj" in t)


class NotAllowed(SafariError):
    """macOS nedovolil ovládat Safari (Soukromí a zabezpečení → Automatizace)."""


def osa(script, *args, timeout=30, lang=None):
    """Spustí AppleScript (nebo JXA) a vrátí jeho výsledek jako text.  Argumenty jdou mimo text skriptu
    (on run argv) – adresa ani dotaz se do skriptu nikdy nelepí."""
    cmd = ["osascript"] + (["-l", lang] if lang else []) + ["-e", script] + [str(a) for a in args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SafariError("Safari neodpovědělo včas")
    except OSError as e:
        raise SafariError("osascript nejde spustit: %s" % e)
    if r.returncode != 0:
        err = " ".join((r.stderr or "").split())
        if "-1743" in err or "not authorized to send apple events" in err.lower():
            raise NotAllowed(err[:300])
        raise SafariError(err[:300] or "neznámá chyba")
    out = r.stdout
    return out[:-1] if out.endswith("\n") else out


# --------------------------------------------------------------------------------------- volba prohlížeče
def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s).split())


def prikaz(task):
    """„pracuj v safari“ / „pracuj ve svém okně“ → "safari" | "chromium" | None (běžný úkol)."""
    t = _norm(task)
    if t in ("pracuj v safari", "pouzivej safari", "pracuj v mem prohlizeci", "pouzivej muj prohlizec", "safari"):
        return "safari"
    if t in ("pracuj ve svem okne", "pracuj ve svem prohlizeci", "pouzivej svuj prohlizec", "vlastni prohlizec", "nepouzivej safari"):
        return "chromium"
    return None


def uloz_volbu(choice):
    try:
        with open(os.path.join(BASE, CHOICE_NAME), "w", encoding="utf-8") as f:
            f.write(choice + "\n")
    except Exception:
        pass


def volba():
    """Co si majitel vybral: "safari" | "chromium" | "auto" (SPIDER_BROWSER má přednost před souborem)."""
    v = (os.getenv("SPIDER_BROWSER") or "").strip().lower()
    if v not in ("safari", "chromium", "auto"):
        try:
            with open(os.path.join(BASE, CHOICE_NAME), encoding="utf-8") as f:
                v = f.read().strip().lower()
        except Exception:
            v = "auto"
    return v if v in ("safari", "chromium") else "auto"


DEFAULT_JXA = ("ObjC.import('AppKit'); var u = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL("
               "$.NSURL.URLWithString('https://example.com')); "
               "u.isNil() ? '' : ObjC.unwrap($.NSBundle.bundleWithURL(u).bundleIdentifier)")


def default_browser():
    """Identifikátor výchozího prohlížeče majitele (malými písmeny), nebo "" když se to nepovede zjistit."""
    try:
        return osa(DEFAULT_JXA, lang="JavaScript", timeout=10).strip().lower()
    except Exception:
        return ""


def chce_safari(is_mac, headless):
    """Má tvor pracovat v Safari?  Výslovná volba platí vždy; jinak na Macu ano, pokud výchozí prohlížeč
    majitele není prokazatelně jiný (v jiných zatím pracovat neumí)."""
    v = volba()
    if v == "safari":
        return True
    if v == "chromium" or not is_mac or headless:
        return False
    d = default_browser()
    return d in ("", SAFARI_ID)


# --------------------------------------------------------------------------------------- AppleScript
S_NEW = '''on run argv
  tell application "Safari"
    activate
    make new document with properties {URL:(item 1 of argv)}
    delay 0.4
    set w to front window
    try
      set bounds of w to {(item 2 of argv) as integer, (item 3 of argv) as integer, (item 4 of argv) as integer, (item 5 of argv) as integer}
    end try
    return (id of w) as text
  end tell
end run'''
S_ADOPT = '''on run argv
  set hledany to item 1 of argv
  tell application "Safari"
    set best to ""
    repeat with w in windows
      try
        set mini to false
        try
          set mini to miniaturized of w
        end try
        if (count of tabs of w) > 0 and not mini then
          repeat with t in tabs of w
            set u to URL of t
            if hledany is not "" and u is not missing value and u contains hledany then
              set current tab of w to t
              return ((id of w) as text) & ",tab"
            end if
          end repeat
          if best is "" then set best to ((id of w) as text)
        end if
      end try
    end repeat
    if best is "" then return ""
    tell window id (best as integer)
      set t to make new tab at end of tabs
      set current tab to t
    end tell
    return best & ",new"
  end tell
end run'''
S_OPEN = '''on run argv
  tell application "Safari"
    set w to window id ((item 1 of argv) as integer)
    set URL of current tab of w to (item 2 of argv)
    set index of w to 1
    activate
  end tell
end run'''
S_INFO = '''on run argv
  tell application "Safari"
    set t to current tab of window id ((item 1 of argv) as integer)
    set u to URL of t
    if u is missing value then set u to ""
    set n to name of t
    if n is missing value then set n to ""
    return u & linefeed & n
  end tell
end run'''
S_TEXT = '''on run argv
  tell application "Safari"
    set x to text of current tab of window id ((item 1 of argv) as integer)
    if x is missing value then return ""
    return x
  end tell
end run'''
S_SOURCE = '''on run argv
  tell application "Safari"
    set x to source of current tab of window id ((item 1 of argv) as integer)
    if x is missing value then return ""
    return x
  end tell
end run'''
S_JS = '''on run argv
  tell application "Safari"
    set x to do JavaScript (item 2 of argv) in current tab of window id ((item 1 of argv) as integer)
    if x is missing value then return ""
    return x as text
  end tell
end run'''
S_FRONT = '''on run argv
  tell application "Safari"
    set index of window id ((item 1 of argv) as integer) to 1
    activate
  end tell
end run'''
S_BOUNDS = '''on run argv
  tell application "Safari"
    set b to bounds of window id ((item 1 of argv) as integer)
    return ((item 1 of b) as text) & "," & ((item 2 of b) as text) & "," & ((item 3 of b) as text) & "," & ((item 4 of b) as text)
  end tell
end run'''


S_ZAVRI_OKNO = '''on run argv
  tell application "Safari" to close window id ((item 1 of argv) as integer)
end run'''
S_ZAVRI_KARTU = '''on run argv
  tell application "Safari" to close current tab of window id ((item 1 of argv) as integer)
end run'''


class Safari:
    """Tvorovo okno v majitelově Safari."""

    def __init__(self, rect=None, run=None, sleep=time.sleep):
        self.run = run or osa                 # run(script, *args) → text; testy dosazují vlastní
        self.sleep = sleep
        self.rect0 = rect                     # (x, y, w, h) kam okno postavit (vedle doupěte)
        self.win = None                       # id okna v Safari
        self.js_ok = None                     # None = nezkoušeno, True/False = JavaScript z Apple Events jde/nejde
        self.vlastni = None                   # co Tvor v Safari sám otevřel: "okno" | "karta" | None (cizí karta)

    # --- okno ----------------------------------------------------------------------------------------
    def _new(self, url):
        x, y, w, h = self.rect0 or (460, 80, 940, 700)
        out = self.run(S_NEW, url, int(x), int(y), int(x + w), int(y + h))
        self.vlastni = "okno"
        try:
            self.win = int(str(out).strip())
        except ValueError:
            raise SafariError("Safari nevrátilo číslo okna (%r)" % str(out)[:60])

    def _adopt(self, url):
        """Nová okna Safari zbytečně nedělat: když už je otevřená karta se stejným webem (Facebook…), pracuje se
        v ní; jinak v nové kartě okna, které už je otevřené.  Nové okno jen tehdy, když Safari žádné nemá.
        → "tab" (karta se stejným webem) / "new" (nová karta v otevřeném okně) / None (Safari nemá žádné okno)."""
        host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host
        try:
            out = str(self.run(S_ADOPT, host) or "").strip()
        except NotAllowed:
            raise
        except Exception as e:
            log("[safari] převzetí okna selhalo:", repr(e)[:200])
            return None
        wid, _, kind = out.partition(",")
        try:
            self.win = int(wid)
        except ValueError:
            return None
        self.vlastni = None if kind == "tab" else "karta"     # cizí kartu se stejným webem Tvor nezavírá
        return kind or "new"

    def open(self, url, timeout=8.0, on_tick=None):
        """Otevře adresu v tvorově okně a počká na načtení.  Tvorovo okno ještě není (nebo ho majitel zavřel)
        → použije už otevřené okno Safari (kartu se stejným webem, jinak novou kartu); nové okno až nakonec."""
        self._fresh = False
        self._stary = None
        if self.win is None:
            kind = self._adopt(url)
            if not kind:
                self._new(url)
                return self.wait(timeout, on_tick)
            mark = kind == "tab"                   # v nové prázdné kartě není co označovat
        else:
            mark = True
        if mark and self.js_ok is not False:   # starou stránku označit: čte se až NOVÁ (dřív se četly výsledky
            try:                               # minulého hledání, protože stará stránka byla „complete“)
                self._fresh = self.js("window.__tvorStary=1;'1'") == "1"
            except NotAllowed:
                raise
            except Exception:
                self._fresh = False
        if mark and not self._fresh:           # bez JavaScriptu: zapamatovat si starou stránku (titulek + text)
            self._stary = self._otisk()
            self._fresh = self._stary is not None and _bez_schematu(self._stary[0]) != _bez_schematu(url)
        try:
            self.run(S_OPEN, self.win, url)
        except NotAllowed:
            raise
        except SafariError:                   # okno je pryč → nejdřív okno, které už je otevřené, nové až nakonec
            self.win, self._fresh, self._stary = None, False, None
            if not self._adopt(url):
                self._new(url)
            else:
                self.run(S_OPEN, self.win, url)
        return self.wait(timeout, on_tick)

    def zavri(self):
        """Po sobě uklidit: zavře jen to, co Tvor v Safari sám otevřel (své okno, nebo svou kartu).  Kartu,
        kterou měl majitel otevřenou dřív, nechá být.  → True, když něco zavřel."""
        if self.win is None or not self.vlastni:
            return False
        try:
            self.run(S_ZAVRI_OKNO if self.vlastni == "okno" else S_ZAVRI_KARTU, self.win)
        except NotAllowed:
            raise
        except Exception as e:
            log("[safari] zavřít:", repr(e)[:200])
            return False
        finally:
            self.win, self.vlastni = None, None
        return True

    def _otisk(self):
        """(adresa, titulek, otisk textu) tvorovy karty – bez JavaScriptu se podle toho pozná, že je už v okně
        NOVÁ stránka (dřív se četl titulek i text té minulé)."""
        try:
            u, t = self.info()
            return u, t, hash(self.text())
        except NotAllowed:
            raise
        except Exception:
            return None

    def wait(self, timeout=8.0, on_tick=None):
        """Počká, až je stránka použitelná – stačí hotové DOM s textem, na reklamy a měření se nečeká (ČNB a spol.
        se „načítají“ donekonečna).  on_tick() se volá průběžně (cookie okno zavřít hned, jak naskočí).
        Nenačtená stránka nevadí – čte se, co je."""
        end = time.monotonic() + timeout
        self.sleep(SETTLE[0])
        if self.js_ok is not False:            # stav DOM, když Safari dovolí JavaScript – žádné hádání podle pauz
            tick = 0.0
            while time.monotonic() < end:
                st = self.js("document.readyState + '|' + ((document.body && document.body.innerText) || '').length"
                             " + '|' + (window.__tvorStary ? 1 : 0)")
                if st is None:
                    break
                state, _, rest = st.strip().partition("|")
                n, _, old = rest.partition("|")
                if old == "1" and getattr(self, "_fresh", False):
                    self.sleep(0.15)               # pořád stará stránka – nová se ještě nezačala načítat
                    continue
                if on_tick and time.monotonic() - tick > 0.5:
                    tick = time.monotonic()
                    try:
                        on_tick()
                    except NotAllowed:
                        raise
                    except Exception:
                        pass
                if state == "complete" or (state == "interactive" and n.isdigit() and int(n) > 300):
                    return True
                self.sleep(0.15)
        last, same = -1, 0
        stary = getattr(self, "_stary", None) if getattr(self, "_fresh", False) else None
        while time.monotonic() < end:
            try:
                x = self.text()
                if stary is not None:
                    if hash(x) == stary[2] and self.info()[1] == stary[1]:
                        self.sleep(SETTLE[1])      # pořád stará stránka – nová se ještě nezačala načítat
                        continue
                    stary = None                   # už je tam nová stránka → čekat, až se text ustálí
                n = len(x)
            except NotAllowed:
                raise
            except SafariError:
                n = -1
            same = same + 1 if (n == last and n > 0) else 0
            if same >= 2:
                return True
            last = n
            self.sleep(SETTLE[1])
        return False

    def info(self):
        out = self.run(S_INFO, self.win)
        url, _, title = str(out).partition("\n")
        return url.strip(), " ".join(title.split())

    def text(self):
        return str(self.run(S_TEXT, self.win, timeout=30))

    def source(self):
        return str(self.run(S_SOURCE, self.win, timeout=30))

    def rect(self):
        """(x, y, w, h) okna na obrazovce (počátek vlevo nahoře) – kam má tvor dojít."""
        try:
            a = [float(v) for v in str(self.run(S_BOUNDS, self.win)).replace(" ", "").split(",")]
            if len(a) == 4 and a[2] > a[0] and a[3] > a[1]:
                return a[0], a[1], a[2] - a[0], a[3] - a[1]
        except NotAllowed:
            raise
        except Exception:
            pass
        return self.rect0 or (460, 80, 940, 700)

    def js(self, code):
        """JavaScript na stránce; None = Safari to nedovolí (vypnuté „Povolit JavaScript z Apple Events“) – pak už
        se to znovu nezkouší."""
        if self.js_ok is False:
            return None
        try:
            out = self.run(S_JS, self.win, code)
            self.js_ok = True
            return str(out)
        except NotAllowed:
            raise
        except SafariError as e:
            # Za vypnutý se JavaScript bere jen při chybě, která to opravdu říká („Allow JavaScript from Apple
            # Events“ / „…z událostí Apple“).  Načítání stránky, vypršený čas nebo zavřené okno → jen tentokrát None,
            # příště se zkusí znovu (dřív jedna náhodná chyba vypnula čtení stránek do konce kola).
            if js_vypnuty(str(e)):
                self.js_ok = False
            return None

    def scroll(self, dy):
        return self.js("window.scrollBy({top: %d, behavior: 'smooth'}); 1" % int(dy)) is not None

    def dopredu(self):
        """Okno dopředu a Safari aktivní – klon bez vlastní myši si ji právě půjčil (klávesy jdou do předního okna)."""
        if self.win is None:
            return False
        try:
            self.run(S_FRONT, self.win)
            return True
        except NotAllowed:
            raise
        except SafariError:
            return False


# --------------------------------------------------------------------------------------- výsledky hledání
def strip_tags(s):
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", str(s or ""), flags=re.S | re.I)
    return " ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _attr(tag, name):
    m = re.search(r'\b%s\s*=\s*"([^"]*)"|\b%s\s*=\s*\'([^\']*)\'' % (name, name), tag, re.I)
    return html_mod.unescape(m.group(1) if m.group(1) is not None else m.group(2)) if m else ""


def _href(h):
    h = h.strip()
    return "https:" + h if h.startswith("//") else h


def parse_results(src, limit=8):
    """Výsledky hledání ze zdroje stránky (DuckDuckGo html, Bing, jinak obecně odkazy ven).
    → [{"title", "href", "snippet"}]; href může být přesměrovávací odkaz vyhledávače (rozbalí ho agent)."""
    src = str(src or "")
    out, seen = [], set()

    def add(title, href, snippet=""):
        title, href = strip_tags(title)[:200], _href(href)
        if title and href.startswith("http") and href not in seen and len(out) < limit:
            seen.add(href)
            out.append({"title": title, "href": href, "snippet": strip_tags(snippet)[:300]})

    anchors = [(m.group(1), m.group(2)) for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", src, re.S | re.I)]
    # DuckDuckGo (html): <a class="result__a" href="//duckduckgo.com/l/?uddg=…">název</a> … <a class="result__snippet">úryvek</a>
    titles = [(a, inner) for a, inner in anchors if "result__a" in _attr(a, "class")]
    if titles:
        snips = [inner for a, inner in anchors if "result__snippet" in _attr(a, "class")]
        snips += re.findall(r'<div[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</div>', src, re.S | re.I)
        for i, (a, inner) in enumerate(titles):
            add(inner, _attr(a, "href"), snips[i] if i < len(snips) else "")
        return out
    # Bing: <li class="b_algo"> <h2><a href="…">název</a></h2> … <p>úryvek</p>
    blocks = re.split(r'<li[^>]*class="[^"]*\bb_algo\b[^"]*"', src, flags=re.I)[1:]
    for b in blocks:
        m = re.search(r"<h2[^>]*>\s*<a\b([^>]*)>(.*?)</a>", b, re.S | re.I)
        p = re.search(r"<p\b[^>]*>(.*?)</p>", b, re.S | re.I)
        if m:
            add(m.group(2), _attr(m.group(1), "href"), p.group(1) if p else "")
    if out:
        return out
    # cokoli jiného: odkazy ven s rozumným textem
    for a, inner in anchors:
        href, title = _href(_attr(a, "href")), strip_tags(inner)
        if len(title) >= 15 and href.startswith("http") and not re.search(r"duckduckgo\.com|bing\.com|microsoft\.com|google\.", href):
            add(title, href)
    return out


def blocked(src, text):
    """Vyhledávač chce ověření (captcha), místo výsledků."""
    t = (str(text or "") + " " + str(src or "")[:4000]).lower()
    return any(k in t for k in ("anomaly", "captcha", "unusual traffic", "are you a robot", "nejste robot"))


CONSENT_LINE_RX = re.compile(
    r"cookie|souhlas\w* se zpracov|zpracov[áa]n[íi]m? (osobn[íi]ch )?[úu]daj|osobn[íi]ch [úu]daj|nastaven[íi] soukrom|"
    r"ochran\w* soukrom|personalizovan|partne[rř]\w* pro (soci[áa]ln|reklam|anal)|ident[iy]fik[áa]tor\w*|"
    r"consent|gdpr|privacy|tracking|pou[žz][íi]v[áa]me cookies|zam[íi]tnout v[šs]e|odm[íi]tnout v[šs]e|"
    r"p[řr]ijmout v[šs]e|podrobn[ée] nastaven[íi]|pouze nezbytn|jen nezbytn|rozum[íi]m a (p[řr]ij[íi]m|souhlas)", re.I)
BUTTON_LINE_RX = re.compile(r"^(souhlas[íi]m|odm[íi]tnout|nastaven[íi]|podrobnosti|rozum[íi]m|zav[řr][íi]t|"
                            r"p[řr]ijmout|ne,? d[ěe]kuji|v[íi]ce informac[íi]|accept|reject|×|✕)$", re.I)
NOT_FOUND_RX = re.compile(r"\b404\b|str[áa]nk\w* (nebyla )?nenalezen|str[áa]nk\w* nebyla nalezena|str[áa]nka neexistuje|"
                          r"tahle str[áa]nka u n[áa]s nen[íi]|tato str[áa]nka neexistuje|page not found|not found|"
                          r"nenalezeno", re.I)


def strip_consent(lines):
    """Řádky cookie / souhlasových oken a jejich tlačítek pryč – nejsou to obsah stránky (záznam 16. 12.: nálezy
    začínaly „Tato webová stránka používá cookies…“ a „Nastavení soukromí…“)."""
    out = []
    for ln in lines:
        if ln and (BUTTON_LINE_RX.match(ln.strip(" .!")) or (len(ln) < 1500 and CONSENT_LINE_RX.search(ln))):
            continue
        out.append(ln)
    return out


def not_found(title, text):
    """Stránka „nenalezeno“ (404) – podle titulku nebo začátku textu."""
    head = " ".join(str(text or "").split())[:600]
    return bool(NOT_FOUND_RX.search(str(title or ""))) or bool(
        re.search(r"(chyba|error)\s*404|^404\b|str[áa]nk\w* (nebyla )?nenalezen|tahle str[áa]nka u n[áa]s nen[íi]|page not found", head, re.I))


def clean_text(text, limit):
    """Text stránky pro model: bez prázdných řádků navíc, bez cookie lišt, zkrácený."""
    lines = strip_consent([" ".join(ln.split()) for ln in str(text or "").splitlines()])
    out, blank = [], False
    for ln in lines:
        if ln:
            out.append(ln)
            blank = False
        elif not blank and out:
            out.append("")
            blank = True
    return "\n".join(out).strip()[:limit]
