# -*- coding: utf-8 -*-
"""
doporuceni.py – Tvor sám ví, co ještě potřebuje pro majitelův typ podnikání (karta Účty → „Co ještě chybí“).

Typ pozná z toho, co majitel už o sobě napsal (karta Obchod: web a popis, profil Sociálních sítí), nebo si ho
majitel vybere sám.  Pro každý typ je krátký seznam věcí, bez kterých Tvor pro takový byznys do budoucna nebude
umět pracovat naplno: účty (sítě, e-mail, obchod), web, zapnuté sítě.  U každé položky je, jestli už je hotová,
a jedno tlačítko, které vede přesně tam, kde se to zařídí.  Nic se tu nezakládá ani neodesílá samo.

Čisté Python bez AppKitu (testy kdekoli).  Volba typu: doupe/doporuceni.json (jen id typu).
"""
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))

# id, název, klíčová slova (bez diakritiky), položky
# položka: (id, text, druh, cíl) – druh "ucet" (cíl = id v trezor.KATALOG), "web" (vlastní web v Účtech: název|adresa),
#          "sit" (síť zapnutá v Klonech), "obchod" (web a popis v kartě Obchod)
TYPY = (
    ("remeslo", "Řemeslo a stavby", r"\b(hal[ay]|stavb|montaz|realizac|remesl|truhl|zahrad|staveb|instalat|strech|ploty|"
     r"kone|staj|farm|zemedel)", (
        ("profil", "Web a popis firmy v kartě Obchod", "obchod", ""),
        ("facebook", "Facebook stránka firmy (komentáře a dotazy)", "ucet", "facebook"),
        ("instagram", "Instagram s fotkami realizací", "ucet", "instagram"),
        ("gmail", "E-mail, kam chodí poptávky", "ucet", "gmail"),
        ("gbp", "Firemní profil Google (recenze, mapy)", "web", "Firemní profil Google|https://business.google.com/"),
        ("sit-fb", "Klon na Facebooku zapnutý", "sit", "facebook"),
    )),
    ("eshop", "E-shop se zbožím", r"\b(e-?shop|eshop|shopify|woocommerce|shoptet|zbozi|objednav|kosik|dopravu?)", (
        ("profil", "Web obchodu a co prodáváš (karta Obchod)", "obchod", ""),
        ("shopify", "Administrace obchodu (Shopify, Shoptet…)", "web", "Shopify|https://accounts.shopify.com/"),
        ("gmail", "E-mail pro objednávky a zákazníky", "ucet", "gmail"),
        ("instagram", "Instagram (produkty, reels)", "ucet", "instagram"),
        ("facebook", "Facebook (reklamy, zprávy zákazníků)", "ucet", "facebook"),
        ("tiktok", "TikTok (krátká videa produktů)", "ucet", "tiktok"),
        ("sit-ig", "Klon na Instagramu zapnutý", "sit", "instagram"),
    )),
    ("digital", "Digitální produkty a kurzy", r"\b(e-?book|sablon|kurz|gumroad|digital|online|navod|predplat|webinar)", (
        ("profil", "Co prodáváš a kde (karta Obchod)", "obchod", ""),
        ("gumroad", "Prodejní místo (Gumroad)", "web", "Gumroad|https://gumroad.com/login"),
        ("gmail", "E-mail pro zákazníky", "ucet", "gmail"),
        ("instagram", "Instagram", "ucet", "instagram"),
        ("tiktok", "TikTok", "ucet", "tiktok"),
        ("youtube", "YouTube (ukázky a návody)", "ucet", "youtube"),
        ("sit-tt", "Klon na TikToku zapnutý", "sit", "tiktok"),
    )),
    ("lokal", "Místní podnik (kavárna, salon, služby)", r"\b(kavarn|restaura|salon|kadern|masaz|fitness|studio|"
     r"rezervac|pension|penzion|ubytovan)", (
        ("profil", "Web a otevírací doba (karta Obchod)", "obchod", ""),
        ("gbp", "Firemní profil Google (recenze, mapy)", "web", "Firemní profil Google|https://business.google.com/"),
        ("facebook", "Facebook stránka", "ucet", "facebook"),
        ("instagram", "Instagram", "ucet", "instagram"),
        ("gmail", "E-mail pro rezervace", "ucet", "gmail"),
        ("sit-ig", "Klon na Instagramu zapnutý", "sit", "instagram"),
    )),
    ("tvurce", "Tvůrce obsahu", r"\b(youtube|tiktok|influenc|tvurce|podcast|stream|vlog|reels)", (
        ("profil", "O čem tvoříš (karta Obchod)", "obchod", ""),
        ("youtube", "YouTube", "ucet", "youtube"),
        ("tiktok", "TikTok", "ucet", "tiktok"),
        ("instagram", "Instagram", "ucet", "instagram"),
        ("x", "X", "ucet", "x"),
        ("gmail", "E-mail pro spolupráce", "ucet", "gmail"),
        ("sit-tt", "Klon na TikToku zapnutý", "sit", "tiktok"),
    )),
    ("firma", "Firma a B2B služby", r"\b(b2b|konzult|agentur|ucetn|pravni|it sluzb|software|vyvoj|marketing)", (
        ("profil", "Web a čím se firma zabývá (karta Obchod)", "obchod", ""),
        ("linkedin", "LinkedIn", "ucet", "linkedin"),
        ("gmail", "Pracovní e-mail", "ucet", "gmail"),
        ("facebook", "Facebook stránka", "ucet", "facebook"),
        ("gbp", "Firemní profil Google", "web", "Firemní profil Google|https://business.google.com/"),
        ("sit-fb", "Klon na Facebooku zapnutý", "sit", "facebook"),
    )),
)


# Co majitel zrovna řeší → obecné důležité věci k té oblasti (platí pro každý byznys).  Typ podnikání nahoře jen
# přidá pár věcí navíc.  Nový druh "info": krátký údaj, který majitel napíše přímo v kartě (žádná hesla) –
# Tvor ho pak zná při každé práci (obchod.profil_cs).  cíl u "info" = nápověda do pole.
OBLASTI = (
    ("zaklad", "Základ", (
        ("profil", "Čím se firma zabývá a web (karta Obchod)", "obchod", ""),
        ("nazev", "Název firmy nebo značky", "info", "např. HalyTexas s.r.o."),
        ("zakaznik", "Kdo je tvůj zákazník", "info", "např. zemědělci a firmy v ČR, co staví halu"),
        ("kontakt", "Kontakt pro zákazníky (telefon, e-mail)", "info", "např. +420 …, info@…"),
        ("oblast", "Kde působíš", "info", "např. celá ČR a Slovensko"),
        ("ton", "Jak mluvit se zákazníky", "info", "např. tykat, krátce, odborně, bez emoji"),
        ("gmail", "E-mail, kam chodí poptávky", "ucet", "gmail"),
    )),
    ("web", "Web", (
        ("profil", "Adresa webu a popis (karta Obchod)", "obchod", ""),
        ("web_sprava", "Kde se web upravuje (WordPress, Wix, Shoptet…)", "info", "např. WordPress, správce: …"),
        ("web_hosting", "Doména a hosting – u koho a do kdy", "info", "např. Wedos, doména do 03/2027"),
        ("web_cil", "Co má web udělat (poptávka, nákup, telefon)", "info", "např. hlavně poptávkový formulář"),
        ("web_sluzby", "Hlavní služby nebo produkty a ceny", "info", "např. haly od 800 Kč/m², montáž, doprava"),
        ("web_foto", "Kde jsou fotky a loga (složka, disk)", "info", "např. Plocha/Fotky realizací"),
        ("web_formular", "Kam chodí formulář z webu", "info", "např. poptavky@…"),
        ("gsc", "Google Search Console (jak tě hledají)", "web", "Search Console|https://search.google.com/search-console"),
        ("ga", "Google Analytics (návštěvnost)", "web", "Google Analytics|https://analytics.google.com/"),
        ("gbp", "Firemní profil Google (recenze, mapy)", "web", "Firemní profil Google|https://business.google.com/"),
    )),
    ("site", "Sítě", (
        ("facebook", "Facebook stránka", "ucet", "facebook"),
        ("instagram", "Instagram", "ucet", "instagram"),
        ("tiktok", "TikTok", "ucet", "tiktok"),
        ("site_temata", "O čem příspěvky (témata, hashtagy)", "info", "např. realizace, novinky, tipy; #haly"),
        ("site_nikdy", "Co nikdy nepsat", "info", "např. ceny veřejně, konkurence"),
        ("ton", "Jak mluvit se zákazníky", "info", "např. tykat, krátce, odborně, bez emoji"),
        ("sit-fb", "Klon na Facebooku zapnutý", "sit", "facebook"),
    )),
    ("poptavky", "Poptávky", (
        ("gmail", "E-mail, kam chodí poptávky", "ucet", "gmail"),
        ("kontakt", "Kontakt pro zákazníky (telefon, e-mail)", "info", "např. +420 …, info@…"),
        ("pop_ceny", "Orientační ceny, co můžu říct", "info", "např. od 800 Kč/m², přesně po zaměření"),
        ("pop_odpoved", "Jak odpovídat na poptávku", "info", "např. poděkovat, zeptat se na rozměry a termín"),
        ("pop_termin", "Termíny a kapacita", "info", "např. volno od března"),
        ("oblast", "Kde působíš", "info", "např. celá ČR a Slovensko"),
    )),
    ("eshop", "E-shop", (
        ("shopify", "Administrace obchodu (Shopify, Shoptet…)", "web", "Shopify|https://accounts.shopify.com/"),
        ("esh_sortiment", "Co prodáváš a za kolik", "info", "např. 3 produkty, 290–990 Kč"),
        ("esh_doprava", "Doprava a platby", "info", "např. Zásilkovna, karta, převod"),
        ("esh_podminky", "Obchodní podmínky a reklamace (odkaz)", "info", "https://…/obchodni-podminky"),
        ("gmail", "E-mail pro objednávky", "ucet", "gmail"),
    )),
    ("reklama", "Reklama", (
        ("meta_ads", "Reklamy na Facebooku a Instagramu (Meta)", "web", "Meta Business|https://business.facebook.com/"),
        ("google_ads", "Google Ads", "web", "Google Ads|https://ads.google.com/"),
        ("rek_rozpocet", "Měsíční rozpočet na reklamu", "info", "např. 5 000 Kč"),
        ("zakaznik", "Kdo je tvůj zákazník", "info", "např. zemědělci a firmy v ČR, co staví halu"),
        ("rek_nabidka", "Co teď nabízíš (akce, novinka)", "info", "např. sleva 10 % do konce měsíce"),
    )),
)
INFO_MAX = 300


def _fold(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _cesta():
    return os.path.join(HERE, "doupe", "doporuceni.json")


def zvoleny():
    try:
        with open(_cesta(), encoding="utf-8") as f:
            t = json.load(f).get("typ")
        return t if any(t == x[0] for x in TYPY) else None
    except (OSError, ValueError, AttributeError):
        return None


def zvol(typ):
    """Majitel si typ vybral sám (nebo „auto“ = podle toho, co o sobě napsal).  → True, když typ existuje."""
    if typ != "auto" and not any(typ == x[0] for x in TYPY):
        return False
    d = _cti()
    d["typ"] = None if typ == "auto" else typ
    _zapis(d)
    return True


def _cti():
    try:
        with open(_cesta(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _zapis(d):
    p = _cesta()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def _info_klice():
    return {pid: popis for _, _, pol in OBLASTI for pid, popis, druh, _ in pol if druh == "info"}


def info():
    """{klíč: text} – co majitel vyplnil v „Co ještě chybí“."""
    d = _cti().get("info")
    zn = _info_klice()
    return {k: str(v) for k, v in (d or {}).items() if k in zn and str(v).strip()} if isinstance(d, dict) else {}


def uloz_info(klic, text):
    """Uloží krátký údaj (žádná hesla – jen to, co může Tvor říct nebo použít).  → chyba | None"""
    if klic not in _info_klice():
        return "Neznámá položka."
    t = " ".join(str(text or "").split())[:INFO_MAX]
    if re.search(r"(?i)\b(heslo|password|pin)\b\s*[:=]", t):
        return "Hesla sem nepiš – patří do Účtů (Klíčenka)."
    d = _cti()
    i = d.get("info") if isinstance(d.get("info"), dict) else {}
    if t:
        i[klic] = t
    else:
        i.pop(klic, None)
    d["info"] = i
    _zapis(d)
    return None


def info_cs():
    """Pro Tvora do kontextu: co o sobě majitel napsal."""
    i, zn = info(), _info_klice()
    if not i:
        return ""
    return "\n".join("- %s: %s" % (zn[k], v) for k, v in i.items())


def oblast():
    o = _cti().get("oblast")
    return o if any(o == x[0] for x in OBLASTI) else "zaklad"


def zvol_oblast(o):
    if not any(o == x[0] for x in OBLASTI):
        return False
    d = _cti()
    d["oblast"] = o
    _zapis(d)
    return True


def odhad(text):
    """Typ podnikání podle textu (popis, web, profil sítí): nejvíc zásahů klíčových slov.  None = nepoznal."""
    t = _fold(text)
    best, n = None, 0
    for tid, _, rx, _ in TYPY:
        k = len(re.findall(rx, t))
        if k > n:
            best, n = tid, k
    return best


def _text_majitele():
    out = []
    try:
        import obchod
        p = obchod.profil()
        out += [p.get("web") or "", p.get("about") or ""]
    except Exception:
        pass
    try:
        import socialni
        out.append(socialni.profil()[:3000])
    except Exception:
        pass
    return "\n".join(out)


def _obchod_ok():
    try:
        import obchod
        p = obchod.profil()
        return bool(p.get("web") or p.get("about"))
    except Exception:
        return False


def _site_zapnute():
    try:
        import socialni
        c = socialni.cinnosti()
        return {s for s in socialni.SITE if c.get(s)}
    except Exception:
        return set()


def karta(ulozene=None, vlastni=None, site=None, obchod_ok=None, text=None):
    """{typ, nazev, auto, typy:[[id, název]], polozky:[{id, text, hotovo, akce}], hotovo, celkem} pro Doupě.
    ulozene = {id účtu: login} z trezor.prehled(); vlastni = [{id, nazev, url}] z propojeni.vlastni().
    akce: {"ucet": id} | {"web": [název, adresa]} | {"open": "klony" | "obchod"}"""
    if ulozene is None:
        try:
            import trezor
            ulozene = trezor.prehled()
        except Exception:
            ulozene = {}
    if vlastni is None:
        try:
            import propojeni
            vlastni = propojeni.vlastni()
        except Exception:
            vlastni = []
    site = _site_zapnute() if site is None else set(site)
    obchod_ok = _obchod_ok() if obchod_ok is None else obchod_ok
    vol = zvoleny()
    typ = vol or odhad(_text_majitele() if text is None else text) or "remeslo"
    t = next(x for x in TYPY if x[0] == typ)
    obl = oblast()
    o = next(x for x in OBLASTI if x[0] == obl)
    vyplneno = info()
    seznam, videne = [], set()
    # obecné věci k tomu, co zrovna řešíš; typ podnikání přidá své (u Základu a Sítí – jinde by to bylo navíc)
    extra = t[3] if obl in ("zaklad", "site") else ()
    for pol in tuple(o[2]) + tuple(extra):
        if pol[0] not in videne:
            videne.add(pol[0])
            seznam.append(pol)
    polozky = []
    for pid, popis, druh, cil in seznam:
        if druh == "info":
            v = vyplneno.get(pid, "")
            polozky.append({"id": pid, "text": popis, "hotovo": bool(v),
                            "akce": {"info": pid, "napoveda": cil, "hodnota": v}})
            continue
        if druh == "ucet":
            hotovo, akce = bool(ulozene.get(cil)), {"ucet": cil}
        elif druh == "web":
            nazev, url = cil.split("|", 1)
            hostu = re.sub(r"^https://([^/]+).*$", r"\1", url)
            v = next((x for x in vlastni if hostu.split(".")[-2] in x.get("url", "")), None)
            hotovo = bool(v and ulozene.get(v["id"]))
            akce = {"ucet": v["id"]} if v else {"web": [nazev, url]}
        elif druh == "sit":
            hotovo, akce = cil in site, {"open": "klony"}
        else:
            hotovo, akce = bool(obchod_ok), {"open": "obchod"}
        polozky.append({"id": pid, "text": popis, "hotovo": hotovo, "akce": akce})
    return {"typ": typ, "nazev": t[1], "auto": vol is None, "typy": [[x[0], x[1]] for x in TYPY],
            "oblast": obl, "oblasti": [[x[0], x[1]] for x in OBLASTI],
            "polozky": polozky, "hotovo": sum(1 for p in polozky if p["hotovo"]), "celkem": len(polozky)}
