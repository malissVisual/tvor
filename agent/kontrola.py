"""Kontrola učení „jako kamarád u monitoru“: během každého kola tréninku každé 2 s vyfotí obrazovku a zapíše,
kde je pavouk, kde je kurzor majitele a co je vepředu.  Po kole z toho udělá report (kolik snímků byl pavouk
mimo okno, kde pracuje, jestli se hnul kurzor majitele, co se otevřelo) a nejvýmluvnější snímky dá na plochu do
~/Desktop/tvor-kontrola/kolo-N/.  Když Tvor ve webovém kole sáhne na majitelovu myš nebo pracuje v Safari /
Nastavení systému, hned ho zastaví (SIGTERM) – stejně jako to dělal člověk u monitoru.

Agent volá spust() při „uč se“ a kolo_zacina() / kolo_konci() kolem každého kola.  Samotná kontrola běží jako
samostatný proces (python3 kontrola.py), ať nebrzdí Tvora; skončí sama, když agent skončí.
Nic neklikne, nepíše a myší nehýbe – jen dívá a čte."""
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time

KOLO_FILE = "/tmp/tvor-kolo.json"
TORCKA_FILE = os.getenv("TVOR_TORCKA") or "/tmp/tvor-torcka.json"
PID_FILE = "/tmp/tvor-kontrola.pid"
REC_DIR = "/tmp/tvor-rec"
PLOCHA = os.path.expanduser("~/Desktop/tvor-kontrola")
HERE = os.path.dirname(os.path.abspath(__file__))
REPORTY = os.path.join(HERE, "doupe", "uceni", "kontrola.jsonl")      # vedle deníku učení (uceni.BASE)
KROK_S = float(os.getenv("TVOR_KONTROLA_KROK_S", "2"))
NECHAT_NAHRAVEK = 5
NECHAT_NA_PLOSE = 12
KURZOR_PX = 8.0                      # takhle daleko se kurzor majitele smí „chvět“
MAJITEL_S = 3.0                      # majitel sáhl na Mac před méně než N s → pohyb kurzoru je jeho
ZAKAZANE_VEPREDU = ("com.apple.Safari", "com.apple.systempreferences", "com.apple.SystemSettings",
                    "com.apple.SystemProfiler")
TVOR_APP = "com.google.Chrome"
IS_MAC = sys.platform == "darwin"


# ------------------------------------------------------------------ strana agenta (volá agent.py)
def _zije(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def spust():
    """Spustí kontrolu, když ještě neběží (jen na Macu)."""
    if not IS_MAC or os.getenv("TVOR_KONTROLA", "1").strip().lower() in ("0", "off", "ne", "false"):
        return False
    try:
        with open(PID_FILE) as f:
            if _zije(f.read().strip()):
                return True
    except OSError:
        pass
    try:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), str(os.getpid())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def _zapis_kolo(d):
    try:
        tmp = KOLO_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, KOLO_FILE)
    except OSError:
        pass


def _nacti(cesta, vychozi=None):
    try:
        with open(cesta) as f:
            return json.load(f)
    except (OSError, ValueError):
        return vychozi


def kolo_zacina(ukol, web):
    pred = _nacti(KOLO_FILE, {}) or {}
    _zapis_kolo({"n": int(pred.get("n") or 0) + 1, "ukol": str(ukol)[:300], "web": bool(web),
                 "start": time.time(), "konec": None, "pid": os.getpid()})


def kolo_konci():
    d = _nacti(KOLO_FILE, {}) or {}
    if d and not d.get("konec"):
        d["konec"] = time.time()
        _zapis_kolo(d)


# ------------------------------------------------------------------ měření (samotná kontrola)
def kurzor():
    try:
        import Quartz
        p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        return float(p.x), float(p.y)
    except Exception:
        return None


def vepredu():
    """(bundle id, název) aplikace vepředu.  Přes lsappinfo – NSWorkspace v procesu bez run loopu stav
    neobnovuje a vracel pořád to samé."""
    try:
        asn = subprocess.run(["/usr/bin/lsappinfo", "front"], capture_output=True, text=True, timeout=3).stdout.strip()
        if not asn:
            return "", ""
        out = subprocess.run(["/usr/bin/lsappinfo", "info", "-only", "bundleid", "-only", "name", asn],
                             capture_output=True, text=True, timeout=3).stdout
        return _lsappinfo_pole(out, "CFBundleIdentifier"), _lsappinfo_pole(out, "LSDisplayName")
    except Exception:
        return "", ""


def _lsappinfo_pole(out, klic):
    import re
    m = re.search(r'"%s"\s*=\s*"([^"]*)"' % re.escape(klic), out or "")
    return m.group(1) if m else ""


def pavouk_v_okne(px, py, zone, okraj=15.0):
    if not zone or px is None or py is None or px < 0:
        return None                                    # zóna není (aplikace Macu) – nehodnotí se
    x, y, w, h = zone
    return x - okraj <= px <= x + w + okraj and y - okraj <= py <= y + h + okraj


def vyhodnot(snimky, web):
    """snimky = [{"i", "t", "px", "py", "zone", "kurzor", "user", "front", "front_name"}] → report (dict)."""
    rep = {"snimku": len(snimky), "pavouk_mimo": [], "cizi_vepredu": [], "kurzor_pohyb": [], "zakazane": []}
    k0 = next((s["kurzor"] for s in snimky if s.get("kurzor")), None)
    for s in snimky:
        v = pavouk_v_okne(s.get("px"), s.get("py"), s.get("zone"))
        if v is True and web and s.get("front") and s["front"] != TVOR_APP:
            v = False                        # Tvorovo okno je pod cizím: pavouk sedí majiteli na jeho okně
        if v is False:
            rep["pavouk_mimo"].append(s["i"])
        if web and s.get("front") and s["front"] != TVOR_APP:
            rep["cizi_vepredu"].append((s["i"], s.get("front_name") or s["front"]))
        if web and s.get("front") in ZAKAZANE_VEPREDU:
            rep["zakazane"].append((s["i"], s.get("front_name") or s["front"]))
        k = s.get("kurzor")
        if k and k0 and s["t"] - float(s.get("user") or 0.0) > MAJITEL_S:   # myš majitele nikdy, ani v aplikacích
            if math.hypot(k[0] - k0[0], k[1] - k0[1]) > KURZOR_PX:
                rep["kurzor_pohyb"].append(s["i"])
        if k and s["t"] - float(s.get("user") or 0.0) <= MAJITEL_S:
            k0 = k                                      # majitel hýbe sám: nový výchozí bod
    hodnocene = [s for s in snimky if pavouk_v_okne(s.get("px"), s.get("py"), s.get("zone")) is not None]
    rep["pavouk_mimo_podil"] = round(len(rep["pavouk_mimo"]) / float(len(hodnocene)), 2) if hodnocene else None
    return rep


def poruseni(s, web, k0):
    """Okamžitý stop: sáhl na majitelovu myš (v každém kole), nebo je ve webovém kole vepředu Safari / Nastavení."""
    if web and s.get("front") in ZAKAZANE_VEPREDU:
        return "vepředu je %s" % (s.get("front_name") or s.get("front"))
    k = s.get("kurzor")
    if k and k0 and s["t"] - float(s.get("user") or 0.0) > MAJITEL_S and \
            math.hypot(k[0] - k0[0], k[1] - k0[1]) > 3 * KURZOR_PX:
        return "pohnul se kurzor majitele (%.0f, %.0f → %.0f, %.0f)" % (k0[0], k0[1], k[0], k[1])
    return None


def _readme(kolo, rep, vybrane):
    r = ["Kolo %s: %s" % (kolo.get("n"), kolo.get("ukol")),
         "Délka: %.0f s, snímků: %d" % ((kolo.get("konec") or time.time()) - kolo.get("start", time.time()),
                                         rep["snimku"]),
         "Pavouk mimo okno, kde pracuje: %d snímků%s" % (
             len(rep["pavouk_mimo"]), "" if rep["pavouk_mimo_podil"] is None else
             " (%d %%)" % round(100 * rep["pavouk_mimo_podil"])),
         "Vepředu cizí aplikace: %d snímků" % len(rep["cizi_vepredu"]),
         "Pohyb tvého kurzoru: %d snímků" % len(rep["kurzor_pohyb"])]
    if rep.get("stop"):
        r.append("ZASTAVENO: " + rep["stop"])
    r.append("")
    r += ["%s – %s" % (jm, proc) for jm, proc in vybrane]
    return "\n".join(r) + "\n"


def _uklid(slozka, nechat):
    try:
        d = sorted((os.path.join(slozka, x) for x in os.listdir(slozka)), key=os.path.getmtime)
    except OSError:
        return
    for x in d[:-nechat] if len(d) > nechat else []:
        shutil.rmtree(x, ignore_errors=True)


def uzavri(kolo, snimky, adr, stop=None):
    rep = vyhodnot(snimky, kolo.get("web"))
    rep.update(n=kolo.get("n"), ukol=kolo.get("ukol"), web=kolo.get("web"), start=kolo.get("start"),
               konec=kolo.get("konec"), stop=stop)
    try:
        os.makedirs(os.path.dirname(REPORTY), exist_ok=True)
        with open(REPORTY, "a") as f:
            f.write(json.dumps(rep, ensure_ascii=False) + "\n")
    except OSError:
        pass
    vyber = []                                          # nejvýmluvnější snímky: problémy, jinak konec kola
    for i in rep["pavouk_mimo"][:2]:
        vyber.append((i, "pavouk mimo okno"))
    for i, co in rep["cizi_vepredu"][:1]:
        vyber.append((i, "vepředu %s" % co))
    for i in rep["kurzor_pohyb"][:1]:
        vyber.append((i, "pohnul se tvůj kurzor"))
    if snimky:
        vyber.append((snimky[-1]["i"], "konec kola"))
    cil = os.path.join(PLOCHA, "kolo-%s" % kolo.get("n"))
    try:
        os.makedirs(cil, exist_ok=True)
        hotove = []
        for i, proc in vyber:
            src = os.path.join(adr, "%04d.jpg" % i)
            if os.path.exists(src):
                jm = "%04d.jpg" % i
                shutil.copy(src, os.path.join(cil, jm))
                hotove.append((jm, proc))
        with open(os.path.join(cil, "README.txt"), "w") as f:
            f.write(_readme(kolo, rep, hotove))
        _uklid(PLOCHA, NECHAT_NA_PLOSE)
    except OSError:
        pass
    _uklid(REC_DIR, NECHAT_NAHRAVEK)
    return rep


def smycka(agent_pid):
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))
    os.makedirs(REC_DIR, exist_ok=True)
    bezi, snimky, adr, k0, i = None, [], None, None, 0
    while _zije(agent_pid):
        kolo = _nacti(KOLO_FILE, {}) or {}
        aktivni = kolo.get("start") and not kolo.get("konec") and int(kolo.get("pid") or 0) == int(agent_pid)
        if bezi is not None and (not aktivni or kolo.get("n") != bezi.get("n")):
            hotove = _nacti(KOLO_FILE, {}) or {}
            uzavri(hotove if hotove.get("n") == bezi.get("n") else bezi, snimky, adr)
            bezi, snimky = None, []
        if aktivni and bezi is None:
            bezi, snimky, i = dict(kolo), [], 0
            adr = os.path.join(REC_DIR, "kolo-%s" % kolo.get("n"))
            os.makedirs(adr, exist_ok=True)
            k0 = kurzor()
        if bezi is not None:
            i += 1
            subprocess.run(["/usr/sbin/screencapture", "-x", "-C", "-t", "jpg", os.path.join(adr, "%04d.jpg" % i)],
                           timeout=10, check=False, capture_output=True)
            t = _nacti(TORCKA_FILE, {}) or {}
            fb, fn = vepredu()
            s = {"i": i, "t": time.time(), "px": t.get("px"), "py": t.get("py"), "zone": t.get("zone"),
                 "kurzor": kurzor(), "user": t.get("user") or 0.0, "front": fb, "front_name": fn}
            snimky.append(s)
            if s["kurzor"] and s["t"] - float(s["user"]) <= MAJITEL_S:
                k0 = s["kurzor"]
            why = poruseni(s, bezi.get("web"), k0)
            if why:
                try:
                    os.kill(int(agent_pid), signal.SIGTERM)       # jako člověk u monitoru: hned stop
                except OSError:
                    pass
                uzavri(dict(bezi, konec=time.time()), snimky, adr, stop=why)
                return why
        time.sleep(KROK_S)
    if bezi is not None:
        uzavri(dict(bezi, konec=time.time()), snimky, adr)
    return None


if __name__ == "__main__":
    try:
        smycka(int(sys.argv[1]))
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
