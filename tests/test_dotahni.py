# Tvor dotahuje úkoly sám: zveřejnění bez ptaní (jen když o příspěvek žádá úkol majitele), otázka s možnostmi
# a „Najdi sám“, mávání.  Spuštění: agent/.venv/bin/python tests/test_dotahni.py agent
import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
import permissions as P
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

pol = P.Policy(dict(P.FACTORY))
klik = {"kind": "left_click", "app": "Safari", "target": {"role": "AXButton", "title": "Zveřejnit"}}
ok(pol.check(klik)[0] == P.CONFIRM, "bez úkolu o příspěvek: Zveřejnit = zeptat se")
pol.publish_task = True
ok(pol.check(klik)[0] == P.ALLOW, "úkol o příspěvek + zapnuté nastavení: Zveřejnit bez ptaní")
odeslat = dict(klik, target={"role": "AXButton", "title": "Odeslat"})
ok(pol.check(odeslat)[0] == P.CONFIRM, "zprávu/e-mail (Odeslat) pořád jen s Ano")
koupit = dict(klik, target={"role": "AXButton", "title": "Koupit"})
ok(pol.check(koupit)[0] == P.CONFIRM, "nákup pořád jen s Ano")
pol2 = P.Policy(dict(P.FACTORY, publish_own=False)); pol2.publish_task = True
ok(pol2.check(klik)[0] == P.CONFIRM, "vypnuté nastavení: Zveřejnit = zeptat se")

d = tempfile.mkdtemp(); path = os.path.join(d, "settings.json")
json.dump({"version": 2, "web": True, "computer_control": True, "see_screen": True, "typing": True, "confirm": "sensitive",
           "blocked_apps": ["Hesla"]}, open(path, "w"))
p = P.Policy.load(path)
ok(p.data["publish_own"] is True and p.data["confirm"] == "sensitive" and p.data["blocked_apps"] == ["Hesla"],
   "nastavení v2 → v3: zveřejňování zapnuté, ostatní volby majitele zůstaly")
ok(any(f["key"] == "publish_own" for f in p.schema_cs()["fields"]), "volba je v panelu Nastavení")

import agent as A
ok(A.publish_task("napiš příspěvek o AI a dej ho na Facebook") and not A.publish_task("najdi nejlevnější Mac mini"),
   "úkol o příspěvek se pozná")
ok(A.publish_task("dej to tam", [{"role": "user", "content": "napiš příspěvek na LinkedIn"}]), "i z navazující zprávy")
ok("rozhodnutí na tobě" in A.ask_result("") and "rozhodnutí na tobě" in A.ask_result(None)
   and "rozhodnutí na tobě" in A.ask_result("Najdi sám") and A.ask_result("Facebook") == "Majitel odpověděl: Facebook",
   "Najdi sám / bez odpovědi = rozhodni sám; možnost = odpověď")
sysp = A.system_for(P.Policy(dict(P.FACTORY, default_targets=["Facebook – můj profil"])))
ok("DOTÁHNI DO KONCE" in sysp and "Facebook – můj profil" in sysp and "ZVEŘEJŇUJ SÁM" in sysp, "prompt: dotáhnout, výchozí místo, zveřejnit")
tool = next(t for t in A.TOOLS if t["name"] == "ask_user") if hasattr(A, "TOOLS") else None
ok(tool is None or "options" in tool["input_schema"]["properties"], "ask_user má možnosti")

import spider_core as sc
s = sc.SpiderSim(1400, 900, seed=1, mode="rest")
for _ in range(60): s.update(1 / 60)
s.handle({"cmd": "wave", "dur": 5})
z = 0
for _ in range(90):
    s.update(1 / 60); z = max(z, s.gest["legs"][0].z if s.gest and s.gest["legs"] else 0)
ok(s.gest is not None and s.gest["kind"] == "wave" and z > 30, "tvor mává (noha nahoře)")
s.handle({"cmd": "wave", "on": False})
ok(s.gest is None, "mávání jde zastavit")

import den_ui
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(); pg = b.new_page()
    pg.set_content(den_ui.DEN_HTML)
    pg.evaluate("window.den.handle({cmd:'ask', id:7, question:'Kam to mám dát?', options:['Facebook','Testovací profil'], wait:60})")
    labels = pg.eval_on_selector_all(".ask-b", "bs => bs.map(b => b.textContent)")
    ok(labels == ["Facebook", "Testovací profil", "Najdi sám"], "doupě: tlačítka možností + Najdi sám (%s)" % labels)
    ok("60 s" in pg.inner_text(".ask-f"), "doupě: kdy rozhodne sám")
    pg.click("text=Facebook")
    out = pg.evaluate("window.__denOut || []")
    ok({"reply": 7, "text": "Facebook"} in out, "klik na možnost = odpověď")
    pg.evaluate("window.den.handle({cmd:'ask', id:8, question:'A teď?', options:[]})")
    pg.click(".ask.open >> text=Najdi sám")
    ok({"reply": 8, "text": ""} in pg.evaluate("window.__denOut"), "Najdi sám = prázdná odpověď (tvor rozhodne)")
    b.close()

# --- „hotovo“ jen s důkazem -------------------------------------------------------------------------------
from types import SimpleNamespace as NS
fp = A.finish_problem
ok(fp({"answer": "x", "status": "odpoved"}, False, []) is None, "otázka bez práce: finish projde")
ok(fp({"answer": "x", "status": "hotovo"}, True, ["…"]) is not None, "práce + hotovo bez důkazu: neprojde")
ok(fp({"answer": "x", "status": "hotovo", "proof": "https://facebook.com/p/1"}, True, ["klikl jsem"]) is not None,
   "vymyšlený odkaz (nikde neviděný): neprojde")
ok(fp({"answer": "x", "status": "hotovo", "proof": "https://facebook.com/p/1"}, True, ["URL: https://facebook.com/p/1"]) is None,
   "odkaz, který prošel nástroji: projde")
ok(fp({"answer": "x", "status": "hotovo", "proof": "Na obrazovce vidím zveřejněný příspěvek"}, True,
      ["NEDOKONČENO – tlačítko Zveřejnit nešlo najít"]) is not None, "obrazovka hlásí NEDOKONČENO: neprojde")
ok(fp({"answer": "x", "status": "hotovo", "proof": "/Users/nikdo/neni.txt"}, True, ["…"]) is not None,
   "neexistující soubor: neprojde")

class Ov:
    def take_hints(s): return []
    def send(s, *a, **k): return True
    def ask(s, *a, **k): return None
calls = []
def spider_use(client, task):
    # Krátký výstup (< 40 znaků): finish_problem bere poslední delší popis obrazovky z use_computer jako
    # automatický důkaz (agent/agent.py, finish_problem: „důkaz = poslední popis obrazovky“). S dlouhým
    # popisem by tak „hotovo“ bez proof prošlo už ve 3. kroku a test by nezkoušel, že bez důkazu nekončí.
    # Odkaz ve výstupu zůstává, aby ho finish s proof mohl doložit (prošel nástroji).
    calls.append(task); return "Odkaz: https://facebook.com/p/42"
sp = NS(tree=None, _last_search=None, busy=False, overlay=Ov(), mood=lambda m: None, note=lambda t: None,
        thinking=lambda on: None, my_browser=lambda: None, say=lambda t: said.append(t), use_computer=spider_use)
said = []
def tu(name, inp, i): return NS(type="tool_use", name=name, input=inp, id="t%d" % i)
script = [
    [tu("use_computer", {"task": "napiš příspěvek"}, 1)],
    [NS(type="text", text="Další krok: kam příspěvek dát?")],                       # dřív = „hotovo“
    [tu("finish", {"answer": "Hotovo", "status": "hotovo"}, 2)],                     # bez důkazu
    [tu("finish", {"answer": "Zveřejněno", "status": "hotovo", "proof": "https://facebook.com/p/42"}, 3)],
]
seen_msgs = []
def create(**kw):
    seen_msgs.append(kw["messages"][-1]); return NS(content=script[len(seen_msgs) - 1], stop_reason="tool_use")
A.ask_claude = lambda client, messages, policy=None, extra=None: create(messages=messages)
r = A.run_task(None, sp, "napiš příspěvek o AI a zveřejni ho na Facebooku")
ok(len(seen_msgs) == 4 and r["answer"] == "Zveřejněno" and said[-1] == "Hotovo ✅",
   "text bez nástroje ani hotovo bez důkazu úkol neukončí; s důkazem ano (%d kroků)" % len(seen_msgs))
script2 = [[tu("use_computer", {"task": "x"}, 1)], [NS(type="text", text="a")], [NS(type="text", text="b")],
           [NS(type="text", text="Nevím kam.")]]
seen_msgs.clear(); script[:] = script2; said.clear()
r = A.run_task(None, sp, "napiš příspěvek a dej ho na Facebook")
ok(r["answer"].startswith("⚠️") and "Hotovo ✅" not in said, "když nedokončí, hlásí ⚠️ nedokončeno, ne hotovo")

# --- rychlost: čekání podle obrazovky, ne pevné pauzy; přeskok pavouka -------------------------------------
import time as _t, computer_agent as CA
class Desk:
    def __init__(s, changes): s.n = changes
    def screenshot(s, w, h):
        s.n -= 1; return b"a%d" % max(s.n, 0)
ex = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=Desk(0))
t0 = _t.monotonic(); ex.settle_wait(); fast = _t.monotonic() - t0
ex2 = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=Desk(5))
t0 = _t.monotonic(); ex2.settle_wait(); slow = _t.monotonic() - t0
ok(fast < 0.6 and slow > fast + 0.5, "ustálená obrazovka = hned (%.2f s), načítající se = čeká (%.2f s)" % (fast, slow))
s2 = sc.SpiderSim(2560, 1440, seed=3, mode="follow"); s2.x, s2.y = 200, 800
for _ in range(30): s2.update(1 / 60)
s2.handle({"cmd": "walk", "id": 9, "x": 2100, "y": 300}); tt = 0.0
while tt < 10:
    evs = s2.update(1 / 60); tt += 1 / 60
    if any(e.get("event") == "done" for e in evs): break
# Práh 3,0 s (dřív 2,0 s): zadání (docs/TVOR-JEDNO-ZADANI.md, oddíl 6 a 11 „Přelez … Nepřeskakuj mezi body.
# Na delší vzdálenost udělej několik kroků.“) zakazuje skoky – přes celou obrazovku jde pavouk po krocích
# (zrychlí uprostřed, před cílem zpomalí), což trvá ~2,5 s. Test hlídá, že nezpomalil zpátky na staré 3,4 s.
ok(tt < 3.0, "pavouk přejde přes obrazovku rychle, po krocích (%.2f s, dřív 3,4 s)" % tt)

# --- přesné klikání: přepočet souřadnic, dorovnání na prvek, klik podle popisku ----------------------------
import desktop as Dk
g = Dk.ScreenGeometry(1920, 1080)
ok((g.api_width, g.api_height) == (1456, 819), "snímek 1920×1080 bodů → 1456×819 px")
ok(all(abs(a - b) < 1.4 for a, b in zip(g.to_screen(*g.to_api(1234.0, 567.0)), (1234.0, 567.0))),
   "tam a zpět: chyba pod 1,4 bodu (1 px snímku)")
ok(abs(g.to_screen(728, 409.5)[0] - 960) < 1 and abs(g.to_screen(728, 409.5)[1] - 540) < 1, "střed snímku = střed obrazovky")
class ClickDesk:
    def __init__(s): s.clicks = []
    def screen_size(s): return 1920, 1080
    def screenshot(s, w, h): return b"\x89PNG"
    def cursor_position(s): return (10.0, 10.0)
    def click(s, x, y, button="left", count=1, mods=()): s.clicks.append((round(x), round(y)))
    def snap_to_control(s, x, y): return (500.0, 300.0, {"role": "AXButton", "title": "Uložit"}, 9.0)
    def find_control(s, text): return {"x": 800.0, "y": 600.0, "role": "AXButton", "label": "Vytvořit příspěvek"} if "příspěvek" in text else None
    def element_at(s, x, y): return {"role": "AXButton", "title": "Uložit"}
    def app_at(s, x, y): return {"name": "TextEdit", "pid": 5}
    def frontmost_app(s): return {"name": "TextEdit", "pid": 5}
cd = ClickDesk()
ex = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=cd, sleep=lambda t: None)
ex.refresh_geometry()
o = ex.execute({"action": "left_click", "coordinate": [374, 220]}, screenshot_after=False)
ok(cd.clicks[-1] == (500, 300) and "střed prvku button „Uložit“" in o.content[0]["text"],
   "klik kousek vedle tlačítka → na jeho střed, a model ví, na co klikl (%s)" % (cd.clicks[-1],))
o = ex.run_custom("click_element", {"text": "Vytvořit příspěvek"}, screenshot_after=False)
ok(cd.clicks[-1] == (500, 300) or "Vytvořit příspěvek" in o.content[0]["text"], "click_element: klik podle popisku")
o = ex.run_custom("click_element", {"text": "neexistuje"}, screenshot_after=False)
ok(o.is_error, "click_element: nenalezený prvek = chyba, ne slepý klik")

# --- pauza mezerníkem a ukázka -------------------------------------------------------------------------------
import threading, time as _t
fired = []
w = Dk.EscWatcher(lambda: fired.append("esc"), on_space=lambda pid=None: True, on_input=lambda e: fired.append(e))
w.active = True
ok(w.handle(Dk.EV_KEYDOWN, Dk.KEY_SPACE) is False, "mezerník-povel se do aplikace nepošle (spolkne se)")
ok(w.handle(Dk.EV_KEYDOWN, Dk.KEY_SPACE, synthetic=True) is True, "tvorova vlastní mezera (EVENT_TAG) pauzu nespustí")
ok(w.handle(Dk.EV_KEYDOWN, Dk.KEY_SPACE, flags=Dk.FLAG_CMD) is True, "⌘mezerník (Spotlight) zůstane systému")
w.handle(Dk.EV_KEYDOWN, 53); _t.sleep(0.05)
ok("esc" in fired, "Esc dál zastaví úkol")
ok(Dk.key_label(8, Dk.FLAG_CMD, "c") == "⌘C" and Dk.key_label(36, 0) == "Enter" and Dk.key_label(0, 0, "a") is None,
   "zkratky a Enter se zapíšou, obyčejné písmeno ne (soukromí)")
PC = A.PauseControl(); PC.own_pids = {777}
CA.clear_stop()
ok(PC.on_space() is False and not CA.PAUSE.is_set(), "mimo úkol je mezerník obyčejná mezera")
PC.task_on = True
ok(PC.on_space(777) is False and not CA.PAUSE.is_set(), "mezera do tvorova panelu (píšeš mu) nepozastaví")
ok(PC.on_space(55) is True and CA.PAUSE.is_set(), "mezerník během úkolu = pauza")
PC.text_focus = True
ok(PC.on_space(55) is False and CA.PAUSE.is_set(), "v pauze při psaní do pole je mezerník mezera (nepokračuje)")
PC.text_focus = False
ok(PC.on_space(55) is True and not CA.PAUSE.is_set(), "mezerník znovu = pokračuj")
class Desk2:
    def app_at(s, x, y): return {"name": "Tvor", "pid": 777} if x < 10 else {"name": "Notes", "pid": 5}
    def element_at(s, x, y): return {"role": "AXButton", "title": "Nová poznámka"}
    def focused_element(s): return {"role": "AXTextArea"}
PC.desk = Desk2(); PC.pause(); CA.resume()
for ev in ({"t": 1, "kind": "click", "x": 300, "y": 40, "button": "left"}, {"t": 2, "kind": "text"}, {"t": 3, "kind": "text"},
           {"t": 4, "kind": "key", "key": "Enter"}, {"t": 5, "kind": "click", "x": 3, "y": 3, "button": "left"}):
    PC.on_input(ev)
st = PC.steps()
ok(st == ["klikl na tlačítko „Nová poznámka“ v aplikaci Notes", "napsal text (2 znaků)", "stiskl Enter"],
   "kroky ukázky čitelně, klik do tvorova okna vynechán (%s)" % st)
CA.request_pause()
threading.Timer(0.3, CA.resume).start()
info = PC.hold(None, sleep=_t.sleep, poll=0.05)
ok(not CA.PAUSE.is_set() and info["steps"] == st and PC.text_focus is False, "hold čeká na pokračování a vrátí ukázku")

# Executor v pauze: akce se neprovede, model dostane, co majitel udělal, a čerstvý snímek
cd2 = ClickDesk()
ex2 = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=cd2, sleep=lambda t: None,
                  pause_cb=lambda: {"steps": ["klikl na tlačítko „Uložit“ v aplikaci TextEdit"], "note": "ukládej přes ⌘S"})
ex2.refresh_geometry()
CA.request_pause()
o = ex2.execute({"action": "left_click", "coordinate": [374, 220]}, screenshot_after=False)
txt = o.content[0]["text"]
ok(not cd2.clicks and "NEPROVEDLA" in txt and "„Uložit“" in txt and "ukládej přes ⌘S" in txt and not CA.PAUSE.is_set(),
   "v pauze se stará akce neprovede, model ví, co majitel udělal a řekl")
ok(ex2.demos and ex2.demos[0]["note"] == "ukládej přes ⌘S", "ukázka se zapamatuje pro uložení dovednosti")
o = ex2.execute({"action": "left_click", "coordinate": [374, 220]}, screenshot_after=False)
ok(cd2.clicks and not o.is_error, "po pauze tvor pokračuje (pohyb myší během pauzy není převzetí)")

import dovednosti as DV
dp = os.path.join(tempfile.mkdtemp(), "dov.json")
ok(DV.add("ulož dokument v TextEditu", [], "", path=dp) is None, "prázdná ukázka se neuloží")
DV.add("ulož dokument v TextEditu jako PDF", ["stiskl ⌘P", "klikl na nabídka „PDF“ v aplikaci TextEdit"], "PDF je vlevo dole", path=dp)
DV.add("napiš e-mail mámě", ["klikl na tlačítko „Nová zpráva“ v aplikaci Mail"], "", path=dp)
pt = DV.prompt_text("ulož ten dokument jako pdf", path=dp)
ok("NAUČENÉ OD MAJITELE" in pt and "⌘P" in pt and "Nová zpráva" not in pt, "příště se použije jen podobná ukázka")
ok(DV.prompt_text("kolik je hodin v Tokiu", path=dp) == "", "u nesouvisejícího úkolu nic")
print("\n%d chyb" % fails); sys.exit(1 if fails else 0)
