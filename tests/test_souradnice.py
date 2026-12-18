# Souřadnice: převody web ⇄ okno ⇄ obrazovka ⇄ snímek (zadání, oddíl 4) – rozdílné počátky os, záporné
# souřadnice, měřítka 1× a 2×, více monitorů, okno přes hranici, zoom 125 %, iframe a zpáteční převody.
# Spuštění: python3 -m pytest -q tests/test_souradnice.py
import math
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "agent")))
import souradnice as S  # noqa: E402

# primární MacBook (Retina 2×) v počátku, vlevo nad ním externí 1× monitor, nad primárním další 2× monitor
PRIMARNI = S.Displej(0, 0, 1440, 900, 2.0, id=1)
VLEVO = S.Displej(-1920, -180, 1920, 1080, 1.0, id=2)          # záporné x i y
NAHORE = S.Displej(0, -1440, 2560, 1440, 2.0, id=3)            # celý nad primárním (y < 0)
DISPLEJE = [PRIMARNI, VLEVO, NAHORE]


def blizko(a, b, tol=1e-6):
    return all(math.isclose(p, q, abs_tol=tol) for p, q in zip(a, b))


# ------------------------------------------------------------ displeje a počátky os
def test_primarni_a_virtualni_plocha():
    assert S.primarni([VLEVO, PRIMARNI]) is PRIMARNI
    v = S.virtualni_plocha(DISPLEJE)
    assert (v.x, v.y) == (-1920, -1440)
    assert (v.x2, v.y2) == (2560, 900)


@pytest.mark.parametrize("bod, cil", [
    ((0, 0), PRIMARNI), ((1439.9, 899.9), PRIMARNI),
    ((-1, 0), VLEVO), ((-1920, -180), VLEVO), ((-5, 899), VLEVO),
    ((0, -1), NAHORE), ((2559, -1440), NAHORE),
])
def test_displej_pod_bodem(bod, cil):
    assert S.displej_pod_bodem(DISPLEJE, *bod) is cil


@pytest.mark.parametrize("bod", [(1440, 0), (-1921, 0), (0, 900), (-100, -1000), (3000, -10)])
def test_bod_mimo_displeje(bod):
    assert S.displej_pod_bodem(DISPLEJE, *bod) is None
    d = S.nejblizsi_displej(DISPLEJE, *bod)
    assert d.obsahuje(*S.clamp_bod(DISPLEJE, *bod))


def test_hrana_patri_jen_jednomu_displeji():
    # x = 0 je první sloupec primárního, ne poslední levého monitoru
    assert S.displej_pod_bodem(DISPLEJE, 0, 100) is PRIMARNI
    assert S.displej_pod_bodem(DISPLEJE, -0.001, 100) is VLEVO


def test_cocoa_ma_pocatek_dole():
    assert S.na_cocoa(DISPLEJE, 10, 0) == (10, 900)
    assert S.na_cocoa(DISPLEJE, 10, -1440) == (10, 2340)           # monitor nad primárním: y Cocoa > výška
    for x, y in [(0, 0), (-1920, -180), (700, 450)]:
        assert S.z_cocoa(DISPLEJE, *S.na_cocoa(DISPLEJE, x, y)) == (x, y)
    r = S.obdelnik_z_cocoa(DISPLEJE, (100, 800, 300, 50))           # NSRect u horní hrany primárního
    assert (r.x, r.y, r.w, r.h) == (100, 50, 300, 50)


# ------------------------------------------------------------ okno: lišta je vlastnost okna
def test_kazde_okno_ma_vlastni_listu():
    chrome = S.Okno(100, 50, 1000, 800, content_top=87, content_left=0)
    finder = S.Okno(100, 50, 1000, 800, content_top=52, content_left=0)
    bez = S.Okno(100, 50, 1000, 800, content_top=0)                 # celoobrazovkový režim
    assert S.okno_na_obrazovku(chrome, 10, 10) == (110, 147)
    assert S.okno_na_obrazovku(finder, 10, 10) == (110, 112)
    assert S.okno_na_obrazovku(bez, 10, 10) == (110, 60)


def test_okno_z_js_offsetu():
    # OFFSET_JS: Chrome se zoomem 125 %: innerWidth/Height jsou CSS px, outer* body
    o = S.Okno.z_js(screen_x=200, screen_y=30, outer_w=1210, outer_h=900, inner_w=960, inner_h=640, zoom=1.25)
    assert o.content_left == pytest.approx(5)                       # (1210 − 1200) / 2
    assert o.content_top == pytest.approx(100)                      # 900 − 800
    assert (o.obsah.w, o.obsah.h) == (1200, 800)
    assert S.web_na_obrazovku(o, S.Stranka(zoom=1.25), 0, 0) == (205, 130)


def test_okno_na_zapornem_monitoru():
    o = S.Okno(-1800, -150, 800, 600, content_top=28)
    assert S.okno_na_obrazovku(o, 0, 0) == (-1800, -122)
    assert S.obrazovka_na_okno(o, -1800, -122) == (0, 0)
    assert S.displej_okna(DISPLEJE, o) is VLEVO


# ------------------------------------------------------------ web: zoom, scroll, iframe
def test_zoom_125():
    st = S.Stranka(zoom=1.25)
    assert S.web_na_okno(st, 100, 40) == (125, 50)
    assert S.okno_na_web(st, 125, 50) == (100, 40)
    assert S.zoom_z_dpr(2.5, 2.0) == pytest.approx(1.25)            # Retina + 125 %
    assert S.zoom_z_dpr(1.25, 1.0) == pytest.approx(1.25)
    r = S.obdelnik_web_na_obrazovku(S.Okno(0, 0, 800, 600, 80), st, (8, 16, 80, 24))
    assert (r.x, r.y, r.w, r.h) == (10, 100, 100, 30)


def test_scroll_jen_pro_souradnice_dokumentu():
    st = S.Stranka(scroll_x=30, scroll_y=1200)
    assert S.web_na_okno(st, 50, 1300, dokument=True) == (20, 100)
    assert S.web_na_okno(st, 50, 100) == (50, 100)                 # klientské souřadnice posun nemění
    assert S.okno_na_web(st, 20, 100, dokument=True) == (50, 1300)


def test_iframe_offset():
    # prvek ve vnořeném iframe (2 úrovně), stránka zvětšená na 125 %, okno s lištou 74 bodů
    okno = S.Okno(300, 100, 1200, 900, content_top=74, content_left=0)
    st = S.Stranka(zoom=1.25).v_ramci(40, 200).v_ramci(10, 20)
    assert st.frame_offsets == ((40, 200), (10, 20))
    # klient v nejvnitřnějším rámci (2, 4) → v hlavním dokumentu (52, 224) CSS px → × 1.25 = (65, 280)
    assert S.web_na_okno(st, 2, 4) == (65, 280)
    assert S.web_na_obrazovku(okno, st, 2, 4) == (365, 454)
    assert blizko(S.obrazovka_na_web(okno, st, 365, 454), (2, 4))


def test_iframe_se_scrollem_uvnitr():
    st = S.Stranka(zoom=1.0, scroll_x=0, scroll_y=500, frame_offsets=((100, 50),))
    assert S.web_na_okno(st, 10, 520, dokument=True) == (110, 70)


# ------------------------------------------------------------ snímek: měřítka a long_side
def test_snimek_1x_a_2x():
    s2 = S.Snimek.displeje(PRIMARNI)
    s1 = S.Snimek.displeje(VLEVO)
    assert (s2.px_w, s2.px_h) == (2880, 1800) and s2.sx == 2.0
    assert (s1.px_w, s1.px_h) == (1920, 1080) and s1.sx == 1.0
    assert s2.na_pixel(100, 50) == (200, 100)
    assert s1.na_pixel(-1920, -180) == (0, 0)                      # počátek snímku = roh displeje, ne (0, 0)
    assert s1.na_pixel(-1, 899) == (1919, 1079)


def test_snimek_zmenseny_na_long_side():
    s = S.Snimek.displeje(PRIMARNI, long_side=1456)
    assert (s.px_w, s.px_h) == (1456, 910)
    assert s.sx == pytest.approx(1456 / 1440)
    # stejné jako desktop.ScreenGeometry v bodech (nezávisle na měřítku 2× se zmenšuje z nativních px)
    assert S.Snimek.displeje(S.Displej(0, 0, 1440, 900, 1.0), long_side=1456).px_w == 1440   # nikdy nezvětšuje
    sp = S.Snimek.displeje(PRIMARNI, long_side=1456, max_pixels=1_000_000)
    assert sp.px_w * sp.px_h <= 1_000_000


def test_snimek_odpovida_screengeometry():
    pytest.importorskip("desktop")
    import desktop as D
    g = D.ScreenGeometry(1440, 900)
    s = S.Snimek.z_oblasti((0, 0, 1440, 900), 1.0, long_side=D.MAX_LONG_SIDE)
    assert (s.px_w, s.px_h) == (g.api_width, g.api_height)
    for x, y in [(0, 0), (700.4, 300.6), (1439, 899)]:
        assert s.na_pixel_int(x, y) == g.to_api(x, y)
        assert blizko(s.na_body(*g.to_api(x, y), orezat=True), g.to_screen(*g.to_api(x, y)))


def test_snimek_cele_plochy():
    s = S.Snimek.plochy(DISPLEJE)                                   # max měřítko 2×
    assert (s.oblast.x, s.oblast.y) == (-1920, -1440)
    assert (s.px_w, s.px_h) == (4480 * 2, 2340 * 2)
    assert s.na_pixel(0, 0) == (3840, 2880)                         # počátek primárního uprostřed snímku
    assert s.na_body(0, 0) == (-1920, -1440)
    m = S.Snimek.plochy(DISPLEJE, long_side=2000)
    assert m.px_w == 2000 and blizko(m.na_body(*m.na_pixel(-1920, 900)), (-1920, 900))


def test_snimek_orez_a_int():
    s = S.Snimek.displeje(VLEVO)
    assert s.na_pixel_int(-5000, 5000) == (0, 1079)
    assert s.na_body(-10, 99999, orezat=True) == (-1920, -180 + 1079)
    assert not s.obsahuje_pixel(1920, 0)


# ------------------------------------------------------------ přesun mezi monitory, okno přes hranici
def test_presun_okna_mezi_monitory():
    okno = S.Okno(100, 100, 800, 600, content_top=28)
    st = S.Stranka()
    bod = (50, 50)                                                  # tentýž prvek v obsahu okna
    g1 = S.web_na_obrazovku(okno, st, *bod)
    d1 = S.displej_okna(DISPLEJE, okno)
    assert d1 is PRIMARNI and S.displej_pod_bodem(DISPLEJE, *g1) is PRIMARNI
    assert S.Snimek.displeje(d1).na_pixel(*g1) == (300, 356)        # 2× displej

    okno2 = okno.posun_na(-1700, 0)
    g2 = S.web_na_obrazovku(okno2, st, *bod)
    d2 = S.displej_okna(DISPLEJE, okno2)
    assert d2 is VLEVO and g2 == (-1650, 78)
    assert S.Snimek.displeje(d2).na_pixel(*g2) == (270, 258)        # 1× displej, počátek (-1920, -180)
    # obsah okna je stejný, liší se jen globální poloha a měřítko snímku
    assert S.obrazovka_na_okno(okno2, *g2) == S.obrazovka_na_okno(okno, *g1)


def test_okno_pres_hranici_obrazovek():
    # 800 bodů široké okno: 300 vlevo na externím, 500 na primárním → většina na primárním
    okno = S.Okno(-300, 100, 800, 600, content_top=28)
    assert S.displej_okna(DISPLEJE, okno) is PRIMARNI
    assert S.displej_okna(DISPLEJE, okno.posun_na(-500, 100)) is VLEVO
    casti = S.viditelna_cast(DISPLEJE, okno)
    assert [d for d, _ in casti] == [PRIMARNI, VLEVO]
    assert sum(p.plocha for _, p in casti) == pytest.approx(800 * 600)
    # bod v levé půlce okna leží na jiném displeji (a v jiném měřítku) než střed okna
    g = S.okno_na_obrazovku(okno, 100, 100)
    assert S.displej_pod_bodem(DISPLEJE, *g) is VLEVO


def test_okno_presahuje_mimo_plochu_a_clamp():
    # okno zasahuje pod primární displej (pod ním nic není) → jen horní část je vidět
    okno = S.Okno(1000, 700, 600, 400, content_top=28)
    casti = S.viditelna_cast(DISPLEJE, okno.obsah)
    assert len(casti) == 1 and casti[0][0] is PRIMARNI
    vid = casti[0][1]
    assert (vid.x, vid.y, vid.x2, vid.y2) == (1000, 728, 1440, 900)
    x, y = S.clamp_bod(DISPLEJE, 1500, 1050, okno.obsah)
    assert vid.obsahuje(x, y) and x == pytest.approx(1440) and y == pytest.approx(900)
    assert S.clamp_bod(DISPLEJE, 1100, 800, okno.obsah) == (1100, 800)   # viditelný bod se nemění


def test_okno_uplne_mimo_plochu():
    okno = S.Okno(5000, 5000, 100, 100)
    assert S.viditelna_cast(DISPLEJE, okno) == []
    assert S.displej_okna(DISPLEJE, okno) in DISPLEJE


def test_neplatne_vstupy():
    with pytest.raises(ValueError):
        S.Displej(0, 0, 0, 900)
    with pytest.raises(ValueError):
        S.Stranka(zoom=0)
    with pytest.raises(ValueError):
        S.primarni([])


# ------------------------------------------------------------ zpáteční převody = identita
def _nahodny_stav(rnd):
    d = rnd.choice(DISPLEJE)
    okno = S.Okno(d.x + rnd.uniform(-200, d.w - 100), d.y + rnd.uniform(-50, d.h - 100),
                  rnd.uniform(300, 1600), rnd.uniform(200, 1000),
                  content_top=rnd.choice([0, 22, 28, 52, 74, 87, 113.5]), content_left=rnd.choice([0, 1, 5]))
    ramce = tuple((rnd.uniform(0, 600), rnd.uniform(0, 900)) for _ in range(rnd.randint(0, 3)))
    st = S.Stranka(zoom=rnd.choice([0.5, 0.67, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0, 3.0]),
                   scroll_x=rnd.uniform(0, 3000), scroll_y=rnd.uniform(0, 50000), frame_offsets=ramce)
    return d, okno, st


def test_zpatecni_prevody_identita():
    rnd = random.Random(20261218)
    for _ in range(500):
        d, okno, st = _nahodny_stav(rnd)
        x, y = rnd.uniform(-500, 4000), rnd.uniform(-500, 60000)
        dok = rnd.random() < 0.5
        # web ⇄ okno ⇄ obrazovka
        assert blizko(S.okno_na_web(st, *S.web_na_okno(st, x, y, dok), dokument=dok), (x, y), 1e-6)
        g = S.web_na_obrazovku(okno, st, x, y, dok)
        assert blizko(S.obrazovka_na_web(okno, st, *g, dokument=dok), (x, y), 1e-6)
        # obrazovka ⇄ snímek (jeden displej i celá plocha, se zmenšením i bez)
        for sn in (S.Snimek.displeje(d), S.Snimek.displeje(d, long_side=rnd.choice([800, 1456, 1568])),
                   S.Snimek.plochy(DISPLEJE, long_side=rnd.choice([None, 2000]))):
            assert blizko(sn.na_body(*sn.na_pixel(*g)), g, 1e-6)
            px, py = rnd.uniform(0, sn.px_w), rnd.uniform(0, sn.px_h)
            assert blizko(sn.na_pixel(*sn.na_body(px, py)), (px, py), 1e-6)
        # celý řetěz web → snímek → web
        sn = S.Snimek.plochy(DISPLEJE)
        assert blizko(S.snimek_na_web(sn, okno, st, *S.web_na_snimek(sn, okno, st, x, y, dok), dokument=dok),
                      (x, y), 1e-6)


def test_zpatecni_prevody_cele_pixely_drzi_displej():
    # zaokrouhlení na celé pixely posune bod nejvýš o půl pixelu a nesmí ho přesunout na jiný displej
    rnd = random.Random(7)
    for _ in range(300):
        d = rnd.choice(DISPLEJE)
        x, y = d.x + rnd.uniform(0, d.w - 1), d.y + rnd.uniform(0, d.h - 1)
        sn = S.Snimek.displeje(d, long_side=rnd.choice([None, 1456]))
        bx, by = sn.na_body(*sn.na_pixel_int(x, y))
        assert abs(bx - x) <= 0.5 / sn.sx + 1e-9 and abs(by - y) <= 0.5 / sn.sy + 1e-9
        assert S.displej_pod_bodem(DISPLEJE, bx, by) is d


def test_displej_pod_bodem_nahodne():
    rnd = random.Random(42)
    for _ in range(1000):
        x, y = rnd.uniform(-2500, 3000), rnd.uniform(-1600, 1100)
        hit = [d for d in DISPLEJE if d.x <= x < d.x + d.w and d.y <= y < d.y + d.h]
        assert S.displej_pod_bodem(DISPLEJE, x, y) is (hit[0] if hit else None)
        cx, cy = S.clamp_bod(DISPLEJE, x, y)
        assert S.displej_pod_bodem(DISPLEJE, cx, cy) is not None
        if hit:
            assert (cx, cy) == (x, y)
