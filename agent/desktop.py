#!/usr/bin/env python3
"""
desktop.py – tvor ovládá plochu macOS jako člověk: vidí (snímek obrazovky), hýbe myší, kliká,
táhne, skroluje, mačká klávesy a píše text (i s českou diakritikou).

Souřadnice: body (points) obrazovky, počátek vlevo nahoře na hlavním displeji (= souřadnice overlaye
i CGEventu). Snímky pro Claude jsou zmenšené (ScreenGeometry): delší strana ≤ 1456 px, převod
API px ↔ body dělá ScreenGeometry.to_screen()/to_api().

Implementace: ctypes nad CoreGraphics / CoreFoundation / ApplicationServices / ImageIO (jsou v každém
macOS, není potřeba žádný další pyobjc balík). AppKit (pyobjc-framework-Cocoa) se použije jen
volitelně (jméno aplikace). Vše se načítá líně – modul se bez chyby importuje i na Linuxu (testy).

Oprávnění (macOS → Nastavení systému → Soukromí a zabezpečení):
  * Záznam obrazovky – kvůli snímkům (CGPreflightScreenCaptureAccess / CGRequestScreenCaptureAccess)
  * Zpřístupnění     – kvůli myši/klávesnici a čtení prvků pod kurzorem (AXIsProcessTrusted[WithOptions])
  permission_problems() vrátí přesné české pokyny (pro aplikaci, ze které tvor běží, typicky Terminál).

Všechny syntetické události nesou v kCGEventSourceUserData značku EVENT_TAG, aby je globální
Esc kill switch (EscWatcher / overlay) odlišil od skutečné klávesnice majitele.
"""
import ctypes
import math
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata

try:                                      # převodní rozhraní souřadnic (čistý Python, ve stejné složce)
    import souradnice as S
except ImportError:                       # desktop načtený odjinud (jiný sys.path) → složka modulu
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import souradnice as S

MYS_TEMPO = float(os.getenv("TVOR_MYS_TEMPO", "1") or 1)    # 1 = lidské tempo pohybu myši; 0.3 = rychle

IS_MAC = sys.platform == "darwin"
EVENT_TAG = 0x54564F52                      # „TVOR“ – kCGEventSourceUserData našich událostí
OWNER_INPUT = [0.0]                          # kdy majitel naposledy stiskl klávesu nebo klikl (EscWatcher, time.time())
MAX_LONG_SIDE = 1456                        # delší strana snímku pro API (px)
SCREEN_RECORDING_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
ACCESSIBILITY_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


class DesktopError(Exception):
    """Akci na ploše nešlo provést (zpráva česky)."""


class DesktopUnavailable(DesktopError):
    pass


class PermissionMissing(DesktopError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind            # "screen" | "accessibility"


class Stopped(DesktopError):
    """Majitel zmáčkl Stop / Esc uprostřed akce."""


# ============================================================ geometrie (čistý Python)
class ScreenGeometry:
    """Body obrazovky ↔ pixely zmenšeného snímku, který dostává Claude.

    scale = min(1, max_long / delší strana[, sqrt(max_pixels / plocha)]); obrázek má api_width × api_height px.
    Claude vrací souřadnice v pixelech snímku → to_screen() je převede na body (x / sx).

    Převody dělá souradnice.Snimek (jedno převodní rozhraní, zadání oddíl 4) v nominálním rozlišení
    (body, měřítko 1 – stejně jako snímek kCGWindowImageNominalResolution). Výchozí počátek (0, 0) = hlavní
    displej, výsledky jsou shodné se starou implementací (test_souradnice_napojeni.py). Počátek x, y ≠ 0
    = jiný displej v globálních bodech (vedlejší monitor může mít záporné souřadnice)."""

    def __init__(self, width, height, max_long=MAX_LONG_SIDE, max_pixels=None, x=0.0, y=0.0, displej=None):
        self.width, self.height = float(width), float(height)
        if self.width <= 0 or self.height <= 0:
            raise ValueError("neplatná velikost obrazovky")
        s = min(1.0, float(max_long) / max(self.width, self.height))
        if max_pixels:
            s = min(s, math.sqrt(float(max_pixels) / (self.width * self.height)))
        self.scale = s
        self.x, self.y = float(x), float(y)
        self.displej = displej                     # souradnice.Displej, je-li geometrie pro konkrétní displej
        if max_long:
            self.snimek = S.Snimek.z_oblasti(S.Obdelnik(self.x, self.y, self.width, self.height), 1.0,
                                             long_side=max_long, max_pixels=max_pixels)
        else:                                       # max_long = 0 → (jako dřív) obrázek 1×1 px
            self.snimek = S.Snimek(S.Obdelnik(self.x, self.y, self.width, self.height), 1, 1)
        self.api_width, self.api_height = self.snimek.px_w, self.snimek.px_h
        self.sx, self.sy = self.snimek.sx, self.snimek.sy

    @classmethod
    def pro_displej(cls, displej, max_long=MAX_LONG_SIDE, max_pixels=None):
        """Geometrie snímku jednoho displeje (souradnice.Displej, globální body)."""
        return cls(displej.w, displej.h, max_long, max_pixels, x=displej.x, y=displej.y, displej=displej)

    @property
    def rect(self):
        """Snímaná oblast v globálních bodech (x, y, w, h)."""
        return (self.x, self.y, self.width, self.height)

    @property
    def na_hlavnim(self):
        """True = oblast začíná v počátku hlavního displeje (výchozí chování, snímek celé hlavní obrazovky)."""
        return self.x == 0 and self.y == 0

    def to_screen(self, x, y):
        """API px → body obrazovky (float), oříznuté do obrazovky."""
        return self.snimek.na_body(x, y, orezat=True)

    def to_screen_free(self, x, y):
        """API px → body obrazovky bez ořezu (okraje oblasti zoomu, rámeček pohledu)."""
        return self.snimek.na_body(x, y)

    def size_to_screen(self, w, h):
        """Rozměr v API px → rozměr v bodech (bez počátku)."""
        return float(w) / self.sx, float(h) / self.sy

    def to_api(self, x, y):
        """Body obrazovky → API px (int), oříznuté do snímku."""
        return self.snimek.na_pixel_int(x, y)

    def contains_api(self, x, y):
        return 0 <= x < self.api_width and 0 <= y < self.api_height

    def fit(self, w, h):
        """Velikost obrázku w×h (body) zvětšená/zmenšená tak, aby se vešla do api rozměrů (zoom)."""
        w, h = max(1e-6, float(w)), max(1e-6, float(h))
        s = min(self.api_width / w, self.api_height / h)
        return max(1, int(math.floor(w * s + 1e-6))), max(1, int(math.floor(h * s + 1e-6)))

    def __repr__(self):
        at = "" if self.na_hlavnim else f" @({self.x:g}, {self.y:g})"
        return (f"ScreenGeometry({self.width:g}×{self.height:g} pt{at} → {self.api_width}×{self.api_height} px, "
                f"scale={self.scale:.4f})")


def vice_displeju():
    """TVOR_VICE_DISPLEJU=1 → snímat displej pod kurzorem/cílem (výchozí: vypnuto = jen hlavní displej)."""
    return str(os.environ.get("TVOR_VICE_DISPLEJU", "")).strip().lower() in ("1", "true", "ano", "yes", "on")


_DISPLEJ_SIG = []


def _displej_sig(m):
    """Signatury Quartz funkcí pro výčet displejů (jednou za proces; chybějící funkce = None)."""
    if not _DISPLEJ_SIG:
        cg, U32, V, SZ = m.cg, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t
        for name, res, args in (("CGGetActiveDisplayList", ctypes.c_int32, [U32, ctypes.POINTER(U32), ctypes.POINTER(U32)]),
                                ("CGDisplayCopyDisplayMode", V, [U32]),
                                ("CGDisplayModeGetPixelWidth", SZ, [V]),
                                ("CGDisplayModeGetWidth", SZ, [V]),
                                ("CGDisplayModeRelease", None, [V])):
            f = getattr(cg, name, None)
            if f is not None:
                f.restype, f.argtypes = res, args
        _DISPLEJ_SIG.append(True)


def _backing_scale(m, did):
    """Měřítko displeje (pixely režimu / body režimu); nejde-li zjistit, 1.0."""
    cg = m.cg
    copy, pw, w, rel = (getattr(cg, n, None) for n in ("CGDisplayCopyDisplayMode", "CGDisplayModeGetPixelWidth",
                                                        "CGDisplayModeGetWidth", "CGDisplayModeRelease"))
    if not (copy and pw and w):
        return 1.0
    mode = copy(did)
    if not mode:
        return 1.0
    try:
        a, b = float(pw(mode)), float(w(mode))
        return a / b if a > 0 and b > 0 else 1.0
    finally:
        if rel:
            rel(mode)


def displeje(m=None, hlavni=None):
    """Aktivní displeje → [souradnice.Displej] (CGGetActiveDisplayList + CGDisplayBounds + backing scale),
    hlavní displej (CGMainDisplayID) první. Bezpečný fallback: cokoli selže (Linux, starý macOS, chyba
    Quartz) → jen hlavní displej; mimo Mac s hlavni=(w, h) → [Displej(0, 0, w, h)], jinak []."""
    try:
        if m is None:
            m = _Mac.get()
    except Exception:
        m = None
    if m is None:
        return [S.Displej(0.0, 0.0, float(hlavni[0]), float(hlavni[1]))] if hlavni else []
    out = []
    try:
        _displej_sig(m)
        main = int(m.cg.CGMainDisplayID())
        f = getattr(m.cg, "CGGetActiveDisplayList", None)
        ids = []
        if f is not None:
            buf, n = (ctypes.c_uint32 * 32)(), ctypes.c_uint32(0)
            if f(32, buf, ctypes.byref(n)) == 0:
                ids = [int(buf[i]) for i in range(min(int(n.value), 32))]
        ids = [main] + [i for i in ids if i != main]
        for did in ids:
            r = m.cg.CGDisplayBounds(did)
            if r.w <= 0 or r.h <= 0:
                continue
            try:
                sc = _backing_scale(m, did)
            except Exception:
                sc = 1.0
            out.append(S.Displej(float(r.x), float(r.y), float(r.w), float(r.h), sc, id=did))
    except Exception:
        out = []
    if not out:
        try:
            r = m.cg.CGDisplayBounds(m.cg.CGMainDisplayID())
            out = [S.Displej(float(r.x), float(r.y), float(r.w), float(r.h))]
        except Exception:
            out = [S.Displej(0.0, 0.0, float(hlavni[0]), float(hlavni[1]))] if hlavni else []
    return out


# ============================================================ klávesy (čistý Python)
# virtuální kódy kláves (ANSI rozložení; písmena se na Macu přemapují podle aktuálního rozložení)
ANSI_KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
    "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
    "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
    ".": 47, "`": 50,
}
SPECIAL_KEYCODES = {
    "return": 36, "tab": 48, "space": 49, "backspace": 51, "escape": 53, "delete": 117, "kp_enter": 76,
    "home": 115, "end": 119, "page_up": 116, "page_down": 121, "left": 123, "right": 124, "down": 125,
    "up": 126, "help": 114, "insert": 114, "capslock": 57, "caps_lock": 57,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
    "f10": 109, "f11": 103, "f12": 111, "f13": 105, "f14": 107, "f15": 113, "f16": 106, "f17": 64,
    "f18": 79, "f19": 80, "f20": 90,
    "minus": 27, "equal": 24, "comma": 43, "period": 47, "slash": 44, "backslash": 42, "semicolon": 41,
    "apostrophe": 39, "quote": 39, "grave": 50, "bracketleft": 33, "bracketright": 30,
}
KEY_ALIASES = {
    "enter": "return", "ret": "return", "↩": "return", "esc": "escape", "back_space": "backspace",
    "bksp": "backspace", "⌫": "backspace", "del": "delete", "forwarddelete": "delete", "forward_delete": "delete",
    "⌦": "delete", "pageup": "page_up", "prior": "page_up", "pgup": "page_up", "pagedown": "page_down",
    "next": "page_down", "pgdn": "page_down", "arrowup": "up", "arrowdown": "down", "arrowleft": "left",
    "arrowright": "right", "uparrow": "up", "downarrow": "down", "leftarrow": "left", "rightarrow": "right",
    "spacebar": "space", "kp_return": "kp_enter", "plus": "+",
}
# modifikátor → (kód klávesy, příznak CGEventFlags)
MODIFIERS = {
    "cmd": (55, 0x100000), "shift": (56, 0x20000), "alt": (58, 0x80000), "ctrl": (59, 0x40000), "fn": (63, 0x800000),
}
MOD_ALIASES = {
    "cmd": "cmd", "command": "cmd", "super": "cmd", "meta": "cmd", "win": "cmd", "windows": "cmd", "⌘": "cmd",
    "super_l": "cmd", "super_r": "cmd", "meta_l": "cmd", "meta_r": "cmd", "cmd_l": "cmd", "cmd_r": "cmd",
    "ctrl": "ctrl", "control": "ctrl", "ctl": "ctrl", "control_l": "ctrl", "control_r": "ctrl", "⌃": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt", "alt_l": "alt", "alt_r": "alt", "⌥": "alt",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift", "⇧": "shift", "fn": "fn",
}
SHIFTED_ANSI = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9",
                ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",",
                ">": ".", "?": "/", "~": "`"}
MOD_ORDER = ("cmd", "ctrl", "alt", "shift", "fn")


def parse_combo(text):
    """„super+shift+Delete“ → (["cmd", "shift"], "delete"). Písmena malá, jména kláves kanonická."""
    raw = str(text or "").strip()
    if not raw:
        raise DesktopError("Prázdná klávesa.")
    if raw == "+":
        return [], "+"
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if raw.endswith("+"):
        parts.append("+")
    mods, key = [], ""
    for i, p in enumerate(parts):
        lp = p.lower()
        if i < len(parts) - 1 and lp in MOD_ALIASES:
            m = MOD_ALIASES[lp]
            if m not in mods:
                mods.append(m)
        elif lp in MOD_ALIASES:
            key = MOD_ALIASES[lp]
        else:
            key = KEY_ALIASES.get(lp, lp if len(p) > 1 else p)
    if len(key) == 1 and key.isalpha() and key.isupper():   # „A“ = shift+a
        key = key.lower()
        if "shift" not in mods:
            mods.append("shift")
    mods.sort(key=MOD_ORDER.index)
    return mods, key


def mod_flags(mods):
    f = 0
    for m in mods:
        f |= MODIFIERS[m][1]
    return f


def resolve_key(key, layout=None):
    """→ (keycode, extra_mods) nebo None (znak, který jde jen napsat jako text)."""
    if key in MODIFIERS:
        return MODIFIERS[key][0], []
    if key in SPECIAL_KEYCODES:
        return SPECIAL_KEYCODES[key], []
    if len(key) == 1:
        if layout and key in layout:
            return layout[key]
        k = key.lower()
        if k in ANSI_KEYCODES:
            return ANSI_KEYCODES[k], (["shift"] if key != k else [])
        if key in SHIFTED_ANSI:
            return ANSI_KEYCODES[SHIFTED_ANSI[key]], ["shift"]
    return None


def host_app_name():
    """Jméno aplikace, které macOS připisuje oprávnění (odkud tvor běží)."""
    if os.environ.get("TVOR_APP"):
        return "Tvor"
    tp = os.environ.get("TERM_PROGRAM", "")
    names = {"Apple_Terminal": "Terminál", "iTerm.app": "iTerm", "vscode": "Visual Studio Code",
             "WarpTerminal": "Warp", "ghostty": "Ghostty", "WezTerm": "WezTerm", "Hyper": "Hyper",
             "Tabby": "Tabby", "kitty": "kitty", "alacritty": "Alacritty"}
    if tp in names:
        return names[tp]
    bid = os.environ.get("__CFBundleIdentifier", "")
    by_bid = {"com.apple.Terminal": "Terminál", "com.googlecode.iterm2": "iTerm",
              "com.microsoft.VSCode": "Visual Studio Code", "com.todesktop.230313mzl4w4u92": "Cursor"}
    if bid in by_bid:
        return by_bid[bid]
    return "Terminál"


def permission_text(kind, host=None):
    """Přesný český návod, kde oprávnění zapnout."""
    host = host or host_app_name()
    if kind == "screen":
        return (f"Tvor nevidí na obrazovku – chybí oprávnění „Záznam obrazovky“. Otevři Nastavení systému → "
                f"Soukromí a zabezpečení → Záznam obrazovky (v novějším macOS „Záznam obrazovky a systémového "
                f"zvuku“) a zapni „{host}“ (když tam není, přidej ho tlačítkem +). Potom {host} úplně ukonči "
                f"(⌘Q) a tvora spusť znovu – bez restartu se oprávnění neprojeví." + _python_hint())
    return (f"Tvor nemůže hýbat myší ani psát – chybí oprávnění „Zpřístupnění“. Otevři Nastavení systému → "
            f"Soukromí a zabezpečení → Zpřístupnění a zapni „{host}“ (když tam není, přidej ho tlačítkem +; "
            f"je-li už zapnutý a nefunguje, vypni ho a znovu zapni)." + _python_hint())


def _python_hint():
    """Když macOS připisuje oprávnění přímo Pythonu tvora (ne Terminálu), musí být v seznamu i on."""
    if os.environ.get("TVOR_APP"):
        return ""
    try:
        exe = os.path.realpath(sys.executable)
    except Exception:
        return ""
    return (f"\n\nPokud „{host_app_name()}“ zapnutý máš a tvor to pořád hlásí, přidej tlačítkem + i samotný Python "
            f"tvora: ⌘⇧G a vlož {exe}")


# ============================================================ ctypes vazby (jen macOS)
class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGRect(ctypes.Structure):          # {origin{x,y}, size{w,h}} – stejné rozložení jako vnořená struktura
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]


TAP_CALLBACK = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)

UTF8 = 0x08000100
kCGHIDEventTap, kCGSessionEventTap = 0, 1
kCGMouseEventClickState, kCGKeyboardEventKeycode, kCGEventSourceUserData = 1, 9, 42
kCGEventTargetUnixProcessID = 41
kCGScrollEventUnitLine = 1
EV_LDOWN, EV_LUP, EV_RDOWN, EV_RUP, EV_MOVED, EV_LDRAG = 1, 2, 3, 4, 5, 6
EV_KEYDOWN, EV_ODOWN, EV_OUP = 10, 25, 26
BUTTONS = {"left": (EV_LDOWN, EV_LUP, 0), "right": (EV_RDOWN, EV_RUP, 1), "middle": (EV_ODOWN, EV_OUP, 2)}
kCGWindowListOptionOnScreenOnly = 1
kCGWindowImageBestResolution, kCGWindowImageNominalResolution = 1 << 3, 1 << 4
AX_ERR_TIMEOUT = -25204                   # kAXErrorCannotComplete (aplikace neodpověděla včas)
CREATURE_LAYER = 25                      # NSStatusWindowLevel – vlastní okna od této úrovně = průklepný tvor


class _Mac:
    """Líně načtené knihovny + signatury funkcí. Jedna instance na proces."""
    _inst = None
    _lock = threading.Lock()

    @classmethod
    def get(cls):
        with cls._lock:
            if cls._inst is None:
                if not IS_MAC:
                    raise DesktopUnavailable("Ovládání plochy funguje jen na macOS.")
                cls._inst = cls()
            return cls._inst

    def __init__(self):
        F = "/System/Library/Frameworks/"
        L = ctypes.cdll.LoadLibrary
        self.cg = L(F + "CoreGraphics.framework/CoreGraphics")
        self.cf = L(F + "CoreFoundation.framework/CoreFoundation")
        self.ax = L(F + "ApplicationServices.framework/ApplicationServices")
        self.iio = L(F + "ImageIO.framework/ImageIO")
        V, P, U32, I32, I64, U64, SZ, B = (ctypes.c_void_p, ctypes.POINTER, ctypes.c_uint32, ctypes.c_int32,
                                           ctypes.c_int64, ctypes.c_uint64, ctypes.c_size_t, ctypes.c_bool)
        L_ = ctypes.c_long

        def sig(lib, name, res, *args):
            f = getattr(lib, name, None)
            if f is not None:
                f.restype, f.argtypes = res, list(args)
            return f

        cf, cg, ax, iio = self.cf, self.cg, self.ax, self.iio
        sig(cf, "CFRelease", None, V)
        sig(cf, "CFGetTypeID", ctypes.c_ulong, V)
        sig(cf, "CFStringGetTypeID", ctypes.c_ulong)
        sig(cf, "CFStringCreateWithCString", V, V, ctypes.c_char_p, U32)
        sig(cf, "CFStringGetLength", L_, V)
        sig(cf, "CFStringGetMaximumSizeForEncoding", L_, L_, U32)
        sig(cf, "CFStringGetCString", B, V, ctypes.c_char_p, L_, U32)
        sig(cf, "CFArrayGetCount", L_, V)
        sig(cf, "CFArrayGetValueAtIndex", V, V, L_)
        sig(cf, "CFArrayCreate", V, V, P(V), L_, V)
        sig(cf, "CFDictionaryGetValue", V, V, V)
        sig(cf, "CFDictionaryCreate", V, V, P(V), P(V), L_, V, V)
        sig(cf, "CFNumberGetValue", B, V, L_, V)                 # CFNumberType je CFIndex (64 bitů)
        sig(cf, "CFDataCreate", V, V, ctypes.c_char_p, L_)
        sig(cf, "CFDataCreateMutable", V, V, L_)
        sig(cf, "CFDataGetLength", L_, V)
        sig(cf, "CFDataGetBytePtr", V, V)
        sig(cf, "CFRunLoopGetCurrent", V)
        sig(cf, "CFRunLoopRun", None)
        sig(cf, "CFRunLoopStop", None, V)
        sig(cf, "CFRunLoopAddSource", None, V, V, V)
        sig(cf, "CFMachPortCreateRunLoopSource", V, V, V, L_)

        sig(cg, "CGMainDisplayID", U32)
        sig(cg, "CGDisplayBounds", CGRect, U32)
        sig(cg, "CGEventCreate", V, V)
        sig(cg, "CGEventGetLocation", CGPoint, V)
        sig(cg, "CGEventCreateMouseEvent", V, V, U32, CGPoint, U32)
        sig(cg, "CGEventCreateScrollWheelEvent2", V, V, U32, U32, I32, I32, I32)
        sig(cg, "CGEventCreateKeyboardEvent", V, V, ctypes.c_uint16, B)
        sig(cg, "CGEventKeyboardSetUnicodeString", None, V, ctypes.c_ulong, P(ctypes.c_uint16))
        sig(cg, "CGEventSetFlags", None, V, U64)
        sig(cg, "CGEventSetIntegerValueField", None, V, U32, I64)
        sig(cg, "CGEventGetIntegerValueField", I64, V, U32)
        sig(cg, "CGEventGetFlags", U64, V)
        sig(cg, "CGEventKeyboardGetUnicodeString", None, V, ctypes.c_ulong, P(ctypes.c_ulong), P(ctypes.c_uint16))
        sig(cg, "CGEventPost", None, U32, V)
        sig(cg, "CGPreflightScreenCaptureAccess", B)
        sig(cg, "CGRequestScreenCaptureAccess", B)
        sig(cg, "CGPreflightListenEventAccess", B)
        sig(cg, "CGWindowListCopyWindowInfo", V, U32, U32)
        sig(cg, "CGWindowListCreateImage", V, CGRect, U32, U32, U32)
        sig(cg, "CGWindowListCreateImageFromArray", V, CGRect, V, U32)
        sig(cg, "CGRectMakeWithDictionaryRepresentation", B, V, P(CGRect))
        sig(cg, "CGImageGetWidth", SZ, V)
        sig(cg, "CGImageGetHeight", SZ, V)
        sig(cg, "CGColorSpaceCreateDeviceRGB", V)
        sig(cg, "CGBitmapContextCreate", V, V, SZ, SZ, SZ, SZ, V, U32)
        sig(cg, "CGContextSetInterpolationQuality", None, V, I32)
        sig(cg, "CGContextDrawImage", None, V, CGRect, V)
        sig(cg, "CGBitmapContextCreateImage", V, V)
        sig(cg, "CGEventTapCreate", V, U32, U32, U32, U64, TAP_CALLBACK, V)
        sig(cg, "CGEventTapEnable", None, V, B)

        sig(ax, "AXIsProcessTrusted", B)
        sig(ax, "AXIsProcessTrustedWithOptions", B, V)
        sig(ax, "AXUIElementCreateSystemWide", V)
        sig(ax, "AXUIElementCreateApplication", V, I32)
        sig(ax, "AXUIElementCopyAttributeValue", I32, V, V, P(V))
        sig(ax, "AXUIElementSetAttributeValue", I32, V, V, V)
        sig(ax, "AXUIElementCopyElementAtPosition", I32, V, ctypes.c_float, ctypes.c_float, P(V))
        sig(ax, "AXUIElementGetPid", I32, V, P(I32))
        sig(ax, "AXUIElementSetMessagingTimeout", I32, V, ctypes.c_float)
        sig(ax, "AXUIElementPerformAction", I32, V, V)
        sig(ax, "AXValueGetValue", B, V, U32, V)

        sig(iio, "CGImageDestinationCreateWithData", V, V, V, SZ, V)
        sig(iio, "CGImageDestinationAddImage", None, V, V, V)
        sig(iio, "CGImageDestinationFinalize", B, V)
        sig(iio, "CGImageSourceCreateWithData", V, V, V)
        sig(iio, "CGImageSourceCreateImageAtIndex", V, V, SZ, V)

        def const(lib, name):
            try:
                return ctypes.c_void_p.in_dll(lib, name).value
            except ValueError:
                return None

        self.k = {n: const(cg, n) for n in ("kCGWindowNumber", "kCGWindowOwnerPID", "kCGWindowLayer",
                                             "kCGWindowBounds", "kCGWindowAlpha", "kCGWindowOwnerName",
                                             "kCGWindowName")}
        self.kCFBooleanTrue = const(cf, "kCFBooleanTrue")
        self.kCFRunLoopCommonModes = const(cf, "kCFRunLoopCommonModes")
        self.kAXTrustedCheckOptionPrompt = const(ax, "kAXTrustedCheckOptionPrompt")
        try:
            self.key_cb = ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks"))
            self.val_cb = ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks"))
        except ValueError:
            self.key_cb = self.val_cb = None
        self._strs = {}

    # ---------------- CoreFoundation pomocníci
    def cfstr(self, s):
        """Trvalý CFString (cache – uvolňuje se až s procesem)."""
        r = self._strs.get(s)
        if r is None:
            r = self.cf.CFStringCreateWithCString(None, s.encode("utf-8"), UTF8)
            self._strs[s] = r
        return r

    def release(self, *refs):
        for r in refs:
            if r:
                self.cf.CFRelease(r)

    def to_str(self, ref):
        if not ref or self.cf.CFGetTypeID(ref) != self.cf.CFStringGetTypeID():
            return None
        n = self.cf.CFStringGetLength(ref)
        size = self.cf.CFStringGetMaximumSizeForEncoding(n, UTF8) + 1
        buf = ctypes.create_string_buffer(size)
        if self.cf.CFStringGetCString(ref, buf, size, UTF8):
            return buf.value.decode("utf-8", "replace")
        return None

    def dict_str(self, d, key):
        return self.to_str(self.cf.CFDictionaryGetValue(d, key)) if key else None

    def dict_num(self, d, key, double=False):
        v = self.cf.CFDictionaryGetValue(d, key) if key else None
        if not v:
            return None
        out = ctypes.c_double() if double else ctypes.c_int64()
        if self.cf.CFNumberGetValue(v, 13 if double else 4, ctypes.byref(out)):
            return out.value
        return None


# ============================================================ oprávnění (modulové funkce)
def permission_status():
    """→ {"screen": bool|None, "accessibility": bool|None} (None = nejde zjistit / není macOS)."""
    if not IS_MAC:
        return {"screen": None, "accessibility": None}
    m = _Mac.get()
    out = {}
    f = getattr(m.cg, "CGPreflightScreenCaptureAccess", None)
    out["screen"] = bool(f()) if f else True
    if not out["screen"] and screen_works(m):          # dotaz lže (nová verze macOS / python bez podpisu) → věř skutečnosti
        out["screen"] = True
    out["accessibility"] = bool(m.ax.AXIsProcessTrusted())
    if not out["accessibility"] and ax_works(m):         # stejně jako u snímků: věř skutečné zkoušce, ne dotazu
        out["accessibility"] = True
    return out


kAXErrorAPIDisabled = -25211
_ax_ok_cache = [0.0]


def ax_verdict(err):
    """Čistá funkce: chyba AXUIElementCopyAttributeValue → True (funguje) / False (Zpřístupnění chybí) / None."""
    if err == 0:
        return True
    if err == kAXErrorAPIDisabled:
        return False
    return None


def ax_works(m=None):
    """Skutečná zkouška Zpřístupnění: zeptá se Docku (běží vždy) na jeho roli.  Bez oprávnění macOS vrátí
    kAXErrorAPIDisabled.  → True / False / None (nejde poznat)."""
    if not IS_MAC:
        return None
    if _ax_ok_cache[0] and time.monotonic() - _ax_ok_cache[0] < 600:
        return True
    try:
        m = m or _Mac.get()
        pid = 0
        r = subprocess.run(["pgrep", "-x", "Dock"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.split():
            pid = int(r.stdout.split()[0])
        if not pid:
            return None
        el = m.ax.AXUIElementCreateApplication(pid)
        if not el:
            return None
        out = ctypes.c_void_p()
        try:
            err = m.ax.AXUIElementCopyAttributeValue(el, m.cfstr("AXRole"), ctypes.byref(out))
        finally:
            m.release(out.value if out.value else None, el)
        v = ax_verdict(err)
        if v:
            _ax_ok_cache[0] = time.monotonic()
        return v
    except Exception:
        return None


# vlastníci oken, jejichž názvy jsou vidět i BEZ Záznamu obrazovky (systémová okna) – nepočítají se jako důkaz
_SYS_OWNERS = ("window server", "dock", "control center", "systemuiserver", "spotlight", "notification center",
               "notificationcenter", "wallpaper", "windowmanager", "tapeta", "loginwindow", "textinputmenuagent", "screencaptureui")
_screen_ok_cache = [0.0]


def visible_foreign_titles(wins, own_pids=()):
    """Čistá funkce: názvy cizích oken z CGWindowListCopyWindowInfo.  Bez Záznamu obrazovky je macOS prázdné vrací
    u všech aplikací kromě vlastních a pár systémových – takže alespoň jeden název = oprávnění ve skutečnosti JE."""
    own = set(own_pids or ()) | {os.getpid(), os.getppid()}
    return [w["title"] for w in wins if w.get("title") and w.get("pid") not in own
            and (w.get("owner") or "").strip().lower() not in _SYS_OWNERS
            and "python" not in (w.get("owner") or "").lower()]          # okna tvora (overlay) se nepočítají


def screen_works(m=None):
    """True = snímky reálně fungují (cizí okna mají čitelné názvy), None = nejde poznat.  Kladný výsledek se drží
    10 min, ať se seznam oken nečte pořád."""
    if not IS_MAC:
        return None
    if time.monotonic() - _screen_ok_cache[0] < 600 and _screen_ok_cache[0]:
        return True
    try:
        m = m or _Mac.get()
        k = m.k
        arr = m.cg.CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, 0)
        if not arr:
            return None
        wins = []
        try:
            for i in range(m.cf.CFArrayGetCount(arr)):
                d = m.cf.CFArrayGetValueAtIndex(arr, i)
                wins.append({"pid": int(m.dict_num(d, k["kCGWindowOwnerPID"]) or 0),
                             "owner": m.dict_str(d, k["kCGWindowOwnerName"]) or "",
                             "title": m.dict_str(d, k["kCGWindowName"]) or ""})
        finally:
            m.release(arr)
        if visible_foreign_titles(wins):
            _screen_ok_cache[0] = time.monotonic()
            return True
    except Exception:
        pass
    return None


def listen_access():
    """„Sledování vstupu“ (poslech klávesnice) bez dotazu: True/False, None = nejde zjistit."""
    if not IS_MAC:
        return None
    try:
        m = _Mac.get()
        f = getattr(m.cg, "CGPreflightListenEventAccess", None)
        return bool(f()) if f else None
    except Exception:
        return None


def permission_problems(need_screen=True, need_control=True):
    """Seznam českých návodů, co chybí (prázdný = vše v pořádku)."""
    if not IS_MAC:
        return ["Ovládání plochy funguje jen na macOS."]
    st = permission_status()
    probs = []
    if need_screen and st.get("screen") is False:
        probs.append(permission_text("screen"))
    if need_control and st.get("accessibility") is False:
        probs.append(permission_text("accessibility"))
    return probs


def request_permissions(screen=True, control=True, open_settings=True):
    """Vyvolá systémové dotazy (jednou za život aplikace) a otevře příslušné panely Nastavení.
    Vrací permission_status() po dotazu."""
    if not IS_MAC:
        return permission_status()
    m = _Mac.get()
    st = permission_status()
    if screen and not st["screen"]:
        f = getattr(m.cg, "CGRequestScreenCaptureAccess", None)
        if f:
            f()
        if open_settings:
            open_privacy_pane("screen")
    if control and not st["accessibility"]:
        if m.kAXTrustedCheckOptionPrompt and m.kCFBooleanTrue and m.key_cb:
            keys = (ctypes.c_void_p * 1)(m.kAXTrustedCheckOptionPrompt)
            vals = (ctypes.c_void_p * 1)(m.kCFBooleanTrue)
            d = m.cf.CFDictionaryCreate(None, keys, vals, 1, m.key_cb, m.val_cb)
            try:
                m.ax.AXIsProcessTrustedWithOptions(d)
            finally:
                m.release(d)
        if open_settings:
            open_privacy_pane("accessibility")
    return permission_status()


def open_privacy_pane(kind):
    if not IS_MAC:
        return False
    url = SCREEN_RECORDING_URL if kind == "screen" else ACCESSIBILITY_URL
    try:
        return subprocess.run(["open", url], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


# ============================================================ plocha
# ---------------- popisky tlačítek souhlasových a vyskakovacích oken (čisté funkce – testovatelné)
CONSENT_ACCEPT = ("přijmout vše", "přijmout všechny", "přijmout všechna", "povolit vše", "povolit všechny",
                  "souhlasím se vším", "přijmout a zavřít", "souhlasím a pokračovat", "rozumím a přijímám",
                  "rozumím a souhlasím", "souhlasím", "souhlas", "souhlasit", "přijmout", "souhlas a zavřít", "rozumím", "accept all",
                  "allow all", "accept and continue", "i agree", "agree", "accept", "ok, rozumím")
CONSENT_REJECT = ("odmítnout vše", "odmítnout", "nesouhlasím", "pouze nezbytné", "jen nezbytné", "reject all",
                  "reject", "decline all", "decline")
POPUP_CLOSE = ("ne, děkuji", "ne děkuji", "nemám zájem", "zavřít", "zavřít okno", "close", "×", "✕", "✖",
               "rozumím", "beru na vědomí", "později", "teď ne", "no thanks", "dismiss")


def _label(t):
    return " ".join(str(t or "").split()).lower().strip(" .!")


def _rank(t, words):
    t = _label(t)
    if not t:
        return None
    for i, w in enumerate(words):
        if t == w or (len(t) < 34 and len(w) > 3 and t.startswith(w + " ")):
            return i
    return None


def consent_rank(t):
    """Popisek tlačítka → pořadí (menší = lepší) pro souhlasové okno, nebo None.  Přijmout má přednost."""
    r = _rank(t, CONSENT_ACCEPT)
    if r is not None:
        return r
    r = _rank(t, CONSENT_REJECT)
    return None if r is None else 100 + r


def popup_rank(t):
    """Popisek → pořadí pro zavření vyskakovacího okna (newsletter, sleva, dárky, oznámení), nebo None."""
    return _rank(t, POPUP_CLOSE)


class MacDesktop:
    """Skutečná plocha macOS. Všechny souřadnice v bodech (top-left hlavního displeje)."""

    AX_FIELDS = (("role", "AXRole"), ("subrole", "AXSubrole"), ("title", "AXTitle"),
                 ("description", "AXDescription"), ("value", "AXValue"), ("help", "AXHelp"),
                 ("placeholder", "AXPlaceholderValue"), ("identifier", "AXIdentifier"),
                 ("role_description", "AXRoleDescription"), ("dom_id", "AXDOMIdentifier"))

    def __init__(self, own_pids=(), creature_window_ids=(), type_delay=0.008, lines_per_click=3):
        self.m = _Mac.get()
        self.own_pids = set(int(p) for p in own_pids if p)
        self.creature_window_ids = set(int(w) for w in creature_window_ids if w)
        self.type_delay = type_delay
        self.lines_per_click = lines_per_click
        self._left_down = False
        self._layout = None
        self._bundle_cache = {}
        self._ax_enabled = set()
        self._ax_err = 0
        try:     # časový limit AX volání pro celý proces (zaseknutá aplikace nesmí tvora zdržet o 6 s na volání)
            sw = self.m.ax.AXUIElementCreateSystemWide()
            if sw:
                self.m.ax.AXUIElementSetMessagingTimeout(sw, ctypes.c_float(0.5))
                self.m.release(sw)
        except Exception:
            pass

    # ---------------- obrazovka
    def screen_size(self):
        r = self.m.cg.CGDisplayBounds(self.m.cg.CGMainDisplayID())
        return float(r.w), float(r.h)

    def displeje(self):
        """Aktivní displeje jako [souradnice.Displej] (globální body, backing scale). Viz displeje()."""
        return displeje(self.m)

    def permission_problems(self, need_screen=True, need_control=True):
        return permission_problems(need_screen, need_control)

    def windows(self):
        """Okna na obrazovce odpředu dozadu: [{id, pid, layer, alpha, bounds(x,y,w,h), owner, title}]."""
        m, k = self.m, self.m.k
        arr = m.cg.CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, 0)
        out = []
        if not arr:
            return out
        try:
            for i in range(m.cf.CFArrayGetCount(arr)):
                d = m.cf.CFArrayGetValueAtIndex(arr, i)
                r = CGRect()
                bd = m.cf.CFDictionaryGetValue(d, k["kCGWindowBounds"]) if k["kCGWindowBounds"] else None
                ok = bool(bd) and m.cg.CGRectMakeWithDictionaryRepresentation(bd, ctypes.byref(r))
                alpha = m.dict_num(d, k["kCGWindowAlpha"], double=True)
                out.append({
                    "id": int(m.dict_num(d, k["kCGWindowNumber"]) or 0),
                    "pid": int(m.dict_num(d, k["kCGWindowOwnerPID"]) or 0),
                    "layer": int(m.dict_num(d, k["kCGWindowLayer"]) or 0),
                    "alpha": 1.0 if alpha is None else float(alpha),
                    "bounds": (r.x, r.y, r.w, r.h) if ok else None,
                    "owner": m.dict_str(d, k["kCGWindowOwnerName"]) or "",
                    "title": m.dict_str(d, k["kCGWindowName"]) or "",
                })
        finally:
            m.release(arr)
        return out

    def _is_creature(self, w):
        return w["id"] in self.creature_window_ids or (w["pid"] in self.own_pids and w["layer"] >= CREATURE_LAYER)

    def _capture(self, rect=None, best=False):
        """CGImageRef (bez okna tvora) nebo None."""
        m = self.m
        if rect is None:
            r = m.cg.CGDisplayBounds(m.cg.CGMainDisplayID())
            rect = (r.x, r.y, r.w, r.h)
        cr = CGRect(*rect)
        opt = kCGWindowImageBestResolution if best else kCGWindowImageNominalResolution
        img = None
        if (self.own_pids or self.creature_window_ids) and getattr(m.cg, "CGWindowListCreateImageFromArray", None):
            ids = [w["id"] for w in self.windows() if w["id"] and not self._is_creature(w)]
            if ids:
                vals = (ctypes.c_void_p * len(ids))(*ids)
                arr = m.cf.CFArrayCreate(None, vals, len(ids), None)      # pole CGWindowID (bez CF callbacků)
                try:
                    img = m.cg.CGWindowListCreateImageFromArray(cr, arr, opt)
                finally:
                    m.release(arr)
        if not img and getattr(m.cg, "CGWindowListCreateImage", None):
            img = m.cg.CGWindowListCreateImage(cr, kCGWindowListOptionOnScreenOnly, 0, opt)
        if img and (m.cg.CGImageGetWidth(img) == 0 or m.cg.CGImageGetHeight(img) == 0):
            m.release(img)
            img = None
        return img

    def _png(self, img, w, h):
        """CGImage → PNG w×h (vysoká kvalita převzorkování)."""
        m = self.m
        cs = m.cg.CGColorSpaceCreateDeviceRGB()
        ctx = m.cg.CGBitmapContextCreate(None, int(w), int(h), 8, 0, cs, 5)    # RGBX, bez alfy
        out = data = dest = None
        try:
            if not ctx:
                raise DesktopError("Nepodařilo se připravit obrázek.")
            m.cg.CGContextSetInterpolationQuality(ctx, 3)
            m.cg.CGContextDrawImage(ctx, CGRect(0, 0, int(w), int(h)), img)
            out = m.cg.CGBitmapContextCreateImage(ctx)
            data = m.cf.CFDataCreateMutable(None, 0)
            dest = m.iio.CGImageDestinationCreateWithData(data, m.cfstr("public.png"), 1, None) if data else None
            if not out or not dest:                  # NULL do ImageIO = pád celého procesu
                raise DesktopError("PNG se nepodařilo připravit.")
            m.iio.CGImageDestinationAddImage(dest, out, None)
            if not m.iio.CGImageDestinationFinalize(dest):
                raise DesktopError("PNG se nepodařilo zakódovat.")
            return ctypes.string_at(m.cf.CFDataGetBytePtr(data), m.cf.CFDataGetLength(data))
        finally:
            m.release(dest, data, out, ctx, cs)

    def _image_from_png(self, png):
        m = self.m
        data = m.cf.CFDataCreate(None, png, len(png))
        src = m.iio.CGImageSourceCreateWithData(data, None)
        try:
            return m.iio.CGImageSourceCreateImageAtIndex(src, 0, None) if src else None
        finally:
            m.release(src, data)

    def _screencapture(self, w, h, rect=None):
        """Záloha: `screencapture -x -C` (+ převzorkování CG, případně `sips`)."""
        fd, path = tempfile.mkstemp(suffix=".png", prefix="tvor-")
        os.close(fd)
        try:
            cmd = ["screencapture", "-x", "-t", "png"]
            if rect:
                cmd += ["-R", "%d,%d,%d,%d" % tuple(int(round(v)) for v in rect)]
            else:
                cmd += ["-C", "-m"]
            r = subprocess.run(cmd + [path], capture_output=True, timeout=20)
            if r.returncode != 0 or not os.path.getsize(path):
                raise DesktopError("screencapture selhal: " + (r.stderr or b"").decode("utf-8", "replace")[:200])
            with open(path, "rb") as f:
                raw = f.read()
            img = None
            try:
                img = self._image_from_png(raw)
                if img:
                    return self._png(img, w, h)
            except DesktopError:
                pass
            finally:
                self.m.release(img)
            if shutil.which("sips"):
                subprocess.run(["sips", "-z", str(int(h)), str(int(w)), path], capture_output=True, timeout=20)
                with open(path, "rb") as f:
                    return f.read()
            raise DesktopError("Snímek nejde zmenšit.")
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _require_screen(self):
        f = getattr(self.m.cg, "CGPreflightScreenCaptureAccess", None)
        if f and not f() and not screen_works(self.m):
            raise PermissionMissing("screen", permission_text("screen"))

    def screenshot(self, width, height, rect=None):
        """PNG celé hlavní obrazovky zmenšené na width×height (bez okna tvora, je-li to možné).
        rect = (x, y, w, h) v globálních bodech → snímek jen této oblasti (jiný displej, TVOR_VICE_DISPLEJU)."""
        self._require_screen()
        img = None
        try:
            img = self._capture(rect)
        except Exception:
            img = None
        if img:
            try:
                return self._png(img, width, height)
            finally:
                self.m.release(img)
        return self._screencapture(width, height, rect=rect)

    def zoom(self, x0, y0, x1, y1, width, height):
        """PNG výřezu (body) v plném rozlišení, převzorkovaný na width×height."""
        self._require_screen()
        rect = (min(x0, x1), min(y0, y1), max(1.0, abs(x1 - x0)), max(1.0, abs(y1 - y0)))
        img = None
        try:
            img = self._capture(rect, best=True)
        except Exception:
            img = None
        if img:
            try:
                return self._png(img, width, height)
            finally:
                self.m.release(img)
        return self._screencapture(width, height, rect=rect)

    # ---------------- aplikace a prvky (Accessibility)
    def _ax_copy(self, el, attr):
        out = ctypes.c_void_p()
        err = self.m.ax.AXUIElementCopyAttributeValue(el, self.m.cfstr(attr), ctypes.byref(out))
        self._ax_err = err
        return out.value if err == 0 and out.value else None

    def _ax_str(self, el, attr):
        v = self._ax_copy(el, attr)
        try:
            return self.m.to_str(v)
        finally:
            self.m.release(v)

    def _ax_pid(self, el):
        pid = ctypes.c_int32()
        return int(pid.value) if self.m.ax.AXUIElementGetPid(el, ctypes.byref(pid)) == 0 else None

    def _ax_info(self, el, parent=True):
        info = {}
        for k, attr in self.AX_FIELDS:
            v = self._ax_str(el, attr)
            if v:
                info[k] = v[:300]
            elif self._ax_err == AX_ERR_TIMEOUT:     # aplikace neodpovídá → dál se neptat
                parent = False
                break
        info["pid"] = self._ax_pid(el)
        if parent:
            p = self._ax_copy(el, "AXParent")
            if p:
                try:
                    pi = self._ax_info(p, parent=False)
                finally:
                    self.m.release(p)
                label = pi.get("title") or pi.get("description") or pi.get("value")
                if label:
                    info["parent_title"] = label
                if pi.get("role"):
                    info["parent_role"] = pi["role"]
        return info

    def _app_element(self, pid):
        el = self.m.ax.AXUIElementCreateApplication(int(pid))
        if el:
            self.m.ax.AXUIElementSetMessagingTimeout(el, ctypes.c_float(0.5))
            if pid not in self._ax_enabled and self.m.kCFBooleanTrue:
                # Chromium/Electron postaví strom přístupnosti až na požádání (kvůli poli pro hesla apod.)
                self.m.ax.AXUIElementSetAttributeValue(el, self.m.cfstr("AXManualAccessibility"),
                                                       self.m.kCFBooleanTrue)
                self._ax_enabled.add(pid)
        return el

    # ---------------- vyskakovací okna: co je to za dialog a jaká má tlačítka
    DIALOG_SUBROLES = ("AXDialog", "AXSystemDialog", "AXFloatingWindow", "AXSystemFloatingWindow")

    def dialog_info(self, max_nodes=500):
        """Vyskočilo v aplikaci v popředí okno/dialog (list, upozornění, „Uložit změny?“)?  → {"app", "title",
        "text": [...], "buttons": [...]} | None.  Jen čte strom přístupnosti, nic nemačká."""
        front = self.frontmost_app()
        if not front or not front.get("pid"):
            return None
        app = self._app_element(front["pid"])
        if not app:
            return None
        win = self._ax_copy(app, "AXFocusedWindow")
        keep = []
        try:
            if not win:
                return None
            target = None
            sub = self._ax_str(win, "AXSubrole") or ""
            if sub in self.DIALOG_SUBROLES or (self._ax_str(win, "AXRole") or "") == "AXSheet":
                target = win
            kids = self._ax_copy(win, "AXChildren")
            if kids:
                keep.append(kids)
                for i in range(self.m.cf.CFArrayGetCount(kids)):
                    k = self.m.cf.CFArrayGetValueAtIndex(kids, i)
                    if self._ax_str(k, "AXRole") == "AXSheet":
                        target = k                     # list (sheet) přes okno má přednost
                        break
            if target is None:
                return None
            texts, buttons, seen = [], [], [0]

            def walk(el, depth):
                if seen[0] > max_nodes or depth > 12:
                    return
                seen[0] += 1
                role = self._ax_str(el, "AXRole") or ""
                if role == "AXStaticText":
                    v = " ".join((self._ax_str(el, "AXValue") or "").split())
                    if v and len(texts) < 6:
                        texts.append(v[:200])
                elif role in ("AXButton", "AXPopUpButton", "AXCheckBox"):
                    t = " ".join((self._ax_str(el, "AXTitle") or self._ax_str(el, "AXDescription") or "").split())
                    if t and len(buttons) < 10:
                        buttons.append(t[:60])
                    return
                ch = self._ax_copy(el, "AXChildren")
                if ch:
                    keep.append(ch)
                    for i in range(self.m.cf.CFArrayGetCount(ch)):
                        walk(self.m.cf.CFArrayGetValueAtIndex(ch, i), depth + 1)

            walk(target, 0)
            if not texts and not buttons:
                return None
            return {"app": front.get("name"), "title": (self._ax_str(win, "AXTitle") or "")[:120],
                    "text": texts, "buttons": buttons}
        finally:
            self.m.release(*keep)
            self.m.release(win, app)

    # ---------------- cookie / souhlasová a vyskakovací okna bez JavaScriptu (Safari bez „JavaScript z Apple Events“)
    CONSENT_ACCEPT = CONSENT_ACCEPT
    CONSENT_REJECT = CONSENT_REJECT

    def press_consent_button(self, pid, window_title=None, max_nodes=6000, deadline_s=4.0):
        """Najde ve stromu přístupnosti okna aplikace (pid) tlačítko souhlasového okna (přijmout vše, jinak
        odmítnout) a stiskne ho (AXPress) – bez myši a bez JavaScriptu.  → popisek tlačítka, nebo None."""
        return self.press_button(pid, consent_rank, window_title, max_nodes, deadline_s)

    def press_popup_close(self, pid, window_title, max_nodes=6000, deadline_s=2.0):
        """Vyskakovací okno (newsletter, sleva, „Ne, děkuji“, ×, „Rozumím“): zavře ho tlačítkem ve stromu
        přístupnosti.  Jen v okně s titulkem window_title (tvorovo okno) – majitelova okna nechá být."""
        if not window_title:
            return None
        return self.press_button(pid, popup_rank, window_title, max_nodes, deadline_s, strict_title=True)

    def press_button(self, pid, rank_fn, window_title=None, max_nodes=6000, deadline_s=4.0, strict_title=False):
        """Projde strom přístupnosti a stiskne tlačítko / odkaz s nejlepším pořadím rank_fn(popisek) (None =
        nehodí se).  Popisek = AXTitle, AXDescription, AXValue, jinak text uvnitř (webová tlačítka v Safari).
        Okno s titulkem window_title má přednost; strict_title = jiná okna vůbec."""
        import time as _t
        app = self._app_element(pid)
        if not app:
            return None
        end = _t.monotonic() + deadline_s
        best = [None, None, None]                      # pořadí, prvek, popisek
        keep = []                                      # pole dětí uvolníme až na konci
        seen = [0]

        def inner_text(el, depth=0):
            if depth > 3:
                return ""
            for attr in ("AXValue", "AXTitle", "AXDescription"):
                t = self._ax_str(el, attr)
                if t and t.strip():
                    return t
            kids = self._ax_copy(el, "AXChildren")
            if not kids:
                return ""
            keep.append(kids)
            for i in range(min(self.m.cf.CFArrayGetCount(kids), 4)):
                t = inner_text(self.m.cf.CFArrayGetValueAtIndex(kids, i), depth + 1)
                if t:
                    return t
            return ""

        def walk(el, depth):
            if seen[0] > max_nodes or depth > 80 or _t.monotonic() > end:
                return
            seen[0] += 1
            if self._ax_str(el, "AXRole") in ("AXButton", "AXLink"):
                t = inner_text(el)
                r = rank_fn(t)
                if r is not None and (best[0] is None or r < best[0]):
                    best[:] = [r, el, " ".join(t.split()).lower()]
                return
            kids = self._ax_copy(el, "AXChildren")
            if not kids:
                return
            keep.append(kids)
            for i in range(self.m.cf.CFArrayGetCount(kids)):
                walk(self.m.cf.CFArrayGetValueAtIndex(kids, i), depth + 1)

        wins = self._ax_copy(app, "AXWindows")
        try:
            if wins:
                n = self.m.cf.CFArrayGetCount(wins)
                title = lambda i: (self._ax_str(self.m.cf.CFArrayGetValueAtIndex(wins, i), "AXTitle") or "").strip()
                order = list(range(n))
                if window_title:                       # tvorovo okno napřed (podle titulku stránky)
                    mine = [i for i in order if title(i) == window_title.strip()]
                    order = mine if strict_title else mine + [i for i in order if i not in mine]
                for i in order[:3]:
                    walk(self.m.cf.CFArrayGetValueAtIndex(wins, i), 0)
                    if best[1] is not None:
                        break
            if best[1] is None:
                return None
            ok = self.m.ax.AXUIElementPerformAction(best[1], self.m.cfstr("AXPress")) == 0
            return best[2] if ok else None
        finally:
            self.m.release(*keep)
            self.m.release(wins, app)

    def app_info(self, pid):
        """pid → {"name", "bundle_id", "pid"} (NSRunningApplication, jinak Info.plist z cesty procesu)."""
        if not pid:
            return None
        pid = int(pid)
        if pid in self._bundle_cache:
            return dict(self._bundle_cache[pid])
        info = None
        try:
            from AppKit import NSRunningApplication      # volitelné (pyobjc-framework-Cocoa)
            ra = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if ra is not None:
                info = {"name": str(ra.localizedName() or ""), "bundle_id": str(ra.bundleIdentifier() or ""),
                        "pid": pid}
        except Exception:
            info = None
        if not info or not info["name"]:
            try:
                path = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True,
                                      timeout=3).stdout.strip()
            except Exception:
                path = ""
            name, bid = os.path.basename(path), ""
            mm = re.search(r"^(.*?/([^/]+)\.app)/", path)
            if mm:
                name = mm.group(2)
                try:
                    with open(os.path.join(mm.group(1), "Contents", "Info.plist"), "rb") as f:
                        pl = plistlib.load(f)
                    bid = str(pl.get("CFBundleIdentifier") or "")
                    name = str(pl.get("CFBundleDisplayName") or pl.get("CFBundleName") or name)
                except Exception:
                    pass
            info = {"name": name, "bundle_id": bid, "pid": pid} if name else None
        if info:
            if len(self._bundle_cache) > 200:
                self._bundle_cache.clear()
            self._bundle_cache[pid] = dict(info)
        return info

    def frontmost_app(self):
        """Aplikace v popředí (s fokusem klávesnice) → {"name", "bundle_id", "pid"} | None."""
        sw = self.m.ax.AXUIElementCreateSystemWide()
        try:
            self.m.ax.AXUIElementSetMessagingTimeout(sw, ctypes.c_float(0.5))
            app = self._ax_copy(sw, "AXFocusedApplication")
            if app:
                try:
                    pid = self._ax_pid(app)
                finally:
                    self.m.release(app)
                if pid:
                    info = self.app_info(pid)
                    if info:
                        return info
        finally:
            self.m.release(sw)
        try:                                              # bez Zpřístupnění: NSWorkspace / lsappinfo
            from AppKit import NSWorkspace
            if threading.current_thread() is threading.main_thread():
                from Foundation import NSDate, NSRunLoop
                NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.01))
            fa = NSWorkspace.sharedWorkspace().frontmostApplication()
            if fa is not None:
                return {"name": str(fa.localizedName() or ""), "bundle_id": str(fa.bundleIdentifier() or ""),
                        "pid": int(fa.processIdentifier())}
        except Exception:
            pass
        try:
            asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=3).stdout.strip()
            out = subprocess.run(["lsappinfo", "info", "-only", "name", "-only", "bundleid", "-only", "pid", asn],
                                 capture_output=True, text=True, timeout=3).stdout
            kv = dict(re.findall(r'"([^"]+)"\s*=\s*"?([^"\n]*)"?', out))
            name = kv.get("LSDisplayName") or kv.get("name") or ""
            if name:
                return {"name": name, "bundle_id": kv.get("CFBundleIdentifier", ""),
                        "pid": int(kv["pid"]) if kv.get("pid", "").isdigit() else None}
        except Exception:
            pass
        return None

    def window_at(self, x, y):
        """Nejvrchnější okno v bodě (průklepné okno tvora se přeskočí)."""
        for w in self.windows():
            b = w["bounds"]
            if not b or w["alpha"] <= 0.01 or self._is_creature(w) or w["layer"] >= 1000:
                continue
            if b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]:
                return w
        return None

    def ax_pid_at(self, x, y):
        """PID aplikace, která by v bodě opravdu dostala klik (hit-test přístupnosti, ne seznam oken) | None.
        Seznam oken (window_at) vidí i průhledná celoobrazovková okna Docku / Oznamovacího centra, kterými
        klik ve skutečnosti propadne do okna pod nimi."""
        sw = self.m.ax.AXUIElementCreateSystemWide()
        if not sw:
            return None
        out = ctypes.c_void_p()
        try:
            self.m.ax.AXUIElementSetMessagingTimeout(sw, ctypes.c_float(0.5))
            if self.m.ax.AXUIElementCopyElementAtPosition(sw, ctypes.c_float(x), ctypes.c_float(y),
                                                          ctypes.byref(out)) != 0 or not out.value:
                return None
            try:
                return self._ax_pid(out.value)
            finally:
                self.m.release(out.value)
        finally:
            self.m.release(sw)

    def app_at(self, x, y):
        """Aplikace, které patří okno v bodě → {"name", "bundle_id", "pid", "window_title", "own"} | None."""
        w = self.window_at(x, y)
        if not w:
            return None
        if w["layer"] > 0:
            # Průhledná celoobrazovková okna Docku / Oznamovacího centra: klik jimi propadne → kam opravdu půjde.
            try:
                hit = self.ax_pid_at(x, y)
            except Exception:
                hit = None
            if hit and hit != w["pid"]:
                for w2 in self.windows():
                    b = w2["bounds"]
                    if (w2["pid"] == hit and b and w2["layer"] == 0 and w2["alpha"] > 0.01
                            and b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]):
                        w = w2
                        break
        info = self.app_info(w["pid"]) or {"name": w["owner"], "bundle_id": "", "pid": w["pid"]}
        info = dict(info)
        info["window_title"] = w.get("title") or ""
        info["own"] = w["pid"] in self.own_pids
        return info

    ACTIONABLE = ("AXButton", "AXLink", "AXTextField", "AXTextArea", "AXSearchField", "AXCheckBox",
                  "AXRadioButton", "AXPopUpButton", "AXComboBox", "AXMenuItem", "AXMenuButton", "AXTab",
                  "AXDisclosureTriangle", "AXSlider", "AXIncrementor", "AXMenuBarItem", "AXDockItem", "AXCell",
                  "AXRow", "AXImage")

    def _ax_frame(self, el):
        """(x, y, w, h) prvku v bodech obrazovky | None."""
        pos, size = self._ax_copy(el, "AXPosition"), self._ax_copy(el, "AXSize")
        try:
            if not pos or not size:
                return None
            p, z = CGPoint(), CGPoint()                    # CGSize má stejné rozložení jako CGPoint
            if (self.m.ax.AXValueGetValue(pos, 1, ctypes.byref(p)) and
                    self.m.ax.AXValueGetValue(size, 2, ctypes.byref(z)) and z.x > 0 and z.y > 0):
                return p.x, p.y, z.x, z.y
            return None
        finally:
            self.m.release(pos, size)

    def _actionable_el(self, root, x, y):
        """Prvek v bodě, nebo jeho nejbližší rodič, na který jde kliknout → (info, rámeček) | None."""
        out = ctypes.c_void_p()
        if self.m.ax.AXUIElementCopyElementAtPosition(root, ctypes.c_float(x), ctypes.c_float(y),
                                                      ctypes.byref(out)) != 0 or not out.value:
            return None
        el, hold = out.value, [out.value]
        try:
            for _ in range(4):                              # text uvnitř tlačítka/odkazu → tlačítko/odkaz
                role = self._ax_str(el, "AXRole") or ""
                if role in self.ACTIONABLE and role != "AXImage":
                    fr = self._ax_frame(el)
                    if fr and fr[2] * fr[3] < 400 * 300:     # ne celé okno / obrovská plocha
                        return self._ax_info(el, parent=False), fr
                    return None
                p = self._ax_copy(el, "AXParent")
                if not p:
                    return None
                hold.append(p)
                el = p
            return None
        finally:
            self.m.release(*hold)

    AX_STISK = ("AXButton", "AXMenuItem", "AXMenuBarItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
                "AXMenuButton", "AXLink", "AXDisclosureTriangle", "AXTab")

    def ax_press_at(self, x, y):
        """Klik BEZ MYŠI: prvek v bodě (nebo jeho rodič) je tlačítko / položka menu / zaškrtávátko… → stiskne ho
        přes Zpřístupnění (AXPress).  Kurzor majitele se nehne.  → popisek (str) | None (tohle nejde, klikni myší)."""
        w = self.window_at(x, y)
        root = self._app_element(w["pid"]) if w else None
        if not root:
            return None
        out = ctypes.c_void_p()
        try:
            if self.m.ax.AXUIElementCopyElementAtPosition(root, ctypes.c_float(x), ctypes.c_float(y),
                                                          ctypes.byref(out)) != 0 or not out.value:
                return None
            el, hold = out.value, [out.value]
            try:
                for _ in range(4):
                    role = self._ax_str(el, "AXRole") or ""
                    if role in self.AX_STISK:
                        lab = (self._ax_str(el, "AXTitle") or self._ax_str(el, "AXDescription")
                               or self._ax_str(el, "AXValue") or role[2:])
                        if self.m.ax.AXUIElementPerformAction(el, self.m.cfstr("AXPress")) == 0:
                            return " ".join(str(lab).split())[:80] or role[2:]
                        return None
                    if role in ("AXWindow", "AXApplication", "AXWebArea", "AXScrollArea"):
                        return None
                    p = self._ax_copy(el, "AXParent")
                    if not p:
                        return None
                    hold.append(p)
                    el = p
                return None
            finally:
                self.m.release(*hold)
        finally:
            self.m.release(root)

    def snap_to_control(self, x, y, radius=14.0):
        """Klik „vedle“: když v (x, y) není tlačítko/odkaz/pole, ale kousek vedle ano, vrátí střed toho prvku.
        → (x, y, info | None, posun v bodech); info["frame"] = rámeček prvku (x, y, w, h v bodech).
        Bez Zpřístupnění vrací bod beze změny."""
        w = self.window_at(x, y)
        root = self._app_element(w["pid"]) if w else None
        if not root:
            return x, y, None, 0.0
        try:
            hit = self._actionable_el(root, x, y)
            if hit:
                info, fr = hit
                info["frame"] = tuple(float(v) for v in fr)  # rámeček prvku (body) – tvor ho před klikem zvýrazní
                return x, y, info, 0.0                      # trefa – střed nevnucujeme (pole s textem apod.)
            for r in (radius / 3.0, 2 * radius / 3.0, radius):
                for k in range(8):
                    a = k * math.pi / 4.0
                    px, py = x + r * math.cos(a), y + r * math.sin(a)
                    hit = self._actionable_el(root, px, py)
                    if hit:
                        info, (fx, fy, fw, fh) = hit
                        info["frame"] = (float(fx), float(fy), float(fw), float(fh))
                        cx, cy = fx + fw / 2.0, fy + fh / 2.0
                        return cx, cy, info, math.hypot(cx - x, cy - y)
            return x, y, None, 0.0
        finally:
            self.m.release(root)

    def find_control(self, text, max_nodes=3000):
        """Tlačítko/odkaz/pole s popiskem `text` v okně aplikace v popředí (nejdřív přesná shoda, pak obsahuje)
        → {"x", "y", "role", "label"} (střed v bodech) | None."""
        want = " ".join(str(text or "").split()).lower()
        front = self.frontmost_app()
        if not want or not front or not front.get("pid"):
            return None
        app = self._app_element(front["pid"])
        win = self._ax_copy(app, "AXFocusedWindow") if app else None
        keep, best, seen = [], [None, None], [0]

        def label(el):
            for attr in ("AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXHelp"):
                t = self._ax_str(el, attr)
                if t and t.strip():
                    return " ".join(t.split())
            return ""

        def walk(el, depth):
            if seen[0] > max_nodes or depth > 40 or best[0] is not None:
                return
            seen[0] += 1
            role = self._ax_str(el, "AXRole") or ""
            if role in self.ACTIONABLE:
                t = label(el)
                tl = t.lower()
                if tl == want or (want in tl and best[1] is None):
                    fr = self._ax_frame(el)
                    if fr:
                        hit = {"x": fr[0] + fr[2] / 2.0, "y": fr[1] + fr[3] / 2.0, "role": role, "label": t[:80]}
                        if tl == want:
                            best[0] = hit
                        else:
                            best[1] = hit
            ch = self._ax_copy(el, "AXChildren")
            if ch:
                keep.append(ch)
                for i in range(self.m.cf.CFArrayGetCount(ch)):
                    walk(self.m.cf.CFArrayGetValueAtIndex(ch, i), depth + 1)

        try:
            if win:
                walk(win, 0)
            return best[0] or best[1]
        finally:
            self.m.release(*keep)
            self.m.release(win, app)

    def element_at(self, x, y):
        """Prvek uživatelského rozhraní v bodě (role, popisky, rodič) | None."""
        w = self.window_at(x, y)
        root = self._app_element(w["pid"]) if w else self.m.ax.AXUIElementCreateSystemWide()
        if not root:
            return None
        out = ctypes.c_void_p()
        try:
            err = self.m.ax.AXUIElementCopyElementAtPosition(root, ctypes.c_float(x), ctypes.c_float(y),
                                                            ctypes.byref(out))
            if err != 0 or not out.value:
                return None
            try:
                return self._ax_info(out.value)
            finally:
                self.m.release(out.value)
        finally:
            self.m.release(root)

    def focused_element(self):
        sw = self.m.ax.AXUIElementCreateSystemWide()
        try:
            self.m.ax.AXUIElementSetMessagingTimeout(sw, ctypes.c_float(0.5))
            el = self._ax_copy(sw, "AXFocusedUIElement")
            if not el:
                return None
            try:
                return self._ax_info(el)
            finally:
                self.m.release(el)
        finally:
            self.m.release(sw)

    def window_title(self, pid=None):
        """Titulek hlavního okna aplikace (default: v popředí)."""
        if pid is None:
            fa = self.frontmost_app()
            pid = fa and fa.get("pid")
        if not pid:
            return ""
        app = self._app_element(pid)
        try:
            win = self._ax_copy(app, "AXFocusedWindow") or self._ax_copy(app, "AXMainWindow")
            if not win:
                return ""
            try:
                return self._ax_str(win, "AXTitle") or ""
            finally:
                self.m.release(win)
        finally:
            self.m.release(app)

    # ---------------- myš
    def _post(self, ev, flags=None):
        if not ev:
            raise DesktopError("Událost se nepodařilo vytvořit (chybí oprávnění Zpřístupnění?).")
        try:
            self.m.cg.CGEventSetIntegerValueField(ev, kCGEventSourceUserData, EVENT_TAG)
            if flags is not None:
                self.m.cg.CGEventSetFlags(ev, flags)
            self.m.cg.CGEventPost(kCGHIDEventTap, ev)
        finally:
            self.m.release(ev)

    def _mouse(self, etype, x, y, button=0, clicks=None, flags=0):
        ev = self.m.cg.CGEventCreateMouseEvent(None, etype, CGPoint(float(x), float(y)), button)
        if ev and clicks:
            self.m.cg.CGEventSetIntegerValueField(ev, kCGMouseEventClickState, int(clicks))
        self._post(ev, flags)

    def _require_control(self):
        if not self.m.ax.AXIsProcessTrusted() and not ax_works(self.m):
            raise PermissionMissing("accessibility", permission_text("accessibility"))

    def cursor_position(self):
        ev = self.m.cg.CGEventCreate(None)
        if not ev:                                    # CGEventGetLocation(NULL) by spadl
            raise DesktopError("Polohu kurzoru nejde zjistit.")
        try:
            p = self.m.cg.CGEventGetLocation(ev)
            return float(p.x), float(p.y)
        finally:
            self.m.release(ev)

    def move(self, x, y, glide=True, flags=0):
        """Kurzor jako ruka člověka: mírný oblouk, rozjezd a dobrzdění, 0,2–0,7 s podle vzdálenosti
        (žádné teleporty – majitel má vidět, kam Tvor jede).  S drženým tlačítkem jde o tažení."""
        self._require_control()
        etype = EV_LDRAG if self._left_down else EV_MOVED
        x0, y0 = self.cursor_position()
        dist = math.hypot(x - x0, y - y0)
        if not glide or dist < 3:
            self._mouse(etype, x, y, 0, flags=flags)
            return
        dur = min(0.7, max(0.2, 0.15 + dist / 2600.0)) * MYS_TEMPO
        steps = max(6, int(dur * 60))
        ohyb = min(60.0, dist * 0.08) * (1 if (int(x0 + y0) % 2) else -1)     # lehký oblouk, ne pravítko
        nx, ny = (-(y - y0) / dist, (x - x0) / dist)
        cx, cy = (x0 + x) / 2 + nx * ohyb, (y0 + y) / 2 + ny * ohyb
        t0 = time.monotonic()
        for i in range(1, steps):
            t = i / steps
            t = t * t * (3 - 2 * t)
            px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x
            py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y
            self._mouse(etype, px, py, 0, flags=flags)
            zbyva = t0 + dur * (i / steps) - time.monotonic()
            if zbyva > 0:
                time.sleep(zbyva)
        self._mouse(etype, x, y, 0, flags=flags)

    def click(self, x, y, button="left", count=1, mods=()):
        self._require_control()
        down, up, btn = BUTTONS[button]
        flags = mod_flags(mods)
        self.move(x, y, flags=flags)
        time.sleep(0.03)
        for i in range(1, max(1, int(count)) + 1):
            self._mouse(down, x, y, btn, clicks=i, flags=flags)
            time.sleep(0.025)
            self._mouse(up, x, y, btn, clicks=i, flags=flags)
            if i < count:
                time.sleep(0.07)

    def mouse_down(self, mods=()):
        self._require_control()
        x, y = self.cursor_position()
        self._mouse(EV_LDOWN, x, y, 0, clicks=1, flags=mod_flags(mods))
        self._left_down = True

    def mouse_up(self, mods=()):
        self._require_control()
        x, y = self.cursor_position()
        self._mouse(EV_LUP, x, y, 0, clicks=1, flags=mod_flags(mods))
        self._left_down = False

    def drag(self, x0, y0, x1, y1, mods=(), duration=0.5, stop=None):
        self._require_control()
        flags = mod_flags(mods)
        self.move(x0, y0, flags=flags)
        time.sleep(0.05)
        self._mouse(EV_LDOWN, x0, y0, 0, clicks=1, flags=flags)
        self._left_down = True
        try:
            time.sleep(0.15)                  # Finder & spol. potřebují chvilku, než tah začne
            dist = math.hypot(x1 - x0, y1 - y0)
            steps = max(10, min(60, int(dist / 12)))
            for i in range(1, steps + 1):
                if stop is not None and stop.is_set():
                    break
                t = i / steps
                t = t * t * (3 - 2 * t)
                self._mouse(EV_LDRAG, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 0, flags=flags)
                time.sleep(max(0.004, duration / steps))
            time.sleep(0.08)
        finally:
            x, y = x0, y0
            try:
                if stop is not None and stop.is_set():
                    # Stop uprostřed tažení: vrátit se na start a pustit tam – nic nespadne na náhodné místo
                    # (do složky, do koše v Docku…)
                    self._mouse(EV_LDRAG, x0, y0, 0, flags=flags)
                    time.sleep(0.05)
                else:
                    x, y = self.cursor_position()
            except Exception:
                pass
            self._mouse(EV_LUP, x, y, 0, clicks=1, flags=flags)
            self._left_down = False

    def scroll(self, x, y, direction, amount, mods=(), stop=None):
        """direction ∈ up/down/left/right, amount = počet „cvaknutí“ kolečka (každé = lines_per_click řádků)."""
        self._require_control()
        flags = mod_flags(mods)
        if x is not None and y is not None:
            self.move(x, y, flags=flags)
            time.sleep(0.03)
        lines = int(self.lines_per_click)
        dy = {"up": lines, "down": -lines}.get(direction, 0)
        dx = {"left": lines, "right": -lines}.get(direction, 0)
        if not dx and not dy:
            raise DesktopError(f"Neznámý směr skrolování: {direction}")
        for _ in range(max(1, min(int(amount), 50))):
            if stop is not None and stop.is_set():
                raise Stopped("Zastaveno.")
            ev = self.m.cg.CGEventCreateScrollWheelEvent2(None, kCGScrollEventUnitLine, 2, dy, dx, 0)
            self._post(ev, flags)
            time.sleep(0.03)

    # ---------------- klávesnice
    def _keymap(self):
        """Znak → (keycode, [mods]) podle AKTUÁLNÍHO rozložení (QWERTZ apod.) – jen pro klávesové zkratky
        (text se píše přes Unicode). Nejdřív vrstva s Cmd (tu macOS používá pro zkratky: na české klávesnici
        Cmd + klávesa „+“ = Cmd+1), pak bez modifikátorů; písmena a–z, číslice a interpunkce, bez numerické
        klávesnice. Co v rozložení není, řeší resolve_key() ANSI mapou.
        TIS se smí volat jen z hlavního vlákna (jinak macOS 14+ proces shodí) – mimo něj ANSI mapa."""
        if self._layout is not None:
            return self._layout
        if threading.current_thread() is not threading.main_thread():
            return None
        layout = {}
        try:
            carbon = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
            V = ctypes.c_void_p
            carbon.TISCopyCurrentKeyboardLayoutInputSource.restype = V
            carbon.TISGetInputSourceProperty.restype = V
            carbon.TISGetInputSourceProperty.argtypes = [V, V]
            carbon.LMGetKbdType.restype = ctypes.c_uint8
            carbon.UCKeyTranslate.restype = ctypes.c_int32
            carbon.UCKeyTranslate.argtypes = [V, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_uint32,
                                              ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_ulong,
                                              ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_uint16)]
            prop = ctypes.c_void_p.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData").value
            src = carbon.TISCopyCurrentKeyboardLayoutInputSource()
            try:
                data = carbon.TISGetInputSourceProperty(src, prop) if src else None
                if data:
                    ptr = self.m.cf.CFDataGetBytePtr(data)
                    kbd = carbon.LMGetKbdType()
                    # modifierKeyState = (EventModifiers >> 8): 1 = cmdKey, 0 = nic; akce 0 = kUCKeyActionDown,
                    # volba 1 = kUCKeyTranslateNoDeadKeysMask
                    for state in (1, 0):
                        for code in range(0, 128):
                            if 65 <= code <= 92 or code in (36, 48, 49, 51, 53):   # numerická kl., Return, Tab…
                                continue
                            dead = ctypes.c_uint32(0)
                            n = ctypes.c_ulong(0)
                            buf = (ctypes.c_uint16 * 4)()
                            if carbon.UCKeyTranslate(ptr, code, 0, state, kbd, 1, ctypes.byref(dead), 4,
                                                     ctypes.byref(n), buf) == 0 and n.value == 1:
                                ch = chr(buf[0])
                                if "!" <= ch <= "~" and not ("A" <= ch <= "Z") and ch not in layout:
                                    layout[ch] = (code, [])
            finally:
                self.m.release(src)
        except Exception:
            layout = {}
        letters = sum(1 for c in layout if "a" <= c <= "z")
        self._layout = layout if letters >= 20 else {}
        return self._layout

    def _key_event(self, code, down, flags, char=None):
        ev = self.m.cg.CGEventCreateKeyboardEvent(None, int(code), bool(down))
        if ev and char:
            units = char.encode("utf-16-le")
            arr = (ctypes.c_uint16 * (len(units) // 2)).from_buffer_copy(units)
            self.m.cg.CGEventKeyboardSetUnicodeString(ev, len(units) // 2, arr)
        self._post(ev, flags)

    def key(self, combo, repeat=1, stop=None):
        """Stiskne klávesu / kombinaci („super+c“, „Return“, „alt+Tab“) repeat-krát."""
        self._require_control()
        mods, key = parse_combo(combo)
        repeat = max(1, min(int(repeat or 1), 100))
        if len(key) == 1 and not set(mods) & {"cmd", "ctrl", "alt", "fn"}:
            # samotný znak (i s Shiftem) → napsat přes Unicode: funguje v každém rozložení (QWERTZ, …)
            ch = key.upper() if "shift" in mods and key.isalpha() else key
            return self.type_text(ch * repeat, stop=stop)
        res = resolve_key(key, self._keymap())
        if res is None:
            raise DesktopError(f"Neznámá klávesa „{key}“.")
        code, extra = res
        mods = sorted(set(mods) | set(extra), key=MOD_ORDER.index)
        # u zkratek s písmenem pošli i znak – aplikace pak poznají ⌘C i bez mapy rozložení
        char = key if (len(key) == 1 and key.isalnum()) else None
        for _ in range(repeat):
            if stop is not None and stop.is_set():
                raise Stopped("Zastaveno.")
            self._press(code, mods, char)
            time.sleep(0.03)

    def _press(self, code, mods, char=None, hold=0.0, stop=None, own_flag=0):
        flags = 0
        for m in mods:                       # modifikátory dolů
            flags |= MODIFIERS[m][1]
            self._key_event(MODIFIERS[m][0], True, flags)
        try:
            self._key_event(code, True, flags | own_flag, char)
            if hold > 0:
                end = time.monotonic() + hold
                while time.monotonic() < end:
                    if stop is not None and stop.is_set():
                        break
                    time.sleep(min(0.05, max(0.0, end - time.monotonic())))
            else:
                time.sleep(0.012)
            self._key_event(code, False, flags, char)
        finally:
            for m in reversed(mods):            # a zase nahoru (vždy – ať nezůstane „viset“ Cmd)
                flags &= ~MODIFIERS[m][1]
                self._key_event(MODIFIERS[m][0], False, flags)

    def hold_key(self, combo, duration, stop=None):
        self._require_control()
        mods, key = parse_combo(combo)
        res = resolve_key(key, self._keymap())
        if res is None:
            raise DesktopError(f"Neznámá klávesa „{key}“.")
        code, extra = res
        mods = sorted(set(mods) | set(extra), key=MOD_ORDER.index)
        own = 0
        if key in MODIFIERS:
            mods = [m for m in mods if m != key]
            own = MODIFIERS[key][1]
        self._press(code, mods, hold=max(0.0, min(float(duration), 300.0)), stop=stop, own_flag=own)

    def type_text(self, text, stop=None):
        """Napíše text znak po znaku přes Unicode (čeština, emoji…). \\n = Return, \\t = Tab."""
        self._require_control()
        text = unicodedata.normalize("NFC", str(text))
        for i, ch in enumerate(text):
            if stop is not None and stop.is_set():
                raise Stopped("Zastaveno při psaní.")
            if ch == "\r":
                continue
            if ch in "\n\t":
                self._press(SPECIAL_KEYCODES["return" if ch == "\n" else "tab"], [])
            else:
                code = SPECIAL_KEYCODES["space"] if ch == " " else 0
                self._key_event(code, True, 0, ch)
                self._key_event(code, False, 0, ch)
            time.sleep(self.type_delay)

    # ---------------- aplikace
    def activate(self, app):
        """Vrátí aplikaci do popředí (např. po dialogu „Smí tvor…?“, který mohl vzít fokus klávesnice)."""
        app = app or {}
        try:
            from AppKit import NSRunningApplication
            ra = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(app.get("pid") or 0))
            if ra is not None and ra.activateWithOptions_(1 << 1):     # NSApplicationActivateIgnoringOtherApps
                return True
        except Exception:
            pass
        cmd = ["open", "-b", app["bundle_id"]] if app.get("bundle_id") else (["open", "-a", app["name"]]
                                                                            if app.get("name") else None)
        if not cmd:
            return False
        try:
            return subprocess.run(cmd, capture_output=True, timeout=10).returncode == 0
        except Exception:
            return False

    def open_app(self, name):
        """Spustí/aktivuje aplikaci (open -a). Vrací None, nebo text chyby."""
        try:
            r = subprocess.run(["open", "-a", str(name)], capture_output=True, text=True, timeout=20)
            return None if r.returncode == 0 else (r.stderr or r.stdout or "open selhal").strip()[:300]
        except Exception as e:
            return str(e)[:300]


def applescript_str(s):
    """Python řetězec → literál AppleScriptu."""
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")
    return '"' + s + '"'


def ask_dialog(question, title="Tvor", timeout=60):
    """Záložní „Smí tvor …?“ bez overlaye: systémový dialog Ano/Ne (výchozí = Ne, po timeoutu Ne).
    Vrací True jen při výslovném „Ano“."""
    if not IS_MAC:
        return False
    script = (f"display dialog {applescript_str(question)} with title {applescript_str(title)} "
              f'buttons {{"Ne", "Ano"}} default button "Ne" cancel button "Ne" '
              f"giving up after {int(timeout)} with icon caution")
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout + 15)
    except Exception:
        return False
    out = r.stdout or ""
    return r.returncode == 0 and "button returned:Ano" in out and "gave up:true" not in out


def get_desktop(**kw):
    """MacDesktop, nebo DesktopUnavailable s českou zprávou (jiný OS)."""
    if not IS_MAC:
        raise DesktopUnavailable("Ovládání plochy funguje jen na macOS.")
    return MacDesktop(**kw)


# ============================================================ Esc = kill switch
FLAG_SHIFT, FLAG_CTRL, FLAG_ALT, FLAG_CMD = 1 << 17, 1 << 18, 1 << 19, 1 << 20
KEY_NAMES = {36: "Enter", 76: "Enter", 48: "Tab", 51: "Backspace", 117: "Delete", 53: "Esc", 49: "mezerník",
             123: "←", 124: "→", 125: "↓", 126: "↑", 115: "Home", 119: "End", 116: "PageUp", 121: "PageDown"}
KEY_SPACE = 49


def key_label(keycode, flags, char=""):
    """Čitelný popis úhozu pro záznam ukázky: '⌘C', 'Enter', '⇧Tab' – obyčejný znak bez modifikátoru = None
    (běžné psaní se nezaznamenává po znacích, jen se spočítá – kvůli heslům a soukromí)."""
    mods = "".join(sym for bit, sym in ((FLAG_CTRL, "⌃"), (FLAG_ALT, "⌥"), (FLAG_SHIFT, "⇧"), (FLAG_CMD, "⌘"))
                   if flags & bit)
    name = KEY_NAMES.get(int(keycode))
    if name and name != "mezerník":
        return mods + name
    if flags & (FLAG_CMD | FLAG_CTRL):
        return mods + (char.upper() if char else "#%d" % keycode)
    return None


class EscWatcher:
    """Globální Esc → on_escape() (CGEventTap ve vlastním vlákně), volitelně mezerník → on_space() a záznam
    vstupu majitele (ukázka během pauzy). Ignoruje naše syntetické události (EVENT_TAG) – tvorovo vlastní psaní
    tedy mezerníkem nic nepozastaví. Potřebuje Zpřístupnění (nebo Sledování vstupu).
        w = EscWatcher(computer_agent.request_stop); w.start(); …; w.stop()
    on_space(pid cílové aplikace) → True = mezerník byl povel (pauza/pokračovat) a do aplikace se nepošle; False = obyčejná mezera.
    on_input(event) dostává při w.recording = True slovníky {"t", "kind": "click"|"key"|"text", …}."""

    def __init__(self, on_escape, keycode=53, on_space=None, on_input=None):
        self.on_escape = on_escape
        self.keycode = keycode
        self.on_space = on_space
        self.on_input = on_input
        self.recording = False
        self.active = False                         # tap smí událost spolknout (jen s on_space)
        self._thread = None
        self._rl = None
        self._port = None
        self._cb = None
        self._ready = threading.Event()
        self.ok = False

    def start(self, timeout=2.0):
        if not IS_MAC:
            return False
        if self._thread and self._thread.is_alive():
            return self.ok
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="tvor-esc", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.ok

    def _mask(self):
        return (1 << EV_KEYDOWN) | (1 << EV_LDOWN) | (1 << EV_RDOWN)    # kliky majitele hlídá vždy (OWNER_INPUT)

    def _run(self):
        try:
            m = _Mac.get()
            self._cb = TAP_CALLBACK(self._callback)
            self._port = None
            if self.on_space is not None:          # aktivní tap (mezerník-povel se spolkne); jinak jen poslech
                self._port = m.cg.CGEventTapCreate(kCGSessionEventTap, 0, 0, self._mask(), self._cb, None)
                self.active = bool(self._port)
            if not self._port:
                self._port = m.cg.CGEventTapCreate(kCGSessionEventTap, 0, 1, self._mask(), self._cb, None)
            if not self._port:
                self.ok = False
                return
            src = m.cf.CFMachPortCreateRunLoopSource(None, self._port, 0)
            self._rl = m.cf.CFRunLoopGetCurrent()
            m.cf.CFRunLoopAddSource(self._rl, src, m.kCFRunLoopCommonModes)
            m.cg.CGEventTapEnable(self._port, True)
            self.ok = True
            self._ready.set()
            m.cf.CFRunLoopRun()
            m.cg.CGEventTapEnable(self._port, False)
            m.release(src, self._port)
            self._port = None
        except Exception:
            self.ok = False
        finally:
            self._ready.set()

    def _char(self, m, event):
        try:
            n = ctypes.c_ulong(0)
            buf = (ctypes.c_uint16 * 4)()
            m.cg.CGEventKeyboardGetUnicodeString(event, 4, ctypes.byref(n), buf)
            return "".join(chr(buf[i]) for i in range(min(n.value, 4)))
        except Exception:
            return ""

    def handle(self, etype, keycode=0, flags=0, synthetic=False, x=None, y=None, char="", pid=None):
        """Rozhodnutí bez CoreGraphics (testovatelné): vrátí False = událost spolknout, True = propustit."""
        if synthetic:
            return True
        if etype in (EV_KEYDOWN, EV_LDOWN, EV_RDOWN):
            OWNER_INPUT[0] = time.time()            # majitel pracuje – tvor v režimu SÍTĚ hned uhne
        if etype == EV_KEYDOWN:
            if keycode == self.keycode:
                threading.Thread(target=self.on_escape, daemon=True).start()
                return True
            plain = not (flags & (FLAG_CMD | FLAG_CTRL | FLAG_ALT))
            now = time.time()
            typing = now - getattr(self, "_last_key", 0.0) < 1.5    # majitel píše (jinde) → mezerník je mezera
            self._last_key = now
            if keycode == KEY_SPACE and plain and self.on_space is not None and not typing:
                try:
                    if self.on_space(pid):
                        return not self.active      # povel: do aplikace ne (umí-li to tap)
                except Exception:
                    pass
            if self.recording and self.on_input is not None:
                lab = key_label(keycode, flags, char)
                ev = {"t": time.time(), "kind": "key", "key": lab} if lab else {"t": time.time(), "kind": "text"}
                self._emit(ev)
        elif etype in (EV_LDOWN, EV_RDOWN) and self.recording and self.on_input is not None:
            self._emit({"t": time.time(), "kind": "click", "x": x, "y": y,
                        "button": "left" if etype == EV_LDOWN else "right"})
        return True

    def _emit(self, ev):
        threading.Thread(target=self.on_input, args=(ev,), daemon=True).start()

    def _callback(self, proxy, etype, event, refcon):
        try:
            m = _Mac.get()
            if etype in (0xFFFFFFFE, 0xFFFFFFFF):          # tap vypnutý timeoutem → znovu zapnout
                if self._port:
                    m.cg.CGEventTapEnable(self._port, True)
                return event
            if not event:
                return event
            synthetic = m.cg.CGEventGetIntegerValueField(event, kCGEventSourceUserData) == EVENT_TAG
            if etype == EV_KEYDOWN:
                kc = int(m.cg.CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode))
                fl = int(m.cg.CGEventGetFlags(event))
                ch = self._char(m, event) if (self.recording and fl & (FLAG_CMD | FLAG_CTRL)) else ""
                pid = int(m.cg.CGEventGetIntegerValueField(event, kCGEventTargetUnixProcessID)) if kc == KEY_SPACE else None
                keep = self.handle(etype, kc, fl, synthetic, char=ch, pid=pid)
            elif etype in (EV_LDOWN, EV_RDOWN):
                p = m.cg.CGEventGetLocation(event)
                keep = self.handle(etype, synthetic=synthetic, x=float(p.x), y=float(p.y))
            else:
                keep = True
            return event if keep else None
        except Exception:
            return event

    def stop(self):
        if self._rl:
            try:
                _Mac.get().cf.CFRunLoopStop(self._rl)
            except Exception:
                pass
        self._rl = None


if __name__ == "__main__":      # rychlá diagnostika na Macu: python3 desktop.py
    print("macOS:", IS_MAC)
    for p in permission_problems():
        print("•", p)
    if IS_MAC:
        d = get_desktop()
        w, h = d.screen_size()
        g = ScreenGeometry(w, h)
        print(g, "| v popředí:", d.frontmost_app(), "| kurzor:", d.cursor_position())
        if "--shot" in sys.argv:
            png = d.screenshot(g.api_width, g.api_height)
            with open("tvor-screenshot.png", "wb") as f:
                f.write(png)
            print("uloženo tvor-screenshot.png", len(png), "B")
