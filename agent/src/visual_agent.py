#!/usr/bin/env python3
"""
visual_agent.py - vizuální vrstva Tvora: na obrazovce je vidět, co agent právě dělá.

Všechno kreslí Tvorův overlay (agent/overlay.py): průhledná vrstva přes celou obrazovku, kterou myš
prochází skrz. Modul umí
  * zvýraznit oblast svítícím rámečkem              focus_area(x, y, w, h)
  * ukázat, že oblast čte (rámeček + nálada + text)  read_area(x, y, w, h)
  * ukázat chapadlem na místo, kam se bude klikat    point(x, y, on_tap=None)
  * dojít tvorem k místu                             walk_to(x, y)
  * napsat krátkou zprávu do bubliny u tvora        message(text)
  * nastavit náladu (happy, confused, focused…)      mood(name)

Modul sám NIKDY neklikne, nepíše ani nehýbe skutečnou myší (žádné pyautogui). Skutečnou akci dělá
volající - v Tvorovi computer_agent.Executor přes pravidla z permissions.Policy - a to v okamžiku, kdy
chapadlo ťukne: point(x, y, on_tap=...). Bez on_tap je point() jen ukázání.

Souřadnice jsou body obrazovky s počátkem vlevo nahoře (stejně jako overlay a desktop.py).

Napojení na běžícího agenta (agent.Overlay už overlay spustil, má stejné metody jako OverlayProcess):
    import visual_agent as VA
    vis = VA.Visual(spider.overlay)
    vis.focus_area(x, y, w, h)
    vis.point(x, y, on_tap=lambda: desktop.click(x, y))

Samostatně - vlastní overlay bez panelu, jen ukázka, nic nekliká:
    python agent/src/visual_agent.py [--kola 3]

Bez overlaye (jiný systém než macOS, chybí PyObjC) se všechno jen vypíše do terminálu a on_tap se
zavolá hned: chybějící vizuál nikdy nezablokuje akci.

.env (volitelné): COLOR_HIGHLIGHT = barva rámečku (cyan, zelena, bila, cervena, zluta, fialova, oranzova,
modra nebo #rrggbb). Bez ní má rámeček barvu tvora podle skinu.
"""
import argparse
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import threading
import time

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERLAY_PY = os.path.join(AGENT_DIR, "overlay.py")
DEFAULT_SCREEN = (1440.0, 900.0)

COLORS = {
    "cyan": (0.0, 0.9, 1.0), "tyrkysova": (0.0, 0.9, 1.0),
    "green": (0.45, 1.0, 0.62), "zelena": (0.45, 1.0, 0.62),
    "white": (1.0, 1.0, 1.0), "bila": (1.0, 1.0, 1.0),
    "red": (1.0, 0.32, 0.32), "cervena": (1.0, 0.32, 0.32),
    "yellow": (1.0, 0.88, 0.25), "zluta": (1.0, 0.88, 0.25),
    "magenta": (1.0, 0.4, 0.9), "fialova": (0.75, 0.45, 1.0),
    "orange": (1.0, 0.62, 0.2), "oranzova": (1.0, 0.62, 0.2),
    "blue": (0.35, 0.6, 1.0), "modra": (0.35, 0.6, 1.0),
}


def parse_color(value):
    """Jméno barvy, '#rrggbb' nebo (r, g, b) v 0..1 -> (r, g, b); prázdné / neznámé -> None (barva tvora)."""
    if value is None:
        return None
    if isinstance(value, (tuple, list)):
        try:
            rgb = tuple(min(1.0, max(0.0, float(v))) for v in value)
        except (TypeError, ValueError):
            return None
        return rgb if len(rgb) == 3 else None
    v = str(value).strip().lower()
    if not v:
        return None
    if v in COLORS:
        return COLORS[v]
    h = v[1:] if v.startswith("#") else v
    if len(h) == 6:
        try:
            return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            return None
    return None


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# ====================================================================== overlay
class OverlayProcess:
    """Vlastní proces overlay.py --no-panel pro samostatné použití (bez agent.py). Mluví stejným protokolem
    jako agent.Overlay (povely na stdin, potvrzení ze stdout, viz SPEC.md) a má ty metody, které Visual
    potřebuje: on, screen, send, walk, click, say, mood, close."""
    T_READY, T_WALK, T_CLICK = 15.0, 6.0, 5.0
    FINAL = ("error", "dropped", "cancelled")   # overlay akci nedokončí - nečekat dál

    def __init__(self, cmd=None):
        self.proc = None
        self.ready = False
        self.screen = None
        self._dead = False
        self._acks = {}
        self._ids = 0
        self._cond = threading.Condition()
        self._wlock = threading.Lock()
        if cmd is None:
            cmd = self.default_cmd()
        if cmd:
            self._spawn(cmd)

    @staticmethod
    def default_cmd():
        """overlay.py jen na macOS s PyObjC; SPIDER_OVERLAY_CMD ho nahradí (stejně jako v agent.py)."""
        if os.getenv("SPIDER_OVERLAY_CMD"):
            return shlex.split(os.environ["SPIDER_OVERLAY_CMD"])
        if sys.platform != "darwin" or not os.path.exists(OVERLAY_PY):
            return None
        if importlib.util.find_spec("AppKit") is None:
            return None
        return [sys.executable, OVERLAY_PY, "--no-panel"]

    def _spawn(self, cmd):
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                         encoding="utf-8", errors="replace", bufsize=1)
        except OSError as e:
            print(f"[Vizuál] Overlay se nepodařilo spustit: {e}")
            self.proc = None
            return
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(m, dict):
                    continue
                with self._cond:
                    if "ready" in m:
                        self.ready = bool(m.get("ready"))
                        scr = m.get("screen")
                        if isinstance(scr, (list, tuple)) and len(scr) >= 2:
                            self.screen = (float(scr[0]), float(scr[1]))
                    elif "ack" in m:
                        self._acks.setdefault(str(m["ack"]), {})[str(m.get("event"))] = m
                    self._cond.notify_all()
        except Exception:
            pass
        finally:
            with self._cond:
                self._dead = True
                self._cond.notify_all()

    def wait_ready(self, timeout=None):
        """Počká na {"ready":true}. False = overlay neběží (a proces je uklizený)."""
        if self.proc is None:
            return False
        with self._cond:
            self._cond.wait_for(lambda: self.ready or self._dead or self.proc.poll() is not None,
                                self.T_READY if timeout is None else timeout)
        if not self.on:
            self.close()
            return False
        return True

    @property
    def on(self):
        return self.proc is not None and self.ready and not self._dead and self.proc.poll() is None

    def send(self, cmd, ack=False, **kw):
        """Pošle povel; vrátí id (povel s potvrzením), True, nebo None, když overlay neběží."""
        if not self.on:
            return None
        m = {"cmd": cmd}
        i = None
        with self._wlock:
            if ack:
                self._ids += 1
                i = self._ids
                m["id"] = i
            m.update({k: v for k, v in kw.items() if v is not None})
            try:
                self.proc.stdin.write(json.dumps(m, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                with self._cond:
                    self._dead = True
                    self._cond.notify_all()
                return None
        return i if ack else True

    def _wait(self, i, event, timeout):
        key = str(i)

        def got():
            a = self._acks.get(key, {})
            return event in a or any(f in a for f in self.FINAL)
        with self._cond:
            self._cond.wait_for(lambda: got() or self._dead, max(0.0, timeout))
            return self._acks.get(key, {}).get(event)

    def _drop(self, i):
        with self._cond:
            self._acks.pop(str(i), None)

    def walk(self, x, y):
        i = self.send("walk", ack=True, x=round(x, 1), y=round(y, 1))
        if i is None:
            return False
        ok = self._wait(i, "done", self.T_WALK) is not None
        self._drop(i)
        return ok

    def click(self, x, y, on_tap=None):
        """Chapadlo ťukne do (x, y); on_tap() se zavolá v okamžiku dotyku (nebo po timeoutu) - vždy."""
        i = self.send("click", ack=True, x=round(x, 1), y=round(y, 1))
        t0 = time.monotonic()
        if i is not None:
            self._wait(i, "tap", self.T_CLICK)
        try:
            return on_tap() if on_tap else None
        finally:
            if i is not None:
                self._wait(i, "done", max(0.5, self.T_CLICK - (time.monotonic() - t0)))
                self._drop(i)

    def say(self, text, for_=None):
        self.send("say", text=str(text)[:200], **({"for": for_} if for_ else {}))

    def mood(self, mood):
        self.send("mood", mood=mood)

    def close(self):
        p = self.proc
        if p is None:
            return
        self.proc = None
        try:
            if p.poll() is None:
                try:
                    with self._wlock:
                        p.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                        p.stdin.flush()
                except (OSError, ValueError):
                    pass
            try:
                p.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                p.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    p.kill()
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


# ======================================================================= vizuál
class Visual:
    """Co agent dělá, ukáže tvor na obrazovce. overlay = agent.Overlay, OverlayProcess, nebo None (jen výpis).
    stop = threading.Event kill switche (Stop / Esc): po něm se on_tap už nezavolá."""

    def __init__(self, overlay=None, color=None, stop=None, log=print):
        self._ov = overlay
        self.rgb = parse_color(color if color is not None else os.getenv("COLOR_HIGHLIGHT"))
        self.stop = stop
        self._log_cb = log

    # ---------- stav ----------
    @property
    def on(self):
        ov = self._ov
        return bool(ov is not None and getattr(ov, "on", False))

    @property
    def screen(self):
        scr = getattr(self._ov, "screen", None) if self._ov is not None else None
        return tuple(scr) if scr else DEFAULT_SCREEN

    @property
    def stopped(self):
        return bool(self.stop is not None and self.stop.is_set())

    def _log(self, text):
        if self._log_cb:
            self._log_cb(f"[Vizuál] {text}")

    def _pt(self, x, y):
        sw, sh = self.screen
        return _clamp(float(x), 0.0, sw), _clamp(float(y), 0.0, sh)

    # ---------- povely ----------
    def focus_area(self, x, y, w, h, duration=None, color=None):
        """Svítící rámeček kolem oblasti (výchozí 1,6 s). Vrací True, když ho overlay kreslí."""
        x, y, w, h = float(x), float(y), float(w), float(h)
        self._log(f"Zvýrazňuji oblast {x:.0f}, {y:.0f} ({w:.0f}×{h:.0f})")
        if not self.on:
            return False
        rgb = parse_color(color) if color is not None else self.rgb
        kw = {"x": round(x, 1), "y": round(y, 1), "w": round(w, 1), "h": round(h, 1)}
        if duration:
            kw["for"] = round(float(duration), 2)
        if rgb:
            kw["rgb"] = [round(c, 3) for c in rgb]
        return bool(self._ov.send("highlight", **kw))

    def clear(self):
        """Zhasne všechny rámečky."""
        if self.on:
            self._ov.send("highlight", clear=True)

    def read_area(self, x, y, w, h, label="Čtu…", duration=2.5):
        """Tvor se soustředí na oblast: rámeček, nálada 'focused' a krátký text v bublině."""
        self.focus_area(x, y, w, h, duration=duration)
        self.mood("focused")
        if label:
            self.message(label, duration)

    def point(self, x, y, on_tap=None):
        """Chapadlo ťukne do (x, y). Skutečný klik udělá jen on_tap volajícího, v okamžiku dotyku (bez
        overlaye hned, po Stop nikdy). Vrací, co vrátil on_tap."""
        x, y = self._pt(x, y)
        self._log(f"Ukazuji na {x:.0f}, {y:.0f}" + ("" if on_tap else " (bez kliknutí)"))

        def tap():
            if on_tap is None or self.stopped:
                return None
            return on_tap()
        if self.on:
            return self._ov.click(x, y, on_tap=tap)
        return tap()

    def walk_to(self, x, y):
        """Tvor dojde k (x, y). True = došel (nebo overlay neběží a není kam chodit)."""
        x, y = self._pt(x, y)
        if not self.on:
            return True
        return bool(self._ov.walk(x, y))

    def message(self, text, duration=3.0):
        """Krátká zpráva v bublině u tvora (max. 200 znaků)."""
        text = " ".join(str(text or "").split())
        if not text:
            return
        self._log(text)
        if self.on:
            self._ov.say(text[:200], for_=duration)

    def mood(self, name):
        """happy | confused | focused | neutral"""
        if self.on:
            self._ov.mood(name)

    def switch_to(self, window_name):
        """Ohlásí přepnutí na okno. Samotné přepnutí dělá agent (open_app přes Policy)."""
        self.message(f"Přepínám na {window_name}…", 2.0)


# ============================================== funkce se jmény z první verze
_default = None


def connect(overlay=None, **kw):
    """Výchozí Visual pro funkce níže (overlay = agent.Overlay / OverlayProcess / None)."""
    global _default
    _default = Visual(overlay, **kw)
    return _default


def _vis():
    return _default if _default is not None else connect()


def visualize_focus_area(x, y, width, height, color=None, duration=None):
    return _vis().focus_area(x, y, width, height, duration=duration, color=color)


def execute_interaction_point(x, y, on_tap=None):
    """Jen ukáže chapadlem; kliknout musí on_tap volajícího."""
    return _vis().point(x, y, on_tap=on_tap)


def analyze_text_region(x, y, width, height, label="Čtu text…"):
    return _vis().read_area(x, y, width, height, label=label)


def switch_context_window(window_name):
    return _vis().switch_to(window_name)


def display_feedback_message(message, duration=3.0):
    return _vis().message(message, duration)


# ========================================================================= demo
def demo(rounds=1, overlay=None, pause=0.6, log=print):
    """Ukázka všeho, co modul umí, uprostřed obrazovky. Nic neklikne, nepíše ani nehýbe myší.
    overlay=None spustí vlastní overlay.py --no-panel (a na konci ho zavře)."""
    own = overlay is None
    ov = OverlayProcess() if own else overlay
    if own and not ov.wait_ready():
        if log:
            log("[Vizuál] Overlay neběží (jen macOS s PyObjC) - ukázka se jen vypíše.")
        ov = None
    vis = Visual(ov, log=log)
    sw, sh = vis.screen
    try:
        vis.message("Ukážu, co umím. Nic nekliknu.", 3.0)
        time.sleep(pause * 2)
        for k in range(max(1, int(rounds))):
            dx = (k % 3) * sw * 0.04
            boxes = [(sw * 0.16 + dx, sh * 0.20, sw * 0.28, sh * 0.14, "Čtu nadpis…"),
                     (sw * 0.54 - dx, sh * 0.30, sw * 0.26, sh * 0.22, "Prohlížím obrázek…"),
                     (sw * 0.28 + dx, sh * 0.58, sw * 0.36, sh * 0.12, "Hledám tlačítko…")]
            for (x, y, w, h, label) in boxes:
                if vis.stopped:
                    return
                vis.walk_to(x + w / 2, min(sh - 60, y + h + 90))
                vis.read_area(x, y, w, h, label, duration=2.5)
                time.sleep(pause * 2)
                vis.point(x + w / 2, y + h / 2)            # bez on_tap: jen ukáže, neklikne
                time.sleep(pause)
            vis.switch_to("Finder")
            time.sleep(pause)
        vis.mood("happy")
        vis.message("Hotovo ✓", 2.5)
        time.sleep(pause * 4)
    except KeyboardInterrupt:
        if log:
            log("[Vizuál] Ukončuji…")
    finally:
        if own and ov is not None:
            ov.close()


def main_visual_loop(rounds=1):
    """Kompatibilní název z první verze: spustí ukázku (konečnou, bez klikání)."""
    demo(rounds=rounds)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ukázka vizuální vrstvy Tvora (nic nekliká).")
    ap.add_argument("--kola", type=int, default=1, help="kolikrát ukázku zopakovat (výchozí 1)")
    ap.add_argument("--demo", action="store_true", help="(výchozí) spustit ukázku")
    a = ap.parse_args(argv)
    demo(rounds=a.kola)


if __name__ == "__main__":
    main()
