# -*- coding: utf-8 -*-
"""
zavadec.py – první věc, kterou Tvor.app spustí (Contents/MacOS/Tvor bez argumentů).

Kód v podepsané aplikaci se měnit nesmí (rozbil by se podpis), a Tvor si vedle sebe ukládá nastavení, doupě a
.env.  Proto se kód agenta při každém spuštění zrcadlí do ~/Library/Application Support/Tvor/agent – přepíšou se
jen soubory z aplikace, majitelova data (settings.json, .env, doupe/, logy) zůstávají.  Pak se agent pustí v tomhle
procesu: oprávnění macOS tak dál patří podepsanému Tvorovi.
"""
import os
import runpy
import shutil
import subprocess
import sys

RES = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(RES, "agent")
DATA = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Tvor")
DEST = os.path.join(DATA, "agent")
NIKDY = {".env", "settings.json", "nastaveni.json", "doupe", "profil", ".venv", ".tvor.pid", "__pycache__",
         ".verze.json"}


def _cas(cesta):
    """Čas verze kódu z .verze.json (zapisuje ho sestav.sh i aktualizace.py); 0 = neznámý."""
    try:
        import json
        with open(os.path.join(cesta, ".verze.json"), encoding="utf-8") as f:
            return float(json.load(f).get("cas") or 0)
    except (OSError, ValueError):
        return 0.0


def zrcadli(src, dest):
    """Zkopíruje novější / změněné soubory z aplikace.  Nic nemaže."""
    for koren, slozky, soubory in os.walk(src):
        rel = os.path.relpath(koren, src)
        slozky[:] = [d for d in slozky if d not in NIKDY]
        cil = os.path.join(dest, rel) if rel != "." else dest
        os.makedirs(cil, exist_ok=True)
        for f in soubory:
            if f in NIKDY or f.endswith(".log"):
                continue
            a, b = os.path.join(koren, f), os.path.join(cil, f)
            try:
                sa, sb = os.stat(a), os.stat(b)
                if sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime):
                    continue
            except OSError:
                pass
            shutil.copy2(a, b)


def prohlizec():
    """Chromium pro Playwright (jen poprvé, ~150 MB do ~/Library/Caches/ms-playwright)."""
    znacka = os.path.join(DATA, ".chromium-ok")
    if os.path.exists(znacka):
        return
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "--no-shell", "chromium"],
                       stdout=open(os.path.join(DATA, "instalace.log"), "a"), stderr=subprocess.STDOUT)
    if r.returncode == 0:
        open(znacka, "w").close()


def main():
    os.makedirs(DATA, exist_ok=True)
    # kód z aplikace jen když je novější než ten, na který se Tvor mezitím sám aktualizoval z GitHubu
    if not os.path.isdir(DEST) or _cas(SRC) >= _cas(DEST):
        zrcadli(SRC, DEST)
        if os.path.exists(os.path.join(SRC, ".verze.json")):
            shutil.copy2(os.path.join(SRC, ".verze.json"), os.path.join(DEST, ".verze.json"))
    prohlizec()
    os.environ["TVOR_APP"] = "1"
    os.environ["TVOR_BUNDLE"] = os.path.abspath(os.path.join(RES, "..", ".."))   # …/Tvor.app (restart po aktualizaci)
    os.environ.setdefault("TVOR_DATA", os.path.join(DEST, "doupe"))
    os.chdir(DEST)
    sys.path.insert(0, DEST)
    log = open(os.path.join(DEST, "spider-app.log"), "a", buffering=1)
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    sys.argv = [os.path.join(DEST, "agent.py")]
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    main()
