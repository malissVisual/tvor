#!/usr/bin/env python3
"""
desktop_selftest.py – rychlá kontrola ovládání plochy na Macu. NIC NEKLIKÁ A NIC NEPÍŠE.

    .venv/bin/python desktop_selftest.py              # kontrola + zkušební snímek + malý pohyb myší a zpět
    .venv/bin/python desktop_selftest.py --bez-mysi   # totéž bez pohybu myší
    .venv/bin/python desktop_selftest.py --otevrit    # chybí-li oprávnění, ukáže systémový dotaz a otevře
                                                      # příslušné Nastavení systému (jinak se na nic neptá)

Kroky: verze → oprávnění (bez systémových dotazů) → obrazovka a Retina → okna → snímek obrazovky
(tvor-selftest.png, kontrola, že není černý) → přiblížení (tvor-selftest-zoom.png) → rozložení klávesnice
(jen čtení) → pohyb myší o kousek a zpět (jen se Zpřístupněním, bez kliknutí) → hlídač klávesy Esc.
Když by skript spadl (chyba v nativním volání), faulthandler vypíše, ve kterém kroku.
"""
import ctypes
import faulthandler
import os
import platform
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.enable()

import desktop as D  # noqa: E402

PROBLEMS = []


def say(msg=""):
    print(msg, flush=True)


def step(n, title):
    say(f"\n── {n}. {title} " + "─" * max(3, 60 - len(title)))


def ok(msg):
    say("   ✅ " + msg)


def bad(msg, hint=None):
    say("   ❌ " + msg)
    if hint:
        for line in str(hint).split("\n"):
            say("      " + line)
    PROBLEMS.append(msg)


def info(msg):
    say("   • " + msg)


def yes_no(v):
    return {True: "ano", False: "NE", None: "nejde zjistit"}[v]


def image_brightness(m, img):
    """CGImage → (průměr, maximum) jasu na mřížce 16×16 (0–255). Černý snímek = macOS ho zablokoval."""
    n = 16
    buf = ctypes.create_string_buffer(n * n * 4)
    cs = m.cg.CGColorSpaceCreateDeviceRGB()
    ctx = m.cg.CGBitmapContextCreate(ctypes.cast(buf, ctypes.c_void_p), n, n, 8, n * 4, cs, 5)
    try:
        if not ctx:
            return None
        m.cg.CGContextDrawImage(ctx, D.CGRect(0, 0, n, n), img)
        raw = buf.raw
        vals = [max(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 4)]
        return sum(vals) / len(vals), max(vals)
    finally:
        m.release(ctx, cs)


def main():
    args = set(sys.argv[1:])
    say("🕷️  Web Spider – test ovládání plochy (nic nekliká, nic nepíše)")

    step(1, "Verze")
    info(f"Python {platform.python_version()} ({platform.machine()}), {sys.executable}")
    if not D.IS_MAC:
        bad("Tohle není macOS – test ovládání plochy má smysl jen na Macu.")
        return 2
    info(f"macOS {platform.mac_ver()[0]}")
    try:
        import objc  # noqa: F401
        info("pyobjc: " + str(getattr(objc, "__version__", "?")))
    except Exception:
        info("pyobjc chybí (tvor na ploše nepoběží, ovládání plochy ano)")
    try:
        import anthropic
        info("anthropic: " + anthropic.__version__)
    except Exception:
        info("anthropic chybí")
    info("oprávnění macOS patří aplikaci, ze které skript běží: " + D.host_app_name())

    step(2, "Oprávnění macOS (bez systémových dotazů)")
    try:
        st = D.permission_status()
    except Exception as e:
        bad(f"Oprávnění nejde zjistit: {e}")
        st = {}
    screen_ok, ax_ok = st.get("screen"), st.get("accessibility")
    listen = D.listen_access()
    (ok if screen_ok else bad)(f"Záznam obrazovky: {yes_no(screen_ok)}",
                               *(() if screen_ok else (D.permission_text("screen"),)))
    (ok if ax_ok else bad)(f"Zpřístupnění (myš, klávesnice, Esc): {yes_no(ax_ok)}",
                           *(() if ax_ok else (D.permission_text("accessibility"),)))
    info(f"Sledování vstupu: {yes_no(listen)} (stačí Zpřístupnění; nezapnuté nevadí)")
    if "--otevrit" in args and not (screen_ok and ax_ok):
        info("Otevírám Nastavení systému… (po zapnutí Terminál ukonči ⌘Q a spusť test znovu)")
        try:
            D.request_permissions(screen=not screen_ok, control=not ax_ok)
        except Exception as e:
            bad(f"Nastavení nejde otevřít: {e}")

    step(3, "Obrazovka")
    try:
        d = D.get_desktop(own_pids=[os.getpid()])
        w, h = d.screen_size()
        g = D.ScreenGeometry(w, h)
        ok(f"hlavní displej {w:g}×{h:g} bodů → snímek pro Claude {g.api_width}×{g.api_height} px "
           f"(měřítko {g.scale:.3f})")
        x, y = d.cursor_position()
        info(f"kurzor: {x:.0f}, {y:.0f} bodů = {g.to_api(x, y)} px ve snímku")
    except Exception as e:
        bad(f"Obrazovku nejde zjistit: {e}")
        return 1
    m = d.m

    step(4, "Okna a aplikace")
    try:
        wins = d.windows()
        named = sum(1 for x in wins if x["title"])
        ok(f"{len(wins)} oken na obrazovce, čitelné názvy: {named}"
           + ("" if named or not wins else " (bez Záznamu obrazovky je macOS skrývá)"))
        info(f"v popředí: {d.frontmost_app()}")
        info(f"pod kurzorem: {d.app_at(x, y)}")
        if ax_ok:
            el = d.element_at(x, y)
            info("prvek pod kurzorem: " + (", ".join(f"{k}={v!r}" for k, v in (el or {}).items()
                                                      if k in ("role", "title", "description", "pid")) or "—"))
    except Exception as e:
        bad(f"Seznam oken selhal: {e}")

    step(5, "Snímek obrazovky")
    if not screen_ok:
        bad("přeskočeno – chybí Záznam obrazovky")
    else:
        img = None
        try:
            img = d._capture(best=True)
            if img:
                pw = m.cg.CGImageGetWidth(img)
                info(f"nativní rozlišení {pw}×{m.cg.CGImageGetHeight(img)} px = {pw / w:g} px na bod"
                     + (" (Retina)" if pw > w * 1.5 else ""))
                br = image_brightness(m, img)
                if br is not None:
                    if br[1] <= 8:
                        bad("snímek je celý černý – macOS ho zablokoval (Záznam obrazovky zapni a Terminál "
                            "ukonči ⌘Q), nebo je obrazovka zamčená")
                    else:
                        ok(f"snímek není prázdný (průměrný jas {br[0]:.0f}/255)")
            else:
                info("rychlá cesta (CGWindowList) nedala obrázek – použije se záloha `screencapture`")
        except Exception as e:
            info(f"rychlá cesta selhala ({e}) – použije se záloha `screencapture`")
        finally:
            m.release(img)
        try:
            t0 = time.monotonic()
            png = d.screenshot(g.api_width, g.api_height)
            path = os.path.join(HERE, "tvor-selftest.png")
            with open(path, "wb") as f:
                f.write(png)
            ok(f"uloženo {path} ({len(png) // 1024} kB, {time.monotonic() - t0:.2f} s) – otevři ho a zkontroluj, "
               "že jsou vidět okna aplikací")
        except Exception as e:
            bad(f"snímek selhal: {e}")
        try:
            zw, zh = g.fit(300 * g.sx, 200 * g.sy)
            cx, cy = w / 2.0, h / 2.0
            png = d.zoom(cx - 150, cy - 100, cx + 150, cy + 100, zw, zh)
            path = os.path.join(HERE, "tvor-selftest-zoom.png")
            with open(path, "wb") as f:
                f.write(png)
            ok(f"přiblížení středu obrazovky uloženo: {path} ({zw}×{zh} px)")
        except Exception as e:
            bad(f"přiblížení selhalo: {e}")

    step(6, "Rozložení klávesnice (jen čtení)")
    try:
        lay = d._keymap() or {}
        if not lay:
            info("rozložení nejde přečíst – zkratky použijí americké (ANSI) kódy kláves")
        else:
            z = lay.get("z", (None,))[0]
            kind = "QWERTZ (např. česká)" if z == 16 else ("QWERTY" if z == 6 else f"jiné (z = kód {z})")
            ok(f"{kind}; Cmd+Z → kód {z}, Cmd+1 → kód {lay.get('1', ('ANSI 18',))[0]}, "
               f"Cmd+- → kód {lay.get('-', ('ANSI 27',))[0]}")
        info("text tvor píše přes Unicode – diakritika funguje v každém rozložení")
    except Exception as e:
        bad(f"rozložení selhalo: {e}")

    step(7, "Myš (pohyb o kousek a zpět, žádné kliknutí)")
    if "--bez-mysi" in args:
        info("přeskočeno (--bez-mysi)")
    elif not ax_ok:
        bad("přeskočeno – chybí Zpřístupnění")
    else:
        try:
            say("   Za 2 s se kurzor posune o kousek a vrátí. Nehýbej teď myší…")
            time.sleep(2.0)
            x0, y0 = d.cursor_position()
            tx = min(max(x0 + 60, 5.0), w - 5)
            ty = min(max(y0 + 40, 5.0), h - 5)
            if abs(tx - x0) < 30:
                tx = x0 - 60
            d.move(tx, ty)
            time.sleep(0.3)
            x1, y1 = d.cursor_position()
            d.move(x0, y0)
            time.sleep(0.2)
            x2, y2 = d.cursor_position()
            err = max(abs(x1 - tx), abs(y1 - ty))
            if err <= 2:
                ok(f"kurzor dojel přesně na {tx:.0f}, {ty:.0f} a vrátil se na {x2:.0f}, {y2:.0f}")
            else:
                bad(f"kurzor skončil na {x1:.0f}, {y1:.0f} místo {tx:.0f}, {ty:.0f} (odchylka {err:.0f} b.) – "
                    "události myši macOS nepouští (Zpřístupnění vypni a znovu zapni)")
        except Exception as e:
            bad(f"pohyb myší selhal: {e}")

    step(8, "Esc = zastavit tvora (hlídač klávesnice)")
    if not ax_ok:
        bad("přeskočeno – bez Zpřístupnění Esc mimo panel nefunguje (Stop v panelu ano)")
    else:
        try:
            wch = D.EscWatcher(lambda: None)
            started = wch.start(timeout=2.0)
            wch.stop()
            (ok if started else bad)("hlídač Esc běží" if started else
                                     "hlídač Esc nejde spustit – tvora zastavíš tlačítkem Stop v panelu")
        except Exception as e:
            bad(f"hlídač Esc selhal: {e}")

    say("\n" + "═" * 64)
    if PROBLEMS:
        say(f"VÝSLEDEK: {len(PROBLEMS)} problém(y):")
        for p in PROBLEMS:
            say("   – " + p)
        say("Po změně oprávnění ukonči Terminál (⌘Q), otevři ho znovu a spusť test ještě jednou.")
        return 1
    say("VÝSLEDEK: vše v pořádku ✅ – tvor může vidět obrazovku a ovládat myš a klávesnici "
        "(když mu to povolíš v panelu → Nastavení).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
