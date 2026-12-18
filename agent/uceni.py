# -*- coding: utf-8 -*-
"""
uceni.py – Tvor se učí sám: udělá úkol, Claude (trenér) se podívá, jak ho dělal, napíše mu chyby a pravidla,
tvor si je zapíše a příště podle nich pracuje.  Pak si trenér řekne o další cvičný úkol a kolo jede znovu.

Smyčka (příkaz „uč se“ = pořád až do denního limitu / Esc, „uč se 5“ = 5 kol):
    úkol → tvor ho viditelně udělá → záznam kroků (nástroje, chyby, čas, výsledek, snímek obrazovky)
         → trenér (Claude API) → {"chyby", "lekce", "dalsi_ukol", "navrh_kodu"}
         → lekce do lekce.json (jdou do promptu tvora), návrhy kódu do navrhy.md → další kolo
Po každém běžném úkolu (bez příkazu) trenér krátce zkontroluje i ten – když to dovolí denní limit.

Dozor:   během KAŽDÉHO úkolu se trenér každých ~10 s (TVOR_DOZOR_S) podívá na poslední kroky a obrazovku.  Když tvor
         dělá něco mimo zadání, dostane hned opravu a úkol nesmí dokončit, dokud ji trenér neuzná.  „dozor vypni“.
Stopka:  Esc / Stop v panelu ukončí úkol i celé učení.  „uč se stop“ vypne kontrolu po úkolech.
Limit:   TVOR_UCENI_TOKENY (výchozí 20 000 000 tokenů za den, počítá se VŠECHNO, co tvor za den pošle do API,
         i běžná práce), TVOR_UCENI_KOL (nejvíc 10 kol za den).  Po dosažení limitu se učení samo zastaví.

Soubory (doupe/uceni/, jen na Macu, do gitu nejdou): lekce.json, denik.jsonl, navrhy.md, limit.json, stav.json
"""
import base64
import json
import os
import re
import threading
import time
import unicodedata

import dovednosti as _dov          # zakrytí tajných údajů a zobecnění zadání (soukromí)

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "doupe", "uceni")
DENNI_TOKENY = int(os.getenv("TVOR_UCENI_TOKENY", "40000000") or 0)
DENNI_KOLA = int(os.getenv("TVOR_UCENI_KOL", "0") or 0)          # 0 = kola nehlídat, hlídá se jen limit tokenů
MAX_LEKCI = 30
KONTROLA_TOKENY = 2500            # max. délka odpovědi trenéra
_LOCK = threading.Lock()

PRANI = """Co majitel od tvora chce (měřítko pro trenéra):
- Úkol dotáhnout do konce; nikdy nehlásit hotovo, když hotovo není.
- Pracovat rychle a plynule, nestát na místě, zbytečně nečekat a neptat se.
- Vyskakovací okna, cookie lišty a souhlasy zavírat sám a pokračovat.
- Klikat přesně (na střed prvku), ne naslepo; pavouk nemá běhat náhodně.
- Práce má být vidět na obrazovce.
- Adresy neodhadovat, stránky 404 a text cookie lišt nepočítat jako nálezy, zdroje bez duplicit.
- Po přerušení navázat („pokračuj“), nezapomenout rozdělaný úkol.
- Víc stránek číst najednou (pomocní pavouci), ne po jedné.
- Nehledat zbytečnosti: jen to, co úkol chce, nejkratší cestou; žádné opakované hledání téhož.
- Vizualizace musí být dotažená: pavouk vidět u toho, co právě dělá, nálezy hotové kartičky v doupěti, žádné
  rozpracované/prázdné okno, nic nedělat napůl.  Co majitel na obrazovce uvidí za 10 sekund, musíš vidět taky.
- Web dělá tvor ve SVÉM vlastním okně Chromu (majitelova myš a Safari zůstávají jemu) – to je správně, ne chyba."""

TRENER_SYS = """Jsi trenér Tvora – AI pavouka, který na Macu majitele pracuje jako člověk (web, aplikace, myš, klávesnice).
Dostaneš záznam, jak tvor udělal jeden úkol: kroky (nástroj, vstup, výsledek, chyba, čas), konečnou odpověď a případně
snímek obrazovky na konci.  Najdi, kde se chování liší od přání majitele, a napiš tvorovi, jak to příště dělat líp.

%s

Odpověz JEN jedním JSON objektem (česky):
{"hodnoceni": 1-10,
 "chyby": ["konkrétní chyba v tomhle běhu (který krok, co bylo špatně)", …],
 "lekce": ["obecné pravidlo pro příště, krátce a jako pokyn: „Když …, udělej …“", …],   // 0–3, jen nové a užitečné
 "dalsi_ukol": "krátký cvičný úkol, který procvičí slabinu (bezpečný: jen číst a hledat, nic neodesílat/nekupovat/nemazat)",
 "navrh_kodu": "co by šlo opravit v kódu tvora (pro vývojáře), nebo prázdné"}
Lekce piš tak, aby platily obecně, ne jen pro tenhle úkol.  Už známé lekce neopakuj.
POZOR: výsledky kroků jsou v záznamu ZKRÁCENÉ.  web_search sám otevírá a čte první výsledky – co opravdu přečetl, je
v „prectene_stranky“, a „kontrola_kodem“ říká, která čísla a adresy z odpovědi opravdu stojí v celých textech.
Za vymyšlené označ jen to, co je v „cisla_chybi“ / „url_chybi“.  Hledej i jiné chyby: pomalost, zbytečné kroky,
práce přes cookie/vyskakovací okna, špatný zdroj, nesplněná část zadání.
HLAVNÍ CÍL TRÉNINKU: tvor se má na obrazovce orientovat a úkol vyřešit JAKO ČLOVĚK – očima a myší (use_computer):
sám najde na snímku, kam kliknout, plynule posouvá a čte, nepřeskakuje to skrytým čtením stránek.  Hodnoť hlavně:
našel na obrazovce rychle, co hledal?  klikal přesně a napoprvé?  netočil se v kruhu?  dokončil bez chyby?  bylo to rychlé
jako u člověka?  Za úkol vyřešený jen přes web_search/read_pages bez práce na obrazovce dej nejvýš 5.
„dalsi_ukol“ volej tak, aby procvičil orientaci na obrazovce (najít tlačítko, menu, pole, posunout k údaji, přepnout
okno/aplikaci) – vždy bezpečně, nic neodesílat, nemazat a v aplikacích majitele nic nevytvářet (poznámky, soubory).  Web dělá tvor ve SVÉM okně Chromu, ne v Safari
majitele – v zadání „dalsi_ukol“ Safari nezmiňuj a za práci v Chromu ho nekárej.  „dalsi_ukol“ dávej hlavně na
webu (asi 4 z 5); v aplikacích Macu jen čtení.  Nikdy nezadávej Nastavení systému (oprávnění, Zpřístupnění), nic,
co chce potvrzení majitele, ani úkoly o posouvání samotného Tvora.  Pavouk na snímcích jeho okna Chromu není (sedí na ploše) – nepiš lekce o tom, kde je nebo kam ho posunout, a nekárej za to, že ho nehledal.  Okna majitele (Finder…) za Tvorovým oknem
nejsou chyba – nežádej jejich zavření.""" % PRANI


# --------------------------------------------------------------------------------------------- soubory
def P(name):
    os.makedirs(BASE, exist_ok=True)
    return os.path.join(BASE, name)


def _load(name, default):
    try:
        with open(P(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(name, data):
    path = P(name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _today():
    return time.strftime("%Y-%m-%d")


# --------------------------------------------------------------------------------------------- denní limit
def pricti(tokeny):
    """Započítá tokeny dnešního dne (volá se po každé odpovědi API)."""
    try:
        tokeny = int(tokeny or 0)
    except (TypeError, ValueError):
        return
    if tokeny <= 0:
        return
    with _LOCK:
        d = _load("limit.json", {})
        if d.get("den") != _today():
            d = {"den": _today(), "tokeny": 0, "kola": 0}
        d["tokeny"] = d.get("tokeny", 0) + tokeny
        _save("limit.json", d)


def pricti_usage(resp):
    u = getattr(resp, "usage", None)
    if u is None:
        return
    n = 0
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        try:
            n += int(getattr(u, k, 0) or 0)
        except (TypeError, ValueError):
            pass
    pricti(n)


def dnes():
    d = _load("limit.json", {})
    return d if d.get("den") == _today() else {"den": _today(), "tokeny": 0, "kola": 0}


def kolo_navic():
    with _LOCK:
        d = dnes()
        d["kola"] = d.get("kola", 0) + 1
        _save("limit.json", d)


def zbyva():
    """→ (smí se dál učit?, důvod když ne)."""
    d = dnes()
    if DENNI_TOKENY and d.get("tokeny", 0) >= DENNI_TOKENY:
        return False, "dnešní limit API je vyčerpaný (%s z %s tokenů)" % (cislo(d["tokeny"]), cislo(DENNI_TOKENY))
    if DENNI_KOLA and d.get("kola", 0) >= DENNI_KOLA:
        return False, "dnešní limit kol učení (%d) je vyčerpaný" % DENNI_KOLA
    return True, ""


def cislo(n):
    return "{:,}".format(int(n)).replace(",", " ")


def zapnuto():
    return _load("stav.json", {}).get("po_ukolu", True)


def nastav(po_ukolu):
    st = _load("stav.json", {})
    st["po_ukolu"] = bool(po_ukolu)
    _save("stav.json", st)


# --------------------------------------------------------------------------------------------- lekce
def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))


# lekce o tom, kde je pavouk / ať ho tvor posune k hodnotě: v tréninku ve vlastním okně Chromu pavouk na
# snímku vůbec není → tvor se pak točil („kde je pavouk?“, „pavouka nevidím“) a přišel o kola
_POLOHA_RX = re.compile(r"(pavouk|tvor|postavi[cč]k|sebe)\w*.{0,60}(pozic|poloh|kde je|nevid|p[rř]esu[nň]|"
                        r"posu[nň]|u hodnot|k hodnot|dob[eě]hn|najdi sebe)|(pozic|poloh)\w* (pavouk|tvor)", re.I)


def je_o_poloze(t):
    return bool(_POLOHA_RX.search(str(t or "")))


def _lekce_bez_soukromi(x):
    """Lekce bez tajných údajů a bez textu zadání (starší lekce měly „ukol“ = doslovné zadání → při čtení se
    zahodí; lekce platí obecně, zadání k ní není potřeba)."""
    return {"text": _dov.zakryj_tajne(x.get("text")), "at": x.get("at", "")}


def lekce():
    return [_lekce_bez_soukromi(x) for x in _load("lekce.json", []) if isinstance(x, dict) and x.get("text")
            and not je_o_poloze(x.get("text"))]


def pridej_lekce(texty, ukol=""):
    """Nové lekce (bez duplicit); nejstarší málo používané vypadnou, když je jich moc.  → počet nových."""
    with _LOCK:
        items = lekce()
        have = {_norm(x["text"]) for x in items}
        nove = 0
        for t in texty or []:
            t = _dov.zakryj_tajne(" ".join(str(t or "").split()))[:300]
            if len(t) < 10 or _norm(t) in have or je_o_poloze(t):
                continue
            items.append({"text": t, "at": time.strftime("%Y-%m-%d %H:%M")})     # bez textu zadání (soukromí)
            have.add(_norm(t))
            nove += 1
        _save("lekce.json", items[-MAX_LEKCI:])
    return nove


def prompt_text():
    """Blok do systémového promptu tvora: co se naučil z tréninku."""
    items = lekce()
    if not items:
        return ""
    return ("\n\nNAUČENO Z TRÉNINKU (trenér Claude ti tohle napsal po tvých předchozích úkolech – drž se toho):\n"
            + "\n".join("- " + x["text"] for x in items[-MAX_LEKCI:]))


# --------------------------------------------------------------------------------------------- záznam úkolu
_PSANI_NASTROJE = ("nastav_hodnotu", "zapis_poznamku", "type_text", "napis")
_PSANI_KLICE = ("text", "value", "hodnota", "obsah", "content")
_TAJNE_KLICE = ("password", "heslo", "secret", "token", "pin", "api_key", "klic", "klíč")


def _vstup_bez_soukromi(name, args):
    """Vstup nástroje pro trenéra a deník: psaný text jen jako délka, tajné klíče pryč, tajné hodnoty zakryté."""
    if not isinstance(args, dict):
        return _dov.zakryj_tajne(_short(args, 300))
    out = {}
    psani = name in _PSANI_NASTROJE or str(args.get("action") or "").lower() in ("type", "napis", "napsat")
    for k, v in args.items():
        kl = str(k).lower()
        if any(x in kl for x in _TAJNE_KLICE):
            out[k] = "[tajný údaj]"
        elif psani and kl in _PSANI_KLICE and isinstance(v, str):
            out[k] = "(text, %d znaků)" % len(v)
        else:
            out[k] = v
    return _dov.zakryj_tajne(_short(out, 300))


def zaznam(task, trace, answer="", duvod="", sekundy=0.0):
    """Záznam jednoho běhu pro trenéra (a do deníku).  Soukromí: tajné údaje zakryté, psaný text jen jako délka."""
    kroky = []
    for i, t in enumerate(trace or [], 1):
        kroky.append({"krok": i, "nastroj": t.get("name"), "vstup": _vstup_bez_soukromi(t.get("name"), t.get("args")),
                      "vysledek": _dov.zakryj_tajne(_short(t.get("out"), 500)), "chyba": bool(t.get("err")),
                      "s": round(float(t.get("s") or 0), 1)})
    ctene = [dict(x, zacatek=_dov.zakryj_tajne(x.get("zacatek"))) for x in prectene(trace)[:20]]
    return {"at": time.strftime("%Y-%m-%d %H:%M"), "ukol": _dov.zakryj_tajne(str(task)[:500]), "kroky": kroky[-40:],
            "prectene_stranky": ctene,
            "kontrola_kodem": overeni(answer, trace),
            "odpoved": _dov.zakryj_tajne(str(answer or "")[:2000]), "konec": duvod or "",
            "s": round(float(sekundy or 0), 1)}


_NUM_RX = re.compile(r"(?<![\w.,])\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?|(?<![\w.,])\d+[.,]\d+|(?<![\w.,])\d{3,}")
_URL_RX = re.compile(r"https?://[^\s\"'<>)\]]+")


def _num_key(x):
    return re.sub(r"[ \u00a0]", "", x).replace(",", ".")


def prectene(trace):
    """Co tvor OPRAVDU přečetl: [{"url", "znaku", "zacatek"}] – i stránky, které web_search čte sám (pole „read“)."""
    out = []
    for t in trace or []:
        name, raw = t.get("name"), t.get("out") or ""
        if name == "web_search":
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict):
                for r, txt in zip(d.get("results") or [], d.get("read") or []):
                    txt = str(txt or "")
                    out.append({"url": (r or {}).get("url", ""), "znaku": len(txt), "zacatek": _short(txt, 160)})
        elif name in ("open_url", "read_pages", "read_more", "read_results", "crawl") and raw:
            u = (t.get("args") or {}).get("url") or ", ".join(map(str, (t.get("args") or {}).get("urls") or []))
            out.append({"url": str(u)[:300], "znaku": len(raw), "zacatek": _short(raw, 160)})
    return out


def overeni(odpoved, trace):
    """Kontrola kódem: která čísla a adresy z odpovědi opravdu stojí ve výstupech nástrojů (celých, ne zkrácených).
    → {"cisla_ok", "cisla_chybi", "url_ok", "url_chybi"}"""
    vse = "\n".join(str(t.get("out") or "") + " " + json.dumps(t.get("args") or {}, ensure_ascii=False)
                    for t in trace or [])
    nums = {_num_key(x) for x in _NUM_RX.findall(vse)}
    vse_n = vse.replace("\\/", "/")
    res = {"cisla_ok": [], "cisla_chybi": [], "url_ok": [], "url_chybi": []}
    for x in dict.fromkeys(_NUM_RX.findall(str(odpoved or ""))):
        k = _num_key(x)
        if re.fullmatch(r"(19|20)\d\d", k):          # roky nekontrolovat
            continue
        res["cisla_ok" if k in nums or x in vse else "cisla_chybi"].append(x)
    for u in dict.fromkeys(_URL_RX.findall(str(odpoved or ""))):
        u = u.rstrip(".,;:")
        res["url_ok" if u in vse_n or u.rstrip("/") in vse_n else "url_chybi"].append(u)
    return res


def _short(v, n):
    if v is None:
        return ""
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n] + "…"


def _zakryj_vse(v):
    if isinstance(v, str):
        return _dov.zakryj_tajne(v)
    if isinstance(v, dict):
        return {k: _zakryj_vse(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_zakryj_vse(x) for x in v]
    return v


def do_deniku(z, hodnoceni=None):
    rec = dict(z)
    rec["ukol"] = _dov.zobecni(rec.get("ukol", ""))      # deník: zobecněný účel, ne doslovné zadání
    if hodnoceni is not None:
        rec["trener"] = _zakryj_vse(hodnoceni)
    try:
        with open(P("denik.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


# --------------------------------------------------------------------------------------------- trenér
def _json(text):
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def kontrola(client, model, z, snimek=None):
    """Trenér projde záznam → {"hodnoceni", "chyby", "lekce", "dalsi_ukol", "navrh_kodu"} | None."""
    known = "\n".join("- " + x["text"] for x in lekce()) or "(zatím žádné)"
    content = [{"type": "text", "text": "Už známé lekce:\n%s\n\nZáznam úkolu:\n%s" % (
        known, json.dumps(z, ensure_ascii=False, indent=1))}]
    if snimek:
        content.append({"type": "text", "text": "Snímek obrazovky na konci úkolu:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                     "data": base64.b64encode(snimek).decode("ascii")}})
    resp = client.messages.create(model=model, max_tokens=KONTROLA_TOKENY, system=TRENER_SYS,
                                  messages=[{"role": "user", "content": content}])
    pricti_usage(resp)
    text = "".join(getattr(b, "text", "") for b in (getattr(resp, "content", None) or [])
                   if getattr(b, "type", "") == "text")
    d = _json(text)
    if not d:
        try:                                           # proč trenér nic nevrátil – ať se dá opravit
            with open(P("trener-chyba.txt"), "a", encoding="utf-8") as f:
                f.write("\n--- %s stop=%s\n%s\n" % (time.strftime("%H:%M:%S"), getattr(resp, "stop_reason", "?"),
                                                    text[:3000]))
        except OSError:
            pass
        return None
    out = {"hodnoceni": d.get("hodnoceni"),
           "chyby": [str(x)[:400] for x in (d.get("chyby") or []) if str(x).strip()][:8],
           "lekce": [str(x)[:300] for x in (d.get("lekce") or []) if str(x).strip()][:3],
           "dalsi_ukol": " ".join(str(d.get("dalsi_ukol") or "").split())[:300],
           "navrh_kodu": str(d.get("navrh_kodu") or "").strip()[:1500]}
    return out


def uloz_vysledek(z, h):
    """Lekce do lekce.json, návrh kódu do navrhy.md, celé do deníku.  → počet nových lekcí."""
    nove = pridej_lekce(h.get("lekce"), z.get("ukol")) if h else 0
    if h and h.get("navrh_kodu"):
        try:
            with open(P("navrhy.md"), "a", encoding="utf-8") as f:
                f.write("\n## %s – %s\n%s\n" % (z.get("at"), _dov.zobecni(z.get("ukol", ""))[:120],
                                                 _dov.zakryj_tajne(h["navrh_kodu"])))
        except OSError:
            pass
    do_deniku(z, h)
    return nove


# --------------------------------------------------------------------------------------------- příkazy
def _plain(task):
    t = unicodedata.normalize("NFKD", str(task or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in t if not unicodedata.combining(c))))


def prikaz(task):
    """„uč se“, „uč se 5“, „uč se: <úkol>“, „uč se stop“, „uč se zapni“, „co ses naučil“ → (druh, arg) | None."""
    raw = " ".join(str(task or "").split())
    t = _plain(raw)
    if t in ("uc se stop", "uc se vypni", "prestan se ucit", "neuc se"):
        return ("vypni", None)
    if t in ("uc se zapni", "zapni uceni"):
        return ("zapni", None)
    if t in ("dozor vypni", "vypni dozor", "nehlidej me"):
        return ("dozor", False)
    if t in ("dozor zapni", "zapni dozor", "hlidej me"):
        return ("dozor", True)
    if t in ("co ses naucil", "co jsi se naucil", "lekce", "uceni zprava", "co ses naucil dnes"):
        return ("zprava", None)
    m = re.fullmatch(r"(?:uc se|uc se sam|trenuj|trening)(?: (\d{1,2}))?(?: kol\w*)?", t)
    if m:
        return ("sezeni", (int(m.group(1)) if m.group(1) else 0, None))      # 0 = pořád, dokud stačí limit / Esc
    m = re.match(r"^\s*(?:uč se|uc se|trénuj|trenuj)\s*:\s*(.+)$", raw, re.I)
    if m:
        return ("sezeni", (1, m.group(1).strip()))
    return None


def zprava():
    d = dnes()
    items = lekce()
    out = ["**Učení** – dnes %s z %s tokenů API, %d z %d kol. Kontrola po úkolech: %s. Průběžný dozor: %s." % (
        cislo(d.get("tokeny", 0)), cislo(DENNI_TOKENY) if DENNI_TOKENY else "∞", d.get("kola", 0), DENNI_KOLA,
        "zapnutá" if zapnuto() else "vypnutá",
        ("každých %g s" % DOZOR_S) if dozor_zapnuty() and DOZOR_S > 0 else "vypnutý")]
    if items:
        out.append("\n**Co jsem se naučil** (posledních %d):" % min(10, len(items)))
        out += ["- " + x["text"] for x in items[-10:]]
    else:
        out.append("\nZatím nemám žádné lekce – napiš „uč se“.")
    return "\n".join(out)


VYCHOZI_UKOLY = (
    "najdi tři české články o tom, kolik kávy denně je zdravé, a porovnej, co v nich stojí",
    "zjisti dnešní kurz eura v ČNB a ukaž zdroj",
    "najdi otevírací dobu nejbližší pošty v Praze 1 a ověř ji na dvou webech",
    "najdi na webu halytexas.cz, jaké typy hal nabízí, a ukaž mi stránku s nimi",
    "otevři mapy.cz, najdi cestu z Prahy do Brna autem a řekni, jak dlouho trvá",
    "najdi ve Finderu tři naposledy upravené soubory ve Stažených a řekni, co to je",
    "najdi zítřejší předpověď počasí pro Prahu na dvou různých webech a porovnej je",
    "najdi na Seznam Zprávách hlavní zprávu dne, otevři ji a shrň ji ve třech větách",
    "najdi tři firmy, které v Česku prodávají ocelové haly, a dej mi jejich weby",
    "otevři Kalkulačku, spočítej 23 × 47 a řekni výsledek (nic neukládej)",
    "přes menu Apple → O tomto Macu zjisti, jakou verzi macOS mám, a okno zase zavři",
)


def _do_zitrka(stop, oznam):
    """Bez konce: když dojde denní limit, počkat do půlnoci (Esc dál funguje) a jet dál.  → False při Esc."""
    oznam("Učení: dnešní limit je vyčerpaný – pokračuju zítra (Esc = konec).")
    den = _today()
    while _today() == den:
        if stop():
            return False
        time.sleep(30)
    return True


VIZUALNE = ("[Trénink: udělej to na obrazovce jako člověk – podívej se, najdi to očima, klikej a posouvej "
            "(use_computer); jen čtení stránek bez obrazovky nestačí.  Web děláš ve SVÉM okně Chromu (ne v Safari "
            "majitele, to nech být).  Odpověz přesně na zadání – tolik položek, kolik chce, ve stejném formátu, nic navíc.  Co zůstalo na displeji nebo ve formuláři z dřívějška, nejdřív smaž (C, Vymazat) a udělej to sám.  Když web údaj nemá (např. jen 6h bloky místo hodin), neklikej dokola – dokonči s tím, co je, a napiš, co chybí.]  ")


def sezeni(kol, prvni, beh, kontroluj, oznam, stop):
    """Trénink: až `kol` kol (0 = bez konce – jede, dokud nedojde denní limit nebo Esc).  beh(úkol) → (záznam, snímek) – úkol udělá tvor;  kontroluj(záznam, snímek) → hodnocení;
    oznam(text) → panel / bublina;  stop() → True = Esc/konec.  Vrací markdown shrnutí pro majitele."""
    hotovo, nove, chyby, duvod = 0, 0, [], ""
    ukol = prvni or ""
    kol = max(0, int(kol or 0))
    i = -1
    while kol == 0 or i + 1 < kol:
        i += 1
        ok, why = zbyva()
        if not ok and kol == 0 and _do_zitrka(stop, oznam):
            ok, why = zbyva()
        if not ok:
            duvod = why
            break
        if stop():
            duvod = "zastaveno"
            break
        if not ukol:
            ukol = VYCHOZI_UKOLY[(dnes().get("kola", 0) + i) % len(VYCHOZI_UKOLY)]
        kolo_navic()
        oznam("Učení – kolo %d%s: %s" % (i + 1, "/%d" % kol if kol else "", ukol[:80]))
        z, snimek = beh(ukol)
        if stop():
            duvod = "zastaveno"
            break
        oznam("Učení – trenér kontroluje kolo %d" % (i + 1))
        h = kontroluj(z, snimek)
        if not h and not stop():                  # trenér nevrátil JSON → jednou znovu
            h = kontroluj(z, snimek)
        n = uloz_vysledek(z, h)
        hotovo += 1
        nove += n
        d = dnes()
        oznam("Učení – kolo %d hotovo%s, +%d lekcí, dnes %s tokenů. Jedu dál (Esc = konec)." % (
            i + 1, " (%s/10)" % h.get("hodnoceni") if h and h.get("hodnoceni") is not None else "", n,
            cislo(d.get("tokeny", 0))))
        if h:
            chyby += ["kolo %d: %s" % (i + 1, c) for c in h.get("chyby", [])[:3]]
            ukol = h.get("dalsi_ukol") or ""
        else:
            ukol = ""
        if kol == 0:                                # bez konce: jede, dokud majitel neřekne dost (Esc / „uč se stop“)
            if i % 3 == 2:                          # každé 3. kolo jiný druh úkolu (pohyb, soubory, aplikace…)
                ukol = VYCHOZI_UKOLY[(dnes().get("kola", 0) + i) % len(VYCHOZI_UKOLY)]
    if not duvod:
        duvod = "hotovo"
    out = ["**Učení: %d kol, %d nových lekcí** (%s)." % (hotovo, nove, duvod)]
    if chyby:
        out.append("\nCo trenér našel:")
        out += ["- " + c for c in chyby[:9]]
    nov = lekce()[-nove:] if nove else []
    if nov:
        out.append("\nNové lekce (od teď podle nich pracuju):")
        out += ["- " + x["text"] for x in nov]
    d = dnes()
    out.append("\nDnes spotřebováno %s z %s tokenů API. Zastavíš mě Esc. Lekce: „co ses naučil“." % (
        cislo(d.get("tokeny", 0)), cislo(DENNI_TOKENY) if DENNI_TOKENY else "∞"))
    return "\n".join(out)


# --------------------------------------------------------------------------------------------- průběžný dozor
DOZOR_S = float(os.getenv("TVOR_DOZOR_S", "10") or 0)          # jak často se trenér dívá (s); 0 = vypnuto
DOZOR_MODEL = os.getenv("TVOR_DOZOR_MODEL", "").strip()          # prázdné = rychlý model tvora

DOZOR_SYS = """Jsi trenér Tvora a díváš se mu přes rameno PRŮBĚŽNĚ (každých pár sekund), zatímco pracuje na úkolu.
Dostaneš zadání, posledních pár kroků (nástroj, vstup, výsledek) a snímek obrazovky.  Rozhodni, jestli tvor teď
dělá něco, co neodpovídá zadání nebo přáním majitele.  Dívej se hlavně na SNÍMEK očima majitele: co by on za 10 s
viděl špatně – otevřené cookie/vyskakovací okno, přes které tvor pracuje, pavouk jinde, než se pracuje, prázdné nebo
napůl hotové okno či kartička, zbytečné hledání, stání na místě.  To hlas hned.  Nehlas jen to, co tvor právě
rozpracovává správným směrem.  Web dělá tvor ve SVÉM okně Chromu: jiná okna majitele (Finder, Safari…) nejsou jeho
věc – nikdy po něm nechtěj, ať je zavře, schová nebo hledá.

%s

Odpověz JEN jedním JSON objektem:
{"ok": true}  – když je všechno v pořádku, nebo
{"ok": false, "chyba": "co přesně dělá špatně (krátce)", "oprava": "co má udělat TEĎ, aby to bylo správně",
 "lekce": "obecné pravidlo pro příště (krátce)"}""" % PRANI


class Dozor:
    """Trenér se během úkolu každých DOZOR_S sekund podívá na poslední kroky a obrazovku.  Najde-li odchylku,
    tvor dostane opravu a NESMÍ úkol dokončit, dokud ji trenér při další kontrole neuzná za opravenou."""

    def __init__(self, client, model, task, interval=None, clock=time.monotonic):
        self.client, self.model, self.task = client, model, task
        self.interval = DOZOR_S if interval is None else interval
        self.clock = clock
        self.last = clock()
        self.seen = 0                      # kolik kroků trenér už viděl
        self.open = None                   # neopravená chyba {"chyba", "oprava", "lekce"}
        self.kontrol = 0
        self.oprav = 0

    def aktivni(self):
        return bool(self.client) and self.interval > 0 and dozor_zapnuty() and zbyva_tokeny()

    def kdy(self, trace):
        """Je čas na kontrolu?  (uplynul interval a přibyly kroky, nebo je otevřená chyba a tvor něco udělal)"""
        return self.aktivni() and len(trace) > self.seen and (
            self.open is not None or self.clock() - self.last >= self.interval)

    def zkontroluj(self, trace, snimek=None, odpoved=None):
        """→ None (v pořádku / nic nového) nebo text opravy pro tvora.  odpoved = co chce tvor odevzdat (finish)."""
        self.last = self.clock()
        nove = trace if odpoved else trace[max(0, self.seen - 2):]
        self.seen = len(trace)
        self.kontrol += 1
        kroky = [{"nastroj": t.get("name"), "vstup": _short(t.get("args"), 250), "vysledek": _short(t.get("out"), 350),
                  "chyba": bool(t.get("err"))} for t in nove[-(20 if odpoved else 8):]]
        kroky = [dict(k, vstup=_dov.zakryj_tajne(k["vstup"]), vysledek=_dov.zakryj_tajne(k["vysledek"]))
                 for k in kroky]
        text = "Zadání: %s\n\nPoslední kroky:\n%s" % (_dov.zakryj_tajne(self.task),
                                                     json.dumps(kroky, ensure_ascii=False, indent=1))
        if odpoved:
            text += ("\n\nStránky, které opravdu přečetl (i ty, co web_search čte sám):\n"
                     + _dov.zakryj_tajne(json.dumps(prectene(trace)[:12], ensure_ascii=False, indent=1))
                     + "\nKontrola kódem (čísla/adresy z odpovědi nalezené v CELÝCH výstupech nástrojů):\n"
                     + _dov.zakryj_znama(json.dumps(overeni(odpoved, trace), ensure_ascii=False)))
            text += ("\n\nTvor teď chce úkol ODEVZDAT s touhle odpovědí – ověř, že všechno, co tvrdí (přečtené "
                     "články, čísla, citace, adresy), opravdu prošlo jeho kroky. Vymyšlené nebo nedoložené = ok:false:\n"
                     + _dov.zakryj_tajne(_short(odpoved, 2500)))
        if self.open:
            text += "\n\nPřed chvílí jsi mu vytkl: %s → oprava: %s.  Opravil to?" % (self.open["chyba"], self.open["oprava"])
        content = [{"type": "text", "text": text}]
        if snimek:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                         "data": base64.b64encode(snimek).decode("ascii")}})
        try:
            resp = self.client.messages.create(model=self.model, max_tokens=400, system=DOZOR_SYS,
                                               messages=[{"role": "user", "content": content}])
        except Exception:
            return None                      # dozor nesmí shodit úkol
        pricti_usage(resp)
        d = _json("".join(getattr(b, "text", "") for b in (getattr(resp, "content", None) or [])
                          if getattr(b, "type", "") == "text")) or {"ok": True}
        if d.get("ok", True) is not False:
            if self.open and self.open.get("lekce"):
                pridej_lekce([self.open["lekce"]], self.task)      # opraveno → pravidlo si zapamatuje
            self.open = None
            return None
        self.open = {k: _dov.zakryj_tajne(" ".join(str(d.get(k) or "").split()))[:n]
                     for k, n in (("chyba", 400), ("oprava", 400), ("lekce", 300))}
        self.oprav += 1
        return oprava_text(self.open)

    def blokuje_konec(self):
        """Neopravená chyba → text pro odmítnutí finish, jinak None."""
        if self.open is None:
            return None
        return ("trenér hlásí neopravenou chybu: %s – nejdřív udělej: %s" % (self.open["chyba"], self.open["oprava"]))


def oprava_text(o):
    return ("⛔ TRENÉR TĚ ZASTAVIL: %s\nNEPOKRAČUJ v úkolu jinak – nejdřív tohle oprav: %s\n"
            "Až to bude správně, trenér tě pustí dál (finish do té doby neprojde)." % (o["chyba"], o["oprava"]))


def dozor_zapnuty():
    return _load("stav.json", {}).get("dozor", True)


def nastav_dozor(on):
    st = _load("stav.json", {})
    st["dozor"] = bool(on)
    _save("stav.json", st)


def zbyva_tokeny():
    d = dnes()
    return not DENNI_TOKENY or d.get("tokeny", 0) < DENNI_TOKENY
