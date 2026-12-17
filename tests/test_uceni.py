# Samoučení: tvor udělá úkol → trenér (Claude) napíše chyby a lekce → tvor podle nich příště pracuje.
# Denní limit API, stopka.  Spuštění: agent/.venv/bin/python tests/test_uceni.py agent
import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
from types import SimpleNamespace as NS
import uceni as U
U.BASE = tempfile.mkdtemp()
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

ok(U.prikaz("uč se") == ("sezeni", (0, None)) and U.prikaz("Uč se 5") == ("sezeni", (5, None)), "„uč se“, „uč se 5“")
ok(U.prikaz("uč se: najdi kurz eura") == ("sezeni", (1, "najdi kurz eura")), "„uč se: úkol“")
ok(U.prikaz("uč se stop")[0] == "vypni" and U.prikaz("co ses naučil")[0] == "zprava", "stop / zpráva")
ok(U.prikaz("najdi, jak se učit anglicky") is None, "běžný úkol není příkaz")

ok(U.pridej_lekce(["Když stránka vrátí 404, vyber jiný výsledek hledání.", "Když stránka vrátí 404, vyber jiný výsledek hledání!"]) == 1,
   "lekce bez duplicit")
ok("NAUČENO Z TRÉNINKU" in U.prompt_text() and "404" in U.prompt_text(), "lekce jdou do promptu")

class FakeClient:
    def __init__(s, text): s.text = text; s.calls = []
    @property
    def messages(s): return s
    def create(s, **kw):
        s.calls.append(kw)
        return NS(content=[NS(type="text", text=s.text)], usage=NS(input_tokens=1000, output_tokens=200))
fc = FakeClient('Tady je: {"hodnoceni": 4, "chyby": ["krok 3 otevřel vymyšlenou adresu"], "lekce": ["Otevírej jen URL z výsledků hledání."], "dalsi_ukol": "najdi dva články o čaji", "navrh_kodu": "kontrolovat 404"}')
z = U.zaznam("najdi články", [{"name": "open_url", "args": {"url": "https://x.cz/blog"}, "out": "404", "err": False, "s": 2.0}], "hotovo", "dokončeno", 12)
h = U.kontrola(fc, "m", z, snimek=b"\x89PNG")
ok(h["lekce"] == ["Otevírej jen URL z výsledků hledání."] and h["dalsi_ukol"] == "najdi dva články o čaji", "trenér: JSON → lekce a další úkol")
ok(any(c.get("type") == "image" for c in fc.calls[0]["messages"][0]["content"]), "trenér dostane i snímek obrazovky")
ok(U.dnes()["tokeny"] == 1200, "spotřeba tokenů se počítá (%s)" % U.dnes()["tokeny"])
U.uloz_vysledek(z, h)
ok(os.path.exists(os.path.join(U.BASE, "navrhy.md")) and os.path.exists(os.path.join(U.BASE, "denik.jsonl")), "návrh kódu a deník uložené")

# smyčka: 3 kola, úkol pro další kolo dává trenér; stopka
runs = []
def beh(ukol): runs.append(ukol); return U.zaznam(ukol, [], "x", "dokončeno", 1), None
n = [0]
def kontroluj(z, img):
    n[0] += 1; return {"chyby": ["c%d" % n[0]], "lekce": ["Lekce číslo %d: dělej věci pořádně." % n[0]], "dalsi_ukol": "úkol %d" % (n[0] + 1)}
out = U.sezeni(3, "první úkol", beh, kontroluj, lambda t: None, lambda: False)
ok(runs == ["první úkol", "úkol 2", "úkol 3"] and "3 kol" in out and "Lekce číslo 3" in out, "3 kola, další úkol od trenéra (%s)" % runs)
runs.clear()
out = U.sezeni(5, "a", beh, kontroluj, lambda t: None, lambda: len(runs) >= 2)
ok(len(runs) == 2 and "zastaveno" in out, "stopka (Esc) ukončí učení")

U.DENNI_TOKENY = 1500; U.pricti(400)
runs.clear()
out = U.sezeni(5, "a", beh, kontroluj, lambda t: None, lambda: False)
ok(runs == [] and "limit API" in out, "denní limit: učení se nespustí, když je vyčerpaný")
U.DENNI_TOKENY = 400000; U.DENNI_KOLA = U.dnes()["kola"] + 1
runs.clear()
out = U.sezeni(5, "a", beh, kontroluj, lambda t: None, lambda: False)
ok(len(runs) == 1 and "kol učení" in out, "denní limit kol")

U.DENNI_KOLA = 0; runs.clear(); stops = iter([False] * 9 + [True] * 9)
out = U.sezeni(0, "a", beh, kontroluj, lambda t: None, lambda: next(stops))
ok(len(runs) >= 4 and "zastaveno" in out, "„uč se“ bez čísla jede pořád, dokud Esc (%d kol)" % len(runs))

# kontrola kódem: čísla a adresy z odpovědi proti CELÝM výstupům (i stránkám, které web_search čte sám)
tr = [{"name": "web_search", "args": {"query": "kurz eura"}, "out": json.dumps({"query": "kurz eura",
       "results": [{"url": "https://www.kurzy.cz/kurzy-men/", "title": "x"}],
       "read": ["Kurz EUR dnes 24,49 Kč, nákup 24,368 a prodej 24,612. " + "x" * 900]}, ensure_ascii=False)}]
ov = U.overeni("Euro stojí 24,49 Kč (nákup 24,368, prodej 24,612), zdroj https://www.kurzy.cz/kurzy-men/.", tr)
ok(not ov["cisla_chybi"] and not ov["url_chybi"], "čísla přečtená přes web_search jsou doložená (%s)" % ov)
ov = U.overeni("Euro stojí 25,10 Kč, viz https://www.cnb.cz/kurzy", tr)
ok(ov["cisla_chybi"] == ["25,10"] and ov["url_chybi"] == ["https://www.cnb.cz/kurzy"], "vymyšlené číslo a adresa se chytí")
ok(U.prectene(tr)[0]["url"].startswith("https://www.kurzy.cz") and U.prectene(tr)[0]["znaku"] > 900,
   "trenér vidí, co web_search opravdu přečetl")
import agent as A
pol = A.P if hasattr(A, "P") else None
import permissions as P
ok("NAUČENO Z TRÉNINKU" in A.system_for(P.Policy(dict(P.FACTORY))), "lekce jsou v promptu tvora")
before = U.dnes()["tokeny"]
A._with_thinking(lambda **kw: NS(content=[], usage=NS(input_tokens=50, output_tokens=5)), {"model": "x"})
ok(U.dnes()["tokeny"] == before + 55, "každé volání API tvora se započítá do denního limitu")

# --- průběžný dozor: každých ~10 s, při odchylce hned oprava, finish neprojde, dokud to není správně --------
U.DENNI_TOKENY = 0; U.DENNI_KOLA = 0
U.nastav_dozor(True)
answers = ['{"ok": false, "chyba": "otevírá vymyšlenou adresu", "oprava": "vezmi URL z výsledků hledání", "lekce": "Adresy neodhaduj."}',
           '{"ok": true}']
class SeqClient:
    def __init__(s): s.n = 0
    @property
    def messages(s): return s
    def create(s, **kw):
        t = answers[min(s.n, len(answers) - 1)]; s.n += 1
        return NS(content=[NS(type="text", text=t)], usage=NS(input_tokens=10, output_tokens=5))
now = [0.0]
dz = U.Dozor(SeqClient(), "m", "najdi články", interval=10, clock=lambda: now[0])
tr = [{"name": "web_search", "args": {}, "out": "", "err": False}]
ok(not dz.kdy(tr), "před 10 s se nekontroluje")
now[0] = 10.5
ok(dz.kdy(tr), "po 10 s ano")
fix = dz.zkontroluj(tr)
ok(fix and "ZASTAVIL" in fix and dz.blokuje_konec(), "odchylka → oprava a zákaz dokončit")
ok(not dz.kdy(tr), "bez nového kroku se znovu nekontroluje")
tr.append({"name": "open_url", "args": {"url": "z výsledků"}, "out": "", "err": False})
ok(dz.kdy(tr), "otevřená chyba → kontrola hned po dalším kroku (nečeká 10 s)")
ok(dz.zkontroluj(tr) is None and dz.blokuje_konec() is None and "Adresy neodhaduj." in U.prompt_text(),
   "opraveno → pustí dál a pravidlo si zapamatuje")

# dozor uvnitř úkolu tvora
import agent as A2
A2.snimek_obrazovky = lambda *a, **k: None
answers[:] = ['{"ok": false, "chyba": "čte cookie text", "oprava": "zavři lištu", "lekce": "Cookie lištu zavři hned."}', '{"ok": true}']
class Ov:
    def take_hints(s): return []
    def send(s, *a, **k): return True
said = []
sp = NS(tree=None, _last_search=None, busy=False, overlay=Ov(), mood=lambda m: None, note=lambda t: None,
        thinking=lambda on: None, my_browser=lambda: None, say=lambda t: said.append(t), search=lambda q: [{"url": "https://a.cz"}])
def tu(name, inp, i): return NS(type="tool_use", name=name, input=inp, id="t%d" % i)
script = [[tu("web_search", {"query": "káva"}, 1)], [tu("finish", {"answer": "x", "status": "odpoved"}, 2)],
          [tu("web_search", {"query": "káva 2"}, 3)], [tu("finish", {"answer": "hotovo", "status": "odpoved"}, 4)]]
seen = []
def fake_ask(client, messages, policy=None, extra=None):
    seen.append(messages[-1]); return NS(content=script[len(seen) - 1], stop_reason="tool_use")
A2.ask_claude = fake_ask
U.DOZOR_S = 0.0001
r = A2.run_task(SeqClient(), sp, "najdi články o kávě")
txt = json.dumps([m["content"] for m in seen if m.get("role") == "user"], ensure_ascii=False, default=str)
ok("TRENÉR TĚ ZASTAVIL" in txt and "Ještě nekonči" not in txt and r["answer"] == "x" or r["answer"] == "hotovo",
   "dozor v úkolu: tvor dostal opravu hned po kroku (%s)" % r["answer"])
ok(any("Trenér" in x for x in said), "tvor ukáže v bublině, co mu trenér vytkl")

# odevzdání: trenér ověří odpověď proti krokům (záznam: „porovnal jsem tři články“ bez jediného otevřeného)
answers[:] = ['{"ok": false, "chyba": "tvrdí, že přečetl 3 články, ale žádný neotevřel", "oprava": "otevři je přes read_pages", "lekce": "Nepiš přečetl, když jsi neotevřel."}', '{"ok": true}']
seen.clear(); said.clear()
script[:] = [[tu("web_search", {"query": "káva"}, 1)], [tu("finish", {"answer": "Porovnal jsem tři články…", "status": "odpoved"}, 2)],
             [tu("web_search", {"query": "káva 2"}, 3)], [tu("finish", {"answer": "Tři přečtené články: …", "status": "odpoved"}, 4)]]
U.DOZOR_S = 999
r = A2.run_task(SeqClient(), sp, "najdi tři články o kávě a porovnej je")
txt = json.dumps([m["content"] for m in seen if m.get("role") == "user"], ensure_ascii=False, default=str)
ok(r["answer"].startswith("Tři přečtené") and "Ještě nekonči: trenér" in txt,
   "vymyšlené „porovnal jsem tři články“ trenér při odevzdání nepustí (%s)" % r["answer"][:30])

print("\n%s (%d chyb)" % ("VŠE OK" if not fails else "CHYBY", fails))
sys.exit(1 if fails else 0)
