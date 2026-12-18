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
        self.fx = HandFX("spark")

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
        f = _freak(self, geo, dt)                   # crazy moment: it blows apart into its four faces and spins
        self.yaw += dt * 7.0 * f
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

        self.fx.draw(ops, geo, self.pal["glow"], keep)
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
            pts = [S[i] for i in f]
            if self.fz > 0.01:                                     # blown apart along the face normals
                d = self.fz * 13.0 * s_(geo)
                pts = [(x + n[0] * d, y - n[1] * d) for x, y in pts]
            faces.append((cen[2], n[2] < 0, shade, pts))
        faces.sort(key=lambda q: -q[0])
        for _z, front, _sh, pts in faces:
            if not front:
                ops.append(("poly", pts, _mix(P["dark"], P["light"], 0.25) + (0.62 * dim,)))
                ops.append(("line", pts + [pts[0]], 1.0 * s_(geo), glow + (0.25 * dim,)))
        fz = self.fz
        cr_ = R * 0.72 * (1.0 + 0.6 * fz)
        ops.append(("radial_ellipse", cx, cy, cr_, cr_, 0.0,
                    ((0.0, core_c + (_q(0.95 * dim),)), (0.35, glow + (_q(min(1.0, 0.55 * dim + 0.4 * fz)),)), (1.0, glow + (0.0,)))))
        keep(cx, cy, cr_)
        self._eye(ops, geo, cx, cy, hap, conf, sleep)
        for _z, front, shade, pts in faces:
            if front:
                ops.append(("poly", pts, _mix(P["dark"], P["light"], 0.12 + 0.75 * shade) + (0.26 * dim + 0.06,)))
                ops.append(("line", pts + [pts[0]], 4.5 * s_(geo), glow + (0.16 * dim,)))
                ops.append(("line", pts + [pts[0]], 1.6 * s_(geo), glow + (0.9 * dim,)))
                if shade > 0.55:
                    ops.append(("line", [pts[0], pts[1]], 1.0 * s_(geo), (1.0, 1.0, 1.0, (shade - 0.55) * 0.9 * dim)))
        for p in S:
            keep(p[0], p[1], 4 * s_(geo) + self.fz * 14.0 * s_(geo))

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
        self.fx = HandFX("spark")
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

    def _claws(self, ops, pts, s, a, keep):
        """Two hooked tarsal claws on a working foot, with a glint - the spider's fingers."""
        M, F = pts[-2], pts[-1]
        dx, dy = F[0] - M[0], F[1] - M[1]
        L = math.hypot(dx, dy) or 1e-6
        ux, uy, nx, ny = dx / L, dy / L, -dy / L, dx / L
        dark = _mix(self.P["a"], (0.0, 0.0, 0.0), 0.5)
        for sd in (-1, 1):
            hook = [F, (F[0] + ux * 3.2 * s + nx * sd * 2.2 * s, F[1] + uy * 3.2 * s + ny * sd * 2.2 * s),
                    (F[0] + ux * 5.6 * s + nx * sd * 1.4 * s, F[1] + uy * 5.6 * s + ny * sd * 1.4 * s),
                    (F[0] + ux * 6.4 * s - nx * sd * 0.2 * s, F[1] + uy * 6.4 * s - ny * sd * 0.2 * s)]
            ops.append(("line", hook, 1.8 * s, (0.0, 0.0, 0.0, _q(0.8 * a))))
            ops.append(("line", hook, 1.1 * s, dark + (_q(a),)))
            ops.append(("line", hook[1:3], 0.5 * s, (1.0, 1.0, 1.0, _q(0.6 * a))))
        ops.append(("radial_ellipse", F[0], F[1], 7 * s, 7 * s, 0.0, ((0.0, self.P["glow"] + (_q(0.5 * a),)), (1.0, self.P["glow"] + (0.0,)))))
        keep(F[0], F[1], 8 * s)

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
        fz = _freak(self, geo, 0.0 if dt >= 1.0 else dt)           # crazy moment: hackles up, eyes blaze, rings of light
        hair_k = 1.0 + 0.7 * fz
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
        # ---- legs under the body; a working leg (a hand) glows along its length and shows its claws
        for i, pts in enumerate(paths):
            if not tds[i].get("over"):
                wk = min(1.0, tds[i].get("work", 0.0) * 1.4)
                if wk > 0.03:
                    ops.append(("line", pts, Bd["legw"][1] * s + 7 * s, glow + (_q(0.22 * wk),)))
                    ops.append(("line", pts, Bd["legw"][1] * s + 3 * s, glow + (_q(0.30 * wk),)))
                self._leg(ops, pts, Bd["legw"], s, tds[i].get("lift", 0.0), keep)
                if wk > 0.03:
                    self._claws(ops, pts, s, wk, keep)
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
            self._hairs(ops, ax_, ay_, arx, ary, ang, fwd, s, fn, length=Bd["hair"] * hair_k)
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
            self._hairs(ops, ccx, ccy, crx, cry, ang, fwd, s, fn, n_rim=40, length=Bd["hair"] * 0.8 * hair_k)
        self._spec(ops, ccx, ccy, crx, cry, ang, P["gloss"])
        keep(ccx, ccy, max(crx, cry) * 1.3)
        # ---- face
        self._face(ops, geo, ccx, ccy, crx, cry, ang, s, keep)
        if fz > 0.02:
            ex, ey = ccx + fwd[0] * crx * 0.55, ccy + fwd[1] * crx * 0.55
            ops.append(("radial_ellipse", ex, ey, crx * 1.1, crx * 1.1, 0.0, ((0.0, glow + (_q(0.7 * fz),)), (1.0, glow + (0.0,)))))
            keep(ex, ey, crx * 1.1)
            _rage_ops(ops, ax_, ay_, max(arx, ary) * 1.2, glow, fz, t, s, keep)
        # ---- legs that reach over the body (scratching itself)
        for i, pts in enumerate(paths):
            if tds[i].get("over"):
                self._leg(ops, pts, Bd["legw"], s, tds[i].get("lift", 0.0), keep)
        self.fx.draw(ops, geo, glow, keep, shadow=False)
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
        self.fx = HandFX("drops")
        self.cracks = _crack_paths(17, 6, 0.0, -0.12, 0.92)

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
        fz = _freak(self, geo, dt)                                 # crazy moment: it shakes, cracks of light run over it
        tilt = self.lean + 0.08 * hap * math.sin(t * 10.0) + 0.22 * conf + 0.07 * fz * math.sin(t * 33.0)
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
        if fz > 0.02:                                              # ... and the eye holes burn
            red = P["under"]
            _crack_ops(ops, self.cracks, lambda u, v: M(u * W, v * H), min(1.0, fz * 1.6), red, s, fz)
            for sd in (-1, 1):
                ex, ey = M(sd * 0.38 * W, -0.12 * H)
                ops.append(("radial_ellipse", ex, ey, 0.42 * W, 0.30 * H, tilt, ((0.0, (1.0, 1.0, 1.0, _q(0.9 * fz))), (0.3, red + (_q(0.85 * fz),)), (1.0, red + (0.0,)))))
                keep(ex, ey, 0.42 * W)
        for td in geo["tendrils"]:
            if td.get("over"):
                sc._tendril_ops(ops, td, s, t, lx, ly)
        for td in geo["tendrils"]:                                 # ink hands, in the mask's colour
            a = min(1.0, td.get("work", 0.0) * 1.4)
            if a > 0.03:
                ink_hand(ops, td, s, a, keep, rim=P["glow"])
        self.fx.draw(ops, geo, P["glow"], keep, shadow=False)
        glyph_ops(ops, geo, P["glow"], keep)
        ops.extend(sc.soul_ops(geo))                # work sucked into the creature + its stack (bbox: geometry())
        bb = geo.get("bbox")
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))
        geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return ops


# ============================================================ aura skins ==
# The power-aura concepts.  None of them has legs: the sim's legs still walk, click, type and
# scroll, but only the working ones are drawn - as an arm, a beam, a ribbon...  Shared machinery:

def _clamp(v, a, b):
    return a if v < a else b if v > b else v


def _sstep(x):
    x = _clamp(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


# The crazy moment ("blázen"): every skin has one of its own - the yellow ball tears its smile
# open into a mouth full of teeth, the eclipse opens an eye, the cube robot flies apart into eight
# blocks...  It comes when a task is done (the face turns happy) and now and then on its own when
# the creature idles.  A few seconds, eased in and out; nothing else of the skin changes.
FREAK_LEN = 3.4                # s
FREAK_GAP = (22.0, 38.0)       # s between the ones it does on its own
FREAK_FIRST = (8.0, 14.0)      # s after it appears


def _freak(obj, geo, dt):
    """0..1, how far into its crazy moment the skin is; keeps its state on obj (fz_*).
    obj.fz_u is the time into the moment (None outside it)."""
    t = geo["t"]
    face = geo.get("face") or {}
    hap, sleep = face.get("happy", 0.0), face.get("sleep", 0.0)
    if getattr(obj, "fz_next", None) is None or t < obj.fz_last:  # first frame, or a new sim clock
        obj.fz_rng = _rng(sum(map(ord, getattr(obj, "name", "") or "")) + 7)
        obj.fz_next = t + FREAK_FIRST[0] + (FREAK_FIRST[1] - FREAK_FIRST[0]) * obj.fz_rng()
        obj.fz_u, obj.fz_hap = None, hap
    obj.fz_last = t
    if obj.fz_u is None:
        busy = any(td.get("work", 0.0) > 0.02 for td in geo["tendrils"])
        if (hap > 0.5 and obj.fz_hap <= 0.5) or (t >= obj.fz_next and not busy and sleep < 0.3):
            obj.fz_u = 0.0
            obj.fz_next = t + FREAK_GAP[0] + (FREAK_GAP[1] - FREAK_GAP[0]) * obj.fz_rng()
        elif t >= obj.fz_next:
            obj.fz_next = t + 4.0                                  # busy or asleep: a bit later
    else:
        obj.fz_u += dt
        if obj.fz_u >= FREAK_LEN:
            obj.fz_u = None
    obj.fz_hap = hap
    u = obj.fz_u
    obj.fz = 0.0 if u is None else _sstep(u / 0.45) * _sstep((FREAK_LEN - u) / 0.9)
    return obj.fz


def _crack_paths(seed, n, x0=0.0, y0=0.0, reach=1.0):
    """n jagged cracks running out from (x0, y0) in unit coordinates (radius ~reach)."""
    r = _rng(seed)
    paths = []
    for i in range(n):
        a = TAU * (i + 0.6 * r()) / n
        pts = [(x0, y0)]
        for j in range(1, 7):
            a2 = a + 0.45 * (r() - 0.5)
            rr = reach * (j / 6) * (0.9 + 0.2 * r())
            u, v = x0 + math.cos(a2) * rr, y0 + math.sin(a2) * rr
            k = math.hypot(u, v)
            if k > reach:
                u, v = u * reach / k, v * reach / k
            pts.append((u, v))
        paths.append(pts)
    return paths


def _crack_ops(ops, paths, to_xy, p, col, s, a):
    """The cracks grown to p (0..1): a dark split with light coming through it."""
    for pts in paths:
        m = p * (len(pts) - 1)
        j = int(m)
        seg = pts[:j + 1]
        if j < len(pts) - 1 and m > j:
            (u0, v0), (u1, v1) = pts[j], pts[j + 1]
            seg = seg + [(u0 + (u1 - u0) * (m - j), v0 + (v1 - v0) * (m - j))]
        if len(seg) < 2:
            continue
        xy = [to_xy(u, v) for u, v in seg]
        ops.append(("line", xy, 4.0 * s, col + (_q(0.3 * a),)))
        ops.append(("line", xy, 2.0 * s, (0.0, 0.0, 0.0, _q(0.75 * a))))
        ops.append(("line", xy, 1.0 * s, _mix(col, (1.0, 1.0, 1.0), 0.45) + (_q(a),)))


def _rage_ops(ops, x, y, r, col, f, t, s, keep):
    """Rings of light pulsing out of a raging creature."""
    for q in range(3):
        pr = (t * 1.7 + q / 3) % 1.0
        rr = r + 48 * s * pr
        ops.append(("ring", x, y, rr, (3.0 - 1.8 * pr) * s, col + (_q(0.8 * f * (1 - pr)),)))
    keep(x, y, r + 50 * s)


# ============================================================= hands & fx ==
# What every skin's "hands" (the legs that click, type and scroll) get on top of their own look:
# a flash and sparks (or ink droplets) where a tap lands, a motion trail behind a working tip that
# moves, and - for the skins that do not draw one - the tip's shadow on the screen.

def _tip_dir(td):
    """Unit direction in which a working tip points (along the end of its centre line)."""
    c = td["center"]
    a, b = c[max(0, len(c) - 4)], c[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-6 else (1.0, 0.0)


class HandFX:
    TRAIL = 0.16           # s of motion trail behind a working tip
    FLASH = 0.14           # s the flash of a tap lasts

    def __init__(self, style="spark"):
        self.style = style            # "spark": hot streaks, "drops": ink droplets
        self.hist = {}                # leg index -> [(t, x, y), ...]

    def draw(self, ops, geo, col, keep, shadow=True, trail_w=4.0, ink=(0.03, 0.042, 0.044)):
        s, t = geo["size"], geo["t"]
        hot = _mix(col, (1.0, 1.0, 1.0), 0.55)
        lx, ly = _norm_light()
        for rp in geo.get("ripples", ()):                          # taps: flash + sparks / droplets
            x, y, age = rp[0], rp[1], rp[2]
            k = max(0.45, rp[3] if len(rp) > 3 else 1.0)
            p = age / sc.RIPPLE_LIFE
            if not 0.0 <= p <= 1.0:
                continue
            if age < self.FLASH:
                f = 1.0 - age / self.FLASH
                r = (8.0 + 24.0 * (1.0 - f)) * s * k
                ops.append(("radial_ellipse", x, y, r, r, 0.0,
                            ((0.0, (1.0, 1.0, 1.0, _q(0.85 * f))), (0.35, col + (_q(0.5 * f),)), (1.0, col + (0.0,)))))
                keep(x, y, r)
            ph = (math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % TAU
            d = (5.0 + 30.0 * (1.0 - (1.0 - p) ** 2)) * s * k
            fade = (1.0 - p) ** 1.4
            n = 7 if k > 0.5 else 5
            if self.style == "drops":
                drops, glints = [], []
                for j in range(n):
                    a = ph + TAU * j / n
                    dj = d * (0.75 + 0.5 * ((j * 0.618) % 1.0))
                    px = x + math.cos(a) * dj
                    py = y + math.sin(a) * dj - 9.0 * s * k * math.sin(math.pi * min(1.0, p * 1.3))
                    rr = (2.4 - 1.4 * p) * s * k
                    drops.append(_ell_pts(px, py, rr * 1.15, rr, a, 8))
                    glints.append(_ell_pts(px + lx * rr * 0.35, py + ly * rr * 0.35, rr * 0.3, rr * 0.3, 0.0, 6))
                ops.append(("polys", drops, ink + (_q(0.95 * fade),)))
                ops.append(("polys", glints, (1.0, 1.0, 1.0, _q(0.7 * fade))))
            else:
                streaks = []
                L = 7.0 * s * (1.0 - p) * k
                for j in range(n):
                    a = ph + TAU * j / n
                    c, sn = math.cos(a), math.sin(a)
                    streaks.append(_quad((x + c * (d - L), y + sn * (d - L)), (x + c * d, y + sn * d), 0.6 * s, max(0.4 * s, 2.0 * s * (1 - p))))
                ops.append(("polys", streaks, hot + (_q(0.9 * fade),)))
            keep(x, y, d + 12 * s)
        live = set()
        for i, td in enumerate(geo["tendrils"]):                   # trails and shadows of working tips
            w = td.get("work", 0.0)
            if w < 0.08:
                continue
            live.add(i)
            tx, ty = td["tip"]
            h = self.hist.setdefault(i, [])
            if not h or h[-1][0] < t:
                h.append((t, tx, ty))
            while h and t - h[0][0] > self.TRAIL:
                h.pop(0)
            for j in range(len(h) - 1):
                (t0, x0, y0), (x1, y1) = h[j], h[j + 1][1:]
                if math.hypot(x1 - x0, y1 - y0) < 0.8 * s:
                    continue
                f = 1.0 - (t - t0) / self.TRAIL
                ops.append(("line", [(x0, y0), (x1, y1)], trail_w * s * (0.35 + 0.65 * f), col + (_q(0.45 * f * w),)))
                keep(x0, y0, trail_w * s)
            if shadow:
                z = td.get("lift", 0.0)
                a = 0.32 * w * _clamp(1.0 - z / (50.0 * s), 0.0, 1.0)
                if a > 0.01:
                    sx, sy = tx + SV[0] * z, ty + SV[1] * z
                    r = (4.5 + 0.12 * z) * s
                    ops.append(("radial_ellipse", sx, sy, r, r * 0.8, 0.0, ((0.0, (0.0, 0.0, 0.0, _q(a))), (1.0, (0.0, 0.0, 0.0, 0.0)))))
                    keep(sx, sy, r)
        for i in list(self.hist):
            if i not in live:
                del self.hist[i]


def ink_hand(ops, td, s, a, keep, body=(0.03, 0.042, 0.044), rim=(0.30, 0.95, 0.75)):
    """An ink tendril's working tip splays into three glossy fingers; they spread when it presses."""
    tx, ty = td["tip"]
    ux, uy = _tip_dir(td)
    z = td.get("lift", 0.0)
    press = a * _clamp(1.0 - z / (18.0 * s), 0.0, 1.0)
    spread = 0.38 + 0.42 * press
    lx, ly = _norm_light()
    outl, fill, glint = [], [], []
    base = (tx - ux * 2.5 * s, ty - uy * 2.5 * s)
    for k in (-1, 0, 1):
        c, sn = math.cos(k * spread), math.sin(k * spread)
        dx, dy = ux * c - uy * sn, ux * sn + uy * c
        L = (7.0 + 2.5 * (k == 0)) * s * (0.55 + 0.45 * a)
        tip = (tx + dx * L, ty + dy * L)
        outl.append(_quad(base, tip, 5.4 * s, 2.6 * s))
        outl.append(_ell_pts(tip[0], tip[1], 1.4 * s, 1.4 * s, 0.0, 8))
        fill.append(_quad(base, tip, 3.8 * s, 1.4 * s))
        fill.append(_ell_pts(tip[0], tip[1], 0.8 * s, 0.8 * s, 0.0, 8))
        glint.append(_quad((base[0] + lx * 0.9 * s, base[1] + ly * 0.9 * s), (tip[0] + lx * 0.5 * s, tip[1] + ly * 0.5 * s), 1.0 * s, 0.4 * s))
        keep(tip[0], tip[1], 3 * s)
    ops.append(("polys", outl, (0.0, 0.0, 0.0, _q(0.85 * a))))
    ops.append(("polys", fill, body + (_q(a),)))
    ops.append(("polys", glint, (1.0, 1.0, 1.0, _q(0.45 * a))))
    ops.append(("radial_ellipse", tx, ty, 9 * s, 9 * s, 0.0, ((0.0, rim + (_q(0.35 * press),)), (1.0, rim + (0.0,)))))
    keep(tx, ty, 10 * s)


def open_hand(ops, x, y, ux, uy, size, col, a, keep, side=1.0):
    """A small hand whose fingertips touch (x, y), fingers pointing along (ux, uy): palm, four
    fingers and a thumb; side flips which way the thumb points."""
    tx, ty = x, y
    x, y = x - ux * size * 0.85, y - uy * size * 0.85
    nx, ny = -uy * side, ux * side
    dk = _mix(col, (0.0, 0.0, 0.0), 0.55)
    hi = _mix(col, (1.0, 1.0, 1.0), 0.55)
    lx, ly = _norm_light()
    px, py = x - ux * size * 0.35, y - uy * size * 0.35
    out, fill = [], []
    out.append(_ell_pts(px, py, size * 0.62, size * 0.55, math.atan2(uy, ux), 14))
    fill.append(_ell_pts(px, py, size * 0.52, size * 0.45, math.atan2(uy, ux), 14))
    for k in (-1.5, -0.5, 0.5, 1.5):
        b = (px + ux * size * 0.30 - nx * k * size * 0.22, py + uy * size * 0.30 - ny * k * size * 0.22)
        L = size * (0.95 - 0.12 * abs(k))
        e = (b[0] + (ux - nx * k * 0.12) * L, b[1] + (uy - ny * k * 0.12) * L)
        out.append(_quad(b, e, size * 0.30, size * 0.22))
        fill.append(_quad(b, e, size * 0.20, size * 0.13))
    tb = (px + nx * size * 0.35, py + ny * size * 0.35)                # thumb
    te = (tb[0] + (nx * 0.8 + ux * 0.6) * size * 0.6, tb[1] + (ny * 0.8 + uy * 0.6) * size * 0.6)
    out.append(_quad(tb, te, size * 0.34, size * 0.26))
    fill.append(_quad(tb, te, size * 0.24, size * 0.16))
    ops.append(("polys", out, dk + (_q(a),)))
    ops.append(("polys", fill, col + (_q(a),)))
    ops.append(("ellipse", px + lx * size * 0.2, py + ly * size * 0.2, size * 0.22, size * 0.11, math.atan2(ly, lx) + math.pi / 2,
                hi + (_q(0.7 * a),)))
    keep(x, y, size * 1.6)
    keep(tx, ty, size * 0.5)


def glove(ops, x, y, ux, uy, size, col, a, keep, side=1.0, press=0.0):
    """A cartoon glove whose fingertips touch (x, y), pointing along (ux, uy): palm, a block of
    three fingers with two creases, a thumb toward `side` and a rolled cuff; it squashes as it presses."""
    nx, ny = -uy * side, ux * side
    ang = math.atan2(uy, ux)
    dk = _mix(col, (0.0, 0.0, 0.0), 0.72)
    lx, ly = _norm_light()
    f = 1.0 - 0.22 * press                                             # fingers squash against the screen

    def at(u, n):
        return (x + ux * u * size + nx * n * size, y + uy * u * size + ny * n * size)
    shapes = [(at(-0.62, 0.0), 0.40, 0.40, ang),                     # palm
              (at(-0.28 * f, 0.0), 0.28 * f, 0.38 + 0.04 * press, ang),  # fingers
              (at(-0.55, 0.36), 0.24, 0.13, ang + 1.0 * side),          # thumb
              (at(-1.04, 0.0), 0.12, 0.38, ang)]                         # cuff
    ol = 0.075 * size
    ops.append(("polys", [_ell_pts(c[0], c[1], rx * size + ol, ry * size + ol, an, 18) for c, rx, ry, an in shapes], dk + (_q(a),)))
    ops.append(("polys", [_ell_pts(c[0], c[1], rx * size, ry * size, an, 18) for c, rx, ry, an in shapes[:3]], col + (_q(a),)))
    c, rx, ry, an = shapes[3]
    ops.append(("poly", _ell_pts(c[0], c[1], rx * size, ry * size, an, 18), _mix(col, (0.0, 0.0, 0.0), 0.12) + (_q(a),)))
    for k in (-0.13, 0.13):                                             # finger creases
        ops.append(("line", [at(-0.40 * f, k), at(-0.12 * f, k * 1.1)], 0.055 * size, dk + (_q(0.8 * a),)))
    hx, hy = at(-0.70, -0.12)
    ops.append(("ellipse", hx + lx * 0.12 * size, hy + ly * 0.12 * size, 0.16 * size, 0.08 * size, ang + 0.6, (1.0, 1.0, 1.0, _q(0.8 * a))))
    keep(*at(-0.6, 0.0), 0.75 * size)
    keep(*at(-1.04, 0.0), 0.5 * size)
    keep(x, y, 0.2 * size)


def _trim_end(pts, cut):
    """The polyline without its last `cut` of length (for arms that end inside a hand)."""
    out = list(pts)
    while len(out) > 2 and cut > 0:
        (x0, y0), (x1, y1) = out[-2], out[-1]
        L = math.hypot(x1 - x0, y1 - y0)
        if L > cut:
            k = (L - cut) / L
            out[-1] = (x0 + (x1 - x0) * k, y0 + (y1 - y0) * k)
            return out
        cut -= L
        out.pop()
    return out


def _thumb_side(ux, uy, x, y, cx, cy):
    """open_hand side so that the thumb points back toward the body at (cx, cy)."""
    return 1.0 if (-uy * (cx - x) + ux * (cy - y)) >= 0 else -1.0


class Liquid:
    """The ink spider (spider_core.paint_ops) with visible hands: working tendrils splay into three
    glossy ink fingers, taps splash ink droplets, a moving working tip leaves a trail."""

    def __init__(self):
        self.fx = HandFX("drops")
        self.t = None
        self.cracks = _crack_paths(11, 7, 0.0, 0.0, 0.85)

    def __call__(self, geo):
        ops = sc.paint_ops(geo)
        s, t = geo["size"], geo["t"]
        xs, ys = [], []

        def keep(px, py, r=0.0):
            xs.extend((px - r, px + r))
            ys.extend((py - r, py + r))
        rim = sc.PALETTE["ripple"]
        dt = 0.0 if self.t is None else _clamp(t - self.t, 0.0, 0.1)
        self.t = t
        f = _freak(self, geo, dt)                                  # crazy moment: the ink boils with light
        if f > 0.02:
            ce = geo["core_ellipse"]
            ca, sa = math.cos(ce["angle"]), math.sin(ce["angle"])
            rx, ry = ce["rx"], ce["ry"]
            _crack_ops(ops, self.cracks, lambda u, v: (ce["x"] + u * rx * ca - v * ry * sa, ce["y"] + u * rx * sa + v * ry * ca),
                       min(1.0, f * 1.6), rim, s, f)
            for (ex, ey, er, _k) in geo.get("eyes") or ():
                ops.append(("radial_ellipse", ex, ey, er * 3.2, er * 3.2, 0.0, ((0.0, (1.0, 1.0, 1.0, _q(0.95 * f))), (0.3, rim + (_q(0.8 * f),)), (1.0, rim + (0.0,)))))
                keep(ex, ey, er * 3.2)
            _rage_ops(ops, ce["x"], ce["y"], max(rx, ry) * 1.1, rim, f, t, s, keep)
        for td in geo["tendrils"]:
            a = min(1.0, td.get("work", 0.0) * 1.4)
            if a > 0.03:
                ink_hand(ops, td, s, a, keep, rim=rim)
        self.fx.draw(ops, geo, rim, keep, shadow=False)
        bb = geo.get("bbox")
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))
        if xs:
            geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return ops


class _Aura:
    """Base of the leg-less skins: palette by name, motion state, dirty-rect bookkeeping."""
    PALETTES = {}

    def __init__(self, name=None):
        base = next(iter(self.PALETTES))
        self.name = name if name in self.PALETTES else base
        self.P = self.PALETTES[self.name]
        self.t = None
        self.px = self.py = None
        self.speed = 0.0               # px/s, eased
        self.dist = 0.0                # px walked so far
        self.dt = 0.0
        self.fx = HandFX("spark")

    def begin(self, geo):
        t = geo["t"]
        b = geo["body"]
        x, y = b["x"], b["y"]
        dt = 0.0 if self.t is None else _clamp(t - self.t, 0.0, 0.1)
        if self.px is not None and dt > 0:
            d = math.hypot(x - self.px, y - self.py)
            self.speed += (d / dt - self.speed) * min(1.0, dt * 10.0)
            self.dist += d
        self.t, self.px, self.py, self.dt = t, x, y, dt
        self.ops, self.xs, self.ys = [], [], []
        _freak(self, geo, dt)
        return self.ops

    def keep(self, px, py, r=0.0):
        self.xs.extend((px - r, px + r))
        self.ys.extend((py - r, py + r))

    def finish(self, geo, col):
        ops = self.ops
        self.fx.draw(ops, geo, col, self.keep)
        glyph_ops(ops, geo, col, self.keep)
        ops.extend(sc.soul_ops(geo))                # work sucked into the creature + its stack (bbox: geometry())
        bb = geo.get("bbox")
        if bb:
            self.xs.extend((bb[0], bb[2]))
            self.ys.extend((bb[1], bb[3]))
        geo["bbox"] = (min(self.xs), min(self.ys), max(self.xs), max(self.ys))
        return ops

    def working(self, geo, over=False):
        """(index, tendril, amount 0..1) of the legs that work (click, type, scroll) - or scratch, with over."""
        out = []
        for i, td in enumerate(geo["tendrils"]):
            w = td.get("work", 0.0)
            if over and td.get("over"):
                w = max(w, 1.0)
            if w > 0.02:
                out.append((i, td, min(1.0, w * 1.4)))
        return out

    @staticmethod
    def press(td, s):
        """0..1, how hard a working tip presses (1 when it touches the screen)."""
        return _clamp(1.0 - td.get("lift", 0.0) / (18.0 * s), 0.0, 1.0)

    def tip_glow(self, x, y, col, a, s):
        self.ops.append(("radial_ellipse", x, y, 14 * s, 14 * s, 0.0, ((0.0, col + (_q(0.55 * a),)), (1.0, col + (0.0,)))))
        self.keep(x, y, 15 * s)

    def shadow(self, x, y, rx, ry, ang, a):
        a = _q(a)
        self.ops.append(("radial_ellipse", x, y, rx, ry, ang,
                         ((0.0, (0.0, 0.0, 0.0, a)), (0.5, (0.0, 0.0, 0.0, _q(a * 0.5))), (1.0, (0.0, 0.0, 0.0, 0.0)))))
        self.keep(x, y, max(rx, ry))

    def ball(self, x, y, rx, ry, col, gloss=0.8, rim=True):
        """A lit glossy sphere (ellipse when squashed)."""
        lx, ly = _norm_light()
        R = (rx + ry) * 0.5
        pts = _ell_pts(x, y, rx, ry, 0.0, 44)
        if rim:
            self.ops.append(("poly", _ell_pts(x, y, rx + 1.2 * R / 30, ry + 1.2 * R / 30, 0.0, 44), _mix(col, (0.0, 0.0, 0.0), 0.7) + (0.7,)))
        hi = _mix(col, (1.0, 1.0, 1.0), 0.45)
        dk = _mix(col, (0.0, 0.0, 0.0), 0.55)
        self.ops.append(("radial", pts, (x + lx * R * 0.40, y + ly * R * 0.40, 0.0), (x + lx * R * 0.08, y + ly * R * 0.08, R * 1.18),
                         ((0.0, hi + (1.0,)), (0.32, col + (1.0,)), (0.80, _mix(col, dk, 0.55) + (1.0,)), (1.0, dk + (1.0,)))))
        # bounced light from the ground on the shadow side, then the speculars
        self.ops.append(("radial_ellipse", x - lx * R * 0.55, y - ly * R * 0.55, R * 0.55, R * 0.30, math.atan2(-lx, ly) + math.pi / 2,
                         ((0.0, _mix(col, (1.0, 1.0, 1.0), 0.3) + (_q(0.22 * gloss),)), (1.0, col + (0.0,)))))
        hx, hy = x + lx * R * 0.45, y + ly * R * 0.45
        self.ops.append(("radial_ellipse", hx, hy, R * 0.46, R * 0.30, math.atan2(ly, lx) + math.pi / 2,
                         ((0.0, (1.0, 1.0, 1.0, _q(0.55 * gloss))), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        self.ops.append(("ellipse", hx - lx * R * 0.05, hy - ly * R * 0.05, R * 0.16, R * 0.08, math.atan2(ly, lx) + math.pi / 2,
                         (1.0, 1.0, 1.0, _q(0.9 * gloss))))
        self.keep(x, y, max(rx, ry) + 2)
        return pts


# ----------------------------------------------------------------- sunny --
# A glossy yellow ball with tall black eyes and a thin smile that now and then widens more than
# it should.  Hops when it walks; the working legs become thin black arms with round hands.

SUNNY_PALETTES = {
    "sunny":          {"body": (1.0, 0.78, 0.04), "face": (0.043, 0.043, 0.043), "glow": (1.0, 0.82, 0.23), "emit": False},
    "sunny-pale":     {"body": (0.957, 0.918, 0.816), "face": (0.043, 0.043, 0.043), "glow": (1.0, 0.91, 0.63), "emit": False},
    "sunny-terminal": {"body": (0.055, 0.063, 0.055), "face": (0.24, 1.0, 0.54), "glow": (0.24, 1.0, 0.54), "emit": True},
    "sunny-blood":    {"body": (0.78, 0.094, 0.133), "face": (0.043, 0.043, 0.043), "glow": (1.0, 0.23, 0.23), "emit": False},
}
SUNNY_R = 32.0                 # px at size 1
SUNNY_HOP = 46.0               # px walked per hop
SMILE_EVERY = 11.0             # s: the smile widens a little too much between 6 and 9 s of every cycle


class Sunny(_Aura):
    PALETTES = SUNNY_PALETTES

    def __init__(self, name="sunny"):
        super().__init__(name)
        self.hop_ph = 0.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        cx, cy = ce["x"], ce["y"]
        R = SUNNY_R * s
        mv = _clamp(self.speed / (120 * s), 0.0, 1.0)
        if self.dt > 0:
            self.hop_ph += min(self.speed * self.dt, 40 * s) / (SUNNY_HOP * s)
        arc = abs(math.sin(math.pi * self.hop_ph))
        hop = arc * 13 * s * mv + 1.5 * s * math.sin(t * 2.2) * (1 - mv) * (1 - sleep)
        contact = (1.0 - arc) ** 6 * mv
        sy = (1.0 - 0.14 * contact) * (1.0 - 0.07 * sleep)
        sx = 1.0 + 0.10 * contact + 0.04 * sleep
        bx, by = cx, cy - hop * 0.9 + R * (1 - sy)
        f = self.fz                                                # crazy moment: it trembles and tears its smile open
        bx += math.sin(t * 47.0) * 0.9 * s * f
        by += math.sin(t * 53.0 + 1.0) * 0.6 * s * f
        z = R + hop
        ground_ops(ops, geo, P["glow"], self.keep)
        self.shadow(cx + SV[0] * z, cy + SV[1] * z, R * 1.15 * (1 + hop / (90 * s)), R * 1.0 * (1 + hop / (90 * s)), 0.0,
                    0.30 * (1 - hop / (60 * s)))
        # arms: the working legs' centre lines, black rubber hoses ending in white cartoon gloves
        fc = P["face"]
        lx, ly = _norm_light()
        gloves = []
        for i, td, a in self.working(geo):
            pts = td["center"]
            n = len(pts)
            arm = [(x, y - hop * 0.9 * (1 - j / (n - 1)) ** 2) for j, (x, y) in enumerate(pts)]
            sh = td["shadow"]
            ops.append(("line", sh, 3.4 * s, (0.0, 0.0, 0.0, _q(0.16 * a))))
            hose = _trim_end(arm, 12.0 * s)                         # it ends in the glove's cuff
            ops.append(("line", hose, 4.8 * s, (0.0, 0.0, 0.0, _q(0.45 * a))))    # rubber-hose arm with a shine
            ops.append(("line", hose, 3.4 * s, fc + (_q(a),)))
            ops.append(("line", [(x + lx * 0.6 * s, y + ly * 0.6 * s) for (x, y) in hose[1:-1]], 0.8 * s,
                        _mix(fc, (1.0, 1.0, 1.0), 0.45) + (_q(0.35 * a),)))
            hx, hy = arm[-1]
            if P["emit"]:
                self.tip_glow(hx, hy, P["glow"], a * 0.8, s)
            gloves.append((hx, hy, _tip_dir({"center": arm}), self.press(td, s) * a, a))
            for (x, y) in arm[::3] + sh[::3]:
                self.keep(x, y, 5 * s)
        for hx, hy, (ux, uy), pz, a in gloves:                   # over every arm, so two typing arms never cross a glove
            ops.append(("radial_ellipse", hx, hy, 7.5 * s, 5.5 * s, 0.0,                # where the glove meets the screen
                        ((0.0, (0.0, 0.0, 0.0, _q((0.10 + 0.20 * pz) * a))), (1.0, (0.0, 0.0, 0.0, 0.0)))))
            self.keep(hx, hy, 8 * s)
            glove(ops, hx, hy, ux, uy, 12.5 * s, (0.97, 0.96, 0.93), a, self.keep,
                  side=_thumb_side(ux, uy, hx, hy, cx, cy), press=pz)
        self.ball(bx, by, R * sx, R * sy, P["body"], gloss=0.9 if not P["emit"] else 0.5)
        # face: always toward the viewer, drifting toward where it looks
        lu, lv = geo.get("look", (0.0, 0.0))
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        fx, fy = bx + lu * 4.5 * s, by + lv * 3.5 * s + 1.0 * s
        p = t % SMILE_EVERY
        grin = (math.sin(math.pi * (p - 6.0) / 3.0) if 6.0 < p < 9.0 else 0.0) * (1 - sleep) * (1 - conf)
        for sd in (-1, 1):
            ex, ey = fx + sd * 8.6 * s * sx * (1.0 + 0.12 * f), fy - 5.5 * s - 1.5 * s * f
            k = blink * ((1.0 - 0.45 * conf) if sd < 0 else 1.0) * (1.0 - 0.25 * hap * (1 - f))
            ry = 7.4 * s * max(0.08, k) * (1.0 - 0.3 * f)
            if P["emit"]:
                ops.append(("radial_ellipse", ex, ey, 9 * s, 12 * s, 0.0, ((0.0, P["glow"] + (_q(0.5 * (1 - sleep)),)), (1.0, P["glow"] + (0.0,)))))
            ops.append(("ellipse", ex, ey, 3.3 * s * (1.0 - 0.45 * f), ry, 0.0, fc + (1.0,)))
            if k > 0.4 and not P["emit"]:
                ops.append(("circle", ex - 1.0 * s * (1 - f), ey - ry * 0.45 * (1 - f), 0.9 * s,
                            _mix((1.0, 1.0, 1.0), (1.0, 0.12, 0.08), f) + (_q(0.75 + 0.25 * f),)))
        w = 11.0 * s * (1.0 + 0.55 * grin + 0.25 * hap)
        cv = 3.8 * s * (1.0 + 0.9 * grin + 0.6 * hap) * (1.0 - 1.1 * conf)
        if f > 0.04:
            self.gape(fx, fy, 11.0 * s * (1.0 + 0.25 * hap) * (1.0 + 0.9 * f), 15.0 * s * f, cv * 0.6, f, s)
            return self.finish(geo, P["glow"])
        top, bot = [], []
        for j in range(21):
            u = -1.0 + 2.0 * j / 20
            x = fx + u * w
            y = fy + 8.0 * s + cv * (1.0 - u * u) - 2.0 * s * grin * u * u + 1.5 * s * conf * u
            th = (0.45 + 1.25 * math.sin(math.pi * (u + 1.0) / 2.0) ** 0.35) * s
            top.append((x, y - th * 0.5))
            bot.append((x, y + th * 0.5))
        ops.append(("poly", top + bot[::-1], fc + (1.0,)))
        if P["emit"]:
            ops.append(("line", top, 3.0 * s, P["glow"] + (0.25,)))
        return self.finish(geo, P["glow"])

    def gape(self, fx, fy, mw, gape, cv, f, s):
        """The smile torn open: a dark mouth from cheek to cheek with two rows of sharp teeth."""
        ops, P = self.ops, self.P
        fc = P["face"]

        def lip(u):
            x = fx + u * mw
            yt = fy + 7.0 * s + cv * (1.0 - u * u) - 6.0 * s * f * u ** 4
            return x, yt, yt + gape * max(0.0, 1.0 - u * u) ** 0.8
        top, bot = [], []
        for j in range(25):
            x, yt, yb = lip(-1.0 + 2.0 * j / 24)
            top.append((x, yt))
            bot.append((x, yb))
        mouth = top + bot[::-1]
        ops.append(("poly", mouth, ((0.16, 0.0, 0.02) if not P["emit"] else (0.0, 0.0, 0.0)) + (1.0,)))
        throat = P["glow"] if P["emit"] else (0.62, 0.04, 0.07)
        _x, yt, yb = lip(0.0)
        ops.append(("radial_ellipse", fx, yt + (yb - yt) * 0.62, mw * 0.55, (yb - yt) * 0.42 + 0.5 * s, 0.0,
                    ((0.0, throat + (_q((0.4 if P["emit"] else 0.75) * f),)), (1.0, throat + (0.0,)))))
        teeth = []
        n = 9
        for i in range(n):                                         # upper row, then the lower one between them
            for (u0, row) in ((-0.88 + 1.76 * i / n, 0), (-0.88 + 1.76 * (i + 0.5) / n, 1)):
                if row and i == n - 1:
                    continue
                u1, um = u0 + 1.76 / n, u0 + 0.88 / n
                xa, ta, ba = lip(u0)
                xb, tb, bb_ = lip(u1)
                xm, tm, bm = lip(um)
                L = min(5.5 * s, 0.46 * (bm - tm))
                teeth.append([(xa, ta), (xb, tb), (xm, tm + L)] if not row else [(xa, ba), (xb, bb_), (xm, bm - L)])
        tooth = fc if P["emit"] else (0.98, 0.96, 0.88)
        ops.append(("polys", teeth, tooth + (1.0,)))
        ops.append(("line", mouth + mouth[:1], 1.5 * s, fc + (1.0,)))
        self.keep(fx, yb, mw + 2 * s)


def _bez2(p0, p1, p2, n=16):
    out = []
    for j in range(n + 1):
        u = j / n
        a, b, c = (1 - u) ** 2, 2 * u * (1 - u), u * u
        out.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))
    return out


def _ribbon(pts, w0, w1, wave=0.0, ph=0.0):
    """Polygon around a polyline, width w0 -> w1, optionally waving sideways."""
    n = len(pts)
    left, right = [], []
    for j in range(n):
        a, b = pts[max(0, j - 1)], pts[min(n - 1, j + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1e-6
        nx, ny = -dy / L, dx / L
        u = j / (n - 1)
        w = (w0 + (w1 - w0) * u) * 0.5 * (1.0 + wave * math.sin(ph + u * 9.0))
        x, y = pts[j]
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]


def _beam(self, a, b, col, s, k, width=2.0):
    """A beam of light from a to b (glow + white-hot core)."""
    ops = self.ops
    ops.append(("line", [a, b], 9 * s, col + (_q(0.14 * k),)))
    ops.append(("line", [a, b], 4 * s, col + (_q(0.35 * k),)))
    ops.append(("line", [a, b], width * s, _mix(col, (1.0, 1.0, 1.0), 0.6) + (_q(0.9 * k),)))
    for p in (a, b):
        self.keep(p[0], p[1], 6 * s)


_Aura.beam = _beam


def _eye(ops, x, y, r, open_k, look, iris, sclera=(0.97, 0.96, 0.93), squash=1.0, ang=0.0):
    """An almond eye: white, coloured iris looking at `look` (u, v), black pupil, glint."""
    if open_k < 0.06:
        ops.append(("line", [(x - r, y), (x + r, y)], max(0.8, r * 0.18), (0.0, 0.0, 0.0, 0.8)))
        return
    ry = r * 0.62 * open_k * squash
    ops.append(("ellipse", x, y, r * 1.12, ry + r * 0.12, ang, (0.0, 0.0, 0.0, 0.85)))
    ops.append(("ellipse", x, y, r, ry, ang, sclera + (1.0,)))
    ix, iy = x + look[0] * r * 0.38, y + look[1] * ry * 0.35
    ir = min(r * 0.52, ry * 0.95)
    ops.append(("circle", ix, iy, ir, iris + (1.0,)))
    ops.append(("circle", ix, iy, ir * 0.48, (0.0, 0.0, 0.0, 1.0)))
    ops.append(("circle", ix - ir * 0.35, iy - ir * 0.35, ir * 0.22, (1.0, 1.0, 1.0, 0.9)))


# ----------------------------------------------------------------- ophan --
# A glowing core with one big eye inside three spinning rings full of eyes.  Levitates.  Every
# working leg is a beam of sight from the core; all the eyes blink at once.

OPHAN_PALETTES = {
    "ophan":        {"ring": (1.0, 0.81, 0.42), "iris": (0.16, 0.50, 1.0), "glow": (1.0, 0.71, 0.23), "metal": 1.0},
    "ophan-trigon": {"ring": (0.72, 1.0, 0.95), "iris": (0.48, 0.36, 1.0), "glow": (0.37, 0.95, 0.84), "metal": 1.0},
    "ophan-marble": {"ring": (0.93, 0.93, 0.92), "iris": (0.08, 0.08, 0.08), "glow": (0.81, 0.85, 0.91), "metal": 0.0},
    "ophan-blood":  {"ring": (0.75, 0.13, 0.16), "iris": (1.0, 0.82, 0.23), "glow": (1.0, 0.16, 0.16), "metal": 1.0},
}
OPHAN_RINGS = ((40.0, 0.9, (0.3, 0.0)), (33.0, -1.3, (1.25, 0.9)), (26.0, 1.7, (0.75, 2.1)))   # radius, spin, (tilt, yaw)


class Ophan(_Aura):
    PALETTES = OPHAN_PALETTES

    def __init__(self, name="ophan"):
        super().__init__(name)
        self.spin = [0.0, 0.0, 0.0]

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        lev = (22 + 4 * math.sin(t * 1.3)) * s * (1 - 0.5 * sleep)
        cx, cy = ce["x"], ce["y"] - lev
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        look = geo.get("look", (0.0, 0.0))
        f = self.fz                                                # crazy moment: it wakes up - the rings fly open and
        look = (look[0] * (1 - f), look[1] * (1 - f))              # spin up, every eye stares straight at you
        ground_ops(ops, geo, P["glow"], self.keep)
        self.shadow(ce["x"] + SV[0] * lev * 2, ce["y"] + SV[1] * lev * 2, 44 * s, 36 * s, 0.0, 0.22)
        # aura
        ops.append(("radial_ellipse", cx, cy, 70 * s, 70 * s, 0.0,
                    ((0.0, P["glow"] + (_q(0.35 + 0.2 * hap + 0.3 * f),)), (0.45, P["glow"] + (_q(0.12 + 0.15 * f),)), (1.0, P["glow"] + (0.0,)))))
        self.keep(cx, cy, 70 * s)
        if f > 0.02:                                               # spokes of light turning behind the rings
            spokes = []
            for m in range(16):
                a = t * 0.9 + m * TAU / 16
                L = (40 + 46 * f) * s * (0.75 + 0.25 * math.sin(t * 5 + m * 1.7))
                spokes.append([(cx + math.cos(a - 0.05) * 12 * s, cy + math.sin(a - 0.05) * 12 * s), (cx + math.cos(a) * L, cy + math.sin(a) * L),
                               (cx + math.cos(a + 0.05) * 12 * s, cy + math.sin(a + 0.05) * 12 * s)])
            ops.append(("polys", spokes, _mix(P["glow"], (1.0, 1.0, 1.0), 0.4) + (_q(0.35 * f),)))
            self.keep(cx, cy, 88 * s)
        busy = geo.get("glow", 0.5)
        rate = (0.5 + 1.8 * busy + 1.2 * hap) * (1 - 0.8 * sleep) * (1 + 0.8 * conf * math.sin(t * 7)) * (1 + 5.0 * f)
        back, front = [], []
        for k, (rr, sp, (tilt, yaw)) in enumerate(OPHAN_RINGS):
            self.spin[k] += sp * rate * self.dt
            R = rr * s * (1.0 + 0.24 * f * (1.0 + 0.3 * k))
            a1 = tilt + 0.35 * math.sin(t * 0.37 + k)                # ring plane: tilted, slowly precessing
            a2 = yaw + t * 0.21 * (1 if k % 2 else -1)
            u = (math.cos(a2), math.sin(a2), 0.0)
            v = (-math.sin(a2) * math.cos(a1), math.cos(a2) * math.cos(a1), math.sin(a1))
            pts = []
            for j in range(49):
                th = TAU * j / 48
                c, sn = math.cos(th), math.sin(th)
                pts.append((cx + R * (c * u[0] + sn * v[0]), cy + R * (c * u[1] + sn * v[1]), R * (c * u[2] + sn * v[2])))
            run, side = [pts[0]], pts[0][2] + pts[1][2] < 0              # split into back (z < 0) and front runs
            for j in range(1, 49):
                sd = pts[j - 1][2] + pts[j][2] < 0
                if sd != side:
                    (back if side else front).append((k, run, True))
                    run, side = [pts[j - 1]], sd
                run.append(pts[j])
            (back if side else front).append((k, run, True))
            nz = abs(math.cos(a1))
            for e in range(5 + k):
                th = self.spin[k] + TAU * e / (5 + k)
                c, sn = math.cos(th), math.sin(th)
                p = (cx + R * (c * u[0] + sn * v[0]), cy + R * (c * u[1] + sn * v[1]), R * (c * u[2] + sn * v[2]))
                (back if p[2] < 0 else front).append((k, p, None, 0.45 + 0.55 * nz))
            self.keep(cx, cy, R + 8 * s)
        rc = P["ring"]
        hi = _mix(rc, (1.0, 1.0, 1.0), 0.6)
        dk = _mix(rc, (0.0, 0.0, 0.0), 0.55 if P["metal"] else 0.25)

        def draw(items, front_side):
            for it in items:
                if it[2] is True:
                    k, run, _ = it
                    depth = 0.5 + 0.5 * sum(p[2] for p in run) / len(run) / (OPHAN_RINGS[k][0] * s)
                    col = _mix(dk, rc, 0.35 + 0.65 * depth)
                    line = [p[:2] for p in run]
                    ops.append(("line", line, 6.0 * s, (0.0, 0.0, 0.0, 0.5)))
                    ops.append(("line", line, 4.4 * s, col + (1.0,)))
                    ops.append(("line", [(x - 0.9 * s, y - 1.2 * s) for x, y in line], 1.1 * s, hi + (_q(0.35 + 0.45 * depth),)))
                else:
                    k, p, _n, vis = it
                    r = 4.6 * s * vis * (1.0 if front_side else 0.8)
                    ops.append(("circle", p[0], p[1], r * 1.35, dk + (1.0,)))
                    _eye(ops, p[0], p[1], r, blink * (1 - sleep), look, P["iris"], ang=0.0)
        draw(back, False)
        # the core and its eye
        g = P["glow"]
        ops.append(("radial_ellipse", cx, cy, 22 * s, 22 * s, 0.0,
                    ((0.0, (1.0, 1.0, 1.0, 1.0)), (0.35, _mix(g, (1.0, 1.0, 1.0), 0.5) + (1.0,)), (0.7, g + (0.85,)), (1.0, g + (0.0,)))))
        _eye(ops, cx, cy, 11 * s * (1 + 0.3 * f), blink * (1 - sleep) * (1 + 0.15 * hap), look,
             _mix(P["iris"], (0.9, 0.05, 0.05), 0.85 * f), squash=1.1 + 0.25 * f)
        draw(front, True)
        for i, td, a in self.working(geo):                         # beams of sight
            tx, ty = td["tip"]
            self.beam((cx, cy), (tx, ty), g, s, a)
            self.tip_glow(tx, ty, g, a, s)
            ang = math.atan2(ty - cy, tx - cx)
            for q in range(3):                                     # halos travel down the beam
                f = (t * 1.4 + q / 3) % 1.0
                px, py = cx + (tx - cx) * f, cy + (ty - cy) * f
                rr = (10.0 - 4.0 * f) * s
                halo = _ell_pts(px, py, rr * 0.32, rr, ang, 18)
                ops.append(("line", halo + halo[:1], 1.3 * s, _mix(g, (1.0, 1.0, 1.0), 0.4) + (_q(0.7 * a * math.sin(math.pi * f)),)))
                self.keep(px, py, rr)
            pz = self.press(td, s)
            ops.append(("circle", tx, ty, 8.0 * s, (0.0, 0.0, 0.0, _q(0.7 * a))))
            ops.append(("ring", tx, ty, 8.0 * s, 1.6 * s, _mix(g, (1.0, 1.0, 1.0), 0.5) + (_q(0.95 * a),)))
            _eye(ops, tx, ty, 6.2 * s, a * blink * (1 - sleep) * (1.0 - 0.45 * pz), look, P["iris"])
            self.keep(tx, ty, 10 * s)
        return self.finish(geo, g)


# ----------------------------------------------------------- singularity --
# A perfectly black sphere with a photon ring and a spinning accretion disk.  Work flows into it.

SINGULARITY_PALETTES = {
    "singularity":          {"disk": (1.0, 0.81, 0.60), "glow": (1.0, 0.71, 0.42)},
    "singularity-trigon":   {"disk": (0.37, 0.95, 0.84), "glow": (0.37, 0.95, 0.84)},
    "singularity-redshift": {"disk": (1.0, 0.35, 0.16), "glow": (1.0, 0.23, 0.10)},
    "singularity-violet":   {"disk": (0.71, 0.54, 1.0), "glow": (0.60, 0.42, 1.0)},
}


class Singularity(_Aura):
    PALETTES = SINGULARITY_PALETTES

    def __init__(self, name="singularity"):
        super().__init__(name)
        self.rot = 0.0
        self.flare = 0.0
        self.was_happy = 0.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        lev = (18 + 3 * math.sin(t * 0.9)) * s
        cx, cy = ce["x"], ce["y"] - lev
        if hap > 0.5 and self.was_happy <= 0.5:                    # a task is done: the disk flares once
            self.flare = 1.0
        self.was_happy = hap
        self.flare = max(0.0, self.flare - self.dt * 0.9)
        bright = (0.75 + 0.25 * geo.get("glow", 0.5) + 0.8 * self.flare) * (1 - 0.6 * sleep)
        bright *= 1.0 - 0.35 * conf * (0.5 + 0.5 * math.sin(t * 23))
        f = self.fz                                                # crazy moment: the disk spins up, jets fire from the poles
        bright *= 1.0 + 0.5 * f
        self.rot += self.dt * (1.2 + 1.5 * geo.get("glow", 0.5)) * (1.0 + 3.0 * f)
        d, g = P["disk"], P["glow"]
        ground_ops(ops, geo, g, self.keep)
        self.shadow(ce["x"] + SV[0] * lev * 2, ce["y"] + SV[1] * lev * 2, 40 * s, 30 * s, 0.0, 0.25)
        Rh = 19 * s * (1.0 + 0.12 * f)
        ops.append(("radial_ellipse", cx, cy, 78 * s, 60 * s, 0.0,
                    ((0.0, g + (_q(0.30 * bright),)), (0.5, g + (_q(0.10 * bright),)), (1.0, g + (0.0,)))))
        self.keep(cx, cy, 80 * s)
        # work streaming in: a spiral of matter from every working tip
        for i, td, a in self.working(geo):
            tx, ty = td["tip"]
            dx, dy = cx - tx, cy - ty
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
            pts = []
            for j in range(25):
                u = j / 24
                w = math.sin(math.pi * u) * min(40 * s, L * 0.25)
                pts.append((tx + dx * u ** 0.8 + nx * w, ty + dy * u ** 0.8 + ny * w))
            ops.append(("polys", [_ribbon(pts, 7 * s, 1.0 * s)], d + (_q(0.35 * a),)))
            for q in range(6):
                f = (t * 0.9 + q / 6) % 1.0
                px, py = pts[int(f * 24)]
                ops.append(("circle", px, py, (2.6 - 1.6 * f) * s, _mix(d, (1.0, 1.0, 1.0), 0.6) + (_q(a * (1 - f * 0.6)),)))
            self.tip_glow(tx, ty, d, a, s)
            pz = self.press(td, s)
            hot = _mix(d, (1.0, 1.0, 1.0), 0.45)
            deep = _mix(d, (0.0, 0.0, 0.0), 0.55)
            arms = []
            for m in range(4):                                     # a little whirlpool drinks at the tip
                arm = []
                for j in range(12):
                    u = j / 11
                    ang = t * 6.0 + m * TAU / 4 + u * 3.0
                    r = (14.0 - 10.0 * u) * s * (1.0 + 0.25 * pz)
                    arm.append((tx + math.cos(ang) * r, ty + math.sin(ang) * r * 0.72))
                arms.append(arm)
            for arm in arms:
                ops.append(("line", arm, 2.8 * s, deep + (_q(0.45 * a),)))
            for arm in arms:
                ops.append(("line", arm, 1.3 * s, hot + (_q(0.95 * a),)))
            ops.append(("circle", tx, ty, 4.6 * s, _mix(d, (1.0, 1.0, 1.0), 0.7) + (_q(0.95 * a),)))
            ops.append(("circle", tx, ty, 3.6 * s, (0.0, 0.0, 0.0, _q(a))))
            self.keep(tx, ty, 17 * s)
            for p in pts[::4]:
                self.keep(p[0], p[1], 5 * s)
        # accretion disk: streaks on a tilted ellipse; the back half, the lensed arc, the hole, the front half
        tilt = 0.28

        def disk(front):
            for k in range(7):
                r = (27 + 4.5 * k) * s
                a = _q((0.85 - 0.09 * k) * bright)
                seg = []
                for j in range(37):
                    th = math.pi * j / 36 + (0 if front else math.pi)
                    seg.append((cx + r * math.cos(th), cy + r * tilt * math.sin(th)))
                ops.append(("line", seg, 3.2 * s, _mix(d, g, k / 7) + (_q(a * 0.55),)))
                ph = self.rot * (1.6 - 0.12 * k) + k * 1.7
                for q in range(3):                                 # bright clumps orbiting
                    th = (ph + q * TAU / 3) % TAU
                    if (math.sin(th) > 0) == front:
                        arc = [(cx + r * math.cos(th + e * 0.05), cy + r * tilt * math.sin(th + e * 0.05)) for e in range(-4, 5)]
                        ops.append(("line", arc, 2.2 * s, _mix(d, (1.0, 1.0, 1.0), 0.5) + (_q(a),)))
            self.keep(cx, cy, 60 * s)
        disk(False)
        if f > 0.02:
            hot = _mix(d, (1.0, 1.0, 1.0), 0.7)
            for sd, lk in ((-1, 1.0), (1, 0.7)):
                L = (30 + 80 * f) * s * lk
                axis = [(cx + math.sin(t * 1.3 + u * 2.0) * 2.5 * s * u, cy + sd * (Rh * 0.5 + L * u)) for u in [j / 14 for j in range(15)]]
                ops.append(("polys", [_ribbon(axis, 12 * s, 28 * s, 0.14, t * 14)], g + (_q(0.18 * f),)))
                ops.append(("polys", [_ribbon(axis, 6 * s, 10 * s, 0.22, t * 19 + sd)], d + (_q(0.5 * f),)))
                ops.append(("line", axis, 2.2 * s, (1.0, 1.0, 1.0, _q(0.9 * f))))
                for q in range(4):                                 # knots of plasma racing out
                    u = (t * 1.6 + q / 4) % 1.0
                    x, y = axis[int(u * 14)]
                    ops.append(("circle", x, y, (3.4 - 1.8 * u) * s, hot + (_q(f * (1 - 0.7 * u)),)))
                self.keep(cx, cy + sd * (Rh * 0.5 + L), 16 * s)
                self.keep(cx, cy + sd * Rh * 0.5, 16 * s)
        lens = [(cx + 25 * s * math.cos(th), cy - 4 * s + 22 * s * math.sin(th)) for th in [math.pi + math.pi * j / 30 for j in range(31)]]
        ops.append(("line", lens, 5 * s, d + (_q(0.55 * bright),)))
        ops.append(("ring", cx, cy, Rh + 2.4 * s, 2.6 * s, _mix(d, (1.0, 1.0, 1.0), 0.55) + (_q(0.95 * bright),)))
        ops.append(("circle", cx, cy, Rh, (0.0, 0.0, 0.0, 1.0)))
        disk(True)
        return self.finish(geo, g)


# --------------------------------------------------------------- eclipse --
# A black disc with a living corona and a diamond of light that slides round the rim to where
# it looks.  Clicks throw a plasma prominence; the corona reddens when something does not work.

ECLIPSE_PALETTES = {
    "eclipse":       {"corona": (0.92, 0.95, 1.0), "plasma": (1.0, 0.35, 0.16), "glow": (0.81, 0.88, 1.0)},
    "eclipse-blood": {"corona": (1.0, 0.35, 0.23), "plasma": (1.0, 0.82, 0.23), "glow": (1.0, 0.23, 0.10)},
    "eclipse-green": {"corona": (0.55, 1.0, 0.75), "plasma": (0.92, 0.99, 1.0), "glow": (0.24, 1.0, 0.54)},
    "eclipse-gold":  {"corona": (1.0, 0.81, 0.42), "plasma": (1.0, 0.29, 0.10), "glow": (1.0, 0.71, 0.23)},
}


class Eclipse(_Aura):
    PALETTES = ECLIPSE_PALETTES

    def __init__(self, name="eclipse"):
        super().__init__(name)
        self.dia = None
        r = _rng(23)
        self.rays = [(TAU * k / 28 + 0.12 * (r() - 0.5), r() * TAU, 0.6 + 0.8 * r()) for k in range(28)]

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        lev = (16 + 3 * math.sin(t * 1.1)) * s
        cx, cy = ce["x"], ce["y"] - lev
        R = 24 * s
        co = _mix(P["corona"], (1.0, 0.18, 0.08), 0.75 * conf)
        f = self.fz                                                # crazy moment: the corona bursts out and turns,
        self.whirl = getattr(self, "whirl", 0.0) + self.dt * 1.4 * f   # the black disc opens one huge eye
        k = (0.8 + 0.25 * geo.get("glow", 0.5) + 0.3 * hap + 0.35 * f) * (1 - 0.55 * sleep)
        ground_ops(ops, geo, P["glow"], self.keep)
        self.shadow(ce["x"] + SV[0] * lev * 2, ce["y"] + SV[1] * lev * 2, 36 * s, 30 * s, 0.0, 0.25)
        ops.append(("radial_ellipse", cx, cy, R * 3.2, R * 3.2, 0.0,
                    ((0.0, co + (_q(0.9 * k),)), (0.32, co + (_q(0.45 * k),)), (0.6, co + (_q(0.12 * k),)), (1.0, co + (0.0,)))))
        self.keep(cx, cy, R * 3.3)
        tris = []
        for (th, ph, ln) in self.rays:                             # streamers, flickering
            L = R * (0.55 + 0.9 * ln * (0.6 + 0.4 * math.sin(t * 1.7 + ph))) * k * (1.0 + 1.2 * f * (0.6 + 0.4 * math.sin(t * 9 + ph)))
            th += self.whirl
            c, sn = math.cos(th), math.sin(th)
            w = 0.12
            tris.append([(cx + R * 0.95 * math.cos(th - w), cy + R * 0.95 * math.sin(th - w)),
                         (cx + R * 0.95 * math.cos(th + w), cy + R * 0.95 * math.sin(th + w)), (cx + c * (R + L), cy + sn * (R + L))])
        ops.append(("polys", tris, co + (_q(0.35 * k),)))
        for i, td, a in self.working(geo):                         # plasma prominence to the working tip
            tx, ty = td["tip"]
            ang = math.atan2(ty - cy, tx - cx)
            p0 = (cx + R * math.cos(ang - 0.25), cy + R * math.sin(ang - 0.25))
            L = math.hypot(tx - cx, ty - cy)
            ctrl = (cx + math.cos(ang + 0.35) * L * 0.75, cy + math.sin(ang + 0.35) * L * 0.75 - 18 * s)
            pts = _bez2(p0, ctrl, (tx, ty), 20)
            ops.append(("polys", [_ribbon(pts, 9 * s, 3 * s, 0.25, t * 9)], P["plasma"] + (_q(0.35 * a),)))
            ops.append(("line", pts, 2.2 * s, _mix(P["plasma"], (1.0, 1.0, 1.0), 0.5) + (_q(0.9 * a),)))
            self.tip_glow(tx, ty, P["plasma"], a, s)
            pz = self.press(td, s)
            spikes = []
            for m in range(9):                                     # a corona flares at the tip
                ang = m * TAU / 9 + t * 1.7
                L = (6.0 + 5.0 * math.sin(t * 15.0 + m * 2.3) ** 2 + 6.0 * pz) * s
                spikes.append([(tx + math.cos(ang - 0.32) * 2.6 * s, ty + math.sin(ang - 0.32) * 2.6 * s),
                               (tx + math.cos(ang) * L, ty + math.sin(ang) * L),
                               (tx + math.cos(ang + 0.32) * 2.6 * s, ty + math.sin(ang + 0.32) * 2.6 * s)])
            ops.append(("polys", spikes, P["plasma"] + (_q(0.75 * a),)))
            ops.append(("circle", tx, ty, 3.4 * s, (1.0, 1.0, 1.0, _q(0.95 * a))))
            self.keep(tx, ty, 18 * s)
            for p in pts[::4]:
                self.keep(p[0], p[1], 6 * s)
        ops.append(("circle", cx, cy, R + 1.2 * s, _mix(co, (1.0, 1.0, 1.0), 0.6) + (_q(0.9 * k),)))
        ops.append(("circle", cx, cy, R, (0.0, 0.0, 0.0, 1.0)))
        ops.append(("radial_ellipse", cx - 6 * s, cy - 7 * s, R * 0.7, R * 0.5, -0.6, ((0.0, (1.0, 1.0, 1.0, 0.06)), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        self.keep(cx, cy, R * 3.3 * (1.0 + 0.9 * f))
        # the diamond: where it looks, gliding round the rim
        lu, lv = geo.get("look", (0.0, 0.0))
        if f > 0.02:
            eyes_ = geo.get("eyes") or []
            ok = f * (min(1.0, eyes_[0][3]) if eyes_ else 1.0)
            ew, eh = R * 0.88, R * 0.52 * ok
            up_ = [(cx + u * ew, cy - eh * (1 - u * u) ** 0.9) for u in [-1.0 + j / 10 for j in range(21)]]
            lo_ = [(cx + u * ew, cy + eh * (1 - u * u) ** 0.9) for u in [1.0 - j / 10 for j in range(21)]]
            alm = up_ + lo_
            ix, iy = cx + lu * 5 * s, cy + lv * 2.5 * s * ok
            ops.append(("radial", alm, (ix, iy, 0.0), (ix, iy, ew),
                        ((0.0, (1.0, 1.0, 1.0, 1.0)), (0.22, _mix(co, (1.0, 1.0, 1.0), 0.5) + (1.0,)), (0.55, P["plasma"] + (1.0,)),
                         (1.0, _mix(P["plasma"], (0.0, 0.0, 0.0), 0.6) + (1.0,)))))
            ops.append(("ellipse", ix, iy, 2.4 * s, eh * 0.9, 0.0, (0.0, 0.0, 0.0, 1.0)))
            ops.append(("circle", ix - 4 * s, iy - eh * 0.35, 1.4 * s, (1.0, 1.0, 1.0, _q(0.9 * ok))))
            ops.append(("line", alm + alm[:1], 1.2 * s, _mix(co, (1.0, 1.0, 1.0), 0.6) + (_q(f),)))
        want = math.atan2(lv, lu) if (lu * lu + lv * lv) > 0.01 else -2.3
        if self.dia is None:
            self.dia = want
        self.dia += math.atan2(math.sin(want - self.dia), math.cos(want - self.dia)) * min(1.0, self.dt * 3.0)
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        dk = blink * (1 - sleep) * (1 - f)
        if dk > 0.05:
            dx, dy = cx + (R + 0.5 * s) * math.cos(self.dia), cy + (R + 0.5 * s) * math.sin(self.dia)
            ops.append(("radial_ellipse", dx, dy, 14 * s, 14 * s, 0.0, ((0.0, (1.0, 1.0, 1.0, _q(0.9 * dk))), (1.0, co + (0.0,)))))
            for ang, L in ((0.0, 16), (math.pi / 2, 16), (math.pi / 4, 7), (-math.pi / 4, 7)):
                ops.append(("line", [(dx - math.cos(ang) * L * s, dy - math.sin(ang) * L * s), (dx + math.cos(ang) * L * s, dy + math.sin(ang) * L * s)],
                            1.2 * s, (1.0, 1.0, 1.0, _q(0.8 * dk))))
            ops.append(("circle", dx, dy, 2.6 * s, (1.0, 1.0, 1.0, 1.0)))
            self.keep(dx, dy, 17 * s)
        return self.finish(geo, P["glow"])


# --------------------------------------------------------------- obelisk --
# A polished stone obelisk standing upright.  It does not walk: it sinks into the screen and
# rises at the target.  Glyphs light up in turn, an eye near the top watches; clicks pulse from
# the gold tip.

OBELISK_PALETTES = {
    "obelisk":           {"stone": (0.07, 0.07, 0.075), "gloss": 0.8, "tip": (1.0, 0.78, 0.34), "glyph": (1.0, 0.71, 0.23)},
    "obelisk-sandstone": {"stone": (0.66, 0.53, 0.37), "gloss": 0.15, "tip": (1.0, 0.62, 0.30), "glyph": (1.0, 0.54, 0.23)},
    "obelisk-mercury":   {"stone": (0.78, 0.81, 0.83), "gloss": 1.0, "tip": (0.91, 0.98, 1.0), "glyph": (0.45, 0.80, 1.0)},
    "obelisk-trigon":    {"stone": (0.04, 0.08, 0.10), "gloss": 0.7, "tip": (0.37, 0.95, 0.84), "glyph": (0.37, 0.95, 0.84)},
}
OB_SHAFT_H, OB_W0, OB_W1, OB_TIP_H = 92.0, 26.0, 17.0, 16.0
OB_STEPS = ((56.0, 6.0), (46.0, 6.0), (36.0, 6.0))            # base steps: width, height (px at size 1)
OB_GLYPHS = ((-0.25, 0.20), (0.18, 0.20), (-0.05, 0.36), (-0.25, 0.52), (0.18, 0.52), (-0.05, 0.68), (-0.25, 0.84), (0.18, 0.84))


class Obelisk(_Aura):
    PALETTES = OBELISK_PALETTES

    def __init__(self, name="obelisk"):
        super().__init__(name)
        self.sink = 0.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, sleep = face.get("happy", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        gx, gy = ce["x"], ce["y"] + 22 * s                         # where it stands
        mv = _clamp((self.speed - 25 * s) / (90 * s), 0.0, 1.0)
        rate = 3.5 if mv > self.sink else 1.6                       # sinks fast, rises slower
        self.sink += (mv - self.sink) * min(1.0, self.dt * rate)
        H = (sum(h for _w, h in OB_STEPS) + OB_SHAFT_H + OB_TIP_H) * s
        sink = self.sink * 0.82 * H
        lx, ly = _norm_light()
        st, g = P["stone"], P["glyph"]
        ground_ops(ops, geo, g, self.keep)
        # long shadow: from the base to the shadow of the tip
        vis = H - sink
        sx, sy = gx + SV[0] * vis * 0.9, gy + SV[1] * vis * 0.9
        ops.append(("poly", [(gx - 20 * s, gy), (gx + 20 * s, gy), (sx + 4 * s, sy), (sx - 4 * s, sy)], (0.0, 0.0, 0.0, _q(0.18))))
        self.keep(sx, sy, 6 * s)
        self.shadow(gx + 3 * s, gy + 2 * s, 34 * s, 9 * s, 0.0, 0.35)
        if self.sink > 0.05:                                       # the hole it sinks into
            ops.append(("ellipse", gx, gy, 30 * s * min(1.0, self.sink * 2), 7 * s * min(1.0, self.sink * 2), 0.0, (0.0, 0.0, 0.0, 0.55)))
        ops.append(("clip", [(gx - 120 * s, gy - H - 60 * s), (gx + 120 * s, gy - H - 60 * s), (gx + 120 * s, gy + 0.5 * s), (gx - 120 * s, gy + 0.5 * s)]))
        y = gy + sink
        self.keep(gx, y, OB_STEPS[0][0] * s * 0.5 + 2 * s)        # (clipped away, but the ops reach down there)
        hi = _mix(st, (1.0, 1.0, 1.0), 0.30 + 0.35 * P["gloss"])
        lo = _mix(st, (0.0, 0.0, 0.0), 0.45)

        def faces(xl, xr, xc, yb, yt, wl_t, wr_t, xc_t):
            # left face (lit) and right face (shade) of a tapered block, with a gloss streak
            ops.append(("poly", [(xl, yb), (xc, yb), (xc_t, yt), (wl_t, yt)], _mix(st, hi, 0.5) + (1.0,)))
            ops.append(("poly", [(xc, yb), (xr, yb), (wr_t, yt), (xc_t, yt)], lo + (1.0,)))
            if P["gloss"] > 0.3:
                ops.append(("poly", [(xl + (xc - xl) * 0.25, yb), (xl + (xc - xl) * 0.45, yb), (wl_t + (xc_t - wl_t) * 0.45, yt),
                                     (wl_t + (xc_t - wl_t) * 0.25, yt)], (1.0, 1.0, 1.0, _q(0.10 + 0.18 * P["gloss"]))))
            ops.append(("line", [(xc, yb), (xc_t, yt)], 0.8 * s, hi + (_q(0.5),)))
        for (w, h) in OB_STEPS:
            w, h = w * s, h * s
            ops.append(("poly", [(gx - w / 2, y - h), (gx + w / 2, y - h), (gx + w / 2 - 3 * s, y - h - 3 * s), (gx - w / 2 + 3 * s, y - h - 3 * s)],
                        _mix(st, hi, 0.7) + (1.0,)))
            faces(gx - w / 2, gx + w / 2, gx + w * 0.12, y, y - h, gx - w / 2, gx + w / 2, gx + w * 0.12)
            y -= h
        yb, yt = y, y - OB_SHAFT_H * s
        w0, w1 = OB_W0 * s, OB_W1 * s
        # crazy moment: the shaft unlocks into three blocks that float apart on seams of light,
        # every glyph burns and the gold tip lifts off and spins
        f = self.fz
        gap = 9 * s * f

        def off(v):                                                # where a point v (0..1 up the shaft) has floated to
            k = min(2, int(v * 3)) if f > 0.02 else 0
            return math.sin(t * 2.6 + k * 2.0) * 1.4 * s * f * k, -k * gap
        if f > 0.02:
            for k in range(3):
                v0, v1 = k / 3, (k + 1) / 3
                dx, dy = off(v0 + 0.01)
                ya, yz = yb - v0 * OB_SHAFT_H * s + dy, yb - v1 * OB_SHAFT_H * s + dy
                wa, wz = w0 + (w1 - w0) * v0, w0 + (w1 - w0) * v1
                xc = gx + dx
                faces(xc - wa / 2, xc + wa / 2, xc + wa * 0.14, ya, yz, xc - wz / 2, xc + wz / 2, xc + wz * 0.14)
                ops.append(("poly", [(xc - wz / 2, yz), (xc + wz / 2, yz), (xc + wz / 2 - 1.5 * s, yz - 1.5 * s), (xc - wz / 2 + 1.5 * s, yz - 1.5 * s)],
                            _mix(st, hi, 0.7) + (1.0,)))
            for k in (1, 2):                                       # the seams
                v = k / 3
                ys = yb - v * OB_SHAFT_H * s - (k - 0.5) * gap
                wv = w0 + (w1 - w0) * v
                ops.append(("radial_ellipse", gx, ys, wv * 1.1, gap * 0.9 + 2 * s, 0.0, ((0.0, g + (_q(0.85 * f),)), (1.0, g + (0.0,)))))
                ops.append(("line", [(gx - wv * 0.45, ys), (gx + wv * 0.45, ys)], 1.4 * s, _mix(g, (1.0, 1.0, 1.0), 0.6) + (_q(f),)))
        else:
            faces(gx - w0 / 2, gx + w0 / 2, gx + w0 * 0.14, yb, yt, gx - w1 / 2, gx + w1 / 2, gx + w1 * 0.14)
        # glyphs lighting up in turn (all at once when happy), and the eye near the top
        busy = geo.get("glow", 0.5)
        for k, (u, v) in enumerate(OB_GLYPHS):
            ph = (t * (0.8 + 2.5 * busy) - k * 0.55) % 4.4
            a = max(hap, f, max(0.0, 1.0 - abs(ph - 0.5) * 1.6)) * (1 - 0.7 * sleep)
            dx, dy = off(v)
            px = gx + u * (w0 + (w1 - w0) * v) + dx
            py = yb - v * OB_SHAFT_H * s + dy
            col = g + (_q(0.25 + 0.75 * a),) if a > 0.02 else _mix(st, (1.0, 1.0, 1.0), 0.15) + (0.6,)
            m = 2.6 * s
            if k % 3 == 0:
                ops.append(("line", [(px - m, py), (px, py - m), (px + m, py)], 1.2 * s, col))
            elif k % 3 == 1:
                ops.append(("ring", px, py, m * 0.8, 1.1 * s, col))
            else:
                ops.append(("line", [(px - m, py - m), (px + m, py + m), (px - m, py + m)], 1.1 * s, col))
            if a > 0.3:
                ops.append(("radial_ellipse", px, py, 7 * s, 7 * s, 0.0, ((0.0, g + (_q(0.4 * a),)), (1.0, g + (0.0,)))))
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        dx, dy = off(1.0)
        ex, ey = gx - 1 * s + dx, yt + 16 * s + dy
        tri = [(ex, ey - 9 * s), (ex + 8 * s, ey + 5 * s), (ex - 8 * s, ey + 5 * s)]
        ops.append(("line", tri + [tri[0]], 1.2 * s, g + (_q(0.8 - 0.5 * sleep),)))
        lu, lv = geo.get("look", (0.0, 0.0))
        ok = blink * (1 - sleep)
        if ok > 0.08:
            ops.append(("ellipse", ex, ey + 1 * s, 4.2 * s, 2.4 * s * ok, 0.0, (0.97, 0.95, 0.9, 1.0)))
            ops.append(("circle", ex + lu * 1.6 * s, ey + 1 * s + lv * 0.8 * s * ok, 1.5 * s * min(1.0, ok * 1.5), (0.0, 0.0, 0.0, 1.0)))
        else:
            ops.append(("line", [(ex - 4 * s, ey + 1 * s), (ex + 4 * s, ey + 1 * s)], 1.0 * s, g + (0.7,)))
        # the gold pyramidion (lifted off and spinning in the crazy moment)
        px_, yt = gx + dx, yt + dy - 7 * s * f
        tip = (px_, yt - OB_TIP_H * s)
        tc = P["tip"]
        xm = px_ + w1 * (0.14 * (1 - f) + 0.42 * math.sin(t * 7.0) * f)
        ops.append(("poly", [(px_ - w1 / 2, yt), (xm, yt), tip], _mix(tc, (1.0, 1.0, 1.0), 0.35) + (1.0,)))
        ops.append(("poly", [(xm, yt), (px_ + w1 / 2, yt), tip], _mix(tc, (0.0, 0.0, 0.0), 0.4) + (1.0,)))
        if f > 0.02:
            ops.append(("line", [(px_ - w1 / 2, yt), (px_ + w1 / 2, yt)], 1.2 * s, _mix(tc, (1.0, 1.0, 1.0), 0.6) + (_q(f),)))
        ops.append(("unclip",))
        self.keep(gx, gy - H / 2, max(H / 2 + 10 * s, 40 * s))
        if tip[1] < gy:
            rg = 16 * s * (1 + 0.8 * f)
            ops.append(("radial_ellipse", tip[0], tip[1], rg, rg, 0.0,
                        ((0.0, tc + (_q(min(1.0, 0.55 + 0.3 * hap + 0.3 * busy + 0.3 * f)),)), (1.0, tc + (0.0,)))))
            self.keep(tip[0], tip[1], rg)
        for i, td, a in self.working(geo):                         # clicks: a pulse from the tip
            tx, ty = td["tip"]
            src = tip if tip[1] < gy else (gx, gy)
            self.beam(src, (tx, ty), g, s, a, 1.6)
            pr = (t * 2.0) % 1.0
            ops.append(("ring", tx, ty, (5 + 14 * pr) * s, 1.6 * s, g + (_q(a * (1 - pr)),)))
            pz = self.press(td, s)
            for rot, rr, w in ((t * 1.2, 11.0, 1.5), (-t * 1.9 + math.pi, 7.0, 1.1)):      # the sigil turns
                tri = _tri(tx, ty, rr * s * (1.0 - 0.15 * pz), rot)
                ops.append(("line", tri + tri[:1], w * s, _mix(g, (1.0, 1.0, 1.0), 0.35) + (_q(0.9 * a),)))
            ops.append(("ellipse", tx, ty, 3.8 * s, 2.0 * s * (1.0 - 0.6 * pz) + 0.3 * s, 0.0, (1.0, 1.0, 1.0, _q(0.95 * a))))
            ops.append(("circle", tx, ty, 1.3 * s, (0.0, 0.0, 0.0, _q(a))))
            self.tip_glow(tx, ty, g, a, s)
            self.keep(tx, ty, 21 * s)
        return self.finish(geo, g)


# -------------------------------------------------------------- conclave --
# Three hooded figures, darkness for faces, gold trim.  They march in a triangle in perfect step
# and turn to you all at once; a task is shared out - every working leg is a gold thread from
# the nearest of them.

CONCLAVE_PALETTES = {
    "conclave":        {"robe": (0.31, 0.03, 0.07), "trim": (1.0, 0.78, 0.34), "eye": (1.0, 0.91, 0.63), "glow": (1.0, 0.71, 0.23)},
    "conclave-white":  {"robe": (0.90, 0.89, 0.85), "trim": (0.78, 0.64, 0.29), "eye": (1.0, 0.16, 0.16), "glow": (0.81, 0.85, 0.91)},
    "conclave-black":  {"robe": (0.085, 0.085, 0.085), "trim": (1.0, 0.78, 0.34), "eye": (1.0, 0.78, 0.34), "glow": (1.0, 0.71, 0.23)},
    "conclave-trigon": {"robe": (0.04, 0.16, 0.19), "trim": (0.37, 0.95, 0.84), "eye": (0.37, 0.95, 0.84), "glow": (0.37, 0.95, 0.84)},
}
CONCLAVE_SLOTS = ((0.0, 18.0, 1.15), (-31.0, -9.0, 1.06), (31.0, -9.0, 1.06))   # x, y, scale (front, back-left, back-right)


class Conclave(_Aura):
    PALETTES = CONCLAVE_PALETTES

    def __init__(self, name="conclave"):
        super().__init__(name)
        self.turn = 0.0

    def figure(self, x, y, k, s, P, eyes_k, look, bow, tilt, lift=0.0, blaze=0.0):
        ops = self.ops
        robe, trim = P["robe"], P["trim"]
        hi = _mix(robe, (1.0, 1.0, 1.0), 0.22)
        dk = _mix(robe, (0.0, 0.0, 0.0), 0.55)
        H, W = 46 * s * k, 25 * s * k
        ca, sa = math.cos(tilt), math.sin(tilt)

        def L(u, v):                                               # u across, v up (0 = feet)
            return (x + u * W * ca + v * H * sa, y + u * W * sa - v * H * ca)
        self.shadow(x + SV[0] * (6 * s + lift), y + lift + SV[1] * (6 * s + lift), W * 0.75, W * 0.28, 0.0, 0.35 * (1 - lift / (45 * s)))
        body = [L(-0.55, 0.0), L(-0.42, 0.45), L(-0.30, 0.70), L(-0.24, 0.84), L(-0.10, 0.97), L(0.0, 1.02 - 0.04 * bow),
                L(0.10, 0.97), L(0.24, 0.84), L(0.30, 0.70), L(0.42, 0.45), L(0.55, 0.0)]
        hem = [L(0.55 - 0.11 * j, 0.03 * math.sin(j * 1.3)) for j in range(11)]
        ops.append(("poly", body + hem, robe + (1.0,)))
        ops.append(("poly", [L(-0.55, 0.0), L(-0.42, 0.45), L(-0.30, 0.70), L(-0.12, 0.40), L(-0.25, 0.0)], hi + (0.55,)))
        ops.append(("poly", [L(0.55, 0.0), L(0.42, 0.45), L(0.30, 0.70), L(0.20, 0.35), L(0.30, 0.0)], dk + (0.6,)))
        for u in (-0.18, 0.06, 0.28):                              # folds
            ops.append(("line", [L(u, 0.05), L(u * 0.7, 0.55)], 1.0 * s, dk + (0.5,)))
        ops.append(("line", hem, 1.6 * s, trim + (0.95,)))
        hood = [L(-0.21, 0.66), L(-0.17, 0.80), L(-0.08, 0.88 - 0.03 * bow), L(0.08, 0.88 - 0.03 * bow), L(0.17, 0.80), L(0.21, 0.66),
                L(0.12, 0.60), L(-0.12, 0.60)]
        ops.append(("poly", hood, (0.0, 0.0, 0.0, 1.0)))
        ops.append(("line", hood[:6], 1.3 * s, trim + (0.9,)))
        ex0, ey0 = L(0.0, 0.73 - 0.05 * bow)
        if eyes_k > 0.05:
            for sd in (-1, 1):
                ex, ey = ex0 + (sd * 4.4 + look[0] * 1.6) * s * k, ey0 + look[1] * 1.0 * s
                rg = (5 + 6 * blaze) * s
                ops.append(("radial_ellipse", ex, ey, rg, rg, 0.0, ((0.0, P["eye"] + (_q(min(1.0, 0.6 * eyes_k + 0.4 * blaze)),)), (1.0, P["eye"] + (0.0,)))))
                ops.append(("ellipse", ex, ey, 1.7 * s * k * (1 + 0.3 * blaze), 1.2 * s * k * eyes_k * (1 + 0.5 * blaze), tilt,
                            _mix(P["eye"], (1.0, 1.0, 1.0), 0.5 * blaze) + (1.0,)))
        mx, my = L(0.0, 0.47)
        ops.append(("circle", mx, my, 4.2 * s * k, trim + (1.0,)))
        ops.append(("poly", _tri(mx, my + 0.5 * s, 2.8 * s * k, 0.0), _mix(trim, (0.0, 0.0, 0.0), 0.5) + (1.0,)))
        ops.append(("circle", mx - 1.3 * s, my - 1.5 * s, 1.0 * s, (1.0, 1.0, 1.0, 0.7)))
        for p in body:
            self.keep(p[0], p[1], 3 * s)
        return L(0.0, 0.5)

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        cx, cy = ce["x"], ce["y"]
        ground_ops(ops, geo, P["glow"], self.keep)
        mv = _clamp(self.speed / (100 * s), 0.0, 1.0)
        # the triangle turns with the heading (eased), the front one leads
        hd = ce["angle"] + math.pi / 2
        f = self.fz                                                # crazy moment: the rite - they rise, spread out and
        if f > 0.02:                                               # circle round a burning sigil, eyes blazing
            self.turn += self.dt * 2.8 * f
        else:
            self.turn += math.atan2(math.sin(hd - self.turn), math.cos(hd - self.turn)) * min(1.0, self.dt * 3.0)
        ct, st_ = math.cos(self.turn), math.sin(self.turn)
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        look = geo.get("look", (0.0, 0.0))
        figs = []
        spread = 1.0 + 0.35 * f
        ground = []
        for j, (u, v, k) in enumerate(CONCLAVE_SLOTS):
            ox, oy = u * s * ct * spread - (-v) * s * st_ * spread, u * s * st_ * spread + (-v) * s * ct * spread
            oy *= -0.55                                            # the triangle lies on the ground: foreshortened
            step = math.sin(self.dist / (9 * s)) * 2.2 * s * mv     # all three in perfect step
            hop = abs(math.sin(t * 9.0)) * 5 * s * hap * (1 - f)
            lift = 13 * s * f * (1.0 + 0.25 * math.sin(t * 2.2 + j * 2.1))
            figs.append((cy + oy, cx + ox, cy + oy - step - hop - lift, k, lift))
            ground.append((cx + ox, cy + oy))
        figs.sort()
        if f > 0.02:                                               # the sigil burning on the ground between them
            tr, gl = P["trim"], P["glow"]
            rr = 34 * s * spread
            ring = _ell_pts(cx, cy - 4 * s, rr, rr * 0.55, 0.0, 40)
            ops.append(("radial_ellipse", cx, cy - 4 * s, rr * 1.2, rr * 0.7, 0.0, ((0.0, gl + (_q(0.35 * f),)), (1.0, gl + (0.0,)))))
            ops.append(("line", ring + ring[:1], 1.6 * s, tr + (_q(0.9 * f),)))
            ops.append(("line", ground + ground[:1], 1.4 * s, _mix(tr, (1.0, 1.0, 1.0), 0.4) + (_q(0.9 * f),)))
            heads = [(fx, fy - 30 * s * k) for _, fx, fy, k, _l in figs]
            ops.append(("line", heads + heads[:1], 3.0 * s, gl + (_q(0.25 * f),)))
            ops.append(("line", heads + heads[:1], 1.0 * s, _mix(tr, (1.0, 1.0, 1.0), 0.5) + (_q(0.8 * f),)))
            self.keep(cx, cy - 4 * s, rr * 1.2)
        anchors = []
        for _, fx, fy, k, lift in figs:
            a = self.figure(fx, fy, k, s, P, blink * (1 - sleep) * (1 - f) + f, look, sleep * (1 - f), 0.18 * conf, lift, f)
            anchors.append(a)
        for i, td, a in self.working(geo):                         # gold threads from the nearest figure
            tx, ty = td["tip"]
            src = min(anchors, key=lambda p: (p[0] - tx) ** 2 + (p[1] - ty) ** 2)
            mid = ((src[0] + tx) / 2, (src[1] + ty) / 2 + 14 * s)
            pts = _bez2(src, mid, (tx, ty), 14)
            ops.append(("line", pts, 3.6 * s, P["glow"] + (_q(0.25 * a),)))
            ops.append(("line", pts, 1.2 * s, P["trim"] + (_q(0.95 * a),)))
            self.tip_glow(tx, ty, P["glow"], a, s)
            ux, uy = _tip_dir({"center": pts})
            open_hand(ops, tx, ty, ux, uy, (8.0 - 1.2 * self.press(td, s)) * s, P["trim"], a, self.keep,
                      side=_thumb_side(ux, uy, tx, ty, src[0], src[1]))
            for p in pts[::3]:
                self.keep(p[0], p[1], 4 * s)
        return self.finish(geo, P["glow"])


# ------------------------------------------------------------------ seal --
# A wax seal seen from above, with the Tvor mark pressed into it (circle, triangle, eye, eight
# rays for eight legs) and ribbon tails.  It hops like a stamp and leaves a glowing imprint;
# the working legs are ribbons.

SEAL_PALETTES = {
    "seal":        {"wax": (0.42, 0.03, 0.06), "ribbon": (0.85, 0.70, 0.30), "glow": (1.0, 0.23, 0.23), "metal": 0.0},
    "seal-black":  {"wax": (0.10, 0.10, 0.10), "ribbon": (0.75, 0.10, 0.12), "glow": (0.81, 0.85, 0.91), "metal": 0.0},
    "seal-gold":   {"wax": (0.91, 0.69, 0.29), "ribbon": (0.42, 0.03, 0.06), "glow": (1.0, 0.71, 0.23), "metal": 1.0},
    "seal-trigon": {"wax": (0.04, 0.29, 0.26), "ribbon": (0.85, 0.95, 0.95), "glow": (0.37, 0.95, 0.84), "metal": 0.0},
}
SEAL_R, SEAL_HOP = 30.0, 52.0


class Seal(_Aura):
    PALETTES = SEAL_PALETTES

    def __init__(self, name="seal"):
        super().__init__(name)
        self.hop_ph = 0.0
        self.prints = []               # [x, y, age]
        r = _rng(31)
        self.bumps = [(k, r() * TAU, 0.02 + 0.03 * r()) for k in (5, 7, 11, 13)]
        self.cracks = _crack_paths(33, 7, 0.0, 0.08, 0.98)

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, sleep = face.get("happy", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        cx, cy = ce["x"], ce["y"]
        R = SEAL_R * s
        mv = _clamp(self.speed / (110 * s), 0.0, 1.0)
        old = self.hop_ph
        if self.dt > 0:
            self.hop_ph += min(self.speed * self.dt, 40 * s) / (SEAL_HOP * s)
        if int(self.hop_ph) != int(old) and mv > 0.3:              # landed: leave an imprint
            self.prints.append([cx, cy, 0.0])
        for p in self.prints:
            p[2] += self.dt
        self.prints = [p for p in self.prints if p[2] < 1.4][-6:]
        arc = math.sin(math.pi * (self.hop_ph % 1.0))
        hop = arc * 16 * s * mv
        contact = (1.0 - arc) ** 8 * mv
        g, wax, rib = P["glow"], P["wax"], P["ribbon"]
        ground_ops(ops, geo, g, self.keep)
        for (x, y, age) in self.prints:                            # fading imprints
            a = (1.0 - age / 1.4) ** 2
            ops.append(("ring", x, y, R * 0.92, 2.0 * s, g + (_q(0.6 * a),)))
            ops.append(("poly", _tri(x, y + 2 * s, R * 0.5, 0.0), g + (_q(0.18 * a),)))
            self.keep(x, y, R)
        z = 4 * s + hop
        self.shadow(cx + SV[0] * z + 2 * s, cy + SV[1] * z + 2 * s, R * 1.15, R * 1.05, 0.0, 0.4 * (1 - hop / (40 * s)))
        for i, td, a in self.working(geo):                         # ribbons to the working tips
            pts = td["center"]
            band = _ribbon(pts, 9 * s, 6 * s, 0.35, t * 4 + i)
            ops.append(("polys", [band], _mix(rib, (0.0, 0.0, 0.0), 0.35) + (_q(a),)))
            ops.append(("polys", [_ribbon(pts, 5 * s, 3 * s, 0.35, t * 4 + i)], rib + (_q(a),)))
            tx, ty = td["tip"]
            pz = self.press(td, s)
            wx, wy = 1.0 + 0.18 * pz, 1.0 - 0.22 * pz
            rim = [(tx + math.cos(u) * (7.6 + 0.8 * math.sin(u * 9 + i)) * s * wx,
                    ty + math.sin(u) * (7.6 + 0.8 * math.sin(u * 9 + i)) * s * wy) for u in (TAU * j / 36 for j in range(36))]
            ops.append(("poly", rim, _mix(wax, (0.0, 0.0, 0.0), 0.45) + (_q(a),)))
            ops.append(("poly", _ell_pts(tx, ty, 6.0 * s * wx, 6.0 * s * wy, 0.0, 20), wax + (_q(a),)))
            ops.append(("poly", _tri(tx, ty + 0.8 * s, 3.4 * s, 0.0), _mix(wax, (0.0, 0.0, 0.0), 0.5) + (_q(0.8 * a),)))
            ops.append(("circle", tx - 2.4 * s, ty - 2.6 * s, 1.3 * s, (1.0, 1.0, 1.0, _q(0.45 * a))))
            ops.append(("ring", tx, ty, 9.5 * s, 1.4 * s, g + (_q(0.7 * a),)))
            self.keep(tx, ty, 11 * s)
            self.tip_glow(tx, ty, g, a, s)
            for p in pts[::3]:
                self.keep(p[0], p[1], 8 * s)
        sq = 1.0 + 0.10 * contact
        f = self.fz                                                # crazy moment: it rises, shakes, the wax cracks open
        bx, by = cx + math.sin(t * 41.0) * 0.9 * s * f, cy - hop * 0.9 - 6 * s * f    # with light and the eye opens
        # ribbon tails under the seal
        for sd in (-1, 1):
            a0 = math.pi / 2 + sd * 0.45
            p0 = (bx + math.cos(a0) * R * 0.5, by + math.sin(a0) * R * 0.5)
            p1 = (bx + math.cos(a0) * R * 1.55, by + math.sin(a0) * R * 1.55 + 3 * s * math.sin(t * 2 + sd))
            ops.append(("poly", _ribbon([p0, p1], 12 * s, 13 * s), rib + (1.0,)))
            nx, ny = -math.sin(a0), math.cos(a0)
            ops.append(("poly", [(p1[0] + nx * 6.5 * s, p1[1] + ny * 6.5 * s), (p1[0] - nx * 6.5 * s, p1[1] - ny * 6.5 * s),
                                 (p1[0] - math.cos(a0) * 5 * s, p1[1] - math.sin(a0) * 5 * s)], (0.0, 0.0, 0.0, 0.0)))
            ops.append(("line", [p0, p1], 1.0 * s, _mix(rib, (1.0, 1.0, 1.0), 0.4) + (0.5,)))
            self.keep(p1[0], p1[1], 10 * s)

        def wob(th):
            return sum(a * math.sin(k * th + ph) for k, ph, a in self.bumps)
        outer = _ell_pts(bx, by, R * sq, R * sq, 0.0, 48, wob)
        lx, ly = _norm_light()
        dk = _mix(wax, (0.0, 0.0, 0.0), 0.5)
        hi = _mix(wax, (1.0, 1.0, 1.0), 0.35 + 0.25 * P["metal"])
        ops.append(("poly", [(x + 1.5 * s, y + 2 * s) for x, y in outer], dk + (1.0,)))
        ops.append(("radial", outer, (bx + lx * R * 0.4, by + ly * R * 0.4, 0.0), (bx, by, R * 1.2),
                    ((0.0, hi + (1.0,)), (0.45, wax + (1.0,)), (1.0, dk + (1.0,)))))
        # the pressed field: a sunken disc (dark rim on the lit side, light on the other)
        r2 = R * 0.72 * sq
        ops.append(("circle", bx, by, r2, _mix(wax, dk, 0.25) + (1.0,)))
        ops.append(("ring", bx + lx * 1.2 * s, by + ly * 1.2 * s, r2, 1.6 * s, dk + (0.9,)))
        ops.append(("ring", bx - lx * 1.0 * s, by - ly * 1.0 * s, r2, 1.0 * s, hi + (0.6,)))
        glow = _q(max(f, (0.25 + 0.6 * hap) * (1 - sleep)))

        def emb(pts_or_ring, w):
            # an embossed (raised) line: light toward the light, dark away
            for (dx, dy, col) in ((lx * 0.9 * s, ly * 0.9 * s, hi + (0.9,)), (-lx * 0.9 * s, -ly * 0.9 * s, dk + (0.9,))):
                ops.append(("line", [(x + dx, y + dy) for x, y in pts_or_ring], w, col))
            ops.append(("line", pts_or_ring, w * 0.8, wax + (1.0,)))
            if glow > 0.02:
                ops.append(("line", pts_or_ring, w * 0.5, g + (glow,)))
        ring = _ell_pts(bx, by, r2 * 0.82, r2 * 0.82, 0.0, 32)
        emb(ring + [ring[0]], 1.6 * s)
        tri = _tri(bx, by + 1.5 * s, r2 * 0.62, 0.0)
        emb(tri + [tri[0]], 1.5 * s)
        for k in range(8):                                         # eight rays for eight legs
            th = TAU * k / 8 + math.pi / 8
            emb([(bx + math.cos(th) * r2 * 0.86, by + math.sin(th) * r2 * 0.86), (bx + math.cos(th) * r2 * 0.98, by + math.sin(th) * r2 * 0.98)], 1.3 * s)
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        ok = max(f, blink * (1 - sleep))
        lu, lv = geo.get("look", (0.0, 0.0))
        ey = by + 3 * s
        lid = [(bx + u * 7 * s, ey - 4.2 * s * ok * (1 - u * u)) for u in [j / 6 - 1 for j in range(13)]]
        low = [(bx + u * 7 * s, ey + 3.2 * s * ok * (1 - u * u)) for u in [j / 6 - 1 for j in range(13)]]
        emb(lid, 1.3 * s)
        emb(low, 1.1 * s)
        if ok > 0.15:
            ops.append(("circle", bx + lu * 2.2 * s, ey + lv * 1.0 * s, 2.0 * s, dk + (1.0,)))
            ops.append(("circle", bx + lu * 2.2 * s, ey + lv * 1.0 * s, 1.0 * s, g + (_q(0.4 + 0.6 * glow),)))
        ops.append(("radial_ellipse", bx + lx * R * 0.5, by + ly * R * 0.5, R * 0.35, R * 0.18, math.atan2(ly, lx) + math.pi / 2,
                    ((0.0, (1.0, 1.0, 1.0, _q(0.35 + 0.4 * P["metal"]))), (1.0, (1.0, 1.0, 1.0, 0.0)))))
        if f > 0.02:
            ops.append(("radial_ellipse", bx, ey, 12 * s, 9 * s, 0.0, ((0.0, g + (_q(0.8 * f),)), (1.0, g + (0.0,)))))
            ops.append(("circle", bx + lu * 2.2 * s, ey + lv * 1.0 * s, 2.2 * s, _mix(g, (1.0, 1.0, 1.0), 0.6) + (_q(f),)))
            ops.append(("circle", bx + lu * 2.2 * s, ey + lv * 1.0 * s, 0.9 * s, (0.0, 0.0, 0.0, _q(f))))
            _crack_ops(ops, self.cracks, lambda u, v: (bx + u * R * sq, by + v * R * sq), min(1.0, f * 1.6), g, s, f)
        self.keep(bx, by, R * 1.1)
        return self.finish(geo, g)


# -------------------------------------------------------------- pendulum --
# A cut crystal in a brass cap on a thread from the top of the screen, swinging.  A slit eye
# inside opens at the ends of the swing; the working legs are its gaze.

PENDULUM_PALETTES = {
    "pendulum":          {"gem": (1.0, 0.90, 0.69), "cap": (0.78, 0.59, 0.24), "eye": (1.0, 0.23, 0.23), "glow": (1.0, 0.71, 0.23), "op": 0.55},
    "pendulum-crystal":  {"gem": (0.89, 0.98, 1.0), "cap": (0.82, 0.85, 0.88), "eye": (0.37, 0.95, 0.84), "glow": (0.37, 0.95, 0.84), "op": 0.5},
    "pendulum-lead":     {"gem": (0.36, 0.38, 0.41), "cap": (0.23, 0.24, 0.26), "eye": (1.0, 0.78, 0.34), "glow": (1.0, 0.78, 0.34), "op": 1.0},
    "pendulum-amethyst": {"gem": (0.86, 0.69, 1.0), "cap": (0.78, 0.59, 0.24), "eye": (1.0, 1.0, 1.0), "glow": (0.69, 0.42, 1.0), "op": 0.55},
}


class Pendulum(_Aura):
    PALETTES = PENDULUM_PALETTES

    def __init__(self, name="pendulum"):
        super().__init__(name)
        self.pivot = None
        self.ph = 0.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, P = geo["size"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        cx, cy = ce["x"], ce["y"] - 10 * s
        if self.pivot is None:
            self.pivot = cx
        self.pivot += (cx - self.pivot) * min(1.0, self.dt * 2.5)  # the thread lags behind: it swings when it travels
        busy = geo.get("glow", 0.5)
        f = self.fz                                                # crazy moment: hypnosis - it swings wide, rings pour
        self.ph += self.dt * (1.8 + 2.2 * busy) * (1 - 0.6 * sleep) * (1.0 + 0.8 * f)   # out of it, the crystal splits
        sw = math.sin(self.ph)                                                         # open round its eye
        amp = (10 + 10 * busy + 8 * hap) * s * (1 - 0.7 * sleep) * (1.0 + 0.9 * f)
        gx, gy = cx + amp * sw, cy + abs(sw) * amp * 0.08
        g, gem = P["glow"], P["gem"]
        ground_ops(ops, geo, g, self.keep)
        self.shadow(ce["x"] + amp * sw + SV[0] * 40 * s, ce["y"] + SV[1] * 40 * s, 18 * s, 14 * s, 0.0, 0.22)
        top = (self.pivot, 0.0)
        cap_y = gy - 30 * s
        ops.append(("line", [top, (gx, cap_y)], 1.1 * s, (0.15, 0.13, 0.10, 0.75)))
        ops.append(("line", [(top[0] + 0.6 * s, top[1]), (gx + 0.6 * s, cap_y)], 0.5 * s, (1.0, 1.0, 1.0, 0.35)))
        self.keep(top[0], 0.0, 2 * s)
        tilt = math.atan2(gx - top[0], max(1.0, cap_y - top[1]))
        ca, sa = math.cos(tilt), math.sin(tilt)

        def L(u, v):                                               # u across, v down from the cap (tilted with the thread)
            return (gx + u * ca + v * sa, cap_y - u * sa + v * ca)
        # the gem: an elongated octahedron, front view: 6 facets lit differently
        w, h1, h2 = 13 * s, 18 * s, 44 * s
        A, B, C, D, E = L(0, 0), L(-w, h1), L(w, h1), L(0, h2), L(w * 0.25, h1 + 2 * s)
        op = P["op"]
        lit = _mix(gem, (1.0, 1.0, 1.0), 0.55)
        mid = gem
        dk = _mix(gem, (0.0, 0.0, 0.0), 0.45)
        ops.append(("radial_ellipse", gx, cy, 34 * s, 34 * s, 0.0, ((0.0, g + (_q(0.25 + 0.2 * busy),)), (1.0, g + (0.0,)))))
        if f > 0.02:
            e_ = P["eye"]
            hx, hy = L(0, h1 + 2 * s)
            for q in range(6):
                pr = (geo["t"] * 0.55 + q / 6) % 1.0
                rr = (10 + 64 * pr) * s
                ops.append(("ring", hx, hy, rr, (2.6 - 1.2 * pr) * s, (e_ if q % 2 else g) + (_q(0.75 * f * (1 - pr)),)))
            self.keep(hx, hy, 76 * s)

            def sh(p, d):                                          # the halves move apart along the thread
                return (p[0] + d * sa, p[1] + d * ca)
            up_, dn_ = -4 * s * f, 8 * s * f
            A, Bt, Ct, Et = sh(A, up_), sh(B, up_), sh(C, up_), sh(E, up_)
            B, D, C, E = sh(B, dn_), sh(D, dn_), sh(C, dn_), sh(E, dn_)
            facets = (((A, Bt, Et), lit), ((A, Et, Ct), mid), ((B, D, E), mid), ((E, D, C), dk))
            ops.append(("radial_ellipse", hx, hy, w * 1.4, 9 * s * f + 2 * s, tilt, ((0.0, (1.0, 1.0, 1.0, _q(0.95 * f))), (0.4, e_ + (_q(0.8 * f),)), (1.0, e_ + (0.0,)))))
        else:
            facets = (((A, B, E), lit), ((A, E, C), mid), ((B, D, E), mid), ((E, D, C), dk))
        for tri_, col in facets:
            ops.append(("poly", list(tri_), col + (_q(op),)))
        # the slit eye inside: opens at the ends of the swing
        eyes = geo.get("eyes") or []
        blink = min(1.0, eyes[0][3]) if eyes else 1.0
        ok = _clamp((abs(sw) - 0.55) / 0.4, 0.0, 1.0) * blink * (1 - sleep)
        ok = max(ok, hap * 0.8, conf * 0.6, f)
        ex, ey = L(0, h1 + 2 * s)
        e = P["eye"]
        ops.append(("radial_ellipse", ex, ey, 10 * s, 10 * s, 0.0, ((0.0, e + (_q(0.25 + 0.6 * ok),)), (1.0, e + (0.0,)))))
        if ok > 0.05:
            ops.append(("ellipse", ex, ey, 6 * s, 2.6 * s * ok, tilt, e + (1.0,)))
            lu, _lv = geo.get("look", (0.0, 0.0))
            ops.append(("ellipse", ex + lu * 2.2 * s, ey, 0.9 * s, 2.4 * s * ok, tilt, (0.0, 0.0, 0.0, 1.0)))
        else:
            ops.append(("line", [(ex - 5 * s, ey), (ex + 5 * s, ey)], 1.0 * s, e + (0.7,)))
        for tri_, col in facets:
            ops.append(("line", list(tri_) + [tri_[0]], 0.9 * s, _mix(col, (1.0, 1.0, 1.0), 0.5) + (0.55,)))
        if f > 0.02:
            ops.append(("line", [Bt, A, Ct], 1.2 * s, dk + (0.8,)))
            ops.append(("line", [B, D, C], 1.2 * s, dk + (0.8,)))
        else:
            ops.append(("line", [A, B, D, C, A], 1.2 * s, dk + (0.8,)))
        ops.append(("line", [L(-w * 0.55, h1 * 0.35), L(-w * 0.2, h1 * 0.2)], 1.6 * s, (1.0, 1.0, 1.0, 0.8)))
        # brass cap
        cp = P["cap"]
        cap = [L(-5 * s, -6 * s), L(5 * s, -6 * s), L(6 * s, 1.5 * s), L(-6 * s, 1.5 * s)]
        ops.append(("poly", cap, cp + (1.0,)))
        ops.append(("poly", cap[:2] + [L(1 * s, 1.5 * s), L(-6 * s, 1.5 * s)], _mix(cp, (1.0, 1.0, 1.0), 0.35) + (0.8,)))
        rx_, ry_ = L(0, -8 * s)
        ops.append(("ring", rx_, ry_, 2.4 * s, 1.1 * s, cp + (1.0,)))
        for p in (A, B, C, D, cap[0], cap[1]):
            self.keep(p[0], p[1], 3 * s)
        self.keep(gx, cy, 34 * s)
        for i, td, a in self.working(geo):                         # the gaze
            tx, ty = td["tip"]
            self.beam((ex, ey), (tx, ty), e, s, a, 1.4)
            self.tip_glow(tx, ty, e, a, s)
            ang = math.atan2(ty - ey, tx - ex)
            L = math.hypot(tx - ex, ty - ey)
            hw = min(10 * s, 0.09 * L)
            c0 = (tx - math.sin(ang) * hw, ty + math.cos(ang) * hw)
            c1 = (tx + math.sin(ang) * hw, ty - math.cos(ang) * hw)
            ops.append(("poly", [(ex, ey), c0, c1], e + (_q(0.12 * a),)))
            pz = self.press(td, s)
            rr = (8.0 - 2.0 * pz) * s
            ops.append(("ring", tx, ty, rr, 1.2 * s, e + (_q(0.9 * a),)))
            ticks = []
            for m in range(4):                                     # the reticle turns and tightens
                q = geo["t"] * 1.6 + m * math.pi / 2
                ticks.append(_quad((tx + math.cos(q) * rr * 0.55, ty + math.sin(q) * rr * 0.55),
                                   (tx + math.cos(q) * rr * 1.45, ty + math.sin(q) * rr * 1.45), 1.2 * s, 1.2 * s))
            ops.append(("polys", ticks, e + (_q(0.9 * a),)))
            for p in (c0, c1):
                self.keep(p[0], p[1], 2 * s)
            self.keep(tx, ty, rr * 1.5 + 2 * s)
        return self.finish(geo, g)


_CIRC = {}


def _circ(x, y, rx, ry, n):
    """_ell_pts without the trig: an axis-aligned ellipse from a cached unit circle of n points."""
    u = _CIRC.get(n)
    if u is None:
        u = _CIRC[n] = [(math.cos(TAU * j / n), math.sin(TAU * j / n)) for j in range(n)]
    return [(x + c * rx, y + sn * ry) for c, sn in u]


# ----------------------------------------------------------------- units --
# Robots built from hundreds of small metal plates ("units").  Every unit has its place in the
# shell, and the shell lends units out: when the creature walks, each leg's group of units peels
# off one by one and snaps into a jointed mechanical leg along the sim's leg; a working leg becomes
# an arm with a claw; at rest everything folds back into the shell.  Units ride stiff, slightly
# underdamped springs, so each one lands with a small mechanical overshoot, and the shell turns in
# ticks like a gear.  Drawing: one multi-polygon fill per tone, so a thousand units cost a couple
# of dozen draw calls.

_UL = (-0.42, -0.60, 0.68)                 # light for the units: top-left, toward the viewer
_UL = tuple(c / math.sqrt(sum(q * q for q in _UL)) for c in _UL)


def _rrect(x, y, w, h, r, ang=0.0):
    """Rounded rectangle (centre, full size, corner radius) as a polygon."""
    r = min(r, w / 2, h / 2)
    ca, sa = math.cos(ang), math.sin(ang)
    out = []
    for (qx, qy, a0) in ((w / 2 - r, h / 2 - r, 0.0), (-w / 2 + r, h / 2 - r, math.pi / 2),
                         (-w / 2 + r, -h / 2 + r, math.pi), (w / 2 - r, -h / 2 + r, 1.5 * math.pi)):
        for j in range(4):
            a = a0 + j * math.pi / 6
            px, py = qx + r * math.cos(a), qy + r * math.sin(a)
            out.append((x + px * ca - py * sa, y + px * sa + py * ca))
    return out


class _Units(_Aura):
    """Base of the unit robots: limb groups, springs, tone buckets, legs, arms and claws."""
    GROUP = 40             # units one leg can take
    TONES = 7

    fz_tail = 0.0

    def init_units(self, n, seed):
        r = _rng(seed)
        self.n = n
        self.S = n // self.GROUP                                   # every S-th unit belongs to one leg
        self.ux, self.uy, self.uvx, self.uvy = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
        self.kk = [190.0 + 160.0 * r() for _ in range(n)]
        self.dd = [2.0 * math.sqrt(k) * (0.50 + 0.12 * r()) for k in self.kk]
        self.started = False
        self.limb = [0.0] * 8                                      # how far each leg is assembled 0..1
        self.motes = [(r() * TAU, 1.3 + 0.45 * r(), 0.5 + 0.8 * r(), r() * TAU) for _ in range(12)]

    def tones(self, base, dark):
        T = self.TONES
        out = []
        for i in range(T):
            f = i / (T - 1)
            out.append(_mix(_mix(dark, base, 0.25 + 0.75 * f), (1.0, 1.0, 1.0), 0.22 * f * f))
        out.append(_mix(base, (1.0, 1.0, 1.0), 0.72))                # specular
        return out

    @staticmethod
    def tone_of(facing, T):
        if facing > 0.93:
            return T
        return max(0, min(T - 1, int((facing + 0.35) / 1.3 * T)))

    def limb_targets(self, geo, tx, ty, role, s, mv):
        """Move the units of assembled legs onto their legs.  role[k] = leg index or -1."""
        S, G = self.S, self.GROUP
        rows = G // 2
        lay = []                                                   # per leg: (pts, normals, active units)
        for i, td in enumerate(geo["tendrils"][:8]):
            wk = min(1.0, td.get("work", 0.0) * 1.4)
            want = max(wk, mv)
            a = self.limb[i]
            a += (want - a) * min(1.0, self.dt * (5.0 if want > a else 2.5))
            self.limb[i] = a
            pts, nrm = td["center"], td["normals"]
            m = len(pts) - 1
            on = 0
            if a > 0.02:
                for j in range(G):
                    if a <= 0.06 + 0.88 * j / G:
                        break
                    k = j * S + i
                    if k >= self.n:
                        break
                    row, side = j >> 1, (j & 1) * 2 - 1
                    u = (row + 0.5) / rows
                    q = u * m
                    q0 = int(q)
                    q1 = min(m, q0 + 1)
                    f = q - q0
                    x = pts[q0][0] + (pts[q1][0] - pts[q0][0]) * f
                    y = pts[q0][1] + (pts[q1][1] - pts[q0][1]) * f
                    nx, ny = nrm[q0]
                    w = (2.0 - 0.9 * u) * s
                    tx[k], ty[k] = x + nx * w * side, y + ny * w * side
                    role[k] = i
                    on += 1
            lay.append((pts, nrm, on, wk))
        return lay

    def springs(self, tx, ty, hidden, role, cx, cy):
        """Units follow their targets on springs - relative to the body, which carries them along."""
        dt = min(self.dt, 0.05)
        px, py, vx, vy, kk, dd = self.ux, self.uy, self.uvx, self.uvy, self.kk, self.dd
        if not self.started or dt <= 0.0:
            if not self.started:
                px[:], py[:] = tx, ty
                self.started = True
            self.carry = (cx, cy)
            return
        mx, my = cx - self.carry[0], cy - self.carry[1]
        self.carry = (cx, cy)
        for k in range(self.n):
            px[k] += mx
            py[k] += my
            if hidden[k]:
                px[k], py[k], vx[k], vy[k] = tx[k], ty[k], 0.0, 0.0
                continue
            K, D = kk[k], dd[k]
            if role[k] >= 0:                                       # a leg holds tighter than the shell
                K, D = K * 1.8, D * 1.34
            ax = K * (tx[k] - px[k]) - D * vx[k]
            ay = K * (ty[k] - py[k]) - D * vy[k]
            vx[k] += ax * dt
            vy[k] += ay * dt
            px[k] += vx[k] * dt
            py[k] += vy[k] * dt

    def draw_limbs(self, ops, lay, role, which, s, P, frame, tones, lit, bb):
        """Legs (which="legs") or arms (which="arms"): a dark spine, plates along it, glowing joints."""
        S, G, T = self.S, self.GROUP, self.TONES
        px, py = self.ux, self.uy
        lx, ly = _norm_light()
        rows = G // 2
        buckets = [[] for _ in range(T + 1)]
        joints = []
        for i, (pts, nrm, on, wk) in enumerate(lay):
            if on == 0 or (wk > 0.3) != (which == "arms"):
                continue
            m = len(pts) - 1
            reach = min(m, int(math.ceil(((on >> 1) + 0.5) / rows * m)) + 1)
            hx, hy, hr = self.hole                                 # the part inside the body stays hidden
            spine = [p for p in pts[:reach + 1] if (p[0] - hx) ** 2 + (p[1] - hy) ** 2 > hr * hr]
            if len(spine) > 1:
                ops.append(("line", spine, 4.6 * s, (0.0, 0.0, 0.0, 0.55)))
                ops.append(("line", spine, 3.0 * s, frame + (1.0,)))
            for j in range(on):
                k = j * S + i
                if role[k] != i:
                    continue
                x, y = px[k], py[k]
                if (x - hx) ** 2 + (y - hy) ** 2 < hr * hr:
                    continue
                row, side = j >> 1, (j & 1) * 2 - 1
                q0 = min(m, int((row + 0.5) / rows * m))
                nx, ny = nrm[q0]
                tx_, ty_ = ny, -nx
                hl, hw = 1.9 * s, 1.5 * s * (1.0 - 0.35 * row / rows)
                buckets[self.tone_of(0.35 + 0.45 * side * (nx * lx + ny * ly) - 0.25 * row / rows, T)].append(
                    [(x + tx_ * hl + nx * hw, y + ty_ * hl + ny * hw), (x - tx_ * hl + nx * hw, y - ty_ * hl + ny * hw),
                     (x - tx_ * hl - nx * hw, y - ty_ * hl - ny * hw), (x + tx_ * hl - nx * hw, y + ty_ * hl - ny * hw)])
                if side > 0 and row in (rows // 3, (2 * rows) // 3):
                    joints.append(_circ(x - nx * hw, y - ny * hw, 1.5 * s, 1.5 * s, 8))
                bb.append((x, y))
            for p in spine[::3]:
                bb.append(p)
        for b, quads in enumerate(buckets):
            if quads:
                ops.append(("polys", quads, tones[b] + (1.0,)))
        if joints:
            ops.append(("polys", joints, lit + (0.95,)))

    def claws(self, ops, geo, s, P, tones, lit, bb):
        """A working tip: a three-fingered claw of plates that opens and closes as it presses."""
        T = self.TONES
        for i, td, a in self.working(geo):
            tx, ty = td["tip"]
            self.tip_glow(tx, ty, lit, a, s)
            ux, uy = _tip_dir(td)
            nx, ny = -uy, ux
            sp = 0.55 - 0.30 * self.press(td, s)
            segs, tips = [], []
            for m in (-1, 0, 1):
                ang = m * sp
                c, sn = math.cos(ang), math.sin(ang)
                dx, dy = ux * c - nx * sn, uy * c - ny * sn
                bx, by = tx - ux * 5.5 * s + nx * m * 2.4 * s, ty - uy * 5.5 * s + ny * m * 2.4 * s
                k1 = (bx + dx * 5.0 * s, by + dy * 5.0 * s)
                c2, s2 = math.cos(-m * 0.5), math.sin(-m * 0.5)
                ex, ey = dx * c2 - dy * s2, dx * s2 + dy * c2
                k2 = (k1[0] + ex * 4.2 * s, k1[1] + ey * 4.2 * s)
                segs.append(_quad((bx, by), k1, 3.0 * s * a, 2.4 * s * a))
                segs.append(_quad(k1, k2, 2.4 * s * a, 0.9 * s * a))
                tips.append(_circ(k1[0], k1[1], 1.2 * s, 1.2 * s, 8))
                bb.extend(((bx, by), k1, k2))
            ops.append(("polys", [_circ(tx - ux * 5.5 * s, ty - uy * 5.5 * s, 4.4 * s, 4.4 * s, 12)], tones[1] + (_q(a),)))
            ops.append(("polys", segs, (0.0, 0.0, 0.0, _q(0.6 * a))))
            ops.append(("polys", [[(x + ux * 0.4 * s, y + uy * 0.4 * s) for x, y in q] for q in segs], tones[T - 2] + (_q(a),)))
            ops.append(("polys", tips, lit + (_q(0.95 * a),)))
            ops.append(("circle", tx, ty, 1.8 * s, lit + (_q(0.9 * a),)))
            bb.append((tx, ty))

    def motes_ops(self, ops, cx, cy, R, t, s, tones, bb):
        quads = []
        for (ph, rr, sp, wob) in self.motes:
            u = ph + t * sp
            x = cx + math.cos(u) * R * rr
            y = cy + math.sin(u) * R * rr * 0.55 + 4 * s * math.sin(t * 1.7 + wob)
            a = t * 3.0 + wob
            h = 1.2 * s
            c, sn = math.cos(a) * h, math.sin(a) * h
            quads.append([(x + c, y + sn), (x - sn, y + c), (x - c, y - sn), (x + sn, y - c)])
            bb.append((x, y))
        ops.append(("polys", quads, tones[self.TONES - 2] + (0.8,)))

    def keep_all(self, bb, pad):
        if bb:
            xs = [p[0] for p in bb]
            ys = [p[1] for p in bb]
            self.keep(min(xs), min(ys), pad)
            self.keep(max(xs), max(ys), pad)


# ----------------------------------------------------------------- swarm --
# A ball of 960 tiny chrome plates with glowing cores around a dark machine heart.  It turns in
# ticks like a gear, now and then a band of plates lifts and clicks back, it looks out of a visor of
# light; walking, it unfolds eight jointed legs out of its own plates, working, an arm with a claw.

SWARM_PALETTES = {
    "swarm":        {"chrome": (0.87, 0.89, 0.90), "core": (0.37, 0.95, 0.84)},
    "swarm-honey":  {"chrome": (1.0, 0.81, 0.42), "core": (1.0, 0.54, 0.23)},
    "swarm-ash":    {"chrome": (0.26, 0.26, 0.26), "core": (1.0, 0.29, 0.16)},
    "swarm-trigon": {"chrome": (0.66, 0.96, 0.91), "core": (0.48, 0.36, 1.0)},
}
SWARM_RINGS = 27      # rings of plates from pole to pole (~930 plates)


def _ring_slots(nr):
    """Plates on a sphere in rings of latitude: (position, east, north, half-sizes along east/north, ring)."""
    out = []
    d = math.pi / nr
    for i in range(nr):
        th = -math.pi / 2 + (i + 0.5) * d
        ct, st = math.cos(th), math.sin(th)
        m = max(3, int(round(2 * math.pi * ct / d)))
        off = (i % 2) * 0.5
        for j in range(m):
            ph = TAU * (j + off) / m
            cp, sp = math.cos(ph), math.sin(ph)
            out.append(((ct * cp, st, ct * sp), (-sp, 0.0, cp), (-st * cp, ct, -st * sp),
                        0.46 * TAU * ct / m, 0.45 * d, i))
    return out


SWARM_SLOTS = _ring_slots(SWARM_RINGS)
SWARM_N = len(SWARM_SLOTS)


class Swarm(_Units):
    PALETTES = SWARM_PALETTES

    def __init__(self, name="swarm"):
        super().__init__(name)
        self.init_units(SWARM_N, 41)
        self.slots = SWARM_SLOTS
        r = _rng(43)
        self.burst = [0.5 + 1.3 * r() ** 1.5 for _ in range(SWARM_N)]
        self.spin = self.spin_v = self.spin_goal = 0.0
        self.tick_at = 0.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        mv = _clamp(self.speed / (110 * s), 0.0, 1.0)
        cx, cy = ce["x"], ce["y"] - 14 * s + 2.5 * s * math.sin(t * 2.0) * (1 - mv)
        R = 31 * s * (1 - 0.12 * sleep)
        ch, core = P["chrome"], P["core"]
        frame = _mix(ch, (0.0, 0.0, 0.0), 0.78)
        tones = self.tones(ch, _mix(ch, (0.0, 0.0, 0.0), 0.72))
        lit = core
        # the shell turns in ticks, like a gear
        if t >= self.tick_at:
            self.spin_goal += TAU / 30 * (1 if not conf else -2)
            self.tick_at = t + (0.35 if (mv > 0.2 or self.working(geo)) else 0.9) * (3.0 if sleep > 0.5 else 1.0)
        dt = min(self.dt, 0.05)
        self.spin_v += (220.0 * (self.spin_goal - self.spin) - 17.0 * self.spin_v) * dt
        self.spin += self.spin_v * dt
        c1, s1 = math.cos(self.spin), math.sin(self.spin)
        c2, s2 = math.cos(-0.45), math.sin(-0.45)
        band = (t % 7.0) / 1.6 * SWARM_RINGS - 3              # every 7 s the rings lift one by one and click back
        n = SWARM_N
        tx, ty = [0.0] * n, [0.0] * n
        nz_, fac = [0.0] * n, [0.0] * n
        hidden = [False] * n
        role = [-1] * n
        Lx, Ly, Lz = _UL
        f = self.fz                                                # crazy moment: it bursts into a cloud of plates
        for k, ((x, y, z), _e, _nn, _he, _hn, ring) in enumerate(self.slots):
            x, z = x * c1 - z * s1, x * s1 + z * c1
            y, z = y * c2 - z * s2, y * s2 + z * c2
            d = abs(ring - band)
            lift = 1.0 + (0.16 * (1.0 - d / 2.5) if d < 2.5 else 0.0)
            if f > 0.01:
                lift += f * self.burst[k]
            tx[k], ty[k] = cx + x * R * lift, cy + y * R * lift
            nz_[k] = z
            fac[k] = x * Lx + y * Ly + z * Lz
            hidden[k] = z < -0.15
        lay = self.limb_targets(geo, tx, ty, role, s, mv)
        for k in range(n):
            if role[k] >= 0:
                hidden[k] = False
        self.springs(tx, ty, hidden, role, cx, cy)
        self.hole = (cx, cy, R * 0.8)
        rb = R * 1.3 + R * 1.9 * max(f, self.fz_tail)              # the cloud (and the plates still flying home)
        self.fz_tail = max(f, self.fz_tail - self.dt * 0.8)
        bb = [(cx - rb, cy - rb), (cx + rb, cy + rb)]
        ground_ops(ops, geo, core, self.keep)
        self.shadow(ce["x"] + SV[0] * 30 * s, ce["y"] + SV[1] * 30 * s, R * 1.3, R * 1.0, 0.0, 0.28)
        ops.append(("radial_ellipse", cx, cy, R * 1.9, R * 1.9, 0.0, ((0.0, core + (_q(0.14 + 0.15 * hap),)), (1.0, core + (0.0,)))))
        self.keep(cx, cy, R * 1.9)
        self.draw_limbs(ops, lay, role, "legs", s, P, frame, tones, lit, bb)
        # the machine heart under the plates: dark metal, glowing rings turning inside
        self.ball(cx, cy, R * 0.9, R * 0.9, frame, gloss=0.35)
        for j in range(3):
            a = t * (0.7 + 0.4 * j) + j * 2.1
            ring = _ell_pts(cx, cy, R * (0.55 + 0.13 * j), R * (0.55 + 0.13 * j) * abs(math.cos(a)) + 0.5 * s, 0.6 * j, 28)
            ops.append(("line", ring + ring[:1], (1.2 + 1.2 * f) * s, core + (_q(min(1.0, 0.35 * (1 - 0.6 * sleep) + 0.6 * f)),)))
        if f > 0.02:                                               # the bare heart blazes
            ops.append(("radial_ellipse", cx, cy, R * 1.1, R * 1.1, 0.0, ((0.0, (1.0, 1.0, 1.0, _q(0.9 * f))), (0.3, core + (_q(0.7 * f),)), (1.0, core + (0.0,)))))
        # the shell: one fill per tone
        T = self.TONES
        buckets = [[] for _ in range(T + 1)]
        hot, warm = [], []
        px, py = self.ux, self.uy
        for k in range(n):
            if hidden[k] or role[k] >= 0:
                continue
            x, y, z = px[k], py[k], nz_[k]
            _p, (ex, ey, ez), (nx, ny, nz), he, hn, _ring = self.slots[k]
            ex, ez = ex * c1 - ez * s1, ex * s1 + ez * c1          # the plate's own axes turn with it
            ey = -ez * s2
            nx, nz = nx * c1 - nz * s1, nx * s1 + nz * c1
            ny = ny * c2 - nz * s2
            ex, ey, nx, ny = ex * he * R, ey * he * R, nx * hn * R, ny * hn * R
            buckets[self.tone_of(fac[k], T)].append([(x + ex + nx, y + ey + ny), (x - ex + nx, y - ey + ny),
                                                     (x - ex - nx, y - ey - ny), (x + ex - nx, y + ey - ny)])
            if k % 9 == 0 and z > 0.1:
                w = 0.5 + 0.5 * math.sin(t * 3.0 - (y - cy) / R * 3.0)
                if w > 0.5:
                    r_ = 0.55 * min(abs(he), abs(hn)) * R
                    (hot if w > 0.85 else warm).append(_circ(x, y, r_, r_ * max(0.3, z), 6))
        for b, quads in enumerate(buckets):
            if quads:
                ops.append(("polys", quads, tones[b] + (1.0,)))
        gl = 1.0 - 0.6 * sleep
        if warm:
            ops.append(("polys", warm, core + (_q(0.55 * gl),)))
        if hot:
            ops.append(("polys", hot, _mix(core, (1.0, 1.0, 1.0), 0.4) + (_q(0.95 * gl),)))
        self.motes_ops(ops, cx, cy, R, t, s, tones, bb)
        # the visor: two eyes of light, looking where it looks, blinking, ^ ^ when happy
        lu, lv = geo.get("look", (0.0, 0.0))
        eyes = geo.get("eyes") or []
        blink = (min(1.0, eyes[0][3]) if eyes else 1.0) * (1.0 - sleep)
        fx, fy = cx + lu * 7 * s, cy - 3 * s + lv * 5 * s
        ops.append(("poly", _rrect(fx, fy, 34 * s, 13 * s, 5 * s), (0.0, 0.0, 0.0, 0.75)))
        for sd in (-1, 1):
            ex, ey = fx + sd * 8.5 * s, fy
            ops.append(("radial_ellipse", ex, ey, 11 * s, 10 * s, 0.0, ((0.0, core + (_q(0.55 * gl),)), (1.0, core + (0.0,)))))
            if f > 0.3:                                            # wide open, round
                ops.append(("poly", _rrect(ex, ey, 9.5 * s, 9.5 * s, 4.7 * s), _mix(core, (1.0, 1.0, 1.0), 0.6) + (1.0,)))
                ops.append(("circle", ex + lu * 1.5 * s, ey + lv * 1.5 * s, 1.8 * s, (0.0, 0.0, 0.0, 1.0)))
            elif hap > 0.5:
                ops.append(("line", [(ex - 4 * s, ey + 2 * s), (ex, ey - 2.5 * s), (ex + 4 * s, ey + 2 * s)], 2.2 * s,
                            _mix(core, (1.0, 1.0, 1.0), 0.4) + (1.0,)))
            else:
                hh = max(0.9 * s, 8.0 * s * blink)
                ops.append(("poly", _rrect(ex, ey, 9.5 * s, hh, 2.2 * s), core + (1.0,)))
                if blink > 0.3:
                    ops.append(("poly", _rrect(ex + lu * 1.2 * s, ey + lv * 1.0 * s, 3.6 * s, hh * 0.55, 1.2 * s),
                                _mix(core, (1.0, 1.0, 1.0), 0.75) + (0.95,)))
        self.draw_limbs(ops, lay, role, "arms", s, P, frame, tones, lit, bb)
        self.claws(ops, geo, s, P, tones, lit, bb)
        self.keep_all(bb, 6 * s)
        return self.finish(geo, core)


# ------------------------------------------------------------------ mech --
# A cube robot of 864 small plates around a dark frame.  It turns toward where it looks in heavy
# ticks and every few seconds rolls a quarter turn to show another face - its face is not a face
# of the cube but a pattern of lit plates, so it moves over to whichever side looks at you.  A wave
# of plates pops out and clicks back now and then; walking, it unfolds eight jointed legs out of its
# own plates, working, an arm with a claw.

MECH_PALETTES = {
    "mech":        {"plate": (0.50, 0.53, 0.57), "alt": (0.30, 0.32, 0.35), "led": (1.0, 0.62, 0.18), "pattern": "frame"},
    "mech-hazard": {"plate": (0.98, 0.76, 0.10), "alt": (0.10, 0.10, 0.11), "led": (0.35, 0.92, 1.0), "pattern": "stripes"},
    "mech-ember":  {"plate": (0.17, 0.17, 0.19), "alt": (0.85, 0.30, 0.08), "led": (1.0, 0.45, 0.12), "pattern": "seams"},
    "mech-arctic": {"plate": (0.90, 0.93, 0.96), "alt": (0.55, 0.74, 0.92), "led": (0.30, 0.72, 1.0), "pattern": "frame"},
}
MECH_G = 12                                    # plates along a face edge
MECH_FACES = (((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0)), ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
              ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), ((0, -1, 0), (1, 0, 0), (0, 0, 1)), ((0, 1, 0), (1, 0, 0), (0, 0, -1)))
MECH_N = 6 * MECH_G * MECH_G


def _alt_tile(pattern, i, j, g):
    if pattern == "stripes":
        return (i + j) % 4 < 2
    if pattern == "seams":
        return i in (g // 2 - 1, g // 2) or j in (g // 2 - 1, g // 2)
    return i in (0, g - 1) or j in (0, g - 1)


def _octant(face, u, v):
    """Which of the cube's eight blocks (bits x, y, z) a point u, v of a face belongs to."""
    (N, A, B) = face
    p = [N[i] + A[i] * u + B[i] * v for i in range(3)]
    return (p[0] > 0) | (p[1] > 0) << 1 | (p[2] > 0) << 2


class Mech(_Units):
    PALETTES = MECH_PALETTES

    def __init__(self, name="mech"):
        super().__init__(name)
        self.init_units(MECH_N, 57)
        g = MECH_G
        self.slots = [(f, -1.0 + (2 * i + 1) / g, -1.0 + (2 * j + 1) / g, _alt_tile(self.P["pattern"], i, j, g))
                      for f in range(6) for j in range(g) for i in range(g)]
        self.octant = [_octant(MECH_FACES[f], u, v) for (f, u, v, _al) in self.slots]
        self.yaw = self.yaw_v = 0.0
        self.yaw_goal = 0.0
        self.turn_at = 8.0

    def __call__(self, geo):
        ops = self.begin(geo)
        s, t, P = geo["size"], geo["t"], self.P
        face = geo.get("face") or {}
        hap, conf, sleep = face.get("happy", 0.0), face.get("confused", 0.0), face.get("sleep", 0.0)
        ce = geo["core_ellipse"]
        mv = _clamp(self.speed / (110 * s), 0.0, 1.0)
        self.hop = getattr(self, "hop", 0.0) + self.dt * 9.0 * mv
        H = 25 * s
        cx = ce["x"]
        cy = ce["y"] - 14 * s - abs(math.sin(self.hop)) * 3 * s * mv + 1.5 * s * math.sin(t * 1.6) * (1 - mv)
        lu, lv = geo.get("look", (0.0, 0.0))
        if t >= self.turn_at:                                      # now and then: roll a quarter turn
            self.yaw_goal += math.pi / 2 * (1 if (int(t) % 3) else -1)
            self.turn_at = t + (9.0 if not sleep else 30.0)
        dt = min(self.dt, 0.05)
        goal = self.yaw_goal + _clamp(lu, -1.0, 1.0) * 0.38 + 0.25 * conf * math.sin(t * 9)
        self.yaw_v += (130.0 * (goal - self.yaw) - 10.5 * self.yaw_v) * dt
        self.yaw += self.yaw_v * dt
        cy_, sy_ = math.cos(self.yaw + 0.55), math.sin(self.yaw + 0.55)
        pitch = -0.5 + 0.06 * math.sin(self.hop * 2) * mv
        cp, sp = math.cos(pitch), math.sin(pitch)

        def rot(v):
            x, y, z = v
            x, z = x * cy_ - z * sy_, x * sy_ + z * cy_
            return (x, y * cp - z * sp, y * sp + z * cp)
        F = [(rot(N), rot(A), rot(B)) for (N, A, B) in MECH_FACES]
        f_ = self.fz                                               # crazy moment: it flies apart into eight blocks
        ex_ = 0.5 * H * f_
        OCT = [rot(((o & 1) * 2 - 1, (o >> 1 & 1) * 2 - 1, (o >> 2 & 1) * 2 - 1)) for o in range(8)]
        OCT = [(x * ex_, y * ex_) for (x, y, _z) in OCT]
        Lx, Ly, Lz = _UL
        vis = [Nr[2] > 0.02 for (Nr, _a, _b) in F]
        front = max(range(6), key=lambda f: F[f][0][2])
        plate, alt, led = P["plate"], P["alt"], P["led"]
        frame = _mix(plate, (0.0, 0.0, 0.0), 0.8)
        tones = self.tones(plate, _mix(plate, (0.0, 0.0, 0.0), 0.7))
        atones = self.tones(alt, _mix(alt, (0.0, 0.0, 0.0), 0.7))
        T = self.TONES
        n = MECH_N
        wave = (t % 6.0) / 1.2 * 3.0 - 1.5                       # every 6 s a diagonal wave of plates pops out
        tx, ty = [0.0] * n, [0.0] * n
        hidden = [False] * n
        role = [-1] * n
        pop = [0.0] * n
        for k, (f, u, v, _al) in enumerate(self.slots):
            (Nx, Ny, Nz), (Ax, Ay, _az), (Bx, By, _bz) = F[f]
            d = abs(u + v - wave)
            lift = 0.14 * (1.0 - d / 0.35) if d < 0.35 else 0.0
            pop[k] = lift
            ox, oy = OCT[self.octant[k]]
            tx[k] = cx + (Nx * (1.0 + lift) + Ax * u + Bx * v) * H + ox
            ty[k] = cy + (Ny * (1.0 + lift) + Ay * u + By * v) * H + oy
            hidden[k] = not vis[f]
        lay = self.limb_targets(geo, tx, ty, role, s, mv)
        for k in range(n):
            if role[k] >= 0:
                hidden[k] = False
        self.springs(tx, ty, hidden, role, cx, cy)
        self.hole = (cx, cy, H * 0.95)
        rb = H * 1.9 + H * 0.9 * max(f_, self.fz_tail)
        self.fz_tail = max(f_, self.fz_tail - self.dt * 0.8)
        bb = [(cx - rb, cy - rb), (cx + rb, cy + rb)]
        ground_ops(ops, geo, led, self.keep)
        self.shadow(ce["x"] + SV[0] * 28 * s, ce["y"] + SV[1] * 28 * s, H * 1.5, H * 1.1, 0.0, 0.32)
        ops.append(("radial_ellipse", cx, cy, H * 2.4, H * 2.4, 0.0, ((0.0, led + (_q(0.12 + 0.12 * hap),)), (1.0, led + (0.0,)))))
        self.keep(cx, cy, H * 2.4)
        self.draw_limbs(ops, lay, role, "legs", s, P, frame, tones, led, bb)
        if f_ > 0.02:                                              # the reactor inside, showing through the gaps
            ops.append(("radial_ellipse", cx, cy, H * 1.5, H * 1.5, 0.0,
                        ((0.0, (1.0, 1.0, 1.0, _q(f_))), (0.25, led + (_q(0.9 * f_),)), (1.0, led + (0.0,)))))
            arcs = []
            for m in range(5):
                a = t * 3.0 + m * TAU / 5
                pts = [(cx + math.cos(a + 0.4 * math.sin(t * 13 + m + j)) * H * 0.3 * j, cy + math.sin(a + 0.4 * math.sin(t * 11 + m * 2 + j)) * H * 0.3 * j)
                       for j in range(5)]
                arcs.append(pts)
            for pts in arcs:
                ops.append(("line", pts, 1.2 * s, _mix(led, (1.0, 1.0, 1.0), 0.6) + (_q(0.9 * f_),)))
        # the frame: each visible face a dark square the plates sit on (a quarter per block when it flies apart)
        for f in range(6):
            if vis[f]:
                (Nx, Ny, _nz), (Ax, Ay, _az), (Bx, By, _bz) = F[f]
                if f_ <= 0.02:
                    ops.append(("poly", [(cx + (Nx + Ax * a + Bx * b) * H, cy + (Ny + Ay * a + By * b) * H)
                                         for a, b in ((1.04, 1.04), (-1.04, 1.04), (-1.04, -1.04), (1.04, -1.04))], frame + (1.0,)))
                    continue
                quads = []
                for qa in (-1, 1):
                    for qb in (-1, 1):
                        ox, oy = OCT[_octant(MECH_FACES[f], qa * 0.5, qb * 0.5)]
                        quads.append([(cx + (Nx + Ax * a + Bx * b) * H + ox, cy + (Ny + Ay * a + By * b) * H + oy)
                                      for a, b in ((qa * 1.04, qb * 1.04), (0.0, qb * 1.04), (0.0, 0.0), (qa * 1.04, 0.0))])
                ops.append(("polys", quads, frame + (1.0,)))
        # the lit plates of the face: two eyes and a grille, on whichever side looks at you
        blink = (min(1.0, (geo.get("eyes") or [(0, 0, 0, 1.0)])[0][3])) * (1.0 - sleep)
        eyes = []
        for sd in (-1, 1):
            eyes.append((sd * 0.42 + lu * 0.16, -0.14 + lv * 0.12))

        def lit_tile(u, v):
            for eu, ev in eyes:
                du, dv = abs(u - eu), v - ev
                if f_ > 0.3:                                       # wide square eyes
                    if du < 0.24 and abs(dv) < 0.24:
                        return 2 if (du < 0.12 and abs(dv) < 0.12) else 1
                elif hap > 0.5:
                    if du < 0.3 and abs(dv + 0.5 * du - 0.06) < 0.1:
                        return 2
                elif sleep > 0.5:
                    if du < 0.24 and abs(dv - 0.08) < 0.08:
                        return 1
                elif du < 0.2 and abs(dv) < max(0.06, 0.3 * blink):
                    return 2 if (du < 0.1 and abs(dv) < 0.18) else 1
            if abs(v - 0.5) < 0.08 and abs(u) < 0.36:
                return 3                                           # the grille
            return 0
        g = MECH_G
        hs = 0.44 * 2.0 / g * H
        plates = [[] for _ in range(T + 1)]
        aplates = [[] for _ in range(T + 1)]
        bevel = [[] for _ in range(T + 1)]
        leds = [[], [], [], []]
        px, py = self.ux, self.uy
        ftone = [self.tone_of(Nr[0] * Lx + Nr[1] * Ly + Nr[2] * Lz, T) for (Nr, _a, _b) in F]
        for k, (f, u, v, al) in enumerate(self.slots):
            if hidden[k] or role[k] >= 0:
                continue
            (_nx, _ny, _nz), (Ax, Ay, _az), (Bx, By, _bz) = F[f]
            x, y = px[k], py[k]
            ax, ay, bx, by = Ax * hs, Ay * hs, Bx * hs, By * hs
            q = [(x + ax + bx, y + ay + by), (x - ax + bx, y - ay + by), (x - ax - bx, y - ay - by), (x + ax - bx, y + ay - by)]
            tn = min(T, ftone[f] + (1 if pop[k] > 0.05 else 0))
            L_ = lit_tile(u, v) if f == front else 0
            if L_:
                leds[L_].append(q)
                continue
            (aplates if al else plates)[tn].append(q)
            ax, ay, bx, by = ax * 0.62, ay * 0.62, bx * 0.62, by * 0.62
            ox, oy = (Ax + Bx) * hs * -0.12, (Ay + By) * hs * -0.12
            bevel[min(T, tn + 1)].append([(x + ox + ax + bx, y + oy + ay + by), (x + ox - ax + bx, y + oy - ay + by),
                                          (x + ox - ax - bx, y + oy - ay - by), (x + ox + ax - bx, y + oy + ay - by)])
        for b in range(T + 1):
            if plates[b]:
                ops.append(("polys", plates[b], tones[b] + (1.0,)))
            if aplates[b]:
                ops.append(("polys", aplates[b], atones[b] + (1.0,)))
        for b in range(T + 1):
            if bevel[b]:
                ops.append(("polys", bevel[b], (1.0, 1.0, 1.0, 0.16)))
        gl = 1.0 - 0.6 * sleep
        (Nx, Ny, _nz), (Ax, Ay, _az), (Bx, By, _bz) = F[front]
        for eu, ev in eyes:
            ox, oy = OCT[_octant(MECH_FACES[front], eu, ev)]
            ex, ey = cx + (Nx + Ax * eu + Bx * ev) * H + ox, cy + (Ny + Ay * eu + By * ev) * H + oy
            ops.append(("radial_ellipse", ex, ey, 12 * s, 12 * s, 0.0, ((0.0, led + (_q(0.5 * gl),)), (1.0, led + (0.0,)))))
        if leds[3]:
            ops.append(("polys", leds[3], led + (_q(0.35 + 0.3 * abs(math.sin(t * 4.0)) * (1 - sleep)),)))
        if leds[1]:
            ops.append(("polys", leds[1], led + (_q(gl),)))
        if leds[2]:
            ops.append(("polys", leds[2], _mix(led, (1.0, 1.0, 1.0), 0.55) + (_q(gl),)))
        self.draw_limbs(ops, lay, role, "arms", s, P, frame, tones, led, bb)
        self.claws(ops, geo, s, P, tones, led, bb)
        self.motes_ops(ops, cx, cy, H * 1.25, t, s, tones, bb)
        self.keep_all(bb, 6 * s)
        return self.finish(geo, led)


def s_(geo):
    return geo["size"]


AURA_SKINS = (Sunny, Ophan, Singularity, Eclipse, Obelisk, Conclave, Seal, Pendulum, Swarm, Mech)
AURA_PALETTES = {k: v for cls in AURA_SKINS for k, v in cls.PALETTES.items()}

SKINS = (("pavouk", "trigon", "trigon-zlato", "trigon-obsidian", "trigon-plazma")
         + tuple(SPIDER_PALETTES) + tuple(MASK_PALETTES) + tuple(AURA_PALETTES))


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
    for cls in AURA_SKINS:
        if name in cls.PALETTES:
            return cls(name)
    return Liquid()
