import os, sys, tempfile, json
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.environ["SRC"])
import ucty, obchod

tmp = tempfile.mkdtemp()
obchod.BASE = tmp
fails = 0
def ok(c, msg):
    global fails
    if not c:
        fails += 1; print("FAIL", msg)
    else:
        print("ok  ", msg)

# --- domény, hesla, příkazy
ok(ucty.domena("https://accounts.etsy.com/signin") == "etsy.com", "doména z URL")
ok(ucty.domena("shop.example.co.uk") == "example.co.uk", "dvouúrovňová doména")
ok(ucty.stejna_domena("www.canva.com", "https://canva.com/x") and not ucty.stejna_domena("canva.com.evil.io", "canva.com"),
   "stejná doména / podvržená doména")
h = ucty.nove_heslo()
ok(len(h) == 20 and any(c.isupper() for c in h) and any(c.islower() for c in h) and any(c.isdigit() for c in h)
   and any(c in "-_!@#%+" for c in h), "silné heslo")
ok(len({ucty.nove_heslo() for _ in range(50)}) == 50, "hesla se neopakují")
ok(ucty.prikaz("založ mi účet na Canvě") == ("ucet", "Canvě"), "příkaz založ účet")
ok(ucty.prikaz("Zaregistruj mě na etsy.com") == ("ucet", "etsy.com"), "příkaz zaregistruj")
ok(ucty.prikaz("vytvoř nový účet: gumroad.com") == ("ucet", "gumroad.com"), "příkaz vytvoř nový účet")
ok(ucty.prikaz("účty") == ("ucty", ""), "příkaz účty")
ok(ucty.prikaz("vytvoř web pro kavárnu") is None and ucty.prikaz("najdi filmy") is None, "jiné úkoly nejsou účty")

# --- ověřovací e-maily
src = ("From: Canva <no-reply@account.canva.com>\nSubject: =?utf-8?q?V=C3=A1=C5=A1_ov=C4=9B=C5=99ovac=C3=AD_k=C3=B3d?=\n"
       "Date: Fri, 18 Dec 2026 01:10:00 +0000\nMIME-Version: 1.0\nContent-Type: multipart/alternative; boundary=b\n\n"
       "--b\nContent-Type: text/plain; charset=utf-8\nContent-Transfer-Encoding: quoted-printable\n\n"
       "Ahoj, tv=C5=AFj ov=C4=9B=C5=99ovac=C3=AD k=C3=B3d je 482913. Plat=C3=AD 10 minut. =C2=A9 2026 Canva\n"
       "--b\nContent-Type: text/html; charset=utf-8\n\n"
       '<p>Kód: <b>482913</b></p><a href="https://www.canva.com/verify?t=abc&amp;u=1">Ověřit</a>'
       '<a href="https://www.canva.com/unsubscribe">Odhlásit</a><a href="https://evil.io/verify">x</a>\n--b--\n')
z = ucty.rozeber(src)
ok("482913" in z["text"] and z["predmet"] == "Váš ověřovací kód", "rozebraný e-mail (QP, utf-8 předmět)")
spam = ucty.rozeber("From: Shop <info@jiny.cz>\nSubject: Sleva 2026\n\nKód slevy 123456")
v = ucty.vyber_overovaci([spam, z], "canva.com")
ok(v and v["kod"] == "482913", "kód z e-mailu služby (ne rok, ne cizí e-mail)")
ok(v and v["odkaz"] == "https://www.canva.com/verify?t=abc&u=1", "ověřovací odkaz jen na doménu služby")
ok(ucty.vyber_overovaci([spam], "canva.com") is None, "cizí e-mail se nebere")
ok(ucty.najdi_kod("Copyright 2026, Praha 11000") is None, "rok ani PSČ nejsou kód")

# --- celý průběh s falešným prohlížečem (skutečná stránka v Chromiu)
store = {}
ucty.keychain_uloz = lambda dom, login, heslo: store.__setitem__((dom, login), heslo)
ucty.keychain_heslo = lambda dom, login=None: store.get((dom, login)) if login else next(
    (v for (d, _), v in store.items() if d == dom), None)
ucty.nacti_postu = lambda minut=30: [spam, z]
os.environ["TVOR_JMENO"] = "Pavel Test"; os.environ["TVOR_EMAIL"] = "pavel@example.com"

from playwright.sync_api import sync_playwright
PAGE = """<form><input name=jmeno><input name=email><input id=p1 type=password><input id=p2 type=password>
<input type=password style="display:none" id=skryte></form>
<div id=kod><input maxlength=1><input maxlength=1><input maxlength=1><input maxlength=1><input maxlength=1><input maxlength=1></div>"""

class Ov:
    overlay_pid = None; proc = None
class Sp:
    def __init__(s, page): s.page = page; s.overlay = Ov(); s.asked = []; s.answer = True; s.opened = []; s.cards = []
    def my_browser(s): return None
    def confirm(s, q): s.asked.append(q); return s.answer
    def say(s, m): pass
    def stash(s, *a, **k): s.cards.append(a)
    def open(s, url): s.opened.append(url); return "otevřeno"

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get("PW_CHROME") or None)
    page = b.new_page()
    page.route("https://www.canva.com/**", lambda r: r.fulfill(body=PAGE, content_type="text/html"))
    page.route("https://canva.com.evil.io/**", lambda r: r.fulfill(body=PAGE, content_type="text/html"))
    page.goto("https://www.canva.com/signup")
    sp = Sp(page)

    out = ucty.handle("ucet_zacit", {"sluzba": "Canva", "url": "https://www.canva.com"}, sp)
    ok("pavel@example.com" in out and "Pavel Test" in out, "začátek vrátí údaje majitele")

    sp.answer = False
    out = ucty.handle("ucet_vypln_heslo", {"nove": True}, sp)
    ok("nepovolil" in out and page.input_value("#p1") == "" and not store, "bez Ano se heslo nevyplní ani nevytvoří")
    sp.answer = True
    out = ucty.handle("ucet_vypln_heslo", {"nove": True}, sp)
    heslo = store.get(("canva.com", "pavel@example.com"))
    ok(heslo and page.input_value("#p1") == heslo and page.input_value("#p2") == heslo, "heslo vyplněno do obou polí")
    ok(page.input_value("#skryte") == "", "skryté pole se nevyplní")
    ok(heslo not in out and "www.canva.com" in sp.asked[-1], "mozek heslo nevidí; dotaz ukazuje doménu")
    n = len(sp.asked)
    ucty.handle("ucet_vypln_heslo", {"nove": False}, sp)
    ok(len(sp.asked) == n and page.input_value("#p1") == heslo, "na schválené doméně se neptá znovu, použije uložené")

    out = ucty.handle("ucet_overeni", {}, sp)
    ok("kód" in out and "482913" not in out and "www.canva.com" in out, "ověření: kód i odkaz (kód mozek nevidí)")
    out = ucty.handle("ucet_vypln_kod", {}, sp)
    kod = "".join(page.eval_on_selector_all("#kod input", "es => es.map(e => e.value)"))
    ok(kod == "482913", "kód rozepsaný do 6 políček")
    ucty.handle("ucet_otevri_odkaz", {}, sp)
    ok(sp.opened == ["https://www.canva.com/verify?t=abc&u=1"], "otevře ověřovací odkaz")

    out = ucty.handle("ucet_hotovo", {"sluzba": "Canva", "url": "https://www.canva.com", "poznamka": "na náhledy videí"}, sp)
    d = json.load(open(os.path.join(tmp, "obchod", "ucty.json")))
    ok(d["ucty"][0]["domena"] == "canva.com" and d["ucty"][0]["login"] == "pavel@example.com"
       and heslo not in json.dumps(d), "účet zapsán bez hesla")
    out = ucty.handle("ucet_zacit", {"sluzba": "Canva", "url": "https://canva.com"}, sp)
    ok("už je" in out, "druhý účet na stejné službě nezaloží")
    ok("Canva" in ucty.ucty_cs(), "seznam účtů")

    # podvržená doména: kód ani uložené heslo se nevyplní
    page.goto("https://canva.com.evil.io/login")
    out = ucty.handle("ucet_vypln_kod", {}, sp)
    ok("nevyplním" in out, "kód se nevyplní na cizí doméně")
    n = len(sp.asked)
    out = ucty.handle("ucet_vypln_heslo", {"nove": False}, sp)
    ok(page.input_value("#p1") == "" and ("nemám" in out or "nepovolil" in out or len(sp.asked) > n),
       "heslo canva.com se nevyplní na canva.com.evil.io")
    b.close()

print("chyb:", fails)
sys.exit(1 if fails else 0)
