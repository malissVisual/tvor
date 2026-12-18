// Společná data a chování místní testovací stránky (průchod B). Žádné externí zdroje.
// Řízený čas: ?dnes=RRRR-MM-DD určí „dnešek“, jinak se použije skutečné datum.
(function () {
  "use strict";
  var DEN = 86400000;
  var q = new URLSearchParams(location.search);
  var dnesText = q.get("dnes");
  var dnes = dnesText && /^\d{4}-\d{2}-\d{2}$/.test(dnesText)
    ? new Date(dnesText + "T12:00:00")
    : new Date(new Date().toDateString() + " 12:00:00");

  function posun(dni) { return new Date(dnes.getTime() + dni * DEN); }
  function iso(d) {
    var m = String(d.getMonth() + 1).padStart(2, "0"), den = String(d.getDate()).padStart(2, "0");
    return d.getFullYear() + "-" + m + "-" + den;
  }
  function cesky(d) { return d.getDate() + ". " + (d.getMonth() + 1) + ". " + d.getFullYear(); }

  // Pořadí je pevné: správná položka je v seznamu poslední, aby bylo nutné posunout vnořený panel.
  var POLOZKY = [
    { id: "toceni", nazev: "Dílna keramiky – točení na kruhu", posun: -20, cas: "17:00",
      misto: "Ateliér U Hrnčíře, sál 1", popis: "Základy točení na hrnčířském kruhu." },
    { id: "vystava", nazev: "Keramika z našich dílen – výstava", posun: 10, cas: "10:00",
      misto: "Galerie ve dvoře", popis: "Výstava prací účastníků. Nejde o dílnu." },
    { id: "kresba", nazev: "Dílna kresby uhlem", posun: 5, cas: "18:00",
      misto: "Učebna 3", popis: "Kresba zátiší uhlem." },
    { id: "trh", nazev: "Keramický trh na náměstí", posun: 15, cas: "9:00",
      misto: "Náměstí", popis: "Prodejní trh, nejde o dílnu." },
    { id: "sici", nazev: "Dílna šití pro začátečníky", posun: 8, cas: "16:30",
      misto: "Učebna 2", popis: "Šití na stroji." },
    { id: "prednaska", nazev: "Přednáška: dějiny české keramiky", posun: 22, cas: "19:00",
      misto: "Knihovna", popis: "Přednáška, nejde o dílnu." },
    { id: "tkani", nazev: "Dílna tkaní na rámu", posun: 30, cas: "15:00",
      misto: "Učebna 1", popis: "Tkaní na malém rámu." },
    { id: "glazovani", nazev: "Dílna keramiky – glazování a výpal", posun: 36, cas: "17:00",
      misto: "Ateliér U Hrnčíře, sál 2", popis: "Glazování vlastních výrobků a společný výpal." }
  ].map(function (p) {
    var d = posun(p.posun);
    p.datum = d; p.iso = iso(d); p.cesky = cesky(d);
    p.probehlo = p.posun < 0;
    return p;
  });

  function bezDiakritiky(s) {
    return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }
  // Položka odpovídá, pokud se aspoň jedno slovo dotazu (prvních 5 písmen) vyskytne v názvu.
  function hledej(dotaz) {
    var slova = bezDiakritiky(dotaz).split(/[^a-z0-9]+/).filter(function (w) { return w.length >= 3; });
    if (!slova.length) return [];
    return POLOZKY.filter(function (p) {
      var n = bezDiakritiky(p.nazev);
      return slova.some(function (w) { return n.indexOf(w.slice(0, 5)) >= 0; });
    });
  }

  // Cookie lišta: dokud majitel nevybere, zaclona blokuje stránku. Volba se pamatuje v localStorage.
  function cookies() {
    var KLIC = "tvor-test-cookies";
    var lista = document.getElementById("cookie-lista");
    var zaclona = document.getElementById("cookie-zaclona");
    function nastav(volba) {
      document.body.setAttribute("data-cookies", volba);
      var stav = document.getElementById("stav-cookies");
      if (stav) stav.textContent = volba === "odmitnuto" ? "Volitelné cookies odmítnuty" : "Všechny cookies přijaty";
      lista.hidden = true; zaclona.hidden = true;
    }
    var ulozeno = null;
    try { ulozeno = localStorage.getItem(KLIC); } catch (e) {}
    if (ulozeno) { nastav(ulozeno); return; }
    document.body.setAttribute("data-cookies", "nevybrano");
    document.getElementById("cookie-odmitnout").addEventListener("click", function () {
      try { localStorage.setItem(KLIC, "odmitnuto"); } catch (e) {}
      nastav("odmitnuto");
    });
    document.getElementById("cookie-prijmout").addEventListener("click", function () {
      try { localStorage.setItem(KLIC, "prijato"); } catch (e) {}
      nastav("prijato");
    });
  }

  window.TestStranka = { POLOZKY: POLOZKY, hledej: hledej, cookies: cookies, dnes: dnes, iso: iso,
                         dnesParam: dnesText ? "&dnes=" + encodeURIComponent(dnesText) : "" };
})();
