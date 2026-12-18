# Opravy podle záznamu obrazovky 16. 12. 2026 (tvor hledal šest článků o kávě):
#  - pohyb myší majitele úkol nezabije (tvor počká a pokračuje), „pokračuj“ naváže na přerušený úkol,
#  - nálezy bez cookie textu, stránky 404 nejsou nálezy, vyskakovací okna se poznají,
#  - pomocní pavouci čtou víc stránek najednou.
# Spuštění: agent/.venv/bin/python tests/test_zaznam.py agent
import os, sys, time, threading
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
from types import SimpleNamespace as NS
import permissions as P
import computer_agent as CA
import desktop as D
import safari as SF
import pomocnici as PM
import agent as A
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

# --- myš majitele: počkat, ne skončit ----------------------------------------------------------------------
class MouseDesk:
    def __init__(s, path): s.path = list(path); s.clicks = []
    def screen_size(s): return 1920, 1080
    def screenshot(s, w, h): return b"\x89PNG"
    def cursor_position(s): return s.path.pop(0) if len(s.path) > 1 else s.path[0]
    def click(s, x, y, button="left", count=1, mods=()): s.clicks.append((round(x), round(y)))
    def snap_to_control(s, x, y): return None
    def element_at(s, x, y): return {"role": "AXButton", "title": "OK"}
    def app_at(s, x, y): return {"name": "TextEdit", "pid": 5}
    def frontmost_app(s): return {"name": "TextEdit", "pid": 5}
CA.clear_stop()
# tvor nechal kurzor v (100,100); majitel s myší hýbe (500→600→700), pak ji nechá stát v (700,700)
md = MouseDesk([(100, 100), (500, 500), (600, 600), (700, 700)])
ex = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=md, sleep=lambda t: None, takeover_rest=1.0)
ex.refresh_geometry(); ex._remember_cursor()
o = ex.execute({"action": "left_click", "coordinate": [300, 300]}, screenshot_after=False)
ok(not CA.STOP.is_set() and md.clicks and not o.is_error and ex.owner_moved == 1,
   "majitel pohnul myší → tvor počkal, až ji pustí, a klikl (úkol běží dál)")
os.environ["SPIDER_TAKEOVER"] = "stop"
md2 = MouseDesk([(100, 100), (500, 500)])
ex2 = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=md2, sleep=lambda t: None, stop_event=threading.Event())
ex2.refresh_geometry(); ex2._remember_cursor()
o2 = ex2.execute({"action": "left_click", "coordinate": [300, 300]}, screenshot_after=False)
ok(o2.is_error and ex2.stopped, "SPIDER_TAKEOVER=stop vrátí staré chování")
del os.environ["SPIDER_TAKEOVER"]
CA.clear_stop()

# --- „pokračuj“ naváže na přerušený úkol --------------------------------------------------------------------
for m in ("pokračuj", "dokonči to", "nedokončil si ten první", "jeď dál", "Pokracuj prosím"):
    ok(A.is_continue(m), "„%s“ = pokračování" % m)
for m in ("najdi šest českých článků o kávě", "jaké je počasí v Brně"):
    ok(not A.is_continue(m), "„%s“ není pokračování" % m)
unf = {"task": "najdi šest českých článků o kávě a porovnej, co v nich stojí", "why": "Esc",
       "progress": {"read": [("Káva a zdraví", "https://apetitonline.cz/kava")],
                    "found": [("Vlivy kávy", "https://cs.wikipedia.org/wiki/Vlivy_kavy")]}}
t = A.navaz("pokračuj", unf)
ok(t.startswith("POKRAČUJ") and "šest českých článků" in t and "apetitonline.cz" in t and "wikipedia" in t,
   "pokračuj → původní úkol + co už je přečtené")
t2 = A.navaz("použij svoje subagenty aby ti pomohli najít informace rychleji", unf)
ok("subagenty" in t2 and "šest českých článků" in t2 and "Kontext" in t2,
   "pokyn bez vlastního tématu dostane rozpracovaný úkol jako kontext")
ok(A.navaz("ahoj", None) == "ahoj", "bez rozpracovaného úkolu se zpráva nemění")

sp = NS(progress={"task": "x", "read": [], "found": []})
A.note_progress(sp, "Káva", "https://www.apetitonline.cz/kava/", "read")
A.note_progress(sp, "Káva znovu", "https://apetitonline.cz/kava", "read")
ok(len(sp.progress["read"]) == 1, "stejná stránka se do rozpracovaného úkolu nezapíše dvakrát")

# App: přerušený úkol → paměť rozhovoru → „pokračuj“ dostane model s původním úkolem
class Ov:
    on = False; panel = False; task_active = False
    def take_hints(s): return []
    def send(s, *a, **k): return True
    def stop_task(s): CA.request_stop("test")
    def status(s, t): pass
    def ask(s, *a, **k): return None
seen = []
def run_stub(client, spider, task, history=None, extra=None):
    seen.append((task, list(history or [])))
    if len(seen) == 1:                                       # první úkol: přečte stránku a majitel dá Esc
        spider.progress = {"task": task, "read": [("Káva a zdraví", "https://apetitonline.cz/kava")], "found": []}
        raise A.TaskStopped("Esc (klávesnice)")
    return {"answer": "Šest článků porovnáno.", "sources": []}
A.run_task = run_stub
spider = NS(esc_ok=False, mood=lambda m: None, progress=None, overlay=Ov())
app = A.App(spider, Ov(), host=None, client=object())
app._ensure_esc = lambda: False
app.do_task("najdi šest českých článků o kávě a porovnej, co v nich stojí")
ok(app.stopped and app.unfinished and "šest" in app.unfinished["task"], "přerušený úkol si tvor pamatuje")
ok(any("NEDOKONČIL" in str(h["content"]) for h in app.history), "a je i v paměti rozhovoru (model ho uvidí)")
app.do_task("pokračuj")
task2, hist2 = seen[-1]
ok(task2.startswith("POKRAČUJ") and "šest českých článků" in task2 and "apetitonline" in task2,
   "„pokračuj“ = původní úkol, ne „nemám žádný rozpracovaný úkol“")
ok(app.answer and app.unfinished is None, "po dokončení se rozpracovaný úkol uzavře")

# --- cookie text a 404 ----------------------------------------------------------------------------------------
raw = ("Přeskočit na obsah\nTato webová stránka používá cookies\nProvozovatel této webové stránky používá cookies "
       "pro zajištění funkčnosti tohoto webu a s Vaším souhlasem i pro personalizaci obsahu\nPouze nezbytné cookies\n"
       "Rozumím a souhlasím\nKofein a účinky na zdraví\nBezpečná dávka kofeinu je asi 400 mg denně.")
txt = SF.clean_text(raw, 2000)
ok("cookies" not in txt and "Rozumím" not in txt and "400 mg" in txt, "cookie lišta není obsah stránky")
ok(SF.not_found("Stránka nenalezena | Lázeňská káva", "") and SF.not_found("Blog", "Chyba 404 Stránka nebyla nalezena")
   and not SF.not_found("Káva a zdraví", "Káva obsahuje 404 mg …"), "404 / „nenalezeno“ se pozná (bez planých poplachů)")

# --- tlačítka souhlasových a vyskakovacích oken (strom přístupnosti) ----------------------------------------
ok(D.consent_rank("Rozumím a přijímám") is not None and D.consent_rank("Rozumím a souhlasím") is not None,
   "„Rozumím a přijímám“ (Burda) / „Rozumím a souhlasím“ (Dr.Max) = souhlas")
ok(D.consent_rank("Přijmout vše") < D.consent_rank("Pouze nezbytné cookies"), "přijmout má přednost před odmítnutím")
ok(D.consent_rank("Vybrat poukaz") is None and D.popup_rank("Vybrat poukaz") is None, "„Vybrat poukaz“ se neklikne")
ok(D.popup_rank("Ne, děkuji") is not None and D.popup_rank("×") is not None and D.popup_rank("ROZUMÍM") is not None,
   "vyskakovací okno: „Ne, děkuji“, ×, „ROZUMÍM“ ho zavřou")

# --- pomocní pavouci ----------------------------------------------------------------------------------------
html = ("<html><head><title>Káva a zdraví</title></head><body><nav>Menu Košík</nav>"
        "<div class=\"cookie-bar\"><p>Používáme cookies</p><button>Souhlasím</button></div>"
        "<article><h1>Káva a zdraví</h1>" + "<p>Káva obsahuje antioxidanty a kofein, rozumná dávka jsou 3–4 šálky.</p>" * 12 +
        "</article><footer>Kontakt</footer></body></html>")
title, text = PM.extract(html)
ok(title == "Káva a zdraví" and "antioxidanty" in text and "cookies" not in text and "Košík" not in text,
   "pomocník vytáhne text článku bez menu a cookie lišty")
def slow(u):
    time.sleep(0.4)
    return {"url": u, "final_url": u, "title": u[-1], "text": "x" * 300, "error": None if "4" not in u else "stránka neexistuje (404)"}
t0 = time.monotonic()
res = PM.read_many(["https://a.cz/%d" % i for i in range(6)], fetch_fn=slow)
dt = time.monotonic() - t0
ok(len(res) == 6 and dt < 1.5, "6 stránek souběžně za %.1f s (po jedné by to bylo 2,4 s)" % dt)
rep = PM.report(res)
ok("přečetli 5 z 6" in rep and "nepočítej" in rep, "404 jde do chyb, ne mezi nálezy")
names = [t["name"] for t in A.tools_for(P.Policy(dict(P.FACTORY)))]
ok("read_pages" in names and "read_pages" in A.system_for(P.Policy(dict(P.FACTORY))), "nástroj read_pages je v nabídce")
ok("NIKDY neodhaduj" in A.system_for(P.Policy(dict(P.FACTORY))), "prompt: adresy neodhadovat")

# oprávnění: CGPreflight může lhát → když cizí okna mají čitelné názvy, Záznam obrazovky ve skutečnosti funguje
W = [{"pid": 1, "owner": "Window Server", "title": "Menubar"}, {"pid": 2, "owner": "Dock", "title": "Dock"},
     {"pid": 3, "owner": "python3.12", "title": "Doupě"},
     {"pid": 4, "owner": "WindowManager", "title": "Wallpaper"}]   # macOS 26+: tapeta má název i bez oprávnění
ok(D.visible_foreign_titles(W) == [], "systémová okna a okna tvora nejsou důkaz oprávnění")
ok(D.visible_foreign_titles(W + [{"pid": 9, "owner": "Safari", "title": "Seznam.cz"}]) == ["Seznam.cz"],
   "název cizího okna = Záznam obrazovky funguje")
ok(D.ax_verdict(0) is True and D.ax_verdict(-25211) is False and D.ax_verdict(-25204) is None,
   "Zpřístupnění: skutečná zkouška AX rozhodne místo AXIsProcessTrusted")

# úklid plochy: chráněné aplikace a Tvor zůstanou, aktivní se srovná, ostatní se jen schovají
import uklid as U
APPS = [{"pid": 1, "name": "Claude", "bundle": "com.anthropic.claudefordesktop", "oken": 2},
        {"pid": 2, "name": "Terminal", "bundle": "com.apple.Terminal", "oken": 1},
        {"pid": 3, "name": "Safari", "bundle": "com.apple.Safari", "oken": 3},
        {"pid": 4, "name": "Finder", "bundle": "com.apple.finder", "oken": 4},
        {"pid": 5, "name": "Náhled", "bundle": "com.apple.Preview", "oken": 1},
        {"pid": 6, "name": "Hudba", "bundle": "com.apple.Music", "oken": 0},
        {"pid": 7, "name": "Python", "bundle": "", "oken": 2}]
pl = U.plan(APPS, aktivni_pid=3, vlastni_pid=7)
ok(pl == {"schovat": [5], "finder_zavrit": True, "srovnat": 3},
   "úklid: Safari srovná, Náhled schová, Finder zavře, Claude/Terminál/Tvor nechá být (%s)" % pl)
pl = U.plan(APPS, aktivni_pid=1, vlastni_pid=7)
ok(pl["srovnat"] is None and 1 not in pl["schovat"] and 3 in pl["schovat"], "aktivní Claude se neposouvá")
g = U.mrizka(3, 0, 25, 1000, 700)
ok(len(g) == 3 and g[2][2] > g[0][2] and all(x >= 0 and y >= 25 and x + w <= 1000.01 and y + h <= 725.01 for x, y, w, h in g),
   "mřížka: 3 okna se vejdou, poslední přes celou šířku")
ok(U.mrizka(1, 8, 33, 900, 600) == [(8, 33, 900, 600)], "jedno okno = celá plocha")
r = U.rozlozeni(2, 0, 30, 1400, 800)
ok(r[0][2] > 2 * r[1][2] * 0.85 and r[0][3] == 800 and abs(r[1][0] + r[1][2] - 1400) < 1,
   "profi rozložení: hlavní okno velké vlevo, druhé vpravo (%s)" % (r,))

print("\n%s (%d chyb)" % ("VŠE OK" if not fails else "CHYBY", fails))
sys.exit(1 if fails else 0)
