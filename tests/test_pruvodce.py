"""Průvodce prvním spuštěním: detekce, kroky, LaunchAgent, uložený stav a karta v doupěti.
Spuštění:  python tests/test_pruvodce.py agent"""
import os
import plistlib
import sys
import tempfile
from types import SimpleNamespace as NS

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
tmp = tempfile.mkdtemp()
os.environ["TVOR_DATA"] = tmp
import pruvodce as PV  # noqa: E402

ok = 0


def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1


# --- verdikt Automatizace
check(PV.automatizace_verdikt(True, "") is True, "povoleno")
check(PV.automatizace_verdikt(False, "execution error: Not authorized to send Apple events to Safari. (-1743)") is False,
      "zamítnuto -1743")
check(PV.automatizace_verdikt(False, "Application isn't running (-600)") is None, "nevím")


def fake_run(vysledky):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[-1])
        ok_, err = vysledky.pop(0)
        return NS(returncode=0 if ok_ else 1, stderr=err, stdout="")
    return run, calls


run, calls = fake_run([(True, ""), (True, ""), (True, "")])
check(PV.automatizace(vyzvat=True, run=run, je_chrome=True) is True, "vše povoleno")
check(len(calls) == 3 and "is running" not in calls[1], "vyzvat posílá příkaz rovnou")
run, calls = fake_run([(True, ""), (True, "")])
check(PV.automatizace(run=run, je_chrome=False) is True and len(calls) == 2, "bez Chromu jen 2 aplikace")
check("is running" in calls[1], "bez vyzvat se Safari nespouští")
run, _ = fake_run([(True, ""), (False, "(-1743)")])
check(PV.automatizace(run=run, je_chrome=False) is False, "jedna zamítnutá = chybí")

# --- Plný přístup k disku


def opener_err(err):
    def o(p, mode):
        raise err
    return o


check(PV.plny_disk(home=tmp, opener=opener_err(PermissionError())) is False, "FDA chybí")
check(PV.plny_disk(home=tmp, opener=opener_err(FileNotFoundError())) is None, "FDA nejde poznat")


class F:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n):
        return b"x"


check(PV.plny_disk(home=tmp, opener=lambda p, m: F()) is True, "FDA je")

# --- kroky
det = {"accessibility": True, "screen": False, "automation": None, "disk": False, "chrome": False,
       "ma_chrome": True, "ucty": None, "login": False, "awake": True}
k = PV.stav(det)
check([x["id"] for x in k][:3] == ["accessibility", "screen", "automation"], "pořadí kroků")
check(PV.zbyva(k) == ["screen"], "zbývá jen nutný nehotový krok")
k2 = PV.stav(dict(det, ma_chrome=False))
check("chrome" not in [x["id"] for x in k2], "bez Chromu krok Chrome není")
PV.preskoc("disk")
k3 = PV.stav(det)
check([x for x in k3 if x["id"] == "disk"][0]["preskoceno"], "přeskočený krok")
check(PV.pocet_hotovych(k3)[0] == 3, "hotové = accessibility, awake, přeskočený disk")

# --- uložený stav
check(not PV.hotovo(), "napoprvé neproběhl")
PV.oznac_hotovo()
check(PV.hotovo(), "po dokončení proběhl")
PV.zapomen()
check(not PV.hotovo(), "příkaz průvodce ho vrátí")

# --- spuštění s Macem
PV.zapni_po_prihlaseni(True, home=tmp, app="/Applications/Tvor.app")
p = PV.agent_plist_cesta(tmp)
with open(p, "rb") as f:
    pl = plistlib.load(f)
check(pl["Label"] == "cz.tvor.agent" and pl["RunAtLoad"] and pl["ProgramArguments"][-1] == "/Applications/Tvor.app",
      "LaunchAgent otevře Tvor.app")
check(PV.po_prihlaseni(tmp), "zapnuto")
PV.zapni_po_prihlaseni(False, home=tmp)
check(not PV.po_prihlaseni(tmp), "vypnuto")

# --- otevření panelu
seen = []
check(PV.otevri("screen", run=lambda c, **kw: seen.append(c) or NS(returncode=0)), "panel se otevře")
check(seen[0][-1].endswith("Privacy_ScreenCapture"), "správný panel")
check(not PV.otevri("nic", run=lambda c, **kw: NS(returncode=0)), "neznámý krok")

# --- karta v doupěti (WebKit ~ Chromium)
try:
    from playwright.sync_api import sync_playwright
    import den_ui
except Exception as e:                                   # bez Playwrightu se karta netestuje
    print("(karta v doupěti netestována: %s)" % e)
else:
    exe = "/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None
    with sync_playwright() as pw:
        try:
            br = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        except Exception as e:
            print("(karta v doupěti netestována: %s)" % str(e)[:120])
            br = None
        if br is not None:
            pg = br.new_page()
            pg.set_content(den_ui.DEN_HTML)
            pg.evaluate("m => window.den.handle(m)", {"cmd": "setup", "kroky": k, "note": None})
            check(pg.locator(".pv").count() == 1, "průvodce je vidět")
            check(pg.locator(".pv-k").count() == len(k), "všechny kroky")
            check(not pg.locator(".pv-go").is_disabled(), "průvodce nikdy neblokuje – jde pokračovat i bez kroků")
            check("Pokračovat" in pg.locator(".pv-go").inner_text(), "tlačítko Pokračovat")
            check("Nastavit Mac" in pg.locator(".pv-s").inner_text(), "odkaz na pozdější nastavení")
            check(pg.locator(".pv-k.cur .pv-n").inner_text().startswith("Záznam obrazovky"), "aktuální krok")
            pg.locator(".pv-k.cur .pv-b").first.click()
            out = pg.evaluate("window.__denOut")
            check({"setup": {"action": "krok", "krok": "screen"}} in out, "klik pošle krok")
            hot = [dict(x, hotovo=True) for x in k]
            pg.evaluate("m => window.den.handle(m)", {"cmd": "setup", "kroky": hot})
            check(not pg.locator(".pv-go").is_disabled(), "vše hotovo → Hotovo jde")
            pg.locator(".pv-go").click()
            check(pg.locator(".pv").count() == 0, "Hotovo průvodce zavře hned")
            check({"setup": {"action": "hotovo"}} in pg.evaluate("window.__denOut"), "Hotovo odejde")
            pg.locator('[data-link="pruvodce"]').dispatch_event('click')
            check({"task": "průvodce"} in pg.evaluate("window.__denOut"), "Nastavení → Nastavit Mac vrátí průvodce")
            br.close()

print("OK – průvodce: %d kontrol" % ok)
