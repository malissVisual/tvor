# Režim „uhni majiteli“ (automatika SÍTĚ): když majitel sáhne na klávesnici, klikne nebo pohne myší, tvor hned
# přestane; kliká a píše jen do okna prohlížeče (nikdy do Docku nebo do jiné aplikace) a klávesnice při psaní
# je vždycky u okna, kam se opravdu píše.
# Spuštění: python3 tests/test_uhni_majiteli.py      (jde i přes pytest)
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "agent")))
os.environ.setdefault("SPIDER_NO_LOG", "1")
import permissions as P  # noqa: E402
import computer_agent as CA  # noqa: E402
import desktop as D  # noqa: E402

SAFARI = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 7}
DOCK = {"name": "Dock", "bundle_id": "com.apple.dock", "pid": 3}
CLAUDE = {"name": "Claude", "bundle_id": "com.anthropic.claudefordesktop", "pid": 9}


class Desk:
    def __init__(self, front=SAFARI):
        self.front = front
        self.cursor = (500.0, 400.0)
        self.clicks, self.typed = [], []

    def screen_size(self): return 1920, 1080
    def screenshot(self, w, h): return b"\x89PNG"
    def cursor_position(self): return self.cursor
    def frontmost_app(self): return self.front
    def element_at(self, x, y): return {"role": "AXButton", "title": "Hledat"}
    def focused_element(self): return {"role": "AXTextField"}
    def window_title(self, pid=None): return "Facebook"
    def windows(self): return [{"pid": 7, "bounds": (100, 50, 1400, 950), "layer": 0, "alpha": 1.0}]

    def app_at(self, x, y):
        if y > 1000:
            return DOCK
        if 100 <= x < 1500 and 50 <= y < 1000:
            return dict(SAFARI, window_title="Facebook")
        return CLAUDE

    def click(self, x, y, button="left", count=1, mods=()):
        self.clicks.append((round(x), round(y)))
        self.cursor = (x, y)

    def type_text(self, text, stop=None): self.typed.append(text)


def _ex(desk, seen=None):
    pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="never"))

    def visual(kind, x, y, to=None, rect=None, text=None):
        if seen is not None:
            seen.append((kind, round(x), round(y)))
    ex = CA.Executor(pol, desktop=desk, visual_cb=visual, sleep=lambda t: None, stop_event=CA.threading.Event())
    ex.refresh_geometry()
    ex.yield_owner = True
    ex.target_app = ("Safari", "com.apple.Safari")
    ex._act_t = time.time()
    ex._remember_cursor()
    return ex


def _xy(ex, x, y):
    return list(ex.geometry.to_api(x, y))


def test_klik_do_okna_safari_projde():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    ex = _ex(desk)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error, out.content
    assert desk.clicks and not ex.owner_busy


def test_klik_do_docku_se_neprovede():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    ex = _ex(desk)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 1050)}, screenshot_after=False)
    assert out.is_error and "Dock" in str(out.content)
    assert not desk.clicks


def test_klik_do_chatu_vedle_se_neprovede():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    ex = _ex(desk)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 1700, 500)}, screenshot_after=False)
    assert out.is_error and "Claude" in str(out.content)
    assert not desk.clicks


def test_majitel_stiskl_klavesu_tvor_hned_konci():
    desk = Desk()
    ex = _ex(desk)
    D.OWNER_INPUT[0] = time.time() + 1          # majitel píše (EscWatcher zapsal klávesu)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert out.is_error and CA.OWNER_BUSY_MARK in str(out.content)
    assert ex.owner_busy and ex.stopped and not desk.clicks
    out2 = ex.execute({"action": "type", "text": "ahoj"}, screenshot_after=False)
    assert out2.is_error and not desk.typed       # po přerušení už nic
    D.OWNER_INPUT[0] = 0.0


def test_majitel_pohnul_mysi_tvor_hned_konci():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    ex = _ex(desk)
    desk.cursor = (1700.0, 300.0)               # kurzor je jinde, než ho tvor nechal
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert out.is_error and ex.owner_busy and not desk.clicks


def test_vepredu_jina_aplikace_nic_nenapise():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk(front=CLAUDE)
    ex = _ex(desk)
    out = ex.execute({"action": "type", "text": "Krásní koně"}, screenshot_after=False)
    assert out.is_error and ex.owner_busy and not desk.typed


def test_klavesnice_je_u_okna_kam_se_pise():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    seen = []
    ex = _ex(desk, seen)
    ex._last_point = (600.0, 1050.0)            # poslední bod byl dole na Docku
    out = ex.execute({"action": "type", "text": "Krásní koně"}, screenshot_after=False)
    assert not out.is_error and desk.typed == ["Krásní koně"]
    t = [s for s in seen if s[0] == "type"]
    assert t and 100 <= t[-1][1] < 1500 and 50 <= t[-1][2] < 1000, t


def test_bez_rezimu_se_nic_nemeni():
    D.OWNER_INPUT[0] = time.time() + 1
    desk = Desk(front=CLAUDE)
    ex = _ex(desk)
    ex.yield_owner = False
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 1700, 500)}, screenshot_after=False)
    assert not ex.owner_busy and desk.clicks, out.content
    D.OWNER_INPUT[0] = 0.0


def test_escwatcher_zapise_vstup_majitele_ne_tvoruv():
    D.OWNER_INPUT[0] = 0.0
    w = D.EscWatcher(lambda: None)
    w.handle(D.EV_KEYDOWN, keycode=0, synthetic=True)
    assert D.OWNER_INPUT[0] == 0.0
    w.handle(D.EV_LDOWN, synthetic=False, x=1.0, y=2.0)
    assert D.OWNER_INPUT[0] > 0
    D.OWNER_INPUT[0] = 0.0
    w.handle(D.EV_KEYDOWN, keycode=0, synthetic=False)
    assert D.OWNER_INPUT[0] > 0
    assert w._mask() & (1 << D.EV_LDOWN)
    D.OWNER_INPUT[0] = 0.0


class DeskDockOverlay(Desk):
    """Jako na Macu Pavla: seznam oken vidí přes Safari průhledné okno Docku; hit-test ale ví, že klik jde do Safari."""
    def app_at(self, x, y):
        return DOCK

    def ax_pid_at(self, x, y):
        if 100 <= x < 1500 and 50 <= y < 1000:
            return SAFARI["pid"]
        return DOCK["pid"]


def test_pruhledne_okno_docku_neblokuje_klik_do_safari():
    D.OWNER_INPUT[0] = 0.0
    desk = DeskDockOverlay()
    ex = _ex(desk)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 242, 303)}, screenshot_after=False)
    assert not out.is_error, out.content
    assert desk.clicks


def test_skutecny_dock_pod_pruhlednym_oknem_porad_blokuje():
    D.OWNER_INPUT[0] = 0.0
    desk = DeskDockOverlay()
    ex = _ex(desk)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 1050)}, screenshot_after=False)
    assert out.is_error and "Dock" in str(out.content)
    assert not desk.clicks


class DeskDockScroll(DeskDockOverlay):
    def scroll(self, x, y, direction, amount, mods=(), stop=None):
        self.clicks.append(("scroll", round(x), round(y)))


def test_posun_pod_pruhlednym_dockem_se_pise_jako_safari():
    D.OWNER_INPUT[0] = 0.0
    desk = DeskDockScroll()
    log = []
    ex = _ex(desk)
    ex.log_cb = log.append
    out = ex.execute({"action": "scroll", "coordinate": _xy(ex, 242, 303), "scroll_direction": "down"},
                     screenshot_after=False)
    assert not out.is_error, out.content
    desc = " ".join(str(e.get("desc") or "") for e in log)
    assert "Safari" in desc and "Dock" not in desc, desc


# --- automatika se nezasekne na posouvání -------------------------------------------------------------------
class DeskScroll(Desk):
    def __init__(self, hybe=True):
        super().__init__()
        self.hybe, self.posun, self.scrolls = hybe, 0, []

    def scroll(self, x, y, direction, amount, mods=(), stop=None):
        self.scrolls.append((direction, amount))
        if self.hybe:
            self.posun += 1

    def screenshot(self, w, h): return b"\x89PNG%d" % self.posun


def test_posouvani_ma_strop_pak_vratit_vysledek():
    D.OWNER_INPUT[0] = 0.0
    desk = DeskScroll()
    ex = _ex(desk)
    sc = {"action": "scroll", "coordinate": _xy(ex, 600, 500), "scroll_direction": "down", "scroll_amount": 5}
    for _ in range(CA.SCROLL_RUN_MAX):
        out = ex.execute(dict(sc), screenshot_after=False)
        assert not out.is_error, out.content
    out = ex.execute(dict(sc), screenshot_after=False)
    assert out.is_error and "Neposouvej dál" in str(out.content), out.content
    assert len(desk.scrolls) == CA.SCROLL_RUN_MAX
    ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    out = ex.execute(dict(sc), screenshot_after=False)
    assert not out.is_error, "po kliknutí se smí posouvat znovu"


def test_posun_bez_zmeny_obrazovky_se_rekne():
    D.OWNER_INPUT[0] = 0.0
    desk = DeskScroll(hybe=False)
    ex = _ex(desk)
    out = ex.execute({"action": "scroll", "coordinate": _xy(ex, 600, 500), "scroll_direction": "down"})
    assert "neposunula" in str(out.content), out.content
    desk.hybe = True
    out = ex.execute({"action": "scroll", "coordinate": _xy(ex, 600, 500), "scroll_direction": "down"})
    assert "neposunula" not in str(out.content), out.content
    D.OWNER_INPUT[0] = 0.0


def test_v_automatice_se_netaha_mysi():
    D.OWNER_INPUT[0] = 0.0
    desk = Desk()
    desk.drag = lambda *a, **k: desk.clicks.append("drag")
    ex = _ex(desk)
    out = ex.execute({"action": "left_click_drag", "start_coordinate": _xy(ex, 310, 70),
                      "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert out.is_error and "netahá" in str(out.content) and not desk.clicks, out.content


def test_wait_v_automatice_rovnou_vrati_snimek():
    D.OWNER_INPUT[0] = 0.0
    ex = _ex(Desk())
    out = ex.execute({"action": "wait", "duration": 30})
    assert "wait ani screenshot navíc" in str(out.content) and any(
        isinstance(b, dict) and b.get("type") == "image" for b in out.content), out.content


# --- kolo SÍTĚ: když majitel sáhne na Mac, plánovač nic dalšího nezkouší (open_url, open_app, odmítnutý finish) --
def _kolo(script, vstup):
    import tempfile
    from types import SimpleNamespace as NS
    import agent as A
    import socialni as SO
    SO.BASE = tempfile.mkdtemp()
    ex = SO.Extra(cekej=lambda s: None, plan=["komentovat"])
    ex.adresa = lambda: ""
    ex.text_stranky = lambda: ""
    ex.vstup = lambda: vstup[0]
    calls, opened = [], []

    class Ov:
        def take_hints(self): return []
        def send(self, *a, **k): return True

    def use(client, task):
        calls.append(task)
        vstup[0] = time.time() + 1          # majitel během ovládání pohnul myší → pomocník skončil
        ex.majitel = True
        return SO.STOP_MAJITEL

    sp = NS(tree=None, _last_search=None, busy=False, overlay=Ov(), mood=lambda m: None, note=lambda t: None,
            thinking=lambda on: None, my_browser=lambda: None, say=lambda t: None, use_computer=use, trace=[],
            open=lambda u: opened.append(u) or "stránka", open_app=lambda n: opened.append(n) or "ok")
    asked = []

    def ask(client, messages, policy=None, extra=None):
        asked.append(1)
        return NS(content=script[len(asked) - 1], stop_reason="tool_use")
    orig = A.ask_claude
    A.ask_claude = ask
    try:
        r = A.run_task(None, sp, "kolo SÍTĚ", extra=ex)
    finally:
        A.ask_claude = orig
    return r, calls, opened, asked


def test_kolo_po_majiteli_nic_dalsiho_nezkousi():
    from types import SimpleNamespace as NS

    def tu(name, inp, i):
        return NS(type="tool_use", name=name, input=inp, id="t%d" % i)
    script = [[tu("use_computer", {"task": "projdi feed"}, 1), tu("open_url", {"url": "https://facebook.com"}, 2),
               tu("open_app", {"name": "Safari"}, 3), tu("finish", {"answer": "x", "status": "hotovo"}, 4)],
              [tu("open_url", {"url": "https://facebook.com/x"}, 5)]]
    r, calls, opened, asked = _kolo(script, [0.0])
    assert len(calls) == 1 and opened == [] and len(asked) == 1, (calls, opened, asked)
    assert "pracuješ na Macu" in r["answer"], r


def test_kolo_po_vstupu_majitele_se_modelu_ani_nezepta():
    r, calls, opened, asked = _kolo([], [time.time() + 60])
    assert asked == [] and calls == [] and opened == [], (calls, opened, asked)
    assert "pracuješ na Macu" in r["answer"], r



def test_zahtmleny_odkaz_se_otevre_spravne():
    import agent as A
    s = A.Spider.__new__(A.Spider)
    got = []
    s._in_safari = lambda fn, url: (got.append(url), (True, "ok"))[1]
    s.mood = lambda m: None
    A.Spider.open(s, "https://www.facebook.com/permalink.php?story_fbid=pfbid0Ab&amp;id=615")
    assert got == ["https://www.facebook.com/permalink.php?story_fbid=pfbid0Ab&id=615"], got


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:
                fails += 1
                print("FAIL", name, repr(e)[:300])
    print("\n%d chyb" % fails)
    sys.exit(1 if fails else 0)


def test_ax_klik_bez_mysi():
    """Trénink v aplikaci Macu: tlačítko se stiskne přes Zpřístupnění, myš se nehne a o myš se Tvor neřekne."""
    D.OWNER_INPUT[0] = 0.0

    class AxDesk(Desk):
        def __init__(self, umi):
            super().__init__(front=CALC)
            self.umi, self.ax = umi, []

        def app_at(self, x, y): return dict(CALC, window_title="Kalkulačka")
        def windows(self): return [{"pid": 11, "bounds": (0, 0, 1920, 1080), "layer": 0, "alpha": 1.0}]

        def ax_press_at(self, x, y):
            self.ax.append((round(x), round(y)))
            return "7" if self.umi else None

    CALC = {"name": "Kalkulačka", "bundle_id": "com.apple.calculator", "pid": 11}
    for umi in (True, False):
        desk = AxDesk(umi)
        pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="never"))
        ex = CA.Executor(pol, desktop=desk, visual_cb=lambda *a, **k: None, sleep=lambda t: None,
                         stop_event=CA.threading.Event())
        ex.refresh_geometry()
        ex.ceka_na_mys = True
        ex.desktop_ax = True
        chtel = []
        ex.chci_mys_cb = lambda: chtel.append(1)
        ex._mys_svoleno = lambda: True
        ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
        if umi:
            assert desk.ax and not desk.clicks and not chtel and ex.ax_kliky == 1, (desk.ax, desk.clicks, chtel)
        else:
            assert desk.ax and desk.clicks and chtel, (desk.ax, desk.clicks, chtel)



def test_jen_ax_nikdy_mys():
    """Trénink v aplikaci Macu: když AX nejde, chyba – ne majitelova myš; scroll a dvojklik zakázané."""
    D.OWNER_INPUT[0] = 0.0
    CALC = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11}

    class AxDesk(Desk):
        def __init__(self):
            super().__init__(front=CALC)
        def app_at(self, x, y): return dict(CALC, window_title="Stažené")
        def windows(self): return [{"pid": 11, "bounds": (0, 0, 1920, 1080), "layer": 0, "alpha": 1.0}]
        def ax_press_at(self, x, y): return None
    desk = AxDesk()
    pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="never"))
    ex = CA.Executor(pol, desktop=desk, visual_cb=lambda *a, **k: None, sleep=lambda t: None,
                     stop_event=CA.threading.Event())
    ex.refresh_geometry()
    ex.desktop_ax = ex.jen_ax = True
    ex._mys_svoleno = lambda: True
    o1 = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    o2 = ex.execute({"action": "double_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    o3 = ex.execute({"action": "scroll", "coordinate": _xy(ex, 600, 500), "scroll_direction": "down"},
                    screenshot_after=False)
    assert o1.is_error and o2.is_error and o3.is_error and not desk.clicks, (o1, desk.clicks)


if __name__ == "__main__" and "test_ax_klik_bez_mysi" not in globals().get("_SPUSTENO", ()):
    test_ax_klik_bez_mysi()
    print("ax klik OK")
