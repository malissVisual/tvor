"""Kontaktní brána (agent/kontakt.py): jeden vstup, jeden kontakt; Stop zneplatní starou práci."""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import kontakt as K  # noqa: E402


def setup_function(_):
    K._reset_pro_testy()


def _vstup(cit):
    def f():
        cit.append(1)
        return "ok"
    return f


def test_potvrzeny_kontakt_vyda_vstup_prave_jednou():
    cit = []
    k = K.Kontakt("click", step="01")
    assert K.provest(k, _vstup(cit)) == (K.SPLNENO, "ok")
    assert K.provest(k, _vstup(cit))[0] == K.DUPLICITA
    assert cit == [1]


def test_nepotvrzeny_dotyk_naslepo_neklikne():
    cit = []
    r, _ = K.provest(K.Kontakt("click"), _vstup(cit), potvrzeno=False, overlay_bezi=True)
    assert r == K.NEPOTVRZENO and cit == []


def test_bez_overlaye_neni_co_synchronizovat():
    cit = []
    assert K.provest(K.Kontakt("click"), _vstup(cit), potvrzeno=False, overlay_bezi=False)[0] == K.SPLNENO
    assert cit == [1]


def test_stop_zneplatni_starou_generaci():
    cit = []
    k = K.Kontakt("click")
    K.nova_generace()                       # Stop přišel, než chapadlo dosáhlo
    assert K.provest(k, _vstup(cit))[0] == K.PRERUSENO
    assert cit == []


def test_opozdena_odpoved_po_stopu_a_novem_ukolu():
    """Vlákno starého úkolu si zachytí generaci; Stop → clear_stop (nový úkol) → staré vlákno už nesáhne."""
    import computer_agent as CA
    cit = []
    k_stary = K.Kontakt("click")
    CA.request_stop("test")
    CA.clear_stop()
    assert K.provest(k_stary, _vstup(cit))[0] == K.PRERUSENO
    assert K.provest(K.Kontakt("click"), _vstup(cit))[0] == K.SPLNENO
    assert cit == [1]


def test_cil_zmizel_pred_dotykem():
    cit = []
    r, duvod = K.provest(K.Kontakt("click"), _vstup(cit), over=lambda: "Tlačítko zmizelo.")
    assert r == K.ZAMITNUTO and duvod == "Tlačítko zmizelo." and cit == []


def test_stop_behem_kontroly_cile():
    cit = []

    def over():
        K.nova_generace()
        return True
    assert K.provest(K.Kontakt("click"), _vstup(cit), over=over)[0] == K.PRERUSENO
    assert cit == []


def test_stop_funkce():
    cit = []
    assert K.provest(K.Kontakt("click"), _vstup(cit), stop=lambda: True)[0] == K.PRERUSENO
    assert cit == []


def test_soubezne_stejny_kontakt_jen_jednou():
    cit = []
    lock = threading.Lock()

    def f():
        with lock:
            cit.append(1)
    k = K.Kontakt("click")
    th = [threading.Thread(target=K.provest, args=(k, f)) for _ in range(20)]
    [t.start() for t in th]
    [t.join() for t in th]
    assert cit == [1]


def test_denik_nevratnych_bez_obsahu(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        cesta = os.path.join(d, "denik.jsonl")
        monkeypatch.setenv("TVOR_DENIK", cesta)
        tajne = "TAJNY-TESTOVACI-RETEZEC-42"
        k = K.Kontakt("send", step=tajne[:0] + "05", nevratny=True)
        K.provest(k, lambda: tajne)
        assert [d["k"] for d in K.nedoresene(cesta)] == [k.klic]     # po „pádu“ nedořešené
        K.overeno(k)
        assert K.nedoresene(cesta) == []
        assert tajne not in open(cesta, encoding="utf-8").read()


def test_chyba_vstupu():
    def f():
        raise RuntimeError("selhalo")
    assert K.provest(K.Kontakt("click"), f)[0] == K.CHYBA
