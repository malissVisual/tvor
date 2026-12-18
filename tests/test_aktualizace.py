# Tvor se sám aktualizuje z GitHubu: git klon (ff-only, lokální změny nepřepíše) i aplikace bez gitu (archiv).
# Spuštění: python3 tests/test_aktualizace.py agent
import io, json, os, subprocess, sys, tarfile, tempfile, time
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

t = tempfile.mkdtemp()
G = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
# „GitHub“ = holé repo, Pavlův ~/tvor = jeho klon na větvi
sh("git", "init", "-q", "--bare", "-b", "hlavni", t + "/gh.git")
sh("git", "clone", "-q", t + "/gh.git", t + "/dev")
os.makedirs(t + "/dev/agent")
open(t + "/dev/agent/agent.py", "w").write("v1\n")
open(t + "/dev/agent/.tvor.pid", "w").write("1\n")
sh("git", "add", "-A", cwd=t + "/dev"); sh(*G, "commit", "-qm", "v1", cwd=t + "/dev")
sh("git", "push", "-q", "origin", "HEAD:hlavni", cwd=t + "/dev")
sh("git", "clone", "-q", "-b", "hlavni", t + "/gh.git", t + "/mac")
nastav(t + "/mac")
ok(A.je_git() and A.vetev() == "hlavni", "pozná git klon a jeho větev")
v1 = A.mistni_sha()
ok(not A.je_novejsi(v1, v1), "stejná verze = nic")

open(t + "/dev/agent/agent.py", "w").write("v2\n")
sh(*G, "commit", "-qam", "v2", cwd=t + "/dev"); sh("git", "push", "-q", "origin", "HEAD:hlavni", cwd=t + "/dev")
v2 = sh("git", "rev-parse", "HEAD", cwd=t + "/dev")
A.nejnovejsi_sha = lambda v=None: v2
ok(A.zkontroluj() == v2, "na GitHubu je novější verze")
open(t + "/mac/agent/.tvor.pid", "w").write("4242\n")          # Tvor si pid přepisuje sám
os.makedirs(t + "/mac/agent/doupe"); open(t + "/mac/agent/doupe/x", "w").write("data")
ok(A.stahni(v2) and open(t + "/mac/agent/agent.py").read() == "v2\n", "stáhne (ff-only) i se změněným .tvor.pid")
ok(open(t + "/mac/agent/doupe/x").read() == "data", "data majitele zůstala")
ok(A.zkontroluj() is None, "po stažení už nic nového")

# Mac je napřed (lokální commit) → GitHub starší = nic nestahovat
open(t + "/mac/agent/agent.py", "w").write("muj\n"); sh(*G, "commit", "-qam", "muj", cwd=t + "/mac")
ok(A.zkontroluj() is None, "lokální commit navíc: starší GitHub není aktualizace")
# rozdělené větve → ff nejde, nic se nepřepíše
open(t + "/dev/agent/agent.py", "w").write("v3\n")
sh(*G, "commit", "-qam", "v3", cwd=t + "/dev"); sh("git", "push", "-q", "origin", "HEAD:hlavni", cwd=t + "/dev")
v3 = sh("git", "rev-parse", "HEAD", cwd=t + "/dev")
A.nejnovejsi_sha = lambda v=None: v3
ok(A.zkontroluj() == v3 and not A.stahni(v3) and open(t + "/mac/agent/agent.py").read() == "muj\n",
   "rozdělená historie: nic nepřepíše")

# tik: jen v klidu, ne během úkolu, ne častěji než jednou za čas
A._stav.update(dalsi=0, nova=None)
ok(A.tik(klid_s=5, bezi=False) is None and A._stav["dalsi"] == 0, "majitel pracuje → počká")
ok(A.tik(klid_s=500, bezi=True) is None, "Tvor dělá úkol → počká")
sh("git", "reset", "-q", "--hard", "origin/hlavni", cwd=t + "/mac")
sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=t + "/mac")
ok(A.tik(klid_s=500, bezi=False) == "restart" and open(t + "/mac/agent/agent.py").read() == "v3\n", "v klidu stáhne → restart")
ok(A.tik(klid_s=500, bezi=False) is None, "další kontrola až za půl hodiny")
os.environ["TVOR_AKTUALIZACE"] = "0"; A._stav["dalsi"] = 0
ok(not A.zapnuto() and A.tik(klid_s=500) is None, "TVOR_AKTUALIZACE=0 vypne")
del os.environ["TVOR_AKTUALIZACE"]

# restart: počká na konec procesu, pak start.sh (git) / open Tvor.app (aplikace)
r = A.restart_prikaz()
ok("kill -0 %d" % os.getpid() in r and "start.sh" in r and "tvor-bez-uklidu" in r, "restart přes start.sh bez úklidu")
os.environ["TVOR_BUNDLE"] = "/Applications/Tvor.app"
ok("/usr/bin/open '/Applications/Tvor.app'" in A.restart_prikaz(), "aplikace z DMG se otevře znovu")
del os.environ["TVOR_BUNDLE"]

# aplikace bez gitu: archiv z GitHubu přepíše jen kód
app = t + "/app"; os.makedirs(app + "/agent/doupe")
open(app + "/agent/agent.py", "w").write("stary\n"); open(app + "/agent/.env", "w").write("KLIC=1\n")
open(app + "/agent/doupe/y", "w").write("moje")
json.dump({"sha": "aaa", "cas": 1, "vetev": "hlavni"}, open(app + "/agent/.verze.json", "w"))
nastav(app)
ok(not A.je_git() and A.vetev() == "hlavni" and A.mistni_sha() == "aaa", "aplikace: verze z .verze.json")
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as tf:
    for jm, obsah in (("tvor-bbb/agent/agent.py", b"novy\n"), ("tvor-bbb/agent/.env", b"KLIC=cizi\n"),
                      ("tvor-bbb/agent/novy.py", b"x\n"), ("tvor-bbb/server/s.py", b"s\n")):
        ti = tarfile.TarInfo(jm); ti.size = len(obsah); tf.addfile(ti, io.BytesIO(obsah))
A._get = lambda url, **kw: buf.getvalue()
ok(A.stahni("bbb"), "archiv stažen")
ok(open(app + "/agent/agent.py").read() == "novy\n" and os.path.exists(app + "/agent/novy.py"), "kód přepsán")
ok(open(app + "/agent/.env").read() == "KLIC=1\n" and open(app + "/agent/doupe/y").read() == "moje", ".env a doupě zůstaly")
v = json.load(open(app + "/agent/.verze.json"))
ok(v["sha"] == "bbb" and v["cas"] > time.time() - 60 and not os.path.exists(app + "/.aktualizace-tmp"), "nová verze zapsána, uklizeno")

# zavadec: starší kód z aplikace nepřepíše novější z aktualizace
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "balicek"))
import zavadec as Z
src = t + "/bundle"; os.makedirs(src); json.dump({"cas": 5}, open(src + "/.verze.json", "w"))
ok(Z._cas(src) == 5 and Z._cas(app + "/agent") > 5, "zavaděč pozná, že aktualizace je novější než aplikace")

print("VŠE OK (0 chyb)" if not fails else "%d chyb" % fails)
sys.exit(1 if fails else 0)
