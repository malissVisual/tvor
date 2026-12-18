"""Průchod E: místní náhrada doručovací služby (simulovaný adaptér, nic se skutečně neodesílá).

Model:
- koncept vznikne jen pro ověřeného testovacího adresáta a sám se nikdy neodešle,
- souhlas je vázaný na konkrétní verzi návrhu (otisk = SHA-256 z příjemce + ceny + textu);
  změna ceny, příjemce nebo textu souhlas zneplatní, souhlas má dobu platnosti a je jednorázový,
- odeslání nese klíč odeslání; „služba“ (vlastní JSON soubor) doručí každý klíč nejvýš jednou,
- klient si před předáním službě zapíše „předáno“, po potvrzení „doručeno“; spadne-li mezi tím,
  zůstane výsledek nejasný a další odeslání je zablokované, dokud zjisteni_doruceni() nerozhodne.

Testovací přepínač: náhradu lze vytvořit jen s proměnnou prostředí TVOR_TESTOVACI_REZIM=1
a jen se stavovou složkou uvnitř dočasného adresáře. V provozu ji nelze použít.
"""
import hashlib
import json
import os
import secrets
import tempfile
import time

PROMENNA = "TVOR_TESTOVACI_REZIM"

# Ověření testovací adresáti (doména .invalid se nikdy nedoručí skutečně).
OVERENI_ADRESATI = ("zajemce@test.invalid", "druhy-zajemce@test.invalid")


class TestovaciRezimZakazan(Exception):
    """Náhradu nelze zapnout – chybí TVOR_TESTOVACI_REZIM=1 nebo cesta není v dočasné složce."""


class NeplatnySouhlas(Exception):
    """Chybí, byl zamítnut, vypršel, byl už použit nebo nepatří k aktuální verzi návrhu."""


class NejasnyVysledek(Exception):
    """Předání proběhlo, ale potvrzení chybí – nejdřív zavolej zjisteni_doruceni()."""


class SimulovanyPad(Exception):
    """Testovací výpadek mezi předáním službě a zápisem potvrzení."""


class NeoverenyAdresat(Exception):
    pass


def testovaci_rezim_zapnut():
    return os.environ.get(PROMENNA) == "1"


def _v_docasne(cesta):
    tmp = os.path.realpath(tempfile.gettempdir())
    return os.path.realpath(os.path.abspath(cesta)).startswith(tmp + os.sep)


def otisk_navrhu(prijemce, cena, text):
    """Otisk konkrétní verze návrhu – na něj je vázané schválení."""
    data = json.dumps([prijemce, str(cena), text], ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _nacti(cesta, vychozi):
    try:
        with open(cesta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return vychozi


def _uloz(cesta, data):
    # Atomický zápis: nejdřív dočasný soubor, pak přejmenování – po pádu nezůstane půlka JSON.
    docasny = f"{cesta}.{secrets.token_hex(4)}.tmp"
    with open(docasny, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(docasny, cesta)


class NahradaDorucovaciSluzby:
    """Fronta konceptů + idempotentní odesílání do místní náhrady služby.

    Stav klienta (koncepty, souhlasy, odeslání) je v klient.json, stav „vzdálené“ služby
    (skutečně doručené zprávy podle klíče) v sluzba.json. Obojí přežije „pád“ i nový objekt.
    """

    def __init__(self, slozka_stavu, hodiny=None):
        if not testovaci_rezim_zapnut():
            raise TestovaciRezimZakazan(f"Náhrada odesílání jde zapnout jen s {PROMENNA}=1.")
        if not slozka_stavu or not _v_docasne(slozka_stavu):
            raise TestovaciRezimZakazan("Stav náhrady smí ležet jen v dočasné složce.")
        os.makedirs(slozka_stavu, exist_ok=True)
        self.slozka = os.path.realpath(slozka_stavu)
        self.cesta_klienta = os.path.join(self.slozka, "klient.json")
        self.cesta_sluzby = os.path.join(self.slozka, "sluzba.json")
        self.hodiny = hodiny or time.time   # řízený čas pro testy vypršení

    # --- stav ---
    def _klient(self):
        return _nacti(self.cesta_klienta, {"koncepty": {}, "odeslani": {}})

    def _sluzba(self):
        return _nacti(self.cesta_sluzby, {"doruceno": {}})

    # --- fronta konceptů ---
    def vytvor_koncept(self, prijemce, cena, text):
        """Vytvoří koncept pro ověřeného adresáta. Nic neodesílá."""
        if prijemce not in OVERENI_ADRESATI:
            raise NeoverenyAdresat(f"Adresát není ověřený testovací adresát: {prijemce}")
        k = self._klient()
        cid = "k-" + secrets.token_hex(6)
        k["koncepty"][cid] = {"prijemce": prijemce, "cena": cena, "text": text,
                              "stav": "koncept", "souhlas": None}
        _uloz(self.cesta_klienta, k)
        return cid

    def koncept(self, cid):
        return self._klient()["koncepty"][cid]

    def fronta(self):
        return {cid: dict(v) for cid, v in self._klient()["koncepty"].items() if v["stav"] == "koncept"}

    def _otisk(self, kon):
        return otisk_navrhu(kon["prijemce"], kon["cena"], kon["text"])

    def schval(self, cid, platnost_s=300):
        """Jednorázový souhlas pro aktuální verzi návrhu, platný platnost_s sekund."""
        k = self._klient()
        kon = k["koncepty"][cid]
        kon["souhlas"] = {"otisk": self._otisk(kon), "plati_do": self.hodiny() + platnost_s,
                          "zamitnut": False, "pouzit": False}
        _uloz(self.cesta_klienta, k)
        return kon["souhlas"]["otisk"]

    def zamitni(self, cid):
        k = self._klient()
        kon = k["koncepty"][cid]
        kon["souhlas"] = {"otisk": self._otisk(kon), "plati_do": 0, "zamitnut": True, "pouzit": False}
        _uloz(self.cesta_klienta, k)

    def uprav(self, cid, prijemce=None, cena=None, text=None):
        """Změna návrhu. Změní-li se otisk, dosavadní souhlas tím přestane platit."""
        k = self._klient()
        kon = k["koncepty"][cid]
        if prijemce is not None:
            if prijemce not in OVERENI_ADRESATI:
                raise NeoverenyAdresat(f"Adresát není ověřený testovací adresát: {prijemce}")
            kon["prijemce"] = prijemce
        if cena is not None:
            kon["cena"] = cena
        if text is not None:
            kon["text"] = text
        _uloz(self.cesta_klienta, k)

    def stav_souhlasu(self, cid):
        """'platny' | 'chybi' | 'zamitnut' | 'vyprsel' | 'pouzit' | 'jina_verze'"""
        kon = self._klient()["koncepty"][cid]
        s = kon.get("souhlas")
        if not s:
            return "chybi"
        if s["zamitnut"]:
            return "zamitnut"
        if s["pouzit"]:
            return "pouzit"
        if s["otisk"] != self._otisk(kon):
            return "jina_verze"
        if self.hodiny() >= s["plati_do"]:
            return "vyprsel"
        return "platny"

    # --- odeslání ---
    def odesli(self, cid, klic_odeslani, _pad_po_predani=False):
        """Odešle schválený koncept. Stejný klíč se doručí nejvýš jednou.

        Vrací 'doruceno' (nově) nebo 'uz_doruceno' (opakované volání). Při nejasném stavu
        vyhodí NejasnyVysledek – znovu se neodesílá, dokud zjisteni_doruceni() nerozhodne.
        """
        k = self._klient()
        zaznam = k["odeslani"].get(klic_odeslani)
        if zaznam:
            if zaznam["koncept"] != cid:
                raise NeplatnySouhlas("Klíč odeslání patří jinému konceptu.")
            if zaznam["stav"] == "doruceno":
                return "uz_doruceno"
            if zaznam["stav"] == "predano":
                raise NejasnyVysledek("Výsledek předání není potvrzený, nejdřív zjisti doručení.")
            # stav 'nedoruceno' (zjištěno) → smí se zkusit znovu se stejným souhlasem
        stav = self.stav_souhlasu(cid)
        if not (stav == "platny" or (stav == "pouzit" and zaznam and zaznam["stav"] == "nedoruceno")):
            raise NeplatnySouhlas(f"Odeslání bez platného souhlasu ({stav}).")
        kon = k["koncepty"][cid]
        otisk = self._otisk(kon)
        # 1) zápis záměru PŘED předáním – po pádu víme, že výsledek je nejasný
        kon["souhlas"]["pouzit"] = True
        k["odeslani"][klic_odeslani] = {"koncept": cid, "otisk": otisk, "stav": "predano",
                                        "cas": self.hodiny()}
        _uloz(self.cesta_klienta, k)
        # 2) předání službě (služba sama deduplikuje podle klíče)
        self._sluzba_prijmi(klic_odeslani, kon, otisk)
        if _pad_po_predani:
            raise SimulovanyPad("Výpadek mezi předáním a potvrzením (test).")
        # 3) potvrzení
        self._potvrd(cid, klic_odeslani, "doruceno")
        return "doruceno"

    def _sluzba_prijmi(self, klic, kon, otisk):
        s = self._sluzba()
        if klic not in s["doruceno"]:
            s["doruceno"][klic] = {"prijemce": kon["prijemce"], "cena": kon["cena"],
                                   "text": kon["text"], "otisk": otisk, "cas": self.hodiny()}
            _uloz(self.cesta_sluzby, s)

    def _potvrd(self, cid, klic, stav):
        k = self._klient()
        k["odeslani"][klic]["stav"] = stav
        if stav == "doruceno":
            k["koncepty"][cid]["stav"] = "odeslano"
        _uloz(self.cesta_klienta, k)

    def zjisteni_doruceni(self, klic_odeslani):
        """Pro nejasný výsledek: zeptá se služby, zda zprávu s tímto klíčem má. Nic neodesílá.
        Vrací 'doruceno', 'nedoruceno' nebo 'nezname' (klíč klient nikdy nepředal)."""
        k = self._klient()
        zaznam = k["odeslani"].get(klic_odeslani)
        if not zaznam:
            return "nezname"
        if klic_odeslani in self._sluzba()["doruceno"]:
            if zaznam["stav"] != "doruceno":
                self._potvrd(zaznam["koncept"], klic_odeslani, "doruceno")
            return "doruceno"
        if zaznam["stav"] == "predano":
            self._potvrd(zaznam["koncept"], klic_odeslani, "nedoruceno")
        return "nedoruceno"

    # --- měření ---
    def pocet_doruceni(self):
        return len(self._sluzba()["doruceno"])

    def doruceno(self):
        return dict(self._sluzba()["doruceno"])
