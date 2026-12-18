"""Z okna do okna a omezení pohybu (docs/TVOR-JEDNO-ZADANI.md, oddíl 6 a 9).

Čistě pythonová simulace těla (agent/spider_core.py), řízený čas, pevný seed; povely přes sim.handle({...}).
  * walk s via / path: tělo projde v blízkosti každého bodu plynule (bez zastavení, bez teleportu), ack done
  * hop_edge: odchod za hranu jednoho displeje, příchod na hraně druhého; skok jen mimo viditelnou plochu;
    ack 'anchored' až po opětovném ukotvení, tap přijatý během přechodu nepřijde dřív
  * omezit_pohyb: v klidu 60 s žádné toulání / hra / gesto / bláznivá chvilka, klik funguje s přesností do 3 px
  * permissions: klíč omezit_pohyb přežije sanitize a uložení, starý settings.json bez klíče = False
"""
import json
import math
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import spider_core as SC  # noqa: E402
import permissions as P  # noqa: E402

H = SC.SUBSTEP
W_SCR, H_SCR = 1440.0, 900.0
SKOK = 40.0                 # px za jeden SUBSTEP (1/240 s) – víc už je teleport (chůze ≤ ~1100 px/s ≈ 4,6 px)


def nova_sim(x=720.0, y=450.0, mode="follow", seed=77):
    sim = SC.SpiderSim(W_SCR, H_SCR, size=1.0, seed=seed, mode=mode)
    sim.handle({"cmd": "jump", "id": "j0", "x": x, "y": y})
    sim.update(H)
    return sim


def viditelne(x, y, m=0.0):
    return -m <= x <= W_SCR + m and -m <= y <= H_SCR + m


def projdi(sim, limit=20.0, kazdy=None):
    """Krokuje po SUBSTEPech, dokud tělo něco dělá. → [(t, ack)]"""
    acks = []
    t_end = sim.t + limit
    while (sim.busy or sim.goal is not None) and sim.t < t_end:
        for a in sim.update(H):
            acks.append((sim.t, a))
        if kazdy:
            kazdy(sim, acks)
    return acks


# ----------------------------------------------------------------- via / path
def _cesta(povel, body, konec):
    sim = nova_sim(200.0, 700.0)
    sim.handle(povel)
    nejbliz = [1e9] * len(body)
    stav = {"px": sim.x, "py": sim.y, "skok": 0.0, "vmin": 1e9, "rozjel": False}

    def kazdy(s, _acks):
        for i, (bx, by) in enumerate(body):
            nejbliz[i] = min(nejbliz[i], math.hypot(s.x - bx, s.y - by))
        stav["skok"] = max(stav["skok"], math.hypot(s.x - stav["px"], s.y - stav["py"]))
        stav["px"], stav["py"] = s.x, s.y
        v = math.hypot(s.vx, s.vy)
        if v > 150.0:
            stav["rozjel"] = True
        t = s.task
        if stav["rozjel"] and t is not None and t.get("wp") and t["wi"] < len(t["wp"]) - 1:
            stav["vmin"] = min(stav["vmin"], v)            # rychlost před posledním bodem (průjezdní úseky)

    acks = projdi(sim, kazdy=kazdy)
    ev = [a["event"] for _t, a in acks if a.get("ack") == "w"]
    print("nejblíž k bodům:", [round(d, 1) for d in nejbliz], "max skok/krok %.2f px" % stav["skok"],
          "min rychlost na průjezdu %.0f px/s" % stav["vmin"], ev)
    assert ev and ev[-1] == "done", ev
    assert ev.count("done") == 1
    for i, d in enumerate(nejbliz):
        assert d <= 30.0, "bod %d minul o %.1f px" % (i, d)
    assert stav["skok"] < SKOK, "teleport %.1f px" % stav["skok"]
    assert stav["vmin"] > 60.0, "na průjezdním bodě se zastavil (%.0f px/s)" % stav["vmin"]
    assert math.hypot(sim.x - konec[0], sim.y - konec[1]) < 1.0


def test_walk_via_projde_body_plynule():
    body = [(500.0, 300.0), (900.0, 650.0), (1250.0, 250.0)]
    _cesta({"cmd": "walk", "id": "w", "x": 1250.0, "y": 250.0, "via": [list(p) for p in body[:2]]}, body,
           body[-1])


def test_path_povel():
    body = [(400.0, 200.0), (1000.0, 200.0), (1100.0, 600.0)]
    _cesta({"cmd": "path", "id": "w", "points": [list(p) for p in body]}, body, body[-1])


def test_via_spatne_body_error():
    sim = nova_sim()
    a = sim.handle({"cmd": "walk", "id": "b", "x": 10, "y": 10, "via": [[1, float("nan")]]})
    assert a and a[0]["event"] == "error"
    a = sim.handle({"cmd": "walk", "id": "c", "x": 10, "y": 10, "via": "nic"})
    assert a and a[0]["event"] == "error"
    assert not sim.busy


# ------------------------------------------------------------------ hop_edge
def _hop(out, inn, start=(1250.0, 450.0), tap=(200.0, 320.0), **kw):
    sim = nova_sim(*start)
    sim.handle(dict({"cmd": "hop_edge", "id": "h", "out": list(out), "in": list(inn)}, **kw))
    sim.update(H)
    sim.handle({"cmd": "tap", "id": "t", "x": tap[0], "y": tap[1]})     # přijatý během přechodu
    stav = {"px": sim.x, "py": sim.y, "skok_vid": 0.0, "skoky": []}

    def kazdy(s, acks):
        d = math.hypot(s.x - stav["px"], s.y - stav["py"])
        if d > SKOK:
            stav["skoky"].append(((stav["px"], stav["py"]), (s.x, s.y)))
        elif viditelne(s.x, s.y):
            stav["skok_vid"] = max(stav["skok_vid"], d)
        stav["px"], stav["py"] = s.x, s.y

    acks = projdi(sim, limit=30.0, kazdy=kazdy)
    seq = [(round(t, 2), a["ack"], a["event"]) for t, a in acks]
    print(seq, "skoky:", stav["skoky"])
    t_anch = [t for t, a in acks if a["ack"] == "h" and a["event"] == "anchored"]
    t_tap = [t for t, a in acks if a["ack"] == "t" and a["event"] == "tap"]
    hev = [a["event"] for _t, a in acks if a["ack"] == "h"]
    assert t_anch, seq
    assert hev[-2:] == ["anchored", "done"], hev
    assert t_tap and t_tap[0] >= t_anch[0], "tap přišel před anchored: %r" % seq
    # jediný skok = přenos za hranami, oba konce mimo viditelnou plochu (i s chapadly)
    assert len(stav["skoky"]) == 1, stav["skoky"]
    (ax, ay), (bx, by) = stav["skoky"][0]
    reach = 130.0                                       # tělo + chapadla od středu
    venku = lambda x, y: max(-x, x - W_SCR, -y, y - H_SCR)   # noqa: E731 – px za hranou plochy
    assert venku(ax, ay) > reach and venku(bx, by) > reach, stav["skoky"]
    assert stav["skok_vid"] < SKOK
    return sim


def test_hop_edge_odchod_a_prichod():
    sim = _hop((W_SCR, 450.0), (0.0, 320.0))
    assert abs(sim.x - 0.0) < 140 and abs(sim.y - 320.0) < 30


def test_hop_edge_tap_ceka_na_ukotveni():
    """Během přechodu tap nesmí přijít; po anchored ano a se všemi oporami na zemi v okamžiku anchored."""
    sim = nova_sim(1200.0, 300.0)
    sim.handle({"cmd": "hop_edge", "id": "h", "out": [W_SCR, 300.0], "in": [0.0, 500.0]})
    prisel = None
    zem = None
    while sim.t < 20.0 and (sim.busy or prisel is None):
        if sim.t > 0.3 and not any(q.get("id") == "t" for q in sim.queue) and prisel is None and \
                (sim.task is None or sim.task.get("id") != "t"):
            sim.handle({"cmd": "click", "id": "t", "x": 160.0, "y": 500.0})
        for a in sim.update(H):
            if a["ack"] == "h" and a["event"] == "anchored":
                prisel = sim.t
                zem = all((not l.swing) and l.z <= 0.5 for l in sim.legs if not l.locked)
            if a["ack"] == "t" and a["event"] == "tap":
                assert prisel is not None, "tap před anchored"
                assert sim.t >= prisel
    assert prisel is not None and zem


def test_hop_edge_s_obdelniky_displeju():
    """Hrana podle zadaných obdélníků displejů (out_rect/in_rect): odchod dolů, příchod shora."""
    sim = nova_sim(700.0, 700.0)
    sim.handle({"cmd": "hop_edge", "id": "h", "out": [700.0, H_SCR], "in": [300.0, 0.0],
                "out_rect": [0, 0, W_SCR, H_SCR], "in_rect": [0, 0, W_SCR, H_SCR]})
    acks = projdi(sim, limit=20.0)
    assert [a["event"] for _t, a in acks if a["ack"] == "h"][-2:] == ["anchored", "done"]
    assert abs(sim.y) < 2.0 and abs(sim.x - 300.0) < 2.0


def test_hop_edge_zruseni_vrati_na_plochu():
    sim = nova_sim(1300.0, 450.0)
    sim.handle({"cmd": "hop_edge", "id": "h", "out": [W_SCR, 450.0], "in": [0.0, 300.0]})
    for _ in range(int(0.9 / H)):
        sim.update(H)
        if not viditelne(sim.x, sim.y, 30.0):
            break
    sim.handle({"cmd": "stop"})
    projdi(sim, limit=10.0)
    assert viditelne(sim.x, sim.y, 5.0), (sim.x, sim.y)


# ------------------------------------------------------------- omezit_pohyb
def test_omezit_pohyb_klid_bez_toulani_a_her():
    sim = nova_sim(700.0, 450.0, mode="wander")
    sim.handle({"cmd": "omezit_pohyb", "on": True})
    sim.handle({"cmd": "mood", "mood": "happy"})
    sim.handle({"cmd": "think", "on": True})
    x0, y0 = sim.x, sim.y
    skin = types.SimpleNamespace(name="Sunny")
    import skins as SK
    fz_max, gesta, max_d, swingy, hap = 0.0, set(), 0.0, 0, 0.0
    n = 0
    while sim.t < 61.0:
        if n % 40 == 0:                                  # majitel hýbe myší kolem tvora
            sim.set_cursor(sim.x + 60 * math.cos(sim.t), sim.y + 60 * math.sin(sim.t))
        sim.update(H)
        n += 1
        if sim.gest is not None:
            gesta.add(sim.gest["kind"])
        if sim.t > 3.0:                                  # krok stranou od textu při čtení je pracovní pohyb
            max_d = max(max_d, math.hypot(sim.x - x0, sim.y - y0))
            swingy += sum(1 for l in sim.legs if l.swing)
        if n % 4 == 0:
            g = sim.geometry()
            hap = max(hap, g["face"]["happy"])
            fz_max = max(fz_max, SK._freak(skin, g, 4 * H))
        if sim.t < 3.0:
            x0, y0 = sim.x, sim.y
    print("gesta:", gesta, "posun %.2f px" % max_d, "swing-kroků", swingy, "bláznění %.3f" % fz_max,
          "úsměv %.2f" % hap)
    assert not gesta, gesta
    assert max_d < 2.0
    assert swingy == 0
    assert fz_max == 0.0
    assert 0.2 < hap <= 0.5                              # výraz zůstal čitelný, jen bez bláznění

    # bez omezení se tentýž tvor toulá a hraje si (kontrola, že test něco měří)
    sim2 = nova_sim(700.0, 450.0, mode="wander")
    g2, d2 = set(), 0.0
    while sim2.t < 61.0:
        sim2.update(H)
        if sim2.gest is not None:
            g2.add(sim2.gest["kind"])
        d2 = max(d2, math.hypot(sim2.x - 700.0, sim2.y - 450.0))
    assert g2 and d2 > 100.0, (g2, d2)


def test_omezit_pohyb_klik_presny():
    sim = nova_sim(700.0, 450.0, mode="wander")
    sim.handle({"cmd": "omezit_pohyb", "on": True})
    for _ in range(int(5.0 / H)):
        sim.update(H)
    for i, (tx, ty) in enumerate([(820.0, 380.0), (400.0, 600.0), (1100.0, 200.0)]):
        aid = "k%d" % i
        sim.handle({"cmd": "click", "id": aid, "x": tx, "y": ty})
        tap = None
        done = False
        t_end = sim.t + 10.0
        while sim.t < t_end and not done:
            for a in sim.update(H):
                if a["ack"] == aid and a["event"] == "tap":
                    l = sim._task_leg(sim.task["side"])
                    tap = math.hypot(l.fx - tx, l.fy - ty)
                if a["ack"] == aid and a["event"] == "done":
                    done = True
        print("klik", aid, "odchylka %.2f px" % tap)
        assert done and tap is not None and tap <= 3.0
    sim.handle({"cmd": "omezit_pohyb", "on": False})
    assert sim.omezit is False


# -------------------------------------------------------------- permissions
def test_permissions_klic_omezit_pohyb(tmp_path):
    assert P.DEFAULTS["omezit_pohyb"] is False
    assert P.Policy.sanitize({})["omezit_pohyb"] is False
    assert P.Policy.sanitize({"omezit_pohyb": True})["omezit_pohyb"] is True
    assert P.Policy.sanitize({"omezit_pohyb": "ano"})["omezit_pohyb"] is True
    assert P.Policy.sanitize({"omezit_pohyb": None})["omezit_pohyb"] is False
    # starý soubor (aktuální verze) bez klíče → False, nic jiného se nemění
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"version": P.SETTINGS_VERSION, "web": False, "typing": True}), encoding="utf-8")
    p = P.Policy.load(str(f))
    assert p.omezit_pohyb is False and p.web is False and p.typing is True
    # zapnout, uložit, načíst znovu → přežije
    assert p.update({"omezit_pohyb": True}) == []
    p.save()
    assert json.loads(f.read_text(encoding="utf-8"))["omezit_pohyb"] is True
    assert P.Policy.load(str(f)).omezit_pohyb is True
    # starší verze souboru (migrace) bez klíče → False
    f2 = tmp_path / "old.json"
    f2.write_text(json.dumps({"version": 1, "web": True}), encoding="utf-8")
    assert P.Policy.load(str(f2)).omezit_pohyb is False
    # nový soubor (tovární nastavení) → False
    assert P.Policy.load(str(tmp_path / "novy.json")).omezit_pohyb is False


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-s", "-q"]))
