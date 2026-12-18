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
import os
import threading
import time

# výsledky jednoho kontaktu
SPLNENO = "splneno"            # vstup vydán (o skutečné změně rozhodne až kontrola výsledku)
ZAMITNUTO = "zamitnuto"        # kontrola před dotykem řekla ne (cíl zmizel, posunul se, chybí souhlas)
PRERUSENO = "preruseno"        # Stop / nová generace / majitel převzal ovládání
NEPOTVRZENO = "nepotvrzeno"    # overlay běží, ale dotyk nepotvrdil → vstup se nevydal
DUPLICITA = "duplicita"        # stejný kontakt už jednou prošel
CHYBA = "chyba"                # vstup sám selhal (výjimka)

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


def provest(kontakt, vstup, *, potvrzeno=True, overlay_bezi=True, over=None, stop=None):
    """Projde bránou: vydá `vstup()` právě jednou, nebo vrátí důvod, proč ne.

    potvrzeno   – overlay ohlásil skutečný dotyk špičky (ack); bez overlaye se ignoruje
    overlay_bezi – False = není co kreslit, vstup se nesynchronizuje s animací
    over        – volitelná kontrola těsně před vstupem: vrací True, nebo False / text důvodu
    stop        – volitelná funkce, která vrací True, když je Stop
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
