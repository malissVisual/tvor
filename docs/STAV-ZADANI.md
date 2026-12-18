# Stav zadání – pracovní dokumentace

Podle `docs/TVOR-JEDNO-ZADANI.md`, oddíl 1 bod 2 a oddíl 14 bod 4. Stav k 18. 12. 2026, výchozí commit
`6b852bb`, a k tomu necommitnuté změny v pracovním stromu (viz „Rozpracováno v tomto vlákně“).
Prostředí: Linux v kontejneru, Python 3.13, bez Macu a bez skutečného Claude. **Nic z tohoto seznamu není
„ověřeno na Macu“.**

## Značky stavu

| Značka | Význam | Kam to patří podle oddílu 14.4 |
|---|---|---|
| **OVĚŘENO** | funguje a ověřeno: existuje test, který prošel (uvedený u položky) | „ověřeno v místním testu“ |
| **ČÁSTEČNĚ** | existuje částečně: kód je, ale chybí část chování nebo test | „implementováno bez ověření“ / částečně |
| **SIMULACE** | pouze simulace: funguje jen proti falešnému adaptéru, animaci nebo náhradě | „ověřeno v místním testu“ jen pro náhradu |
| **CHYBÍ** | v kódu není | „chybí nebo blokováno“ |
| **MAC** | nelze zatím ověřit: potřebuje Mac, oprávnění macOS nebo skutečnou aplikaci | „chybí nebo blokováno“ (blokováno) |
| **ROZPRAC.** | rozpracováno v tomto vlákně: necommitnuté, ještě se dokončuje | – |

Odkazy jsou ve tvaru `soubor:Třída.funkce`. Testy jsou skripty v `tests/`. Spouštějí se příkazem
`python3 tests/<soubor>.py agent`, nebo přes pytest, kde je to uvedené.

## Výsledky testů (tento běh, Linux)

| Test | Výsledek | Poznámka |
|---|---|---|
| test_aktualizace | 21 ok | |
| test_dotahni | 63 ok, **2 FAIL** | „text bez nástroje ani hotovo bez důkazu úkol neukončí“ a „pavouk přeskočí přes obrazovku rychle (2.43 s)“. Selhává i na čistém `HEAD`, takže chybu nezpůsobily rozpracované změny. Potřebuje `rich`. |
| test_facebook_pravidla | 17 ok | |
| test_klony | 124 ok | |
| test_kontrola | 11 ok | |
| test_navod | 67 ok | |
| test_ovladani | 140 ok | |
| test_prodej | 74 ok | |
| test_pruvodce | 36 kontrol ok | |
| test_ramecky | 6 ok | |
| test_safari_js | ok | |
| test_socialni | 370 ok | |
| test_uceni | 29 ok | |
| test_uhni_majiteli | 19 ok | |
| test_zaznam | 36 ok | |
| test_skins + test_visual_agent + test_locker (pytest) | 36 passed | trvá zhruba 3 minuty |
| test_natoc | **chyba** | chybí vstupní soubor `/tmp/raw.mp4`. Test nemá vlastní data. |
| test_server | **nespuštěno** | potřebuje `tests/run_test_server.sh` (falešný Anthropic na portu 9901 a `server/tvor_server.py`) |
| test_instrukce, test_souradnice (35), test_testovaci_rezim (16) | ok | ROZPRAC., nové testy z tohoto vlákna |
| `python3 -m pytest -q tests` | **nefunguje** | skripty volají `sys.exit` při importu. README zmiňuje `tests/appkit_stub.py` a `test_den_ui.py`, které v repozitáři nejsou. |

---

## Oddíl 1–2: základy a společná architektura

| Oblast | Stav | Kde (soubor:funkce) | Test / důkaz |
|---|---|---|---|
| Vstupní body: požadavek → Claude → nástroje → vstup | OVĚŘENO | `agent.py:App.do_task` → `run_task/_run_task` → `computer_agent.py:run_computer_task` → `Executor.execute/_perform`. Akci můžou spustit také `klony.py:Hejno`, `App._idle_tick` (plánovač), `dovednosti.py` a `uceni.py:sezeni` | test_dotahni, test_uceni, test_ovladani (falešný Claude) |
| Bezpečné zastavení (logika) | OVĚŘENO | `computer_agent.py:request_stop` (STOP, STOP_STICKY), `agent.py:App.request_stop`, `Overlay.stop_task` | test_uceni „stopka (Esc)“, test_klony „Esc v klonu se předá dál“, test_socialni „Stop/Esc během kola“ |
| Globální Esc (CGEventTap) | MAC | `desktop.py:EscWatcher`, `agent.py:esc_available/_ensure_esc` | rozhodovací logika: test_dotahni „Esc dál zastaví úkol“, test_uhni_majiteli `test_escwatcher_zapise_vstup_majitele_ne_tvoruv` |
| Měření vstupů: vlastní události oddělené od majitele | OVĚŘENO (logika) / MAC | `desktop.py:EscWatcher.handle` (EVENT_TAG), `OWNER_INPUT` | test_uhni_majiteli, test_dotahni „tvorova vlastní mezera pauzu nespustí“ |
| Generace úkolu a kontaktní brána | ROZPRAC. | `kontakt.py:nova_generace/Kontakt/provest`, `computer_agent.py:request_stop` (zvedá generaci), `Executor.__init__/_execute` (`kontakt.platna`) | `tests/test_kontakt.py` (11 testů: duplicita, souběh 20 vláken, stará generace po Stop + novém úkolu, nepotvrzený dotyk, zmizelý cíl, Stop během kontroly, deník bez tajného řetězce) – prochází. |
| Jedna úplná cesta v reálném okně | MAC | | |

## Oddíl 3: mozek a provedení jedné akce

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Model dostane cíl, pozorování a dostupné operace | OVĚŘENO | `agent.py:tools_for/system_for`, `computer_agent.py:build_tools/system_prompt` | test_ovladani „chyba 400 toolset_name…“, test_instrukce |
| Strukturovaný krok (taskId, stepId, generation, surface.revision, precondition, expected, onUncertain) | CHYBÍ | Model vrací akce nástroje computer-use, předpoklady ani očekávaný výsledek nevrací. | |
| Důkaz dokončení, žádné „hotovo“ bez důkazu | OVĚŘENO | `agent.py:finish_problem` | test_dotahni „práce + hotovo bez důkazu: neprojde“, „vymyšlený odkaz…“, test_ovladani „finish: údaj, který tvor opravdu viděl…“ |
| Odmítnutí neznámé operace, chybějícího cíle a špatných argumentů | ČÁSTEČNĚ | `computer_agent.py:Executor._coord/_execute`, `_err` | test_dotahni „click_element: nenalezený prvek = chyba, ne slepý klik“ |
| Rozpor v identitě, účtu nebo okně brání vstupu | ČÁSTEČNĚ | `Executor._target_guard`, `_is_target`. Ověření účtu dělají jen klony: `klony.py:prihlasen`. | test_uhni_majiteli „vepředu jiná aplikace nic nenapíše“ |
| Odchylka → zastavit smyčku nebo změnit cestu | OVĚŘENO | `computer_agent.py:_kruh` | test_ovladani „kruh: po 5 opakováních skončí“ |
| Rozlišení splněno, zamítnuto, přerušeno, chyba a nejasné | ROZPRAC. | `kontakt.py` (SPLNENO, ZAMITNUTO, PRERUSENO, NEPOTVRZENO, DUPLICITA, CHYBA) | bez testu |
| Deník nevratných operací, po pádu nic znovu nepřehrávat | ROZPRAC. | `kontakt.py:denik/nedoresene/overeno`. Funkci `nedoresene()` zatím při startu nic nevolá. | bez testu |
| Obsah polí se nezapisuje do diagnostiky | ČÁSTEČNĚ | `dlog`, `Executor._note` (bez textu), `kontakt.denik` (bez obsahu) | test s tajným řetězcem chybí |

## Oddíl 4: zrak a prostor obrazovky

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Mapa oken (pořadí, překryv, viditelnost) | ČÁSTEČNĚ | `desktop.py` (CG okna), `agent.py:Spider._scene/_cg_window`, `covered_fraction`, `klony.py:okno_klona`. Chybí jednotný model pozorování s časem a mírou jistoty. | test_klony „okno klona zakryté jiným oknem…“, „majitel okno posunul → rámeček jede s ním“ |
| Vlastní vrstva Tvora je vynechaná z rozpoznávání | OVĚŘENO | `klony.py:vlastni_pidy`, `PAUSER.own_pids` | test_ovladani „Tvor nehledá sám sebe na snímku“, test_klony „pidy overlayů klonů jsou vlastní“ |
| Web: DOM, role a geometrie | ČÁSTEČNĚ | `cdp.py:Karta.prvek_na/rect/viewport`, `agent.py:js_rect`. Rámce a vnořené posouvání nejsou řešené. | test_klony „prvek pod kurzorem jako přístupnost macOS“ |
| Mac: prvky Zpřístupnění | ČÁSTEČNĚ / MAC | `desktop.py` (strom AX, `ax_press_at`), `Executor` (`desktop_ax`, `jen_ax`) | test_dotahni „click_element: klik podle popisku“ (falešná plocha) |
| Jedno převodní rozhraní souřadnic | ROZPRAC. | `souradnice.py`. Původní převod: `computer_agent.py` geometry `to_api/fit`, `Spider.to_screen/to_page`. | test_souradnice (35 passed), test_dotahni „tam a zpět: chyba pod 1,4 bodu“ |
| Místo pro tělo (vlevo, vpravo, nad, pod; nezakrývat) | ČÁSTEČNĚ | `agent.py:free_spot`, `spider_core.py:SpiderSim._pick_side/_parkoviste/_zone_point` | test_ovladani „majitel pracuje nad Tvorovým oknem: pavouk uhne k okraji“, „maskot klona sedí pod oknem“ |
| Překážky, ztráta viditelnosti, živý náhled | CHYBÍ | Živý náhled v Doupěti není. Jako náhrada se okno přenese: `Spider._carry_window/keep_visible`. | |
| Čtení: skutečné zpracování | ČÁSTEČNĚ | `crawler.py`, `pomocnici.py`, `Spider.read_pages/_helpers_read` | test_zaznam „6 stránek souběžně…“ |

## Oddíl 5: tělo a vzhled

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Osm končetin se stálou identitou | OVĚŘENO | `spider_core.py:LEG_NAMES`, `Leg`, `SpiderSim.legs` | test_skins `test_spider_legs_stand_on_the_sim_feet_and_knees_never_jump` |
| Procedurální spojité tělo, deformace, odlesk, stín | ČÁSTEČNĚ | `SpiderSim.geometry` (deform), `paint_ops`, `skins.py:Liquid`. Zachování objemu se neměří. | test_skins `test_liquid_ops_finite_and_inside_the_dirty_rect` |
| IK s omezením délek a tlumením | ČÁSTEČNĚ | `spider_core.py:ik2` (dva články), `_tendril` (N_TEND vzorků), `MAX_STRETCH` | nepřímo test_skins (kolena neskáčou) |
| Role chapadel (opora, váha, práce), aspoň dvě pevné opory | ČÁSTEČNĚ | `_task_leg`, `_pick_side`, chůze ve skupinách GROUP_A a GROUP_B (`_gait`) | test chybí |
| Nekřížit chapadla přes oči, zploštění při kontaktu | ČÁSTEČNĚ | `_keep_out`, `_act_tap` | test_skins `test_a_tap_flashes_under_every_skin` |
| Pevný simulační krok nezávislý na snímcích | OVĚŘENO (částečně) | `SUBSTEP=1/240`, `MAX_FRAME_DT`, `SpiderSim.update` | test_skins (stopy bez skoků). Probuzení Macu a výpadek snímků netestuje nic. |
| Neplatné vstupy simulaci neshodí | OVĚŘENO | `SpiderSim.handle/_num` | test_visual_agent `test_highlight_bad_input_never_kills_the_sim` |

## Oddíl 6: pohyb, gesto a návaznost

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Sled všimnutí → pohled → … → uvolnění | ČÁSTEČNĚ | `Executor._visual("look")` před klikem, `_task_click` (CLICK_AIM_TOL), `_update_look` | test_ramecky `test_executor_lights_up_the_element_before_the_click` |
| Krok 0,4–0,8 průměru, popolezení nad 1,4 průměru | ČÁSTEČNĚ | FEMUR/TIBIA, MAX_STRETCH=1.5, HOP_DIST=380 px. Na delší vzdálenost Tvor **skáče**, kdežto zadání skoky zakazuje. | test_dotahni „pavouk přeskočí přes obrazovku rychle“ **FAIL** |
| Změna cíle za pohybu, spojitost rychlosti | CHYBÍ | Úloha se po odeslání nepřeplánuje. | |
| Z okna do okna, více displejů | CHYBÍ | | |
| Kotva v souřadnicích pohyblivého podkladu | CHYBÍ | | |
| Přerušení: Stop zruší gesto hned | ČÁSTEČNĚ | `SpiderSim._cancel_all/_end_task`, `Overlay.stop_task` | test_dotahni „mávání jde zastavit“ |
| Výchozí časování z tabulky (oči 90–180 ms, klik 60–110 ms, psaní 4–7 dotyků/s, dech 3–5 s) | CHYBÍ (měření) | konstanty ve `spider_core.py`, `type_plan` | žádné měření |

## Oddíl 7: jednotlivé interakce

| Záměr | Stav | Kde | Test |
|---|---|---|---|
| Prohlédnout nebo rozbalit (najetí) | CHYBÍ | Existuje jen `mouse_move`. Najetí ve vlastním prohlížeči ani čekání na popisek není. | |
| Klik, dvojklik, místní nabídka | ČÁSTEČNĚ / MAC | `Executor._perform` (left, right, double, triple), `desktop.ax_press_at`, `Overlay.click` → kontaktní brána. Dvě viditelné fáze dvojkliku chybí. | test_uhni_majiteli „klik do okna Safari projde“, test_ramecky |
| Přepínač a zaškrtávátko (přečíst stav, přepnout jednou) | CHYBÍ | | |
| Posuvník, výběr hodnoty, datum | CHYBÍ | | |
| Vyplnit formulář | ČÁSTEČNĚ | `klony.py:prihlas_sam` (přihlášení), `permissions.py:Policy._hard_rules` (Odeslat = dotaz) | test_klony „lišta cookies pryč…, odesláno klikem“, test_facebook_pravidla |
| Psát a opravovat (čeština, emoji, grafémy) | ČÁSTEČNĚ | `desktop.py:type_text` (NFC), `cdp.py:Karta.pis`, `Overlay.type_text`, `spider_core.py:type_plan/_task_type` (holografická klávesnice místo dvou špiček u kurzoru) | test_klony „psaní do pole: háčky v pořádku“ |
| Dlouhý text jedním vložením, schránka majitele nedotčená | ČÁSTEČNĚ | `Spider.zapis_poznamku` přes `pbcopy` a potom schránku vrátí. Schránka se tedy na chvíli přepíše. | test chybí |
| Označit úsek | ČÁSTEČNĚ / SIMULACE | `SpiderSim.set_selection/_hold_selection` (jen kresba), `triple_click` | test chybí |
| Posouvat a číst | OVĚŘENO (logika) | `Spider.scroll_by`, `Overlay.scroll`, `_task_scroll` | test_uhni_majiteli „posouvání má strop“, „posun bez změny obrazovky se řekne“, test_ovladani „neskroluje donekonečna“ |
| Přenést předmět | ČÁSTEČNĚ / MAC | `Executor` `left_click_drag` → `desktop.drag`, `Overlay.drag`, `make_visual_cb` (drag čeká na `start`). Ověření příjemce ani bezpečné zrušení není. | test chybí. V tréninku je tažení zakázané (test_ovladani). |
| Změnit okno | ČÁSTEČNĚ | `Spider._carry_window` (jen vlastní okno), `uklid.py:presun` | test_zaznam „úklid: Safari srovná…“ |
| Nabídka, dialog, klávesová zkratka | ČÁSTEČNĚ | `Executor` `key`, `pretty_combo`, `cdp.py:rozloz_klavesu`, `Spider._on_dialog` | test_klony „cmd+a → Meta + a“, test_ovladani „jen bezpečné zkratky“ |
| Stažení, uložení, export (ověřit soubor, kolize) | CHYBÍ | Výjimkou je export videa `video.py`. | test_natoc **chyba** (chybí vstup) |
| Čekání, chyba, obnova | ČÁSTEČNĚ | `Executor.settle_wait`, `_kruh`, `describe_error` | test_dotahni „ustálená obrazovka = hned (0.45 s), načítající se = čeká“ |
| Přímá operace bez prvku jako kartička v Doupěti | ČÁSTEČNĚ | `Spider.stash/note`, karty nálezů v `den_ui.py` | test_socialni „každá hotová věc hned štítek“ |

## Oddíl 8: Chrome, nativní aplikace, přerušení

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Vlastní okno Chromu přes DevTools, systémová myš se nehne | OVĚŘENO (místní test) / MAC | `cdp.py:Prohlizec/Karta` (`Input.dispatch*`), `agent.py:Spider._moje_okno`, `bez_mysi_web` | test_ovladani „vlastní okno: klik přes DevTools, myš majitele se nehne“, test_klony „Sledovat schválené kódem: klikne, isTrusted“ |
| Znovu použít otevřené karty, vazba na kartu a okno | OVĚŘENO | `Prohlizec.vezmi_okno/zavri_duplikaty`, `klony.zapamatuj_okno` | test_klony „otevřenou kartu se sítí klon převezme“, „okno, které už má jiný klon…“ |
| Hesla se nečtou, tajné údaje mimo model | OVĚŘENO | `trezor.py`, `cdp.py:Karta.vloz_tajne` | test_klony „trezor nepíše soubory ani nevolá příkazovou řádku“, test_ovladani „heslo v přehledu není“ |
| DevTools jen pro místní autorizovaný proces | ČÁSTEČNĚ | `cdp.py:porty_chromu` (lsof), `_port_soubor` | test_klony „port ladění Chromu i bez čtení jeho dat“ |
| Převzetí pracovní karty majitelem → zastavit krok | CHYBÍ | | |
| Nativní aplikace: nejdřív Zpřístupnění | ČÁSTEČNĚ / MAC | `Executor` (`desktop_ax`, `jen_ax`), `desktop.ax_press_at` | test_ovladani (trénink jen přes AX) |
| Nečinnost před vypůjčením myši (zadání: 3 s a 15 s) | ČÁSTEČNĚ | `Executor._cekej_na_mys/_mys_svoleno`. Ve skutečnosti 10 s bez dotyku, po kliku na Tvora odpočet 3 s. Hodnota 15 s před vyzdvižením okna chybí. | test_ovladani „klik na Tvora = odpočet 3 s“, „když majitel 10 s nesahá…“ |
| Finder: najít a ukázat | ČÁSTEČNĚ / MAC | `Spider.find_files/_finder`, `agent.py:search_files/resolve_folder` | test_ramecky `test_finder_window_is_lit_up_while_sniffing` |
| Finder: přesun a kopie s kontrolou cesty a kolize | CHYBÍ | | |
| Poznámky a editory (ověřit uloženou verzi) | ČÁSTEČNĚ / MAC | `Spider.zapis_poznamku` | |
| Mail a Zprávy: koncept zvlášť, odeslání zvlášť | SIMULACE / MAC | `posta.py:posli_email/posli_sms`, `prodej.py:posli_postou` | test_prodej „schválený e-mail odešel přes Mail“ (náhrada), „SMS vždy čeká“ |
| Safari na výslovné přání | ČÁSTEČNĚ / MAC | `safari.py`, `Spider._in_safari/use_browser` | test_safari_js, test_zaznam, test_klony „role: majitelovo Safari → své okno Chromu“ |
| Úklid (zavřít jen svoje, ⌘H) | OVĚŘENO (logika) | `uklid.py:plan`, `Spider._uklid_oken`, `_zavri_nove_aplikace` | test_zaznam „úklid…“, test_ovladani „po kole tréninku zavře aplikace, které si Tvor otevřel“, „cizí karta majitele se nezavírá“ |
| Klony sdílejí jedinou fyzickou myš | OVĚŘENO | `klony.py:Ruce` | test_klony „ruce drží vždy jen jeden klon“, „fronta podle příchodu“ |
| Ruční zásah majitele odebere ovládání | OVĚŘENO (logika) / MAC | `Executor._check_takeover/_owner_check/_halt_owner`, `PauseControl` | test_uhni_majiteli „majitel pohnul myší / stiskl klávesu → tvor hned končí“, test_zaznam „počkal, až ji pustí“ |
| Stop mimo frontu dlouhých úkolů | OVĚŘENO | boční vlákno v `App.handle_side` | test_ovladani „boční vlákno vyřídí kliky hned“ |
| Zpožděná odpověď modelu úkol neprobudí | ČÁSTEČNĚ / ROZPRAC. | `agent.py:kolo_preruseno`, generace v `kontakt.py` | test_uhni_majiteli „kolo po vstupu majitele se modelu ani nezeptá“ |
| Zastavený úkol po restartu sám nepokračuje | ČÁSTEČNĚ | `App.unfinished` je jen v paměti a navazuje se jen na „pokračuj“. | test_zaznam (bez restartu) |
| Overlay nekrade fokus ani kliky | OVĚŘENO (logika) / MAC | `overlay.py` (propustný bez Shiftu) | test_ovladani „tvor, který přijde pod myš, klik propustí“ |
| Klik na tělo otevře bublinu | ČÁSTEČNĚ | `overlay.py:creature_clicked`. **Vyžaduje Shift** (commit f090309), kdežto zadání chce rozlišit záměrný klik od pouhého průjezdu myši. | |

## Oddíl 9: osobnost a Šatna

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Priority událostí (Stop > majitel > schvalování > práce > hra) | ČÁSTEČNĚ | nálady a činnosti ve `spider_core.py` (`_set_mood`, `_pick_wander_act`, `_think_tick`). Výslovný rozhodčí priorit chybí. | |
| Dech, nepravidelné mrkání, spánek, probuzení | ČÁSTEČNĚ | `SpiderSim._alive/_idle/_wake`, BLINK_T, SLEEP_AFTER=45 s | test chybí |
| Kurzor: koukne, nepronásleduje, uhne | OVĚŘENO | `_react_cursor`, `CHASE_CURSOR=False`, `_start_flinch` | test_ovladani „tvor nepřibíhá ke kurzoru“, „při práci nevisí pod kurzorem“ |
| Projevy skinů ve volné chvíli | OVĚŘENO | `skins.py` („crazy moment“) | test_skins `test_every_skin_has_a_crazy_moment`, `…when_a_task_is_done…` |
| Šatna: náhled, uložená volba, ⌘K | OVĚŘENO | `locker.py`, `locker.html`, `den_ui.py` (⌘K) | test_locker (6 testů) |
| Skiny: pracovní bod podle anatomie (Swarm, Mech, Aura) | ČÁSTEČNĚ | `skins.py:Swarm/Mech/_Aura` kreslí pracovní špičku. Všechny skiny ale sdílí stejnou simulaci a pravidla kontaktu se podle skinu neliší. | test_skins `test_aura_skins_reach_the_working_tip`, `test_working_hands_are_drawn_at_the_tip`, `test_swarm_is_one_creature…` |
| Změna skinu za držení (zachovat kontakt) | ČÁSTEČNĚ | | test_locker `test_switching_skin_keeps_the_same_creature` (bez držení) |
| Omezení pohybu (uživatelská preference) | CHYBÍ | | |

## Oddíl 10: Doupě, účty a automatické režimy

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Doupě: každé tlačítko funguje | OVĚŘENO | `den_ui.py:check_html` | test_ovladani „každé $('id') v Doupěti existuje“, „Doupě projde kontrolou []“, „dlaždice a pilulky jsou klikací“ |
| **Teď** (pole, „Teď dělám“, Stop, výsledky) | ČÁSTEČNĚ | `den_ui.py` (`liveL/liveT`, `data-act="stop"`). Chybí rozlišení čekání na síť, majitele a oprávnění a živé náhledy souběžných úloh. | test_ovladani „Doupě kreslí Teď dělám“, „Teď: ke schválení + chybí“ |
| **Ke schválení** / „K odeslání“ | OVĚŘENO (logika) | `prodej.py:fronta/navrh/rozhodnuti/odeslat`, `socialni.py` (k_odeslani) | test_prodej „neschválené neodejde“, „schválení s úpravou“, test_socialni „upravený text s odkazem neodejde“ |
| Souhlas vázaný na verzi návrhu, po úpravě neplatí | ČÁSTEČNĚ | `prodej.rozhodnuti`. Žádný explicitní hash verze. | test_prodej „schválené: přesný text“ |
| **Sítě** | OVĚŘENO (simulace sítí) / MAC | `socialni.py` | test_socialni (370), test_facebook_pravidla |
| **Klony** (okno, účet, pavouk, společné stropy) | OVĚŘENO (místní test) / MAC | `klony.py:Hejno/Klon/KlonPolitika/Ruce`, `plocha_klona.py` | test_klony (124) |
| **Účty** a „Co ještě chybí“ | OVĚŘENO | `trezor.py`, `propojeni.py`, `ucet.py`, `den_ui.py` | test_ovladani „Doupě: Co ještě chybí v Účtech“, „heslo do údajů nejde“ |
| **Obchod** (zájemci, fáze, odmítnutí, BYZNYS.md, obchod/) | OVĚŘENO (fiktivní zájemce) | `obchod.py`, `prodej.py:kontakt_uloz/_kontakt_set`, `BYZNYS.md` | test_prodej (74) „kdo nechce, nedostane nic“, „odmítnutého nejde vrátit do hry“ |
| Obchod: 30s export na výšku | ČÁSTEČNĚ | `video.py`, `prodej.py:naplanuj_natoceni` | test_prodej „výběr chvil ~30 s“ ok, test_natoc **chyba** |
| **Nastavení**: přepínače, ⌘, | OVĚŘENO | `permissions.py:Policy`, `settings.json` | test_dotahni „nastavení v2 → v3: … volby majitele zůstaly“ |
| Výchozí zákaz Klíčenky, Terminálu, Nastavení systému a Hesel | ČÁSTEČNĚ (**odchylka**) | `permissions.py:DEFAULT_BLOCKED` je při `PLNE_SCHOPNOSTI` (výchozí) **prázdný**. Správci hesel jsou zakázaní pevně (`CREDENTIAL_APPS`), ostatní jsou jen „zeptat se“. | |
| Pořadí pravidel (zákaz/Stop > pověření > konkrétní Ano > dotazování > autonomie) | ČÁSTEČNĚ | `Policy.check/_check/_hard_rules/_zmekci` | test_facebook_pravidla, test_dotahni |
| Vypnutí oprávnění zasáhne i rozběhnuté kroky | ČÁSTEČNĚ | `agent.py:reload_policy` | test_socialni „vypnuté komentování neprojde ani když se model zeptá“ |
| **Učení**: předvedení (mezerník) a „uč se“ | OVĚŘENO (logika) | `agent.py:PauseControl`, `dovednosti.py`, `uceni.py:sezeni/Dozor`, `kontrola.py` | test_dotahni (pauza a ukázka), test_uceni (29), test_kontrola (11) |
| Učení: verze, proměnné, náhled, oprava a vypnutí dovednosti | CHYBÍ | `dovednosti.py` ukládá jen kroky a text zadání | |
| **Plánovač** (trvalá evidence běhů, žádný souběh ani dohánění) | ČÁSTEČNĚ | `App._idle_tick` (obchod po 3 h, sítě co 20 s), `aktualizace.tik`. Evidence běhů je jen v paměti. | test_ovladani „aktualizace nerestartuje uprostřed kola Sítí“ |
| **Noční směna** (oddělený návrh, nasadit, zahodit, vrátit) | ČÁSTEČNĚ | `nocni.py:Smena/nasadit/zahodit/vratit`. Spouští se jen příkazem, ne v povoleném čase. | **test chybí** |
| **Aktualizace** (ff-only, data zachována, jen v klidu) | OVĚŘENO | `aktualizace.py:tik/stahni_git/stahni_archiv` | test_aktualizace (21) |
| Aktualizace: ověření původu a integrity (podpis, hash) | CHYBÍ | jen SHA z GitHub API přes HTTPS | |
| Aktualizace: návrat na předchozí verzi | CHYBÍ | Git klon jde vrátit ručně. Archivní instalace přepíše kód bez zálohy. | |
| Externí služby: YouTube návod | OVĚŘENO (falešné služby) | `navod.py` | test_navod (67) |
| Externí služby: jiná AI, web | SIMULACE | `cizi_ai.py`, `tvorweb.py` | test_prodej „kód z odpovědi AI“, „web bez skriptů“ |

## Oddíl 11: instrukce pro běžícího Tvora

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Blok mezi značkami ZACATEK/KONEC_INSTRUKCI_TVORA ve skutečném promptu | ROZPRAC. | `agent/INSTRUKCE_TVORA.md`, `agent.py:_nacti_instrukce_tvora/system_for` | test_instrukce (18 ok) |

## Oddíl 12: povinné průchody

| Průchod | Stav | Kde | Test |
|---|---|---|---|
| Testovací režim jedním příkazem | ROZPRAC. | `agent/testovaci_rezim/` (`python3 -m testovaci_rezim`), `nahrada_odesilani.py` jen s `TVOR_TESTOVACI_REZIM=1` | test_testovaci_rezim (16 passed) |
| A. Najdi soubor a přesuň ho | data ROZPRAC., hledání ČÁSTEČNĚ, přesun CHYBÍ, průchod MAC | `testovaci_rezim/data.py`, `Spider.find_files/_finder` | |
| B. Přečti web a přenes nález | stránka ROZPRAC., průchod Tvorem CHYBÍ | `testovaci_rezim/stranka/` | Tvor nad stránkou neprošel end-to-end ani s falešným Claudem |
| C. Napiš a oprav text | CHYBÍ / MAC | zkušební dokument v `data.py`. Výběr slova a ochrana ruční úpravy chybí. | |
| D. Přeruš práci v nečekaném okamžiku | ČÁSTEČNĚ / MAC | takeover, Esc a generace (viz oddíl 8). Přesun nebo záměna cíle za pohybu, dialog, zoom a druhý displej chybí. | logika: test_uhni_majiteli, test_klony |
| E. Připrav zprávu a počkej | ČÁSTEČNĚ | fronta `prodej.py` je OVĚŘENO (test_prodej). Náhrada doručení je ROZPRAC. Vypršení a výpadek po přijetí chybí. | test_prodej, test_testovaci_rezim |
| F. Předveď postup a nech ho zopakovat | ČÁSTEČNĚ / MAC | `PauseControl` + `dovednosti.py`. Lekce obsahuje text zadání majitele. Proměnné ani ověření rozhraní nejsou. | test_dotahni „ukázka se zapamatuje“, „prázdná ukázka se neuloží“ |

## Oddíl 13: automatizované zkoušky a měřítka

| Zkouška | Stav | Kde / co chybí | Test |
|---|---|---|---|
| Řízený čas a opakovatelná náhodnost | ČÁSTEČNĚ | `SpiderSim(seed=…)`, `SUBSTEP`. Pro agenta řízené hodiny nejsou. | test_skins |
| Synchronizace (vstup nepředběhne kontakt) | ROZPRAC. | `Overlay.click` čeká na ack `tap` → `kontakt.provest`. `make_visual_cb` vrací False bez ack. Odchylka se neměří. | test chybí |
| Přesnost (špička v aktivní oblasti, nic na staré místo) | ČÁSTEČNĚ | `Executor` (přichycení ke středu prvku), `over()` v kontaktní bráně | test_dotahni „klik kousek vedle tlačítka → na jeho střed“ |
| Opory (posun zatížené špičky do 2 bodů) | CHYBÍ | | |
| Anatomie (bez odtržení, záměny stran, skoků) | ČÁSTEČNĚ | | test_skins (kolena a nohy neskáčou), test_visual_agent |
| Plynulost 60 fps, medián a 95. percentil | MAC | | |
| Majitel: nulová změna kurzoru, fokusu a schránky | SIMULACE / MAC | | test_ovladani „myš majitele se nehne“ (falešná plocha) |
| Stop do 100 ms, žádný vstup ze staré fronty | ČÁSTEČNĚ | generace ROZPRAC. Čas se neměří. | |
| Odezva a duplicity (dvě stejné události, pád, restart) | ROZPRAC. | `kontakt.provest` (DUPLICITA), `nedoresene()`. Pád a restart netestuje nic. | |
| Soukromí (smyšlený tajný řetězec nikde) | ČÁSTEČNĚ | | test_ovladani „heslo v přehledu není“, test_klony (trezor) |
| Hranice oprávnění (vypnutý Internet, zakázaná aplikace, prompt injection, strop klonů) | ČÁSTEČNĚ | | test_facebook_pravidla, test_dotahni, test_klony „role klona nic neobchází“, test_prodej „druhý příspěvek: strop“ |
| Doupě a údržba (skin za práce, obnova nastavení, neplatná aktualizace) | ČÁSTEČNĚ | | test_aktualizace „rozdělená historie: nic nepřepíše“, test_dotahni (migrace nastavení) |
| 20 automatizovaných běhů s různým rozložením | CHYBÍ | | |
| Neupravená ukázka běhu (video) | MAC | `tests/live/run_live.sh` (živý test na Macu) | |

## Rozpracováno v tomto vlákně (necommitnuté)

| Soubor | Co | Test |
|---|---|---|
| `agent/kontakt.py` | generace úkolu, identita kontaktu, vstup jen po potvrzeném dotyku, kontrola cíle `over()`, deník nevratných operací | `tests/test_kontakt.py` – 11 passed |
| `agent/computer_agent.py` | `request_stop` zvedá generaci, `Executor` si drží `_gen`, odmítne vstup bez potvrzeného kontaktu (`no_contact`), mezi pohybem a vstupem kontroluje generaci | nepřímo: všechny testy Executoru prošly |
| `agent/agent.py` | `Overlay.click` → `kontakt.provest`, `make_visual_cb` vrací False bez ack, `system_for` načítá `INSTRUKCE_TVORA.md` | test_ramecky, test_ovladani, test_instrukce |
| `agent/souradnice.py` | převody souřadnic web ⇄ okno ⇄ obrazovka ⇄ snímek | test_souradnice (35) |
| `agent/INSTRUKCE_TVORA.md` | blok z oddílu 11 | test_instrukce |
| `agent/testovaci_rezim/` | testovací režim pro oddíl 12 (A, B, C, E) | test_testovaci_rezim (16) |

---

## Návod

### Spuštění na Macu
1. **Instalace (doporučeno):** `cd agent && bash install.sh`. Zkopíruje Tvora do `~/Applications/Tvor`,
   sestaví `~/Applications/Tvor.app` (`tvor_app.sh`, potřebuje `xcode-select --install`), přidá ikonu do Docku
   a Tvora spustí. Příště stačí kliknout na Tvor.app.
2. **Bez instalace:** dvojklik na `agent/Pavouk.command`, nebo `cd agent && ./start.sh` (případně
   `./start.sh "najdi …"`). Při prvním spuštění se stáhne `uv`, Python 3.12, knihovny z `requirements.txt` a Chromium
   pro Playwright (1–3 minuty). Hlásí-li macOS neznámého vývojáře: pravé tlačítko → Otevřít.
3. API klíč vlož v **Doupěti** (Cmd+V do pole pro klíč). Nikdy ho neposílej do chatu.
4. Diagnostika oprávnění: `agent/.venv/bin/python agent/desktop_selftest.py` (`--bez-mysi` bez pohybu kurzoru,
   `--otevrit` otevře chybějící oprávnění v Nastavení systému).

### Oprávnění macOS a jejich účel
Oprávnění dostane **Tvor** (`cz.tvor.agent`), když běží přes Tvor.app. Při spuštění přes `start.sh` z Terminálu
je dostane **Terminál**.

| Oprávnění | K čemu | Bez něj |
|---|---|---|
| Záznam obrazovky | snímky pro Clauda, aby věděl, kam sáhnout | ovládání Macu nefunguje, web jde dál |
| Zpřístupnění | cílené stisky prvků (AX), klik a psaní, globální Esc a mezerník | Esc funguje jen v Doupěti, ovládání aplikací ne |
| Automatizace (Apple Events) | Safari, Chrome, Finder, Poznámky, Mail, Zprávy | Tvor pracuje jen ve svém okně |
| Sledování vstupu (jen některé verze macOS) | poslech Esc bez zapnutého ovládání | Esc funguje jen v Doupěti |
| Safari: „Povolit JavaScript z Apple Events“ | posouvání a cookie lišty v Safari | Tvor čte, ale neposouvá |

### Bezpečný testovací režim
- `cd agent && python3 -m testovaci_rezim` *(rozpracováno)*: vytvoří vzorová data v dočasné složce, pustí místní
  testovací stránku na 127.0.0.1, vypíše, proti čemu se který průchod zkouší, a po Ctrl+C uklidí jen svá data.
  `--kontrola` všechno připraví a hned uklidí. Náhrada odesílání (průchod E) se zapne jen s `TVOR_TESTOVACI_REZIM=1`.
- Přísnější provoz při zkouškách: `TVOR_PLNE_SCHOPNOSTI=0` (Klíčenka, Terminál, Nastavení systému a Hesla
  zakázané), `TVOR_AKTUALIZACE=0`, `PRODEJ_SAM_KAZDYCH_H=0` (obchodník sám od sebe nezačne),
  `SPIDER_NO_OVERLAY=1` (bez tvora na ploše). V Nastavení zapni „Ptát se mě před každou akcí“.
- Testy bez Macu: `python3 tests/test_<název>.py agent`. Pytest jen pro `test_skins`, `test_visual_agent`,
  `test_locker`, `test_souradnice` a `test_testovaci_rezim`. Živý test na Macu: `tests/live/run_live.sh <štítek> "<úkol>"`.

### Zastavení
- **Stop** v Doupěti (nebo tlačítko odeslání, které se během práce mění na Stop) a **Esc** v Doupěti ukončí běžící
  úkol. Tvor zůstane a čeká.
- **Esc kdekoli** funguje jen se Zpřístupněním (`desktop.py:EscWatcher`).
- **Dvakrát Esc nebo dvakrát Stop do 3 s** je nouzová brzda: Tvor se celý vypne (`Overlay.stop_task`).
  Mimo úkol vypne Tvora jen dvojité Esc.
- **✕** v Doupěti → *Ztlumit* (běží, ale nic nedělá a není vidět) nebo *Vypnout*.
- **Mezerník** během úkolu = pauza, znovu mezerník = pokračovat. Pohne-li majitel myší nebo stiskne klávesu, Tvor ustoupí.
- V Terminálu ukončí všechno Ctrl+C.

### Návrat na předchozí verzi
- **Doupě po noční směně:** napiš `vrátit` (původní doupě, noční verze se uloží do `zalohy/`) nebo `zahodit`
  (návrh se neuplatní).
- **Kód z git klonu:** `aktualizace.py` stahuje jen `merge --ff-only` a předchozí commit nezapisuje. Návrat se zatím
  dělá ručně: zjisti předchozí verzi (`git log`, nebo SHA ve starším řádku `aktualizace.log`, kam se píše
  „aktualizováno (git) na …“), pak `git checkout <sha>` a vypni automatickou aktualizaci (`TVOR_AKTUALIZACE=0` nebo
  Nastavení → Pokročilé), jinak se Tvor do 30 minut zase aktualizuje.
- **Aplikace bez gitu (archiv):** kód se přepíše bez zálohy a automatický návrat **není**. Pomůže jen přeinstalovat
  starší vydání. Data (`.env`, `settings.json`, `doupe`, `profil`) aktualizace nepřepisuje.

---

## Další kroky (seřazeno podle důležitosti)

| # | Co chybí | Nejmenší nutný další krok |
|---|---|---|
| 1 | Kontaktní brána bez testu, a ne všechny cesty vstupu přes ni vedou (`cdp.Karta.klik/pis/tah`, `Spider._real_click/_mouse_click` v Playwrightu, `_sf_tap`, klony) | Test je hotový (`tests/test_kontakt.py`); zbývá zapojit `kontakt.provest` do `cdp.Karta.klik`. |
| 2 | Výchozí zákaz Klíčenky, Terminálu, Nastavení systému a Hesel (`DEFAULT_BLOCKED` je v plném režimu prázdný) | Naplnit `DEFAULT_BLOCKED` pro **novou** instalaci. Existující `settings.json` nechat beze změny (migrace jako v2 → v3). Přidat test. |
| 3 | Žádný strukturovaný krok (precondition, expected, revize povrchu), žádné přeplánování při posunu nebo záměně cíle | Přidat do `kontakt.Kontakt` pole `cil` (role, název, rect, revize) a v `Executor` předat `over()`, které těsně před vstupem znovu přečte prvek pod bodem (AX nebo `cdp.prvek_na`). |
| 4 | Neměří se doba Stopu (100 ms) ani odstup kontaktu od vstupu | Zapsat časové značky (`tap` ack, `provest`, vstup) do `dlog` a test s `tests/fake_overlay.py`, který změří odstup a čas do zastavení. |
| 5 | Aktualizace: bez ověření integrity a bez návratu na předchozí verzi | V `aktualizace.py` uložit předchozí SHA do `.verze.json` a před přepsáním archivu zálohovat `agent/`. Přidat příkaz „vrátit verzi“. Integrita: přijímat jen podepsaný tag nebo kontrolní součet archivu. |
| 6 | Průchod B ani jiný průchod Tvorem neproběhl end-to-end | Spustit `run_task` s falešným Claudem nad `testovaci_rezim/stranka` v headless Chromiu a zkontrolovat uložený nález. |
| 7 | Sada testů není spustitelná jedním příkazem, 2 FAIL v test_dotahni, test_natoc bez dat, README odkazuje na neexistující soubory | Přidat `tests/run_all.sh`, test_natoc ať si vyrobí krátké video přes ffmpeg, opravit nebo aktualizovat oba FAIL a README. |
| 8 | Chybí interakce: najetí, přepínač, posuvník a datum, stažení a export, přesun souboru s kolizí | Začít přepínačem: přečíst `AXValue` nebo `checked`, a když už stav odpovídá cíli, dotyk vynechat. Test s falešnou plochou. |
| 9 | Pohyb: skoky místo kroků, změna cíle, okno do okna, kotva na pohyblivém podkladu, test opor | Zrušit HOP (několik kroků místo skoku) a přidat test, že posun zatížené špičky je nejvýš 2 body (`SpiderSim` s pevným seedem). |
| 10 | Nečinnost 3 s / 15 s podle zadání, klik na tělo bez Shiftu | Konstanty do `Executor`/`overlay.py` a rozlišení záměrného kliku (stání nad tělem s krátkým stiskem) bez Shiftu. |
| 11 | Plánovač bez trvalé evidence běhů, noční směna bez testu a bez časového okna | Zapisovat běhy do `beh.jsonl` (začátek, konec, výsledek, zámek proti souběhu) a napsat `tests/test_nocni.py` pro nasadit, zahodit a vrátit. |
| 12 | Učení bez verzí, proměnných a vypnutí dovednosti, lekce obsahuje text zadání | V `dovednosti.add` ukládat verzi a příznak `zapnuto` a místo textu zadání ukládat zobecněný účel. |
| 13 | PREDLOHA.md nemá oddíly o těle, pohybu a hodnocení (oddíl 14.3) | Doplnit kompatibilní sekci a autorské požadavky zachovat. |
| 14 | Všechno označené MAC | Na Macu spustit `desktop_selftest.py` a `tests/live/run_live.sh` pro průchody A, C, D a F a výsledky zapsat sem. |

## Etapa 2 (18. 12. 2026) – co se změnilo proti tabulkám výše

| Oblast | Nový stav | Důkaz |
|---|---|---|
| Web vstupy přes kontaktní bránu (`cdp.Karta.klik/tah/kolecko/klavesa/pis`, `Spider._real_click/_mouse_click/_sf_click_link/_sf_cookie`) | OVĚŘENO v místním testu (stub CDP) | `tests/test_brana_web.py` 15 passed |
| Kontrola prvku těsně před klikem (`elementFromPoint` = tentýž prvek) | OVĚŘENO v místním testu | `tests/test_brana_web.py` |
| Výchozí zákaz Klíčenka / Terminál / Nastavení systému / Hesla (nová instalace; uložený seznam majitele se nemění; Ano zákaz neruší) | OVĚŘENO v místním testu | `tests/test_zakazy.py`. Pozor: `agent/settings.json` je v gitu s prázdným seznamem, čistý `git clone` zákaz nedostane. |
| Přeplánování: `retarget` (plynule, bez skoku polohy i rychlosti), `abort`/`cancel` bez dotyku, neplatné souřadnice → `error` | OVĚŘENO v místním testu (simulace); agent.py `retarget` zatím neposílá | `tests/test_preplanovani.py` 12 passed |
| Měřítka oddílu 13 na simulaci | Přesnost 0 px, opory 0 px, 114/114 dotyků v cíli ve 20 bězích, Stop v simulaci 4–17 ms, v bráně < 25 µs | `tests/test_meritka.py` 10 passed, 3 xfail |
| Výchozí hodnoty pohybu (oddíl 6) | ODCHYLKA: kontakt 137 ms (cíl 60–110), krok 2,7 průměru těla (cíl 0,4–0,8), psaní 12 dotyků/s (cíl 4–7) | `tests/test_meritka.py` xfail |
| Aktualizace: integrita (SHA, úplnost archivu, kompilace), záloha, `navrat()` / `python3 agent/aktualizace.py --navrat` | OVĚŘENO v místním testu | `tests/test_aktualizace_navrat.py` 39 ok |
| Restart po aktualizaci „bez neuložené práce a čekajících vstupů“ | CHYBÍ (kontroluje se jen nečinnost 60 s) | – |
