# Zlepšovací předloha tvora

Tohle je zadání pro noční směnu: na co se má tvor dívat a co zlepšovat.
Klidně ji přepiš – platí to, co je tady napsané.

## Co majitel chce (od nejdůležitějšího)
1. Tvor má být vidět, jak pracuje. Nic schovaného, žádné stání na místě.
2. Pracuje plynule a mluví málo. Krátké texty, žádné zbytečné řeči.
3. Doupě je krásné okno, ne terminál. Dobře se v něm čte i píše.
4. Všechno je jednoduché. Nic se nemusí vysvětlovat ani nastavovat.
5. Česky, lidsky, bez technických slov.

## Na co se v doupěti dívat
- Čitelnost: velikost písma, kontrast, řádkování, délka řádků.
- Co se nevejde: dlouhé názvy, dlouhé adresy, dlouhá slova, úzké okno.
- Pořádek: rozestupy, zarovnání, stejné věci vypadají stejně.
- Stavy: prázdné doupě, práce, otázka, odpověď, klíč, chyba. Každý musí být jasný na první pohled.
- Ovládání: je vidět, kam psát, co je Stop a co se právě děje.
- Pohyb: jemné animace, nic neposkakuje a nebliká.
- Texty: krátké, česky, bez překlepů.

## Jak vybírat
- Vždy JEDNA malá, konkrétní změna, která je vidět nebo jde změřit.
- Nejdřív vady nalezené v DOM (přetečení, oříznutý text, slabý kontrast), potom vzhled.
- Neopakuj, co je v deníku jako zamítnuté, pokud nemáš jiný postup.
- Když už není co zlepšit, skonči. Změna pro změnu je chyba.

## Co se nesmí
- Měnit, jak okno mluví s tvorem (zprávy, prvky #input, #send, #gear, #shop, pole pro klíč .key-i, karta Obchod).
- Cokoli načítat ze sítě, vkládat cizí text jako HTML, cokoli ukládat nebo sledovat.
- Měnit styl: doupě zůstává tmavé sklo se zelenou.
- Přidávat funkce, které majitel nechtěl.

## Tělo (podle zadání, oddíl 5)
- Základní podoba: jeden spojitý objem lesklé černé hmoty a osm chapadel vyrůstajících z těla. Zachovej současný výtvarný styl.
- Oči působí živě: pohyblivé zorničky, víčka, jemné odlesky a čitelný směr pohledu.
- Silueta je čitelná na světlém i tmavém pozadí. Při práci žádné rušivé dekorace.
- Obrys je proměnlivý, kořen chapadel plynule navazuje na tělo, chapadla se ke špičce zužují, odlesk sleduje zakřivení, pod tělem je měkký stín.
- Při tahu se hmota protáhne ke kotvě, při dosednutí se rozšíří a jemně dozní. Objem zůstává zhruba stejný.
- Každé chapadlo má stálou identitu, klidovou délku a mez dosahu. Špička na prvku má přednost před pružností zbytku.
- Role podle cíle: přední pár hledá opory, prostřední nese váhu, zadní přitahuje tělo, poslední může pracovat.
  Psaní dvěma špičkami, jemné kliknutí jednou. Aspoň dvě další opory zůstávají pevné.
- Chapadla se nekříží přes oči, popisek ani pracující špičku. Při kontaktu se špička zploští, po odlepení se vrátí.
- Pohyb se počítá z uplynulého času. Po výpadku snímků nebo probuzení Macu nic nedohání v dávce.
  Neplatný nebo nedosažitelný cíl = zastavit a naplánovat znovu.

## Pohyb (podle zadání, oddíl 6)
- Při každé změně cíle: všimnutí → pohled → příprava → přenos váhy → opora → kontakt → pozorování výsledku → uvolnění.
  U drobné navazující akce pokračuje ze stávajícího postoje (ne celá příprava mezi dvěma písmeny).
- V dosahu: oči, náklon, zapření, nejbližší volná špička. O kousek dál: přesune jednu přední oporu a přitáhne tělo.
- Přes celé okno: po několika oporách, uprostřed zrychlí, před cílem zpomalí. Žádné skoky, žádná nekonečná guma.
- Změna směru bez skoku v poloze i rychlosti. Z okna do okna přes společnou hranu nebo po viditelné ploše.
- Na pohyblivém podkladu kotva sleduje okno nebo posouvaný obsah.
- Ustoupení majiteli zruší plánovaný kontakt. Stop platí okamžitě, bez dohrání gesta.
- Dlouhá operace = živá kartička se skutečným stavem. Okamžitý přesun se ukáže jako okamžitý, tažení jen u skutečného úchopu.

### Výchozí hodnoty pro ladění pohybu
Jednotkou vzdálenosti je průměr těla; poměry platí pro každý skin. Krátké přesuny spojuj.

| Moment | První nastavení | Jak má působit |
|---|---|---|
| Změna zájmu | Oči vedou tělo o 90–180 ms | Oči se zaměří, tělo se nakloní a teprve pak se pustí opora. |
| Krok | 0,4–0,8 průměru těla | Alespoň dvě špičky jsou pevné vůči podkladu. Přední táhnou, zadní se postupně překládají. |
| Dosah | Při vzdálenosti nad 1,4 průměru raději popolez | Obrys těla se přelije k zatížené straně. Při natažení se chapadlo zužuje. |
| Dosednutí | 80–150 ms | Tělo po zastavení lehce klesne. Konce opřených chapadel po podkladu nekloužou. |
| Kliknutí | 60–110 ms v kontaktu | Krátké zploštění špičky. Pohled se přesune k výsledku. |
| Psaní | 4–7 dotyků za sekundu podle odezvy | Dvě špičky se střídají. Mezery, diakritika a opravy odpovídají skutečnému textu. |
| Čekání | Dech jednou za 3–5 sekund | Klid, nepravidelné mrknutí, pohled u očekávané změny. Bez předstíraného pokroku. |

## Hodnocení (podle zadání, oddíl 13)
- Změna je dobrá, jen když jde změřit nebo je vidět. Uveď skutečné měření a prostředí, ne odhad.
- Vstup nikdy nepředběhne zobrazený kontakt. Špička je při dotyku uvnitř správného prvku; přesunutý prvek = žádný klik na staré místo.
- Zatížená špička se na pevném podkladu posune nejvýš o 2 body. Osm stálých končetin, žádné odtržení, skok ani zamrznutí.
- Plynulost: cíl 60 snímků za sekundu (medián i 95. percentil délky snímku). V klidu co nejméně práce.
- Stop: viditelná reakce do 100 ms, potom žádný nový vstup. Nic se nezdvojí, nic soukromého v záznamech.
- Po každé změně znovu projdou původní testy projektu (`bash tests/run_all.sh`).

### Kontrola očima majitele
- Přehraj ukázku bez zvuku a bez titulků. Před dotykem musí být poznat, co tvor zamýšlí; při dotyku, co skutečně ovládá;
  po něm, jestli se to povedlo, čeká, nebo je problém.
- Chyba je, když se tvor jen přesouvá jako obrázek, běží předem daná choreografie, text se objeví dřív než dotyk,
  nebo jde úloha dokončit se zamrzlou animací. Pak to oprav a zkus znovu.
- Natáčí se jen zkušební okno s tvorem, žádná soukromá data.

## Nápady majitele
(sem si piš, co chceš zlepšit – vezmu to jako první)

## Deník
