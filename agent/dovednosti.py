"""Naučené dovednosti: co majitel tvorovi ukázal během pauzy (mezerník) – příště to tvor udělá stejně.

Soubor agent/dovednosti.json (jen na majitelově Macu, do gitu nejde).  Formát 2:
    {"format": 2, "dovednosti": [
        {"id": "d1a2b3c4", "ucel": zobecněný účel („Přesuň v seznamu položku {promenna_1} před {promenna_2}“),
         "mista": ["cnb", "facebook"…], "zapnuto": true, "aktivni": 2, "at": čas, "used": kolikrát,
         "verze": [{"v": 1, "kroky": [kroky s {promenna_N}], "promenne": [{"nazev", "druh", "popis"}],
                    "pokyn": co majitel řekl (zobecněné), "ocekavani": [očekávané výsledky jako popis],
                    "at": čas, "duvod": proč vznikla}, …]}]}

Soukromí: neukládá se doslovný text zadání, text psaný do polí, e-maily, čísla, cesty k souborům ani adresy –
místo nich jsou proměnné {promenna_1}… (uloží se jen druh a popis, NE hodnota).  Tajné údaje (hesla, PINy,
tokeny, klíče) se nikdy neuloží ani nenabídnou modelu.  Snímky a souřadnice se zahazují.
Starý formát (seznam {"task", "note", "steps", "at", "used"}) se při čtení převede; při prvním zápisu se původní
soubor odloží vedle jako dovednosti.json.v1.bak (nic se neztratí).
"""

import copy
import hashlib
import json
import os
import re
import shutil
import threading
import time
import unicodedata

PATH = os.environ.get("TVOR_DOVEDNOSTI") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "dovednosti.json")
FORMAT = 2
MAX_SKILLS = 200
MAX_VERZI = 20
_LOCK = threading.RLock()
_STOP = {"a", "i", "o", "u", "v", "z", "s", "k", "na", "do", "se", "si", "to", "ten", "ta", "je", "mi", "me", "mne",
         "jak", "pro", "po", "od", "za", "the", "and", "udelej", "prosim", "muj", "moje", "nejaky", "nejakou",
         # obecná slovesa a místa – podle nich se postupy nepodobají (jinak se k úkolu na Facebooku přimíchá cnb.cz)
         "najdi", "najit", "vyhledej", "hledej", "otevri", "otevrit", "klikni", "kliknout", "napis", "napsat", "zjisti",
         "ukaz", "dej", "jdi", "nech", "zkontroluj", "over", "pak", "potom", "nebo", "kde", "kdy", "co", "ktery",
         "ktera", "ktere", "safari", "web", "webu", "stranka", "stranku", "strance", "okno", "okne", "aplikace",
         "aplikaci", "mac", "macu", "obrazovka", "obrazovce", "prohlizec", "prohlizeci", "tam", "tady", "ted", "jen",
         "vsechno", "nic", "chci", "potrebuji", "muzes", "bude", "byt", "jsi", "jsem", "ze", "aby", "ale", "kdyz",
         "nejdriv", "nejdrive", "potom", "hotovo", "krok", "kroky", "ukol", "promenna"}
_DOMAIN_RX = re.compile(r"\b([a-z0-9-]+\.(?:cz|sk|com|org|net|eu|io|de|uk|gov|info|app))\b")
_SITES = ("facebook", "instagram", "linkedin", "youtube", "tiktok", "gmail", "google", "seznam", "gumroad", "shopify",
          "etsy", "twitter", "whatsapp", "messenger", "finder", "mail", "zpravy", "kalendar", "poznamky", "terminal")


def _plain(text):
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _words(text):
    t = _VAR_RX.sub(" ", str(text or ""))
    return {w for w in re.findall(r"[a-z0-9]{2,}", _plain(t)) if w not in _STOP}


def _one(s, n):
    return " ".join(str(s or "").split())[:n]


# ============================================================================================ soukromí
_VAR_RX = re.compile(r"\{(promenna_\d+)\}")
TAJNE = set()                       # známé tajné hodnoty (např. z Klíčenky) – nikdy se neuloží ani neodešlou


def registruj_tajne(*hodnoty):
    """Známé tajné hodnoty (heslo z Klíčenky, testovací tajný řetězec…) – zakryjí se všude, kde se objeví."""
    for h in hodnoty:
        h = str(h or "").strip()
        if len(h) >= 3:
            TAJNE.add(h)


_SECRET_KW_RX = re.compile(
    r"(?i)\b(hesl[a-z\u00C0-\u017F]*|password|passwd|pass|pin|token[a-z]*|api[ _-]?key|secret|"
    r"p[rř]ístupov[a-z\u00C0-\u017F]* k[oó]d[a-z\u00C0-\u017F]*)"
    r"(\s*(?:[:=]|je|is|zní|zni)?\s*)[„\"']?([^\s„“”\"',;]{3,})")
_TOKEN_RX = re.compile(r"(?<![\w{\-])(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9_\-]{11,}(?![\w}])"
                       r"|(?<![\w{])(?:sk-|ghp_|gho_|xox[bp]-|AKIA)[A-Za-z0-9_\-]{8,}")
_URL_RX = re.compile(r"https?://[^\s\"'<>„“”)\]]+")
_EMAIL_RX = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PATH_RX = re.compile(r"(?<![\w{])(?:~|/(?:Users|Volumes|home|tmp|private|Applications|var|opt|mnt))(?:/[^\s„“”\"',;]*)+"
                      r"|(?<!\w)[A-Za-z]:\\[^\s„“”\"']+"
                      r"|(?<![\w/.{])[\w\-]+\.(?:pdf|txt|rtf|docx?|xlsx?|csv|pptx?|key|pages|numbers|"
                      r"png|jpe?g|gif|heic|mov|mp4|mp3|wav|zip|md|json|html?)\b")
_QUOTE_RX = re.compile(r"„([^“”\"„]{1,200})[“”\"]|\"([^\"]{1,200})\"|«([^»]{1,200})»|‚([^‘’]{1,200})[‘’]")
_NUM_RX = re.compile(r"(?<![\w{.,+])\+?\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?(?![\w}])"
                     r"|(?<![\w{.,])\d+(?:[.,:/]\d+)*(?![\w}])")
_SECRET_FIELD_RX = re.compile(r"(?i)hesl|password|passw|pin\b|token|secret|tajn|kl[ií]č|cvv|cvc")


def _kw_tajne(m):
    """Slovo „heslo/PIN/token…“ a za ním hodnota: tajná, když stojí za „:“ / „=“ / „je“, nebo nevypadá jako
    obyčejné slovo (má číslici, velké písmeno nebo znak) – „heslo pro účet“ hodnotou není."""
    val = m.group(3)
    if _VAR_RX.fullmatch(val):
        return False
    return bool(m.group(2).strip()) or bool(re.search(r"[\dA-Z\W_]", val.replace("-", "_")))


def _kw_sub(text, fn):
    return _SECRET_KW_RX.sub(lambda m: (m.group(1) + m.group(2) + fn(m.group(3))) if _kw_tajne(m) else m.group(0),
                             text)


def _je_tajne(hodnota, pole=""):
    h = str(hodnota or "")
    if any(t and t in h for t in TAJNE) or _SECRET_FIELD_RX.search(str(pole or "")):
        return True
    return bool(_TOKEN_RX.fullmatch(h.strip()) or any(_kw_tajne(m) for m in _SECRET_KW_RX.finditer(h)))


def zakryj_tajne(text, nahrada="[tajný údaj]"):
    """Zakryje hesla, PINy, tokeny, klíče a známé tajné hodnoty (TAJNE).  Pro deníky a lekce."""
    t = str(text or "")
    for s in sorted(TAJNE, key=len, reverse=True):
        t = t.replace(s, nahrada)
    t = _kw_sub(t, lambda v: nahrada)
    return _TOKEN_RX.sub(nahrada, t)


def zakryj_znama(text, nahrada="[tajný údaj]"):
    """Zakryje JEN známé tajné hodnoty (TAJNE) – bez hádání podle vzorů, ať se nekazí běžný obsah stránek.
    Pro data modelu, kartičky, nálezy a diagnostiku.  Ne-řetězec vrátí beze změny."""
    if not isinstance(text, str) or not TAJNE:
        return text
    for s in sorted(TAJNE, key=len, reverse=True):
        if s in text:
            text = text.replace(s, nahrada)
    return text


_DRUH_POPIS = {"text": "text psaný do pole", "email": "e-mailová adresa", "cislo": "číslo",
               "cesta": "cesta k souboru nebo název souboru", "url": "adresa stránky", "nazev": "název položky / prvku",
               "tajne": "tajný údaj – nikdy ho nevyplňuj sám, nech majitele (nebo Klíčenku)"}


def _druh(hodnota):
    h = str(hodnota or "").strip()
    if _je_tajne(h):
        return "tajne"
    if _EMAIL_RX.fullmatch(h):
        return "email"
    if _URL_RX.fullmatch(h):
        return "url"
    if _PATH_RX.fullmatch(h):
        return "cesta"
    if _NUM_RX.fullmatch(h):
        return "cislo"
    return "text"


class _Promenne:
    """Hodnota → {promenna_N}.  Hodnoty drží jen v paměti (kvůli opakovanému výskytu), do souboru jde jen druh a popis."""

    def __init__(self, existujici=()):
        self.seznam = [dict(p) for p in existujici or [] if isinstance(p, dict) and p.get("nazev")]
        self.n = max([int(re.sub(r"\D", "", p["nazev"]) or 0) for p in self.seznam] + [0])
        self.hodnoty = {}

    def var(self, hodnota, druh=None, popis=""):
        h = " ".join(str(hodnota or "").split())
        key = h.lower()
        if key in self.hodnoty:
            return "{%s}" % self.hodnoty[key]
        druh = druh or _druh(h)
        if druh != "tajne" and _je_tajne(h):
            druh = "tajne"
        self.n += 1
        name = "promenna_%d" % self.n
        self.hodnoty[key] = name
        self.seznam.append({"nazev": name, "druh": druh, "popis": popis or _DRUH_POPIS.get(druh, "hodnota")})
        return "{%s}" % name

    def zname(self, text):
        """Nahradí výskyty už známých hodnot (i bez uvozovek) jejich proměnnou."""
        t = str(text or "")
        for key, name in sorted(self.hodnoty.items(), key=lambda x: -len(x[0])):
            if len(key) < 2:
                continue
            t = re.sub(r"(?<![\w{])%s(?![\w}])" % re.escape(key), "{%s}" % name, t, flags=re.I)
        return t


def _generalizuj(text, reg, cisla=True, uvozovky=True):
    """Konkrétní vstupy v textu → proměnné (tajné, adresy, e-maily, cesty, text v uvozovkách, čísla)."""
    t = str(text or "")
    for s in sorted(TAJNE, key=len, reverse=True):
        if s in t:
            t = t.replace(s, reg.var(s, "tajne"))
    t = _kw_sub(t, lambda v: reg.var(v, "tajne"))
    t = _URL_RX.sub(lambda m: reg.var(m.group(0).rstrip(".,;:!?"), "url") + m.group(0)[len(m.group(0).rstrip(".,;:!?")):], t)
    t = _EMAIL_RX.sub(lambda m: reg.var(m.group(0), "email"), t)
    t = _PATH_RX.sub(lambda m: reg.var(m.group(0), "cesta"), t)
    t = _TOKEN_RX.sub(lambda m: reg.var(m.group(0), "tajne"), t)
    if uvozovky:
        def q(m):
            val = next(g for g in m.groups() if g is not None)
            if _VAR_RX.fullmatch(val.strip()):
                return m.group(0)
            return m.group(0).replace(val, reg.var(val))
        t = _QUOTE_RX.sub(q, t)
    t = reg.zname(t)
    if cisla:
        t = _NUM_RX.sub(lambda m: reg.var(m.group(0), "cislo"), t)
    return t


_VYPLN_RX = re.compile(r"(?i)(?<![\w{])(prosím|prosim|prosimtě|prosímtě|prosím tě|hned|rychle|honem|mi|mně|mne|"
                       r"můžeš|muzes|mohl bys|mohla bys|potřebuji|potrebuji|potřebuju|chci|chtěl bych|abys|ať)(?![\w}])[,]?\s*")


def _ucel(text):
    """Účel bez zdvořilostí a výplně a bez technického prefixu „[Trénink: …]“ (význam zůstane)."""
    t = re.sub(r"^\s*\[[^\]]{0,800}\]\s*", "", str(text or ""))
    t = _VYPLN_RX.sub("", t).strip(" ,")
    return (t[:1].upper() + t[1:]) if t else t


def zobecni(text):
    """Text bez konkrétních vstupů a tajemství (pro deníky a lekce): „Pošli 1 200 Kč na jan@x.cz“ →
    „Pošli {promenna_1} Kč na {promenna_2}“."""
    return _one(_generalizuj(_ucel(text), _Promenne()), 600)


# ============================================================================================ kroky
_TYPE_RX = re.compile(r"(?i)^\s*(napsal|napiš|napis|napsat|zadal|zadej|vložil|vloz|vlož|psaní|psal|typed?)\b")
_LEN_RX = re.compile(r"\((\d+) znak\w*\)")
_ZAHOD = {"snimek", "snímek", "screenshot", "image", "png", "obrazek", "img", "x", "y", "souradnice", "bod", "point"}


def _norm_val(v):
    return " ".join(str(v or "").split())


def _je_v(val, text):
    v = _plain(val).strip()
    return len(v) >= 2 and re.search(r"(?<!\w)%s(?!\w)" % re.escape(v), _plain(text)) is not None


def _krok(step, reg, zadani):
    """Jeden předvedený krok → (text kroku s proměnnými | None, očekávaný výsledek | None)."""
    if isinstance(step, dict):
        d = {k: v for k, v in step.items() if str(k).lower() not in _ZAHOD and not isinstance(v, (bytes, bytearray))}
        akce = _plain(d.get("akce") or d.get("kind") or d.get("action") or "")
        oc = d.get("ocekavam") or d.get("očekávám") or d.get("expect")

        def lab(v):
            v = _norm_val(v)
            if not v:
                return ""
            if _je_tajne(v):
                return reg.var(v, "tajne")
            if _je_v(v, zadani) or reg.zname(v) != v:
                return reg.zname(v) if reg.zname(v) != v else reg.var(v, "nazev")
            return _generalizuj(v, reg, cisla=False, uvozovky=False)
        kde = (" v aplikaci %s" % _norm_val(d["aplikace"])) if d.get("aplikace") else ""
        role = (_norm_val(d.get("role")) + " ") if d.get("role") else ""
        if akce in ("napsat", "napsal", "psat", "type", "text"):
            pole = _norm_val(d.get("pole") or d.get("field") or "")
            val = str(d.get("text") or d.get("value") or "")
            druh = "tajne" if _je_tajne(val, pole) else None
            v = reg.var(val, druh, ("tajný údaj do pole „%s“ – nevyplňuj sám" % pole) if druh else
                        ("text do pole „%s“" % pole if pole else "")) if val.strip() else reg.var("(text %d)" % reg.n)
            txt = "napiš %s%s%s" % (v, (" do pole „%s“" % (lab(pole) if pole and not druh else pole)) if pole else "", kde)
        elif akce in ("klik", "klikl", "click", "klikni"):
            txt = "klikni na %s„%s“%s" % (role, lab(d.get("prvek") or d.get("label")), kde)
        elif akce in ("klavesa", "key", "stiskl", "stiskni"):
            txt = "stiskni %s" % _norm_val(d.get("klavesa") or d.get("key"))
        elif akce in ("tahni", "tah", "drag", "pretahni", "presun"):
            txt = "přetáhni „%s“ %s%s" % (lab(d.get("co") or d.get("prvek")), _generalizuj(_norm_val(d.get("kam")), reg),
                                         kde)
        elif akce in ("over", "ocekavam", "expect", "kontrola") and not oc:
            txt, oc = None, d.get("text") or d.get("popis")
        else:
            txt = _generalizuj(_norm_val(d.get("popis") or d.get("text") or ""), reg) or None
        oc = _generalizuj(_norm_val(oc), reg, cisla=True) if oc else None
        return (_one(txt, 200) if txt else None), (_one(oc, 300) if oc else None)
    s = _norm_val(step)
    if not s:
        return None, None
    low = _plain(s)
    if low.startswith(("over", "ocekavam", "ocekavej", "vysledek")):
        return None, _one(_generalizuj(s, reg), 300)
    if _TYPE_RX.match(s):
        m = _LEN_RX.search(s)
        if m and not _QUOTE_RX.search(s):               # „napsal text (12 znaků)“ – hodnota se nezachytila
            v = reg.var("(psaný text %d)" % (reg.n + 1), "text", "text psaný do pole (při ukázce %s znaků)" % m.group(1))
            return _one(_LEN_RX.sub("(%s)" % v, s), 200), None
        return _one(_generalizuj(s, reg), 200), None
    if low.startswith(("stiskl", "stiskni", "klavesa", "zkratka")):
        return _one(_generalizuj(s, reg, cisla=False, uvozovky=False), 200), None

    def q(m):                                             # popisky prvků: jen když jsou vstupem zadání
        val = next(g for g in m.groups() if g is not None)
        if _VAR_RX.fullmatch(val.strip()):
            return m.group(0)
        if _je_tajne(val):
            return m.group(0).replace(val, reg.var(val, "tajne"))
        if _je_v(val, zadani) or reg.zname(val) != val:
            return m.group(0).replace(val, reg.zname(val) if reg.zname(val) != val else reg.var(val, "nazev"))
        return m.group(0)
    s = _QUOTE_RX.sub(q, s)
    return _one(_generalizuj(s, reg, cisla=False, uvozovky=False), 200), None


def _verze(task, steps, note, ocekavani=(), existujici=(), duvod=""):
    """Předvedení → (zobecněný účel, verze).  Hodnoty se drží jen v paměti této funkce."""
    reg = _Promenne(existujici)
    zadani = _ucel(task)
    # 1) hodnoty v zadání (uvozovky, e-maily, čísla…)
    _generalizuj(zadani, reg)
    kroky, oc = [], []
    for st in list(steps or [])[:40]:
        k, o = _krok(st, reg, zadani)
        if k and (not kroky or kroky[-1] != k):
            kroky.append(k)
        if o:
            oc.append(o)
    for o in ocekavani or []:
        o = _one(_generalizuj(_norm_val(o), reg), 300)
        if o:
            oc.append(o)
    # 2) účel a pokyn až teď – popisky prvků z ukázky, které stojí v zadání, už jsou proměnné
    ucel = _one(_generalizuj(zadani, reg), 300)
    pokyn = _one(_generalizuj(note, reg), 600)
    pouzite = set(_VAR_RX.findall(" ".join([ucel, pokyn] + kroky + oc)))
    promenne = [p for p in reg.seznam if p["nazev"] in pouzite]
    return ucel, {"kroky": kroky, "promenne": promenne, "pokyn": pokyn, "ocekavani": oc[:20],
                  "at": time.strftime("%Y-%m-%d %H:%M"), "duvod": _one(_generalizuj(duvod, _Promenne()), 200)}


def _mista(text):
    """Weby a aplikace, o kterých text mluví (cnb.cz, facebook, finder…) – bez diakritiky, malými písmeny."""
    t = _plain(text)
    out = {m.split(".")[-2] if m.count(".") else m for m in _DOMAIN_RX.findall(t)}
    out |= {s for s in _SITES if re.search(r"\b%s" % s, t)}
    return out


# ============================================================================================ soubor
def _id(*parts):
    return "d" + hashlib.sha1("\x00".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:8]


def _migruj(d):
    """Starý záznam {"task", "note", "steps", "at", "used"} → nový formát (zobecněný, verze 1)."""
    task, steps, note = d.get("task", ""), d.get("steps") or [], d.get("note", "")
    ucel, ver = _verze(task, steps, note, duvod="převedeno ze starého formátu")
    ver["v"] = 1
    ver["at"] = d.get("at") or ver["at"]
    return {"id": _id(task, json.dumps(steps, ensure_ascii=False), note, d.get("at")), "ucel": ucel,
            "mista": sorted(_mista(" ".join([task, note] + [str(x) for x in steps]))),
            "zapnuto": True, "aktivni": 1, "at": ver["at"], "used": int(d.get("used") or 0), "verze": [ver]}


def _platny(d):
    return isinstance(d, dict) and isinstance(d.get("verze"), list) and d["verze"] and d.get("id")


def _cti(path):
    """→ (záznamy v novém formátu, byl starý formát?)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return [], False
    if isinstance(data, dict):
        return [d for d in data.get("dovednosti") or [] if _platny(d)], False
    if isinstance(data, list):
        out = []
        for d in data:
            if _platny(d):
                out.append(d)
            elif isinstance(d, dict) and ("task" in d or "steps" in d or "note" in d):
                out.append(_migruj(d))
        return out, True
    return [], False


def load(path=None):
    """Všechny dovednosti (nový formát; starý soubor se převede v paměti)."""
    return _cti(path or PATH)[0]


def _save(items, path=None):
    path = path or PATH
    if os.path.isfile(path) and _cti(path)[1] and not os.path.exists(path + ".v1.bak"):
        shutil.copyfile(path, path + ".v1.bak")          # starý soubor se neztratí
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"format": FORMAT, "dovednosti": items[-MAX_SKILLS:]}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _aktivni(d):
    vs = d.get("verze") or []
    for v in vs:
        if v.get("v") == d.get("aktivni"):
            return v
    return vs[-1] if vs else {}


def add(task, steps=(), note="", path=None, ocekavani=()):
    """Uloží ukázku jako novou dovednost (zobecněnou, s proměnnými).  Bez kroků i bez pokynu se nic neuloží.
    Vrací uložený záznam | None.  Stejná ukázka podruhé nevytvoří nic nového (vrátí tu stávající)."""
    if not [s for s in (steps or []) if str(s).strip()] and not str(note or "").strip() and not ocekavani:
        return None
    ucel, ver = _verze(task, steps, note, ocekavani)
    if not ver["kroky"] and not ver["pokyn"] and not ver["ocekavani"]:
        return None
    ver["v"] = 1
    mista = sorted(_mista(" ".join([str(task or ""), str(note or "")] + [str(x) for x in steps or []])))
    with _LOCK:
        items = load(path)
        for d in items:
            a = _aktivni(d)
            if d.get("ucel") == ucel and a.get("kroky") == ver["kroky"] and a.get("pokyn") == ver["pokyn"]:
                return d
        rec = {"id": _id(ucel, time.time(), len(items), os.getpid()), "ucel": ucel, "mista": mista, "zapnuto": True,
               "aktivni": 1, "at": ver["at"], "used": 0, "verze": [ver]}
        items.append(rec)
        _save(items, path)
    return rec


def _najdi(items, ident):
    for d in items:
        if d.get("id") == ident:
            return d
    return None


def _uprav(ident, fn, path=None):
    with _LOCK:
        items = load(path)
        d = _najdi(items, ident)
        if d is None:
            return None
        out = fn(d, items)
        if out is not None:
            _save([x for x in items if x.get("verze")], path)
        return out


# ============================================================================================ API pro majitele
def seznam(path=None, jen_zapnute=False):
    """Přehled: [{"id", "ucel", "zapnuto", "verze", "verzi", "kroku", "promenne", "at", "used"}]."""
    out = []
    for d in load(path):
        if jen_zapnute and not d.get("zapnuto", True):
            continue
        a = _aktivni(d)
        out.append({"id": d["id"], "ucel": d.get("ucel", ""), "zapnuto": d.get("zapnuto", True),
                    "verze": a.get("v"), "verzi": len(d.get("verze") or []), "kroku": len(a.get("kroky") or []),
                    "promenne": [p["nazev"] for p in a.get("promenne") or []], "at": d.get("at"),
                    "used": d.get("used", 0)})
    return out


def detail(ident, path=None):
    d = _najdi(load(path), ident)
    return copy.deepcopy(d) if d else None


def nahled(ident, verze=None, path=None):
    """Čitelný náhled jedné verze dovednosti (markdown) | None."""
    d = _najdi(load(path), ident)
    if d is None:
        return None
    v = _aktivni(d) if verze is None else next((x for x in d["verze"] if x.get("v") == verze), None)
    if v is None:
        return None
    out = ["**%s**  (verze %s z %d, %s)" % (d.get("ucel") or "(bez účelu)", v.get("v"), len(d["verze"]),
                                           "zapnutá" if d.get("zapnuto", True) else "VYPNUTÁ")]
    if v.get("promenne"):
        out.append("Proměnné: " + ", ".join("{%s} = %s" % (p["nazev"], p.get("popis") or p.get("druh"))
                                           for p in v["promenne"]))
    if v.get("pokyn"):
        out.append("Pokyn: „%s“" % v["pokyn"])
    out += ["%d. %s" % (i, k) for i, k in enumerate(v.get("kroky") or [], 1)]
    out += ["✓ očekávej: " + o for o in v.get("ocekavani") or []]
    return "\n".join(out)


def oprav(ident, kroky=None, pokyn=None, ocekavani=None, duvod="oprava majitele", path=None):
    """Oprava = NOVÁ verze (stará zůstane k návratu přes vrat()).  Nezadané části se převezmou z aktivní verze.
    → číslo nové verze | None."""
    def fn(d, items):
        a = _aktivni(d)
        ex = a.get("promenne") or []
        ucel, ver = _verze("", a.get("kroky") if kroky is None else kroky,
                           a.get("pokyn", "") if pokyn is None else pokyn,
                           a.get("ocekavani") if ocekavani is None else ocekavani, existujici=ex, duvod=duvod)
        if kroky is None:
            ver["kroky"] = list(a.get("kroky") or [])
        if ocekavani is None:
            ver["ocekavani"] = list(a.get("ocekavani") or [])
        pouzite = set(_VAR_RX.findall(" ".join([d.get("ucel", ""), ver["pokyn"]] + ver["kroky"] + ver["ocekavani"])))
        known = {p["nazev"]: p for p in ex}
        known.update({p["nazev"]: p for p in ver["promenne"]})
        ver["promenne"] = [known[n] for n in sorted(pouzite, key=lambda x: int(x.split("_")[1])) if n in known]
        ver["v"] = max(x.get("v", 0) for x in d["verze"]) + 1
        d["verze"].append(ver)
        while len(d["verze"]) > MAX_VERZI:
            d["verze"].pop(0)
        d["aktivni"] = ver["v"]
        return ver["v"]
    return _uprav(ident, fn, path)


def vrat(ident, verze, path=None):
    """Návrat na starší verzi (stane se aktivní).  → True | None."""
    def fn(d, items):
        if not any(x.get("v") == verze for x in d["verze"]):
            return None
        d["aktivni"] = verze
        return True
    return _uprav(ident, fn, path)


def nastav_zapnuto(ident, zapnuto, path=None):
    def fn(d, items):
        d["zapnuto"] = bool(zapnuto)
        return True
    return _uprav(ident, fn, path)


def vypni(ident, path=None):
    """Vypnutá dovednost zůstane uložená, ale modelu se nenabízí."""
    return nastav_zapnuto(ident, False, path)


def zapni(ident, path=None):
    return nastav_zapnuto(ident, True, path)


def smaz_verzi(ident, verze, path=None):
    """Smaže jednu verzi.  Poslední verze = smaže celou dovednost.  Aktivní → aktivní je nejnovější zbylá.
    → True | None."""
    def fn(d, items):
        zbyle = [x for x in d["verze"] if x.get("v") != verze]
        if len(zbyle) == len(d["verze"]):
            return None
        d["verze"] = zbyle
        if not zbyle:
            items.remove(d)
        elif d.get("aktivni") == verze:
            d["aktivni"] = zbyle[-1]["v"]
        return True
    return _uprav(ident, fn, path)


def smaz(ident, path=None):
    def fn(d, items):
        items.remove(d)
        return True
    return _uprav(ident, fn, path)


# ============================================================================================ dosazení
def _lit_rx(part):
    """Pevná část šablony → regex: mezery pružně, uvozovky nepovinné."""
    out = []
    for w in re.split(r"(\s+)", part):
        if not w:
            continue
        if w.isspace():
            out.append(r"\s+")
        else:
            out.append("".join('[„“”"]?' if c in '„“”"' else re.escape(c) for c in w))
    return "".join(out)


def hodnoty(rec, task):
    """Hodnoty proměnných z nového zadání (podle šablony účelu; jinak podle druhu a pořadí).  Tajné se nedosazují."""
    ucel = rec.get("ucel", "")
    prom = {p["nazev"]: p for p in _aktivni(rec).get("promenne") or []}
    out = {}
    names = _VAR_RX.findall(ucel)
    if names:
        rx, seen = "", set()
        for i, part in enumerate(_VAR_RX.split(ucel)):
            if i % 2 == 0:
                rx += _lit_rx(part)
            elif part in seen:
                rx += "(?P=%s)" % part
            else:
                seen.add(part)
                rx += "(?P<%s>.+?)" % part
        m = re.fullmatch(r"\s*" + rx + r"\s*[.!?]?\s*", str(task or "").strip(), re.I | re.S)
        if m:
            for n, v in m.groupdict().items():
                if v and prom.get(n, {}).get("druh") != "tajne":
                    out[n] = v.strip(" „“\"")
            return out
    reg = _Promenne()                         # šablona nesedí: hodnoty ze zadání podle druhu v pořadí výskytu
    _generalizuj(task, reg)
    nove = [(p["druh"], v) for p in reg.seznam for v, n in reg.hodnoty.items() if n == p["nazev"]]
    vals = {}
    for druh, v in nove:
        vals.setdefault("text" if druh == "nazev" else druh, []).append(v)
    orig = str(task or "")
    for n in names + [x for x in prom if x not in names]:
        druh = prom.get(n, {}).get("druh", "text")
        if druh == "tajne" or n in out:
            continue
        pool = vals.get("text" if druh == "nazev" else druh) or []
        if pool:
            v = pool.pop(0)
            i = orig.lower().find(v)
            out[n] = orig[i:i + len(v)] if i >= 0 else v
    return out


def dosad(rec, hodnoty_map):
    """Kroky aktivní verze s dosazenými hodnotami (neznámé a tajné proměnné zůstanou jako {promenna_N})."""
    a = _aktivni(rec)
    prom = {p["nazev"]: p for p in a.get("promenne") or []}

    def sub(t):
        return _VAR_RX.sub(lambda m: str(hodnoty_map[m.group(1)])
                           if m.group(1) in hodnoty_map and prom.get(m.group(1), {}).get("druh") != "tajne"
                           else m.group(0), t)
    return [sub(k) for k in a.get("kroky") or []]


# ============================================================================================ pro model
def relevant(task, k=3, path=None):
    """Nejpodobnější ZAPNUTÉ dovednosti k zadání (shoda slov bez diakritiky; aspoň 2 společná věcná slova,
    nebo 1 u krátkých).  Dovednost z jiného webu / jiné aplikace (cnb.cz × Facebook) se nepřimíchá.
    Vrací kopie záznamů doplněné o "task" (= účel), "note" a "steps" aktivní verze (kvůli starším voláním)."""
    want = _words(task)
    if not want:
        return []
    kde = _mista(task)
    scored = []
    for i, d in enumerate(load(path)):
        if not d.get("zapnuto", True):
            continue                               # vypnutá dovednost se nenabízí
        a = _aktivni(d)
        have = _words(d.get("ucel", "")) | _words(a.get("pokyn", ""))
        common = len(want & have)
        need = 1 if min(len(want), len(have)) <= 2 else 2
        jeho = set(d.get("mista") or []) | _mista(" ".join([d.get("ucel", ""), a.get("pokyn", "")]
                                                         + [str(x) for x in a.get("kroky") or []]))
        if jeho and kde and not (jeho & kde):
            continue                               # jiný web / jiná aplikace
        if common >= need:
            scored.append((common, i, d))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    for _, _, d in scored[:k]:
        r = copy.deepcopy(d)
        a = _aktivni(d)
        r.update({"task": d.get("ucel", ""), "note": a.get("pokyn", ""), "steps": list(a.get("kroky") or [])})
        out.append(r)
    return out


def prompt_text(task, path=None):
    """Blok do systémového promptu computer use – nebo "" když se nic nehodí.  Jen zapnuté dovednosti, jen aktivní
    verze, proměnné dosazené z TOHOTO zadání; tajné údaje se nikdy nedosazují."""
    hits = relevant(task, path=path)
    if not hits:
        return ""
    out = ["\n\nNAUČENÉ OD MAJITELE – takhle ti to majitel dřív sám ukázal; dělej to stejně podle VÝZNAMU prvků "
           "(názvy, role), ne podle souřadnic, a jen když obrazovka odpovídá.  {promenna_N} nahraď hodnotou z "
           "tohoto úkolu.  Když cílový prvek na obrazovce chybí, postup bezpečně přeruš a řekni to – nic "
           "nehledej naslepo.  Po krocích ověř očekávaný výsledek:"]
    for d in hits:
        a = _aktivni(d)
        vals = hodnoty(d, task)
        out.append("• Účel: „%s“ (dovednost %s, verze %s)" % (d.get("ucel", ""), d.get("id"), a.get("v")))
        for p in a.get("promenne") or []:
            n = p["nazev"]
            if p.get("druh") == "tajne":
                out.append("  {%s}: tajný údaj – NEVYPLŇUJ, nech to na majiteli" % n)
            elif n in vals:
                out.append("  {%s} = „%s“" % (n, vals[n]))
            else:
                out.append("  {%s}: %s – vezmi z úkolu" % (n, p.get("popis") or p.get("druh")))
        if a.get("pokyn"):
            out.append("  Řekl: „%s“" % a["pokyn"])
        for s in dosad(d, vals):
            out.append("  - " + s)
        for o in a.get("ocekavani") or []:
            out.append("  ✓ očekávej: " + _VAR_RX.sub(lambda m: vals.get(m.group(1), m.group(0)), o))
    return "\n".join(out)
