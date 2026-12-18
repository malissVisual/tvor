# Průchod F bez Macu: předvedená posloupnost → uložená dovednost s proměnnými, nové hodnoty se dosadí, soukromí
# (smyšlený tajný řetězec ani text zadání nejsou v souboru), oprava = nová verze, vypnutí, migrace starého formátu.
# Spuštění: python3 tests/test_dovednosti_verze.py agent
import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "agent")
os.environ.setdefault("SPIDER_NO_LOG", "1")
import dovednosti as D
import uceni as U

fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1

TAJNE = "TAJNE-HESLO-123"
d = tempfile.mkdtemp()
path = os.path.join(d, "dovednosti.json")

# --- 1. předvedení: změna pořadí položek v testovacím seznamu (krok s heslem, souřadnice, snímek) ---------------
zadani = "Prosím přesuň v testovacím seznamu položku „Mléko 2 l“ před položku „Chléb“ a výsledek pošli na eva.test@example.cz"
kroky = [
    {"akce": "klik", "role": "položka", "prvek": "Mléko 2 l", "aplikace": "Testovací seznam", "x": 412, "y": 233,
     "snimek": b"\x89PNG..."},
    {"akce": "tahni", "co": "Mléko 2 l", "kam": "nad „Chléb“", "x": 412, "y": 120},
    {"akce": "napsat", "pole": "Heslo", "text": TAJNE},
    {"akce": "napsat", "pole": "Poznámka", "text": "pořadí upraveno 18. 12."},
    "stiskl cmd+s",
    {"akce": "over", "text": "Mléko 2 l je v seznamu nad Chléb"},
]
rec = D.add(zadani, kroky, "heslo: %s, ulož do ~/Documents/seznam-test.txt" % TAJNE, path=path)
ok(rec and rec.get("id") and rec.get("zapnuto") is True and rec.get("aktivni") == 1, "dovednost uložená, zapnutá, verze 1")
raw = open(path, encoding="utf-8").read()
ok(TAJNE not in raw, "smyšlený tajný řetězec v souboru dovedností není")
ok(zadani not in raw and "Mléko" not in raw and "Chléb" not in raw and "eva.test@example.cz" not in raw,
   "text zadání ani konkrétní vstupy (názvy položek, e-mail) v souboru nejsou")
ok("seznam-test.txt" not in raw and "18. 12." not in raw and "pořadí upraveno" not in raw,
   "cesta k souboru a psaný text v souboru nejsou")
ok("412" not in raw and "PNG" not in raw and "snimek" not in raw, "souřadnice ani snímek se neuložily")
data = json.loads(raw)
ok(data.get("format") == 2 and len(data["dovednosti"]) == 1, "nový formát souboru (format 2)")
sk = data["dovednosti"][0]
v1 = sk["verze"][0]
ok("{promenna_" in sk["ucel"] and "testovacím seznamu" in sk["ucel"] and not sk["ucel"].lower().startswith("prosím"),
   "zobecněný účel s proměnnými (%s)" % sk["ucel"])
druhy = {p["druh"] for p in v1["promenne"]}
ok({"tajne", "email", "cesta"} <= druhy and all("hodnota" not in p for p in v1["promenne"]),
   "proměnné mají druh a popis, žádnou hodnotu (%s)" % sorted(druhy))
ok(any("přetáhni" in k for k in v1["kroky"]) and v1["ocekavani"] and "{promenna_" in v1["ocekavani"][0],
   "posloupnost významových akcí a očekávaný výsledek jako popis")

# --- 2. nové hodnoty (jiné názvy vstupních dat) se dosadí, tajné ne ------------------------------------------------
nove = "Přesuň v testovacím seznamu položku „Vejce“ před položku „Sýr“ a výsledek pošli na petr.test@example.cz"
txt = D.prompt_text(nove, path=path)
ok("NAUČENÉ OD MAJITELE" in txt, "dovednost se k podobnému úkolu nabídne")
ok("přetáhni „Vejce“ nad „Sýr“" in txt and "klikni na položka „Vejce“" in txt, "nové hodnoty dosazené do kroků")
ok("petr.test@example.cz" in txt and "očekávej: Vejce je v seznamu nad Sýr" in txt, "e-mail a očekávání s novými hodnotami")
ok(TAJNE not in txt and "NEVYPLŇUJ" in txt, "tajný údaj se modelu nedosadí ani neukáže")
ok("souřadnic" in txt and "bezpečně přeruš" in txt, "prompt: význam prvků místo souřadnic, bezpečné přerušení, když prvek chybí")
h = D.hodnoty(D.detail(rec["id"], path=path), "Přesuň v testovacím seznamu položku Jogurt před položku Máslo a výsledek pošli na a@b.cz")
ok(sorted(h.values()) == sorted(["Jogurt", "Máslo", "a@b.cz"]), "dosazení i bez uvozovek podle šablony (%s)" % h)

# --- 3. náhled, oprava = nová verze, návrat, vypnutí, smazání verze -----------------------------------------------
nh = D.nahled(rec["id"], path=path)
ok(nh and "verze 1 z 1" in nh and "přetáhni" in nh and TAJNE not in nh, "náhled dovednosti")
seznam = D.seznam(path=path)
ok(len(seznam) == 1 and seznam[0]["verze"] == 1 and seznam[0]["zapnuto"], "seznam dovedností")
v = D.oprav(rec["id"], kroky=D.detail(rec["id"], path=path)["verze"][0]["kroky"] + [
    {"akce": "klik", "role": "tlačítko", "prvek": "Uložit"}], pokyn="ukládej tlačítkem Uložit, heslo %s" % TAJNE,
    duvod="majitel doplnil uložení", path=path)
ok(v == 2, "oprava vytvoří verzi 2")
dd = D.detail(rec["id"], path=path)
ok(len(dd["verze"]) == 2 and dd["aktivni"] == 2 and len(dd["verze"][0]["kroky"]) == 5, "stará verze zůstala k návratu")
ok(TAJNE not in open(path, encoding="utf-8").read(), "ani oprava neuloží tajný údaj")
ok("„Uložit“" in D.prompt_text(nove, path=path), "model dostane opravenou (aktivní) verzi")
ok(D.vrat(rec["id"], 1, path=path) and "„Uložit“" not in D.prompt_text(nove, path=path), "návrat na verzi 1")
D.vrat(rec["id"], 2, path=path)
ok(D.vypni(rec["id"], path=path) and D.prompt_text(nove, path=path) == "" and D.relevant(nove, path=path) == [],
   "vypnutá dovednost se modelu nenabízí")
ok(D.seznam(path=path)[0]["zapnuto"] is False and len(D.seznam(path=path, jen_zapnute=True)) == 0,
   "vypnutá zůstane v seznamu (jako vypnutá)")
ok(D.zapni(rec["id"], path=path) and D.prompt_text(nove, path=path) != "", "zapnutí ji vrátí")
ok(D.smaz_verzi(rec["id"], 2, path=path) and D.detail(rec["id"], path=path)["aktivni"] == 1, "smazání aktivní verze → aktivní je zbylá")
ok(D.smaz_verzi(rec["id"], 1, path=path) and D.seznam(path=path) == [], "smazání poslední verze smaže dovednost")
ok(D.add("úkol", [], "", path=path) is None, "bez kroků i pokynu se nic neuloží")

# --- 4. migrace starého formátu (bez ztráty) ---------------------------------------------------------------------
old = os.path.join(d, "stare.json")
stare = [{"task": "Najdi na cnb.cz kurz eura v Safari", "note": "", "steps": ["klik Dock › Safari", "cmd+a", "cmd+v"],
          "at": "2025-05-01 10:00", "used": 3},
         {"task": "Napiš komentář na Facebooku pod příspěvek", "note": "pole Napište komentář, odeslat Enterem",
          "steps": ["klikl na pole „Napište komentář“ v aplikaci Safari", "napsal text (12 znaků)", "stiskl Enter"]}]
json.dump(stare, open(old, "w", encoding="utf-8"), ensure_ascii=False)
m = D.load(old)
ok(len(m) == 2 and all(x["verze"] and x["zapnuto"] for x in m), "starý soubor se načte (2 dovednosti)")
ok(m[0]["used"] == 3 and m[0]["verze"][0]["kroky"] == ["klik Dock › Safari", "cmd+a", "cmd+v"], "kroky a počítadlo zachované")
ok("{promenna_" in m[1]["verze"][0]["kroky"][1], "starý „napsal text (N znaků)“ → proměnná")
ok([x["task"] for x in D.relevant("najdi kurz eura na cnb.cz", path=old)] == ["Najdi na cnb.cz kurz eura v Safari"],
   "migrovaná dovednost se pořád najde")
ok(D.load(old)[0]["id"] == m[0]["id"], "id migrované dovednosti je stálé")
ok(D.vypni(m[0]["id"], path=old) and os.path.exists(old + ".v1.bak"), "první zápis odloží původní soubor (.v1.bak)")
ok(json.load(open(old, encoding="utf-8"))["format"] == 2 and len(D.load(old)) == 2, "po zápisu nový formát, nic neubylo")

# --- 5. lekce z učení: žádný text zadání ani tajný údaj ------------------------------------------------------------
U.BASE = tempfile.mkdtemp()
zad = "Přihlas se do testovacího účtu heslem %s a přesuň položku Mléko" % TAJNE
U.pridej_lekce(["Když pole Heslo chce %s, nech ho vyplnit majitele." % TAJNE, "Položky přesouvej tažením za úchyt."], zad)
lk = open(os.path.join(U.BASE, "lekce.json"), encoding="utf-8").read()
ok(TAJNE not in lk and zad not in lk and "Přihlas se" not in lk, "lekce bez tajného údaje a bez textu zadání")
ok("tažením" in U.prompt_text() and TAJNE not in U.prompt_text(), "lekce dál jdou do promptu")
json.dump([{"text": "Starší lekce o seznamu.", "ukol": "doslovné zadání majitele", "at": "x"}],
          open(os.path.join(U.BASE, "lekce.json"), "w", encoding="utf-8"), ensure_ascii=False)
U.pridej_lekce(["Další obecná lekce pro příště."])
ok("doslovné zadání" not in open(os.path.join(U.BASE, "lekce.json"), encoding="utf-8").read(),
   "starší lekce: text zadání se při dalším zápisu zahodí")
tr = [{"name": "nastav_hodnotu", "args": {"text": "Heslo", "hodnota": TAJNE}, "out": "nastaveno %s" % TAJNE},
      {"name": "use_computer", "args": {"task": "napiš heslo: %s" % TAJNE}, "out": "ok"}]
z = U.zaznam(zad, tr, "Hotovo, heslo %s" % TAJNE, "dokončeno", 3)
ok(TAJNE not in json.dumps(z, ensure_ascii=False), "záznam pro trenéra (data odeslaná modelu) bez tajného údaje")
U.do_deniku(z, {"chyby": ["psal %s" % TAJNE], "lekce": []})
dn = open(os.path.join(U.BASE, "denik.jsonl"), encoding="utf-8").read()
ok(TAJNE not in dn, "deník (diagnostika) bez tajného údaje")

print("\n%s (%d chyb)" % ("VŠE OK" if not fails else "CHYBY", fails))
sys.exit(1 if fails else 0)
