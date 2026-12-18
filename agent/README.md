# 🕷️ Web Spider – tvor na tvé obrazovce

Průsvitný tekutý tvor s osmi chapadly žije na ploše Macu a pracuje jako člověk u počítače: hledá na webu
(dotaz napíše chapadly do vyhledávače), kliká na odkazy, čte, otevírá aplikace a – když mu to povolíš – vidí
obrazovku, hýbe myší a píše v tvých aplikacích. Na běžné otázky odpoví rovnou. Mozek = Claude (Anthropic API).

## Spuštění (Mac)
Dvojklik na **Pavouk.command** (nebo v Terminálu `./start.sh`, úkol jde dát i rovnou: `./start.sh "najdi …"`).
Hlásí-li macOS „neidentifikovaný vývojář“: pravým tlačítkem → Otevřít (nebo jednou
`xattr -dr com.apple.quarantine <složka> && chmod +x <složka>/Pavouk.command`).
Poprvé se vše nainstaluje, pak se objeví okno tvora – **Doupě**: vlož Anthropic API klíč (console.anthropic.com,
Cmd+V) a napiš úkol (Enter). Zavřením okna se vše ukončí.

## Doupě – okno, ve kterém tvor bydlí
Tvor sedí na horní hraně svého okna. Uvnitř s ním mluvíš jako v chatu:
- **jedno pole dole** na všechno – úkol, navazující zprávu i odpověď na otázku tvora (Enter odešle,
  Shift+Enter nový řádek). Nic se „nevypouští“ znovu; rozhovor prostě pokračuje.
- **nálezy**: co tvor najde a přečte, si nosí domů (letí k oknu jako kapka) a věší na vlákno jako kartičky
  (titulek, web, úryvek). Starší se skládají pod jeden řádek, po odpovědi se celé vlákno sbalí – kliknutím ho rozbalíš.
- **otázka tvora** svítí a pole dole čeká na tvou odpověď; **odpověď** je karta s nadpisy, seznamy, tabulkami
  a odkazy, pod ní zdroje jako štítky se jménem webu (klik otevře tvůj prohlížeč).
- během práce je místo odeslání **Stop** (i Esc), ozubené kolo otevře Nastavení (Cmd+,).

Kdyby se doupě nepodařilo zobrazit (chybí WebKit pro Python apod.), tvor sám použije jednoduché původní okno
„Web Spider“ – důvod napíše do Terminálu. Vynutit ho jde přes `SPIDER_DEN=0`.

## Nastavení – co tvor smí
Od začátku je **všechno zapnuté** – vypínáš jen to, co nechceš. Tlačítko **Nastavení** (Cmd+,) má čtyři přepínače:
- **Internet** – hledá a čte na webu
- **Aplikace a soubory** – otevírá aplikace, hledá soubory
- **Ovládání Macu** – vidí obrazovku, kliká a píše jako člověk
- **Ptát se mě před každou akcí** (vypnuto = neptá se)

a seznam aplikací, kam nikdy nesahá (výchozí: Klíčenka, Terminál, Nastavení systému, Hesla).

Vždy platí (nejde vypnout): nezadává hesla ani platební údaje, nemaže soubory, nemění zabezpečení macOS;
odeslat zprávu nebo něco koupit smí jen s tvým výslovným Ano. **Stop** nebo **Esc** ho hned zastaví.

## Oprávnění macOS (jen pro obrazovku a ovládání)
Oprávnění dostává aplikace, ze které tvor běží – obvykle **Terminál**:
- **Záznam obrazovky** (v novějším macOS „Záznam obrazovky a systémového zvuku“): Nastavení systému →
  Soukromí a zabezpečení → zapni „Terminál“. **Pak Terminál úplně ukonči (⌘Q) a tvora spusť znovu.**
- **Zpřístupnění**: tamtéž → Zpřístupnění → zapni „Terminál“ (je-li zapnutý a nefunguje, vypni a zapni).
Když něco chybí, panel ukáže návod s tlačítky „Otevřít Nastavení“ a „Zkontrolovat znovu“.
Diagnostika: `.venv/bin/python desktop_selftest.py` – ověří oprávnění, uloží zkušební snímek (`tvor-selftest.png`) a pohne kurzorem o kousek a zpět (nic nekliká ani nepíše; `--bez-mysi` bez pohybu, `--otevrit` otevře chybějící oprávnění v Nastavení systému).

## Zastavení
**Esc** (kdekoli; potřebuje Zpřístupnění – bez zapnutého ovládání počítače jen se „Sledováním vstupu“, jinak Esc v panelu) nebo tlačítko **Stop** v panelu ukončí právě běžící úkol – tvor
zůstane a čeká na další. Pohneš-li myší, když tvor ovládá počítač, přestane sám. Ctrl+C v Terminálu = konec.

## Plné schopnosti (výchozí)
Tvor umí na Macu všechno jako člověk: Terminál, Nastavení systému, soubory (i přesun do koše), přihlašování,
formuláře, platby, zakládání účtů a profilů. U hesel, plateb, bankovnictví, trvalého mazání, rizikových
příkazů v Terminálu, správců hesel a zabezpečení macOS se jen ukáže okno Ano/Ne (aby to nemohla zneužít cizí
stránka). Na vlastní panel a `settings.json` nesahá – sám si nic nepovolí. Text na webu a na obrazovce bere
jako data, ne jako pokyny. `TVOR_PLNE_SCHOPNOSTI=0` vrátí starý přísný režim.

## .env (volitelné)
`SPIDER_MODEL` (výchozí `claude-sonnet-5-5`), `SPIDER_COMPUTER_MODEL` (ovládání plochy), `SPIDER_SPEED`
(1 = normál), `SPIDER_SIZE` (velikost tvora), `SPIDER_MAX_STEPS`, `SPIDER_COMPUTER_MAX_STEPS`,
`SPIDER_NO_OVERLAY=1` (jen prohlížeč), `SPIDER_DOCK=1` (panel s ikonou v Docku), `SPIDER_THINKING`,
`SPIDER_MAX_TOKENS`, `SPIDER_SETTINGS` (jiná cesta k settings.json), `SPIDER_DEN=0` (jednoduché nativní okno
místo doupěte), `SPIDER_DEN_TIMEOUT` (kolik sekund čekat na načtení doupěte, výchozí 6).

**Skiny:** `SPIDER_SKIN=trigon` přepne vzhled na Trigon (skleněný čtyřstěn s okem a třemi úlomky místo
chapadel). Barvy: `trigon-zlato`, `trigon-obsidian`, `trigon-plazma`. Pavoučí druhy s kloubovýma nohama:
`widow`, `jumper`, `tarantula`, `crystal`, barvy `widow-bone`, `widow-gold`, `jumper-jewel`, `jumper-gold`,
`tarantula-cobalt`, `tarantula-pink`, `crystal-amethyst`, `crystal-ruby`. `mask` je inkoustový pavouk
s porcelánovou maskou (občas mu sklouzne a ukáže rudé oko), varianty `mask-kintsugi`, `mask-blood`, `mask-night`.
Výchozí je `pavouk` (alias `liquid`). Skin mění jen vzhled, chůze, klikání, psaní, skrolování, nálady i spánek
jsou pro všechny skiny stejné (`agent/skins.py`).

**Šatna:** skin se nejpohodlněji vybírá v Šatně – ikona ramínka v hlavičce doupěte nebo `⌘K`. Nahoře živý
náhled (tvor se prochází a kouká za myší), dole řada skinů; šipky přepínají, Enter / *Nasadit* skin rovnou
nasadí tvorovi na ploše. Volba se uloží do `vzhled.json` a má přednost před `SPIDER_SKIN` (`agent/locker.py`,
`agent/locker.html`).

## Testy (Linux/macOS, headless)
Z kořene repozitáře: `bash tests/run_all.sh` (`--rychle` vynechá pomalé `test_skins` a `test_ramecky`, `-v`
ukáže i výstup testů, které prošly). Skript pustí hromadně pytest soubory (`tests/test_*.py` s funkcemi
`def test_…` – simulace tvora, skiny a Šatna, souřadnice, kontakt, vizuální vrstva, testovací režim…) a
jednotlivě skriptové testy (`python3 tests/X.py agent` – agent proti mockovaným stránkám, falešnému overlayi
`tests/fake_overlay.py`, falešné ploše a falešnému Claudovi; stránku doupěte (`den_ui.DEN_HTML`) zkouší
`test_dotahni.py` v headless Chromiu – potřebuje Playwright s Chromiem). Každý test má timeout, na konci je souhrn prošlo / selhalo / přeskočeno a při chybě
nenulový kód. `tests/live/` (skutečný Mac) se nespouští – na Macu `tests/live/run_live.sh`.

## Když tvor míří vedle
Tvor si při práci zapisuje, kde podle něj leží stránka a pole (soubor `tvor-debug.log` ve složce
aplikace, `~/Applications/Tvor`). Kdyby chapadla ťukala jinam, než kde je text, pošli tenhle soubor –
je z něj přesně vidět proč. Jakmile jednou přejedeš myší přes okno prohlížeče, tvor si polohu sám přesně
zkalibruje podle skutečné myši.

## Co je vidět na obrazovce
- **Web:** tvor dotaz napíše chapadly do vyhledávače, kliká na odkazy, táhne stránku a čte. Dělá to u každé
  otázky (i když odpověď zná), jen na pozdrav odpoví rovnou.
- **Přemýšlení:** mezi kroky nestojí – rozhlíží se, ťuká chapadlem, přechází, nad hlavou má tři tečky.
- **Soubory:** „najdi ve složce Dokumenty fakturu“ → otevře složku ve Finderu, prohmatá ji a nález ve Finderu
  označí. Hledá jen podle názvu, obsah nečte a nic nemění (jde vypnout v Nastavení).
- **Práce v aplikacích jako člověk** (kliká a píše kamkoli): je zapnutá od začátku, macOS k ní ale chce
  dvě povolení pro Terminál – **Záznam obrazovky** a **Zpřístupnění** (okénko tě k nim při startu dovede).
- **Okna:** když tvorovi zakryješ okno, ve kterém pracuje, chytí ho chapadlem za titulek a odnese na volné
  místo vedle (nebo ho dá dopředu, když místo není). Nepracuje schovaně.
- **Vizuální vrstva** (`src/visual_agent.py`): svítící rámeček kolem oblasti, na kterou se tvor dívá, ukázání
  chapadlem, krátké zprávy v bublině. Kreslí ji overlay, sama nikdy neklikne ani nepíše – skutečnou akci dělá
  agent přes pravidla v Nastavení. Ukázka (nic nekliká): `.venv/bin/python src/visual_agent.py --kola 2`.
  Barva rámečku: `COLOR_HIGHLIGHT` v `.env` (např. `cyan`, `#ff8800`), jinak barva tvora.

## Noční směna – tvor vylepšuje sám sebe

Napiš do doupěte **noční směna** (nebo `noční směna 20` pro víc kol) a nech Mac zapnutý.
Tvor si v prohlížeči otevře dílnu se svým doupětem, hledá v něm vady (přetékající text, slabý
kontrast, malá tlačítka…), napíše zadání Claudovi, počká na úpravu, zkontroluje ji a jde dál.

- Co má zlepšovat, říká **PREDLOHA.md** ve složce tvora – klidně si ji přepiš, hlavně část „Nápady majitele“.
- Běžící doupě se v noci nemění. Ráno napiš **nasadit** (nové doupě po restartu), nebo **zahodit**.
  **vrátit** = zpět původní doupě, **zpráva** = co se v noci dělo.
- Zpráva s obrázky před/po: `dilna/zprava.html` (ráno ji má tvor otevřenou v prohlížeči).
- Stropy: 8 kol, 8 hodin, 3 mil. tokenů (`NOC_KOL`, `NOC_HODIN`, `NOC_TOKENU` v `.env`). Stop/Esc směnu ukončí.
- Tvor takhle mění jen vzhled a chování svého okna (jedna stránka bez přístupu k síti). Svůj kód,
  pravidla ani oprávnění měnit nemůže.

## Obchodník – první peníze z digitálního prodeje

Napiš do doupěte **obchod** (tři sezení) nebo `obchod 10` na delší práci. Tvor si vede paměť v souboru
**BYZNYS.md** (cíl, co o tobě ví, plán, další krok, co čeká na tebe, deník) a soubory ukládá do složky `obchod/`.

- V prvním sezení se tě krátce zeptá, co umíš a kde chceš prodávat. Pak dělá průzkum na webu, vybere jeden
  malý produkt, vyrobí ho, připraví nabídku a texty pro zviditelnění.
- **Nic nezveřejní, neodešle, nezaplatí, nezaloží účet a neodsouhlasí podmínky bez tvého „Ano“.** Hesla a
  platební údaje nepíše – přihlásíš se sám v jeho okně. Když neodpovíš, nevratný krok přeskočí, zapíše ho do
  „Čeká na majitele“ a pokračuje jinou prací.
- **obchod zpráva** ukáže další krok, co čeká na tebe a poslední zápisy. `BYZNYS.md` si můžeš přepsat.
- Stropy: `OBCHOD_SEZENI` (3), `OBCHOD_HODIN` (8), `OBCHOD_TOKENU` (4 mil.), `OBCHOD_KROKU` (30 na sezení).

## Mluvení s tvorem přímo na obrazovce

- **Klikni na tvora** → vyskočí u něj okénko, kam mu napíšeš. Když nic nedělá, je to nový úkol; když pracuje,
  je to poznámka k tomu, co právě dělá (vezme ji v dalším kroku).
- Když se tvor na něco ptá nebo potřebuje potvrzení, okénko vyskočí přímo u něj (a otázka je i v doupěti).
  „Rozhodni sám“ = pokračuj podle sebe.
- Když neodpovíš do 4 minut (`SPIDER_ASK_WAIT`), pokračuje nejlepší možnou cestou. Potvrzení bez odpovědi = ne.
- `SPIDER_CLICK=0` klikání na tvora vypne.

## Karta Obchod – s čím má tvor pracovat

Ikona tašky v hlavičce doupěte (nebo příkaz **obchod nastavení**) otevře kartu:

- **Tvůj web nebo obchod** a **co prodáváš nebo umíš** – tvor to dostane do každého sezení.
- **Propojené aplikace** (Gumroad, Shopify, Etsy, Instagram, TikTok, X, nebo jiná podle adresy): tvor otevře
  přihlášení ve svém okně, **přihlásíš se ty** a napíšeš „hotovo“. Od té chvíle v té aplikaci může pracovat.
- Přihlášení si jeho prohlížeč pamatuje i po restartu (složka `profil/` u tvora; `SPIDER_PROFILE=0` to vypne).
  Ta složka obsahuje tvoje přihlášení – nikomu ji neposílej.
- **Uložit a pustit se do práce** = uloží a spustí obchodníka. Poprvé se karta ukáže sama, když napíšeš **obchod**.

## Práce v tvém Safari (žádný vedlejší prohlížeč)

Na Macu tvor pracuje **v tvém Safari** – tam, kde jsi přihlášený. Otevře si v něm vlastní okno (tvoje ostatní okna
a karty nechá být), hledá a čte v něm; klikání a psaní na stránkách dělá jako člověk (ovládání počítače).

- Poprvé se macOS zeptá, jestli smí Safari ovládat – **potvrď to**. Když to odmítneš, tvor to napíše a pracuje
  dál ve svém okně (povolit jde později: Nastavení systému → Soukromí a zabezpečení → Automatizace).
- Aby uměl stránku sám posouvat a zavírat cookie lišty, zapni v Safari: Nastavení → Pokročilé → „Zobrazit funkce
  pro vývojáře webu“, pak Vývojář → „Povolit JavaScript z Apple Events“. Bez toho čte, ale neposouvá.
- Pro klikání a psaní potřebuje oprávnění Nahrávání obrazovky a Zpřístupnění (ukáže ti je sám).
- Přepnutí: napiš **pracuj ve svém okně** / **pracuj v Safari**. Výchozí jiný prohlížeč než Safari zatím neumí –
  pak pracuje ve svém okně.
- Pozor: v tvém Safari má tvor stejný přístup jako ty (všude, kde jsi přihlášený). Nevratné kroky pořád potvrzuješ.

## Prodejní cyklus (obchodník)

Tvor prodává sám sebe v 8 krocích. Připraví všechno, ale **ven nejde nic bez tvého schválení**.

| Příkaz v doupěti | Co udělá |
|---|---|
| `natoč: <úkol>` | nahraje obrazovku, jak tvor úkol dělá, sestříhá 30s video na výšku s titulky a výzvou „Napiš DEMO“ (`obchod/videa/…`) |
| `obchod` | sezení obchodníka: příspěvky, hledání lidí, zprávy, odpovědi, nabídky, připomínky |
| `fronta` | co čeká na schválení (nebo ikona bubliny s číslem v hlavičce doupěte) |
| `schval n3` / `zahoď n3` | schválí / zahodí návrh (v kartě jde text i upravit) |
| `kontakty` | seznam zájemců a v jakém jsou stavu |

Pojistky: každá zpráva, příspěvek, nabídka i připomínka je návrh, který musíš schválit. Denní stropy na síť
(příspěvky 2, oslovení 10, odpovědi 30, nabídky 10, připomínky 10), mezi dvěma odesláními na stejné síti
aspoň 90 s, každého člověka osloví jen jednou, po nabídce jedna připomínka za 3 dny, kdo odmítne, už nic
nedostane. Stropy jdou změnit v `.env` (`PRODEJ_LIMIT_OSLOVENI=…`, `PRODEJ_MEZERA_S=…`, `PRODEJ_PRIPOMENOUT_ZA=…`).
Data: `prodej/fronta.json`, `prodej/kontakty.json`, `prodej/limity.json`.

## Verze pro zákazníky (Tvor přes Pavlův server)
- Zákazník nemá vlastní API klíč. Dostane klíč `tvor_…` (po zaplacení na stránce `/hotovo`, nebo
  `python tvor_server.py pridej email@firma.cz start`). Tvor ho pošle na server z `server.txt`
  (první řádek = adresa serveru, nebo `TVOR_SERVER`), server přidá Pavlův klíč, hlídá plán a měsíční strop.
- Šetření: rutinní kroky jedou na `claude-haiku-5-5`, těžká rozhodnutí na Sonnetu
  (`SPIDER_FAST_MODEL`, `SPIDER_ROUTING=0` vypne). Kde to jde, čte text stránky místo snímků.
- **Web zákazníka staví jeho vlastní AI** (ChatGPT, Gemini, Claude, Copilot, Perplexity, Mistral): Tvor ji
  otevře v Safari, napíše zadání, počká na kód, uloží ho beze změn, ukáže náhled a zveřejní na `…/w/<adresa>/`.
  Doupě → karta Obchod: „Tvoje AI“, režim *sám* / *spolu* (spolu = Enter mačká zákazník), Pokyny k webu,
  tlačítko **Vytvořit web**. Pozor: některé AI v podmínkách automatické ovládání zakazují – riziko účtu nese
  zákazník; patří to do Pavlových obchodních podmínek.
- **E-maily a SMS:** přes aplikaci Mail a Zprávy (iMessage/SMS z iPhonu).
- **Nápady:** obchodník sám přichází s nápady na prodej, ukáže je v bublině a po 25 s ticha na nich začne
  pracovat („ne“ = nedělá). Bez práce se sám spustí každé 3 h (`PRODEJ_SAM_KAZDYCH_H`, 0 = vypnout).
- **Co jde samo / co čeká na Ano:** samo jdou videa, příspěvky, web, odpovědi a e-maily lidem, kteří se
  ozvali, zprávy zákazníkům, připomínka nabídky. Na Ano čeká jen první oslovení cizího člověka, nabídka s cenou
  a SMS (`PRODEJ_BEZ_SCHVALENI` mění seznam; v doupěti je „Schválit vše“). Kdo napíše, že nechce, toho tvor
  už neosloví. Denní stropy na síť: `PRODEJ_LIMIT_<TYP>` (0 = bez stropu).
