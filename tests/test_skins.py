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
    for name in (None, "pavouk", "nesmysl", "liquid"):
        assert isinstance(skins.painter(name), skins.Liquid), name     # the ink spider with visible hands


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


def _inside(name, ops, geo, pad=0.0):
    x0, y0, x1, y1 = geo["bbox"]
    for op in ops:
        for x, y, r in _extent(op):
            assert math.isfinite(x) and math.isfinite(y) and math.isfinite(r), (name, op)
            assert x - r >= x0 - 1 - pad and x + r <= x1 + 1 + pad and y - r >= y0 - 1 - pad and y + r <= y1 + 1 + pad, \
                (name, op[0])


def test_every_listed_skin_has_its_own_painter():
    for name in skins.SKINS:
        p = skins.painter(name)
        assert p is not sc.paint_ops, name
        assert isinstance(p, skins.Liquid) == (name == "pavouk"), name
    assert isinstance(skins.painter("Widow-Gold "), skins.Spider)
    assert isinstance(skins.painter("mask-night"), skins.Mask)


def test_spider_species_ops_finite_and_inside_bbox():
    for name in skins.SPIDER_KINDS + ("widow-gold", "jumper-jewel", "tarantula-cobalt", "crystal-ruby"):
        n = 0
        for _t, _sim, geo, _p, ops in _run(name, seconds=20.0):
            assert ops
            _inside(name, ops, geo)
            n += 1
        assert n > 1000


def test_spider_legs_stand_on_the_sim_feet_and_knees_never_jump():
    paint, worst = None, 0.0
    prev = None
    for _t, _sim, geo, paint, _ops in _run("tarantula", seconds=40.0):
        for i, (pts, td) in enumerate(zip(paint.paths, geo["tendrils"])):
            assert pts[0] == geo["legs"][i][0]                 # hip
            assert pts[-1] == td["tip"]                        # foot = the tip that clicks, types and scrolls
        if prev is not None:
            for (h0, k0, f0), pts in zip(prev, paint.paths):
                dh = math.hypot(pts[0][0] - h0[0], pts[0][1] - h0[1])
                dk = math.hypot(pts[1][0] - k0[0], pts[1][1] - k0[1])
                df = math.hypot(pts[-1][0] - f0[0], pts[-1][1] - f0[1])
                worst = max(worst, dk - max(dh, df))
        prev = [(pts[0], pts[1], pts[-1]) for pts in paint.paths]
    assert worst < 20.0, worst          # px per frame at 60 fps beyond what the hip or the foot moves


def test_mask_ops_finite_and_inside_the_dirty_rect():
    for name in ("mask", "mask-kintsugi", "mask-blood", "mask-night"):
        for _t, _sim, geo, _p, ops in _run(name, seconds=20.0):
            assert ops
            # the ink spider underneath is drawn by spider_core.paint_ops, which counts on the
            # overlay's 28 px dirty-rect padding; everything the mask adds is inside the bbox
            _inside(name, ops, geo, pad=28.0 * geo["size"])


def test_mask_slips_now_and_then_and_shows_the_red_eye():
    red = skins.MASK_PALETTES["mask"]["under"]
    shown = hidden = 0
    for t, _sim, geo, _p, ops in _run("mask", seconds=30.0):
        eye = any(op[0] == "ellipse" and op[6][:3] == red for op in ops)
        ph = t % skins.SLIP_EVERY
        if 0.4 < ph < skins.SLIP_FOR - 0.4 and geo["face"]["sleep"] < 0.5:
            assert eye
            shown += 1
        elif ph > skins.SLIP_FOR + 0.1:
            assert not eye
            hidden += 1
    assert shown > 60 and hidden > 1000


def test_aura_skins_ops_finite_and_inside_bbox():
    for cls in skins.AURA_SKINS:
        for name in list(cls.PALETTES)[:2]:
            n = 0
            for _t, _sim, geo, _p, ops in _run(name, seconds=20.0):
                assert ops
                _inside(name, ops, geo)
                n += 1
            assert n > 1000


def test_aura_skins_reach_the_working_tip():
    """Leg-less skins still show where they click: something is drawn at every working tip."""
    for cls in skins.AURA_SKINS:
        name = next(iter(cls.PALETTES))
        seen = 0
        for _t, _sim, geo, _p, ops in _run(name, seconds=16.0):
            for td in geo["tendrils"]:
                if td["work"] > 0.9:
                    tx, ty = td["tip"]
                    assert any(op[0] in ("radial_ellipse", "circle", "ring") and abs(op[1] - tx) < 1.0 and abs(op[2] - ty) < 1.0
                               for op in ops), name
                    seen += 1
        assert seen > 30, name


def test_liquid_ops_finite_and_inside_the_dirty_rect():
    hands = 0
    for _t, _sim, geo, _p, ops in _run("pavouk", seconds=20.0):
        assert ops
        _inside("pavouk", ops, geo, pad=28.0 * geo["size"])      # spider_core.paint_ops counts on the overlay padding
        hands += any(td["work"] > 0.5 for td in geo["tendrils"])
    assert hands > 100


def _points(op):
    """Drawn (non-glow) points of an op."""
    if op[0] == "polys":
        return [p for pts in op[1] for p in pts]
    if op[0] in ("poly", "line", "radial"):
        return op[1]
    if op[0] == "circle":
        return [(op[1], op[2])]
    return []


def test_working_hands_are_drawn_at_the_tip():
    """Every skin family draws its own hand (fingers, claws, glove, sigil...) right at a working tip."""
    for name in ("pavouk", "widow", "mask", "sunny", "ophan", "singularity", "eclipse", "obelisk", "conclave",
                 "seal", "pendulum", "swarm"):
        seen = 0
        for _t, _sim, geo, _p, ops in _run(name, seconds=14.0):
            for td in geo["tendrils"]:
                if td["work"] > 0.9:
                    tx, ty = td["tip"]
                    near = [op for op in ops if any(math.hypot(x - tx, y - ty) < 14.0 * geo["size"] for x, y in _points(op))]
                    assert len(near) >= 3, name
                    seen += 1
        assert seen > 30, name


def test_a_tap_flashes_under_every_skin():
    for name in ("pavouk", "trigon", "widow", "mask", "sunny", "obelisk", "swarm"):
        flashes = 0
        for _t, _sim, geo, _p, ops in _run(name, seconds=16.0):
            for rp in geo["ripples"]:
                if rp[2] < skins.HandFX.FLASH * 0.8:
                    assert any(op[0] == "radial_ellipse" and abs(op[1] - rp[0]) < 0.5 and abs(op[2] - rp[1]) < 0.5
                               for op in ops), name
                    flashes += 1
        assert flashes > 5, name


def test_swarm_is_one_creature_not_loose_beads():
    """Swarm: hundreds of plates over one body, and a face (two eyes) - not a handful of loose balls."""
    core = skins.SWARM_PALETTES["swarm"]["core"]
    for t, _sim, geo, _p, ops in _run("swarm", seconds=6.0):
        if t < 1.0:
            continue
        units = sum(len(op[1]) for op in ops if op[0] == "polys" and op[2][3] == 1.0)
        assert units > 300, units
        eyes = [op for op in ops if op[0] == "poly" and op[2][:3] == core]
        if geo["face"]["happy"] < 0.5 and geo["face"]["sleep"] < 0.5 and _p.fz < 0.3:
            assert len(eyes) == 2


def test_unit_robots_unfold_legs_when_walking_and_fold_back_at_rest():
    for name in ("swarm", "mech"):
        walked = rested = 0
        for _t, _sim, geo, paint, _ops in _run(name, seconds=30.0):
            mv = paint.speed / (110 * geo["size"])
            if mv > 0.9 and min(paint.limb) > 0.8:
                walked += 1
            if mv < 0.01 and not any(td["work"] > 0.02 for td in geo["tendrils"]) and max(paint.limb) < 0.05:
                rested += 1
        assert walked > 20 and rested > 20, (name, walked, rested)


def test_every_skin_has_a_crazy_moment(monkeypatch):
    """Every skin does its crazy thing for a few seconds now and then - drawn inside its bbox."""
    monkeypatch.setattr(skins, "FREAK_FIRST", (1.0, 1.5))
    monkeypatch.setattr(skins, "FREAK_GAP", (4.0, 4.5))
    names = ["pavouk", "widow", "crystal", "trigon", "mask"] + [next(iter(cls.PALETTES)) for cls in skins.AURA_SKINS]
    for name in names:
        crazy = calm = 0
        plain = None
        for _t, _sim, geo, paint, ops in _run(name, seconds=8.0):
            loose = name in ("pavouk", "mask") or name in skins.SPIDER_PALETTES
            _inside(name, ops, geo, pad=28.0 * geo["size"] if loose else 0.0)
            if paint.fz > 0.95:
                crazy += 1
            elif paint.fz == 0.0:
                calm += 1
                plain = len(ops)
        assert crazy > 60 and calm > 60 and plain, (name, crazy, calm)


def test_crazy_moment_comes_when_a_task_is_done_and_now_and_then_when_idle():
    class Obj:
        name = "sunny"
    o, dt = Obj(), 1 / 60

    def geo(t, happy=0.0, work=0.0):
        return {"t": t, "face": {"happy": happy, "sleep": 0.0}, "tendrils": [{"work": work}]}
    t = 0.0
    while t < 40.0:                                                # busy the whole time: never
        assert skins._freak(o, geo(t, work=1.0), dt) == 0.0
        t += dt
    seen = []
    while t < 40.0 + skins.FREAK_LEN + 1.0:                        # a task is done: at once, for FREAK_LEN
        seen.append(skins._freak(o, geo(t, happy=1.0, work=1.0), dt))
        t += dt
    assert max(seen[:5]) < 0.2 and min(seen[60:150]) > 0.99 and seen[-1] == 0.0
    start = None
    while t < 40.0 + skins.FREAK_LEN + 1.0 + skins.FREAK_GAP[1] + 6.0:
        if skins._freak(o, geo(t), dt) > 0.0 and start is None:   # idle: on its own within the gap
            start = t
        t += dt
    assert start is not None
