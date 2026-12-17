# -*- coding: utf-8 -*-
"""
pruvodce.py – průvodce prvním spuštěním.  Kupující stáhne Tvora a za pár kliků má hotovo to, co majitel řešil
ručně: oprávnění macOS, vlastní Chrome pro klony, přihlášení na sítích, spuštění po přihlášení a Mac, který neusne.

Apple oprávnění (Zpřístupnění, Záznam obrazovky, Plný přístup k disku, Automatizace) musí zapnout člověk – obejít
to nejde.  Průvodce proto u každého kroku jen otevře SPRÁVNÝ panel Nastavení (nebo vyvolá systémový dotaz, kde jen
klikne „Povolit“) a sám pozná, kdy je hotovo – majitel nic nepotvrzuje a nic nehledá.

Stav kroku:  True = hotovo, False = chybí, None = nejde poznat / netýká se.
Jen standardní knihovna (detekce, které potřebují macOS, se předávají zvenku) – importuje se i na Linuxu (testy).

    st = stav(detektory)        # [{"id","nazev","popis","hotovo","akce","nutny"}]
    otevri("screen")             # otevře panel Nastavení pro krok
    zapni_po_prihlaseni(True)    # LaunchAgent ~/Library/LaunchAgents/cz.tvor.agent.plist
    oznac_hotovo()               # průvodce se už sám neukáže (příkaz „průvodce“ ho vrátí)
"""
import json
import os
import plistlib
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
IS_MAC = sys.platform == "darwin"
BUNDLE_ID = "cz.tvor.agent"
VERZE = 1                                   # zvýšení = průvodce se po aktualizaci ukáže znovu (nový krok)

PANE = "x-apple.systempreferences:com.apple.preference.security?"
PANELY = {
    "accessibility": PANE + "Privacy_Accessibility",
    "screen": PANE + "Privacy_ScreenCapture",
    "disk": PANE + "Privacy_AllFiles",
    "automation": PANE + "Privacy_Automation",
}

# id, název, co to dělá (jedna věta), tlačítko, nutný?
KROKY = (
    ("accessibility", "Zpřístupnění", "Tvor hýbe myší a píše jako ty. Zapni u Tvor vypínač.", "Otevřít Nastavení", True),
    ("screen", "Záznam obrazovky", "Tvor vidí, na co kliká. Zapni u Tvor vypínač.", "Otevřít Nastavení", True),
    ("automation", "Ovládání Safari a Chromu", "macOS se zeptá – jen klikni Povolit.", "Povolit", True),
    ("disk", "Plný přístup k disku", "Kvůli Chromu a souborům. Přetáhni Tvor do seznamu.",
     "Otevřít Nastavení", False),
    ("chrome", "Chrome pro klony", "Tvor si pustí vlastní Chrome (svůj profil, nic nepovoluješ). Tvůj Chrome nechá být.",
     "Spustit", False),
    ("ucty", "Účty na sítích", "Přihlas se jednou – Tvor si to pamatuje.", "Přihlásit", False),
    ("login", "Spouštět s Macem", "Tvor naběhne sám po zapnutí Macu.", "Zapnout", False),
    ("awake", "Mac neusne", "Dokud Tvor běží, Mac ani monitor neusnou.", "", False),
)
NAZEV = {k[0]: k[1] for k in KROKY}

AUTOMATIZACE = (                     # (aplikace, neškodný příkaz, který vyvolá dotaz macOS „Povolit“)
    ("System Events", 'tell application "System Events" to count processes'),
    ("Safari", 'tell application "Safari" to count windows'),
    ("Google Chrome", 'tell application "Google Chrome" to count windows'),
)
CHROME_APP = "/Applications/Google Chrome.app"


# --------------------------------------------------------------------------------------------- uložený stav
def _data_dir():
    d = os.getenv("TVOR_DATA") or os.path.join(HERE, "doupe")
    return d


def _cesta():
    return os.path.join(_data_dir(), "pruvodce.json")


def nacti():
    try:
        with open(_cesta(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _uloz(**kw):
    d = nacti()
    d.update(kw)
    os.makedirs(_data_dir(), exist_ok=True)
    tmp = _cesta() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _cesta())
    return d


def hotovo():
    """Průvodce už proběhl (v téhle verzi)."""
    d = nacti()
    try:
        return bool(d.get("hotovo")) and int(d.get("verze", 0)) >= VERZE
    except (TypeError, ValueError):
        return False


def oznac_hotovo():
    return _uloz(hotovo=True, verze=VERZE, kdy=int(time.time()))


def zapomen():
    """Příkaz „průvodce“: ukázat znovu."""
    return _uloz(hotovo=False)


def preskoc(krok, on=True):
    d = nacti()
    s = set(d.get("preskocene") or [])
    (s.add if on else s.discard)(krok)
    return _uloz(preskocene=sorted(s))


# --------------------------------------------------------------------------------------------- detekce
def _osa(script, timeout=60, run=subprocess.run):
    """→ (ok, chyba).  osascript čeká, než majitel na dotaz macOS odpoví."""
    try:
        r = run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    except Exception as e:                      # timeout = majitel ještě nekliknul
        return None, str(e)
    return r.returncode == 0, (r.stderr or "").strip()


def automatizace_verdikt(ok, chyba):
    """Čistá funkce: výsledek osascriptu → True / False (zamítnuto) / None (nevím, např. aplikace chybí)."""
    if ok:
        return True
    c = str(chyba or "")
    if "-1743" in c or "Not authorized" in c or "není oprávněn" in c or "nemá oprávnění" in c:
        return False
    return None


def ma_chrome(exists=os.path.exists):
    return bool(IS_MAC and exists(CHROME_APP))


def automatizace(vyzvat=False, run=subprocess.run, je_chrome=None):
    """Dovolil majitel Tvorovi ovládat System Events, Safari (a Chrome, když ho má)?  vyzvat=True pošle příkaz
    i aplikacím, které zatím neodpověděly – macOS u každé jednou ukáže „Povolit“.  Bez vyzvat se ptá jen
    aplikací, které už běží (dotaz by jinak spustil Safari).  → True / False / None"""
    if not IS_MAC and run is subprocess.run:
        return None
    je_chrome = ma_chrome() if je_chrome is None else je_chrome
    vysl = []
    for app, script in AUTOMATIZACE:
        if app == "Google Chrome" and not je_chrome:
            continue
        if not vyzvat and app != "System Events":
            script = 'if application "%s" is running then\n%s\nend if' % (app, script)
        ok, chyba = _osa(script, timeout=90 if vyzvat else 8, run=run)
        vysl.append(automatizace_verdikt(ok, chyba))
    if any(v is False for v in vysl):
        return False
    if vysl and all(v is True for v in vysl):
        return True
    return None


def plny_disk(home=None, opener=open):
    """Plný přístup k disku: TCC.db (a Safari) se bez něj otevřít nedá.  → True / False / None"""
    if not IS_MAC and opener is open:
        return None
    home = home or os.path.expanduser("~")
    for p in (os.path.join(home, "Library", "Application Support", "com.apple.TCC", "TCC.db"),
              os.path.join(home, "Library", "Safari", "Bookmarks.plist")):
        try:
            with opener(p, "rb") as f:
                f.read(1)
            return True
        except PermissionError:
            return False
        except OSError:
            continue
    return None


# --------------------------------------------------------------------------------------------- spuštění s Macem
def agent_plist_cesta(home=None):
    return os.path.join(home or os.path.expanduser("~"), "Library", "LaunchAgents", BUNDLE_ID + ".plist")


def cesta_aplikace():
    """Tvor.app, ze které Tvor běží (nebo ta v ~/Applications / /Applications)."""
    exe = os.path.realpath(sys.executable)
    i = exe.find(".app/")
    if i > 0:
        return exe[:i + 4]
    for p in ("/Applications/Tvor.app", os.path.expanduser("~/Applications/Tvor.app")):
        if os.path.isdir(p):
            return p
    return ""


def agent_plist(app):
    """Obsah LaunchAgentu: po přihlášení otevře Tvor.app (přes `open`, ať oprávnění patří aplikaci)."""
    return {"Label": BUNDLE_ID, "ProgramArguments": ["/usr/bin/open", "-g", "-a", app],
            "RunAtLoad": True, "ProcessType": "Interactive"}


def po_prihlaseni(home=None):
    return os.path.exists(agent_plist_cesta(home))


def zapni_po_prihlaseni(on=True, home=None, app=None):
    """Zapne / vypne spuštění Tvora po přihlášení.  → True = teď zapnuto"""
    p = agent_plist_cesta(home)
    if not on:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
        return False
    app = app or cesta_aplikace()
    if not app:
        raise RuntimeError("Nenašel jsem Tvor.app – nainstaluj ho do složky Aplikace.")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "wb") as f:
        plistlib.dump(agent_plist(app), f)
    os.replace(p + ".tmp", p)
    return True


# --------------------------------------------------------------------------------------------- přehled
def ucty_prehled():
    """Trezor Účty (trezor.py – Klíčenka; hesla Tvor nikdy nevidí).  → [{sit, ulozeno}] nebo None, když trezor není."""
    for modul, fn in (("trezor", "stav"), ("ucty", "prehled")):
        try:
            m = __import__(modul)
        except ImportError:
            continue
        try:
            f = getattr(m, fn, None)
            return list(f()) if f else None
        except Exception:
            return None
    return None


def stav(det=None):
    """Přehled kroků.  det = slovník detekcí (volá agent; testy podstrčí vlastní):
        accessibility, screen, automation, disk, chrome, ucty, login, awake → True/False/None
    Kroky, které se netýkají (None u volitelného kroku bez Chromu apod.), zůstávají – UI je ukáže šedě."""
    det = det or {}
    pres = set(nacti().get("preskocene") or [])
    out = []
    for kid, nazev, popis, akce, nutny in KROKY:
        h = det.get(kid)
        if kid == "chrome" and det.get("ma_chrome") is False:
            continue
        out.append({"id": kid, "nazev": nazev, "popis": popis, "akce": akce, "nutny": nutny,
                    "hotovo": h, "preskoceno": kid in pres and h is not True})
    return out


def zbyva(kroky):
    """Nutné kroky, které nejsou hotové (průvodce nejde zavřít jako „hotovo“, dokud nějaký zbývá)."""
    return [k["id"] for k in kroky if k["nutny"] and k["hotovo"] is False]


def pocet_hotovych(kroky):
    return sum(1 for k in kroky if k["hotovo"] is True or k["preskoceno"]), len(kroky)


def otevri(krok, run=subprocess.run):
    """Otevře panel Nastavení pro krok.  → True/False"""
    url = PANELY.get(krok)
    if not url or not (IS_MAC or run is not subprocess.run):
        return False
    try:
        return run(["/usr/bin/open", url], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def ukaz_ve_finderu(run=subprocess.run):
    """Plný přístup k disku nemá systémový dotaz: Tvor.app ukáže ve Finderu, majitel ho přetáhne do seznamu."""
    app = cesta_aplikace()
    if not app:
        return False
    try:
        return run(["/usr/bin/open", "-R", app], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False
