# -*- coding: utf-8 -*-
"""interakce.py – přepínač, zaškrtávátko, posuvník / hodnota / datum a najetí (hover) jako čistá logika nad adaptérem.

Zadání (TVOR-JEDNO-ZADANI.md, oddíl 7):
  * Přepínač a zaškrtávátko: nejdřív přečti stav; když už odpovídá cíli, vynech dotyk; jinak změň JEDNOU a ověř
    novou hodnotu.  Při nejasné hodnotě nepřepínej naslepo.
  * Posuvník, výběr hodnoty a datum: podporované nastavení hodnoty jedním kontaktem; ověř jednotky, rozsah,
    datum a časové pásmo.
  * Prohlédnout nebo rozbalit: najetí, počkat na skutečný popisek / podmenu; při nulové odezvě NEvydávat klik.

Adaptér (protokol – duck typing):
    precti_stav(prvek) -> dict | None   {"checked": bool|None, "expanded": bool|None, "value": str, "min", "max",
                                          "step", "type", "role", "disabled": bool, "jednotka": str}
    klik(prvek) -> bool                 jeden dotyk přes kontaktní bránu (True = vydán)
    nastav(prvek, hodnota: str) -> bool jedno nastavení hodnoty přes bránu
    najed(prvek) -> bool                najetí kurzorem (mouseMoved) přes bránu
    odezva(prvek, cekej_na) -> str|None skutečný popisek / podmenu, které se po najetí ukázalo (None = nic)

Hotové adaptéry: AdapterKarta (cdp.Karta – vlastní Chrome přes DevTools) a AdapterPlaywright (stránka Playwright).
Prvek je u obou CSS selektor.

Výsledek je slovník {"stav", "zprava", "doteku", …}; stav: SPLNENO / BEZE_ZMENY / ZAMITNUTO / NEJASNE / BEZ_ODEZVY / CHYBA.
"""
import datetime as _dt
import json
import math
import time

import kontakt

SPLNENO = "splneno"
BEZE_ZMENY = "beze_zmeny"       # už bylo ve stavu cíle → žádný dotyk
ZAMITNUTO = "zamitnuto"
NEJASNE = "nejasne"
BEZ_ODEZVY = "bez_odezvy"
CHYBA = "chyba"

ZAPINACI = ("checkbox", "radio", "switch")
CISELNE = ("range", "number")
DATUMOVE = ("date", "datetime-local", "time", "month")


def _v(stav, zprava, doteku=0, **kw):
    d = {"stav": stav, "zprava": zprava, "doteku": doteku}
    d.update(kw)
    return d


def _cekej(fn, timeout, krok, sleep):
    """Opakuje fn(), dokud nevrátí něco pravdivého (nebo nevyprší čas). → poslední výsledek."""
    konec = time.monotonic() + max(0.0, timeout)
    while True:
        r = fn()
        if r or time.monotonic() >= konec:
            return r
        sleep(krok)


# ------------------------------------------------------------------------------------------- přepínač
def prepni(adapter, prvek, chci, timeout=1.5, sleep=time.sleep):
    """Přepínač / zaškrtávátko do stavu `chci` (True = zapnuto).  Stav odpovídá → 0 dotyků; nejasný → 0 dotyků
    (nepřepínat naslepo); jinak právě jeden dotyk a ověření nové hodnoty (bez druhého pokusu)."""
    chci = bool(chci)
    try:
        st = adapter.precti_stav(prvek)
    except Exception as e:
        return _v(CHYBA, f"Stav prvku nejde přečíst: {str(e)[:120]}")
    if not st:
        return _v(NEJASNE, "Prvek jsem nenašel nebo jeho stav nejde přečíst – nepřepínám naslepo.")
    pred = st.get("checked")
    if not isinstance(pred, bool):
        return _v(NEJASNE, "Stav přepínače je nejasný (ani zapnuto, ani vypnuto) – nepřepínám naslepo.", stav_pred=pred)
    if pred == chci:
        return _v(BEZE_ZMENY, "Už je " + ("zapnuto" if chci else "vypnuto") + " – nic jsem neměnil.",
                  hodnota=pred)
    if st.get("disabled"):
        return _v(ZAMITNUTO, "Přepínač je neaktivní (disabled) – nejde změnit.", hodnota=pred)
    if pred is True and not chci and st.get("type") == "radio":
        return _v(ZAMITNUTO, "Přepínač (radio) se nevypíná kliknutím – vyber jinou možnost.", hodnota=pred)
    try:
        vydano = adapter.klik(prvek)
    except Exception as e:
        return _v(CHYBA, f"Dotyk selhal: {str(e)[:120]}", hodnota=pred)
    if not vydano:
        return _v(ZAMITNUTO, "Dotyk neprošel kontaktní branou (prvek se změnil nebo Stop).", hodnota=pred)

    def nova():
        s = adapter.precti_stav(prvek) or {}
        return s if s.get("checked") == chci else None
    po = _cekej(nova, timeout, 0.1, sleep)
    if po:
        return _v(SPLNENO, ("Zapnul" if chci else "Vypnul") + " jsem to a ověřil.", doteku=1, hodnota=chci)
    s = adapter.precti_stav(prvek) or {}
    return _v(NEJASNE, "Ťukl jsem jednou, ale nová hodnota neodpovídá – podruhé naslepo neklikám.", doteku=1,
              hodnota=s.get("checked"))


# ------------------------------------------------------------------------------------------- hodnota
def _cislo(x):
    try:
        v = float(str(x).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _fmt_cislo(v):
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def _zona(pasmo):
    if pasmo in (None, ""):
        return None
    if isinstance(pasmo, _dt.tzinfo):
        return pasmo
    p = str(pasmo).strip()
    if p.upper() in ("UTC", "Z"):
        return _dt.timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(p)
    except Exception:
        return None


def _datum_hodnota(typ, hodnota, pasmo):
    """→ (text pro pole, porovnatelná hodnota, chyba)."""
    s = str(hodnota).strip()
    try:
        if typ == "date":
            d = _dt.date.fromisoformat(s)
            return d.isoformat(), d, None
        if typ == "month":
            d = _dt.date.fromisoformat(s[:7] + "-01")
            return s[:7], d, None
        if typ == "time":
            t = _dt.time.fromisoformat(s)
            return t.strftime("%H:%M:%S" if t.second else "%H:%M"), t, None
        # datetime-local
        d = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None, None, f"„{s}“ není datum ve formátu ISO (RRRR-MM-DD, u času RRRR-MM-DDTHH:MM)."
    if d.tzinfo is not None:
        z = _zona(pasmo)
        if z is None:
            return None, None, ("Datum má časové pásmo, ale nevím, v jakém pásmu stránka čas bere – "
                                "uveď pasmo (např. Europe/Prague).")
        d = d.astimezone(z).replace(tzinfo=None)
    return d.strftime("%Y-%m-%dT%H:%M:%S" if d.second else "%Y-%m-%dT%H:%M"), d, None


def _datum_hranice(typ, x):
    if x in (None, ""):
        return None
    try:
        if typ == "date":
            return _dt.date.fromisoformat(str(x)[:10])
        if typ == "month":
            return _dt.date.fromisoformat(str(x)[:7] + "-01")
        if typ == "time":
            return _dt.time.fromisoformat(str(x))
        return _dt.datetime.fromisoformat(str(x))
    except ValueError:
        return None


def nastav_hodnotu(adapter, prvek, hodnota, rozsah=None, jednotka=None, pasmo=None, timeout=1.5, sleep=time.sleep):
    """Posuvník / číselné pole / datum jedním kontaktem.  Ověří typ, rozsah (zadaný i z min/max prvku), krok,
    jednotku (když ji prvek uvádí) a u data formát ISO a časové pásmo.  Hodnota už sedí → 0 dotyků."""
    try:
        st = adapter.precti_stav(prvek)
    except Exception as e:
        return _v(CHYBA, f"Stav prvku nejde přečíst: {str(e)[:120]}")
    if not st:
        return _v(NEJASNE, "Prvek jsem nenašel nebo jeho hodnota nejde přečíst – nic jsem neměnil.")
    if st.get("disabled"):
        return _v(ZAMITNUTO, "Pole je neaktivní (disabled).")
    typ = str(st.get("type") or "").lower()
    if typ in ZAPINACI:
        return _v(ZAMITNUTO, "Tohle je přepínač – použij prepni.")
    pj = str(st.get("jednotka") or "").strip()
    if jednotka and pj and pj.lower() != str(jednotka).strip().lower():
        return _v(ZAMITNUTO, f"Pole je v jednotkách „{pj}“, ne „{jednotka}“ – hodnotu jsem nenastavil.")
    lo = hi = None
    if typ in DATUMOVE:
        text, cil, chyba = _datum_hodnota(typ, hodnota, pasmo)
        if chyba:
            return _v(ZAMITNUTO, chyba)
        lo, hi = _datum_hranice(typ, st.get("min")), _datum_hranice(typ, st.get("max"))
        if rozsah:
            a, b = (_datum_hranice(typ, r) for r in rozsah)
            lo = a if a is not None and (lo is None or a > lo) else lo
            hi = b if b is not None and (hi is None or b < hi) else hi
        shoda = _datum_hranice(typ, st.get("value")) == cil
    else:
        cil = _cislo(hodnota)
        if cil is None:
            return _v(ZAMITNUTO, f"„{hodnota}“ není číslo.")
        lo, hi = _cislo(st.get("min")), _cislo(st.get("max"))
        if typ == "range":                      # HTML range bez min/max má 0–100
            lo = 0.0 if lo is None else lo
            hi = 100.0 if hi is None else hi
        if rozsah:
            a, b = _cislo(rozsah[0]), _cislo(rozsah[1])
            lo = a if a is not None and (lo is None or a > lo) else lo
            hi = b if b is not None and (hi is None or b < hi) else hi
        krok = _cislo(st.get("step"))
        if krok and krok > 0:
            zaklad = lo if lo is not None else 0.0
            n = (cil - zaklad) / krok
            if abs(n - round(n)) > 1e-6:
                return _v(ZAMITNUTO, f"Hodnota {_fmt_cislo(cil)} neleží na kroku {_fmt_cislo(krok)} – "
                                     "pole by ji zaokrouhlilo, nenastavuji.")
        text = _fmt_cislo(cil)
        akt = _cislo(st.get("value"))
        shoda = akt is not None and abs(akt - cil) < 1e-9
    if (lo is not None and cil < lo) or (hi is not None and cil > hi):
        return _v(ZAMITNUTO, f"Hodnota {text} je mimo rozsah {lo if lo is not None else '…'}–"
                             f"{hi if hi is not None else '…'}" + (f" {jednotka}" if jednotka else "") +
                  " – nenastavil jsem ji.", rozsah=[str(lo), str(hi)])
    if shoda:
        return _v(BEZE_ZMENY, f"Hodnota už je {text}" + (f" {jednotka}" if jednotka else "") + " – nic jsem neměnil.",
                  hodnota=text)
    try:
        vydano = adapter.nastav(prvek, text)
    except Exception as e:
        return _v(CHYBA, f"Nastavení selhalo: {str(e)[:120]}")
    if not vydano:
        return _v(ZAMITNUTO, "Nastavení neprošlo kontaktní branou (prvek se změnil nebo Stop).")

    def sedi():
        s = adapter.precti_stav(prvek) or {}
        v = s.get("value")
        if typ in DATUMOVE:
            return s if _datum_hranice(typ, v) == cil else None
        c = _cislo(v)
        return s if c is not None and abs(c - cil) < 1e-9 else None
    po = _cekej(sedi, timeout, 0.1, sleep)
    if po:
        return _v(SPLNENO, f"Nastavil jsem {text}" + (f" {jednotka}" if jednotka else "") + " a ověřil.",
                  doteku=1, hodnota=str(po.get("value")))
    s = adapter.precti_stav(prvek) or {}
    return _v(NEJASNE, f"Nastavil jsem {text}, ale pole teď ukazuje „{s.get('value')}“ – ověř to.", doteku=1,
              hodnota=s.get("value"))


# ------------------------------------------------------------------------------------------- najetí
def najed(adapter, prvek, cekej_na=None, timeout=2.0, sleep=time.sleep):
    """Najetí kurzorem a čekání na skutečný popisek / podmenu (cekej_na = očekávaný text, nebo None = cokoli).
    Při nulové odezvě vrátí BEZ_ODEZVY a klik NEvydá – další krok je na rozhodnutí volajícího."""
    try:
        vydano = adapter.najed(prvek)
    except Exception as e:
        return _v(CHYBA, f"Najetí selhalo: {str(e)[:120]}")
    if not vydano:
        return _v(ZAMITNUTO, "Najetí neprošlo kontaktní branou (prvek zmizel nebo Stop).")

    def odezva():
        try:
            return adapter.odezva(prvek, cekej_na)
        except Exception:
            return None
    r = _cekej(odezva, timeout, 0.1, sleep)
    if r:
        return _v(SPLNENO, f"Po najetí se ukázalo: {str(r)[:200]}", doteku=1, popisek=str(r)[:500])
    return _v(BEZ_ODEZVY, "Po najetí se nic neukázalo" + (f" (čekal jsem na „{cekej_na}“)" if cekej_na else "")
              + " – neklikám, rozhodni další krok.", doteku=1)


# ------------------------------------------------------------------------------------------- JS sdílené adaptéry
# Stav prvku: zaškrtnutí (nativní i ARIA), rozbalení, hodnota, rozsah, typ.  Vrací JSON text nebo ''.
STAV_JS = r"""(function(sel){
  const e = document.querySelector(sel);
  if (!e) return '';
  const a = n => e.getAttribute(n);
  const tri = v => v === 'true' ? true : v === 'false' ? false : null;
  const tag = e.tagName.toLowerCase();
  const role = a('role') || '';
  let typ = tag === 'input' ? (e.type || 'text').toLowerCase() : tag === 'select' ? 'select' : (role || tag);
  if (role === 'switch' || role === 'checkbox' || role === 'radio' || role === 'slider' || role === 'spinbutton')
    typ = role === 'slider' ? 'range' : role === 'spinbutton' ? 'number' : role;
  let checked = null;
  if (tag === 'input' && (e.type === 'checkbox' || e.type === 'radio')) checked = e.indeterminate ? null : !!e.checked;
  else if (a('aria-checked') !== null) checked = tri(a('aria-checked'));
  else if (a('aria-pressed') !== null) checked = tri(a('aria-pressed'));
  let value = ('value' in e && tag !== 'button') ? String(e.value) : (a('aria-valuenow') || '');
  const min = (tag === 'input' ? e.min : '') || a('aria-valuemin') || '';
  const max = (tag === 'input' ? e.max : '') || a('aria-valuemax') || '';
  const step = (tag === 'input' ? e.step : '') || '';
  let unit = a('data-unit') || a('data-jednotka') || '';
  if (!unit && a('aria-valuetext')) { const m = a('aria-valuetext').match(/[\d.,]+\s*([^\d\s].*)$/); if (m) unit = m[1].trim(); }
  const r = e.getBoundingClientRect();
  return JSON.stringify({checked: checked, expanded: tri(a('aria-expanded')), value: value, min: String(min),
    max: String(max), step: String(step), type: typ, role: role, disabled: !!(e.disabled || a('aria-disabled') === 'true'),
    jednotka: unit, label: ((e.labels && e.labels[0] && e.labels[0].innerText) || a('aria-label') || '').trim().slice(0, 120),
    rect: [r.left, r.top, r.width, r.height]});
})(%s)"""

# Střed prvku ve výřezu (po posunutí do pohledu); '' = prvek není nebo je neviditelný.
STRED_JS = r"""(function(sel){
  const e = document.querySelector(sel);
  if (!e) return '';
  e.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
  const r = e.getBoundingClientRect();
  if (r.width < 1 || r.height < 1) return '';
  return JSON.stringify([r.left + r.width / 2, r.top + r.height / 2]);
})(%s)"""

# Nastavení hodnoty nativním setterem (React/Vue to poznají) + input/change.  Vrací novou hodnotu nebo null.
NASTAV_JS = r"""(function(sel, v){
  const e = document.querySelector(sel);
  if (!e || e.disabled) return null;
  const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : e.tagName === 'SELECT'
    ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  const d = Object.getOwnPropertyDescriptor(proto, 'value');
  if (e.tagName === 'INPUT' || e.tagName === 'TEXTAREA' || e.tagName === 'SELECT') {
    if (d && d.set) d.set.call(e, v); else e.value = v;
  } else if (e.getAttribute('aria-valuenow') !== null) {
    e.setAttribute('aria-valuenow', v);
  } else return null;
  e.dispatchEvent(new Event('input', {bubbles: true}));
  e.dispatchEvent(new Event('change', {bubbles: true}));
  return 'value' in e ? String(e.value) : e.getAttribute('aria-valuenow');
})(%s, %s)"""

# Odezva po najetí: popisek (role=tooltip, aria-describedby), rozbalené podmenu (aria-expanded, role=menu),
# nebo očekávaný text, který je teď vidět.  Vrací text nebo ''.
ODEZVA_JS = r"""(function(sel, want){
  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const t = el => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  const e = document.querySelector(sel);
  const kand = [];
  if (e) {
    (e.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean).forEach(id => kand.push(document.getElementById(id)));
    (e.getAttribute('aria-controls') || '').split(/\s+/).filter(Boolean).forEach(id => kand.push(document.getElementById(id)));
    if (e.getAttribute('aria-expanded') === 'true') kand.push(e.nextElementSibling);
    e.querySelectorAll('[role=menu],[role=tooltip],ul,.submenu,.tooltip').forEach(x => kand.push(x));
  }
  document.querySelectorAll('[role=tooltip],[role=menu]').forEach(x => kand.push(x));
  for (const k of kand) {
    if (!vis(k)) continue;
    const s = t(k);
    if (s && (!want || s.toLowerCase().includes(want.toLowerCase()))) return s.slice(0, 500);
  }
  if (want) {
    const w = want.toLowerCase();
    const it = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = it.nextNode())) {
      if ((n.nodeValue || '').toLowerCase().includes(w) && vis(n.parentElement)) return t(n.parentElement).slice(0, 500);
    }
  }
  return '';
})(%s, %s)"""


# Najde prvek podle CSS selektoru nebo viditelného popisku (label, aria-label, title, placeholder, text) a označí ho
# atributem data-tvor-prvek → vrátí jednoznačný selektor, nebo ''.
NAJDI_JS = r"""(function(p){
  let e = null;
  try { e = document.querySelector(p); } catch (_) { e = null; }
  if (!e) {
    const w = p.replace(/\s+/g, ' ').trim().toLowerCase();
    const t = el => ((el.getAttribute('aria-label') || '') + ' ' + (el.title || '') + ' ' + (el.getAttribute('placeholder') || '')
      + ' ' + ((el.labels && [...el.labels].map(l => l.innerText).join(' ')) || '') + ' '
      + (['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName) ? '' : (el.innerText || ''))).replace(/\s+/g, ' ').trim().toLowerCase();
    const sel = 'input,select,textarea,button,a,summary,[role=switch],[role=checkbox],[role=radio],[role=slider],' +
      '[role=spinbutton],[role=menuitem],[role=button],[role=tab],[aria-haspopup],[title],[role=textbox],' +
      '[contenteditable=true],[contenteditable=""],[contenteditable=plaintext-only]';
    const vse = [...document.querySelectorAll(sel)];
    e = vse.find(el => t(el) === w) || vse.find(el => t(el).includes(w)) || null;
    if (!e) {
      const l = [...document.querySelectorAll('label')].find(l => (l.innerText || '').toLowerCase().includes(w));
      e = l ? (l.control || (l.htmlFor && document.getElementById(l.htmlFor)) || l) : null;
    }
  }
  if (!e) return '';
  if (!e.dataset.tvorPrvek) { window.__tvorPrvek = (window.__tvorPrvek || 0) + 1; e.dataset.tvorPrvek = String(window.__tvorPrvek); }
  return '[data-tvor-prvek="' + e.dataset.tvorPrvek + '"]';
})(%s)"""


def _json(v):
    if not v:
        return None
    try:
        return json.loads(v) if isinstance(v, str) else v
    except ValueError:
        return None


class AdapterKarta:
    """Adaptér nad cdp.Karta (vlastní Chrome přes DevTools).  Vstupy jdou kontaktní branou Karty."""

    def __init__(self, karta):
        self.k = karta

    def precti_stav(self, prvek):
        return self.k.stav_prvku(prvek)

    def _stred(self, prvek):
        return _json(self.k.eval(STRED_JS % json.dumps(str(prvek))))

    def klik(self, prvek):
        st = self._stred(prvek)
        if not st:
            return False
        return bool(self.k.klik(st[0], st[1]))

    def nastav(self, prvek, hodnota):
        return self.k.nastav_hodnotu(prvek, hodnota) is not None

    def najed(self, prvek):
        st = self._stred(prvek)
        if not st:
            return False
        return bool(self.k.najed(st[0], st[1]))

    def najdi(self, popis):
        return self.k.eval(NAJDI_JS % json.dumps(str(popis))) or None

    def odezva(self, prvek, cekej_na=None):
        return self.k.eval(ODEZVA_JS % (json.dumps(str(prvek)), json.dumps(str(cekej_na or "")))) or None

    # --- textová pole (napis, nahrad_slovo, uloz_kopii) ---
    def precti_text(self, prvek):
        return self.k.text_pole(prvek)

    def vyber_rozsah(self, prvek, a, b, gen=None, over=None):
        import cdp
        try:
            return self.k.vyber_v_poli(prvek, a, b, over=over,
                                       kontakt_=kontakt.Kontakt("select", gen=gen)) is not None
        except cdp.MajitelPrevzal:
            raise                       # majitel sáhl do okna: nespolknout, krok končí
        except cdp.KontaktOdmitnut:
            return False

    def kurzor(self, prvek, pozice, gen=None):
        return self.vyber_rozsah(prvek, pozice, pozice, gen=gen)

    def vloz_text(self, prvek, text, over=None, gen=None):
        import cdp
        try:
            return bool(self.k.vloz_text(text, over=over, kontakt_=kontakt.Kontakt("type", gen=gen)))
        except cdp.MajitelPrevzal:
            raise                       # majitel sáhl do okna: nespolknout, krok končí
        except cdp.KontaktOdmitnut:
            return False


class AdapterPlaywright:
    """Adaptér nad stránkou Playwright (sync API).  Každý vstup jeden kontakt přes kontakt.provest:
    právě jednou, jen v platné generaci, po kontrole, že prvek je pořád na místě.
    brana(k, vstup, over) – volitelně vlastní brána (Spider._brana_web); jinak přímo kontakt.provest."""

    def __init__(self, page, brana=None, stop=None, gen=None, pred_vstupem=None):
        self.page = page
        self.pred_vstupem = pred_vstupem      # např. Spider._synth – stránka pozná, že pohyb myši je náš
        self.brana = brana
        self.stop = stop
        self.gen = gen

    def _eval(self, js):
        return self.page.evaluate("() => " + js)

    def _provest(self, druh, vstup, over=None, gen=None):
        k = kontakt.Kontakt(druh, gen=self.gen if gen is None else gen)
        if self.pred_vstupem is not None:
            puvodni = vstup

            def vstup():
                self.pred_vstupem()
                return puvodni()
        if self.brana is not None:
            return self.brana(k, vstup, over)
        vysl, hodnota = kontakt.provest(k, vstup, potvrzeno=True, overlay_bezi=False, over=over, stop=self.stop)
        if vysl == kontakt.CHYBA:
            raise RuntimeError(hodnota)
        return hodnota if vysl == kontakt.SPLNENO else None

    def precti_stav(self, prvek):
        return _json(self._eval(STAV_JS % json.dumps(str(prvek))))

    def _stred(self, prvek):
        return _json(self._eval(STRED_JS % json.dumps(str(prvek))))

    def _na_miste(self, prvek, x, y):
        js = ("(function(sel, x, y){ const e = document.querySelector(sel); const h = document.elementFromPoint(x, y);"
              " return !!(e && h && (e === h || e.contains(h) || (h.control && h.control === e)"
              " || (e.labels && [...e.labels].some(l => l === h || l.contains(h))))); })(%s, %s, %s)"
              % (json.dumps(str(prvek)), float(x), float(y)))
        return True if self._eval(js) else "Prvek už není na místě – vstup jsem nevydal."

    def klik(self, prvek):
        st = self._stred(prvek)
        if not st:
            return False
        x, y = st
        return bool(self._provest("click", lambda: self.page.mouse.click(x, y) or True,
                                  over=lambda: self._na_miste(prvek, x, y)))

    def nastav(self, prvek, hodnota):
        js = NASTAV_JS % (json.dumps(str(prvek)), json.dumps(str(hodnota)))
        r = self._provest("set_value", lambda: self._eval(js),
                          over=lambda: True if self.precti_stav(prvek) else "Prvek zmizel.")
        return r is not None

    def najed(self, prvek):
        st = self._stred(prvek)
        if not st:
            return False
        x, y = st
        return bool(self._provest("hover", lambda: self.page.mouse.move(x, y, steps=8) or True,
                                  over=lambda: self._na_miste(prvek, x, y)))

    def najdi(self, popis):
        return self._eval(NAJDI_JS % json.dumps(str(popis))) or None

    def odezva(self, prvek, cekej_na=None):
        return self._eval(ODEZVA_JS % (json.dumps(str(prvek)), json.dumps(str(cekej_na or "")))) or None

    # --- textová pole (napis, nahrad_slovo, uloz_kopii) ---
    def precti_text(self, prvek):
        return _json(self._eval(_textpole_js(prvek)))

    def vyber_rozsah(self, prvek, a, b, gen=None, over=None):
        js = _textpole_js(prvek, "vyber", a, b)

        def kontrola():
            if not self.precti_text(prvek):
                return "Pole zmizelo."
            return over() if over is not None else True
        return self._provest("select", lambda: self._eval(js) or None, over=kontrola, gen=gen) is not None

    def kurzor(self, prvek, pozice, gen=None):
        return self.vyber_rozsah(prvek, pozice, pozice, gen=gen)

    def vloz_text(self, prvek, text, over=None, gen=None):
        text = str(text)
        kb = self.page.keyboard

        def vstup():
            if text in ("\n", "\r\n", "\r"):
                kb.press("Enter")
            elif _jednoduchy_uhoz(text):
                kb.type(text)
            else:
                kb.insert_text(text)            # CDP Input.insertText – bez schránky
            return True
        return bool(self._provest("type", vstup, over=over, gen=gen))


# =========================================================================================== psaní a opravy textu
# Zadání (oddíl 7): „Psát a opravovat“, „Označit úsek“, „Pracovat s dlouhým textem“; oddíl 12 průchod C.
#
# Adaptér (protokol – duck typing), navíc k výše uvedenému:
#   precti_text(prvek) -> dict | None   {"text": str, "vyber": [začátek, konec] | None, "aktivni": bool,
#                                        "druh": "textarea"|"input"|"contenteditable"|"jine", "disabled": bool}
#                                        Posuny jsou v KÓDOVÝCH BODECH (Python len/indexy), ne v UTF-16.
#   vyber_rozsah(prvek, a, b, gen=None, over=None) -> bool
#                                        označí přesně [a, b) (a == b → kurzor) – jeden kontakt
#   kurzor(prvek, pozice, gen=None) -> bool       = vyber_rozsah(prvek, pozice, pozice)
#   vloz_text(prvek, text, over=None, gen=None) -> bool
#                                        vloží text místo aktuálního výběru / na kurzor – jeden kontakt;
#                                        jeden znak ASCII jako úhoz, „\n“ jako Enter, jinak vložený text.
#                                        over() se zavolá těsně před vstupem (True nebo důvod odmítnutí).
# Schránka majitele se nikdy nepoužívá (žádné Cmd+V).
import os as _os
import re as _re
import unicodedata as _ud

PRERUSENO = "preruseno"                     # Stop / nová generace – další znak se už nenapsal
PRERUSENO_MAJITELEM = "preruseno-majitelem"  # majitel mezitím změnil pole – jeho úpravu nechávám, končím
KOLIZE = "kolize"

try:                                        # přesné dělení podle UAX #29, když je modul `regex` k dispozici
    import regex as _regex
    _GRAFEM = _regex.compile(r"\X", _regex.S)
except Exception:                           # pragma: no cover – záleží na prostředí
    _regex = None
    _GRAFEM = None

_ZWJ = "\u200d"


def _rozsiruje(ch):
    """Znak, který patří ke grafému před ním: kombinační znaménka (diakritika, keycap), ZWJ, variační selektory,
    modifikátory barvy kůže, emoji tagy (vlajky regionů)."""
    o = ord(ch)
    if ch == _ZWJ or 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF or 0x1F3FB <= o <= 0x1F3FF \
            or 0xE0020 <= o <= 0xE007F:
        return True
    return _ud.combining(ch) != 0 or _ud.category(ch) in ("Mn", "Me", "Mc")


def _regionalni(ch):
    return 0x1F1E6 <= ord(ch) <= 0x1F1FF


def _hangul(ch):
    o = ord(ch)
    if 0x1100 <= o <= 0x115F or 0xA960 <= o <= 0xA97C:
        return "L"
    if 0x1160 <= o <= 0x11A7 or 0xD7B0 <= o <= 0xD7C6:
        return "V"
    if 0x11A8 <= o <= 0x11FF or 0xD7CB <= o <= 0xD7FB:
        return "T"
    if 0xAC00 <= o <= 0xD7A3:
        return "LV" if (o - 0xAC00) % 28 == 0 else "LVT"
    return None


def _grafemy_vlastni(text):
    """Záložní dělení bez modulu `regex` (zjednodušené UAX #29): CR LF, rozšiřující znaky, ZWJ sekvence,
    dvojice regionálních indikátorů (vlajky) a hangul."""
    out = []
    ri = 0                                   # počet regionálních indikátorů v aktuálním grafému
    for ch in text:
        if not out:
            out.append(ch)
            ri = 1 if _regionalni(ch) else 0
            continue
        prev = out[-1]
        last = prev[-1]
        spoj = False
        if last == "\r" and ch == "\n" and prev == "\r":
            spoj = True
        elif prev in ("\r", "\n") or ch in ("\r", "\n"):
            spoj = False
        elif _rozsiruje(ch):
            spoj = True
        elif last == _ZWJ:
            spoj = True
        elif _regionalni(ch) and _regionalni(last) and ri % 2 == 1:
            spoj = True
        else:
            a, b = _hangul(last), _hangul(ch)
            spoj = bool(a and b and ((a == "L" and b in ("L", "V", "LV", "LVT")) or
                                     (a in ("LV", "V") and b in ("V", "T")) or (a in ("LVT", "T") and b == "T")))
        if spoj:
            out[-1] = prev + ch
            ri = ri + 1 if _regionalni(ch) else ri
        else:
            out.append(ch)
            ri = 1 if _regionalni(ch) else 0
    return out


def grafemy(text, vlastni=False):
    """Rozdělí text na grafémy (co člověk vidí jako jeden znak).  Nikdy nerozdělí diakritiku (a + U+0301),
    emoji se ZWJ (👩‍👩‍👧), modifikátor barvy kůže (👍🏽), vlajku ani keycap.  vlastni=True vynutí záložní dělení."""
    text = str(text or "")
    if _GRAFEM is not None and not vlastni:
        return _GRAFEM.findall(text)
    return _grafemy_vlastni(text)


def _slovni(ch):
    return ch.isalnum() or ch == "_" or ch == _ZWJ or _rozsiruje(ch)


def najdi_slovo(text, slovo):
    """Všechny výskyty `slovo` jako celého slova (Unicode hranice: před ani za ním není písmeno, číslice,
    podtržítko ani kombinační znaménko, které by k němu patřilo).  → [(začátek, konec), …] v kódových bodech."""
    text, slovo = str(text or ""), str(slovo or "")
    if not slovo:
        return []
    out = []
    i = text.find(slovo)
    while i >= 0:
        j = i + len(slovo)
        pred = text[i - 1] if i > 0 else ""
        za = text[j] if j < len(text) else ""
        if (not pred or not _slovni(pred) or not _slovni(slovo[0])) and \
                (not za or not (_slovni(za) and (_slovni(slovo[-1]) or _rozsiruje(za)))):
            if not (za and _rozsiruje(za)):          # nikdy neuříznout grafém
                out.append((i, j))
        i = text.find(slovo, i + 1)
    return out


def _rozdil(x, y):
    """Společný začátek a konec dvou textů → (cp, konec_v_x, konec_v_y): změněný úsek je x[cp:konec_v_x]."""
    n = min(len(x), len(y))
    cp = 0
    while cp < n and x[cp] == y[cp]:
        cp += 1
    cs = 0
    while cs < n - cp and x[len(x) - 1 - cs] == y[len(y) - 1 - cs]:
        cs += 1
    return cp, len(x) - cs, len(y) - cs


def _precti(adapter, prvek):
    try:
        return adapter.precti_text(prvek)
    except Exception:
        return None


def _vyber(st):
    v = (st or {}).get("vyber")
    return list(v) if v else None


def _zasah_mimo(ocek, skutecny, zacatek, konec):
    """Majitel změnil pole: leží jeho změna celá MIMO můj napsaný úsek [zacatek, konec)?
    → nový začátek mého úseku, nebo None (zasáhl do mého textu nebo je změna nejednoznačná – hned u kurzoru)."""
    if ocek == skutecny:
        return zacatek
    cp, kx, _ky = _rozdil(ocek, skutecny)
    if kx <= zacatek:                                 # celé před mým textem (i těsně před ním) → posun
        return zacatek + (len(skutecny) - len(ocek))
    if cp >= konec and not (cp == konec and kx == cp):  # za mým textem (vložení přesně na kurzor je nejasné)
        return zacatek
    return None


def napis(adapter, prvek, text, pozice=None, pri_zasahu="zastav", najednou=False, gen=None, timeout=1.0,
          sleep=time.sleep, max_zasahu=10):
    """Napíše `text` do textového pole (textarea, input, contenteditable) po grafémech – každý grafém je jeden
    kontakt, po každém se ověří obsah pole (= původní začátek + dosud napsaný text + původní zbytek) a kurzor.

    pozice: None = na konec textu, číslo = posun v kódových bodech, "kurzor" = tam, kde kurzor je.
    najednou=True: dlouhý text jako JEDEN blok jedním kontaktem (bez schránky), pak kontrola úplnosti.
    pri_zasahu: co když obsah pole změní někdo jiný (majitel) uprostřed psaní:
        "zastav"  (výchozí) – nic nesmaže, nic nedopíše, vrátí PRERUSENO_MAJITELEM s tím, co zbývá napsat;
        "pokracuj" – jen když jeho změna leží celá mimo můj napsaný úsek: kurzor vrátí za můj text a dopíše;
                     zasáhl-li do mého textu nebo psal přímo u kurzoru, zastaví stejně jako "zastav".
    Výchozí je zastavit: majitel má výhradní právo na ovládání (oddíl 8 – „Pokud majitel převezme pracovní
    kartu, zastav příslušný krok“, „Nepřepisuj změny provedené mezitím majitelem“).  Zásah znamená, že pole
    právě používá on; další vstup by se mohl proplést s jeho psaním a kurzor by mu ujel.  Zastavení je
    bezeztrátové (vrací napsané i zbývající) a rozhodnutí o pokračování nechává na něm."""
    gen = kontakt.generace() if gen is None else int(gen)
    text = str(text or "")
    kusy = [text] if najednou else grafemy(text)
    st = _precti(adapter, prvek)
    if not st:
        return _v(NEJASNE, "Textové pole jsem nenašel nebo nejde přečíst – nic jsem nepsal.")
    if st.get("druh") not in ("textarea", "input", "contenteditable"):
        return _v(ZAMITNUTO, "Tohle není textové pole – nepíšu do něj.")
    if st.get("disabled"):
        return _v(ZAMITNUTO, "Pole je neaktivní nebo jen pro čtení.")
    if st.get("druh") == "input" and ("\n" in text or "\r" in text):
        return _v(ZAMITNUTO, "Jednořádkové pole nepřijme víc řádků – nepíšu.")
    if not text:
        return _v(BEZE_ZMENY, "Není co napsat.")
    doteku = 0
    if not st.get("aktivni"):               # ověř aktivní pole; když není, ťukni do něj (jeden dotyk)
        try:
            ok = adapter.klik(prvek)
        except Exception as e:
            return _v(CHYBA, f"Ťuknutí do pole selhalo: {str(e)[:120]}")
        if not ok:
            return _v(ZAMITNUTO, "Ťuknutí do pole neprošlo kontaktní branou.")
        doteku += 1
        st = _cekej(lambda: (lambda s: s if s and s.get("aktivni") else None)(_precti(adapter, prvek)),
                    timeout, 0.05, sleep) or _precti(adapter, prvek)
        if not st or not st.get("aktivni"):
            return _v(NEJASNE, "Pole se po ťuknutí neaktivovalo – nepíšu naslepo.", doteku=doteku)
    t0 = st["text"]
    vyb = _vyber(st)
    if pozice == "kurzor":
        if not vyb:
            return _v(NEJASNE, "Polohu kurzoru nejde zjistit – nepíšu naslepo.", doteku=doteku)
        if vyb[0] != vyb[1]:
            return _v(NEJASNE, "V poli je označený text – psaním bych ho přepsal. Nepíšu.", doteku=doteku)
        p = vyb[0]
    else:
        p = len(t0) if pozice is None else int(pozice)
    if not 0 <= p <= len(t0):
        return _v(ZAMITNUTO, f"Pozice {p} je mimo text (délka {len(t0)}).", doteku=doteku)
    if vyb != [p, p]:
        if not adapter.kurzor(prvek, p, gen=gen):
            return _v(PRERUSENO if not kontakt.platna(gen) else ZAMITNUTO,
                      "Kurzor jsem na místo psaní nedostal – nepíšu.", doteku=doteku)
        doteku += 1
        s = _precti(adapter, prvek)
        if not s or _vyber(s) != [p, p] or s.get("text") != t0:
            return _v(NEJASNE, "Kurzor není tam, kam jsem ho dal – nepíšu naslepo.", doteku=doteku)
    pred, za = t0[:p], t0[p:]
    napsano = ""
    i = 0
    zasahu = 0

    def konec_vysl(stav, zprava, **kw):
        s = _precti(adapter, prvek) or {}
        return _v(stav, zprava, doteku=doteku, napsano=napsano, zbyva="".join(kusy[i:]), text=s.get("text"), **kw)

    while i < len(kusy):
        kus = kusy[i]
        if not kontakt.platna(gen):
            return konec_vysl(PRERUSENO, "Stop – další znak už jsem nenapsal.")
        ocek = pred + napsano + za
        kurz = len(pred) + len(napsano)

        def over(ocek=ocek, kurz=kurz):
            s = _precti(adapter, prvek)
            if not s or not s.get("aktivni"):
                return "Pole už není aktivní – nepíšu."
            if s.get("text") != ocek or _vyber(s) != [kurz, kurz]:
                return "Obsah pole nebo kurzor se změnil jinak než mým psaním."
            return True
        try:
            ok = adapter.vloz_text(prvek, kus, over=over, gen=gen)
        except Exception as e:
            if not kontakt.platna(gen):
                return konec_vysl(PRERUSENO, "Stop – další znak už jsem nenapsal.")
            return konec_vysl(CHYBA, f"Psaní selhalo: {str(e)[:120]}")
        cil = ocek[:kurz] + kus + ocek[kurz:]
        if ok:
            doteku += 1

            def sedi(cil=cil, k=kurz + len(kus)):
                s = _precti(adapter, prvek)
                return s if s and s.get("text") == cil and _vyber(s) == [k, k] else None
            if _cekej(sedi, timeout, 0.02, sleep):
                napsano += kus
                i += 1
                continue
        elif not kontakt.platna(gen):
            return konec_vysl(PRERUSENO, "Stop – další znak už jsem nenapsal.")
        # obsah pole se liší jinak než mým psaním → zásah majitele (nebo stránka sama něco změnila)
        s = _precti(adapter, prvek) or {}
        y = s.get("text")
        if ok and y == ocek:
            return konec_vysl(NEJASNE, "Znak se do pole nepropsal – podruhé naslepo nepíšu.")
        kandidati = ([(cil, napsano + kus)] if ok else []) + [(ocek, napsano)]
        novy = None
        for x, nap in kandidati:
            z = None if y is None else _zasah_mimo(x, y, len(pred), len(pred) + len(nap))
            if z is not None and y[z:z + len(nap)] == nap:
                novy = (z, nap)
                break
        if novy is not None and novy[1] != napsano:   # můj poslední kus v poli je – započítat ho
            napsano = novy[1]
            i += 1
        if pri_zasahu != "pokracuj" or y is None or zasahu >= max_zasahu:
            return konec_vysl(PRERUSENO_MAJITELEM, "Pole mezitím změnil někdo jiný (majitel) – jeho úpravu "
                              "nechávám, nic jsem nesmazal ani nedopsal. Zbývá napsat zbytek.",
                              napsano_jiste=novy is not None)
        if novy is None:
            return konec_vysl(PRERUSENO_MAJITELEM, "Majitel upravil přímo můj text nebo psal u kurzoru – jeho "
                              "úpravu nechávám a končím, zbytek nedopisuji.")
        zasahu += 1
        z = novy[0]
        pred, za = y[:z], y[z + len(napsano):]
        if not kontakt.platna(gen):
            return konec_vysl(PRERUSENO, "Stop – další znak už jsem nenapsal.")
        if _vyber(s) != [z + len(napsano)] * 2:
            if not adapter.kurzor(prvek, z + len(napsano), gen=gen):
                return konec_vysl(PRERUSENO if not kontakt.platna(gen) else PRERUSENO_MAJITELEM,
                                  "Kurzor za svůj text jsem nevrátil – končím, nic nemažu.")
            doteku += 1
    s = _precti(adapter, prvek) or {}
    if s.get("text") != pred + napsano + za:
        return _v(NEJASNE, "Dopsal jsem, ale obsah pole nesedí – ověř ho.", doteku=doteku, napsano=napsano,
                  zbyva="", text=s.get("text"))
    return _v(SPLNENO, "Napsal jsem to a ověřil obsah pole." + (f" (Majitel mezitím pole upravil {zasahu}×, "
              "jeho úpravu jsem nechal.)" if zasahu else ""), doteku=doteku, napsano=napsano, zbyva="",
              text=s.get("text"), zasahu=zasahu)


def nahrad_slovo(adapter, prvek, stare, nove, vyskyt=None, gen=None, timeout=1.0, sleep=time.sleep):
    """Změní jedno slovo: najde `stare` jako celé slovo, označí PŘESNĚ jeho rozsah, ověří výběr, těsně před
    nahrazením znovu přečte text i rozsah a nahradí ho JEDNÍM kontaktem; pak ověří, že se zbytek textu nezměnil.
    Žádný výskyt nebo víc výskytů bez `vyskyt` (1 = první…) → NEJASNE, nic se nedělá.
    Změní-li majitel text nebo výběr před nahrazením → PRERUSENO_MAJITELEM, nahrazení se zruší."""
    gen = kontakt.generace() if gen is None else int(gen)
    stare, nove = str(stare or ""), str(nove or "")
    st = _precti(adapter, prvek)
    if not st:
        return _v(NEJASNE, "Textové pole jsem nenašel nebo nejde přečíst – nic jsem neměnil.")
    if st.get("druh") not in ("textarea", "input", "contenteditable"):
        return _v(ZAMITNUTO, "Tohle není textové pole.")
    if st.get("disabled"):
        return _v(ZAMITNUTO, "Pole je neaktivní nebo jen pro čtení.")
    t = st["text"]
    vys = najdi_slovo(t, stare)
    if not vys:
        return _v(NEJASNE, f"Slovo „{stare}“ v textu není – nic jsem neměnil.", vyskytu=0)
    if vyskyt is None and len(vys) > 1:
        return _v(NEJASNE, f"Slovo „{stare}“ je v textu {len(vys)}× – nevím, které změnit. Nic jsem neměnil.",
                  vyskytu=len(vys))
    n = 1 if vyskyt is None else int(vyskyt)
    if not 1 <= n <= len(vys):
        return _v(NEJASNE, f"{n}. výskyt slova „{stare}“ v textu není (je tam {len(vys)}×).", vyskytu=len(vys))
    a, b = vys[n - 1]
    if stare == nove:
        return _v(BEZE_ZMENY, "Nové slovo je stejné jako staré – nic jsem neměnil.")

    def nezmeneno():
        s = _precti(adapter, prvek)
        return True if s and s.get("text") == t else "Text se mezitím změnil – výběr nedělám."
    try:
        vybrano = adapter.vyber_rozsah(prvek, a, b, gen=gen, over=nezmeneno)
    except Exception as e:
        return _v(CHYBA, f"Označení slova selhalo: {str(e)[:120]}")
    if not vybrano:
        if not kontakt.platna(gen):
            return _v(PRERUSENO, "Stop – nic jsem neměnil.")
        return _v(PRERUSENO_MAJITELEM, "Text se mezitím změnil – úpravu jsem zrušil.")
    doteku = 1
    s = _precti(adapter, prvek) or {}
    if s.get("text") != t:
        return _v(PRERUSENO_MAJITELEM, "Majitel mezitím změnil text – úpravu jsem zrušil.", doteku=doteku)
    if _vyber(s) != [a, b] or s["text"][a:b] != stare:
        return _v(NEJASNE, "Výběr nesedí přesně na slovo – nenahrazuji.", doteku=doteku, vyber=_vyber(s))

    def over():                              # znovu přečíst rozsah těsně před nahrazením
        s2 = _precti(adapter, prvek)
        if not s2 or s2.get("text") != t:
            return "Text se před nahrazením změnil – úpravu ruším."
        if _vyber(s2) != [a, b]:
            return "Výběr se před nahrazením změnil – úpravu ruším."
        if not s2.get("aktivni"):
            return "Pole už není aktivní – úpravu ruším."
        return True
    try:
        ok = adapter.vloz_text(prvek, nove, over=over, gen=gen)
    except Exception as e:
        return _v(CHYBA, f"Nahrazení selhalo: {str(e)[:120]}", doteku=doteku)
    if not ok:
        if not kontakt.platna(gen):
            return _v(PRERUSENO, "Stop – slovo jsem nenahradil (zůstalo označené).", doteku=doteku)
        return _v(PRERUSENO_MAJITELEM, "Text nebo výběr se těsně před nahrazením změnil – úpravu jsem zrušil.",
                  doteku=doteku)
    doteku += 1
    cil = t[:a] + nove + t[b:]
    po = _cekej(lambda: (lambda s3: s3 if s3 and s3.get("text") == cil else None)(_precti(adapter, prvek)),
                timeout, 0.02, sleep)
    if po:
        return _v(SPLNENO, f"Změnil jsem „{stare}“ na „{nove}“; zbytek textu je beze změny.", doteku=doteku,
                  vyber=[a, b], vybrano=stare, text=cil)
    s = _precti(adapter, prvek) or {}
    y = s.get("text") or ""
    zbytek = y[:a] == t[:a] and y.endswith(t[b:]) and len(y) >= a + len(t) - b
    return _v(NEJASNE, "Po nahrazení text nesedí s očekáváním" + (" (zbytek je ale beze změny)" if zbytek else
              " a změnilo se i něco jiného") + " – ověř to, nic dalšího nedělám.", doteku=doteku, text=y,
              vyber=[a, b])


def cesta_kopie(original):
    """Volné jméno kopie vedle originálu: „Dokument (kopie).txt“, „Dokument (kopie 2).txt“…"""
    slozka, jmeno = _os.path.split(_os.path.abspath(str(original)))
    zaklad, pripona = _os.path.splitext(jmeno)
    n = 1
    while True:
        c = _os.path.join(slozka, f"{zaklad} (kopie{'' if n == 1 else ' ' + str(n)}){pripona}")
        if not _os.path.lexists(c):
            return c
        n += 1


def uloz_kopii(adapter, prvek, cil=None, original=None, gen=None):
    """Uloží obsah pole jako KOPII do souboru (testovací cíl).  cil=None → volné jméno vedle `original`.
    Nikdy nepřepíše existující soubor (O_EXCL; kolize → KOLIZE), originál nechá beze změny, schránku nepoužije.
    Zápis je jeden kontakt přes bránu; po zápisu se soubor přečte zpět a porovná s obsahem pole."""
    gen = kontakt.generace() if gen is None else int(gen)
    st = _precti(adapter, prvek)
    if not st or st.get("text") is None:
        return _v(NEJASNE, "Obsah pole nejde přečíst – nic jsem neuložil.")
    text = st["text"]
    if cil is None:
        if not original:
            return _v(ZAMITNUTO, "Nevím, kam kopii uložit (chybí cíl i originál).")
        cil = cesta_kopie(original)
    cil = _os.path.abspath(str(cil))
    if original and _os.path.abspath(str(original)) == cil:
        return _v(ZAMITNUTO, "Kopie nesmí přepsat originál.")
    if not _os.path.isdir(_os.path.dirname(cil)):
        return _v(ZAMITNUTO, f"Složka {_os.path.dirname(cil)} neexistuje.")
    if _os.path.lexists(cil):
        return _v(KOLIZE, f"Soubor {_os.path.basename(cil)} už existuje – nic jsem nepřepsal.", cil=cil)
    otisk_orig = None
    if original and _os.path.isfile(original):
        with open(original, "rb") as f:
            otisk_orig = f.read()

    def vstup():
        with open(cil, "x", encoding="utf-8", newline="") as f:
            f.write(text)
        return True
    k = kontakt.Kontakt("uloz_kopii", gen=gen)
    vysl, hodnota = kontakt.provest(k, vstup, potvrzeno=True, overlay_bezi=False,
                                    over=lambda: True if not _os.path.lexists(cil) else "Cíl mezitím vznikl.")
    if vysl == kontakt.PRERUSENO:
        return _v(PRERUSENO, "Stop – kopii jsem neuložil.")
    if vysl == kontakt.ZAMITNUTO:
        return _v(KOLIZE, str(hodnota) + " Nic jsem nepřepsal.", cil=cil)
    if vysl == kontakt.CHYBA:
        return _v(KOLIZE if "exist" in str(hodnota).lower() else CHYBA, f"Uložení selhalo: {hodnota}", cil=cil)
    if vysl != kontakt.SPLNENO:
        return _v(ZAMITNUTO, "Uložení jsem nevydal.", cil=cil)
    try:
        with open(cil, encoding="utf-8", newline="") as f:
            zpet = f.read()
    except OSError as e:
        return _v(NEJASNE, f"Kopii jsem zapsal, ale nejde přečíst: {e}", doteku=1, cil=cil)
    if zpet != text:
        return _v(NEJASNE, "Kopie se zapsala, ale obsah nesedí s polem – ověř ji.", doteku=1, cil=cil)
    if otisk_orig is not None:
        with open(original, "rb") as f:
            if f.read() != otisk_orig:
                return _v(NEJASNE, "Kopie je uložená, ale originál se mezitím změnil – ověř ho.", doteku=1, cil=cil)
    return _v(SPLNENO, f"Kopii jsem uložil do {_os.path.basename(cil)} a ověřil obsah; originál je beze změny.",
              doteku=1, cil=cil, text=text)


# Čtení textového pole a nastavení výběru.  op: 'cti' | 'vyber' (a, b = posuny v kódových bodech).
# contenteditable: text = textové uzly + <br> jako „\n“ + hranice bloků (div, p…) jako „\n“; koncový <br>
# v bloku (zástupný, jak ho vkládá Chrome) se nepočítá.  → JSON nebo ''.
TEXTPOLE_JS = r"""(function(sel, op, a, b){
  const e = document.querySelector(sel);
  if (!e) return '';
  const cp = s => [...s].length;
  const u16 = (s, o) => [...s].slice(0, o).join('').length;
  const tag = e.tagName;
  if (tag === 'TEXTAREA' || (tag === 'INPUT' && /^(text|search|email|url|tel|password|)$/i.test(e.type || ''))) {
    const v = e.value;
    if (op === 'vyber') { e.focus(); e.setSelectionRange(u16(v, a), u16(v, b)); }
    let vy = null;
    try { if (e.selectionStart !== null) vy = [cp(v.slice(0, e.selectionStart)), cp(v.slice(0, e.selectionEnd))]; } catch (_) {}
    return JSON.stringify({text: v, vyber: vy, aktivni: document.activeElement === e, druh: tag.toLowerCase(),
      disabled: !!(e.disabled || e.readOnly)});
  }
  if (!e.isContentEditable) return JSON.stringify({text: null, vyber: null, aktivni: document.activeElement === e, druh: 'jine', disabled: true});
  const BLK = /^(DIV|P|LI|UL|OL|H[1-6]|BLOCKQUOTE|PRE|SECTION|ARTICLE|TR|TABLE)$/;
  const segs = []; let out = 0, pend = false, txt = '';
  const blockOf = n => { let x = n.parentNode; while (x && x !== e && !BLK.test(x.nodeName)) x = x.parentNode; return x || e; };
  const trailing = br => {
    const w = document.createTreeWalker(blockOf(br), NodeFilter.SHOW_ALL); w.currentNode = br; let n;
    while ((n = w.nextNode())) {
      if (n.nodeType === 3 && n.data.length) return false;
      if (n.nodeName === 'BR') return false;
      if (n.nodeType === 1 && BLK.test(n.nodeName)) return true;
    }
    return true;
  };
  const flush = n => { if (pend && out > 0) { segs.push({t: 'v', start: out, node: n}); out += 1; txt += '\n'; } pend = false; };
  const walk = n => {
    if (n.nodeType === 3) { if (!n.data.length) return; flush(n); const l = cp(n.data);
      segs.push({t: 'x', start: out, len: l, node: n}); out += l; txt += n.data; return; }
    if (n.nodeType !== 1) return;
    if (n.nodeName === 'BR') { flush(n); if (!trailing(n)) { segs.push({t: 'b', start: out, node: n}); out += 1; txt += '\n'; }
      else segs.push({t: 'p', start: out, node: n}); return; }
    const blk = n !== e && BLK.test(n.nodeName);
    if (blk) pend = true;
    for (const c of n.childNodes) walk(c);
    if (blk) pend = true;
  };
  walk(e);
  const before = n => [n.parentNode, [...n.parentNode.childNodes].indexOf(n)];
  const toPoint = o => {
    for (const s of segs) if (s.t === 'x' && o >= s.start && o <= s.start + s.len) return [s.node, u16(s.node.data, o - s.start)];
    for (let j = 0; j < segs.length; j++) { const s = segs[j];
      if ((s.t === 'b' || s.t === 'v') && o === s.start + 1) {
        const [pn, i] = before(s.node);
        if (s.t === 'v') return [pn, i];
        const nx = segs[j + 1];
        if (nx && nx.t === 'p') { const [qn, k] = before(nx.node); return [qn, k]; }
        return [pn, i + 1];
      } }
    return o <= 0 ? [e, 0] : [e, e.childNodes.length];
  };
  const toOff = (c, o) => {
    if (!e.contains(c)) return null;
    const r = document.createRange(); r.setStart(c, o); r.collapse(true);
    let acc = 0;
    for (const s of segs) {
      if (s.t === 'x') {
        if (s.node === c) return s.start + cp(s.node.data.slice(0, o));
        if (r.comparePoint(s.node, s.node.length) <= 0) { acc = s.start + s.len; continue; }
        return acc;
      }
      if (s.t === 'p') continue;
      const [pn, i] = before(s.node);
      if (r.comparePoint(pn, s.t === 'b' ? i + 1 : i) <= 0) { acc = s.start + 1; continue; }
      return acc;
    }
    return acc;
  };
  if (op === 'vyber') {
    if (document.activeElement !== e) e.focus();
    const A = toPoint(a), B = toPoint(b);
    window.getSelection().setBaseAndExtent(A[0], A[1], B[0], B[1]);
  }
  let vy = null;
  const s = window.getSelection();
  if (s && s.rangeCount) {
    const r = s.getRangeAt(0);
    const x = toOff(r.startContainer, r.startOffset), y = toOff(r.endContainer, r.endOffset);
    if (x !== null && y !== null) vy = [x, y];
  }
  return JSON.stringify({text: txt, vyber: vy, aktivni: document.activeElement === e, druh: 'contenteditable',
    disabled: false});
})(%s, %s, %s, %s)"""


def _textpole_js(prvek, op="cti", a=0, b=0):
    return TEXTPOLE_JS % (json.dumps(str(prvek)), json.dumps(op), int(a), int(b))


def _jednoduchy_uhoz(text):
    """Jeden znak, který jde napsat úhozem anglické klávesnice."""
    return len(text) == 1 and text.isascii() and (text.isalnum() or text in " .,-!?;:'\"()/@#&*+=_%")
