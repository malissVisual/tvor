import os, sys, json, subprocess
os.environ["TVOR_DB"] = "/tmp/tvor-test.db"
sys.path.insert(0, sys.argv[1])
import tvor_server as T
import anthropic, httpx
fails = 0
def ok(c, m):
    global fails
    print(("ok   " if c else "FAIL ") + m); fails += 0 if c else 1
k = T.pridej("jan@firma.cz", "start")
k2 = T.pridej("mini@firma.cz", "mini")
U = "http://127.0.0.1:9900"
c = anthropic.Anthropic(api_key=k, base_url=U, max_retries=0)
r = c.messages.create(model="claude-sonnet-5-5", max_tokens=50, messages=[{"role":"user","content":"hi"}])
ok(r.content[0].text == "ahoj", "SDK přes server dostal odpověď")
seen = json.load(open("/tmp/upstream_seen.json"))
ok(seen[-1]["key"] == "sk-ant-PAVEL", "nahoru jde Pavlův klíč, ne zákazníkův")
ok(len(c.models.list().data) == 2, "models.list funguje (validace klíče v Tvorovi)")
r = c.beta.messages.create(model="claude-opus-5-5", max_tokens=50, messages=[{"role":"user","content":"hi"}], betas=["computer-use-2025-11-24"])
seen = json.load(open("/tmp/upstream_seen.json"))
ok(seen[-1]["model"] == "claude-sonnet-5-5" and seen[-1]["beta"] == "computer-use-2025-11-24", "model mimo plán → nejbližší povolený; beta hlavička prošla")
s, n = T.utraceno(T.zakaznik_podle_klice(k)["id"])
ok(n == 2 and abs(s - 2 * (1000*2 + 200*10 + 5000*0.10)/1e6) < 1e-9, "spotřeba zapsaná (%.5f $)" % s)
try:
    anthropic.Anthropic(api_key="tvor_spatny", base_url=U, max_retries=0).messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role":"user","content":"x"}]); ok(False, "špatný klíč")
except anthropic.AuthenticationError as e:
    ok("neplatí" in str(e), "špatný klíč → 401 česky")
try:
    anthropic.Anthropic(api_key="sk-ant-xxx", base_url=U, max_retries=0).models.list(); ok(False, "sk klíč na serveru")
except anthropic.AuthenticationError:
    ok(True, "cizí sk- klíč server nepustí")
cm = anthropic.Anthropic(api_key=k2, base_url=U, max_retries=0)
cm.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role":"user","content":"x"}])
try:
    cm.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role":"user","content":"x"}]); ok(False, "strop")
except anthropic.PermissionDeniedError as e:
    ok("vyčerpal" in str(e), "měsíční strop → 403 česky (SDK to neopakuje)")
subprocess.run([sys.executable, os.path.join(sys.argv[1], "tvor_server.py"), "vypni", "jan@firma.cz"], env=dict(os.environ), check=True)
try:
    c.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role":"user","content":"x"}]); ok(False, "vypnutý")
except anthropic.PermissionDeniedError as e:
    ok("pozastavené" in str(e), "vypnuté předplatné → 403")
subprocess.run([sys.executable, os.path.join(sys.argv[1], "tvor_server.py"), "zapni", "jan@firma.cz"], env=dict(os.environ), check=True)
h = {"x-api-key": k}
r = httpx.post(U + "/tvor/web/jan-kava", json={"soubory": {"index.html": "<h1>Káva</h1>", "styl.css": "h1{color:red}"}}, headers=h)
ok(r.status_code == 200 and r.json()["url"].endswith("/w/jan-kava/"), "web nahraný")
g = httpx.get(U + "/w/jan-kava/")
ok(g.status_code == 200 and "Káva" in g.text and "script-src 'none'" in g.headers["content-security-policy"], "web se servíruje bez skriptů")
ok(httpx.get(U + "/w/jan-kava/../tvor.db").status_code != 200, "nejde ven ze složky")
r = httpx.post(U + "/tvor/web/jina-adresa", json={"soubory": {"index.html": "x"}}, headers=h)
ok(r.status_code == 403, "plán start = 1 web")
r = httpx.post(U + "/tvor/web/jan-kava", json={"soubory": {"index.html": "x"}}, headers={"x-api-key": k2})
ok(r.status_code == 409, "cizí adresu nejde přepsat")
u = httpx.get(U + "/tvor/ucet", headers=h).json()
ok(u["plan"] == "start" and u["dotazu"] == 2, "účet")
# stripe podpis
import hmac, hashlib, time
raw = b'{"x":1}'; sec = "whsec_t"; t = int(time.time())
sig = hmac.new(sec.encode(), b"%d." % t + raw, hashlib.sha256).hexdigest()
ok(T.stripe_podpis_ok(raw, "t=%d,v1=%s" % (t, sig), sec) and not T.stripe_podpis_ok(raw, "t=%d,v1=00" % t, sec), "Stripe podpis")
print("\n%d chyb" % fails); sys.exit(1 if fails else 0)
