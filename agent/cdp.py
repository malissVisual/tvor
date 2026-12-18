# -*- coding: utf-8 -*-
"""
cdp.py – klon ovládá svoje okno Chrome napřímo (Chrome DevTools Protocol), bez systémové myši a klávesnice.

Proč: myš a klávesnice jsou na Macu jen jedny a patří majiteli.  Klon posílá kliky a úhozy rovnou do svého okna
(Input.dispatch…).  Prohlížeč je bere jako opravdové (isTrusted), klony tak běží souběžně a skutečný kurzor
se ani nehne.  Vlastní kurzor klona kreslí overlay.

Chrome se spouští jako obyčejná aplikace s vlastním profilem (doupe/klony-chrome) a ladicím portem, ne přes
Playwright: bez --enable-automation a bez Runtime.enable (obojí sítě umí poznat).  Do sítí se v tomhle profilu
jednou přihlásí majitel sám, přihlášení pak vydrží.

Jen stdlib: socket a malý vlastní klient WebSocketu.

    p = Prohlizec(profil).spust()
    k = p.nove_okno("https://www.facebook.com/", (8, 64, 470, 760))
    k.open(url); k.text(); k.klik(x, y); k.pis("Ahoj"); k.klavesa("Return"); png = k.snimek(800, 600)
"""
import base64
import glob
import json
import math
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

import kontakt

IS_MAC = sys.platform == "darwin"
ARGS = ["--no-first-run", "--no-default-browser-check", "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
        "--disable-features=CalculateNativeWinOcclusion,Translate,TranslateUI", "--hide-crash-restore-bubble", "--lang=cs-CZ"]
SETTLE = (0.3, 0.15)


class CDPError(Exception):
    """Prohlížeč neudělal, co měl (chyba protokolu, zavřené okno, vypršel čas)."""


class Zavreno(CDPError):
    """Spojení s oknem nebo prohlížečem je pryč (majitel okno zavřel, Chrome skončil)."""


# --------------------------------------------------------------------------------------------- WebSocket
class WS:
    """Minimální klient WebSocketu (RFC 6455) – jen text, bez rozšíření.  Klient maskuje, server ne."""

    def __init__(self, url, timeout=10.0):
        u = urllib.parse.urlsplit(url)
        host, port = u.hostname or "127.0.0.1", u.port or 80
        path = u.path + ("?" + u.query if u.query else "")
        self.sock = socket.create_connection((host, port), timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path or "/", host, port, key))
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise Zavreno("WebSocket: spojení zavřeno při navazování")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise CDPError("WebSocket: server odmítl (%s)" % head.split(b"\r\n", 1)[0].decode("latin-1")[:80])
        self._buf = rest
        self.sock.settimeout(None)
        self._wlock = threading.Lock()
        self.closed = False

    def _read(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise Zavreno("WebSocket zavřen")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _frame(self, opcode, payload):
        head = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack("!H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack("!Q", n)
        mask = os.urandom(4)
        head += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload)) if n < 4096 else _mask_fast(payload, mask)
        with self._wlock:
            self.sock.sendall(bytes(head) + body)

    def send(self, text):
        if self.closed:
            raise Zavreno("WebSocket zavřen")
        self._frame(0x1, text.encode("utf-8"))

    def recv(self):
        """Další textová zpráva, nebo None, když server spojení zavřel."""
        parts, op0 = [], None
        while True:
            try:
                b1, b2 = self._read(2)
            except (OSError, Zavreno):
                self.closed = True
                return None
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            if b2 & 0x80:                                 # server by maskovat neměl, ale kdyby…
                mask = self._read(4)
                data = _mask_fast(self._read(n), mask)
            else:
                data = self._read(n)
            if op == 0x8:
                self.closed = True
                try:
                    self._frame(0x8, b"")
                except OSError:
                    pass
                return None
            if op == 0x9:
                try:
                    self._frame(0xA, data)
                except OSError:
                    pass
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x2):
                op0, parts = op, [data]
            elif op == 0x0:
                parts.append(data)
            if fin and op0 is not None:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self._frame(0x8, b"")
            except OSError:
                pass
        try:
            self.sock.close()
        except OSError:
            pass


def _mask_fast(data, mask):
    n = len(data)
    m = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "little") ^ int.from_bytes(m, "little")).to_bytes(n, "little") if n else b""


# --------------------------------------------------------------------------------------------- spojení
class Spojeni:
    """Jedno spojení CDP (prohlížeč nebo karta): call() čeká na odpověď, události jdou do na_udalost."""

    def __init__(self, ws_url, timeout=10.0, ws_factory=WS):
        self.ws = ws_factory(ws_url, timeout)
        self._id = 0
        self._lock = threading.Lock()
        self._cekaji = {}
        self.na_udalost = []
        self.mrtve = False
        threading.Thread(target=self._ctenar, daemon=True, name="cdp").start()

    def _ctenar(self):
        while True:
            msg = self.ws.recv()
            if msg is None:
                break
            try:
                m = json.loads(msg)
            except ValueError:
                continue
            if "id" in m:
                with self._lock:
                    w = self._cekaji.pop(m["id"], None)
                if w is not None:
                    w[1] = m
                    w[0].set()
            else:
                for cb in list(self.na_udalost):
                    try:
                        cb(m.get("method"), m.get("params") or {}, m.get("sessionId"))
                    except Exception:
                        pass
        self.mrtve = True
        with self._lock:
            cek, self._cekaji = self._cekaji, {}
        for w in cek.values():
            w[0].set()

    def call(self, method, params=None, timeout=30.0, session=None):
        if self.mrtve:
            raise Zavreno("okno je zavřené")
        with self._lock:
            self._id += 1
            i = self._id
            w = [threading.Event(), None]
            self._cekaji[i] = w
        msg = {"id": i, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        try:
            self.ws.send(json.dumps(msg))
        except (OSError, Zavreno) as e:
            with self._lock:
                self._cekaji.pop(i, None)
            raise Zavreno(str(e) or "okno je zavřené")
        if not w[0].wait(timeout):
            with self._lock:
                self._cekaji.pop(i, None)
            raise CDPError("%s: prohlížeč neodpověděl včas" % method)
        if w[1] is None:
            raise Zavreno("okno je zavřené")
        if "error" in w[1]:
            raise CDPError("%s: %s" % (method, (w[1]["error"] or {}).get("message", "chyba")))
        return w[1].get("result") or {}

    def zavri(self):
        self.ws.close()


class Relace:
    """Jedna karta přes společné spojení prohlížeče (flatten session) – jedno spojení = jedno „Povolit“."""

    def __init__(self, spojeni, session_id):
        self.spojeni = spojeni
        self.sid = session_id

    @property
    def mrtve(self):
        return self.spojeni.mrtve

    def call(self, method, params=None, timeout=30.0):
        return self.spojeni.call(method, params, timeout=timeout, session=self.sid)

    def zavri(self):
        try:
            self.spojeni.call("Target.detachFromTarget", {"sessionId": self.sid}, timeout=5)
        except CDPError:
            pass


# --------------------------------------------------------------------------------------------- Chrome
def najdi_chrome():
    """Cesta k Chromu: CHROME_PATH, Google Chrome, Chromium, prohlížeč Playwrightu."""
    env = os.getenv("TVOR_CHROME") or os.getenv("CHROME_PATH")
    if env and os.path.exists(env):
        return env
    home = os.path.expanduser("~")
    kandidati = []
    if IS_MAC:
        for base in ("/Applications", os.path.join(home, "Applications")):
            kandidati += [os.path.join(base, "Google Chrome.app/Contents/MacOS/Google Chrome"),
                          os.path.join(base, "Chromium.app/Contents/MacOS/Chromium")]
        kandidati += sorted(glob.glob(os.path.join(home, "Library/Caches/ms-playwright/chromium-*/chrome-mac*/*.app/"
                                                         "Contents/MacOS/*")), reverse=True)
    else:
        kandidati += [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "chromium",
                                                      "chromium-browser")]
        kandidati += sorted(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome"), reverse=True)
        kandidati += sorted(glob.glob(os.path.join(home, ".cache/ms-playwright/chromium-*/chrome-linux*/chrome")),
                            reverse=True)
    for k in kandidati:
        if k and os.path.isfile(k) and os.access(k, os.X_OK):
            return k
    return None


def _http_json(port, path, timeout=3.0, method="GET"):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # localhost nikdy přes proxy
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "null")


def chrome_slozka():
    """Výchozí složka profilu majitelova Chromu."""
    if IS_MAC:
        return os.path.expanduser("~/Library/Application Support/Google/Chrome")
    return os.path.expanduser("~/.config/google-chrome")


NAVOD = ("V Chromu otevři chrome://inspect/#remote-debugging a zapni vzdálené ladění (jednou). Až se Tvor připojí, "
         "Chrome se zeptá – klikni na Povolit.")


class NeniZapnuto(CDPError):
    """Majitelův Chrome neběží, nebo v něm není zapnuté vzdálené ladění."""


PORT_CHYBA = [""]          # proč se DevToolsActivePort nepřečetl (do logu a majiteli)


def _port_soubor(slozka):
    """DevToolsActivePort: 1. řádek port, 2. řádek cesta WebSocketu prohlížeče."""
    PORT_CHYBA[0] = ""
    try:
        with open(os.path.join(slozka, "DevToolsActivePort"), encoding="utf-8") as f:
            radky = [r.strip() for r in f.read().splitlines()]
        return int(radky[0]), (radky[1] if len(radky) > 1 and radky[1].startswith("/") else None)
    except PermissionError as e:              # macOS soukromí: Tvor nesmí číst data Chromu
        PORT_CHYBA[0] = "nesmím číst data Chromu (%s)" % e
        return None, None
    except FileNotFoundError:
        PORT_CHYBA[0] = "ladění v Chromu není zapnuté (DevToolsActivePort chybí)"
        return None, None
    except (OSError, ValueError, IndexError) as e:
        PORT_CHYBA[0] = "DevToolsActivePort: %s" % e
        return None, None


def porty_chromu(vystup=None):
    """Porty, na kterých Chrome naslouchá (lsof – nepotřebuje číst data Chromu).  vystup = text lsof (testy)."""
    if vystup is None:
        try:
            vystup = subprocess.run(["/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN"], capture_output=True,
                                    text=True, timeout=8).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    out = []
    for r in str(vystup or "").splitlines():
        p = r.split()
        if len(p) < 9 or not (p[0].startswith("Google") or p[0].startswith("Chromium") or p[0].startswith("Chrome")):
            continue
        m = re.search(r"(?:127\.0\.0\.1|localhost|\[::1\]|\*):(\d+)$", p[8])
        if m and int(m.group(1)) not in out:
            out.append(int(m.group(1)))
    return out


class Prohlizec:
    """Chrome, ve kterém klony pracují – každý klon v něm má svoje okno na majitelově monitoru.

    Prohlizec.majitele()   majitelův Chrome s jeho profilem a přihlášením (Chrome 144+: chrome://inspect/
                           #remote-debugging → zapnout; při připojení Chrome ukáže „Povolit“).  Výchozí.
    Prohlizec(profil)      vlastní profil (testy, nebo když majitel Chrome nepoužívá) – .spust() ho pustí.
    Celé spojení je jedno (karty přes něj), takže majitel povoluje jen jednou za běh Tvora."""

    def __init__(self, profil=None, exe=None, headless=False, args=(), majitel=False):
        self.profil = os.path.abspath(profil) if profil else chrome_slozka()
        self.exe = exe
        self.headless = headless
        self.args = list(args)
        self.majitel = majitel
        self.proc = None
        self.port = None
        self.br = None
        self.karty = []

    @classmethod
    def majitele(cls, slozka=None):
        return cls(profil=slozka or chrome_slozka(), majitel=True)

    def _zije(self, port):
        try:
            return _http_json(port, "/json/version", timeout=1.5)
        except Exception:
            return None

    def _pripoj(self, port, cesta):
        url = "ws://127.0.0.1:%d%s" % (port, cesta) if cesta else None
        if url is None:
            info = self._zije(port)
            url = (info or {}).get("webSocketDebuggerUrl")
        if not url:
            return False
        try:
            self.br = Spojeni(url, timeout=60.0)       # majitel mezitím kliká na „Povolit“
            self.br.call("Browser.getVersion", timeout=90.0)
        except (OSError, CDPError):
            self.br = None
            return False
        self.port = port
        return True

    def spust(self, timeout=25.0):
        """Připojí se k Chromu.  Majitelův: jen když běží a má zapnuté vzdálené ladění (jinak NeniZapnuto
        s návodem).  Vlastní profil: když neběží, spustí ho (viditelně, ne headless – kromě testů)."""
        if self.br is not None and not self.br.mrtve:
            return self
        port, cesta = _port_soubor(self.profil)
        if port and self._pripoj(port, cesta):
            return self
        if self.majitel and port is None and PORT_CHYBA[0].startswith("nesmím"):
            for p_ in [9222] + [x for x in porty_chromu() if x != 9222]:   # soubor nejde číst: port jinak
                if self._pripoj(p_, None):
                    return self
        if self.majitel:
            raise NeniZapnuto("Chrome neběží, nebo v něm není zapnuté vzdálené ladění. " + NAVOD)
        exe = self.exe or najdi_chrome()
        if not exe:
            raise CDPError("Chrome jsem nenašel – nainstaluj Google Chrome.")
        os.makedirs(self.profil, exist_ok=True)
        try:
            os.remove(os.path.join(self.profil, "DevToolsActivePort"))
        except OSError:
            pass
        cmd = [exe, "--user-data-dir=" + self.profil, "--remote-debugging-port=0"] + ARGS + self.args
        if self.headless:
            cmd += ["--headless=new", "--no-sandbox", "--disable-gpu"]
        cmd.append("about:blank")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        konec = time.monotonic() + timeout
        while time.monotonic() < konec:
            port, cesta = _port_soubor(self.profil)
            if port and self._pripoj(port, cesta):
                return self
            if self.proc.poll() is not None:
                raise CDPError("Chrome se nespustil (skončil s kódem %s)" % self.proc.returncode)
            time.sleep(0.2)
        raise CDPError("Chrome neotevřel ladicí port včas")

    def stranky(self):
        return [t for t in self.br.call("Target.getTargets").get("targetInfos", []) if t.get("type") == "page"]

    def okno_karty(self, tid):
        try:
            return self.br.call("Browser.getWindowForTarget", {"targetId": tid})["windowId"]
        except (CDPError, KeyError):
            return None

    def _karta(self, tid, rect=None):
        sid = self.br.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        k = Karta(self, tid, self.okno_karty(tid), None, rect=rect, spojeni=Relace(self.br, sid))
        self.karty.append(k)
        if rect:
            k.posad(rect)
        return k

    def nove_okno(self, url="about:blank", rect=None):
        """Nové okno v tomhle Chromu (u majitele: v jeho Chromu, s jeho přihlášením), postavené do dlaždice."""
        p = {"url": url or "about:blank", "newWindow": True}
        if rect:
            p.update(left=int(rect[0]), top=int(rect[1]), width=int(rect[2]), height=int(rect[3]))
        try:
            tid = self.br.call("Target.createTarget", p)["targetId"]
        except CDPError:                                  # starší Chrome nezná polohu v createTarget
            tid = self.br.call("Target.createTarget", {"url": url or "about:blank", "newWindow": True})["targetId"]
        return self._karta(tid, rect)

    def vezmi_okno(self, domena, zabrane=(), rect=None, vlastni=None, prazdne=False):
        """Nejdřív použij, co už je otevřené: okno, které měl klon té sítě minule (vlastni = id karty), jinak karta
        se sítí (domena), která je v okně vpředu, jinak karta se sítí sama ve svém okně (okno klona z minula,
        i schované za jinými).  prazdne=True (Tvorův vlastní Chrome): nakonec i prázdné okno (nová karta
        po spuštění Chromu).  Okno nesmí mít jiný klon.  → Karta | None (pak nove_okno)."""
        zab = set(zabrane or ())
        okna_zabrana = {self.okno_karty(t) for t in zab} - {None}
        stranky = self.stranky()
        if vlastni and vlastni not in zab and any(t["targetId"] == vlastni for t in stranky):
            if self.okno_karty(vlastni) not in okna_zabrana:
                return self._karta(vlastni, rect)
        samotne = prazdna = None
        okna = {}
        for t in stranky:
            okna.setdefault(self.okno_karty(t["targetId"]), []).append(t["targetId"])
        for t in stranky:
            host = (urllib.parse.urlsplit(t.get("url") or "").hostname or "").lower()
            if (prazdne and prazdna is None and t["targetId"] not in zab and
                    (t.get("url") or "") in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/")):
                w_ = self.okno_karty(t["targetId"])
                if w_ is not None and w_ not in okna_zabrana and len(okna.get(w_) or ()) == 1:
                    prazdna = t["targetId"]
            if not domena or not (host == domena or host.endswith("." + domena)) or t["targetId"] in zab:
                continue
            wid = self.okno_karty(t["targetId"])
            if wid is not None and wid in okna_zabrana:
                continue
            viditelna = False
            try:
                sid = self.br.call("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
                try:
                    r = self.br.call("Runtime.evaluate", {"expression": "document.visibilityState",
                                                          "returnByValue": True}, session=sid, timeout=5)
                    viditelna = (r.get("result") or {}).get("value") == "visible"
                finally:
                    self.br.call("Target.detachFromTarget", {"sessionId": sid}, timeout=5)
            except CDPError:
                pass
            if viditelna:                                 # karta vpředu ve svém okně → to okno klon převezme
                return self._karta(t["targetId"], rect)
            if samotne is None and wid is not None and len(okna.get(wid) or ()) == 1:
                samotne = t["targetId"]                   # sama ve svém okně: nejspíš okno klona z minula
        vzit = samotne or prazdna
        return self._karta(vzit, rect) if vzit else None

    def zavri_ostatni(self, nechat):
        """Tvorův vlastní Chrome: zavře všechny karty a okna kromě karty `nechat` (staré okno z minulého běhu,
        karty otevřené odkazem target=_blank…).  Jen pro Tvorův profil, nikdy pro majitelův Chrome.  → kolik"""
        if self.majitel:
            return 0
        n = 0
        for t in self.stranky():
            if t["targetId"] == nechat:
                continue
            try:
                self.br.call("Target.closeTarget", {"targetId": t["targetId"]}, timeout=5)
                n += 1
            except CDPError:
                pass
        return n

    def zavri_duplikaty(self, domena, nechat, cesty=("/login", "/accounts/login")):
        """Staré okno s přihlášením na stejnou síť (jediná karta v okně, adresa přihlášení) zavře – klon má svoje.
        Jiná okna a karty majitele nechá být.  → kolik zavřel"""
        n = 0
        stranky = self.stranky()
        okna = {}
        for t in stranky:
            okna.setdefault(self.okno_karty(t["targetId"]), []).append(t["targetId"])
        nechat_okno = self.okno_karty(nechat) if nechat else None
        for t in stranky:
            u = urllib.parse.urlsplit(t.get("url") or "")
            host = (u.hostname or "").lower()
            if t["targetId"] == nechat or not domena or not (host == domena or host.endswith("." + domena)):
                continue
            if not any(u.path.rstrip("/") == c or u.path.startswith(c + "/") for c in cesty):
                continue
            wid = self.okno_karty(t["targetId"])
            if wid is None or wid == nechat_okno or len(okna.get(wid) or ()) != 1:
                continue
            try:
                self.br.call("Target.closeTarget", {"targetId": t["targetId"]}, timeout=5)
                n += 1
            except CDPError:
                pass
        return n

    def odpoj(self):
        """Klony skončily: karty pustit, okna a přihlášení zůstávají.  Spojení drží Tvor dál (další „Povolit“
        by majitele otravovalo) – úplně se zavře v ukonci()."""
        for k in self.karty:
            k.zavri()
        self.karty = []

    def ukonci(self):
        self.odpoj()
        if self.br is not None:
            self.br.zavri()
            self.br = None
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


# --------------------------------------------------------------------------------------------- klávesy
_KEYS = {
    "enter": ("Enter", "Enter", 13, "\r"), "return": ("Enter", "Enter", 13, "\r"),
    "tab": ("Tab", "Tab", 9, ""), "backspace": ("Backspace", "Backspace", 8, ""),
    "delete": ("Delete", "Delete", 46, ""), "escape": ("Escape", "Escape", 27, ""), "esc": ("Escape", "Escape", 27, ""),
    "space": (" ", "Space", 32, " "), "up": ("ArrowUp", "ArrowUp", 38, ""), "down": ("ArrowDown", "ArrowDown", 40, ""),
    "left": ("ArrowLeft", "ArrowLeft", 37, ""), "right": ("ArrowRight", "ArrowRight", 39, ""),
    "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""),
    "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, ""),
}
_ALIAS = {"kp_enter": "enter", "backspace": "backspace", "back_space": "backspace", "arrowup": "up",
          "arrowdown": "down", "arrowleft": "left", "arrowright": "right", "page_up": "pageup", "prior": "pageup",
          "page_down": "pagedown", "next": "pagedown", "del": "delete", "escape": "escape"}
_MODS = {"alt": 1, "option": 1, "opt": 1, "ctrl": 2, "control": 2, "cmd": 4, "command": 4, "super": 4, "meta": 4,
         "win": 4, "shift": 8}
# macOS: úpravy textu dělají „příkazy“, ne samotné klávesy (stejně jako Playwright)
_MAC_CMD = {"Backspace": "deleteBackward", "Delete": "deleteForward", "Enter": "insertNewline", "Tab": "insertTab",
            "ArrowLeft": "moveLeft", "ArrowRight": "moveRight", "ArrowUp": "moveUp", "ArrowDown": "moveDown",
            "Home": "scrollToBeginningOfDocument", "End": "scrollToEndOfDocument", "PageUp": "scrollPageUp",
            "PageDown": "scrollPageDown", "Escape": "cancelOperation",
            "4+KeyA": "selectAll", "4+KeyC": "copy", "4+KeyV": "paste", "4+KeyX": "cut", "4+KeyZ": "undo",
            "12+KeyZ": "redo", "4+Backspace": "deleteToBeginningOfLine", "1+Backspace": "deleteWordBackward"}


def rozloz_klavesu(combo):
    """„cmd+a“, „Return“, „ctrl+shift+Tab“ → (modifikátory, key, code, vk, text)"""
    parts = [p for p in str(combo or "").replace(" ", "").split("+") if p]
    if not parts:
        raise ValueError("prázdná klávesa")
    mods = 0
    for p in parts[:-1]:
        m = _MODS.get(p.lower())
        if m is None:
            raise ValueError("neznámý modifikátor %r" % p)
        mods |= m
    k = parts[-1]
    kl = _ALIAS.get(k.lower(), k.lower())
    if kl in _KEYS:
        key, code, vk, text = _KEYS[kl]
    elif len(k) == 1 and k.isalpha() and k.isascii():
        key, code, vk, text = k.lower(), "Key" + k.upper(), ord(k.upper()), k.lower()
        if mods & 8:
            key = text = k.upper()
    elif len(k) == 1 and k.isdigit():
        key, code, vk, text = k, "Digit" + k, ord(k), k
    elif kl.startswith("f") and kl[1:].isdigit():
        key, code, vk, text = k.upper(), k.upper(), 111 + int(kl[1:]), ""
    elif len(k) == 1:
        key, code, vk, text = k, "", 0, k
    else:
        raise ValueError("neznámá klávesa %r" % k)
    if mods & ~8:                       # se zkratkou (cmd, ctrl, alt) se text nepíše
        text = ""
    return mods, key, code, vk, text


# --------------------------------------------------------------------------------------------- karta
def _krivka(a, b, n, rng):
    """Lidský pohyb myši: mírný oblouk s malým chvěním, zrychlení a zpomalení."""
    (x0, y0), (x1, y1) = a, b
    d = math.hypot(x1 - x0, y1 - y0)
    nx, ny = (-(y1 - y0) / d, (x1 - x0) / d) if d > 0 else (0.0, 0.0)
    ohyb = rng.uniform(-0.18, 0.18) * d
    cx, cy = (x0 + x1) / 2 + nx * ohyb, (y0 + y1) / 2 + ny * ohyb
    out = []
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
        if i < n:
            x, y = x + rng.uniform(-0.8, 0.8), y + rng.uniform(-0.8, 0.8)
        out.append((x, y))
    return out


MAX_SNIMEK_PX = 2400                           # strop delší strany snímku (API bere nejvýš 2576 px)


class KartaError(CDPError):
    pass


class KontaktOdmitnut(KartaError):
    """Kontaktní brána vstup nevydala (prvek se pod kurzorem vyměnil, Stop, stará generace).  Nic se nekliklo –
    volající (Executor, přihlášení klona) dostane chybu s českou větou a může udělat nový snímek."""

    def __init__(self, vysledek, zprava):
        super().__init__(zprava)
        self.vysledek = vysledek


class Prerusen(KontaktOdmitnut):
    """Stop / nový úkol mezi pohybem kurzoru a vstupem – vstup ze staré generace se nevydá."""


# prvek v bodě kliku: zapamatovat před pohybem kurzoru, těsně před stiskem ověřit, že je pořád tam
_CIL_ZAPAMATUJ_JS = r"""(function(x, y, t){
  const e = document.elementFromPoint(x, y);
  window.__tvorCil = e ? {e: e, t: t} : null;
  return e ? 1 : 0;
})(%s, %s, %s)"""
_CIL_OVER_JS = r"""(function(x, y, t){
  const c = window.__tvorCil;
  if (!c || c.t !== t) return 'pryc';
  const a = c.e;
  if (!a.isConnected) return 'pryc';
  const e = document.elementFromPoint(x, y);
  if (!e) return 'pryc';
  if (e === a || a.contains(e)) return 'ok';
  const sel = 'a,button,[role=button],[role=link],[role=textbox],[role=checkbox],[role=menuitem],[role=tab],input,textarea,select,label,[contenteditable=true]';
  const ka = a.closest(sel), ke = e.closest(sel);
  return ka && ka === ke ? 'ok' : 'jiny';
})(%s, %s, %s)"""
ODMITNUTO_TEXT = ("Prvek pod kurzorem se mezitím změnil (stránka se posunula, překreslila nebo ho něco zakrylo) – "
                  "klik jsem nevydal. Udělej nový snímek a zkus to znovu.")
PRERUSENO_TEXT = "Stop – vstup ze zastavené práce jsem nevydal."


class Karta:
    """Okno klona: čte jako safari.Safari (open, wait, info, text, source, js, rect, scroll) a navíc má vlastní
    myš a klávesnici (klik, pis, klavesa, kolecko, tah) a snímky jen svého okna.  Souřadnice myši jsou v CSS px
    obsahu okna (0,0 = levý horní roh stránky pod adresním řádkem)."""

    js_ok = True
    vlastni_mys = True                    # klon s tímhle oknem nepotřebuje skutečnou myš (agent: žádné „ruce“)

    def __init__(self, prohlizec, target_id, window_id, ws_url, rect=None, spojeni=None, sleep=time.sleep, rng=None):
        self.p = prohlizec
        self.tid = target_id
        self.wid = window_id
        self.win = target_id
        self.rect0 = rect
        self.sleep = sleep
        self.rng = rng or random.Random()
        self.s = spojeni if spojeni is not None else Spojeni(ws_url)
        self.mys = None                   # kde je kurzor klona (CSS px), None = ještě nikde
        self.tlacitka = 0
        self.na_kurzor = None             # (x, y, ms, akce) v CSS px → overlay kreslí kurzor klona
        self._fresh = False
        try:   # okno bez fokusu se chová jako aktivní (kurzor v poli, focus události) – klony jsou vedle sebe
            self.s.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, timeout=5)
        except CDPError:
            pass

    # --- čtení (rozhraní safari.Safari) ---------------------------------------------------------------
    def eval(self, expr, timeout=20.0):
        r = self.s.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True,
                                             "userGesture": False}, timeout=timeout)
        if r.get("exceptionDetails"):
            ex = r["exceptionDetails"]
            raise KartaError(((ex.get("exception") or {}).get("description") or ex.get("text") or "chyba JS")[:200])
        return (r.get("result") or {}).get("value")

    def js(self, code):
        """Jako Safari: výsledek jako text, None = nejde."""
        try:
            v = self.eval(code)
        except Zavreno:
            raise
        except CDPError:
            return None
        if v is None:
            return ""
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (dict, list)):
            return json.dumps(v, ensure_ascii=False)
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    def open(self, url, timeout=8.0, on_tick=None):
        self._fresh = self.js("window.__tvorStary=1;'1'") == "1"
        r = self.s.call("Page.navigate", {"url": url}, timeout=max(10.0, timeout))
        if r.get("errorText"):
            raise KartaError("stránka nejde otevřít (%s)" % r["errorText"])
        return self.wait(timeout, on_tick)

    def wait(self, timeout=8.0, on_tick=None):
        end = time.monotonic() + timeout
        self.sleep(SETTLE[0])
        tick = 0.0
        while time.monotonic() < end:
            st = self.js("document.readyState + '|' + ((document.body && document.body.innerText) || '').length"
                         " + '|' + (window.__tvorStary ? 1 : 0)")
            if st is None:
                self.sleep(SETTLE[1])
                continue
            state, _, rest = st.partition("|")
            n, _, old = rest.partition("|")
            if old == "1" and self._fresh:
                self.sleep(SETTLE[1])
                continue
            if on_tick and time.monotonic() - tick > 0.5:
                tick = time.monotonic()
                try:
                    on_tick()
                except Exception:
                    pass
            if state == "complete" or (state == "interactive" and n.isdigit() and int(n) > 300):
                return True
            self.sleep(SETTLE[1])
        return False

    def info(self):
        v = self.eval("location.href + '\\n' + document.title") or ""
        url, _, title = str(v).partition("\n")
        return url.strip(), " ".join(title.split())

    def text(self):
        return str(self.eval("document.body ? document.body.innerText : ''", timeout=30) or "")

    def source(self):
        return str(self.eval("document.documentElement ? document.documentElement.outerHTML : ''", timeout=30) or "")

    def rect(self):
        """(x, y, w, h) okna na obrazovce."""
        if self.wid is not None and self.p is not None and self.p.br is not None:
            try:
                b = self.p.br.call("Browser.getWindowBounds", {"windowId": self.wid})["bounds"]
                return float(b["left"]), float(b["top"]), float(b["width"]), float(b["height"])
            except (CDPError, KeyError):
                pass
        return tuple(float(v) for v in (self.rect0 or (460, 80, 940, 700)))

    def dopredu(self):
        """Okno klona dopředu (Chrome ho zvedne nad ostatní okna), ať je na monitoru vidět, co klon dělá."""
        try:
            self.s.call("Page.bringToFront", timeout=10)
        except CDPError:
            return False
        self._aktivuj_aplikaci()                # bringToFront nezvedne Chrome nad jinou aktivní aplikaci (Kalkulačka)
        return True

    def _aktivuj_aplikaci(self):
        """macOS: Tvorův Chrome jako aktivní aplikace (podle pid procesu prohlížeče z CDP)."""
        if sys.platform != "darwin" or self.p is None or self.p.br is None:
            return False
        try:
            pid = getattr(self.p, "_pid_prohlizece", None)
            if not pid:
                info = self.p.br.call("SystemInfo.getProcessInfo", timeout=5) or {}
                pid = next((int(x.get("id")) for x in info.get("processInfo", []) if x.get("type") == "browser"), None)
                self.p._pid_prohlizece = pid
            if not pid:
                return False
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            return bool(app is not None and app.activateWithOptions_(2))   # 2 = IgnoringOtherApps
        except Exception:
            return False

    def posad(self, rect):
        """Okno do dlaždice klona."""
        self.rect0 = tuple(int(v) for v in rect)
        if self.wid is None or self.p is None or self.p.br is None:
            return False
        x, y, w, h = self.rect0
        try:
            self.p.br.call("Browser.setWindowBounds", {"windowId": self.wid, "bounds": {"windowState": "normal"}})
            self.p.br.call("Browser.setWindowBounds", {"windowId": self.wid, "bounds": {
                "left": x, "top": y, "width": w, "height": h}})
            return True
        except CDPError:
            return False

    def obsah(self):
        """Kde je obsah okna na obrazovce a jak je velký: (x, y, šířka, výška) – pro kurzor a pavouka v overlayi."""
        v = self.eval("JSON.stringify([screenX + Math.max(0, (outerWidth - innerWidth) / 2), "
                      "screenY + Math.max(0, outerHeight - innerHeight), innerWidth, innerHeight])")
        try:
            x, y, w, h = json.loads(v)
            return float(x), float(y), float(w), float(h)
        except (TypeError, ValueError):
            r = self.rect()
            return r[0], r[1] + 80.0, r[2], max(100.0, r[3] - 80.0)

    def viewport(self):
        v = self.eval("JSON.stringify([innerWidth, innerHeight])")
        try:
            w, h = json.loads(v)
            return int(w), int(h)
        except (TypeError, ValueError):
            return 800, 600

    def viditelne(self):
        """Okno klona je na monitoru (dlaždice vedle ostatních) – pavouk u něj klidně ukazuje a ťuká."""
        return True

    def scroll(self, dy):
        w, h = self.viewport()
        self.kolecko(w / 2.0, h / 2.0, 0, dy)
        return True

    # --- kontaktní brána ---------------------------------------------------------------------------
    gen = None          # generace úkolu (kontakt.generace() na začátku úkolu); None = zachytit na začátku akce

    def _kontakt(self, druh, kontakt_=None):
        """Identita vstupu zachycená na ZAČÁTKU akce (před pohybem kurzoru) – Stop během pohybu ji zneplatní."""
        if kontakt_ is not None:
            return kontakt_
        return kontakt.Kontakt(druh, gen=getattr(self, "gen", None))

    def _brana(self, k, vstup, over=None):
        """Vydá vstup přes kontakt.provest (právě jednou, jen v platné generaci, po kontrole cíle).
        Výjimky samotného vstupu (Zavreno, CDPError) projdou beze změny.  Odmítnutí → KontaktOdmitnut;
        druhá událost se stejným kontaktem → None (nic se nevydá podruhé)."""
        chyba = []

        def obal():
            try:
                return vstup()
            except BaseException as e:      # noqa: BLE001 – předat volajícímu původní výjimku
                chyba.append(e)
                return None
        vysl, hodnota = kontakt.provest(k, obal, potvrzeno=True, overlay_bezi=False, over=over)
        if chyba:
            raise chyba[0]
        if vysl == kontakt.SPLNENO:
            return hodnota
        if vysl == kontakt.DUPLICITA:
            return None
        if vysl == kontakt.PRERUSENO:
            raise Prerusen(vysl, PRERUSENO_TEXT)
        raise KontaktOdmitnut(vysl, hodnota if isinstance(hodnota, str) and hodnota else ODMITNUTO_TEXT)

    def _zivy(self, gen):
        if not kontakt.platna(gen):
            raise Prerusen(kontakt.PRERUSENO, PRERUSENO_TEXT)

    def _cil_zapamatuj(self, x, y, k):
        """Prvek v bodě (x, y) si stránka zapamatuje (pod klíčem kontaktu).  False = v bodě nic není nebo to nejde
        ověřit – pak se kontrola vynechá (stejně jako dřív)."""
        try:
            return self.eval(_CIL_ZAPAMATUJ_JS % (float(x), float(y), json.dumps(k.klic)), timeout=5) == 1
        except Zavreno:
            raise
        except CDPError:
            return False

    def _cil_over(self, x, y, k):
        """Těsně před stiskem: je v bodě pořád tentýž prvek (nebo jeho potomek / stejné tlačítko)?  Stránka se
        mezitím přenačetla nebo prvek zmizel → ne."""
        v = self.eval(_CIL_OVER_JS % (float(x), float(y), json.dumps(k.klic)), timeout=5)
        return True if v == "ok" else ODMITNUTO_TEXT

    # --- myš ------------------------------------------------------------------------------------------
    def _mouse(self, typ, x, y, **kw):
        p = {"type": typ, "x": round(float(x), 2), "y": round(float(y), 2), "modifiers": kw.pop("modifiers", 0)}
        p.update(kw)
        self.s.call("Input.dispatchMouseEvent", p, timeout=10)

    def _oznam(self, x, y, ms, akce):
        if self.na_kurzor is not None:
            try:
                self.na_kurzor(x, y, ms, akce)
            except Exception:
                pass

    def presun(self, x, y, ms=None, akce="move", gen=None):
        """Kurzor klona dojede lidským obloukem (mouseMoved po cestě – stránka vidí opravdový pohyb).
        gen = generace akce: po Stop se pohyb zastaví (Prerusen) a nic dalšího se nevydá."""
        x, y = float(x), float(y)
        if self.mys is None:
            w, h = self.viewport()
            self.mys = (w * self.rng.uniform(0.35, 0.65), h * self.rng.uniform(0.3, 0.6))
        d = math.hypot(x - self.mys[0], y - self.mys[1])
        if ms is None:
            ms = min(900.0, 180.0 + d * 0.9) * self.rng.uniform(0.85, 1.2)
        self._oznam(x, y, ms, akce)
        n = int(max(4, min(40, d / 18.0)))
        dt = ms / 1000.0 / n
        for px, py in _krivka(self.mys, (x, y), n, self.rng):
            if gen is not None and not kontakt.platna(gen):
                self.mys = (px, py)
                raise Prerusen(kontakt.PRERUSENO, PRERUSENO_TEXT)
            self._mouse("mouseMoved", px, py, buttons=self.tlacitka, button="left" if self.tlacitka else "none")
            self.sleep(dt)
        self.mys = (x, y)

    def klik(self, x, y, button="left", count=1, mods=0, kontakt_=None):
        """Klik přes kontaktní bránu: generace se zachytí PŘED pohybem kurzoru a prvek v bodě kliku se zapamatuje;
        těsně před stiskem se ověří, že je pořád na místě.  Jinak se nic nestiskne (KontaktOdmitnut / Prerusen)."""
        k = self._kontakt("click", kontakt_)
        self._zivy(k.gen)
        hlidat = self._cil_zapamatuj(x, y, k)
        self.presun(x, y, akce="click", gen=k.gen)
        self.sleep(self.rng.uniform(0.04, 0.12))
        bit = {"left": 1, "right": 2, "middle": 4}.get(button, 1)

        def stisk():
            for c in range(1, int(count) + 1):
                self._mouse("mousePressed", x, y, button=button, buttons=bit, clickCount=c, modifiers=mods)
                self.sleep(self.rng.uniform(0.05, 0.11))
                self._mouse("mouseReleased", x, y, button=button, buttons=0, clickCount=c, modifiers=mods)
                if c < count:
                    self.sleep(self.rng.uniform(0.06, 0.1))
            return True
        return self._brana(k, stisk, over=(lambda: self._cil_over(x, y, k)) if hlidat else None)

    def mys_dolu(self, mods=0, kontakt_=None):
        x, y = self.mys or (10.0, 10.0)
        k = self._kontakt("mouse_down", kontakt_)

        def dolu():
            self.tlacitka = 1
            self._mouse("mousePressed", x, y, button="left", buttons=1, clickCount=1, modifiers=mods)
            return True
        return self._brana(k, dolu)

    def mys_nahoru(self, mods=0):
        """Uvolnění tlačítka bránou nejde: držené tlačítko se pustí vždy (i po Stop), jinak by zůstalo viset."""
        x, y = self.mys or (10.0, 10.0)
        self.tlacitka = 0
        self._mouse("mouseReleased", x, y, button="left", buttons=0, clickCount=1, modifiers=mods)

    def tah(self, x0, y0, x1, y1, mods=0, ms=500.0, kontakt_=None):
        k = self._kontakt("drag", kontakt_)
        self._zivy(k.gen)
        hlidat = self._cil_zapamatuj(x0, y0, k)
        self.presun(x0, y0, gen=k.gen)

        def tahni():
            self.tlacitka = 1
            self._mouse("mousePressed", x0, y0, button="left", buttons=1, clickCount=1, modifiers=mods)
            try:
                self.presun(x1, y1, ms=ms, akce="drag", gen=k.gen)
            finally:
                self.mys_nahoru(mods)
            return True
        return self._brana(k, tahni, over=(lambda: self._cil_over(x0, y0, k)) if hlidat else None)

    def kolecko(self, x, y, dx=0.0, dy=0.0, stop=None, kontakt_=None):
        """Posun kolečkem po kouscích (jako prst na trackpadu)."""
        k = self._kontakt("scroll", kontakt_)
        self._zivy(k.gen)
        self.presun(x, y, akce="scroll", gen=k.gen)

        def tocit():
            zbyva_x, zbyva_y = float(dx), float(dy)
            while abs(zbyva_x) > 0.5 or abs(zbyva_y) > 0.5:
                if (stop is not None and stop.is_set()) or not kontakt.platna(k.gen):
                    break
                kx = max(-120.0, min(120.0, zbyva_x))
                ky = max(-120.0, min(120.0, zbyva_y))
                self._mouse("mouseWheel", x, y, deltaX=kx, deltaY=ky)
                zbyva_x -= kx
                zbyva_y -= ky
                self.sleep(self.rng.uniform(0.025, 0.05))
            return True
        return self._brana(k, tocit)

    # --- klávesnice -----------------------------------------------------------------------------------
    def klavesa(self, combo, repeat=1, stop=None, kontakt_=None):
        mods, key, code, vk, text = rozloz_klavesu(combo)
        cmd = None
        if IS_MAC:
            cmd = _MAC_CMD.get("%d+%s" % (mods, code)) or (_MAC_CMD.get(key) if not (mods & ~8) else None)
        k = self._kontakt("key", kontakt_)

        def uhozy():
            for _ in range(max(1, int(repeat or 1))):
                if (stop is not None and stop.is_set()) or not kontakt.platna(k.gen):
                    break
                down = {"type": "keyDown" if text else "rawKeyDown", "modifiers": mods, "key": key, "code": code,
                        "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk}
                if text:
                    down.update(text=text, unmodifiedText=text)
                if cmd:
                    down["commands"] = [cmd]
                self.s.call("Input.dispatchKeyEvent", down, timeout=10)
                self.sleep(self.rng.uniform(0.03, 0.07))
                self.s.call("Input.dispatchKeyEvent", {"type": "keyUp", "modifiers": mods, "key": key, "code": code,
                                                       "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk},
                            timeout=10)
                self.sleep(self.rng.uniform(0.04, 0.09))
            return True
        return self._brana(k, uhozy)

    def vloz_tajne(self, text, kontakt_=None):
        """Heslo do pole najednou (Input.insertText): stránka ho bere jako vstup, Tvor ho nikam nehlásí – ani
        kurzoru klona, ani do logu."""
        k = self._kontakt("type", kontakt_)
        return self._brana(k, lambda: self.s.call("Input.insertText", {"text": str(text or "")}, timeout=10) or True)

    def pis(self, text, stop=None, cps=None, kontakt_=None):
        """Píše po znacích lidským tempem.  Znaky z anglické klávesnice jako úhozy, ostatní (háčky, čárky,
        emoji) jako vložený text – obojí stránka bere jako opravdový vstup.  Celé psaní je jeden kontakt;
        po Stop (nová generace) se další znak už nenapíše."""
        cps = cps or self.rng.uniform(9.0, 14.0)
        k = self._kontakt("type", kontakt_)

        def znaky():
            for ch in str(text or ""):
                if (stop is not None and stop.is_set()) or not kontakt.platna(k.gen):
                    return False
                if ch in "\r\n":
                    self.klavesa("Return", kontakt_=kontakt.Kontakt("key", gen=k.gen))
                    continue
                if ch.isascii() and (ch.isalnum() or ch in " .,-!?;:'\"()/@#&*+=_%"):
                    d = {"type": "keyDown", "key": ch, "text": ch, "unmodifiedText": ch}
                    if ch.isalpha():
                        d.update(code="Key" + ch.upper(), windowsVirtualKeyCode=ord(ch.upper()))
                    elif ch.isdigit():
                        d.update(code="Digit" + ch, windowsVirtualKeyCode=ord(ch))
                    elif ch == " ":
                        d.update(code="Space", windowsVirtualKeyCode=32)
                    self.s.call("Input.dispatchKeyEvent", d, timeout=10)
                    up = {k2: v for k2, v in d.items() if k2 not in ("text", "unmodifiedText")}
                    up["type"] = "keyUp"
                    self.s.call("Input.dispatchKeyEvent", up, timeout=10)
                else:
                    self.s.call("Input.insertText", {"text": ch}, timeout=10)
                pauza = 1.0 / cps * self.rng.uniform(0.6, 1.5)
                if ch == " " and self.rng.random() < 0.12:
                    pauza += self.rng.uniform(0.15, 0.4)          # občas se zamyslí mezi slovy
                self.sleep(pauza)
            return True
        r = self._brana(k, znaky)
        if r is False and (stop is None or not stop.is_set()):
            raise Prerusen(kontakt.PRERUSENO, PRERUSENO_TEXT)
        return r

    # --- snímky a prvky -------------------------------------------------------------------------------
    def snimek(self, w=None, h=None, clip=None):
        """PNG jen tohohle okna (i když je za jinými).  clip=(x0, y0, x1, y1) v CSS px viewportu."""
        vw, vh = self.viewport()
        x0, y0, x1, y1 = clip or (0, 0, vw, vh)
        cw, ch = max(1.0, x1 - x0), max(1.0, y1 - y0)
        scale = min((w or cw) / cw, (h or ch) / ch)
        sx, sy, dpr = (json.loads(self.eval("JSON.stringify([scrollX, scrollY, devicePixelRatio || 1])") or "[0,0,1]")
                       + [1])[:3]
        try:                                   # Retina: snímek by byl dpr× větší (2908 px → API ho odmítne, 400)
            dpr = float(dpr) if float(dpr) > 0 else 1.0
        except (TypeError, ValueError):
            dpr = 1.0
        scale = scale / dpr
        if max(cw, ch) * scale * dpr > MAX_SNIMEK_PX:
            scale = MAX_SNIMEK_PX / (max(cw, ch) * dpr)
        r = self.s.call("Page.captureScreenshot", {"format": "png", "fromSurface": True, "clip": {
            "x": float(x0) + sx, "y": float(y0) + sy, "width": float(cw), "height": float(ch), "scale": float(scale)}},
            timeout=30)
        return base64.b64decode(r.get("data") or "")

    def prvek_na(self, x, y):
        """Popis prvku v bodě (jako přístupnost macOS: role, popisky, text) – kontrola pravidel před klikem."""
        v = self.eval(_PRVEK_JS % (float(x), float(y)))
        try:
            return json.loads(v) if v else None
        except ValueError:
            return None

    def fokus(self):
        v = self.eval(_PRVEK_JS % (-1.0, -1.0))
        try:
            return json.loads(v) if v else None
        except ValueError:
            return None

    def zavri(self):
        try:
            self.s.zavri()
        except Exception:
            pass

    # --- přepínače, hodnoty, najetí (interakce.py) ----------------------------------------------------
    def stav_prvku(self, selector):
        """Stav prvku podle CSS selektoru: checked / aria-checked, aria-expanded, value, min, max, step, type,
        disabled, jednotka.  None = prvek není nebo stav nejde přečíst."""
        import interakce
        try:
            v = self.eval(interakce.STAV_JS % json.dumps(str(selector)), timeout=10)
        except Zavreno:
            raise
        except CDPError:
            return None
        try:
            return json.loads(v) if v else None
        except (TypeError, ValueError):
            return None

    def najed(self, x, y, kontakt_=None):
        """Najetí kurzorem (hover): mouseMoved obloukem až na (x, y) – jeden kontakt přes bránu, bez stisku.
        Před pohybem se zapamatuje prvek v bodě a těsně před vstupem se ověří, že je pořád tam."""
        k = self._kontakt("hover", kontakt_)
        self._zivy(k.gen)
        hlidat = self._cil_zapamatuj(x, y, k)

        def jed():
            self.presun(x, y, akce="hover", gen=k.gen)
            self._mouse("mouseMoved", x, y, buttons=self.tlacitka, button="none")
            return True
        return self._brana(k, jed, over=(lambda: self._cil_over(x, y, k)) if hlidat else None)

    def nastav_hodnotu(self, selector, hodnota, kontakt_=None):
        """Hodnota pole (posuvník, číslo, datum) nativním setterem + události input/change – jeden kontakt přes
        bránu.  → nová hodnota pole (text), None = nevydáno / prvek nejde nastavit."""
        import interakce
        k = self._kontakt("set_value", kontakt_)
        self._zivy(k.gen)
        sel = json.dumps(str(selector))

        def over():
            return True if self.stav_prvku(selector) else "Prvek zmizel – hodnotu jsem nenastavil."
        return self._brana(k, lambda: self.eval(interakce.NASTAV_JS % (sel, json.dumps(str(hodnota))), timeout=10),
                           over=over)

    # --- textová pole: čtení, výběr, vkládání (interakce.napis / nahrad_slovo) ---------------------------
    def text_pole(self, selector):
        """Text pole (textarea, input, contenteditable), výběr [začátek, konec] v kódových bodech, zda je pole
        aktivní a jeho druh.  None = pole není nebo nejde přečíst."""
        import interakce
        try:
            v = self.eval(interakce._textpole_js(selector), timeout=10)
        except Zavreno:
            raise
        except CDPError:
            return None
        try:
            return json.loads(v) if v else None
        except (TypeError, ValueError):
            return None

    def vyber_v_poli(self, selector, a, b, over=None, kontakt_=None):
        """Označí v poli přesně úsek [a, b) (a == b → jen kurzor) – jeden kontakt přes bránu.  Těsně před vstupem
        se ověří, že pole pořád je (a volitelně over()).  → stav pole po označení, None = nevydáno."""
        import interakce
        k = self._kontakt("select", kontakt_)
        self._zivy(k.gen)

        def kontrola():
            if not self.text_pole(selector):
                return "Pole zmizelo – nic jsem neoznačil."
            return over() if over is not None else True

        def vyber():
            v = self.eval(interakce._textpole_js(selector, "vyber", a, b), timeout=10)
            return json.loads(v) if v else None
        return self._brana(k, vyber, over=kontrola)

    def vloz_text(self, text, over=None, kontakt_=None):
        """Jeden kus textu (grafém nebo blok) na místo kurzoru / výběru – jeden kontakt.  Jeden znak anglické
        klávesnice jako úhoz, konec řádku jako Return, jinak Input.insertText celého kusu najednou (grafém se
        nikdy nerozdělí; schránka se nepoužije).  over() = kontrola pole těsně před vstupem."""
        text = str(text or "")
        k = self._kontakt("type", kontakt_)
        self._zivy(k.gen)

        def vstup():
            if text in ("\n", "\r\n", "\r"):
                mods, key, code, vk, t = rozloz_klavesu("Return")
                d = {"type": "keyDown", "modifiers": mods, "key": key, "code": code, "windowsVirtualKeyCode": vk,
                     "nativeVirtualKeyCode": vk}
                if t:
                    d.update(text=t, unmodifiedText=t)
                self.s.call("Input.dispatchKeyEvent", d, timeout=10)
                self.s.call("Input.dispatchKeyEvent", {"type": "keyUp", "modifiers": mods, "key": key, "code": code,
                                                       "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk},
                            timeout=10)
            elif len(text) == 1 and text.isascii() and (text.isalnum() or text in " .,-!?;:'\"()/@#&*+=_%"):
                d = {"type": "keyDown", "key": text, "text": text, "unmodifiedText": text}
                if text.isalpha():
                    d.update(code="Key" + text.upper(), windowsVirtualKeyCode=ord(text.upper()))
                elif text.isdigit():
                    d.update(code="Digit" + text, windowsVirtualKeyCode=ord(text))
                elif text == " ":
                    d.update(code="Space", windowsVirtualKeyCode=32)
                self.s.call("Input.dispatchKeyEvent", d, timeout=10)
                up = {k2: v for k2, v in d.items() if k2 not in ("text", "unmodifiedText")}
                up["type"] = "keyUp"
                self.s.call("Input.dispatchKeyEvent", up, timeout=10)
            else:
                self.s.call("Input.insertText", {"text": text}, timeout=10)
            return True
        return self._brana(k, vstup, over=over)


_PRVEK_JS = r"""(function(x, y){
  let e = x < 0 ? document.activeElement : document.elementFromPoint(x, y);
  if (!e) return '';
  const pick = el => el && (el.closest('a,button,[role=button],[role=link],[role=textbox],[role=checkbox],[role=menuitem],[role=tab],input,textarea,select,[contenteditable=true],[aria-label]') || el);
  e = pick(e);
  const t = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 200);
  const role = e.getAttribute('role') || ({A: 'link', BUTTON: 'button', INPUT: 'textbox', TEXTAREA: 'textbox', SELECT: 'popup'}[e.tagName] || (e.isContentEditable ? 'textbox' : e.tagName.toLowerCase()));
  const ax = {button: 'AXButton', link: 'AXLink', textbox: e.tagName === 'TEXTAREA' || e.isContentEditable ? 'AXTextArea' : 'AXTextField', checkbox: 'AXCheckBox', menuitem: 'AXMenuItem', tab: 'AXRadioButton', popup: 'AXPopUpButton'}[role] || 'AXGroup';
  const p = e.parentElement && pick(e.parentElement.closest('[aria-label],[role=article],[role=dialog]'));
  const r = e.getBoundingClientRect();
  return JSON.stringify({role: ax, subrole: e.type === 'password' ? 'AXSecureTextField' : '', title: t(e.getAttribute('aria-label') || e.title),
    description: t(e.getAttribute('aria-description') || ''), text: t(e.innerText || e.value || ''), placeholder: t(e.getAttribute('placeholder') || e.getAttribute('aria-placeholder')),
    value: e.isContentEditable || e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' ? t(e.value || e.innerText) : '',
    autocomplete: e.getAttribute('autocomplete') || '', dom_id: e.id || '', href: e.href || '',
    parent_title: p ? t(p.getAttribute('aria-label')) : '', frame: [r.left, r.top, r.width, r.height]});
})(%s, %s)"""
