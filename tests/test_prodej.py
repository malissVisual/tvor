import os, sys, tempfile, time, json
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ["SRC"])
import prodej, obchod

tmp = tempfile.mkdtemp()
prodej.BASE = obchod.BASE = tmp
prodej.MEZERA_S = 0
fails = 0
def ok(c, msg):
    global fails
    if not c:
        fails += 1; print("FAIL", msg)
    else:
        print("ok  ", msg)

class Ov:
    def __init__(s): s.sent=[]
    def send(s, cmd, **kw): s.sent.append((cmd, kw)); return True
    def status(s, t): pass
class Sp:
    def __init__(s): s.overlay=Ov(); s.obchod=None
    def confirm(s, t): return True
    def stash(s,*a,**k): pass
sp = Sp()

# kontakty
k = prodej.kontakt_uloz({"jmeno": "Jana Nováková", "sit": "LinkedIn", "odkaz": "https://linkedin.com/in/jana", "problem": "ručně přepisuje faktury"})
ok(k["id"] == "k1" and k["stav"] == "novy" and k["sit"] == "linkedin", "nový kontakt")
k2 = prodej.kontakt_uloz({"odkaz": "https://linkedin.com/in/jana", "poznamka": "x"})
ok(k2["id"] == "k1" and len(prodej.kontakty()) == 1, "kontakt podle odkazu se neduplikuje")

# návrh bez kontaktu
try: prodej.navrh({"typ": "osloveni", "text": "ahoj"}); ok(False, "oslovení bez kontaktu")
except ValueError: ok(True, "oslovení bez kontaktu odmítnuto")

ex = obchod.Extra()
out = ex.handle("navrh", {"typ": "osloveni", "kontakt": "k1", "text": "Ahoj Jano,\nviděl jsem…", "proc": "píše o fakturách"}, sp)
ok("n1" in out and "neodesílej" in out.lower(), "návrh přes nástroj")
ok(sp.overlay.sent and sp.overlay.sent[-1][0] == "queue" and sp.overlay.sent[-1][1]["items"][0]["id"] == "n1", "doupě dostalo frontu")
ok(prodej.fronta()[0]["text"].startswith("Ahoj Jano,\nviděl"), "text zachoval řádky")
try: prodej.navrh({"typ": "osloveni", "kontakt": "k1", "text": "znovu"}); ok(False, "duplikát")
except ValueError: ok(True, "druhý návrh stejného typu pro stejného člověka odmítnut")

out = ex.handle("odeslat", {"id": "n1"}, sp)
ok(out.startswith("NE") and "neschválil" in out, "neschválené neodejde")
ok(ex.approved == [], "nic se nepřidalo do potvrzených")

ok(prodej.rozhodnuti("n1", "approve", "Ahoj Jano, upraveno")[0], "schválení s úpravou")
out = ex.handle("odeslat", {"id": "n1"}, sp)
ok(out.startswith("ANO") and "Ahoj Jano, upraveno" in out and "Jana Nováková" in out, "schválené: přesný text")
ok(len(ex.approved) == 1 and "upraveno" in ex.approved[0], "značka pro ovládání počítače")
ok("MAJITEL POTVRDIL" in obchod.mark_task("pošli zprávu", ex.approved), "mark_task nese schválení")
out = ex.handle("odeslat", {"id": "n1"}, sp)
ok(out.startswith("NE"), "podruhé už ne")
ok(ex.handle("odeslano", {"id": "n1", "ok": True}, sp).startswith("Zapsáno"), "odesláno")
ok(prodej.kontakt("k1")["stav"] == "osloven", "kontakt posunut na osloven")
try: prodej.navrh({"typ": "osloveni", "kontakt": "k1", "text": "ještě jednou"}); ok(False, "druhé oslovení")
except ValueError: ok(True, "druhé oslovení téhož člověka nejde")

# nabídka → připomínka za N dní, jen jednou
x = prodej.navrh({"typ": "nabidka", "kontakt": "k1", "text": "Pilot za 990 Kč: https://gumroad.com/l/x"})
prodej.rozhodnuti(x["id"], "approve"); ok(prodej.odeslat(x["id"])[0], "nabídka prošla")
prodej.odeslano(x["id"], True)
kk = prodej.kontakt("k1")
ok(kk["stav"] == "nabidka" and kk["pripomenout"] > prodej.dnes(), "připomenout v budoucnu")
ok(prodej.k_pripomenuti() == [], "dnes ještě nepřipomínat")
prodej._kontakt_set("k1", pripomenout=prodej.dnes())
ok([k["id"] for k in prodej.k_pripomenuti()] == ["k1"], "dnes připomenout")
y = prodej.navrh({"typ": "pripominka", "kontakt": "k1", "text": "Jen připomínám pilot."})
prodej.rozhodnuti(y["id"], "approve"); prodej.odeslat(y["id"]); prodej.odeslano(y["id"], True)
try: prodej.navrh({"typ": "pripominka", "kontakt": "k1", "text": "zase"}); ok(False, "druhá připomínka")
except ValueError: ok(True, "druhá připomínka nejde")

# odmítl
prodej.kontakt_uloz({"id": "k1", "stav": "odmitl"})
try: prodej.navrh({"typ": "odpoved", "kontakt": "k1", "text": "škoda"}); ok(False, "odmitl")
except ValueError: ok(True, "kdo nechce, nedostane nic")
try: prodej.kontakt_uloz({"id": "k1", "stav": "novy"}); ok(False, "odmitl zpět")
except ValueError: ok(True, "odmítnutého nejde vrátit do hry")

# denní strop
prodej.LIMITY["prispevek"] = 1
a = prodej.navrh({"typ": "prispevek", "sit": "tiktok", "text": "Video 1 napiš DEMO"})
b = prodej.navrh({"typ": "prispevek", "sit": "tiktok", "text": "Video 2 napiš DEMO"})
for i in (a, b): prodej.rozhodnuti(i["id"], "approve")
ok(prodej.odeslat(a["id"])[0], "první příspěvek dnes ano")
r = prodej.odeslat(b["id"]); ok(not r[0] and "strop" in r[1], "druhý příspěvek: strop")
# tempo
prodej.MEZERA_S = 600
c = prodej.navrh({"typ": "prispevek", "sit": "x", "text": "jiná síť"}); prodej.rozhodnuti(c["id"], "approve")
prodej.LIMITY["prispevek"] = 5
r = prodej.odeslat(b["id"]); ok(not r[0] and "počkej" in r[1], "tempo člověka na stejné síti")
prodej.MEZERA_S = 0
# zahodit
kz = prodej.kontakt_uloz({"jmeno": "Petr", "sit": "instagram"})
d = prodej.navrh({"typ": "osloveni", "kontakt": kz["id"], "text": "špatný"})
ok(prodej.z_okna({"id": d["id"], "action": "reject"}, sp) is None and prodej.polozka(d["id"])["stav"] == "zamitnuto", "zahodit z okna")
ok("špatný" in prodej.stav_pro_prompt(), "zahozené jako poučení v zadání")

# potvrzeni nepustí zprávy mimo frontu
out = ex.handle("potvrzeni", {"co": "Odeslat zprávu Janě na LinkedIn"}, sp)
ok(out.startswith("NE") and "navrh" in out, "potvrzeni neobchází frontu")
out = ex.handle("potvrzeni", {"co": "Vytvořit produkt na Gumroadu za 990 Kč"}, sp)
ok(out.startswith("ANO"), "potvrzeni pro jiné nevratné kroky funguje")

# zadání obchodníka se poskládá (pozor na % v textech)
prodej.kontakt_uloz({"jmeno": "Firma 100% s.r.o.", "sit": "linkedin"})
z = obchod.zadani(1, 3)
ok("PRODEJNÍ CYKLUS" in z and "100% s.r.o." in z, "zadání obsahuje stav prodeje")
ok("PRODEJNÍ CYKLUS" in obchod.Extra.system and "navrh" in obchod.Extra.names, "role a nástroje obchodníka")
ok(len(set(obchod.Extra.names)) == len(obchod.Extra.names), "názvy nástrojů unikátní")
ok("Prodej" in obchod.stav_cs(), "obchod zpráva ukazuje prodej")

# příkazy
P = prodej.prikaz
ok(P("fronta") == ("fronta", None) and P("Ke schválení") == ("fronta", None), "příkaz fronta")
ok(P("schval n3") == ("schval", "n3") and P("zahoď #4") == ("zahod", "4"), "schval/zahoď")
ok(P("natoč: najdi nejlevnější Mac mini") == ("natoc", "najdi nejlevnější Mac mini"), "natoč s dvojtečkou")
ok(P("Nahraj ukázku otevři Poznámky a napiš Ahoj") == ("natoc", "otevři Poznámky a napiš Ahoj"), "nahraj ukázku")
ok(P("najdi mi film") is None and P("obchod") is None, "běžný úkol není příkaz")
ok(obchod.prikaz("obchod") == ("sezeni", None), "obchod beze změny")
r = prodej.proved(("schval", "3"), sp); ok("n3" in r["answer"] or "Návrh" in r["answer"], "schval přes příkaz")

# natáčení: plán + události
ok("Naplánováno" in prodej.handle("naplanuj_natoceni", {"ukol": "najdi tři filmy a zapiš je do Poznámek"}), "naplánovat natáčení")
ok(len(prodej.cekajici_natoceni()) == 1, "čeká 1 natáčení")
prodej.nahravani_start(); prodej.udalost("web_search", {"query": "filmy 2026"}); prodej.udalost("finish", {}); ev = prodej.nahravani_stop()
prodej.udalost("open_url", {"url": "x"})
ok(len(ev) == 2 and ev[0][2] == "Hledá: filmy 2026", "události natáčení")
ok(len(prodej._REC["ev"]) == 2, "mimo natáčení se nic nezapisuje")

# vyber
import video
s = video.vyber(120, [(5, 4, "A"), (50, 5, "B"), (90, 3, "C"), (118, 6, "Hotovo ✓")])
tot = sum(b - a for a, b, _ in s)
ok(24 <= tot <= 30.5 and s[-1][1] == 120 and s == sorted(s), "výběr chvil ~30 s, končí koncem (%.1f s)" % tot)
ok(video.vyber(20, [])[0] == (0.0, 20, ""), "krátká nahrávka celá")
ok(sum(b - a for a, b, _ in video.vyber(300, [])) >= 18, "bez událostí rovnoměrně")
ok(video.zalom("a " * 40, 10).count("\n") == 2, "zalomení max 3 řádky")


# --- méně zábran: co jde samo, co čeká
ok(prodej.navrh({"typ": "prispevek", "sit": "linkedin", "text": "Nové video – napiš DEMO"})["stav"] == "schvaleno", "příspěvek na vlastní profil jde sám")
cold = prodej.kontakt_uloz({"jmeno": "Cizí s.r.o.", "sit": "email", "email": "info@cizi.cz"})
ok(prodej.navrh({"typ": "email", "kontakt": cold["id"], "predmet": "Nabídka", "text": "Dobrý den"})["stav"] == "ceka", "studený e-mail čeká na schválení")
warm = prodej.kontakt_uloz({"jmeno": "Eva", "sit": "email", "email": "eva@firma.cz", "stav": "odpovedel"})
e = prodej.navrh({"typ": "email", "kontakt": warm["id"], "predmet": "Re: demo", "text": "Ahoj Evo, co úterý v 10?"})
ok(e["stav"] == "schvaleno", "odpověď člověku, který se ozval, jde sama")
ok(prodej.navrh({"typ": "sms", "kontakt": warm["id"], "komu": "777 123 456", "text": "x"})["stav"] == "ceka", "SMS vždy čeká")
try: prodej.kontakt_uloz({"id": warm["id"], "telefon": "12"}); ok(False, "telefon")
except ValueError: ok(True, "neplatný telefon odmítnut")
# odeslání e-mailu přes Mail (bez Macu → chyba, návrh zůstane schválený)
import posta
sent = []
posta.posli_email = lambda a, b, c: sent.append((a, b, c)) or "E-mail odeslán z aplikace Mail na %s." % a
r = prodej.handle("odeslat", {"id": e["id"]}, sp)
ok(r.startswith("ODESLÁNO") and sent[0][0] == "eva@firma.cz" and sent[0][1] == "Re: demo", "schválený e-mail odešel přes Mail")
ok(prodej.polozka(e["id"])["stav"] == "odeslano", "e-mail zapsán jako odeslaný")
# úprava e-mailu v kartě včetně předmětu
cold2 = prodej.kontakt_uloz({"jmeno": "Jiná firma", "sit": "email", "email": "info@jina.cz"})
f = prodej.navrh({"typ": "email", "kontakt": cold2["id"], "predmet": "A", "text": "B"})
prodej.rozhodnuti(f["id"], "approve", "Předmět: Nový předmět\n\nNový text")
ok(prodej.polozka(f["id"])["predmet"] == "Nový předmět" and prodej.polozka(f["id"])["text"] == "Nový text", "úprava předmětu i textu e-mailu")
# schválit vše
k3 = prodej.kontakt_uloz({"jmeno": "A3", "sit": "x"}); k4 = prodej.kontakt_uloz({"jmeno": "A4", "sit": "x"})
prodej.navrh({"typ": "osloveni", "kontakt": k3["id"], "text": "a"}); prodej.navrh({"typ": "osloveni", "kontakt": k4["id"], "text": "b"})
prodej.z_okna({"action": "approve_all"}, sp)
ok(not [x for x in prodej.fronta() if x["stav"] == "ceka"], "schválit vše")
# strop 0 = bez stropu
prodej.LIMITY["prispevek"] = 0
ok(prodej.zbyva("prispevek", "tiktok") > 1000, "strop 0 = bez stropu")
# nápad: ticho = jede, ne = nechce, a už se nenabízí
class Ask(Sp):
    def __init__(s, ans): Sp.__init__(s); s.overlay.ask = lambda q, timeout=0: ans
ok("pusť se" in prodej.handle("nabidni_napad", {"napad": "Reels s ukázkou"}, Ask(None)), "nápad bez odpovědi → hned do toho")
ok("Nedělej" in prodej.handle("nabidni_napad", {"napad": "Slevová akce"}, Ask("ne")), "nápad: ne")
ok("odmítl" in prodej.handle("nabidni_napad", {"napad": "Slevová akce"}, Ask(None)), "odmítnutý nápad se znovu nenabízí")
ok(prodej.prikaz("účet") == ("ucet", None), "příkaz účet")

# --- AI ovládá AI, web
import cizi_ai, tvorweb
ok(cizi_ai.kod_z_odpovedi("Tady:\n```html\n<!doctype html><html>x</html>\n```\nhotovo").startswith("<!doctype"), "kód z odpovědi AI")
ok(tvorweb.prikaz("Vytvoř mi web: kavárna v Brně") == ("web", "kavárna v Brně") and tvorweb.prikaz("uprav web: větší logo")[1].startswith("ÚPRAVA"), "příkaz vytvoř/uprav web")
rel = tvorweb.uloz("index.html", '<html><body onload="x()"><script>alert(1)</script><a href="javascript:x">a</a><h1>Káva u Jana</h1></body></html>')
html = open(tvorweb.P("index.html")).read()
ok("<script" not in html and "onload" not in html and "javascript:" not in html and "Káva" in html, "web bez skriptů")
calls = []
tvorweb.publikuj = lambda a: calls.append(a) or "https://srv/w/%s/" % a
prodej.PO_SCHVALENI["web"] = tvorweb._po_schvaleni
class FakeSpider(Sp):
    def __init__(s): Sp.__init__(s)
    def _in_safari(s, fn): return True, "Káva u Jana"
we = tvorweb.WebExtra({"id": "chatgpt", "rezim": "sam"})
r = we.handle("zverejnit_web", {"adresa": "kava-jan"}, FakeSpider())
ok(calls == ["kava-jan"] and "venku" in r, "web jde ven sám (%s)" % r[:60])
we.posledni = "```html\n<!doctype html><html><body><h1>Nová</h1></body></html>\n```"
ok("Uloženo" in we.handle("uloz_web", {"z_odpovedi": True}, FakeSpider()) and "Nová" in open(tvorweb.P("index.html")).read(), "uložení kódu z odpovědi AI bez přepisování")
ok("NÁHLED" in we.handle("nahled_webu", {}, FakeSpider()), "náhled webu")
# profil: AI a pokyny z karty
obchod.z_okna({"ai": "gemini", "rezim": "spolu", "pokyny": "kavárna"}, sp)
pp = obchod.profil()
ok(pp["ai"] == {"id": "gemini", "rezim": "spolu"} and pp["pokyny_web"] == "kavárna", "AI a pokyny v profilu")
ok(obchod.z_okna({"create_web": True}, sp) == "web", "tlačítko Vytvořit web")
ok("Gemini" in obchod.profil_cs(), "AI zákazníka je v zadání obchodníka")
ok("zeptej_se_ai" in obchod.Extra.names, "obchodník umí používat AI zákazníka")
print("\n%d chyb" % fails)
sys.exit(1 if fails else 0)
