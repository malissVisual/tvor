"""Kontaktní brána – jediné místo, kudy smí projít skutečný vstup (klik, tažení, skrol) do aplikace.

Pravidlo ze zadání (TVOR-JEDNO-ZADANI.md, oddíl 3): jeden vstup, jeden kontakt, jeden pozorovaný výsledek.

  * Každý úkol běží v GENERACI. Stop/Esc i začátek dalšího úkolu generaci zvednou → všechno, co patří ke staré
    generaci (opožděná odpověď modelu, dobíhající animace, vlákno pomocníka), už žádný vstup nevydá.
  * Každý dotyk má identitu (úkol, generace, krok, pořadí). Stejný kontakt se provede nejvýš jednou.
  * Vstup se vydá jen tehdy, když overlay POTVRDIL dotyk špičky (ack 'tap' / 'start'). Když overlay běží, ale
    potvrzení nepřišlo, vstup se nevydá naslepo (výsledek NEPOTVRZENO). Když overlay vůbec neběží, není co
    synchronizovat – vstup projde (neviditelný režim, např. SPIDER_NO_OVERLAY=1).
  * Těsně před vstupem se zavolá `over()` – kontrola, že cíl je pořád na místě (okno, prvek, souhlas…).
  * U nevratných operací se do deníku zapíše jen minimální necitlivý záznam (id, druh, stav) – nikdy obsah.

Modul je čistý Python bez závislostí – testuje se v tests/test_kontakt.py.
"""
import json
import math
import os
import threading
import time
from dataclasses import dataclass, field

# výsledky jednoho kontaktu
SPLNENO = "splneno"            # vstup vydán (o skutečné změně rozhodne až kontrola výsledku)
ZAMITNUTO = "zamitnuto"        # kontrola před dotykem řekla ne (cíl zmizel, posunul se, chybí souhlas)
PRERUSENO = "preruseno"        # Stop / nová generace / majitel převzal ovládání
NEPOTVRZENO = "nepotvrzeno"    # overlay běží, ale dotyk nepotvrdil → vstup se nevydal
DUPLICITA = "duplicita"        # stejný kontakt už jednou prošel
CHYBA = "chyba"                # vstup sám selhal (výjimka)
NEJASNE = "nejasne"            # vstup vydán, ale změna se neprojevila / nejde ověřit (onUncertain → observe)

POPIS = {SPLNENO: "splněno", ZAMITNUTO: "zamítnuto", PRERUSENO: "přerušeno", CHYBA: "chyba", NEJASNE: "nejasné",
         NEPOTVRZENO: "nepotvrzeno", DUPLICITA: "duplicita"}

_lock = threading.RLock()
_gen = [0]
_task = [""]
_seq = [0]
_hotove = {}                   # klíč kontaktu → výsledek (omezená velikost)
_MAX_HOTOVE = 2000
_stats = {"vydano": 0, "odmitnuto": 0}


def generace():
    return _gen[0]


def nova_generace(task_id=""):
    """Stop/Esc nebo začátek nového úkolu – všechny čekající kontakty staré generace zneplatní."""
    with _lock:
        _gen[0] += 1
        _seq[0] = 0
        if task_id:
            _task[0] = str(task_id)
        return _gen[0]


def platna(gen):
    return gen == _gen[0]


class Kontakt:
    """Identita jednoho dotyku.  gen se zachytí při vzniku – když se mezitím generace změní, kontakt je mrtvý."""
    __slots__ = ("task", "gen", "step", "seq", "druh", "nevratny")

    def __init__(self, druh="click", step="", gen=None, task=None, seq=None, nevratny=False):
        with _lock:
            self.gen = _gen[0] if gen is None else int(gen)
            self.task = _task[0] if task is None else str(task)
            if seq is None:
                _seq[0] += 1
                seq = _seq[0]
            self.seq = int(seq)
        self.step = str(step)
        self.druh = str(druh)
        self.nevratny = bool(nevratny)

    @property
    def klic(self):
        return f"{self.task}/{self.gen}/{self.step}/{self.seq}"

    def __repr__(self):
        return f"Kontakt({self.klic} {self.druh})"


def provest(kontakt, vstup, *, potvrzeno=True, overlay_bezi=True, over=None, stop=None, reraise=False):
    """Projde bránou: vydá `vstup()` právě jednou, nebo vrátí důvod, proč ne.

    potvrzeno   – overlay ohlásil skutečný dotyk špičky (ack); bez overlaye se ignoruje
    overlay_bezi – False = není co kreslit, vstup se nesynchronizuje s animací
    over        – volitelná kontrola těsně před vstupem: vrací True, nebo False / text důvodu
    stop        – volitelná funkce, která vrací True, když je Stop
    reraise     – výjimku ze `vstup()` zapsat jako CHYBA a poslat dál (volající má vlastní obsluhu, např. Stop
                  uprostřed psaní v Executoru); default ji vrátí jako (CHYBA, text)
    Vrací (výsledek, hodnota vstupu nebo důvod)."""
    with _lock:
        k = kontakt.klic
        if k in _hotove:
            _stats["odmitnuto"] += 1
            return DUPLICITA, _hotove[k]
        if not platna(kontakt.gen) or (stop is not None and stop()):
            _hotove[k] = PRERUSENO
            _stats["odmitnuto"] += 1
            return PRERUSENO, "Stop nebo nový úkol – kontakt patří ke staré práci."
        if overlay_bezi and not potvrzeno:
            _hotove[k] = NEPOTVRZENO
            _stats["odmitnuto"] += 1
            return NEPOTVRZENO, "Chapadlo dotyk nepotvrdilo – vstup jsem naslepo nevydal."
        _hotove[k] = "probiha"
        if len(_hotove) > _MAX_HOTOVE:
            for old in list(_hotove)[: _MAX_HOTOVE // 2]:
                _hotove.pop(old, None)
    # kontrola cíle mimo zámek (může chvíli trvat), pak znovu generace
    if over is not None:
        try:
            ok = over()
        except Exception as e:
            ok = f"kontrola cíle selhala: {e}"
        if ok is not True:
            with _lock:
                _hotove[k] = ZAMITNUTO
                _stats["odmitnuto"] += 1
            return ZAMITNUTO, (ok if isinstance(ok, str) else "Cíl už není tam, kde byl – vstup jsem nevydal.")
    with _lock:
        if not platna(kontakt.gen) or (stop is not None and stop()):
            _hotove[k] = PRERUSENO
            _stats["odmitnuto"] += 1
            return PRERUSENO, "Stop během kontroly cíle."
        _hotove[k] = SPLNENO
        _stats["vydano"] += 1
    if kontakt.nevratny:
        denik(kontakt, "zahajeno")
    try:
        return SPLNENO, vstup()
    except Exception as e:
        with _lock:
            _hotove[k] = CHYBA
        if kontakt.nevratny:
            denik(kontakt, "nejasne")
        if reraise:
            raise
        return CHYBA, str(e)[:200]


def statistika():
    with _lock:
        return dict(_stats)


def _reset_pro_testy():
    with _lock:
        _gen[0] = 0
        _seq[0] = 0
        _task[0] = ""
        _hotove.clear()
        _stats.update(vydano=0, odmitnuto=0)


# ---------------------------------------------------------------- krok (data jednoho vstupu, oddíl 3 zadání)
# Známé operace = členy computer-use nástroje.  Vstupní = ty, které na něco sahají (ne pozorování ani pohyb).
OPERACE = ("screenshot", "zoom", "left_click", "right_click", "middle_click", "double_click", "triple_click",
           "left_click_drag", "mouse_move", "left_mouse_down", "left_mouse_up", "cursor_position", "scroll",
           "type", "key", "hold_key", "wait")
POZOROVACI = ("screenshot", "zoom", "cursor_position", "wait", "mouse_move")
VSTUPNI = tuple(o for o in OPERACE if o not in POZOROVACI)
UKAZOVACI = ("left_click", "right_click", "middle_click", "double_click", "triple_click", "left_click_drag",
             "left_mouse_down", "left_mouse_up", "scroll")          # potřebují bod (zadaný, nebo místo kurzoru)
KLAVESOVE = ("type", "key", "hold_key")
SMERY = ("up", "down", "left", "right")


@dataclass
class Povrch:
    """Na co se model díval: aplikace a okno z posledního pozorování + jeho revize (otisk snímku)."""
    app: str = ""
    pid: object = None
    window_id: object = None
    window_title: str = ""
    bounds: object = None
    revision: int = 0
    otisk: object = None          # hash snímku, který model viděl (None = žádné pozorování)
    t: object = None              # čas pozorování (monotonic)


@dataclass
class Cil:
    """Bod kontaktu (px snímku) + volitelně význam prvku ze Zpřístupnění (role, název)."""
    x: object = None
    y: object = None
    id: str = ""
    role: str = ""
    name: str = ""
    kurzor: bool = False          # bod = místo kurzoru (model souřadnice nezadal)


@dataclass
class Krok:
    """Jeden krok = jeden vstup.  Tvar odpovídá JSON příkladu v zadání (taskId, stepId, generation, surface,
    target, action, arguments, precondition, expected, onUncertain)."""
    action: str
    arguments: dict = field(default_factory=dict)
    target: object = None         # Cil | None
    surface: Povrch = field(default_factory=Povrch)
    task: str = ""
    step: str = ""
    generation: object = None
    precondition: dict = field(default_factory=dict)
    expected: dict = field(default_factory=dict)
    on_uncertain: str = "observe"

    def over(self, screen=None):
        """Kontrola před čímkoli dalším → None (v pořádku) nebo český důvod odmítnutí.
        screen = (šířka, výška) v px snímku – bod mimo obrazovku je neplatný argument."""
        return over_krok(self, screen)

    def kontakt(self, nevratny=False):
        return Kontakt(self.action, step=self.step, gen=self.generation, task=self.task or None,
                       nevratny=nevratny)

    def to_dict(self, citlive=False):
        """JSON tvar ze zadání.  Bez citlive=True se obsah psaného textu (a očekávaná hodnota pole) nahradí
        délkou – do diagnostických protokolů obsah polí nepatří."""
        args = dict(self.arguments or {})
        exp = dict(self.expected or {})
        if not citlive:
            if self.action == "type" and "text" in args:
                args["text"] = "<%d znaků>" % len(str(args["text"]))
            for k in ("value", "text"):
                if k in exp:
                    exp[k] = "<%d znaků>" % len(str(exp[k]))
        t = self.target
        sf = self.surface or Povrch()
        return {"taskId": self.task, "stepId": self.step, "generation": self.generation,
                "surface": {"app": sf.app, "pid": sf.pid, "windowId": sf.window_id, "revision": sf.revision},
                "target": None if t is None else {"id": t.id, "role": t.role, "name": t.name,
                                                  "point": [t.x, t.y], "cursor": t.kurzor},
                "action": self.action, "arguments": args, "precondition": dict(self.precondition or {}),
                "expected": exp, "onUncertain": self.on_uncertain}


def _cislo(v, co, lo=None, hi=None, cele=False):
    """→ (float, None) nebo (None, důvod).  NaN, nekonečno, bool a nečísla jsou neplatné."""
    if isinstance(v, bool):
        return None, "%s musí být číslo, ne %r." % (co, v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None, "%s musí být číslo (dostal jsem %r)." % (co, v)
    if not math.isfinite(f):
        return None, "%s není konečné číslo (%r)." % (co, v)
    if cele and f != int(f):
        return None, "%s musí být celé číslo (%r)." % (co, v)
    if (lo is not None and f < lo) or (hi is not None and f > hi):
        return None, "%s = %r je mimo rozsah %s–%s." % (co, v, lo, hi)
    return f, None


def _bod(v, co, screen):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return "%s musí být [x, y] (dostal jsem %r)." % (co, v)
    xy = []
    for c, osa in zip(v, "xy"):
        f, chyba = _cislo(c, "%s.%s" % (co, osa))
        if chyba:
            return chyba
        xy.append(f)
    if screen:
        w, h = screen
        if not (0 <= xy[0] <= w and 0 <= xy[1] <= h):
            return "%s [%s, %s] je mimo obrazovku (0–%d, 0–%d)." % (co, v[0], v[1], int(w) - 1, int(h) - 1)
    return None


def over_krok(krok, screen=None):
    """Odmítni neznámou operaci, chybějící cíl a neplatné argumenty (oddíl 3) → None | důvod."""
    a = krok.action
    if a not in OPERACE:
        return "neznámá operace „%s“" % str(a)[:40]
    args = krok.arguments if isinstance(krok.arguments, dict) else None
    if args is None:
        return "argumenty musí být objekt"
    if a == "left_click_drag":
        for k in ("start_coordinate", "coordinate"):
            if args.get(k) is None:
                return "chybí cíl: tažení potřebuje %s" % k
    if a == "mouse_move" and args.get("coordinate") is None:
        return "chybí cíl: mouse_move potřebuje coordinate"
    for k in ("start_coordinate", "coordinate"):
        if args.get(k) is not None:
            chyba = _bod(args[k], k, screen)
            if chyba:
                return "neplatný argument: " + chyba
    if a in UKAZOVACI:
        t = krok.target
        ok = t is not None and (t.kurzor or (t.x is not None and t.y is not None))
        if ok and not t.kurzor:
            ok = _cislo(t.x, "x")[1] is None and _cislo(t.y, "y")[1] is None
        if not ok:
            return "chybí cíl: není známý bod kontaktu (souřadnice ani poloha kurzoru)"
        if args.get("text") is not None and not isinstance(args.get("text"), str):
            return "neplatný argument: text (modifikátory) musí být řetězec"
    if a in KLAVESOVE:
        txt = args.get("text")
        if txt is None or str(txt) == "":
            return "neplatný argument: %s potřebuje neprázdný text" % a
        if a != "type" and not str(txt).strip():
            return "neplatný argument: %s potřebuje název klávesy" % a
    if a == "scroll":
        if args.get("scroll_direction") not in SMERY:
            return "neplatný argument: scroll_direction musí být up/down/left/right"
        if args.get("scroll_amount") is not None:
            chyba = _cislo(args["scroll_amount"], "scroll_amount", 0, 100, cele=True)[1]
            if chyba:
                return "neplatný argument: " + chyba
    if a == "key" and args.get("repeat") is not None:
        chyba = _cislo(args["repeat"], "repeat", 1, 100, cele=True)[1]
        if chyba:
            return "neplatný argument: " + chyba
    if a in ("hold_key", "wait") and args.get("duration") is not None:
        chyba = _cislo(args["duration"], "duration", 0, 300)[1]
        if chyba:
            return "neplatný argument: " + chyba
    if a == "zoom":
        r = args.get("region")
        if not isinstance(r, (list, tuple)) or len(r) != 4:
            return "neplatný argument: region musí být [x0, y0, x1, y1]"
        for i, c in enumerate(r):
            chyba = _cislo(c, "region[%d]" % i)[1]
            if chyba:
                return "neplatný argument: " + chyba
    return None


def provest_krok(krok, vstup, *, screen=None, **kw):
    """Krok přes bránu: nejdřív over_krok (neplatný krok → ZAMITNUTO bez vstupu), pak provest()."""
    duvod = over_krok(krok, screen)
    if duvod:
        with _lock:
            _stats["odmitnuto"] += 1
        return ZAMITNUTO, duvod
    return provest(krok.kontakt(), vstup, **kw)


# ---------------------------------------------------------------- deník nevratných operací
def _denik_cesta():
    return os.environ.get("TVOR_DENIK") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                         "denik-kontaktu.jsonl")


def denik(kontakt, stav):
    """Minimální necitlivý záznam: id kontaktu, druh, stav, čas. Žádný text, adresát ani souřadnice."""
    try:
        with open(_denik_cesta(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"k": kontakt.klic, "druh": kontakt.druh, "stav": stav,
                                "t": round(time.time(), 1)}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def nedoresene(cesta=None):
    """Nevratné operace, které byly zahájené, ale nikdy ověřené (po pádu) – před dalším krokem zjistit skutečný
    stav, NEopakovat naslepo."""
    stav = {}
    try:
        with open(cesta or _denik_cesta(), encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    stav[d["k"]] = d
                except (ValueError, KeyError):
                    continue
    except OSError:
        return []
    return [d for d in stav.values() if d.get("stav") in ("zahajeno", "nejasne")]


def overeno(kontakt, ok=True):
    """Po kontrole výsledku nevratné operace: uzavřít záznam v deníku."""
    if kontakt.nevratny:
        denik(kontakt, "overeno" if ok else "neovereno")
