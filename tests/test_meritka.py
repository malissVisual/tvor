"""Měřítka kvality pohybu (docs/TVOR-JEDNO-ZADANI.md, oddíl 13 + výchozí hodnoty z oddílu 6).

Automatizovaná měření na čistě pythonové simulaci těla (agent/spider_core.py) s ŘÍZENÝM ČASEM a PEVNÝM SEEDEM.
Nic se nemockuje: povely jdou přes `sim.handle({...})`, čas přes `sim.update(dt)`, události jsou `_ack`.

Každý test naměřené hodnoty vypíše (`pytest -s`) a tam, kde zadání dává tvrdou hranici, je i ověří.
Výchozí hodnoty z oddílu 6 (kontakt kliku, délka kroku, tempo psaní, dvě opory) se ověřují assertem.

Prostředí: simulace běží s pevným krokem SUBSTEP (1/240 s); „snímek“ je volání update(dt).
Zatížená špička (opora) = noha, která NEswinguje (`swing == False`), NENÍ pracovní/gestem držená
(`locked == False`) a stojí na podkladu (`z == 0`).  Pozor: `Leg.locked` v kódu znamená „chapadlo drží úkol nebo
gesto“ (pracovní špička), ne „zatížená opora“.
"""
import math
import os
import random
import statistics
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import spider_core as SC  # noqa: E402

H = SC.SUBSTEP
W_SCR, H_SCR = 1440.0, 900.0
SEED = 1313


# ------------------------------------------------------------------ pomocníci
def nova_sim(seed=SEED, x=None, y=None):
    sim = SC.SpiderSim(W_SCR, H_SCR, size=1.0, seed=seed, mode="follow")
    random.seed(seed)                     # _absorb používá globální random – ať je i to opakovatelné
    if x is not None:
        sim.handle({"cmd": "jump", "id": "j0", "x": x, "y": y})
        sim.update(H)
    return sim


def pracovni_noha(sim, task):
    if task is None or "side" not in task:
        return None
    return sim._task_leg(task["side"])


def zatizena(l):
    return (not l.swing) and (not l.locked) and l.z <= 1e-9


def vykresleny_hrot(sim, name):
    geo = sim.geometry()
    i = geo["leg_names"].index(name)
    return geo["legs"][i][2]


class Zaznam:
    """Krokuje simulaci po SUBSTEPech a sbírá acky s časem."""

    def __init__(self, sim):
        self.sim = sim
        self.acks = []                    # (t, ack dict)

    def krok(self, n=1, hook=None):
        for _ in range(n):
            ev = self.sim.update(H)
            for a in ev:
                self.acks.append((self.sim.t, a))
            if hook is not None:
                hook(ev)

    def dokud(self, cond, max_t=10.0, hook=None):
        t_end = self.sim.t + max_t
        while self.sim.t < t_end:
            self.krok(1, hook)
            if cond():
                return True
        return False

    def done(self, aid):
        return any(a.get("ack") == aid and a.get("event") in ("done", "cancelled", "error", "dropped")
                   for _, a in self.acks)


def tabulka(nazev, radky):
    print("\n=== %s ===" % nazev)
    for r in radky:
        print("  " + " | ".join(str(c) for c in r))


# ------------------------------------------------------------------ 1) Synchronizace + Přesnost
def _klik_s_mericim(sim, tx, ty, aid, frame_dt=None):
    """Jeden klik. Vrátí dict s měřeními v okamžiku ack 'tap'."""
    z = Zaznam(sim)
    sim.handle({"cmd": "click", "id": aid, "x": tx, "y": ty})
    res = {"tap": None, "predbehl": False, "min_d_pred": 1e9}

    def hook(ev):
        t = sim.task
        l = pracovni_noha(sim, t) if t is not None and t.get("id") == aid else None
        for a in ev:
            if a.get("ack") == aid and a.get("event") == "tap" and res["tap"] is None:
                # pracovní noha v okamžiku acku (task může být v témže kroku pořád stejný)
                ln = l if l is not None else sim._task_leg(sim._last_side)
                d_sim = math.hypot(ln.fx - tx, ln.fy - ty)
                rx, ry = vykresleny_hrot(sim, ln.name)
                d_vyk = math.hypot(rx - tx, ry - ty)
                res["tap"] = {"t": sim.t, "d_sim": d_sim, "d_vyk": d_vyk, "z": ln.z, "leg": ln.name}
        if res["tap"] is None and l is not None and l.locked:
            res["min_d_pred"] = min(res["min_d_pred"], math.hypot(l.fx - tx, l.fy - ty))

    if frame_dt is None:
        ok = z.dokud(lambda: z.done(aid), max_t=8.0, hook=hook)
    else:
        # hrubé snímky (zpomalení): měř špičku až na konci snímku, ve kterém ack přišel
        ok = False
        t_end = sim.t + 8.0
        while sim.t < t_end:
            ev = sim.update(frame_dt)
            for a in ev:
                z.acks.append((sim.t, a))
                if a.get("ack") == aid and a.get("event") == "tap" and res["tap"] is None:
                    ln = pracovni_noha(sim, sim.task) or sim._task_leg(sim._last_side)
                    rx, ry = vykresleny_hrot(sim, ln.name)
                    res["tap"] = {"t": sim.t, "d_sim": math.hypot(ln.fx - tx, ln.fy - ty),
                                  "d_vyk": math.hypot(rx - tx, ry - ty), "z": ln.z, "leg": ln.name}
            if z.done(aid):
                ok = True
                break
    res["ok"] = ok
    return res


def _nahodne_cile(rng, n):
    return [(rng.uniform(80, W_SCR - 80), rng.uniform(80, H_SCR - 80)) for _ in range(n)]


def test_synchronizace_a_presnost_tap():
    rng = random.Random(SEED)
    radky, d_sim_all, d_vyk_all = [], [], []
    for frame_dt, label in ((None, "240 Hz (substep)"), (1 / 60, "60 Hz"), (1 / 20, "20 Hz zpomaleno"),
                            (0.25, "4 Hz (clamp 0,1 s)")):
        sim = nova_sim(SEED, 700, 450)
        ds, dv, zs = [], [], []
        for i, (tx, ty) in enumerate(_nahodne_cile(rng, 8)):
            r = _klik_s_mericim(sim, tx, ty, "c%d" % i, frame_dt)
            assert r["ok"], "klik %d nedoběhl" % i
            assert r["tap"] is not None, "ack 'tap' nepřišel"
            ds.append(r["tap"]["d_sim"])
            dv.append(r["tap"]["d_vyk"])
            zs.append(r["tap"]["z"])
        radky.append((label, "max d_sim %.3f px" % max(ds), "max d_vykreslený %.3f px" % max(dv),
                      "max z %.3f" % max(zs)))
        d_sim_all += ds
        d_vyk_all += dv
    tabulka("Synchronizace/Přesnost – vzdálenost špičky od cíle v okamžiku ack 'tap' (cíl ≤ 3 px)", radky)
    assert max(d_sim_all) <= 3.0
    assert max(d_vyk_all) <= 3.0


def test_tap_nikdy_nepredbehne_dotyk():
    """Po každém SUBSTEPu: ack 'tap' smí přijít až v kroku, kdy špička je u cíle (≤ 3 px) a na podkladu."""
    rng = random.Random(SEED + 1)
    sim = nova_sim(SEED, 700, 450)
    predbehnuti, n = 0, 0
    for i, (tx, ty) in enumerate(_nahodne_cile(rng, 10)):
        r = _klik_s_mericim(sim, tx, ty, "p%d" % i)
        n += 1
        if r["tap"] is None or r["tap"]["d_sim"] > 3.0 or r["tap"]["z"] > 0.5:
            predbehnuti += 1
    print("\n=== Synchronizace – předběhnutí: %d z %d kliků (cíl 0) ===" % (predbehnuti, n))
    assert predbehnuti == 0


# ------------------------------------------------------------------ 2) Opory
def _sleduj_opory(sim, z, max_t, cond):
    """Pro každou nohu sleduje souvislé úseky zatížení; vrací seznam (noha, posun_max, délka_s)."""
    stav = {l.name: None for l in sim.legs}      # (x0, y0, t0, max)
    vysl = []

    def hook(_ev):
        for l in sim.legs:
            s = stav[l.name]
            if zatizena(l):
                if s is None:
                    stav[l.name] = [l.fx, l.fy, sim.t, 0.0]
                else:
                    s[3] = max(s[3], math.hypot(l.fx - s[0], l.fy - s[1]))
            elif s is not None:
                vysl.append((l.name, s[3], sim.t - s[2]))
                stav[l.name] = None

    z.dokud(cond, max_t=max_t, hook=hook)
    for name, s in stav.items():
        if s is not None:
            vysl.append((name, s[3], sim.t - s[2]))
    return vysl


def test_opory_zatizena_spicka_neklouze():
    rng = random.Random(SEED + 2)
    sim = nova_sim(SEED, 700, 450)
    z = Zaznam(sim)
    vse = []
    # chůze na různé vzdálenosti (krátké, střední, přes celé okno) a kliky
    for i in range(14):
        tx, ty = rng.uniform(80, W_SCR - 80), rng.uniform(80, H_SCR - 80)
        if i % 3 == 0:
            tx = clamp(sim.x + rng.uniform(-150, 150), 80, W_SCR - 80)
            ty = clamp(sim.y + rng.uniform(-150, 150), 80, H_SCR - 80)
        cmd = "walk" if i % 2 == 0 else "click"
        aid = "o%d" % i
        sim.handle({"cmd": cmd, "id": aid, "x": tx, "y": ty})
        vse += _sleduj_opory(sim, z, 8.0, lambda: z.done(aid))
    vse += _sleduj_opory(sim, z, 3.0, lambda: False)      # klid po práci (fidget)
    posuny = [p for _, p, _ in vse]
    spatne = [(n, round(p, 2), round(d, 3)) for n, p, d in vse if p > 2.0]
    p95 = sorted(posuny)[int(0.95 * (len(posuny) - 1))]
    tabulka("Opory – posun zatížené špičky během jedné opory (cíl ≤ 2 body)", [
        ("počet opor", len(vse)),
        ("medián posunu", "%.4f px" % statistics.median(posuny)),
        ("95. percentil", "%.4f px" % p95),
        ("maximum", "%.4f px" % max(posuny)),
        ("opor nad 2 px", "%d (%s)" % (len(spatne), spatne[:6])),
    ])
    assert max(posuny) <= 2.0, "zatížená špička klouže: %s" % spatne[:6]


def clamp(v, a, b):
    return max(a, min(b, v))


# ------------------------------------------------------------------ 3) Anatomie
def _cisla(obj, cesta="geo"):
    """Projde geometrii a vrátí cesty k NaN / inf."""
    spatne = []
    if isinstance(obj, float):
        if not math.isfinite(obj):
            spatne.append(cesta)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            spatne += _cisla(v, "%s.%s" % (cesta, k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            spatne += _cisla(v, "%s[%d]" % (cesta, i))
    return spatne


def test_anatomie_osm_koncetin_bez_nan_a_skoku():
    rng = random.Random(SEED + 3)
    sim = nova_sim(SEED, 700, 450)
    dt = 1 / 60
    names0 = None
    prev, prev_body = None, None
    max_skok, max_skok_nad_telo, nan, zamena = 0.0, 0.0, [], 0
    kde_skok = None
    snimku = 0
    povely = []
    for i in range(10):
        tx, ty = rng.uniform(60, W_SCR - 60), rng.uniform(60, H_SCR - 60)
        povely.append({"cmd": ("walk", "click", "drag", "type")[i % 4], "id": "a%d" % i, "x": tx, "y": ty,
                       "dx": 120, "dy": 40, "ms": 500, "w": 160, "text": "ahoj"})
    for p in povely:
        sim.handle(p)
    for _ in range(int(25.0 / dt)):
        sim.update(dt)
        geo = sim.geometry()
        snimku += 1
        names = tuple(geo["leg_names"])
        if names0 is None:
            names0 = names
        assert names == names0 and len(geo["legs"]) == 8 and len(sim.legs) == 8
        nan += _cisla(geo)
        tips = [lg[2] for lg in geo["legs"]]
        body = (geo["body"]["x"], geo["body"]["y"])
        # stabilní strany: kyčel L je vlevo od osy těla, R vpravo (lokální v < 0 / > 0)
        for l in sim.legs:
            _, v = sim.to_local(*sim.hip_world(l))
            if (v < 0) != (l.side < 0):
                zamena += 1
        if prev is not None:
            db = math.hypot(body[0] - prev_body[0], body[1] - prev_body[1])
            for k, (a, b) in enumerate(zip(prev, tips)):
                d = math.hypot(a[0] - b[0], a[1] - b[1])
                if d > max_skok:
                    max_skok = d
                    kde_skok = (names[k], round(sim.t, 3), round(db, 1))
                max_skok_nad_telo = max(max_skok_nad_telo, d - db)
        prev, prev_body = tips, body
        if not sim.busy and snimku > 60:
            break
    reach = sim.reach
    # mez skoku: za snímek 60 Hz se špička nepohne o víc než posun těla + 0,6 dosahu (≈ 57 px) – víc už je
    # „teleport“ (při 1/60 s by to byla rychlost nad 3400 px/s navíc k tělu)
    mez = 0.6 * reach
    tabulka("Anatomie", [
        ("končetin", len(names0), names0),
        ("snímků (60 Hz)", snimku),
        ("NaN/inf v geometrii", len(nan), nan[:3]),
        ("záměna stran kyčlí", zamena),
        ("max skok špičky / snímek", "%.1f px (%s)" % (max_skok, kde_skok)),
        ("max skok špičky nad posun těla", "%.1f px (mez %.1f px = 0,6 dosahu)" % (max_skok_nad_telo, mez)),
    ])
    assert not nan
    assert zamena == 0
    assert max_skok_nad_telo <= mez


def test_anatomie_nulovy_krok_nezamrzne():
    sim = nova_sim(SEED, 500, 400)
    z = Zaznam(sim)
    for _ in range(50):
        assert sim.update(0.0) == []
    t0 = sim.t
    sim.handle({"cmd": "walk", "id": "w0", "x": sim.x, "y": sim.y})
    assert z.dokud(lambda: z.done("w0"), max_t=2.0)
    t_walk = sim.t - t0
    t0 = sim.t
    sim.handle({"cmd": "click", "id": "k0", "x": sim.x, "y": sim.y})       # cíl přímo pod tělem
    assert z.dokud(lambda: z.done("k0"), max_t=6.0)
    t_klik = sim.t - t0
    t0 = sim.t
    sim.handle({"cmd": "drag", "id": "d0", "x": sim.x + 60, "y": sim.y, "dx": 0, "dy": 0, "ms": 100})
    assert z.dokud(lambda: z.done("d0"), max_t=6.0)
    t_drag = sim.t - t0
    t0 = sim.t
    sim.handle({"cmd": "scroll", "id": "s0", "dy": 0, "ms": 0})
    assert z.dokud(lambda: z.done("s0"), max_t=6.0)
    t_scroll = sim.t - t0
    sim.update(float("nan"))
    sim.update(-1.0)
    assert all(math.isfinite(v) for v in (sim.x, sim.y, sim.angle))
    tabulka("Anatomie – nulový krok", [
        ("update(0) ×50", "bez acků, čas stojí"),
        ("walk na vlastní místo", "%.3f s" % t_walk),
        ("click přímo pod tělo", "%.3f s" % t_klik),
        ("drag o (0,0)", "%.3f s" % t_drag),
        ("scroll dy=0", "%.3f s" % t_scroll),
        ("update(NaN), update(-1)", "beze změny, konečná čísla"),
    ])


# ------------------------------------------------------------------ 4) 20 běhů s různým rozložením
def _beh(seed):
    rng = random.Random(seed)
    sim = nova_sim(seed, rng.uniform(150, W_SCR - 150), rng.uniform(150, H_SCR - 150))
    n = rng.randint(4, 7)
    prvky = []
    for _ in range(n):
        w, h = rng.choice((8, 14, 24, 40, 90, 160)), rng.choice((8, 14, 22, 32, 60))
        x, y = rng.uniform(20, W_SCR - 20 - w), rng.uniform(20, H_SCR - 20 - h)
        prvky.append((x, y, w, h))
    rng.shuffle(prvky)                    # náhodné pořadí
    z = Zaznam(sim)
    uspech = 0
    for i, (x, y, w, h) in enumerate(prvky):
        cx, cy = x + w / 2, y + h / 2
        aid = "b%d" % i
        sim.handle({"cmd": "click", "id": aid, "x": cx, "y": cy})
        zasah = [None]

        def hook(ev, aid=aid, x=x, y=y, w=w, h=h):
            for a in ev:
                if a.get("ack") == aid and a.get("event") == "tap":
                    ln = pracovni_noha(sim, sim.task)
                    rx, ry = vykresleny_hrot(sim, ln.name)
                    zasah[0] = (x <= rx <= x + w and y <= ry <= y + h and ln.z < 0.5)
        ok = z.dokud(lambda: z.done(aid), max_t=8.0, hook=hook)
        if ok and zasah[0]:
            uspech += 1
    return uspech, n


def test_20_behu_s_ruznym_rozlozenim():
    t0 = time.perf_counter()
    celkem = spravne = 0
    radky = []
    for k in range(20):
        u, n = _beh(SEED * 100 + k)
        celkem += n
        spravne += u
        radky.append("%d/%d" % (u, n))
    pomer = spravne / celkem
    tabulka("20 běhů (náhodná poloha, velikost 8–160 px a pořadí prvků, seed %d..)" % (SEED * 100), [
        ("běhy", " ".join(radky)),
        ("úspěch (tap uvnitř prvku)", "%d/%d = %.1f %% (cíl ≥ 95 %%)" % (spravne, celkem, 100 * pomer)),
        ("čas měření", "%.1f s" % (time.perf_counter() - t0)),
    ])
    assert pomer >= 0.95


# ------------------------------------------------------------------ 5) Stop
def test_stop_brana_okamzite():
    import kontakt as K
    import computer_agent as CA
    K._reset_pro_testy()
    vydano = []
    casy_gen, casy_stop = [], []
    for _ in range(200):
        k = K.Kontakt("click")
        t0 = time.perf_counter()
        K.nova_generace()
        r, _ = K.provest(k, lambda: vydano.append(1))
        casy_gen.append(time.perf_counter() - t0)
        assert r == K.PRERUSENO
    for _ in range(200):
        k = K.Kontakt("click")
        t0 = time.perf_counter()
        CA.request_stop("měření")
        r, _ = K.provest(k, lambda: vydano.append(1), stop=CA.STOP.is_set)
        casy_stop.append(time.perf_counter() - t0)
        CA.clear_stop()
        assert r == K.PRERUSENO
    assert vydano == []
    tabulka("Stop – brána (reálný čas, perf_counter)", [
        ("nova_generace() → odmítnutí", "medián %.1f µs, max %.1f µs"
         % (1e6 * statistics.median(casy_gen), 1e6 * max(casy_gen))),
        ("request_stop() → odmítnutí", "medián %.1f µs, max %.1f µs"
         % (1e6 * statistics.median(casy_stop), 1e6 * max(casy_stop))),
        ("vydaných vstupů staré generace", len(vydano)),
    ])
    K._reset_pro_testy()
    assert max(casy_gen) < 0.1 and max(casy_stop) < 0.1


def _stop_v_fazi(seed, faze, cmd="stop"):
    """Klik daleko; v okamžiku, kdy úkol vstoupí do fáze `faze`, pošle Stop. Vrací měření v simulovaném čase."""
    sim = nova_sim(seed, 300, 450)
    z = Zaznam(sim)
    tx, ty = 1100.0, 300.0
    sim.handle({"cmd": "click", "id": "s", "x": tx, "y": ty})
    assert z.dokud(lambda: sim.task is not None and sim.task.get("ph") == faze, max_t=6.0)
    if faze == "reach":                   # trochu dovnitř úderu, ať je špička v letu
        z.krok(int(0.08 / H))
    t = sim.task
    l = pracovni_noha(sim, t)
    d_prev = math.hypot(l.fx - tx, l.fy - ty)
    b_prev = math.hypot(sim.x - tx, sim.y - ty)
    t_stop = sim.t
    out = sim.handle({"cmd": cmd, "id": "x" if cmd == "stop" else "s"})
    acks = [a.get("event") for a in out]
    reakce_spicka = reakce_telo = None
    tap_po_stopu = False
    for _ in range(int(1.0 / H)):
        z.krok(1)
        if any(a.get("ack") == "s" and a.get("event") == "tap" and tt > t_stop for tt, a in z.acks):
            tap_po_stopu = True
        d = math.hypot(l.fx - tx, l.fy - ty)
        b = math.hypot(sim.x - tx, sim.y - ty)
        if reakce_spicka is None and d >= d_prev - 1e-9:
            reakce_spicka = sim.t - t_stop
        if reakce_telo is None and b >= b_prev - 1e-9:
            reakce_telo = sim.t - t_stop
        d_prev, b_prev = d, b
    for _ in range(int(3.0 / H)):          # dojezd: ani později žádný tap
        z.krok(1)
    tap_po_stopu = tap_po_stopu or any(a.get("ack") == "s" and a.get("event") == "tap" and tt > t_stop
                                       for tt, a in z.acks)
    return {"acks": acks, "spicka": reakce_spicka, "telo": reakce_telo, "tap_po_stopu": tap_po_stopu,
            "task": sim.task, "queue": len(sim.queue)}


def _zna_povel(c):
    out = SC.SpiderSim(W_SCR, H_SCR, seed=SEED).handle({"cmd": c, "id": "q", "x": 1, "y": 1})
    return not any(a.get("event") == "error" and "unknown cmd" in str(a.get("msg")) for a in out)


def test_stop_simulace_reaguje_do_100ms():
    # Protokol: {"cmd":"stop"} (→ 'cancelled' pro úkol i frontu); novější {"cmd":"abort"|"cancel","id":..}
    # zruší jeden úkol.  Když abort/cancel simulace ještě nezná, změří se jen stop.
    zname = {c: _zna_povel(c) for c in ("cancel", "abort")}
    radky = [("povel 'cancel' / 'abort' existuje", "%s / %s" % (zname["cancel"], zname["abort"]))]
    worst = 0.0
    for cmd in ["stop"] + (["abort"] if zname["abort"] else []):
        for faze in ("approach", "aim", "reach"):
            r = _stop_v_fazi(SEED, faze, cmd)
            radky.append(("%s ve fázi %s" % (cmd, faze),
                          "acky %s; špička přestane mířit k cíli za %s ms; tělo za %s ms; tap po stopu: %s"
                          % (r["acks"], None if r["spicka"] is None else round(1000 * r["spicka"], 1),
                             None if r["telo"] is None else round(1000 * r["telo"], 1), r["tap_po_stopu"])))
            assert "cancelled" in r["acks"]
            assert not r["tap_po_stopu"]
            assert r["task"] is None and r["queue"] == 0
            assert r["spicka"] is not None
            worst = max(worst, r["spicka"])
    radky.append(("(reakce = první krok, kdy se vzdálenost špičky/těla od cíle přestane zmenšovat;"
                  " plné zastavení těla brzdí ACCEL a trvá déle)", ""))
    # fronta: stop zneplatní i čekající povely – žádný z nich už tap nevydá
    sim = nova_sim(SEED, 300, 450)
    z = Zaznam(sim)
    for i in range(5):
        sim.handle({"cmd": "click", "id": "f%d" % i, "x": 200 + 150 * i, "y": 300})
    z.krok(int(0.3 / H))
    out = sim.handle({"cmd": "stop"})
    z.krok(int(3.0 / H))
    zrusene = sum(1 for a in out if a.get("event") == "cancelled")
    tapy_po = [a for _, a in z.acks if a.get("event") == "tap"]
    radky.append(("fronta 5 kliků → stop", "cancelled %d, tap po stopu %d" % (zrusene, len(tapy_po))))
    tabulka("Stop – simulace (simulovaný čas)", radky)
    assert zrusene == 5 and tapy_po == []
    assert worst <= 0.100


# ------------------------------------------------------------------ 6) Výchozí hodnoty z oddílu 6
def _kontakt_kliku(sim, tx, ty, aid):
    """Doba, po kterou je pracovní špička po ack 'tap' u cíle (≤ 3 px) a na podkladu (z < 0,5)."""
    z = Zaznam(sim)
    sim.handle({"cmd": "click", "id": aid, "x": tx, "y": ty})
    st = {"leg": None, "t0": None, "t1": None}

    def hook(ev):
        for a in ev:
            if a.get("ack") == aid and a.get("event") == "tap":
                st["leg"] = pracovni_noha(sim, sim.task)
                st["t0"] = sim.t
        l = st["leg"]
        if l is not None and st["t1"] is None and st["t0"] is not None and sim.t > st["t0"]:
            if math.hypot(l.fx - tx, l.fy - ty) > 3.0 or l.z >= 0.5:
                st["t1"] = sim.t
    z.dokud(lambda: z.done(aid), max_t=8.0, hook=hook)
    return st["t1"] - st["t0"]


def test_vychozi_kontakt_kliku_60_110ms():
    rng = random.Random(SEED + 6)
    sim = nova_sim(SEED, 700, 450)
    ms = [1000 * _kontakt_kliku(sim, *c, "k%d" % i) for i, c in enumerate(_nahodne_cile(rng, 8))]
    lo, hi = min(ms), max(ms)
    print("\n=== Oddíl 6 – kliknutí: kontakt %.1f–%.1f ms (medián %.1f), první nastavení 60–110 ms;"
          " fáze 'hold' v kódu = %.0f ms ===" % (lo, hi, statistics.median(ms), 1000 * SC.CLICK_HOLD))
    assert 60.0 <= lo and hi <= 110.0, "kontakt kliku %.0f–%.0f ms je mimo 60–110 ms" % (lo, hi)


def test_vychozi_delka_kroku_04_08_prumeru():
    """Krok 0,4–0,8 průměru těla i přes celé okno (žádný skok); vždy aspoň dvě zatížené špičky."""
    rng = random.Random(SEED + 7)
    sim = nova_sim(SEED, 700, 450)
    z = Zaznam(sim)
    kroky = {"chuze": [], "daleko": [], "klik": []}
    start = {}
    druh = ["chuze"]
    st = {"min_opor": 8, "kde": None, "v_max": 0.0, "kroku_daleko": []}

    def hook(_ev):
        for l in sim.legs:
            if l.swing and not l.locked and l.name not in start and l.sw_t >= 0.0:
                start[l.name] = (l.sx, l.sy, l.emerg)
            elif not l.swing and l.name in start:
                sx, sy, em = start.pop(l.name)
                if not em:
                    kroky[druh[0]].append(math.hypot(l.fx - sx, l.fy - sy))
        n = sum(1 for l in sim.legs if zatizena(l))
        if n < st["min_opor"]:
            st["min_opor"], st["kde"] = n, (druh[0], round(sim.t, 3))
        st["v_max"] = max(st["v_max"], math.hypot(sim.vx, sim.vy))
    for i in range(12):
        if i % 2 == 0:            # krátká/střední chůze (pod HOP_DIST)
            ang = rng.uniform(0, math.tau)
            d = rng.uniform(150, 360)
            tx = clamp(sim.x + d * math.cos(ang), 80, W_SCR - 80)
            ty = clamp(sim.y + d * math.sin(ang), 80, H_SCR - 80)
            druh[0] = "chuze"
        else:                     # přes celé okno (dřív skok, teď víc krůčků)
            tx, ty = rng.uniform(80, W_SCR - 80), rng.uniform(80, H_SCR - 80)
            druh[0] = "daleko" if math.hypot(tx - sim.x, ty - sim.y) > SC.HOP_DIST else "chuze"
        n0 = len(kroky["daleko"])
        sim.handle({"cmd": "walk", "id": "w%d" % i, "x": tx, "y": ty})
        assert z.dokud(lambda: z.done("w%d" % i), max_t=8.0, hook=hook)
        if druh[0] == "daleko":
            st["kroku_daleko"].append(len(kroky["daleko"]) - n0)
    # kliky: pracovní noha je „locked“, opory počítá zbytek
    for i, (tx, ty) in enumerate(_nahodne_cile(rng, 6)):
        sim.handle({"cmd": "click", "id": "k%d" % i, "x": tx, "y": ty})
        druh[0] = "klik"
        assert z.dokud(lambda: z.done("k%d" % i), max_t=8.0, hook=hook)
    prumer = 2 * SC.CORE_RX * sim.s        # průměr jádra podél hlavy (58 px); napříč 2*CORE_RY = 48 px
    radky = []
    mimo = []
    for k, v in kroky.items():
        if not v:
            radky.append((k, "žádné kroky"))
            continue
        med = statistics.median(v) / prumer
        radky.append((k, "%d kroků, medián %.2f, 10.–90. pct %.2f–%.2f průměru těla"
                      % (len(v), med, sorted(v)[len(v) // 10] / prumer, sorted(v)[(9 * len(v)) // 10] / prumer)))
        if k != "klik" and not (0.4 <= med <= 0.8):      # (klik: jen přísun k cíli, často pár krůčků)
            mimo.append("%s %.2f" % (k, med))
    radky.append(("nejméně zatížených špiček", "%d (%s)" % (st["min_opor"], st["kde"])))
    radky.append(("max rychlost těla", "%.0f px/s (STEP_SPEED %.0f)" % (st["v_max"], SC.STEP_SPEED)))
    radky.append(("kroků na jeden daleký přesun", st["kroku_daleko"]))
    tabulka("Oddíl 6 – délka kroku (průměr těla = %.0f px), první nastavení 0,4–0,8" % prumer, radky)
    assert kroky["chuze"] and kroky["daleko"]
    assert not mimo, "medián délky kroku mimo 0,4–0,8 průměru těla: %s" % ", ".join(mimo)
    assert st["min_opor"] >= 2, "méně než dvě zatížené špičky: %s" % (st,)
    # nepřeskakuje: tělo nejede rychleji než chůze po nožičkách a daleký přesun má řadu krůčků
    assert st["v_max"] <= SC.STEP_SPEED * sim.s * 1.01
    assert min(st["kroku_daleko"]) >= 8


def test_vychozi_hodnoty_ktere_simulace_nevystavuje():
    """Hodnoty z oddílu 6, které simulace jako měřitelnou veličinu nevystavuje (jen se vypíšou)."""
    tabulka("Oddíl 6 – ostatní", [
        ("oči vedou tělo o 90–180 ms", "nevystaveno – pohled (look_u/v) a natočení těla nemají časovou značku"),
        ("dosednutí 80–150 ms", "nevystaveno – žádná fáze/událost 'dosednutí'"),
        ("dech 3–5 s", "breath_ph bez periody v API (jen interní fáze)"),
        ("dosah > 1,4 průměru → popolez", "klik: cíl ~0,72 dosahu před kyčlemi (D), ne v průměrech těla"),
    ])


def test_vychozi_psani_4_7_dotyku_za_s():
    sim = nova_sim(SEED, 700, 450)
    z = Zaznam(sim)
    radky, mimo = [], []
    dlouhy = "Dobrý den, posílám slíbený přehled za listopad. Čísla jsou v tabulce, komentář níže. " * 2
    for i, (text, cps) in enumerate((("ahoj svete", None), ("Dobrý den, posílám slíbený přehled.", None),
                                     (dlouhy, None), ("Dobrý den, posílám slíbený přehled.", 14))):
        aid = "t%d" % i
        sim.handle({"cmd": "type", "id": aid, "x": 900, "y": 400, "w": 300, "text": text, "cps": cps})
        z.acks.clear()
        z.dokud(lambda: z.done(aid), max_t=12.0)
        keys = [(tt, a) for tt, a in z.acks if a.get("ack") == aid and a.get("event") == "keys"]
        doteku = len(keys)
        rate = (doteku - 1) / (keys[-1][0] - keys[0][0]) if doteku >= 2 else None
        radky.append(("%d znaků%s" % (len(text), "" if cps is None else ", cps %s" % cps),
                      "%d dotyků, %s dotyků/s" % (doteku, None if rate is None else round(rate, 1))))
        if rate is None or not (4.0 <= rate <= 7.0):
            mimo.append("%d znaků: %s/s" % (len(text), None if rate is None else round(rate, 1)))
    tabulka("Oddíl 6 – psaní, první nastavení 4–7 dotyků/s (TYPE_RATE=%s, TYPE_RATE_LONG=%s, TYPE_MAX_DUR=%s s)"
            % (SC.TYPE_RATE, SC.TYPE_RATE_LONG, SC.TYPE_MAX_DUR), radky)
    assert not mimo, "tempo psaní mimo 4–7 dotyků/s: %s" % "; ".join(mimo)


def test_presnost_premisteny_prvek_bez_vstupu_na_puvodni_misto():
    if not _zna_povel("retarget"):
        pytest.skip("simulace zatím nezná povel retarget – přemístění prvku nelze změřit")
    radky, spatne = [], 0
    for faze in ("approach", "aim", "reach"):
        sim = nova_sim(SEED, 300, 450)
        z = Zaznam(sim)
        ax, ay, bx, by = 1000.0, 300.0, 900.0, 520.0
        sim.handle({"cmd": "click", "id": "r", "x": ax, "y": ay})
        assert z.dokud(lambda: sim.task is not None and sim.task.get("ph") == faze, max_t=6.0)
        if faze == "reach":
            z.krok(int(0.08 / H))
        tap = [None]

        def hook(ev):
            for a in ev:
                if a.get("ack") == "r" and a.get("event") == "tap":
                    l = pracovni_noha(sim, sim.task)
                    tap[0] = (l.fx, l.fy, a.get("x"), a.get("y"))
        out = sim.handle({"cmd": "retarget", "id": "r", "x": bx, "y": by})
        z.dokud(lambda: z.done("r"), max_t=8.0, hook=hook)
        ev = [a.get("event") for a in out]
        if tap[0] is None:
            radky.append((faze, "acky %s, tap nepřišel" % ev))
            spatne += 1
            continue
        d_a = math.hypot(tap[0][0] - ax, tap[0][1] - ay)
        d_b = math.hypot(tap[0][0] - bx, tap[0][1] - by)
        radky.append((faze, "acky %s; tap %.1f px od nového místa, %.1f px od původního" % (ev, d_b, d_a)))
        if d_b > 3.0:
            spatne += 1
    tabulka("Přesnost – prvek se přesune před dotykem (retarget)", radky)
    assert spatne == 0
