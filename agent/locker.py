"""
locker.py - the skin locker ("Šatna"): pick and equip a look for the creature.

Pure Python (no AppKit), so it can be tested anywhere:
  SKIN_INFO        name, tagline and accent colour of every skin in skins.SKINS
  load_skin()      the equipped skin: vzhled.json next to this file, else SPIDER_SKIN, else "pavouk"
  save_skin(name)  remember the choice (atomic write)
  Stage            a private SpiderSim + painter that plays a short show for the preview stage;
                   frame(dt) -> compact draw ops for the page's canvas renderer
  thumb_ops(name)  one still frame of a skin for its card
  LOCKER_HTML      the page (canvas renderer + UI), loaded into a WKWebView by overlay.LockerPanel

host -> page   window.locker.handle(msg)
    {cmd:"init", skins:[{id,name,tag,accent}], equipped, thumbs:{id:ops}}
    {cmd:"frame", id, ops, cam:[x,y]}      one stage frame for skin `id`
    {cmd:"equipped", id}                   the creature now wears `id`
page -> host   window.webkit.messageHandlers.locker.postMessage(obj)   (no host: window.__lockerOut)
    {ready:true}  {preview:id}  {equip:id}  {mouse:[x,y]|null}  {close:true}
"""
import functools
import json
import math
import os
import random
import tempfile

import skins
import spider_core as sc

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN_PATH = os.path.join(HERE, "vzhled.json")

STAGE_W, STAGE_H = 520.0, 340.0        # what the stage shows (virtual px); the page scales it to fit
WORLD_W, WORLD_H = 1200.0, 900.0       # where the preview creature lives; the camera follows it
STAGE_SIZE = 1.25                      # creature size on the stage

SKIN_INFO = {
    "pavouk":          {"name": "Pavouk",   "tag": "Inkoustový originál",          "accent": "#5dff9e", "zoom": 0.78},
    "trigon":          {"name": "Trigon",   "tag": "Skleněný čtyřstěn s okem",     "accent": "#7df7ff", "zoom": 1.55},
    "trigon-zlato":    {"name": "Zlato",    "tag": "Trigon v teplém zlatě",        "accent": "#ffd98a", "zoom": 1.55},
    "trigon-obsidian": {"name": "Obsidián", "tag": "Trigon v černém skle",         "accent": "#d9dbe6", "zoom": 1.55},
    "trigon-plazma":   {"name": "Plazma",   "tag": "Trigon v magentové plazmě",    "accent": "#ff88de", "zoom": 1.55},
    "widow":            {"name": "Widow",            "tag": "Černá vdova s rudými přesýpacími hodinami", "accent": "#ff4d57", "zoom": 0.8},
    "widow-bone":       {"name": "Widow Bone",       "tag": "Vdova v barvě kosti",                 "accent": "#e9e2d2", "zoom": 0.8},
    "widow-gold":       {"name": "Widow Gold",       "tag": "Vdova ve zlatě",                      "accent": "#ffc861", "zoom": 0.8},
    "jumper":           {"name": "Jumper",           "tag": "Skákavka s velkýma očima",            "accent": "#cfe0ff", "zoom": 0.8},
    "jumper-jewel":     {"name": "Jumper Jewel",     "tag": "Skákavka s tyrkysovými pruhy",        "accent": "#5ef2d6", "zoom": 0.8},
    "jumper-gold":      {"name": "Jumper Gold",      "tag": "Skákavka se zlatými pruhy",           "accent": "#ffc657", "zoom": 0.8},
    "tarantula":        {"name": "Tarantula",        "tag": "Chlupatá, s oranžovými koleny",       "accent": "#ff7a1a", "zoom": 0.8},
    "tarantula-cobalt": {"name": "Tarantula Cobalt", "tag": "Kobaltově modrá tarantule",           "accent": "#5290ff", "zoom": 0.8},
    "tarantula-pink":   {"name": "Tarantula Pink",   "tag": "Tarantule s růžovými koleny",         "accent": "#ff73b3", "zoom": 0.8},
    "crystal":          {"name": "Crystal",          "tag": "Pavouk z křemene, svítí v kloubech",  "accent": "#5ef2d6", "zoom": 0.8},
    "crystal-amethyst": {"name": "Crystal Amethyst", "tag": "Ametystový krystal",                  "accent": "#b36bff", "zoom": 0.8},
    "crystal-ruby":     {"name": "Crystal Ruby",     "tag": "Rubínový krystal",                    "accent": "#ff4050", "zoom": 0.8},
    "mask":             {"name": "Mask",             "tag": "Porcelánová maska, pod ní rudé oko",  "accent": "#ff4d3d", "zoom": 0.8},
    "mask-kintsugi":    {"name": "Mask Kintsugi",    "tag": "Maska slepená zlatem",                "accent": "#ffc84d", "zoom": 0.8},
    "mask-blood":       {"name": "Mask Blood",       "tag": "Maska, která pláče krví",             "accent": "#ff2a22", "zoom": 0.8},
    "mask-night":       {"name": "Mask Night",       "tag": "Černá maska s rudýma očima",          "accent": "#ff3b30", "zoom": 0.8},
    "sunny":                 {"name": "Sunny",                 "tag": "Žlutá ochotná koule, úsměv nikdy nezmizí",    "accent": "#ffc61a", "zoom": 1.5},
    "sunny-pale":            {"name": "Sunny Pale",            "tag": "Bledá koule s černýma očima",                 "accent": "#f4ead0", "zoom": 1.5},
    "sunny-terminal":        {"name": "Sunny Terminal",        "tag": "Černá koule, zelená tvář jako terminál",      "accent": "#3dff8a", "zoom": 1.5},
    "sunny-blood":           {"name": "Sunny Blood",           "tag": "Rudá koule, pořád se usmívá",                 "accent": "#ff3a3a", "zoom": 1.5},
    "ophan":                 {"name": "Ophan",                 "tag": "Zlaté prstence plné očí",                     "accent": "#ffb43a", "zoom": 1.3},
    "ophan-trigon":          {"name": "Ophan Trigon",          "tag": "Prstence očí v barvách Trigonu",              "accent": "#5ef2d6", "zoom": 1.3},
    "ophan-marble":          {"name": "Ophan Marble",          "tag": "Mramorové prstence, černé oči",               "accent": "#cfd8e8", "zoom": 1.3},
    "ophan-blood":           {"name": "Ophan Blood",           "tag": "Rudé prstence, zlaté oči",                    "accent": "#ff2a2a", "zoom": 1.3},
    "singularity":           {"name": "Singularity",           "tag": "Černá díra, všechno k ní padá",               "accent": "#ffb46a", "zoom": 1.2},
    "singularity-trigon":    {"name": "Singularity Trigon",    "tag": "Černá díra s tyrkysovým diskem",              "accent": "#5ef2d6", "zoom": 1.2},
    "singularity-redshift":  {"name": "Singularity Redshift",  "tag": "Černá díra v rudém posuvu",                   "accent": "#ff3a1a", "zoom": 1.2},
    "singularity-violet":    {"name": "Singularity Violet",    "tag": "Černá díra s fialovým diskem",                "accent": "#9a6aff", "zoom": 1.2},
    "eclipse":               {"name": "Eclipse",               "tag": "Slunce, které se rozhodlo nesvítit",          "accent": "#cfe0ff", "zoom": 1.3},
    "eclipse-blood":         {"name": "Eclipse Blood",         "tag": "Krvavé zatmění",                              "accent": "#ff3a1a", "zoom": 1.3},
    "eclipse-green":         {"name": "Eclipse Green Flash",   "tag": "Zatmění se zeleným zábleskem",                "accent": "#3dff8a", "zoom": 1.3},
    "eclipse-gold":          {"name": "Eclipse Gold",          "tag": "Zlatá koróna",                                "accent": "#ffb43a", "zoom": 1.3},
    "obelisk":               {"name": "Obelisk",               "tag": "Nechodí. Objeví se.",                         "accent": "#ffb43a", "zoom": 1.1},
    "obelisk-sandstone":     {"name": "Obelisk Sandstone",     "tag": "Pískovcový obelisk",                          "accent": "#ff8a3a", "zoom": 1.1},
    "obelisk-mercury":       {"name": "Obelisk Mercury",       "tag": "Obelisk z tekutého kovu",                     "accent": "#9fd8ff", "zoom": 1.1},
    "obelisk-trigon":        {"name": "Obelisk Trigon",        "tag": "Tmavý obelisk s tyrkysovými znaky",           "accent": "#5ef2d6", "zoom": 1.1},
    "conclave":              {"name": "Conclave",              "tag": "Tři kápě, jeden hlas",                        "accent": "#ffb43a", "zoom": 1.3},
    "conclave-white":        {"name": "Conclave White",        "tag": "Bílé kápě, rudé oči",                         "accent": "#cfd8e8", "zoom": 1.3},
    "conclave-black":        {"name": "Conclave Black",        "tag": "Černé kápě se zlatem",                        "accent": "#ffc857", "zoom": 1.3},
    "conclave-trigon":       {"name": "Conclave Trigon",       "tag": "Kápě v barvách Trigonu",                      "accent": "#5ef2d6", "zoom": 1.3},
    "seal":                  {"name": "Seal",                  "tag": "Co orazítkuje, to platí",                     "accent": "#ff3a3a", "zoom": 1.4},
    "seal-black":            {"name": "Seal Black",            "tag": "Černý vosk, rudá stuha",                      "accent": "#cfd8e8", "zoom": 1.4},
    "seal-gold":             {"name": "Seal Gold",             "tag": "Zlatá pečeť",                                 "accent": "#ffb43a", "zoom": 1.4},
    "seal-trigon":           {"name": "Seal Trigon",           "tag": "Tyrkysový vosk",                              "accent": "#5ef2d6", "zoom": 1.4},
    "pendulum":              {"name": "Pendulum",              "tag": "Visí z horního okraje a tiká",                "accent": "#ffb43a", "zoom": 1.2},
    "pendulum-crystal":      {"name": "Pendulum Crystal",      "tag": "Křišťálové kyvadlo",                          "accent": "#5ef2d6", "zoom": 1.2},
    "pendulum-lead":         {"name": "Pendulum Lead",         "tag": "Olověné kyvadlo",                             "accent": "#ffc857", "zoom": 1.2},
    "pendulum-amethyst":     {"name": "Pendulum Amethyst",     "tag": "Ametystové kyvadlo",                          "accent": "#b06aff", "zoom": 1.2},
    "swarm":                 {"name": "Swarm",                 "tag": "Koule z tisíce destiček, rozloží se do nohou", "accent": "#5ef2d6", "zoom": 1.4},
    "swarm-honey":           {"name": "Swarm Honey",           "tag": "Medově zlatý roj",                            "accent": "#ffb43a", "zoom": 1.4},
    "swarm-ash":             {"name": "Swarm Ash",             "tag": "Popelavý roj s rudými jádry",                 "accent": "#ff3a1a", "zoom": 1.4},
    "swarm-trigon":          {"name": "Swarm Trigon",          "tag": "Roj v barvách Trigonu",                       "accent": "#7a5cff", "zoom": 1.4},
    "mech":                  {"name": "Mech",                  "tag": "Kostka z destiček, obličej ze světel",        "accent": "#ff9e2e", "zoom": 1.4},
    "mech-hazard":           {"name": "Mech Hazard",           "tag": "Výstražně žlutočerná kostka",                 "accent": "#ffc21a", "zoom": 1.4},
    "mech-ember":            {"name": "Mech Ember",            "tag": "Černá kostka se žhavými švy",                 "accent": "#ff6a1f", "zoom": 1.4},
    "mech-arctic":           {"name": "Mech Arctic",           "tag": "Ledově bílá kostka",                          "accent": "#4cb8ff", "zoom": 1.4},
}


def skin_list():
    return [dict(id=k, **SKIN_INFO.get(k, {"name": k, "tag": "", "accent": "#5dff9e", "zoom": 1.0})) for k in skins.SKINS]


def valid(name):
    return isinstance(name, str) and name.strip().lower() in skins.SKINS


def load_skin(path=None):
    """The equipped skin.  The locker's choice wins over SPIDER_SKIN (it is the newer decision)."""
    try:
        with open(path or SKIN_PATH, encoding="utf-8") as f:
            name = json.load(f).get("skin")
        if valid(name):
            return name.strip().lower()
    except (OSError, ValueError, AttributeError):
        pass
    env = (os.getenv("SPIDER_SKIN") or "").strip().lower()
    return env if env in skins.SKINS else "pavouk"


def save_skin(name, path=None):
    if not valid(name):
        raise ValueError("neznámý skin: %r" % (name,))
    path = path or SKIN_PATH
    fd, tmp = tempfile.mkstemp(prefix=".vzhled-", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"skin": name.strip().lower()}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------------------- draw ops
def _c(c):
    return [round(c[0], 3), round(c[1], 3), round(c[2], 3), round(max(0.0, min(1.0, c[3])), 3)]


def _p(pts, ox, oy, nd=1):
    out = []
    for x, y in pts:
        out.append(round(x - ox, nd))
        out.append(round(y - oy, nd))
    return out


def _stops(st):
    return [[round(o, 3), _c(c)] for o, c in st]


def _thin(pts, ox, oy):
    """A tiny round polygon (a bead, a glint) needs only a few of its points, on whole pixels, in a still."""
    n = len(pts)
    if n >= 6:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ext = max(max(xs) - min(xs), max(ys) - min(ys))
        if ext < 3.5:
            return _p([pts[n * j // 4] for j in range(4)], ox, oy, None)
        if ext < 16.0:
            return _p(pts[::2] if n >= 12 else pts, ox, oy, None)
    return _p(pts, ox, oy)


def compact(ops, ox=0.0, oy=0.0):
    """spider_core draw ops -> small JSON-able lists (flat point arrays, rounded), shifted by (-ox, -oy).
    Unknown ops are dropped (the page draws only what it knows)."""
    out = []
    r1 = lambda v: round(v, 1)          # noqa: E731
    for op in ops:
        k = op[0]
        try:
            if k == "poly":
                out.append(["poly", _p(op[1], ox, oy), _c(op[2])])
            elif k == "polys":
                if op[1]:
                    out.append(["polys", [_thin(p, ox, oy) for p in op[1]], _c(op[2])])
            elif k == "line":
                out.append(["line", _p(op[1], ox, oy), r1(op[2]), _c(op[3])])
            elif k == "circle":
                out.append(["circle", r1(op[1] - ox), r1(op[2] - oy), r1(op[3]), _c(op[4])])
            elif k == "ring":
                out.append(["ring", r1(op[1] - ox), r1(op[2] - oy), r1(op[3]), r1(op[4]), _c(op[5])])
            elif k == "ellipse":
                out.append(["ellipse", r1(op[1] - ox), r1(op[2] - oy), r1(op[3]), r1(op[4]), round(op[5], 3), _c(op[6])])
            elif k == "radial_ellipse":
                out.append(["rell", r1(op[1] - ox), r1(op[2] - oy), r1(op[3]), r1(op[4]), round(op[5], 3), _stops(op[6])])
            elif k == "radial":
                (x0, y0, q0), (x1, y1, q1) = op[2], op[3]
                out.append(["radial", _p(op[1], ox, oy), [r1(x0 - ox), r1(y0 - oy), r1(q0)],
                            [r1(x1 - ox), r1(y1 - oy), r1(q1)], _stops(op[4])])
            elif k == "clip":
                out.append(["clip", _p(op[1], ox, oy)])
            elif k == "unclip":
                out.append(["unclip"])
        except (TypeError, ValueError, IndexError):
            continue
    return out


# ---------------------------------------------------------------------------------------- the stage
class Stage:
    """A private creature for the preview: walks, taps, thinks and is happy now and then, and looks at the
    owner's mouse when it is over the stage.  The camera follows it, so it never leaves the stage."""

    def __init__(self, skin="pavouk", seed=7):
        self.rng = random.Random(seed)
        self.sim = sc.SpiderSim(WORLD_W, WORLD_H, size=STAGE_SIZE, seed=seed, mode="follow")
        self.sim.x, self.sim.y = WORLD_W / 2, WORLD_H / 2
        self.cam = [self.sim.x, self.sim.y]
        self.skin = None
        self.paint = None
        self.mouse = None                    # stage coords (0..STAGE_W, 0..STAGE_H) or None
        self.t = 0.0
        self.next_act = 1.2
        self.step = 0
        self.think_off = None
        self.set_skin(skin)

    def set_skin(self, name):
        name = name if valid(name) else "pavouk"
        if name != self.skin:
            self.skin = name
            self.paint = skins.painter(name)

    def _act(self):
        s, x, y = self.sim.s, self.sim.x, self.sim.y
        a = self.rng.uniform(0, math.tau)
        kind = ("walk", "tap", "walk", "happy", "walk", "tap", "think")[self.step % 7]
        self.step += 1
        cx, cy = WORLD_W / 2, WORLD_H / 2
        if kind == "walk":
            d = self.rng.uniform(150, 260) * s
            gx = min(max(x + math.cos(a) * d, 200), WORLD_W - 200)
            gy = min(max(y + math.sin(a) * d * 0.6, 200), WORLD_H - 200)
            gx += (cx - gx) * 0.25                       # drift back toward the middle of the world
            gy += (cy - gy) * 0.25
            self.sim.handle({"cmd": "walk", "x": gx, "y": gy})
            self.next_act = self.t + self.rng.uniform(2.2, 3.0)
        elif kind == "tap":
            d = self.rng.uniform(70, 110) * s
            self.sim.handle({"cmd": "tap", "x": x + math.cos(a) * d, "y": y + math.sin(a) * d * 0.7})
            self.next_act = self.t + self.rng.uniform(1.6, 2.2)
        elif kind == "happy":
            self.sim.handle({"cmd": "mood", "mood": "happy"})
            self.next_act = self.t + 2.2
        else:
            self.sim.handle({"cmd": "think", "on": True})
            self.think_off = self.t + 2.6
            self.next_act = self.t + 3.2

    def frame(self, dt):
        dt = max(0.0, min(0.1, float(dt)))
        self.t += dt
        if self.think_off is not None and self.t >= self.think_off:
            self.sim.handle({"cmd": "think", "on": False})
            self.think_off = None
        if self.t >= self.next_act and self.sim.task is None and not self.sim.queue:
            self._act()
        ox, oy = self.cam[0] - STAGE_W / 2, self.cam[1] - STAGE_H / 2
        if self.mouse is not None:
            self.sim.set_cursor(self.mouse[0] + ox, self.mouse[1] + oy)
        self.sim.update(dt)
        k = 1.0 - math.exp(-dt * 2.2)                    # soft camera
        self.cam[0] += (self.sim.x - self.cam[0]) * k
        self.cam[1] += (self.sim.y - 8.0 - self.cam[1]) * k
        ox, oy = self.cam[0] - STAGE_W / 2, self.cam[1] - STAGE_H / 2
        geo = self.sim.geometry()
        geo.pop("bubble", None)
        ops = self.paint(geo)
        return compact(ops, ox, oy), [round(self.cam[0], 1), round(self.cam[1], 1)]


@functools.lru_cache(maxsize=None)
def thumb_ops(name, warm=1.5):
    """A still of the skin, standing in the middle of a STAGE_W x STAGE_H box.  Cached: with dozens of
    skins the stills take a few seconds, so the locker pays for them only the first time it opens."""
    st = Stage(name, seed=11)
    st.next_act = 1e9                                   # just stand there and breathe
    ops = None
    t = 0.0
    while t < warm:
        ops, _cam = st.frame(1 / 30)
        t += 1 / 30
    return ops


def init_msg(equipped=None):
    eq = equipped if valid(equipped) else load_skin()
    return {"cmd": "init", "skins": skin_list(), "equipped": eq,
            "thumbs": {k: thumb_ops(k) for k in skins.SKINS}, "stage": [STAGE_W, STAGE_H]}


def _load_html():
    with open(os.path.join(HERE, "locker.html"), encoding="utf-8") as f:
        return f.read()


try:
    LOCKER_HTML = _load_html()
except OSError:                                      # packaged without the page: overlay shows no locker
    LOCKER_HTML = ""
