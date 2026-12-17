# -*- coding: utf-8 -*-
"""
tvor_server.py – mozek Tvora pro zákazníky.

Zákazník nemá žádný Anthropic klíč. Tvor u něj posílá dotazy sem (klíč zákazníka „tvor_…“ v hlavičce x-api-key,
jako by to byl běžný Anthropic klíč) a server je s tvým klíčem přepošle na Claude API. Cestou:
  - ověří klíč zákazníka a jeho předplatné,
  - pustí jen modely, které jeho plán obsahuje,
  - hlídá měsíční strop (v dolarech podle skutečné spotřeby) a tempo (dotazů za minutu),
  - zapíše spotřebu (tokeny a cenu) ke každému zákazníkovi.
Navíc hostuje weby, které Tvor zákazníkovi vytvoří (/w/<adresa>/), a umí Stripe (platba → klíč, zrušení → vypnutí).

Spuštění:
  pip install -r requirements.txt
  export ANTHROPIC_API_KEY=sk-ant-…            # tvůj klíč – zákazník ho nikdy nevidí
  export TVOR_ADMIN_HESLO=…                     # pro /admin (přehled zákazníků a spotřeby)
  uvicorn tvor_server:app --host 0.0.0.0 --port 8080
  nebo lokálně:  python tvor_server.py            (načte server/.env, poslouchá na 127.0.0.1:8080;
                                                  TVOR_HOST / TVOR_PORT to změní)

Zákazníci z příkazové řádky:
  python tvor_server.py pridej jan@firma.cz start     → vypíše klíč tvor_…
  python tvor_server.py plan jan@firma.cz pro
  python tvor_server.py vypni jan@firma.cz
  python tvor_server.py prehled
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

try:                                    # server/.env (ANTHROPIC_API_KEY=…, TVOR_ADMIN_HESLO=…) – necommituje se
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

DB_PATH = os.getenv("TVOR_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tvor.db"))
WEB_DIR = os.getenv("TVOR_WEBY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "weby"))
ANTHROPIC_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
VEREJNA_ADRESA = os.getenv("TVOR_ADRESA", "").rstrip("/")         # https://tvor.tvoje-domena.cz (pro odkazy na weby)

# Ceny $/1M tokenů (vstup, výstup, zápis do cache, čtení z cache). Uprav, když se ceník změní.
CENY = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
}

# Plány: měsíční strop v USD (skutečná cena API), povolené modely, dotazů za minutu, weby.
PLANY = {
    "zkouska": {"strop_usd": 2.0, "modely": ["claude-haiku-5-5", "claude-sonnet-5-5"], "za_minutu": 20, "webu": 1},
    "start": {"strop_usd": 15.0, "modely": ["claude-haiku-5-5", "claude-sonnet-5-5"], "za_minutu": 30, "webu": 1},
    "pro": {"strop_usd": 50.0, "modely": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"], "za_minutu": 60, "webu": 3},
}
try:
    PLANY.update(json.loads(os.getenv("TVOR_PLANY") or "{}"))
except ValueError:
    pass
STRIPE_PLANY = {}                       # Stripe price id → plán, např. TVOR_STRIPE_CENY='{"price_123":"start"}'
try:
    STRIPE_PLANY = json.loads(os.getenv("TVOR_STRIPE_CENY") or "{}")
except ValueError:
    pass

MAX_TELO = 20 * 1024 * 1024
MAX_WEB = 5 * 1024 * 1024
LOCK = threading.Lock()


# ---------------------------------------------------------------------------------------- databáze
def db():
    c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS zakaznik (
            id INTEGER PRIMARY KEY, email TEXT UNIQUE, klic_hash TEXT UNIQUE, klic_konec TEXT,
            plan TEXT, aktivni INTEGER DEFAULT 1, vznik TEXT, stripe_zakaznik TEXT, stripe_predplatne TEXT,
            stripe_session TEXT, klic_jednou TEXT);
        CREATE TABLE IF NOT EXISTS spotreba (
            id INTEGER PRIMARY KEY, zakaznik INTEGER, cas REAL, mesic TEXT, model TEXT,
            vstup INTEGER, vystup INTEGER, cache_zapis INTEGER, cache_cteni INTEGER, usd REAL);
        CREATE INDEX IF NOT EXISTS sp_mesic ON spotreba(zakaznik, mesic);
        CREATE TABLE IF NOT EXISTS web (
            adresa TEXT PRIMARY KEY, zakaznik INTEGER, zmena TEXT);
        """)


def _hash(klic):
    return hashlib.sha256(klic.encode("utf-8")).hexdigest()


def mesic():
    return time.strftime("%Y-%m", time.gmtime())


def novy_klic():
    return "tvor_" + secrets.token_urlsafe(32)


def pridej(email, plan="start", **stripe):
    if plan not in PLANY:
        raise ValueError("neznámý plán %s (máš: %s)" % (plan, ", ".join(PLANY)))
    klic = novy_klic()
    with LOCK, db() as c:
        row = c.execute("SELECT id FROM zakaznik WHERE email=?", (email,)).fetchone()
        if row:
            c.execute("UPDATE zakaznik SET klic_hash=?, klic_konec=?, plan=?, aktivni=1 WHERE id=?",
                      (_hash(klic), klic[-4:], plan, row["id"]))
        else:
            c.execute("INSERT INTO zakaznik(email, klic_hash, klic_konec, plan, aktivni, vznik) VALUES(?,?,?,?,1,?)",
                      (email, _hash(klic), klic[-4:], plan, time.strftime("%Y-%m-%d %H:%M")))
        for k in ("stripe_zakaznik", "stripe_predplatne", "stripe_session"):
            if stripe.get(k):
                c.execute("UPDATE zakaznik SET %s=? WHERE email=?" % k, (stripe[k], email))
    return klic


def zakaznik_podle_klice(klic):
    if not klic or not klic.startswith("tvor_"):
        return None
    with db() as c:
        return c.execute("SELECT * FROM zakaznik WHERE klic_hash=?", (_hash(klic),)).fetchone()


def utraceno(zid, m=None):
    with db() as c:
        r = c.execute("SELECT COALESCE(SUM(usd),0) s, COUNT(*) n FROM spotreba WHERE zakaznik=? AND mesic=?",
                      (zid, m or mesic())).fetchone()
    return float(r["s"]), int(r["n"])


def cena(model, u):
    base = re.sub(r"-\d{8}$", "", model or "")
    p = CENY.get(base) or CENY["claude-opus-5-5"]                # neznámý model = počítat dráž
    return (u.get("input_tokens", 0) * p[0] + u.get("output_tokens", 0) * p[1] +
            u.get("cache_creation_input_tokens", 0) * p[2] + u.get("cache_read_input_tokens", 0) * p[3]) / 1e6


def zapis(zid, model, u):
    usd = cena(model, u)
    with LOCK, db() as c:
        c.execute("INSERT INTO spotreba(zakaznik, cas, mesic, model, vstup, vystup, cache_zapis, cache_cteni, usd) "
                  "VALUES(?,?,?,?,?,?,?,?,?)",
                  (zid, time.time(), mesic(), model, int(u.get("input_tokens", 0) or 0), int(u.get("output_tokens", 0) or 0),
                   int(u.get("cache_creation_input_tokens", 0) or 0), int(u.get("cache_read_input_tokens", 0) or 0), usd))
    return usd


_TEMPO = {}


def tempo_ok(zid, za_minutu):
    now = time.time()
    with LOCK:
        q = [t for t in _TEMPO.get(zid, []) if now - t < 60]
        if len(q) >= za_minutu:
            _TEMPO[zid] = q
            return False
        q.append(now)
        _TEMPO[zid] = q
    return True


# ---------------------------------------------------------------------------------------- aplikace
app = FastAPI(title="Tvor – mozek", docs_url=None, redoc_url=None)
init_db()
_http = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=20.0))


def chyba(status, typ, zprava):
    """Chyba ve tvaru Anthropic API – SDK v Tvorovi ji pozná a česky vypíše."""
    return JSONResponse({"type": "error", "error": {"type": typ, "message": zprava}}, status_code=status)


def overit(request):
    klic = request.headers.get("x-api-key") or ""
    if not klic:
        auth = request.headers.get("authorization") or ""
        klic = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    z = zakaznik_podle_klice(klic.strip())
    if z is None:
        return None, chyba(401, "authentication_error", "Klíč Tvora neplatí. Zkontroluj ho, nebo napiš o nový.")
    if not z["aktivni"]:
        return None, chyba(403, "permission_error", "Předplatné Tvora je pozastavené. Obnov ho, a jedeme dál.")
    return z, None


def _hlavicky(request):
    h = {"x-api-key": os.environ.get("ANTHROPIC_API_KEY", ""), "content-type": "application/json",
         "anthropic-version": request.headers.get("anthropic-version") or "2023-06-01"}
    if request.headers.get("anthropic-beta"):
        h["anthropic-beta"] = request.headers["anthropic-beta"]
    return h


@app.post("/v1/messages")
async def messages(request: Request):
    z, err = overit(request)
    if err:
        return err
    plan = PLANY.get(z["plan"]) or PLANY["zkouska"]
    raw = await request.body()
    if len(raw) > MAX_TELO:
        return chyba(413, "request_too_large", "Dotaz je moc velký.")
    try:
        body = json.loads(raw)
    except ValueError:
        return chyba(400, "invalid_request_error", "Neplatný JSON.")
    if body.get("stream"):
        return chyba(400, "invalid_request_error", "Streamování server Tvora zatím nepodporuje.")
    model = str(body.get("model") or "")
    if model not in plan["modely"]:
        model = plan["modely"][-1] if any(m in model for m in ("opus", "sonnet", "fable")) else plan["modely"][0]
        body["model"] = model                       # model mimo plán → nejbližší povolený, ne chyba
    s, _ = utraceno(z["id"])
    if s >= plan["strop_usd"]:
        return chyba(403, "permission_error", "Tvor tento měsíc vyčerpal svůj plán. Zvyš si plán, nebo počkej na nový měsíc.")
    if not tempo_ok(z["id"], plan["za_minutu"]):
        return chyba(429, "rate_limit_error", "Moc dotazů najednou – chvilku počkej.")
    url = ANTHROPIC_URL + "/v1/messages" + ("?beta=true" if request.query_params.get("beta") else "")
    try:
        r = await _http.post(url, content=json.dumps(body), headers=_hlavicky(request))
    except httpx.HTTPError as e:
        return chyba(502, "api_error", "Claude teď neodpovídá (%s)." % type(e).__name__)
    if r.status_code == 200:
        try:
            out = r.json()
            zapis(z["id"], out.get("model") or model, out.get("usage") or {})
        except ValueError:
            pass
    hdr = {k: v for k, v in r.headers.items() if k.lower() in ("request-id", "retry-after", "content-type")}
    return Response(content=r.content, status_code=r.status_code, headers=hdr)


@app.get("/v1/models")
async def models(request: Request):
    z, err = overit(request)
    if err:
        return err
    plan = PLANY.get(z["plan"]) or PLANY["zkouska"]
    data = [{"type": "model", "id": m, "display_name": m, "created_at": "2026-01-01T00:00:00Z"} for m in plan["modely"]]
    return {"data": data, "has_more": False, "first_id": data[0]["id"], "last_id": data[-1]["id"]}


@app.get("/tvor/ucet")
async def ucet(request: Request):
    z, err = overit(request)
    if err:
        return err
    plan = PLANY.get(z["plan"]) or PLANY["zkouska"]
    s, n = utraceno(z["id"])
    return {"email": z["email"], "plan": z["plan"], "aktivni": bool(z["aktivni"]), "dotazu": n,
            "vycerpano_procent": round(100 * s / plan["strop_usd"]) if plan["strop_usd"] else 0,
            "modely": plan["modely"]}


# ---------------------------------------------------------------------------------------- weby zákazníků
ADRESA_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
SOUBOR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}\.(html|css|txt|png|jpg|jpeg|svg|webp)$")
TYPY = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8", "txt": "text/plain; charset=utf-8",
        "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "svg": "image/svg+xml", "webp": "image/webp"}
CSP = "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; script-src 'none'; frame-ancestors 'none'"


@app.post("/tvor/web/{adresa}")
async def nahraj_web(adresa: str, request: Request):
    """{"soubory": {"index.html": "<html>…", "logo.png": "base64:…"}} → web na /w/<adresa>/"""
    z, err = overit(request)
    if err:
        return err
    adresa = adresa.lower()
    if not ADRESA_RE.match(adresa):
        return chyba(400, "invalid_request_error", "Adresa webu: 3–40 znaků, jen a-z, 0-9 a pomlčka.")
    raw = await request.body()
    if len(raw) > MAX_WEB * 1.4:
        return chyba(413, "request_too_large", "Web je moc velký (max 5 MB).")
    try:
        soubory = json.loads(raw).get("soubory") or {}
    except (ValueError, AttributeError):
        return chyba(400, "invalid_request_error", "Neplatný JSON.")
    if "index.html" not in soubory or not isinstance(soubory, dict) or len(soubory) > 40:
        return chyba(400, "invalid_request_error", "Web potřebuje index.html (a nejvýš 40 souborů).")
    with LOCK, db() as c:
        row = c.execute("SELECT zakaznik FROM web WHERE adresa=?", (adresa,)).fetchone()
        if row and row["zakaznik"] != z["id"]:
            return chyba(409, "invalid_request_error", "Tahle adresa už je obsazená – zkus jinou.")
        mine = c.execute("SELECT COUNT(*) n FROM web WHERE zakaznik=? AND adresa<>?", (z["id"], adresa)).fetchone()["n"]
        if not row and mine >= (PLANY.get(z["plan"]) or PLANY["zkouska"]).get("webu", 1):
            return chyba(403, "permission_error", "Tvůj plán už další web nedovolí.")
    import base64
    data = {}
    for name, obsah in soubory.items():
        if not SOUBOR_RE.match(str(name)):
            return chyba(400, "invalid_request_error", "Nepovolený název souboru: %s" % str(name)[:60])
        obsah = str(obsah)
        data[name] = base64.b64decode(obsah[7:]) if obsah.startswith("base64:") else obsah.encode("utf-8")
    if sum(len(v) for v in data.values()) > MAX_WEB:
        return chyba(413, "request_too_large", "Web je moc velký (max 5 MB).")
    d = os.path.join(WEB_DIR, adresa)
    tmp = d + ".novy"
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for name, b in data.items():
        with open(os.path.join(tmp, name), "wb") as f:
            f.write(b)
    shutil.rmtree(d + ".stary", ignore_errors=True)
    if os.path.isdir(d):
        os.rename(d, d + ".stary")
    os.rename(tmp, d)
    with LOCK, db() as c:
        c.execute("INSERT OR REPLACE INTO web(adresa, zakaznik, zmena) VALUES(?,?,?)", (adresa, z["id"], time.strftime("%Y-%m-%d %H:%M")))
    base = VEREJNA_ADRESA or str(request.base_url).rstrip("/")
    return {"url": "%s/w/%s/" % (base, adresa)}


@app.get("/w/{adresa}/{soubor:path}")
async def web(adresa: str, soubor: str = ""):
    soubor = soubor or "index.html"
    if not ADRESA_RE.match(adresa) or not SOUBOR_RE.match(soubor):
        return Response("Nenalezeno", status_code=404)
    p = os.path.join(WEB_DIR, adresa, soubor)
    if not os.path.isfile(p):
        return Response("Nenalezeno", status_code=404)
    with open(p, "rb") as f:
        b = f.read()
    return Response(b, media_type=TYPY[soubor.rsplit(".", 1)[1]],
                    headers={"content-security-policy": CSP, "x-content-type-options": "nosniff"})


@app.get("/w/{adresa}")
async def web_koren(adresa: str):
    return Response(status_code=308, headers={"location": "/w/%s/" % adresa})


# ---------------------------------------------------------------------------------------- Stripe
def stripe_podpis_ok(raw, hlavicka, secret, tolerance=300):
    try:
        parts = dict(p.split("=", 1) for p in hlavicka.split(","))
        t = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - t) > tolerance:
        return False
    sig = hmac.new(secret.encode(), ("%d." % t).encode() + raw, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(sig, v.split("=", 1)[1]) for v in hlavicka.split(",") if v.startswith("v1="))


@app.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    raw = await request.body()
    if not secret or not stripe_podpis_ok(raw, request.headers.get("stripe-signature", ""), secret):
        return Response(status_code=400)
    ev = json.loads(raw)
    obj = (ev.get("data") or {}).get("object") or {}
    typ = ev.get("type")
    if typ == "checkout.session.completed":
        email = (obj.get("customer_details") or {}).get("email") or obj.get("customer_email")
        plan = (obj.get("metadata") or {}).get("plan") or "start"
        if email:
            klic = pridej(email.lower(), plan if plan in PLANY else "start", stripe_zakaznik=obj.get("customer"),
                          stripe_predplatne=obj.get("subscription"), stripe_session=obj.get("id"))
            with LOCK, db() as c:                       # klíč se ukáže jednou na stránce po zaplacení
                c.execute("UPDATE zakaznik SET klic_jednou=? WHERE email=?", (klic, email.lower()))
    elif typ in ("customer.subscription.deleted", "customer.subscription.paused"):
        with LOCK, db() as c:
            c.execute("UPDATE zakaznik SET aktivni=0 WHERE stripe_predplatne=?", (obj.get("id"),))
    elif typ in ("customer.subscription.resumed", "customer.subscription.updated"):
        if obj.get("status") in ("active", "trialing"):
            with LOCK, db() as c:
                c.execute("UPDATE zakaznik SET aktivni=1 WHERE stripe_predplatne=?", (obj.get("id"),))
            items = ((obj.get("items") or {}).get("data") or [])
            price = ((items[0] if items else {}).get("price") or {}).get("id")
            if price in STRIPE_PLANY:
                with LOCK, db() as c:
                    c.execute("UPDATE zakaznik SET plan=? WHERE stripe_predplatne=?", (STRIPE_PLANY[price], obj.get("id")))
    return {"ok": True}


@app.get("/hotovo", response_class=HTMLResponse)
async def hotovo(session_id: str = ""):
    """Sem přesměruje Stripe po zaplacení (success_url …/hotovo?session_id={CHECKOUT_SESSION_ID}). Klíč ukáže jen jednou."""
    klic = None
    if re.fullmatch(r"cs_[A-Za-z0-9_]{10,200}", session_id or ""):
        with LOCK, db() as c:
            row = c.execute("SELECT klic_jednou FROM zakaznik WHERE stripe_session=?", (session_id,)).fetchone()
            if row and row["klic_jednou"]:
                klic = row["klic_jednou"]
                c.execute("UPDATE zakaznik SET klic_jednou=NULL WHERE stripe_session=?", (session_id,))
    text = ("<p>Tvůj klíč (ulož si ho, víc se neukáže):</p><pre style='font-size:18px;user-select:all'>%s</pre>"
            "<p>Spusť Tvora a vlož klíč do okénka (Cmd+V).</p>" % klic) if klic else \
        "<p>Platba proběhla. Pokud se klíč neukázal, obnov stránku za pár vteřin, nebo nám napiš.</p>"
    return "<!doctype html><meta charset=utf-8><title>Tvor</title><body style='font-family:system-ui;max-width:560px;margin:60px auto'>" \
           "<h1>Díky! 🕷️</h1>%s</body>" % text


# ---------------------------------------------------------------------------------------- přehled pro tebe
@app.get("/admin", response_class=HTMLResponse)
async def admin(request: Request):
    heslo = os.getenv("TVOR_ADMIN_HESLO")
    auth = request.headers.get("authorization", "")
    if not heslo or not hmac.compare_digest(auth, "Bearer " + heslo):
        return Response("Přihlas se: Authorization: Bearer <TVOR_ADMIN_HESLO>", status_code=401)
    return "<pre>%s</pre>" % prehled_text().replace("&", "&amp;").replace("<", "&lt;")


def prehled_text():
    out = ["%-32s %-8s %-6s %10s %8s" % ("email", "plán", "aktivní", "utraceno $", "dotazů")]
    celkem = 0.0
    with db() as c:
        rows = c.execute("SELECT * FROM zakaznik ORDER BY id").fetchall()
    for z in rows:
        s, n = utraceno(z["id"])
        celkem += s
        out.append("%-32s %-8s %-6s %10.2f %8d" % (z["email"][:32], z["plan"], "ano" if z["aktivni"] else "ne", s, n))
    out.append("Celkem tento měsíc: $%.2f" % celkem)
    return "\n".join(out)


# ---------------------------------------------------------------------------------------- příkazová řádka
if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["pridej"] and len(a) >= 2:
        print(pridej(a[1].lower(), a[2] if len(a) > 2 else "start"))
    elif a[:1] == ["plan"] and len(a) == 3:
        with db() as c:
            c.execute("UPDATE zakaznik SET plan=? WHERE email=?", (a[2], a[1].lower()))
        print("ok")
    elif a[:1] in (["vypni"], ["zapni"]) and len(a) == 2:
        with db() as c:
            c.execute("UPDATE zakaznik SET aktivni=? WHERE email=?", (1 if a[0] == "zapni" else 0, a[1].lower()))
        print("ok")
    elif a[:1] == ["prehled"]:
        print(prehled_text())
    elif a[:1] in ([], ["spust"], ["serve"]):
        import uvicorn
        if not os.getenv("ANTHROPIC_API_KEY"):
            print("⚠️  Chybí ANTHROPIC_API_KEY (dej ho do server/.env) – dotazy na Claude budou končit chybou.")
        uvicorn.run(app, host=os.getenv("TVOR_HOST", "127.0.0.1"), port=int(os.getenv("TVOR_PORT", "8080")))
    else:
        print(__doc__)
