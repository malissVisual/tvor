"""Visual layer (agent/src/visual_agent.py) and the overlay's "highlight" frame (spider_core, skins).

    python3 -m pytest -q tests/test_visual_agent.py
"""
import json
import math
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "..", "agent")
sys.path.insert(0, AGENT)
sys.path.insert(0, os.path.join(AGENT, "src"))
import skins  # noqa: E402
import spider_core as sc  # noqa: E402
import visual_agent as VA  # noqa: E402


# ------------------------------------------------------------ spider_core: highlight
def _sim():
    return sc.SpiderSim(1280, 800, size=1.0, seed=2, mode="follow")


def _extent(op):
    k = op[0]
    if k in ("poly", "line"):
        pad = op[2] / 2 if k == "line" else 0.0
        return [(x, y, pad) for x, y in op[1]]
    if k == "circle":
        return [(op[1], op[2], op[3])]
    if k == "ring":
        return [(op[1], op[2], op[3] + op[4] / 2)]
    if k in ("ellipse", "radial_ellipse"):
        return [(op[1], op[2], max(op[3], op[4]))]
    return []


def _run(sim, seconds, dt=1 / 60):
    for _ in range(int(seconds / dt)):
        sim.update(dt)


def test_highlight_is_drawn_inside_bbox_for_every_skin():
    for name in ("pavouk", "trigon", "widow", "mask"):
        sim = _sim()
        paint = skins.painter(name)
        assert sim.handle({"cmd": "highlight", "x": 900, "y": 600, "w": 300, "h": 160, "for": 2}) == []
        sim.handle({"cmd": "highlight", "x": 40, "y": 30, "w": 200, "h": 90, "rgb": [0, 0.9, 1]})
        seen = 0
        for _ in range(150):
            sim.update(1 / 60)
            geo = sim.geometry()
            ops = paint(geo)
            hl = sc.highlight_ops(geo, (1.0, 1.0, 1.0))
            x0, y0, x1, y1 = geo["bbox"]
            for op in hl:                       # the overlay repaints only the bbox: the frames must fit
                for x, y, r in _extent(op):
                    assert math.isfinite(x) and math.isfinite(y)
                    assert x - r >= x0 - 1 and x + r <= x1 + 1 and y - r >= y0 - 1 and y + r <= y1 + 1, (name, op)
            pts = {tuple(op[1]) for op in ops if op[0] == "line"}
            assert all(tuple(op[1]) in pts for op in hl), name          # the skin draws them
            if len(geo["highlights"]) == 2:
                corners = [op for op in ops if op[0] == "line" and len(op[1]) == 3 and op[2] == 3.2]
                assert len(corners) == 8
                assert sum(op[3][:3] == (0.0, 0.9, 1.0) for op in corners) == 4     # own colour
                seen += 1
        assert seen > 60, name


def test_highlight_fades_and_expires():
    sim = _sim()
    sim.handle({"cmd": "highlight", "x": 100, "y": 100, "w": 50, "h": 40, "for": 1.0})
    sim.update(0.01)
    a0 = sim.geometry()["highlights"][0][4]
    _run(sim, 0.4)
    a1 = sim.geometry()["highlights"][0][4]
    assert a0 < a1 == 1.0
    _run(sim, 0.7)
    assert sim.geometry()["highlights"] == []


def test_highlight_clamps_to_screen_and_ignores_empty():
    sim = _sim()
    sim.handle({"cmd": "highlight", "x": 1200, "y": 750, "w": 400, "h": 400})
    sim.handle({"cmd": "highlight", "x": -50, "y": 10, "w": 60, "h": -30})        # negative size = other way
    sim.handle({"cmd": "highlight", "x": 5000, "y": 10, "w": 60, "h": 30})        # fully off screen
    sim.update(0.3)
    hls = sim.geometry()["highlights"]
    assert [h[:4] for h in hls] == [(1200.0, 750.0, 80.0, 50.0), (0.0, 0.0, 10.0, 10.0)]


def test_highlight_same_area_once_limit_clear_and_stop():
    sim = _sim()
    for _ in range(3):
        sim.handle({"cmd": "highlight", "x": 10, "y": 10, "w": 100, "h": 100})
    assert len(sim.highlights) == 1
    for k in range(10):
        sim.handle({"cmd": "highlight", "x": 10 + 20 * k, "y": 200, "w": 100, "h": 100})
    assert len(sim.highlights) == sc.HIGHLIGHT_LIMIT
    sim.handle({"cmd": "highlight", "clear": True})
    assert sim.highlights == []
    sim.handle({"cmd": "highlight", "x": 10, "y": 10, "w": 100, "h": 100})
    sim.handle({"cmd": "stop"})
    assert sim.highlights == []


def test_highlight_bad_input_never_kills_the_sim():
    sim = _sim()
    acks = sim.handle({"cmd": "highlight", "id": 7, "x": "nan", "y": 0, "w": 10, "h": 10})
    assert acks and acks[0]["event"] == "error"
    sim.handle({"cmd": "highlight", "x": 0, "y": 0, "w": 10, "h": 10, "rgb": "nesmysl"})
    sim.update(0.3)
    assert sim.geometry()["highlights"][0][5] is None


# ------------------------------------------------------------- visual_agent: logic
class FakeOverlay:
    """agent.Overlay as far as Visual uses it."""

    def __init__(self):
        self.on = True
        self.screen = (1280.0, 800.0)
        self.calls = []

    def send(self, cmd, ack=False, **kw):
        self.calls.append((cmd, kw))
        return True

    def walk(self, x, y):
        self.calls.append(("walk", {"x": x, "y": y}))
        return True

    def click(self, x, y, on_tap=None, cmd="click"):
        self.calls.append(("click", {"x": x, "y": y}))
        return on_tap() if on_tap else None

    def say(self, text, for_=None):
        self.calls.append(("say", {"text": text, "for": for_}))

    def mood(self, mood):
        self.calls.append(("mood", {"mood": mood}))


def test_module_does_not_drive_the_real_mouse():
    src = open(VA.__file__, encoding="utf-8").read()
    assert "pyautogui" not in sys.modules
    assert "import pyautogui" not in src and "PIL" not in src and ".show()" not in src


def test_focus_area_sends_highlight():
    ov = FakeOverlay()
    vis = VA.Visual(ov, color="cyan", log=None)
    assert vis.focus_area(10, 20, 300, 40, duration=2)
    assert ov.calls == [("highlight", {"x": 10.0, "y": 20.0, "w": 300.0, "h": 40.0, "for": 2.0,
                                       "rgb": [0.0, 0.9, 1.0]})]
    vis.clear()
    assert ov.calls[-1] == ("highlight", {"clear": True})


def test_point_clicks_only_through_on_tap():
    ov = FakeOverlay()
    vis = VA.Visual(ov, log=None)
    assert vis.point(5000, -20) is None                      # just shows, clamped to the screen
    assert ov.calls == [("click", {"x": 1280.0, "y": 0.0})]
    taps = []
    assert vis.point(100, 100, on_tap=lambda: taps.append(1) or "ok") == "ok"
    assert taps == [1]
    vis.stop = threading.Event()
    vis.stop.set()
    assert vis.point(100, 100, on_tap=lambda: taps.append(2)) is None
    assert taps == [1]                                       # after Stop no real action


def test_without_overlay_only_logs_and_never_blocks_the_action():
    lines = []
    vis = VA.Visual(None, log=lines.append)
    assert vis.focus_area(1, 2, 3, 4) is False
    assert vis.walk_to(10, 10) is True
    assert vis.point(10, 10, on_tap=lambda: "klik") == "klik"
    vis.message("  ahoj   světe ")
    assert any("ahoj světe" in s for s in lines) and all(s.startswith("[Vizuál]") for s in lines)


def test_read_area_and_compat_functions():
    ov = FakeOverlay()
    VA.connect(ov, log=None)
    VA.analyze_text_region(10, 10, 200, 30, label="Čtu ceník…")
    VA.visualize_focus_area(1, 1, 50, 50)
    VA.display_feedback_message("Hotovo", 1.5)
    VA.switch_context_window("Finder")
    assert VA.execute_interaction_point(20, 20) is None
    names = [c[0] for c in ov.calls]
    assert names == ["highlight", "mood", "say", "highlight", "say", "say", "click"]
    assert ov.calls[2][1] == {"text": "Čtu ceník…", "for": 2.5}
    VA.connect(None, log=None)


def test_parse_color():
    assert VA.parse_color("#ff0000") == (1.0, 0.0, 0.0)
    assert VA.parse_color("Zelena") == VA.COLORS["zelena"]
    assert VA.parse_color((2, -1, 0.5)) == (1.0, 0.0, 0.5)
    assert VA.parse_color("") is None and VA.parse_color("nesmysl") is None and VA.parse_color(None) is None


# --------------------------------------------- visual_agent: real process protocol
def test_demo_against_a_fake_overlay_process(tmp_path):
    log = tmp_path / "cmds.jsonl"
    ov = VA.OverlayProcess(cmd=[sys.executable, os.path.join(HERE, "fake_overlay.py"), str(log)])
    assert ov.wait_ready(5)
    assert ov.screen == (1280.0, 800.0)
    VA.demo(rounds=1, overlay=ov, pause=0, log=None)
    ov.close()
    assert ov.proc is None
    cmds = [json.loads(s) for s in log.read_text(encoding="utf-8").splitlines()]
    kinds = [c["cmd"] for c in cmds]
    assert kinds.count("highlight") == 3 and kinds.count("click") == 3 and kinds.count("walk") == 3
    assert kinds[-1] == "quit"
    for c in cmds:
        if c["cmd"] in ("click", "walk", "highlight"):
            assert 0 <= c["x"] <= 1280 and 0 <= c["y"] <= 800
            assert c["cmd"] != "highlight" or (c["x"] + c["w"] <= 1280 and c["y"] + c["h"] <= 800)


def test_overlay_process_that_never_gets_ready_is_cleaned_up():
    ov = VA.OverlayProcess(cmd=[sys.executable, "-c", "import time; time.sleep(30)"])
    assert ov.wait_ready(0.5) is False
    assert ov.proc is None and not ov.on
    assert ov.send("say", text="x") is None
    assert VA.OverlayProcess(cmd=["/nonexistent/overlay"]).wait_ready(0.1) is False
