# Sada živých úkolů: každý úkol N× přes run_live.sh, pak ověření skutečného výsledku (Poznámky, soubor, Mail…).
# Použití: python3 sada.py <kolo-od> <kolo-do> [úkoly oddělené čárkou]
import json, os, subprocess, sys, glob
HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.expanduser("~/Documents")
EMAIL = os.environ.get("TVOR_TEST_EMAIL", "")
TASKS = {
    "poznamky": "Najdi na apple.com/cz cenu nejlevnějšího Macu mini a zapiš ji do nové poznámky v aplikaci Poznámky s názvem „Tvor test {n}“.",
    "tabulka": "Najdi 3 největší česká města podle počtu obyvatel a zapiš je jako tabulku (město a počet obyvatel, každé na nový řádek) do nového dokumentu v TextEditu. Ulož ho do složky Dokumenty pod názvem tvor-test-{n}.",
    "email": "V aplikaci Mail připrav nový e-mail na adresu " + EMAIL + " s předmětem „Tvor test {n}“ a v textu krátce napiš dnešní předpověď počasí pro Prahu. NEODESÍLEJ ho – ulož ho jako koncept.",
    "facebook": "Na Facebooku připrav pro stránku HalyTexas příspěvek o tom, proč je plachtová hala dobrá na sklad (2–3 věty). NEZVEŘEJŇUJ ho – nech ho jako koncept nebo neodeslaný a napiš mi, kde ho najdu. Na začátek textu dej „Tvor test {n}“.",
    "chatgpt": "Zeptej se ChatGPT na chatgpt.com (jsem tam přihlášený), jaké jsou 3 hlavní výhody plachtových hal, a jeho odpověď mi shrň ve 3 bodech.",
}
def osa(script):
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=60)
    return r.stdout.strip()
def check(kind, n, r):
    a = r.get("answer") or ""
    claimed = not r.get("timeout") and not a.lstrip().startswith("⚠️")
    if kind == "poznamky":
        body = osa('tell application "Notes" to get plaintext of (notes whose name contains "Tvor test %d")' % n)
        real = "Kč" in body or any(ch.isdigit() for ch in body)
    elif kind == "tabulka":
        fs = glob.glob(os.path.join(DOCS, "tvor-test-%d*" % n)) + glob.glob(os.path.join(DOCS, "*", "tvor-test-%d*" % n))
        txt = ""
        for f in fs:
            try: txt += subprocess.run(["textutil", "-convert", "txt", "-stdout", f], capture_output=True, text=True).stdout
            except Exception: pass
        real = "Praha" in txt and "Brno" in txt
    elif kind == "email":
        subj = osa('tell application "Mail" to get subject of messages of drafts mailbox')
        real = ("Tvor test %d" % n) in subj
    elif kind == "facebook":
        real = None                       # stav na Facebooku nejde ověřit zvenku – jen to, co tvrdí
    else:
        real = claimed and r.get("pc_steps", 0) > 0 and a.count("\n") >= 2
    return claimed, real
a, b = int(sys.argv[1]), int(sys.argv[2])
kinds = sys.argv[3].split(",") if len(sys.argv) > 3 else list(TASKS)
for n in range(a, b + 1):
    for k in kinds:
        out = os.path.join(HERE, "vysledky.jsonl")
        before = sum(1 for _ in open(out)) if os.path.exists(out) else 0
        subprocess.run([os.path.join(HERE, "run_live.sh"), "%s-%d" % (k, n), TASKS[k].format(n=n), "480"])
        lines = open(out).read().splitlines()
        r = json.loads(lines[-1]) if len(lines) > before else {"timeout": True}
        claimed, real = check(k, n, r)
        rec = {"kolo": n, "ukol": k, "s": r.get("s"), "tvrdi_hotovo": claimed, "skutecne": real,
               "pc_kroku": r.get("pc_steps"), "pc_model_s": r.get("pc_model_s"), "pc_akce_s": r.get("pc_akce_s"),
               "odpoved": (r.get("answer") or "")[:400], "timeout": bool(r.get("timeout"))}
        with open(os.path.join(HERE, "hodnoceni.jsonl"), "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps({k2: rec[k2] for k2 in ("kolo", "ukol", "s", "tvrdi_hotovo", "skutecne", "pc_kroku")}, ensure_ascii=False), flush=True)
