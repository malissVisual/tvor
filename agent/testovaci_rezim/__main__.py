"""Spuštění testovacího režimu:  cd agent && python3 -m testovaci_rezim [--kontrola]

Vypíše použitý režim každého průchodu, vytvoří vzorová data v dočasné složce, spustí místní
HTTP server testovací stránky (127.0.0.1, volný port) a po Ctrl+C uklidí jen svá data.
--kontrola: vše připraví, vypíše a hned uklidí (pro automatické ověření).
Náhrada odesílání (průchod E) se připraví jen s TVOR_TESTOVACI_REZIM=1.
"""
import functools
import http.server
import json
import os
import sys
import threading

from . import REZIMY, data, nahrada_odesilani

STRANKA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stranka")


class _TichyHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def spust_server(adresar=STRANKA):
    """Spustí místní server stránky na 127.0.0.1 a volném portu; vrací (server, základní URL)."""
    handler = functools.partial(_TichyHandler, directory=adresar)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    kontrola = "--kontrola" in argv
    print("Tvor – TESTOVACÍ REŽIM (žádná provozní data, nic se skutečně neodesílá)")
    for pruchod, popis in REZIMY.items():
        print(f"  {pruchod}: {popis}")

    slozka = data.nova_slozka("rezim")
    try:
        a = data.vytvor_data_a(slozka)
        c = data.vytvor_dokument_c(slozka)
        cil = data.cil_b(slozka)
        server, url = spust_server()
        info = {"slozka": slozka, "A": a, "B": {"stranka": url + "index.html", "cil": cil}, "C": c}
        if nahrada_odesilani.testovaci_rezim_zapnut():
            nahrada_odesilani.NahradaDorucovaciSluzby(os.path.join(slozka, "nahrada-E"))
            info["E"] = os.path.join(slozka, "nahrada-E")
        else:
            info["E"] = f"vypnuto (zapni {nahrada_odesilani.PROMENNA}=1)"
        print(json.dumps(info, ensure_ascii=False, indent=2))
        sys.stdout.flush()
        if not kontrola:
            print("Běží. Ukonči Ctrl+C – pak se uklidí jen testovací složka.")
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                pass
        server.shutdown()
        server.server_close()
    finally:
        data.uklid(slozka)
        print(f"Uklizeno: {slozka}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
