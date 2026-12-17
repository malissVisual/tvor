"""Facebook za firmu: co Tvor smí sám a co jen na výslovné přání (permissions.py) a že se mu do práce
nepřimíchá naučený postup z jiného webu (dovednosti.py)."""
import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SRC", os.path.join(os.path.dirname(__file__), "..", "agent")))
import permissions as P
import dovednosti

fails = 0
def ok(c, msg):
    global fails
    print(("ok  " if c else "FAIL"), msg)
    fails += 0 if c else 1

FB = "Facebook – HalyTexas"
UKOL = ("Na Facebooku najdi příspěvek o jízdárně a napiš pod něj za HalyTexas krátký komentář. "
        "Nic nelajkuj, nesdílej, nesleduj a nepiš zprávy.")

def pol(publish_own=True, task=UKOL, publish=True):
    p = P.Policy({"publish_own": publish_own, "computer_control": True, "typing": True, "see_screen": True,
                  "confirm": "never"})
    p.publish_task, p.task_text = publish, task
    return p

def klik(p, title, okno=FB, app="Safari"):
    return p.check({"kind": "click", "app": {"name": app}, "window_title": okno,
                    "target": {"role": "AXButton", "title": title}})[0]

ok(klik(pol(), "Odeslat") == P.ALLOW, "komentář na Facebooku (Odeslat) projde bez ptaní, když o něj úkol žádá")
ok(klik(pol(), "Comment") == P.ALLOW, "tlačítko Comment také")
ok(klik(pol(publish=False), "Odeslat") == P.CONFIRM, "bez úkolu na příspěvky se Odeslat ptá")
ok(klik(pol(publish_own=False), "Odeslat") == P.CONFIRM, "bez „Zveřejňovat bez ptaní“ se Odeslat ptá")
ok(klik(pol(), "Odeslat", okno="Messenger | Facebook") == P.CONFIRM, "soukromá zpráva v Messengeru se ptá")
ok(klik(pol(), "Odeslat", okno="Gmail – Doručená pošta") == P.CONFIRM, "Odeslat mimo sociální síť se ptá")
ok(klik(pol(), "To se mi líbí") == P.CONFIRM, "lajk bez výslovného přání se ptá")
ok(klik(pol(), "Sledovat") == P.CONFIRM, "sledování bez výslovného přání se ptá")
ok(klik(pol(), "Přidat se ke skupině") == P.CONFIRM, "přidání do skupiny se ptá")
ok(klik(pol(), "Sdílet") == P.CONFIRM, "„nesdílej“ v úkolu není žádost o sdílení")
ok(klik(pol(task="Na Facebooku olajkuj příspěvky HalyTexas"), "To se mi líbí") == P.ALLOW, "lajk na výslovné přání")
ok(klik(pol(task="Nasdílej náš příspěvek na Facebooku"), "Sdílet") == P.ALLOW, "sdílení na výslovné přání")
ok(klik(pol(), "Komentář") == P.ALLOW, "otevřít pole komentáře je v pořádku")
ok(klik(pol(), "Koupit") == P.CONFIRM, "nákup se pořád ptá")

d = tempfile.mktemp()
json.dump([{"task": "Najdi na cnb.cz kurz eura v Safari", "note": "", "steps": ["klik Dock › Safari", "cmd+a", "cmd+v"]},
           {"task": "Napiš komentář na Facebooku pod příspěvek", "note": "pole Napište komentář, odeslat Enterem",
            "steps": ["klik pole komentáře"]}], open(d, "w"))
hits = [x["task"] for x in dovednosti.relevant("V Safari najdi na Facebooku příspěvek o jízdárně a napiš komentář", path=d)]
ok(hits == ["Napiš komentář na Facebooku pod příspěvek"], "k úkolu na Facebooku se nepřimíchá postup z cnb.cz")
ok([x["task"] for x in dovednosti.relevant("najdi kurz eura na cnb.cz", path=d)] == ["Najdi na cnb.cz kurz eura v Safari"],
   "postup z cnb.cz se k úkolu na cnb.cz pořád najde")
ok(dovednosti.relevant("najdi v Safari stránku", path=d) == [], "jen obecná slova (najdi, Safari, stránka) nestačí")

print("%d chyb" % fails)
sys.exit(1 if fails else 0)
