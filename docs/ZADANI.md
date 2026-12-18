# Tvor – co má dělat

Zadání projektu podle Pavla. Platí pro všechna vlákna, která na tvorovi pracují.

## Co to je
AI agent pro macOS, který **viditelně žije a pracuje na obrazovce**. Není to doslova pavouk: černý lesklý tekutý tvor s osmi chapadly, které se vlní, šlapou, ťukají, táhnou a ovládají věci. Vlastní design, žádná známá postava.

## Hlavní pravidlo
**Všechna práce musí být vidět.** Nic nedělá v pozadí ani schovaně. Když hledá, je vidět, jak hledá. Když píše, je vidět, jak ťuká do pole. Když mu něco zakryje okno, sám si ho odtáhne stranou.

## Co má umět
1. **Spuštění na jedno kliknutí.** Ikona Tvor v Docku / na Ploše, žádný Terminál ani příkazy.
2. **Pohyb po celé obrazovce** přes plochu, okna i Dock. Plynule, bez sekání a blikání nohou.
3. **Web:** hledá, otevírá zdroje, čte, scrolluje (chapadlo chytí stránku a táhne), kliká na odkazy, cookies odklikne a jede dál. **Pracuje v Safari uživatele**, ne ve vlastním prohlížeči, protože tam je uživatel přihlášený.
4. **Psaní:** ťuká chapadly přesně do pole, kde je kurzor. Text přibývá v rytmu ťukání.
5. **Ovládání celého Macu jako člověk:** vidí obrazovku, kliká, píše, otevírá aplikace, prochází složky ve Finderu, přetahuje soubory a okna, srovná si okna vedle sebe, po sobě zavře.
6. **Je jako živý:** dýchá, mrká, sleduje kurzor, uhne před myší, nudí se, usne, má radost a je zmatený.
7. **Doupě:** jeho vlastní hezké okno ve stylu chatu. Ukládá si tam kartičky s nálezy, skládá odpověď, ptá se tam.
8. **Komunikace přímo s tvorem:** kliknu na něj a vyskočí bublina na psaní. Otázky a potvrzení (Ano / Ne / Rozhodni sám) vyskakují u něj. Když dlouho neodpovím, pokračuje nejlepší cestou.
9. **Míň mluví, víc dělá.** Nezastavuje se, nepíše zbytečný text, jede plynule.
10. **Noční směna:** sám se vylepšuje přes Claude API (najde slabá místa, zadá úpravu, zkontroluje, porovná před a po). Ráno shrnutí a „nasadit“ nebo „zahodit“.
11. **Obchodník:** cíl je **vydělat první peníze digitálním prodejem**. Dělá průzkum, najde mezeru, vyrobí malý produkt, připraví nabídku a texty na zviditelnění, pracuje v propojených aplikacích (Gumroad, Shopify, Etsy, sociální sítě). Plán a deník vede v `BYZNYS.md`.

## Nastavení
- **Od začátku je všechno zapnuté**, uživatel si jen vypíná, co nechce.
- Jednoduché: 4 přepínače (Internet, Aplikace a soubory, Ovládání Macu, Ptát se před každou akcí) + seznam aplikací, kam nesahá.
- Stop / Esc ho kdykoli zastaví.

## Žádné zábrany v dovednostech
- Umí všechno jako člověk: Terminál, Nastavení, soubory, přihlášení, formuláře, platby, zakládání účtů a profilů, zveřejňování.
- U hesel, plateb, trvalého mazání a zabezpečení macOS jen ukáže Ano/Ne (ochrana proti tomu, aby ho ovládla cizí stránka). Sám si nic nepovolí.
- Platí samozřejmosti: kdo řekne, že nechce, toho nepřemlouvá a neosloví znovu. Žádný spam cizím lidem, žádné falešné recenze.

## Technika
- Python, overlay přes celou obrazovku, doupě ve WebKitu, Safari přes AppleScript, ovládání Macu přes Anthropic computer use.
- Instalace / aktualizace: stáhnout `web-spider-agent.zip` do Stažených a v Terminálu:
  ```
  f=$(ls -t ~/Downloads/web-spider-agent*.zip | head -1); rm -rf /tmp/tvor; ditto -xk --noqtn "$f" /tmp/tvor && bash /tmp/tvor/web-spider-agent/install.sh
  ```
- Data u tvora: `~/Applications/Tvor` (klíč, `PREDLOHA.md`, `BYZNYS.md`, `obchod/`, `tvor-debug.log`).
- Jen macOS. Verze pro Windows zatím není.

## Prodejní cyklus (cíl obchodníka)
Tvor má umět provést celý cyklus prodeje sebe sama. U každého kroku je, co udělá sám a kde čeká na Pavlovo „Ano“.

| # | Krok | Tvor sám | Pavlovo schválení |
|---|------|----------|-------------------|
| 1 | **Natočit obsah:** nahrát obrazovku, jak řeší úkol, sestříhat 30 s, přidat titulky | Nahrávání (macOS záznam obrazovky), výběr nejlepších momentů, střih (ffmpeg), titulky. Uloží do `obchod/videa/` | Výběr finální verze |
| 2 | **Zveřejnit:** TikTok, Instagram, LinkedIn, popisek + výzva „napiš DEMO“ | Připraví popisky, hashtagy, náhledy, nahraje video v Safari až k poslednímu tlačítku | **Kliknutí na Zveřejnit** |
| 3 | **Najít lidi:** firmy a lidi s tím problémem (skupiny, komentáře, LinkedIn) | Hledá ručně v Safari jako člověk, vede seznam kontaktů v `obchod/kontakty.md` (kdo, kde, jaký problém, odkaz) | Ne. Jen čte veřejné, žádné hromadné stahování |
| 4 | **Oslovit:** krátká osobní zpráva s videem k jejich problému | Napíše každému vlastní zprávu, vybere vhodné video | **Každá zpráva zvlášť** (nebo dávka max. ~10 denně, kterou Pavel projde a schválí) |
| 5 | **Odpovídat:** komentáře, zprávy, domluvit hovor/demo | Hlídá komentáře a zprávy, navrhne odpověď, navrhne termín | **Odeslání odpovědi**, potvrzení termínu |
| 6 | **Ukázat demo:** na sdílené obrazovce Tvor na jejich úkolu | Připraví scénář dema na jejich úkol a nacvičí ho předem | **Demo vede Pavel živě**, Tvor jen předvádí |
| 7 | **Nabídka:** odkaz na platbu nebo pilot + připomenutí za 2–3 dny | Připraví nabídku a platební odkaz (Gumroad/Stripe) jako koncept, hlídá termín připomenutí | **Vytvoření ceny a odkazu, odeslání nabídky i připomenutí** |
| 8 | **Zaplatí:** pomoc s instalací, prosba o referenci | Připraví návod k instalaci a text žádosti o referenci, z reference udělá nový obsah (zpět ke kroku 1) | Odeslání zpráv zákazníkovi |

**Pravidla sítí (napevno):**
- Žádné hromadné ani automatické zprávy, žádné sledování/lajkování ve velkém, žádné falešné účty. TikTok, Instagram i LinkedIn automatizaci zakazují a za spam blokují účty.
- Tvor pracuje jen v Pavlově Safari, jedním tempem jako člověk, s denními stropy (zprávy, komentáře, žádosti o kontakt).
- Každé oslovení je osobní a týká se problému toho člověka. Kdo nereaguje nebo odmítne, už ho neoslovuje.
- Nestahuje osobní údaje ve velkém, kontakty jsou jen to, co je veřejně vidět, a jen pro tenhle prodej.
- Platby a fakturace vždy dělá Pavel.

**Hotovo v kódu (15. 12.):** fronta ke schválení v doupěti (Schválit / Upravit / Zahodit), seznam zájemců (`prodej/kontakty.json`), denní stropy a tempo na síť, jedno oslovení na člověka, jedna připomínka nabídky po 3 dnech, natáčení obrazovky + střih 30 s na výšku s titulky a výzvou „Napiš DEMO“ (`natoč: <úkol>`). Kód: `prodej.py`, `video.py`.

## Zakládání účtů (hotovo v kódu 18. 12.)
- Když úkol potřebuje službu, kde Pavel nemá účet, Tvor ho založí sám v Safari: `založ mi účet na Canvě`, nebo sám uprostřed jiného úkolu. `účty` vypíše, co založil.
- Jméno a e-mail bere z `.env` (`TVOR_JMENO`, `TVOR_EMAIL`), jinak z Macu (jméno uživatele, první účet v Mailu), jinak se jednou zeptá.
- Heslo vymyslí, uloží do **Klíčenky macOS** („Tvor – doména“) a vyplní ho rovnou do pole. Mozek (Claude) heslo nikdy nevidí. Před prvním vyplněním na doméně jedno Ano/Ne s názvem domény (ochrana proti podvržené stránce).
- Ověřovací e-mail najde v aplikaci Mail (jen od domény služby), kód vyplní a odkaz otevře sám.
- CAPTCHA, SMS na telefon, platby a „Přihlásit přes Google/Apple“ dělá Pavel, Tvor ho požádá a pokračuje.
- Evidence v `obchod/ucty.json` (bez hesel). Jeden účet na službu, jen na Pavlovo skutečné jméno, žádné falešné ani hromadné účty.
- Kód: `agent/ucty.py`, test `tests/test_ucty.py`.

## Verze pro zákazníky
- Zákazník stáhne Tvora, vloží klíč `tvor_…` (dostane po zaplacení). Mozek jde přes Pavlův server (`tvor-server`): server má Pavlův Claude klíč, plány zkouška/start/pro, měsíční strop, platby přes Stripe.
- Zadá svůj web, nebo klikne **Vytvořit web** + pokyny. Web postaví **zákazníkova vlastní AI** (např. ChatGPT), kterou Tvor ovládá v Safari, pak ho zveřejní.
- Sám řeší sítě, e-maily (Mail), SMS (Zprávy), odpovědi zákazníkům a sám přichází s nápady na prodej a hned na nich dělá.
- Na Ano čeká jen: první oslovení cizího člověka, nabídka s cenou, SMS. Ostatní jde samo.

## Stav (15. 12. 2026)
- Kód je v projektu: `tvor/kod/web-spider-agent.zip` (původní nahraný: `web-spider-agent-puvodni.zip`), testy prodeje v `tvor/kod/testy/`.
- V cloudu ověřené: fronta, stropy, kontakty, připomínky, střih videa (testy prošly). Původní sada 322 testů se do ZIPu nepřenesla.
- **Na skutečném Macu neověřené:** nahrávání obrazovky, Safari režim, ovládání Macu, doupě, noční směna, obchodník.

## Další kroky
1. ~~Nahrát poslední ZIP do projektu.~~ Hotovo.
2. Pavel nainstaluje, zkusí běžný úkol v Safari a pošle, co se stalo.
3. Opravit, co na Macu nesedí. Pak `obchod 1` pod dozorem, potom `noční směna 2`.
4. Prodejní cyklus, v tomto pořadí:
   1. ~~Fronta ke schválení v doupěti.~~ Hotovo.
   2. ~~Krok 1: nahrávání, střih, titulky.~~ Hotovo, čeká na test na Macu.
   3. ~~Kroky 2–5, 7–8 v obchodníkovi (návrhy, kontakty, stropy, nabídka, připomínka, zákazník).~~ Hotovo, čeká na test na Macu.
   4. Ostrý test: `natoč: <úkol>` → schválit video → `obchod 1` pod dozorem.
