# Napojení souradnice.py na desktop.ScreenGeometry a computer_agent (zadání, oddíl 4 „Souřadnice“):
#  • nová ScreenGeometry (interně souradnice.Snimek) dává přesně stejná čísla jako stará implementace,
#  • computer_agent převádí body přes ScreenGeometry beze změny (stub plocha),
#  • TVOR_VICE_DISPLEJU=1: displej pod kurzorem (vedlejší vlevo se zápornými souřadnicemi) se správně přepočte.
# Spuštění: python3 -m pytest -q tests/test_souradnice_napojeni.py
import math
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "agent")))
os.environ.setdefault("SPIDER_NO_LOG", "1")
import desktop as D  # noqa: E402
import souradnice as S  # noqa: E402


# ------------------------------------------------------------ reference: stará ScreenGeometry (doslovná kopie)
class OldScreenGeometry:
    def __init__(self, width, height, max_long=D.MAX_LONG_SIDE, max_pixels=None):
        self.width, self.height = float(width), float(height)
        if self.width <= 0 or self.height <= 0:
            raise ValueError("neplatná velikost obrazovky")
        s = min(1.0, float(max_long) / max(self.width, self.height))
        if max_pixels:
            s = min(s, math.sqrt(float(max_pixels) / (self.width * self.height)))
        self.scale = s
        self.api_width = max(1, int(math.floor(self.width * s + 1e-6)))
        self.api_height = max(1, int(math.floor(self.height * s + 1e-6)))
        self.sx = self.api_width / self.width
        self.sy = self.api_height / self.height

    def to_screen(self, x, y):
        x = min(max(float(x), 0.0), self.api_width - 1)
        y = min(max(float(y), 0.0), self.api_height - 1)
        return x / self.sx, y / self.sy

    def to_api(self, x, y):
        ax = int(round(float(x) * self.sx))
        ay = int(round(float(y) * self.sy))
        return min(max(ax, 0), self.api_width - 1), min(max(ay, 0), self.api_height - 1)

    def contains_api(self, x, y):
        return 0 <= x < self.api_width and 0 <= y < self.api_height

    def fit(self, w, h):
        w, h = max(1e-6, float(w)), max(1e-6, float(h))
        s = min(self.api_width / w, self.api_height / h)
        return max(1, int(math.floor(w * s + 1e-6))), max(1, int(math.floor(h * s + 1e-6)))


ROZLISENI = [(1440, 900), (1512, 982), (1728, 1117), (1920, 1080), (2560, 1440), (1280, 800), (3008, 1692),
             (1366, 768), (1024, 768), (800, 600), (5120, 2880), (1470, 956), (1680, 1050), (1600, 900.5)]
LIMITY = [(D.MAX_LONG_SIDE, None), (1456, 1_150_000), (1024, None), (1280, None), (4000, None), (1456, 500_000),
          (1366, 1_150_000)]


def _stejne(a, b):
    """Přesná shoda (stejné float hodnoty, -0.0 == 0.0 nevadí – klik na tentýž bod)."""
    assert type(a) is type(b) or isinstance(a, tuple) and isinstance(b, tuple), (a, b)
    assert a == b, (a, b)


@pytest.mark.parametrize("w,h", ROZLISENI)
@pytest.mark.parametrize("ml,mp", LIMITY)
def test_nova_geometrie_je_shodna_se_starou(w, h, ml, mp):
    old, new = OldScreenGeometry(w, h, ml, mp), D.ScreenGeometry(w, h, ml, mp)
    assert (new.api_width, new.api_height) == (old.api_width, old.api_height)
    assert (new.sx, new.sy, new.scale) == (old.sx, old.sy, old.scale)
    assert new.na_hlavnim and new.rect == (0.0, 0.0, float(w), float(h))
    rnd = random.Random(hash((w, h, ml, mp)) & 0xFFFF)
    for _ in range(2000):
        # API px (i mimo snímek a záporné → ořez), body obrazovky (i mimo), celočíselné i necelé
        ax = rnd.choice([rnd.uniform(-50, old.api_width + 50), float(rnd.randint(0, old.api_width))])
        ay = rnd.choice([rnd.uniform(-50, old.api_height + 50), float(rnd.randint(0, old.api_height))])
        a, b = old.to_screen(ax, ay), new.to_screen(ax, ay)
        assert isinstance(b, tuple) and a == b, (ax, ay, a, b)
        px = rnd.choice([rnd.uniform(-80, w + 80), float(rnd.randint(0, int(w)))])
        py = rnd.choice([rnd.uniform(-80, h + 80), float(rnd.randint(0, int(h)))])
        a, b = old.to_api(px, py), new.to_api(px, py)
        assert a == b and all(type(v) is int for v in b), (px, py, a, b)
        assert old.contains_api(int(ax), int(ay)) == new.contains_api(int(ax), int(ay))
        fw, fh = rnd.uniform(1, w), rnd.uniform(1, h)
        assert old.fit(fw, fh) == new.fit(fw, fh)
        # zoom/rámeček (bez ořezu): stará ruční „x / g.sx“ == nová to_screen_free / size_to_screen
        x0, y0 = rnd.uniform(0, old.api_width), rnd.uniform(0, old.api_height)
        assert new.to_screen_free(x0, y0) == (x0 / old.sx, y0 / old.sy)
        assert new.size_to_screen(x0, y0) == (x0 / old.sx, y0 / old.sy)


def test_stejny_snimek_jako_souradnice():
    g = D.ScreenGeometry(1440, 900)
    sn = S.Snimek.z_oblasti(S.Obdelnik(0, 0, 1440, 900), long_side=D.MAX_LONG_SIDE)
    assert (g.snimek.px_w, g.snimek.px_h) == (sn.px_w, sn.px_h)
    assert g.to_screen(700, 400) == sn.na_body(700, 400, orezat=True)


def test_neplatne_rozmery_jako_drive():
    for w, h in [(0, 900), (1440, 0), (-5, 10)]:
        with pytest.raises(ValueError):
            D.ScreenGeometry(w, h)
    assert (D.ScreenGeometry(100, 50, 0).api_width, D.ScreenGeometry(100, 50, 0).api_height) == \
        (OldScreenGeometry(100, 50, 0).api_width, OldScreenGeometry(100, 50, 0).api_height)


# ------------------------------------------------------------ computer_agent přes stub plochu
import computer_agent as CA  # noqa: E402
import permissions as P  # noqa: E402


class Desk:
    """Jeden displej 1920×1080 (výchozí chování)."""

    def __init__(self, size=(1920, 1080), cursor=(500.0, 400.0)):
        self.size = size
        self.cursor = cursor
        self.clicks, self.zooms, self.shots, self.moves = [], [], [], []

    def screen_size(self): return self.size
    def screenshot(self, w, h): self.shots.append((w, h)); return b"\x89PNG"
    def cursor_position(self): return self.cursor
    def frontmost_app(self): return {"name": "Finder", "pid": 5}
    def element_at(self, x, y): return {"role": "AXButton", "title": "OK"}
    def focused_element(self): return None
    def window_title(self, pid=None): return ""
    def windows(self): return []
    def app_at(self, x, y): return {"name": "Finder", "pid": 5}

    def click(self, x, y, button="left", count=1, mods=()):
        self.clicks.append((x, y))
        self.cursor = (x, y)

    def move(self, x, y, glide=True, flags=0):
        self.moves.append((x, y))
        self.cursor = (x, y)

    def zoom(self, x0, y0, x1, y1, w, h):
        self.zooms.append((x0, y0, x1, y1, w, h))
        return b"\x89PNG"


class MultiDesk(Desk):
    """Primární MacBook 2× (1512×982 bodů) + vedlejší 1× vlevo nad ním (záporné x i y)."""
    PRIM = S.Displej(0, 0, 1512, 982, 2.0, id=1)
    VLEVO = S.Displej(-1920, -300, 1920, 1080, 1.0, id=2)

    def __init__(self, cursor):
        super().__init__((1512, 982), cursor)
        self.rects = []

    def displeje(self): return [self.PRIM, self.VLEVO]

    def screenshot(self, w, h, rect=None):
        self.shots.append((w, h))
        self.rects.append(rect)
        return b"\x89PNG"


def _ex(desk, seen=None):
    pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="never"))

    def visual(kind, x, y, to=None, rect=None, text=None, **kw):
        if seen is not None:
            seen.append((kind, x, y, rect))
    ex = CA.Executor(pol, desktop=desk, visual_cb=visual, sleep=lambda t: None, stop_event=CA.threading.Event())
    ex.settle = ex.settle_max = 0
    ex.settle_wait = lambda *a, **k: None
    ex.refresh_geometry()
    return ex


@pytest.fixture
def bez_vice(monkeypatch):
    monkeypatch.delenv("TVOR_VICE_DISPLEJU", raising=False)


@pytest.mark.parametrize("size", [(1920, 1080), (1440, 900), (2560, 1440), (1512, 982)])
def test_agent_kliky_beze_zmeny(bez_vice, size):
    desk = Desk(size)
    ex = _ex(desk)
    old = OldScreenGeometry(*size)
    g = ex.geometry
    assert (g.api_width, g.api_height) == (old.api_width, old.api_height)
    rnd = random.Random(7)
    for _ in range(40):
        ax, ay = rnd.randint(0, old.api_width - 1), rnd.randint(0, old.api_height - 1)
        out = ex.execute({"action": "left_click", "coordinate": [ax, ay]}, screenshot_after=False)
        assert not out.is_error, out.content
        assert desk.clicks[-1] == old.to_screen(ax, ay)
    # zoom: body výřezu = stará ruční „x / g.sx“
    out = ex.execute({"action": "zoom", "region": [100, 50, 500, 300]}, screenshot_after=False)
    assert not out.is_error, out.content
    x0, y0, x1, y1, w, h = desk.zooms[-1]
    assert (x0, y0, x1, y1) == (100 / old.sx, 50 / old.sy, 500 / old.sx, 300 / old.sy)
    assert (w, h) == old.fit(400, 250)
    # cursor_position → API px
    desk.cursor = (333.3, 222.2)
    out = ex.execute({"action": "cursor_position"}, screenshot_after=False)
    ax, ay = old.to_api(333.3, 222.2)
    assert out.content[0]["text"] == f"X={ax}, Y={ay}"
    # snímek celé hlavní obrazovky bez rect (stará signatura stub plochy)
    ex.screenshot_blocks()
    assert desk.shots[-1] == (old.api_width, old.api_height)


def test_vychozi_ignoruje_displeje(bez_vice):
    desk = MultiDesk(cursor=(-1000.0, 100.0))      # kurzor na vedlejším displeji, ale režim je vypnutý
    ex = _ex(desk)
    assert ex.geometry.na_hlavnim and ex.geometry.rect == (0.0, 0.0, 1512.0, 982.0)
    ex.screenshot_blocks()
    assert desk.rects == [None]


def test_vice_displeju_vedlejsi_vlevo(monkeypatch):
    monkeypatch.setenv("TVOR_VICE_DISPLEJU", "1")
    desk = MultiDesk(cursor=(-1000.0, 100.0))
    ex = _ex(desk)
    g = ex.geometry
    assert g.rect == (-1920.0, -300.0, 1920.0, 1080.0)
    assert (g.api_width, g.api_height) == (1456, 819)
    ex.screenshot_blocks()
    assert desk.rects[-1] == (-1920.0, -300.0, 1920.0, 1080.0)
    # levý horní pixel snímku = levý horní roh vedlejšího displeje
    ex.execute({"action": "left_click", "coordinate": [0, 0]}, screenshot_after=False)
    assert desk.clicks[-1] == (-1920.0, -300.0)
    # střed snímku → střed displeje (−960, 240)
    ex.execute({"action": "left_click", "coordinate": [728, 409.5]}, screenshot_after=False)
    cx, cy = desk.clicks[-1]
    assert math.isclose(cx, -960.0, abs_tol=1e-9) and math.isclose(cy, 240.0, abs_tol=1e-9)
    # zpět: body → pixel snímku
    assert g.to_api(-960.0, 240.0) == (728, 410)
    # zoom: výřez v globálních bodech (záporné)
    ex.execute({"action": "zoom", "region": [0, 0, 728, 409.5]}, screenshot_after=False)
    x0, y0, x1, y1, _, _ = desk.zooms[-1]
    assert (x0, y0) == (-1920.0, -300.0)
    assert math.isclose(x1, -960.0) and math.isclose(y1, 240.0)


def test_vice_displeju_primarni_2x_jako_drive(monkeypatch):
    monkeypatch.setenv("TVOR_VICE_DISPLEJU", "1")
    desk = MultiDesk(cursor=(700.0, 500.0))
    ex = _ex(desk)
    old = OldScreenGeometry(1512, 982)
    g = ex.geometry
    assert g.na_hlavnim and (g.api_width, g.api_height) == (old.api_width, old.api_height)
    ex.screenshot_blocks()
    assert desk.rects[-1] is None                  # hlavní displej → snímá se jako dřív
    ex.execute({"action": "left_click", "coordinate": [1000, 600]}, screenshot_after=False)
    assert desk.clicks[-1] == old.to_screen(1000, 600)


def test_vice_displeju_plocha_bez_rect_zustane_na_hlavnim(monkeypatch):
    """Plocha neumí snímat oblast (stará signatura screenshot) → režim se nepoužije, kliky sedí."""
    monkeypatch.setenv("TVOR_VICE_DISPLEJU", "1")

    class Stara(Desk):
        def displeje(self): return [MultiDesk.PRIM, MultiDesk.VLEVO]
    desk = Stara((1512, 982), cursor=(-1000.0, 100.0))
    ex = _ex(desk)
    assert ex.geometry.na_hlavnim
    ex.screenshot_blocks()


def test_displeje_fallback_mimo_mac():
    if D.IS_MAC:
        pytest.skip("jen mimo macOS")
    assert D.displeje() == []
    assert D.displeje(hlavni=(1440, 900)) == [S.Displej(0, 0, 1440, 900)]


def test_displeje_quartz_stub():
    """Výčet přes ctypes stub Quartz: hlavní první, záporné souřadnice, měřítko z režimu displeje."""
    class F:
        def __init__(self, fn): self.fn = fn; self.restype = self.argtypes = None
        def __call__(self, *a): return self.fn(*a)

    bounds = {1: (0, 0, 1512, 982), 2: (-1920, -300, 1920, 1080)}
    modes = {1: (3024, 1512), 2: (1920, 1920)}

    def active(n, buf, cnt):
        ids = [2, 1]
        for i, v in enumerate(ids):
            buf[i] = v
        cnt._obj.value = len(ids)
        return 0

    class CG:
        CGMainDisplayID = F(lambda: 1)
        CGGetActiveDisplayList = F(active)
        CGDisplayBounds = F(lambda d: D.CGRect(*bounds[d]))
        CGDisplayCopyDisplayMode = F(lambda d: d)
        CGDisplayModeGetPixelWidth = F(lambda m: modes[m][0])
        CGDisplayModeGetWidth = F(lambda m: modes[m][1])
        CGDisplayModeRelease = F(lambda m: None)

    class M:
        cg = CG()
    D._DISPLEJ_SIG.clear()
    try:
        out = D.displeje(M())
    finally:
        D._DISPLEJ_SIG.clear()
    assert out == [S.Displej(0, 0, 1512, 982, 2.0, id=1), S.Displej(-1920, -300, 1920, 1080, 1.0, id=2)]

    class Rozbite:
        class cg:
            CGMainDisplayID = F(lambda: 1)
            CGGetActiveDisplayList = F(lambda *a: (_ for _ in ()).throw(OSError("x")))
            CGDisplayBounds = F(lambda d: D.CGRect(0, 0, 1440, 900))
    D._DISPLEJ_SIG.clear()
    try:
        assert D.displeje(Rozbite()) == [S.Displej(0, 0, 1440, 900)]
    finally:
        D._DISPLEJ_SIG.clear()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
