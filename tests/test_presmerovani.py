# -*- coding: utf-8 -*-
"""Přesměrování a zrušení dotyku (zadání, oddíl 3 bod 3) a restart po aktualizaci jen v klidu (oddíl 11).

Overlay.click(track=…): posun cíle během cesty → 'retarget' se stejným id a novým bodem, on_tap jednou;
zmizení cíle → 'abort', on_tap 0×; bez track beze změny.  App._aktualizace_tik: restart se nespustí, když běží
úkol, čeká otázka majiteli, chapadla mají rozpracovaný povel nebo ve frontě čeká úkol.
Spuštění: python3 tests/test_presmerovani.py [cesta k agent/]"""
import json
import os
import sys
import tempfile
import threading
import time

AGENT = sys.argv[1] if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else \
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent")
sys.path.insert(0, AGENT)
os.environ.setdefault("SPIDER_NO_LOG", "1")
import agent as AG  # noqa: E402
import kontakt as K  # noqa: E402

chyby = 0


def ok(c, msg):
    global chyby
    print(("ok   " if c else "FAIL ") + msg)
    if not c:
        chyby += 1


# falešný overlay.py: click potvrdí dotykem až po DOTYK_S (mezitím přijímá retarget/abort jako spider_core)
FAKE = r'''
import json, sys, threading, time
log = open(sys.argv[1], "a", encoding="utf-8")
DOTYK_S = float(sys.argv[2])
lock = threading.Lock()
zrus = set()
def out(m):
    with lock:
        print(json.dumps(m), flush=True)
def dotyk(i):
    time.sleep(DOTYK_S)
    if i in zrus:
        return
    out({"ack": i, "event": "tap"})
    out({"ack": i, "event": "done"})
print(json.dumps({"ready": True, "screen": [1280, 800], "panel": False}), flush=True)
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    m = json.loads(line)
    log.write(json.dumps(m, ensure_ascii=False) + "\n"); log.flush()
    c, i = m.get("cmd"), m.get("id")
    if c == "quit":
        break
    if c in ("click", "tap") and i is not None:
        threading.Thread(target=dotyk, args=(i,), daemon=True).start()
    elif c == "retarget":
        out({"ack": i, "event": "retargeted"})
    elif c == "abort":
        zrus.add(i)
        out({"ack": i, "event": "cancelled"})
'''


def overlay(dotyk_s=0.6):
    d = tempfile.mkdtemp()
    skript, log = os.path.join(d, "fake_track.py"), os.path.join(d, "log.jsonl")
    with open(skript, "w", encoding="utf-8") as f:
        f.write(FAKE)
    ov = AG.Overlay(cmd=[sys.executable, skript, log, str(dotyk_s)])
    assert ov.wait_ready(5), "falešný overlay nenaběhl"
    return ov, log


def povely(log):
    time.sleep(0.15)
    with open(log, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# ------------------------------------------------------------------ 1) cíl se posune → retarget, on_tap 1×
K._reset_pro_testy()
ov, log = overlay()
volani, taps = [0], []


def track_posun():
    volani[0] += 1
    return (100.0, 100.0) if volani[0] < 2 else (150.0, 120.0)


r = ov.click(100, 100, on_tap=lambda: taps.append(1) or "klik", track=track_posun)
p = povely(log)
klik = [m for m in p if m.get("cmd") == "click"]
ret = [m for m in p if m.get("cmd") == "retarget"]
ok(len(klik) == 1, "odešel jeden click")
ok(len(ret) == 1 and ret[0]["id"] == klik[0]["id"], "retarget se stejným id jako click: %s" % ret)
ok(ret and (ret[0]["x"], ret[0]["y"]) == (150.0, 120.0), "retarget nese nový bod")
ok(taps == [1] and r == "klik", "on_tap proběhl právě jednou (%s, %r)" % (taps, r))
ok(not [m for m in p if m.get("cmd") == "abort"], "žádný abort")
ok(volani[0] >= 2, "track se během čekání ptal opakovaně (%d×)" % volani[0])
ok(ov.last_pt[:2] == (150.0, 120.0), "last_pt = nový bod")

# drobné chvění (≤ 3 px) trajektorii neopravuje
volani[0] = 0
taps.clear()
open(log, "w").close()
ov.click(200, 200, on_tap=lambda: taps.append(1), track=lambda: (201.5, 198.5))
p = povely(log)
ok(not [m for m in p if m.get("cmd") == "retarget"] and taps == [1], "posun do 3 px → bez retarget, on_tap 1×")

# ------------------------------------------------------------------ 2) cíl zmizí → abort, on_tap 0×
volani[0] = 0
taps.clear()
open(log, "w").close()
vysledky = []
puvodni = K.provest


def provest(*a, **kw):
    v = puvodni(*a, **kw)
    vysledky.append(v[0])
    return v


K.provest = provest
try:
    def track_zmizi():
        volani[0] += 1
        return (100.0, 100.0) if volani[0] < 2 else None
    t0 = time.monotonic()
    r = ov.click(100, 100, on_tap=lambda: taps.append(1) or "klik", track=track_zmizi)
    trvalo = time.monotonic() - t0
finally:
    K.provest = puvodni
p = povely(log)
klik = [m for m in p if m.get("cmd") == "click"]
ab = [m for m in p if m.get("cmd") == "abort"]
ok(len(ab) == 1 and ab[0]["id"] == klik[0]["id"], "abort se stejným id jako click: %s" % ab)
ok(taps == [] and r is None, "on_tap se nezavolal (%s)" % taps)
ok(vysledky == [K.ZAMITNUTO], "brána vrátila ZAMITNUTO: %s" % vysledky)
ok(trvalo < 2.0, "po abortu se nečeká na timeout (%.2f s)" % trvalo)
time.sleep(0.7)
ok(not ov._acks, "potvrzení uklizená (pozdní tap se nezapočítal): %s" % ov._acks)

# ------------------------------------------------------------------ 3) bez track beze změny
taps.clear()
open(log, "w").close()
r = ov.click(300, 300, on_tap=lambda: taps.append(1) or "ok")
p = povely(log)
ok([m["cmd"] for m in p] == ["click"], "bez track odešel jen click: %s" % [m["cmd"] for m in p])
ok(taps == [1] and r == "ok", "bez track on_tap jednou")

# chyba v track() nic neruší – letí se dál na poslední bod
taps.clear()
open(log, "w").close()


def track_chyba():
    raise RuntimeError("stránka se zrovna načítá")


ov.click(300, 300, on_tap=lambda: taps.append(1), track=track_chyba)
p = povely(log)
ok([m["cmd"] for m in p] == ["click"] and taps == [1], "chyba v track → bez retarget/abort, on_tap 1×")

# ------------------------------------------------------------------ 4) Stop během čekání čekání hned ukončí
taps.clear()
ov.T_CLICK = 30.0
ov2, log2 = overlay(dotyk_s=20.0)                 # dotyk nikdy nepřijde včas
ov2.T_CLICK = 30.0
threading.Timer(0.3, AG.CA.request_stop).start()
t0 = time.monotonic()
ov2.click(10, 10, on_tap=lambda: taps.append(1), track=lambda: (10.0, 10.0))
trvalo = time.monotonic() - t0
AG.CA.clear_stop()
ok(trvalo < 2.0 and taps == [], "Stop ukončí čekání s track (%.2f s), on_tap 0×" % trvalo)
ok(not ov2.rozpracovano, "po kliku není rozpracovaný povel")
ov2.close()
ov.close()

# ------------------------------------------------------------------ 5) Spider._pw_track: přepočet bodu jako u kliku
sp = AG.Spider.__new__(AG.Spider)
sp.vw, sp.vh = 800, 600
sp.offset, sp._offset_dirty, sp._offset_at = (50.0, 100.0), False, time.monotonic() + 1e6
stav = {"r": {"left": 10, "top": 20, "width": 200, "height": 40}}


class Page:
    def evaluate(self, expr, arg=None):
        if expr == AG.PW_TRACK_JS:
            if stav["r"] == "chyba":
                raise RuntimeError("Execution context was destroyed")
            return stav["r"]
        return None


sp.page = Page()
sp._closed = lambda e: False
cil = [70.0, 40.0]
tr = sp._pw_track('[data-spider-target="1"]', cil)
ok(tr() == (50 + 10 + 60, 100 + 20 + 20), "track = to_screen(left + min(w/2, 60), top + h/2)")
stav["r"] = {"left": 100, "top": 300, "width": 40, "height": 10}
ok(tr() == (50 + 120, 100 + 305) and cil == [120.0, 305.0], "posun prvku → nový bod i cíl skutečného kliku")
stav["r"] = "chyba"
ok(tr() == (170.0, 405.0), "stránka se nedá zeptat → poslední známý bod (nic se neruší)")
stav["r"] = None
ok(tr() is None, "prvek zmizel / vyměnil se → None")
stav["r"] = {"left": 10, "top": 900, "width": 40, "height": 10}
ok(tr() is None, "prvek odjel z výřezu → None")

# Safari: SF_TRACK_JS
last = [5.0, 6.0]


class SF:
    odp = '{"x": 40, "y": 50}'

    def js(self, code):
        assert code == AG.SF_TRACK_JS
        if self.odp == "chyba":
            raise RuntimeError("AppleScript")
        return self.odp


sf = SF()
tr = AG.Spider._sf_track(sf, last)
ok(tr() == (40.0, 50.0), "Safari: bod ze SF_TRACK_JS")
sf.odp = "chyba"
ok(tr() == (40.0, 50.0), "Safari: chyba dotazu → poslední bod")
sf.odp = "null"
ok(tr() is None, "Safari: odkaz zmizel → None")

# ------------------------------------------------------------------ 6) restart po aktualizaci jen v klidu
import aktualizace  # noqa: E402

restarty, tiky = [], []


def tik(klid_s=None, bezi=False):
    tiky.append(bezi)
    return None if bezi else "restart"


aktualizace.tik = tik
aktualizace.naplanuj_restart = lambda: restarty.append(1)
aktualizace.hlaseni = lambda: ""
aktualizace.zapnuto = lambda: True
AG.socialni.klid_s = lambda: 9999.0
AG.socialni.bezi = lambda: None
AG.prodej.fronta = lambda: []


class OV:
    def __init__(self):
        import queue
        self.inbox = queue.Queue()
        self.poslano = []
        self._otazky = self._povely = 0

    ceka_na_majitele = property(lambda s: s._otazky > 0)
    rozpracovano = property(lambda s: s._povely > 0)

    def say(self, *a, **k):
        pass

    def send(self, cmd, **kw):
        self.poslano.append((cmd, kw))


def app():
    a = AG.App.__new__(AG.App)
    a.overlay, a.running, a.unfinished = OV(), False, None
    return a


a = app()
a.running = True
a._aktualizace_tik()
ok(restarty == [] and tiky[-1] is True, "běží úkol → nestahuje se ani nerestartuje")

a = app()
a.overlay._otazky = 1
a._aktualizace_tik()
ok(restarty == [], "čeká otázka majiteli (ask / Ano-Ne) → bez restartu")

a = app()
a.overlay._povely = 1
a._aktualizace_tik()
ok(restarty == [], "chapadla mají rozpracovaný povel → bez restartu")

a = app()
a.overlay.inbox.put({"task": "najdi něco"})
a._aktualizace_tik()
ok(restarty == [], "ve frontě čeká úkol → bez restartu")

a = app()
a.unfinished = {"task": "x", "t": time.monotonic()}
a._aktualizace_tik()
ok(restarty == [], "čerstvě přerušený úkol (pokračuj) → bez restartu")

AG.prodej.fronta = lambda: [{"id": "n1", "stav": "odesila"}]
a = app()
a._aktualizace_tik()
ok(restarty == [], "odesílá se schválená zpráva → bez restartu")
AG.prodej.fronta = lambda: [{"id": "n1", "stav": "ceka"}]

# stažená verze, ale mezitím začal úkol → restart počká, pak proběhne v klidu
a = app()
puv_tik = aktualizace.tik


def tik_a_ukol(klid_s=None, bezi=False):
    a.running = True                                   # během stahování přišel úkol
    return "restart"


aktualizace.tik = tik_a_ukol
a._aktualizace_tik()
ok(restarty == [] and a._restart_ceka, "úkol začal během stahování → restart odložen")
ok(any(c == "busy" for c, _ in a.overlay.poslano) is False, "během úkolu se do Doupěte busy neposílá")
aktualizace.tik = puv_tik
a.running = False
a._aktualizace_tik()
ok(restarty == [1] and a.overlay.inbox.get_nowait() == {"quit": True}, "v klidu odložený restart proběhne")
ok(any(c == "busy" and "aktualizace" in kw for c, kw in a.overlay.poslano), "stav aktualizace šel do Doupěte")

restarty.clear()
a = app()
a._aktualizace_tik()
ok(restarty == [1], "nic neběží, karta Ke schválení jen čeká (je na disku) → restart")

# hlášení aktualizace do Doupěte (jen při změně)
a = app()
aktualizace.tik = lambda **kw: None
aktualizace.hlaseni = lambda: "Aktualizace se nepovedla: lokální změny"
a._aktualizace_tik()
a._aktualizace_tik()
hl = [kw for c, kw in a.overlay.poslano if c == "busy"]
ok(len(hl) == 1 and hl[0]["aktualizace"].startswith("Aktualizace se nepovedla"), "hlášení v Doupěti jednou: %s" % hl)

print("\n%s" % ("VŠE OK" if not chyby else "%d CHYB" % chyby))
sys.exit(1 if chyby else 0)
