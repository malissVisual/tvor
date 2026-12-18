# -*- coding: utf-8 -*-
"""soubory.py – přesun a kopie souboru s kontrolou cesty a kolize, odhalení ve Finderu, ověření stažení.

Zadání (TVOR-JEDNO-ZADANI.md, oddíl 7 „Stažení, uložení a export“ a oddíl 8 Finder):
  * rozliš výběr, otevření, odhalení, přesun a kopii; u podobných názvů ověř cestu a typ;
  * rozliš zástupce (alias, symbolický odkaz), skutečný soubor a nedokončené stažení;
  * při kolizi názvu zastav PŘED přepsáním – oba soubory zůstanou;
  * po operaci ověř výsledek (SHA-256 před/po, prázdné původní místo u přesunu).

Každá operace projde kontaktní branou (kontakt.provest) – právě jednou, jen v platné generaci (Stop ji zruší).
Přesun i kopie bez přepsání jsou vratné (nevratny=False); přepsání existujícího cíle (prepsat=True) je nevratné
a zapíše se do deníku kontaktů.

Výsledek je slovník {"stav": …, "zprava": česká věta, …}; stav je jeden z
SPLNENO / ZAMITNUTO / KOLIZE / CHYBA / NEJASNE (a NEDOSTUPNE u odhalení mimo macOS).
Čistý Python bez závislostí – testy v tests/test_soubory.py.
"""
import errno
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile

import kontakt

SPLNENO = "splneno"
ZAMITNUTO = "zamitnuto"
KOLIZE = "kolize"
CHYBA = "chyba"
NEJASNE = "nejasne"
NEDOSTUPNE = "nedostupne"

# přípony rozpracovaných stažení (Chrome, Safari, Firefox, Opera, wget/curl, Edge)
ROZPRACOVANE = (".crdownload", ".download", ".part", ".partial", ".opdownload", ".tmp", ".!ut")
# hlavička aliasu Finderu (bookmark data): "book" + 4 nuly + "mark"
_ALIAS_HLAVA = b"book\x00\x00\x00\x00mark"


def sha256(cesta):
    h = hashlib.sha256()
    with open(cesta, "rb") as f:
        for kus in iter(lambda: f.read(1 << 16), b""):
            h.update(kus)
    return h.hexdigest()


def _vysledek(stav, zprava, **kw):
    d = {"stav": stav, "zprava": zprava}
    d.update(kw)
    return d


def je_rozpracovane(cesta):
    """Nedokončené stažení: přípona (.crdownload, .download, .part…) nebo vedle leží jeho rozpracovaná kopie."""
    n = os.path.basename(str(cesta).rstrip("/")).lower()
    if n.endswith(ROZPRACOVANE):
        return True
    return any(os.path.lexists(str(cesta) + p) for p in (".crdownload", ".download", ".part"))


def je_alias(cesta):
    """Alias Finderu (soubor s bookmark daty, ne skutečný obsah)."""
    try:
        if os.path.islink(cesta) or not os.path.isfile(cesta):
            return False
        with open(cesta, "rb") as f:
            return f.read(len(_ALIAS_HLAVA)) == _ALIAS_HLAVA
    except OSError:
        return False


def druh(cesta):
    """'chybi' | 'symlink' | 'alias' | 'rozpracovane' | 'slozka' | 'soubor' | 'jine'."""
    if not os.path.lexists(cesta):
        return "chybi"
    if os.path.islink(cesta):
        return "symlink"
    if je_rozpracovane(cesta):
        return "rozpracovane"
    if os.path.isdir(cesta):
        return "slozka"
    if not os.path.isfile(cesta):
        return "jine"
    if je_alias(cesta):
        return "alias"
    return "soubor"


def _over_zdroj(zdroj, i_odkaz):
    """None = zdroj je v pořádku, jinak výsledek se zamítnutím."""
    d = druh(zdroj)
    if d == "chybi":
        return _vysledek(ZAMITNUTO, f"Soubor {zdroj} neexistuje.", druh=d)
    if d == "rozpracovane":
        return _vysledek(ZAMITNUTO, f"{os.path.basename(zdroj)} je nedokončené stažení – nepřesouvám ho, "
                                    "počkej, až se dostáhne.", druh=d)
    if d == "slozka":
        return _vysledek(ZAMITNUTO, f"{zdroj} je složka, ne soubor.", druh=d)
    if d == "jine":
        return _vysledek(ZAMITNUTO, f"{zdroj} není obyčejný soubor.", druh=d)
    if d in ("symlink", "alias") and not i_odkaz:
        cil = ""
        if d == "symlink":
            try:
                cil = " (ukazuje na " + os.path.realpath(zdroj) + ")"
            except OSError:
                pass
        jmeno = "symbolický odkaz" if d == "symlink" else "alias Finderu"
        return _vysledek(ZAMITNUTO, f"{os.path.basename(zdroj)} je {jmeno}{cil}, ne skutečný soubor – "
                                    "nepřesunul jsem ho. Chceš přesunout samotného zástupce, nebo soubor, "
                                    "na který ukazuje?", druh=d)
    return None


def _otisk(cesta):
    """Kontrolní otisk: u symlinku jeho cíl (obsah se nečte), jinak SHA-256 obsahu."""
    if os.path.islink(cesta):
        return "symlink:" + os.readlink(cesta)
    return sha256(cesta)


def _kopiruj_exkluzivne(zdroj, cil):
    """Kopie obsahu do NOVÉHO souboru (O_EXCL – když cíl mezitím vznikl, nic se nepřepíše)."""
    if os.path.islink(zdroj):
        os.symlink(os.readlink(zdroj), cil)
        return
    with open(zdroj, "rb") as fi, open(cil, "xb") as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)
    try:
        shutil.copystat(zdroj, cil)
    except OSError:
        pass


def _presun_bez_prepsani(zdroj, cil):
    """Stejný svazek: os.link (atomicky selže, když cíl existuje) + unlink; kde hardlinky nejdou, os.rename
    po kontrole.  Jiný svazek: exkluzivní kopie, pak smazání zdroje (až po ověření otisku – v presun())."""
    if os.path.islink(zdroj):
        if os.path.lexists(cil):
            raise FileExistsError(errno.EEXIST, "cíl existuje", cil)
        os.rename(zdroj, cil)
        return "rename"
    try:
        os.link(zdroj, cil)
    except FileExistsError:
        raise
    except OSError:
        if os.path.lexists(cil):
            raise FileExistsError(errno.EEXIST, "cíl existuje", cil)
        os.rename(zdroj, cil)
        return "rename"
    os.unlink(zdroj)
    return "link"


AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
CHRANENE = set()                 # vlastní soubory tvora (settings.json …) – agent sem přidá POLICY.path
VLASTNI_ZPRAVA = "Zamítnuto: na vlastní nastavení a soubory tvora (kód, settings.json, .env) tvor nesahá."


def _pod(cesta, slozka):
    return cesta == slozka or cesta.startswith(slozka.rstrip(os.sep) + os.sep)


def vlastni_soubor(cesta, navic=()):
    """Je cesta vlastním souborem tvora?  settings.json (OWN_SETTINGS_RX), cokoli v adresáři agenta (kód,
    nastavení, .env) nebo soubor shodný s některou cestou z CHRANENE (os.path.samefile).  Platí pro zdroj i cíl."""
    if not str(cesta or "").strip():
        return False
    c = os.path.abspath(os.path.expanduser(str(cesta)))
    try:
        import permissions
        if permissions.OWN_SETTINGS_RX.search(c):
            return True
    except Exception:
        if "settings.json" in c.lower():
            return True
    kandidati = {c}
    try:
        kandidati.add(os.path.realpath(c))
    except OSError:
        pass
    for k in kandidati:
        if any(_pod(k, d) for d in {AGENT_DIR, os.path.realpath(AGENT_DIR)}):
            return True
    for ch in list(CHRANENE) + [x for x in navic if x]:
        try:
            ch = os.path.abspath(os.path.expanduser(str(ch)))
            if c == ch or (os.path.exists(c) and os.path.exists(ch) and os.path.samefile(c, ch)):
                return True
        except OSError:
            continue
    return False


def _operace(zdroj, cil_slozka, prepsat, kopie, i_odkaz, kontakt_, stop):
    zdroj = os.path.abspath(os.path.expanduser(str(zdroj or "")))
    cil_slozka = os.path.abspath(os.path.expanduser(str(cil_slozka or "")))
    nazev_op = "Kopie" if kopie else "Přesun"
    if (vlastni_soubor(zdroj) or vlastni_soubor(cil_slozka)
            or vlastni_soubor(os.path.join(cil_slozka, os.path.basename(zdroj)))):
        return _vysledek(ZAMITNUTO, VLASTNI_ZPRAVA, zdroj=zdroj)
    spatne = _over_zdroj(zdroj, i_odkaz)
    if spatne is not None:
        spatne["zdroj"] = zdroj
        return spatne
    if not os.path.isdir(cil_slozka):
        return _vysledek(ZAMITNUTO, f"Cílová složka {cil_slozka} neexistuje.", zdroj=zdroj)
    if not os.access(cil_slozka, os.W_OK):
        return _vysledek(ZAMITNUTO, f"Do složky {cil_slozka} nesmím zapisovat.", zdroj=zdroj)
    cil = os.path.join(cil_slozka, os.path.basename(zdroj))
    if os.path.lexists(cil) and os.path.realpath(cil) == os.path.realpath(zdroj) and not os.path.islink(zdroj):
        return _vysledek(ZAMITNUTO, f"{os.path.basename(zdroj)} už v té složce je (stejný soubor).",
                         zdroj=zdroj, cil=cil)
    otisk = _otisk(zdroj)
    if os.path.lexists(cil) and not prepsat:
        return _vysledek(KOLIZE, f"Ve složce {cil_slozka} už soubor {os.path.basename(cil)} je – nic jsem "
                                 "nepřepsal, oba soubory zůstaly. Přejmenovat, nahradit, nebo nechat?",
                         zdroj=zdroj, cil=cil, sha256=otisk,
                         sha256_cil=_otisk(cil) if os.path.isfile(cil) or os.path.islink(cil) else None)
    prepise = os.path.lexists(cil)
    k = kontakt_ or kontakt.Kontakt("kopie_souboru" if kopie else "presun_souboru", nevratny=prepise)

    def over():                    # těsně před operací: zdroj pořád stejný, cíl pořád volný
        if not os.path.lexists(zdroj) or _otisk(zdroj) != otisk:
            return "Zdroj se mezitím změnil nebo zmizel – nic jsem neudělal."
        if os.path.lexists(cil) and not prepsat:
            return "Cíl mezitím vznikl – nic jsem nepřepsal."
        return True

    stejny_svazek = os.stat(zdroj, follow_symlinks=False).st_dev == os.stat(cil_slozka).st_dev

    def vstup():
        if kopie:
            if prepise:
                docasny = cil + ".tvor-kopie"
                _kopiruj_exkluzivne(zdroj, docasny)
                os.replace(docasny, cil)
            else:
                _kopiruj_exkluzivne(zdroj, cil)
            return "copy"
        if prepise:
            if stejny_svazek:
                os.replace(zdroj, cil)
                return "replace"
            docasny = cil + ".tvor-presun"
            _kopiruj_exkluzivne(zdroj, docasny)
            os.replace(docasny, cil)
            return "copy+replace"
        if stejny_svazek:
            return _presun_bez_prepsani(zdroj, cil)
        _kopiruj_exkluzivne(zdroj, cil)
        return "copy"

    vysl, hodnota = kontakt.provest(k, vstup, potvrzeno=True, overlay_bezi=False, over=over, stop=stop)
    if vysl == kontakt.ZAMITNUTO:
        return _vysledek(KOLIZE if "Cíl" in str(hodnota) else ZAMITNUTO, str(hodnota), zdroj=zdroj, cil=cil)
    if vysl in (kontakt.PRERUSENO, kontakt.DUPLICITA, kontakt.NEPOTVRZENO):
        return _vysledek(ZAMITNUTO, str(hodnota) if isinstance(hodnota, str) else "Operaci jsem nevydal.",
                         duvod=vysl, zdroj=zdroj, cil=cil)
    if vysl == kontakt.CHYBA:
        if "exist" in str(hodnota).lower():
            return _vysledek(KOLIZE, "Cíl mezitím vznikl – nic jsem nepřepsal, oba soubory zůstaly.",
                             zdroj=zdroj, cil=cil)
        return _vysledek(CHYBA, f"{nazev_op} selhal: {hodnota}", zdroj=zdroj, cil=cil)
    # ---- kontrola výsledku
    try:
        otisk_po = _otisk(cil) if os.path.lexists(cil) else None
    except OSError:
        otisk_po = None
    if otisk_po != otisk:
        kontakt.overeno(k, False)
        return _vysledek(NEJASNE, f"{nazev_op} proběhl, ale obsah v cíli nesedí s původním – zdrojový soubor "
                                  "jsem nechal, ověř to.", zdroj=zdroj, cil=cil, sha256=otisk, sha256_cil=otisk_po)
    if not kopie and hodnota == "copy" and os.path.lexists(zdroj):   # jiný svazek: zdroj smazat až po ověření
        try:
            os.unlink(zdroj)
        except OSError as e:
            return _vysledek(NEJASNE, f"Soubor je zkopírovaný a ověřený, ale původní se nepodařilo odstranit: {e}",
                             zdroj=zdroj, cil=cil, sha256=otisk)
    if not kopie and os.path.lexists(zdroj):
        kontakt.overeno(k, False)
        return _vysledek(NEJASNE, "Soubor je v cíli, ale na původním místě zůstal taky – ověř to.",
                         zdroj=zdroj, cil=cil, sha256=otisk)
    if kopie and (not os.path.lexists(zdroj) or _otisk(zdroj) != otisk):
        kontakt.overeno(k, False)
        return _vysledek(NEJASNE, "Kopie je v cíli, ale původní soubor se změnil – ověř to.",
                         zdroj=zdroj, cil=cil, sha256=otisk)
    kontakt.overeno(k, True)
    zprava = (f"{'Zkopíroval' if kopie else 'Přesunul'} jsem {os.path.basename(zdroj)} do {cil_slozka}"
              + (" (původní soubor v cíli jsem nahradil)" if prepise else "")
              + ". Kontrolní součet sedí" + ("" if kopie else ", původní místo je prázdné") + ".")
    return _vysledek(SPLNENO, zprava, zdroj=zdroj, cil=cil, sha256=otisk, zpusob=hodnota, prepsano=prepise)


def presun(zdroj, cil_slozka, prepsat=False, i_odkaz=False, kontakt_=None, stop=None):
    """Přesune soubor do složky.  Kolize názvu → KOLIZE (nic se nepřepíše), pokud není prepsat=True.
    i_odkaz=True: přesune samotného zástupce (symlink/alias), jinak ho odmítne."""
    return _operace(zdroj, cil_slozka, prepsat, False, i_odkaz, kontakt_, stop)


def kopie(zdroj, cil_slozka, prepsat=False, i_odkaz=False, kontakt_=None, stop=None):
    """Zkopíruje soubor do složky (zdroj zůstane).  Kolize → KOLIZE, pokud není prepsat=True."""
    return _operace(zdroj, cil_slozka, prepsat, True, i_odkaz, kontakt_, stop)


def odhal_ve_finderu(cesta, run=None):
    """Finder ukáže soubor v jeho složce a označí ho (`open -R`).  Mimo macOS → NEDOSTUPNE."""
    cesta = os.path.abspath(os.path.expanduser(str(cesta or "")))
    if run is None and sys.platform != "darwin":
        return _vysledek(NEDOSTUPNE, "Odhalení ve Finderu jde jen na macOS.", cesta=cesta)
    if not os.path.lexists(cesta):
        return _vysledek(ZAMITNUTO, f"{cesta} neexistuje.", cesta=cesta)
    try:
        r = (run or subprocess.run)(["/usr/bin/open", "-R", cesta], capture_output=True, timeout=8)
    except Exception as e:
        return _vysledek(CHYBA, f"Finder nejde otevřít: {e}", cesta=cesta)
    if getattr(r, "returncode", 0) != 0:
        return _vysledek(CHYBA, "Finder soubor neukázal.", cesta=cesta)
    return _vysledek(SPLNENO, f"Finder ukazuje {os.path.basename(cesta)}.", cesta=cesta)


def _typ_obsahu(cesta, velikost):
    """(typ, chyba) podle skutečného obsahu: pdf / zip / text / binarni."""
    with open(cesta, "rb") as f:
        hlava = f.read(8)
        if hlava.startswith(b"%PDF-"):
            f.seek(max(0, velikost - 2048))
            konec = f.read()
            return ("pdf", None) if b"%%EOF" in konec else ("pdf", "PDF nemá konec (%%EOF) – asi nedostažené.")
        if hlava.startswith(b"PK\x03\x04") or hlava.startswith(b"PK\x05\x06"):
            try:
                with zipfile.ZipFile(cesta) as z:
                    spatny = z.testzip()
                return ("zip", None) if spatny is None else ("zip", f"Archiv je poškozený ({spatny}).")
            except (zipfile.BadZipFile, OSError) as e:
                return "zip", f"Archiv nejde otevřít: {e}"
        f.seek(0)
        vzorek = f.read(65536)
    if b"\x00" in vzorek:
        return "binarni", None
    try:
        vzorek.decode("utf-8")
        return "text", None
    except UnicodeDecodeError as e:
        if e.start >= len(vzorek) - 4:            # useknutý vícebajtový znak na konci vzorku
            return "text", None
        try:
            vzorek.decode("cp1250")
            return "text", None
        except UnicodeDecodeError:
            return "binarni", None


def over_stazeni(cesta, ocekavany_typ=None):
    """Stažený / uložený / exportovaný soubor: existuje, není rozpracovaný, má nenulovou velikost a jde otevřít
    (PDF hlavička i konec, platný ZIP, čitelný text).  ocekavany_typ ('pdf' | 'zip' | 'text') = musí sedět."""
    cesta = os.path.abspath(os.path.expanduser(str(cesta or "")))
    n = os.path.basename(cesta)
    if not os.path.lexists(cesta):
        return _vysledek(ZAMITNUTO, f"Soubor {n} neexistuje.", cesta=cesta)
    if je_rozpracovane(cesta):
        return _vysledek(ZAMITNUTO, f"{n} je pořád rozpracované stažení.", cesta=cesta, druh="rozpracovane")
    if os.path.islink(cesta) or je_alias(cesta):
        return _vysledek(ZAMITNUTO, f"{n} je zástupce, ne stažený soubor.", cesta=cesta)
    if not os.path.isfile(cesta):
        return _vysledek(ZAMITNUTO, f"{n} není soubor.", cesta=cesta)
    velikost = os.path.getsize(cesta)
    if velikost <= 0:
        return _vysledek(ZAMITNUTO, f"{n} je prázdný (0 B).", cesta=cesta, velikost=0)
    try:
        typ, chyba = _typ_obsahu(cesta, velikost)
    except OSError as e:
        return _vysledek(CHYBA, f"{n} nejde otevřít: {e}", cesta=cesta)
    if chyba:
        return _vysledek(NEJASNE, chyba, cesta=cesta, typ=typ, velikost=velikost)
    if ocekavany_typ and typ != ocekavany_typ:
        return _vysledek(ZAMITNUTO, f"{n} není {ocekavany_typ}, ale {typ}.", cesta=cesta, typ=typ, velikost=velikost)
    return _vysledek(SPLNENO, f"{n} je kompletní ({typ}, {velikost} B).", cesta=cesta, typ=typ,
                     velikost=velikost, sha256=sha256(cesta))
