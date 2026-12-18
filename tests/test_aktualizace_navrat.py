# Aktualizace: předchozí verze se zapamatuje, rozbitá nová verze se nenasadí (zůstane stará), navrat() vrátí
# předchozí; data majitele (.env, settings.json, doupě) zůstanou nedotčená.  Bez sítě (stahování je podstrčené).
# Spuštění: python3 tests/test_aktualizace_navrat.py agent
import io, json, os, subprocess, sys, tarfile, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
import nocni
nocni.BASE = tempfile.mkdtemp()   # evidence běhů (dilna/beh.jsonl) do dočasné složky, ne do agent/dilna
import aktualizace as A
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

def sh(*a, cwd=None):
    return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

def nastav(koren):
    A.KOREN, A.HERE = koren, os.path.join(koren, "agent")
    A.VERZE_SOUBOR = os.path.join(A.HERE, ".verze.json")
    A.LOG = os.path.join(koren, "akt.log")
    A._stav.pop("hlaseni", None)

def cti(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def pis(p, obsah):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(obsah)

A._get = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("žádná síť v testu"))
t = tempfile.mkdtemp()
G = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]

# ------------------------------------------------------------------ git klon
sh("git", "init", "-q", "--bare", "-b", "hlavni", t + "/gh.git")
sh("git", "clone", "-q", t + "/gh.git", t + "/dev")
def commit(obsah, zprava, soubor="agent/agent.py"):
    pis(t + "/dev/" + soubor, obsah)
    sh("git", "add", "-A", cwd=t + "/dev"); sh(*G, "commit", "-qm", zprava, cwd=t + "/dev")
    sh("git", "push", "-q", "origin", "HEAD:hlavni", cwd=t + "/dev")
    return sh("git", "rev-parse", "HEAD", cwd=t + "/dev")

v1 = commit("VERZE = 1\n", "v1")
sh("git", "clone", "-q", "-b", "hlavni", t + "/gh.git", t + "/mac")
nastav(t + "/mac")
pis(t + "/mac/agent/settings.json", '{"moje": 1}\n')            # nesledované soubory majitele
pis(t + "/mac/agent/.env", "KLIC=tajny\n")
pis(t + "/mac/agent/doupe/x", "data")

v2 = commit("VERZE = 2\n", "v2")
A.nejnovejsi_sha = lambda v=None: v2
ok(A.zkontroluj() == v2 and A.stahni(v2), "git: úspěšná aktualizace v1 → v2")
ok(A.mistni_sha() == v2 and "VERZE = 2" in cti(t + "/mac/agent/agent.py"), "git: HEAD == očekávané SHA")
pv = A.predchozi_verze()
ok(pv.get("typ") == "git" and pv.get("z") == v1 and pv.get("na") == v2, "git: předchozí verze zapamatovaná")
ok(not os.path.exists(t + "/mac/agent/.predchozi-verze") and
   sh("git", "status", "--porcelain", "--untracked-files=no", cwd=t + "/mac") == "", "git: stav v .git, pracovní kopie čistá")

v3 = commit("def rozbite(:\n", "v3 rozbitá")
A.nejnovejsi_sha = lambda v=None: v3
ok(A.zkontroluj() == v3 and not A.stahni(v3), "git: rozbitý kód → aktualizace odmítnuta")
ok(A.mistni_sha() == v2 and "VERZE = 2" in cti(t + "/mac/agent/agent.py"), "git: zůstala funkční v2")
ok("zkompilovat" in A.hlaseni() and "POZOR" in cti(A.LOG), "git: chyba nahlášena (hlaseni + log)")
ok(A.zkontroluj() is None, "git: rozbitá v3 se znovu nestahuje")

v4 = commit("VERZE = 4\n", "v4 opravená")
A.nejnovejsi_sha = lambda v=None: v4
A._stav.update(dalsi=0, nova=None)
ok(A.tik(klid_s=500, bezi=False) == "restart" and A.mistni_sha() == v4, "git: novější opravená verze projde (tik)")
pis(t + "/mac/agent/agent.py", "VERZE = 4  # můj necommitnutý zápis\n")
sh("git", "checkout", "--", "agent/agent.py", cwd=t + "/mac")
hotovo, zprava = A.navrat()
ok(hotovo and A.mistni_sha() == v2 and "VERZE = 2" in cti(t + "/mac/agent/agent.py"), "git: navrat() → v2 (" + zprava + ")")
ok(A.zkontroluj() is None, "git: po návratu se v4 sama znovu nestáhne")
ok(not A.navrat()[0], "git: druhý návrat nic nedělá")
ok(cti(t + "/mac/agent/settings.json") == '{"moje": 1}\n' and cti(t + "/mac/agent/.env") == "KLIC=tajny\n"
   and cti(t + "/mac/agent/doupe/x") == "data", "git: settings.json, .env a doupě nedotčeny")

# CLI --navrat (nový proces, kopie modulu v prázdné dočasné instalaci – na skutečnou instalaci nesáhne)
import shutil
app0 = t + "/prazdna"; os.makedirs(app0 + "/agent")
shutil.copy2(A.__file__, app0 + "/agent/aktualizace.py")
r = subprocess.run([sys.executable, app0 + "/agent/aktualizace.py", "--navrat"], capture_output=True, text=True, cwd=app0)
ok(r.returncode == 1 and "není záloha" in r.stdout, "CLI --navrat bez zálohy slušně odmítne")

# ------------------------------------------------------------------ aplikace bez gitu (archiv)
app = t + "/app"
nastav(app)
pis(app + "/agent/agent.py", "VERZE = 'a'\n")
pis(app + "/agent/computer_agent.py", "X = 1\n")
pis(app + "/agent/stary.py", "S = 1\n")
pis(app + "/agent/settings.json", '{"klic": "muj"}\n')
pis(app + "/agent/nastaveni.json", '{"aktualizace": true}\n')
pis(app + "/agent/.env", "KLIC=1\n")
pis(app + "/agent/doupe/y", "moje")
pis(app + "/agent/.venv/bin/python", "#venv\n")
json.dump({"sha": "aaa111", "cas": 1, "vetev": "hlavni"}, open(app + "/agent/.verze.json", "w"))

def archiv(sha, soubory, koren=None, komentar=None, utnout=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT,
                      pax_headers={"comment": komentar} if komentar else None) as tf:
        for jm, obsah in soubory.items():
            b = obsah.encode()
            ti = tarfile.TarInfo((koren or "tvor-" + sha) + "/" + jm); ti.size = len(b); tf.addfile(ti, io.BytesIO(b))
    d = buf.getvalue()
    return d[: len(d) // 2] if utnout else d

urls = []
def podstrc(data):
    def _get(url, **kw):
        urls.append(url); return data
    A._get = _get

dobre = {"agent/agent.py": "VERZE = 'b'\n", "agent/computer_agent.py": "X = 2\n", "agent/novy.py": "N = 1\n",
         "agent/settings.json": '{"klic": "cizi"}\n', "agent/.env": "KLIC=cizi\n", "agent/doupe/y": "cizi",
         "server/s.py": "s = 1\n"}
sha_b = "b" * 40
podstrc(archiv(sha_b, dobre, komentar=sha_b))
ok(A.stahni(sha_b), "archiv: úspěšná aktualizace")
ok(urls[-1].endswith("/tar.gz/" + sha_b) and "codeload.github.com" in urls[-1], "archiv: codeload URL s konkrétním SHA")
ok(cti(app + "/agent/agent.py") == "VERZE = 'b'\n" and os.path.exists(app + "/agent/novy.py"), "archiv: kód nahrazen")
ok(json.load(open(app + "/agent/.verze.json"))["sha"] == sha_b, "archiv: nová verze zapsaná")
zal = app + "/.aktualizace-zaloha/agent"
ok(cti(zal + "/agent.py") == "VERZE = 'a'\n" and not os.path.exists(zal + "/.env")
   and not os.path.exists(zal + "/settings.json") and not os.path.exists(zal + "/.venv")
   and not os.path.exists(zal + "/doupe"), "archiv: záloha jen kódu (bez .env, settings.json, .venv, doupě)")

def data_ok():
    return (cti(app + "/agent/settings.json") == '{"klic": "muj"}\n' and cti(app + "/agent/.env") == "KLIC=1\n"
            and cti(app + "/agent/doupe/y") == "moje" and cti(app + "/agent/nastaveni.json") == '{"aktualizace": true}\n'
            and cti(app + "/agent/.venv/bin/python") == "#venv\n")
ok(data_ok(), "archiv: uživatelská data a settings.json nedotčena")

# rozbité / podvržené / neúplné nové verze → zůstane b
sha_c = "c" * 40
pripady = [
    ("rozbitý kód", archiv(sha_c, dict(dobre, **{"agent/agent.py": "def x(:\n"}), komentar=sha_c)),
    ("chybí klíčový soubor", archiv(sha_c, {"agent/agent.py": "VERZE = 'c'\n"}, komentar=sha_c)),
    ("archiv z jiného commitu", archiv(sha_c, dobre, komentar="d" * 40)),
    ("cizí kořen bez pax", archiv(sha_c, dobre, koren="tvor-hlavni")),
    ("useknutý archiv", archiv(sha_c, dobre, komentar=sha_c, utnout=True)),
]
for jmeno, data in pripady:
    podstrc(data)
    A._stav.pop("hlaseni", None)
    vysl = A.stahni(sha_c)
    ok(not vysl and cti(app + "/agent/agent.py") == "VERZE = 'b'\n" and A.mistni_sha() == sha_b and A.hlaseni()
       and not os.path.exists(app + "/.aktualizace-tmp"), "archiv: %s → zůstává b a nahlásí to" % jmeno)
ok(not A.stahni("hlavni") and not A.stahni("../x"), "archiv: jméno větve místo SHA odmítne")
A.nejnovejsi_sha = lambda v=None: sha_c
ok(A.zkontroluj() is None, "archiv: odmítnutá verze se znovu nezkouší")
ok(cti(zal + "/agent.py") == "VERZE = 'a'\n", "archiv: záloha předchozí verze přežila odmítnuté pokusy")

hotovo, zprava = A.navrat()
ok(hotovo and cti(app + "/agent/agent.py") == "VERZE = 'a'\n" and cti(app + "/agent/computer_agent.py") == "X = 1\n",
   "archiv: navrat() vrátí předchozí kód (" + zprava + ")")
ok(not os.path.exists(app + "/agent/novy.py") and os.path.exists(app + "/agent/stary.py"), "archiv: přidané soubory pryč, staré zůstaly")
ok(A.mistni_sha() == "aaa111", "archiv: .verze.json zpět na předchozí SHA")
ok(data_ok(), "archiv: po návratu data a settings.json pořád nedotčena")
A.nejnovejsi_sha = lambda v=None: sha_b
ok(A.zkontroluj() is None, "archiv: vrácená verze b se sama znovu nestáhne")
ok(not A.navrat()[0], "archiv: druhý návrat nic nedělá")

# po návratu přijde novější e → normálně projde, záloha jen jedna
sha_e = "e" * 40
podstrc(archiv(sha_e, dict(dobre, **{"agent/agent.py": "VERZE = 'e'\n"}), komentar=sha_e))
A.nejnovejsi_sha = lambda v=None: sha_e
ok(A.zkontroluj() == sha_e and A.stahni(sha_e) and cti(app + "/agent/agent.py") == "VERZE = 'e'\n", "archiv: další verze projde")
ok(sorted(d for d in os.listdir(app) if d.startswith(".aktualizace")) == [".aktualizace-zaloha"], "archiv: max. jedna záloha")

print("VŠE OK (0 chyb)" if not fails else "%d chyb" % fails)
sys.exit(1 if fails else 0)
