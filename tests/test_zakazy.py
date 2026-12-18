# Výchozí zákaz aplikací (zadání odd. 10 a 11): nová instalace má v zákazu Klíčenku, Terminál, Nastavení systému
# a Hesla; uložený seznam majitele (i prázdný) se nepřepisuje; potvrzení Ano zákaz neruší.
# Spuštění: python3 tests/test_zakazy.py agent
import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
import permissions as P
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

CTYRI = ("Klíčenka", "Terminál", "Nastavení systému", "Hesla")
JINA_JMENA = ("Keychain Access", "Terminal", "System Settings", "System Preferences", "Předvolby systému",
              "Passwords", "com.apple.Terminal", "com.apple.keychainaccess", "com.apple.systempreferences",
              "com.apple.Passwords")

def soubor(obsah=None):
    d = tempfile.mkdtemp(); path = os.path.join(d, "settings.json")
    if obsah is not None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obsah, f, ensure_ascii=False)
    return path

def nacti(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

# --- nová instalace: settings.json neexistuje
path = soubor()
p = P.Policy.load(path)
ok(os.path.exists(path), "nová instalace: settings.json vznikl")
ok(all(p.is_blocked(a) for a in CTYRI), "nová instalace: Klíčenka, Terminál, Nastavení systému a Hesla v zákazu")
ok(all(p.is_blocked(a) for a in JINA_JMENA), "zákaz chytá i anglická jména a bundle id (System Preferences…)")
ok(not p.is_blocked("Safari") and not p.is_blocked("iTerm") and not p.is_blocked("Notes"),
   "jiné aplikace (Safari, iTerm, Poznámky) zakázané nejsou")
ok(all(p.data[k] is True for k in ("web", "open_apps", "files", "see_screen", "computer_control", "typing")),
   "nová instalace: ostatní přepínače zapnuté")
ulozeno = nacti(path)["blocked_apps"]
ok(all(P.Policy({"blocked_apps": ulozeno}).is_blocked(a) for a in CTYRI), "zákaz je uložený i v souboru")
ok(all(P.Policy.load(path).is_blocked(a) for a in CTYRI), "po dalším spuštění zákaz pořád platí")

# --- existující soubor bez klíče blocked_apps (= ještě nikdy neuložený seznam) → výchozí zákaz
path = soubor({"version": P.SETTINGS_VERSION, "web": True, "computer_control": True, "typing": True, "confirm": "never"})
p = P.Policy.load(path)
ok(all(p.is_blocked(a) for a in CTYRI), "soubor bez klíče blocked_apps: platí výchozí 4 zákazy")

# --- existující prázdný seznam: majitel si ho vědomě vyprázdnil → zůstane prázdný
for ver in (1, 2, P.SETTINGS_VERSION):
    path = soubor({"version": ver, "web": True, "computer_control": True, "see_screen": True, "typing": True,
                   "confirm": "never", "blocked_apps": []})
    p = P.Policy.load(path)
    ok(p.data["blocked_apps"] == [] and not any(p.is_blocked(a) for a in CTYRI),
       f"uložený prázdný seznam (verze {ver}) zůstal prázdný")
    ok(nacti(path)["blocked_apps"] == [], f"…a v souboru (verze {ver}) se nepřepsal")
    ok(p.check({"kind": "open_app", "app": "Terminal"})[0] != P.DENY, f"…Terminál pak zákazem neblokuje (verze {ver})")

# --- existující vlastní seznam zůstane přesně, jak ho majitel uložil
vlastni = ["Hesla", "Spotify"]
path = soubor({"version": P.SETTINGS_VERSION, "blocked_apps": vlastni, "confirm": "sensitive"})
p = P.Policy.load(path)
ok(p.data["blocked_apps"] == vlastni, "vlastní seznam zůstal beze změny (nic se nepřidalo)")
ok(not p.is_blocked("Terminal") and p.is_blocked("Spotify") and p.is_blocked("Passwords"),
   "vlastní seznam platí: Spotify a Hesla zakázané, Terminál ne")
p = P.Policy.load(soubor({"version": 1, "blocked_apps": vlastni}))
ok(p.data["blocked_apps"] == vlastni, "přechod ze staré verze 1 vlastní seznam nezmění")

# --- pořadí: zákaz > pověření > povinné Ano > ptát se před každou akcí > autonomie
p = P.Policy.load(soubor())                    # nová instalace (FACTORY + výchozí zákaz)
akce = [
    {"kind": "open_app", "app": "Terminal"},
    {"kind": "open_app", "app": "Klíčenka"},
    {"kind": "open_app", "app": "System Settings"},
    {"kind": "open_app", "app": "Passwords"},
    {"kind": "left_click", "app": "Terminál", "target": {"role": "AXButton", "title": "OK"}},
    {"kind": "type", "app": "Terminal", "text": "ls"},
    {"kind": "type", "app": "Terminal", "text": "sudo rm -rf /tmp/x"},     # pevné pravidlo „zeptej se“ (Ano)
    {"kind": "left_click", "app": "Keychain Access", "target": {"role": "AXButton", "title": "Zobrazit heslo"}},
    {"kind": "left_click", "app": "Nastavení systému",
     "target": {"role": "AXButton", "title": "Soukromí a zabezpečení"}},
    {"kind": "left_click", "app": "Hesla", "target": {"role": "AXButton", "title": "Odeslat"}},
    {"kind": "drag", "app": "Finder", "app_end": "Terminal"},
]
for a in akce:
    d, why = p.check(a)
    ok(d == P.DENY, f"zakázaná aplikace → zamítnuto, ne „zeptej se“ (Ano ho neodemkne): {a['kind']} {a['app']} – {why}")
for mode in ("always", "sensitive", "never"):
    q = P.Policy(dict(P.FACTORY, blocked_apps=list(P.DEFAULT_BLOCKED), confirm=mode))
    q.publish_task = True                      # i s platným pověřením (úkol o příspěvek, publish_own)
    ok(q.check({"kind": "open_app", "app": "Terminal"})[0] == P.DENY
       and q.check({"kind": "left_click", "app": "Passwords",
                    "target": {"role": "AXButton", "title": "Zveřejnit"}})[0] == P.DENY,
       f"zákaz vyhrává nad pověřením i nad režimem ptaní „{mode}“")
# nezakázaná aplikace: povinné Ano (pevné pravidlo) zůstává, ptaní před každou akcí, jinak autonomie
q = P.Policy(dict(P.FACTORY, blocked_apps=[]))
ok(q.check({"kind": "type", "app": "Terminal", "text": "sudo rm -rf /tmp/x"})[0]
   == (P.CONFIRM if P.PLNE_SCHOPNOSTI else P.DENY),
   "Terminál povolený majitelem: rizikový příkaz pořád jen s Ano (v přísném režimu vůbec)")
ok(q.check({"kind": "type", "app": "Terminal", "text": "ls"})[0] == P.ALLOW, "Terminál povolený: běžný příkaz bez ptaní")
q.data["confirm"] = "always"
ok(q.check({"kind": "type", "app": "Notes", "text": "ahoj"})[0] == P.CONFIRM, "ptát se před každou akcí → zeptat se")
ok(p.check({"kind": "open_app", "app": "Notes"})[0] == P.ALLOW, "nová instalace: Poznámky bez ptaní (autonomie)")
ok(p.check({"kind": "web"})[0] == P.ALLOW, "nová instalace: web bez ptaní")
ok(p.check({"kind": "left_click", "app": "Safari", "target": {"role": "AXButton", "title": "Koupit"}})[0] == P.CONFIRM,
   "nová instalace: nákup pořád jen s Ano")

# --- panel/popis ukazuje zákaz
desc = p.describe_cs()
ok("Terminál" in desc and "Klíčenka" in desc, "popis nastavení vyjmenuje zakázané aplikace")

print(f"{'VŠE OK' if not fails else 'CHYBY'} ({fails} chyb)")
sys.exit(1 if fails else 0)
