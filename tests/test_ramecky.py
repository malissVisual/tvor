# Rámečky: tvor svítícím rámečkem ukáže, na co se právě dívá – oblast, kterou si přibližuje, prvek, na který
# klikne (ovládání Macu), odkaz a cookie tlačítko v Safari, stránku, kterou čte, a okno Finderu.
# Spuštění: agent/.venv/bin/python tests/test_ramecky.py agent      (jde i přes pytest)
import json
import os
import sys
import threading
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
_arg = sys.argv[1] if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else os.path.join(HERE, "..", "agent")
sys.path.insert(0, os.path.abspath(_arg))
os.environ.setdefault("SPIDER_NO_LOG", "1")
import permissions as P  # noqa: E402
import computer_agent as CA  # noqa: E402
import agent as A  # noqa: E402


class Ov:
    """agent.Overlay tak, jak ho rámečky a visual_cb používají."""

    def __init__(self, on=True):
        self.on = on
        self.screen = (1920.0, 1080.0)
        self.calls = []

    def send(self, cmd, ack=False, **kw):
        self.calls.append((cmd, kw))
        return 1 if ack else True

    def walk(self, x, y):
        self.calls.append(("walk", {"x": x, "y": y}))
        return True

    def click(self, x, y, on_tap=None, cmd="click", track=None):
        self.calls.append(("click", {"x": x, "y": y}))
        return on_tap() if on_tap else None

    def _wait(self, i, event, timeout):
        return {"ack": i, "event": event}

    def forget(self, i):
        pass

    def say(self, text, for_=None):
        pass

    def cmds(self):
        return [c for c, _ in self.calls]

    def highlights(self):
        return [kw for c, kw in self.calls if c == "highlight"]


def test_look_sends_a_highlight_and_never_blocks():
    ov = Ov()
    assert A.VA is not None, "vizuální modul se má naimportovat (agent/src/visual_agent.py)"
    assert A.look(ov, (10, 20, 300, 40), 1.4)
    assert ov.calls == [("highlight", {"x": 10.0, "y": 20.0, "w": 300.0, "h": 40.0, "for": 1.4})]
    assert not A.look(ov, (10, 20, 2, 40)) and not A.look(ov, None) and not A.look(ov, ("x", 1, 2, 3))
    assert not A.look(ov, (0, 0, float("nan"), 50))
    assert not A.look(Ov(on=False), (10, 20, 300, 40)) and not A.look(None, (10, 20, 300, 40))
    old = A.RAMECKY
    A.RAMECKY = False
    try:
        assert not A.look(ov, (10, 20, 300, 40))          # TVOR_RAMECKY=0 = bez rámečků
    finally:
        A.RAMECKY = old
    assert len(ov.calls) == 1


def test_visual_cb_look_only_lights_up():
    CA.clear_stop()
    ov = Ov()
    cb = A.make_visual_cb(ov, {})
    cb("look", 100, 100, rect=(50, 60, 120, 30))
    cb("look", 100, 100)                                   # bez rámečku: nic (a hlavně nikam nechodí)
    assert ov.cmds() == ["highlight"] and ov.highlights()[0]["w"] == 120.0


class Desk:
    def __init__(self, frame=None):
        self.clicks, self.zooms, self.frame = [], [], frame

    def screen_size(self): return 1920, 1080
    def screenshot(self, w, h): return b"\x89PNG"
    def zoom(self, x0, y0, x1, y1, w, h):
        self.zooms.append((x0, y0, x1, y1))
        return b"\x89PNG"
    def cursor_position(self): return (10.0, 10.0)
    def click(self, x, y, button="left", count=1, mods=()): self.clicks.append((round(x), round(y)))
    def snap_to_control(self, x, y):
        info = {"role": "AXButton", "title": "Uložit"}
        if self.frame:
            info["frame"] = self.frame
        return (x, y, info, 0.0)
    def element_at(self, x, y): return {"role": "AXButton", "title": "Uložit"}
    def app_at(self, x, y): return {"name": "TextEdit", "pid": 5}
    def frontmost_app(self): return {"name": "TextEdit", "pid": 5}


def _executor(desk, seen):
    def visual(kind, x, y, to=None, rect=None):
        seen.append((kind, rect))
    ex = CA.Executor(P.Policy(dict(P.FACTORY)), desktop=desk, visual_cb=visual, sleep=lambda t: None,
                     stop_event=threading.Event())
    ex.refresh_geometry()
    return ex


def test_executor_lights_up_the_element_before_the_click():
    CA.clear_stop()
    seen = []
    desk = Desk(frame=(440.0, 280.0, 120.0, 40.0))
    ex = _executor(desk, seen)
    o = ex.execute({"action": "left_click", "coordinate": [379, 227]}, screenshot_after=False)
    assert not o.is_error and desk.clicks
    assert [k for k, _ in seen] == ["look", "click"], seen
    assert seen[0][1] == (440.0, 280.0, 120.0, 40.0)
    seen.clear()
    ex2 = _executor(Desk(frame=None), seen)                 # prvek bez rámečku (bez Zpřístupnění): jen klik
    ex2.execute({"action": "left_click", "coordinate": [379, 227]}, screenshot_after=False)
    assert [k for k, _ in seen] == ["click"], seen


def test_executor_lights_up_the_zoomed_area():
    CA.clear_stop()
    seen = []
    desk = Desk()
    ex = _executor(desk, seen)
    g = ex.geometry
    ax0, ay0 = g.to_api(480, 270)
    ax1, ay1 = g.to_api(1440, 810)
    o = ex.execute({"action": "zoom", "region": [ax0, ay0, ax1, ay1]}, screenshot_after=False)
    assert not o.is_error and desk.zooms
    assert [k for k, _ in seen] == ["look"], seen
    x, y, w, h = seen[0][1]
    zx0, zy0, zx1, zy1 = desk.zooms[0]
    assert abs(x - zx0) < 0.01 and abs(y - zy0) < 0.01 and abs(x + w - zx1) < 0.01 and abs(y + h - zy1) < 0.01
    assert abs(x - 480) < 3 and abs(w - 960) < 3 and abs(y - 270) < 3 and abs(h - 540) < 3


def test_safari_link_is_lit_up_before_the_tap():
    CA.clear_stop()
    assert "tp: tp" in A.SF_LINK_JS and "tp: tp" in A.SF_COOKIE_FIND_JS
    assert A.js_rect({"x": 68, "y": 360, "l": 8, "tp": 350, "w": 120, "h": 20}) == (4.0, 347.0, 128.0, 26.0)
    assert A.js_rect({"x": 1, "y": 2}) is None and A.js_rect({"l": 1, "tp": 2, "w": 0, "h": 5}) is None

    urls = iter(["https://hledani/", "https://example.com/a"])

    class Sf:
        js_ok = True
        clicked = []

        def js(self, code):
            if "data-tvor-target]');if(a){a.click()" in code:
                self.clicked.append(1)
                return "1"
            return json.dumps({"x": 68, "y": 360, "l": 8, "tp": 350, "w": 120, "h": 20})

        def info(self):
            return next(urls, "https://example.com/a"), "Stránka"

        def wait(self, *a, **k):
            pass
    ov = Ov()
    me = NS(overlay=ov, last_results={}, say=lambda *a, **k: None, check_quit=lambda: None,
            _sf_shown=lambda sf: True, _sf_cookie=lambda sf: False)
    sf = Sf()
    assert A.Spider._sf_click_link(me, sf, "https://example.com/a") is True
    assert ov.cmds() == ["highlight", "click"] and sf.clicked == [1]
    assert ov.highlights()[0] == {"x": 4.0, "y": 347.0, "w": 128.0, "h": 26.0, "for": 1.4}


def test_finder_window_is_lit_up_while_sniffing():
    ov = Ov()
    me = NS(overlay=ov, check_quit=lambda: None)
    A.Spider._sniff(me, (100.0, 120.0, 800.0, 500.0), [(0.3, 0.4), (0.6, 0.5)])
    assert ov.cmds() == ["highlight", "click", "click"]
    assert ov.highlights()[0]["w"] == 800.0 and ov.highlights()[0]["for"] == 2.0


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("ok   " + name)
        except Exception as e:  # noqa: BLE001
            fails += 1
            print("FAIL " + name + ": " + repr(e)[:300])
    print("VŠE OK" if not fails else f"{fails} CHYB")
    sys.exit(1 if fails else 0)
