# -*- coding: utf-8 -*-
"""
klony.py – Tvor si pustí klony: každý dělá jednu sociální síť (Facebook, Instagram, TikTok) a běží najednou.

Mac má jednu myš a jednu klávesnici, takže opravdu souběžně klikat nejde.  Proto:
  * RUCE – myš a klávesnici drží vždy jen jeden klon (fronta podle příchodu).  Bere si je jen na krok
    use_computer (napsat komentář, kliknout Sledovat) a hned po něm je pustí dalšímu.
  * Všechno ostatní běží souběžně: přemýšlení (model), čtení stránek ve vlastním okně Safari přes AppleScript
    a JavaScript (bez myši a bez fokusu), pauzy mezi komentáři, které hlídá socialni.py.
  * Každý klon má vlastní okno Safari ve své dlaždici a vlastního pavouka (overlay.py --klon), který sedí na
    horní hraně svého okna se jmenovkou sítě.  Klon, který má zrovna ruce, má okno orámované naplno.

Limity, přepínače a historie jsou ty ze socialni.py.  Klony jen pouští kolo pro každou síť zvlášť a souběžně
(socialni.kolo(…, sit=…)) a každému dají vlastní příznaky politiky; do globální POLICY je promítne jen ten,
kdo zrovna drží ruce.

Příkazy (do_task):  „klony“ (zapnout a hned pustit kolo), „klony stop“ (zpátky jeden Tvor), „klony zpráva“.
"""
import contextlib
import inspect
import json
import os
import re
import sys
import threading
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "doupe", "socialni")      # testy přepisují


def profil_chrome():
    """Vlastní profil Chrome pro klony (Tvorův, ne majitelův): Chrome se v něm s laděním na nic neptá
    (žádné „Povolit“) a přihlášení si pamatuje.  Hesla do něj nedává Chrome, píše je Tvor z Účtů (trezor)."""
    env = os.getenv("TVOR_CHROME_PROFIL")
    if env:
        return os.path.expanduser(env)
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Tvor/Chrome")
    return os.path.join(HERE, "doupe", "chrome")

SITE = ("facebook", "instagram", "tiktok")
JMENA = {"facebook": "FACEBOOK", "instagram": "INSTAGRAM", "tiktok": "TIKTOK"}
DOMENY = {"facebook": "facebook.com", "instagram": "instagram.com", "tiktok": "tiktok.com"}
MAX_KLONU = 3
CEKAT_PRIHLASENI_S = 600          # klon u přihlášení počká na majitele nejvýš 10 minut
SEZENI_S = float(os.getenv("KLONY_SEZENI_S") or 1200)    # tak dlouho jedou klony kola za sebou bez čekání na ostatní
MIN_KOLO_S = 20.0                 # kratší kolo = něco nehraje (síť nic nenabídla, chyba) → klon další kolo nepustí
CHROME_MIN_W = 500                # užší okno Chrome na Macu neudělá (dlaždice by se jinak překrývaly naslepo)
POLE_POLITIKY = (("social_round", False), ("social_follow_until", 0.0), ("social_post_until", 0.0),
                 ("social_send_until", 0.0),
                 ("social_like_until", 0.0))
STAVY = {"start": "vylézá", "premysli": "přemýšlí", "ceka": "čeká na myš", "ruce": "má myš",
         "hotovo": "hotovo", "chyba": "chyba", "konec": "zastaveno", "prihlasit": "přihlas se",
         "prihlasuje": "přihlašuje se"}
STOP_NAMES = ("TaskStopped", "UserQuit", "BrowserClosed", "StopRequested")


def _fold(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return " ".join(re.sub(r"[^\w ]+", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def _je_stop(e):
    return type(e).__name__ in STOP_NAMES


# --------------------------------------------------------------------------------------------- volba majitele
def _cesta():
    return os.path.join(BASE, "klony.json")


def nastaveni():
    try:
        with open(_cesta(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _uloz(**kw):
    d = nastaveni()
    d.update(kw)
    os.makedirs(BASE, exist_ok=True)
    tmp = _cesta() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _cesta())
    return d


def zapnute():
    return bool(nastaveni().get("zapnuto"))


_OKNA_LOCK = threading.Lock()


def okno_site(sit):
    """Id karty Chromu, ve které klon té sítě pracoval minule (po restartu Tvora ji vezme znovu)."""
    v = (nastaveni().get("okna") or {}).get(sit)
    return str(v) if v else None


def zapamatuj_okno(sit, tid):
    with _OKNA_LOCK:
        o = dict(nastaveni().get("okna") or {})
        o[sit] = str(tid)
        _uloz(okna=o)


VYCHOZI_SKINY = {"facebook": "widow", "instagram": "sunny", "tiktok": "mask"}   # každý klon jiný druh


def skiny_nabidka():
    """[{id, name}] – panáčci ze Šatny, ze kterých si majitel vybírá pro každého klona (karta KLONY)."""
    try:
        import locker
        return [{"id": k["id"], "name": k.get("name") or k["id"]} for k in locker.skin_list()]
    except Exception:
        return []


def skiny_site():
    """{síť: skin} – jakého panáčka má klon které sítě.  Nenastavené: každá síť jiného, ať jdou klony poznat."""
    ids = [k["id"] for k in skiny_nabidka()]
    ulozene = nastaveni().get("skiny") or {}
    out = {}
    for i, sit in enumerate(SITE):
        v = ulozene.get(sit) if isinstance(ulozene, dict) else None
        vychozi = VYCHOZI_SKINY.get(sit)
        out[sit] = v if v in ids else (vychozi if vychozi in ids else (ids[(i + 1) % len(ids)] if ids else ""))
    return out


def skin_site(sit):
    return skiny_site().get(sit) or ""


def nastav_skin(sit, skin):
    """Majitel vybral klonu panáčka (karta KLONY).  → věta pro kartu, nebo None, když síť nebo skin neexistuje."""
    sit, skin = str(sit or ""), str(skin or "").strip().lower()
    nab = {k["id"]: k["name"] for k in skiny_nabidka()}
    if sit not in SITE or skin not in nab:
        return None
    with _OKNA_LOCK:
        sk = dict(nastaveni().get("skiny") or {})
        sk[sit] = skin
        _uloz(skiny=sk)
    return "%s: klon bude %s." % ({"facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok"}.get(sit, sit), nab[skin])


def zapni():
    return _uloz(zapnuto=True)


def vypni():
    return _uloz(zapnuto=False)


def umi_site(socialni):
    """Sítě, které socialni.py umí projít (kolo s parametrem sit).  Starší socialni umí jen Facebook."""
    if not prijima(getattr(socialni, "kolo", None), "sit"):
        return ("facebook",)
    nab = tuple(s for s in (getattr(socialni, "SITE", None) or ("facebook",)) if s in SITE)
    return nab or ("facebook",)


def zapnute_site(socialni):
    """Sítě zapnuté přepínači na kartě SÍTĚ, které umí kolo (nejvýš MAX_KLONU)."""
    umi = umi_site(socialni)
    try:
        cin = socialni.cinnosti()
    except Exception:
        cin = {"facebook": True}
    return [s for s in SITE if s in umi and cin.get(s)][:MAX_KLONU]


def site_na_rade(socialni, start=False, t=None):
    """Sítě pro tohle kolo klonů: zapnuté a mají co dělat; ze smyčky jen ty, na které už přišla řada."""
    out = []
    for s in zapnute_site(socialni):
        try:
            if start:
                ok = bool(socialni.plan_kola(s, t)) and not socialni.sst(s).get("running")
            else:
                ok = socialni.na_rade(t=t, sit=s) == s
        except Exception:
            ok = False
        if ok:
            out.append(s)
    return out


# --------------------------------------------------------------------------------------------- Chrome
PRIHLASENI = {"facebook": ("facebook.com", "c_user"), "instagram": ("instagram.com", "sessionid"),
              "tiktok": ("tiktok.com", "sessionid")}
UVOD = {"facebook": "https://www.facebook.com/", "instagram": "https://www.instagram.com/",
        "tiktok": "https://www.tiktok.com/"}
LOGIN = {"facebook": "https://www.facebook.com/login/", "instagram": "https://www.instagram.com/accounts/login/",
         "tiktok": "https://www.tiktok.com/login"}


LOGIN_HESLO = dict(LOGIN, tiktok="https://www.tiktok.com/login/phone-or-email/email")   # formulář jméno + heslo

# Formulář přihlášení: viditelné pole hesla, pole jména před ním a tlačítko odeslání (souřadnice v okně klona).
_FORMULAR_JS = r"""(function(){
  function vid(e){ if(!e) return false; var r=e.getBoundingClientRect(), s=getComputedStyle(e);
    return r.width>4 && r.height>4 && s.visibility!=='hidden' && s.display!=='none' && r.bottom>0 && r.top<innerHeight; }
  function st(e){ if(!e) return null; var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; }
  var p=[].slice.call(document.querySelectorAll('input[type=password]')).filter(vid)[0];
  if(!p) return JSON.stringify({p:null});
  var f=p.form||document;
  var u=[].slice.call(f.querySelectorAll('input[type=text],input[type=email],input[type=tel],input:not([type])'))
    .filter(vid).filter(function(e){ return e.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING; }).pop();
  var b=[].slice.call(f.querySelectorAll('button[type=submit],input[type=submit],button[name=login],[data-e2e=login-button]'))
    .filter(vid)[0];
  return JSON.stringify({u:st(u), p:st(p), b:st(b), pn:(p.value||'').length});
})()"""
# Lišta souhlasu s cookies před formulářem: jen volitelné odmítnout (nic navíc nepovolovat).
_COOKIES_JS = r"""(function(){
  var rx=/^(odmítnout volitelné|odmítnout volitelné soubory cookie|odmítnout vše|decline optional cookies|decline optional|only allow essential cookies|povolit pouze nezbytné|reject all|reject optional cookies)/i;
  var b=[].slice.call(document.querySelectorAll('button,[role=button]')).filter(function(e){
    var r=e.getBoundingClientRect(); return r.width>4 && r.height>4 && rx.test((e.innerText||e.getAttribute('aria-label')||'').trim()); })[0];
  if(!b) return '';
  var r=b.getBoundingClientRect(); return JSON.stringify([r.left+r.width/2, r.top+r.height/2]);
})()"""
OVERENI_URL_RX = re.compile(r"checkpoint|two_step|two_factor|twofactor|challenge|captcha|/codesubmit|auth_platform|"
                            r"/verify|login_approvals|recover", re.I)
OVERENI_TEXT_RX = re.compile(r"ověřovací kód|zadejte kód|zadej kód|bezpečnostní kód|kód z|potvrďte, že jste|"
                             r"ověřte, že jste|ověření ve dvou krocích|dvoufázové|security code|enter the code|"
                             r"verification code|two-factor|captcha|confirm it'?s you|verify it'?s you|"
                             r"drag the slider|přetáhněte", re.I)
SPATNE_TEXT_RX = re.compile(r"nesprávné heslo|heslo.{0,30}(není správné|nesprávné|neplatné)|špatné heslo|"
                            r"incorrect password|wrong password|password (you entered|was) incorrect|"
                            r"nepodařilo se nám najít|neodpovídá žádnému účtu|doesn'?t match any account|"
                            r"maximum number of attempts|příliš mnoho pokusů", re.I)


def prihlas_sam(karta, sit, udaje, susenky, cekej=time.sleep, stop=None, limit_s=35.0):
    """Klon se přihlásí sám: v okně klona otevře přihlášení sítě, napíše jméno a heslo z Účtů (trezor) a odešle.
    Heslo jde rovnou do pole přes Input.insertText – nikam se neukládá, neloguje ani neukazuje.
    udaje = (login, heslo); susenky = () -> sušenky Chromu (jen jména a domény).
    → "ok" | "overeni" (kód, captcha – musí majitel) | "spatne" (síť heslo nevzala) | "formular" (pole nenašel)
      | "nevyslo" (po limit_s pořád nepřihlášený)"""
    login_, heslo = udaje
    karta.open(LOGIN_HESLO.get(sit) or LOGIN[sit], timeout=15.0)

    def najdi():
        try:
            return json.loads(karta.js(_FORMULAR_JS) or "{}") or {}
        except ValueError:
            return {}
    f = najdi()
    if not f.get("p"):
        try:
            c = json.loads(karta.js(_COOKIES_JS) or "null")
        except ValueError:
            c = None
        if c:
            karta.klik(c[0], c[1])
            cekej(1.0)
            f = najdi()
    if not f.get("p"):
        return "formular"
    vse = "cmd+a" if sys.platform == "darwin" else "ctrl+a"     # vybrat, co v poli zbylo (staré jméno)
    if f.get("u"):
        karta.klik(*f["u"])
        karta.klavesa(vse)
        karta.klavesa("Backspace")
        karta.pis(login_, stop=stop)
    karta.klik(*f["p"])
    karta.klavesa(vse)
    karta.klavesa("Backspace")
    karta.vloz_tajne(heslo)
    cekej(0.4)
    f = najdi() or f
    if f.get("b"):
        karta.klik(*f["b"])
    else:
        karta.klavesa("Return")
    konec = time.monotonic() + limit_s
    while time.monotonic() < konec:
        if stop is not None and stop.is_set():
            return "nevyslo"
        cekej(1.5)
        if prihlasen(susenky(), sit):
            return "ok"
        try:
            url, _ = karta.info()
            text = karta.js("(document.body && document.body.innerText || '').slice(0, 4000)") or ""
        except Exception:
            continue
        if OVERENI_URL_RX.search(url or "") or OVERENI_TEXT_RX.search(text):
            return "overeni"
        if SPATNE_TEXT_RX.search(text):
            return "spatne"
    return "nevyslo"


def prihlasen(susenky, sit):
    """Je v Chromu někdo přihlášený na síti?  Jen podle jména a domény sušenky – hodnoty se nikdy nečtou."""
    dom, jmeno = PRIHLASENI.get(sit, ("", ""))
    for c in susenky or ():
        d = str(c.get("domain") or "").lstrip(".").lower()
        if c.get("name") == jmeno and (d == dom or d.endswith("." + dom)) and c.get("value"):
            return True
    return False


def susenky_chromu(prohlizec):
    try:
        return prohlizec.br.call("Storage.getCookies", timeout=15).get("cookies") or []
    except Exception:
        return []


def zapni_site(socialni):
    """Majitel pustil klony výslovně („klony“, přepínač): každá síť, kterou Sítě umí, dostane klona – zapne
    síť na kartě SÍTĚ (co na ní klon dělá, dál rozhodují přepínače činností).  → nově zapnuté sítě"""
    out = []
    try:
        cin = socialni.cinnosti()
    except Exception:
        return out
    for s in umi_site(socialni)[:MAX_KLONU]:
        if s in cin and not cin.get(s):
            try:
                socialni.nastav_cinnost(s, True)
                out.append(s)
            except Exception:
                pass
    return out


def rozhodni(site, susenky, chrome_ok):
    """Kde který klon pracuje: „chrome“ (vlastní myš ve svém okně majitelova Chromu), „prihlasit“ (síť v Chromu
    nemá přihlášení: klon otevře přihlášení ve svém okně a počká na majitele – jednou, pak si ho Chrome pamatuje),
    „safari“ (jen Facebook, když Chrome připojený není – jako dřív) nebo „nejde“.  Facebook bez přihlášení v Chromu
    nejde do Safari: Safari by se při práci zvedalo přes okna ostatních klonů.  → {sit: kde}"""
    out = {}
    for s in site:
        if chrome_ok:
            out[s] = "chrome" if prihlasen(susenky, s) else "prihlasit"
        else:
            out[s] = "safari" if s == "facebook" else "nejde"
    return out


ROLE_KLON = ("\n\nJSI KLON TVORA: souběžně s tebou pracují další klony, každý na jiné síti a ve svém okně. Ty máš "
             "vlastní okno Chrome a v něm vlastní myš a klávesnici – skutečná myš patří majiteli. Pracuj jen ve "
             "svém okně: stránky otevírej nástrojem open_url (otevře je u tebe), klikání a psaní dělej krokem "
             "use_computer. Jiné aplikace, okna ani karty neotvírej a nic nezavírej.")

_PREPIS = ((r"v majitelově Safari", "ve svém okně majitelova Chromu"), (r"[Vv] Safari otevři", "Otevři"),
           (r"\bOkno Safari\b", "Své okno"), (r"\bokno Safari\b", "své okno"), (r"\bv Safari\b", "ve svém okně"),
           (r"\bSafari\b", "Chrome"))


def pro_chrome(text):
    """Zadání a role ze socialni.py mluví o Safari – klon v Chromu dostane totéž o svém okně."""
    out = str(text or "")
    for a, b in _PREPIS:
        out = re.sub(a, b, out)
    return out


def run_task_klona(run_task, chrome, system_klon=""):
    """run_task pro klona: v Chromu se texty přepíšou na „své okno“ a role dostane poznámku o klonech."""
    def rt(client, spider, task, history=None, extra=None):
        if chrome:
            task = pro_chrome(task)
            if extra is not None and isinstance(getattr(extra, "system", None), str):
                extra.system = pro_chrome(extra.system) + system_klon
                if isinstance(getattr(extra, "pc_rules", None), str):
                    extra.pc_rules = pro_chrome(extra.pc_rules)
            sf = getattr(spider, "sf", None)
            if extra is not None and getattr(sf, "vlastni_mys", False):
                if hasattr(extra, "adresa"):          # adresní řádek vlastního okna, ne předního okna Chromu
                    extra.adresa = lambda: (sf.info() or ("",))[0]
                if hasattr(extra, "text_stranky"):    # text vlastní karty: varování sítě klon pozná sám
                    extra.text_stranky = lambda: sf.text()[:200000]
                if hasattr(extra, "vstup"):           # vlastní myš a klávesnice jen v kartě: majitelovi nepřekáží,
                    extra.vstup = lambda: 0.0         # takže kvůli jeho práci nekončí (klon v Safari uhne dál)
        return run_task(client, spider, task, history=history, extra=extra) if history is not None else \
            run_task(client, spider, task, extra=extra)
    return rt


def prijima(fn, param):
    try:
        return fn is not None and param in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


_ZAP = {"klony", "klony start", "klony spust", "spust klony", "pust klony", "pustit klony", "site klony",
        "naklonuj se", "vytvor klony", "klony site"}
_VYP = {"klony stop", "klony vypni", "zastav klony", "vypni klony", "site klony stop", "bez klonu"}
_ZPRAVA = {"klony zprava", "klony co", "co delaji klony"}
_ODESLI = {"klony odesli", "klony odeslat"}


def prikaz(task):
    t = _fold(task)
    if t in _ZAP:
        return ("start", None)
    if t in _VYP:
        return ("stop", None)
    if t in _ZPRAVA:
        return ("zprava", None)
    if t in _ODESLI:
        return ("odesli", None)
    return None


# --------------------------------------------------------------------------------------------- K odeslání
def ma_varovani(socialni):
    try:
        return bool(getattr(socialni, "ma_varovani", lambda: False)())
    except Exception:
        return False


def k_odeslani_chrome(socialni):
    """Text z K odeslání, který majitel odklikl a který vznikl v klonu (Chrome) a je na řadě (po pauze)."""
    f = getattr(socialni, "k_odeslani", None)
    if not prijima(f, "prohlizec"):
        return None
    try:
        return f(prohlizec="chrome")
    except Exception:
        return None


def dalsi_k_odeslani(socialni):
    """Odkliknutý text z klona, který se odešle teď: nejdřív ten, jehož síť má po pauze, jinak první v řadě
    (socialni.odesli na pauzu té sítě počká).  Podle jeho sítě se staví okno klona."""
    if not prijima(getattr(socialni, "odesli", None), "prohlizec"):
        return None
    if ma_varovani(socialni):                 # síť varovala: nic se neodesílá, dokud majitel Sítě znovu nezapne
        return None
    x = k_odeslani_chrome(socialni)
    if x is not None:
        return x
    try:
        xs = [x for x in socialni.fronta() if x.get("stav") == "schvaleno" and x.get("prohlizec") == "chrome"]
    except Exception:
        return None
    return xs[0] if xs else None


def odesilac(socialni):
    """kolo_fn pro Hejno.kolo: klon odešle jeden text své sítě, který majitel odklikl (nic jiného)."""
    s_sit = prijima(getattr(socialni, "odesli", None), "sit")

    def odesli(client, spider, run_task=None, policy=None, sit=None, snimek=None, bod=None, **kw):
        kw2 = {"sit": sit} if s_sit and sit else {}
        return socialni.odesli(client, spider, policy=policy, snimek=snimek, bod=bod, prohlizec="chrome", **kw2)
    return odesli


# --------------------------------------------------------------------------------------------- okno klona
APLIKACE = {"chrome": ("Google Chrome", "Chromium", "Google Chrome for Testing", "Google Chrome Canary"),
            "safari": ("Safari", "Safari Technology Preview")}
MALE_OKNO = 0.6         # okno téhož prohlížeče menší než tolik plochy klona = jeho bublina / dialog, ne zakrytí
ZAKRYTO = 0.15          # klon kreslí rámeček, jmenovku, kurzor i sebe jen u okna, které je vidět (zakryto < 15 %)


def _prunik(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def okno_klona(okna, prohlizec, rect, num=None, vlastni_pid=None):
    """Které skutečné okno je klonovo a je vidět?
    okna: seznam {num, owner, pid, layer, x, y, w, h} odpředu dozadu (CGWindowListCopyWindowInfo, jen na obrazovce).
    Okno se najde podle čísla (už známé), jinak podle aplikace a překryvu s dlaždicí klona, u Safari případně
    přední okno Safari.  → (num, (x, y, w, h), viditelne) – num None, když okno na obrazovce není."""
    jmena = APLIKACE.get(prohlizec, (prohlizec,))
    norm = []
    for o in okna or ():
        try:
            if int(o.get("layer", 0)) != 0:
                continue
            r = (float(o["x"]), float(o["y"]), float(o["w"]), float(o["h"]))
        except (KeyError, TypeError, ValueError):
            continue
        if r[2] < 60 or r[3] < 60:
            continue
        norm.append((o, r))
    idx = None
    if num is not None:
        idx = next((i for i, (o, _) in enumerate(norm) if o.get("num") == num and o.get("owner") in jmena), None)
    if idx is None and rect:
        best = 0.0
        for i, (o, r) in enumerate(norm):
            if o.get("owner") not in jmena:
                continue
            p = _prunik(r, rect) / max(1.0, r[2] * r[3], rect[2] * rect[3])    # bublina uvnitř dlaždice nestačí
            if p > best:
                best, idx = p, i
        if best < 0.5:
            idx = None
    if idx is None and prohlizec == "safari":
        idx = next((i for i, (o, _) in enumerate(norm) if o.get("owner") in jmena), None)
    if idx is None:
        return None, tuple(rect) if rect else None, False
    me, r = norm[idx]
    plocha = max(1.0, r[2] * r[3])
    # Bublina prohlížeče nad oknem (Správce hesel, oprávnění, stahování) je část okna klona, ne cizí okno.
    kryje = sum(_prunik(r, r2) for o2, r2 in norm[:idx] if (vlastni_pid is None or o2.get("pid") != vlastni_pid)
                and not (o2.get("owner") == me.get("owner") and r2[2] * r2[3] < MALE_OKNO * plocha))
    return me.get("num"), r, kryje / plocha < ZAKRYTO


# --------------------------------------------------------------------------------------------- ruce
class Ruce:
    """Jedna myš a klávesnice pro všechny klony.  Drží je vždy jen jeden; ostatní čekají ve frontě podle
    příchodu (nikdo nepředbíhá, nikdo neuhladoví)."""

    def __init__(self, na_zmenu=None, hodiny=time.monotonic):
        self._c = threading.Condition()
        self._fronta = []
        self.drzi = None
        self.od = 0.0
        self.na_zmenu = na_zmenu          # (drzi, fronta) → vizualizace
        self.hodiny = hodiny
        self.predano = 0                  # kolikrát se ruce předaly
        self.cekani = {}                  # kdo → celkem sekund čekání
        self.drzeni = {}                  # kdo → celkem sekund s rukama

    def _oznam(self):
        if self.na_zmenu is None:
            return
        try:
            self.na_zmenu(self.drzi, list(self._fronta))
        except Exception:
            pass

    def vezmi(self, kdo, stop=None):
        """Počká, až je na řadě, a vezme si ruce.  stop() smí vyhodit výjimku (Esc) – pak se z fronty vyřadí."""
        t0 = self.hodiny()
        with self._c:
            if self.drzi is kdo:
                raise RuntimeError("ruce už drží")
            self._fronta.append(kdo)
            self._oznam()
            try:
                while self.drzi is not None or self._fronta[0] is not kdo:
                    if stop is not None:
                        stop()
                    self._c.wait(0.2)
            except BaseException:
                if kdo in self._fronta:
                    self._fronta.remove(kdo)
                self._c.notify_all()
                self._oznam()
                raise
            self._fronta.pop(0)
            self.drzi, self.od = kdo, self.hodiny()
            self.predano += 1
            self.cekani[kdo] = self.cekani.get(kdo, 0.0) + (self.od - t0)
            self._oznam()

    def pust(self, kdo):
        with self._c:
            if self.drzi is not kdo:
                return False
            self.drzeni[kdo] = self.drzeni.get(kdo, 0.0) + (self.hodiny() - self.od)
            self.drzi = None
            self._c.notify_all()
            self._oznam()
            return True

    def fronta(self):
        with self._c:
            return list(self._fronta)


class KlonPolitika:
    """Příznaky politiky jednoho klonu.  socialni.py je nastavuje sem (kolo, Sledovat, příspěvek); do globální
    POLICY je promítne Hejno.drz jen na dobu, kdy klon drží ruce – jiný klon tak nikdy neklikne na cizí
    schválení."""

    def __init__(self):
        for k, v in POLE_POLITIKY:
            setattr(self, k, v)


# --------------------------------------------------------------------------------------------- dlaždice
def dlazdice(n, screen, nahore=64, dole=90, okraj=8, mezera=10, min_w=400):
    """n oken vedle sebe přes celou výšku plochy (pod lištou, nad Dockem).  Na úzké obrazovce se okna
    překryjí jako vějíř (každé má aspoň min_w)."""
    n = max(1, int(n))
    sw, sh = (float(screen[0]), float(screen[1])) if screen else (1440.0, 900.0)
    sirka = sw - 2 * okraj
    w = (sirka - (n - 1) * mezera) / n
    krok = w + mezera
    if w < min_w:
        w = min(min_w, sirka)
        krok = (sirka - w) / (n - 1) if n > 1 else 0.0
    h = max(320.0, sh - nahore - dole)
    return [(int(okraj + i * krok), int(nahore), int(w), int(h)) for i in range(n)]


# --------------------------------------------------------------------------------------------- klon
class Klon:
    def __init__(self, sit, rect, index=0):
        self.sit = sit
        self.rect = tuple(int(v) for v in rect)
        self.index = index
        self.jmeno = JMENA.get(sit, str(sit).upper())
        self.politika = KlonPolitika()
        self.prohlizec = "chrome"         # chrome = vlastní myš ve svém okně Chromu, safari = půjčuje si skutečnou
        self.prihlasit = False            # síť v Chromu nemá přihlášení: klon otevře přihlášení a počká na majitele
        self.spider = None                # agent.Spider s vlastním overlayem a svým oknem
        self.stav = "start"
        self.vysledek = None
        self.chyba = None
        self.na_stav = None               # (klon) → jmenovka v overlayi
        self.kol = 0                      # kolik kol za sebou klon v tomhle sezení odjel

    def nastav(self, stav):
        if stav == self.stav:
            return
        self.stav = stav
        if self.na_stav is not None:
            try:
                self.na_stav(self)
            except Exception:
                pass

    def popis(self):
        return STAVY.get(self.stav, self.stav)

    def __repr__(self):
        return "Klon(%s, %s)" % (self.sit, self.stav)


# --------------------------------------------------------------------------------------------- hejno
_AKTIVNI = []                             # běžící hejna (pro vlastní procesy a ruce z agent.py)
_ALOCK = threading.Lock()


class Hejno:
    """Jedno kolo Sociálních sítí pro víc sítí najednou: klon na každou síť, ruce si předávají.

    postav(klon, hejno) → spider     postaví klona (overlay se jmenovkou, okno Safari v dlaždici); běží postupně,
                                     ne souběžně – nové okno Safari bere fokus a to smí jen dokud nikdo neklika
    zrus(klon)                       klon se vrátí do Tvora (overlay pryč; okno Safari zůstává otevřené)
    dopredu(klon)                    okno klona dopředu, než sáhne na myš (klávesy jdou do předního okna)
    politika                         globální POLICY – promítá se do ní jen držitel rukou
    """

    def __init__(self, postav, zrus=None, dopredu=None, screen=(1440, 900), politika=None, hlavni=None):
        self.postav = postav
        self.zrus = zrus
        self.dopredu = dopredu
        self.screen = screen
        self.politika = politika
        self.hlavni = hlavni              # overlay hlavního Tvora (jeho okna jsou pro klony „vlastní“, neklikat)
        self.ruce = Ruce(na_zmenu=self._ruce_zmena)
        self.klony = []
        self.okna = set()                 # id oken Safari, která už mají klony (sdílené: dva klony nikdy v jednom)
        self.do = None                    # do kdy (monotonic) klony pouštějí další kola samy (jeste_kolo)

    # --- ruce ----------------------------------------------------------------------------------------
    def _ruce_zmena(self, drzi, fronta):
        for k in self.klony:
            if k is drzi:
                k.nastav("ruce")
            elif k in fronta:
                k.nastav("ceka")
            elif k.stav in ("ruce", "ceka"):
                k.nastav("premysli")

    @contextlib.contextmanager
    def drz(self, klon, stop=None):
        """Klon drží myš a klávesnici: okno dopředu, jeho příznaky politiky do POLICY; potom zpátky."""
        self.ruce.vezmi(klon, stop=stop)
        ulozeno = None
        try:
            if self.politika is not None:
                ulozeno = {k: getattr(self.politika, k, v) for k, v in POLE_POLITIKY}
                for k, v in POLE_POLITIKY:
                    setattr(self.politika, k, getattr(klon.politika, k, v))
            if self.dopredu is not None:
                try:
                    self.dopredu(klon)
                except Exception as e:
                    if _je_stop(e):
                        raise
            yield klon
        finally:
            if ulozeno is not None:
                for k, v in ulozeno.items():
                    setattr(self.politika, k, v)
            self.ruce.pust(klon)

    # --- kolo ----------------------------------------------------------------------------------------
    def kolo(self, client, run_task, site, kolo_fn, argumenty=None, prohlizece=None):
        """Pustí kolo kolo_fn(client, spider, run_task, policy=…, sit=…, **argumenty(klon)) pro každou síť
        souběžně a počká na všechny.  → seznam klonů (vysledek / chyba).  Esc jednoho zastaví všechny (CA.STOP),
        pak se výjimka zastavení předá dál."""
        site = [s for s in SITE if s in set(site or ())][:MAX_KLONU]
        if not site:
            return []
        chrome = any((prohlizece or {}).get(s, "chrome") in ("chrome", "prihlasit") for s in site)
        rects = dlazdice(len(site), self.screen, min_w=CHROME_MIN_W if chrome else 400)
        self.klony = [Klon(s, r, i) for i, (s, r) in enumerate(zip(site, rects))]
        self.do = time.monotonic() + SEZENI_S
        for k in self.klony:
            k.prohlizec = (prohlizece or {}).get(k.sit, "chrome")
            if k.prohlizec == "prihlasit":         # okno s přihlášením v Chromu, klon počká, až se majitel přihlásí
                k.prohlizec, k.prihlasit = "chrome", True
            if self.politika is not None:
                try:
                    import plocha_klona
                    k.politika = plocha_klona.politika_klona(self.politika)
                except Exception:
                    k.politika = KlonPolitika()
        s_sit = prijima(kolo_fn, "sit")
        with _ALOCK:
            _AKTIVNI.append(self)
        vlakna = []
        try:
            for k in self.klony:          # postavit postupně (okna Safari berou fokus)
                try:
                    k.spider = self.postav(k, self)
                except Exception as e:
                    k.chyba = e
                    k.nastav("konec" if _je_stop(e) else "chyba")
                    if _je_stop(e):
                        raise
            for k in self.klony:
                if k.spider is None:
                    continue
                if not s_sit and k.sit != "facebook":
                    k.chyba = RuntimeError("Sociální sítě zatím umí jen Facebook")
                    k.nastav("chyba")
                    continue
                t = threading.Thread(target=self._bez, args=(k, client, run_task, kolo_fn, argumenty, s_sit),
                                     name="klon-" + k.sit, daemon=True)
                t.start()
                vlakna.append(t)
            for t in vlakna:
                while t.is_alive():
                    t.join(0.5)
        finally:
            for k in self.klony:
                self._zrus(k)
            with _ALOCK:
                if self in _AKTIVNI:
                    _AKTIVNI.remove(self)
        stop = next((k.chyba for k in self.klony if k.chyba is not None and _je_stop(k.chyba)), None)
        if stop is not None:
            raise stop
        return self.klony

    def _bez(self, klon, client, run_task, kolo_fn, argumenty, s_sit):
        try:
            klon.nastav("premysli")
            kw = dict(argumenty(klon) if argumenty else {})
            if s_sit:
                kw["sit"] = klon.sit
            klon.vysledek = kolo_fn(client, klon.spider, run_task, policy=klon.politika, **kw)
            klon.nastav("hotovo")
        except BaseException as e:            # noqa: B036 – vlákno nesmí spadnout potichu
            klon.chyba = e
            klon.nastav("konec" if _je_stop(e) else "chyba")
        finally:                              # hotový klon se hned vrátí (nečeká na ostatní u prázdného okna)
            self._zrus(klon)

    def _zrus(self, klon):
        if klon.spider is None or self.zrus is None or getattr(klon, "zrusen", False):
            return
        klon.zrusen = True
        try:
            self.zrus(klon)
        except Exception:
            pass

    # --- vlastní procesy -----------------------------------------------------------------------------
    def pidy(self):
        out = set()
        ovs = [self.hlavni] + [getattr(k.spider, "overlay", None) for k in self.klony if k.spider is not None]
        for ov in ovs:
            if ov is None:
                continue
            for p in (getattr(ov, "overlay_pid", None), getattr(getattr(ov, "proc", None), "pid", None)):
                if p:
                    out.add(int(p))
        return out


def klon_spidera(spider):
    """(hejno, klon), když je spider klon z běžícího hejna, jinak (None, None)."""
    with _ALOCK:
        hejna = list(_AKTIVNI)
    for h in hejna:
        for k in h.klony:
            if k.spider is spider and spider is not None:
                return h, k
    return None, None


def ruce_pro(spider):
    """Kontext pro skutečnou myš a klávesnici (use_computer): klon počká na ruce, hlavní Tvor nic nečeká."""
    h, k = klon_spidera(spider)
    if h is None or getattr(getattr(spider, "sf", None), "vlastni_mys", False):
        return contextlib.nullcontext()
    return h.drz(k, stop=getattr(spider, "check_quit", None))


def vlastni_pidy():
    """Procesy všech pavouků z běžících hejn (hlavní Tvor i klony): jejich okna se na snímcích vyřežou a ovládání
    na ně nikdy neklikne."""
    with _ALOCK:
        hejna = list(_AKTIVNI)
    out = set()
    for h in hejna:
        out |= h.pidy()
    return sorted(out)


def zprava(socialni):
    site = zapnute_site(socialni)
    out = ["### Klony · %s" % ("zapnuté" if zapnute() else "vypnuté"),
           "Sítě na kartě SÍTĚ: %s." % (", ".join(JMENA[s] for s in site) or "žádná")]
    if zapnute() and len(site) >= 2:
        out.append("Každé kolo pustí %d klony najednou, každý ve svém okně se svou myší." % len(site))
    elif zapnute():
        out.append("Zapni na kartě SÍTĚ aspoň dvě sítě, jinak to zvládne Tvor sám.")
    return "\n".join(out)


# --------------------------------------------------------------------------------------------- souhrn
def _vycisti(answer):
    """Souhrn kola ze socialni.py bez nadpisu a patičky (ty dá hejno jednou za všechny)."""
    out = []
    for line in str(answer or "").splitlines():
        s = line.strip()
        if s.startswith("###") or s.startswith("Všechno najdeš v menu"):
            continue
        out.append(line)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def ohlas_klona(klon, text):
    """Štítek u okna klona (jako úlovek): „✓ přihlášeno“ apod."""
    try:
        klon.spider.overlay.send("klon", ulovek=str(text)[:90])
    except Exception:
        pass
    try:
        import prace
        prace.krok("%s: %s" % ((getattr(klon, "jmeno", "") or "Klon").capitalize(), text))
    except Exception:
        pass


def jeste_kolo(socialni, sit, do, trvalo, t=None, ted=None):
    """Má klon hned pustit další kolo své sítě?  Bez umělého čekání: Sítě zapnuté, bez varování, síť je na řadě
    (má co dělat, pracovní doba), sezení hejna ještě běží a kolo nebylo podezřele krátké."""
    ted = time.monotonic() if ted is None else ted
    if do is None or ted >= do or trvalo < MIN_KOLO_S:
        return False
    try:
        if not socialni.zapnuto() or ma_varovani(socialni):
            return False
        return socialni.na_rade(t=t, sit=sit) == sit
    except Exception:
        return False


def souhrn(hejno):
    klony = hejno.klony
    out = ["### Klony · kolo hotové (%d %s najednou)" % (len(klony), "sítě" if 2 <= len(klony) <= 4 else "sítí")]
    for k in klony:
        out.append("")
        if k.chyba is not None and not _je_stop(k.chyba):
            out.append("**%s** – nepovedlo se: %s" % (k.jmeno, str(k.chyba)[:160] or type(k.chyba).__name__))
            continue
        if k.chyba is not None:
            out.append("**%s** – zastaveno." % k.jmeno)
            continue
        radky = _vycisti((k.vysledek or {}).get("answer") if isinstance(k.vysledek, dict) else k.vysledek)
        out.append("**%s**%s – %s" % (k.jmeno, " (%d kol za sebou)" % k.kol if k.kol > 1 else "",
                                      radky[0] if radky else "hotovo."))
        out.extend(radky[1:])
    r = hejno.ruce
    if r.predano:
        cek = max(((r.cekani.get(k, 0.0), k.jmeno.capitalize()) for k in klony), default=(0.0, ""))
        out += ["", "Myš si klony předaly %d× (nejdéle na ni čekal %s, celkem %d s)." % (r.predano, cek[1], round(cek[0]))]
    out += ["", "Všechno najdeš v menu pod **SÍTĚ**. Zastavíš to tam, tlačítkem Zastavit nebo Esc."]
    return "\n".join(out)
