# -*- coding: utf-8 -*-
"""
aktualizace.py – Tvor se aktualizuje sám z GitHubu (bez Terminálu, bez klikání).

Jak:
  * Jednou za KAZDYCH_MIN minut (a chvíli po startu) se zeptá GitHubu na nejnovější commit své větve.
  * Je-li novější a Tvor zrovna nic nedělá a majitel nesahá na Mac, stáhne ho:
      - git klon (Pavlův ~/tvor):      git fetch + git merge --ff-only  (lokální úpravy nikdy nepřepíše)
      - aplikace z DMG (bez .git):     stáhne archiv větve a přepíše jen kód v ~/Library/Application Support/Tvor
  * Pak se Tvor sám restartuje (bez nabídky úklidu) – start.sh mezitím doinstaluje nové knihovny.

Vypnutí: v Doupěti → Nastavení → Pokročilé → „Aktualizovat se sám“, nebo TVOR_AKTUALIZACE=0.
Větev: "aktualizace_vetev" v nastaveni.json, jinak větev git klonu, jinak VYCHOZI_VETEV.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request

REPO = "malissVisual/tvor"
VYCHOZI_VETEV = "claude/project-thread-b122tf"      # společná verze, ze které Tvor na Macu běží
KAZDYCH_MIN = 30
PO_STARTU_S = 120
KLID_S = 60.0                                       # majitel nesahá na Mac aspoň minutu

HERE = os.path.dirname(os.path.abspath(__file__))  # …/agent
KOREN = os.path.dirname(HERE)                      # …/tvor (git klon) nebo Application Support/Tvor
VERZE_SOUBOR = os.path.join(HERE, ".verze.json")
LOG = os.path.join(HERE, "aktualizace.log")
NIKDY = {".env", "settings.json", "nastaveni.json", "doupe", "profil", ".venv", ".tvor.pid", "__pycache__",
         ".autostart", ".verze.json"}

PRCHAVE = ("agent/.tvor.pid",)

_stav = {"dalsi": time.time() + PO_STARTU_S, "nova": None}


def log(*a):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError:
        pass


def _nastaveni():
    try:
        with open(os.path.join(HERE, "nastaveni.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def zapnuto():
    if str(os.getenv("TVOR_AKTUALIZACE", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    return bool(_nastaveni().get("aktualizace", True))


def je_git():
    return os.path.isdir(os.path.join(KOREN, ".git"))


def _git(*args, timeout=60):
    return subprocess.run(["git", "-C", KOREN] + list(args), capture_output=True, text=True, timeout=timeout)


def vetev():
    v = str(_nastaveni().get("aktualizace_vetev") or "").strip()
    if v:
        return v
    if je_git():
        r = _git("rev-parse", "--abbrev-ref", "HEAD")
        if r.returncode == 0 and r.stdout.strip() not in ("", "HEAD"):
            return r.stdout.strip()
    try:
        with open(VERZE_SOUBOR, encoding="utf-8") as f:
            v = str(json.load(f).get("vetev") or "").strip()
        if v and v != "HEAD":
            return v
    except (OSError, ValueError):
        pass
    return VYCHOZI_VETEV


def mistni_sha():
    if je_git():
        r = _git("rev-parse", "HEAD")
        return r.stdout.strip() if r.returncode == 0 else ""
    try:
        with open(VERZE_SOUBOR, encoding="utf-8") as f:
            return str(json.load(f).get("sha") or "")
    except (OSError, ValueError):
        return ""


def _get(url, accept="application/vnd.github+json", timeout=20):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "tvor-aktualizace"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def nejnovejsi_sha(v=None):
    """Poslední commit větve na GitHubu (veřejné API, bez přihlášení)."""
    v = v or vetev()
    url = "https://api.github.com/repos/%s/commits/%s" % (REPO, urllib.request.quote(v, safe=""))
    return _get(url, accept="application/vnd.github.sha").decode().strip()


def je_novejsi(remote, local):
    """True, když remote není předek local (tj. na GitHubu je něco, co tu ještě není)."""
    if not remote or remote == local:
        return False
    if je_git():
        if _git("cat-file", "-e", remote + "^{commit}").returncode == 0:
            return _git("merge-base", "--is-ancestor", remote, "HEAD").returncode != 0
    return True


def zkontroluj():
    """→ sha nové verze, nebo None."""
    try:
        remote = nejnovejsi_sha()
    except Exception as e:
        log("kontrola selhala:", repr(e)[:200])
        return None
    return remote if je_novejsi(remote, mistni_sha()) else None


def stahni_git(sha):
    v = vetev()
    r = _git("fetch", "--quiet", "origin", v, timeout=180)
    if r.returncode != 0:
        log("git fetch selhal:", r.stderr.strip()[:300])
        return False
    for f in PRCHAVE:              # soubory, které si Tvor sám přepisuje (jinak by je git nechtěl nahradit)
        _git("checkout", "--", f)
    r = _git("merge", "--ff-only", "--quiet", "FETCH_HEAD")
    if r.returncode != 0:          # lokální commity / úpravy v cestě: nic nepřepisovat, jen zapsat
        log("git merge --ff-only nejde (lokální změny?):", r.stderr.strip()[:300])
        return False
    log("aktualizováno (git) na", mistni_sha()[:10])
    return True


def _kopiruj(src, dest):
    for koren, slozky, soubory in os.walk(src):
        rel = os.path.relpath(koren, src)
        slozky[:] = [d for d in slozky if d not in NIKDY]
        cil = dest if rel == "." else os.path.join(dest, rel)
        os.makedirs(cil, exist_ok=True)
        for f in soubory:
            if f in NIKDY or f.endswith(".log"):
                continue
            shutil.copy2(os.path.join(koren, f), os.path.join(cil, f))


def stahni_archiv(sha):
    """Aplikace bez gitu: stáhne archiv commitu a přepíše kód agenta (data majitele zůstanou)."""
    data = _get("https://codeload.github.com/%s/tar.gz/%s" % (REPO, sha), accept="*/*", timeout=120)
    tmp = os.path.join(KOREN, ".aktualizace-tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        kw = {"filter": "data"} if sys.version_info >= (3, 12) else {}
        t.extractall(tmp, **kw)
    koren = next((os.path.join(tmp, d) for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d, "agent"))), None)
    if koren is None:
        shutil.rmtree(tmp, ignore_errors=True)
        log("archiv nemá složku agent/")
        return False
    _kopiruj(os.path.join(koren, "agent"), HERE)
    shutil.rmtree(tmp, ignore_errors=True)
    with open(VERZE_SOUBOR, "w", encoding="utf-8") as f:
        json.dump({"sha": sha, "cas": time.time(), "vetev": vetev()}, f)
    log("aktualizováno (archiv) na", sha[:10])
    return True


def stahni(sha):
    try:
        return stahni_git(sha) if je_git() else stahni_archiv(sha)
    except Exception as e:
        log("stažení selhalo:", repr(e)[:300])
        return False


def restart_prikaz():
    """Shell příkaz, který Tvora pustí znovu, až tenhle proces skončí."""
    pid = os.getpid()
    cekej = "while kill -0 %d 2>/dev/null; do sleep 0.5; done; sleep 1; touch /tmp/tvor-bez-uklidu; " % pid
    if os.getenv("TVOR_BUNDLE"):                              # aplikace z DMG (zavadec.py)
        return cekej + "/usr/bin/open %s" % _q(os.environ["TVOR_BUNDLE"])
    if os.getenv("TVOR_APP") and os.path.isdir(os.path.expanduser("~/Applications/Tvor.app")):
        # spuštěno přes Tvor.app → znovu přes ni, ať oprávnění macOS dál patří Tvorovi
        return cekej + "/usr/bin/open %s" % _q(os.path.expanduser("~/Applications/Tvor.app"))
    return cekej + "cd %s && TVOR_APP=1 nohup /bin/bash start.sh </dev/null >> spider-app.log 2>&1 &" % _q(HERE)


def _q(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def naplanuj_restart():
    subprocess.Popen(["/bin/sh", "-c", restart_prikaz()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def tik(klid_s=None, bezi=False):
    """Volá se z nečinné smyčky agenta.  → "restart", když se stáhla nová verze a Tvor se má restartovat."""
    now = time.time()
    if now < _stav["dalsi"] or not zapnuto():
        return None
    if bezi or (klid_s is not None and klid_s < KLID_S):
        return None                                           # počkat na klid (zkusí to za chvíli znovu)
    _stav["dalsi"] = now + KAZDYCH_MIN * 60
    sha = _stav["nova"] or zkontroluj()
    if not sha:
        return None
    _stav["nova"] = sha
    if not stahni(sha):
        _stav["nova"] = None
        _stav["dalsi"] = now + 6 * 3600                       # něco brání (lokální změny) – nezkoušet každou půlhodinu
        return None
    _stav["nova"] = None
    return "restart"


if __name__ == "__main__":       # ruční kontrola: python aktualizace.py [--ted]
    print("větev:", vetev(), "| místní:", mistni_sha()[:10], "| git:" if je_git() else "| archiv")
    s = zkontroluj()
    print("nová verze:", s[:10] if s else "žádná")
    if s and "--ted" in sys.argv:
        print("staženo" if stahni(s) else "nepovedlo se (viz aktualizace.log)")
