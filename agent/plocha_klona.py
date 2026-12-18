# -*- coding: utf-8 -*-
"""
plocha_klona.py – „obrazovka“ klona pro computer use: jen obsah jeho okna Chrome a jeho vlastní myš a klávesnice.

computer_agent.Executor normálně pracuje se skutečnou plochou Macu (desktop.MacDesktop).  Klon místo ní dostane
PlochaKarty: snímek je jen jeho okno (i když je zrovna za jiným), kliky a úhozy jdou přes cdp.Karta rovnou do
okna (isTrusted, souběžně s ostatními klony) a majitelova myš se nehne.  Pravidla platí stejná: Executor se
před každým klikem ptá Policy s popisem prvku pod kurzorem (cdp.Karta.prvek_na dává stejné údaje jako
přístupnost macOS) – lajky, zprávy, sdílení a sledování bez schválení kódem projdou stejně málo jako u Tvora.

Každý klon má vlastní kopii Policy (politika_klona): sdílí nastavení majitele, ale příznaky kola (social_round,
social_follow_until, social_post_until) má svoje – schválení jednoho klona nikdy nepustí klik jiného.
"""
import copy
import urllib.parse

import computer_agent as CA
import permissions as P

POLE_POLITIKY = (("social_round", False), ("social_follow_until", 0.0), ("social_post_until", 0.0),
                 ("social_like_until", 0.0))
CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": None, "own": False}
MOD_BITY = {"alt": 1, "ctrl": 2, "cmd": 4, "shift": 8}
SCROLL_KLIK = 100.0                     # px na jedno „cvaknutí“ kolečka

OTEVRI_TOOL = {
    "name": "otevri_adresu",
    "description": ("Otevře adresu (URL) ve tvém okně Chrome. Adresní řádek na snímku nevidíš a psát do něj nejde – "
                    "na jinou stránku přejdi tímhle (nebo kliknutím na odkaz).  url „aktualni“ = jen vrátí celou "
                    "adresu stránky, která je teď otevřená (místo super+l)."),
    "input_schema": {"type": "object", "properties": {"url": {"type": "string", "description": "https://… nebo aktualni"}},
                     "required": ["url"]},
}

SYSTEM_KLON = ("\n\nJSI KLON TVORA: pracuješ souběžně s dalšími klony (každý jinou síť) a máš vlastní okno Chrome "
               "s vlastní myší a klávesnicí. Snímek ukazuje jen obsah tvého okna (bez adresního řádku a záložek). "
               "Pracuj jen v něm: jiné aplikace, okna ani karty neotvírej, nic nezavírej. Na jinou stránku jdi "
               "nástrojem otevri_adresu.")


SYSTEM_VLASTNI_OKNO = ("\n\nPRACUJEŠ VE SVÉM VLASTNÍM OKNĚ CHROME: klikáš a píšeš jen do něj, majitelova myš se nehne. "
                       "Snímek ukazuje jen obsah tvého okna – adresní řádek ani záložky NEMÁŠ (super+l, super+n, super+t "
                       "nefungují, nehledej je). Celou adresu stránky zjistíš otevri_adresu s url „aktualni“. Na jinou stránku jdi "
                       "nástrojem otevri_adresu (např. https://www.google.com/search?q=…), pak se proklikávej jako "
                       "člověk. Má-li stránka vlastní vyhledávací pole, použij ho (klik, dotaz, Enter) i bez slova „vyhledej“ v zadání. Jiné aplikace ani okna neotvírej. Tvor (pavouk) na snímcích tvého okna NENÍ – sedí venku na "
                       "ploše a tvoje packa ťuká sama tam, kam klikneš. Nehledej ho, neptej se, kde je, a nepřesouvej "
                       "ho; když máš odpověď, rovnou skonči. Okna majitele (Finder, Safari…) nevidíš a nejsou tvoje věc – "
                       "nehledej je a nezavírej. Co sis otevřel a už nepotřebuješ (vyskakovací okno, panel, nabídku), hned zavři. "
                       "Reklamní lištu nebo banner přes text zavři křížkem, nečti pod ním. Stránku projdi jednou "
                       "shora dolů – podruhé po ní nejezdi, radši jdi na další zdroj.")


def politika_klona(zaklad):
    """Kopie Policy pro jednoho klona: nastavení majitele sdílí (obnov), příznaky kola má vlastní."""
    p = copy.copy(zaklad)
    p._zaklad = zaklad
    for k, v in POLE_POLITIKY:
        setattr(p, k, v)
    p.publish_task, p.task_text = False, ""        # odeslat smí jen to, co majitel odklikl v K odeslání
    return p


def obnov(p):
    """Před každým krokem: aktuální nastavení majitele (mohl ho mezitím změnit v panelu)."""
    z = getattr(p, "_zaklad", None)
    if z is not None:
        p.data = z.data
    return p


def _mods(mods):
    out = 0
    for m in mods or ():
        out |= MOD_BITY.get(str(m).lower(), 0)
    return out


class PlochaKarty:
    """Rozhraní desktop.MacDesktop nad oknem klona (souřadnice = CSS px obsahu okna)."""

    def __init__(self, karta, aplikace=None):
        self.k = karta
        self.app = dict(aplikace or CHROME)
        self._left_down = False

    # --- co je vidět -------------------------------------------------------------------------------
    def screen_size(self):
        return self.k.viewport()

    def permission_problems(self, need_screen=True, need_control=True):
        return []

    def windows(self):
        return []

    def screenshot(self, width, height):
        return self.k.snimek(width, height)

    def zoom(self, x0, y0, x1, y1, width, height):
        return self.k.snimek(width, height, clip=(x0, y0, x1, y1))

    def frontmost_app(self):
        return dict(self.app, window_title=self._titulek())

    def app_at(self, x, y):
        return dict(self.app, window_title=self._titulek())

    def _titulek(self):
        try:
            return self.window_title()
        except Exception:
            return ""

    def window_at(self, x, y):
        return None

    def element_at(self, x, y):
        return self.k.prvek_na(x, y)

    def focused_element(self):
        return self.k.fokus()

    def window_title(self, pid=None):
        url, title = self.k.info()
        host = urllib.parse.urlsplit(url).hostname or ""
        return ("%s – %s" % (title, host)).strip(" –")

    def cursor_position(self):
        if self.k.mys is not None:
            return self.k.mys
        w, h = self.k.viewport()
        return (w / 2.0, h / 2.0)

    def snap_to_control(self, x, y, radius=14.0):
        return None

    def dialog_info(self, max_nodes=500):
        return None

    # --- vlastní myš a klávesnice ------------------------------------------------------------------
    def move(self, x, y, glide=True, flags=0):
        self.k.presun(x, y)

    AKCI_NA_WEB = 45                      # kliky+posuny na jedné doméně; pak se jen točí (yr.no: 7 min Details/Graph/Table)
    STEJNY_KLIK = 3                       # tolikrát smí kliknout na stejné místo stejné stránky

    def _rozpocet(self, url, x=None, y=None):
        """Trénink: hlídá točení dokola i bez skrolování (přepínání pohledů, klik na stejný bod grafu)."""
        if not (self.limit_skrolu and url):
            return
        d = self.k.__dict__
        try:
            host = (url.split("//", 1)[-1].split("/", 1)[0] or "").lower()
        except Exception:
            host = ""
        weby = d.setdefault("_skroly", {}).setdefault("#weby", {})
        weby[host] = weby.get(host, 0) + 1
        if weby[host] > self.AKCI_NA_WEB:
            raise CA.D.DesktopError("Na %s už jsi udělal %d kroků. Co tu je, už máš – další klikání nic nového nepřinese. "
                                    "Úkol hned dokonči s tím, co víš, a poctivě napiš, co web nenabízí "
                                    "(např. jen 6h bloky místo hodin)." % (host, weby[host] - 1))
        if x is None:
            return
        kliky = d["_skroly"].setdefault("#kliky", {})
        klic = (url, int(x) // 25, int(y) // 25)
        kliky[klic] = kliky.get(klic, 0) + 1
        if kliky[klic] > self.STEJNY_KLIK:
            raise CA.D.DesktopError("Na tohle místo jsi už klikl %d× a nic nového se neukázalo. Neopakuj to – "
                                    "zkus jiný prvek, jiný zdroj, nebo úkol dokonči s tím, co máš." % (kliky[klic] - 1))

    def click(self, x, y, button="left", count=1, mods=()):
        try:
            url = self.k.info()[0]
        except Exception:
            url = ""
        self._rozpocet(url, x, y)
        self.k.klik(x, y, button=button, count=count, mods=_mods(mods))

    def mouse_down(self, mods=()):
        self.k.mys_dolu(_mods(mods))
        self._left_down = True

    def mouse_up(self, mods=()):
        self.k.mys_nahoru(_mods(mods))
        self._left_down = False

    def drag(self, x0, y0, x1, y1, mods=(), duration=0.5, stop=None):
        self.k.tah(x0, y0, x1, y1, mods=_mods(mods), ms=max(150.0, float(duration) * 1000.0))

    SKROLU_NA_STRANKU = 14                # pak už jen kolem dokola po stejném článku (7 minut v tréninku)
    limit_skrolu = False                  # jen trénink; klony na sítích skrolují feed na jedné adrese dlouho

    def scroll(self, x, y, direction, amount, mods=(), stop=None):
        try:
            url = self.k.info()[0]
        except Exception:
            url = ""
        pocty = self.k.__dict__.setdefault("_skroly", {})   # na kartě: platí přes všechna use_computer kola
        pocty[url] = pocty.get(url, 0) + 1
        self._rozpocet(url)
        if self.limit_skrolu and url and pocty[url] > self.SKROLU_NA_STRANKU:
            raise CA.D.DesktopError("Tuhle stránku už jsi prošel (%d× posun). Další skrolování nic nového nepřinese – "
                                    "vezmi z ní, co máš, a jdi na další zdroj, nebo úkol dokonči." % (pocty[url] - 1))
        n = max(1, min(int(amount or 3), 50)) * SCROLL_KLIK
        dx = {"left": -n, "right": n}.get(direction, 0.0)
        dy = {"up": -n, "down": n}.get(direction, 0.0)
        self.k.kolecko(x, y, dx, dy, stop=stop)

    # zkratky s Cmd/Ctrl/Alt, které Chrome nezpracuje uvnitř stránky, umí propadnout do menu aplikace a systému
    # (v tréninku se tak otevřely Informace o systému) → ve vlastním okně jen bezpečné úpravy textu a hledání
    POVOLENE_ZKRATKY = {"a", "c", "v", "x", "z", "f", "g", "plus", "minus", "equal", "0", "=", "-"}

    @classmethod
    def zkratka_ok(cls, combo):
        parts = [p.lower() for p in str(combo or "").replace(" ", "").split("+") if p]
        if len(parts) < 2:
            return True
        mods, key = set(parts[:-1]), parts[-1]
        mods.discard("shift")
        if not mods:
            return True
        return mods <= {"cmd", "super", "meta", "command"} and key in cls.POVOLENE_ZKRATKY and "shift" not in parts[:-1]

    def _hlidej(self, combo):
        if not self.zkratka_ok(combo):
            raise CA.D.DesktopError("Zkratku %s ve svém okně nepoužívej (propadla by do systému). Na jinou stránku "
                                 "jdi otevri_adresu, posouvej scroll, zpět = otevri_adresu s předchozí adresou."
                                 % combo)

    POSUNOVE_KLAVESY = {"home", "end", "page_down", "page_up", "pagedown", "pageup", "next", "prior",
                        "space", "down", "up", "arrowdown", "arrowup"}

    def key(self, combo, repeat=1, stop=None):
        self._hlidej(combo)
        if self.limit_skrolu and str(combo or "").lower().split("+")[-1] in self.POSUNOVE_KLAVESY:
            try:                                   # Home/End/Page Down = taky posun po stránce (halytexas: 3 min dokola)
                url = self.k.info()[0]
            except Exception:
                url = ""
            pocty = self.k.__dict__.setdefault("_skroly", {})
            pocty[url] = pocty.get(url, 0) + max(1, min(int(repeat or 1), 5))
            self._rozpocet(url)
            if url and pocty[url] > self.SKROLU_NA_STRANKU:
                raise CA.D.DesktopError("Tuhle stránku už jsi prošel (%d× posun). Další posouvání nic nového nepřinese – "
                                        "vezmi z ní, co máš, a jdi na další zdroj, nebo úkol dokonči." % (pocty[url] - 1))
        self.k.klavesa(combo, repeat=repeat, stop=stop)

    def hold_key(self, combo, duration, stop=None):
        self._hlidej(combo)
        self.k.klavesa(combo, stop=stop)

    def type_text(self, text, stop=None):
        self.k.pis(text, stop=stop)

    def activate(self, app):
        return None

    def open_app(self, name):
        return "Klon pracuje jen ve svém okně Chrome – aplikace neotvírá."


class ExecutorKlona(CA.Executor):
    """Executor nad PlochaKarty: místo otevírání aplikací umí jen otevřít adresu ve svém okně."""

    ceka_na_mys = False                   # vlastní myš ve svém okně – majitelovu nepotřebuje

    def __init__(self, policy, *a, karta=None, **kw):
        super().__init__(obnov(policy), *a, **kw)
        self.karta = karta

    def custom_tools(self):
        return [OTEVRI_TOOL]

    def run_custom(self, name, inp, screenshot_after=True):
        if name != "otevri_adresu":
            return CA._err("Error: klon má jen nástroj otevri_adresu.", kind=name)
        url = str((inp or {}).get("url") or "").strip()
        try:
            self._check_stop()
            if url.lower() in ("aktualni", "aktuální", "current", ""):
                cur, title = self.karta.info()
                return CA.ToolOutput([CA.text_block("Teď je otevřeno: %s (%s)" % (cur, title))], kind=name)
            if not url.lower().startswith(("http://", "https://")):
                return CA._err("Error: otevri_adresu potřebuje celou adresu https://…", kind=name)
            dcs, why = self.policy.check({"kind": "web", "url": url})
            self._note({"action": "otevri_adresu", "url": url, "decision": dcs})
            if dcs == P.DENY:
                return CA._err("Zamítnuto: %s" % why, kind=name)
            self.karta.open(url)
            out = CA.ToolOutput([CA.text_block("Otevřeno: %s" % url)], changed=True, kind=name)
            if screenshot_after and self.policy.can_see:
                out.content += self.screenshot_blocks()
            return out
        except CA.StopRequested as e:
            return CA._err(str(e) or CA.STOP_TEXT, kind=name)
        except Exception as e:
            return CA._err("Error: %s" % str(e)[:300], kind=name)


def visual_na_obrazovku(visual, karta):
    """visual_cb Executoru dostává body v okně klona → overlay potřebuje body obrazovky (+ poloha obsahu okna)."""
    if visual is None:
        return None

    def vis(kind, x, y, to=None, direction=None, amount=None, text=None, rect=None):
        try:
            ox, oy, _, _ = karta.obsah()
        except Exception:
            ox = oy = 0.0
        kw = {}
        if to is not None:
            kw["to"] = (float(to[0]) + ox, float(to[1]) + oy)
        if rect is not None:
            kw["rect"] = (float(rect[0]) + ox, float(rect[1]) + oy, float(rect[2]), float(rect[3]))
        if direction is not None:
            kw["direction"] = direction
        if amount is not None:
            kw["amount"] = amount
        if text is not None:
            kw["text"] = text
        return visual(kind, float(x) + ox, float(y) + oy, **kw)
    return vis
