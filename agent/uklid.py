"""Úklid plochy: Tvor po spuštění srovná okna a schová, co majitel zrovna nepoužívá.

Bezpečně: nic se nezavírá kromě oken Finderu (složky nemají neuložené změny). Ostatní aplikace
se jen SCHOVAJÍ (jako ⌘H) – nic se neztratí, vrátí se kliknutím v Docku nebo ⌘Tab.
Nesahá na chráněné aplikace (Claude, Terminál…), na Tvora ani na minimalizovaná okna.
Vypnout: menu v liště (pravý klik na pavouka) → „Uklízet po spuštění“.
"""
import ctypes
import ctypes.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NASTAVENI = os.path.join(HERE, "nastaveni.json")

# aplikace, kde se právě pracuje / které nesmí zmizet
CHRANENE = {"claude", "terminal", "terminál", "iterm2", "iterm", "warp", "tvor", "python", "python3",
            "activity monitor", "monitor aktivity",
            "zoom.us", "facetime", "loginwindow"}
CHRANENE_ID = ("com.anthropic.", "com.apple.terminal", "com.googlecode.iterm2", "cz.tvor.", "org.python.")
FINDER_ID = "com.apple.finder"
MEZERA = 8.0


# ---------------------------------------------------------------- nastavení
def nacti():
    try:
        with open(NASTAVENI, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def zapnuto():
    return bool(nacti().get("uklid_po_startu", False))       # neptat se při každém startu (majitel si zapne)


def nastav(zap):
    d = nacti()
    d["uklid_po_startu"] = bool(zap)
    try:
        with open(NASTAVENI, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


# ---------------------------------------------------------------- čistá logika (testovatelná)
def chranena(jmeno, bundle=""):
    j = (jmeno or "").strip().lower()
    b = (bundle or "").lower()
    return j in CHRANENE or any(b.startswith(p) for p in CHRANENE_ID)


def mrizka(n, x, y, w, h, mezera=MEZERA):
    """Rozložení n oken do plochy (x, y = levý horní roh, souřadnice jako AX). Vrací [(x, y, w, h)]."""
    if n <= 0:
        return []
    if n == 1:
        return [(x, y, w, h)]
    sloupce = 2 if n <= 4 else 3
    radky = (n + sloupce - 1) // sloupce
    cw = (w - mezera * (sloupce - 1)) / sloupce
    rh = (h - mezera * (radky - 1)) / radky
    out = []
    for i in range(n):
        r, s = divmod(i, sloupce)
        if r == radky - 1:                      # poslední řada: zbylá okna roztáhnout na celou šířku
            zbyva = n - r * sloupce
            cw2 = (w - mezera * (zbyva - 1)) / zbyva
            out.append((x + s * (cw2 + mezera), y + r * (rh + mezera), cw2, rh))
        else:
            out.append((x + s * (cw + mezera), y + r * (rh + mezera), cw, rh))
    return out


def plan(aplikace, aktivni_pid, vlastni_pid):
    """aplikace: [{"pid","name","bundle","oken"}] → {"schovat":[pid], "finder_zavrit": bool, "srovnat": pid|None}.

    Aktivní aplikace (ta, se kterou majitel naposledy pracoval) zůstane a její okna se srovnají.
    Chráněné aplikace zůstanou, jak jsou. Ostatní s otevřenými okny se schovají.
    Okna Finderu se zavřou, pokud Finder není aktivní (jinak zůstane jen to přední)."""
    schovat, finder_zavrit, srovnat = [], False, None
    for a in aplikace:
        pid = a.get("pid")
        if pid == vlastni_pid or chranena(a.get("name"), a.get("bundle")):
            continue
        if pid == aktivni_pid:
            srovnat = pid
            continue
        if (a.get("bundle") or "").lower() == FINDER_ID:
            finder_zavrit = True                # i okna, která AX hned nevrátí (jiná plocha, pod jiným oknem)
            continue
        if a.get("oken", 0) > 0:
            schovat.append(pid)
    return {"schovat": schovat, "finder_zavrit": finder_zavrit, "srovnat": srovnat}


# ---------------------------------------------------------------- macOS (AX + NSWorkspace)
class _AX:
    def __init__(self):
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
        ax = ctypes.cdll.LoadLibrary(ctypes.util.find_library("ApplicationServices"))
        V, I32 = ctypes.c_void_p, ctypes.c_int32

        def sig(lib, name, res, *args):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, list(args)

        sig(cf, "CFStringCreateWithCString", V, V, ctypes.c_char_p, ctypes.c_uint32)
        sig(cf, "CFArrayGetCount", ctypes.c_long, V)
        sig(cf, "CFArrayGetValueAtIndex", V, V, ctypes.c_long)
        sig(cf, "CFRelease", None, V)
        sig(cf, "CFBooleanGetValue", ctypes.c_bool, V)
        sig(ax, "AXUIElementCreateApplication", V, I32)
        sig(ax, "AXUIElementCopyAttributeValue", I32, V, V, ctypes.POINTER(V))
        sig(ax, "AXUIElementSetAttributeValue", I32, V, V, V)
        sig(ax, "AXUIElementPerformAction", I32, V, V)
        sig(ax, "AXUIElementSetMessagingTimeout", I32, V, ctypes.c_float)
        sig(ax, "AXValueCreate", V, ctypes.c_uint32, V)
        sig(ax, "AXValueGetValue", ctypes.c_bool, V, ctypes.c_uint32, V)
        sig(ax, "AXIsProcessTrusted", ctypes.c_bool)
        self.cf, self.ax = cf, ax
        self._s = {}

    def s(self, t):
        if t not in self._s:
            self._s[t] = self.cf.CFStringCreateWithCString(None, t.encode(), 0x08000100)
        return self._s[t]

    def copy(self, el, attr):
        out = ctypes.c_void_p()
        err = self.ax.AXUIElementCopyAttributeValue(el, self.s(attr), ctypes.byref(out))
        return out.value if err == 0 and out.value else None

    def okna(self, pid):
        app = self.ax.AXUIElementCreateApplication(int(pid))
        if not app:
            return []
        self.ax.AXUIElementSetMessagingTimeout(app, ctypes.c_float(1.0))
        try:                                    # Electron (Claude, Slack…) zpřístupní okna až na požádání
            t = ctypes.c_void_p.in_dll(self.cf, "kCFBooleanTrue")
            self.ax.AXUIElementSetAttributeValue(app, self.s("AXManualAccessibility"), t)
        except Exception:
            pass
        arr = self.copy(app, "AXWindows")
        if not arr:
            return []
        out = []
        for i in range(self.cf.CFArrayGetCount(arr)):
            w = self.cf.CFArrayGetValueAtIndex(arr, i)
            if not w:
                continue
            mini = self.copy(w, "AXMinimized")
            if mini and self.cf.CFBooleanGetValue(mini):
                continue
            out.append(w)
        return out

    def ramec(self, w):
        """(x, y, w, h) okna nebo None – panely (taby) jednoho okna mají stejný rámec."""
        class P(ctypes.Structure):
            _fields_ = [("a", ctypes.c_double), ("b", ctypes.c_double)]
        vals = []
        for attr, typ in (("AXPosition", 1), ("AXSize", 2)):
            v = self.copy(w, attr)
            pt = P()
            if not v or not self.ax.AXValueGetValue(v, typ, ctypes.byref(pt)):
                return None
            vals += [round(pt.a), round(pt.b)]
        return tuple(vals)

    def skutecna_okna(self, pid):
        """Okna bez duplicit: Finder/Safari hlásí každý panel jako okno, ale je to jedno okno."""
        out, videno = [], set()
        for w in self.okna(pid):
            r = self.ramec(w)
            if r is not None and r in videno:
                continue
            videno.add(r)
            out.append(w)
        return out

    def presun(self, w, x, y, sirka, vyska):
        class P(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        class S(ctypes.Structure):
            _fields_ = [("w", ctypes.c_double), ("h", ctypes.c_double)]
        p, s = P(x, y), S(sirka, vyska)
        pv = self.ax.AXValueCreate(1, ctypes.byref(p))      # kAXValueCGPointType
        sv = self.ax.AXValueCreate(2, ctypes.byref(s))      # kAXValueCGSizeType
        ok = self.ax.AXUIElementSetAttributeValue(w, self.s("AXPosition"), pv) == 0
        ok = self.ax.AXUIElementSetAttributeValue(w, self.s("AXSize"), sv) == 0 and ok
        self.ax.AXUIElementSetAttributeValue(w, self.s("AXPosition"), pv)   # po zvětšení znovu na místo
        return ok

    def tlacitko(self, w, attr):
        """Střed tlačítka okna (AXCloseButton / AXMinimizeButton) – kam pavouk ťukne."""
        b = self.copy(w, attr)
        if not b:
            return None
        r = self.ramec(b)
        return (r[0] + r[2] / 2.0, r[1] + r[3] / 2.0) if r else None

    def stiskni(self, w, attr):
        b = self.copy(w, attr)
        return bool(b) and self.ax.AXUIElementPerformAction(b, self.s("AXPress")) == 0

    def _val(self, typ, a, b):
        class P(ctypes.Structure):
            _fields_ = [("a", ctypes.c_double), ("b", ctypes.c_double)]
        self._keep = P(a, b)
        return self.ax.AXValueCreate(typ, ctypes.byref(self._keep))

    def pozice(self, w, x, y):
        return self.ax.AXUIElementSetAttributeValue(w, self.s("AXPosition"), self._val(1, x, y)) == 0

    def velikost(self, w, sirka, vyska):
        return self.ax.AXUIElementSetAttributeValue(w, self.s("AXSize"), self._val(2, sirka, vyska)) == 0

    def kos_ikona(self):
        """Střed ikony Koše v Docku (kam pavouk doběhne)."""
        try:
            from AppKit import NSWorkspace
            dock = next((a for a in NSWorkspace.sharedWorkspace().runningApplications()
                         if str(a.bundleIdentifier() or "") == "com.apple.dock"), None)
            if dock is None:
                return None
            app = self.ax.AXUIElementCreateApplication(int(dock.processIdentifier()))
            kids = self.copy(app, "AXChildren")
            for i in range(self.cf.CFArrayGetCount(kids) if kids else 0):
                lst = self.cf.CFArrayGetValueAtIndex(kids, i)
                items = self.copy(lst, "AXChildren")
                for j in range(self.cf.CFArrayGetCount(items) if items else 0):
                    it = self.cf.CFArrayGetValueAtIndex(items, j)
                    sub = self.copy(it, "AXSubrole")
                    if sub and self._str(sub) == "AXTrashDockItem":
                        r = self.ramec(it)
                        return (r[0] + r[2] / 2.0, r[1] + r[3] / 2.0) if r else None
        except Exception:
            return None
        return None

    def _str(self, cfs):
        buf = ctypes.create_string_buffer(256)
        self.cf.CFStringGetCString.restype = ctypes.c_bool
        self.cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        return buf.value.decode() if self.cf.CFStringGetCString(cfs, buf, 256, 0x08000100) else ""

    def zavri(self, w):
        b = self.copy(w, "AXCloseButton")
        return bool(b) and self.ax.AXUIElementPerformAction(b, self.s("AXPress")) == 0


def presun_se(app, index, x, y, w, h):
    """Záloha, když okno nejde posunout přes AX: System Events (macOS se jednou zeptá na povolení)."""
    import subprocess
    sc = ('tell application "System Events" to tell process "%s" to set {position, size} of window %d to '
          '{{%d, %d}, {%d, %d}}' % (app.replace('"', ''), index, x, y, w, h))
    try:
        return subprocess.run(["osascript", "-e", sc], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def rozlozeni(n, x, y, w, h, mezera=MEZERA):
    """Profi rozložení: hlavní okno velké vlevo (64 %), další vpravo pod sebou. n = počet oken (1–3)."""
    if n <= 0:
        return []
    if n == 1:
        return [(x, y, w, h)]
    hw = round((w - mezera) * 0.64)
    rw = w - mezera - hw
    if n == 2:
        return [(x, y, hw, h), (x + hw + mezera, y, rw, h)]
    rh = (h - mezera) / 2.0
    return [(x, y, hw, h), (x + hw + mezera, y, rw, rh), (x + hw + mezera, y + rh + mezera, rw, rh)]


def kos():
    """Počet položek v Koši, None = nejde zjistit (bez Plného přístupu k disku)."""
    try:
        return len([f for f in os.listdir(os.path.expanduser("~/.Trash")) if f != ".DS_Store"])
    except OSError:
        pass
    import subprocess                       # bez Plného přístupu k disku: zeptat se Finderu
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "Finder" to count items of trash'],
                           capture_output=True, text=True, timeout=15)
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    except Exception:
        return None


def vysypat_kos():
    import subprocess
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "Finder" to empty trash'],
                           capture_output=True, text=True, timeout=60)
        return r.returncode == 0
    except Exception:
        return False


def kroky():
    """Plán viditelného úklidu: [{"op": "move"|"min"|"close", ...}] – vykoná ho pavouk (overlay.py)."""
    from AppKit import NSScreen, NSWorkspace
    ax = _AX()
    if not ax.ax.AXIsProcessTrusted():
        return None, "Na úklid plochy potřebuju Zpřístupnění."
    vlastni = os.getpid()
    aktivni = _aktivni_pid(vlastni)
    hlavni, dalsi, minim, zavrit = None, [], [], []
    for ra in NSWorkspace.sharedWorkspace().runningApplications():
        try:
            if ra.activationPolicy() != 0 or ra.isHidden() or ra.isTerminated():
                continue
            pid = int(ra.processIdentifier())
            if pid == vlastni:
                continue
            name, bundle = str(ra.localizedName() or ""), str(ra.bundleIdentifier() or "")
            if bundle.lower().startswith("cz.tvor.") or name.lower() in ("tvor", "python", "python3"):
                continue
            okna = ax.skutecna_okna(pid)
            if not okna:
                continue
            if pid == aktivni:
                hlavni = (name, okna)
            elif chranena(name, bundle):
                dalsi += [(name, w, i + 1) for i, w in enumerate(okna[:2])]   # i druhé okno Claude: vpravo pod sebe
            elif bundle.lower() == FINDER_ID:
                zavrit += [(name, w) for w in okna]
            else:
                minim += [(name, w) for w in okna]
        except Exception:
            continue
    steps = []
    for name, w in zavrit[:12]:
        bt = ax.tlacitko(w, "AXCloseButton")
        if bt:
            steps.append({"op": "close", "win": w, "btn": bt, "app": name})
    for name, w in minim[:14]:
        bt = ax.tlacitko(w, "AXMinimizeButton")
        if bt:
            steps.append({"op": "min", "win": w, "btn": bt, "app": name})
    rozlozit = ([(hlavni[0], hlavni[1][0], 1)] if hlavni else []) + dalsi[:2]
    if rozlozit:
        scr = NSScreen.screens()[0]
        vf = NSScreen.mainScreen().visibleFrame()
        top = scr.frame().size.height - (vf.origin.y + vf.size.height)
        cile = rozlozeni(len(rozlozit), vf.origin.x + MEZERA, top + MEZERA,
                         vf.size.width - 2 * MEZERA, vf.size.height - 2 * MEZERA)
        for (name, w, idx), cil in zip(rozlozit, cile):
            r = ax.ramec(w)
            if r and max(abs(a - b) for a, b in zip(r, cil)) > 6:
                steps.append({"op": "move", "win": w, "from": r, "to": tuple(round(v) for v in cil),
                              "app": name, "idx": idx})
    lay = []
    if rozlozit:
        lay = [(name, w, idx, tuple(round(v) for v in cil)) for (name, w, idx), cil in zip(rozlozit, cile)]
    return (ax, steps, lay), ""


def _aktivni_pid(vlastni_pid):
    """Aplikace, se kterou majitel pracuje: ta, která má klávesnici (kam píše).  Jen když je to Tvor sám,
    rozhodne nejvyšší normální okno na obrazovce."""
    try:
        from AppKit import NSWorkspace
        fa = NSWorkspace.sharedWorkspace().frontmostApplication()
        if fa is not None:
            pid, b = int(fa.processIdentifier()), str(fa.bundleIdentifier() or "").lower()
            if pid != vlastni_pid and not b.startswith("cz.tvor.") and fa.activationPolicy() == 0:
                return pid
    except Exception:
        pass
    try:
        import Quartz
        wins = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0) or []
        for w in wins:
            if int(w.get("kCGWindowLayer", 1)) != 0:
                continue
            pid = int(w.get("kCGWindowOwnerPID", 0))
            b = w.get("kCGWindowBounds") or {}
            if pid and pid != vlastni_pid and float(b.get("Width", 0)) > 120 and float(b.get("Height", 0)) > 80:
                return pid
    except Exception:
        pass
    try:
        from AppKit import NSWorkspace
        fa = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(fa.processIdentifier()) if fa is not None else None
    except Exception:
        return None


def uklid():
    """Provede úklid. Vrací krátkou českou větu pro majitele."""
    from AppKit import NSScreen, NSWorkspace
    ax = _AX()
    if not ax.ax.AXIsProcessTrusted():
        return "Na úklid plochy potřebuju Zpřístupnění."
    vlastni = os.getpid()
    aktivni = _aktivni_pid(vlastni)
    ws = NSWorkspace.sharedWorkspace()
    apps, podle_pid = [], {}
    for ra in ws.runningApplications():
        try:
            if ra.activationPolicy() != 0 or ra.isHidden() or ra.isTerminated():
                continue
            pid = int(ra.processIdentifier())
            oken = ax.skutecna_okna(pid)
            apps.append({"pid": pid, "name": str(ra.localizedName() or ""),
                         "bundle": str(ra.bundleIdentifier() or ""), "oken": len(oken)})
            podle_pid[pid] = (ra, oken)
        except Exception:
            continue
    p = plan(apps, aktivni, vlastni)

    schovano = 0
    for pid in p["schovat"]:
        try:
            if podle_pid[pid][0].hide():
                schovano += 1
        except Exception:
            pass

    zavreno = 0
    if p["finder_zavrit"]:
        fpid = next((a["pid"] for a in apps if a["bundle"].lower() == FINDER_ID), None)
        import time
        for _ in range(3):                      # po zavření se seznam oken mění: projít znovu, dokud něco zbývá
            okna = ax.skutecna_okna(fpid) if fpid else []
            if not okna:
                break
            for w in okna:
                try:
                    zavreno += 1 if ax.zavri(w) else 0
                except Exception:
                    pass
            time.sleep(0.3)

    srovnano = 0
    if p["srovnat"] is not None:
        okna = podle_pid[p["srovnat"]][1][:9]
        if (podle_pid[p["srovnat"]][0].bundleIdentifier() or "").lower() == FINDER_ID and len(okna) > 1:
            for w in okna[1:]:                  # aktivní Finder: nechat jen přední složku, ostatní zavřít
                try:
                    zavreno += 1 if ax.zavri(w) else 0
                except Exception:
                    pass
            okna = okna[:1]
        if len(okna) < 2:
            okna = []                           # jedno okno nechat, jak si ho majitel dal (neroztahovat přes vše)
        scr = NSScreen.screens()[0]
        vf = NSScreen.mainScreen().visibleFrame()
        top = scr.frame().size.height - (vf.origin.y + vf.size.height)     # Cocoa (zdola) → AX (shora)
        for w, (x, y, sw, sh) in zip(okna, mrizka(len(okna), vf.origin.x + MEZERA, top + MEZERA,
                                                 vf.size.width - 2 * MEZERA, vf.size.height - 2 * MEZERA)):
            try:
                srovnano += 1 if ax.presun(w, x, y, sw, sh) else 0
            except Exception:
                pass

    casti = []
    if srovnano:
        casti.append("srovnal %d %s" % (srovnano, "okno" if srovnano == 1 else "okna" if srovnano < 5 else "oken"))
    if schovano:
        casti.append("schoval %d %s" % (schovano, "aplikaci" if schovano == 1 else "aplikace" if schovano < 5 else "aplikací"))
    if zavreno:
        casti.append("zavřel %d %s Finderu" % (zavreno, "okno" if zavreno == 1 else "okna" if zavreno < 5 else "oken"))
    if not casti:
        return "Plocha je uklizená."
    return "Uklidil jsem plochu: " + ", ".join(casti) + ". Schované aplikace najdeš v Docku."
