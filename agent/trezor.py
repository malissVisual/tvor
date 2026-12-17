# -*- coding: utf-8 -*-
"""
trezor.py – přihlašovací údaje k sítím, které majitel zadal v Tvorovi (SÍTĚ → Účty).

Ukládají se jen do Klíčenky macOS (položka „Tvor – účty“, účet = síť), nikdy do souboru, do repozitáře ani do logu.
Tvor je potřebuje jen v okamžiku, kdy klon píše přihlášení do svého okna Chrome (klony.prihlas_sam).  Hesla
z prohlížečů (Chrome, Safari) Tvor nikdy nečte – co tu není, to nezná.

Klíčenka se volá přes Security.framework (ctypes), heslo tedy nejde přes příkazovou řádku (ps ho nevidí).
Mimo Mac (testy) jde nastavit vlastní úložiště: trezor.ULOZISTE = Pamet().
"""
import ctypes
import ctypes.util
import json
import sys
import threading

SLUZBA = "Tvor – účty"
SITE = ("facebook", "instagram", "tiktok")         # sítě, kam se klony umí přihlásit samy
# Účty a propojení: co si majitel může do Tvora uložit.  (id, název, skupina, přihlašovací stránka, nápověda k jménu)
KATALOG = (
    ("facebook", "Facebook", "site", "https://www.facebook.com/login/", "e-mail nebo telefon"),
    ("instagram", "Instagram", "site", "https://www.instagram.com/accounts/login/", "uživatel nebo e-mail"),
    ("tiktok", "TikTok", "site", "https://www.tiktok.com/login", "e-mail nebo uživatel"),
    ("x", "X", "site", "https://x.com/i/flow/login", "uživatel nebo e-mail"),
    ("linkedin", "LinkedIn", "site", "https://www.linkedin.com/login", "e-mail"),
    ("youtube", "YouTube", "site", "https://accounts.google.com/ServiceLogin?service=youtube", "účet Google"),
    ("pinterest", "Pinterest", "site", "https://www.pinterest.com/login/", "e-mail"),
    ("gmail", "Gmail", "posta", "https://accounts.google.com/ServiceLogin?service=mail", "adresa @gmail.com"),
    ("seznam", "Seznam Email", "posta", "https://login.szn.cz/", "adresa @seznam.cz"),
    ("outlook", "Outlook", "posta", "https://login.live.com/", "e-mail"),
    ("icloud", "iCloud", "posta", "https://www.icloud.com/", "Apple ID"),
)
SKUPINY = (("site", "Sociální sítě"), ("posta", "E-mail"), ("jine", "Další weby a aplikace"))
MAX_LOGIN, MAX_HESLO = 200, 200
_LOCK = threading.Lock()


class TrezorChyba(Exception):
    """Klíčenka nejde použít (jiný systém, odmítnutý přístup)."""


class Klicenka:
    """Klíčenka macOS: obecné heslo (generic password), služba SLUZBA, účet = síť, data = JSON {login, heslo}."""
    ERR_NENI = -25300          # errSecItemNotFound
    ERR_UZ_JE = -25299         # errSecDuplicateItem

    def __init__(self):
        if sys.platform != "darwin":
            raise TrezorChyba("Klíčenka je jen na Macu")
        sec = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Security") or
                                      "/System/Library/Frameworks/Security.framework/Security")
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation") or
                                     "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        u32, vp, cp = ctypes.c_uint32, ctypes.c_void_p, ctypes.c_char_p
        self.add = sec.SecKeychainAddGenericPassword
        self.add.restype, self.add.argtypes = ctypes.c_int32, [vp, u32, cp, u32, cp, u32, cp, ctypes.POINTER(vp)]
        self.find = sec.SecKeychainFindGenericPassword
        self.find.restype = ctypes.c_int32
        self.find.argtypes = [vp, u32, cp, u32, cp, ctypes.POINTER(u32), ctypes.POINTER(vp), ctypes.POINTER(vp)]
        self.modify = sec.SecKeychainItemModifyAttributesAndData
        self.modify.restype, self.modify.argtypes = ctypes.c_int32, [vp, vp, u32, cp]
        self.free = sec.SecKeychainItemFreeContent
        self.free.restype, self.free.argtypes = ctypes.c_int32, [vp, vp]
        self.delete = sec.SecKeychainItemDelete
        self.delete.restype, self.delete.argtypes = ctypes.c_int32, [vp]
        self.release = cf.CFRelease
        self.release.restype, self.release.argtypes = None, [vp]
        self.sluzba = SLUZBA.encode("utf-8")

    def _najdi(self, ucet, s_daty=True):
        """→ (status, data | None, item | None) – item je potřeba uvolnit (CFRelease)."""
        a = ucet.encode("utf-8")
        n, data, item = ctypes.c_uint32(0), ctypes.c_void_p(), ctypes.c_void_p()
        st = self.find(None, len(self.sluzba), self.sluzba, len(a), a,
                       ctypes.byref(n) if s_daty else None, ctypes.byref(data) if s_daty else None, ctypes.byref(item))
        out = None
        if st == 0 and s_daty and data.value:
            try:
                out = ctypes.string_at(data.value, n.value)
            finally:
                self.free(None, data)
        return st, out, (item if item.value else None)

    def cti(self, ucet):
        st, data, item = self._najdi(ucet)
        if item is not None:
            self.release(item)
        if st == self.ERR_NENI:
            return None
        if st != 0:
            raise TrezorChyba("Klíčenka odmítla čtení (%d)" % st)
        return data

    def zapis(self, ucet, data):
        a = ucet.encode("utf-8")
        st = self.add(None, len(self.sluzba), self.sluzba, len(a), a, len(data), data, None)
        if st == self.ERR_UZ_JE:
            st, _, item = self._najdi(ucet, s_daty=False)
            if st == 0 and item is not None:
                try:
                    st = self.modify(item, None, len(data), data)
                finally:
                    self.release(item)
        if st != 0:
            raise TrezorChyba("Klíčenka odmítla zápis (%d)" % st)

    def smaz(self, ucet):
        st, _, item = self._najdi(ucet, s_daty=False)
        if item is None:
            return st == self.ERR_NENI
        try:
            return self.delete(item) == 0
        finally:
            self.release(item)


class Pamet:
    """Úložiště jen v paměti (testy, jiný systém než Mac) – nic nepíše na disk."""

    def __init__(self):
        self.d = {}

    def cti(self, ucet):
        return self.d.get(ucet)

    def zapis(self, ucet, data):
        self.d[ucet] = bytes(data)

    def smaz(self, ucet):
        self.d.pop(ucet, None)
        return True


ULOZISTE = None


def _uloziste():
    global ULOZISTE
    if ULOZISTE is None:
        ULOZISTE = Klicenka()
    return ULOZISTE


# vlastní weby (Shopify, Canva…) – jen název a adresa, žádná tajemství – drží propojeni.py (soubor), ne trezor
from propojeni import vlastni, pridej_web, odeber_web, MAX_VLASTNICH  # noqa: E402,F401


def katalog():
    """[{id, nazev, skupina, url, napoveda}] – všechny účty, které jde uložit (vestavěné + vlastní weby)."""
    out = [{"id": i, "nazev": n, "skupina": g, "url": u, "napoveda": h} for i, n, g, u, h in KATALOG]
    out += [{"id": v["id"], "nazev": v["nazev"], "skupina": "jine", "url": v["url"], "napoveda": "jméno nebo e-mail"}
            for v in vlastni()]
    return out


def zname(uid):
    return any(k["id"] == uid for k in katalog())


def nazev(uid):
    return next((k["nazev"] for k in katalog() if k["id"] == uid), str(uid or ""))


def login_url(uid):
    """Přihlašovací stránka účtu (tlačítko „Přihlásit v okně“).  None = neznámý účet."""
    return next((k["url"] for k in katalog() if k["id"] == uid), None)


def _cist(sit):
    if not zname(sit):
        return None
    with _LOCK:
        raw = _uloziste().cti(sit)
    if not raw:
        return None
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return d if isinstance(d, dict) and d.get("login") and d.get("heslo") else None


def uloz(sit, login, heslo):
    """Uloží (nebo přepíše) přihlášení k síti.  → None, nebo věta s důvodem, proč ne."""
    login = " ".join(str(login or "").split())[:MAX_LOGIN]
    heslo = str(heslo or "")
    if not zname(sit):
        return "Neznámý účet."
    if not login or not heslo:
        return "Chybí jméno nebo heslo."
    if len(heslo) > MAX_HESLO or "\n" in heslo or "\r" in heslo:
        return "Heslo je moc dlouhé nebo má zalomení řádku."
    data = json.dumps({"login": login, "heslo": heslo}, ensure_ascii=False).encode("utf-8")
    try:
        with _LOCK:
            _uloziste().zapis(sit, data)
    except TrezorChyba as e:
        return str(e)
    return None


def smaz(sit):
    try:
        with _LOCK:
            return bool(_uloziste().smaz(sit))
    except TrezorChyba:
        return False


def login(sit):
    """Přihlašovací jméno (e-mail / telefon / uživatel) – bez hesla.  None = nic uložené."""
    try:
        d = _cist(sit)
    except TrezorChyba:
        return None
    return d["login"] if d else None


def udaje(sit):
    """(login, heslo) jen pro psaní do přihlášení v okně klona.  Nikam je neukládej ani nevypisuj."""
    try:
        d = _cist(sit)
    except TrezorChyba:
        return None
    return (d["login"], d["heslo"]) if d else None


def prehled():
    """{síť: login} – co má majitel v Účtech uložené (hesla ne).  Pro kartu v Doupěti."""
    out = {}
    for s in [k["id"] for k in katalog()]:
        lg = login(s)
        if lg:
            out[s] = lg
    return out


def stav():
    """[{"sit", "ulozeno"}] pro každou síť – pro průvodce prvním spuštěním a podobně (bez jmen i hesel).
    Kartu Účty v Doupěti otevře agent: overlay.send("ucty", otevri=True)."""
    p = prehled()
    return [{"sit": s, "ulozeno": s in p} for s in SITE]


def zakryj(login_):
    """Login na kartu: e-mail napůl schovaný (pa…@gmail.com), jinak první znaky."""
    s = str(login_ or "")
    if "@" in s:
        jm, _, dom = s.partition("@")
        return (jm[:2] + "…" if len(jm) > 2 else jm) + "@" + dom
    return s[:3] + "…" if len(s) > 4 else s
