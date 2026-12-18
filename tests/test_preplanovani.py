# Přeplánování pohybu (zadání oddíl 3 bod 3, oddíl 5 body 5 a 6): prvek se posune -> "retarget" plynule
# přesměruje běžící click/tap/drag (bez skoku polohy i rychlosti špičky), prvek se vymění -> "abort" zruší
# úkol bez vstupu ('tap'), neplatné souřadnice -> 'error', nulová vzdálenost nezamrzne.
# Řízený čas: pevné dt, pevný seed.  Spuštění: python -m pytest tests/test_preplanovani.py
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "agent")))
import spider_core as sc  # noqa: E402

DT = 1.0 / 60.0
MAX_STEP = 60.0          # px za snímek (60 fps) - víc už je teleport
MAX_KINK = 15.0          # px - o kolik se smí změnit posun špičky mezi snímky v okamžiku přesměrování


def make_sim(seed=7):
    random.seed(seed)                      # část „živé vrstvy“ bere z modulu random
    sim = sc.SpiderSim(1920, 1080, seed=seed)
    for _ in range(30):
        sim.update(DT)
    return sim


def tip(sim):
    t = sim.task
    if t is None or "side" not in t:
        return None
    l = sim._task_leg(t["side"])
    return l.fx, l.fy


def run(sim, secs, on_frame=None):
    """Pustí simulaci; vrátí seznam (čas, ack, poloha špičky úkolu v tu chvíli)."""
    out, tt = [], 0.0
    while tt < secs:
        if on_frame:
            on_frame(sim, tt)
        ev = sim.update(DT)
        tt += DT
        p = tip(sim)
        for e in ev:
            out.append((tt, e, p))
        if any(e["event"] in ("done", "cancelled", "error") for e in ev):
            break
    return out


def events(log, aid=None):
    return [e["event"] for _, e, _ in log if aid is None or e.get("ack") == aid]


def test_retarget_mid_reach_taps_the_new_point_without_teleport():
    sim = make_sim()
    x0, y0 = sim.x + 300.0, sim.y + 40.0
    assert sim.handle({"cmd": "click", "id": "c1", "x": x0, "y": y0}) == []
    nx, ny = x0 + 25.0, y0 - 30.0
    st = {"done": False, "prev": None, "steps": [], "rt_at": None}

    def frame(sim, tt):
        t = sim.task
        if not st["done"] and t and t.get("ph") == "reach" and t["tt"] > 0.09:
            acks = sim.handle({"cmd": "retarget", "id": "c1", "x": nx, "y": ny})
            assert [a["event"] for a in acks] == ["retargeted"]
            st["done"] = True
            st["rt_at"] = len(st["steps"])

    log, tt = [], 0.0
    while tt < 6.0:
        frame(sim, tt)
        before = tip(sim)
        ev = sim.update(DT)
        tt += DT
        after = tip(sim)
        if before and after and sim.task and sim.task.get("ph") in ("reach", "hold"):
            st["steps"].append((after[0] - before[0], after[1] - before[1]))
        for e in ev:
            log.append((tt, e, after))
        if any(e["event"] == "done" for e in ev):
            break
    assert st["done"], "úkol se do fáze reach vůbec nedostal"
    taps = [(e, p) for _, e, p in log if e["event"] == "tap"]
    assert len(taps) == 1
    e, p = taps[0]
    assert (e["x"], e["y"]) == (nx, ny)
    assert math.hypot(p[0] - nx, p[1] - ny) <= 3.0, "špička při 'tap' není v novém bodě: %r" % (p,)
    assert events(log)[-1] == "done"
    steps = st["steps"]
    assert max(math.hypot(*d) for d in steps) < MAX_STEP, "teleport špičky"
    i = st["rt_at"]
    assert 0 < i < len(steps)
    a, b = steps[i - 1], steps[i]
    assert math.hypot(b[0] - a[0], b[1] - a[1]) < MAX_KINK, "zlom rychlosti při přesměrování: %r -> %r" % (a, b)


def test_retarget_keeps_tip_velocity_continuous():
    """Jemně (krok simulace 1/240 s): v okamžiku přesměrování se rychlost špičky nesmí utnout ani skočit -
    změní se jen o to, co dá zrychlení během jednoho kroku (bez přenosu rychlosti by spadla skoro na nulu)."""
    H = sc.SUBSTEP
    sim = make_sim()
    x0, y0 = sim.x + 300.0, sim.y + 150.0
    sim.handle({"cmd": "click", "id": "v", "x": x0, "y": y0})
    vel, ri = [], None
    for _ in range(6000):
        t = sim.task
        if ri is None and t and t.get("ph") == "reach" and t["tt"] > 0.09:
            sim.handle({"cmd": "retarget", "id": "v", "x": x0 + 60.0, "y": y0 - 70.0})
            ri = len(vel)
        b = tip(sim)
        ev = sim.update(H)
        a = tip(sim)
        if a and b:
            assert math.hypot(a[0] - b[0], a[1] - b[1]) < MAX_STEP / 4.0, "teleport špičky"
            vel.append(((a[0] - b[0]) / H, (a[1] - b[1]) / H))
        if any(e["event"] == "done" for e in ev):
            break
    assert ri is not None and 0 < ri < len(vel)
    v0, v1 = vel[ri - 1], vel[ri]
    sp = math.hypot(*v0)
    assert sp > 50.0, "měření nemá smysl: špička se skoro nehýbe (%.1f px/s)" % sp
    assert math.hypot(v1[0] - v0[0], v1[1] - v0[1]) < 0.35 * sp, "skok rychlosti: %r -> %r" % (v0, v1)


def test_retarget_while_approaching_goes_to_the_new_point():
    sim = make_sim(3)
    sim.handle({"cmd": "tap", "id": "t1", "x": sim.x + 700.0, "y": sim.y + 200.0})
    for _ in range(10):
        sim.update(DT)
    assert sim.task["ph"] == "approach"
    nx, ny = sim.x - 500.0, sim.y - 150.0
    assert [a["event"] for a in sim.handle({"cmd": "retarget", "id": "t1", "x": nx, "y": ny})] == ["retargeted"]
    log = run(sim, 8.0)
    taps = [(e, p) for _, e, p in log if e["event"] == "tap"]
    assert len(taps) == 1 and (taps[0][0]["x"], taps[0][0]["y"]) == (nx, ny)
    assert math.hypot(taps[0][1][0] - nx, taps[0][1][1] - ny) <= 3.0
    assert events(log)[-1] == "done"


def test_retarget_far_out_of_reach_comes_back_and_walks():
    sim = make_sim(5)
    sim.handle({"cmd": "click", "id": "c2", "x": sim.x + 250.0, "y": sim.y})
    for _ in range(600):
        sim.update(DT)
        if sim.task and sim.task.get("ph") == "reach" and sim.task["tt"] > 0.05:
            break
    assert sim.task["ph"] == "reach"
    nx, ny = sim.x - 600.0, sim.y + 300.0
    sim.handle({"cmd": "retarget", "id": "c2", "x": nx, "y": ny})
    assert sim.task["ph"] == "unreach"
    log = run(sim, 8.0)
    taps = [(e, p) for _, e, p in log if e["event"] == "tap"]
    assert len(taps) == 1 and math.hypot(taps[0][1][0] - nx, taps[0][1][1] - ny) <= 3.0
    assert events(log)[-1] == "done"


def test_retarget_after_touch_is_ignored():
    sim = make_sim()
    x0, y0 = sim.x + 300.0, sim.y
    sim.handle({"cmd": "click", "id": "c3", "x": x0, "y": y0})
    log = []
    for _ in range(600):
        ev = sim.update(DT)
        log += ev
        if any(e["event"] == "tap" for e in ev):
            break
    acks = sim.handle({"cmd": "retarget", "id": "c3", "x": x0 + 100, "y": y0})
    assert [a["event"] for a in acks] == ["ignored"]
    assert (sim.task["x"], sim.task["y"]) == (x0, y0)
    assert sim.handle({"cmd": "retarget", "id": "nikdo", "x": 1, "y": 2}) == []


def test_retarget_queued_task():
    sim = make_sim()
    sim.handle({"cmd": "walk", "id": "w", "x": sim.x + 100, "y": sim.y})
    sim.handle({"cmd": "click", "id": "q", "x": 100, "y": 100})
    assert [a["event"] for a in sim.handle({"cmd": "retarget", "id": "q", "x": 400, "y": 300})] == ["retargeted"]
    log = run(sim, 2.0)
    assert events(log, "w") == ["done"]
    log = run(sim, 8.0)
    taps = [e for _, e, _ in log if e["event"] == "tap"]
    assert taps and (taps[0]["x"], taps[0]["y"]) == (400.0, 300.0)


def test_abort_mid_reach_gives_no_tap_and_withdraws_smoothly():
    sim = make_sim()
    sim.handle({"cmd": "click", "id": "a1", "x": sim.x + 300.0, "y": sim.y + 40.0})
    for _ in range(600):
        sim.update(DT)
        if sim.task and sim.task.get("ph") == "reach" and sim.task["tt"] > 0.1:
            break
    l = sim._task_leg(sim.task["side"])
    acks = sim.handle({"cmd": "abort", "id": "a1"})
    assert [a["event"] for a in acks] == ["cancelled"]
    assert sim.task is None
    log, prev = [], (l.fx, l.fy)
    for _ in range(180):
        log += sim.update(DT)
        assert math.hypot(l.fx - prev[0], l.fy - prev[1]) < MAX_STEP, "chapadlo se nestahuje plynule"
        prev = (l.fx, l.fy)
    assert "tap" not in [e["event"] for e in log]
    assert not l.locked
    hx, hy = sim.hip_world(l)
    assert math.hypot(l.fx - hx, l.fy - hy) < l.reach, "chapadlo zůstalo natažené"


def test_abort_queued_and_cancel_alias():
    sim = make_sim()
    sim.handle({"cmd": "click", "id": "b1", "x": sim.x + 600, "y": sim.y})
    sim.handle({"cmd": "click", "id": "b2", "x": sim.x - 600, "y": sim.y})
    sim.update(DT)
    assert [a["event"] for a in sim.handle({"cmd": "cancel", "id": "b2"})] == ["cancelled"]
    assert [a["event"] for a in sim.handle({"cmd": "abort", "id": "b1"})] == ["cancelled"]
    assert sim.task is None and not sim.queue
    log = run(sim, 3.0)
    assert "tap" not in events(log)
    assert sim.handle({"cmd": "abort", "id": "b1"}) == []        # už neběží: nic


def test_bad_coordinates_are_an_error_and_never_tap():
    sim = make_sim()
    bad = [float("nan"), float("inf"), -float("inf"), None, "nan", "abc"]
    n = 0
    for cmd in ("click", "tap", "drag", "walk"):
        for v in bad:
            n += 1
            aid = "e%d" % n
            acks = sim.handle({"cmd": cmd, "id": aid, "x": v, "y": 300})
            assert [a["event"] for a in acks] == ["error"], (cmd, v, acks)
            acks = sim.handle({"cmd": cmd, "id": aid + "y", "x": 300, "y": v})
            assert [a["event"] for a in acks] == ["error"], (cmd, v, acks)
    assert [a["event"] for a in sim.handle({"cmd": "click", "id": "nox", "y": 3})] == ["error"]
    assert sim.task is None and not sim.queue
    log = run(sim, 2.0)
    assert "tap" not in events(log)
    assert math.isfinite(sim.x) and math.isfinite(sim.y)


def test_retarget_with_bad_coordinates_cancels_without_tap():
    sim = make_sim()
    sim.handle({"cmd": "click", "id": "r1", "x": sim.x + 300.0, "y": sim.y})
    for _ in range(600):
        sim.update(DT)
        if sim.task and sim.task.get("ph") == "reach":
            break
    acks = sim.handle({"cmd": "retarget", "id": "r1", "x": float("nan"), "y": 5})
    assert [a["event"] for a in acks] == ["error"]
    assert sim.task is None
    log = run(sim, 2.0)
    assert "tap" not in events(log)
    assert math.isfinite(sim.x) and math.isfinite(sim.y)


def test_zero_distance_does_not_freeze():
    for cmd in ("click", "tap", "drag"):
        sim = make_sim(11)
        m = {"cmd": cmd, "id": "z", "x": sim.x, "y": sim.y}     # přesně pod tělem
        if cmd == "drag":
            m.update(dx=0, dy=0, ms=100)
        assert sim.handle(m) == []
        log = run(sim, 5.0)
        ev = events(log, "z")
        assert "error" not in ev and "done" in ev, (cmd, ev)
        assert log[-1][0] <= 5.0
    sim = make_sim(11)
    sim.handle({"cmd": "walk", "id": "zw", "x": sim.x, "y": sim.y})
    log = run(sim, 5.0)
    assert events(log, "zw") == ["done"]


def test_retarget_is_deterministic():
    def once():
        sim = make_sim(21)
        sim.handle({"cmd": "click", "id": "d", "x": sim.x + 300, "y": sim.y + 50})
        for _ in range(600):
            sim.update(DT)
            if sim.task and sim.task.get("ph") == "reach" and sim.task["tt"] > 0.08:
                break
        sim.handle({"cmd": "retarget", "id": "d", "x": sim.x + 280, "y": sim.y + 90})
        return [(round(t, 4), e["event"]) for t, e, _ in run(sim, 6.0)]
    assert once() == once()
