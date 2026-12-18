#!/usr/bin/env python3
"""
spider_core.py - pure-Python (stdlib only) simulation of the Web Spider creature.

The creature is an original liquid "ink" being: a glossy black wobbling core blob
with 8 fluid tendrils.  Under the hood every tendril is a 2-bone IK leg
(hip -> knee -> foot) whose tip is planted on the "ground" (screen, top-left
origin) and steps with an alternating tetrapod gait.  The renderers only draw
what `paint_ops(geometry)` returns, so overlay.py (AppKit) and
render_preview.py (cairo) look identical.

Protocol (one JSON object per line, see SPEC.md):
  {"cmd":"walk","id":..,"x":..,"y":..[,"speed":px/s]}         -> done
  {"cmd":"walk","id":..,"x":..,"y":..,"via":[[x,y],...]}  or  {"cmd":"path","id":..,"points":[[x,y],...]}
                                                              -> via(i)..., done   (z okna do okna přes
                                             společnou hranu / po viditelné ploše: projde body plynule, nestaví)
  {"cmd":"hop_edge","id":..,"out":[x,y],"in":[x,y][,"out_edge"|"in_edge":"L|R|T|B"][,"out_rect"|"in_rect":[x,y,w,h]]}
                                                              -> via, crossed, anchored, done   (krátký odchod
                                             za hranu jednoho displeje a příchod na hraně druhého; přenos jen
                                             mimo viditelnou plochu; povely přijaté mezitím (tap…) čekají ve
                                             frontě – jejich acky přijdou až po 'anchored')
  {"cmd":"omezit_pohyb","on":true|false}     omezený pohyb (zadání odd. 9): žádné toulání, hry, gesta ani bláznivé
                                             chvilky skinů, menší dech; krok, dotyk a pohled zůstanou čitelné
  {"cmd":"click"|"tap","id":..,"x":..,"y":..[,"leg":"L"|"R"]} -> tap, done
  {"cmd":"scroll","id":..,"dy":..,"ms":..[,"x":..,"y":..][,"leg":"L"|"R"]}
                                                              -> start, done
  {"cmd":"type","id":..,"x":..,"y":..,"w":..,"text":..[,"cps":..][,"cw":..]}
                                                              -> start, keys(from,to)..., done
  {"cmd":"say","text":..[,"for":s]}   {"cmd":"mode","mode":"wander|follow|rest"}
  {"cmd":"highlight","x":..,"y":..,"w":..,"h":..[,"for":s][,"rgb":[r,g,b]]}   (no ack; without w/h = clear)
  {"cmd":"mood","mood":"happy|confused|focused|neutral"}
  {"cmd":"wave","on":true,"dur":30}          waves one front leg at the owner (on:false stops)
  {"cmd":"absorb","x":..,"y":..[,"big":true][,"n":N]}   a piece of its work (a post it found, a comment it
                                             wrote) is torn off the screen at (x, y) and sucked into the core;
                                             n = how many trophies the stack shows once it has landed (no ack)
  {"cmd":"trophies","n":N}                   the stack of today's work next to the creature (0 = hidden)
  {"cmd":"retarget","id":<id of a queued/running click|tap|drag>,"x":..,"y":..}
                                                              -> retargeted   (the element moved: the task
                                             goes on to the new point; while approaching/aiming/reaching the
                                             tendril bends smoothly - no jump of the tip position or speed;
                                             a new point out of reach = the tip comes back and it walks again.
                                             After the touch (hold/retract, drag/release) it is too late:
                                             -> ignored.  Unknown id = no ack.  Bad x/y -> error and the task
                                             is cancelled - no tap.)
  {"cmd":"abort"|"cancel","id":..}                            -> cancelled   (the element was replaced:
                                             a queued/running task ends without 'tap'/'start' if it has not
                                             touched yet, the tendril withdraws smoothly.  Unknown id = no ack.)
  Bad coordinates in any task command (NaN, inf, None, missing) -> error, nothing happens.
  {"cmd":"stop"}  {"cmd":"quit"}                              (stop: every task -> cancelled)
Legacy v1 messages ({"x","y"}, {"say":..}, {"mode":..}, {"quit":true}) work too.
The renderer also calls sim.set_cursor(x, y) every frame (mouse pointer, screen coords).

Alive layer (no acks, never touches the real pointer): breathing, blinking, eyes following the
cursor/target, idle tendril sway, wander repertoire (look around, stretch, groom, peek from an edge,
curious taps), cursor flinch / curious poke, moods and sleep in rest mode.
"""
import bisect
import math
import random
from collections import deque

TAU = math.tau
SUBSTEP = 1.0 / 240.0          # fixed simulation step -> frame-rate independent
MAX_FRAME_DT = 0.1

# ----------------------------------------------------------------- look ----
WEB_AFTER = 300.0                       # po 5 min klidu si začne plést malou pavučinu
WEB_BUILD = 90.0                        # za jak dlouho je pavučina hotová
WEB_R = 62.0

PALETTE = {
    "ink":        (0.020, 0.024, 0.030, 1.0),    # glossy black liquid
    "ink_rim":    (0.06, 0.42, 0.24, 0.30),      # faint deep-green sheen around tendrils
    "core_rim":   (0.08, 0.55, 0.30, 0.22),
    "glow":       (0.05, 0.55, 0.28),            # inner glow (alpha per layer)
    "spec":       (1.0, 1.0, 1.0),               # specular (alpha per layer)
    "eye_glow":   (0.35, 1.0, 0.55, 0.28),
    "eye":        (0.62, 1.0, 0.72, 1.0),
    "shadow":     (0.0, 0.0, 0.0),
    "ripple":     (0.45, 1.0, 0.62),
    "bubble_bg":  (0.05, 0.06, 0.08, 0.93),
    "bubble_border": (0.55, 1.0, 0.68, 0.55),
    "bubble_text": (0.62, 1.0, 0.72, 1.0),
}
BUBBLE_FONT = 14.0
BUBBLE_PAD = 12.0
BUBBLE_MAX_W = 300.0
LIGHT = (-0.55, -0.83)          # light comes from top-left (unit-ish)
SHADOW_VEC = (0.30, 0.42)       # ground-shadow offset per px of height

LEG_NAMES = ["L1", "L2", "L3", "L4", "R1", "R2", "R3", "R4"]
GROUP_A = ("L1", "R2", "L3", "R4")
GROUP_B = ("R1", "L2", "R3", "L4")

CORE_RX, CORE_RY = 29.0, 24.0          # core blob half-axes (along heading / across)
HIP_ANG = (36.0, 72.0, 108.0, 144.0)   # deg from forward
HIP_R = 0.70                            # hip sits inside the blob
REST_ANG = (26.0, 64.0, 114.0, 152.0)
REST_D = 0.60                           # rest distance as fraction of leg reach
CURL_WRAP = 48.0                        # deg the curled tip wraps around the core
LEN_K = (1.0, 0.90, 0.86, 0.95)
FEMUR, TIBIA = 42.0, 53.0               # -> reach ~95 px (~3,3x menšího těla): krátké nožičky, kráčí
MAX_STRETCH = 1.5                       # task tendrils may stretch this much
BASE_W, TIP_W = 16.0, 2.3              # the tip is a visible pad, not a needle
WALK_SPEED, WANDER_SPEED, REST_SPEED = 780.0, 220.0, 620.0
CALM_HAPPY = 0.5                        # omezený pohyb: radost ve tváři nejvýš takhle (výraz ano, bláznění ne)
CALM_DIP_EVERY = 3.0                    # s - viz geometry(): skiny si bláznivou chvilku nenaplánují
PATH_PASS = 14.0                        # px - průjezdní bod cesty (walk via) je „projitý“ v téhle blízkosti
PATH_CORNER_MIN = 150.0                 # px/s - nejnižší rychlost v ostré zatáčce cesty (nezastaví se)
HOP_HIDE = 170.0                        # px - jak daleko za hranu displeje tvor odejde (celé tělo i chapadla zmizí)
HOP_SETTLE = 0.12                       # s - po příchodu stojí na všech oporách tak dlouho, pak 'anchored'
HOP_ANCHOR_MAX = 2.5                    # s - pojistka: 'anchored' nejpozději takhle po příchodu
HOP_DIST = 380.0                        # px - dál než tohle = daleký cíl: rychlejší chůze (FAR_SPEED), žádný skok
ACCEL = 1900.0
# Locomotion has two regimes.  Stepping looks smooth only while the tips move slowly, so the
# creature STEPS at up to STEP_SPEED and covers longer trips in a FLOW: the tendrils let go and
# stream behind the core (no stepping -> no strobing tips), then it lands and re-plants.
STEP_SPEED = 1000.0                     # px/s - fastest walk on planted tendrils
FAR_SPEED = 1000.0                      # px/s - chůze na daleký cíl (dál než HOP_DIST): víc krůčků, žádný skok
STEP_LEN = (30.0, 38.0)                 # px - délka kroku špičky pomalu / při STEP_SPEED (0,52–0,66 průměru těla
                                        # 2*CORE_RX = 58 px; zadání: 0,4–0,8)
STEP_T_MIN = 0.018                      # s - nejkratší přenos nožičky (kadence při plné rychlosti)
STEP_TIP_MAX = 2000.0                   # px/s - průměrná rychlost špičky v přenosu nejvýš (špička ×1,5)
FLOW_ON, FLOW_OFF = 1e9, 1e9 - 1.0      # tekuté „plazení“ vypnuto: tvor vždycky kráčí po nožičkách
FLOW_DIST = 1e9                         # (dlouhé cesty: rychlé krůčky, opravdu daleko skok)
TURN_RATE = 5.2                         # rad/s - fastest turn towards a task target (tendrils swirl along)
TURN_FLOW = 6.5                         # rad/s - heading follows the travel direction while flowing
TURN_ACC = 34.0                         # rad/s^2
SPIN_R = 110.0                          # px - tip radius that converts turn rate into tip speed
MAX_SCROLL = 260.0
CLICK_AIM_TOL = 0.12                    # rad - heading error accepted before a tap strike
SCROLL_AIM_TOL = 0.20                   # rad - heading error accepted before planting for a drag
CLICK_HOLD = 0.08                       # s - špička kliku leží na cíli (od ack 'tap'); zadání 60–110 ms
PLANT_T = 0.16                          # s - tendril plants on the page before a drag ('start')
RIPPLE_LIFE = 0.75
N_TEND = 18                             # samples along a tendril
N_BLOB = 40                             # samples around the core
DRIP_SNAP = 26.0                        # px a liquid strand stretches before it snaps
DROP_LIFE = 0.9
# "toss": a finding flies home - a small glowing droplet from the core to a point (the den), no ack
TOSS_MIN, TOSS_MAX = 0.42, 0.62        # s in the air (a longer way takes a little longer; ~0.5 s)
TOSS_GAP = 0.13                         # s between droplets thrown in one go
TOSS_LIMIT = 8                          # at most this many in the air / waiting
TOSS_R = 4.6                            # px droplet radius at size 1
TOSS_TRAIL = (0.025, 0.05, 0.08, 0.115, 0.155, 0.20)   # how far behind (fraction of the flight) the tail reaches
# "absorb": the creature sucks a piece of its work (a post it found, a comment it wrote) off the screen
SOUL_BIG, SOUL_SMALL = 2.3, 1.3         # s from tearing off to landing in the core
SOUL_TEAR = 0.28                        # fraction of the flight it only shivers / lifts off at the source
SOUL_GAP = 0.45                         # s between souls sucked in one go
SOUL_LIMIT = 6                          # at most this many in the air / waiting
SOUL_PARTS_BIG, SOUL_PARTS_SMALL = 9, 5 # wisps swirling around each soul
SOUL_RGB = (1.0, 1.0, 1.0)              # black & white like the den: white wisps, no colour
GULP_DECAY = 1.5                        # 1/s - the core swells after a soul lands and settles again
CHASE_CURSOR = False                    # tvor za kurzorem nechodí ani k němu nepřibíhá (majitel nechce); jen očima kouká
SHOW_TROPHY_STACK = False               # štos „N úlovků dnes“ u tvora na ploše (majitel nechce; počty jsou v Doupěti)
STRANOU_PRI_CTENI = True                # mezi akcemi (čte obrazovku) ustoupí z textu stranou
TROPHY_SHOWN = 10                       # cards drawn in the stack (more = only the number grows)
# "highlight": a glowing frame around a screen area the creature is looking at, no ack
HIGHLIGHT_DUR = 1.6                     # s a frame stays by default
HIGHLIGHT_MIN, HIGHLIGHT_MAX = 0.3, 30.0
HIGHLIGHT_FADE = 0.22                   # s fade in / out
HIGHLIGHT_LIMIT = 6                     # at most this many frames at once (the oldest goes first)
HIGHLIGHT_PAD = 6.0                     # px at size 1 the glow reaches outside the frame

# ---- typing ("type" command)
TYPE_RATE = 5.5                         # taps/s for short texts (one character per tap); zadání 4–7 dotyků/s
TYPE_RATE_LONG = 7.0                    # taps/s for texts longer than TYPE_LONG (chunks of several characters)
TYPE_LONG = 40                          # characters - from here on the faster cadence above
TYPE_MAX_RATE = 7.0                     # never drum faster than this (also with an explicit cps: chunks grow)
TYPE_MAX_DUR = 4.0                      # s - default typing never takes longer (chunks grow instead)
TYPE_CW = 8.0                           # px per character (page font) - caret advance model
TYPE_WINDUP = 0.14                      # s - both front tendrils rise before the first strike
TYPE_FIRST = 0.10                       # s - first contact after the wind-up
TYPE_MOVE_MAX = 0.22                    # s - longest travel of a tendril between two keys
TYPE_DONE_HOLD = 0.10                   # s - 'done' this long after the last 'keys'
TYPE_SPAN = 320.0                       # px - widest stretch of a field the tendrils drum on comfortably;
                                        # the caret model wraps back within min(w, TYPE_SPAN * size)
TAP_RIPPLE = 0.42                       # ripple scale of a key tap
# holografická klávesnice: tvor si ji „vytáhne“ před sebe a ťuká na ni (písmena jdou do pole)
KBD_ROWS = ("1234567890", "qwertzuiop", "asdfghjkl", "yxcvbnm,.")
KBD_W, KBD_H = 1.25, 0.50               # × reach - šířka / výška klávesnice
KBD_FADE = 0.22                         # s - náběh / zmizení hologramu
# visí na kurzoru: když majitel hýbe myší, tvor visí pod kurzorem na vlákně
HANG_D = 78.0                           # px pod kurzorem
HANG_SPEED = 900.0

# ---- alive layer
SLEEP_AFTER = 45.0                      # s in rest mode without commands -> falls asleep
FLINCH_R = 90.0                         # px - a moving cursor this close startles an idle creature
WAKE_R = 140.0                          # px - a moving cursor this close wakes a sleeping one
CURSOR_RECENT = 1.2                     # s - the cursor counts as "moving" this long after it moved
MOOD_DUR = 2.2                          # s - happy / confused last this long, then the base mood returns
BLINK_T = 0.14
Z_LIFE = 2.8                            # s - floating "z" of a sleeping creature
MOODS = ("happy", "confused", "focused", "neutral")


def _make_veins():
    """Fixed, original surface-ridge pattern of the core (normalised ellipse coords)."""
    rng = random.Random(4242)
    veins = []
    for k in range(6):
        a = TAU * k / 6 + rng.uniform(-0.3, 0.3)
        r = rng.uniform(0.12, 0.35)
        x, y = r * math.cos(a), r * math.sin(a)
        d = a + rng.uniform(-0.9, 0.9)
        pts = [(x, y)]
        for _ in range(5):
            d += rng.uniform(-0.7, 0.7)
            x += 0.15 * math.cos(d)
            y += 0.15 * math.sin(d)
            rr = math.hypot(x, y)
            if rr > 0.86:
                x, y = x / rr * 0.86, y / rr * 0.86
            pts.append((x, y))
        for _ in range(2):                  # Chaikin smoothing -> soft organic curves
            sm = [pts[0]]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                sm += [(0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by), (0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by)]
            sm.append(pts[-1])
            pts = sm
        veins.append(pts[::2])
    return veins


VEINS = _make_veins()
ACTIONS = ("walk", "click", "tap", "scroll", "jump", "type", "drag")


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def _num(v):
    """float() that refuses NaN/inf (a NaN target would poison the whole simulation)."""
    f = float(v)
    if not math.isfinite(f):
        raise ValueError("not a finite number: %r" % (v,))
    return f


def type_chunks(text, k):
    """Split text into consecutive chunks of ~k characters; a space ends a chunk early once it
    has at least half the size (so words stay together).  Returns [(a, b), ...] covering text."""
    out, a, n = [], 0, len(text)
    half = max(1, (k + 1) // 2)
    for i, ch in enumerate(text):
        size = i + 1 - a
        if size >= k or (ch == " " and size >= half) or i == n - 1:
            out.append((a, i + 1))
            a = i + 1
    return out


def type_plan(text, cps=None):
    """Chunking and contact cadence for the 'type' command.
    Returns (chunks, intervals): intervals[i] = seconds between contact i and contact i+1."""
    n = len(text)
    if n == 0:
        return [], []
    if cps:
        cps = clamp(float(cps), 1.0, 400.0)
        k = max(1, int(math.ceil(cps / TYPE_MAX_RATE - 1e-9)))
        chunks = type_chunks(text, k)
        total = n / cps
        # a space ends a chunk early -> more chunks than n/k; grow them until the cadence fits
        while len(chunks) > 1 and len(chunks) > TYPE_MAX_RATE * total + 1e-9 and k < n:
            k += 1
            chunks = type_chunks(text, k)
        total = max(total, len(chunks) / TYPE_MAX_RATE)          # (very short text at a huge cps)
    else:
        rate = TYPE_RATE_LONG if n > TYPE_LONG else TYPE_RATE
        max_taps = int(TYPE_MAX_DUR * rate)
        k = max(1, int(math.ceil(n / max_taps)))
        chunks = type_chunks(text, k)
        while len(chunks) > max_taps:
            k = max(k + 1, int(k * len(chunks) / max_taps))
            chunks = type_chunks(text, k)
        total = len(chunks) / rate
    m = len(chunks)
    if m < 2:
        return chunks, []
    # human-ish cadence: deterministic jitter, a short beat after a word
    w = []
    for i in range(m - 1):
        v = 1.0 + 0.15 * math.sin(i * 2.39 + 0.7) + 0.07 * math.sin(i * 5.1 + 1.3)
        a, b = chunks[i]
        if text[b - 1] == " ":
            v += 0.35
        w.append(v)
    span = total * (m - 1) / m
    k = span / sum(w)
    return chunks, [max(0.055, v * k) for v in w]


def angdiff(a, b):
    return (a - b + math.pi) % TAU - math.pi


def ease_io(t):
    """easeInOutCubic - the agent's JS scroll uses the same curve."""
    t = clamp(t, 0.0, 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def ease_scroll(t):
    """Easing of a page drag (the agent's JS scroll uses the same curve): smoothstep.
    Its peak speed is 1.5x the average - a cubic ease does most of the travel in a blink."""
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smooth(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ik2(hx, hy, fx, fy, l1, l2, bend):
    """Analytic two-bone IK. Returns (knee, foot); foot clamped into reach."""
    dx, dy = fx - hx, fy - hy
    d = math.hypot(dx, dy)
    if d < 1e-6:
        dx, dy, d = 1.0, 0.0, 1.0
    ux, uy = dx / d, dy / d
    dc = clamp(d, abs(l1 - l2) + 1e-3, (l1 + l2) * 0.9999)
    fx, fy = hx + ux * dc, hy + uy * dc
    a = (l1 * l1 - l2 * l2 + dc * dc) / (2 * dc)
    hh = math.sqrt(max(0.0, l1 * l1 - a * a))
    px, py = -uy, ux
    return (hx + ux * a + px * hh * bend, hy + uy * a + py * hh * bend), (fx, fy)


class Leg:
    __slots__ = ("name", "side", "idx", "group", "hip", "rest", "curl", "l1", "l2", "bend",
                 "fx", "fy", "z", "swing", "sw_t", "sw_T", "sx", "sy", "sz", "sw_lift",
                 "locked", "stretch", "phase", "drip", "over", "emerg", "work")

    def __init__(self, name, s):
        self.name = name
        self.side = -1 if name[0] == "L" else 1
        self.idx = int(name[1]) - 1
        self.group = 0 if name in GROUP_A else 1
        i, sd = self.idx, self.side
        k = LEN_K[i]
        self.l1, self.l2 = FEMUR * s * k, TIBIA * s * k
        th = math.radians(HIP_ANG[i])
        self.hip = (CORE_RX * HIP_R * math.cos(th) * s, sd * CORE_RY * HIP_R * math.sin(th) * s)

        def spot(ang, frac):
            a = math.radians(ang)
            r = (self.l1 + self.l2) * frac
            return (self.hip[0] + r * math.cos(a), self.hip[1] + sd * r * math.sin(a))
        self.rest = spot(REST_ANG[i], REST_D)
        # curled pose: the tip wraps around the blob surface, toward the back
        ca = math.radians(HIP_ANG[i] + CURL_WRAP)
        self.curl = (CORE_RX * 1.16 * math.cos(ca) * s, sd * CORE_RY * 1.16 * math.sin(ca) * s)
        # bend side: knee bulges away from the core centre (convex outward)
        best = None
        for b in (1, -1):
            (kx, ky), _ = ik2(self.hip[0], self.hip[1], self.rest[0], self.rest[1], self.l1, self.l2, b)
            dist = math.hypot(kx + 4 * s, ky)
            if best is None or dist > best[0]:
                best = (dist, b)
        self.bend = best[1]
        self.fx = self.fy = 0.0
        self.z = 0.0
        self.swing = False
        self.sw_t = self.sw_T = 0.0
        self.sx = self.sy = 0.0
        self.sz = 0.0                       # tip height when the current swing started
        self.sw_lift = 0.0
        self.locked = False
        self.stretch = 1.0
        self.phase = (i * 1.9 + (0.0 if sd < 0 else 0.8))
        self.drip = None                    # ground point a liquid strand still clings to
        self.over = False                   # drawn over the core (scratching itself)
        self.emerg = False                  # current swing is a single-leg (emergency/fidget) step
        self.work = 0.0                     # 0..1 - doing a task right now (drawn thicker, glowing tip)

    @property
    def reach(self):
        return self.l1 + self.l2


class SpiderSim:
    def __init__(self, screen_w, screen_h, size=1.0, seed=None, mode="follow"):
        self.w, self.h = float(screen_w), float(screen_h)
        self.s = s = clamp(float(size or 1.0), 0.3, 3.0)
        self.rng = random.Random(seed)
        self.t = 0.0
        self._acc = 0.0
        self.x, self.y = self.w * 0.5, self.h * 0.5
        self.angle = -math.pi / 2           # heading (screen radians, 0 = right, +pi/2 = down)
        self.vx = self.vy = 0.0
        self.omega = 0.0
        self.goal = None
        self.goal_speed = WALK_SPEED * s
        self.face = None
        self.leap = 0.0
        self.flow = False                  # tendrils streaming behind the core (fast travel)
        self.flow_t = 1.0                  # s since the current flow began
        self.grip = None                   # [x, y, alpha, holding(1/0), vy] - where a tendril grips the page
        self.thinking = False              # the AI is thinking: fidget, look around, pace (never stand frozen)
        self._think_t = 0.0
        self._think_wait = 0.0
        self._think_home = None
        self.zone = None                    # (x, y, w, h) okno, ve kterém tvor pracuje – drží se u něj
        self.zone_pauza = False             # vepředu je majitelova aplikace: pavouk uhne k okraji, nesedí mu na ní
        self.mode = mode if mode in ("wander", "follow", "rest") else "follow"
        self.perch = None
        self.curl = 1.0 if self.mode == "rest" else 0.0
        self.legs = [Leg(n, s) for n in LEG_NAMES]
        self.leg_by = {l.name: l for l in self.legs}
        self.step_T = 0.2
        self.last_group = 1
        self.bob = 0.0
        self.sway = 0.0
        self.act = 0.0
        self.jx = self.jy = 0.0             # jiggle (secondary motion of the liquid core)
        self.jvx = self.jvy = 0.0
        self._pvx = self._pvy = 0.0
        self.task = None
        self.queue = deque()
        self.ripples = []
        self.hang = None                   # (x, y) kurzoru, na kterém tvor visí (majitel hýbe myší)
        self.sel = None                    # (x0, y0, x1, y1) – majitel táhne myší výběr: tvor ho drží a natahuje
        self._sel_act = None
        self._sel_a = 0.0
        self.cursor_held = False
        self.plan = None                   # hologram s plánem úklidu (náhled rozložení oken)           # overlay: tvor právě nese skutečný kurzor (chapadlo = ruka)
        self.kbd = None                    # holografická klávesnice při psaní
        self.kbd_a = 0.0
        self.bubble = None                  # [text, t_start, t_end]
        self.quit = False
        self._ev = []
        self._last_side = 1
        self._scroll_side = 1
        self._wander_wait = 0.4
        self._wander_walking = False
        self._blink = 2.0
        self._blink2 = False
        self.drops = []                     # [x, y, age, r] droplets left when a strand snaps
        self.web_idle = 0.0                 # jak dlouho pavouk v klidu leží na místě (pavučina po WEB_AFTER s)
        self.web_k = 0.0                    # 0..1 jak hotová je malá pavučina
        self.web_at = None
        self.tosses = []                    # [x0, y0, x1, y1, t_start, dur, arc] findings flying home (x0 None = waiting)
        self._toss_next = 0.0
        self.highlights = []                # [x, y, w, h, age, dur, rgb|None] frames around screen areas
        self.souls = []                     # [x0, y0, t_start, dur, big, n_after|None, seed] work sucked into the core
        self._soul_next = 0.0
        self.trophies = 0                   # cards in the stack next to the creature (today's work, 0 = hidden)
        self._trophy_t = -1e9               # when the last card landed (it flashes)
        self.gulp = 0.0                     # 1 -> 0 after a soul lands: the core swells and settles
        # ---- alive layer
        self.cursor = None                  # mouse pointer (screen coords) fed by the renderer
        self._cursor_moved = -1e9           # sim time of the last pointer movement
        self.gest = None                     # idle gesture / reaction (only while no command runs)
        self.mood = "neutral"               # base mood: neutral | focused
        self.mood_tmp = None                # (happy|confused, t_end)
        self.m_happy = self.m_conf = self.m_focus = 0.0
        self.asleep = False
        self.sleep = 0.0                    # 0 awake .. 1 deep asleep (smoothed)
        self.sleep_after = SLEEP_AFTER
        self._quiet = 0.0                   # s in rest mode since the last command
        self.zs = []                        # [age, phase, size] floating "z" while asleep
        self._z_spawn = 0.0
        self.breath_ph = 0.0
        self.excite = 0.0                   # after a startle: wide eyes, fast breathing
        self.look_u = self.look_v = 0.0     # eye offset (local, -1..1)
        self._look_dir = (0.0, 0.0)         # idle saccade target (local direction)
        self._look_t = 1.0
        self.lean = 0.0                     # px the core leans toward the keys while typing
        self.kick = 0.0                     # per-key-tap body dip (decays)
        self.kick_side = 0
        self.tilt = 0.0                     # confused head tilt (rad)
        self.stretch_k = 0.0                # core elongation (stretch / waking up)
        self._wake_t = -1e9
        self._fidget = 3.0
        self._next_curious = 8.0
        self._last_flinch = -1e9
        self._last_peek = -1e9
        self._calm_dip = -1e9
        self._geo_t = 0.0
        self.omezit = False                 # omezit pohyb (zadání, odd. 9): žádné toulání, hry ani ozdobné akce
        self._goal_vc = None                # (goal, v) – průjezdní bod cesty: tělo jím projde rychlostí v, nezastaví
        self.hop = None                     # běžící přechod za hranu displeje (hop_edge) – vstupy čekají na 'anchored'
        self.reset_legs()

    # ------------------------------------------------------------ helpers --
    def to_world(self, u, v, x=None, y=None, ang=None):
        c, sn = math.cos(self.angle if ang is None else ang), math.sin(self.angle if ang is None else ang)
        return ((self.x if x is None else x) + u * c - v * sn,
                (self.y if y is None else y) + u * sn + v * c)

    def to_local(self, px, py):
        dx, dy = px - self.x, py - self.y
        c, sn = math.cos(self.angle), math.sin(self.angle)
        return dx * c + dy * sn, -dx * sn + dy * c

    def hip_world(self, l):
        return self.to_world(*l.hip)

    def _rest_local(self, l):
        k = smooth(self.curl)
        tight = 1.0 - 0.10 * self.sleep            # asleep -> curls tighter
        cu, cv = l.curl[0] * tight, l.curl[1] * tight
        return (l.rest[0] + (cu - l.rest[0]) * k, l.rest[1] + (cv - l.rest[1]) * k)

    def reset_legs(self):
        for l in self.legs:
            l.fx, l.fy = self.to_world(*self._rest_local(l))
            l.z = 0.0
            l.swing = False
            l.locked = False
            l.stretch = 1.0
            l.over = False
        if self.gest is not None:
            self.gest["legs"] = []

    def _ack(self, aid, event, **extra):
        if aid is None:
            return
        d = {"ack": aid, "event": event}
        d.update(extra)
        self._ev.append(d)

    @property
    def reach(self):
        return self.leg_by["L1"].reach

    @property
    def busy(self):
        return self.task is not None or bool(self.queue)

    def set_perch(self, x, y=None):
        """Where the creature rests in 'rest' mode (e.g. top edge of the launcher panel)."""
        if x is None:
            self.perch = None
        else:
            self.perch = (float(x), float(y))

    def set_hang(self, x, y=None):
        """Majitel hýbe myší: tvor visí na vlákně pod kurzorem (None = pustit)."""
        if x is None or y is None:
            self.hang = None
        else:
            self.hang = (float(x), float(y))

    def set_selection(self, x0, y0=None, x1=None, y1=None):
        """Majitel táhne myší (výběr, roztahování): tvor chytne oba konce předními chapadly a natahuje to."""
        if x0 is None or y0 is None or x1 is None or y1 is None:
            self.sel = None
        else:
            self.sel = (float(x0), float(y0), float(x1), float(y1))

    def holding_leg(self):
        """Chapadlo, které právě drží kurzor („torčku“): při kliku to, kterým klikne, jinak pravé přední.
        None = kurzor nedrží (píše na klávesnici, scrolluje, táhne)."""
        t = self.task
        if t is not None:
            k = t.get("kind")
            if k in ("click", "tap") and "side" in t:
                return self._task_leg(t["side"])
            if k not in ("walk",):
                return None
        if self.kbd is not None:
            return None
        return self.leg_by["R1"]

    def set_cursor(self, x, y=None):
        """Mouse pointer position (screen coords, top-left origin) - call every frame.
        None = unknown.  Only drives the eyes and the idle reactions; never produces acks."""
        if x is None or y is None:
            self.cursor = None
            return
        try:
            x, y = _num(x), _num(y)
        except (TypeError, ValueError):
            return
        c = self.cursor
        if c is not None and math.hypot(x - c[0], y - c[1]) > 0.5:
            self._cursor_moved = self.t
        self.cursor = (x, y)

    @property
    def current_mood(self):
        return self.mood_tmp[0] if self.mood_tmp else self.mood

    def _cursor_recent(self, within=CURSOR_RECENT):
        return self.cursor is not None and self.t - self._cursor_moved < within

    # ----------------------------------------------------------- protocol --
    def handle(self, m):
        """Process one command dict. Returns acks to emit immediately."""
        self._ev = []
        try:
            self._handle(m)
        except Exception as e:  # never die on a bad command
            aid = m.get("id") if isinstance(m, dict) else None
            self._ack(aid, "error", msg=str(e)[:200])
        out, self._ev = self._ev, []
        return out

    def _handle(self, m):
        if not isinstance(m, dict):
            return
        self._note_command()
        c = m.get("cmd") or m.get("op") or m.get("type") or m.get("action")
        if not c:                                  # ---- legacy v1 messages
            if m.get("quit"):
                self.quit = True
                return
            if "mode" in m:
                self._set_mode(m["mode"])
            if "say" in m:
                self._say(m["say"], m.get("for"))
            if "x" in m and "y" in m:
                self._enqueue({"kind": "walk", "id": m.get("id"), "x": _num(m["x"]), "y": _num(m["y"]),
                               "speed": m.get("speed"), "jump": bool(m.get("jump")), "legacy": m.get("id") is None})
            return
        c = str(c).lower()
        aid = m.get("id")
        if c == "quit":
            self.quit = True
        elif c == "say":
            self._say(m.get("text", m.get("say", "")), m.get("for"))
        elif c == "mode":
            self._set_mode(m.get("mode", "follow"))
        elif c == "mood":
            self._set_mood(m.get("mood", "neutral"))
        elif c == "wave":                          # the creature waves at the owner (it needs an answer)
            if m.get("on", True):
                self._start_act("wave", dur=_num(m.get("dur", 30)))
            elif self.gest is not None and self.gest["kind"] == "wave":
                self._abort_act()
        elif c == "retarget":
            self._retarget(aid, m)
        elif c in ("abort", "cancel"):
            self._abort(aid)
        elif c == "stop":
            self._cancel_all()
            self.highlights = []
        elif c == "highlight":
            self._highlight(m)
        elif c == "toss":
            x, y = m.get("x"), m.get("y")
            if x is not None and y is not None:    # no target = nowhere to fly (overlay.py fills in its panel)
                self._toss(_num(x), _num(y))
        elif c == "absorb":
            x, y = m.get("x"), m.get("y")
            if x is not None and y is not None:    # no source = nothing to suck in (overlay.py fills it in)
                n = m.get("n")
                self._absorb(_num(x), _num(y), bool(m.get("big")), None if n is None else int(_num(n)))
        elif c == "zone":                          # pracuje v jednom okně: toulá se a čeká jen u něj
            r = m.get("rect")
            self.zone = (tuple(float(_num(v)) for v in r[:4]) if isinstance(r, (list, tuple)) and len(r) >= 4
                         else None)
            self.zone_app = str(m.get("app") or "com.google.Chrome")   # čí okno to je (pauza, když je vepředu jiné)
        elif c == "trophies":
            self.trophies = int(clamp(_num(m.get("n", 0)), 0, 999))
        elif c == "think":
            on = m.get("on", True)
            self.thinking = bool(on) and str(on).lower() not in ("0", "false", "off", "no")
            self.think_kind = "wait" if m.get("kind") == "wait" else "think"   # wait = čeká na načtení stránky
            self._think_t = 0.0
            self._think_wait = 0.25
        elif c in ("walk", "jump", "path"):
            via = m.get("via") if m.get("via") is not None else m.get("points", m.get("path"))
            pts = self._pts(via) if via is not None else []
            if m.get("x") is not None or m.get("y") is not None or c != "path":
                pts.append(self._pt((m.get("x"), m.get("y"))))
            if not pts:
                raise ValueError("path needs points")
            t = {"kind": "walk", "id": aid, "x": pts[-1][0], "y": pts[-1][1],
                 "speed": m.get("speed"), "jump": c == "jump" or bool(m.get("jump")), "legacy": False}
            if len(pts) > 1 and not t["jump"]:
                t["pts"] = pts
            self._enqueue(t)
        elif c == "hop_edge":
            o, i = self._pt(m.get("out")), self._pt(m.get("in"))
            self._enqueue({"kind": "hop", "id": aid, "out": o, "in": i, "x": i[0], "y": i[1],
                           "out_dir": self._edge_dir(o, m.get("out_edge"), m.get("out_rect")),
                           "in_dir": self._edge_dir(i, m.get("in_edge"), m.get("in_rect")),
                           "speed": m.get("speed")})
        elif c in ("omezit_pohyb", "reduce_motion"):
            self._set_omezit(m.get("on", True))
            self._ack(aid, "done", on=self.omezit)
        elif c in ("click", "tap"):
            self._enqueue({"kind": "click", "id": aid, "x": _num(m["x"]), "y": _num(m["y"]),
                           "leg": m.get("leg"), "speed": m.get("speed")})
        elif c == "scroll":
            x, y = m.get("x"), m.get("y")
            ymin, ymax = m.get("ymin"), m.get("ymax")
            band = ymin is not None and ymax is not None and _num(ymax) - _num(ymin) > 40
            self._enqueue({"kind": "scroll", "id": aid, "dy": _num(m.get("dy", 0)),
                           "ms": _num(m.get("ms", 600)), "leg": m.get("leg"),
                           "ymin": _num(ymin) if band else None, "ymax": _num(ymax) if band else None,
                           "x": None if x is None or y is None else _num(x),
                           "y": None if x is None or y is None else _num(y), "speed": m.get("speed")})
        elif c == "plan":
            try:
                self.plan = None if (not m.get("rects") and not m.get("hide")) else {"rects": [tuple(r) for r in (m.get("rects") or [])][:6],
                             "old": [tuple(r) for r in (m.get("old") or [])][:6],
                             "hide": int(_num(m.get("hide", 0))), "t0": self.t,
                             "dur": clamp(_num(m.get("dur", 2.5)), 0.5, 90.0)}
            except (TypeError, ValueError):
                self.plan = None
        elif c == "drag":
            self._enqueue({"kind": "drag", "id": aid, "x": _num(m["x"]), "y": _num(m["y"]),
                           "dx": _num(m.get("dx", 0)), "dy": _num(m.get("dy", 0)),
                           "ms": clamp(_num(m.get("ms", 700)), 80.0, 8000.0), "leg": m.get("leg"),
                           "speed": m.get("speed")})
        elif c == "caret":
            at, xr = m.get("at"), m.get("xr")
            self._caret(aid, _num(m["x"]), _num(m["y"]), None if at is None else int(_num(at)),
                        None if xr is None else _num(xr))
        elif c == "type":
            text = m.get("text", "")
            text = "" if text is None else str(text)
            cps = m.get("cps")
            cps = _num(cps) if cps not in (None, "", 0) else None
            cw = m.get("cw")
            cw = clamp(_num(cw), 2.0, 40.0) if cw not in (None, "", 0) else TYPE_CW
            w = m.get("w")
            w = max(0.0, _num(w)) if w is not None else len(text) * cw + 16.0
            self._enqueue({"kind": "type", "id": aid, "x": _num(m["x"]), "y": _num(m["y"]), "w": w,
                           "text": text, "cps": cps if cps and cps > 0 else None, "cw": cw,
                           "speed": m.get("speed")})
        else:
            self._ack(aid, "error", msg="unknown cmd %r" % c)

    @staticmethod
    def _pt(p):
        """[x, y] → (x, y) s konečnými čísly (jinak ValueError → ack error)."""
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError("bad point %r" % (p,))
        x, y = _num(p[0]), _num(p[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("bad point %r" % (p,))
        return (x, y)

    def _pts(self, via):
        if not isinstance(via, (list, tuple)):
            raise ValueError("via must be a list of [x, y]")
        if len(via) > 64:
            raise ValueError("via: at most 64 points")
        return [self._pt(p) for p in via]

    def _edge_dir(self, p, edge=None, rect=None):
        """Jednotkový směr VEN z displeje u bodu p na jeho hraně: podle edge (L/R/T/B), jinak podle nejbližší
        hrany obdélníku rect [x, y, w, h] (výchozí = plocha simulace)."""
        dirs = {"L": (-1.0, 0.0), "R": (1.0, 0.0), "T": (0.0, -1.0), "B": (0.0, 1.0)}
        e = str(edge or "").strip()[:1].upper()
        if e in dirs:
            return dirs[e]
        try:
            rx, ry, rw, rh = (float(_num(v)) for v in rect[:4])
        except (TypeError, ValueError, IndexError):
            rx, ry, rw, rh = 0.0, 0.0, self.w, self.h
        x, y = p
        d = {"L": abs(x - rx), "R": abs(rx + rw - x), "T": abs(y - ry), "B": abs(ry + rh - y)}
        return dirs[min(d, key=d.get)]

    def _set_omezit(self, on):
        on = bool(on) and str(on).strip().lower() not in ("0", "false", "off", "no", "ne")
        self.omezit = on
        if not on:
            return
        if self.gest is not None and self.gest["kind"] != "wave":   # mávnutí = kontakt s majitelem, zůstane
            self._abort_act()
        if self.task is None:
            if self._wander_walking or self.hang is not None or self.sel is not None:
                self.goal = None
            self._wander_walking = False
        if self._sel_act is not None:
            self._release_legs(self._sel_act)
            self._sel_act = None
        self.web_idle = 0.0

    def _note_command(self):
        """Any command counts as activity: resets the sleep timer and wakes the creature."""
        self._quiet = 0.0
        if self.asleep:
            self._wake(stretch=False)

    def _wake(self, stretch=True):
        was = self.asleep
        self.asleep = False
        self._quiet = 0.0
        if was:
            self._wake_t = self.t
            self._blink = 0.05                     # eyes open with a quick blink
            self._blink2 = True
            self.excite = max(self.excite, 0.4)
            if stretch and self.task is None and not self.queue and not self.omezit:
                self._start_act("stretch", wake=True)

    def _set_mood(self, mood):
        mood = str(mood or "neutral").lower()
        if mood not in MOODS:
            raise ValueError("unknown mood %r" % mood)
        if mood in ("happy", "confused"):
            self.mood_tmp = (mood, self.t + MOOD_DUR)
            if self.task is None and not self.queue and not self._fleeing() and not self.omezit:
                self._start_act("happy" if mood == "happy" else "scratch")
        else:
            self.mood = mood
            self.mood_tmp = None
            if self.gest is not None and self.gest["kind"] in ("happy", "scratch"):
                self._abort_act()

    def _toss(self, x, y):
        """A finding flies home: a small glowing droplet leaves the core and lands at (x, y) about half a
        second later, along an arc.  Purely visual: no ack, no task - the creature keeps doing its work.
        Several in a row leave one after another."""
        if len(self.tosses) >= TOSS_LIMIT:
            return
        t0 = max(self.t, self._toss_next)
        self._toss_next = t0 + TOSS_GAP
        self.tosses.append([None, None, clamp(x, 0.0, self.w), clamp(y, 0.0, self.h), t0, 0.0, 0.0])

    def _absorb(self, x, y, big, n_after=None):
        """A piece of the creature's work (a post it found, a comment it wrote) is torn off the screen at (x, y)
        and sucked into the core along a swirl: a ghost card with wisps, the core swells as it swallows it and
        (big + n_after) the stack of today's work grows by a card.  Purely visual: no ack, no task."""
        if len(self.souls) >= SOUL_LIMIT:
            if n_after is not None:
                self.trophies = int(clamp(n_after, 0, 999))
            return
        t0 = max(self.t, self._soul_next)
        dur = SOUL_BIG if big else SOUL_SMALL
        self._soul_next = t0 + SOUL_GAP
        seed = random.random() * TAU
        n_after = None if n_after is None else int(clamp(n_after, 0, 999))
        self.souls.append([clamp(x, 0.0, self.w), clamp(y, 0.0, self.h), t0, dur, bool(big), n_after, seed])
        self.excite = max(self.excite, 0.5)       # wide eyes: it noticed something tasty

    def _update_souls(self, h):
        keep = []
        for so in self.souls:
            if self.t - so[2] < so[3]:
                keep.append(so)
                continue
            self.gulp = 1.0 if so[4] else max(self.gulp, 0.55)     # swallowed
            self.excite = max(self.excite, 0.8 if so[4] else 0.5)
            self.ripples.append([self.x, self.y, 0.0, 1.1 if so[4] else 0.6])
            if so[5] is not None:
                if so[5] > self.trophies:
                    self._trophy_t = self.t
                self.trophies = so[5]
        self.souls = keep

    @staticmethod
    def _soul_path(x0, y0, x1, y1, e, bend):
        """Point on the way from the source to the core at eased progress e: a curve that bulges sideways."""
        dx, dy = x1 - x0, y1 - y0
        d = math.hypot(dx, dy) or 1.0
        px, py = -dy / d, dx / d
        k = bend * math.sin(math.pi * e)
        return x0 + dx * e + px * k, y0 + dy * e + py * k

    def _highlight(self, m):
        """A frame around a screen area (what the creature is looking at / about to touch).  Purely visual:
        no ack, no task.  Without a usable w/h (or with "clear") every frame goes away."""
        if m.get("clear") or m.get("w") is None or m.get("h") is None:
            self.highlights = []
            return
        x, y, w, h = _num(m.get("x", 0)), _num(m.get("y", 0)), _num(m["w"]), _num(m["h"])
        if not all(math.isfinite(v) for v in (x, y, w, h)):
            raise ValueError("highlight needs finite x, y, w, h")
        if w < 0:
            x, w = x + w, -w
        if h < 0:
            y, h = y + h, -h
        x0, y0 = clamp(x, 0.0, self.w), clamp(y, 0.0, self.h)       # only the part that is on screen
        x1, y1 = clamp(x + w, 0.0, self.w), clamp(y + h, 0.0, self.h)
        if x1 - x0 < 2.0 or y1 - y0 < 2.0:
            return
        dur = m.get("for")
        dur = HIGHLIGHT_DUR if dur in (None, "") else clamp(_num(dur), HIGHLIGHT_MIN, HIGHLIGHT_MAX)
        rgb = m.get("rgb")
        try:
            rgb = tuple(clamp(_num(v), 0.0, 1.0) for v in rgb)[:3] if rgb is not None else None
        except (TypeError, ValueError):
            rgb = None
        if rgb is not None and len(rgb) != 3:
            rgb = None
        same = [hl for hl in self.highlights if abs(hl[0] - x0) < 1 and abs(hl[1] - y0) < 1
                and abs(hl[2] - (x1 - x0)) < 1 and abs(hl[3] - (y1 - y0)) < 1]
        if same:                                     # the same area again: keep it lit, no second frame
            hl = same[0]
            left = hl[5] - hl[4]
            hl[4] = min(hl[4], HIGHLIGHT_FADE)
            hl[5] = hl[4] + max(left, dur)
            hl[6] = rgb
            return
        self.highlights.append([x0, y0, x1 - x0, y1 - y0, 0.0, dur, rgb])
        if len(self.highlights) > HIGHLIGHT_LIMIT:
            self.highlights = self.highlights[-HIGHLIGHT_LIMIT:]

    def _update_tosses(self):
        keep = []
        for ts in self.tosses:
            if self.t < ts[4]:                       # still waiting for its turn
                keep.append(ts)
                continue
            if ts[0] is None:                        # leaves the core where the creature is right now
                ts[0], ts[1] = self.x, self.y
                d = math.hypot(ts[2] - ts[0], ts[3] - ts[1])
                ts[5] = clamp(0.34 + d / 4000.0, TOSS_MIN, TOSS_MAX)
                ts[6] = clamp(0.22 * d, 26.0 * self.s, 150.0 * self.s)
            if self.t - ts[4] < ts[5]:
                keep.append(ts)
            else:                                    # landed: a small splash where the finding went
                self.ripples.append([ts[2], ts[3], 0.0, 0.55])
        self.tosses = keep

    @staticmethod
    def _toss_at(ts, p):
        """Point of a toss at progress p (0..1): straight line + a parabola bulging screen-up."""
        p = clamp(p, 0.0, 1.0)
        q = p * p * (3.0 - 2.0 * p) * 0.35 + p * 0.65          # leaves fast, a touch of ease
        return (ts[0] + (ts[2] - ts[0]) * q, ts[1] + (ts[3] - ts[1]) * q - ts[6] * 4.0 * q * (1.0 - q))

    def _say(self, text, dur=None):
        text = str(text or "").strip()
        if not text:
            self.bubble = None
            return
        try:
            dur = float(dur) if dur is not None else 7.0
        except (TypeError, ValueError):
            dur = 7.0
        self.bubble = [text[:400], self.t, self.t + clamp(dur, 0.5, 120.0)]

    def _set_mode(self, mode):
        mode = str(mode).lower()
        if mode not in ("wander", "follow", "rest"):
            return
        self._mode_back = None
        if mode != self.mode:
            keep = self.gest is not None and self.gest["kind"] in ("happy", "scratch") and mode != "wander"
            if not keep:
                self._abort_act()
            if self.task is None:
                self.goal = None
                self.face = None
                self._wander_walking = False
        self.mode = mode
        self._wander_wait = 0.3

    def _enqueue(self, t):
        if self.gest is not None:
            self._abort_act()
        if t["kind"] != "walk" or not t.get("legacy"):
            if self.mode != "follow":
                if self.mode == "rest" and self.curl > 0.4:
                    self.leap = 0.5        # jump out of the curled resting pose
                self._mode_back = self.mode    # po povelu (úklid…) se vrátí do klidu, ne za myší
                self._mode_idle = 0.0
                self.mode = "follow"
                if self.task is None:
                    self.goal = None
                    self.face = None
        else:
            # legacy position stream: retarget, never pile up
            if self.task is not None and self.task["kind"] == "walk" and self.task.get("legacy"):
                self.task["x"], self.task["y"] = t["x"], t["y"]
                self.task["ph"] = "start"
                return
            for q in self.queue:
                if q["kind"] == "walk" and q.get("legacy"):
                    q["x"], q["y"] = t["x"], t["y"]
                    return
            if self.mode == "wander":
                self.mode = "follow"
                if self.task is None:
                    self.goal = None
        t["ph"] = "start"
        self.queue.append(t)
        while len(self.queue) > 12:
            old = self.queue.popleft()
            self._ack(old.get("id"), "dropped")

    def _cancel_all(self):
        for q in self.queue:
            self._ack(q.get("id"), "cancelled")
        self.queue.clear()
        if self.task:
            self._ack(self.task.get("id"), "cancelled")
            hop = self.task if self.task.get("kind") == "hop" else None
            self._end_task()
            if hop is not None:
                self._hop_cancelled(hop)
        self.goal = None
        self.face = None

    def _find_task(self, aid):
        """The queued or running task with this id (None = finished / never was)."""
        if aid is None:
            return None
        if self.task is not None and self.task.get("id") == aid:
            return self.task
        for q in self.queue:
            if q.get("id") == aid:
                return q
        return None

    def _tip_vel(self, l, t):
        """Current tip velocity of a task tendril (from its last substep)."""
        pp = t.get("_pp")
        if not pp:
            return 0.0, 0.0
        return (l.fx - pp[0]) / SUBSTEP, (l.fy - pp[1]) / SUBSTEP

    def _retarget(self, aid, m):
        """The element moved: the click/tap/drag task `aid` goes on to the new point (zadání 3/3, 5/5)."""
        t = self._find_task(aid)
        if t is None:
            return
        try:
            nx, ny = _num(m["x"]), _num(m["y"])
        except (KeyError, TypeError, ValueError) as e:
            self._abort(aid, event="error", msg="retarget: %s" % (str(e)[:160] or "bad x/y"))
            return
        if t["kind"] not in ("click", "drag"):
            self._ack(aid, "ignored", cmd="retarget", ph=t.get("ph"))
            return
        ph = t.get("ph", "start")
        if ph in ("start", "approach", "aim"):
            t["x"], t["y"] = nx, ny
            if t is self.task:
                t["ph"] = "start"                  # plans the walk anew; the body keeps its momentum
        elif ph in ("reach", "unreach"):
            l = self._task_leg(t["side"])
            vx, vy = self._tip_vel(l, t)
            t["x"], t["y"] = nx, ny
            t["sx"], t["sy"] = l.fx, l.fy          # a new arc from where the tip is right now...
            t["v0"] = (vx, vy)                     # ...leaving with the speed it has (no kink)
            t["z0"] = l.z
            t["tt"] = 0.0
            hx, hy = self.hip_world(l)
            if math.hypot(nx - hx, ny - hy) > 0.95 * MAX_STRETCH * l.reach:
                t["ph"] = "unreach"                # too far for this pose: back home, then walk there
                t["rdur"] = 0.24
            else:
                t["ph"] = "reach"
                t["rdur"] = clamp(0.16 + math.hypot(nx - l.fx, ny - l.fy) / (1500.0 * self.s), 0.2, 0.4)
        else:                                      # touched already (hold / retract / drag / release)
            self._ack(aid, "ignored", cmd="retarget", ph=ph)
            return
        self._ack(aid, "retargeted", x=round(nx, 1), y=round(ny, 1), ph=ph)

    def _abort(self, aid, event="cancelled", **extra):
        """The element was replaced: drop the task `aid` - no tap if it has not touched yet."""
        t = self._find_task(aid)
        if t is None:
            return
        if t is not self.task:
            self.queue.remove(t)
            self._ack(aid, event, **extra)
            return
        self._ack(aid, event, ph=t.get("ph"), **extra)
        if self.grip is not None:
            self.grip[3] = 0.0                     # a held grip lets go (the mark fades)
        self.goal = None
        hop = t if t.get("kind") == "hop" else None
        self._end_task()                           # locked tendrils swing home smoothly
        if hop is not None:
            self._hop_cancelled(hop)

    def _end_task(self):
        self.task = None
        self._goal_vc = None
        self.face = None
        for l in self.legs:
            if l.locked:
                l.locked = False
                l.over = False                      # (the stretch shrinks back smoothly in _gait)
                self._start_swing(l, lift=10 * self.s, emerg=True)
                hx, hy = self.hip_world(l)
                d = math.hypot(l.fx - hx, l.fy - hy)
                l.sw_T = clamp(0.16 + d / (900.0 * self.s), 0.2, 0.42)    # a far tip takes its time home

    # -------------------------------------------------------------- update --
    def update(self, dt):
        """Advance by dt seconds (any frame rate). Returns acks that happened."""
        self._ev = []
        try:
            dt = float(dt)
        except (TypeError, ValueError):
            dt = 0.0
        if not (dt > 0):
            dt = 0.0
        self._acc += min(dt, MAX_FRAME_DT)
        while self._acc >= SUBSTEP - 1e-9:
            self._acc -= SUBSTEP
            self._step(SUBSTEP)
        out, self._ev = self._ev, []
        return out

    def _step(self, h):
        self.t += h
        self._run_tasks(h)
        self._move_body(h)
        self._gait(h)
        self._secondary(h)
        self._alive(h)
        self._update_drips(h)
        if self.tosses:
            self._update_tosses()
        if self.souls:
            self._update_souls(h)
        if self.gulp > 0.0:
            self.gulp = max(0.0, self.gulp - h * GULP_DECAY)
        busy = self.task is not None
        kw = min(1.0, h * 11.0)
        for l in self.legs:
            l.work += ((1.0 if (busy and l.locked) else 0.0) - l.work) * kw
        if self.grip is not None and self.grip[3] <= 0.0:       # released: the grip mark fades
            self.grip[2] -= h * 4.0
            if self.grip[2] <= 0.0:
                self.grip = None
        if self.ripples:
            for r in self.ripples:
                r[2] += h
            self.ripples = [r for r in self.ripples if r[2] < RIPPLE_LIFE]
        if self.highlights:
            for hl in self.highlights:
                hl[4] += h
            self.highlights = [hl for hl in self.highlights if hl[4] < hl[5]]
        if self.bubble and self.t > self.bubble[2]:
            self.bubble = None
        self._sel_a = clamp(self._sel_a + (h if self.sel is not None else -h) / 0.18, 0.0, 1.0)
        if self.sel is not None:
            self._sel_last = self.sel
        if self.task is not None and self._sel_act is not None:
            self._release_legs(self._sel_act)
            self._sel_act = None
        if self.kbd is not None:
            t = self.task
            on = t is not None and t.get("kind") == "type" and t.get("kbd") and t.get("ph") in ("aim", "windup", "typing")
            self.kbd_a = clamp(self.kbd_a + (h if on else -h) / KBD_FADE, 0.0, 1.0)
            for k in self.kbd["keys"]:
                if k[5] > 0.0:
                    k[5] = max(0.0, k[5] - h * 5.0)
            if not on and self.kbd_a <= 0.0 and (t is None or t.get("kind") != "type"):
                self.kbd = None

    # ----------------------------------------------------------- tasks -----
    def _run_tasks(self, h):
        if self.task is None and self.queue:
            if self.gest is not None:
                self._abort_act()
            self.task = self.queue.popleft()
            self.task["ph"] = "start"
            self.task["tt"] = 0.0
            self.task["age"] = 0.0
        if self.task is not None:
            self._mode_idle = 0.0
            self.task["age"] += h
            getattr(self, "_task_" + self.task["kind"])(self.task, h)
        else:
            mb = getattr(self, "_mode_back", None)
            if mb and not self.queue:
                self._mode_idle = getattr(self, "_mode_idle", 0.0) + h
                if self._mode_idle > 1.5:
                    self.mode, self._mode_back = mb, None
            self._idle(h)
        # curl in rest mode only when sitting still
        want = 1.0 if (self.mode == "rest" and self.task is None and self.goal is None and self.gest is None
                       and math.hypot(self.vx, self.vy) < 5 * self.s) else 0.0
        rate = 0.9 if want > self.curl else (7.0 if self.leap > 0 else 3.0)
        self.curl += clamp(want - self.curl, -rate * h, rate * h)

    def _speed_of(self, t, default):
        if self.mood == "focused":
            default *= 1.12                       # focused: a little brisker while executing commands
        try:
            sp = _num(t.get("speed")) if t.get("speed") is not None else default
        except (TypeError, ValueError):
            sp = default
        # Žádný skok na daleký cíl (zadání, oddíl 11: „Nepřeskakuj mezi body. Na delší vzdálenost udělej
        # několik kroků.“): přes celé okno tvor jen zrychlí chůzi (vyšší kadence krůčků), nepřeskakuje.
        if t.get("speed") is None and t.get("x") is not None and t.get("y") is not None:
            try:
                d = math.hypot(_num(t["x"]) - self.x, _num(t["y"]) - self.y)
            except (TypeError, ValueError):
                d = 0.0
            if d > HOP_DIST * self.s:
                sp = max(sp, FAR_SPEED * self.s)
        return clamp(sp, 40.0, 3600.0)

    def _clamp_screen(self, x, y, m=0.0):
        return clamp(x, -m, self.w + m), clamp(y, -m, self.h + m)

    def _task_walk(self, t, h):
        if t["ph"] == "start":
            x, y = self._clamp_screen(t["x"], t["y"])
            if t.get("jump"):
                self.x, self.y = x, y
                self.vx = self.vy = 0.0
                self.goal = None
                self.reset_legs()
                self._ack(t["id"], "done")
                self.task = None
                return
            if t.get("pts"):
                self._start_path(t, t["pts"], clamp_screen=True)
                t["ph"] = "go"
                return
            self.goal = (x, y)
            self.goal_speed = self._speed_of(t, WALK_SPEED * self.s)
            self.face = None
            t["ph"] = "go"
        elif t["ph"] == "go":
            if t.get("pts") and not self._follow_path(t, h):
                return
            if self.goal is None:
                self._ack(t["id"], "done")
                self.task = None

    # ---- cesta přes body (z okna do okna přes společnou hranu / po viditelné ploše, zadání odd. 6)
    def _start_path(self, t, pts, clamp_screen=True, speed=None):
        s = self.s
        if clamp_screen:
            pts = [self._clamp_screen(x, y) for x, y in pts]
        t["wp"] = list(pts)
        t["wi"] = 0
        t["wprev"] = (self.x, self.y)
        length, px, py = 0.0, self.x, self.y
        for x, y in pts:
            length += math.hypot(x - px, y - py)
            px, py = x, y
        sp = speed
        if sp is None:
            sp = WALK_SPEED * s * (1.12 if self.mood == "focused" else 1.0)
            if t.get("speed") is not None:
                try:
                    sp = _num(t["speed"])
                except (TypeError, ValueError):
                    pass
            elif length > HOP_DIST * s:
                sp = max(sp, FAR_SPEED * s)
        self.goal_speed = clamp(sp, 40.0, 3600.0)
        self.face = None
        self._path_goal(t)

    def _path_goal(self, t):
        """Nastaví cíl na aktuální bod cesty; průjezdní bod dostane rychlost podle ostrosti zatáčky."""
        s = self.s
        pts, i = t["wp"], t["wi"]
        gx, gy = pts[i]
        self.goal = (gx, gy)
        if i >= len(pts) - 1:
            self._goal_vc = None
            return
        ax, ay = t["wprev"]
        bx, by = pts[i + 1]
        u1x, u1y, u2x, u2y = gx - ax, gy - ay, bx - gx, by - gy
        n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        cosang = (u1x * u2x + u1y * u2y) / (n1 * n2) if n1 > 1e-6 and n2 > 1e-6 else 1.0
        k = (1.0 + cosang) / 2.0                         # 1 = rovně dál, 0 = otočka zpátky
        vc = max(PATH_CORNER_MIN * s, self.goal_speed * k * k)
        self._goal_vc = (self.goal, min(vc, self.goal_speed))

    def _follow_path(self, t, h):
        """Krok po cestě: u průjezdního bodu (nebo když ho tělo minulo) přepne na další bez zastavení.
        → True, když už se jde k poslednímu bodu."""
        pts, i = t["wp"], t["wi"]
        if i >= len(pts) - 1:
            return True
        gx, gy = pts[i]
        ax, ay = t["wprev"]
        dx, dy = gx - self.x, gy - self.y
        sp = math.hypot(self.vx, self.vy)
        passed = (dx * (gx - ax) + dy * (gy - ay)) <= 0.0
        if math.hypot(dx, dy) <= max(PATH_PASS * self.s, sp * h * 3.0) or passed:
            t["wprev"] = (gx, gy)
            t["wi"] = i + 1
            self._ack(t.get("id"), "via", i=i)
            self._path_goal(t)
        return t["wi"] >= len(pts) - 1

    # ---- přechod za hranu jednoho displeje a příchod na odpovídající hraně druhého (zadání odd. 6)
    def _task_hop(self, t, h):
        s = self.s
        ph = t["ph"]
        if ph == "start":
            ox, oy = t["out"]
            dx, dy = t["out_dir"]
            hide = HOP_HIDE * s
            self.hop = t
            t["hid_out"] = (ox + dx * hide, oy + dy * hide)
            ix, iy = t["in"]
            ex, ey = t["in_dir"]
            t["hid_in"] = (ix + ex * hide, iy + ey * hide)
            self._start_path(t, [t["out"], t["hid_out"]], clamp_screen=False)
            t["ph"] = "out"
        elif ph == "out":
            if not self._follow_path(t, h) or self.goal is not None:
                return
            # schovaný za hranou (mimo viditelnou plochu): přenese se za hranu druhého displeje
            hx, hy = t["hid_in"]
            ix, iy = t["in"]
            self.x, self.y = hx, hy
            self.vx = self.vy = 0.0
            self.omega = 0.0
            self.angle = math.atan2(iy - hy, ix - hx)
            self.jx = self.jy = self.jvx = self.jvy = 0.0
            self._pvx = self._pvy = 0.0
            self.reset_legs()
            self._ack(t.get("id"), "crossed")
            self.goal = (ix, iy)
            self._goal_vc = None
            self.face = None
            t["ph"] = "in"
        elif ph == "in":
            if self.goal is not None:
                return
            t["ph"] = "anchor"
            t["tt"] = 0.0
        elif ph == "anchor":
            t["tt"] += h
            grounded = all((not l.swing) and l.z <= 0.5 * s for l in self.legs if not l.locked)
            if (self._settled() and grounded and t["tt"] >= HOP_SETTLE) or t["tt"] > HOP_ANCHOR_MAX:
                self.hop = None
                self._ack(t.get("id"), "anchored")
                self._ack(t.get("id"), "done")
                self.task = None

    def _hop_cancelled(self, t):
        """Zrušený přechod: když tělo zůstalo za hranou, vrátí se na viditelnou plochu (příchodem, ne skokem)."""
        self.hop = None
        if t.get("ph") not in ("out", "in"):
            return
        m = 30 * self.s
        if -m <= self.x <= self.w + m and -m <= self.y <= self.h + m:
            return
        if t.get("ph") == "out" and "hid_in" in t:
            self.x, self.y = t["hid_in"]
            self.vx = self.vy = 0.0
            self.reset_legs()
        ix, iy = t["in"]
        self.queue.appendleft({"kind": "walk", "id": None, "x": ix, "y": iy, "speed": None,
                               "jump": False, "legacy": False, "ph": "start"})

    def _settled(self):
        return (math.hypot(self.vx, self.vy) < 4 * self.s and self.goal is None
                and not any(l.swing for l in self.legs))

    def _aligned(self, ang, tol=0.03):
        return abs(angdiff(ang, self.angle)) < tol and abs(self.omega) < 0.4

    def _ready_for(self, l, ang, tol):
        """Good enough to start a task gesture: arrived, nearly still, roughly facing `ang` and the
        task tendril is not mid-step.  (Other tendrils may still be finishing a step - waiting for
        a perfectly settled pose cost ~1 s per gesture and looked like hesitation.)"""
        return (self.goal is None and math.hypot(self.vx, self.vy) < 30 * self.s and not self.flow
                and abs(angdiff(ang, self.angle)) < tol and (not l.swing or l.emerg))

    def _pick_side(self, t, px, py):
        lg = str(t.get("leg") or "").upper()[:1]
        if lg in ("L", "R"):
            return -1 if lg == "L" else 1
        _, v = self.to_local(px, py)
        if abs(v) < 10 * self.s:
            self._last_side = -self._last_side
            return self._last_side
        return 1 if v > 0 else -1

    def _task_leg(self, side):
        return self.leg_by[("L" if side < 0 else "R") + "1"]

    def _keep_out(self, l, h=SUBSTEP):
        """A moving tip does not cut through the core (the tendril would fold and flip): inside a
        small circle around the body it is pushed outwards (smoothly) and slides around it."""
        rmin = 0.29 * l.reach * (1.0 - smooth(self.curl))
        if rmin <= 1.0:
            return
        dx, dy = l.fx - self.x, l.fy - self.y
        d = math.hypot(dx, dy)
        if d < rmin:
            if d < 1e-6:
                hx, hy = self.hip_world(l)
                dx, dy = hx - self.x, hy - self.y
                d = math.hypot(dx, dy) or 1.0
            nd = min(rmin, d + 2400.0 * self.s * h)
            l.fx, l.fy = self.x + dx / d * nd, self.y + dy / d * nd

    def _anim_leg(self, l, t, dur, tx, ty, lift, h, strike=False):
        """Move a locked leg from (sx,sy) to (tx,ty) along a lifted arc."""
        t["tt"] += h
        p = clamp(t["tt"] / dur, 0.0, 1.0)
        e = smooth(p) if not strike else 1 - (1 - smooth(p)) ** 1.6
        t["_pp"] = (l.fx, l.fy)
        l.fx = t["sx"] + (tx - t["sx"]) * e
        l.fy = t["sy"] + (ty - t["sy"]) * e
        v0 = t.get("v0")
        if v0:                                     # retargeted mid-arc: the old speed fades out by the end
            k = dur * p * (1.0 - p) ** 2
            l.fx += v0[0] * k
            l.fy += v0[1] * k
        if p < 1.0:
            self._keep_out(l)
        zz = math.sin(math.pi * (p ** 0.75 if strike else p))
        l.z = max(0.0, zz) * lift + t.get("z0", 0.0) * (1.0 - smooth(p))
        if p >= 1.0:
            l.fx, l.fy, l.z = tx, ty, 0.0
            t.pop("v0", None)
            t.pop("z0", None)
            t.pop("_pp", None)
            return True
        return False

    def _need_stretch(self, l, px, py):
        hx, hy = self.hip_world(l)
        d = math.hypot(px - hx, py - hy)
        # margin for the rendered core offsets (jiggle, lean, bounce) so the tip still reaches exactly
        l.stretch = clamp(max(d / (0.97 * l.reach), (d + 16 * self.s) / l.reach), 1.0, MAX_STRETCH)

    def _task_click(self, t, h):
        s = self.s
        tx, ty = t["x"], t["y"]
        ph = t["ph"]
        D = 0.72 * self.reach + 17 * s          # target ~0.72 reach in front of the hips
        if ph == "start":
            t["side"] = self._pick_side(t, tx, ty)
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            if dist < 1e-6:
                dx, dy, dist = math.cos(self.angle), math.sin(self.angle), 1.0
            t["face"] = math.atan2(dy, dx)
            if abs(dist - D) > 30 * s:
                self.goal = (tx - dx / dist * D, ty - dy / dist * D)
                self.goal_speed = self._speed_of(t, WALK_SPEED * s)
                t["ph"] = "approach"
            else:
                t["ph"] = "aim"
            self.face = t["face"]
            t["settle"] = 0.0
        elif ph == "approach":
            dx, dy = tx - self.x, ty - self.y
            if math.hypot(dx, dy) > 5 * s:
                self.face = math.atan2(dy, dx)
            if self.goal is None:
                t["ph"] = "aim"
        elif ph == "aim":
            dx, dy = tx - self.x, ty - self.y
            face = math.atan2(dy, dx) - t["side"] * 0.13 if math.hypot(dx, dy) > 5 * s else self.angle
            self.face = face
            if self._ready_for(self._task_leg(t["side"]), face, CLICK_AIM_TOL):
                t["settle"] += h
            if t["settle"] > 0.02 or (t["age"] > 4.0 and not self._task_leg(t["side"]).swing):
                l = self._task_leg(t["side"])
                self._set_drip(l)
                l.locked = True
                l.swing = False
                self._need_stretch(l, tx, ty)
                t["sx"], t["sy"] = l.fx, l.fy
                t["tt"] = 0.0
                t["ph"] = "reach"
        elif ph == "reach":
            l = self._task_leg(t["side"])
            self._need_stretch(l, tx, ty)
            if self._anim_leg(l, t, t.get("rdur", 0.26), tx, ty, 34 * s, h, strike=True):
                self._ack(t["id"], "tap", x=tx, y=ty)
                self.ripples.append([tx, ty, 0.0])
                t["ph"] = "hold"
                t["tt"] = 0.0
        elif ph == "unreach":                      # retargeted out of reach: tendril home, then walk again
            l = self._task_leg(t["side"])
            rx, ry = self.to_world(*self._rest_local(l))
            l.stretch = max(1.0, l.stretch - h * 3)
            if self._anim_leg(l, t, t.get("rdur", 0.24), rx, ry, 14 * s, h):
                l.locked = False
                l.stretch = 1.0
                t.pop("rdur", None)
                t["ph"] = "start"
                t["age"] = 0.0
        elif ph == "hold":
            t["tt"] += h
            if t["tt"] >= CLICK_HOLD:
                t["ph"] = "retract"
                t["tt"] = 0.0
                t["sx"], t["sy"] = tx, ty
                self._set_drip(self._task_leg(t["side"]))
        elif ph == "retract":
            l = self._task_leg(t["side"])
            rx, ry = self.to_world(*self._rest_local(l))
            if self._anim_leg(l, t, 0.24, rx, ry, 18 * s, h):
                l.locked = False
                l.stretch = 1.0
                self._ack(t["id"], "done")
                self.task = None
                self.face = None
            else:
                l.stretch = max(1.0, l.stretch - h * 3)

    def _task_drag(self, t, h):
        """Grip a thing on screen (a window's title bar, a file...) at (x, y) and carry it by (dx, dy):
        the tip moves exactly along the eased path (the agent moves the real thing with the same
        curve from 'start'), the body follows it - flowing when the trip is long."""
        s = self.s
        tx, ty = t["x"], t["y"]
        ph = t["ph"]
        D = 0.62 * self.reach + 17 * s
        if ph == "start":
            t["side"] = self._pick_side(t, tx, ty)
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            if dist < 1e-6:
                dx, dy, dist = math.cos(self.angle), math.sin(self.angle), 1.0
            if abs(dist - D) > 34 * s:
                gx, gy = self._clamp_screen(tx - dx / dist * D, ty - dy / dist * D, -30 * s)
                self.goal = (gx, gy)
                self.goal_speed = self._speed_of(t, WALK_SPEED * s)
                t["ph"] = "approach"
            else:
                t["ph"] = "aim"
            self.face = math.atan2(dy, dx)
            t["settle"] = 0.0
        elif ph == "approach":
            dx, dy = tx - self.x, ty - self.y
            if math.hypot(dx, dy) > 5 * s:
                self.face = math.atan2(dy, dx)
            if self.goal is None:
                t["ph"] = "aim"
        elif ph == "aim":
            dx, dy = tx - self.x, ty - self.y
            face = math.atan2(dy, dx) - t["side"] * 0.13 if math.hypot(dx, dy) > 5 * s else self.angle
            self.face = face
            l = self._task_leg(t["side"])
            if self._ready_for(l, face, CLICK_AIM_TOL):
                t["settle"] += h
            if t["settle"] > 0.02 or (t["age"] > 4.0 and not l.swing):
                self._set_drip(l)
                l.locked = True
                l.swing = False
                self._need_stretch(l, tx, ty)
                t["sx"], t["sy"] = l.fx, l.fy
                t["tt"] = 0.0
                t["ph"] = "reach"
        elif ph == "reach":
            l = self._task_leg(t["side"])
            self._need_stretch(l, tx, ty)
            if self._anim_leg(l, t, t.get("rdur", 0.24), tx, ty, 30 * s, h, strike=True):
                self.ripples.append([tx, ty, RIPPLE_LIFE * 0.35])
                self.grip = [tx, ty, 1.0, 1.0, 0.0]
                t["off"] = (self.x - tx, self.y - ty)
                self._ack(t["id"], "start", ms=t["ms"], dx=t["dx"], dy=t["dy"], x=round(tx, 1), y=round(ty, 1))
                t["ph"] = "drag"
                t["tt"] = 0.0
        elif ph == "unreach":                      # retargeted out of reach: tendril home, then walk again
            l = self._task_leg(t["side"])
            rx, ry = self.to_world(*self._rest_local(l))
            l.stretch = max(1.0, l.stretch - h * 3)
            if self._anim_leg(l, t, t.get("rdur", 0.24), rx, ry, 14 * s, h):
                l.locked = False
                l.stretch = 1.0
                t.pop("rdur", None)
                t["ph"] = "start"
                t["age"] = 0.0
        elif ph == "drag":
            l = self._task_leg(t["side"])
            t["tt"] += h
            p = clamp(t["tt"] / (t["ms"] / 1000.0), 0.0, 1.0)
            e = ease_scroll(p)
            nx, ny = tx + t["dx"] * e, ty + t["dy"] * e
            vy = (ny - l.fy) / h if h > 0 else 0.0
            l.fx, l.fy, l.z = nx, ny, 0.0
            self.grip = [nx, ny, 1.0, 1.0, vy]
            # the body goes along, keeping the grip in front of it
            gx, gy = self._clamp_screen(nx + t["off"][0], ny + t["off"][1], -30 * s)
            if math.hypot(gx - self.x, gy - self.y) > 6 * s:
                self.goal = (gx, gy)
                self.goal_speed = max(WALK_SPEED * s, 1.3 * math.hypot(t["dx"], t["dy"]) / max(0.08, t["ms"] / 1000.0))
            if math.hypot(nx - self.x, ny - self.y) > 20 * s:
                self.face = math.atan2(ny - self.y, nx - self.x)
            self._need_stretch(l, nx, ny)
            if p >= 1.0:
                self.grip = [nx, ny, 1.0, 0.0, 0.0]
                self._ack(t["id"], "done")
                t["ph"] = "release"
                t["tt"] = 0.0
                t["sx"], t["sy"] = nx, ny
                self._set_drip(l)
        elif ph == "release":
            if self.queue:
                self._end_task()
                return
            l = self._task_leg(t["side"])
            rx, ry = self.to_world(*self._rest_local(l))
            l.stretch = max(1.0, l.stretch - h * 3)
            if self._anim_leg(l, t, 0.24, rx, ry, 16 * s, h):
                l.locked = False
                l.stretch = 1.0
                self.task = None
                self.face = None

    def _scroll_plan(self, t):
        s = self.s
        side = t["side"]
        l = self._task_leg(side)
        ady = abs(t["dy"])
        # PULL: the tendril stretches far ahead, grips and pulls the page towards the core.
        # PUSH: it grips close to the core and pushes the page away.  Either way the grip stays
        # well in front of the hip (a tip passing the hip folds the tendril).
        if t.get("push"):
            u_rel = max(30 * s, min(56 * s, (MAX_STRETCH - 0.09) * l.reach - ady))
        else:
            u_rel = min(ady + 56 * s, (MAX_STRETCH - 0.09) * l.reach)
            u_rel = max(u_rel, ady + 30 * s)
        return (l.hip[0] + u_rel, side * 30 * s)

    def _scroll_pose(self, t):
        """Pick the heading (up or down, whichever needs less turning) and push/pull so that the
        whole drag stays inside the page band [ymin, ymax] the agent gave; else shift the body."""
        s = self.s
        dy = t["dy"]
        lo, hi = t.get("ymin"), t.get("ymax")
        opts = sorted((math.pi / 2, -math.pi / 2), key=lambda a: abs(angdiff(a, self.angle)))
        first = None
        for head in opts:
            t["head"] = head
            t["push"] = (math.sin(head) < 0) == (dy > 0)      # tip moves the way the creature faces
            pu, _pv = self._scroll_plan(t)
            y0 = self.y + math.sin(head) * pu
            y1 = y0 - dy
            fit = lo is None or hi is None or (min(y0, y1) >= lo + 6 * s and max(y0, y1) <= hi - 6 * s)
            if first is None:
                first = (head, t["push"], y0, y1)
            if fit:
                return None
        head, push, y0, y1 = first                      # neither fits: least turning + move the body
        t["head"], t["push"] = head, push
        mid, want = (y0 + y1) * 0.5, (lo + hi) * 0.5
        span = abs(y1 - y0) * 0.5 + 6 * s
        shift = clamp(want, lo + span, max(lo + span, hi - span)) - mid
        return self.y + shift

    def _task_scroll(self, t, h):
        s = self.s
        ph = t["ph"]
        if ph == "start":
            dy = clamp(t["dy"], -MAX_SCROLL, MAX_SCROLL)
            t["dy"] = dy
            t["ms"] = clamp(t["ms"], 60.0, 8000.0)
            if abs(dy) < 0.5:
                self._ack(t["id"], "start", dy=0.0)
                self._ack(t["id"], "done")
                self.task = None
                return
            lg = str(t.get("leg") or "").upper()[:1]
            if lg in ("L", "R"):
                t["side"] = -1 if lg == "L" else 1
            else:
                self._scroll_side = -self._scroll_side
                t["side"] = self._scroll_side
            if t["x"] is not None:
                # explicit grip point: face the way the tendril pulls from (dy>0 -> face down, grab
                # below, pull the page up towards the core)
                t["head"] = math.pi / 2 if dy > 0 else -math.pi / 2
                t["push"] = False
                pu, pv = self._scroll_plan(t)
                c, sn = math.cos(t["head"]), math.sin(t["head"])
                bx = t["x"] - (pu * c - pv * sn)
                by = t["y"] - (pu * sn + pv * c)
                if math.hypot(bx - self.x, by - self.y) > 3 * s:
                    self.goal = (bx, by)
                    self.goal_speed = self._speed_of(t, WALK_SPEED * s)
                t["p0"] = (t["x"], t["y"])
            else:
                by = self._scroll_pose(t)               # heading + push/pull with the least turning
                if by is not None and abs(by - self.y) > 3 * s:
                    self.goal = (self.x, by)
                    self.goal_speed = self._speed_of(t, WALK_SPEED * s)
                t["p0"] = None
            self.face = t["head"]
            t["settle"] = 0.0
            t["ph"] = "aim"
        elif ph == "aim":
            self.face = t["head"]
            if self._ready_for(self._task_leg(t["side"]), t["head"], SCROLL_AIM_TOL):
                t["settle"] += h
            if t["settle"] > 0.01 or (t["age"] > 3.0 and not self._task_leg(t["side"]).swing):
                if t["p0"] is None:      # plan with the final heading (the body may still be turning)
                    t["p0"] = self.to_world(*self._scroll_plan(t), ang=t["head"])
                l = self._task_leg(t["side"])
                self._set_drip(l)
                l.locked = True
                l.swing = False
                t["sx"], t["sy"] = l.fx, l.fy
                t["tt"] = 0.0
                t["ph"] = "plant"
        elif ph == "plant":
            l = self._task_leg(t["side"])
            px, py = t["p0"]
            self._need_stretch(l, px, py)
            if "plant_T" not in t:      # a far grip takes a little longer to reach (no whipping)
                t["plant_T"] = clamp(math.hypot(px - t["sx"], py - t["sy"]) / (800.0 * s), PLANT_T, 0.36)
            if self._anim_leg(l, t, t["plant_T"], px, py, 26 * s, h, strike=True):
                self.ripples.append([px, py, RIPPLE_LIFE * 0.35])
                self.grip = [px, py, 1.0, 1.0, 0.0]
                self._ack(t["id"], "start", dy=t["dy"], ms=t["ms"], x=round(px, 1), y=round(py, 1))
                t["ph"] = "drag"
                t["tt"] = 0.0
        elif ph == "drag":
            l = self._task_leg(t["side"])
            px, py = t["p0"]
            t["tt"] += h
            p = clamp(t["tt"] / (t["ms"] / 1000.0), 0.0, 1.0)
            ny = py - t["dy"] * ease_scroll(p)
            vy = (ny - l.fy) / h if h > 0 else 0.0
            l.fx, l.fy, l.z = px, ny, 0.0
            self.grip = [px, ny, 1.0, 1.0, vy]
            self._need_stretch(l, l.fx, l.fy)
            if p >= 1.0:
                l.fx, l.fy = px, py - t["dy"]
                self.grip = [px, py - t["dy"], 1.0, 0.0, 0.0]
                self._ack(t["id"], "done")
                t["ph"] = "release"
                t["tt"] = 0.0
                t["sx"], t["sy"] = l.fx, l.fy
                self._set_drip(l)
        elif ph == "release":
            if self.queue:              # next gesture is waiting: let the tendril swing home by itself
                self._end_task()
                return
            l = self._task_leg(t["side"])
            rx, ry = self.to_world(*self._rest_local(l))
            l.stretch = max(1.0, l.stretch - h * 3)
            if self._anim_leg(l, t, 0.22, rx, ry, 16 * s, h):
                l.locked = False
                l.stretch = 1.0
                self.task = None
                self.face = None

    # ----------------------------------------------------------- typing ----
    @staticmethod
    def _field_off(o, w):
        """Caret offset along the field: advances with the text, wraps back to the start when the
        text is longer than the field.  Always inside [0, w]."""
        if w <= 1.0:
            return clamp(o, 0.0, max(0.0, w))
        return o if o <= w else o % w

    def _type_setup(self, t):
        s = self.s
        text = t["text"]
        chunks, iv = type_plan(text, t.get("cps"))
        X, Y, W, cw = t["x"], t["y"], t["w"], t["cw"]
        W = min(W, TYPE_SPAN * s)
        pts = [(X + self._field_off((a + b) * 0.5 * cw, W), Y) for a, b in chunks]
        cs = [TYPE_FIRST]
        for d in iv:
            cs.append(cs[-1] + d)
        t["chunks"], t["pts"], t["cs"] = chunks, pts, cs
        t["ti"] = 0
        xs = [p[0] for p in pts]
        lo, hi = min(xs), max(xs)
        D = 0.52 * self.reach + 20 * s                     # field line this far in front of the core
        m = 34 * s
        below = Y + D + m <= self.h or Y - D - m < 0       # prefer standing below the field, facing up
        t["head"] = -math.pi / 2 if below else math.pi / 2
        t["by"] = clamp(Y + D if below else Y - D, m, max(m, self.h - m))
        t["bx"] = clamp((lo + hi) * 0.5, m, max(m, self.w - m))
        # the tendril on the side of the first key starts
        c, sn = math.cos(t["head"]), math.sin(t["head"])
        v = -(xs[0] - t["bx"]) * sn + (Y - t["by"]) * c
        first = -1 if v <= 0 else 1
        t["sides"] = [first if i % 2 == 0 else -first for i in range(len(pts))]
        per = {}
        where = []
        for i, sd in enumerate(t["sides"]):
            per.setdefault(sd, ([], []))
            per[sd][0].append(cs[i])
            per[sd][1].append(pts[i])
            where.append((sd, len(per[sd][1]) - 1))
        t["per"] = per
        t["where"] = where
        self._kbd_setup(t)
        total = cs[-1] - cs[0] if cs else 0.0
        t["dur"] = total
        t["lift"] = clamp((cs[1] - cs[0]) * 2 * 150 * s if len(cs) > 1 else 24 * s, 14 * s, 26 * s)

    def _kbd_setup(self, t):
        """Holografická klávesnice mezi tvorem a polem: ťuká na klávesy, text jde do pole."""
        if t.get("kbd") is False:
            return
        s, R = self.s, self.reach
        W, H = KBD_W * R, KBD_H * R
        up = t["head"] < 0                                 # tvor stojí pod polem, dívá se nahoru
        D = 0.62 * R
        Y = t["y"]                                         # klávesnice těsně pod (nad) polem, pole nezakrývá
        cy = Y + 24 * s + H / 2 if up else Y - 24 * s - H / 2
        t["by"] = clamp(cy + (D if up else -D), 34 * s, max(34 * s, self.h - 34 * s))
        cy = t["by"] + (-D if up else D)
        cx = t["bx"] = clamp(t["bx"], W / 2 + 12 * s, max(W / 2 + 12 * s, self.w - W / 2 - 12 * s))
        x0, y0 = cx - W / 2, cy - H / 2
        rows = len(KBD_ROWS) + 1
        kh = H / rows
        keys, where = [], {}
        for r, row in enumerate(KBD_ROWS):
            kw = W / 10.0
            off = (W - kw * len(row)) / 2
            for i, ch in enumerate(row):
                keys.append([x0 + off + i * kw + 1.5 * s, y0 + r * kh + 1.5 * s, kw - 3 * s, kh - 3 * s, ch.upper(), 0.0])
                where[ch] = len(keys) - 1
        sy = y0 + (rows - 1) * kh
        keys.append([x0 + W * 0.22, sy + 1.5 * s, W * 0.50, kh - 3 * s, "", 0.0])           # mezerník
        where[" "] = len(keys) - 1
        keys.append([x0 + W * 0.76, sy + 1.5 * s, W * 0.20, kh - 3 * s, "\u21b5", 0.0])     # Enter
        where["\n"] = len(keys) - 1
        try:
            import unicodedata
        except ImportError:
            unicodedata = None

        def key_of(ch):
            c = (ch or " ").lower()
            if c not in where and unicodedata is not None:
                c = unicodedata.normalize("NFKD", c)[:1]
            return where.get(c, where[" "])

        text = t["text"]
        idx = [key_of(text[b - 1] if b > a else " ") for a, b in t["chunks"]]
        pts = [(keys[k][0] + keys[k][2] / 2, keys[k][1] + keys[k][3] / 2) for k in idx]
        t["pts"], t["kbd_idx"], t["kbd"] = pts, idx, True
        for i, (sd, k) in enumerate(t["where"]):
            t["per"][sd][1][k] = pts[i]
        self.kbd = {"frame": (x0, y0, W, H), "keys": keys}

    def _caret(self, aid, x, y, at=None, xr=None):
        """The agent measured where the text caret really is after typing text[:at]:
        the remaining taps follow it (layout shifts, proportional fonts, scrolling fields)."""
        t = self.task
        if t is None or t.get("kind") != "type" or "chunks" not in t or t.get("kbd"):
            return
        if aid is not None and t.get("id") != aid:
            return
        chunks, cw, ti = t["chunks"], t["cw"], t["ti"]
        if at is None:
            at = chunks[ti - 1][1] if ti > 0 else 0
        for i in range(ti, len(chunks)):
            a, b = chunks[i]
            px = x + max(0.0, (a + b) * 0.5 - at) * cw
            if xr is not None:
                px = min(px, max(x, xr - 3.0))        # a full field scrolls: the caret stays at its end
            pt = (px, y)
            t["pts"][i] = pt
            sd, k = t["where"][i]
            t["per"][sd][1][k] = pt

    def _drum(self, tau, cs, ps, start, lift):
        """Tip pose (x, y, z) of a typing tendril that hits ps[k] exactly at time cs[k]."""
        n = len(cs)
        k = bisect.bisect_right(cs, tau) - 1
        if k >= 0:
            gap = cs[k + 1] - cs[k] if k + 1 < n else 1.0
            hold = min(0.045, 0.3 * gap)
            if k == n - 1 or tau < cs[k] + hold:
                return ps[k][0], ps[k][1], 0.0
            px, py = ps[k]
            pz = 0.0
            t0 = cs[k] + hold
        else:
            px, py, pz = start
            t0 = 0.0
        c = cs[k + 1]
        nx, ny = ps[k + 1]
        span = max(1e-6, c - t0)
        ts = min(0.075, 0.5 * span)
        tm0 = max(t0, c - TYPE_MOVE_MAX)
        p = clamp((tau - tm0) / max(1e-6, (c - ts * 0.5) - tm0), 0.0, 1.0)
        e = ease_io(p)
        up = 1.0 if k < 0 else smooth((tau - t0) / 0.06)
        q = clamp((tau - (c - ts)) / ts, 0.0, 1.0)
        down = 1.0 - q * q
        top = max(pz, lift) if k < 0 else lift
        return px + (nx - px) * e, py + (ny - py) * e, top * min(up, down)

    def _task_type(self, t, h):
        s = self.s
        ph = t["ph"]
        if ph == "start":
            if not t["text"]:
                self._ack(t["id"], "done")
                self.task = None
                return
            self._type_setup(t)
            t["look"] = t["pts"][0]
            bx, by = t["bx"], t["by"]
            if math.hypot(bx - self.x, by - self.y) > 6 * s:
                self.goal = (bx, by)
                self.goal_speed = self._speed_of(t, WALK_SPEED * s)
                fx, fy = t["pts"][0]
                self.face = math.atan2(fy - self.y, fx - self.x)
                t["ph"] = "approach"
            else:
                t["ph"] = "aim"
            t["settle"] = 0.0
        elif ph == "approach":
            if self.goal is not None and math.hypot(self.goal[0] - self.x, self.goal[1] - self.y) > 90 * s:
                fx, fy = t["pts"][0]
                self.face = math.atan2(fy - self.y, fx - self.x)
            else:
                self.face = t["head"]
            if self.goal is None:
                t["ph"] = "aim"
        elif ph == "aim":
            self.face = t["head"]
            L, R = self.leg_by["L1"], self.leg_by["R1"]
            if self._ready_for(L, t["head"], 0.15) and not R.swing:
                t["settle"] += h
            if t["settle"] > 0.02 or (t["age"] > 4.0 and not L.swing and not R.swing):
                t["start"] = {}
                t["hover"] = {}
                for sd, (cs, ps) in t["per"].items():
                    l = self._task_leg(sd)
                    self._set_drip(l)
                    l.locked = True
                    l.swing = False
                    t["start"][sd] = (l.fx, l.fy, l.z)
                    hx, hy = self.hip_world(l)
                    px, py = ps[0]
                    d = math.hypot(px - hx, py - hy) or 1.0
                    back = min(14 * s, 0.3 * d)
                    t["hover"][sd] = (px - (px - hx) / d * back, py - (py - hy) / d * back, t["lift"])
                t["tt"] = 0.0
                t["ph"] = "windup"
                self._ack(t["id"], "start", taps=len(t["pts"]),
                          ms=int(round((TYPE_WINDUP + TYPE_FIRST + t["dur"]) * 1000)))
        elif ph == "windup":
            t["tt"] += h
            p = smooth(t["tt"] / TYPE_WINDUP)
            for sd, (x0, y0, z0) in t["start"].items():
                l = self._task_leg(sd)
                x1, y1, z1 = t["hover"][sd]
                l.fx, l.fy = x0 + (x1 - x0) * p, y0 + (y1 - y0) * p
                l.z = z0 + (z1 - z0) * math.sin(p * math.pi / 2)
                self._need_stretch(l, l.fx, l.fy)
            if t["tt"] >= TYPE_WINDUP:
                t["tt"] = 0.0
                t["ph"] = "typing"
        elif ph == "typing":
            t["tt"] += h
            tau = t["tt"]
            for sd, (cs, ps) in t["per"].items():
                l = self._task_leg(sd)
                l.fx, l.fy, l.z = self._drum(tau, cs, ps, t["hover"][sd], t["lift"])
                self._need_stretch(l, *ps[min(len(ps) - 1, bisect.bisect_right(cs, tau))])
                st = l.stretch
                self._need_stretch(l, l.fx, l.fy)
                l.stretch = max(st, l.stretch)
            cs, pts = t["cs"], t["pts"]
            while t["ti"] < len(cs) and tau >= cs[t["ti"]] - 1e-9:
                i = t["ti"]
                a, b = t["chunks"][i]
                x, y = pts[i]
                self._ack(t["id"], "keys", **{"from": a, "to": b, "x": round(x, 1), "y": round(y, 1)})
                self.ripples.append([x, y, 0.0, TAP_RIPPLE * (0.6 if t.get("kbd") else 1.0)])
                if t.get("kbd") and self.kbd is not None:
                    self.kbd["keys"][t["kbd_idx"][i]][5] = 1.0
                self.kick = 1.0
                self.kick_side = t["sides"][i]
                fx, fy = math.cos(self.angle), math.sin(self.angle)
                self.jvx += fx * 26 * s
                self.jvy += fy * 26 * s
                t["ti"] = i + 1
            t["look"] = pts[min(len(pts) - 1, t["ti"])]
            self.face = t["head"]
            if t["ti"] >= len(cs) and tau >= cs[-1] + TYPE_DONE_HOLD:
                self._ack(t["id"], "done")
                self.goal = None
                self._end_task()

    # ------------------------------------------------------------ idle -----
    def _idle(self, h):
        s = self.s
        if self.sel is not None and self.gest is None and not self.omezit:
            self._hold_selection(h)
            return
        if self._sel_act is not None:
            self._release_legs(self._sel_act)
            self._sel_act = None
        if self.hang is not None and self.gest is None and not self.omezit:
            hx, hy = self.hang
            # visí šikmo vpravo dole, ne přímo pod kurzorem – tam majitel míří (menu, tlačítka)
            gx, gy = self._clamp_screen(hx + 150 * s, hy + (HANG_D + 70) * s, 30 * s)
            if math.hypot(gx - self.x, gy - self.y) > 6 * s:
                self.goal = (gx, gy)
                self.goal_speed = HANG_SPEED * s
            else:
                self.goal = None
            self.face = -math.pi / 2                       # hlavou nahoru ke kurzoru, jako by na něm visel
            if self.asleep:
                self._wake(stretch=False)
            return
        self._react_cursor(h)
        if self.gest is not None:
            a = self.gest
            a["t"] += h
            if getattr(self, "_act_" + a["kind"])(a, h):
                self._finish_act()
            return
        if self.thinking and (self.mode == "follow" or getattr(self, "think_kind", "") == "wait"):
            self._think_tick(h)
            return
        self._think_home = None
        if self.mode == "wander" and not self.omezit:      # omezený pohyb: žádné toulání, stojí na místě
            if self.goal is None:
                if self._wander_walking:
                    self._wander_walking = False
                    if self._pick_wander_act():
                        return
                    r = self.rng.random()
                    self._wander_wait = (self.rng.uniform(2.0, 4.5) if r < 0.25 else self.rng.uniform(0.3, 1.4))
                    if self.rng.random() < 0.3:
                        self.face = self.angle + self.rng.uniform(-1.4, 1.4)   # look around
                elif self._cursor_recent(3.0):
                    # a pointer moving nearby: turn to keep it in view
                    cx, cy = self.cursor
                    if math.hypot(cx - self.x, cy - self.y) < 420 * s:
                        ang = math.atan2(cy - self.y, cx - self.x)
                        if abs(angdiff(ang, self.angle)) > 1.1:
                            self.face = ang
                self._wander_wait -= h
                if self._wander_wait <= 0:
                    self._wander_goal()
        elif self.mode == "rest":
            if self.perch is not None:
                px, py = self.perch
                # the owner is busy with the pointer around the perch -> wait, do not walk into it
                shy = self._cursor_recent(2.5) and math.hypot(self.cursor[0] - px, self.cursor[1] - py) < 140 * s
                if shy:
                    self.goal = None
                elif self.goal is None and math.hypot(px - self.x, py - self.y) > 24 * s:
                    self.goal = (px, py)
                    self.goal_speed = REST_SPEED * s
                    self.face = None
                elif self.goal is not None:
                    self.goal = (px, py)
        else:
            self.goal = None
        self._fidget_tick(h)

    def _hold_selection(self, h):
        s, R = self.s, self.reach
        x0, y0, x1, y1 = self.sel
        mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        below = max(y0, y1) + 0.62 * R + 40 * s <= self.h
        gy = max(y0, y1) + 0.62 * R if below else min(y0, y1) - 0.62 * R
        gx, gy = self._clamp_screen(mx, gy, 30 * s)
        if math.hypot(gx - self.x, gy - self.y) > 8 * s:
            self.goal = (gx, gy)
            self.goal_speed = HANG_SPEED * s
        else:
            self.goal = None
        self.face = -math.pi / 2 if below else math.pi / 2
        if self._sel_act is None:
            self._sel_act = {"legs": []}
        L, Rr = self.leg_by["L1"], self.leg_by["R1"]
        a, b = (x0, y0), (x1, y1)
        hl, hr = self.hip_world(L), self.hip_world(Rr)
        d1 = math.hypot(a[0] - hl[0], a[1] - hl[1]) + math.hypot(b[0] - hr[0], b[1] - hr[1])
        d2 = math.hypot(b[0] - hl[0], b[1] - hl[1]) + math.hypot(a[0] - hr[0], a[1] - hr[1])
        pairs = ((L, a), (Rr, b)) if d1 <= d2 else ((L, b), (Rr, a))
        for l, (px, py) in pairs:
            self._grab(self._sel_act, l)
            self._tip_to(l, px, py, 0.0, h, 22.0)

    def _zone_point(self, x, y):
        """Bod přitažený k pracovnímu oknu (zone): sedí na jeho okraji / uvnitř, ne v Docku ani u Koše."""
        z = getattr(self, "zone", None)
        if not z:
            return x, y
        if getattr(self, "zone_pauza", False):
            return self._parkoviste()
        zx, zy, zw, zh = z
        m = 45 * self.s                          # celé tělo uvnitř okna, ne napůl venku na cizí aplikaci
        return clamp(x, zx + m, zx + zw - m), clamp(y, zy + m, zy + zh - m)

    def _parkoviste(self):
        """Kam uhnout, když majitel pracuje nad Tvorovým oknem: k pravému okraji obrazovky, mimo kurzor."""
        s = self.s
        y = self.h * 0.55
        if self.cursor is not None and abs(self.cursor[1] - y) < 160 * s and self.cursor[0] > self.w - 300 * s:
            y = self.h * 0.25
        return self.w - 70 * s, y

    def _wander_goal(self):
        s = self.s
        m = 110 * s
        avoid = self.cursor if self._cursor_recent(8.0) else None
        z = getattr(self, "zone", None)
        if z and getattr(self, "zone_pauza", False):
            self.goal = self._parkoviste()
            self.goal_speed = WANDER_SPEED * s
            self.face = None
            self._wander_walking = True
            return
        x0, y0, x1, y1 = (m, m, max(m + 1, self.w - m), max(m + 1, self.h - m)) if not z else \
            (z[0] + 50 * s, z[1] + 50 * s, max(z[0] + 51 * s, z[0] + z[2] - 50 * s), max(z[1] + 51 * s, z[1] + z[3] - 50 * s))
        for _ in range(12):
            gx = self.rng.uniform(x0, x1)
            gy = self.rng.uniform(y0, y1)
            if math.hypot(gx - self.x, gy - self.y) > 160 * s and \
                    (avoid is None or math.hypot(gx - avoid[0], gy - avoid[1]) > 190 * s):
                break
        self.goal = (gx, gy)
        self.goal_speed = WANDER_SPEED * s
        self.face = None
        self._wander_walking = True

    def _pick_wander_act(self):
        if getattr(self, "zone", None):          # pracuje v okně: žádné výlety k okrajům obrazovky ani za kurzorem
            return False
        c = self.cursor
        if (CHASE_CURSOR and c is not None and not self._cursor_recent(1.5) and self.t >= self._next_curious
                and 170 * self.s < math.hypot(c[0] - self.x, c[1] - self.y) < 520 * self.s
                and self.rng.random() < 0.4):
            self._start_act("curious")              # a parked pointer is interesting
            return True
        r = self.rng.random()
        if r < 0.18:
            kind = "look"
        elif r < 0.32:
            kind = "stretch"
        elif r < 0.46:
            kind = "groom"
        elif r < 0.58:
            kind = "tap"
        elif r < 0.66 and self.t - self._last_peek > 25.0:
            kind = "peek"
        else:
            return False
        self._start_act(kind)
        return True

    def _think_tick(self, h):
        """Between two actions the AI thinks for a few seconds: the creature keeps busy on the spot -
        looks around, drums a tendril on the ground, grooms, paces a few steps - instead of freezing."""
        s = self.s
        self._think_t += h
        if self._think_t > 90.0:                 # safety: nobody switched it off
            self.thinking = False
            return
        if self._think_home is None:
            self._think_home = (self.x, self.y)
            if STRANOU_PRI_CTENI:
                # než si přečte obrazovku, ustoupí z textu k okraji – nesedí majiteli přes obsah stránky
                dx = (-1 if self.x < self.w / 2 else 1) * 190.0 * s
                gx, gy = self._clamp_screen(*self._zone_point(self.x + dx, self.y + 30.0 * s), -30 * s)
                self._think_home = (gx, gy)
                self.goal, self.goal_speed, self.face = (gx, gy), 260.0 * s, None
        if self.goal is not None or self.omezit:     # omezený pohyb: jen ustoupí stranou, žádné ťukání ani přešlapy
            return
        self._think_wait -= h
        if self._think_wait > 0:
            return
        if getattr(self, "think_kind", "") == "wait":    # netrpělivě ťuká chapadlem a kouká, kdy už to bude
            self._think_wait = self.rng.uniform(0.15, 0.45)
            self._start_act("tap" if self.rng.random() < 0.7 else "look")
            return
        self._think_wait = self.rng.uniform(0.25, 0.8)
        r = self.rng.random()
        if r < 0.34:
            self._start_act("tap")
        elif r < 0.60:
            self._start_act("look")
        elif r < 0.76:
            self._start_act("groom")
        else:                                    # pace a few steps around where it stopped
            hx, hy = self._think_home
            a = self.rng.uniform(0, TAU)
            d = self.rng.uniform(40, 95) * s
            self.goal = self._clamp_screen(*self._zone_point(hx + math.cos(a) * d, hy + math.sin(a) * d), -40 * s)
            self.goal_speed = 170.0 * s
            self.face = None

    def _fidget_tick(self, h):
        """Now and then one planted tendril re-plants itself (tiny lift and set-down)."""
        if self.asleep or self.omezit or self.goal is not None or math.hypot(self.vx, self.vy) > 5 * self.s:
            return
        self._fidget -= h
        if self._fidget <= 0:
            self._fidget = self.rng.uniform(2.2, 5.5) * (1.8 if self.curl > 0.5 else 1.0)
            cands = [l for l in self.legs if not l.locked and not l.swing]
            if cands:
                self._start_swing(self.rng.choice(cands), lift=8 * self.s, emerg=True)

    # ---- cursor reactions
    def _fleeing(self):
        return self.gest is not None and self.gest["kind"] == "flinch" and self.gest["ph"] == "run"

    def _react_cursor(self, h):
        c = self.cursor
        if c is None or self.mode not in ("wander", "rest"):
            return
        s = self.s
        d = math.hypot(c[0] - self.x, c[1] - self.y)
        moving = self._cursor_recent()
        if self.asleep:
            if moving and d < WAKE_R * s:
                self._wake(stretch=not self.omezit)
            return
        if self.omezit:                          # omezený pohyb: neuskakuje ani nejde za kurzorem (jen očima kouká)
            return
        a = self.gest
        kind = a["kind"] if a else None
        if moving and d < FLINCH_R * s and self.mode == "wander":     # v klidu v rohu neutíká, jen kouká
            if kind == "stretch" and a.get("wake"):
                return                                  # finish waking up first
            if kind == "flinch" and a["ph"] == "run" and self.t - self._last_flinch < 0.6:
                return
            self._start_flinch()
            return
        if CHASE_CURSOR and kind is None and self.goal is None and not self._cursor_recent(1.5) \
                and self.t >= self._next_curious:
            if 170 * s < d < 480 * s:
                rate = 0.10 if self.mode == "wander" else 0.0     # v klidu za myší nechodí
                if self.rng.random() < rate * h:
                    self._start_act("curious")

    def _start_flinch(self):
        s = self.s
        cx, cy = self.cursor
        dx, dy = self.x - cx, self.y - cy
        d = math.hypot(dx, dy)
        if d < 1e-3:
            dx, dy, d = -math.cos(self.angle), -math.sin(self.angle), 1.0
        ux, uy = dx / d, dy / d
        dist = self.rng.uniform(130, 175) * s
        m = 50 * s
        best = None
        for rot in (0.0, 0.6, -0.6, 1.2, -1.2, 1.8, -1.8):
            c, sn = math.cos(rot), math.sin(rot)
            vx, vy = ux * c - uy * sn, ux * sn + uy * c
            gx = clamp(self.x + vx * dist, m, max(m, self.w - m))
            gy = clamp(self.y + vy * dist, m, max(m, self.h - m))
            score = math.hypot(gx - cx, gy - cy)
            if best is None or score > best[0] + 1.0:
                best = (score, gx, gy)
        self._abort_act()
        self._wander_walking = False
        self.goal = (best[1], best[2])
        self.goal_speed = 780 * s
        self.face = math.atan2(cy - self.y, cx - self.x)      # back off while staring at it
        self.leap = max(self.leap, 0.35)
        self.excite = 1.0
        self.jvx += ux * 55 * s
        self.jvy += uy * 55 * s
        self.gest = {"kind": "flinch", "t": 0.0, "legs": [], "look": (cx, cy), "moves": True, "ph": "run",
                    "tt": 0.0, "watch": self.rng.uniform(1.6, 3.0)}
        self._last_flinch = self.t
        self._quiet = min(self._quiet, self.sleep_after - 8.0)
        self._next_curious = max(self._next_curious, self.t + 5.0)

    # ---- acts: idle gestures that borrow tendrils (never while a command runs, never acks)
    def _start_act(self, kind, **kw):
        s = self.s
        self._abort_act()
        a = {"kind": kind, "t": 0.0, "legs": [], "look": None}
        self.gest = a
        rng = self.rng
        if kind == "look":
            a["dur"] = rng.uniform(1.6, 3.4)
            a["next"] = 0.0
        elif kind == "stretch":
            a["wake"] = bool(kw.get("wake"))
            if a["wake"]:
                names = ("L1", "R1", "L4", "R4")
                a["dur"] = 1.25
            else:
                names = rng.choice((("L1", "R1"), ("L1", "R1", "L4", "R4"), ("L2", "L3"), ("R2", "R3")))
                a["dur"] = rng.uniform(1.2, 1.7)
            for n in names:
                self._grab(a, self.leg_by[n])
            a["st"] = 0.0
        elif kind == "groom":
            if rng.random() < 0.6:
                names, meet = ("L1", "R1"), (CORE_RX * s + 38 * s, 0.0)
            else:
                sd = rng.choice((-1, 1))
                p = "L" if sd < 0 else "R"
                names, meet = (p + "1", p + "2"), (12 * s, sd * (CORE_RY + 44) * s)
            for n in names:
                self._grab(a, self.leg_by[n])
            a["meet"] = meet
            a["dur"] = rng.uniform(1.6, 2.4)
        elif kind == "tap":
            sd = rng.choice((-1, 1))
            l = self._task_leg(sd)
            self._grab(a, l)
            tx, ty = self.to_world(l.hip[0] + 0.58 * l.reach, sd * 34 * s)
            n = rng.choice((2, 3))
            a["cs"] = [0.32 + 0.30 * k for k in range(n)]
            a["ps"] = [(tx + rng.uniform(-6, 6) * s, ty + rng.uniform(-6, 6) * s) for _ in range(n)]
            a["start"] = (l.fx, l.fy, l.z)
            a["ci"] = 0
            a["look"] = (tx, ty)
        elif kind == "peek":
            self._last_peek = self.t
            x, y, w, hh = self.x, self.y, self.w, self.h
            inner = 230 * s
            edges = [(x, "L"), (w - x, "R"), (y, "T"), (hh - y, "B")]
            edges.sort(key=lambda e: e[0] + rng.uniform(0, 150) * s)
            e = edges[0][1]
            yy = clamp(y + rng.uniform(-120, 120) * s, 120 * s, max(120 * s, hh - 120 * s))
            xx = clamp(x + rng.uniform(-120, 120) * s, 120 * s, max(120 * s, w - 120 * s))
            if e == "L":
                tgt, out, back = (-8 * s, yy), math.pi, (inner, yy + rng.uniform(-80, 80) * s)
            elif e == "R":
                tgt, out, back = (w + 8 * s, yy), 0.0, (w - inner, yy + rng.uniform(-80, 80) * s)
            elif e == "T":
                tgt, out, back = (xx, -8 * s), -math.pi / 2, (xx + rng.uniform(-80, 80) * s, inner)
            else:
                tgt, out, back = (xx, hh + 8 * s), math.pi / 2, (xx + rng.uniform(-80, 80) * s, hh - inner)
            a.update(ph="go", out=out, back=back, moves=True, wait=rng.uniform(1.2, 2.2), tt=0.0)
            self.goal = tgt
            self.goal_speed = 300 * s
            self.face = None
        elif kind == "curious":
            c = self.cursor
            dx, dy = c[0] - self.x, c[1] - self.y
            d = math.hypot(dx, dy) or 1.0
            ux, uy = dx / d, dy / d
            back = 0.62 * self.reach + 24 * s
            m = 30 * s
            self.goal = (clamp(c[0] - ux * back, m, max(m, self.w - m)), clamp(c[1] - uy * back, m, max(m, self.h - m)))
            self.goal_speed = 115 * s
            self.face = math.atan2(dy, dx)
            a.update(ph="approach", c0=c, look=c, moves=True, tt=0.0, hit=False)
            self._next_curious = self.t + rng.uniform(12.0, 25.0)
            self._wander_walking = False
        elif kind == "happy":
            names = ("L1", "R1", "L2", "R2") if rng.random() < 0.5 or self.mode == "rest" else ("L1", "R1")
            for n in names:
                self._grab(a, self.leg_by[n])
            a["dur"] = MOOD_DUR
            if self.mode == "wander":
                self.goal = None
        elif kind == "scratch":
            self._grab(a, self.leg_by[rng.choice(("L2", "R2"))])
            a["dur"] = MOOD_DUR
        elif kind == "wave":
            # one front leg high up, swinging side to side like a hand: "hey, I need you"
            self._grab(a, self.leg_by[rng.choice(("L1", "R1"))])
            a["dur"] = max(1.0, min(600.0, float(kw.get("dur") or 30.0)))
            if self.mode == "wander":
                self.goal = None
        else:
            raise ValueError("unknown act %r" % kind)
        return a

    def _grab(self, a, l):
        if l.locked:
            return
        self._set_drip(l)
        l.locked = True
        l.swing = False
        a["legs"].append(l)

    def _release_legs(self, a):
        for l in a.get("legs", ()):
            if l.locked:
                l.locked = False
                l.over = False
                self._start_swing(l, lift=max(8 * self.s, l.z))
        a["legs"] = []

    def _abort_act(self):
        a = self.gest
        if a is None:
            return
        self.gest = None
        self._release_legs(a)
        if a.get("moves"):
            self.goal = None
        self.face = None

    def _finish_act(self):
        self._abort_act()
        if self.mode == "wander":
            self._wander_walking = False
            self._wander_wait = self.rng.uniform(0.3, 1.0)

    def _tip_to(self, l, tx, ty, tz, h, rate):
        k = 1.0 - math.exp(-rate * h)
        l.fx += (tx - l.fx) * k
        l.fy += (ty - l.fy) * k
        l.z += (tz - l.z) * k
        hx, hy = self.hip_world(l)
        l.stretch = clamp(math.hypot(l.fx - hx, l.fy - hy) / (0.97 * l.reach), 1.0, MAX_STRETCH)

    def _out_angle(self, l):
        """World direction from a tendril's hip toward its walking rest point."""
        return self.angle + math.atan2(l.rest[1] - l.hip[1], l.rest[0] - l.hip[0])

    def _act_look(self, a, h):
        a["next"] -= h
        if a["next"] <= 0:
            a["next"] = self.rng.uniform(0.45, 1.1)
            ang = self.angle + self.rng.uniform(-1.5, 1.5)
            dist = self.rng.uniform(150, 350) * self.s
            a["look"] = (self.x + math.cos(ang) * dist, self.y + math.sin(ang) * dist)
            if self.rng.random() < 0.35:
                self.face = self.angle + self.rng.uniform(-0.9, 0.9)
        return a["t"] >= a["dur"]

    def _act_stretch(self, a, h):
        s = self.s
        t, dur = a["t"], a["dur"]
        lvl = smooth(t / 0.4) * (1.0 - smooth((t - (dur - 0.3)) / 0.3))
        a["st"] = lvl
        for i, l in enumerate(a["legs"]):
            hx, hy = self.hip_world(l)
            ang = self._out_angle(l) + l.side * 0.12 * lvl
            r = l.reach * (0.62 + 0.55 * lvl)
            tr = 1.6 * s * math.sin(TAU * 9.0 * t + i * 1.7) * lvl        # trembling with effort
            c, sn = math.cos(ang), math.sin(ang)
            self._tip_to(l, hx + c * r - sn * tr, hy + sn * r + c * tr, (5 + 5 * lvl) * s, h, 9.0)
        return t >= dur

    def _act_groom(self, a, h):
        s = self.s
        t = a["t"]
        mu, mv = a["meet"]
        osc = math.sin(TAU * 3.4 * t)
        z = (12 + 2.5 * math.sin(TAU * 6.8 * t)) * s
        for k, l in enumerate(a["legs"]):
            sg = 1 if k == 0 else -1
            tx, ty = self.to_world(mu + sg * osc * 8 * s, mv - sg * 2.5 * s)
            self._tip_to(l, tx, ty, z, h, 12.0)
        return t >= a["dur"]

    def _act_tap(self, a, h):
        s = self.s
        t = a["t"]
        l = a["legs"][0]
        cs, ps = a["cs"], a["ps"]
        x, y, z = self._drum(t, cs, ps, a["start"], 20 * s)
        if t < cs[0]:
            z *= smooth(t / 0.15)
        l.fx, l.fy, l.z = x, y, z
        self._need_stretch(l, x, y)
        while a["ci"] < len(cs) and t >= cs[a["ci"]]:
            px, py = ps[a["ci"]]
            self.ripples.append([px, py, 0.0, 0.5])
            a["ci"] += 1
        return t >= cs[-1] + 0.22

    def _act_peek(self, a, h):
        if a["ph"] == "go":
            if self.goal is None:
                a["ph"] = "peek"
                a["tt"] = 0.0
                ox, oy = math.cos(a["out"]), math.sin(a["out"])
                a["look"] = (self.x + ox * 400 * self.s, self.y + oy * 400 * self.s)
        elif a["ph"] == "peek":
            a["tt"] += h
            self.face = a["out"] + 0.35 * math.sin(a["tt"] * 2.4)
            if a["tt"] >= a["wait"]:
                a["ph"] = "back"
                a["look"] = None
                self.face = None
                self.goal = a["back"]
                self.goal_speed = WANDER_SPEED * 1.2 * self.s
        elif self.goal is None:
            return True
        return a["t"] > 25.0

    def _act_flinch(self, a, h):
        c = self.cursor
        if c is not None:
            a["look"] = c
            if math.hypot(c[0] - self.x, c[1] - self.y) > 8 * self.s:
                self.face = math.atan2(c[1] - self.y, c[0] - self.x)
        if a["ph"] == "run":
            if self.goal is None or a["t"] > 1.6:
                self.goal = None
                a["ph"] = "watch"
                a["tt"] = 0.0
        else:
            a["tt"] += h
            if a["tt"] >= a["watch"]:
                return True
        return False

    def _act_curious(self, a, h):
        s = self.s
        c = self.cursor
        if c is None or math.hypot(c[0] - a["c0"][0], c[1] - a["c0"][1]) > 30 * s:
            return True                                   # the pointer moved away: lost interest
        a["look"] = c
        if math.hypot(c[0] - self.x, c[1] - self.y) > 8 * s:
            self.face = math.atan2(c[1] - self.y, c[0] - self.x)
        ph = a["ph"]
        if ph == "approach":
            if self.goal is None or a["t"] > 8.0:
                self.goal = None
                _, v = self.to_local(*c)
                l = self._task_leg(1 if v > 0 else -1)
                if l.swing and a["t"] < 9.0:
                    return False
                self._grab(a, l)
                a["ph"] = "poke"
                a["tt"] = 0.0
        elif ph == "poke":
            a["tt"] += h
            tt = a["tt"]
            if not a["legs"]:
                return True
            l = a["legs"][0]
            hx, hy = self.hip_world(l)
            dx, dy = c[0] - hx, c[1] - hy
            d = math.hypot(dx, dy) or 1.0
            ux, uy = dx / d, dy / d
            near = (c[0] - ux * 18 * s, c[1] - uy * 18 * s)
            if tt < 0.55:
                tgt, z, rate = near, 16 * s, 6.0          # slow, careful reach
            elif tt < 1.35:
                q = ((tt - 0.55) / 0.4) % 1.0
                hit = 0.30 < q < 0.55
                if hit:
                    tgt, z, rate = (c[0] - ux * 3 * s, c[1] - uy * 3 * s), 0.0, 26.0
                    if not a["hit"]:
                        self.ripples.append([tgt[0], tgt[1], 0.0, 0.3])
                else:
                    tgt, z, rate = near, 12 * s, 18.0
                a["hit"] = hit
            elif tt < 1.7:
                tgt, z, rate = near, 14 * s, 8.0
            else:
                self._release_legs(a)
                a["ph"] = "watch"
                a["tt"] = 0.0
                return False
            self._tip_to(l, tgt[0], tgt[1], z, h, rate)
        else:
            a["tt"] += h
            if a["tt"] > 1.0:
                return True
        return False

    def _act_happy(self, a, h):
        s = self.s
        t = a["t"]
        lvl = smooth(t / 0.25) * (1.0 - smooth((t - a["dur"] + 0.3) / 0.3))
        for i, l in enumerate(a["legs"]):
            hx, hy = self.hip_world(l)
            wave = 0.5 * math.sin(TAU * 2.3 * t + i * 1.4)
            ang = self._out_angle(l) + l.side * (0.25 + wave) * lvl
            r = l.reach * (0.58 + 0.14 * lvl)
            z = (4 + (28 + 8 * math.sin(TAU * 4.6 * t + i)) * lvl) * s
            self._tip_to(l, hx + math.cos(ang) * r, hy + math.sin(ang) * r, z, h, 14.0)
        return t >= a["dur"]

    def _act_wave(self, a, h):
        s = self.s
        t = a["t"]
        if not a["legs"]:
            return True
        l = a["legs"][0]
        lvl = smooth(t / 0.35) * (1.0 - smooth((t - a["dur"] + 0.35) / 0.35))
        hx, hy = self.hip_world(l)
        # big slow swings in bursts (wave-wave-wave, short pause) so it reads as a gesture, not a twitch
        burst = 0.35 + 0.65 * smooth(math.sin(TAU * 0.33 * t) * 2.0 + 0.6)
        sw = math.sin(TAU * 2.2 * t) * 0.55 * burst
        ang = self._out_angle(l) + l.side * (0.15 + sw) * lvl
        r = l.reach * (0.62 + 0.18 * lvl)
        z = (6 + 46 * lvl) * s
        self._tip_to(l, hx + math.cos(ang) * r, hy + math.sin(ang) * r, z, h, 16.0)
        return t >= a["dur"]

    def _act_scratch(self, a, h):
        s = self.s
        t = a["t"]
        l = a["legs"][0]
        lvl = smooth(t / 0.3) * (1.0 - smooth((t - a["dur"] + 0.3) / 0.3))
        # the tip rubs the far side of the core, a little behind the eyes
        u = (-14 + 6 * math.sin(TAU * 4.5 * t)) * s
        v = (l.side * 0.30 * CORE_RY + 3 * math.cos(TAU * 4.5 * t)) * s
        tx, ty = self.to_world(u, v)
        rx, ry = self.to_world(*self._rest_local(l))
        self._tip_to(l, rx + (tx - rx) * lvl, ry + (ty - ry) * lvl, (6 + 26 * lvl) * s, h, 16.0)
        l.over = lvl > 0.35
        return t >= a["dur"]

    # ----------------------------------------------------------- body ------
    def _move_body(self, h):
        s = self.s
        boost = 1.0
        if self.leap > 0:
            self.leap = max(0.0, self.leap - h)
            boost = 1.7
        acc = ACCEL * s * boost
        dvx = dvy = 0.0
        if self.goal is not None:
            dx, dy = self.goal[0] - self.x, self.goal[1] - self.y
            dist = math.hypot(dx, dy)
            if dist > 1e-6:
                align = 1.0          # the creature moves in any direction without turning first
                vmax = self.goal_speed * boost
                if not self.flow and dist < FLOW_DIST * s:
                    vmax = min(vmax, STEP_SPEED * s * boost)      # short trips are walked, not flown
                gv = self._goal_vc
                vend = gv[1] if gv is not None and gv[0] == self.goal else 0.0   # průjezdní bod: nebrzdí do nuly
                if vend > 0.0:
                    sp = min(vmax, math.sqrt(vend * vend + 2 * acc * 0.8 * dist))
                else:
                    sp = min(vmax, math.sqrt(2 * acc * 0.8 * dist)) * max(align, 0.12 if dist < 8 * s else 0.0)
                dvx, dvy = dx / dist * sp, dy / dist * sp
            gv = self._goal_vc
            if gv is not None and gv[0] == self.goal:
                pass                                   # průjezdní bod přepne úkol (_follow_path), tady se nestojí
            elif dist < 0.6 * s and math.hypot(self.vx, self.vy) < 40 * s:
                self.x, self.y = self.goal
                self.vx = self.vy = 0.0
                self.goal = None
                dvx = dvy = 0.0
        ex, ey = dvx - self.vx, dvy - self.vy
        e = math.hypot(ex, ey)
        lim = acc * h
        if e > lim:
            ex, ey = ex / e * lim, ey / e * lim
        self.vx += ex
        self.vy += ey
        self.x += self.vx * h
        self.y += self.vy * h
        # heading
        target = self.face
        lim = TURN_RATE
        if target is None:
            sp = math.hypot(self.vx, self.vy)
            if sp > 25 * s:
                target = math.atan2(self.vy, self.vx)
                if self.flow:
                    lim = TURN_FLOW
                else:
                    # walking on planted tendrils: drift towards the travel direction only as fast
                    # as the tips can follow without strobing (the slower the walk, the faster the turn)
                    lim = clamp((FLOW_ON * 0.92 * s - sp) / (SPIN_R * s), 0.0, 1.2)
        if target is not None:
            diff = angdiff(target, self.angle)
            rate = clamp(diff * 10.0, -lim, lim)
            self.omega += clamp(rate - self.omega, -TURN_ACC * h, TURN_ACC * h)
        else:
            self.omega += clamp(-self.omega, -TURN_ACC * h, TURN_ACC * h)
        self.angle = (self.angle + self.omega * h + math.pi) % TAU - math.pi

    # ----------------------------------------------------------- gait ------
    def _desired(self, l):
        u, v = self._rest_local(l)
        c, sn = math.cos(self.angle), math.sin(self.angle)
        rx, ry = u * c - v * sn, u * sn + v * c
        lead = self.step_T * 0.55
        dx = (self.vx - ry * self.omega) * lead
        dy = (self.vy + rx * self.omega) * lead
        m = math.hypot(dx, dy)
        cap = 70 * self.s
        if m > cap:
            dx, dy = dx / m * cap, dy / m * cap
        x, y = self.x + rx + dx, self.y + ry + dy
        hx, hy = self.hip_world(l)
        d = math.hypot(x - hx, y - hy)
        lim = 0.9 * l.reach
        if d > lim:
            x, y = hx + (x - hx) * lim / d, hy + (y - hy) * lim / d
        return x, y

    def _set_drip(self, l):
        if l.z < 0.5:
            l.drip = (l.fx, l.fy)

    def _update_drips(self, h):
        s = self.s
        for l in self.legs:
            if l.drip is None:
                continue
            dx, dy = l.fx - l.drip[0], l.fy - l.drip[1]
            stretch = math.hypot(math.hypot(dx, dy), l.z * 1.3)
            landed = not l.swing and not l.locked
            if stretch > DRIP_SNAP * s and self.rng.random() < 0.55:
                k = 0.3
                self.drops.append([l.drip[0] + dx * k, l.drip[1] + dy * k, 0.0, (1.6 + 0.8 * self.rng.random()) * s])
                l.drip = None
            elif stretch > DRIP_SNAP * s or landed:
                l.drip = None
        if self.drops:
            for d in self.drops:
                d[2] += h
            self.drops = [d for d in self.drops if d[2] < DROP_LIFE]
            if len(self.drops) > 24:
                self.drops = self.drops[-24:]

    def _start_swing(self, l, lift=None, emerg=False):
        if not l.swing:
            self._set_drip(l)
        l.swing = True
        l.emerg = emerg
        l.sw_t = 0.0
        l.sw_T = self.step_T
        if not l.locked:
            # krátký rychlý krok je v pořádku, ale daleko odbloudilá špička (otočka, nouzový krok) se
            # nepřenese „teleportem“: přenos trvá aspoň tak dlouho, aby špička nepřekročila STEP_TIP_MAX
            tx, ty = self._desired(l)
            l.sw_T = max(l.sw_T, 1.5 * math.hypot(tx - l.fx, ty - l.fy) / (STEP_TIP_MAX * self.s))
        l.sx, l.sy = l.fx, l.fy
        l.sz = l.z
        l.sw_lift = lift if lift is not None else self._lift

    def _flow_target(self, l, speed):
        """Where a streaming tendril tip wants to be.  Travelling: behind the core (against the
        velocity), fanned out and undulating.  Spinning on the spot: its rest spot (the lag of
        the follower makes the tendrils swirl).  Blended by speed."""
        s = self.s
        ru, rv = self._rest_local(l)
        rx, ry = self.to_world(ru, rv)
        w = smooth(clamp((speed - 110.0 * s) / max(1.0, (FLOW_ON - 110.0) * s), 0.0, 1.0))
        if w <= 0.0:
            return rx, ry
        ux, uy = self.vx / speed, self.vy / speed                 # travel direction
        nx, ny = -uy, ux
        hx, hy = self.hip_world(l)
        side = (hx - self.x) * nx + (hy - self.y) * ny
        sg = (1.0 if side > 0 else -1.0) if abs(side) > 1.5 * s else float(l.side)
        k = 0.82 + 0.18 * min(1.0, speed / (WALK_SPEED * s))
        wave = math.sin(self.t * 10.5 - l.idx * 0.95 + l.side * 0.7) * 0.065 * l.reach
        if l.idx == 0:
            # the two front tendrils lead like feelers - they are in place for the tap / typing
            # that usually follows a trip
            back = -0.56 * l.reach
            lat = sg * 0.15 * l.reach + wave * 0.5
        else:
            back = (0.40 + 0.115 * l.idx) * l.reach * k
            lat = sg * (0.10 + 0.075 * l.idx) * l.reach + wave
        tx, ty = self.x - ux * back + nx * lat, self.y - uy * back + ny * lat
        return rx + (tx - rx) * w, ry + (ty - ry) * w

    def _trail(self, l, h, speed):
        tx, ty = self._flow_target(l, speed)
        # the follower's gain ramps up when a flow starts, so a planted tip accelerates smoothly
        kf = 1.0 - math.exp(-h * 9.5 * (0.10 + 0.90 * smooth(self.flow_t / 0.20)))
        l.fx += (tx - l.fx) * kf
        l.fy += (ty - l.fy) * kf
        self._keep_out(l)
        hx, hy = self.hip_world(l)
        d = math.hypot(l.fx - hx, l.fy - hy)
        lim = 0.99 * l.reach * max(1.0, l.stretch)
        if d > lim:
            kk = lim / d
            l.fx, l.fy = hx + (l.fx - hx) * kk, hy + (l.fy - hy) * kk

    def _gait_flow(self, h, speed):
        """Tendrils are off the ground and follow the core continuously (no steps)."""
        s = self.s
        kz = 1.0 - math.exp(-h * 12.0)
        for l in self.legs:
            if l.locked:
                continue
            if l.swing:
                l.swing = False
                l.emerg = False
            self._trail(l, h, speed)
            l.z += ((8.0 + 2.0 * l.idx) * s - l.z) * kz
            if l.stretch > 1.0:
                l.stretch = max(1.0, l.stretch - h * 2.5)
        k = min(1.0, h * 18)
        self.bob += (0.0 - self.bob) * k
        self.sway += (0.0 - self.sway) * k

    def _land(self):
        """End of a flow: tendrils that trail far reach for their spot one after another
        (front first); the ones that are nearly there just settle."""
        s = self.s
        for l in self.legs:
            if l.locked:
                continue
            tx, ty = self._desired(l)
            d = math.hypot(l.fx - tx, l.fy - ty)
            if d < 16 * s:
                l.swing = False
                continue
            self._start_swing(l, lift=max(l.z, 12 * s), emerg=True)
            l.sw_T = clamp(0.16 + d / (720.0 * s), 0.18, 0.46)           # far tips take their time
            l.sw_t = -(0.030 * l.idx + (0.016 if l.side > 0 else 0.0))    # staggered, not all at once

    def _gait(self, h):
        s = self.s
        speed = math.hypot(self.vx, self.vy)
        # too fast for steps (a long trip or a quick turn) -> the tendrils let go and stream/swirl
        spe_f = speed + abs(self.omega) * SPIN_R * s
        if self.flow:
            if spe_f < FLOW_OFF * s:
                self.flow = False
                self._land()
        elif spe_f > FLOW_ON * s:
            self.flow = True
            self.flow_t = 0.0
        if self.flow:
            self.flow_t += h
            self._gait_flow(h, speed)
            return
        spe = speed + abs(self.omega) * 80 * s
        # krok = STEP_LEN (0,4–0,8 průměru těla); rychlejší chůze = vyšší kadence, ne delší krok ani cval
        # (nikdy se nepřekládají všechny nožičky najednou – střídají se dvě skupiny po čtyřech)
        slen = STEP_LEN[0] + (STEP_LEN[1] - STEP_LEN[0]) * min(1.0, spe / (STEP_SPEED * s))
        self.step_T = clamp(slen * s / (2.0 * max(spe, 1e-3)), STEP_T_MIN, 0.30)
        self._lift = (16 + 12 * min(1.0, spe / (450 * s))) * s      # nožičky se zvedají a ťukají shora
        prog = {}
        for l in self.legs:
            if l.swing and not l.locked:
                l.sw_t += h
                if l.sw_t < 0.0:                    # staggered landing: this tendril has not started yet -
                    self._trail(l, h, speed)        # keep it following the core meanwhile
                    l.sx, l.sy, l.sz = l.fx, l.fy, l.z
                    continue
                p = clamp(l.sw_t / l.sw_T, 0.0, 1.0)
                tx, ty = self._desired(l)
                e = smooth(p)                   # smoothstep: peak tip speed only 1.5x the average
                l.fx = l.sx + (tx - l.sx) * e
                l.fy = l.sy + (ty - l.sy) * e
                if p < 1.0:
                    self._keep_out(l)
                l.z = math.sin(math.pi * p) * l.sw_lift + l.sz * (1.0 - e)
                if p >= 1.0:
                    l.swing = False
                    l.fx, l.fy, l.z = tx, ty, 0.0
                    if not l.emerg and speed > 20 * s and len(self.ripples) < 12:
                        self.ripples.append([tx, ty, RIPPLE_LIFE * 0.35, 0.14])   # ťuknutí nožičky o plochu
                elif not l.emerg:
                    # single emergency / fidget steps do not block their group from its turn
                    prog[l.group] = min(prog.get(l.group, 1.0), p)
            elif not l.locked and l.z > 0.0:        # landed without a step: the tip sinks to the ground
                l.z = max(0.0, l.z - h * 150.0 * s)
        moving = speed > 6 * s or abs(self.omega) > 0.25
        if not prog:                                # druhá skupina se zvedne, až první dosedne (opora)
            thr = 14 * s if moving else 5 * s
            best = None
            for g in (0, 1):
                if g in prog:
                    continue
                err = 0.0
                for l in self.legs:
                    if l.group == g and not l.locked and not l.swing:
                        tx, ty = self._desired(l)
                        err = max(err, math.hypot(l.fx - tx, l.fy - ty))
                if err > thr:
                    score = err + (6 * s if g != self.last_group else 0.0)
                    if best is None or score > best[0]:
                        best = (score, g)
            if best is not None:
                g = best[1]
                self.last_group = g
                for l in self.legs:
                    if l.group == g and not l.locked and not l.swing:
                        tx, ty = self._desired(l)
                        if moving or math.hypot(l.fx - tx, l.fy - ty) > 2 * s:
                            self._start_swing(l)
        # emergency: a planted tip got out of reach -> step it now; never let a free tip
        # leave its reach (it slides along instead - liquid tendrils may slip)
        for l in self.legs:
            if l.locked:
                continue
            hx, hy = self.hip_world(l)
            d = math.hypot(l.fx - hx, l.fy - hy)
            if l.stretch > 1.0:                 # a released gesture tendril shrinks back smoothly,
                need = d / (0.985 * l.reach)    # never faster than its tip comes home
                l.stretch = max(1.0, min(l.stretch, max(need, l.stretch - h * 2.5)))
            if not l.swing and (d > 0.96 * l.reach or d < 0.06 * l.reach):
                self._start_swing(l, emerg=True)
            lim = 0.99 * l.reach * l.stretch
            if d > lim:
                k = lim / d
                l.fx, l.fy = hx + (l.fx - hx) * k, hy + (l.fy - hy) * k
                if l.swing:
                    l.sx, l.sy = hx + (l.sx - hx) * k, hy + (l.sy - hy) * k
        # bob / sway from the gait
        bob_t, sway_t = 0.0, 0.0
        for l in self.legs:
            if l.swing and not l.locked:
                p = clamp(l.sw_t / max(l.sw_T, 1e-6), 0, 1)
                v = math.sin(math.pi * p)
                bob_t = max(bob_t, v)
                sway_t = v if l.group == 0 else -v
        k = min(1.0, h * 18)
        self.bob += (bob_t * 2.4 * s - self.bob) * k
        self.sway += (sway_t * 1.6 * s - self.sway) * k

    def _secondary(self, h):
        """Liquid jiggle of the core: damped spring driven by body acceleration."""
        s = self.s
        ax, ay = (self.vx - self._pvx) / h, (self.vy - self._pvy) / h
        self._pvx, self._pvy = self.vx, self.vy
        K, C, M = 160.0, 11.0, 0.004
        self.jvx += (-K * self.jx - C * self.jvx - ax * M * 1.0) * h * 1.0
        self.jvy += (-K * self.jy - C * self.jvy - ay * M * 1.0) * h * 1.0
        self.jx += self.jvx * h
        self.jy += self.jvy * h
        m = math.hypot(self.jx, self.jy)
        cap = 9 * s
        if m > cap:
            self.jx, self.jy = self.jx / m * cap, self.jy / m * cap
        speed = math.hypot(self.vx, self.vy)
        a_t = clamp(speed / (500 * s) + abs(self.omega) / 5.0, 0.0, 1.0)
        self.act += (a_t - self.act) * min(1.0, h * 5)

    # ----------------------------------------------------------- alive -----
    def _alive(self, h):
        """Breathing, blinking, sleep, moods, eye direction - pure state, no acks."""
        s = self.s
        rng = self.rng
        # ---- sleep (rest mode only)
        idle_rest = self.mode == "rest" and self.task is None and not self.queue
        if idle_rest and self.goal is None and self.gest is None and self.perch is not None and not self.omezit:
            self.web_idle += h
        elif not idle_rest or self.goal is not None or self.omezit:
            self.web_idle = 0.0
        if self.web_idle > WEB_AFTER:
            if self.web_at is None or self.web_k <= 0.0:
                self.web_at = (self.x + 10 * s, self.y + 4 * s)
            self.web_k = min(1.0, self.web_k + h / WEB_BUILD)
        elif self.web_k > 0.0 and self.web_idle == 0.0:
            self.web_k = max(0.0, self.web_k - h * 1.5)          # odchází: pavučina rychle zmizí
        if idle_rest:
            self._quiet += h
        else:
            self._quiet = 0.0
            self.asleep = False
        if (not self.asleep and idle_rest and self.gest is None and self.goal is None
                and self._quiet >= self.sleep_after and self.curl > 0.9):
            self.asleep = True
            self._z_spawn = 0.6
        elif self.asleep and self.goal is not None:
            self._wake(stretch=False)              # the perch moved (panel dragged): wake up, no sleep-walking
        tgt = 1.0 if self.asleep else 0.0
        rate = 0.6 if tgt > self.sleep else 5.0
        self.sleep += clamp(tgt - self.sleep, -rate * h, rate * h)
        if self.asleep and self.sleep > 0.5:
            self._z_spawn -= h
            if self._z_spawn <= 0:
                self._z_spawn = rng.uniform(1.1, 1.6)
                self.zs.append([0.0, rng.uniform(0, TAU), rng.uniform(0.8, 1.15)])
        if self.zs:
            for z in self.zs:
                z[0] += h if self.asleep else 3 * h
            self.zs = [z for z in self.zs if z[0] < Z_LIFE]
        # ---- breathing (phase integrated -> the rate can change without jumps)
        self.excite = max(0.0, self.excite - h * 0.5)
        f = 2.1 * (1.0 - 0.45 * self.sleep) * (1.0 + 1.3 * self.excite)
        if self.omezit:
            f *= 0.7                               # omezený pohyb: klidnější dech
        self.breath_ph = (self.breath_ph + f * h) % (TAU * 64)
        # ---- blinking (random, sometimes a double blink); closed while asleep
        if self.asleep:
            self._blink = max(self._blink, 0.5)
        else:
            self._blink -= h
            if self._blink < -BLINK_T:
                if not self._blink2 and rng.random() < 0.22:
                    self._blink, self._blink2 = 0.12, True
                else:
                    self._blink, self._blink2 = rng.uniform(2.2, 5.5), False
        # ---- moods
        if self.mood_tmp and self.t >= self.mood_tmp[1]:
            self.mood_tmp = None
        cur = self.mood_tmp[0] if self.mood_tmp else None
        k6 = min(1.0, h * 6.0)
        self.m_happy += ((1.0 if cur == "happy" else 0.0) - self.m_happy) * k6
        self.m_conf += ((1.0 if cur == "confused" else 0.0) - self.m_conf) * k6
        self.m_focus += ((1.0 if self.mood == "focused" and cur is None else 0.0) - self.m_focus) * min(1.0, h * 4)
        tilt = 0.24 * self.m_conf * (1.0 + 0.2 * math.sin(self.t * 2.3))
        self.tilt += (tilt - self.tilt) * k6
        # ---- core elongation: stretching gesture / waking up
        st = 0.0
        if self.gest is not None and self.gest["kind"] == "stretch":
            st = self.gest.get("st", 0.0)
        wk = self.t - self._wake_t
        if 0.0 <= wk < 0.9:
            st = max(st, math.sin(math.pi * wk / 0.9))
        self.stretch_k += (st - self.stretch_k) * min(1.0, h * 7)
        # ---- typing: lean toward the keys, dip per tap
        tk = self.task
        lean = 7 * s if tk is not None and tk["kind"] == "type" and tk["ph"] in ("windup", "typing") else 0.0
        self.lean += (lean - self.lean) * min(1.0, h * 9)
        self.kick *= math.exp(-h * 16)
        self._update_look(h)

    def _look_target(self):
        t = self.task
        if getattr(self, "shift", False) and self.cursor is not None and t is None:
            return self.cursor                  # Shift = majitel na mě míří: koukám na jeho myš
        if t is not None:
            k = t["kind"]
            if k == "click":
                return (t["x"], t["y"])
            if k == "type":
                return t.get("look") or (t["x"], t["y"])
            if k == "scroll":
                return t.get("p0")
            return self.goal
        a = self.gest
        if a is not None and a.get("look") is not None:
            return a["look"]
        if self._cursor_recent(5.0):
            return self.cursor
        return None

    def _update_look(self, h):
        s = self.s
        pt = None if self.asleep else self._look_target()
        if pt is not None:
            u, v = self.to_local(*pt)
            d = math.hypot(u, v)
            if d > 1e-6:
                k = min(1.0, d / (140 * s))
                lu, lv = u / d * k, v / d * k
            else:
                lu = lv = 0.0
        elif self.asleep:
            lu = lv = 0.0
        else:
            # idle saccades: glance around now and then
            self._look_t -= h
            if self._look_t <= 0:
                self._look_t = self.rng.uniform(0.9, 3.2) * (2.5 if self.omezit else 1.0)
                if self.rng.random() < (0.6 if self.omezit else 0.3):
                    self._look_dir = (0.0, 0.0)
                else:
                    a = self.rng.uniform(-1.3, 1.3)
                    r = self.rng.uniform(0.4, 1.0)
                    self._look_dir = (math.cos(a) * r, math.sin(a) * r)
            lu, lv = self._look_dir
        k = 1.0 - math.exp(-h * 14.0)
        self.look_u += (lu - self.look_u) * k
        self.look_v += (lv - self.look_v) * k

    # -------------------------------------------------------- geometry -----
    def geometry(self):
        s = self.s
        t = self.t
        hap, conf = self.m_happy, self.m_conf
        calm = self.omezit                                    # omezený pohyb: výraz zůstane, poskakování ne
        hap_m = hap * (0.15 if calm else 1.0)
        bounce = hap_m * abs(math.sin(TAU * 2.6 * t))          # happy hops
        ang0 = self.angle
        ang = ang0 + hap_m * 0.10 * math.sin(TAU * 5.2 * t) + self.tilt * (0.5 if calm else 1.0)   # happy wiggle / confused tilt
        ca, sa = math.cos(ang), math.sin(ang)
        c0, s0 = math.cos(ang0), math.sin(ang0)
        # render centre of the core (jiggle + gait sway + bob towards the viewer + typing lean/dip)
        kick = self.kick
        lean = self.lean + 2.4 * s * kick
        side = self.kick_side * 1.2 * s * kick
        cx = self.x + self.jx - s0 * self.sway + c0 * lean - s0 * side
        cy = self.y + self.jy + c0 * self.sway - self.bob * 0.5 + s0 * lean + c0 * side - bounce * 6 * s
        breathe = 1.0 + ((0.025 * (0.6 + 0.4 * self.curl) + 0.02 * self.sleep) * (0.4 if calm else 1.0)
                         * math.sin(self.breath_ph))
        spread = hap_m * 0.07 * (1.0 - bounce) ** 3 + 0.03 * kick  # squash on landing / pressing a key
        el_u = (1.0 + 0.12 * self.stretch_k) * (1.0 + spread)
        el_v = (1.0 - 0.07 * self.stretch_k) * (1.0 + spread)
        # squash & stretch along velocity
        speed = math.hypot(self.vx, self.vy)
        st = clamp(speed / (1100 * s), 0.0, 1.0) * (0.20 + (0.10 if self.leap > 0 else 0.0))
        if speed > 1e-3:
            vdx, vdy = self.vx / speed, self.vy / speed
        else:
            vdx, vdy = ca, sa
        st_a, st_p = 1.0 + st, 1.0 / (1.0 + st * 0.8)

        def deform(px, py):
            dx, dy = px - cx, py - cy
            al = dx * vdx + dy * vdy
            pp_x, pp_y = dx - al * vdx, dy - al * vdy
            return cx + al * vdx * st_a + pp_x * st_p, cy + al * vdy * st_a + pp_y * st_p

        def loc(u, v):
            return deform(cx + u * ca - v * sa, cy + u * sa + v * ca)

        # ---- core blob outline
        wob = 1.0 + 1.6 * self.act + math.hypot(self.jx, self.jy) / (4 * s)
        curl_shrink = 1.0 - 0.06 * self.curl - 0.04 * self.sleep
        hip_ang = [math.atan2(l.hip[1], l.hip[0]) for l in self.legs]
        blob = []
        gq = self.gulp                                           # just swallowed a soul: a quick swell
        gulp_k = 1.0 + 0.16 * gq * gq * (1.0 + 0.25 * math.sin(t * 38.0) * gq)
        rx0 = CORE_RX * s * breathe * curl_shrink * el_u * gulp_k
        ry0 = CORE_RY * s * breathe * curl_shrink * el_v * gulp_k
        for k in range(N_BLOB):
            th = TAU * k / N_BLOB
            c, sn = math.cos(th), math.sin(th)
            re = rx0 * ry0 / math.sqrt((ry0 * c) ** 2 + (rx0 * sn) ** 2)
            w = (0.045 * math.sin(2 * th + 1.3 * t) + 0.032 * math.sin(3 * th - 2.2 * t + 1.0)
                 + 0.022 * math.sin(5 * th + 3.1 * t + 2.0)) * wob
            bump = 0.0
            for ha in hip_ang:
                d = angdiff(th, ha)
                bump += math.exp(-(d / 0.26) ** 2)
            r = re * (1 + w) + bump * 3.2 * s
            blob.append(loc(r * c, r * sn))

        # ---- tendrils
        body_z = 16 * s + self.bob + bounce * 14 * s - 4 * s * self.sleep - 3 * s * kick
        legs_out, legs_z, tendrils, reach_ratio = [], [], [], []
        for i, l in enumerate(self.legs):
            hx, hy = loc(l.hip[0] * breathe, l.hip[1] * breathe)
            l1, l2 = l.l1 * l.stretch, l.l2 * l.stretch
            # lifted tips rise toward the viewer a little (screen-up)
            fx, fy = l.fx, l.fy - l.z * 0.30
            (kx, ky), (fx2, fy2) = ik2(hx, hy, fx, fy, l1, l2, l.bend)
            legs_out.append([(hx, hy), (kx, ky), (fx2, fy2)])
            # a tendril can coil tighter than a 2-bone leg: draw to the real tip when it is
            # closer than the IK minimum
            if math.hypot(fx - hx, fy - hy) < abs(l1 - l2) + 1e-3:
                fx2, fy2 = fx, fy
                ch = math.hypot(fx - hx, fy - hy) + 1e-6
                kx = (hx + fx) * 0.5 - (fy - hy) / ch * l.bend * 0.45 * ch
                ky = (hy + fy) * 0.5 + (fx - hx) / ch * l.bend * 0.45 * ch
            loop = None
            if l.over:
                # reaching over its own core: the tendril leaves the side, swings round and comes
                # back onto the core like an arm (cubic loop; a quadratic would only make a spike)
                fx2, fy2 = fx, fy
                ox, oy = hx - cx, hy - cy
                ol = math.hypot(ox, oy) or 1.0
                ox, oy = ox / ol, oy / ol
                fwx, fwy = ca, sa
                R = 70 * s
                loop = ((hx + ox * R + fwx * 30 * s, hy + oy * R + fwy * 30 * s - 12 * s),
                        (fx + ox * R - fwx * 34 * s, fy + oy * R - fwy * 34 * s - 12 * s))
            kz = 26 * s + l.z * 0.6
            legs_z.append([body_z, kz, l.z])
            reach_ratio.append(math.hypot(fx2 - hx, fy2 - hy) / (l.reach * l.stretch))
            tendrils.append(self._tendril(i, l, (hx, hy), (kx, ky), (fx2, fy2), body_z, kz, loop))

        # ---- eyes: two soft glowing dots that look around, blink, squint, close in sleep
        bl = self._blink
        open_k = 1.0 if bl > 0 else clamp(abs(bl + 0.07) / 0.07, 0.08, 1.0)
        open_k *= (1.0 - 0.93 * self.sleep) * (1.0 - 0.42 * self.m_focus) * (1.0 + 0.30 * self.excite)
        er = 2.3 * s * (1.0 + 0.25 * self.excite)
        du, dv = self.look_u * 3.4 * s, self.look_v * 5.0 * s
        eyes = []
        for sd in (-1, 1):
            k = open_k * ((1.0 - 0.5 * conf) if sd < 0 else (1.0 + 0.12 * conf))   # confused squint
            ex, ey = loc(CORE_RX * 0.60 * s + du, sd * CORE_RY * 0.33 * s + dv)
            eyes.append((ex, ey, er, max(0.05, k)))
        # omezený pohyb: úsměv nejvýš napůl – skiny (skins._freak) spouštějí „bláznivou chvilku“ až nad 0,5
        face = {"happy": min(hap, CALM_HAPPY) if calm else hap, "confused": conf, "sleep": self.sleep,
                "focus": self.m_focus, "angle": ang}
        zs = []
        bx, by = cx + 14 * s, cy - 26 * s
        for age, ph, sz in self.zs:
            al = smooth(age / 0.4) * (1.0 - smooth((age - (Z_LIFE - 0.8)) / 0.8))
            zs.append((bx + (8 * age + 5 * math.sin(age * 2.2 + ph)) * s, by - 20 * age * s,
                       (7 + 3 * age) * s * sz, al))
        qmark = None
        if conf > 0.03:
            qmark = (cx + 6 * s, cy - (CORE_RY + 30) * s - 3 * s * math.sin(t * 3.0), 16 * s, conf)

        sh_off = (SHADOW_VEC[0] * body_z, SHADOW_VEC[1] * body_z)
        shadow = {"x": self.x + sh_off[0], "y": self.y + sh_off[1], "rx": 52 * s * (1 + st), "ry": 42 * s,
                  "angle": math.atan2(vdy, vdx) if st > 0.02 else ang, "alpha": 0.26}
        bub = None
        if self.bubble:
            text, t0, t1 = self.bubble
            alpha = clamp(min((t - t0) / 0.18, (t1 - t) / 0.35), 0.0, 1.0)
            below = self.y < 230 * s
            ay = self.y + 96 * s if below else self.y - 70 * s
            inner = (BUBBLE_MAX_W - 2 * BUBBLE_PAD) * s
            n_lines = sum(1 + int(len(para) * 0.58 * BUBBLE_FONT * s / inner) for para in text.split("\n"))
            est_h = n_lines * BUBBLE_FONT * 1.35 * s + 2 * BUBBLE_PAD * s + 12 * s
            bub = {"text": text, "x": self.x, "y": ay, "alpha": alpha, "below": below,
                   "max_w": BUBBLE_MAX_W * s, "font": BUBBLE_FONT * s, "pad": BUBBLE_PAD * s, "est_h": est_h}

        # ---- surface ridges (move slowly with the wobble), AO spots, strands, drops
        veins = []
        for k, vein in enumerate(VEINS):
            pts = []
            for j, (nu, nv) in enumerate(vein):
                du = 0.035 * math.sin(t * 0.7 + k * 1.3 + j * 0.9)
                dv = 0.035 * math.cos(t * 0.6 + k * 0.7 + j * 1.1)
                pts.append(loc((nu + du) * rx0, (nv + dv) * ry0))
            veins.append(pts)
        ao = []
        for l in self.legs:
            th = math.atan2(l.hip[1], l.hip[0])
            ao.append(loc(math.cos(th) * rx0 * 0.86, math.sin(th) * ry0 * 0.86))
        strands = []
        for i, l in enumerate(self.legs):
            if l.drip is None:
                continue
            tx, ty = tendrils[i]["tip"]
            dx, dy = l.drip
            k = clamp(math.hypot(math.hypot(l.fx - dx, l.fy - dy), l.z * 1.3) / (DRIP_SNAP * s), 0.0, 1.0)
            strands.append({"a": (tx, ty), "b": (dx, dy), "k": k})
        drops = [tuple(d) for d in self.drops]
        tosses = []                                   # (x, y, r, alpha, ((x, y, half-width, alpha), ...tail))
        for ts in self.tosses:
            if ts[0] is None or ts[5] <= 0.0:
                continue
            p = clamp((t - ts[4]) / ts[5], 0.0, 1.0)
            r = TOSS_R * s * (0.75 + 0.5 * math.sin(math.pi * p))          # swells in mid-air
            a = clamp(p / 0.08, 0.0, 1.0) * clamp((1.0 - p) / 0.08, 0.0, 1.0)
            trail = []
            for k, back in enumerate(TOSS_TRAIL):
                if p - back > 0.0:
                    tx, ty = self._toss_at(ts, p - back)
                    f = 1.0 - (k + 1.0) / (len(TOSS_TRAIL) + 1.0)
                    trail.append((tx, ty, r * (0.18 + 0.62 * f), a * 0.7 * f * f))
            tx, ty = self._toss_at(ts, p)
            tosses.append((tx, ty, r, a, tuple(trail)))
        highlights = []
        for (hx, hy, hw, hh, age, dur, rgb) in self.highlights:
            a = clamp(min(age, dur - age) / HIGHLIGHT_FADE, 0.0, 1.0)
            if a > 0.0:
                highlights.append((hx, hy, hw, hh, a, rgb))
        souls = []                                    # work being sucked into the core (see soul_ops)
        for (x0, y0, t0, dur, big, _n, seed) in self.souls:
            if t < t0:
                continue
            p = clamp((t - t0) / dur, 0.0, 1.0)
            d = math.hypot(cx - x0, cy - y0)
            bend = clamp(0.28 * d, 30.0 * s, 170.0 * s) * (1.0 if math.sin(seed) >= 0.0 else -1.0)
            if p < SOUL_TEAR:                         # shivers on the page, then tears off
                lift, e = p / SOUL_TEAR, 0.0
            else:
                lift, e = 1.0, ((p - SOUL_TEAR) / (1.0 - SOUL_TEAR)) ** 2.1     # faster and faster: sucked in
            hx, hy = self._soul_path(x0, y0, cx, cy, e, bend)
            hx += (1.0 - lift) * 1.8 * s * math.sin(t * 70.0 + seed)
            card = None
            if big:                                   # a ghost of the post / comment: shrinks and spins
                k = (1.0 - e) ** 0.8
                ca_ = clamp(lift * 1.5, 0.0, 1.0) * (1.0 - clamp((e - 0.8) / 0.2, 0.0, 1.0))
                card = (hx, hy, (14.0 + 74.0 * k) * s, (10.0 + 46.0 * k) * s,
                        seed * 0.15 + e * e * 5.0 * (1.0 if bend > 0 else -1.0), ca_)
            parts = []
            n_parts = SOUL_PARTS_BIG if big else SOUL_PARTS_SMALL
            for k in range(n_parts):
                ek = clamp(e - 0.035 * (k + 1), 0.0, 1.0)
                px, py = self._soul_path(x0, y0, cx, cy, ek, bend)
                rr = (1.0 - ek) * (40.0 if big else 20.0) * s * (0.6 + 0.4 * math.sin(seed * 3.0 + k))
                an = seed + k * 2.39996 + t * (3.0 + 6.0 * e) + ek * 9.0
                px, py = px + rr * math.cos(an), py + rr * math.sin(an) * 0.8
                pa = lift * max(0.0, 0.85 - 0.06 * k) * (1.0 - clamp((ek - 0.9) / 0.1, 0.0, 1.0))
                parts.append((px, py, (3.0 if big else 2.2) * s * (0.6 + 0.4 * (1.0 - ek)), pa))
            tail = [self._soul_path(x0, y0, cx, cy, e - b, bend) for b in (0.04, 0.09, 0.15, 0.22) if e - b > 0.0]
            fl = p / (SOUL_TEAR * 1.6)
            souls.append({"head": (hx, hy), "e": e, "lift": lift, "big": big, "card": card, "parts": parts,
                          "tail": tail, "flash": (x0, y0, fl) if fl < 1.0 else None,
                          "core": (cx, cy, rx0 * 0.8)})
        trophy = None
        if SHOW_TROPHY_STACK and self.trophies > 0:   # today's work stacked next to the creature (vypnuto: čísla jsou v Doupěti → Teď)
            tx, ty = cx + 46.0 * s, cy - 36.0 * s + 1.5 * s * math.sin(t * 1.3)
            if ty - 80.0 * s < 4.0:
                ty = cy + 84.0 * s
            if tx + 70.0 * s > self.w:
                tx = cx - 116.0 * s
            trophy = (tx, ty, self.trophies, clamp(1.0 - (t - self._trophy_t) / 1.4, 0.0, 1.0))

        kbd = None
        if self.kbd is not None and self.kbd_a > 0.0:
            kbd = {"a": smooth(self.kbd_a), "frame": self.kbd["frame"], "keys": [tuple(k) for k in self.kbd["keys"]]}
        silk = None
        if self.hang is not None:
            silk = (self.hang[0], self.hang[1], cx, cy)
        sel = None
        if self._sel_a > 0.0 and getattr(self, "_sel_last", None):
            x0, y0, x1, y1 = self._sel_last
            sel = (x0, y0, x1, y1, smooth(self._sel_a), (self.leg_by["L1"].fx, self.leg_by["L1"].fy),
                   (self.leg_by["R1"].fx, self.leg_by["R1"].fy))
        claws = []
        if self._sel_act is not None:
            claws += [self.leg_by["L1"], self.leg_by["R1"]]
        elif self.cursor_held:
            hl = self.holding_leg()
            if hl is not None:
                claws.append(hl)
        claws = [(l.fx, l.fy, math.atan2(l.fy - self.hip_world(l)[1], l.fx - self.hip_world(l)[0])) for l in claws]
        plan = None
        if self.plan is not None:
            pt = self.t - self.plan["t0"]
            if pt > self.plan["dur"]:
                self.plan = None
            else:
                a = min(1.0, pt / 0.25, (self.plan["dur"] - pt) / 0.3)
                W = 300 * s
                H = W * self.h / max(1.0, self.w)
                px = clamp(cx - W / 2, 10, self.w - W - 10)
                py = cy - 110 * s - H if cy - 110 * s - H > 10 else cy + 110 * s
                plan = {"a": smooth(clamp(a, 0.0, 1.0)), "frame": (px, py, W, H), "k": W / max(1.0, self.w),
                        "rects": self.plan["rects"], "old": self.plan["old"], "hide": self.plan["hide"],
                        "p": clamp((pt - 0.5) / max(0.1, self.plan["dur"] - 1.0), 0.0, 1.0), "src": (cx, cy)}
        geo = {
            "plan": plan,
            "sel": sel, "claws": claws,
            "kbd": kbd, "silk": silk,
            "web": (self.web_at[0], self.web_at[1], WEB_R * s, self.web_k) if (self.web_k > 0 and self.web_at) else None,
            "size": s, "t": t,
            "veins": veins, "ao": ao, "strands": strands, "drops": drops, "tosses": tosses,
            "souls": souls, "trophy": trophy, "gulp": self.gulp,
            "pulse": 0.75 + 0.25 * math.sin(t * 1.7),
            "body": {"x": self.x, "y": self.y, "angle": ang, "cx": cx, "cy": cy, "z": body_z},
            "core": blob,
            "core_ellipse": {"x": cx, "y": cy, "rx": rx0, "ry": ry0, "angle": ang},
            "legs": legs_out, "legs_z": legs_z, "leg_names": list(LEG_NAMES),
            "leg_reach": [l.reach * l.stretch for l in self.legs], "reach_ratio": reach_ratio,
            "tendrils": tendrils,
            "eyes": eyes, "look": (self.look_u, self.look_v),
            "shadow": shadow,
            "ripples": [tuple(r) for r in self.ripples],
            "highlights": highlights,
            "grip": tuple(self.grip) if self.grip else None,
            "bubble": bub,
            "glow": 0.5 + 0.5 * self.act,
            "squash": (vdx, vdy, st),
            "mode": self.mode, "curl": self.curl,
            "face": face, "zs": zs, "qmark": qmark,
            "dots": ((cx, cy - (CORE_RY + 26) * s, t) if (self.thinking and self.task is None) else None),
            "spin": getattr(self, "think_kind", "") == "wait",
            "asleep": self.asleep, "mood": self.current_mood,
            "calm": calm,
        }
        if calm:
            # Omezený pohyb: skiny spouštějí „bláznivou chvilku“ samy (skins._freak, po 22–38 s klidu) a čas
            # odpočítávají z geo["t"]; když hodiny couvnou, plán chvilky zahodí (běžící chvilku ukončí). Každé
            # CALM_DIP_EVERY s proto ohlásí čas o desetinu milisekundy dřív než minule – pro oko nic, ale chvilka
            # se nikdy nespustí.  (Kdyby skiny četly geo["calm"] samy, tohle odpadne.)
            if t - self._calm_dip >= CALM_DIP_EVERY or self._calm_dip > t:
                self._calm_dip = t
                base = self._geo_t if 0.0 < self._geo_t <= t else t
                geo["t"] = base - 1e-4
        self._geo_t = geo["t"]
        xs, ys = [], []
        for p in blob:
            xs.append(p[0]); ys.append(p[1])
        for td in tendrils:
            for (px, py), w in zip(td["center"], td["widths"]):
                xs += [px - w, px + w]
                ys += [py - w, py + w]
            for (px, py), w in zip(td["shadow"], td["widths"]):
                xs += [px - w, px + w]
                ys += [py - w, py + w]
            if td.get("work", 0.0) > 0.0:             # skins draw a glow / whirlpool around a working tip
                tx_, ty_ = td["tip"]
                xs += [tx_ - 22 * s, tx_ + 22 * s]
                ys += [ty_ - 22 * s, ty_ + 22 * s]
        xs += [shadow["x"] - shadow["rx"] - 4, shadow["x"] + shadow["rx"] + 4]
        ys += [shadow["y"] - shadow["rx"] - 4, shadow["y"] + shadow["rx"] + 4]
        for r in self.ripples:
            rr = 30 * s
            xs += [r[0] - rr, r[0] + rr]
            ys += [r[1] - rr, r[1] + rr]
        for (hx, hy, hw, hh, _a, _rgb) in highlights:
            rr = HIGHLIGHT_PAD * s
            xs += [hx - rr, hx + hw + rr]
            ys += [hy - rr, hy + hh + rr]
        if self.grip:
            rr = 90 * s
            xs += [self.grip[0] - rr, self.grip[0] + rr]
            ys += [self.grip[1] - rr, self.grip[1] + rr]
        # everything that is drawn must be inside the bbox: the overlay redraws only the dirty rect
        for d in drops:
            rr = d[3] * 1.5 + 2 * s
            xs += [d[0] - rr, d[0] + rr]
            ys += [d[1] - rr, d[1] + rr]
        for st in strands:
            for (px, py) in (st["a"], st["b"]):
                xs += [px - 6 * s, px + 6 * s]
                ys += [py - 6 * s, py + 6 * s]
        for so in souls:                              # souls: head, ghost card, wisps, streak, flash at the source
            hx, hy = so["head"]
            rr = 22.0 * s
            if so["card"]:
                rr = max(rr, 0.75 * math.hypot(so["card"][2], so["card"][3]) + 4.0 * s)
            xs += [hx - rr, hx + rr]
            ys += [hy - rr, hy + rr]
            for (px, py, pr, _pa) in so["parts"]:
                xs += [px - pr * 3.4 - s, px + pr * 3.4 + s]
                ys += [py - pr * 3.4 - s, py + pr * 3.4 + s]
            for (qx, qy) in so["tail"]:
                xs += [qx - 6 * s, qx + 6 * s]
                ys += [qy - 6 * s, qy + 6 * s]
            if so["flash"]:
                fx, fy, _f = so["flash"]
                xs += [fx - 46 * s, fx + 46 * s]
                ys += [fy - 46 * s, fy + 46 * s]
        if trophy:
            xs += [trophy[0] - 8 * s, trophy[0] + 140 * s]   # štos + štítek „N úlovků dnes“
            ys += [trophy[1] - (TROPHY_SHOWN * 6.0 + 20) * s, trophy[1] + 8 * s]
        for (tx, ty, tr, _a, trail) in tosses:
            rr = tr * 3.4 + 2 * s                     # the glow around the droplet
            xs += [tx - rr, tx + rr]
            ys += [ty - rr, ty + rr]
            for (qx, qy, qr, _qa) in trail:
                xs += [qx - qr - s, qx + qr + s]
                ys += [qy - qr - s, qy + qr + s]
        if bub:
            xs += [bub["x"] - bub["max_w"] / 2 - 6, bub["x"] + bub["max_w"] / 2 + 6]
            ys += [bub["y"] + (bub["est_h"] if bub["below"] else -bub["est_h"]), bub["y"]]
        for (x, y, z, _a) in zs:
            xs += [x - z - 3, x + z + 3]
            ys += [y - z - 3, y + z + 3]
        if qmark:
            x, y, z, _a = qmark
            xs += [x - z, x + z]
            ys += [y - z, y + z]
        if geo["dots"]:
            x, y, _t = geo["dots"]
            xs += [x - 24 * s, x + 24 * s]
            ys += [y - 14 * s, y + 10 * s]
        if kbd:
            fx, fy, fw, fh = kbd["frame"]
            xs += [fx - 30 * s, fx + fw + 30 * s]
            ys += [fy - 30 * s, fy + fh + 30 * s]
        if plan:
            fx, fy, fw, fh = plan["frame"]
            xs += [fx - 20, fx + fw + 20]
            ys += [fy - 30, fy + fh + 20]
        if sel:
            xs += [min(sel[0], sel[2]) - 20 * s, max(sel[0], sel[2]) + 20 * s]
            ys += [min(sel[1], sel[3]) - 20 * s, max(sel[1], sel[3]) + 20 * s]
        for (cx_, cy_, _a) in claws:
            xs += [cx_ - 16 * s, cx_ + 16 * s]
            ys += [cy_ - 16 * s, cy_ + 16 * s]
        if geo["web"]:
            wx, wy, wr, _k = geo["web"]
            xs += [wx - wr - 4, wx + wr + 4]
            ys += [wy - wr - 4, wy + wr + 4]
        if silk:
            xs += [silk[0] - 6, silk[2] + 6, silk[0] + 6, silk[2] - 6]
            ys += [silk[1] - 6, silk[3] + 6, silk[1] + 6, silk[3] - 6]
        geo["bbox"] = (min(xs), min(ys), max(xs), max(ys))
        return geo

    def _tendril(self, i, l, H, K, F, body_z, kz, loop=None):
        """Smooth tapered tendril through hip/knee/foot with a travelling undulation.
        loop = two cubic control points (an arm loop) instead of the IK knee."""
        s = self.s
        t = self.t
        hx, hy = H
        fx, fy = F
        mx, my = (hx + fx) * 0.5, (hy + fy) * 0.5
        # soften the IK knee: the curve passes through a point between the chord and the knee
        soft = 0.42
        bx, by = (K[0] - mx) * soft, (K[1] - my) * soft
        chord0 = math.hypot(fx - hx, fy - hy)
        bl = math.hypot(bx, by)
        cap = 0.32 * chord0 + 4 * s          # keep it a gentle arc, never a loop
        if bl > cap:
            bx, by = bx / bl * cap, by / bl * cap
        kx, ky = mx + bx, my + by
        cx, cy = 2 * kx - mx, 2 * ky - my            # quadratic control so B(0.5) = knee'
        chord = math.hypot(fx - hx, fy - hy) + 1e-6
        if loop is not None:
            chord = max(chord, 90 * s)
        amp = (2.8 + 6.5 * self.act + l.z * 0.22 + (3.0 if l.locked else 0.0)) * s
        amp *= clamp(chord / (90 * s), 0.35, 1.3)
        freq = 1.25
        spd = 5.5 + 3.0 * self.act
        w0 = BASE_W * s * (0.85 + 0.15 * LEN_K[l.idx]) / math.sqrt(l.stretch) * (1.0 + 0.22 * l.work)
        w1 = TIP_W * s * (1.0 + 0.9 * l.work)        # a working tendril is tauter and its tip a bigger pad
        # planted tips idle: the last part of the tendril curls slowly (the tip itself stays put)
        curl_a = 3.2 * s * (1.0 - 0.6 * self.sleep) if (not l.swing and not l.locked) else 0.0
        curl_w = math.sin(0.9 * t + l.phase * 1.7) + 0.4 * math.sin(0.37 * t + l.phase)
        pts, nrm, wid, zs = [], [], [], []
        for j in range(N_TEND):
            u = j / (N_TEND - 1)
            if loop is None:
                a, b, c = (1 - u) ** 2, 2 * u * (1 - u), u * u
                px = a * hx + b * cx + c * fx
                py = a * hy + b * cy + c * fy
                tx = 2 * (1 - u) * (cx - hx) + 2 * u * (fx - cx)
                ty = 2 * (1 - u) * (cy - hy) + 2 * u * (fy - cy)
            else:
                (p1x, p1y), (p2x, p2y) = loop
                v_ = 1 - u
                a, b, c, d = v_ ** 3, 3 * v_ * v_ * u, 3 * v_ * u * u, u ** 3
                px = a * hx + b * p1x + c * p2x + d * fx
                py = a * hy + b * p1y + c * p2y + d * fy
                tx = 3 * v_ * v_ * (p1x - hx) + 6 * v_ * u * (p2x - p1x) + 3 * u * u * (fx - p2x)
                ty = 3 * v_ * v_ * (p1y - hy) + 6 * v_ * u * (p2y - p1y) + 3 * u * u * (fy - p2y)
            tl = math.hypot(tx, ty) or 1.0
            nx, ny = -ty / tl, tx / tl
            env = math.sin(math.pi * u) * (1.0 - 0.25 * u)
            off = amp * env * math.sin(TAU * freq * u - spd * t + l.phase)
            if curl_a:
                off += curl_a * u ** 3 * math.sin(math.pi * u) ** 0.6 * curl_w
            px += nx * off
            py += ny * off
            pts.append((px, py))
            nrm.append((nx, ny))
            bulge = 1.0 + 0.16 * math.sin(TAU * 2.2 * u - spd * 0.8 * t + l.phase) * math.sin(math.pi * u) ** 0.5
            wid.append((w1 + (w0 - w1) * (1 - u) ** 1.25) * bulge)
            zs.append(body_z * (1 - u) ** 2 + kz * 2 * u * (1 - u) + l.z * u * u)
        # recompute normals from the undulated centreline for clean edges
        for j in range(N_TEND):
            p0 = pts[max(0, j - 1)]
            p1 = pts[min(N_TEND - 1, j + 1)]
            tx, ty = p1[0] - p0[0], p1[1] - p0[1]
            tl = math.hypot(tx, ty) or 1.0
            nrm[j] = (-ty / tl, tx / tl)
        shadow = [(pts[j][0] + SHADOW_VEC[0] * zs[j], pts[j][1] + SHADOW_VEC[1] * zs[j]) for j in range(N_TEND)]
        return {"center": pts, "normals": nrm, "widths": wid, "phase": l.phase,
                "shadow": shadow, "z": zs, "planted": (not l.swing and not l.locked) or (l.locked and l.z < 0.5),
                "tip": pts[-1], "over": l.over, "work": l.work, "lift": l.z}


# ===================================================================== paint ==
# Material palette (r, g, b, a).  Original "wet ink" look: black-green glossy liquid,
# cool teal rim light, white speculars.
MAT = {
    "edge":      (0.0, 0.0, 0.0, 0.92),
    "body":      (0.030, 0.042, 0.044, 1.0),
    "mid":       (0.090, 0.135, 0.125, 0.85),
    "spec":      (1.0, 1.0, 1.0, 0.36),
    "rimlight":  (0.30, 0.95, 0.75, 0.26),
    "tip":       (0.015, 0.022, 0.024, 1.0),
    "tip_glow":  (0.40, 1.0, 0.62),
    "vein_dark": (0.0, 0.0, 0.0, 0.38),
    "vein_hi":   (0.60, 1.0, 0.85, 0.16),
    "fresnel":   (0.35, 0.95, 0.78, 0.05),
    "rim_arc":   (0.35, 1.0, 0.80, 0.40),
}
CORE_STOPS = ((0.0, (0.30, 0.38, 0.36, 1.0)), (0.40, (0.12, 0.17, 0.16, 1.0)), (0.70, (0.040, 0.062, 0.058, 1.0)),
              (0.92, (0.008, 0.012, 0.013, 1.0)), (1.0, (0.0, 0.002, 0.003, 1.0)))
SHADOW_STOPS = ((0.0, (0.0, 0.0, 0.0, 0.30)), (0.5, (0.0, 0.0, 0.0, 0.15)), (1.0, (0.0, 0.0, 0.0, 0.0)))
CONTACT_STOPS = ((0.0, (0.0, 0.0, 0.0, 0.55)), (0.6, (0.0, 0.0, 0.0, 0.22)), (1.0, (0.0, 0.0, 0.0, 0.0)))
TIP_STOPS = ((0.0, (0.0, 0.0, 0.0, 0.40)), (1.0, (0.0, 0.0, 0.0, 0.0)))
AO_STOPS = ((0.0, (0.0, 0.0, 0.0, 0.60)), (1.0, (0.0, 0.0, 0.0, 0.0)))
HILITE_STOPS = ((0.0, (1.0, 1.0, 1.0, 0.42)), (0.5, (1.0, 1.0, 1.0, 0.12)), (1.0, (1.0, 1.0, 1.0, 0.0)))
SHEEN_STOPS = ((0.0, (1.0, 1.0, 1.0, 0.13)), (1.0, (1.0, 1.0, 1.0, 0.0)))
EYE_STOPS = ((0.0, (0.45, 1.0, 0.62, 0.55)), (0.4, (0.30, 0.95, 0.50, 0.18)), (1.0, (0.2, 0.9, 0.45, 0.0)))


def _glow_stops(a):
    a = round(a, 2)
    return ((0.0, (0.10, 0.75, 0.42, a)), (0.6, (0.06, 0.50, 0.30, a * 0.35)), (1.0, (0.05, 0.45, 0.28, 0.0)))


def _band(c, n, w, frac, shift=None, u0=0.0, u1=1.0, add=0.0, sharp_ends=False):
    """Tapered polygon along a centreline (c points, n normals, w widths).
    shift[j] = lateral offset (px) of the band centre."""
    last = len(c) - 1
    j0 = max(0, int(round(u0 * last)))
    j1 = min(last, int(round(u1 * last)))
    if j1 - j0 < 1:
        return None
    left, right = [], []
    for j in range(j0, j1 + 1):
        hw = w[j] * frac * 0.5 + add * 0.5
        if sharp_ends and (j == j0 or j == j1):
            hw *= 0.15
        nx, ny = n[j]
        x, y = c[j]
        if shift is not None:
            x += nx * shift[j]
            y += ny * shift[j]
        left.append((x + nx * hw, y + ny * hw))
        right.append((x - nx * hw, y - ny * hw))
    right.reverse()
    return left + right


def _add(ops, kind, pts, col):
    if pts:
        ops.append((kind, pts, col))


def _tendril_ops(ops, td, s, t, lx, ly):
    c, n, w = td["center"], td["normals"], td["widths"]
    facing = [nx * lx + ny * ly for nx, ny in n]          # -1..1, + = normal toward light
    sh_spec = [w[j] * 0.30 * facing[j] for j in range(len(c))]
    sh_mid = [w[j] * 0.14 * facing[j] for j in range(len(c))]
    sh_rim = [-w[j] * 0.34 * facing[j] for j in range(len(c))]
    _add(ops, "poly", _band(c, n, w, 1.0, add=1.3 * s), MAT["edge"])
    _add(ops, "poly", _band(c, n, w, 0.84), MAT["body"])
    _add(ops, "poly", _band(c, n, w, 0.46, sh_mid, 0.06, 0.96, sharp_ends=True), MAT["mid"])
    _add(ops, "poly", _band(c, n, w, 0.11, sh_rim, 0.12, 0.88, sharp_ends=True), MAT["rimlight"])
    _add(ops, "poly", _band(c, n, w, 0.13, sh_spec, 0.08, 0.92, sharp_ends=True), MAT["spec"])
    # the tip: a small glossy pad, so it is always clear what the tendril touches;
    # a working tendril (click / type / drag) has a bigger pad with a soft green glow
    wk = td.get("work", 0.0)
    x, y = c[-1]
    r = max(1.9 * s, w[-1] * 0.95) + 1.1 * s * wk
    if wk > 0.03:
        g = MAT["tip_glow"]
        ops.append(("radial_ellipse", x, y, r * 4.2, r * 4.2, 0.0,
                    ((0.0, g + (0.50 * wk,)), (0.45, g + (0.16 * wk,)), (1.0, g + (0.0,)))))
    ops.append(("circle", x, y, r + 0.7 * s, MAT["edge"]))
    ops.append(("circle", x, y, r, MAT["tip"]))
    ops.append(("circle", x + lx * r * 0.38, y + ly * r * 0.38, max(0.5 * s, r * 0.30), (1.0, 1.0, 1.0, 0.42)))


def _glyph(ops, pts_list, s, col, alpha):
    """Small hand-drawn glyph (list of polylines): dark halo + coloured stroke (readable anywhere)."""
    for pts in pts_list:
        if len(pts) > 1:
            ops.append(("line", pts, 3.4 * s, (0.0, 0.0, 0.0, 0.45 * alpha)))
    for pts in pts_list:
        if len(pts) > 1:
            ops.append(("line", pts, 1.7 * s, col[:3] + (col[3] * alpha,)))


def paint_ops(geo):
    """Turn geometry into a flat draw list shared by all renderers.

    ops: ("poly", pts, rgba)                        filled polygon
         ("polys", [pts, ...], rgba)                several polygons as ONE path (nonzero union)
         ("ellipse", cx, cy, rx, ry, angle, rgba)   filled ellipse
         ("circle", cx, cy, r, rgba)
         ("line", pts, width, rgba)                 open polyline, round caps/joins
         ("ring", cx, cy, r, width, rgba)
         ("radial", pts, (x0,y0,r0), (x1,y1,r1), stops)   polygon filled with a two-circle
                                                    radial gradient (extends past both ends)
         ("radial_ellipse", cx, cy, rx, ry, angle, stops) soft ellipse: radial gradient on a
                                                    unit circle mapped to the ellipse, nothing outside
         ("clip", pts) ... ("unclip",)              intersect clip with polygon / restore
         ("text", cx, cy, size, string, rgba)        centred label (holographic keyboard)
    stops = ((offset, (r,g,b,a)), ...).  The speech bubble is not included."""
    s = geo["size"]
    t = geo["t"]
    P = PALETTE
    lx, ly = LIGHT
    ll = math.hypot(lx, ly)
    lx, ly = lx / ll, ly / ll
    ops = []
    # ---- hologram s plánem úklidu: miniatura plochy, kam co půjde --------------------
    pl = geo.get("plan")
    if pl:
        a, k, pr = pl["a"], pl["k"], pl["p"]
        H = (0.35, 0.85, 1.0)
        fx, fy, fw, fh = pl["frame"]
        flick = 0.93 + 0.07 * math.sin(t * 21.0)
        fr = [(fx, fy), (fx + fw, fy), (fx + fw, fy + fh), (fx, fy + fh)]
        sx, sy = pl["src"]
        ops.append(("poly", [(sx - 6 * s, sy), (sx + 6 * s, sy), fr[3], fr[2]] if sy > fy + fh else
                    [(sx - 6 * s, sy), (sx + 6 * s, sy), fr[1], fr[0]], H + (0.06 * a,)))     # paprsek z pavouka
        ops.append(("poly", fr, (0.02, 0.06, 0.08, 0.72 * a)))
        ops.append(("line", fr + [fr[0]], 1.5 * s, H + (0.8 * a * flick,)))
        ops.append(("text", fx + 34 * s, fy - 9 * s, 10.0 * s, "PLÁN", H + (0.9 * a,)))
        if pl["hide"]:
            ops.append(("text", fx + fw - 58 * s, fy - 9 * s, 10.0 * s, "schovám %d" % pl["hide"], H + (0.8 * a,)))
        for (ox, oy, ow, oh) in pl["old"]:                    # kde okna jsou teď (slabě)
            box = [(fx + ox * k, fy + oy * k), (fx + (ox + ow) * k, fy + oy * k),
                   (fx + (ox + ow) * k, fy + (oy + oh) * k), (fx + ox * k, fy + (oy + oh) * k)]
            ops.append(("line", box + [box[0]], 0.8 * s, H + (0.30 * a * (1 - pr),)))
        for i, r in enumerate(pl["rects"]):                   # kam půjdou (postupně se „vykreslí“)
            x, y, w, h = r[:4]
            lab = str(r[4]) if len(r) > 4 else ""
            q = clamp(pr * len(pl["rects"]) - i, 0.0, 1.0)
            if i < len(pl["old"]):
                ox, oy, ow, oh = pl["old"][i]
                x, y = ox + (x - ox) * q, oy + (y - oy) * q
                w, h = ow + (w - ow) * q, oh + (h - oh) * q
            box = [(fx + x * k + 1.5, fy + y * k + 1.5), (fx + (x + w) * k - 1.5, fy + y * k + 1.5),
                   (fx + (x + w) * k - 1.5, fy + (y + h) * k - 1.5), (fx + x * k + 1.5, fy + (y + h) * k - 1.5)]
            ops.append(("poly", box, H + ((0.14 + 0.16 * q) * a,)))
            ops.append(("line", box + [box[0]], 1.2 * s, H + ((0.5 + 0.4 * q) * a,)))
            if lab:
                ops.append(("text", fx + (x + w / 2) * k, fy + (y + h / 2) * k, 9.0 * s, lab[:14],
                            (0.85, 0.97, 1.0, 0.9 * a)))
    # ---- výběr, který tvor drží a natahuje: průsvitná blána mezi chapadly ---------------
    sl = geo.get("sel")
    if sl:
        x0, y0, x1, y1, a, ta, tb = sl
        G = (0.36, 1.0, 0.62)
        lx0, lx1, ly0, ly1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        box = [(lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1)]
        ops.append(("poly", box, G + (0.10 * a,)))
        wob = 1.5 * s * math.sin(t * 9.0)
        ops.append(("line", box + [box[0]], (1.6 * s + wob * 0.2), G + (0.75 * a,)))
        for (px, py) in box:                                  # rohové úchyty
            ops.append(("circle", px, py, 3.2 * s, G + (0.9 * a,)))
        for (tx, ty) in (ta, tb):                             # vlákna od chapadel ke všem rohům = „tvaruje“ to
            for (px, py) in box:
                ops.append(("line", [(tx, ty), ((tx + px) / 2 + wob, (ty + py) / 2 - wob), (px, py)], 0.7 * s,
                            G + (0.22 * a,)))
    # ---- holografická klávesnice (pod tvorem, průsvitná, azurová) -------------------
    kb = geo.get("kbd")
    if kb:
        a = kb["a"]
        H = (0.35, 0.85, 1.0)
        fx, fy, fw, fh = kb["frame"]
        flick = 0.92 + 0.08 * math.sin(t * 23.0)
        pad = 8 * s
        frame = [(fx - pad, fy - pad), (fx + fw + pad, fy - pad), (fx + fw + pad, fy + fh + pad), (fx - pad, fy + fh + pad)]
        ops.append(("poly", frame, H + (0.10 * a * flick,)))
        ops.append(("line", frame + [frame[0]], 1.4 * s, H + (0.55 * a * flick,)))
        for (kx, ky, kw, kh, lab, lit) in kb["keys"]:
            box = [(kx, ky), (kx + kw, ky), (kx + kw, ky + kh), (kx, ky + kh)]
            ops.append(("poly", box, H + ((0.10 + 0.55 * lit) * a,)))
            ops.append(("line", box + [box[0]], 0.9 * s, H + ((0.45 + 0.5 * lit) * a,)))
            if lab:
                ops.append(("text", kx + kw / 2, ky + kh / 2, max(7.0, kh * 0.55), lab,
                            (0.85, 0.97, 1.0, (0.75 + 0.25 * lit) * a)))
        # paprsky z projektoru (tvor) – jemné čáry k rohům
        b = geo["body"]
        for (px, py) in (frame[0], frame[1]) if b["cy"] > fy else (frame[2], frame[3]):
            ops.append(("line", [(b["cx"], b["cy"]), (px, py)], 0.8 * s, H + (0.18 * a,)))
    sk = geo.get("silk")
    if sk:
        x0, y0, x1, y1 = sk
        mx, my = (x0 + x1) / 2 + 4 * s * math.sin(t * 2.0), (y0 + y1) / 2
        ops.append(("line", [(x0, y0), (mx, my), (x1, y1)], 1.2 * s, (0.92, 0.95, 1.0, 0.75)))
    # ---- malá pavučina, kterou si plete, když dlouho nic nedělá -----------------------
    wb = geo.get("web")
    if wb:
        wx, wy, wr, k = wb
        N = 9
        spokes = min(N, int(k * N * 2.2) + 1)          # nejdřív paprsky, pak spirála
        for i in range(spokes):
            a = TAU * i / N + 0.3
            r = wr * (0.82 + 0.18 * math.sin(i * 2.1))
            ops.append(("line", [(wx, wy), (wx + r * math.cos(a), wy + r * math.sin(a))], 0.9 * s,
                        (0.9, 0.95, 1.0, 0.42)))
        turns = clamp((k - 0.4) / 0.6, 0.0, 1.0)
        if turns > 0:
            pts = []
            steps = int(N * 5 * turns)
            for j in range(steps + 1):
                a = TAU * j / N + 0.3
                r = wr * (0.16 + 0.8 * j / (N * 5.0))
                pts.append((wx + r * math.cos(a), wy + r * math.sin(a)))
            if len(pts) > 1:
                ops.append(("line", pts, 0.8 * s, (0.9, 0.95, 1.0, 0.36)))
    # ---- ground: highlighted areas, ripples, droplets, soft shadows -----------------
    ops.extend(highlight_ops(geo, P["ripple"]))
    for rp in geo["ripples"]:
        x, y, age = rp[0], rp[1], rp[2]
        sc = rp[3] if len(rp) > 3 else 1.0          # key taps / pokes make smaller ripples
        p = age / RIPPLE_LIFE
        for k, d in ((0, 0.0), (1, 0.18)):
            q = p - d
            if 0 <= q <= 1:
                r = (6 + 30 * (1 - (1 - q) ** 2)) * s * sc
                a = (1 - q) ** 1.5 * (0.85 if k == 0 else 0.5) * (0.6 + 0.4 * sc)
                ops.append(("ring", x, y, r, (2.6 - 1.4 * q) * s * (0.5 + 0.5 * sc), P["ripple"] + (a,)))
        if p < 0.25:
            ops.append(("circle", x, y, 3.2 * s * (1 - p * 3) * (0.5 + 0.5 * sc), P["ripple"] + (0.9 * (1 - p * 4),)))
    gr = geo.get("grip")
    if gr:
        x, y, a, hold, vy = gr
        a = clamp(a, 0.0, 1.0)
        rc = P["ripple"]
        ops.append(("radial_ellipse", x, y, 30 * s, 30 * s, 0.0,
                    ((0.0, rc + (0.34 * a,)), (0.5, rc + (0.12 * a,)), (1.0, rc + (0.0,)))))
        ops.append(("ring", x, y, 12.5 * s, 2.6 * s, rc + (0.95 * a,)))
        ops.append(("ring", x, y, 19 * s, 1.2 * s, rc + (0.45 * a,)))
        sp = clamp(abs(vy) / (900.0 * s), 0.0, 1.0)          # streaks behind the moving grip
        if sp > 0.05:
            sg = 1.0 if vy < 0 else -1.0
            for k in (-1.0, 0.0, 1.0):
                x0 = x + k * 11 * s
                L = (26 + 34 * sp) * s * (1.0 if k == 0 else 0.7)
                ops.append(("line", [(x0, y + sg * 22 * s), (x0, y + sg * (22 * s + L))], 2.0 * s, rc + (0.55 * a * sp,)))
    sh = geo["shadow"]
    ops.append(("radial_ellipse", sh["x"], sh["y"], sh["rx"] * 1.45, sh["ry"] * 1.45, sh["angle"], SHADOW_STOPS))
    tds = geo["tendrils"]
    # tendril ground shadows: 2 blur passes, each batched into one multi-polygon fill
    outer, inner = [], []
    for td in tds:
        sp, n, w = td["shadow"], td["normals"], td["widths"]
        outer.append(_band(sp, n, w, 1.9, add=2 * s))
        inner.append(_band(sp, n, w, 0.95))
    ops.append(("polys", [p for p in outer if p], (0.0, 0.0, 0.0, 0.07)))
    ops.append(("polys", [p for p in inner if p], (0.0, 0.0, 0.0, 0.12)))
    b = geo["body"]
    ce = geo["core_ellipse"]
    ops.append(("radial_ellipse", b["x"] + 2 * s, b["y"] + 4 * s, ce["rx"] * 1.25, ce["ry"] * 1.25, ce["angle"],
                CONTACT_STOPS))
    for td in tds:
        if td["planted"]:
            x, y = td["tip"]
            ops.append(("radial_ellipse", x + 0.8 * s, y + 1.2 * s, 6 * s, 4.5 * s, 0.0, TIP_STOPS))
    for (x, y, age, r) in geo.get("drops", ()):
        q = age / DROP_LIFE
        rr = r * (1.0 - 0.5 * q)
        a = 1.0 - q ** 2
        ops.append(("ellipse", x, y, rr * 1.25, rr, 0.0, MAT["body"][:3] + (a,)))
        ops.append(("circle", x - rr * 0.35, y - rr * 0.4, rr * 0.35, (1.0, 1.0, 1.0, 0.7 * a)))
    # ---- liquid strands still clinging to the ground ---------------------------------
    for st in geo.get("strands", ()):
        (ax, ay), (bx, by), k = st["a"], st["b"], st["k"]
        dx, dy = bx - ax, by - ay
        dl = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dl, dx / dl
        cpts, nrm, wid = [], [], []
        for j in range(7):
            u = j / 6.0
            sag = math.sin(math.pi * u) * 2.0 * s * (1 - k)
            cpts.append((ax + dx * u + nx * sag, ay + dy * u + ny * sag))
            nrm.append((nx, ny))
            pinch = abs(u - 0.5) * 2               # thin in the middle
            wid.append(max(0.25 * s, (0.5 + 2.6 * pinch ** 1.5) * s * (1 - 0.75 * k)))
        _add(ops, "poly", _band(cpts, nrm, wid, 1.0), MAT["body"][:3] + (1.0 - 0.55 * k,))
        ops.append(("line", cpts[1:6], 0.6 * s, (1.0, 1.0, 1.0, 0.35 * (1 - k))))
    # ---- tendrils: cylindrical multi-pass shading ----------------------------------
    for td in tds:
        if not td.get("over"):
            _tendril_ops(ops, td, s, t, lx, ly)
    # ---- core blob --------------------------------------------------------------
    core = geo["core"]
    cx, cy = ce["x"], ce["y"]
    ang = ce["angle"]
    R = (ce["rx"] + ce["ry"]) * 0.5
    ops.append(("poly", [(cx + (x - cx) * 1.05, cy + (y - cy) * 1.05) for x, y in core], (0.0, 0.0, 0.0, 0.55)))
    ops.append(("radial", core, (cx + lx * R * 0.30, cy + ly * R * 0.30, 0.0), (cx + lx * R * 0.05, cy + ly * R * 0.05,
                                                                              R * 1.15), CORE_STOPS))
    ops.append(("clip", core))
    # faint green subsurface glow, pulsing, sitting low (away from the light)
    g = geo.get("glow", 0.6) * geo.get("pulse", 1.0)
    ops.append(("radial_ellipse", cx - lx * R * 0.18, cy - ly * R * 0.18, ce["rx"] * 0.78, ce["ry"] * 0.78, ang,
                _glow_stops(0.30 * g)))
    # ridges / veins: dark crevice + light lip toward the light
    vo = 0.9 * s
    for v in geo.get("veins", ()):
        ops.append(("line", v, 2.6 * s, MAT["vein_dark"]))
        ops.append(("line", [(x + lx * vo, y + ly * vo) for x, y in v], 0.9 * s, MAT["vein_hi"]))
    # ambient occlusion where tendrils join the body
    for (x, y) in geo.get("ao", ()):
        ops.append(("radial_ellipse", x, y, 12 * s, 12 * s, 0.0, AO_STOPS))
    # wet sheen band sweeping across the body
    q = (t / 3.6) % 1.0
    bdx, bdy = -ly, lx                                      # band runs perpendicular to the light
    off = (q * 2.8 - 1.4) * R
    ops.append(("radial_ellipse", cx + lx * off, cy + ly * off, R * 1.5, R * 0.16, math.atan2(bdy, bdx),
                SHEEN_STOPS))
    # fresnel rim + cool secondary rim light on the shadow side
    ring = list(core) + [core[0]]
    ops.append(("line", ring, 3.2 * s, MAT["fresnel"]))
    arc, best = [], []
    for (x, y) in ring:
        if ((x - cx) * -lx + (y - cy) * -ly) > 0.35 * R:
            arc.append((x, y))
        elif arc:
            best = arc if len(arc) > len(best) else best
            arc = []
    best = arc if len(arc) > len(best) else best
    if len(best) > 2:
        ops.append(("line", best, 2.2 * s, MAT["rim_arc"]))
    ops.append(("unclip",))
    # speculars: big soft highlight, sharp glint, small secondary glint
    hx, hy = cx + lx * R * 0.45, cy + ly * R * 0.45
    ops.append(("radial_ellipse", hx, hy, ce["rx"] * 0.62, ce["ry"] * 0.46, ang, HILITE_STOPS))
    ops.append(("ellipse", hx - lx * 2 * s, hy - ly * 2 * s, 5.0 * s, 2.6 * s, math.atan2(-lx, ly),
                (1.0, 1.0, 1.0, 0.85)))
    ops.append(("circle", hx + lx * R * 0.05 - ly * 7 * s, hy + ly * R * 0.05 + lx * 7 * s, 1.3 * s,
                (1.0, 1.0, 1.0, 0.6)))
    # tendrils that are busy on top of the core (scratching itself)
    for td in tds:
        if td.get("over"):
            _tendril_ops(ops, td, s, t, lx, ly)
    # eyes: two small soft glowing dots (no pupils, no patches).  Lids close across the heading;
    # happy = glowing upward arcs, asleep = thin closed slits.
    face = geo.get("face") or {}
    hap = face.get("happy", 0.0)
    ea = face.get("angle", ang)
    fu, fv = 0.0, -1.0                                     # happy arcs bulge screen-up (^ ^) in any heading
    eye = P["eye"]
    for (ex, ey, r, k) in geo["eyes"]:
        dot = 1.0 - hap
        if dot > 0.02:
            ops.append(("radial_ellipse", ex, ey, r * 3.2 * max(0.35, k), r * 3.2, ea, EYE_STOPS))
            ops.append(("ellipse", ex, ey, r * k, r, ea, eye[:3] + (eye[3] * dot,)))
            if k > 0.5:
                ops.append(("circle", ex - r * 0.3, ey - r * 0.35, r * 0.3, (1.0, 1.0, 1.0, 0.8 * dot)))
        if hap > 0.02:
            rr = r * 1.7
            arc = []
            for q in range(9):
                th = -1.25 + 2.5 * q / 8
                u, v = math.cos(th) * rr - rr * 0.55, math.sin(th) * rr
                arc.append((ex + u * fu - v * fv, ey + u * fv + v * fu))
            ops.append(("radial_ellipse", ex, ey, r * 2.6, r * 3.2, ea, EYE_STOPS))
            ops.append(("line", arc, 1.5 * s, eye[:3] + (eye[3] * hap,)))
    # floating "z" of a sleeping creature and the confused "?"
    for (x, y, z, a) in geo.get("zs", ()):
        w2, h2 = z * 0.5, z * 0.55
        _glyph(ops, [[(x - w2, y - h2), (x + w2, y - h2), (x - w2, y + h2), (x + w2, y + h2)]], s, eye, a * 0.85)
    dots = geo.get("dots")
    if dots and geo.get("spin"):              # čeká na stránku: točící se kroužek z teček (načítání)
        x, y, tt = dots
        for k in range(8):
            th = tt * 5.0 + k * TAU / 8
            a = 0.18 + 0.82 * (k / 7.0)
            px, py = x + 12 * s * math.cos(th), y - 4 * s + 12 * s * math.sin(th)
            ops.append(("circle", px, py, 2.4 * s, (0.0, 0.0, 0.0, 0.4 * a)))
            ops.append(("circle", px, py, 1.8 * s, eye[:3] + (a,)))
        dots = None
    if dots:                                  # "thinking": three dots pulsing one after another
        x, y, tt = dots
        for k in (-1, 0, 1):
            ph = (tt * 2.6 - (k + 1) * 0.55) % 3.0
            up = max(0.0, 1.0 - abs(ph - 0.5) * 2.0) if ph < 1.0 else 0.0
            r = (2.6 + 1.5 * up) * s
            px, py = x + k * 11 * s, y - 5 * s * up
            ops.append(("circle", px, py, r + 1.3 * s, (0.0, 0.0, 0.0, 0.5)))
            ops.append(("circle", px, py, r, eye[:3] + (0.55 + 0.45 * up,)))
    qm = geo.get("qmark")
    if qm:
        x, y, z, a = qm
        r = z * 0.28
        hook = []
        for q in range(11):
            th = math.pi + 0.35 + (math.pi + 0.55) * q / 10
            hook.append((x + r * math.cos(th), y - z * 0.22 + r * math.sin(th)))
        hook.append((x, y + z * 0.16))
        _glyph(ops, [hook], s, eye, a)
        ops.append(("circle", x, y + z * 0.40, 1.9 * s, (0.0, 0.0, 0.0, 0.45 * a)))
        ops.append(("circle", x, y + z * 0.40, 1.2 * s, eye[:3] + (eye[3] * a,)))
    # chapadla, která něco drží, se vytvarují do ruky: tři zahnuté prsty kolem špičky
    for (x, y, ang) in geo.get("claws", ()):
        for k in (-1, 0, 1):
            a0 = ang + k * 0.65
            pts = []
            for q in range(5):
                u = q / 4.0
                aa = a0 + k * 0.5 * u - 0.25 * u * (1 if k >= 0 else -1)
                r = (4.0 + 12.0 * u) * s
                pts.append((x + math.cos(aa) * r, y + math.sin(aa) * r))
            ops.append(("line", pts, 3.4 * s, (0.02, 0.03, 0.035, 0.95)))
            ops.append(("line", pts, 1.0 * s, eye[:3] + (0.35,)))
    # findings flying home: glowing droplets with a short fading trail, above everything else
    rc = P["ripple"]
    for (x, y, r, a, trail) in geo.get("tosses", ()):
        if a <= 0.01:
            continue
        px, py = x, y                                       # comet tail: tapering, fading segments
        for (qx, qy, qr, qa) in trail:
            ops.append(("line", [(px, py), (qx, qy)], 2.0 * qr, rc + (round(qa, 2),)))
            px, py = qx, qy
        ga = round(0.5 * a, 2)                              # (quantised: gradients are cached by their stops)
        ops.append(("radial_ellipse", x, y, r * 3.4, r * 3.4, 0.0,
                    ((0.0, rc + (ga,)), (0.45, rc + (round(ga * 0.36, 2),)), (1.0, rc + (0.0,)))))
        ops.append(("circle", x, y, r, eye[:3] + (round(a, 2),)))
        ops.append(("circle", x - r * 0.3, y - r * 0.35, r * 0.32, (1.0, 1.0, 1.0, round(0.85 * a, 2))))
    ops.extend(soul_ops(geo))
    return ops


_SEG = {"a": ((0, 0), (1, 0)), "b": ((1, 0), (1, 0.5)), "c": ((1, 0.5), (1, 1)), "d": ((0, 1), (1, 1)),
        "e": ((0, 0.5), (0, 1)), "f": ((0, 0), (0, 0.5)), "g": ((0, 0.5), (1, 0.5))}
_DIGITS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
           "7": "abc", "8": "abcdefg", "9": "abcdfg", "+": ""}


def _seg_text(ops, text, x, y, h, col, lw):
    """Digits as thin 7-segment strokes (no fonts needed, the same in every renderer); x, y = top left."""
    w = h * 0.52
    for ch in str(text):
        segs = _DIGITS.get(ch)
        if segs is None:
            continue
        if ch == "+":
            ops.append(("line", [(x, y + h * 0.5), (x + w, y + h * 0.5)], lw, col))
            ops.append(("line", [(x + w * 0.5, y + h * 0.25), (x + w * 0.5, y + h * 0.75)], lw, col))
        for sg in segs:
            (u0, v0), (u1, v1) = _SEG[sg]
            ops.append(("line", [(x + u0 * w, y + v0 * h), (x + u1 * w, y + v1 * h)], lw, col))
        x += w + h * 0.34


def soul_ops(geo):
    """Souls being sucked into the creature and the stack of its work - drawn on top of any skin, black & white.
    Every white stroke has a dark halo under it, so it reads on a white web page as well as on a dark desktop."""
    s = geo["size"]
    W, K = SOUL_RGB, (0.0, 0.0, 0.0)
    ops = []
    for so in geo.get("souls", ()):
        lift = so["lift"]
        hx, hy = so["head"]
        big = 1.4 if so["big"] else 1.0
        if so["flash"]:                                     # the spot on the page it was torn off
            fx, fy, f = so["flash"]
            f = clamp(f, 0.0, 1.0)
            r = (10.0 + 46.0 * f) * s * big
            ops.append(("ring", fx, fy, r, max(0.6, 3.4 - 2.6 * f) * s, K + (round(0.35 * (1.0 - f), 2),)))
            ops.append(("ring", fx, fy, r, max(0.4, 2.2 - 1.6 * f) * s, W + (round(0.9 * (1.0 - f), 2),)))
        cx, cy, cr = so["core"]
        d = math.hypot(hx - cx, hy - cy)
        if lift > 0.3 and d > cr:                           # the suction: a faint cone from the core to the soul
            ux, uy = (hx - cx) / d, (hy - cy) / d
            hw = (so["card"][3] * 0.5 if so["card"] else 6.0 * s) + 4.0 * s
            a = round(0.12 * lift * clamp((d - cr) / (60.0 * s), 0.0, 1.0), 2)
            cone = [(cx - uy * cr, cy + ux * cr), (hx - uy * hw, hy + ux * hw),
                    (hx + uy * hw, hy - ux * hw), (cx + uy * cr, cy - ux * cr)]
            ops.append(("poly", cone, K + (a,)))
            for sg in (1.0, -1.0):
                ops.append(("line", [(cx - sg * uy * cr, cy + sg * ux * cr), (hx - sg * uy * hw, hy + sg * ux * hw)],
                            0.9 * s, W + (round(a * 2.2, 2),)))
        px, py = hx, hy
        for i, (qx, qy) in enumerate(so["tail"]):          # streak behind it
            w = (3.4 - 0.6 * i) * s * big
            ops.append(("line", [(px, py), (qx, qy)], w + 2.0 * s, K + (round(0.18 * lift * (1.0 - i / 4.0), 2),)))
            ops.append(("line", [(px, py), (qx, qy)], w, W + (round(0.5 * lift * (1.0 - i / 4.0), 2),)))
            px, py = qx, qy
        for (x, y, r, a) in so["parts"]:                    # wisps swirling around it
            if a <= 0.02:
                continue
            ops.append(("radial_ellipse", x, y, r * 3.6, r * 3.6, 0.0,
                        ((0.0, K + (round(0.3 * a, 2),)), (0.45, W + (round(0.3 * a, 2),)), (1.0, W + (0.0,)))))
            ops.append(("circle", x, y, r + 0.8 * s, K + (round(0.45 * a, 2),)))
            ops.append(("circle", x, y, r, W + (round(a, 2),)))
        c = so["card"]
        if c and c[5] > 0.02:                               # ghost of the post: dark card, white outline and lines
            x, y, w, h, rot, a = c
            cr_, sr = math.cos(rot), math.sin(rot)

            def P(u, v):
                return (x + u * cr_ - v * sr, y + u * sr + v * cr_)
            box = [P(-w / 2, -h / 2), P(w / 2, -h / 2), P(w / 2, h / 2), P(-w / 2, h / 2)]
            ops.append(("radial_ellipse", x, y, w * 0.95, h * 0.95, rot,
                        ((0.0, W + (round(0.28 * a, 2),)), (1.0, W + (0.0,)))))
            ops.append(("poly", box, (0.03, 0.03, 0.035, round(0.82 * a, 2))))
            ops.append(("line", box + [box[0]], 1.6 * s, W + (round(0.95 * a, 2),)))
            ax, ay = P(-w / 2 + h * 0.24, -h / 2 + h * 0.24)
            ops.append(("circle", ax, ay, h * 0.11, W + (round(0.85 * a, 2),)))
            lw = max(0.6, 1.4 * s * (h / (56.0 * s)))
            for v, k in ((-0.24, 0.42), (0.06, 0.8), (0.3, 0.62)):
                u0 = -w / 2 + w * 0.1 + (h * 0.42 if v < 0 else 0.0)
                ops.append(("line", [P(u0, v * h), P(u0 + (w * 0.8 - (h * 0.42 if v < 0 else 0.0)) * k, v * h)],
                            lw, W + (round(0.7 * a, 2),)))
        r = (6.0 if so["big"] else 4.2) * s                 # the glowing head
        ops.append(("radial_ellipse", hx, hy, r * 3.6, r * 3.6, 0.0,
                    ((0.0, W + (round(0.6 * lift, 2),)), (0.5, W + (round(0.2 * lift, 2),)), (1.0, W + (0.0,)))))
        ops.append(("circle", hx, hy, r * 0.85 + s, K + (round(0.4 * lift, 2),)))
        ops.append(("circle", hx, hy, r * 0.85, W + (round(0.97 * lift, 2),)))
    tr = geo.get("trophy")
    if tr:                                                  # stack of today's work + its number
        x, y, n, fl = tr
        shown = min(int(n), TROPHY_SHOWN)
        for i in range(shown):
            yy = y - i * 6.0 * s
            xx = x + (1.2 * s if i % 2 else -0.8 * s)
            top = i == shown - 1
            a = 0.97 if top else 0.45 + 0.4 * (i + 1.0) / shown
            if top and fl > 0.0:
                ops.append(("radial_ellipse", xx + 11.0 * s, yy, 26 * s, 12 * s, 0.0,
                            ((0.0, W + (round(0.6 * fl, 2),)), (1.0, W + (0.0,)))))
            ops.append(("line", [(xx, yy), (xx + 22.0 * s, yy)], 5.2 * s, K + (0.55,)))
            ops.append(("line", [(xx, yy), (xx + 22.0 * s, yy)], 3.4 * s, W + (round(a, 2),)))
        # číslo samo nic neřeklo („≡ 4“): štítek říká, co to je – kolik věcí Tvor dnes udělal na sítích
        label = trophy_label(n)
        lw, lh = (len(label) * 5.9 + 12.0) * s, 15.0 * s
        lx, ly = x + 28.0 * s, y - 6.0 * s - lh
        box = [(lx, ly), (lx + lw, ly), (lx + lw, ly + lh), (lx, ly + lh)]
        ops.append(("poly", box, K + (0.82,)))
        ops.append(("line", box + [box[0]], 1.0 * s, W + (0.55,)))
        ops.append(("text", lx + lw / 2.0, ly + lh / 2.0, 9.5 * s, label, W + (0.97,)))
    return ops


def trophy_label(n):
    """Štítek u štosu dnešní práce: „1 úlovek dnes“, „3 úlovky dnes“, „7 úlovků dnes“."""
    n = int(n)
    return "%d %s dnes" % (n, "úlovek" if n == 1 else ("úlovky" if 2 <= n <= 4 else "úlovků"))


def highlight_ops(geo, rgb):
    """Frames around highlighted screen areas (geometry "highlights"), shared by every skin.  rgb = the
    skin's own glow colour, used unless the command brought its own.  Everything stays within
    HIGHLIGHT_PAD * size of the frame (the bbox in geometry() counts on it)."""
    s = geo["size"]
    t = geo["t"]
    ops = []
    for (x, y, w, h, a, own) in geo.get("highlights", ()):
        c = tuple(own) if own else tuple(rgb[:3])
        pulse = 0.85 + 0.15 * math.sin(t * 4.2)
        rect = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        ops.append(("line", rect, 2.0 * (HIGHLIGHT_PAD - 1.0) * s, c + (round(0.14 * a, 2),)))   # soft glow
        ops.append(("line", rect, 1.6 * s, c + (round(0.85 * a * pulse, 2),)))
        L = min(18.0 * s, w / 3.0, h / 3.0)                  # brighter corner brackets
        for (cx, cy, dx, dy) in ((x, y, 1, 1), (x + w, y, -1, 1), (x + w, y + h, -1, -1), (x, y + h, 1, -1)):
            ops.append(("line", [(cx + dx * L, cy), (cx, cy), (cx, cy + dy * L)], 3.2 * s, c + (round(a, 2),)))
    return ops


def bubble_box(bub, text_w, text_h, bounds=None):
    """Layout for the speech bubble given measured text size.
    Returns (x, y, w, h) of the box in screen coords (top-left origin) and tail point."""
    pad = bub["pad"]
    w = text_w + 2 * pad
    h = text_h + 2 * pad * 0.8
    x = bub["x"] - w / 2
    if bub["below"]:
        y = bub["y"] + 8 * bub["font"] / BUBBLE_FONT
    else:
        y = bub["y"] - h - 8 * bub["font"] / BUBBLE_FONT
    if bounds:
        bx0, by0, bx1, by1 = bounds
        x = clamp(x, bx0 + 4, max(bx0 + 4, bx1 - w - 4))
        y = clamp(y, by0 + 4, max(by0 + 4, by1 - h - 4))
    return x, y, w, h


# ============================================================ demo script ====
class ScriptRunner:
    """Feeds a list of commands to a SpiderSim, waiting for each action's 'done'."""

    def __init__(self, steps, timeout=8.0, loop=False):
        self.steps = list(steps)
        self.i = 0
        self.wait = 0.0
        self.pending = None
        self.pending_t = 0.0
        self.timeout = timeout
        self.loop = loop
        self.n = 0

    @property
    def finished(self):
        return self.i >= len(self.steps) and self.pending is None and self.wait <= 0

    def feed(self, acks):
        for a in acks:
            if self.pending is not None and a.get("ack") == self.pending and \
                    a.get("event") in ("done", "error", "dropped", "cancelled"):
                self.pending = None

    def poll(self, dt):
        out = []
        if self.pending is not None:
            self.pending_t += dt
            if self.pending_t < self.timeout:
                return out
            self.pending = None
        if self.wait > 0:
            self.wait -= dt
            return out
        while True:
            if self.i >= len(self.steps):
                if not self.loop:
                    return out
                self.i = 0
            st = dict(self.steps[self.i])
            self.i += 1
            if st.get("cmd") == "wait":
                self.wait = float(st.get("s", 1.0))
                return out
            if st.get("cmd") in ACTIONS:
                self.n += 1
                st.setdefault("id", "demo%d" % self.n)
                self.pending = st["id"]
                self.pending_t = 0.0
                out.append(st)
                return out
            out.append(st)


def demo_script(w, h, s=1.0):
    cx, cy = w * 0.5, h * 0.5
    return [
        {"cmd": "mode", "mode": "wander"},
        {"cmd": "say", "text": "Ahoj! Jsem inkoustový pavouk. Chvíli se tu projdu…", "for": 5},
        {"cmd": "wait", "s": 6},
        {"cmd": "say", "text": "Teď mám úkol!", "for": 2.5},
        {"cmd": "walk", "x": cx - 260 * s, "y": cy},
        {"cmd": "walk", "x": cx + 200 * s, "y": cy - 80 * s},
        {"cmd": "click", "x": cx + 360 * s, "y": cy + 40 * s},
        {"cmd": "wait", "s": 0.4},
        {"cmd": "tap", "x": cx + 120 * s, "y": cy + 180 * s},
        {"cmd": "type", "x": cx - 160 * s, "y": cy - 150 * s, "w": 300 * s, "text": "pavouk umí psát"},
        {"cmd": "mood", "mood": "confused"},
        {"cmd": "wait", "s": 2.2},
        {"cmd": "scroll", "dy": 240, "ms": 650, "leg": "L"},
        {"cmd": "scroll", "dy": 240, "ms": 650, "leg": "R"},
        {"cmd": "scroll", "dy": -180, "ms": 500},
        {"cmd": "say", "text": "Hotovo! Našel jsem 3 výsledky.", "for": 4},
        {"cmd": "mood", "mood": "happy"},
        {"cmd": "wait", "s": 2.4},
        {"cmd": "mode", "mode": "rest"},
        {"cmd": "wait", "s": 6},
    ]
