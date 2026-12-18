# -*- coding: utf-8 -*-
"""
ucty.py – Tvor zakládá majiteli účty na nových službách (a pak se do nich umí přihlásit).

Když úkol potřebuje službu, kde majitel účet nemá („založ mi účet na Canvě“, nebo obchodník chce začít prodávat
na Etsy), tvor se zaregistruje sám, viditelně v majitelově Safari:

  1. ucet_zacit       – zkontroluje, že na službě účet ještě nemá, a vrátí údaje majitele (jméno, e-mail).
  2. formulář vyplní use_computer (jméno, e-mail, souhlas s podmínkami; marketingové souhlasy nechá prázdné).
  3. ucet_vypln_heslo – vymyslí silné heslo, uloží ho do Klíčenky macOS a vyplní ho do polí pro heslo.
                        Heslo NIKDY nevidí mozek tvora ani cizí stránka mimo službu – jde rovnou z Klíčenky do pole,
                        a jen na stránce, jejíž doménu majitel jednou odklikl (Ano/Ne – pevné pravidlo u hesel).
  4. ucet_overeni     – v aplikaci Mail najde ověřovací e-mail od té služby (kód nebo odkaz).
  5. ucet_vypln_kod / ucet_otevri_odkaz – kód vyplní, odkaz otevře v Safari.
  6. ucet_hotovo      – účet zapíše do obchod/ucty.json (bez hesla – to je jen v Klíčence).

CAPTCHA („nejsem robot“), SMS kód na telefon a platební údaje dělá vždy majitel – tvor ho požádá a počká.
Pravidla: jen účty majitele na jeho skutečné jméno a e-mail, jeden účet na službu, žádné falešné ani hromadné účty.
"""
import email
import email.policy
import html
import json
import os
import re
import secrets
import string
import subprocess
import sys
import time
import unicodedata
import urllib.parse

import obchod

UCTY_NAME = "ucty.json"
KEYCHAIN_LABEL = "Tvor – %s"
DVOUUROVNOVE = {"co.uk", "org.uk", "ac.uk", "com.au", "net.au", "co.jp", "co.nz", "com.br", "co.in", "com.mx",
                "co.za", "com.tr", "com.pl", "com.cn", "gov.cz"}


class UcetError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ pomocné
def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def host_z(url):
    """'https://www.Canva.com/signup?x' → 'www.canva.com'; 'canva.com' → 'canva.com'; jinak ''."""
    u = str(url or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    try:
        h = (urllib.parse.urlsplit(u).hostname or "").lower().strip(".")
    except ValueError:
        return ""
    return h if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,24}", h) else ""


def domena(host_or_url):
    """Registrovatelná doména: 'accounts.etsy.com' → 'etsy.com', 'shop.example.co.uk' → 'example.co.uk'."""
    h = host_z(host_or_url) if ("/" in str(host_or_url) or ":" in str(host_or_url)) else str(host_or_url or "").lower().strip(".")
    parts = [p for p in h.split(".") if p]
    if len(parts) < 2:
        return ""
    n = 3 if ".".join(parts[-2:]) in DVOUUROVNOVE and len(parts) >= 3 else 2
    return ".".join(parts[-n:])


def stejna_domena(a, b):
    da, db = domena(a), domena(b)
    return bool(da) and da == db


def nove_heslo(delka=20):
    """Silné heslo: malá, velká, číslice a symbol, bez zaměnitelných znaků (l, I, O, 0)."""
    delka = max(14, min(64, int(delka or 20)))
    male = "abcdefghijkmnopqrstuvwxyz"
    velke = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    cisla = "23456789"
    symb = "-_!@#%+"
    vse = male + velke + cisla + symb
    while True:
        h = [secrets.choice(male), secrets.choice(velke), secrets.choice(cisla), secrets.choice(symb)]
        h += [secrets.choice(vse) for _ in range(delka - 4)]
        secrets.SystemRandom().shuffle(h)
        h = "".join(h)
        if h[0] in male + velke:
            return h


# ------------------------------------------------------------------------------------------------ evidence účtů
def _cesta():
    return os.path.join(obchod.BASE, obchod.OUT_DIR, UCTY_NAME)


def _nacti():
    try:
        with open(_cesta(), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    d = d if isinstance(d, dict) else {}
    d["ucty"] = [u for u in d.get("ucty") or [] if isinstance(u, dict)]
    d["ja"] = d.get("ja") if isinstance(d.get("ja"), dict) else {}
    return d


def _uloz(d):
    obchod._write(_cesta(), json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def ucty():
    return _nacti()["ucty"]


def najdi(sluzba_nebo_url):
    """Záznam účtu podle domény (nebo názvu služby)."""
    d = domena(host_z(sluzba_nebo_url)) if host_z(sluzba_nebo_url) else ""
    n = _norm(sluzba_nebo_url).strip()
    for u in ucty():
        if d and u.get("domena") == d:
            return u
        if n and _norm(u.get("sluzba")) == n:
            return u
    return None


def zapis(sluzba, url, login, poznamka=""):
    d = _nacti()
    dom = domena(host_z(url))
    if not dom:
        raise UcetError("chybí adresa služby (url), např. https://www.canva.com")
    zaznam = {"sluzba": " ".join(str(sluzba or dom).split())[:80], "url": str(url)[:300], "domena": dom,
              "login": str(login or "")[:120], "zalozeno": time.strftime("%Y-%m-%d %H:%M"),
              "heslo": "v Klíčence (%s)" % (KEYCHAIN_LABEL % dom), "poznamka": " ".join(str(poznamka or "").split())[:300]}
    d["ucty"] = [u for u in d["ucty"] if u.get("domena") != dom] + [zaznam]
    _uloz(d)
    return zaznam


def ucty_cs():
    us = ucty()
    if not us:
        return "Zatím jsem ti žádný účet nezakládal."
    return "\n".join("- **%s** (%s) · přihlášení: %s · založeno %s%s" % (
        u.get("sluzba"), u.get("domena"), u.get("login") or "?", u.get("zalozeno"),
        (" · " + u["poznamka"]) if u.get("poznamka") else "") for u in us) + "\n\nHesla jsou v Klíčence macOS."


# ------------------------------------------------------------------------------------------------ kdo je majitel
def _sh(args, timeout=10, inp=None):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, input=inp)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def _osa(script, *args, timeout=60):
    if sys.platform != "darwin":
        raise UcetError("tohle umím jen na Macu")
    code, out, err = _sh(["osascript", "-e", script] + [str(a) for a in args], timeout=timeout)
    if code != 0:
        raise UcetError((err or "AppleScript selhal")[:300])
    return out


def identita():
    """{"jmeno", "email"} majitele: z .env (TVOR_JMENO, TVOR_EMAIL), z dřívějška, jinak z Macu (jméno uživatele,
    adresa prvního účtu v Mailu). Chybějící položka je ""."""
    ja = dict(_nacti()["ja"])
    ja["jmeno"] = os.getenv("TVOR_JMENO", "").strip() or ja.get("jmeno") or ""
    ja["email"] = os.getenv("TVOR_EMAIL", "").strip() or ja.get("email") or ""
    if sys.platform == "darwin":
        if not ja["jmeno"]:
            try:
                ja["jmeno"] = _sh(["id", "-F"])[1]
            except Exception:
                pass
        if not ja["email"]:
            try:
                ja["email"] = _osa('tell application "Mail" to return item 1 of (email addresses of item 1 of accounts)',
                                   timeout=15)
            except Exception:
                pass
    import posta
    if not posta.email_ok(ja["email"]):
        ja["email"] = ""
    return {"jmeno": " ".join(str(ja["jmeno"]).split())[:80], "email": ja["email"]}


def uloz_identitu(jmeno=None, email_=None):
    import posta
    d = _nacti()
    if jmeno:
        d["ja"]["jmeno"] = " ".join(str(jmeno).split())[:80]
    if email_:
        if not posta.email_ok(email_):
            raise UcetError("neplatný e-mail: %s" % str(email_)[:80])
        d["ja"]["email"] = str(email_).strip()
    _uloz(d)


# ------------------------------------------------------------------------------------------------ Klíčenka
def keychain_uloz(dom, login, heslo):
    """Heslo do Klíčenky (login keychain) jako internetové heslo pro doménu. Vytváří ho nástroj `security`,
    takže ho pak čte bez dalšího povolování."""
    if sys.platform != "darwin":
        raise UcetError("Klíčenka je jen na Macu")
    code, _, err = _sh(["security", "add-internet-password", "-U", "-s", dom, "-a", login or "-", "-r", "htps",
                        "-l", KEYCHAIN_LABEL % dom, "-j", "Založil Tvor %s" % time.strftime("%Y-%m-%d"),
                        "-w", heslo], timeout=20)
    if code != 0:
        raise UcetError("heslo se nepodařilo uložit do Klíčenky: %s" % err[:200])


def keychain_heslo(dom, login=None):
    if sys.platform != "darwin":
        return None
    args = ["security", "find-internet-password", "-s", dom]
    if login:
        args += ["-a", login]
    code, out, _ = _sh(args + ["-w"], timeout=20)
    return out if code == 0 and out else None


# ------------------------------------------------------------------------------------------------ vyplňování
JS_HESLO = r"""(function(p, dom){
  var h = location.hostname.toLowerCase();
  if (!(h === dom || h.slice(-dom.length - 1) === '.' + dom)) return '0|' + h;
  var set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set, n = 0;
  document.querySelectorAll('input[type=password]').forEach(function(e){
    var r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || e.disabled || e.readOnly) return;
    e.focus(); set.call(e, p);
    e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true}));
    n++;
  });
  return n + '|' + h;
})(%s, %s)"""

JS_KOD = r"""(function(k, dom){
  var h = location.hostname.toLowerCase();
  if (!(h === dom || h.slice(-dom.length - 1) === '.' + dom)) return '0|' + h;
  var set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  function put(e, v){ e.focus(); set.call(e, v); e.dispatchEvent(new Event('input', {bubbles: true}));
    e.dispatchEvent(new Event('change', {bubbles: true})); }
  function vis(e){ var r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && !e.disabled && !e.readOnly; }
  var ins = Array.prototype.filter.call(document.querySelectorAll('input'), function(e){
    return vis(e) && /^(text|tel|number|)$/.test((e.getAttribute('type') || '').toLowerCase()); });
  var one = ins.filter(function(e){ return e.maxLength === 1; });
  if (one.length >= k.length) { for (var i = 0; i < k.length; i++) put(one[i], k[i]); return k.length + '|' + h; }
  var a = document.activeElement, t = null;
  if (a && a.tagName === 'INPUT' && vis(a)) t = a;
  t = t || document.querySelector('input[autocomplete=one-time-code]');
  t = t || ins.filter(function(e){ return /code|kod|kód|otp|verif|token|pin/i.test(
        (e.name || '') + ' ' + (e.id || '') + ' ' + (e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || '')); })[0];
  if (!t) return '0|' + h;
  put(t, k); return '1|' + h;
})(%s, %s)"""


def _js(spider, code):
    """JavaScript na tvorově stránce: v majitelově Safari, jinak ve vlastním okně. → text | None (nejde)."""
    sf = spider.my_browser() if hasattr(spider, "my_browser") else None
    if sf is not None:
        return sf.js(code)
    page = getattr(spider, "page", None)
    if page is not None:
        try:
            return str(page.evaluate(code))
        except Exception:
            return None
    return None


def aktualni_url(spider):
    sf = spider.my_browser() if hasattr(spider, "my_browser") else None
    if sf is not None and sf.win is not None:
        try:
            return sf.info()[0]
        except Exception:
            return ""
    page = getattr(spider, "page", None)
    try:
        return page.url if page is not None else ""
    except Exception:
        return ""


def _tap(spider, fy=0.55):
    """Tvor ťukne do okna se stránkou – ať je vidět, že vyplňuje."""
    sf = spider.my_browser() if hasattr(spider, "my_browser") else None
    if sf is not None and hasattr(spider, "_sf_tap"):
        try:
            spider._sf_tap(sf, 0.5, fy)
        except Exception:
            pass


def _klavesnice_do_pole(spider, text, jen_heslo=True):
    """Záloha bez JavaScriptu: napíše text úhozy do pole s fokusem – jen když je v popředí prohlížeč
    a (u hesla) pole je opravdu pole pro heslo. → True/False"""
    import desktop as D
    import permissions
    if not D.IS_MAC:
        return False
    ov = spider.overlay
    own = [p for p in (getattr(ov, "overlay_pid", None), ov.proc.pid if getattr(ov, "proc", None) else None) if p]
    desk = D.get_desktop(own_pids=own)
    app = desk.frontmost_app() or {}
    if "safari" not in _norm(app.get("bundle_id")) + _norm(app.get("name")):
        return False
    if jen_heslo and not permissions.is_secure_field(desk.focused_element()):
        return False
    desk.type_text(text)
    return True


class Sezeni:
    """Stav jedné registrace / přihlášení během úkolu: schválené domény, kód a odkaz z e-mailu."""

    def __init__(self):
        self.schvaleno = set()        # domény, kde majitel odklikl vyplnění hesla
        self.kod = None
        self.odkaz = None
        self.kod_domena = None
        self.login = {}               # doména → přihlašovací jméno

    def vypln_heslo(self, spider, login=None, nove=None):
        url = aktualni_url(spider)
        dom = domena(host_z(url))
        if not dom:
            return "Chyba: nevím, na jaké stránce jsem – otevři nejdřív registrační (nebo přihlašovací) stránku služby."
        login = str(login or self.login.get(dom) or identita()["email"] or "").strip()
        ulozene = keychain_heslo(dom, login or None)
        if nove is None:
            nove = ulozene is None
        if not nove and ulozene is None:
            return ("Pro %s nemám v Klíčence žádné heslo od tvora. Účty, které jsem nezakládal, přihlašuje majitel – "
                    "požádej ho (ask_user)." % dom)
        if dom not in self.schvaleno:
            q = ("Smí tvor vymyslet nové heslo, uložit ho do Klíčenky a vyplnit ho na stránce %s (účet %s)?"
                 if nove else "Smí tvor vyplnit uložené heslo z Klíčenky na stránce %s (účet %s)?") % (host_z(url), login or "?")
            if not spider.confirm(q):
                return "Majitel nepovolil vyplnit heslo na %s. Nezkoušej to obejít; dokonči, co jde, a řekni mu to." % dom
            self.schvaleno.add(dom)
        heslo = ulozene if not nove else None
        if nove:
            heslo = nove_heslo()
            keychain_uloz(dom, login, heslo)
        self.login[dom] = login
        try:
            spider.say("🔑 Vyplňuju heslo z Klíčenky")
        except Exception:
            pass
        _tap(spider)
        out = _js(spider, JS_HESLO % (json.dumps(heslo), json.dumps(dom)))
        if out is not None:
            n, _, h = out.partition("|")
            if n.strip() not in ("", "0"):
                return ("Heslo vyplněno do %s pole na %s (%s). Heslo neznáš a nepotřebuješ ho; pokračuj ve formuláři."
                        % (n.strip(), h, "nové, uložené v Klíčence" if nove else "z Klíčenky"))
            if not stejna_domena(h, dom):
                return "Chyba: stránka mezitím přešla na %s – heslo jsem nevyplnil. Vrať se na %s." % (h, dom)
        if _klavesnice_do_pole(spider, heslo):
            return ("Heslo napsáno do pole s kurzorem (%s). Je-li ve formuláři ještě pole „heslo znovu“, klikni do něj "
                    "(use_computer, jen klik) a zavolej ucet_vypln_heslo znovu s nove=false." % ("nové, v Klíčence" if nove else "z Klíčenky"))
        return ("Pole pro heslo jsem nenašel. Klikni přes use_computer do pole pro heslo (jen klik, nic nepiš) a zavolej "
                "ucet_vypln_heslo znovu s nove=false – heslo už je v Klíčence." if nove else
                "Pole pro heslo jsem nenašel. Klikni do něj přes use_computer (jen klik) a zavolej ucet_vypln_heslo znovu.")

    def overeni(self, spider, minut=30, sluzba=""):
        dom = domena(host_z(aktualni_url(spider))) or domena(host_z(sluzba))
        if not dom:
            return "Chyba: nevím, od jaké služby e-mail čekám (dej sluzba=adresa služby)."
        try:
            spider.say("📬 Koukám do pošty")
        except Exception:
            pass
        try:
            zpravy = nacti_postu(minut)
        except Exception as e:
            return ("Do aplikace Mail se nedostanu (%s). Otevři majitelův webmail v Safari (open_url) a najdi e-mail od %s, "
                    "nebo se zeptej majitele (ask_user)." % (str(e)[:150], dom))
        z = vyber_overovaci(zpravy, dom)
        if not z:
            return ("Ověřovací e-mail od %s zatím nepřišel (posledních %d min). Počkej chvíli a zavolej ucet_overeni znovu "
                    "(nejvýš 3×); pak se zeptej majitele." % (dom, minut))
        self.kod, self.odkaz, self.kod_domena = z["kod"], z["odkaz"], dom
        casti = ["E-mail od %s: „%s“." % (z["od"], z["predmet"][:120])]
        if z["kod"]:
            casti.append("Je v něm ověřovací kód (%d znaků) – vyplň ho ucet_vypln_kod." % len(z["kod"]))
        if z["odkaz"]:
            casti.append("Je v něm ověřovací odkaz na %s – otevři ho ucet_otevri_odkaz." % host_z(z["odkaz"]))
        if not z["kod"] and not z["odkaz"]:
            casti.append("Kód ani odkaz jsem v něm nenašel. Začátek textu: " + z["text"][:400])
        return " ".join(casti)

    def vypln_kod(self, spider):
        if not self.kod:
            return "Kód nemám – nejdřív ucet_overeni."
        dom = domena(host_z(aktualni_url(spider)))
        if not stejna_domena(dom, self.kod_domena):
            return "Chyba: kód je od %s, ale stránka je %s – nevyplním ho jinam." % (self.kod_domena, dom or "?")
        _tap(spider, 0.45)
        out = _js(spider, JS_KOD % (json.dumps(self.kod), json.dumps(dom)))
        if out and out.partition("|")[0].strip() not in ("", "0"):
            return "Kód vyplněn. Pokračuj (potvrď formulář)."
        if _klavesnice_do_pole(spider, self.kod, jen_heslo=False):
            return "Kód napsán do pole s kurzorem. Pokračuj (potvrď formulář)."
        return "Pole pro kód jsem nenašel – klikni do něj přes use_computer (jen klik) a zavolej ucet_vypln_kod znovu."

    def otevri_odkaz(self, spider):
        if not self.odkaz:
            return "Odkaz nemám – nejdřív ucet_overeni."
        return spider.open(self.odkaz)


# ------------------------------------------------------------------------------------------------ pošta
MAIL_SRC = '''on run argv
  set n to (item 1 of argv) as integer
  set d to (current date) - n * minutes
  set out to ""
  tell application "Mail"
    set msgs to (messages of inbox whose date received > d)
    set k to 0
    repeat with m in msgs
      set k to k + 1
      if k > 15 then exit repeat
      set s to source of m
      if (length of s) > 300000 then set s to text 1 thru 300000 of s
      set out to out & "@@TVOR-ZPRAVA@@" & s
    end repeat
  end tell
  return out
end run'''


def _text_zpravy(msg):
    """(prostý text, html) ze zprávy – dekóduje base64 / quoted-printable."""
    plain, htm = [], []
    for part in msg.walk():
        if part.is_multipart():
            continue
        ct = part.get_content_type()
        if ct not in ("text/plain", "text/html"):
            continue
        try:
            t = part.get_content()
        except Exception:
            raw = part.get_payload(decode=True) or b""
            t = raw.decode(part.get_content_charset() or "utf-8", "replace")
        (plain if ct == "text/plain" else htm).append(str(t))
    return "\n".join(plain), "\n".join(htm)


def rozeber(src):
    """Zdroj e-mailu → {"od", "predmet", "text", "odkazy"}"""
    msg = email.message_from_string(src, policy=email.policy.default)
    plain, htm = _text_zpravy(msg)
    odkazy = [html.unescape(h) for h in re.findall(r"""href\s*=\s*["']([^"']+)["']""", htm, re.I)]
    odkazy += re.findall(r"https?://[^\s<>\"')\]]+", plain)
    text = plain or re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", htm))
    return {"od": str(msg.get("From") or ""), "predmet": str(msg.get("Subject") or ""),
            "datum": str(msg.get("Date") or ""), "text": " ".join(html.unescape(text).split()),
            "odkazy": [o for o in odkazy if o.lower().startswith("https://")]}


def nacti_postu(minut=30):
    raw = _osa(MAIL_SRC, max(1, min(240, int(minut or 30))), timeout=120)
    return [rozeber(s) for s in raw.split("@@TVOR-ZPRAVA@@")[1:] if s.strip()]


KOD_RX = re.compile(r"(?<![\w-])(\d{4,8}|[A-Z0-9]{3}-[A-Z0-9]{3}|\d{3} \d{3})(?![\w-])")
KOD_SLOVA = re.compile(r"(k[oó]d|code|ov[eě][rř]|verif|confirm|potvr|one[- ]time|otp|pin|jednor[aá]z|bestätig|aktiv)", re.I)
ODKAZ_SLOVA = re.compile(r"(verif|confirm|activat|validat|potvr|over|aktiv|welcome|registr|signup|sign-up|email)", re.I)
ODKAZ_NE = re.compile(r"(unsubscribe|odhl[aá]s|privacy|terms|help|support|preferences|facebook\.com|twitter\.com|x\.com/|"
                      r"instagram\.com|linkedin\.com|youtube\.com|\.png|\.jpg|\.gif)", re.I)


def najdi_kod(text):
    """Ověřovací kód: číslo/kód poblíž slov „kód“, „code“, „ověření“… (rok ani PSČ ne)."""
    for m in KOD_RX.finditer(text):
        okoli = text[max(0, m.start() - 120): m.end() + 60]
        k = m.group(1)
        if re.fullmatch(r"(19|20)\d\d", k):
            continue
        if KOD_SLOVA.search(okoli):
            return k.replace(" ", "")
    return None


def vyber_overovaci(zpravy, dom):
    """Nejnovější e-mail od dané domény (odesílatel nebo odkazy) → {"od", "predmet", "kod", "odkaz", "text"} | None"""
    kandidati = []
    for z in zpravy:
        od = z.get("od") or ""
        adr = re.findall(r"[\w.+-]+@([\w.-]+)", od)
        ze_sluzby = any(stejna_domena(a, dom) for a in adr)
        jmeno = dom.split(".")[0]
        if not ze_sluzby and not (jmeno and len(jmeno) >= 3 and jmeno in _norm(od + " " + z.get("predmet", ""))):
            continue
        odkazy = [o for o in z.get("odkazy") or [] if not ODKAZ_NE.search(o)]
        vlastni = [o for o in odkazy if stejna_domena(host_z(o), dom)]
        odkaz = next((o for o in vlastni if ODKAZ_SLOVA.search(o)), None)
        kod = najdi_kod(z.get("predmet", "") + " " + z.get("text", ""))
        kandidati.append({"od": od, "predmet": z.get("predmet", ""), "kod": kod, "odkaz": odkaz, "text": z.get("text", ""),
                          "datum": z.get("datum", "")})
    if not kandidati:
        return None
    try:
        from email.utils import parsedate_to_datetime
        kandidati.sort(key=lambda k: parsedate_to_datetime(k["datum"]).timestamp() if k["datum"] else 0)
    except Exception:
        pass
    s_obsahem = [k for k in kandidati if k["kod"] or k["odkaz"]]
    return (s_obsahem or kandidati)[-1]


# ------------------------------------------------------------------------------------------------ nástroje pro mozek
ROLE = """ZAKLÁDÁNÍ ÚČTŮ
Když úkol potřebuje službu, kde majitel nemá účet (nebo o to požádá), založ ho sám, viditelně v jeho Safari:
1. ucet_zacit(sluzba, url) – zjistí, jestli účet už není, a dá ti jméno a e-mail majitele. Účet zakládej VŽDY na jeho skutečné jméno a e-mail.
2. Otevři registraci (open_url) a formulář vyplň přes use_computer (jméno, e-mail, souhlas s podmínkami). Hesla ani kódy přes use_computer NIKDY nepiš.
3. Heslo: ucet_vypln_heslo – tvor ho vymyslí, uloží do Klíčenky a vyplní (ty ho neuvidíš). Pak formulář odešli.
4. Ověření e-mailem: ucet_overeni → ucet_vypln_kod nebo ucet_otevri_odkaz.
5. Na konci ucet_hotovo(sluzba, url, login).
Přihlášení do účtu, který založil tvor: na přihlašovací stránce ucet_vypln_heslo(nove=false).
CAPTCHA („nejsem robot“, obrázky), ověření přes SMS/telefon, platební údaje a „Přihlásit přes Google/Apple“ dělá majitel: požádej ho ask_user a pak pokračuj.
Nikdy: falešné údaje, druhý účet na stejné službě, účty pro jiné lidi, hromadné registrace, marketingové souhlasy navíc."""

TOOLS = [
    {"name": "ucet_zacit", "description": "Před založením účtu: zkontroluje, že na službě ještě účet není, a vrátí jméno a e-mail majitele. "
                                         "jmeno/email vyplň jen tehdy, když ti je majitel právě řekl (uloží se).",
     "input_schema": {"type": "object", "required": ["sluzba", "url"], "properties": {
         "sluzba": {"type": "string", "description": "název služby, např. Canva"},
         "url": {"type": "string", "description": "adresa služby, např. https://www.canva.com"},
         "jmeno": {"type": "string"}, "email": {"type": "string"}}}},
    {"name": "ucet_vypln_heslo", "description": "Vyplní heslo do polí pro heslo na aktuální stránce. Nové heslo vymyslí a uloží do Klíčenky "
                                               "(registrace), uložené použije (přihlášení). Heslo nikdy neuvidíš.",
     "input_schema": {"type": "object", "properties": {
         "login": {"type": "string", "description": "přihlašovací jméno/e-mail (výchozí: e-mail majitele)"},
         "nove": {"type": "boolean", "description": "true = registrace (nové heslo), false = přihlášení / pole „heslo znovu“"}}}},
    {"name": "ucet_overeni", "description": "Najde v aplikaci Mail ověřovací e-mail od služby na aktuální stránce (kód nebo odkaz).",
     "input_schema": {"type": "object", "properties": {
         "minut": {"type": "integer", "description": "jak staré e-maily (výchozí 30)"},
         "sluzba": {"type": "string", "description": "adresa služby, když stránka není otevřená"}}}},
    {"name": "ucet_vypln_kod", "description": "Vyplní ověřovací kód z e-mailu do pole na stránce služby.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ucet_otevri_odkaz", "description": "Otevře ověřovací odkaz z e-mailu v Safari.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ucet_hotovo", "description": "Zapíše založený účet do evidence (bez hesla – to je v Klíčence).",
     "input_schema": {"type": "object", "required": ["sluzba", "url"], "properties": {
         "sluzba": {"type": "string"}, "url": {"type": "string"}, "login": {"type": "string"},
         "poznamka": {"type": "string", "description": "k čemu účet je, co ještě chybí (např. ověřit telefon)"}}}},
]
NAMES = tuple(t["name"] for t in TOOLS)
NAMES_CS = {
    "ucet_zacit": "ucet_zacit (zjistí, jestli účet už je, a dá údaje majitele)",
    "ucet_vypln_heslo": "ucet_vypln_heslo (heslo z Klíčenky do pole – ty ho nevidíš)",
    "ucet_overeni": "ucet_overeni (ověřovací e-mail v Mailu)",
    "ucet_vypln_kod": "ucet_vypln_kod (vyplní kód z e-mailu)",
    "ucet_otevri_odkaz": "ucet_otevri_odkaz (otevře ověřovací odkaz)",
    "ucet_hotovo": "ucet_hotovo (zapíše založený účet)",
}


def sezeni(spider):
    s = getattr(spider, "_ucty_sezeni", None)
    if s is None:
        s = Sezeni()
        try:
            spider._ucty_sezeni = s
        except Exception:
            pass
    return s


def handle(name, args, spider):
    args = args if isinstance(args, dict) else {}
    s = sezeni(spider)
    if name == "ucet_zacit":
        if args.get("jmeno") or args.get("email"):
            uloz_identitu(args.get("jmeno"), args.get("email"))
        url = str(args.get("url") or "")
        if not host_z(url):
            return "Chyba: dej adresu služby (url), např. https://www.canva.com."
        u = najdi(url) or najdi(args.get("sluzba") or "")
        if u:
            return ("Účet na %s už je (založen %s, přihlášení %s, heslo v Klíčence). Nezakládej druhý – přihlas se: "
                    "otevři přihlašovací stránku a zavolej ucet_vypln_heslo(nove=false)." % (u["sluzba"], u["zalozeno"], u["login"]))
        ja = identita()
        chybi = [k for k in ("jmeno", "email") if not ja[k]]
        if chybi:
            return ("Neznám %s majitele. Zeptej se ho (ask_user) a zavolej ucet_zacit znovu s jmeno/email."
                    % " a ".join({"jmeno": "jméno", "email": "e-mail"}[k] for k in chybi))
        s.login[domena(host_z(url))] = ja["email"]
        try:
            spider.say("📝 Zakládám účet: %s" % (args.get("sluzba") or domena(host_z(url))))
        except Exception:
            pass
        return ("Můžeš zakládat. Údaje majitele: jméno %s, e-mail %s. Otevři registraci na %s, vyplň jméno a e-mail přes "
                "use_computer, heslo přes ucet_vypln_heslo(nove=true)." % (ja["jmeno"], ja["email"], domena(host_z(url))))
    if name == "ucet_vypln_heslo":
        nove = args.get("nove")
        return s.vypln_heslo(spider, login=args.get("login"), nove=None if nove is None else bool(nove))
    if name == "ucet_overeni":
        try:
            minut = int(args.get("minut") or 30)
        except (TypeError, ValueError):
            minut = 30
        return s.overeni(spider, minut, args.get("sluzba") or "")
    if name == "ucet_vypln_kod":
        return s.vypln_kod(spider)
    if name == "ucet_otevri_odkaz":
        return s.otevri_odkaz(spider)
    if name == "ucet_hotovo":
        dom = domena(host_z(args.get("url")))
        z = zapis(args.get("sluzba"), args.get("url"), args.get("login") or s.login.get(dom) or identita()["email"],
                  args.get("poznamka"))
        try:
            spider.stash("Nový účet: " + z["sluzba"], z["url"], "Přihlášení %s · heslo v Klíčence" % z["login"], kind="read")
        except Exception:
            pass
        return "Zapsáno: %s (%s). Teď pokračuj v původním úkolu, nebo ukonči práci (finish)." % (z["sluzba"], z["domena"])
    return "Neznámý nástroj " + str(name)


# ------------------------------------------------------------------------------------------------ příkazy
def prikaz(task):
    """„založ (mi) účet na Canvě“, „zaregistruj mě na etsy.com“, „účty“ → ("ucet", co) / ("ucty", "") / None"""
    raw = " ".join(str(task or "").split())
    n = _norm(raw).rstrip(" ?!.")
    if n in ("ucty", "moje ucty", "jake mam ucty", "zalozene ucty", "seznam uctu"):
        return ("ucty", "")
    m = re.match(r"^(?:zalo[zž]|vytvo[rř]|ud[eě]lej|zaregistruj)(?: mi| m[eě]| se)?(?: (?:nov[yý] )?[uú][cč]et)?"
                 r"(?: (?:na|v|ve|do|pro))?\s*:?\s*(.+)$", raw, re.I)
    if m and re.search(r"[uú][cč]et|registr", raw, re.I):
        return ("ucet", m.group(1).strip())
    return None


def zadani(co):
    return ("Založ mi účet: %s. Postupuj podle ZAKLÁDÁNÍ ÚČTŮ (začni ucet_zacit). Když je hotovo, řekni v jedné větě, "
            "na čem je účet, pod jakým e-mailem a jestli ještě něco čeká na mě (CAPTCHA, telefon)." % co)


def proved(cmd, client, spider, run_task):
    if cmd[0] == "ucty":
        return {"answer": "### 🔑 Účty od tvora\n" + ucty_cs(), "sources": []}
    res = run_task(client, spider, zadani(cmd[1])) or {}
    return {"answer": "### 🔑 Nový účet\n" + str(res.get("answer") or ""), "sources": res.get("sources") or []}
