# Kontrola učení přes snímky: vyhodnocení kola a okamžitý stop.  Spuštění: python3 tests/test_kontrola.py
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import kontrola as K

chyby = 0
def ok(c, m):
    global chyby
    print(("ok   " if c else "CHYBA ") + m)
    chyby += 0 if c else 1

Z = [260, 40, 920, 760]
def s(i, px, py, front="com.google.Chrome", kurzor=(594, 792), user=0.0, t=None, zone=Z):
    return {"i": i, "t": t or 1000.0 + i, "px": px, "py": py, "zone": zone, "kurzor": kurzor, "user": user,
            "front": front, "front_name": front}

sn = [s(1, 500, 300), s(2, 1300, 880), s(3, 600, 400, front="com.apple.finder"), s(4, 600, 400, kurzor=(700, 700))]
r = K.vyhodnot(sn, True)
ok(r["pavouk_mimo"] == [2, 3] and r["pavouk_mimo_podil"] == 0.5, "pavouk mimo okno se pozná (Dock, Koš)")
ok([i for i, _ in r["cizi_vepredu"]] == [3] and r["kurzor_pohyb"] == [4], "cizí aplikace vepředu a pohyb kurzoru")
ok(K.vyhodnot([s(1, 500, 300, zone=None), s(2, 1400, 890, zone=None)], False)["pavouk_mimo_podil"] is None,
   "aplikace Macu (bez zóny): poloha pavouka se nehodnotí")
ok(K.poruseni(s(5, 1, 1, front="com.apple.Safari"), True, (594, 792)).startswith("vepředu"),
   "Safari ve webovém kole = okamžitý stop")
ok(K.poruseni(s(6, 1, 1, kurzor=(800, 600)), True, (594, 792)).startswith("pohnul"), "pohnutý kurzor = stop")
ok(K.poruseni(s(7, 1, 1, kurzor=(800, 600), user=1006.0), True, (594, 792)) is None,
   "kurzorem hýbe majitel sám = žádný stop")
ok(K.poruseni(s(8, 1, 1, front="com.apple.Safari"), False, None) is None, "kolo v aplikaci Macu: Safari nevadí")
ok(K.poruseni(s(9, 1, 1, front="com.apple.finder", kurzor=(189, -1)), False, (1043, 122)) is not None,
   "kolo v aplikaci Macu: majitelova myš = stop")

r2 = K.vyhodnot([s(1, 500, 300, front="com.anthropic.claudefordesktop")], True)
ok(r2["pavouk_mimo"] == [1], "pavouk na majitelově okně (Tvorovo je pod ním) = mimo")
ok(K._lsappinfo_pole('"CFBundleIdentifier"="com.apple.Safari"\n"LSDisplayName"="Safari"', "CFBundleIdentifier")
   == "com.apple.Safari", "aplikace vepředu přes lsappinfo")

d = tempfile.mkdtemp()
K.PLOCHA, K.REC_DIR, K.REPORTY = os.path.join(d, "plocha"), os.path.join(d, "rec"), os.path.join(d, "r.jsonl")
adr = os.path.join(K.REC_DIR, "kolo-3"); os.makedirs(adr)
for i in range(1, 5):
    open(os.path.join(adr, "%04d.jpg" % i), "wb").write(b"x")
rep = K.uzavri({"n": 3, "ukol": "haly", "web": True, "start": 1000.0, "konec": 1010.0}, sn, adr)
fs = sorted(os.listdir(os.path.join(K.PLOCHA, "kolo-3")))
ok("README.txt" in fs and "0002.jpg" in fs and "0004.jpg" in fs and os.path.exists(K.REPORTY),
   "po kole: report + snímky problémů na ploše")
print("VŠE OK (0 chyb)" if not chyby else "%d chyb" % chyby)
sys.exit(1 if chyby else 0)
