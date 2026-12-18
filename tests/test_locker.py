"""Šatna (skin locker): the preview stage, the compact draw ops for the page and the saved choice."""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import locker  # noqa: E402
import skins  # noqa: E402


def _points(op):
    k = op[0]
    if k in ("poly", "line", "clip"):
        p = op[1]
        return list(zip(p[0::2], p[1::2]))
    if k == "polys":
        return [xy for p in op[1] for xy in zip(p[0::2], p[1::2])]
    if k in ("circle", "ring", "ellipse", "rell"):
        return [(op[1], op[2])]
    return []


def test_every_skin_has_a_card():
    ids = [s["id"] for s in locker.skin_list()]
    assert ids == list(skins.SKINS)
    for s in locker.skin_list():
        assert s["name"] and s["accent"].startswith("#") and len(s["accent"]) == 7 and s["zoom"] > 0


def test_stage_stays_on_stage_and_is_finite():
    for name in skins.SKINS:
        st = locker.Stage(name)
        far = 0
        for i in range(30 * 20):
            if i == 300:
                st.mouse = (100.0, 80.0)
            ops, cam = st.frame(1 / 30)
            assert ops and all(math.isfinite(c) for c in cam)
            json.dumps(ops)
            body = [xy for op in ops if op[0] in ("ellipse", "circle", "poly") for xy in _points(op)]
            for x, y in body:
                assert math.isfinite(x) and math.isfinite(y)
            # the creature's centre (camera target) never wanders far from the middle of the stage
            cx, cy = st.sim.x - (cam[0] - locker.STAGE_W / 2), st.sim.y - (cam[1] - locker.STAGE_H / 2)
            if not (-60 < cx < locker.STAGE_W + 60 and -60 < cy < locker.STAGE_H + 60):
                far += 1
        assert far < 15, (name, far)


def test_switching_skin_keeps_the_same_creature():
    st = locker.Stage("pavouk")
    for _ in range(60):
        st.frame(1 / 30)
    x, y = st.sim.x, st.sim.y
    st.set_skin("trigon-plazma")
    ops, _ = st.frame(1 / 30)
    assert st.skin == "trigon-plazma" and ops
    assert math.hypot(st.sim.x - x, st.sim.y - y) < 20
    st.set_skin("nesmysl")
    assert st.skin == "pavouk"


def test_compact_drops_unknown_and_shifts():
    ops = [("circle", 10.0, 20.0, 3.0, (1, 0, 0, 2.0)), ("text", 1, 2), ("line", [(0, 0), (4, 4)], 2.0, (0, 0, 0, 1))]
    out = locker.compact(ops, 10, 10)
    assert out[0] == ["circle", 0.0, 10.0, 3.0, [1, 0, 0, 1.0]]
    assert out[1] == ["line", [-10, -10, -6, -6], 2.0, [0, 0, 0, 1]]
    assert len(out) == 2


def test_save_and_load(tmp_path, monkeypatch):
    p = str(tmp_path / "vzhled.json")
    monkeypatch.delenv("SPIDER_SKIN", raising=False)
    assert locker.load_skin(p) == "pavouk"
    monkeypatch.setenv("SPIDER_SKIN", "trigon")
    assert locker.load_skin(p) == "trigon"
    locker.save_skin("trigon-zlato", p)
    assert locker.load_skin(p) == "trigon-zlato"
    with open(p, "w") as f:
        f.write("{rozbité")
    assert locker.load_skin(p) == "trigon"
    try:
        locker.save_skin("nesmysl", p)
        assert False
    except ValueError:
        pass


def test_init_message_is_json_and_page_is_offline():
    m = locker.init_msg("trigon")
    assert m["equipped"] == "trigon" and set(m["thumbs"]) == set(skins.SKINS)
    # the message grows with the number of skins: every card's still stays small
    assert all(len(json.dumps(ops)) < 60_000 for ops in m["thumbs"].values())
    assert len(json.dumps(m)) < 60_000 * len(skins.SKINS)
    html = locker.LOCKER_HTML
    assert "default-src 'none'" in html and "window.locker" in html
    assert "http://" not in html and "https://" not in html
