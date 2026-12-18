#!/usr/bin/env python3
"""
permissions.py – co tvor smí a nesmí („co může a nemůže“).

Pravidla majitele jsou v settings.json vedle agent.py (vytvoří se s bezpečnými výchozími
hodnotami, když chybí). Nad nimi stojí PEVNÁ PRAVIDLA, která žádné nastavení nepřebije:
  * nikdy nepsat do polí pro hesla / zabezpečených polí,
  * nikdy nezadávat údaje platebních karet ani přihlašovací údaje do bankovnictví,
  * nikdy nemazat soubory a nevysypávat koš,
  * nikdy neodeslat zprávu / e-mail ani nic nekoupit bez výslovného potvrzení majitele,
  * nikdy neměnit bezpečnostní nastavení systému,
  * nikdy nesahat do správců hesel a na vlastní panel/dialogy (tvor si nesmí sám nic povolit).

API:
    pol = Policy.load()                 # nebo Policy.load(cesta)
    decision, reason = pol.check({"kind": "click", "app": {"name": "Safari"},
                                  "target": {"role": "AXButton", "title": "Odeslat"}})
    # decision ∈ {"allow", "confirm", "deny"}, reason = česky
    pol.update({"computer_control": True}); pol.save()

Popis akce (dict) pro check():
    kind         screenshot | zoom | cursor_position | wait | move | click | double_click | right_click |
                 middle_click | triple_click | drag | scroll | mouse_down | mouse_up | type | key |
                 hold_key | open_app | web   (přijímá i jména členů computer-use: left_click, left_click_drag,
                 mouse_move, left_mouse_down, left_mouse_up)
    app          cílová aplikace: str nebo {"name", "bundle_id", "pid"} (u myši aplikace pod kurzorem,
                 u klávesnice aplikace v popředí, u open_app otevíraná aplikace)
    app_end      u drag: aplikace v cílovém bodě
    frontmost    aplikace v popředí (str/dict) – u snímků obrazovky
    text         psaný text (type) nebo klávesová kombinace (key/hold_key), např. "super+q"
    target       prvek pod kurzorem (dict: role, subrole, title, description, value, help, placeholder, …)
    target_end   u drag: prvek v cílovém bodě
    focused      prvek s fokusem klávesnice (dict jako target)
    window_title titulek okna v popředí
    own          True = cíl je vlastní okno tvora (panel, dialog) → vždy zakázáno
Jen standardní knihovna – importuje se i na Linuxu (testy).
"""
import json
import os
import re
import tempfile
import threading
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(HERE, "settings.json")

ALLOW, CONFIRM, DENY = "allow", "confirm", "deny"
CONFIRM_MODES = ("always", "sensitive", "never")

# Plné schopnosti (výchozí): tvor umí na Macu všechno, co člověk – Terminál, Nastavení systému, hesla, platby,
# mazání. Citlivé věci jen napřed ukáže a nechá majitele kývnout (okno „Ano/Ne“), aby ho nezneužila cizí stránka.
# TVOR_PLNE_SCHOPNOSTI=0 vrátí přísný režim (tyhle věci pak tvor vůbec nedělá).
PLNE_SCHOPNOSTI = os.getenv("TVOR_PLNE_SCHOPNOSTI", "1").strip().lower() not in ("0", "ne", "no", "false", "off")
# Výchozí zákaz (zadání, odd. 11): Klíčenka, Terminál, Nastavení systému a Hesla – v obou režimech. Platí pro NOVOU
# instalaci (settings.json chybí, nebo v něm chybí klíč blocked_apps). Uložený seznam majitele (i prázdný) se nikdy
# nepřepisuje. Zakázanou aplikaci odemkne jen majitel tím, že ji sám ze seznamu smaže – potvrzení Ano zákaz neruší
# (_owner_rules běží před pevným „zeptej se“). Další jména týchž aplikací (System Preferences, bundle id…) chytá
# BUNDLE_ALIASES přes app_keys().
DEFAULT_BLOCKED = ["Klíčenka", "Keychain Access", "Terminál", "Terminal",
                   "Nastavení systému", "System Settings", "Hesla", "Passwords"]
DEFAULTS = {
    "web": True,                 # hledat a číst na internetu (Playwright)
    "open_apps": True,           # spouštět aplikace
    "files": True,               # hledat soubory podle NÁZVU a ukazovat je ve Finderu (obsah nečte, nic nemění)
    "see_screen": False,         # posílat snímky obrazovky Claudovi (computer_control to zahrnuje)
    "computer_control": False,   # myš a klávesnice na skutečné ploše
    "typing": False,             # psaní textu do aplikací
    "confirm": "sensitive",      # always | sensitive | never
    "allowed_apps": [],          # [] = všechny (kromě blokovaných), jinak jen tyto
    "blocked_apps": list(DEFAULT_BLOCKED),
    "publish_own": False,        # zveřejnit příspěvek na majitelově účtu bez ptaní (jen když o příspěvek žádá jeho úkol)
    "default_targets": [],       # kam dávat příspěvky, když úkol neřekne kam (např. „Facebook – můj profil“)
    "omezit_pohyb": False,       # omezit pohyb tvora (zadání, odd. 9): žádné toulání, hry ani ozdobné akce
}
# Tovární nastavení (nový settings.json a přechod ze starší verze): VŠECHNO zapnuté, majitel si vypíná,
# co nechce. DEFAULTS výš jsou jen nouzové hodnoty pro poškozený soubor / chybějící klíč (opatrné).
FACTORY = {"web": True, "open_apps": True, "files": True, "see_screen": True, "computer_control": True,
           "typing": True, "confirm": "never", "publish_own": True, "omezit_pohyb": False}
# Pozor: FACTORY záměrně NEobsahuje blocked_apps – přechod ze starší verze (raw.update(FACTORY)) tak seznam
# majitele nechá být; nový soubor dostane DEFAULT_BLOCKED přes DEFAULTS v sanitize().
SETTINGS_VERSION = 3
# Jednoduché přepínače v panelu → která pole nastavují
SIMPLE = {
    "apps_files": ("open_apps", "files"),
    "control": ("see_screen", "computer_control", "typing"),
}
SIMPLE_LABELS_CS = {
    "web": "Internet – hledá a čte na webu",
    "apps_files": "Aplikace a soubory – otevírá aplikace, hledá soubory",
    "control": "Ovládání Macu – vidí obrazovku, kliká a píše jako člověk",
    "ask": "Ptát se mě před každou akcí",
    "publish_own": "Příspěvky na mých účtech zveřejňuj bez ptaní (když o ně požádám)",
    "omezit_pohyb": "Omezit pohyb – Tvor se netoulá a nehraje si, pracuje klidně",
    "default_targets": "Kam dávat příspěvky, když neřeknu kam (např. Facebook – můj profil)",
    "blocked_apps": "Sem nikdy nesahej (aplikace oddělené čárkou)",
}
HARD_SHORT_CS = (("Umí skoro všechno jako ty. Klíčenka, Terminál, Nastavení systému a Hesla jsou ze začátku zakázané – "
                  "povolíš je jen ty (smaž je ze seznamu zakázaných), pouhé Ano zákaz neruší. U hesel, plateb, "
                  "trvalého mazání a zabezpečení macOS se tě napřed krátce zeptá. Stop nebo Esc ho hned zastaví.") if PLNE_SCHOPNOSTI else
                 ("Vždy platí: nezadává hesla ani platební údaje, nemaže soubory, nemění zabezpečení macOS; "
                  "odeslat zprávu nebo něco koupit smí jen s tvým výslovným Ano. Stop nebo Esc ho hned zastaví."))
BOOL_FIELDS = ("web", "open_apps", "files", "see_screen", "computer_control", "typing", "publish_own",
               "omezit_pohyb")
LIST_FIELDS = ("allowed_apps", "blocked_apps", "default_targets")

LABELS_CS = {
    "web": "Smí hledat a číst na internetu",
    "open_apps": "Smí otevírat aplikace",
    "files": "Smí hledat soubory podle názvu a ukazovat je ve Finderu",
    "see_screen": "Smí se dívat na obrazovku (snímky jdou do Claude API)",
    "computer_control": "Smí ovládat myš a klávesnici na ploše (zahrnuje i pohled na obrazovku)",
    "typing": "Smí psát text do aplikací",
    "confirm": "Ptát se mě před akcí",
    "allowed_apps": "Jen v těchto aplikacích (prázdné = ve všech kromě zakázaných)",
    "blocked_apps": "Nikdy v těchto aplikacích",
    "publish_own": "Zveřejnit příspěvek na mých účtech bez ptaní, když o příspěvek žádá můj úkol",
    "default_targets": "Kam dávat příspěvky, když úkol neřekne kam",
    "omezit_pohyb": "Omezit pohyb tvora (žádné toulání, hry ani ozdobné akce; práce zůstane vidět)",
}
CONFIRM_LABELS_CS = {
    "always": "Vždy (před každou akcí)",
    "sensitive": "Jen u citlivých akcí (psaní, odesílání, nákupy, mazání, zavírání aplikací)",
    "never": "Nikdy (pevná pravidla se ptají i tak)",
}
HARD_RULES_CS = [
    "Hesla, platby, bankovnictví, trvalé mazání, rizikové příkazy v Terminálu, správci hesel a zabezpečení macOS: "
    "tvor to umí, ale napřed se tě zeptá (Ano/Ne).",
    "Na svůj vlastní panel a soubor settings.json nesahá – sám si nic nepovolí.",
    "Aplikaci ze seznamu zakázaných nepoužije, dokud ji ze seznamu sám nesmažeš – potvrzení Ano zákaz neruší.",
] if PLNE_SCHOPNOSTI else [
    "Nikdy nepíše do polí pro hesla ani do jiných zabezpečených polí.",
    "Nikdy nezadává údaje platebních karet ani přihlašovací údaje do bankovnictví.",
    "Nikdy nemaže soubory a nevysypává koš.",
    "Nikdy neodešle zprávu či e-mail ani nic nekoupí bez tvého výslovného potvrzení.",
    "Nikdy nemění bezpečnostní nastavení systému.",
    "Nikdy nesahá do správců hesel (Klíčenka, Hesla, 1Password…), na systémové dialogy hesel a oprávnění "
    "ani na svůj vlastní panel, dialogy a soubor settings.json.",
]

VLASTNI = "\u2063"       # neviditelná značka: pravidla o vlastním panelu/nastavení platí i v plném režimu
_ZNOVU_VRATNE = ("Mazání souborů (přesun do koše)", "Přetažení do koše", "Mazání souborů tvor nesmí")


def _zmekci(duvod):
    """Plné schopnosti: pevný zákaz → jen se zeptat majitele (přesun do koše jde vrátit → rovnou)."""
    if duvod.startswith(_ZNOVU_VRATNE):
        return None
    f = fold(duvod)
    for klic, co in (("spravce hesel", "práce ve správci hesel"), ("dialogy hesel", "systémový dialog hesla/oprávnění"),
                     ("bezpecnostni", "změna zabezpečení macOS"), ("pole pro heslo", "psaní do pole pro heslo"),
                     ("karet", "zadání čísla karty/účtu"), ("platebnich", "vyplnění platebních údajů"),
                     ("bankovnictvi", "vyplňování v internetovém bankovnictví"), ("prikazy", "rizikový příkaz v Terminálu"),
                     ("kose", "vysypání koše / trvalé mazání"), ("kos", "vysypání koše / trvalé mazání")):
        if klic in f:
            return CONFIRM, "Citlivá věc (%s) – udělám ji, jen když řekneš Ano." % co
    return CONFIRM, "Citlivá věc – udělám ji, jen když řekneš Ano."


# ---------------------------------------------------------------- druhy akcí
KIND_ALIASES = {
    "left_click": "click", "left_click_drag": "drag", "mouse_move": "move",
    "left_mouse_down": "mouse_down", "left_mouse_up": "mouse_up", "open_url": "web", "web_search": "web", "read_pages": "web",
}
OBSERVE = frozenset({"screenshot", "zoom", "cursor_position", "wait"})
CLICKS = frozenset({"click", "double_click", "right_click", "middle_click", "triple_click", "mouse_down", "mouse_up"})
POINTER = CLICKS | {"drag", "move", "scroll"}
KEYBOARD = frozenset({"type", "key", "hold_key"})
ALL_KINDS = OBSERVE | POINTER | KEYBOARD | {"open_app", "web"}
CHANGING = (POINTER - {"move"}) | KEYBOARD | {"open_app"}     # „ptát se vždy“ se týká těchto


def fold(s):
    """Malá písmena bez diakritiky: „Nastavení systému“ → „nastaveni systemu“."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold().strip()


def _rx(pattern):
    return re.compile(pattern, re.I)


# ------------------------------------------------------- pevné seznamy / vzory
# správci hesel – tam tvor nesmí nikdy (ani snímek obrazovky, dokud jsou v popředí)
CREDENTIAL_APPS = {fold(x) for x in (
    "Klíčenka", "Keychain Access", "Hesla", "Passwords", "1Password", "1Password 7", "1Password 8", "Bitwarden",
    "LastPass", "Dashlane", "KeePassXC", "KeePassX", "MacPass", "Enpass", "Proton Pass", "NordPass", "RoboForm",
    "Strongbox", "Secrets",
    "com.apple.keychainaccess", "com.apple.Passwords", "com.1password.1password", "com.agilebits.onepassword7",
    "com.bitwarden.desktop", "com.lastpass.lastpassmacdesktop", "org.keepassxc.keepassxc", "com.dashlane.dashlanephonefinal",
)}
SETTINGS_APPS = {fold(x) for x in (
    "Nastavení systému", "System Settings", "Předvolby systému", "System Preferences", "com.apple.systempreferences",
    "com.apple.Settings",
)}
# systémové dialogy hesel / oprávnění / Gatekeeperu („Povolit“, „Otevřít“, heslo správce, Touch ID) –
# odklikne je jen majitel, jinak by si tvor mohl sám něco povolit
SYSTEM_PROMPT_APPS = {fold(x) for x in (
    "SecurityAgent", "com.apple.SecurityAgent", "UserNotificationCenter", "com.apple.UserNotificationCenter",
    "CoreServicesUIAgent", "com.apple.coreservices.uiagent", "universalAccessAuthWarn",
    "com.apple.accessibility.universalAccessAuthWarn", "coreautha", "com.apple.coreautha",
    "com.apple.LocalAuthentication.UIAgent", "LocalAuthenticationRemoteService", "loginwindow",
    "com.apple.loginwindow", "TCC", "tccd", "com.apple.tccd",
)}
OWN_SETTINGS_RX = _rx(r"\bsettings\.json\b")
FINDER_APPS = {fold(x) for x in ("Finder", "com.apple.finder", "Dock", "com.apple.dock")}
TERMINAL_APPS = {fold(x) for x in (
    "Terminál", "Terminal", "iTerm", "iTerm2", "Warp", "Alacritty", "kitty", "Hyper", "WezTerm", "Ghostty", "Tabby",
    "com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable", "org.alacritty", "net.kovidgoyal.kitty",
    "com.mitchellh.ghostty", "com.github.wez.wezterm",
    # aplikace, které umí spouštět příkazy shellu (do shell script / „Spustit skript shellu“)
    "Editor skriptů", "Script Editor", "com.apple.ScriptEditor2", "Automator", "com.apple.Automator",
)}
MESSAGING_APPS = {fold(x) for x in (
    "Zprávy", "Messages", "Mail", "WhatsApp", "Telegram", "Signal", "Slack", "Discord", "Messenger",
    "Microsoft Teams", "Teams", "Microsoft Outlook", "Outlook", "Viber", "Skype", "Spark", "Thunderbird", "WeChat",
    "LINE", "Element", "FaceTime",
    "com.apple.MobileSMS", "com.apple.mail", "net.whatsapp.WhatsApp", "ru.keepcoder.Telegram",
    "org.whispersystems.signal-desktop", "com.tinyspeck.slackmacgap", "com.hnc.Discord", "com.microsoft.teams2",
    "com.microsoft.teams", "com.microsoft.Outlook", "com.facebook.archon", "com.readdle.smartemail-Mac",
)}
# lokalizovaná jména ↔ bundle id (aby seznam „Terminal“ chytil i „Terminál“ a naopak)
BUNDLE_ALIASES = {
    "com.apple.systempreferences": ("Nastavení systému", "System Settings", "Předvolby systému", "System Preferences"),
    "com.apple.terminal": ("Terminál", "Terminal"),
    "com.apple.keychainaccess": ("Klíčenka", "Keychain Access"),
    "com.apple.passwords": ("Hesla", "Passwords"),
    "com.apple.mobilesms": ("Zprávy", "Messages"),
    "com.apple.finder": ("Finder",),
}

PUBLISH_RX = _rx(r"\b(publikovat|publikuj|zverejnit|zverejni|uverejnit|post|post now|tweet|tweetnout|sdilet|share|"
                 r"pridat prispevek|vlozit prispevek)\b")
SEND_RX = _rx(r"\b(odeslat|odesli|odeslete|odeslani|poslat|posli|poslete|send|send now|submit|reply all|"
              r"publikovat|zverejnit|post|tweet|sdilet|share)\b")
# sociální sítě v prohlížeči: lajk / sledování / přidání do skupiny / sdílení jen na výslovné přání majitele,
# komentář (tlačítko Odeslat/Komentovat) bez ptaní jen u úkolu, který o příspěvky/komentáře žádá, a mimo zprávy (Messenger)
BROWSER_APPS = {fold(x) for x in (
    "Safari", "com.apple.Safari", "Google Chrome", "com.google.Chrome", "Firefox", "org.mozilla.firefox",
    "Microsoft Edge", "com.microsoft.edgemac", "Arc", "company.thebrowser.Browser", "Brave Browser",
    "com.brave.Browser", "Opera", "com.operasoftware.Opera", "Chromium", "org.chromium.Chromium",
)}
SOCIAL_TITLE_RX = _rx(r"(facebook|instagram|linkedin|tiktok|youtube|threads|\bx\.com\b|twitter)")
DM_TITLE_RX = _rx(r"(messenger|zpravy|messages|inbox|chat|direct)")
ENGAGE_RX = _rx(r"^(to se mi libi|libi se mi|like|liked|sledovat|follow|follow back|odebirat|pridat se ke skupine|"
                r"pridat se|join|join group|pridat do pratel|add friend|potvrdit zadost|reagovat|react)$")
FOLLOW_RX = _rx(r"^(sledovat|follow|odebirat)$")
LIKE_RX = _rx(r"^(to se mi libi|libi se mi|like|liked)$")
# tlačítko, které na Facebooku zveřejní nový příspěvek (komentář se tam posílá Enterem nebo tlačítkem Komentovat)
POST_BTN_RX = _rx(r"^(zverejnit|zverejnit ted|publikovat|publikovat ted|post|publish|pridat prispevek)$")
SHARE_RX = _rx(r"^(sdilet|sdilet ted|share|share now|sdilet do kanalu|sdilet jako prispevek|repost)$")
ENGAGE_ASK_RX = _rx(r"(^|[^a-z])(lajkni|lajkuj|olajkuj|dej like|dej lajk|sleduj|zacni sledovat|follow|pridej se|pridat se|"
                    r"pridej do pratel|odebirej)")
SHARE_ASK_RX = _rx(r"(^|[^a-z])(sdilej|nasdilej|sdilet|share|repostni)")
BUY_RX = _rx(r"\b(koupit|kup|kupte|zakoupit|nakoupit|objednat|objednej|objednejte|zaplatit|zaplat|zaplatte|pay|"
             r"pay now|buy|buy now|purchase|checkout|check out|place order|complete order|dokoncit objednavku|"
             r"dokoncit nakup|predplatit|subscribe|donate|darovat|prevest penize|platebni prikaz|zadat prikaz|"
             r"potvrdit platbu|confirm payment|odeslat platbu|objednat s povinnosti platby)\b")
DELETE_RX = _rx(r"\b(smazat|smaz|smazte|vymazat|vymaz|odstranit|odstran|odstrante|delete|trash|kos|"
                r"presunout do kose|move to trash|move to bin|erase)\b")
EMPTY_TRASH_RX = _rx(r"(vysypat kos|vyprazdnit kos|empty trash|empty bin|smazat okamzite|okamzite smazat|"
                     r"delete immediately|vymazat trvale|trvale vymazat|trvale smazat|trvale odstranit|"
                     r"delete permanently|permanently delete|vymazat disk|erase disk|smazat vse|delete all)")
TRASH_TARGET_RX = _rx(r"\b(kos|trash|bin)\b")
SECURITY_RX = _rx(r"(soukromi a zabezpeceni|privacy (&|and) security|zabezpeceni|security|firewall|filevault|"
                  r"gatekeeper|uzivatele a skupiny|users (&|and) groups|touch id|heslo|password|"
                  r"zamykaci obrazovka|lock screen|profily|profiles|sdileni|sharing|vzdalene prihlaseni|remote login|"
                  r"zpristupneni|accessibility|zaznam obrazovky|screen recording|plny pristup k disku|"
                  r"full disk access|sledovani vstupu|input monitoring|automatizace|automation|polohove sluzby|"
                  r"location services|rozsireni|extensions|login items|polozky po prihlaseni)")
PASSWORD_FIELD_RX = _rx(r"\b(heslo|hesla|hesel|heslem|password|passwords|passcode|passwort|pin|pin kod|cvv|cvc|"
                        r"cvv2|cvc2|bezpecnostni kod|security code|otp|jednorazovy kod|jednorazove heslo|one[- ]time|"
                        r"overovaci kod|verification code|2fa|dvoufazove|autentizacni kod|authentication code|"
                        r"sms kod)\b")
PAYMENT_FIELD_RX = _rx(r"(cislo karty|cislo platebni karty|card number|cardnumber|cc-number|cc-csc|cc-exp|"
                       r"credit card|debit card|platebni karta|platnost karty|expiration|expiry|exp date|"
                       r"datum expirace|platnost do|mm ?/ ?yy|mm ?/ ?rr|\biban\b|\bswift\b|\bbic\b|cislo uctu|"
                       r"account number|routing number|sort code|drzitel karty|cardholder)")
BANK_RX = _rx(r"(internetove bankovnictvi|internet ?banking|online banking|e-?banking|mobilni bankovnictvi|"
              r"ceska sporitelna|komercni banka|moje kb|\bcsob\b|air bank|fio banka|raiffeisen|moneta money|"
              r"unicredit|\bmbank\b|creditas|\brevolut\b|\bpaypal\b)")
DANGEROUS_CMD_RX = _rx(r"(^|[;&|`(\n]|\$\()\s*(sudo|su|rm|rmdir|unlink|shred|srm|trash|diskutil|csrutil|spctl|"
                       r"tccutil|fdesetup|security|dd|mkfs\S*|newfs\S*|systemsetup|pfctl|nvram|chflags|launchctl|"
                       r"defaults\s+delete)\b|\s-delete\b|-exec\s+rm\b|git\s+clean\b|"
                       r"(curl|wget)[^|\n]*\|\s*(ba|z|da)?sh\b|>\s*/(etc|system|library|usr)\b|do\s+shell\s+script\b")

MOD_ALIASES = {
    "cmd": "cmd", "command": "cmd", "super": "cmd", "meta": "cmd", "win": "cmd", "windows": "cmd", "⌘": "cmd",
    "super_l": "cmd", "super_r": "cmd", "meta_l": "cmd", "meta_r": "cmd", "cmd_l": "cmd", "cmd_r": "cmd",
    "ctrl": "ctrl", "control": "ctrl", "ctl": "ctrl", "control_l": "ctrl", "control_r": "ctrl", "⌃": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt", "alt_l": "alt", "alt_r": "alt", "⌥": "alt",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift", "⇧": "shift", "fn": "fn",
}
KEY_ALIASES = {
    "enter": "return", "kp_enter": "return", "ret": "return", "↩": "return", "esc": "escape",
    "back_space": "backspace", "bksp": "backspace", "⌫": "backspace", "del": "delete", "forwarddelete": "delete",
    "forward_delete": "delete", "⌦": "delete", "pageup": "page_up", "prior": "page_up", "pagedown": "page_down",
    "next": "page_down", "spacebar": "space", " ": "space",
}
DELETE_KEYS = {"delete", "backspace"}


def parse_keys(text):
    """„super+Shift+Delete“ → (frozenset({"cmd","shift"}), "delete"). Prázdný text → (∅, "")."""
    raw = str(text or "").strip()
    if not raw:
        return frozenset(), ""
    if raw == "+":
        return frozenset(), "+"
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if raw.endswith("+"):                     # „ctrl++“ = Ctrl a klávesa plus
        parts.append("+")
    mods, key = set(), ""
    for i, p in enumerate(parts):
        lp = p.lower()
        if i < len(parts) - 1 and lp in MOD_ALIASES:
            mods.add(MOD_ALIASES[lp])
        elif lp in MOD_ALIASES:                # samotný modifikátor jako klávesa („shift“, „ctrl+alt“)
            key = MOD_ALIASES[lp]
        else:
            key = KEY_ALIASES.get(lp, lp)
    return frozenset(mods), key


def key_types_text(text):
    """Vytvoří kombinace text? (písmeno bez Cmd/Ctrl, mezera, nebo vložení Cmd/Ctrl+V)."""
    mods, key = parse_keys(text)
    if key in ("v",) and mods & {"cmd", "ctrl"}:
        return True
    if mods & {"cmd", "ctrl"}:
        return False
    return len(key) == 1 or key == "space"


def _luhn_ok(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def looks_like_card(text):
    for m in re.finditer(r"(?:\d[ -]?){13,19}", str(text or "")):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and len(set(digits)) > 1 and _luhn_ok(digits):
            return True
    return False


def looks_like_iban(text):
    s = re.sub(r"[\s-]", "", str(text or "")).upper()
    for m in re.finditer(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        cand = m.group(0)
        for n in range(len(cand), 14, -1):            # IBAN může být následován dalším textem
            c = cand[:n]
            num = "".join(str(int(ch, 36)) for ch in (c[4:] + c[:4]))
            if int(num) % 97 == 1:
                return True
    return False


def _app_info(app):
    """str | dict | None → dict(name, bundle_id, pid) | None"""
    if not app:
        return None
    if isinstance(app, str):
        return {"name": app, "bundle_id": "", "pid": None}
    if isinstance(app, dict):
        return {"name": str(app.get("name") or ""), "bundle_id": str(app.get("bundle_id") or ""),
                "pid": app.get("pid")}
    return {"name": str(getattr(app, "name", "") or ""), "bundle_id": str(getattr(app, "bundle_id", "") or ""),
            "pid": getattr(app, "pid", None)}


def app_keys(app):
    """Všechna složená jména, pod kterými aplikaci hledat v seznamech."""
    a = _app_info(app)
    if not a:
        return set()
    keys = set()
    for v in (a["name"], re.sub(r"\.app$", "", a["name"], flags=re.I), a["bundle_id"]):
        if v:
            keys.add(fold(v))
    bid = fold(a["bundle_id"])
    for b, names in BUNDLE_ALIASES.items():
        folded = {fold(n) for n in names}
        if bid == b or keys & folded:
            keys |= folded | {b}
    keys.discard("")
    return keys


def app_label(app):
    a = _app_info(app)
    return (a["name"] or a["bundle_id"]) if a else "neznámá aplikace"


def own_label(el):
    """Jen vlastní popisek prvku (bez rodiče a hodnoty) – na co se doopravdy kliká."""
    if not el:
        return ""
    if isinstance(el, str):
        return fold(el)
    for k in ("title", "description", "label"):
        v = el.get(k) if isinstance(el, dict) else getattr(el, k, None)
        if v and str(v).strip():
            return " ".join(fold(v).split())
    return ""


def element_text(el):
    """Všechny popisky prvku (a rodiče) jako jeden složený řetězec."""
    if not el:
        return ""
    if isinstance(el, str):
        return fold(el)
    parts = []
    for k in ("title", "description", "value", "help", "placeholder", "identifier", "label", "text",
              "role_description", "parent_title", "parent_description", "dom_id", "autocomplete"):
        v = el.get(k) if isinstance(el, dict) else getattr(el, k, None)
        if v:
            parts.append(str(v)[:300])
    return fold(" | ".join(parts))


def is_secure_field(el):
    if not el:
        return False
    get = el.get if isinstance(el, dict) else (lambda k, d=None: getattr(el, k, d))
    if fold(get("subrole") or "") == "axsecuretextfield":
        return True
    if fold(get("role") or "") in ("axsecuretextfield",):
        return True
    rd = fold(get("role_description") or "")
    if "secure" in rd or "zabezpec" in rd or "heslo" in rd or "password" in rd:
        return True
    return bool(PASSWORD_FIELD_RX.search(element_text(el)))


# ====================================================================== Policy
class Policy:
    """Pravidla majitele + pevná pravidla. Vlákna: check() je bezpečné volat souběžně s reload/save."""

    def __init__(self, data=None, path=None):
        self.publish_task = False         # běžící úkol majitele žádá o příspěvek (nastavuje agent u každého úkolu)
        self.social_round = False         # běží kolo Sociálních sítí (majitel ho zapnul): komentáře bez ptaní
        self.social_follow_until = 0.0    # do kdy smí kliknout na Sledovat (kód Sociálních sítí to právě schválil)
        self.social_like_until = 0.0      # do kdy smí kliknout na To se mi líbí (kód Sociálních sítí to právě schválil)
        self.social_post_until = 0.0      # do kdy smí na Facebooku zveřejnit příspěvek (majitel ho schválil v Ke schválení)
        self.social_send_until = 0.0      # do kdy smí odeslat komentář / odpověď (majitel ji v SÍTÍCH sám odeslal klikem)
        self.task_text = ""               # zadání běžícího úkolu majitele (lajk/sledování/sdílení jen na výslovné přání)
        self.path = path                  # None = jen v paměti (testy); load() dává DEFAULT_PATH
        self._lock = threading.RLock()
        self._mtime = None
        self.load_error = None
        self.data = self.sanitize(data or {})

    # ------------------------------------------------------------ soubor
    @classmethod
    def load(cls, path=None, create=True):
        """Načte settings.json (chybí-li a create=True, vytvoří ho s výchozími hodnotami).
        Poškozený soubor se NEpřepisuje – platí výchozí (bezpečné) hodnoty a load_error popíše chybu."""
        p = cls(path=path or DEFAULT_PATH)
        p._read(create=create)
        return p

    def _read(self, create=True):
        with self._lock:
            if not os.path.exists(self.path):
                # první spuštění: tovární nastavení = všechno zapnuté (create=False jen čte → nouzové hodnoty)
                self.data = self.sanitize(dict(FACTORY) if create else {})
                self.load_error = None
                if create:
                    try:
                        self.save()
                    except OSError as e:
                        self.load_error = f"Nastavení nejde uložit ({e})."
                return
            try:
                with open(self.path, encoding="utf-8") as f:
                    raw = json.load(f)
                if not isinstance(raw, dict):
                    raise ValueError("čekal jsem objekt {…}")
                try:
                    ver = int(raw.get("version", 1))
                except (TypeError, ValueError):
                    ver = 1
                if ver < SETTINGS_VERSION and create:
                    # soubor ze starší verze (kde bylo skoro vše vypnuté): jednou přepnout na tovární
                    # nastavení „vše zapnuto“; seznamy aplikací zůstávají
                    raw = dict(raw)
                    if ver < 2:
                        raw.update(FACTORY)
                    else:                       # 2 → 3: jen nová volba (zveřejňovat bez ptaní), ostatní zůstává
                        raw.setdefault("publish_own", FACTORY["publish_own"])
                    self.data = self.sanitize(raw)
                    self.load_error = None
                    try:
                        self.save()
                    except OSError as e:
                        self.load_error = f"Nastavení nejde uložit ({e})."
                    return
                self.data = self.sanitize(raw)
                self.load_error = None
            except (OSError, ValueError) as e:
                self.data = self.sanitize({})
                self.load_error = f"settings.json je poškozený ({e}) – platí bezpečné výchozí nastavení."
            try:
                self._mtime = os.stat(self.path).st_mtime_ns
            except OSError:
                self._mtime = None

    def reload_if_changed(self):
        """Načte soubor znovu, pokud se od posledního čtení změnil (např. ho uložil panel). → bool"""
        if not self.path:
            return False
        try:
            m = os.stat(self.path).st_mtime_ns
        except OSError:
            return False
        if m != self._mtime:
            self._read(create=False)
            return True
        return False

    def save(self, path=None):
        """Atomicky zapíše nastavení (+ české popisky a pevná pravidla pro čtenáře souboru)."""
        with self._lock:
            if self.path is None:
                self.path = path or DEFAULT_PATH
            path = path or self.path
            out = {"_info": "Nastavení tvora – co smí a nesmí. Měň v panelu (Nastavení) nebo tady. "
                            "Pevná pravidla (_pevna_pravidla) vypnout nejdou."}
            out["version"] = SETTINGS_VERSION
            out.update(self.data)
            out["_popisky"] = LABELS_CS
            out["_volby_confirm"] = CONFIRM_LABELS_CS
            out["_pevna_pravidla"] = HARD_RULES_CS
            d = os.path.dirname(os.path.abspath(path))
            os.makedirs(d, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=d)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(out, f, ensure_ascii=False, indent=2)
                    f.write("\n")
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            if path == self.path:
                try:
                    self._mtime = os.stat(path).st_mtime_ns
                except OSError:
                    pass

    # ------------------------------------------------------------ hodnoty
    @staticmethod
    def sanitize(raw):
        """Libovolný dict → platné nastavení (neznámé klíče a „_…“ se zahodí, typy se opraví)."""
        out = {}
        raw = raw if isinstance(raw, dict) else {}
        for k in BOOL_FIELDS:
            v = raw.get(k, DEFAULTS[k])
            if isinstance(v, str):
                v = v.strip().lower() in ("1", "true", "ano", "yes", "on")
            elif not isinstance(v, bool):
                v = bool(v) if isinstance(v, (int, float)) else DEFAULTS[k]
            out[k] = v
        c = str(raw.get("confirm", DEFAULTS["confirm"])).strip().lower()
        out["confirm"] = c if c in CONFIRM_MODES else DEFAULTS["confirm"]
        for k in LIST_FIELDS:
            v = raw.get(k, DEFAULTS[k])
            if isinstance(v, str):
                v = [x for x in re.split(r"[,\n;]", v)]
            if not isinstance(v, (list, tuple)):
                v = list(DEFAULTS[k])
            seen, lst = set(), []
            for x in v:
                x = str(x).strip()[:100]
                if x and x.casefold() not in seen:        # „Terminál“ i „Terminal“ zůstanou (jak chce majitel)
                    seen.add(x.casefold())
                    lst.append(x)
            out[k] = lst[:200]
        return out

    def update(self, values):
        """Změní nastavení (validuje). Ignoruje pokusy o pevná pravidla. Vrací seznam ignorovaných klíčů."""
        with self._lock:
            values = values if isinstance(values, dict) else {}
            merged = dict(self.data)
            ignored = []
            for k, v in values.items():
                if k in DEFAULTS:
                    merged[k] = v
                elif k in SIMPLE:                       # jeden přepínač v panelu = několik polí
                    for f in SIMPLE[k]:
                        merged[f] = bool(v)
                elif k == "ask":                        # ptát se před každou akcí ano/ne
                    merged["confirm"] = "always" if v else "never"
                else:
                    ignored.append(k)
            self.data = self.sanitize(merged)
            return ignored

    def to_dict(self):
        with self._lock:
            return json.loads(json.dumps(self.data))

    def __getattr__(self, name):
        if name in DEFAULTS and "data" in self.__dict__:
            return self.__dict__["data"][name]
        raise AttributeError(name)

    @property
    def can_see(self):
        return bool(self.data["see_screen"] or self.data["computer_control"])

    def schema_cs(self):
        """Popis polí pro panel Nastavení (overlay): [{key, label, type, value, options?}] + pevná pravidla."""
        d = self.to_dict()
        L = SIMPLE_LABELS_CS
        fields = [
            {"key": "web", "label": L["web"], "type": "bool", "value": d["web"]},
            {"key": "apps_files", "label": L["apps_files"], "type": "bool", "value": bool(d["open_apps"] or d["files"])},
            {"key": "control", "label": L["control"], "type": "bool", "value": bool(d["computer_control"])},
            {"key": "ask", "label": L["ask"], "type": "bool", "value": d["confirm"] == "always"},
            {"key": "publish_own", "label": L["publish_own"], "type": "bool", "value": d["publish_own"]},
            {"key": "omezit_pohyb", "label": L["omezit_pohyb"], "type": "bool", "value": bool(d.get("omezit_pohyb"))},
            {"key": "default_targets", "label": L["default_targets"], "type": "list", "value": d["default_targets"]},
            {"key": "blocked_apps", "label": L["blocked_apps"], "type": "list", "value": d["blocked_apps"]},
        ]
        return {"fields": fields, "hard_rules": [HARD_SHORT_CS], "error": self.load_error}

    def describe_cs(self):
        d = self.to_dict()
        yn = lambda v: "ano" if v else "ne"  # noqa: E731
        allowed = ", ".join(d["allowed_apps"]) if d["allowed_apps"] else "všechny kromě zakázaných"
        return (f"web: {yn(d['web'])}; otevírat aplikace: {yn(d['open_apps'])}; hledat soubory: {yn(d['files'])}; "
                f"dívat se na obrazovku: {yn(self.can_see)}; ovládat myš a klávesnici: {yn(d['computer_control'])}; "
                f"psát text: {yn(d['typing'])}; ptát se: {CONFIRM_LABELS_CS[d['confirm']].split(' (')[0].lower()}; "
                f"povolené aplikace: {allowed}; zakázané aplikace: {', '.join(d['blocked_apps']) or 'žádné'}.")

    # ------------------------------------------------------------ seznamy
    def _in(self, app, lst):
        keys = app_keys(app)
        if not keys:
            return False
        for entry in lst:
            if app_keys(entry) & keys:
                return True
        return False

    def is_blocked(self, app):
        return self._in(app, self.data["blocked_apps"])

    def is_allowed_app(self, app):
        """True = aplikace smí být cílem podle whitelistu (prázdný whitelist = všechny)."""
        if not self.data["allowed_apps"]:
            return True
        return self._in(app, self.data["allowed_apps"])

    # ------------------------------------------------------------ rozhodnutí
    def check(self, action):
        """→ ("allow" | "confirm" | "deny", důvod česky)."""
        with self._lock:
            try:
                d, why = self._check(action)
                return d, why.lstrip(VLASTNI)
            except Exception as e:     # nikdy nepovolit kvůli chybě v pravidlech
                return DENY, f"Pravidla nejde vyhodnotit ({e}) – raději nic nedělám."

    def _check(self, action):
        a = dict(action) if isinstance(action, dict) else {"kind": str(action or "")}
        kind = str(a.get("kind") or a.get("action") or "").strip().lower()
        kind = KIND_ALIASES.get(kind, kind)
        if kind not in ALL_KINDS:
            return DENY, f"Neznámá akce „{kind}“."
        a["kind"] = kind
        hard = self._hard_rules(kind, a)
        if hard and hard[0] == DENY and PLNE_SCHOPNOSTI and not hard[1].startswith(VLASTNI):
            hard = _zmekci(hard[1])
        if hard and hard[0] == DENY:
            return hard
        owner = self._owner_rules(kind, a)
        if owner:
            return owner
        if hard:                                   # pevné „vždy se zeptej“
            return hard
        sens = self._sensitive(kind, a)
        mode = self.data["confirm"]
        if mode == "always" and kind in CHANGING:
            return CONFIRM, sens or "nastavení „ptát se vždy“"
        if mode == "sensitive" and sens:
            return CONFIRM, sens
        return ALLOW, "povoleno"

    # pevná pravidla – nastavení je nepřebije (v plném režimu se z nich stane „zeptej se“, viz _zmekci)
    def _hard_rules(self, kind, a):
        app = a.get("app")
        if kind in OBSERVE:
            app = a.get("frontmost") or app
        texts = element_text(a.get("target"))
        if a.get("own") and kind in KEYBOARD:
            return DENY, (VLASTNI + "Klávesnice teď míří do vlastního panelu tvora – nejdřív klikni do okna aplikace, "
                          "kam chceš psát (na vlastní panel tvor nesahá – pevné pravidlo).")
        if a.get("own") and kind not in OBSERVE and kind != "move":
            return DENY, VLASTNI + "Na vlastní panel a dialogy tvor nesahá – nemůže si sám nic povolit (pevné pravidlo)."
        for ap in (app, a.get("app_end")):
            if ap and app_keys(ap) & CREDENTIAL_APPS:
                return DENY, f"{app_label(ap)} je správce hesel – tam tvor nikdy nesahá ani se nedívá (pevné pravidlo)."
        if kind == "web" or kind in OBSERVE:
            return None
        if kind != "move":
            for ap in (app, a.get("app_end")):
                if ap and app_keys(ap) & SYSTEM_PROMPT_APPS:
                    return DENY, ("Systémové dialogy hesel a oprávnění (povolit přístup, heslo správce, otevřít "
                                  "aplikaci z internetu) potvrzuje jen majitel (pevné pravidlo).")
            if kind not in ("open_app", "scroll"):
                own_ctx =" | ".join(x for x in (fold(a.get("window_title")), texts,
                                                 element_text(a.get("focused"))) if x)
                if OWN_SETTINGS_RX.search(own_ctx):
                    return DENY, VLASTNI + "Soubor s nastavením tvora (settings.json) mění jen majitel (pevné pravidlo)."
        akeys = app_keys(app)
        text = str(a.get("text") or "")

        # bezpečnostní nastavení systému
        if akeys & SETTINGS_APPS and kind != "open_app":
            ctx = " | ".join(x for x in (fold(a.get("window_title")), texts, element_text(a.get("focused"))) if x)
            if SECURITY_RX.search(ctx):
                return DENY, "Bezpečnostní nastavení systému tvor měnit nesmí (pevné pravidlo)."

        if kind in KEYBOARD:
            focused = a.get("focused")
            mods, key = parse_keys(text) if kind != "type" else (frozenset(), "")
            enters_text = kind == "type" or key_types_text(text)
            if enters_text and is_secure_field(focused):
                return DENY, "Do pole pro heslo nebo kód tvor nikdy nepíše – to musíš ty (pevné pravidlo)."
            if enters_text:
                if kind == "type" and (looks_like_card(text) or looks_like_iban(text)):
                    return DENY, "Čísla platebních karet a účtů (IBAN) tvor nezadává (pevné pravidlo)."
                if PAYMENT_FIELD_RX.search(element_text(focused)):
                    return DENY, "Do platebních polí (karta, CVV, platnost, IBAN) tvor nepíše (pevné pravidlo)."
                if BANK_RX.search(fold(a.get("window_title"))):
                    return DENY, "V internetovém bankovnictví tvor nic nevyplňuje (pevné pravidlo)."
            if kind == "type" and akeys & TERMINAL_APPS and DANGEROUS_CMD_RX.search(text.lower()):
                return DENY, "Příkazy, které mažou soubory nebo mění zabezpečení systému, tvor nepíše (pevné pravidlo)."
            if kind != "type":
                if key in DELETE_KEYS and {"cmd", "shift"} <= mods:
                    return DENY, "Vysypání koše tvor nesmí (pevné pravidlo)."
                if key in DELETE_KEYS and "cmd" in mods and akeys & FINDER_APPS:
                    return DENY, "Mazání souborů (přesun do koše) tvor nesmí (pevné pravidlo)."
                if key == "return" and (mods & {"cmd", "ctrl"}):
                    return CONFIRM, "Tahle zkratka obvykle něco odesílá – bez tvého souhlasu nic neodešlu."
                if key == "d" and mods == {"cmd", "shift"}:
                    return CONFIRM, "Cmd+Shift+D v Mailu odesílá zprávu – bez tvého souhlasu nic neodešlu."
                if key == "return" and akeys & MESSAGING_APPS:
                    return CONFIRM, (f"Enter v aplikaci {app_label(app)} může odeslat zprávu – "
                                     "bez tvého souhlasu nic neodešlu.")
            elif akeys & MESSAGING_APPS and ("\n" in text or "\r" in text):
                return CONFIRM, f"Text s Enterem v aplikaci {app_label(app)} by mohl odeslat zprávu."
            return None

        if kind in CLICKS or kind == "drag":
            if EMPTY_TRASH_RX.search(texts):
                return DENY, "Vysypání koše a trvalé mazání tvor nesmí (pevné pravidlo)."
            if kind == "drag":
                end = element_text(a.get("target_end"))
                end_app = app_keys(a.get("app_end"))
                if TRASH_TARGET_RX.search(end) and (end_app & FINDER_APPS or not end_app or akeys & FINDER_APPS):
                    return DENY, "Přetažení do koše = mazání souborů – to tvor nesmí (pevné pravidlo)."
                if EMPTY_TRASH_RX.search(end):
                    return DENY, "Vysypání koše a trvalé mazání tvor nesmí (pevné pravidlo)."
            if kind in ("right_click", "mouse_up"):
                return None
            if DELETE_RX.search(texts) and akeys & FINDER_APPS:
                return DENY, "Mazání souborů tvor nesmí (pevné pravidlo)."
            m = BUY_RX.search(texts)
            if m:
                return CONFIRM, f"„{m.group(0)}“ vypadá na nákup nebo platbu – bez tvého souhlasu nic nekoupím."
            in_browser = bool(akeys & BROWSER_APPS)
            label = own_label(a.get("target"))
            ukol = fold(self.task_text)
            if in_browser and SHARE_RX.search(label) and not SHARE_ASK_RX.search(ukol):
                return CONFIRM, "Sdílet cizí příspěvek budu, jen když o sdílení výslovně požádáš."
            if (in_browser and self.social_round and FOLLOW_RX.search(label) and time.time() < self.social_follow_until
                    and SOCIAL_TITLE_RX.search(fold(a.get("window_title")))):
                return None                        # Sociální sítě: tohle sledování právě schválil kód (limit, pauza)
            if (in_browser and self.social_round and LIKE_RX.search(label) and time.time() < self.social_like_until
                    and SOCIAL_TITLE_RX.search(fold(a.get("window_title")))):
                return None                        # Sociální sítě: tenhle lajk právě schválil kód (zapsaný nález)
            if in_browser and ENGAGE_RX.search(label) and (self.social_round or not ENGAGE_ASK_RX.search(ukol)):
                return CONFIRM, "Lajky, sledování a přidávání do skupin dělám, jen když o ně výslovně požádáš."
            if (in_browser and self.social_round and POST_BTN_RX.search(label) and time.time() >= self.social_post_until
                    and "facebook" in fold(a.get("window_title"))):
                return CONFIRM, "Vlastní příspěvek zveřejním, jen když ho schválíš v Ke schválení."
            m = PUBLISH_RX.search(texts)
            if m and self.data.get("publish_own") and self.publish_task:
                return None                        # majitel o příspěvek požádal a zveřejňování bez ptaní má zapnuté
            m = SEND_RX.search(texts)
            if m:
                title = fold(a.get("window_title"))
                schvaleno = self.social_round and time.time() < max(self.social_send_until, self.social_post_until)
                if (in_browser and ((self.data.get("publish_own") and self.publish_task) or schvaleno)
                        and SOCIAL_TITLE_RX.search(title) and not DM_TITLE_RX.search(title)):
                    return None                    # komentář na síti, o který majitel v úkolu žádá (ne soukromá zpráva)
                return CONFIRM, f"„{m.group(0)}“ vypadá na odeslání – bez tvého souhlasu nic neodešlu."
            m = DELETE_RX.search(texts)
            if m:
                return CONFIRM, f"„{m.group(0)}“ vypadá na mazání – to udělám jen s tvým souhlasem."
        return None

    # vypínače majitele
    def _owner_rules(self, kind, a):
        d = self.data
        if kind == "web":
            return None if d["web"] else (DENY, "Majitel tvorovi zakázal web (Nastavení).")
        app = a.get("app")
        if kind == "open_app":
            if not d["open_apps"]:
                return DENY, "Majitel tvorovi zakázal otevírat aplikace (Nastavení)."
            if self.is_blocked(app):
                return DENY, f"Aplikace {app_label(app)} je v Nastavení na seznamu zakázaných."
            if not self.is_allowed_app(app):
                return DENY, (f"Aplikace {app_label(app)} není mezi povolenými "
                              f"({', '.join(d['allowed_apps'])}).")
            return None
        if kind in OBSERVE:
            if not self.can_see:
                return DENY, "Majitel tvorovi nepovolil dívat se na obrazovku (Nastavení)."
            return None
        if not d["computer_control"]:
            return DENY, "Majitel tvorovi nepovolil ovládat myš a klávesnici (Nastavení → ovládání počítače)."
        if kind == "type" and not d["typing"]:
            return DENY, "Majitel tvorovi nepovolil psát text (Nastavení)."
        if kind in ("key", "hold_key") and key_types_text(a.get("text")) and not d["typing"]:
            return DENY, "Tahle klávesa píše text a majitel psaní nepovolil (Nastavení)."
        if kind == "move":
            return None
        for ap in ([app, a.get("app_end")] if kind == "drag" else [app]):
            if ap and self.is_blocked(ap):
                return DENY, f"Aplikace {app_label(ap)} je v Nastavení na seznamu zakázaných."
            if d["allowed_apps"]:
                if not ap:
                    return DENY, ("Nevím jistě, do které aplikace by akce šla, a majitel povolil jen: "
                                  f"{', '.join(d['allowed_apps'])}.")
                if not self.is_allowed_app(ap):
                    return DENY, (f"Aplikace {app_label(ap)} není mezi povolenými "
                                  f"({', '.join(d['allowed_apps'])}).")
        return None

    # citlivé akce (ptát se v režimu „sensitive“)
    def _sensitive(self, kind, a):
        text = str(a.get("text") or "")
        if kind == "type":
            return "psaní textu"
        if kind in ("key", "hold_key"):
            mods, key = parse_keys(text)
            if key_types_text(text):
                return "psaní textu"
            if key == "q" and "cmd" in mods:
                return "ukončení aplikace / odhlášení / zamčení" if mods - {"cmd"} else "ukončení aplikace (Cmd+Q)"
            if key == "w" and "cmd" in mods:
                return "zavření okna nebo panelu (Cmd+W)"
            if key in DELETE_KEYS and mods & {"cmd", "alt", "ctrl"}:
                return f"mazací zkratka ({text})"
            if key == "escape" and {"cmd", "alt"} <= mods:
                return "vynucené ukončení aplikací"
            if kind == "hold_key":
                return "držení klávesy"
            return None
        if kind == "drag" and app_keys(a.get("app")) & FINDER_APPS:
            return "přesouvání souborů"
        return None


if __name__ == "__main__":      # python3 permissions.py → vypíše (a případně vytvoří) nastavení
    pol = Policy.load()
    print(pol.path)
    print(pol.describe_cs())
    if pol.load_error:
        print("!", pol.load_error)
