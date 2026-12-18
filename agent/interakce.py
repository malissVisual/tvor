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
      '[role=spinbutton],[role=menuitem],[role=button],[role=tab],[aria-haspopup],[title]';
    const vse = [...document.querySelectorAll(sel)];
    e = vse.find(el => t(el) === w) || vse.find(el => t(el).includes(w)) || null;
    if (!e) {
      const l = [...document.querySelectorAll('label')].find(l => (l.innerText || '').toLowerCase().includes(w));
      e = l ? (l.control || l) : null;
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

    def _provest(self, druh, vstup, over=None):
        k = kontakt.Kontakt(druh, gen=self.gen)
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
