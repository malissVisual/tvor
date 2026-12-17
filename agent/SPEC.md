# 🕷️ Web Spider v2 – architektura

## Zjištěná slabá místa (v1)
1. **Sekání**: Playwright `slow_mo=60` se aplikuje na KAŽDÝ `mouse.move` → krok pavouka trvá ~70 ms, pohyb je trhaný. Navíc agent posílal pozice overlayi jen každý 3. krok.
2. **Malý pavouk**, nohy jsou jen kmitající čárky, žádná chůze, žádné „dělání věcí“.
3. Klik a scroll nejsou animované – pavouk jen „je“ u prvku, stránka skroluje sama.
4. Animace řízená agentem (Python + IPC) = nutně nerovnoměrná. Animace musí žít v overlayi (vlastní 60fps smyčka), agent posílá jen **povely** a čeká na **potvrzení**.
5. Stahuje se zbytečně `chromium-headless-shell` (100 MB) → `playwright install --no-shell chromium`.

## Komponenty
- `spider_core.py` – ČISTÝ Python (bez závislostí): simulace pavouka. Procedurální chůze s IK nohama (2 segmenty, koleno), každá noha má nášlapný bod na „zemi“ (souřadnice obrazovky), krok = zvednutí a oblouk na nové místo, střídavá chůze (skupiny A: L1,R2,L3,R4 / B: R1,L2,R3,L4). Výstup = geometrie k vykreslení. Testovatelné na Linuxu.
- `overlay.py` – macOS renderer (PyObjC/AppKit): průhledné okno bez interakce nad vším, kreslí geometrii z `spider_core`, 60 fps, čte povely ze stdin, potvrzení píše na stdout.
- `render_preview.py` – renderer stejné geometrie přes cairo do PNG/GIF (ověření v cloudu).
- `agent.py` – mozek (Claude) + Playwright; posílá povely overlayi a synchronizuje se s ním.

## Souřadnice
Obrazovka, počátek vlevo nahoře, jednotky = body (CSS px při zoomu 100 %). Overlay si převádí na AppKit (y zdola).

## Protokol agent → overlay (stdin, 1 JSON na řádek)
| povel | pole | chování | potvrzení (stdout) |
|---|---|---|---|
| `walk` | `id,x,y[,speed]` | tělo dojde na (x,y), nohy kráčí | `{"ack":id,"event":"done"}` po dojití |
| `click` | `id,x,y` | pokud je cíl dál než dosah, dojde blíž (cíl ~ 0.75 dosahu před tělem), natočí se k cíli, zvedne přední nohu, ŤUKNE špičkou přesně do (x,y) (+ vlnka/ripple), noha se vrátí | `{"ack":id,"event":"tap"}` v okamžiku dotyku (agent v tu chvíli provede skutečný klik), pak `{"ack":id,"event":"done"}` |
| `scroll` | `id,dy,ms[,x,y]` | přední noha se zapře o bod (x,y) (default: před tělem), a táhne ho o `-dy` (dolů skrol = noha táhne nahoru) lineárně/ease po dobu `ms`; tělo stojí, ostatní nohy se jen přizpůsobí | `{"ack":id,"event":"start"}` hned při zahájení tahu (agent spustí JS skrol stejné délky), `{"ack":id,"event":"done"}` po konci. |dy| ≤ 260 na jeden tah – větší skroly agent dělí na víc tahů střídavě levou/pravou nohou (`leg":"L"|"R"`). |
| `type` | `id,x,y,w,text[,cps,cw]` | dojde k poli, přední chapadla střídavě ťukají podél pole (viz Psaní) | `start`, N× `keys{from,to}` (agent píše `text[from:to]`), `done` |
| `say` | `text[,for]` | bublina s textem (default 7 s) | – |
| `mode` | `mode: wander|follow|rest` | wander = sám se prochází po ploše, rest = sedí na panelu (po 45 s usne) | – |
| `mood` | `mood: happy|confused|focused|neutral` | nálada (viz níže) | – |
| `stop` | – | zruší frontu i běžící povel | `cancelled` pro každý |
| `quit` | – | ukončí | – |

Při startu overlay vypíše `{"ready":true,"screen":[w,h]}`.

### Protokol 2 (panel)
- Povely mají klíč `cmd`, potvrzení `{"ack":id,"event":"done|tap|start|error|dropped|cancelled"}` (`tap` nese `x,y`, `start` skutečné `dy,ms` po oříznutí).
- `ready` nese i `panel`, `size`, `protocol:2`.
- Agent → panel: `need_key[,error]`, `status{text}`, `answer{text,sources[]}`, `busy{on}`.
- Panel → agent (stdout): `{"task":…}`, `{"key":…}`, `{"quit":true}` (zavření panelu, Cmd+Q/Cmd+W). EOF na stdin = overlay skončí bez `quit`.
- Agent posílá `scroll` bez `x,y` – bod úchopu volí overlay před tělem ve směru tahu, tělo se mezi tahy nepřesouvá (agent jen předem postaví pavouka tak, aby úchop padl do stránky).

### Psaní (`type`) – „je vidět, jak ťuká do search baru“
`{"cmd":"type","id":n,"x":X,"y":Y,"w":W,"text":"…"[,"cps":c][,"cw":px]}`
- `(X,Y)` = bod obrazovky na začátku textu v poli (kurzor/levý okraj textu, svisle střed řádku), `W` = šířka pole pro text (bez `w`: `len(text)*cw+16`), `cw` = šířka znaku v px (default 8), `cps` = znaků/s (volitelné).
- Tvor dojde tak, aby měl pole pohodlně před sebou (stojí pod polem čelem nahoru, u spodního okraje obrazovky nad ním), zvedne obě přední chapadla a ta střídavě (L/P) rychle ťukají; ostatních 6 chapadel stojí. Tělo se naklání k poli a při každém ťuknutí se mírně zhoupne; malá vlnka.
- Ťuknutí `i` dopadne přesně na `(X + off, Y)`, kde `off = ((from+to)/2 · cw) mod min(W, 320·SPIDER_SIZE)` – kurzor postupuje s textem, u delšího textu se vrací na začátek; vždy `X ≤ x ≤ X+W`.
- Kadence: bez `cps` krátký text 1 znak = 1 ťuk, ~12 ťuků/s; delší text se dělí na kousky (mezera kousek ukončí), aby psaní trvalo ≤ ~4 s (max 48 ťuků). S `cps`: celkem `len/cps` s, nejvýš 14 ťuků/s (kousky po `ceil(cps/14)` znacích).
- Potvrzení (v tomto pořadí, nic jiného pro dané `id`):
  1. `{"ack":n,"event":"start","taps":N,"ms":M}` – chapadla se zvedají; `M` = odhad doby od teď do posledního ťuku (informativní, pro timeout).
  2. N× `{"ack":n,"event":"keys","from":a,"to":b,"x":…,"y":…}` v okamžiku dotyku – **agent teď napíše `text[a:b]`**. Rozsahy jsou souvislé, nepřekrývají se, jdou popořadě a pokryjí celý text právě jednou (`from` prvního = 0, `to` posledního = `len(text)`; indexy = Python `str`, tj. code pointy).
  3. `{"ack":n,"event":"done"}` ~0.1 s po posledním `keys` (prázdný text → hned jen `done`).
- `stop` během psaní → `{"ack":n,"event":"cancelled"}` a už nic dalšího; agent **nedopisuje** zbytek (zrušeno). Chybné argumenty → `error`; přetečení fronty → `dropped`.
- Agent: timeout na `start` jako u kliku (~6 s, tvor může jít přes obrazovku), pak `ms + 2 s` na `done`; po vypršení / `error` / `dropped` dopíše agent zbytek `text[poslední_to:]` sám (text se nikdy neztratí).

### Nálada (`mood`) a myš
- `{"cmd":"mood","mood":"happy|confused|focused|neutral"}` – bez potvrzení (neznámá nálada s `id` → `error`). `happy` (~2.2 s): radostné poskakování a vrtění, přední chapadla mávají, oči jako obloučky ^ ^. `confused` (~2.2 s): nakloněná „hlava“, jedno oko přimhouřené, nad tělem „?“, chapadlo se drbe o tělo. Pak se vrátí základní nálada. `focused`: užší oči, při vykonávání povelů o 30 % rychlejší chůze (trvá do `neutral`). `neutral` vše resetuje. Gesta s chapadly jen když neběží povel; povely nálada nikdy neruší ani nezpožďuje.
- Kurzor: overlay každý snímek volá `sim.set_cursor(x, y)` (`NSEvent.mouseLocation`, převedeno na souřadnice vlevo nahoře hlavní obrazovky). Oči ho sledují (při povelu sledují cíl). Jen když je tvor nečinný v režimu `rest`/`wander` (žádný povel ve frontě): pohybující se kurzor blíž než ~90 px → lekne se, odcupitá ~150 px pozpátku a dívá se na kurzor; stojící kurzor 170–500 px daleko → občas zvědavě přijde a opatrně do něj šťouchne chapadlem. Nikdy z toho nejsou potvrzení ani skutečné kliky. V `follow` a během povelů se kurzor jen sleduje očima.
- Spánek: v `rest` po 45 s bez povelu se stočí těsněji, dýchá pomaleji, zavře oči, stoupají „z“. Probudí ho jakýkoli povel (rovnou ho vykoná) nebo kurzor blíž než ~140 px (protáhne se, pak případně uskočí).
- Vždy: dýchání (pulz těla), náhodné mrkání, jemné vlnění a kroucení konců chapadel, občas přešlápne chapadlem. `wander`: prochází se, zastaví se a rozhlíží, protahuje chapadla, „myje“ si dvě chapadla o sebe, vykoukne zpoza okraje obrazovky (částečně mimo) a vrátí se, zvědavě ťukne do prázdna (jen vizuálně).

Nepřijde-li potvrzení do timeoutu (walk 6 s, click 5 s, scroll ms+3 s, type viz výše), agent pokračuje (nikdy se nezasekne).

## Vzhled
- Tělo: hlavohruď + zadeček, cca 2.5× větší než v1 (zadeček ~ 44×54 px), červená přesýpací hodiny, 8 očí (2 velké), chelicery.
- Nohy: 8, každá 2 segmenty (stehno ~ 70 px, holeň ~ 85 px při scale 1), tloušťka zužující se, kloub (koleno) vystouplý nahoru/ven, tmavá s jemným odleskem. Dosah ~150 px.
- Stín pod tělem, ripple při ťuknutí.
- `SPIDER_SIZE` (env, default 1.0) škáluje vše.

## Výkon
- Overlay: okno, které se posouvá s tělem (velikost pokryje dosah nohou + bublinu, ~ 700×560), layer-backed view, kreslení ≤ 3 ms/snímek.
- Agent: `slow_mo=0`, žádné `page.mouse.move` po krocích – jen jeden `mouse.move` + `mouse.click` při ťuknutí. Skrol v prohlížeči JS animací (rAF, stejná délka jako tah nohy).


## Verze 3 – plynulý pohyb a přesná interakce se stránkou

### Změřené příčiny potíží (v2 na skutečném Macu)
| příznak | příčina (změřeno) | řešení |
|---|---|---|
| „blikají nohy“ | špičky chapadel se při chůzi/otáčení přesouvaly až 60–95 px za snímek (stroboskop); navíc po chapadlech běhal bílý odlesk | dva režimy pohybu (viz níže), měkčí křivka kroku, stálé odlesky → nejvýš ~25 px/snímek, žádné přeskoky |
| poskakování celého tvora | okno tvora se stěhovalo/zvětšovalo spolu s ním | jedna pevná průhledná vrstva přes celou obrazovku, překresluje se jen „špinavý“ obdélník |
| „píše do prázdna“ | ťuky mířily tam, kde pole bylo PŘED kliknutím a kde text podle odhadu šířky znaku „měl být“; špička chapadla byla tenká jako jehla | poloha kurzoru se měří ve stránce po každém úderu (`caret`), špička je viditelná ploška se září |
| skrol „není vidět“ | tah trval ~0,4 s s kubickou křivkou (většina pohybu za ~120 ms), úchop bez značky | chapadlo se natáhne daleko, úchop svítí (overlay i značka ve stránce), delší tah s mírnou křivkou |

### Pohyb
- **Chůze** (≤ `STEP_SPEED` 300 px/s, cesty < `FLOW_DIST` 360 px): tvor jde libovolným směrem bez otáčení.
- **Proudění** (delší cesty a rychlé otočky): chapadla se pustí a vlají za tělem (přední dvě vedou jako tykadla),
  žádné kroky; po dojezdu se postupně zapřou.
- Test `test_tips_never_strobe` hlídá < 31 px/snímek a žádné překlopení chapadla.

### Protokol – doplňky
| povel / zpráva | pole | chování |
|---|---|---|
| `scroll` | + `ymin`,`ymax` (pruh obrazovky, kde leží stránka) | overlay zvolí tah k sobě / tlak od sebe podle toho, kam je tvor otočený (nejmenší otáčení), a celý tah se vejde do pruhu; jinak tělo popojde |
| ack `start` (scroll) | + `x`,`y` | bod úchopu na obrazovce → agent do něj nakreslí značku přímo ve stránce (jede s obsahem) |
| `caret` | `id` (id povelu `type`), `x`,`y` (kurzor na obrazovce), `at` (kolik znaků je napsáno), `xr` (pravý okraj textu v poli) | zbývající ťuky míří na skutečný kurzor; bez potvrzení |
| křivka tahu | `ease_scroll(t) = t²(3−2t)` | stejná v overlayi i v JS skrolu |

### Stránka → obrazovka (agent)
Tři zdroje: vzorec z JS (`screenX/Y` + lišty), skutečný rám okna od systému (CoreGraphics, bez oprávnění),
a opravdové události myši (`screenX − clientX`) – ty mají přednost a pamatují se jako korekce.
Vše se zapisuje do `tvor-debug.log` (řádky `[map]`, `[type]`).

### Efekty ve stránce (`window.__spiderFX`)
`target(rect)` / `press()` / `untarget()` – rámeček kolem prvku a stisk při doteku; `ring(x,y)`; `grip(x,y)` / `ungrip()`;
`typing(on)`; `caret(el)` – přesná poloha textového kurzoru (zrcadlový prvek).


## Verze 4 – tvor vnímá plochu a nepracuje schovaně
- **`think`** `{on}` – AI přemýšlí: tvor se rozhlíží, ťuká, přechází, nad hlavou tři tečky (bez potvrzení).
- **`drag`** `{id, x, y, dx, dy, ms}` – chapadlo uchopí věc v (x, y) a odnese ji o (dx, dy); špička jede přesně po
  `start + d·ease_scroll(t/ms)`, tělo jde s ní (na delší cestu „proudí“). Potvrzení `start {ms, dx, dy, x, y}` v okamžiku
  úchopu (agent od té chvíle hýbe skutečnou věcí stejnou křivkou) a `done`.
- **Viditelnost okna** (agent, `Spider.keep_visible`): před každou akcí na webu se ze seznamu oken systému
  (CoreGraphics, bez oprávnění) zjistí, jestli okno prohlížeče nezakrývají okna před ním (> 10 %). Když ano:
  najde se volné místo vpravo/vlevo (`free_spot`) a chapadlo tam okno odnese za titulek (`drag` + posun okna přes
  CDP `Browser.setWindowBounds`, bez přebírání fokusu); když volné místo není, okno jde dopředu (`open -a`).
- **Tažení na ploše** (computer use): `left_click_drag` se ukazuje povelem `drag` – chapadlo věc nese.
- **Soubory**: `find_files` (jen názvy; otevře složku ve Finderu, nález označí). Skutečná práce ve Finderu a
  aplikacích (proklikávání, skrol, přetahování, psaní) běží přes `use_computer` s pokyny `VISIBLE_WORK_CS`.
- **Nastavení**: tovární stav = vše zapnuto (`permissions.FACTORY`), panel má 4 přepínače (`Policy.schema_cs`).


## Verze 5 – doupě (okno tvora)
Místo „terminálového“ panelu má tvor **doupě**: okno ~440×620 (jde zvětšit), ve kterém bydlí (sedí na jeho horní
hraně), střádá nálezy a skládá odpověď. Majitel s ním mluví přímo tam – úkoly, navazující zprávy i odpovědi na
otázky tvora píše do jednoho pole (Enter odešle, Shift+Enter nový řádek); během práce je místo odeslání **Stop**.

- `den_ui.py` – `DEN_HTML`: celé okno jako jedna samostatná stránka (HTML/CSS/JS, žádné síťové zdroje,
  `Content-Security-Policy: default-src 'none'`). Vše, co přijde z webu nebo od modelu, se vkládá jen jako text;
  odkazy nemají `href` (okno nemůže nikam odejít) – kliknutí pošle hostiteli `{open:url}` a jen `http(s)`.
- `overlay.py` – `DenPanel(Panel)`: stránka běží ve `WKWebView` (PyObjC `WebKit`), který je obsahem okna panelu.
  Nativní prvky `Panel`u existují dál mimo okno a **zrcadlí** každý povel, takže dialogy (Nastavení, „Smí tvor…?“,
  oprávnění), Stop/Esc i protokol jsou tytéž a návrat k nativnímu panelu nic neztratí.
- **Záchranná cesta** (jednou se zapíše důvod na stderr a pokračuje se nativním panelem ve stejném procesu, se
  stejným stavem): chybí `pyobjc-framework-WebKit`, `WKWebView` nejde vytvořit, do `DEN_READY_TIMEOUT` (6 s od
  prvního snímku; `SPIDER_DEN_TIMEOUT`) neproběhne podání ruky, proces WebKitu spadne, nebo okno není na
  `about:blank`. `SPIDER_DEN=0` = rovnou nativní panel.
- **Podání ruky** (musí fungovat oba směry, jinak by okno bylo hluché): stránka pošle `{ready:true}` → hostitel v ní
  vyhodnotí `{cmd:"ping"}` → stránka odpoví `{pong:true}`. Teprve pak se doupě používá; povely do té doby čekají
  ve frontě (a nativní zrcadlo je má hned).

### Protokol – doplňky
| směr | zpráva | chování |
|---|---|---|
| agent → panel | `note{title,url,snippet[,kind]}` | nález: kartička na „vlákně“ úkolu (`kind`: `found` = výsledek hledání, `read` = přečtená stránka; stejná URL = tatáž kartička). Agent posílá první 3 výsledky každého hledání a každou přečtenou stránku (titulek, URL, ~160 znaků textu). Nativní panel: řádek `• titulek — web`. |
| agent → panel | `user{text}` | úkol, který nepřišel z okna (příkazová řádka) – ukáže se jako zpráva majitele |
| agent → tvor | `toss[,x,y]` | kapka letí obloukem od tvora do (x, y) za ~0,5 s (`TOSS_MIN`–`TOSS_MAX`), dopadne s vlnkou; bez potvrzení, práci neruší, víc kapek vylétá po `TOSS_GAP`. Bez `x,y` doplní overlay místo v okně (`drop_point`), bez panelu se povel zahodí. Agent ji posílá s každým `note`. |
| stránka → hostitel | `{ready:true}`, `{pong:true}`, `{task}`, `{key}`, `{reply:id,text}`, `{stop:true}`, `{settings:true}`, `{open:url}`, `{log:text}` | `window.webkit.messageHandlers.den.postMessage(obj)`; hostitel z nich dělá tytéž zprávy na stdout jako nativní panel (`reply` nese id z povelu `ask`, ne kopii ze stránky – čísla z JavaScriptu jsou `double`), `settings` otevře nativní Nastavení, `open` výchozí prohlížeč, `log` jde na stderr |
| hostitel → stránka | `window.den.handle({cmd:…})` | `status`, `user`, `note`, `ask`, `ask_close`, `answer`, `busy`, `computer`, `need_key`, `focus`, `ping`; povely před dokončením podání ruky čekají ve frontě. `answer` začínající „⚠️“ = chybová kartička, „Zastaveno“ = tichý řádek. |

## Verze 6 – noční směna (nocni.py)

- Příkazy v doupěti (`nocni.prikaz`, jen krátké přesné tvary): `noční směna [N]`, `nasadit`, `zahodit`, `vrátit`,
  `zpráva`. `App.do_task` je předá `nocni.proved` – bez smyčky úkolů a bez paměti rozhovoru.
- Kolo: prohlídka (dílna = stránka se dvěma rámečky „teď | návrh“, 7 stavů doupěte, DOM audit `AUDIT_JS`
  v šířce 400 a 340 px, snímky) → kontrolor (Claude, nástroj `zadani`/`hotovo`) → stavitel (Claude, nástroje
  `uprav`/`hotovo`, přesná náhrada textu v HTML) → kontrola → přijato/zamítnuto (jedna oprava).
- Kontrola návrhu: `den_ui.check_html` (stejné CSP, nic z `GUARDED` nesmí přibýt, žádné nové `post(`),
  `Zrcadlo.smlouva` (ping, Enter → task, Stop, otázka, klíč, nastavení, cizí text zůstává textem), žádná chyba
  v konzoli, žádný požadavek do sítě, okno samo nic neposílá, skóre auditu nesmí vzrůst, verdikt kontrolora
  nad snímky před/po.
- Soubory vedle kódu: `PREDLOHA.md` (zadání + deník), `dilna/den.html` (návrh s otiskem tovární stránky),
  `dilna/kola/<čas>-NN/` (zadání, diff, snímky), `dilna/zprava.{md,html}`, `den.html` (nasazeno), `zalohy/`.
- `den_ui.current_html()` dá overlayi nasazenou verzi jen se správným otiskem a po `check_html`; když se
  v okně nerozběhne (`den_fail`), `mark_bad` ji odloží a příště naběhne tovární.
- Stropy `NOC_KOL`/`NOC_HODIN`/`NOC_TOKENU`; 3 zamítnutí po sobě nebo 2 chyby po sobě směnu ukončí;
  přetížené API se zkouší znovu (5/25/90 s); `caffeinate -i` drží Mac vzhůru.
- Vestavěný skřítek ve stránce (`SPIDER_INIT_JS`) se už nevkládá do vnořených rámečků.

## Verze 7 – obchodník (obchod.py) a mluvení s tvorem na obrazovce

- `run_task(..., extra=)`: role navíc (`.system`, `.tools`, `.names`, `.max_steps`, `.handle(name, args, spider)`);
  `ask_claude` přidá text k systémovému promptu a nástroje před `finish`.
- Obchodník: příkazy `obchod [N]`, `obchod zpráva` (`obchod.prikaz`). Sezení = `run_task` se zadáním složeným
  z `BYZNYS.md` (bez starého deníku) a výpisu složky `obchod/`. Nástroje: `denik` (přepíše části Další krok /
  Čeká na majitele / Co vím o majiteli / Plán a připíše řádek do deníku), `uloz_soubor` + `precti_soubor`
  (jen uvnitř `obchod/`, přípony .md .txt .html .csv, bez skriptů, předchozí verze jako `.predchozi`),
  `potvrzeni` (`Spider.confirm`; Ano se zapíše do `Extra.approved`).
- Ovládání počítače během sezení: `obchod.PC_RULES` v systémovém promptu sub-agenta (nemačkat tlačítka, která
  zveřejní / odešlou / zaplatí / založí účet / odsouhlasí) a `obchod.mark_task`: značku „MAJITEL POTVRDIL: …“
  vkládá jen kód podle skutečných potvrzení, z textu modelu se odstraní.
- Poznámky majitele během práce: overlay → `{"hint": text}` → `Overlay._hints` → `run_task` je přidá jako textový
  blok za výsledky nástrojů; přijde-li poznámka těsně před `finish`, tvor ještě neskončí.
- `ASK_WAIT` (240 s): bez odpovědi na `ask_user` tvor pokračuje sám.
- Overlay: `HitView` v malém okně (úroveň nad vrstvou tvora) sleduje tělo tvora; klik → `Panel.creature_clicked`
  → `show_bubble()`. Bublina (`_dialog`, neaktivující) u tvora: otázka (`ask`) s polem, „Odeslat“ a „Rozhodni
  sám“ (= prázdná odpověď), nebo psaní tvorovi (`{"task"}` v klidu, `{"hint"}` při práci). Dialog „Smí tvor…?“
  se staví vedle tvora (`near_creature`). Selže-li vytvoření klikacího okna, overlay běží bez něj.

## Verze 8 – karta Obchod, propojené aplikace, trvalý profil prohlížeče

- Doupě: tlačítko `#shop` → `{biz:{open:true}}`; povel `{cmd:"biz", profile:{web, about, apps:[{id,name,ok}]}, note}`
  vykreslí kartu `.biz`; karta posílá `{biz:{web, about[, connect][, start]}}` (při práci nic neposílá).
  Overlay (`den_message`) propustí jen klíče web/about/connect (text ≤ 600) a open/start (true).
- Agent: `{"biz": …}` je vedlejší zpráva (`App.handle_side` → `obchod.z_okna`): uloží `byznys.json`, případně
  `obchod.propojit` (otevře přihlášení, čeká na „hotovo“ majitele – `Overlay.ask`, 15 min), vrátí kartu
  s poznámkou; `start` zařadí úkol „obchod“. První „obchod“ bez `byznys.json` jen ukáže kartu.
- `obchod.clean_url`: jen http(s) s doménou; `obchod.profil_cs()` jde do zadání každého sezení.
- Prohlížeč: `launch()` zkusí `launch_persistent_context(profile_dir())` (`profil/` vedle kódu, mimo headless),
  při chybě obyčejné okno bez paměti. `PersistentBrowser` nahrazuje objekt Browser pro `BrowserHost`.
- Noční směna: scéna „obchod“ a bod smlouvy (tlačítko, propojení, start) – noční verze doupěte kartu nesmí rozbít.

## Verze 9 – práce v majitelově Safari (safari.py)

- `safari.chce_safari`: volba majitele (`SPIDER_BROWSER`, `prohlizec.txt`, příkazy „pracuj v safari“ / „pracuj ve
  svém okně“) nebo automaticky na Macu, pokud výchozí prohlížeč není prokazatelně jiný (JXA dotaz na NSWorkspace).
- `safari.Safari`: tvorovo okno v Safari přes `osascript` (skripty `S_*`, argumenty přes `on run argv`): nové okno
  s rozměry vedle doupěte, `set URL of current tab of window id N`, čtení `text` / `source` / `URL` / `name`,
  `bounds`, volitelně `do JavaScript` (posun, cookies) – když ho Safari nedovolí, zkusí se jen jednou.
  Zavřené okno → nové. `NotAllowed` (‑1743) = chybí Automatizace.
- `Spider.search/open`: nejdřív `_in_safari(_sf_search/_sf_open)`; při `NotAllowed`/chybě `_sf_drop` (hláška, karta)
  a pokračuje se ve vlastním okně. Výsledky hledání se čtou ze zdroje stránky (`safari.parse_results`: DuckDuckGo
  html, Bing, obecné odkazy). Tvor ťuká do okna Safari (`bounds`) a táhne stránku (`Overlay.scroll` + `scrollBy`).
- `ACTIVE_NOTE` (dodatek systémového promptu) říká modelu, že pracuje v Safari a klikání/psaní dělá `use_computer`.
- `Spider.show_url` (propojení aplikace z karty Obchod) otevírá v Safari, jinak ve vlastním okně.

## Verze 10 – vizuální vrstva (src/visual_agent.py)

- Nový povel overlaye `highlight{x,y,w,h[,for][,rgb]}`: svítící rámeček s rohy kolem oblasti obrazovky (body,
  počátek vlevo nahoře). Bez potvrzení, práci neruší, náběh a doznění `HIGHLIGHT_FADE`, výchozí doba
  `HIGHLIGHT_DUR` (meze `HIGHLIGHT_MIN`–`HIGHLIGHT_MAX`), nejvýš `HIGHLIGHT_LIMIT` rámečků, stejná oblast
  znovu = jen prodlouží svícení. Ořízne se na obrazovku; `highlight{clear:true}` (nebo bez `w,h`) a `stop`
  zhasnou všechny. `rgb` = barva v 0..1, jinak barva skinu. Kreslí `spider_core.highlight_ops` (pavouk i Trigon);
  `geometry()` ho počítá do `bbox`, takže overlay překresluje jen to, co musí.
- `visual_agent.Visual(overlay)` nad `agent.Overlay` nebo vlastním `OverlayProcess` (`overlay.py --no-panel`):
  `focus_area`, `read_area`, `point(x, y, on_tap)`, `walk_to`, `message`, `mood`, `switch_to`, `clear`.
  Modul nikdy neklikne ani nepíše; `point` zavolá `on_tap` volajícího v okamžiku ťuknutí (bez overlaye hned,
  po Stop nikdy). Bez overlaye jen vypisuje `[Vizuál] …`. Ukázka `python src/visual_agent.py [--kola N]`
  je konečná a ukazuje jen uprostřed obrazovky.
