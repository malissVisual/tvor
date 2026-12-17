"""
skins.py - looks for the creature.  The simulation (spider_core.SpiderSim) stays the same for every
skin: walking, clicks, typing, scrolls, moods and sleep come from it.  A skin only turns the same
geometry into a different draw list (the ops format of spider_core.paint_ops).

  "pavouk"           the base ink spider (spider_core.paint_ops)
  "trigon"           a glass tetrahedron with an eye inside and three floating shards for hands
  "trigon-zlato", "trigon-obsidian", "trigon-plazma"   the same in other colours

Pick one with SPIDER_SKIN (default "pavouk").  Unknown names fall back to the spider.
"""
import math

import spider_core as sc

TAU = math.tau
SKINS = ("pavouk", "trigon", "trigon-zlato", "trigon-obsidian", "trigon-plazma")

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


def s_(geo):
    return geo["size"]


def painter(name=None):
    """Draw function geo -> ops for a skin name (see SKINS)."""
    name = (name or "pavouk").strip().lower()
    if name.startswith("trigon"):
        pal = name.split("-", 1)[1] if "-" in name else "aura"
        return Trigon(pal)
    return sc.paint_ops
