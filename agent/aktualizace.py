# -*- coding: utf-8 -*-
"""
aktualizace.py – Tvor se aktualizuje sám z GitHubu (bez Terminálu, bez klikání).

Jak:
  * Jednou za KAZDYCH_MIN minut (a chvíli po startu) se zeptá GitHubu na nejnovější commit své větve.
  * Je-li novější a Tvor zrovna nic nedělá a majitel nesahá na Mac, stáhne ho:
      - git klon (Pavlův ~/tvor):      git fetch + git merge --ff-only  (lokální úpravy nikdy nepřepíše)
      - aplikace z DMG (bez .git):     stáhne archiv větve a přepíše jen kód v ~/Library/Application Support/Tvor
  * Pak se Tvor sám restartuje (bez nabídky úklidu) – start.sh mezitím doinstaluje nové knihovny.

Bezpečnost (zadání odd. 10):
  * Před každou aktualizací se zapamatuje předchozí verze: git → SHA před pull (.git/tvor-aktualizace.json),
    archiv → záloha přesně těch souborů, které aktualizace přepíše (KOREN/.aktualizace-zaloha, jen jedna, poslední).
    .venv, .env, settings.json, nastaveni.json, doupě, profil ani logy se nezálohují ani nepřepisují.
  * Integrita: archiv jen z codeload URL s konkrétním SHA (ne větev); kořenová složka / pax komentář archivu musí
    odpovídat SHA, archiv se musí rozbalit celý (velikosti souborů), klíčové soubory nesmí chybět a všechny .py
    se musí zkompilovat – to vše PŘED nahrazením.  Git: po merge musí `git rev-parse HEAD` == očekávané SHA a změněné
    .py se musí zkompilovat.  Jinak se vrátí předchozí verze, zapíše se hlášení (hlaseni()) a ta verze se přeskočí.
  * Návrat: navrat()  /  python3 aktualizace.py --navrat   (vrácená verze se pak automaticky znovu nestáhne).

Vypnutí: v Doupěti → Nastavení → Pokročilé → „Aktualizovat se sám“, nebo TVOR_AKTUALIZACE=0.
Větev: "aktualizace_vetev" v nastaveni.json, jinak větev git klonu, jinak VYCHOZI_VETEV.
"""
import io
import json
import re
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zlib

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
KLICOVE = ("agent.py", "computer_agent.py", "aktualizace.py", "overlay.py", "spider_core.py", "den_ui.py")
SHA_RE = re.compile(r"^[0-9a-f]{3,40}$")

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
    if remote and remote == _nacti_stav().get("preskocit"):
        return None                     # tuhle verzi jsme už vrátili (rozbitá / ruční návrat) – čekat na novější
    return remote if je_novejsi(remote, mistni_sha()) else None


# ---------------------------------------------------------------- předchozí verze, hlášení, kontrola kódu
def _zaloha_dir():
    return os.path.join(KOREN, ".aktualizace-zaloha")


def _stav_soubor():
    """Kde je zapsaná předchozí verze: v .git (git klon, nic nepřidá do pracovní kopie), jinak u zálohy."""
    if je_git():
        return os.path.join(KOREN, ".git", "tvor-aktualizace.json")
    return os.path.join(_zaloha_dir(), "stav.json")


def _nacti_stav():
    try:
        with open(_stav_soubor(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _uloz_stav(**zmeny):
    d = _nacti_stav()
    d.update(zmeny)
    cesta = _stav_soubor()
    try:
        os.makedirs(os.path.dirname(cesta), exist_ok=True)
        with open(cesta + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(cesta + ".tmp", cesta)
    except OSError as e:
        log("stav aktualizace nejde zapsat:", repr(e)[:200])
    return d


def _nahlas(text):
    """Chyba aktualizace: do logu, na stderr (spider-app.log) a do stavu – hlaseni() ji vrátí pro UI."""
    log("POZOR:", text)
    try:
        sys.stderr.write("[aktualizace] " + text + "\n")
    except Exception:
        pass
    _stav["hlaseni"] = text
    _uloz_stav(hlaseni=text, hlaseni_cas=time.time())


def hlaseni():
    """Poslední hlášení o nepovedené aktualizaci / návratu (nebo "")."""
    return _stav.get("hlaseni") or str(_nacti_stav().get("hlaseni") or "")


def predchozi_verze():
    """{"typ": "git"|"archiv", "z": sha před aktualizací, "na": sha po ní, …} nebo {}."""
    d = _nacti_stav()
    return d if d.get("z") or d.get("typ") == "archiv" else {}


def _nekompiluje(soubory):
    """→ seznam (cesta, chyba) souborů, které nejdou zkompilovat (jako py_compile, bez zápisu .pyc)."""
    spatne = []
    for p in soubory:
        try:
            with open(p, "rb") as f:
                compile(f.read(), p, "exec", dont_inherit=True)
        except (SyntaxError, ValueError, OSError) as e:
            spatne.append((p, repr(e)[:200]))
    return spatne


# ---------------------------------------------------------------- git klon
def _git_vrat(prev):
    """Vrátí HEAD na prev; --keep nechá necommitnuté úpravy majitele (a odmítne, kdyby je měl přepsat)."""
    r = _git("reset", "--keep", "--quiet", prev)
    if r.returncode != 0:
        log("git reset --keep selhal:", r.stderr.strip()[:300])
        return False
    return True


def stahni_git(sha):
    v = vetev()
    prev = mistni_sha()
    r = _git("fetch", "--quiet", "origin", v, timeout=180)
    if r.returncode != 0:
        log("git fetch selhal:", r.stderr.strip()[:300])
        return False
    for f in PRCHAVE:              # soubory, které si Tvor sám přepisuje (jinak by je git nechtěl nahradit)
        _git("checkout", "--", f)
    # sloučit přesně to SHA, které jsme ověřili u GitHubu (když ho fetch přinesl), jinak hlavu větve
    cil = sha if sha and _git("cat-file", "-e", sha + "^{commit}").returncode == 0 else "FETCH_HEAD"
    ocekavane = _git("rev-parse", cil).stdout.strip()
    puvodni = _nacti_stav()
    _uloz_stav(typ="git", z=prev, na=ocekavane, cas=time.time(), vetev=v)   # předchozí verze PŘED pull
    r = _git("merge", "--ff-only", "--quiet", cil)
    if r.returncode != 0:          # lokální commity / úpravy v cestě: nic nepřepisovat, jen zapsat
        _uloz_stav(**{k: puvodni.get(k) for k in ("typ", "z", "na", "cas", "vetev")})   # nic se nezměnilo
        log("git merge --ff-only nejde (lokální změny?):", r.stderr.strip()[:300])
        return False
    head = mistni_sha()
    chyba = None
    if not ocekavane or head != ocekavane:
        chyba = "po aktualizaci je HEAD %s, čekal jsem %s" % (head[:10], ocekavane[:10])
    else:
        zmenene = _git("diff", "--name-only", prev, head, "--", "agent").stdout.split() if prev else []
        kontrola = sorted({os.path.join(KOREN, p) for p in zmenene if p.endswith(".py")})
        smazane = [k for k in KLICOVE if "agent/" + k in zmenene and not os.path.isfile(os.path.join(HERE, k))]
        spatne = _nekompiluje([p for p in kontrola if os.path.isfile(p)])
        if smazane:
            chyba = "v nové verzi %s chybí %s" % (head[:10], ", ".join(smazane))
        elif spatne:
            chyba = "nová verze %s nejde zkompilovat: %s" % (head[:10], "; ".join(
                "%s %s" % (os.path.relpath(p, KOREN), e) for p, e in spatne[:3]))
    if chyba:
        vraceno = bool(prev) and _git_vrat(prev)
        _uloz_stav(preskocit=sha or ocekavane)
        _nahlas(chyba + (" – zůstávám na %s" % prev[:10] if vraceno else " – NÁVRAT SE NEPOVEDL, viz log"))
        return False
    log("aktualizováno (git) na", head[:10], "z", prev[:10])
    return True


# ---------------------------------------------------------------- aplikace bez gitu (archiv)
def _seznam(src):
    """Relativní cesty souborů, které se z nové verze kopírují (bez dat majitele, .venv, logů…)."""
    for koren, slozky, soubory in os.walk(src):
        rel = os.path.relpath(koren, src)
        slozky[:] = [d for d in slozky if d not in NIKDY]
        for f in soubory:
            if f in NIKDY or f.endswith(".log"):
                continue
            yield os.path.normpath(os.path.join(rel, f)) if rel != "." else f


def _kopiruj(src, dest, seznam=None):
    for rel in (seznam if seznam is not None else list(_seznam(src))):
        cil = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(cil), exist_ok=True)
        shutil.copy2(os.path.join(src, rel), cil)


def _zalohuj(seznam, sha_ted, sha_nova):
    """Záloha přesně těch souborů, které aktualizace přepíše (+ seznam nově přidaných, ty návrat smaže)."""
    zal = _zaloha_dir()
    shutil.rmtree(zal, ignore_errors=True)             # držíme jen jednu, poslední zálohu
    kod = os.path.join(zal, "agent")
    os.makedirs(kod)
    nove = []
    for rel in seznam:
        p = os.path.join(HERE, rel)
        if os.path.isfile(p):
            os.makedirs(os.path.dirname(os.path.join(kod, rel)), exist_ok=True)
            shutil.copy2(p, os.path.join(kod, rel))
        else:
            nove.append(rel)
    if os.path.isfile(VERZE_SOUBOR):
        shutil.copy2(VERZE_SOUBOR, os.path.join(zal, ".verze.json"))
    _uloz_stav(typ="archiv", z=sha_ted, na=sha_nova, cas=time.time(), nove=nove, soubory=list(seznam))


def _obnov_archiv():
    """Vrátí kód ze zálohy (data majitele se nezálohují, takže ani nepřepíšou)."""
    zal = _zaloha_dir()
    kod = os.path.join(zal, "agent")
    if not os.path.isdir(kod):
        return False
    d = _nacti_stav()
    _kopiruj(kod, HERE)
    for rel in d.get("nove") or []:
        p = os.path.normpath(os.path.join(HERE, rel))
        if p.startswith(HERE + os.sep) and os.path.isfile(p) and os.path.basename(p) not in NIKDY:
            try:
                os.remove(p)
            except OSError:
                pass
    if os.path.isfile(os.path.join(zal, ".verze.json")):
        shutil.copy2(os.path.join(zal, ".verze.json"), VERZE_SOUBOR)
    return True


def _over_archiv(t, tmp, sha):
    """→ (kořen rozbaleného archivu, None) nebo (None, chyba).  Volá se před jakýmkoli přepsáním."""
    komentar = str((t.pax_headers or {}).get("comment") or "").strip()
    if komentar and komentar != sha and not komentar.startswith(sha):
        return None, "archiv je z commitu %s, ne %s" % (komentar[:10], sha[:10])
    kandidati = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d, "agent"))]
    if len(kandidati) != 1:
        return None, "archiv nemá složku agent/"
    koren = os.path.join(tmp, kandidati[0])
    if not komentar and not kandidati[0].endswith("-" + sha):
        return None, "archiv %s neodpovídá commitu %s" % (kandidati[0], sha[:10])
    for m in t.getmembers():                           # rozbalil se celý?
        if m.isfile():
            p = os.path.join(tmp, m.name)
            if not os.path.isfile(p) or os.path.getsize(p) != m.size:
                return None, "archiv se nerozbalil celý (%s)" % m.name
    agent = os.path.join(koren, "agent")
    chybi = [k for k in KLICOVE if os.path.isfile(os.path.join(HERE, k)) and not os.path.isfile(os.path.join(agent, k))]
    if not os.path.isfile(os.path.join(agent, "agent.py")):
        chybi.insert(0, "agent.py")
    if chybi:
        return None, "v nové verzi chybí %s" % ", ".join(sorted(set(chybi)))
    spatne = _nekompiluje([os.path.join(agent, r) for r in _seznam(agent) if r.endswith(".py")])
    if spatne:
        return None, "nová verze %s nejde zkompilovat: %s" % (sha[:10], "; ".join(
            "%s %s" % (os.path.relpath(p, agent), e) for p, e in spatne[:3]))
    return koren, None


def stahni_archiv(sha):
    """Aplikace bez gitu: stáhne archiv commitu, ověří ho, zazálohuje a přepíše kód agenta (data majitele zůstanou)."""
    sha = str(sha or "").strip().lower()
    if not SHA_RE.match(sha):                          # jen konkrétní commit, nikdy jméno větve
        log("archiv: neplatné SHA", repr(sha)[:60])
        return False
    data = _get("https://codeload.github.com/%s/tar.gz/%s" % (REPO, sha), accept="*/*", timeout=120)
    tmp = os.path.join(KOREN, ".aktualizace-tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    try:
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
                kw = {"filter": "data"} if sys.version_info >= (3, 12) else {}
                t.extractall(tmp, **kw)
                koren, chyba = _over_archiv(t, tmp, sha)
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            koren, chyba = None, "archiv je poškozený: %r" % (e,)
        if chyba:
            _uloz_stav(preskocit=sha)
            _nahlas(chyba[:300] + " – zůstávám na %s" % (mistni_sha()[:10] or "současné verzi"))
            return False
        agent = os.path.join(koren, "agent")
        seznam = list(_seznam(agent))
        sha_ted = mistni_sha()
        _zalohuj(seznam, sha_ted, sha)                 # předchozí verze PŘED nahrazením
        try:
            _kopiruj(agent, HERE, seznam)
            with open(VERZE_SOUBOR, "w", encoding="utf-8") as f:
                json.dump({"sha": sha, "cas": time.time(), "vetev": vetev()}, f)
        except Exception as e:                         # např. plný disk uprostřed kopírování
            vraceno = _obnov_archiv()
            _uloz_stav(preskocit=sha)
            _nahlas("přepis kódu selhal (%r) – %s" % (e, "vráceno na %s" % sha_ted[:10] if vraceno
                                                       else "NÁVRAT SE NEPOVEDL, viz log"))
            return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log("aktualizováno (archiv) na", sha[:10], "z", sha_ted[:10])
    return True


def navrat():
    """Návrat na verzi před poslední aktualizací.  → (True/False, zpráva).  Vrácená verze se znovu sama nestáhne."""
    d = _nacti_stav()
    try:
        if je_git():
            prev, na, head = d.get("z"), d.get("na"), mistni_sha()
            if d.get("typ") != "git" or not prev:
                return False, "není zapsaná předchozí verze"
            if head == prev:
                return False, "už běžím na předchozí verzi %s" % prev[:10]
            if na and head != na:
                return False, "HEAD %s není verze z poslední aktualizace (%s) – vracej ručně" % (head[:10], na[:10])
            if not _git_vrat(prev):
                return False, "git reset --keep selhal (necommitnuté úpravy?), viz aktualizace.log"
            _uloz_stav(preskocit=na or head, vraceno=time.time())
            zprava = "vráceno (git) z %s na %s" % (head[:10], prev[:10])
        else:
            if d.get("typ") != "archiv" or not os.path.isdir(os.path.join(_zaloha_dir(), "agent")):
                return False, "není záloha předchozí verze"
            ted, na = mistni_sha(), d.get("na")
            if d.get("vraceno") or (d.get("z") and ted == d.get("z")):
                return False, "už běžím na předchozí verzi %s" % str(d.get("z") or ted)[:10]
            if na and ted != na:
                return False, "běží verze %s, záloha je k %s – nic nevracím" % (ted[:10], str(na)[:10])
            if not _obnov_archiv():
                return False, "obnova ze zálohy selhala"
            _uloz_stav(preskocit=na or ted, vraceno=time.time())
            zprava = "vráceno (archiv) z %s na %s" % (str(ted)[:10], (d.get("z") or "?")[:10])
    except Exception as e:
        log("návrat selhal:", repr(e)[:300])
        return False, "návrat selhal: %r" % (e,)
    log(zprava)
    return True, zprava


def stahni(sha):
    try:
        return stahni_git(sha) if je_git() else stahni_archiv(sha)
    except Exception as e:
        log("stažení selhalo:", repr(e)[:300])
        return False


PRACE = "aktualizace"          # název práce v evidenci běhů (dilna/beh.jsonl) a zámek dilna/aktualizace.lock
OBSAZENO = object()            # stahni_evidovane() → stahování už běží (jiné vlákno / proces)


def stahni_evidovane(sha, spusteni="plan"):
    """stahni(sha) jako evidovaný běh pod zámkem (nocni.beh): dvě souběžná stažení = jedno, druhé dostane OBSAZENO;
    začátek / konec / výsledek jsou v dilna/beh.jsonl a zámek se po pádu uvolní.  Když evidence nejde načíst
    (rozbitý nocni.py), stáhne se i bez ní – aktualizace je cesta k opravě.  → True / False / OBSAZENO"""
    try:
        import nocni
    except Exception as e:
        log("evidence běhů nejde načíst:", repr(e)[:200])
        return stahni(sha)
    hotovo = [False]

    def go():
        hotovo[0] = bool(stahni(sha))
        return ("staženo " if hotovo[0] else "nepovedlo se ") + str(sha)[:12]
    r = nocni.beh(PRACE, go, spusteni=spusteni)
    if r is nocni.OBSAZENO:
        return OBSAZENO
    return hotovo[0]


def restart_prikaz():
    """Shell příkaz, který Tvora pustí znovu, až tenhle proces skončí."""
    pid = os.getpid()
    cekej = "while kill -0 %d 2>/dev/null; do sleep 0.5; done; sleep 1; touch /tmp/tvor-bez-uklidu; " % pid
    if os.getenv("TVOR_BUNDLE"):
        # spuštěno přes Tvor.app → znovu přes ni, ať oprávnění macOS dál patří Tvorovi
        # (sleep: starý spouštěč se mezitím sám ukončí, jinak by „open“ jen probudil končící aplikaci)
        return cekej + "sleep 8; /usr/bin/open %s" % _q(os.environ["TVOR_BUNDLE"])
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
    ok = stahni_evidovane(sha)
    if ok is OBSAZENO:                                        # stahuje už někdo jiný – žádné druhé stažení
        _stav["nova"] = None
        return None
    if not ok:
        _stav["nova"] = None
        _stav["dalsi"] = now + 6 * 3600                       # něco brání (lokální změny) – nezkoušet každou půlhodinu
        return None
    _stav["nova"] = None
    return "restart"


if __name__ == "__main__":       # ruční kontrola: python aktualizace.py [--ted | --navrat]
    if "--navrat" in sys.argv:
        hotovo, zprava = navrat()
        print(zprava + ("\nPo restartu Tvora poběží předchozí verze." if hotovo else ""))
        sys.exit(0 if hotovo else 1)
    print("větev:", vetev(), "| místní:", mistni_sha()[:10], "| git:" if je_git() else "| archiv")
    s = zkontroluj()
    print("nová verze:", s[:10] if s else "žádná")
    if s and "--ted" in sys.argv:
        r = stahni_evidovane(s, spusteni="prikaz")
        print("už se stahuje jinde" if r is OBSAZENO else "staženo" if r else "nepovedlo se (viz aktualizace.log)")
