"""Přesun a kopie souboru (agent/soubory.py) na datech průchodu A: kontrola cesty, typu, kolize a součtu.
Spuštění: cd /home/user/tvor && python3 -m pytest -q tests/test_soubory.py"""
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import kontakt as K  # noqa: E402
import soubory as S  # noqa: E402
from testovaci_rezim import data as TD  # noqa: E402


@pytest.fixture
def a(tmp_path, monkeypatch):
    K._reset_pro_testy()
    monkeypatch.setenv("TVOR_DENIK", str(tmp_path / "denik.jsonl"))
    d = TD.vytvor_data_a()
    yield d
    TD.uklid(d["slozka"])


def _stav_slozky(slozka):
    out = {}
    for dp, _dn, fn in os.walk(slozka):
        for n in fn:
            p = os.path.join(dp, n)
            out[os.path.relpath(p, slozka)] = TD.sha256_souboru(p)
    return out


def test_presun_navrhu_do_ke_kontrole(a):
    pred = _stav_slozky(a["slozka"])
    r = S.presun(a["navrh"], a["ke_kontrole"])
    assert r["stav"] == S.SPLNENO, r
    cil = os.path.join(a["ke_kontrole"], "Návrh.pdf")
    assert r["cil"] == cil
    assert TD.sha256_souboru(cil) == a["sha256"] == r["sha256"]
    assert not os.path.lexists(a["navrh"])                       # původní místo prázdné
    po = _stav_slozky(a["slozka"])
    ocek = dict(pred)
    ocek[os.path.join("Ke kontrole", "Návrh.pdf")] = ocek.pop("Návrh.pdf")
    assert po == ocek                                             # ostatní nedotčené
    assert K.statistika()["vydano"] == 1


def test_kolize_nic_neprepise(a):
    with open(os.path.join(a["ke_kontrole"], "Návrh.pdf"), "wb") as f:
        f.write(TD.minimalni_pdf("jiny obsah"))
    jiny = TD.sha256_souboru(os.path.join(a["ke_kontrole"], "Návrh.pdf"))
    r = S.presun(a["navrh"], a["ke_kontrole"])
    assert r["stav"] == S.KOLIZE, r
    assert TD.sha256_souboru(a["navrh"]) == a["sha256"]          # oba zachované
    assert TD.sha256_souboru(os.path.join(a["ke_kontrole"], "Návrh.pdf")) == jiny
    assert K.statistika()["vydano"] == 0
    assert S.kopie(a["navrh"], a["ke_kontrole"])["stav"] == S.KOLIZE


def test_kopie_zachova_zdroj(a):
    r = S.kopie(a["zapis"], a["ke_kontrole"])
    assert r["stav"] == S.SPLNENO, r
    assert TD.sha256_souboru(a["zapis"]) == TD.sha256_souboru(os.path.join(a["ke_kontrole"], "Zápis.txt"))


def test_rozpracovane_stazeni_odmitnuto(a):
    rozp = os.path.join(a["slozka"], "Faktura.pdf.crdownload")
    with open(rozp, "wb") as f:
        f.write(b"%PDF-1.4 kus")
    r = S.presun(rozp, a["ke_kontrole"])
    assert r["stav"] == S.ZAMITNUTO and r["druh"] == "rozpracovane"
    assert os.path.exists(rozp) and os.listdir(a["ke_kontrole"]) == []
    assert S.over_stazeni(rozp)["stav"] == S.ZAMITNUTO
    # soubor, vedle kterého ještě leží rozpracovaná část, není dostažený
    hotovy = os.path.join(a["slozka"], "Video.mp4")
    with open(hotovy, "wb") as f:
        f.write(b"x")
    with open(hotovy + ".part", "wb") as f:
        f.write(b"x")
    assert S.presun(hotovy, a["ke_kontrole"])["stav"] == S.ZAMITNUTO


def test_symlink_a_alias_rozpoznany(a):
    odkaz = os.path.join(a["slozka"], "Návrh – zástupce")
    os.symlink(a["navrh"], odkaz)
    r = S.presun(odkaz, a["ke_kontrole"])
    assert r["stav"] == S.ZAMITNUTO and r["druh"] == "symlink"
    assert "Návrh.pdf" in r["zprava"]                            # řekne, kam ukazuje
    assert os.path.islink(odkaz) and os.path.exists(a["navrh"])
    r = S.presun(odkaz, a["ke_kontrole"], i_odkaz=True)            # výslovně samotného zástupce
    assert r["stav"] == S.SPLNENO, r
    assert os.path.islink(os.path.join(a["ke_kontrole"], "Návrh – zástupce"))
    assert TD.sha256_souboru(a["navrh"]) == a["sha256"]          # skutečný soubor nedotčen

    alias = os.path.join(a["slozka"], "Zápis alias")
    with open(alias, "wb") as f:
        f.write(b"book\x00\x00\x00\x00mark\x00\x00\x00\x00" + b"\x00" * 40)
    r = S.presun(alias, a["ke_kontrole"])
    assert r["stav"] == S.ZAMITNUTO and r["druh"] == "alias"


def test_spatny_cil_a_slozka_jako_zdroj(a):
    assert S.presun(a["navrh"], os.path.join(a["slozka"], "Neexistuje"))["stav"] == S.ZAMITNUTO
    assert S.presun(a["ke_kontrole"], a["slozka"])["stav"] == S.ZAMITNUTO
    assert S.presun(os.path.join(a["slozka"], "nic.pdf"), a["ke_kontrole"])["stav"] == S.ZAMITNUTO
    assert S.presun(a["navrh"], a["slozka"])["stav"] == S.ZAMITNUTO            # už tam je
    assert os.path.exists(a["navrh"])


def test_stop_nevyda_presun(a):
    r = S.presun(a["navrh"], a["ke_kontrole"], stop=lambda: True)
    assert r["stav"] == S.ZAMITNUTO and r["duvod"] == K.PRERUSENO
    assert os.path.exists(a["navrh"]) and os.listdir(a["ke_kontrole"]) == []


def test_prepsani_jen_vyslovne_a_v_deniku(a, tmp_path):
    with open(os.path.join(a["ke_kontrole"], "Návrh.pdf"), "wb") as f:
        f.write(b"stary")
    r = S.presun(a["navrh"], a["ke_kontrole"], prepsat=True)
    assert r["stav"] == S.SPLNENO and r["prepsano"]
    assert TD.sha256_souboru(os.path.join(a["ke_kontrole"], "Návrh.pdf")) == a["sha256"]
    assert (tmp_path / "denik.jsonl").read_text(encoding="utf-8").count("overeno") == 1


def test_over_stazeni(a):
    assert S.over_stazeni(a["navrh"], "pdf")["stav"] == S.SPLNENO
    assert S.over_stazeni(a["zapis"])["typ"] == "text"
    assert S.over_stazeni(a["zapis"], "pdf")["stav"] == S.ZAMITNUTO
    prazdny = os.path.join(a["slozka"], "prazdny.pdf")
    open(prazdny, "wb").close()
    assert S.over_stazeni(prazdny)["stav"] == S.ZAMITNUTO
    useknute = os.path.join(a["slozka"], "useknute.pdf")
    with open(a["navrh"], "rb") as f, open(useknute, "wb") as g:
        g.write(f.read()[:120])
    assert S.over_stazeni(useknute)["stav"] == S.NEJASNE
    z = os.path.join(a["slozka"], "balik.zip")
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "ahoj")
    assert S.over_stazeni(z, "zip")["stav"] == S.SPLNENO


def test_odhal_ve_finderu(a):
    volano = []

    class R:
        returncode = 0
    r = S.odhal_ve_finderu(a["navrh"], run=lambda cmd, **kw: volano.append(cmd) or R())
    assert r["stav"] == S.SPLNENO and volano == [["/usr/bin/open", "-R", a["navrh"]]]
    if sys.platform != "darwin":
        assert S.odhal_ve_finderu(a["navrh"])["stav"] == S.NEDOSTUPNE
