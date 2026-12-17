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
