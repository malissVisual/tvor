"""
skins.py - looks for the creature.  The simulation (spider_core.SpiderSim) stays the same for every
skin: walking, clicks, typing, scrolls, moods and sleep come from it.  A skin only turns the same
geometry into a different draw list (the ops format of spider_core.paint_ops).

  "pavouk" / "liquid"  the base ink spider (spider_core.paint_ops)
  "trigon"             a glass tetrahedron with an eye inside and three floating shards for hands
  "trigon-zlato", "trigon-obsidian", "trigon-plazma"   the same in other colours
  "widow", "jumper", "tarantula", "crystal"            spider species with jointed legs (class Spider),
                       colours: widow-bone, widow-gold, jumper-jewel, jumper-gold, tarantula-cobalt,
                       tarantula-pink, crystal-amethyst, crystal-ruby
  "mask"               the ink spider wearing a porcelain mask (class Mask),
                       mask-kintsugi, mask-blood, mask-night

Pick one with SPIDER_SKIN (default "pavouk").  Unknown names fall back to the spider.
"""
import math
import random

import spider_core as sc

TAU = math.tau

TRIGON_PALETTES = {
    "aura":     {"dark": (0.04, 0.06, 0.18), "light": (0.29, 0.24, 0.94), "glow": (0.49, 0.97, 1.0), "core": (0.91, 0.98, 1.0)},
    "zlato":    {"dark": (0.11, 0.075, 0.02), "light": (0.75, 0.54, 0.17), "glow": (1.0, 0.85, 0.54), "core": (1.0, 0.96, 0.86)},
    "obsidian": {"dark": (0.016, 0.016, 0.02), "light": (0.29, 0.29, 0.32), "glow": (0.85, 0.86, 0.90), "core": (1.0, 1.0, 1.0)},
    "plazma":   {"dark": (0.11, 0.024, 0.10), "light": (0.76, 0.10, 0.50), "glow": (1.0, 0.53, 0.87), "core": (1.0, 0.91, 0.97)},
}

R_BODY = 34.0          # px at size 1: tetrahedron "radius" (centre -> apex)
TILT = 0.32            # rad - we look at it slightly from above
PERSP = 520.0          # px - perspective distance
LIGHT3 = (-0.45, 0.65, -0.6)
FACES = ((0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2))
STEP = TAU / 3.0       # one roll over an edge


def _mix(a, b, k):
    return tuple(a[i] + (b[i] - a[i]) * k for i in range(3))


def _q(a):             # gradients are cached by their stops: keep alphas on a coarse grid
    return round(max(0.0, min(1.0, a)), 2)


def _tri(x, y, r, rot):
    return [(x + r * math.cos(rot + k * STEP - math.pi / 2), y + r * math.sin(rot + k * STEP - math.pi / 2))
            for k in range(3)]


class Trigon:
    """Stateful painter (keeps roll, spin and the shards' free positions between frames)."""

    def __init__(self, palette="aura"):
        self.pal = TRIGON_PALETTES.get(palette, TRIGON_PALETTES["aura"])
        self.t = None
        self.px = self.py = None
        self.dir = 1.0
        self.dir_s = 1.0           # the same, eased (the trail swings round instead of jumping)
        self.roll = 0.0
        self.yaw = 0.0
        self.orb = 0.0
        self.move_k = 0.0
        self.free = None           # smoothed free positions of the 3 shards

    # ------------------------------------------------------------------ state
    def _advance(self, geo):
        s, t = geo["size"], geo["t"]
        b = geo["body"]
        x, y = b["x"], b["y"]
        dt = 0.0 if self.t is None else max(0.0, min(0.1, t - self.t))
        if self.t is not None and t < self.t:        # a new sim (clock restarted)
            self.px = None
        self.t = t
        if self.px is None:
            self.px, self.py = x, y
        dx, dy = x - self.px, y - self.py
        self.px, self.py = x, y
        dist = math.hypot(dx, dy)
        if dist > 400 * s:                           # teleport (new perch, screen change): no spin
            dist = 0.0
        if abs(dx) > 1e-3:
            self.dir = 1.0 if dx > 0 else -1.0
        self.dir_s += (self.dir - self.dir_s) * min(1.0, dt * 4.0)
        speed = dist / dt if dt > 0 else 0.0
        target = min(1.0, speed / (120.0 * s))
        self.move_k += (target - self.move_k) * min(1.0, dt * 8.0)
        R = R_BODY * s
        self.roll -= self.dir * dist / (R * 1.15)    # rolls over its edges like a die
        if self.move_k < 0.25:                       # standing: settle flat on an edge
            snap = round(self.roll / STEP) * STEP
            self.roll += (snap - self.roll) * min(1.0, dt * 6.0)
        if abs(self.roll) > 1e4:
            self.roll = math.fmod(self.roll, STEP)
        thinking = 1.0 if geo.get("dots") else 0.0
        face = geo.get("face") or {}
        self.yaw = (self.yaw + dt * (0.45 + 2.2 * thinking + 1.2 * face.get("happy", 0.0))
                    * (1.0 - 0.85 * face.get("sleep", 0.0))) % TAU
        self.orb = (self.orb + dt * (0.9 + 2.4 * thinking) * (1.0 - 0.9 * face.get("sleep", 0.0))) % TAU
        return dt

    # ------------------------------------------------------------------ paint
    def __call__(self, geo):
        dt = self._advance(geo)
        s, t = geo["size"], geo["t"]
        P = self.pal
        glow, core_c = P["glow"], P["core"]
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        if hap > 0.02:
            glow = _mix(glow, (0.36, 1.0, 0.66), 0.55 * hap)
        b = geo["body"]
        R = R_BODY * s * (1.0 + 0.025 * math.sin(t * 1.8)) * (1.0 - 0.04 * sleep)
        hop = abs(math.sin(1.5 * self.roll)) * 9.0 * s * self.move_k
        float_y = (6.0 * s + 3.0 * s * math.sin(t * 1.6)) * (1.0 - sleep)
        cx, cy = b["cx"], b["cy"] - 12.0 * s - hop - float_y
        dim = 1.0 - 0.45 * sleep
        ops, xs, ys = [], [], []

        def keep(px, py, r=0.0):
            xs.extend((px - r, px + r))
            ys.extend((py - r, py + r))

        # ---- ground: soft shadow, ripples, grip
        gy = b["y"] + 14.0 * s
        sh = 1.0 / (1.0 + (hop + float_y) / (40.0 * s))
        ops.append(("radial_ellipse", b["x"], gy, 30 * s * sh, 7 * s * sh, 0.0,
                    ((0.0, (0.0, 0.0, 0.0, 0.30)), (1.0, (0.0, 0.0, 0.0, 0.0)))))
        keep(b["x"], gy, 31 * s)
        for rp in geo.get("ripples", ()):
            x, y, age = rp[0], rp[1], rp[2]
            sc_ = rp[3] if len(rp) > 3 else 1.0
            p = age / sc.RIPPLE_LIFE
            if 0 <= p <= 1:
                r = (6 + 28 * (1 - (1 - p) ** 2)) * s * sc_
                ops.append(("ring", x, y, r, (2.2 - 1.2 * p) * s, glow + ((1 - p) ** 1.5 * 0.85,)))
                keep(x, y, r + 3 * s)
        gr = geo.get("grip")
        if gr:
            x, y, a = gr[0], gr[1], max(0.0, min(1.0, gr[2]))
            ops.append(("ring", x, y, 12 * s, 2.0 * s, glow + (0.9 * a,)))
            ops.append(("ring", x, y, 18 * s, 1.0 * s, glow + (0.4 * a,)))
            keep(x, y, 20 * s)
        ops.extend(sc.highlight_ops(geo, glow))     # frames around highlighted areas (bbox: geometry())

        # ---- shards: front task tendrils -> shards L and R, the third always floats
        tds = geo.get("tendrils") or []
        names = geo.get("leg_names") or []
        work = []
        for side in ("L", "R"):
            best, bw = None, 0.0
            for i, n in enumerate(names):
                if n.startswith(side) and i < len(tds) and tds[i].get("work", 0.0) > bw:
                    best, bw = tds[i]["tip"], tds[i]["work"]
            work.append((best, min(1.0, bw)))
        work.append((None, 0.0))
        free = []
        for i in range(3):
            a = self.orb + i * STEP
            ox = cx + math.cos(a) * 56 * s
            oy = cy + math.sin(a) * 15 * s + 4 * s * math.sin(t * 2.0 + i)
            tx = cx - self.dir_s * (42 + 22 * i) * s                    # trailing behind while it moves
            ty = cy - 10 * s + 6 * s * math.sin(t * 7.0 + i)
            fx = ox + (tx - ox) * self.move_k
            fy = oy + (ty - oy) * self.move_k
            rx, ry = b["x"] + (i - 1) * 44 * s, b["y"] + 10 * s       # asleep: resting on the ground
            free.append((fx + (rx - fx) * sleep, fy + (ry - fy) * sleep, math.sin(a) > 0 or self.move_k > 0.5 or sleep > 0.5))
        if self.free is None or dt <= 0.0:
            self.free = [(f[0], f[1]) for f in free]
        else:
            k = min(1.0, dt * 10.0)
            self.free = [(p[0] + (f[0] - p[0]) * k, p[1] + (f[1] - p[1]) * k) for p, f in zip(self.free, free)]
        shards = []
        for i in range(3):
            fx, fy = self.free[i]
            tip, w = work[i]
            if tip is not None and w > 0.0:
                x, y = fx + (tip[0] - fx) * w, fy + (tip[1] - fy) * w
            else:
                x, y = fx, fy
            spin = t * 1.6 + i * 2.1
            if w > 0.0:
                aim = math.atan2(y - cy, x - cx) + math.pi / 2     # a working shard points at its target
                spin += (((aim - spin + math.pi) % TAU) - math.pi) * w
            shards.append({"x": x, "y": y, "rot": spin, "w": w, "front": free[i][2] or w > 0.3})

        for sd in shards:
            if not sd["front"]:
                self._shard(ops, sd, s, glow, 0.55 * dim, keep)
        for sd in shards:                           # light beams to working shards
            if sd["w"] > 0.04:
                pts = [(cx, cy), (sd["x"], sd["y"])]
                ops.append(("line", pts, 4.0 * s, glow + (_q(0.14 * sd["w"]),)))
                ops.append(("line", pts, 1.2 * s, glow + (_q(0.6 * sd["w"]),)))

        # ---- thinking halo: a thin ring with a slowly turning triangle
        if geo.get("dots"):
            hr = 54 * s
            ops.append(("ring", cx, cy, hr, 1.0 * s, glow + (0.30,)))
            ops.append(("line", _tri(cx, cy, hr, -t * 0.9) + [_tri(cx, cy, hr, -t * 0.9)[0]], 1.0 * s, glow + (0.30,)))
            keep(cx, cy, hr + 2 * s)

        # ---- body: back faces, glowing core with the eye, glass front faces
        self._body(ops, geo, cx, cy, R, glow, core_c, dim, hap, conf, sleep, keep)

        for sd in shards:
            if sd["front"]:
                self._shard(ops, sd, s, glow, dim, keep)

        # ---- floating glyphs (sleep z, confused ?, findings flying home)
        g4 = glow + (1.0,)
        for (x, y, z, a) in geo.get("zs", ()):
            w2, h2 = z * 0.5, z * 0.55
            sc._glyph(ops, [[(x - w2, y - h2), (x + w2, y - h2), (x - w2, y + h2), (x + w2, y + h2)]], s, g4, a * 0.85)
            keep(x, y, z + 3)
        qm = geo.get("qmark")
        if qm:
            x, y, z, a = qm
            y -= 14 * s
            r = z * 0.28
            hook = [(x + r * math.cos(math.pi + 0.35 + (math.pi + 0.55) * q / 10),
                     y - z * 0.22 + r * math.sin(math.pi + 0.35 + (math.pi + 0.55) * q / 10)) for q in range(11)]
            hook.append((x, y + z * 0.16))
            sc._glyph(ops, [hook], s, g4, a)
            ops.append(("circle", x, y + z * 0.40, 1.3 * s, glow + (a,)))
            keep(x, y, z + 3)
        for (x, y, r, a, trail) in geo.get("tosses", ()):
            if a <= 0.01:
                continue
            px, py = x, y
            for (qx, qy, qr, qa) in trail:
                ops.append(("line", [(px, py), (qx, qy)], 2.0 * qr, glow + (_q(qa),)))
                keep(qx, qy, qr + s)
                px, py = qx, qy
            ops.append(("radial_ellipse", x, y, r * 3.2, r * 3.2, 0.0,
                        ((0.0, glow + (_q(0.5 * a),)), (1.0, glow + (0.0,)))))
            ops.append(("circle", x, y, r, core_c + (_q(a),)))
            keep(x, y, r * 3.4 + 2 * s)

        ops.extend(sc.soul_ops(geo))                # work sucked into the creature + its stack (bbox: geometry())

        # everything drawn must be inside the bbox: the overlay repaints only the dirty rect
        bb = geo.get("bbox")
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))
        geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return ops

    def _shard(self, ops, sd, s, glow, dim, keep):
        x, y, rot, w = sd["x"], sd["y"], sd["rot"], sd["w"]
        r = (7.0 + 1.5 * w) * s
        ops.append(("radial_ellipse", x, y, r * 2.6, r * 2.6, 0.0,
                    ((0.0, glow + (_q((0.30 + 0.25 * w) * dim),)), (1.0, glow + (0.0,)))))
        pts = _tri(x, y, r, rot)
        ops.append(("poly", pts, glow + (0.28 * dim,)))
        ops.append(("line", pts + [pts[0]], 1.3 * s, glow + (0.95 * dim,)))
        ops.append(("poly", _tri(x, y, r * 0.34, rot), (1.0, 1.0, 1.0, 0.85 * dim)))
        keep(x, y, r * 2.7)

    def _body(self, ops, geo, cx, cy, R, glow, core_c, dim, hap, conf, sleep, keep):
        P = self.pal
        rr = R * math.sqrt(8.0) / 3.0
        base = [(0.0, R, 0.0)] + [(math.cos(k * STEP + math.pi / 2) * rr, -R / 3.0, math.sin(k * STEP + math.pi / 2) * rr)
                                  for k in range(3)]
        yaw = self.yaw
        roll = self.roll + 0.22 * conf * math.sin(geo["t"] * 2.4)
        cyw, syw, ct, st, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(TILT), math.sin(TILT), math.cos(roll), math.sin(roll)
        V = []
        for (px, py, pz) in base:
            X, Z, Y = px * cyw + pz * syw, -px * syw + pz * cyw, py
            Y2, Z2 = Y * ct - Z * st, Y * st + Z * ct
            V.append((X * cr - Y2 * sr, X * sr + Y2 * cr, Z2))
        S = [(cx + v[0] * PERSP / (PERSP + v[2]), cy - v[1] * PERSP / (PERSP + v[2])) for v in V]
        ln = math.sqrt(sum(c * c for c in LIGHT3))
        L = tuple(c / ln for c in LIGHT3)
        faces = []
        for f in FACES:
            a, b_, c = V[f[0]], V[f[1]], V[f[2]]
            u = (b_[0] - a[0], b_[1] - a[1], b_[2] - a[2])
            v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            cen = ((a[0] + b_[0] + c[0]) / 3, (a[1] + b_[1] + c[1]) / 3, (a[2] + b_[2] + c[2]) / 3)
            if n[0] * cen[0] + n[1] * cen[1] + n[2] * cen[2] < 0:
                n = (-n[0], -n[1], -n[2])
            nl = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
            n = (n[0] / nl, n[1] / nl, n[2] / nl)
            shade = max(0.0, n[0] * L[0] + n[1] * L[1] + n[2] * L[2])
            faces.append((cen[2], n[2] < 0, shade, [S[i] for i in f]))
        faces.sort(key=lambda q: -q[0])
        for _z, front, _sh, pts in faces:
            if not front:
                ops.append(("poly", pts, _mix(P["dark"], P["light"], 0.25) + (0.62 * dim,)))
                ops.append(("line", pts + [pts[0]], 1.0 * s_(geo), glow + (0.25 * dim,)))
        cr_ = R * 0.72
        ops.append(("radial_ellipse", cx, cy, cr_, cr_, 0.0,
                    ((0.0, core_c + (_q(0.95 * dim),)), (0.35, glow + (_q(0.55 * dim),)), (1.0, glow + (0.0,)))))
        self._eye(ops, geo, cx, cy, hap, conf, sleep)
        for _z, front, shade, pts in faces:
            if front:
                ops.append(("poly", pts, _mix(P["dark"], P["light"], 0.12 + 0.75 * shade) + (0.26 * dim + 0.06,)))
                ops.append(("line", pts + [pts[0]], 4.5 * s_(geo), glow + (0.16 * dim,)))
                ops.append(("line", pts + [pts[0]], 1.6 * s_(geo), glow + (0.9 * dim,)))
                if shade > 0.55:
                    ops.append(("line", [pts[0], pts[1]], 1.0 * s_(geo), (1.0, 1.0, 1.0, (shade - 0.55) * 0.9 * dim)))
        for p in S:
            keep(p[0], p[1], 4 * s_(geo))

    def _eye(self, ops, geo, cx, cy, hap, conf, sleep):
        s = geo["size"]
        ink = (0.02, 0.024, 0.04)
        lu, lv = geo.get("look", (0.0, 0.0))
        ang = geo["body"].get("angle", 0.0)
        ex = cx + (lu * math.cos(ang) - lv * math.sin(ang)) * 5.0 * s
        ey = cy + (lu * math.sin(ang) + lv * math.cos(ang)) * 5.0 * s
        eyes = geo.get("eyes") or []
        open_k = min(1.2, eyes[0][3]) if eyes else 1.0
        if sleep > 0.5:
            arc = [(cx + 5 * s * math.cos(a), cy - 2 * s + 5 * s * math.sin(a))
                   for a in [math.pi * (0.2 + 0.6 * q / 8) for q in range(9)]]
            ops.append(("line", arc, 1.8 * s, ink + (0.95,)))
        elif hap > 0.5:
            arc = [(cx + 5 * s * math.cos(a), cy + 3 * s + 5 * s * math.sin(a))
                   for a in [math.pi * (1.15 + 0.7 * q / 8) for q in range(9)]]
            ops.append(("line", arc, 1.9 * s, ink + (0.95,)))
        else:
            ry = 6.2 * s * max(0.08, open_k)
            ops.append(("ellipse", ex, ey, 3.0 * s, ry, 0.35 * conf, ink + (0.95,)))
            if open_k > 0.4:
                ops.append(("circle", ex - 1.0 * s, ey - 0.35 * ry, 0.9 * s, (1.0, 1.0, 1.0, 0.85)))


# =================================================================== spiders ==
# Four more spider species over the same simulation as the ink spider: the sim's IK legs
# (hip -> knee -> foot) become jointed legs, the core becomes a cephalothorax with an abdomen
# behind it.  Seen from above like the ink spider, lit from the top-left, shadows by height.

SPIDER_KINDS = ("widow", "jumper", "tarantula", "crystal")
SPIDER_PALETTES = {
    "widow":              {"a": (0.035, 0.035, 0.04), "b": (0.86, 0.06, 0.10), "eye": (0.95, 0.12, 0.14), "glow": (1.0, 0.30, 0.30), "gloss": 0.55},
    "widow-bone":         {"a": (0.84, 0.81, 0.74), "b": (0.06, 0.06, 0.07), "eye": (0.10, 0.10, 0.12), "glow": (0.85, 0.88, 0.95), "gloss": 0.35},
    "widow-gold":         {"a": (0.80, 0.58, 0.20), "b": (0.07, 0.05, 0.03), "eye": (0.10, 0.07, 0.03), "glow": (1.0, 0.82, 0.45), "gloss": 0.75},
    "jumper":             {"a": (0.06, 0.06, 0.065), "b": (0.93, 0.93, 0.92), "eye": (0.02, 0.02, 0.025), "glow": (0.80, 0.88, 1.0), "gloss": 0.25},
    "jumper-jewel":       {"a": (0.03, 0.13, 0.11), "b": (0.37, 0.95, 0.84), "eye": (0.02, 0.03, 0.03), "glow": (0.37, 0.95, 0.84), "gloss": 0.3},
    "jumper-gold":        {"a": (0.15, 0.10, 0.045), "b": (1.0, 0.78, 0.34), "eye": (0.03, 0.02, 0.01), "glow": (1.0, 0.75, 0.35), "gloss": 0.3},
    "tarantula":          {"a": (0.085, 0.07, 0.062), "b": (1.0, 0.48, 0.10), "eye": (0.02, 0.02, 0.02), "glow": (1.0, 0.55, 0.22), "gloss": 0.12},
    "tarantula-cobalt":   {"a": (0.035, 0.06, 0.17), "b": (0.32, 0.56, 1.0), "eye": (0.02, 0.02, 0.03), "glow": (0.35, 0.60, 1.0), "gloss": 0.18},
    "tarantula-pink":     {"a": (0.08, 0.06, 0.09), "b": (1.0, 0.45, 0.70), "eye": (0.02, 0.02, 0.02), "glow": (1.0, 0.45, 0.70), "gloss": 0.12},
    "crystal":            {"a": (0.88, 0.98, 1.0), "b": (0.37, 0.95, 0.84), "eye": (0.80, 1.0, 0.95), "glow": (0.37, 0.95, 0.84), "gloss": 0.9},
    "crystal-amethyst":   {"a": (0.86, 0.76, 1.0), "b": (0.70, 0.42, 1.0), "eye": (0.95, 0.88, 1.0), "glow": (0.70, 0.42, 1.0), "gloss": 0.9},
    "crystal-ruby":       {"a": (1.0, 0.78, 0.78), "b": (1.0, 0.18, 0.24), "eye": (1.0, 0.85, 0.85), "glow": (1.0, 0.25, 0.30), "gloss": 0.9},
}
#            leg widths at size 1 (hip, knee, tarsus, tip)   abdomen (offset back, rx, ry) as a fraction of the core
SPIDER_BODY = {
    "widow":     {"legw": (5.0, 3.6, 2.4, 1.4), "abd": (1.42, 1.08, 1.00), "ceph": (0.78, 0.72), "hair": 0.0},
    "jumper":    {"legw": (8.5, 7.0, 5.2, 3.6), "abd": (1.30, 0.92, 0.80), "ceph": (1.00, 0.92), "hair": 0.8},
    "tarantula": {"legw": (13.0, 11.0, 8.5, 6.0), "abd": (1.52, 1.12, 0.98), "ceph": (0.95, 0.86), "hair": 1.0},
    "crystal":   {"legw": (5.5, 4.2, 3.0, 1.8), "abd": (1.38, 1.02, 0.90), "ceph": (0.80, 0.72), "hair": 0.0},
}
SV = sc.SHADOW_VEC
BOW = {"1": 1.0, "2": 0.5, "3": -0.5, "4": -1.0}    # sideways bow of the legs by pair (front -> back)


def _rng(seed):
    return random.Random(seed).random


def _norm_light():
    lx, ly = sc.LIGHT
    ll = math.hypot(lx, ly)
    return lx / ll, ly / ll


def _a(c, a):
    return (c[0], c[1], c[2], _q(a))


def _quad(A, B, wa, wb, shift=0.0):
    dx, dy = B[0] - A[0], B[1] - A[1]
    L = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / L, dx / L
    ax, ay, bx, by = A[0] + nx * shift, A[1] + ny * shift, B[0] + nx * shift, B[1] + ny * shift
    return [(ax + nx * wa / 2, ay + ny * wa / 2), (bx + nx * wb / 2, by + ny * wb / 2),
            (bx - nx * wb / 2, by - ny * wb / 2), (ax - nx * wa / 2, ay - ny * wa / 2)]


def _ell_pts(x, y, rx, ry, ang, n=28, wob=None):
    ca, sa = math.cos(ang), math.sin(ang)
    out = []
    for k in range(n):
        th = TAU * k / n
        r = 1.0 + (wob(th) if wob else 0.0)
        u, v = math.cos(th) * rx * r, math.sin(th) * ry * r
        out.append((x + u * ca - v * sa, y + u * sa + v * ca))
    return out


def ground_ops(ops, geo, glow, keep):
    """Ripples, grip rings and highlighted areas in the skin's colour (shared by the spider species)."""
    s = geo["size"]
    for rp in geo.get("ripples", ()):
        x, y, age = rp[0], rp[1], rp[2]
        sc_ = rp[3] if len(rp) > 3 else 1.0
        p = age / sc.RIPPLE_LIFE
        if 0 <= p <= 1:
            r = (6 + 28 * (1 - (1 - p) ** 2)) * s * sc_
            ops.append(("ring", x, y, r, (2.2 - 1.2 * p) * s, glow + (_q((1 - p) ** 1.5 * 0.85),)))
            keep(x, y, r + 3 * s)
    gr = geo.get("grip")
    if gr:
        x, y, a = gr[0], gr[1], max(0.0, min(1.0, gr[2]))
        ops.append(("ring", x, y, 12 * s, 2.0 * s, glow + (_q(0.9 * a),)))
        ops.append(("ring", x, y, 18 * s, 1.0 * s, glow + (_q(0.4 * a),)))
        keep(x, y, 20 * s)
    ops.extend(sc.highlight_ops(geo, glow))


def glyph_ops(ops, geo, col, keep):
    """Sleep z, confused ?, thinking dots and findings flying home, in the skin's colour."""
    s = geo["size"]
    g4 = col + (1.0,)
    for (x, y, z, a) in geo.get("zs", ()):
        w2, h2 = z * 0.5, z * 0.55
        sc._glyph(ops, [[(x - w2, y - h2), (x + w2, y - h2), (x - w2, y + h2), (x + w2, y + h2)]], s, g4, a * 0.85)
        keep(x, y, z + 3)
    qm = geo.get("qmark")
    if qm:
        x, y, z, a = qm
        r = z * 0.28
        hook = [(x + r * math.cos(math.pi + 0.35 + (math.pi + 0.55) * q / 10),
                 y - z * 0.22 + r * math.sin(math.pi + 0.35 + (math.pi + 0.55) * q / 10)) for q in range(11)]
        hook.append((x, y + z * 0.16))
        sc._glyph(ops, [hook], s, g4, a)
        ops.append(("circle", x, y + z * 0.40, 1.2 * s, col + (_q(a),)))
        keep(x, y, z + 3)
    dots = geo.get("dots")
    if dots:
        x, y, tt = dots
        for k in (-1, 0, 1):
            ph = (tt * 2.6 - (k + 1) * 0.55) % 3.0
            up = max(0.0, 1.0 - abs(ph - 0.5) * 2.0) if ph < 1.0 else 0.0
            r = (2.6 + 1.5 * up) * s
            px, py = x + k * 11 * s, y - 5 * s * up
            ops.append(("circle", px, py, r + 1.3 * s, (0.0, 0.0, 0.0, 0.5)))
            ops.append(("circle", px, py, r, col + (_q(0.55 + 0.45 * up),)))
            keep(px, py, r + 2 * s)
    for (x, y, r, a, trail) in geo.get("tosses", ()):
        if a <= 0.01:
            continue
        px, py = x, y
        for (qx, qy, qr, qa) in trail:
            ops.append(("line", [(px, py), (qx, qy)], 2.0 * qr, col + (_q(qa),)))
            keep(qx, qy, qr + s)
            px, py = qx, qy
        ops.append(("radial_ellipse", x, y, r * 3.2, r * 3.2, 0.0, ((0.0, col + (_q(0.5 * a),)), (1.0, col + (0.0,)))))
        ops.append(("circle", x, y, r, (1.0, 1.0, 1.0, _q(a))))
        keep(x, y, r * 3.4 + 2 * s)


class Spider:
    """A jointed-leg spider species drawn over the ink spider's simulation (see SPIDER_KINDS)."""

    def __init__(self, name="widow"):
        self.name = name if name in SPIDER_PALETTES else "widow"
        self.kind = self.name.split("-", 1)[0]
        self.P = SPIDER_PALETTES[self.name]
        self.B = SPIDER_BODY[self.kind]
        r = _rng(17)
        # fixed fur: (u, v) inside the unit disc, a little random lean and length
        self.fur = [(math.sqrt(r()) * math.cos(a), math.sqrt(r()) * math.sin(a), r() - 0.5, 0.6 + 0.8 * r())
                    for a in [TAU * r() for _ in range(46)]]
        self.rim = [(TAU * (k + 0.5 * r()) / 52, r() - 0.5, 0.6 + 0.8 * r()) for k in range(52)]
        self.facets = [(TAU * k / 7 + 0.4 * r(), 0.35 + 0.25 * r()) for k in range(7)]
        self.paths = []                # last frame's legs: [hip, knee, tarsus, foot] each
        self.poles = []                # where each knee points (eased, so it swings round, never jumps)
        self.t = None

    # ---------------------------------------------------------------- helpers
    def _shade_stops(self, c, gloss):
        hi = _mix(c, (1.0, 1.0, 1.0), 0.25 + 0.45 * gloss)
        dk = (c[0] * 0.35, c[1] * 0.35, c[2] * 0.35)
        return ((0.0, hi + (1.0,)), (0.30, c + (1.0,)), (0.78, _mix(c, dk, 0.6) + (1.0,)), (1.0, dk + (1.0,)))

    def _blob(self, ops, x, y, rx, ry, ang, col, gloss, alpha=1.0, wob=None):
        lx, ly = _norm_light()
        pts = _ell_pts(x, y, rx, ry, ang, 30, wob)
        R = (rx + ry) * 0.5
        ops.append(("poly", [(x + (px - x) * 1.04, y + (py - y) * 1.04) for px, py in pts], (0.0, 0.0, 0.0, _q(0.5 * alpha))))
        if alpha >= 0.99:
            ops.append(("radial", pts, (x + lx * R * 0.42, y + ly * R * 0.42, 0.0), (x + lx * R * 0.08, y + ly * R * 0.08, R * 1.12),
                        self._shade_stops(col, gloss)))
        else:
            ops.append(("poly", pts, col + (_q(alpha),)))
        return pts

    def _spec(self, ops, x, y, rx, ry, ang, gloss):
        lx, ly = _norm_light()
        R = (rx + ry) * 0.5
        hx, hy = x + lx * R * 0.45, y + ly * R * 0.45
        ops.append(("radial_ellipse", hx, hy, rx * 0.55, ry * 0.40, ang,
                    ((0.0, (1.0, 1.0, 1.0, _q(0.18 + 0.35 * gloss))), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        if gloss > 0.2:
            ops.append(("ellipse", hx - lx * R * 0.05, hy - ly * R * 0.05, R * 0.16, R * 0.07, math.atan2(-lx, ly),
                        (1.0, 1.0, 1.0, _q(0.4 + 0.5 * gloss))))

    def _hairs(self, ops, x, y, rx, ry, ang, fwd, s, col_fn, n_rim=52, inner=True, length=1.0):
        """Fur as thin triangles, batched by colour into two multi-polygon fills."""
        ca, sa = math.cos(ang), math.sin(ang)
        groups = {}
        for (th, j, ln) in self.rim[:n_rim]:
            c, sn = math.cos(th), math.sin(th)
            px, py = x + c * rx * ca - sn * ry * sa, y + c * rx * sa + sn * ry * ca
            nx, ny = c * ry * ca - sn * rx * sa, c * ry * sa + sn * rx * ca
            nl = math.hypot(nx, ny) or 1.0
            nx, ny = nx / nl - fwd[0] * 0.35 + j * 0.3 * -ny / nl, ny / nl - fwd[1] * 0.35 + j * 0.3 * nx / nl
            nl = math.hypot(nx, ny) or 1.0
            nx, ny = nx / nl, ny / nl
            L = (3.0 + 3.5 * ln) * s * length
            w = 0.9 * s
            tri = [(px - ny * w - nx * L * 0.4, py + nx * w - ny * L * 0.4), (px + ny * w - nx * L * 0.4, py - nx * w - ny * L * 0.4),
                   (px + nx * L, py + ny * L)]
            groups.setdefault(col_fn(c, sn), []).append(tri)
        if inner:
            for (u, v, j, ln) in self.fur:
                px, py = x + u * rx * 0.86 * ca - v * ry * 0.86 * sa, y + u * rx * 0.86 * sa + v * ry * 0.86 * ca
                dx, dy = -fwd[0] + j * 0.5 * -fwd[1], -fwd[1] + j * 0.5 * fwd[0]
                dl = math.hypot(dx, dy) or 1.0
                dx, dy = dx / dl, dy / dl
                L = (2.6 + 2.6 * ln) * s * length
                w = 0.75 * s
                tri = [(px - dy * w, py + dx * w), (px + dy * w, py - dx * w), (px + dx * L, py + dy * L)]
                groups.setdefault(col_fn(u, v), []).append(tri)
        for col, tris in groups.items():
            ops.append(("polys", tris, col))

    def _leg_path(self, H, F, zh, zf, reach, pole):
        """A jointed leg in 3D, seen from above.  Femur and tibia have the same length, so the knee
        always sits above the middle of hip -> foot, pushed toward `pole` (up, outward, a little
        forward or back): it stays put even when a swinging foot passes right under the hip.  (The
        sim's flat 2-bone IK would put the knee far out to the side.)
        -> (screen points [hip, knee, tarsus, foot], their heights, the knee and tarsus on the ground)"""
        seg = 0.34 * reach
        D = (F[0] - H[0], F[1] - H[1], zf - zh)
        dl = math.sqrt(D[0] * D[0] + D[1] * D[1] + D[2] * D[2])
        if dl > 1e-6:
            # the knee direction is the pole made perpendicular to hip -> foot; with the foot close to
            # the hip that direction would spin with every pixel the foot moves, so there it is the pole
            u = (D[0] / dl, D[1] / dl, D[2] / dl)
            pd = (pole[0] * u[0] + pole[1] * u[1] + pole[2] * u[2]) * min(1.0, dl / (0.8 * seg)) ** 2
            n = (pole[0] - pd * u[0], pole[1] - pd * u[1], pole[2] - pd * u[2])
        else:
            n = pole
        nl = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) or 1.0
        n = (n[0] / nl, n[1] / nl, n[2] / nl)
        half = min(dl * 0.5, seg)
        h = math.sqrt(max(0.0, seg * seg - half * half))
        K3 = (H[0] + D[0] * 0.5 + n[0] * h, H[1] + D[1] * 0.5 + n[1] * h, zh + D[2] * 0.5 + n[2] * h)
        # tarsus: 3/4 down the tibia, bowed a little toward the pole
        E = (F[0] - K3[0], F[1] - K3[1], zf - K3[2])
        el = math.sqrt(E[0] * E[0] + E[1] * E[1] + E[2] * E[2])
        b = 0.06 * el
        M3 = (K3[0] + E[0] * 0.76 + n[0] * b, K3[1] + E[1] * 0.76 + n[1] * b, K3[2] + E[2] * 0.76 + n[2] * b)

        def scr(P3):                    # a high joint reads a little closer to the viewer (screen-up)
            return (P3[0], P3[1] - 0.12 * (P3[2] - zh))
        return [H, scr(K3), scr(M3), F], (zh, K3[2], M3[2], zf), ((K3[0], K3[1]), (M3[0], M3[1]))

    def _leg(self, ops, pts, ws, s, lift, keep):
        P, kind = self.P, self.kind
        lx, ly = _norm_light()
        k = 1.0 + lift / (60.0 * s)
        ws = [w * s * k for w in ws]
        a, b = P["a"], P["b"]
        glass = kind == "crystal"
        edge = (0.0, 0.0, 0.0, 0.55) if not glass else P["glow"] + (0.55,)
        base = a + (1.0,) if not glass else a + (0.30,)
        segs = list(zip(pts[:-1], pts[1:], ws[:-1], ws[1:]))
        for A, B, wa, wb in segs:                                  # outline
            ops.append(("poly", _quad(A, B, wa + 1.6 * s, wb + 1.6 * s), edge))
        for i, (x, y) in enumerate(pts[1:-1], 1):
            ops.append(("circle", x, y, ws[i] * 0.5 + 0.8 * s, edge))
        for A, B, wa, wb in segs:                                  # body colour
            ops.append(("poly", _quad(A, B, wa, wb), base))
        for i, (x, y) in enumerate(pts[1:-1], 1):
            ops.append(("circle", x, y, ws[i] * 0.5, base))
        if kind in ("tarantula", "jumper"):                       # coloured bands at the joints
            for i in (1, 2):
                A, B = pts[i], pts[i + 1]
                for f0, f1 in ((0.0, 0.16),) if kind == "jumper" else ((0.0, 0.20), (0.86, 1.0)):
                    p0 = (A[0] + (B[0] - A[0]) * f0, A[1] + (B[1] - A[1]) * f0)
                    p1 = (A[0] + (B[0] - A[0]) * f1, A[1] + (B[1] - A[1]) * f1)
                    w0 = ws[i] + (ws[i + 1] - ws[i]) * f0
                    w1 = ws[i] + (ws[i + 1] - ws[i]) * f1
                    ops.append(("poly", _quad(p0, p1, w0, w1), b + (0.92,)))
        for A, B, wa, wb in segs:                                  # light side highlight + spec
            dx, dy = B[0] - A[0], B[1] - A[1]
            L = math.hypot(dx, dy) or 1e-6
            facing = (-dy / L) * lx + (dx / L) * ly
            hi = _mix(a, (1.0, 1.0, 1.0), 0.30 + 0.35 * P["gloss"])
            ops.append(("poly", _quad(A, B, wa * 0.30, wb * 0.30, facing * wa * 0.22), hi + (_q(0.22 + 0.25 * P["gloss"]),)))
            if P["gloss"] > 0.5:
                ops.append(("line", [(A[0] + (-dy / L) * facing * wa * 0.28, A[1] + (dx / L) * facing * wa * 0.28),
                                     (B[0] + (-dy / L) * facing * wb * 0.28, B[1] + (dx / L) * facing * wb * 0.28)],
                            max(0.6 * s, wa * 0.12), (1.0, 1.0, 1.0, _q(0.25 + 0.45 * P["gloss"]))))
        if glass:                                                  # glowing joints
            for (x, y) in pts[1:-1]:
                ops.append(("radial_ellipse", x, y, 7 * s, 7 * s, 0.0, ((0.0, P["glow"] + (0.8,)), (1.0, P["glow"] + (0.0,)))))
                ops.append(("circle", x, y, 1.6 * s, (1.0, 1.0, 1.0, 0.95)))
        if self.B["hair"] > 0:                                     # bristles along the leg
            tris = []
            for A, B, wa, wb in segs[:3]:
                dx, dy = B[0] - A[0], B[1] - A[1]
                L = math.hypot(dx, dy) or 1e-6
                ux, uy, nx, ny = dx / L, dy / L, -dy / L, dx / L
                n = max(2, int(L / (7 * s)))
                for q in range(n):
                    f = (q + 0.5) / n
                    w = (wa + (wb - wa) * f) * 0.5
                    cx, cy = A[0] + dx * f, A[1] + dy * f
                    for sd in (-1, 1):
                        bx, by = cx + nx * w * sd, cy + ny * w * sd
                        hl = (2.4 + 1.6 * self.B["hair"]) * s
                        tx, ty = bx + (nx * sd * 0.8 + ux * 0.6) * hl, by + (ny * sd * 0.8 + uy * 0.6) * hl
                        tris.append([(bx - ux * 0.8 * s, by - uy * 0.8 * s), (bx + ux * 0.8 * s, by + uy * 0.8 * s), (tx, ty)])
            ops.append(("polys", tris, _mix(a, b, 0.25) + (0.85,)))
        for (x, y), w in zip(pts, ws):
            keep(x, y, w + 6 * s)

    # ---------------------------------------------------------------- paint
    def __call__(self, geo):
        s, t = geo["size"], geo["t"]
        P, Bd, kind = self.P, self.B, self.kind
        a, b, glow = P["a"], P["b"], P["glow"]
        ops, xs, ys = [], [], []

        def keep(px, py, r=0.0):
            xs.extend((px - r, px + r))
            ys.extend((py - r, py + r))

        face = geo.get("face") or {}
        sleep = face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        cx, cy, ang = ce["x"], ce["y"], ce["angle"]
        rx0, ry0 = ce["rx"], ce["ry"]
        fwd = (math.cos(ang), math.sin(ang))
        bz = geo["body"].get("z", 16 * s)
        crx, cry = rx0 * Bd["ceph"][0], ry0 * Bd["ceph"][1]
        ab_off, arx, ary = Bd["abd"]
        breathe = 1.0 + 0.03 * math.sin(t * 1.7) * (1.0 - 0.5 * sleep)
        ax_, ay_ = cx - fwd[0] * rx0 * ab_off, cy - fwd[1] * rx0 * ab_off
        arx, ary = rx0 * arx * breathe, ry0 * ary * breathe

        ground_ops(ops, geo, glow, keep)
        # ---- ground shadows: body, abdomen, legs (offset by height)
        sh = geo["shadow"]
        ops.append(("radial_ellipse", sh["x"], sh["y"], sh["rx"] * 1.1, sh["ry"] * 1.1, sh["angle"], sc.SHADOW_STOPS))
        keep(sh["x"], sh["y"], max(sh["rx"], sh["ry"]) * 1.1)
        sx, sy = ax_ + SV[0] * bz, ay_ + SV[1] * bz
        ops.append(("radial_ellipse", sx, sy, arx * 1.35, ary * 1.35, ang, sc.SHADOW_STOPS))
        keep(sx, sy, max(arx, ary) * 1.4)
        legs, lz = geo["legs"], geo["legs_z"]
        tds = geo["tendrils"]
        names = geo.get("leg_names") or sc.LEG_NAMES
        reach = geo.get("leg_reach") or [230 * s] * len(legs)
        dt = 1.0 if self.t is None else max(0.0, min(0.1, t - self.t))
        self.t = t
        ease = 1.0 - math.exp(-dt / 0.08) if len(self.poles) == len(legs) else 1.0
        paths, poles = [], []
        for i, (H, K, _F) in enumerate(legs):
            F = tds[i]["tip"]
            zb, _zk, zf = lz[i]
            # the knee goes up, outward from the body and a little forward (front legs) or back.  A leg
            # reaching over the body (its foot passes over the hip) sticks its knee out sideways instead,
            # so the knee never has to pick a side while the foot goes past.
            ox, oy = H[0] - cx, H[1] - cy
            ol = math.hypot(ox, oy) or 1.0
            ox, oy = ox / ol, oy / ol
            if tds[i].get("over"):
                tx, ty = (-oy, ox) if -oy * fwd[0] + ox * fwd[1] >= 0 else (oy, -ox)
                want = (tx, ty, 0.35)
            else:
                bw = BOW.get(names[i][-1], 0.0) * 0.35
                want = (ox * 0.45 + fwd[0] * bw, oy * 0.45 + fwd[1] * bw, 1.0)
            pole = self.poles[i] if i < len(self.poles) and ease < 1.0 else want
            pole = tuple(pole[j] + (want[j] - pole[j]) * ease for j in range(3))
            poles.append(pole)
            pts, zs, (Kg, Mg) = self._leg_path(H, F, zb, zf, reach[i], pole)
            paths.append(pts)
            # shadow of the arched leg: each joint falls by its own height
            spts = [(H[0] + SV[0] * zb, H[1] + SV[1] * zb), (Kg[0] + SV[0] * zs[1], Kg[1] + SV[1] * zs[1]),
                    (Mg[0] + SV[0] * zs[2], Mg[1] + SV[1] * zs[2]), (F[0] + SV[0] * zf, F[1] + SV[1] * zf)]
            ops.append(("line", spts, Bd["legw"][1] * s * 1.2, (0.0, 0.0, 0.0, 0.14)))
            for p in spts:
                keep(p[0], p[1], Bd["legw"][0] * s)
            if tds[i]["planted"]:
                ops.append(("radial_ellipse", F[0] + 0.8 * s, F[1] + 1.2 * s, 6 * s, 4.5 * s, 0.0, sc.TIP_STOPS))
        self.paths, self.poles = paths, poles
        # ---- legs under the body
        for i, pts in enumerate(paths):
            if not tds[i].get("over"):
                self._leg(ops, pts, Bd["legw"], s, tds[i].get("lift", 0.0), keep)
        for i, td in enumerate(tds):                               # working tips glow like the ink spider's pads
            wk = td.get("work", 0.0)
            if wk > 0.03:
                x, y = paths[i][-1]
                ops.append(("radial_ellipse", x, y, 14 * s, 14 * s, 0.0, ((0.0, glow + (_q(0.55 * wk),)), (1.0, glow + (0.0,)))))
                ops.append(("circle", x, y, (2.2 + 1.2 * wk) * s, glow + (_q(0.9 * wk),)))
                keep(x, y, 15 * s)
        # ---- abdomen, cephalothorax
        glass = kind == "crystal"
        if glass:
            pl = geo.get("pulse", 1.0) * (1.0 - 0.6 * sleep)
            ops.append(("radial_ellipse", ax_, ay_, arx * 0.85, ary * 0.85, ang,
                        ((0.0, (1.0, 1.0, 1.0, _q(0.9 * pl))), (0.3, glow + (_q(0.75 * pl),)), (1.0, glow + (0.0,)))))
        wob = None
        if kind in ("jumper", "tarantula"):
            wob = (lambda th: 0.03 * math.sin(9 * th + 1.0))
        apts = self._blob(ops, ax_, ay_, arx, ary, ang, a, P["gloss"], 0.32 if glass else 1.0, wob)
        keep(ax_, ay_, max(arx, ary) * 1.2)
        if kind == "widow":                                        # the hourglass
            ca, sa = math.cos(ang), math.sin(ang)
            def L(u, v):
                return (ax_ + u * arx * ca - v * ary * sa, ay_ + u * arx * sa + v * ary * ca)
            ops.append(("poly", [L(0.05, 0.0), L(0.45, -0.24), L(0.45, 0.24)], b + (0.95,)))
            ops.append(("poly", [L(-0.05, 0.0), L(-0.42, -0.22), L(-0.42, 0.22)], b + (0.95,)))
        elif kind == "jumper":                                     # chevrons
            ca, sa = math.cos(ang), math.sin(ang)
            def L(u, v):
                return (ax_ + u * arx * ca - v * ary * sa, ay_ + u * arx * sa + v * ary * ca)
            for u in (0.35, -0.05, -0.45):
                ops.append(("line", [L(u - 0.22, -0.62), L(u, 0.0), L(u - 0.22, 0.62)], 3.2 * s, b + (0.9,)))
        elif kind == "tarantula":
            ca, sa = math.cos(ang), math.sin(ang)
            ops.append(("radial_ellipse", ax_ + fwd[0] * arx * 0.2, ay_ + fwd[1] * arx * 0.2, arx * 0.5, ary * 0.32, ang,
                        ((0.0, b + (0.35,)), (1.0, b + (0.0,)))))
        if glass:
            for (th, rr) in self.facets:
                ex, ey = ax_ + math.cos(th + ang) * arx * 0.98, ay_ + math.sin(th + ang) * ary * 0.98
                ix, iy = ax_ + math.cos(th + ang + 0.6) * arx * rr, ay_ + math.sin(th + ang + 0.6) * ary * rr
                ops.append(("line", [(ex, ey), (ix, iy)], 1.0 * s, (1.0, 1.0, 1.0, 0.35)))
            ops.append(("line", apts + [apts[0]], 1.6 * s, glow + (0.85,)))
        if Bd["hair"] > 0:
            col_a, col_b = _mix(a, (0.5, 0.5, 0.5), 0.15) + (0.9,), b + (0.85,)
            if kind == "jumper":
                fn = (lambda u, v: col_b if math.sin((u + 0.2) * 7.0) > 0.45 else col_a)
            else:
                fn = (lambda u, v: col_b if (abs(u * 13.0 + v * 5.0) % 3.0) < 0.35 else col_a)
            self._hairs(ops, ax_, ay_, arx, ary, ang, fwd, s, fn, length=Bd["hair"])
        self._spec(ops, ax_, ay_, arx, ary, ang, P["gloss"])
        # cephalothorax over the hips
        cpts = self._blob(ops, cx + fwd[0] * rx0 * 0.08, cy + fwd[1] * rx0 * 0.08, crx, cry, ang, a, P["gloss"], 0.32 if glass else 1.0, wob)
        ccx, ccy = cx + fwd[0] * rx0 * 0.08, cy + fwd[1] * rx0 * 0.08
        if glass:
            ops.append(("line", cpts + [cpts[0]], 1.6 * s, glow + (0.85,)))
            ops.append(("line", [cpts[0], cpts[len(cpts) // 2]], 1.0 * s, (1.0, 1.0, 1.0, 0.3)))
        if Bd["hair"] > 0:
            col_a, col_b = _mix(a, (0.5, 0.5, 0.5), 0.15) + (0.9,), b + (0.85,)
            fn = (lambda u, v: col_b if (kind == "jumper" and u > 0.35) else col_a)
            self._hairs(ops, ccx, ccy, crx, cry, ang, fwd, s, fn, n_rim=40, length=Bd["hair"] * 0.8)
        self._spec(ops, ccx, ccy, crx, cry, ang, P["gloss"])
        keep(ccx, ccy, max(crx, cry) * 1.3)
        # ---- face
        self._face(ops, geo, ccx, ccy, crx, cry, ang, s, keep)
        # ---- legs that reach over the body (scratching itself)
        for i, pts in enumerate(paths):
            if tds[i].get("over"):
                self._leg(ops, pts, Bd["legw"], s, tds[i].get("lift", 0.0), keep)
        glyph_ops(ops, geo, glow, keep)
        ops.extend(sc.soul_ops(geo))                # work sucked into the creature + its stack (bbox: geometry())
        bb = geo.get("bbox")
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))
        geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return ops

    def _face(self, ops, geo, x, y, rx, ry, ang, s, keep):
        P, kind = self.P, self.kind
        ca, sa = math.cos(ang), math.sin(ang)
        face = geo.get("face") or {}
        hap, sleep = face.get("happy", 0.0), face.get("sleep", 0.0)
        eyes = geo.get("eyes") or []
        k = min(1.2, eyes[0][3]) if eyes else 1.0
        lu, lv = geo.get("look", (0.0, 0.0))
        lx, ly = _norm_light()

        def L(u, v):
            return (x + u * rx * ca - v * ry * sa, y + u * rx * sa + v * ry * ca)

        if kind == "jumper":
            # pedipalps: two fluffy pads in front
            for sd in (-1, 1):
                px, py = L(1.02, sd * 0.24)
                ops.append(("circle", px, py, 5.2 * s, (0.0, 0.0, 0.0, 0.5)))
                ops.append(("circle", px, py, 4.4 * s, P["b"] + (1.0,)))
                ops.append(("circle", px + lx * 1.4 * s, py + ly * 1.4 * s, 2.0 * s, (1.0, 1.0, 1.0, 0.7)))
                keep(px, py, 6 * s)
            spots = [(0.66, -0.30, 0.30), (0.66, 0.30, 0.30), (0.55, -0.70, 0.13), (0.55, 0.70, 0.13), (-0.05, -0.62, 0.09), (-0.05, 0.62, 0.09)]
        elif kind == "widow":
            spots = [(0.74, -0.12, 0.075), (0.74, 0.12, 0.075), (0.70, -0.32, 0.065), (0.70, 0.32, 0.065),
                     (0.56, -0.10, 0.06), (0.56, 0.10, 0.06), (0.58, -0.30, 0.055), (0.58, 0.30, 0.055)]
            for sd in (-1, 1):                                    # fangs
                p0, p1 = L(0.95, sd * 0.12), L(1.12, sd * 0.06)
                ops.append(("line", [p0, p1], 2.4 * s, (0.25, 0.02, 0.03, 0.95)))
        elif kind == "tarantula":
            px, py = L(0.38, 0.0)
            ops.append(("circle", px, py, 6.0 * s, (0.02, 0.02, 0.02, 0.95)))
            spots = [(0.42, -0.07, 0.06), (0.42, 0.07, 0.06), (0.32, -0.12, 0.045), (0.32, 0.12, 0.045)]
            for sd in (-1, 1):                                    # chelicerae
                px, py = L(0.98, sd * 0.22)
                ops.append(("ellipse", px, py, 7.0 * s, 5.0 * s, ang, (0.03, 0.025, 0.02, 1.0)))
                ops.append(("ellipse", px - lx * 1.5 * s, py - ly * 1.5 * s, 3.0 * s, 1.6 * s, ang, (1.0, 1.0, 1.0, 0.25)))
                keep(px, py, 8 * s)
        else:                                                      # crystal: two glowing diamonds
            spots = []
            for sd in (-1, 1):
                px, py = L(0.62, sd * 0.30)
                r = 4.2 * s * max(0.15, k)
                g = P["glow"]
                ops.append(("radial_ellipse", px, py, 10 * s, 10 * s, 0.0, ((0.0, g + (_q(0.75 * (1 - 0.7 * sleep)),)), (1.0, g + (0.0,)))))
                ops.append(("poly", [(px, py - r), (px + r * 0.6, py), (px, py + r), (px - r * 0.6, py)], (1.0, 1.0, 1.0, 0.95)))
                keep(px, py, 11 * s)
        dark = kind != "widow" or self.name == "widow-gold" or self.name == "widow-bone"
        for (u, v, r) in spots:
            px, py = L(u + lu * 0.04, v + lv * 0.05)
            R = r * ry
            open_k = max(0.08, k) if R > 3.5 * s else 1.0
            if kind == "widow" and self.name == "widow":
                ops.append(("radial_ellipse", px, py, R * 3, R * 3, 0.0, ((0.0, P["glow"] + (_q(0.5 * (1 - sleep)),)), (1.0, P["glow"] + (0.0,)))))
            ops.append(("ellipse", px, py, R + 0.8 * s, (R + 0.8 * s) * open_k, ang, (0.0, 0.0, 0.0, 0.8)))
            ops.append(("ellipse", px, py, R, R * open_k, ang, P["eye"] + (1.0,)))
            if open_k > 0.4:
                ops.append(("circle", px + lx * R * 0.35 - lu * R * 0.1, py + ly * R * 0.35 - lv * R * 0.1, max(0.6 * s, R * 0.32),
                            (1.0, 1.0, 1.0, 0.9 if dark else 0.7)))
                if R > 5 * s:
                    ops.append(("circle", px - lx * R * 0.35, py - ly * R * 0.35, R * 0.12, (1.0, 1.0, 1.0, 0.5)))
                    ops.append(("ring", px, py, R * 0.72, 1.0 * s, P["glow"] + (_q(0.18 + 0.2 * hap),)))
            keep(px, py, R * 3)


# ====================================================================== mask ==
# The ink spider wearing a porcelain mask.  The mask always faces the viewer (it does not turn with
# the heading), leans into the walk, squints when happy, sleeps with closed lids - and now and then
# it slips a little and shows a red eye underneath.

MASK_PALETTES = {
    "mask":          {"face": (0.95, 0.94, 0.91), "shade": (0.62, 0.64, 0.70), "ink": (0.10, 0.10, 0.12),
                      "pupil": (1.0, 0.93, 0.86), "glow": (1.0, 0.30, 0.24), "under": (1.0, 0.10, 0.08)},
    "mask-kintsugi": {"face": (0.95, 0.94, 0.90), "shade": (0.62, 0.62, 0.66), "ink": (0.12, 0.10, 0.08),
                      "pupil": (1.0, 0.86, 0.50), "glow": (1.0, 0.80, 0.36), "under": (1.0, 0.62, 0.12),
                      "gold": (1.0, 0.78, 0.30)},
    "mask-blood":    {"face": (0.96, 0.93, 0.90), "shade": (0.66, 0.60, 0.62), "ink": (0.16, 0.04, 0.05),
                      "pupil": (1.0, 0.16, 0.12), "glow": (1.0, 0.18, 0.14), "under": (1.0, 0.08, 0.06),
                      "blood": (0.62, 0.02, 0.04)},
    "mask-night":    {"face": (0.075, 0.075, 0.085), "shade": (0.01, 0.01, 0.012), "ink": (0.80, 0.82, 0.88),
                      "pupil": (1.0, 0.20, 0.16), "glow": (1.0, 0.25, 0.20), "under": (1.0, 0.10, 0.08)},
}
MASK_W, MASK_H = 26.0, 32.0        # px at size 1: half width / half height
SLIP_EVERY, SLIP_FOR = 13.0, 1.6   # s
KINTSUGI = (((0.98, -0.35), (0.62, -0.22), (0.47, 0.04), (0.22, 0.13), (0.06, 0.36), (0.10, 0.62)),
            ((-0.20, -0.97), (-0.14, -0.62), (-0.28, -0.40)),
            ((-0.92, 0.42), (-0.56, 0.36), (-0.42, 0.62), (-0.30, 0.86)))


class Mask:
    def __init__(self, name="mask"):
        self.name = name if name in MASK_PALETTES else "mask"
        self.P = MASK_PALETTES[self.name]
        self.lean = 0.0
        self.t = None

    def __call__(self, geo):
        s, t = geo["size"], geo["t"]
        P = self.P
        xs, ys = [], []

        def keep(px, py, r=0.0):
            xs.extend((px - r, px + r))
            ys.extend((py - r, py + r))

        # the ink creature without its own eyes and glyphs (the mask and the skin colour take over)
        g2 = dict(geo)
        g2.update(eyes=[], zs=(), qmark=None, dots=None, tosses=(), souls=(), trophy=None)
        ops = sc.paint_ops(g2)

        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        lu, lv = geo.get("look", (0.0, 0.0))
        lx, ly = _norm_light()
        ce = geo["core_ellipse"]
        W, H = MASK_W * s, MASK_H * s
        mx, my = ce["x"], ce["y"] - 3 * s
        # lean into the walk (eased), happy wiggle, confused tilt
        vdx, _vdy, st = geo.get("squash", (0.0, 0.0, 0.0))
        dt = 0.0 if self.t is None else max(0.0, min(0.1, t - self.t))
        self.t = t
        self.lean += (vdx * st * 0.9 - self.lean) * min(1.0, dt * 6.0)
        tilt = self.lean + 0.08 * hap * math.sin(t * 10.0) + 0.22 * conf
        # the slip: now and then the mask slides aside and shows what is under it
        ph = t % SLIP_EVERY
        slip = (math.sin(math.pi * ph / SLIP_FOR) ** 2 if ph < SLIP_FOR else 0.0) * (1.0 - sleep)

        def at(u, v, ox=0.0, oy=0.0, rot=0.0):
            a = tilt + rot
            ca, sa = math.cos(a), math.sin(a)
            u, v = u + ox, v + oy
            return (mx + u * ca - v * sa, my + u * sa + v * ca)

        if slip > 0.01:                                            # the red eye under the mask
            ex, ey = at(-0.60 * W, -0.10 * H)
            g = P["under"]
            ops.append(("radial_ellipse", ex, ey, 11 * s, 11 * s, 0.0, ((0.0, g + (_q(0.75 * slip),)), (1.0, g + (0.0,)))))
            ops.append(("ellipse", ex, ey, 4.8 * s, 2.2 * s * (0.3 + 0.7 * slip), tilt, g + (_q(0.95 * slip),)))
            ops.append(("ellipse", ex, ey, 0.9 * s, 2.0 * s * slip, tilt, (0.0, 0.0, 0.0, _q(0.9 * slip))))
            keep(ex, ey, 12 * s)
        sx, sy, srot = 8.0 * s * slip, 3.0 * s * slip, 0.20 * slip

        def M(u, v):
            return at(u, v, sx, sy, srot)

        outline = []
        for k in range(40):
            th = TAU * k / 40
            c, sn = math.cos(th), math.sin(th)
            chin = max(0.0, sn)
            outline.append(M(W * c * (1.0 - 0.14 * chin * chin), H * sn * (1.0 + 0.10 * chin) * (0.94 if sn < 0 else 1.0)))
        for (px, py) in outline:
            keep(px, py, 2 * s)
        R = (W + H) * 0.5
        # contact shadow on the core, then the rim (thickness on the side away from the light)
        ox_, oy_ = M(0.0, 0.0)
        ops.append(("radial_ellipse", ox_ + 2.5 * s, oy_ + 4.0 * s, W * 1.12, H * 1.06, tilt + srot,
                    ((0.0, (0.0, 0.0, 0.0, 0.55)), (0.75, (0.0, 0.0, 0.0, 0.3)), (1.0, (0.0, 0.0, 0.0, 0.0)))))
        keep(ox_ + 2.5 * s, oy_ + 4 * s, H * 1.1)
        rim = [(x - lx * 2.2 * s, y - ly * 2.2 * s) for x, y in outline]
        ops.append(("poly", rim, _mix(P["shade"], (0.0, 0.0, 0.0), 0.45) + (1.0,)))
        face_c, shade = P["face"], P["shade"]
        hi = _mix(face_c, (1.0, 1.0, 1.0), 0.6)
        ops.append(("radial", outline, (ox_ + lx * R * 0.45, oy_ + ly * R * 0.45, 0.0), (ox_ + lx * R * 0.1, oy_ + ly * R * 0.1, R * 1.3),
                    ((0.0, hi + (1.0,)), (0.38, face_c + (1.0,)), (0.80, _mix(face_c, shade, 0.65) + (1.0,)), (1.0, shade + (1.0,)))))
        night = self.name == "mask-night"
        ink = P["ink"]
        # sculpting: sockets, nose ridge, cheekbones
        for sd in (-1, 1):
            cx_, cy_ = M(sd * 0.38 * W, -0.12 * H)
            ops.append(("radial_ellipse", cx_, cy_, 0.50 * W, 0.34 * H, tilt + srot,
                        ((0.0, shade + (0.55 if not night else 0.0,)), (1.0, shade + (0.0,)))))
            kx, ky = M(sd * 0.48 * W, 0.26 * H)
            ops.append(("radial_ellipse", kx, ky, 0.30 * W, 0.16 * H, tilt + srot,
                        ((0.0, (1.0, 1.0, 1.0, 0.30 if sd < 0 else 0.10)), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        ops.append(("line", [M(0.0, -0.08 * H), M(0.0, 0.26 * H)], 2.2 * s, (1.0, 1.0, 1.0, 0.35 if not night else 0.12)))
        ops.append(("line", [M(1.6 * s, -0.02 * H), M(2.2 * s, 0.28 * H)], 1.6 * s, shade + (0.45,)))
        # brows (painted), angry by default, relaxed when happy, one raised when confused
        for sd in (-1, 1):
            up = (0.10 * conf if sd > 0 else 0.0) - 0.05 * hap
            ops.append(("line", [M(sd * 0.16 * W, (-0.36 - up) * H + 0.06 * H * (1 - hap)), M(sd * 0.42 * W, (-0.46 - up) * H),
                                 M(sd * 0.66 * W, (-0.42 - up) * H)], 1.3 * s, ink + (0.55,)))
        # eye holes: almonds with the outer corner up; happy = crescents, confused = uneven
        lid = max(sleep, 1.0 - blink)
        for sd in (-1, 1):
            ecx, ecy = sd * 0.38 * W, -0.12 * H
            ew, eh = 0.30 * W, 0.15 * H * (1.0 + 0.25 * conf * sd)
            slant = -sd * 0.07 * H
            up_, lo_ = [], []
            for j in range(13):
                q = -1.0 + 2.0 * j / 12
                bulge = (1.0 - q * q) ** 0.8
                up_.append((ecx + q * ew, ecy - eh * bulge + slant * q))
                lo_.append((ecx + q * ew, ecy + eh * (0.75 - 1.25 * hap) * bulge + slant * q))
            hole = [M(*p) for p in up_] + [M(*p) for p in reversed(lo_)]
            ops.append(("poly", hole, (0.0, 0.0, 0.0, 1.0)))
            ops.append(("clip", hole))
            if sleep < 0.95:
                px, py = M(ecx + lu * ew * 0.35, ecy + lv * eh * 0.3)
                pc = P["pupil"]
                ops.append(("radial_ellipse", px, py, 7 * s, 7 * s, 0.0, ((0.0, P["glow"] + (_q(0.7 * (1 - sleep)),)), (1.0, P["glow"] + (0.0,)))))
                ops.append(("circle", px, py, 2.4 * s, pc + (_q(1.0 - sleep),)))
            if lid > 0.02:                                     # lids close from the top
                ys_ = [(u[0], u[1] + (l_[1] - u[1]) * lid) for u, l_ in zip(up_, lo_)]
                ops.append(("poly", [M(*p) for p in up_] + [M(*p) for p in reversed(ys_)], _mix(face_c, shade, 0.35) + (1.0,)))
                ops.append(("line", [M(*p) for p in ys_], 1.2 * s, ink + (0.8,)))
            ops.append(("unclip",))
            ops.append(("line", hole + [hole[0]], 1.0 * s, (ink if night else shade) + (0.6,)))
            if self.name == "mask-blood":                      # tears
                bx, by = ecx + sd * 0.05 * W, ecy + eh * 0.7
                tear = [M(bx + 0.8 * s * math.sin(k * 1.3 + sd), by + k * 0.085 * H) for k in range(6)]
                ops.append(("line", tear, 2.0 * s, P["blood"] + (0.92,)))
                ex_, ey_ = tear[-1]
                ops.append(("circle", ex_, ey_ + 0.8 * s, 2.0 * s, P["blood"] + (0.95,)))
        # mouth: a thin slit; smiles when happy, wavers when confused
        mouth = []
        for j in range(11):
            q = -1.0 + 2.0 * j / 10
            v = 0.50 * H + 3.2 * s * hap * (1 - q * q) - 0.6 * s * (1 - hap) * (1 - q * q) + 1.8 * s * conf * math.sin(3.0 * q)
            v -= 2.5 * s * hap * q * q
            mouth.append(M(q * 0.30 * W, v))
        ops.append(("line", mouth, 1.8 * s, (P["blood"] if self.name == "mask-blood" else ink) + (0.85,)))
        if not night:
            ops.append(("line", [(x + 0.0, y + 1.4 * s) for x, y in mouth[2:-2]], 0.8 * s, (1.0, 1.0, 1.0, 0.45)))
        if self.name == "mask-kintsugi":                       # gold-mended cracks
            for cr in KINTSUGI:
                pts = [M(u * W, v * H) for u, v in cr]
                ops.append(("line", pts, 2.6 * s, (0.25, 0.16, 0.02, 0.55)))
                ops.append(("line", pts, 1.7 * s, P["gold"] + (1.0,)))
                ops.append(("line", [(x - lx * 0.5 * s, y - ly * 0.5 * s) for x, y in pts], 0.6 * s, (1.0, 0.97, 0.85, 0.85)))
        # gloss
        gx, gy = M(-0.34 * W, -0.56 * H)
        ops.append(("radial_ellipse", gx, gy, 0.42 * W, 0.20 * H, tilt + srot - 0.5,
                    ((0.0, (1.0, 1.0, 1.0, 0.75 if not night else 0.35)), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        ops.append(("ellipse", gx - 1.5 * s, gy - 0.5 * s, 4.5 * s, 1.8 * s, tilt + srot - 0.5, (1.0, 1.0, 1.0, 0.9)))
        # tendrils busy on top of the core stay on top of the mask too
        for td in geo["tendrils"]:
            if td.get("over"):
                sc._tendril_ops(ops, td, s, t, lx, ly)
        glyph_ops(ops, geo, P["glow"], keep)
        ops.extend(sc.soul_ops(geo))                # work sucked into the creature + its stack (bbox: geometry())
        bb = geo.get("bbox")
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))
        geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return ops


def s_(geo):
    return geo["size"]


SKINS = (("pavouk", "trigon", "trigon-zlato", "trigon-obsidian", "trigon-plazma")
         + tuple(SPIDER_PALETTES) + tuple(MASK_PALETTES))


def painter(name=None):
    """Draw function geo -> ops for a skin name (see SKINS)."""
    name = (name or "pavouk").strip().lower()
    if name.startswith("trigon"):
        pal = name.split("-", 1)[1] if "-" in name else "aura"
        return Trigon(pal)
    if name in SPIDER_PALETTES:
        return Spider(name)
    if name in MASK_PALETTES:
        return Mask(name)
    return sc.paint_ops
