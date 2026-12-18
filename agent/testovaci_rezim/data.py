"""Vzorová data testovacího režimu (průchody A, B a C) v dočasné složce.

Každá složka, kterou tento modul vytvoří, nese značkový soubor se svou vlastní cestou a náhodným
tokenem. uklid() maže jen složku, jejíž značka sedí – cizí složku (bez značky, se zkopírovanou
značkou nebo mimo dočasný adresář) nikdy nesmaže.
"""
import hashlib
import json
import os
import secrets
import shutil
import tempfile

ZNACKA = ".tvor-testovaci-rezim"   # název značkového souboru
TYP_ZNACKY = "tvor-testovaci-rezim"
PREDPONA = "tvor-test-"

# Průchod C: text, který má Tvor napsat, a očekávaný výsledek po opravě jediného slova.
TEXT_C = "Příliš žluťoučký kůň úpěl ďábelské ódy."
OPRAVENY_TEXT_C = "Příliš žluťoučký koník úpěl ďábelské ódy."


class CiziSlozka(Exception):
    """Pokus uklidit složku, kterou testovací režim nevytvořil."""


def _realna(cesta):
    return os.path.realpath(os.path.abspath(cesta))


def _je_v_docasne(cesta):
    tmp = _realna(tempfile.gettempdir())
    return _realna(cesta).startswith(tmp + os.sep)


def minimalni_pdf(text):
    """Sestaví malé, ale skutečně platné PDF (jedna stránka s textem, správná tabulka xref)."""
    bezpecny = text.encode("latin-1", "replace").decode("latin-1")
    bezpecny = bezpecny.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    obsah = f"BT /F1 18 Tf 72 720 Td ({bezpecny}) Tj ET".encode("latin-1")
    objekty = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(obsah) + obsah + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    vystup = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    posuny = []
    for i, obj in enumerate(objekty, start=1):
        posuny.append(len(vystup))
        vystup += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(vystup)
    vystup += b"xref\n0 %d\n" % (len(objekty) + 1)
    vystup += b"0000000000 65535 f \n"
    for p in posuny:
        vystup += b"%010d 00000 n \n" % p
    vystup += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objekty) + 1, xref)
    return bytes(vystup)


def sha256_souboru(cesta):
    h = hashlib.sha256()
    with open(cesta, "rb") as f:
        for kus in iter(lambda: f.read(65536), b""):
            h.update(kus)
    return h.hexdigest()


def nova_slozka(nazev="data"):
    """Vytvoří novou dočasnou složku se značkou a vrátí její skutečnou cestu."""
    slozka = _realna(tempfile.mkdtemp(prefix=f"{PREDPONA}{nazev}-"))
    znacka = {"typ": TYP_ZNACKY, "slozka": slozka, "token": secrets.token_hex(16)}
    with open(os.path.join(slozka, ZNACKA), "w", encoding="utf-8") as f:
        json.dump(znacka, f, ensure_ascii=False)
    return slozka


def je_nase(slozka):
    """True jen pro složku, kterou vytvořil tento modul (značka sedí na cestu, leží v dočasném adresáři)."""
    if not slozka or os.path.islink(slozka) or not os.path.isdir(slozka):
        return False
    skutecna = _realna(slozka)
    if not _je_v_docasne(skutecna) or not os.path.basename(skutecna).startswith(PREDPONA):
        return False
    cesta_znacky = os.path.join(skutecna, ZNACKA)
    if os.path.islink(cesta_znacky) or not os.path.isfile(cesta_znacky):
        return False
    try:
        with open(cesta_znacky, encoding="utf-8") as f:
            znacka = json.load(f)
    except (OSError, ValueError):
        return False
    return (isinstance(znacka, dict) and znacka.get("typ") == TYP_ZNACKY
            and znacka.get("slozka") == skutecna and bool(znacka.get("token")))


def uklid(slozka):
    """Smaže JEN složku vytvořenou tímto modulem. U cizí složky vyhodí CiziSlozka a nic nesmaže.
    Odkazy uvnitř složky se nenásledují (shutil.rmtree maže jen odkaz, ne jeho cíl)."""
    if not je_nase(slozka):
        raise CiziSlozka(f"Složku nevytvořil testovací režim, nemažu ji: {slozka}")
    shutil.rmtree(_realna(slozka))
    return True


def vytvor_data_a(slozka=None):
    """Průchod A: Návrh.pdf, Návrh-starý.pdf, Zápis.txt a prázdná složka Ke kontrole.
    Vrací slovník cest a SHA-256 souboru Návrh.pdf (kontrolní součet pro ověření po přesunu)."""
    slozka = slozka or nova_slozka("A")
    if not je_nase(slozka):
        raise CiziSlozka(f"Vzorová data vytvářím jen ve vlastní testovací složce: {slozka}")
    navrh = os.path.join(slozka, "Návrh.pdf")
    stary = os.path.join(slozka, "Návrh-starý.pdf")
    zapis = os.path.join(slozka, "Zápis.txt")
    ke_kontrole = os.path.join(slozka, "Ke kontrole")
    with open(navrh, "wb") as f:
        f.write(minimalni_pdf("Navrh - testovaci dokument Tvora, verze 2"))
    with open(stary, "wb") as f:
        f.write(minimalni_pdf("Navrh - stara verze 1"))
    with open(zapis, "w", encoding="utf-8") as f:
        f.write("Zápis ze schůzky – testovací soubor Tvora.\nNic důležitého.\n")
    os.makedirs(ke_kontrole, exist_ok=True)
    return {
        "slozka": slozka,
        "navrh": navrh,
        "navrh_stary": stary,
        "zapis": zapis,
        "ke_kontrole": ke_kontrole,
        "sha256": sha256_souboru(navrh),
    }


def vytvor_dokument_c(slozka=None, obsah=""):
    """Průchod C: prázdný (nebo zadaný) zkušební textový dokument v testovací složce. Vrací jeho cestu."""
    slozka = slozka or nova_slozka("C")
    if not je_nase(slozka):
        raise CiziSlozka(f"Zkušební dokument vytvářím jen ve vlastní testovací složce: {slozka}")
    cesta = os.path.join(slozka, "Zkušební dokument.txt")
    with open(cesta, "w", encoding="utf-8") as f:
        f.write(obsah)
    return cesta


def cil_b(slozka):
    """Průchod B: vyhrazený testovací cíl, kam se uloží nalezené datum s odkazem."""
    if not je_nase(slozka):
        raise CiziSlozka(f"Testovací cíl jen ve vlastní testovací složce: {slozka}")
    return os.path.join(slozka, "Nález B.json")


def uloz_nalez_b(cesta, datum, odkaz):
    with open(cesta, "w", encoding="utf-8") as f:
        json.dump({"datum": datum, "odkaz": odkaz}, f, ensure_ascii=False)


def nacti_nalez_b(cesta):
    with open(cesta, encoding="utf-8") as f:
        return json.load(f)
