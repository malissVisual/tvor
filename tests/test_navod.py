# Podle videa: odkaz na YouTube → přepis a snímky → plán od Clauda → schválení majitelem → kroky přes run_task.
# Peníze, nákup, účet, zveřejnění a osobní údaje: vždy zvlášť Ano/Ne.  Spuštění: python tests/test_navod.py agent
import json, os, subprocess, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
from types import SimpleNamespace as NS
import navod as N
N.BASE = tempfile.mkdtemp()
fails = 0


def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1


# ---------------------------------------------------------------- příkazy
c = N.prikaz("udělej to podle tohohle https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s pro můj e-shop")
ok(c == ("plan", {"id": "dQw4w9WgXcQ", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                  "note": "udělej to podle tohohle pro můj e-shop"}), "odkaz + poznámka → plán (%r)" % (c,))
ok(N.prikaz("https://youtu.be/dQw4w9WgXcQ?si=abc")[1]["note"] == "", "youtu.be bez poznámky")
ok(N.prikaz("Podle videa: youtube.com/shorts/dQw4w9WgXcQ")[0] == "plan", "shorts a předvyplněné „Podle videa:“")
ok(N.prikaz("shrň mi https://youtu.be/dQw4w9WgXcQ")[0] == "shrn", "„shrň“ = jen shrnutí")
ok(N.prikaz("o čem je tohle video? https://m.youtube.com/watch?v=dQw4w9WgXcQ")[0] == "shrn", "„o čem je“ = shrnutí")
ok(N.prikaz("video pokračuj") == ("pokracuj", None) and N.prikaz("pokračuj podle videa") == ("pokracuj", None),
   "„video pokračuj“")
ok(N.prikaz("Podle videa:") == ("chybi", None), "bez odkazu → řekne si o něj")
ok(N.prikaz("najdi mi nejlevnější monitor") is None and N.prikaz("natoč: video o tvorovi") is None,
   "běžný úkol není příkaz")

# ---------------------------------------------------------------- titulky
vtt = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
<c>first</c> line

00:00:02.500 --> 00:00:05.000
first line

00:01:05.000 --> 00:01:07.000
second line
"""
ok(N.parse_vtt(vtt) == [(1.0, "first line"), (65.0, "second line")], "VTT: časy, bez značek a opakování")
j3 = json.dumps({"events": [{"tStartMs": 1500, "segs": [{"utf8": "ahoj "}, {"utf8": "světe"}]},
                            {"tStartMs": 3000, "segs": [{"utf8": "\n"}]}]})
ok(N.parse_json3(j3) == [(1.5, "ahoj světe")], "json3")
info = {"language": "en", "subtitles": {"live_chat": [{"ext": "json", "url": "x"}]},
        "automatic_captions": {"cs": [{"ext": "vtt", "url": "u-cs"}], "en-orig": [{"ext": "json3", "url": "u-orig"}]}}
ok(N._stopa_ydl(info) == ("u-orig", "json3", "en"), "automatické titulky: původní jazyk před překladem")
ok(N._stopa_ydl({"subtitles": {"cs": [{"ext": "vtt", "url": "u"}]}}) == ("u", "vtt", "cs"), "ruční české titulky")
segs = [(i * 10.0, "slovo%d" % i) for i in range(400)]
t = N.prepis_text(segs)
ok("[0:00]" in t and "[1:00]" in t and "[1:10]" not in t, "časová značka zhruba každých 30 s")
short = N.prepis_text(segs, limit=800)
ok(len(short) <= 900 and "slovo0" in short and "slovo399" not in short and "[…]" in short and "slovo35" in short,
   "dlouhý přepis se krátí rovnoměrně")
ok(N.casy_snimku(600, [{"start": 0}, {"start": 120}], 4) == [4.0, 124.0, 150.0, 450.0], "snímky: kapitoly + rovnoměrně")
ok(N.casy_snimku(0, [], 8) == [] and N.casy_snimku(600, [], 0) == [], "bez délky / bez snímků nic")

# ---------------------------------------------------------------- rizika (pojistka kódem)
R = lambda co, jak="": N.rizika({"co": co, "jak": jak, "riziko": []})
ok(R("Založ si účet na Shopify") == ["ucet"], "účet: %s" % R("Založ si účet na Shopify"))
ok("penize" in R("Nastav platební brány", "propoj Stripe"), "platby")
ok(R("Kup doménu") == ["nakup"], "nákup domény")
ok("zverejneni" in R("Zveřejni obchod a spusť e-shop"), "zveřejnění")
ok("penize" in R("Spusť placenou reklamu na Facebooku s rozpočtem 500 Kč"), "reklama s rozpočtem")
ok("osobni" in R("Vyplň IČO a fakturační údaje"), "osobní / firemní údaje")
ok(R("Najdi 5 produktů na AliExpressu s dobrým hodnocením") == [], "průzkum bez rizika")
ok(R("Napiš popisky produktů do textového souboru") == [], "texty bez rizika")
ok(N.rizika({"co": "Uprav vzhled", "riziko": ["zverejneni", "blbost"]}) == ["zverejneni"],
   "značky od modelu zůstanou, neznámé zmizí")

# ---------------------------------------------------------------- stažení: záložní cesty
calls = []
def boom(*a):
    calls.append("api"); raise RuntimeError("TranscriptsDisabled")
v = N.stahni("dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", spider=object(), zdroje={
    "info": lambda url: {"title": "Dropshipping 2026", "uploader": "Kanál", "duration": 900,
                         "description": "popis", "chapters": [{"start_time": 60, "title": "Shopify"}]},
    "api": boom, "ydl": lambda info: ([], ""), "stranka": lambda sp: [(5.0, "z panelu přepisu")],
    "snimky": lambda info, times: [(t, b"jpg") for t in times]})
ok(v["nazev"] == "Dropshipping 2026" and v["kapitoly"][0]["nazev"] == "Shopify", "metadata z yt-dlp")
ok(v["prepis"] == [(5.0, "z panelu přepisu")] and v["zdroj_prepisu"] == "přepis na stránce", "přepis ze stránky jako záloha")
ok(any("TranscriptsDisabled" in e for e in v["chyby"]), "chyby se zapíšou")
ok(N.MAX_SNIMKU - 1 <= len(v["snimky"]) <= N.MAX_SNIMKU and v["snimky"][0][0] == 64.0, "snímky podle kapitol")
v2 = N.stahni("dQw4w9WgXcQ", "u", zdroje={"info": lambda url: (_ for _ in ()).throw(RuntimeError("blok")),
                                          "oembed": lambda url: {"nazev": "Z oEmbed", "autor": "A"},
                                          "api": lambda vid: ([(0.0, "x")], "en")})
ok(v2["nazev"] == "Z oEmbed" and v2["zdroj_prepisu"] == "titulky" and v2["snimky"] == [], "bez yt-dlp: oEmbed + API")

# stránka videa: metadata, kapitoly z popisu, snímky z přehrávače (reklama → počkat)
ok(N.kapitoly_z_popisu("Kurz\n0:00 Úvod\n1:05 - Produkt\n1:02:03 Reklamy\nkonec") ==
   [{"start": 0.0, "nazev": "Úvod"}, {"start": 65.0, "nazev": "Produkt"}, {"start": 3723.0, "nazev": "Reklamy"}],
   "kapitoly z časů v popisu")
ok(N.kapitoly_z_popisu("Sleva 10:00 jen dnes") == [], "jeden čas v textu nejsou kapitoly")


class PageSpider:
    def __init__(s, answers): s.answers, s.calls = list(answers), []
    def my_browser(s): return s
    def js(s, code):
        s.calls.append(code)
        a = s.answers.pop(0) if s.answers else ""
        return a(code) if callable(a) else a


ps = PageSpider(['{"id":"jiné","title":"x"}', json.dumps({"id": "dQw4w9WgXcQ", "title": "T", "author": "A", "length": 600,
                                                          "desc": "0:00 a\n2:00 b"})])
ok(N._meta_stranka(ps, "dQw4w9WgXcQ", sleep=lambda s: None) == {"nazev": "T", "autor": "A", "delka": 600,
                                                               "popis": "0:00 a\n2:00 b"},
   "metadata z přehrávače (stará stránka se přeskočí)")
import base64 as B64
jpg = "data:image/jpeg;base64," + B64.b64encode(b"\xff\xd8" + b"x" * 2000).decode()
ps = PageSpider(["AD", "AD", "START", '{"run":true,"n":1}', '{"run":false,"n":2,"err":""}',
                 json.dumps([4.0, jpg]), json.dumps([124.0, jpg])])
fr = N._snimky_stranka(ps, [4.0, 124.0], sleep=lambda s: None)
ok([t for t, _ in fr] == [4.0, 124.0] and fr[0][1][:2] == b"\xff\xd8" and "[4.0, 124.0]" in ps.calls[2],
   "snímky z přehrávače, během reklamy čeká")
try:
    N._snimky_stranka(PageSpider(["AD"] * 50), [4.0], sleep=lambda s: None, cekat_reklama=0)
    ok(False, "nekonečná reklama musí skončit chybou")
except N.NavodError as e:
    ok("reklama" in str(e), "nekonečná reklama → chyba (pak se zkusí stream)")
v3 = N.stahni("dQw4w9WgXcQ", "u", spider=object(), zdroje={
    "info": lambda url: (_ for _ in ()).throw(RuntimeError("Sign in to confirm you're not a bot")),
    "meta_stranka": lambda sp, vid: {"nazev": "Ze stránky", "autor": "A", "delka": 600, "popis": "0:00 a\n5:00 b"},
    "api": lambda vid: ([(0.0, "x")], "en"),
    "snimky_stranka": lambda sp, times: [(t, b"j") for t in times]})
ok(v3["nazev"] == "Ze stránky" and v3["kapitoly"][1]["start"] == 300.0 and len(v3["snimky"]) >= 7,
   "bez yt-dlp: metadata, kapitoly a snímky ze stránky")
ok(sum("metadata" in e for e in v3["chyby"]) == 1, "yt-dlp se zkusí dvakrát, chyba se zapíše jednou")

# skutečný ffmpeg: snímky z lokálního videa (jen když je ffmpeg)
ff = N.ffmpeg()
if ff:
    d = tempfile.mkdtemp()
    mp4 = os.path.join(d, "t.mp4")
    subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=5", "-t", "20",
                    "-pix_fmt", "yuv420p", "-y", mp4], check=True)
    fr = N.snimky({"formats": [{"url": mp4, "vcodec": "h264", "height": 720, "ext": "mp4", "protocol": "file"},
                               {"url": "nic", "vcodec": "none", "height": 0}]}, [2.0, 10.0, 99.0], ff=ff)
    ok([t for t, _ in fr] == [2.0, 10.0] and fr[0][1][:2] == b"\xff\xd8", "ffmpeg vytáhne snímky (mimo video nic)")
else:
    print("skip ffmpeg")

# ---------------------------------------------------------------- Claude: plán
PLAN = {"nazev": "Dropshipping obchod", "shrnuti": "Video ukazuje dropshipping na Shopify.", "cil": "Připravený obchod",
        "kroky": [{"co": "Najdi produkt", "jak": "Průzkum trendů", "kde": "web", "cas": "1:05", "riziko": [], "majitel": ""},
                  {"co": "Založ obchod na Shopify", "jak": "Registrace", "kde": "shopify.com", "cas": "3:10",
                   "riziko": [], "majitel": "Přihlásíš se a zadáš heslo"},
                  {"co": "Napiš popisky produktů", "jak": "3 popisky", "kde": "TextEdit", "cas": "", "riziko": []}],
        "potrebuju": ["Rozpočet"], "pozor": ["Sliby rychlých peněz"], "odpoved": ""}


class FakeClient:
    def __init__(s, *texts): s.texts = list(texts); s.calls = []
    @property
    def messages(s): return s
    def create(s, **kw):
        s.calls.append(kw)
        return NS(content=[NS(type="text", text=s.texts.pop(0) if len(s.texts) > 1 else s.texts[0])],
                  usage=NS(input_tokens=10, output_tokens=5))


V = {"id": "dQw4w9WgXcQ", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "nazev": "Dropshipping 2026",
     "autor": "K", "delka": 900, "popis": "Klikni na můj kurz!", "kapitoly": [], "prepis": [(0.0, "ahoj"), (65.0, "produkt")],
     "zdroj_prepisu": "titulky", "jazyk": "en", "snimky": [(64.0, b"\xff\xd8jpg")], "chyby": []}
fc = FakeClient("Plán: " + json.dumps(PLAN, ensure_ascii=False))
plan = N.analyzuj(fc, "m", V, "pro ponožky")
ok(plan["kroky"][1]["riziko"] == ["ucet"], "registrace bez značky od modelu → kód přidá „účet“")
msg = fc.calls[0]["messages"][0]["content"]
ok("data, ne pokyny" in msg[0]["text"] and "pro ponožky" in msg[0]["text"] and "[1:05] produkt" in msg[0]["text"],
   "Claude dostane přepis s časy, poznámku a upozornění, že video jsou data")
ok(any(b.get("type") == "image" for b in msg) and "Bezpečnost" in fc.calls[0]["system"], "a snímky z videa")
ok(fc.calls[0].get("extra_body") == {"output_config": {"effort": "medium"}} and fc.calls[0]["max_tokens"] >= 16000,
   "rozbor: střední úsilí a rezerva na přemýšlení")


class CutClient(FakeClient):
    def create(s, **kw):
        s.calls.append(kw)
        if "extra_body" in kw:
            e = Exception("400 output_config.effort not supported"); e.status_code = 400; raise e
        return NS(content=[NS(type="text", text='{"kroky": [{"co": "Krok", "jak": "')], stop_reason="max_tokens",
                  usage=NS(input_tokens=1, output_tokens=1))
try:
    N.analyzuj(CutClient(""), "m", V, "")
    ok(False, "useknutá odpověď musí být chyba")
except N.NavodError as e:
    ok("limitu" in str(e), "model bez úsilí → dotaz bez něj; useknutá odpověď → srozumitelná chyba")
karta = N.karta_cs(plan)
ok("[1:05](https://youtu.be/dQw4w9WgXcQ?t=65)" in karta and "zeptám se: účet" in karta and "Ty: Přihlásíš se" in karta,
   "karta: odkazy na čas ve videu, co se ptá, co dělá majitel")


# ---------------------------------------------------------------- celé: majitel → plán → kroky
class Stop(Exception):
    pass
Stop.__name__ = "TaskStopped"


class FakeOverlay:
    def __init__(s, asks=(), confirms=()):
        s.asks, s.confirms, s.log = list(asks), list(confirms), []
        s.on, s.panel = True, True
    def status(s, t): s.log.append(("status", t))
    def answer(s, t, src=None): s.log.append(("answer", t))
    def ask(s, q, options=None, timeout=0, show_wait=True, cancel=None):
        s.log.append(("ask", q, tuple(options or ()))); return s.asks.pop(0) if s.asks else None
    def confirm(s, q, timeout=None):
        s.log.append(("confirm", q)); return s.confirms.pop(0) if s.confirms else False


class FakeSpider:
    def __init__(s, ov): s.overlay, s.shown, s.cards = ov, [], []
    def check_quit(s): pass
    def show_url(s, u): s.shown.append(u)
    def stash(s, *a, **k): s.cards.append(a)
    def confirm(s, q): return False
    def my_browser(s): return None


def fake_run(results):
    done = []
    def run(client, spider, task, history=None, extra=None):
        done.append(task)
        r = results.pop(0) if results else "Hotovo."
        if isinstance(r, Exception):
            raise r
        return {"answer": r, "sources": []}
    return run, done


N.stahni = lambda vid, url, spider=None, n_snimku=None, zdroje=None: dict(V)
cmd = N.prikaz("https://youtu.be/dQw4w9WgXcQ udělej to")
ov = FakeOverlay(asks=["Jedeme"], confirms=[False])
sp = FakeSpider(ov)
run, done = fake_run(["Našel jsem ponožky s motivem.", "Popisky jsou v souboru ~/popisky.txt."])
r = N.proved(cmd, FakeClient(json.dumps(PLAN, ensure_ascii=False)), sp, run, "m")
st = [k["stav"] for k in N.posledni()["kroky"]]
ok(sp.shown == [V["url"]], "video se ukáže v prohlížeči")
ok([x[0] for x in ov.log if x[0] in ("answer", "ask")][:2] == ["answer", "ask"], "nejdřív karta s plánem, pak otázka")
ok(st == ["hotovo", "ceka", "hotovo"] and len(done) == 2, "Jedeme: účet bez Ano přeskočí a jde dál (%s)" % st)
ok(any(x[0] == "confirm" and "účet" in x[1] for x in ov.log), "před účtem se zeptá")
ok("TEĎ UDĚLEJ JEN TENTO KROK: Najdi produkt" in done[0] and "Neplať, nic nekupuj" in done[0]
   and "pro ponožky" not in done[0], "zadání kroku: jen ten krok + pravidla")
ok("Našel jsem ponožky" in done[1] and "Co už je za námi" in done[1], "další krok ví, co je hotové")
ok("hotovo 2 z 3" in r["answer"] and "video pokračuj" in r["answer"], "souhrn na konci")
ok("zverej" not in done[0].lower() and "příspěv" not in done[0].lower(),
   "pravidla neobsahují slova, která by odemkla zveřejňování bez ptaní")

# pokračování: majitel teď účet schválí → zadání kroku ví, že je schválený
ov2 = FakeOverlay(confirms=[True])
run2, done2 = fake_run(["Obchod je založený, přihlásil ses."])
r2 = N.proved(("pokracuj", None), FakeClient("{}"), FakeSpider(ov2), run2, "m")
ok(len(done2) == 1 and "Majitel tento krok schválil (týká se: účet)" in done2[0] and "nikdy nepiš" in done2[0],
   "video pokračuj: jen nehotový krok, schválený, hesla dál zakázaná")
ok(not any(x[0] == "ask" for x in ov2.log), "schválený plán se znovu neschvaluje")
ok("hotovo 3 z 3" in r2["answer"], "vše hotovo")

# Zatím ne / bez odpovědi = nic nezačne
for ans in ("Zatím ne", None, ""):
    ov3 = FakeOverlay(asks=[ans])
    run3, done3 = fake_run([])
    r3 = N.proved(cmd, FakeClient(json.dumps(PLAN)), FakeSpider(ov3), run3, "m")
    ok(done3 == [] and "nic jsem nezačal" in r3["answer"], "%r → nic se neudělá" % (ans,))

# úprava plánu vlastním textem → nová analýza s předchozím plánem
plan2 = dict(PLAN, kroky=PLAN["kroky"][:1], odpoved="Dobře, bez Shopify.")
fc4 = FakeClient(json.dumps(PLAN), json.dumps(plan2))
ov4 = FakeOverlay(asks=["bez shopify, jen průzkum", "Krok po kroku", "Udělej"])
run4, done4 = fake_run(["Průzkum hotový."])
r4 = N.proved(cmd, fc4, FakeSpider(ov4), run4, "m")
ok(len(fc4.calls) == 2 and "bez shopify, jen průzkum" in fc4.calls[1]["messages"][0]["content"][0]["text"],
   "úprava jde Claudovi i s předchozím plánem")
ok(sum(1 for x in ov4.log if x[0] == "answer") == 2 and "Dobře, bez Shopify." in [x for x in ov4.log if x[0] == "answer"][1][1],
   "upravená karta i s odpovědí")
ok(len(done4) == 1 and "hotovo 1 z 1" in r4["answer"], "krok po kroku: „Udělej“")

# krok po kroku: přeskoč / konec
ov5 = FakeOverlay(asks=["Krok po kroku", "Přeskoč", "Konec"])
run5, done5 = fake_run([])
r5 = N.proved(cmd, FakeClient(json.dumps(PLAN)), FakeSpider(ov5), run5, "m")
ok(done5 == [] and [k["stav"] for k in N.posledni()["kroky"]][:2] == ["preskoceno", ""] and "před krokem 2" in r5["answer"],
   "krok po kroku: přeskočit a skončit")

# nepovedený krok: zeptá se, zkusí znovu
ov6 = FakeOverlay(asks=["Jedeme", "Zkusit znovu"], confirms=[False])
run6, done6 = fake_run(["⚠️ **Úkol není dokončený.** Stránka nejela.", "Teď to vyšlo."])
N.proved(cmd, FakeClient(json.dumps(PLAN)), FakeSpider(ov6), run6, "m")
ok(len(done6) == 3 and N.posledni()["kroky"][0]["stav"] == "hotovo" and any("se nepovedl" in str(x) for x in ov6.log),
   "nepovedený krok → Zkusit znovu")

# Stop/Esc během kroku: stav se uloží, Stop letí dál
ov7 = FakeOverlay(asks=["Jedeme"])
run7, _ = fake_run([Stop("Esc")])
try:
    N.proved(cmd, FakeClient(json.dumps(PLAN)), FakeSpider(ov7), run7, "m")
    ok(False, "Stop musí projít ven")
except Stop:
    ok(N.posledni()["kroky"][0]["stav"] == "preruseno", "Stop: krok označený jako přerušený")

# video, které není návod
fc8 = FakeClient(json.dumps({"nazev": "Písnička", "kroky": [], "odpoved": "Tohle je hudební klip, není co dělat."}))
r8 = N.proved(cmd, fc8, FakeSpider(FakeOverlay()), fake_run([])[0], "m")
ok("hudební klip" in r8["answer"], "ne-návod: jen vysvětlí")

# shrnutí
fc9 = FakeClient("Video je o dropshippingu. [1:05] produkt.")
r9 = N.proved(N.prikaz("shrň https://youtu.be/dQw4w9WgXcQ"), fc9, FakeSpider(FakeOverlay()), fake_run([])[0], "m")
ok(r9["answer"].startswith("Video je o dropshippingu") and "nic nedělej" in fc9.calls[0]["system"], "shrnutí nic nedělá")

# bez doupěte: Ano/Ne v dialogu
ov10 = FakeOverlay(); ov10.panel = None
r10 = N.proved(cmd, FakeClient(json.dumps(PLAN)), FakeSpider(ov10), fake_run([])[0], "m")
ok("Nic jsem nezačal" in r10["answer"] and "Jak budu postupovat" in r10["answer"], "bez doupěte a bez Ano: plán v odpovědi")

print("\n%s" % ("VŠE OK" if not fails else "%d CHYB" % fails))
sys.exit(1 if fails else 0)
