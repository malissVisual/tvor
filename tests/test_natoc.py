import os, sys, tempfile, shutil, time
sys.path.insert(0, sys.argv[1])
import prodej, obchod, video
tmp = tempfile.mkdtemp(); prodej.BASE = obchod.BASE = tmp
class Rec:
    def start(s, p): s.p = p; os.makedirs(os.path.dirname(p), exist_ok=True); return s
    def stop(s): shutil.copy("/tmp/raw.mp4", s.p); return s.p
class Ov:
    sent = []
    def send(s, c, **k): s.sent.append(c)
    def status(s, t): pass
class Sp: overlay = Ov()
def run_task(c, sp, ukol, **kw):
    prodej._REC["t0"] -= 0   # události v čase nahrávky
    prodej._REC["ev"] += [(4, 4, "Hledá: filmy 2026"), (20, 3, "Otevírá csfd.cz"), (40, 5, "Ovládá Mac: píše do Poznámek"), (74, 6, "Hotovo ✓")]
    return {"answer": "Tři filmy jsou v Poznámkách.", "sources": []}
r = video.natoc(None, Sp(), run_task, "najdi tři filmy 2026 a zapiš je", nahravac=Rec())
print(r["answer"][:300])
q = prodej.fronta()
assert q and q[-1]["typ"] == "video" and q[-1]["priloha"].endswith("video.mp4"), q
assert os.path.isfile(os.path.join(tmp, q[-1]["priloha"]))
d = video.delka(os.path.join(tmp, q[-1]["priloha"])); print("délka", d); assert 20 <= d <= 31
assert "queue" in Ov.sent
assert prodej.odeslat(q[-1]["id"])[0] is False
print("OK")
