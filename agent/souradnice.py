"""Souřadnice: jedno testovatelné převodní rozhraní mezi čtyřmi prostory (zadání, oddíl 4 „Souřadnice“).

Prostory (vše float, osa y roste dolů, pokud není řečeno jinak):

  1. WEB      – CSS px uvnitř dokumentu. Buď „klient“ (getBoundingClientRect, vůči výřezu), nebo „dokument“
                (klient + scrollX/scrollY). Bod může ležet ve vnořeném iframe – pak se k němu přičítají
                odsazení jednotlivých rámců (od vnějšího k nejvnitřnějšímu). Zvětšení stránky (zoom, Cmd +)
                násobí CSS px → body okna.
  2. OKNO     – body od levého horního rohu OBSAHOVÉ oblasti okna (pod lištou / panelem nástrojů).
                Výška lišty je vlastnost konkrétního okna (Okno.content_top), NIKDY jedna konstanta.
  3. OBRAZOVKA – globální body macOS (Quartz/CG): počátek vlevo nahoře na primárním displeji, ostatní
                displeje mohou mít záporné x (vlevo od primárního) i y (nad primárním).
  4. SNÍMEK   – pixely obrázku: body × měřítko displeje (1× / 2×), případně zmenšené tak, aby delší strana
                byla nejvýš long_side (stejné pravidlo jako desktop.ScreenGeometry: floor, sx = px_w / w).

Řetěz převodů:  web ⇄ okno ⇄ obrazovka ⇄ snímek   (každý krok má přesnou inverzi; zpáteční převod = identita)

Kde se má modul napojit (do těchto souborů tento modul sám nezasahuje):
  • agent/agent.py
      – OFFSET_JS vrací screenX/screenY/outerWidth/outerHeight/innerWidth/innerHeight/devicePixelRatio →
        Okno.z_js(...) + Stranka(zoom=...) místo ručního „screenX + (outerWidth - innerWidth) / 2“
        a „screenY + (outerHeight - innerHeight)“ (SF_COOKIE_FIND_JS, SF_LINK_JS, SF_KEY_JS, SPIDER_FX_JS).
        JS by měl vracet jen r.left/r.top/scrollX/scrollY a offsety rámců; přepočet na body obrazovky
        udělá web_na_obrazovku().
      – js_rect(pt) dostává {l, tp, w, h} už v bodech obrazovky → po napojení obdelnik_web_na_obrazovku().
      – screen_size() zná jen hlavní displej (CGMainDisplayID) → displeje by měl dodat seznam Displej
        (CGGetActiveDisplayList + CGDisplayBounds + backing scale); browser_rect() pak může umístit okno
        na displej_okna()/viditelna_cast() místo předpokladu jedné obrazovky od (0, 0).
  • agent/desktop.py
      – ScreenGeometry(width, height, max_long, max_pixels) = Snimek.displeje(primární, long_side=..., ...)
        v bodech; to_api()/to_screen() odpovídají Snimek.na_pixel_int()/na_body() s orezat=True.
        Snimek navíc umí displej s nenulovým počátkem (vedlejší monitor) i celou virtuální plochu.
      – screenshot()/zoom()/_capture() snímají jen CGMainDisplayID → pro více monitorů snímat
        Snimek.displeje(displej_pod_bodem(...)) nebo Snimek.plochy(displeje).
  • agent/overlay.py používá NSScreen (Cocoa, počátek vlevo DOLE) → z_cocoa()/na_cocoa().

Čistý Python, bez závislostí.
"""
import math
from dataclasses import dataclass, field
from typing import Optional, Sequence, Tuple

Bod = Tuple[float, float]


# ============================================================ obdélník
@dataclass(frozen=True)
class Obdelnik:
    """Obdélník (x, y, w, h); pravá a dolní hrana do něj nepatří (polootevřené intervaly)."""
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self):
        return self.x + self.w

    @property
    def y2(self):
        return self.y + self.h

    @property
    def plocha(self):
        return max(0.0, self.w) * max(0.0, self.h)

    @property
    def stred(self) -> Bod:
        return self.x + self.w / 2.0, self.y + self.h / 2.0

    def obsahuje(self, x, y):
        return self.x <= x < self.x2 and self.y <= y < self.y2

    def prunik(self, jiny: "Obdelnik") -> Optional["Obdelnik"]:
        x1, y1 = max(self.x, jiny.x), max(self.y, jiny.y)
        x2, y2 = min(self.x2, jiny.x2), min(self.y2, jiny.y2)
        if x2 <= x1 or y2 <= y1:
            return None
        return Obdelnik(x1, y1, x2 - x1, y2 - y1)

    def clamp(self, x, y) -> Bod:
        """Nejbližší bod uvnitř (pravá/dolní hrana se nepočítá → posun o kousek dovnitř)."""
        e = 1e-6
        return (min(max(float(x), self.x), self.x2 - e) if self.w > 0 else self.x,
                min(max(float(y), self.y), self.y2 - e) if self.h > 0 else self.y)

    def posun(self, dx, dy) -> "Obdelnik":
        return Obdelnik(self.x + dx, self.y + dy, self.w, self.h)


def _obd(r) -> Obdelnik:
    """Obdelnik | Displej | Okno | (x, y, w, h) → Obdelnik."""
    if isinstance(r, Obdelnik):
        return r
    if hasattr(r, "obdelnik"):
        return r.obdelnik
    x, y, w, h = r
    return Obdelnik(float(x), float(y), float(w), float(h))


# ============================================================ displej
@dataclass(frozen=True)
class Displej:
    """Displej v globálních bodech (CGDisplayBounds) a jeho měřítko (backingScaleFactor 1.0 / 2.0)."""
    x: float
    y: float
    w: float
    h: float
    scale: float = 1.0
    id: Optional[int] = None

    def __post_init__(self):
        if self.w <= 0 or self.h <= 0:
            raise ValueError("neplatná velikost displeje")
        if self.scale <= 0:
            raise ValueError("neplatné měřítko displeje")

    @property
    def obdelnik(self):
        return Obdelnik(self.x, self.y, self.w, self.h)

    @property
    def primarni(self):
        return self.x == 0 and self.y == 0

    def obsahuje(self, x, y):
        return self.obdelnik.obsahuje(x, y)


def primarni(displeje: Sequence[Displej]) -> Displej:
    """Primární displej = ten s počátkem (0, 0); když chybí, první v seznamu."""
    for d in displeje:
        if d.primarni:
            return d
    if not displeje:
        raise ValueError("žádný displej")
    return displeje[0]


def virtualni_plocha(displeje: Sequence[Displej]) -> Obdelnik:
    """Nejmenší obdélník, který pokryje všechny displeje (může začínat v záporných souřadnicích)."""
    if not displeje:
        raise ValueError("žádný displej")
    x1 = min(d.x for d in displeje)
    y1 = min(d.y for d in displeje)
    x2 = max(d.x + d.w for d in displeje)
    y2 = max(d.y + d.h for d in displeje)
    return Obdelnik(x1, y1, x2 - x1, y2 - y1)


def displej_pod_bodem(displeje: Sequence[Displej], x, y) -> Optional[Displej]:
    """Displej, na kterém bod (globální body) leží; None = bod je mimo všechny displeje (mezera, roh)."""
    for d in displeje:
        if d.obsahuje(x, y):
            return d
    return None


def nejblizsi_displej(displeje: Sequence[Displej], x, y) -> Displej:
    """Displej pod bodem, jinak ten, k jehož okraji má bod nejblíž."""
    d = displej_pod_bodem(displeje, x, y)
    if d is not None:
        return d
    if not displeje:
        raise ValueError("žádný displej")

    def vzd(d):
        cx, cy = d.obdelnik.clamp(x, y)
        return (cx - x) ** 2 + (cy - y) ** 2
    return min(displeje, key=vzd)


def displej_okna(displeje: Sequence[Displej], r) -> Displej:
    """Displej, na kterém leží VĚTŠINA okna/obdélníku (největší průnik; shoda → dřív uvedený).
    Okno úplně mimo plochu → displej nejbližší jeho středu."""
    r = _obd(r)
    nej, nej_p = None, 0.0
    for d in displeje:
        p = d.obdelnik.prunik(r)
        if p is not None and p.plocha > nej_p:
            nej, nej_p = d, p.plocha
    if nej is not None:
        return nej
    return nejblizsi_displej(displeje, *r.stred)


def viditelna_cast(displeje: Sequence[Displej], r) -> list:
    """Části obdélníku, které jsou na některém displeji vidět – [(Displej, Obdelnik)], největší první."""
    r = _obd(r)
    out = [(d, p) for d in displeje for p in [d.obdelnik.prunik(r)] if p is not None]
    return sorted(out, key=lambda dp: -dp[1].plocha)


def clamp_bod(displeje: Sequence[Displej], x, y, r=None) -> Bod:
    """Bod posunutý do viditelné plochy (nejbližší displej). S r jen do viditelné části obdélníku r
    (např. obsahu okna) – použije se jeho největší viditelný kus, který je bodu nejblíž."""
    if r is None:
        return nejblizsi_displej(displeje, x, y).obdelnik.clamp(x, y)
    casti = viditelna_cast(displeje, r)
    if not casti:
        return _obd(r).clamp(x, y)
    for _, p in casti:
        if p.obsahuje(x, y):
            return float(x), float(y)

    def vzd(p):
        cx, cy = p.clamp(x, y)
        return (cx - x) ** 2 + (cy - y) ** 2
    return min((p for _, p in casti), key=vzd).clamp(x, y)


# ---- Cocoa (NSScreen / NSWindow): počátek vlevo DOLE primárního displeje, y roste nahoru
def na_cocoa(displeje: Sequence[Displej], x, y) -> Bod:
    """Globální body (CG, y dolů) → Cocoa (y nahoru)."""
    return float(x), primarni(displeje).h - float(y)


def z_cocoa(displeje: Sequence[Displej], x, y) -> Bod:
    """Cocoa (y nahoru) → globální body (CG, y dolů). Převod je sám sobě inverzí."""
    return float(x), primarni(displeje).h - float(y)


def obdelnik_z_cocoa(displeje: Sequence[Displej], r) -> Obdelnik:
    """NSRect (x, y = levý DOLNÍ roh) → Obdelnik v CG bodech (levý horní roh)."""
    r = _obd(r)
    return Obdelnik(r.x, primarni(displeje).h - r.y - r.h, r.w, r.h)


# ============================================================ okno
@dataclass(frozen=True)
class Okno:
    """Rám okna v globálních bodech + kde v něm začíná obsah (content_left/top = šířka okraje/výška lišty).
    content_w/content_h: velikost obsahové oblasti (None = zbytek okna)."""
    x: float
    y: float
    w: float
    h: float
    content_top: float = 0.0
    content_left: float = 0.0
    content_w: Optional[float] = None
    content_h: Optional[float] = None

    @property
    def obdelnik(self):
        return Obdelnik(self.x, self.y, self.w, self.h)

    @property
    def obsah(self) -> Obdelnik:
        """Obsahová oblast v globálních bodech."""
        w = self.content_w if self.content_w is not None else self.w - self.content_left
        h = self.content_h if self.content_h is not None else self.h - self.content_top
        return Obdelnik(self.x + self.content_left, self.y + self.content_top, max(0.0, w), max(0.0, h))

    def posun_na(self, x, y) -> "Okno":
        """Totéž okno přesunuté (např. na jiný monitor); lišta a okraje zůstávají."""
        return Okno(float(x), float(y), self.w, self.h, self.content_top, self.content_left,
                    self.content_w, self.content_h)

    @classmethod
    def z_js(cls, screen_x, screen_y, outer_w, outer_h, inner_w, inner_h, zoom=1.0):
        """Okno prohlížeče z hodnot OFFSET_JS (window.screenX/Y, outerWidth/Height, innerWidth/Height).
        screenX/Y a outer* jsou v bodech obrazovky, inner* v CSS px → × zoom = body.
        Boční okraj se dělí napůl (jako agent.py), lišta = outer_h − inner_h × zoom (každé okno jiná)."""
        iw, ih = float(inner_w) * zoom, float(inner_h) * zoom
        left = max(0.0, (float(outer_w) - iw) / 2.0)
        top = max(0.0, float(outer_h) - ih)
        return cls(float(screen_x), float(screen_y), float(outer_w), float(outer_h), top, left, iw, ih)


def okno_na_obrazovku(okno: Okno, x, y) -> Bod:
    """Body v obsahu okna → globální body."""
    return okno.x + okno.content_left + float(x), okno.y + okno.content_top + float(y)


def obrazovka_na_okno(okno: Okno, x, y) -> Bod:
    """Globální body → body v obsahu okna (mohou vyjít záporné / mimo obsah)."""
    return float(x) - okno.x - okno.content_left, float(y) - okno.y - okno.content_top


# ============================================================ stránka (web)
@dataclass(frozen=True)
class Stranka:
    """Stav stránky v okně.
    zoom      – zvětšení stránky (1.25 = 125 %); CSS px × zoom = body okna.
                Z devicePixelRatio: zoom = dpr / scale displeje (viz zoom_z_dpr).
    scroll_x/y – posun dokumentu, ve kterém bod leží (CSS px), používá se jen pro souřadnice „dokument“.
    frame_offsets – odsazení vnořených rámců [(dx, dy), …] od vnějšího k nejvnitřnějšímu: levý horní roh
                obsahu iframe (rect + border + padding) v klientských CSS px jeho rodiče."""
    zoom: float = 1.0
    scroll_x: float = 0.0
    scroll_y: float = 0.0
    frame_offsets: Tuple[Tuple[float, float], ...] = field(default_factory=tuple)

    def __post_init__(self):
        if self.zoom <= 0:
            raise ValueError("neplatné zvětšení stránky")
        object.__setattr__(self, "frame_offsets", tuple((float(a), float(b)) for a, b in self.frame_offsets))

    def v_ramci(self, dx, dy) -> "Stranka":
        """Stránka o úroveň hlouběji (vnořený iframe s odsazením dx, dy); posun se nuluje."""
        return Stranka(self.zoom, 0.0, 0.0, self.frame_offsets + ((float(dx), float(dy)),))


def zoom_z_dpr(device_pixel_ratio, scale_displeje) -> float:
    """window.devicePixelRatio = měřítko displeje × zvětšení stránky → zvětšení stránky."""
    return float(device_pixel_ratio) / float(scale_displeje)


def web_na_okno(stranka: Stranka, x, y, dokument=False) -> Bod:
    """CSS px (klient, nebo s dokument=True souřadnice dokumentu) → body v obsahu okna."""
    x, y = float(x), float(y)
    if dokument:
        x, y = x - stranka.scroll_x, y - stranka.scroll_y
    for dx, dy in stranka.frame_offsets:
        x, y = x + dx, y + dy
    return x * stranka.zoom, y * stranka.zoom


def okno_na_web(stranka: Stranka, x, y, dokument=False) -> Bod:
    """Body v obsahu okna → CSS px v nejvnitřnějším rámci (klient, nebo dokument)."""
    x, y = float(x) / stranka.zoom, float(y) / stranka.zoom
    for dx, dy in stranka.frame_offsets:
        x, y = x - dx, y - dy
    if dokument:
        x, y = x + stranka.scroll_x, y + stranka.scroll_y
    return x, y


def web_na_obrazovku(okno: Okno, stranka: Stranka, x, y, dokument=False) -> Bod:
    return okno_na_obrazovku(okno, *web_na_okno(stranka, x, y, dokument))


def obrazovka_na_web(okno: Okno, stranka: Stranka, x, y, dokument=False) -> Bod:
    return okno_na_web(stranka, *obrazovka_na_okno(okno, x, y), dokument=dokument)


def obdelnik_web_na_obrazovku(okno: Okno, stranka: Stranka, r, dokument=False) -> Obdelnik:
    """getBoundingClientRect() (CSS px) → Obdelnik v globálních bodech."""
    r = _obd(r)
    x, y = web_na_obrazovku(okno, stranka, r.x, r.y, dokument)
    return Obdelnik(x, y, r.w * stranka.zoom, r.h * stranka.zoom)


# ============================================================ snímek
@dataclass(frozen=True)
class Snimek:
    """Snímek oblasti obrazovky (globální body) uložený do obrázku px_w × px_h pixelů.
    sx, sy = pixely na bod (u 2× displeje bez zmenšení 2.0; po zmenšení na long_side méně)."""
    oblast: Obdelnik
    px_w: int
    px_h: int

    def __post_init__(self):
        if self.px_w < 1 or self.px_h < 1 or self.oblast.w <= 0 or self.oblast.h <= 0:
            raise ValueError("neplatný snímek")

    @property
    def sx(self):
        return self.px_w / self.oblast.w

    @property
    def sy(self):
        return self.px_h / self.oblast.h

    @classmethod
    def z_oblasti(cls, oblast, scale=1.0, long_side=None, max_pixels=None):
        """Oblast v bodech nasnímaná v měřítku scale, pak zmenšená (nikdy zvětšená) na long_side / max_pixels.
        Stejné zaokrouhlení jako desktop.ScreenGeometry (floor)."""
        oblast = _obd(oblast)
        w, h = oblast.w * float(scale), oblast.h * float(scale)        # nativní pixely
        s = 1.0
        if long_side:
            s = min(s, float(long_side) / max(w, h))
        if max_pixels:
            s = min(s, math.sqrt(float(max_pixels) / (w * h)))
        return cls(oblast, max(1, int(math.floor(w * s + 1e-6))), max(1, int(math.floor(h * s + 1e-6))))

    @classmethod
    def displeje(cls, displej: Displej, long_side=None, max_pixels=None):
        """Snímek jednoho displeje v jeho měřítku (1× / 2×)."""
        return cls.z_oblasti(displej.obdelnik, displej.scale, long_side, max_pixels)

    @classmethod
    def plochy(cls, displeje: Sequence[Displej], scale=None, long_side=None, max_pixels=None):
        """Snímek celé virtuální plochy (všechny displeje). Výchozí měřítko = největší z displejů
        (tak skládá obraz screencapture/CGWindowListCreateImage bez nominal resolution)."""
        if scale is None:
            scale = max(d.scale for d in displeje)
        return cls.z_oblasti(virtualni_plocha(displeje), scale, long_side, max_pixels)

    def na_pixel(self, x, y) -> Bod:
        """Globální body → pixely snímku (float, bez ořezu; přesná inverze na_body)."""
        return (float(x) - self.oblast.x) * self.sx, (float(y) - self.oblast.y) * self.sy

    def na_body(self, px, py, orezat=False) -> Bod:
        """Pixely snímku → globální body. orezat=True drží bod uvnitř snímku (jako ScreenGeometry.to_screen)."""
        px, py = float(px), float(py)
        if orezat:
            px = min(max(px, 0.0), self.px_w - 1)
            py = min(max(py, 0.0), self.px_h - 1)
        return self.oblast.x + px / self.sx, self.oblast.y + py / self.sy

    def na_pixel_int(self, x, y) -> Tuple[int, int]:
        """Globální body → celé pixely oříznuté do snímku (jako ScreenGeometry.to_api)."""
        px, py = self.na_pixel(x, y)
        return (min(max(int(round(px)), 0), self.px_w - 1), min(max(int(round(py)), 0), self.px_h - 1))

    def obsahuje_pixel(self, px, py):
        return 0 <= px < self.px_w and 0 <= py < self.px_h


# ============================================================ celý řetěz
def web_na_snimek(snimek: Snimek, okno: Okno, stranka: Stranka, x, y, dokument=False) -> Bod:
    """CSS px stránky → pixely snímku (např. pro kontrolu, že prvek na snímku je opravdu tam)."""
    return snimek.na_pixel(*web_na_obrazovku(okno, stranka, x, y, dokument))


def snimek_na_web(snimek: Snimek, okno: Okno, stranka: Stranka, px, py, dokument=False) -> Bod:
    """Pixely snímku (bod, který vrátil model) → CSS px stránky (elementFromPoint, klik přes CDP)."""
    return obrazovka_na_web(okno, stranka, *snimek.na_body(px, py), dokument=dokument)


__all__ = [
    "Bod", "Obdelnik", "Displej", "Okno", "Stranka", "Snimek",
    "primarni", "virtualni_plocha", "displej_pod_bodem", "nejblizsi_displej", "displej_okna",
    "viditelna_cast", "clamp_bod", "na_cocoa", "z_cocoa", "obdelnik_z_cocoa",
    "okno_na_obrazovku", "obrazovka_na_okno", "zoom_z_dpr",
    "web_na_okno", "okno_na_web", "web_na_obrazovku", "obrazovka_na_web", "obdelnik_web_na_obrazovku",
    "web_na_snimek", "snimek_na_web",
]
