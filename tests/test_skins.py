"""Skins: every skin draws the same simulation, stays inside the dirty rect and never jumps."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import skins  # noqa: E402
import spider_core as sc  # noqa: E402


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


def _run(name, seconds=40.0, dt=1 / 60):
    W, H = 1280, 800
    sim = sc.SpiderSim(W, H, size=1.15, seed=3, mode="follow")
    run = sc.ScriptRunner(sc.demo_script(W, H, 1.15), loop=True)
    paint = skins.painter(name)
    t = 0.0
    while t < seconds:
        for c in run.poll(dt):
            sim.handle(c)
        run.feed(sim.update(dt))
        sim.set_cursor(640 + 300 * math.sin(t * 0.5), 400)
        geo = sim.geometry()
        yield t, sim, geo, paint, paint(geo)
        t += dt


def test_unknown_skin_is_the_spider():
    assert skins.painter(None) is sc.paint_ops
    assert skins.painter("pavouk") is sc.paint_ops
    assert skins.painter("nesmysl") is sc.paint_ops


def test_trigon_ops_finite_and_inside_bbox():
    for name in ("trigon", "trigon-zlato", "trigon-obsidian", "trigon-plazma"):
        n = 0
        for _t, _sim, geo, _p, ops in _run(name, seconds=30.0):
            x0, y0, x1, y1 = geo["bbox"]
            assert ops
            for op in ops:
                for x, y, r in _extent(op):
                    assert math.isfinite(x) and math.isfinite(y) and math.isfinite(r), op
                    assert x - r >= x0 - 1 and x + r <= x1 + 1 and y - r >= y0 - 1 and y + r <= y1 + 1, (name, op[0])
            n += 1
        assert n > 1000


def test_trigon_shards_reach_the_task_tip_and_move_smoothly():
    reached, worst, prev = 0, 0.0, None
    for _t, _sim, geo, paint, _ops in _run("trigon", seconds=40.0):
        for i, td in enumerate(geo["tendrils"]):
            if geo["leg_names"][i] in ("L1", "R1") and td["work"] > 0.995:
                tip = td["tip"]
                assert any(math.hypot(o[1][1][0] - tip[0], o[1][1][1] - tip[1]) < 3.0
                           for o in _ops if o[0] == "line" and len(o[1]) == 2), "no beam to the working tip"
                reached += 1
        if prev is not None:
            worst = max(worst, max(math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(paint.free, prev)))
        prev = list(paint.free)
    assert reached > 30
    # px per frame at 60 fps: the free shards glide behind the body, never jump (scales with the walk speed)
    assert worst < 20.0 * sc.WALK_SPEED / 650.0, worst
