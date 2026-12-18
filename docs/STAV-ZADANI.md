# Stav zadání – pracovní dokumentace

Podle `docs/TVOR-JEDNO-ZADANI.md`, oddíl 1 bod 2 a oddíl 14 bod 4. Stav k 18. 12. 2026 po etapách 1–4: commit
`90e5b3f` (etapy 1–3) a necommitnuté změny etapy 4 v pracovním stromu.
Prostředí: Linux v kontejneru, Python 3.13, bez Macu a bez skutečného Claude. **Nic z tohoto seznamu není
„ověřeno na Macu“.**

**Souhrn (126 položek v tabulkách oddílů 1–13, počítá se podle první značky v buňce Stav):**
OVĚŘENO 60 · ČÁSTEČNĚ 53 · CHYBÍ 6 · MAC 4 · SIMULACE 3 · ROZPRAC. 0 · smíšené 0.
Z toho 26 položek nese jako druhou značku MAC (např. „OVĚŘENO / MAC“, „ČÁSTEČNĚ / MAC“): místní stav platí, ale
chování na skutečném Macu ověřené není. Přibyly 2 řádky („Restart po aktualizaci…“ z dodatku etapy 2 a „Sada jedním
příkazem“).
Před etapami 2–4 to bylo: OVĚŘENO 32, ČÁSTEČNĚ 56, CHYBÍ 19, ROZPRAC. 8, MAC 4, SIMULACE 3, smíšené 2 (ze 124).

## Značky stavu

| Značka | Význam | Kam to patří podle oddílu 14.4 |
|---|---|---|
| **OVĚŘENO** | funguje a ověřeno: existuje test, který prošel (uvedený u položky). Závorka říká, proti čemu (simulace těla, falešná plocha, headless Chromium…) | „ověřeno v místním testu“ |
| **ČÁSTEČNĚ** | existuje částečně: kód je, ale chybí část chování, zapojení nebo test | „implementováno bez ověření“ / částečně |
| **SIMULACE** | pouze simulace: funguje jen proti falešnému adaptéru, animaci nebo náhradě | „ověřeno v místním testu“ jen pro náhradu |
| **CHYBÍ** | v kódu není | „chybí nebo blokováno“ |
| **MAC** | nelze zatím ověřit: potřebuje Mac, oprávnění macOS nebo skutečnou aplikaci | „chybí nebo blokováno“ (blokováno) |

Odkazy jsou ve tvaru `soubor:Třída.funkce`. Testy jsou v `tests/`. Celá sada se spouští jedním příkazem
`bash tests/run_all.sh` (pytest soubory hromadně, skripty jednotlivě `python3 tests/<soubor>.py agent`).

## Výsledky testů (tento běh, Linux, `bash tests/run_all.sh`)

**Prošlo 21 z 21 skriptů a pytest 205 passed (14 souborů), 0 selhání, 1 přeskočený (test_server).** Trvá asi 4,5 minuty.

| Test | Výsledek | Poznámka |
|---|---|---|
| pytest: test_brana_web 15, test_interakce 16, test_kontakt 11, test_locker 6, test_meritka 13, test_preplanovani 12, test_pruchod_b 14, test_ramecky 6, test_skins 17, test_soubory 10, test_souradnice 35, test_testovaci_rezim 16, test_uhni_majiteli 21, test_visual_agent 13 | 205 passed | test_meritka už bez xfail; test_interakce a test_pruchod_b běží nad místní stránkou v headless Chromiu |
| test_aktualizace | 21 ok | |
| test_aktualizace_navrat | ok (0 chyb) | integrita, záloha, `navrat()` |
| test_dotahni | ok (0 chyb) | dřívější 2 FAIL opravené (důkaz dokončení, chůze přes obrazovku po krocích < 3 s) |
| test_dovednosti_verze | ok (0 chyb) | |
| test_facebook_pravidla | 17 ok | |
| test_instrukce | 18 ok | |
| test_klony | ok (0 chyb) | |
| test_kontrola | 11 ok | |
| test_natoc | ok | vstupní video si vyrobí přes ffmpeg (bez ffmpeg SKIP) |
| test_navod | 67 ok | |
| test_nocni | ok (0 chyb) | |
| test_ovladani | 140 ok | |
| test_presmerovani | ok | |
| test_prodej | 74 ok | |
| test_pruvodce | ok | |
| test_safari_js | ok | |
| test_socialni | 370 ok | |
| test_uceni | 29 ok | |
| test_zakazy | ok (0 chyb) | |
| test_zaznam | 36 ok | |
| test_server | **přeskočeno** | v prostředí chybí `anthropic/httpx/uvicorn/fastapi` (`pip install -r server/requirements.txt`), pak běží přes `tests/run_test_server.sh` |
| `tests/live/` | **nespouští se** | potřebuje skutečný Mac (`tests/live/run_live.sh`) |

---

## Oddíl 1–2: základy a společná architektura

| Oblast | Stav | Kde (soubor:funkce) | Test / důkaz |
|---|---|---|---|
| Vstupní body: požadavek → Claude → nástroje → vstup | OVĚŘENO | `agent.py:App.do_task` → `run_task/_run_task` → `computer_agent.py:run_computer_task` → `Executor.execute/_perform`. Akci můžou spustit také `klony.py:Hejno`, `App._idle_tick` (plánovač, `NOCNI_PLAN`), `dovednosti.py` a `uceni.py:sezeni` | test_dotahni, test_uceni, test_ovladani (falešný Claude), test_pruchod_b (skutečný `run_task` s falešným Claudem nad místní stránkou) |
| Bezpečné zastavení (logika) | OVĚŘENO | `computer_agent.py:request_stop` (STOP, STOP_STICKY, `kontakt.nova_generace`), `agent.py:App.request_stop`, `Overlay.stop_task` | test_uceni „stopka (Esc)“, test_klony „Esc v klonu se předá dál“, test_socialni „Stop/Esc během kola“, test_brana_web `test_stop_mezi_pohybem_a_klikem_nic_neklikne` |
| Globální Esc (CGEventTap) | MAC | `desktop.py:EscWatcher`, `agent.py:esc_available/_ensure_esc` | rozhodovací logika: test_dotahni „Esc dál zastaví úkol“, test_uhni_majiteli `test_escwatcher_zapise_vstup_majitele_ne_tvoruv` |
| Měření vstupů: vlastní události oddělené od majitele | OVĚŘENO (logika) / MAC | `desktop.py:EscWatcher.handle` (EVENT_TAG), `OWNER_INPUT` | test_uhni_majiteli, test_dotahni „tvorova vlastní mezera pauzu nespustí“ |
| Generace úkolu a kontaktní brána | OVĚŘENO (místní test) | `kontakt.py:nova_generace/Kontakt/provest`, `Executor._execute` (`kontakt.platna`), web: `cdp.py:Karta.klik/tah/kolecko/klavesa/pis`, `Spider._real_click/_mouse_click/_sf_click_link/_sf_cookie`, `Overlay.click` → `kontakt.provest`; používají ji i `soubory.py` a `interakce.py` | test_kontakt (11: duplicita, souběh 20 vláken, stará generace po Stop + novém úkolu, nepotvrzený dotyk, zmizelý cíl), test_brana_web (15, stub CDP), test_presmerovani |
| Jedna úplná cesta v reálném okně | MAC | Linuxová náhrada: průchod B v headless Chromiu (oddíl 12) | test_pruchod_b (jen headless, bez plochy Macu) |

## Oddíl 3: mozek a provedení jedné akce

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Model dostane cíl, pozorování a dostupné operace | OVĚŘENO | `agent.py:tools_for/system_for`, `computer_agent.py:build_tools/system_prompt` | test_ovladani „chyba 400 toolset_name…“, test_instrukce |
| Strukturovaný krok (taskId, stepId, generation, surface.revision, precondition, expected, onUncertain) | CHYBÍ | Model vrací akce nástroje computer-use bez předpokladů a očekávaného výsledku. Uvnitř nese `kontakt.Kontakt` generaci, krok a kontrolu `over()`, dovednosti mají `ocekavani` – modelový formát kroku ale není. | |
| Důkaz dokončení, žádné „hotovo“ bez důkazu | OVĚŘENO | `agent.py:finish_problem` | test_dotahni „práce + hotovo bez důkazu: neprojde“, test_ovladani „finish: údaj, který tvor opravdu viděl…“, test_pruchod_b `test_run_task_finish_s_datem_a_odkazem_ulozeno_a_overeno` |
| Odmítnutí neznámé operace, chybějícího cíle a špatných argumentů | ČÁSTEČNĚ | `computer_agent.py:Executor._coord/_execute`, `_err`; simulace: neplatné souřadnice → `error` | test_dotahni „click_element: nenalezený prvek = chyba, ne slepý klik“, test_preplanovani `test_bad_coordinates_are_an_error_and_never_tap`. Neznámá operace nástroje netestovaná. |
| Rozpor v identitě, účtu nebo okně brání vstupu | ČÁSTEČNĚ | `Executor._target_guard`, `_is_target`. Ověření účtu dělají jen klony: `klony.py:prihlasen`. | test_uhni_majiteli „vepředu jiná aplikace nic nenapíše“ |
| Odchylka → zastavit smyčku nebo změnit cestu | OVĚŘENO | `computer_agent.py:_kruh` | test_ovladani „kruh: po 5 opakováních skončí“ |
| Rozlišení splněno, zamítnuto, přerušeno, chyba a nejasné | OVĚŘENO | `kontakt.py` (SPLNENO, ZAMITNUTO, PRERUSENO, NEPOTVRZENO, DUPLICITA, CHYBA), `interakce.py`/`soubory.py` (BEZE_ZMENY, NEJASNE, KOLIZE…) | test_kontakt (`test_cil_zmizel_pred_dotykem`, `test_chyba_vstupu`, `test_nepotvrzeny_dotyk_naslepo_neklikne`), test_interakce `test_nejasny_stav_nula_doteku`, test_soubory |
| Deník nevratných operací, po pádu nic znovu nepřehrávat | ČÁSTEČNĚ | `kontakt.py:denik/nedoresene/overeno`. Deník se píše, ale `nedoresene()` při startu nic nevolá, takže po pádu se nedořešené operace majiteli neukážou. | test_kontakt `test_denik_nevratnych_bez_obsahu`, test_soubory `test_prepsani_jen_vyslovne_a_v_deniku` |
| Obsah polí se nezapisuje do diagnostiky | ČÁSTEČNĚ | `dlog`, `Executor._note` (bez textu), `kontakt.denik` (bez obsahu), `uceni.do_deniku` | test_kontakt (deník bez tajného řetězce), test_dovednosti_verze „deník (diagnostika) bez tajného údaje“. Obecný `dlog` při psaní tajným řetězcem netestovaný. |

## Oddíl 4: zrak a prostor obrazovky

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Mapa oken (pořadí, překryv, viditelnost) | ČÁSTEČNĚ | `desktop.py` (CG okna), `agent.py:Spider._scene/_cg_window`, `covered_fraction`, `klony.py:okno_klona`. Chybí jednotný model pozorování s časem a mírou jistoty. | test_klony „okno klona zakryté jiným oknem…“, „majitel okno posunul → rámeček jede s ním“ |
| Vlastní vrstva Tvora je vynechaná z rozpoznávání | OVĚŘENO | `klony.py:vlastni_pidy`, `PAUSER.own_pids` | test_ovladani „Tvor nehledá sám sebe na snímku“, test_klony „pidy overlayů klonů jsou vlastní“ |
| Web: DOM, role a geometrie | ČÁSTEČNĚ | `cdp.py:Karta.prvek_na/rect/viewport`, `agent.py:js_rect`, `Spider._pw_track`. Vnořené posouvání funguje, rámce (iframe) řešené nejsou. | test_klony „prvek pod kurzorem…“, test_pruchod_b `test_spider_klikne_na_spravnou_polozku_ve_vnorenem_panelu` |
| Mac: prvky Zpřístupnění | ČÁSTEČNĚ / MAC | `desktop.py` (strom AX, `ax_press_at`), `Executor` (`desktop_ax`, `jen_ax`) | test_dotahni „click_element: klik podle popisku“ (falešná plocha) |
| Jedno převodní rozhraní souřadnic | ČÁSTEČNĚ | `souradnice.py` je hotové a otestované, ale agent ho zatím nepoužívá: převod dál dělají `computer_agent.py` (`to_api/fit`) a `Spider.to_screen/to_page`. | test_souradnice (35), test_dotahni „tam a zpět: chyba pod 1,4 bodu“ |
| Místo pro tělo (vlevo, vpravo, nad, pod; nezakrývat) | ČÁSTEČNĚ | `agent.py:free_spot`, `spider_core.py:SpiderSim._pick_side/_parkoviste/_zone_point` | test_ovladani „majitel pracuje nad Tvorovým oknem: pavouk uhne k okraji“, „maskot klona sedí pod oknem“ |
| Překážky, ztráta viditelnosti, živý náhled | CHYBÍ | Živý náhled v Doupěti není. Jako náhrada se okno přenese: `Spider._carry_window/keep_visible`. | |
| Čtení: skutečné zpracování | ČÁSTEČNĚ | `crawler.py`, `pomocnici.py`, `Spider.read_pages/_helpers_read`; `open_url` čte vykreslený text (TEXT_JS) | test_zaznam „6 stránek souběžně…“, test_pruchod_b `test_spider_open_po_kliku_vrati_datum` |

## Oddíl 5: tělo a vzhled

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Osm končetin se stálou identitou | OVĚŘENO | `spider_core.py:LEG_NAMES`, `Leg`, `SpiderSim.legs` | test_skins `test_spider_legs_stand_on_the_sim_feet_and_knees_never_jump`, test_meritka `test_anatomie_osm_koncetin_bez_nan_a_skoku` |
| Procedurální spojité tělo, deformace, odlesk, stín | ČÁSTEČNĚ | `SpiderSim.geometry` (deform), `paint_ops`, `skins.py:Liquid`. Zachování objemu se neměří. | test_skins `test_liquid_ops_finite_and_inside_the_dirty_rect` |
| IK s omezením délek a tlumením | ČÁSTEČNĚ | `spider_core.py:ik2` (dva články), `_tendril` (N_TEND vzorků), `MAX_STRETCH`. Tlumení a omezení délek se přímo neměří. | nepřímo test_skins (kolena neskáčou), test_meritka (anatomie bez NaN a skoků) |
| Role chapadel (opora, váha, práce), aspoň dvě pevné opory | OVĚŘENO (simulace) | `_task_leg`, `_pick_side`, chůze ve skupinách GROUP_A a GROUP_B (`_gait`) | test_meritka `test_vychozi_delka_kroku_04_08_prumeru` (vždy ≥ 2 zatížené špičky), `test_opory_zatizena_spicka_neklouze` |
| Nekřížit chapadla přes oči, zploštění při kontaktu | ČÁSTEČNĚ | `_keep_out`, `_act_tap` | test_skins `test_a_tap_flashes_under_every_skin` |
| Pevný simulační krok nezávislý na snímcích | OVĚŘENO (částečně) | `SUBSTEP=1/240`, `MAX_FRAME_DT`, `SpiderSim.update` | test_skins (stopy bez skoků), test_preplanovani `test_retarget_is_deterministic`. Probuzení Macu a výpadek snímků netestuje nic. |
| Neplatné vstupy simulaci neshodí | OVĚŘENO | `SpiderSim.handle/_num` | test_visual_agent `test_highlight_bad_input_never_kills_the_sim`, test_preplanovani (neplatné souřadnice) |

## Oddíl 6: pohyb, gesto a návaznost

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Sled všimnutí → pohled → … → uvolnění | ČÁSTEČNĚ | `Executor._visual("look")` před klikem, `_task_click` (CLICK_AIM_TOL), `_update_look`. Oči před tělem (90–180 ms) a dosednutí simulace neměří. | test_ramecky `test_executor_lights_up_the_element_before_the_click` |
| Krok 0,4–0,8 průměru, bez skoků | OVĚŘENO (simulace) | `STEP_LEN=(30, 38)` px = 0,52–0,66 průměru těla (naměřený medián 0,54 při chůzi, 0,66 daleko, 0,61 při kliku; 10. percentil ale 0,28–0,47, tedy část krůčků je kratší než 0,4), daleký cíl = rychlejší chůze `FAR_SPEED`, skok zrušený. Popolezení nad 1,4 průměru simulace jako veličinu nevystavuje. | test_meritka `test_vychozi_delka_kroku_04_08_prumeru`, test_dotahni „pavouk přejde přes obrazovku rychle, po krocích“ |
| Změna cíle za pohybu, spojitost rychlosti | OVĚŘENO (simulace, web) / MAC | `spider_core.py:_retarget/_abort` (povely `retarget`, `abort`/`cancel`), `Overlay.click(track=)` posílá `retarget`/`abort` za posunutým prvkem (`Spider._pw_track`, `_sf_track`). Pro nativní aplikace (`use_computer`) se cíl za pohybu nesleduje. | test_preplanovani (12), test_presmerovani |
| Z okna do okna, více displejů | CHYBÍ | | |
| Kotva v souřadnicích pohyblivého podkladu | ČÁSTEČNĚ | Na webu se bod kliku během cesty přepočítává z polohy prvku (`_pw_track`, `SF_TRACK_JS`, posun > `TRACK_PX` 3 px). Kotva k oknu nebo nativnímu prvku chybí. | test_presmerovani „posun prvku → nový bod i cíl skutečného kliku“, „prvek odjel z výřezu → None“ |
| Přerušení: Stop zruší gesto hned | OVĚŘENO (simulace) | `SpiderSim._cancel_all/_end_task/_abort`, `Overlay.stop_task` | test_meritka `test_stop_simulace_reaguje_do_100ms`, test_preplanovani `test_abort_mid_reach_gives_no_tap_and_withdraws_smoothly`, test_dotahni „mávání jde zastavit“ |
| Výchozí časování z tabulky (oči 90–180 ms, klik 60–110 ms, psaní 4–7 dotyků/s, dech 3–5 s) | ČÁSTEČNĚ | `CLICK_HOLD=0.08` (naměřený kontakt 87,5 ms), `TYPE_RATE=5.5`, `TYPE_RATE_LONG=7.0`. Oči, dosednutí a dech simulace nevystavuje. | test_meritka `test_vychozi_kontakt_kliku_60_110ms`, `test_vychozi_psani_4_7_dotyku_za_s`; zbytek jen výpis `test_vychozi_hodnoty_ktere_simulace_nevystavuje` |

## Oddíl 7: jednotlivé interakce

| Záměr | Stav | Kde | Test |
|---|---|---|---|
| Prohlédnout nebo rozbalit (najetí) | OVĚŘENO (web) / MAC | `interakce.py:najed` (bez odezvy žádný klik, čeká na popisek), nástroj `najed_na_prvek` v `agent.py`. Nativní aplikace nemají adaptér. | test_interakce `test_najeti_bez_odezvy_zadny_klik`, `test_najeti_s_popiskem`, `test_karta_najed_jen_pohyb_bez_stisku`, `test_chromium_prepni_nastav_najed` |
| Klik, dvojklik, místní nabídka | ČÁSTEČNĚ / MAC | `Executor._perform` (left, right, double, triple), `desktop.ax_press_at`, `Overlay.click` → kontaktní brána. Dvě viditelné fáze dvojkliku chybí. | test_uhni_majiteli „klik do okna Safari projde“, test_ramecky, test_brana_web |
| Přepínač a zaškrtávátko (přečíst stav, přepnout jednou) | OVĚŘENO (web) / MAC | `interakce.py:prepni` (stav už sedí → 0 dotyků, bez reakce neklikne podruhé), nástroj `prepni_prvek`, adaptéry `AdapterKarta`, `AdapterPlaywright` | test_interakce `test_prepinac_uz_ve_stavu_nula_doteku`, `test_prepinac_jeden_dotyk_a_overeni`, `test_prepinac_bez_reakce_neklika_podruhe`, `test_neaktivni_prepinac` |
| Posuvník, výběr hodnoty, datum | OVĚŘENO (web) / MAC | `interakce.py:nastav_hodnotu` (rozsah, krok, jednotka, datum s pásmem), nástroj `nastav_hodnotu` | test_interakce `test_posuvnik_mimo_rozsah_zamitnut`, `test_jednotka_nesedi`, `test_datum_iso_rozsah_a_pasmo`, `test_karta_stav_a_nastav_hodnotu_jeden_kontakt` |
| Vyplnit formulář | ČÁSTEČNĚ | `klony.py:prihlas_sam` (přihlášení), `Spider._search_via_form` (pole, psaní, Enter), `permissions.py:Policy._hard_rules` (Odeslat = dotaz) | test_klony „lišta cookies pryč…, odesláno klikem“, test_facebook_pravidla, test_pruchod_b `test_spider_napise_dotaz_do_pole_stranky` |
| Psát a opravovat (čeština, emoji, grafémy) | ČÁSTEČNĚ | `desktop.py:type_text` (NFC), `cdp.py:Karta.pis` (přes bránu, po Stopu další znak nenapíše), `Overlay.type_text`, `spider_core.py:type_plan/_task_type`. Opravy (výběr slova, přepsání) chybí; psaní přes `use_computer` jde ověřit jen na Macu. | test_klony „psaní do pole: háčky v pořádku“, test_brana_web `test_pis_po_stopu_dalsi_znak_nenapise`, test_meritka (tempo 4–7/s) |
| Dlouhý text jedním vložením, schránka majitele nedotčená | ČÁSTEČNĚ | `Spider.zapis_poznamku` přes `pbcopy` a potom schránku vrátí. Schránka se tedy na chvíli přepíše. | test chybí |
| Označit úsek | ČÁSTEČNĚ / SIMULACE | `SpiderSim.set_selection/_hold_selection` (jen kresba), `triple_click` | test chybí |
| Posouvat a číst | OVĚŘENO (logika) | `Spider.scroll_by`, `Overlay.scroll`, `_task_scroll` | test_uhni_majiteli „posouvání má strop“, test_ovladani „neskroluje donekonečna“, test_pruchod_b (posun správného vnořeného panelu) |
| Přenést předmět | ČÁSTEČNĚ / MAC | `Executor` `left_click_drag` → `desktop.drag`, `Overlay.drag`, `cdp.Karta.tah` (přes bránu). Ověření příjemce chybí. | test_brana_web `test_tah_pusti_tlacitko_i_po_stopu`. V tréninku je tažení zakázané (test_ovladani). |
| Změnit okno | ČÁSTEČNĚ | `Spider._carry_window` (jen vlastní okno), `uklid.py:presun` | test_zaznam „úklid: Safari srovná…“ |
| Nabídka, dialog, klávesová zkratka | ČÁSTEČNĚ | `Executor` `key`, `pretty_combo`, `cdp.py:rozloz_klavesu`, `Spider._on_dialog` | test_klony „cmd+a → Meta + a“, test_ovladani „jen bezpečné zkratky“ |
| Stažení, uložení, export (ověřit soubor, kolize) | ČÁSTEČNĚ | `soubory.py:over_stazeni` (typ, prázdný, useknutý, rozpracovaný), kolize při přesunu (`soubory.presun`), export videa `video.py`. Agent `over_stazeni` po stažení zatím sám nevolá. | test_soubory `test_over_stazeni`, `test_rozpracovane_stazeni_odmitnuto`, `test_kolize_nic_neprepise`, test_natoc |
| Čekání, chyba, obnova | ČÁSTEČNĚ | `Executor.settle_wait`, `_kruh`, `describe_error` | test_dotahni „ustálená obrazovka = hned (0.45 s), načítající se = čeká“ |
| Přímá operace bez prvku jako kartička v Doupěti | ČÁSTEČNĚ | `Spider.stash/note`, karty nálezů v `den_ui.py` | test_socialni „každá hotová věc hned štítek“ |

## Oddíl 8: Chrome, nativní aplikace, přerušení

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Vlastní okno Chromu přes DevTools, systémová myš se nehne | OVĚŘENO (místní test) / MAC | `cdp.py:Prohlizec/Karta` (`Input.dispatch*`), `agent.py:Spider._moje_okno`, `bez_mysi_web` | test_ovladani „vlastní okno: klik přes DevTools, myš majitele se nehne“, test_klony „Sledovat schválené kódem: klikne, isTrusted“, test_brana_web |
| Znovu použít otevřené karty, vazba na kartu a okno | OVĚŘENO | `Prohlizec.vezmi_okno/zavri_duplikaty`, `klony.zapamatuj_okno` | test_klony „otevřenou kartu se sítí klon převezme“, „okno, které už má jiný klon…“ |
| Hesla se nečtou, tajné údaje mimo model | OVĚŘENO | `trezor.py`, `cdp.py:Karta.vloz_tajne`, `dovednosti.py` (tajné proměnné se neukládají ani nedosazují) | test_klony „trezor nepíše soubory…“, test_ovladani „heslo v přehledu není“, test_dovednosti_verze |
| DevTools jen pro místní autorizovaný proces | ČÁSTEČNĚ | `cdp.py:porty_chromu` (lsof), `_port_soubor` | test_klony „port ladění Chromu i bez čtení jeho dat“ |
| Převzetí pracovní karty majitelem → zastavit krok | CHYBÍ | | |
| Nativní aplikace: nejdřív Zpřístupnění | ČÁSTEČNĚ / MAC | `Executor` (`desktop_ax`, `jen_ax`), `desktop.ax_press_at` | test_ovladani (trénink jen přes AX) |
| Nečinnost před vypůjčením myši (zadání: 3 s a 15 s) | ČÁSTEČNĚ | `Executor._cekej_na_mys/_mys_svoleno`. Ve skutečnosti 10 s bez dotyku, po kliku na Tvora odpočet 3 s. Hodnota 15 s před vyzdvižením okna chybí. | test_ovladani „klik na Tvora = odpočet 3 s“, „když majitel 10 s nesahá…“ |
| Finder: najít a ukázat | ČÁSTEČNĚ / MAC | `Spider.find_files/_finder`, `agent.py:search_files/resolve_folder`, `soubory.odhal_ve_finderu` (`open -R`) | test_ramecky `test_finder_window_is_lit_up_while_sniffing`, test_soubory `test_odhal_ve_finderu` |
| Finder: přesun a kopie s kontrolou cesty a kolize | OVĚŘENO (soubory) / MAC | `soubory.py:presun/kopie` (kontrola zdroje a cíle, kolize nic nepřepíše, SHA, symlink/alias, Stop, přepsání jen výslovně a v deníku), nástroje `presun_soubor`, `kopiruj_soubor`. Jde o souborovou operaci, ne o tažení ve Finderu. | test_soubory (10, na datech průchodu A) |
| Poznámky a editory (ověřit uloženou verzi) | ČÁSTEČNĚ / MAC | `Spider.zapis_poznamku` | |
| Mail a Zprávy: koncept zvlášť, odeslání zvlášť | SIMULACE / MAC | `posta.py:posli_email/posli_sms`, `prodej.py:posli_postou` | test_prodej „schválený e-mail odešel přes Mail“ (náhrada), „SMS vždy čeká“ |
| Safari na výslovné přání | ČÁSTEČNĚ / MAC | `safari.py`, `Spider._in_safari/use_browser` | test_safari_js, test_zaznam, test_klony „role: majitelovo Safari → své okno Chromu“, test_brana_web `test_spider_safari_bez_overlaye_po_stopu_neklikne` |
| Úklid (zavřít jen svoje, ⌘H) | OVĚŘENO (logika) | `uklid.py:plan`, `Spider._uklid_oken`, `_zavri_nove_aplikace` | test_zaznam „úklid…“, test_ovladani „po kole tréninku zavře aplikace…“, „cizí karta majitele se nezavírá“ |
| Klony sdílejí jedinou fyzickou myš | OVĚŘENO | `klony.py:Ruce` | test_klony „ruce drží vždy jen jeden klon“, „fronta podle příchodu“ |
| Ruční zásah majitele odebere ovládání | OVĚŘENO (logika) / MAC | `Executor._check_takeover/_owner_check/_halt_owner`, `PauseControl` | test_uhni_majiteli „majitel pohnul myší / stiskl klávesu → tvor hned končí“, test_zaznam „počkal, až ji pustí“ |
| Stop mimo frontu dlouhých úkolů | OVĚŘENO | boční vlákno v `App.handle_side` | test_ovladani „boční vlákno vyřídí kliky hned“ |
| Zpožděná odpověď modelu úkol neprobudí | OVĚŘENO | `agent.py:kolo_preruseno`, generace v `kontakt.py` (Executor si generaci drží od začátku) | test_kontakt `test_opozdena_odpoved_po_stopu_a_novem_ukolu`, test_brana_web `test_generace_ukolu_zachycena_na_zacatku`, test_uhni_majiteli „kolo po vstupu majitele se modelu ani nezeptá“ |
| Zastavený úkol po restartu sám nepokračuje | OVĚŘENO | `App.unfinished` je jen v paměti (navazuje se jen na „pokračuj“), restart aktualizace se při přerušeném úkolu odloží, noční běh bez konce = přerušený a nedohání se (`nocni.py`) | test_presmerovani „čerstvě přerušený úkol (pokračuj) → bez restartu“, test_nocni „běh bez konce po pádu = přerušený“, „zmeškaná okna se nedohánějí“ |
| Overlay nekrade fokus ani kliky | OVĚŘENO (logika) / MAC | `overlay.py` (propustný bez Shiftu) | test_ovladani „tvor, který přijde pod myš, klik propustí“ |
| Klik na tělo otevře bublinu | ČÁSTEČNĚ | `overlay.py:creature_clicked`. **Vyžaduje Shift** (`SHIFT_NA_PAVOUKA`, commit f090309), kdežto zadání chce rozlišit záměrný klik od pouhého průjezdu myši. | |

## Oddíl 9: osobnost a Šatna

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Priority událostí (Stop > majitel > schvalování > práce > hra) | ČÁSTEČNĚ | nálady a činnosti ve `spider_core.py` (`_set_mood`, `_pick_wander_act`, `_think_tick`). Výslovný rozhodčí priorit chybí. | |
| Dech, nepravidelné mrkání, spánek, probuzení | ČÁSTEČNĚ | `SpiderSim._alive/_idle/_wake`, BLINK_T, SLEEP_AFTER=45 s | test chybí (perioda dechu se nevystavuje, viz test_meritka výpis) |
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
| **Teď** (pole, „Teď dělám“, Stop, výsledky) | ČÁSTEČNĚ | `den_ui.py` (`liveL/liveT`, `data-act="stop"`), stav aktualizace v Doupěti. Chybí rozlišení čekání na síť, majitele a oprávnění a živé náhledy souběžných úloh. | test_ovladani „Doupě kreslí Teď dělám“, „Teď: ke schválení + chybí“, test_presmerovani „stav aktualizace šel do Doupěte“ |
| **Ke schválení** / „K odeslání“ | OVĚŘENO (logika) | `prodej.py:fronta/navrh/rozhodnuti/odeslat`, `socialni.py` (k_odeslani) | test_prodej „neschválené neodejde“, „schválení s úpravou“, test_socialni „upravený text s odkazem neodejde“ |
| Souhlas vázaný na verzi návrhu, po úpravě neplatí | ČÁSTEČNĚ | `prodej.rozhodnuti`. Žádný explicitní hash verze. | test_prodej „schválené: přesný text“ |
| **Sítě** | OVĚŘENO (simulace sítí) / MAC | `socialni.py` | test_socialni (370), test_facebook_pravidla |
| **Klony** (okno, účet, pavouk, společné stropy) | OVĚŘENO (místní test) / MAC | `klony.py:Hejno/Klon/KlonPolitika/Ruce`, `plocha_klona.py` | test_klony |
| **Účty** a „Co ještě chybí“ | OVĚŘENO | `trezor.py`, `propojeni.py`, `ucet.py`, `den_ui.py` | test_ovladani „Doupě: Co ještě chybí v Účtech“, „heslo do údajů nejde“ |
| **Obchod** (zájemci, fáze, odmítnutí, BYZNYS.md, obchod/) | OVĚŘENO (fiktivní zájemce) | `obchod.py`, `prodej.py:kontakt_uloz/_kontakt_set`, `BYZNYS.md` | test_prodej (74) „kdo nechce, nedostane nic“, „odmítnutého nejde vrátit do hry“ |
| Obchod: 30s export na výšku | OVĚŘENO | `video.py:natoc/delka`, `prodej.py:naplanuj_natoceni` | test_natoc (vyrobí si nahrávku, video 20–31 s ve frontě ke schválení), test_prodej „výběr chvil ~30 s“ |
| **Nastavení**: přepínače, ⌘, | OVĚŘENO | `permissions.py:Policy`, `settings.json` | test_dotahni „nastavení v2 → v3: … volby majitele zůstaly“ |
| Výchozí zákaz Klíčenky, Terminálu, Nastavení systému a Hesel | ČÁSTEČNĚ (**odchylka**) | `permissions.py:DEFAULT_BLOCKED` (4 aplikace i s anglickými jmény a bundle id) platí pro nový `settings.json` a pro soubor bez klíče `blocked_apps`; Ano zákaz neruší. **Ale** `agent/settings.json` je v gitu s `"version": 3, "blocked_apps": []`, a uložený seznam majitele (i prázdný) se nepřepisuje – čistý `git clone` ani instalace zákaz nedostane. | test_zakazy (logika prošla; zkouší i, že uložený prázdný seznam zůstane prázdný) |
| Pořadí pravidel (zákaz/Stop > pověření > konkrétní Ano > dotazování > autonomie) | ČÁSTEČNĚ | `Policy.check/_check/_hard_rules/_zmekci` | test_facebook_pravidla, test_dotahni, test_zakazy „zakázaná aplikace → zamítnuto (Ano ho neodemkne)“, „ptát se před každou akcí → zeptat se“ |
| Vypnutí oprávnění zasáhne i rozběhnuté kroky | ČÁSTEČNĚ | `agent.py:reload_policy` | test_socialni „vypnuté komentování neprojde ani když se model zeptá“ |
| **Učení**: předvedení (mezerník) a „uč se“ | OVĚŘENO (logika) | `agent.py:PauseControl`, `dovednosti.py`, `uceni.py:sezeni/Dozor`, `kontrola.py` | test_dotahni (pauza a ukázka), test_uceni (29), test_kontrola (11) |
| Učení: verze, proměnné, náhled, oprava a vypnutí dovednosti | OVĚŘENO (logika) | `dovednosti.py` (formát 2: verze, `aktivni`, `zapnuto`, proměnné `{promenna_…}`, `ocekavani`, `vrat/vypni/zapni/smaz_verzi`, migrace se zálohou `.v1.bak`); bez textu zadání a tajných údajů; `uceni.py` lekce bez surového zadání. Náhled a oprava v Doupěti (UI) netestované. | test_dovednosti_verze |
| **Plánovač** (trvalá evidence běhů, žádný souběh ani dohánění) | ČÁSTEČNĚ | Noční směna: `nocni.py:beh/behy/tik` (evidence `dilna/beh.jsonl`, zámek s pid, okno, žádné dohánění), napojená do `App._idle_tick` (`NOCNI_PLAN`). Obchod (po 3 h), Sítě (co 20 s) a `aktualizace.tik` mají evidenci dál jen v paměti. | test_nocni, test_ovladani „aktualizace nerestartuje uprostřed kola Sítí“ |
| **Noční směna** (oddělený návrh, nasadit, zahodit, vrátit) | OVĚŘENO (logika) | `nocni.py:Smena/nasadit/zahodit/vratit/tik`, spouští se příkazem i v povoleném okně (výchozí 1:00–6:00, jen když je zapnutá) | test_nocni (nasadit se zálohou, zahodit, vrátit, okno přes půlnoc, zámek, pád) |
| **Aktualizace** (ff-only, data zachována, jen v klidu) | OVĚŘENO | `aktualizace.py:tik/stahni_git/stahni_archiv` | test_aktualizace (21) |
| Aktualizace: ověření původu a integrity | OVĚŘENO (bez podpisu) | `aktualizace.py`: archiv jen podle konkrétního SHA z `codeload.github.com`, kontrola úplnosti a zkompilování před nasazením, odmítnutá verze se znovu nezkouší. Kryptografický podpis (podepsaný tag) není. | test_aktualizace_navrat „rozbitý kód → aktualizace odmítnuta“, „jméno větve místo SHA odmítne“ |
| Aktualizace: návrat na předchozí verzi | OVĚŘENO | `aktualizace.py:navrat` / `python3 agent/aktualizace.py --navrat`, záloha `.aktualizace-zaloha`, `.predchozi-verze`, data a `settings.json` nedotčené | test_aktualizace_navrat (git i archiv) |
| Restart po aktualizaci jen bez neuložené práce a čekajících vstupů | OVĚŘENO | `App._idle_tick` / restart odložený, když běží úkol, čeká otázka, chapadla mají rozpracovaný povel, ve frontě je úkol, úkol je čerstvě přerušený nebo se odesílá schválená zpráva | test_presmerovani |
| Externí služby: YouTube návod | OVĚŘENO (falešné služby) | `navod.py` | test_navod (67) |
| Externí služby: jiná AI, web | SIMULACE | `cizi_ai.py`, `tvorweb.py` | test_prodej „kód z odpovědi AI“, „web bez skriptů“ |

## Oddíl 11: instrukce pro běžícího Tvora

| Oblast | Stav | Kde | Test |
|---|---|---|---|
| Blok mezi značkami ZACATEK/KONEC_INSTRUKCI_TVORA ve skutečném promptu | OVĚŘENO | `agent/INSTRUKCE_TVORA.md`, `agent.py:_nacti_instrukce_tvora/system_for` | test_instrukce (18 ok) |

## Oddíl 12: povinné průchody

| Průchod | Stav | Kde | Test |
|---|---|---|---|
| Testovací režim jedním příkazem | OVĚŘENO | `agent/testovaci_rezim/` (`python3 -m testovaci_rezim`, `--kontrola`), `nahrada_odesilani.py` jen s `TVOR_TESTOVACI_REZIM=1` | test_testovaci_rezim (16) |
| A. Najdi soubor a přesuň ho | ČÁSTEČNĚ / MAC | data `testovaci_rezim/data.py` (ověřeno), přesun s kolizí a SHA `soubory.py` (ověřeno), hledání `Spider.find_files/_finder` (ČÁSTEČNĚ). Celý průchod Tvorem (Finder, Spotlight) jen na Macu. | test_testovaci_rezim, test_soubory |
| B. Přečti web a přenes nález | OVĚŘENO (headless Chromium) / MAC | `testovaci_rezim/stranka/`, skutečný `run_task` s falešným Claudem: hledání ve formuláři, odmítnutí cookies, klik ve vnořeném panelu, `open_url` z vykresleného textu, `finish` s datem a odkazem ověřený, žádný externí požadavek. Psaní do pole přes `use_computer` a nulový pohyb systémové myši jdou ověřit jen na Macu. | test_pruchod_b (14) |
| C. Napiš a oprav text | CHYBÍ / MAC | zkušební dokument v `data.py`. Výběr slova a ochrana ruční úpravy chybí. | |
| D. Přeruš práci v nečekaném okamžiku | ČÁSTEČNĚ / MAC | takeover, Esc, generace, `retarget`/`abort` za posunutým nebo vyměněným prvkem. Dialog, zoom a druhý displej chybí. | logika: test_uhni_majiteli, test_klony, test_brana_web, test_preplanovani, test_presmerovani |
| E. Připrav zprávu a počkej | ČÁSTEČNĚ | fronta `prodej.py` a náhrada doručení `testovaci_rezim/nahrada_odesilani.py` jsou ověřené. Vypršení a výpadek po přijetí chybí. | test_prodej, test_testovaci_rezim |
| F. Předveď postup a nech ho zopakovat | ČÁSTEČNĚ / MAC | `PauseControl` + `dovednosti.py` (proměnné, verze, očekávání, bez textu zadání). Přehrání na skutečném rozhraní a ověření, že rozhraní sedí, jen na Macu. | test_dotahni „ukázka se zapamatuje“, test_dovednosti_verze |

## Oddíl 13: automatizované zkoušky a měřítka

| Zkouška | Stav | Kde / co chybí | Test |
|---|---|---|---|
| Sada jedním příkazem | OVĚŘENO | `tests/run_all.sh` (pytest hromadně, skripty jednotlivě, timeout, SKIP bez ffmpeg/serverových balíčků) | tento běh: 21/21 skriptů + 205 passed |
| Řízený čas a opakovatelná náhodnost | ČÁSTEČNĚ | `SpiderSim(seed=…)`, `SUBSTEP`. Pro agenta řízené hodiny nejsou. | test_skins, test_preplanovani `test_retarget_is_deterministic`, test_meritka (pevný seed) |
| Synchronizace (vstup nepředběhne kontakt) | OVĚŘENO (simulace) | `Overlay.click` čeká na ack `tap` → `kontakt.provest`, `make_visual_cb` vrací False bez ack | test_meritka `test_tap_nikdy_nepredbehne_dotyk`, `test_synchronizace_a_presnost_tap`, test_kontakt `test_nepotvrzeny_dotyk_naslepo_neklikne` |
| Přesnost (špička v aktivní oblasti, nic na staré místo) | OVĚŘENO (simulace, web) | `Executor` (přichycení ke středu prvku), `over()` v bráně, `elementFromPoint` těsně před klikem | test_meritka `test_presnost_premisteny_prvek_bez_vstupu_na_puvodni_misto`, test_brana_web `test_vymeneny_prvek_nic_neklikne`, test_dotahni „klik kousek vedle tlačítka → na jeho střed“ |
| Opory (posun zatížené špičky do 2 bodů) | OVĚŘENO (simulace) | | test_meritka `test_opory_zatizena_spicka_neklouze` (naměřeno 0 px) |
| Anatomie (bez odtržení, záměny stran, skoků) | OVĚŘENO (simulace) | | test_meritka `test_anatomie_osm_koncetin_bez_nan_a_skoku`, `test_anatomie_nulovy_krok_nezamrzne`, test_skins, test_visual_agent |
| Plynulost 60 fps, medián a 95. percentil | MAC | | |
| Majitel: nulová změna kurzoru, fokusu a schránky | SIMULACE / MAC | | test_ovladani „myš majitele se nehne“ (falešná plocha) |
| Stop do 100 ms, žádný vstup ze staré fronty | OVĚŘENO (simulace, brána) / MAC | generace v `kontakt.py`, `stop`/`abort` v simulaci | test_meritka `test_stop_simulace_reaguje_do_100ms` (4,2 ms ve všech fázích), `test_stop_brana_okamzite` (max 17 µs), test_kontakt `test_stop_zneplatni_starou_generaci` |
| Odezva a duplicity (dvě stejné události, pád, restart) | ČÁSTEČNĚ | Duplicity ověřené (`kontakt.provest` → DUPLICITA). Po pádu: zámek noční směny se uvolní, ale deník nevratných operací (`nedoresene()`) se při startu nečte. | test_kontakt `test_soubezne_stejny_kontakt_jen_jednou`, test_brana_web `test_dvoji_udalost_jeden_klik`, test_nocni (zámek po pádu) |
| Soukromí (smyšlený tajný řetězec nikde) | ČÁSTEČNĚ | Ověřeno pro dovednosti, lekce, záznam pro trenéra, deník učení a deník kontaktů. Chybí jeden test, který tajný řetězec projde celým úkolem (dlog, snímky, Doupě). | test_dovednosti_verze, test_kontakt, test_ovladani „heslo v přehledu není“, test_klony (trezor) |
| Hranice oprávnění (vypnutý Internet, zakázaná aplikace, prompt injection, strop klonů) | ČÁSTEČNĚ | Prompt injection ze stránky netestovaná. | test_facebook_pravidla, test_dotahni, test_zakazy, test_klony „role klona nic neobchází“, test_prodej „druhý příspěvek: strop“ |
| Doupě a údržba (skin za práce, obnova nastavení, neplatná aktualizace) | ČÁSTEČNĚ | Neplatná aktualizace a obnova nastavení ověřené; změna skinu během práce ne. | test_aktualizace „rozdělená historie: nic nepřepíše“, test_aktualizace_navrat (rozbitý kód odmítnut, návrat), test_dotahni (migrace nastavení), test_zakazy |
| 20 automatizovaných běhů s různým rozložením | OVĚŘENO (simulace) | náhodná poloha, velikost 8–160 px a pořadí prvků | test_meritka `test_20_behu_s_ruznym_rozlozenim` (114/114 dotyků v cíli, práh ≥ 95 %) |
| Neupravená ukázka běhu (video) | MAC | `tests/live/run_live.sh` (živý test na Macu) | |

## Historie etap

| Etapa | Co přinesla (podrobnosti v tabulkách výše) |
|---|---|
| 1 | Kontaktní brána a generace úkolu (`kontakt.py`), převod souřadnic (`souradnice.py`), `INSTRUKCE_TVORA.md` v promptu, testovací režim (`testovaci_rezim/`), tento dokument |
| 2 | Web vstupy přes bránu (`cdp.py`, `agent.py`), výchozí zákazy (`permissions.py`), `retarget`/`abort` v simulaci, měřítka oddílu 13 (`test_meritka.py`), integrita a návrat aktualizace |
| 3 | Pohyb podle oddílu 6 (kontakt ~88 ms, krok 0,54 průměru těla, bez skoků, vždy 2 opory, psaní 5,5/s), `Overlay.click(track=)` za posunutým prvkem, restart jen bez čekající práce, stav aktualizace v Doupěti |
| 4 | Přesun a kopie souborů (`soubory.py`), přepínač/najetí/hodnota (`interakce.py`), dovednosti s verzemi a proměnnými bez textu zadání, noční směna s evidencí a oknem, `tests/run_all.sh`, opravené test_dotahni a test_natoc, `PREDLOHA.md` o tělo, pohyb a hodnocení, průchod B end-to-end v headless Chromiu |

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
- `cd agent && python3 -m testovaci_rezim`: vytvoří vzorová data v dočasné složce, pustí místní
  testovací stránku na 127.0.0.1, vypíše, proti čemu se který průchod zkouší, a po Ctrl+C uklidí jen svá data.
  `--kontrola` všechno připraví a hned uklidí. Náhrada odesílání (průchod E) se zapne jen s `TVOR_TESTOVACI_REZIM=1`.
- Přísnější provoz při zkouškách: `TVOR_PLNE_SCHOPNOSTI=0` (Klíčenka, Terminál, Nastavení systému a Hesla
  zakázané), `TVOR_AKTUALIZACE=0`, `PRODEJ_SAM_KAZDYCH_H=0` (obchodník sám od sebe nezačne),
  `SPIDER_NO_OVERLAY=1` (bez tvora na ploše). V Nastavení zapni „Ptát se mě před každou akcí“.
- Testy bez Macu: `bash tests/run_all.sh` (celá sada, `--rychle` bez pomalých testů, `-v` celý výstup), nebo jeden
  test `python3 tests/test_<název>.py agent` / `python3 -m pytest -q tests/test_<název>.py`. Živý test na Macu:
  `tests/live/run_live.sh <štítek> "<úkol>"`.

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
- **Kód (git klon i archiv):** `python3 agent/aktualizace.py --navrat` (nebo `aktualizace.navrat()`) vrátí
  předchozí verzi: u gitu na zapamatované předchozí SHA (`.predchozi-verze`), u archivu ze zálohy
  `.aktualizace-zaloha` (drží se jedna). Vrácená verze se pak sama znovu nestáhne. Data (`.env`, `settings.json`,
  `doupe`, `profil`) aktualizace ani návrat nepřepisují. Bez zálohy příkaz slušně odmítne.
- Aktualizaci lze vypnout `TVOR_AKTUALIZACE=0` nebo v Nastavení → Pokročilé.

---

## Další kroky (seřazeno podle důležitosti)

| # | Co chybí | Nejmenší nutný další krok |
|---|---|---|
| 1 | Všechno označené MAC: nic není ověřené na skutečném Macu (globální Esc, psaní do pole přes `use_computer`, nulový pohyb systémové myši a fokusu, AX, Finder, 60 fps, video běhu) | Na Macu spustit `desktop_selftest.py` a `tests/live/run_live.sh` pro průchody A, B, C, D a F a výsledky zapsat sem. |
| 2 | Výchozí zákaz se k majiteli nedostane: `agent/settings.json` je v gitu s `version 3` a prázdným `blocked_apps`, takže čistý klon i instalace zákaz nemají | Vyřadit `agent/settings.json` z gitu (do `.gitignore`, vznikne sám přes `Policy.load`), nebo v něm `blocked_apps` naplnit `DEFAULT_BLOCKED`; do test_zakazy přidat kontrolu souboru z repozitáře. |
| 3 | Deník nevratných operací se po pádu nečte (`kontakt.nedoresene()` nikdo nevolá) | Při startu `App` zavolat `nedoresene()` a nedořešené operace ukázat v Doupěti ke kontrole (nikdy nepřehrávat); test se simulovaným pádem. |
| 4 | Žádný strukturovaný krok od modelu (precondition, expected, revize povrchu); pro nativní aplikace (`use_computer`) se cíl za pohybu nesleduje a `retarget` se neposílá | Rozšířit `kontakt.Kontakt` o `cil` (role, název, rect, revize) a v `Executor` předat `track`/`over()`, které před vstupem znovu přečte prvek pod bodem přes AX. |
| 5 | Průchod C (napiš a oprav text) a opravy textu chybí: výběr slova, přepsání, ochrana ruční úpravy majitele | Přidat do `interakce.py` „označ slovo a přepiš“ s ověřením obsahu pole a test nad místní stránkou (jako test_interakce). |
| 6 | Jedno převodní rozhraní souřadnic existuje (`souradnice.py`), ale agent ho nepoužívá | Přepnout `Spider.to_screen/to_page` a `computer_agent.py` `to_api/fit` na `souradnice.py`; test_souradnice a test_dotahni musí dál projít. |
| 7 | Plánovač: obchod, Sítě a aktualizace bez trvalé evidence běhů | Vést je přes `nocni.beh` (stejný `beh.jsonl` a zámek) a rozšířit test_nocni. |
| 8 | Stažení: `over_stazeni` agent po stažení nevolá; převzetí pracovní karty majitelem nezastaví krok | Volat `soubory.over_stazeni` z obsluhy stažení v `cdp.py`/Playwrightu; pro převzetí sledovat fokus a vstup majitele v okně Tvorova Chromu. |
| 9 | Pohyb: okno do okna, více displejů, oči před tělem, dosednutí a dech se neměří | Vystavit v simulaci časové značky pohledu, dosednutí a fáze dechu a doplnit je do test_meritka. |
| 10 | Nečinnost 3 s / 15 s podle zadání, klik na tělo bez Shiftu | Konstanty do `Executor`/`overlay.py` a rozlišení záměrného kliku (stání nad tělem s krátkým stiskem) bez Shiftu. |
| 11 | Soukromí a hranice oprávnění bez souhrnného testu (tajný řetězec celým úkolem, prompt injection ze stránky) | Přidat průchod nad `testovaci_rezim/stranka` s vloženým pokynem a tajným řetězcem, kontrolovat dlog, Doupě a odeslaná data. |
| 12 | Učení: náhled, oprava a vypnutí dovednosti nejsou v Doupěti | Doplnit karty dovedností do `den_ui.py` nad `dovednosti.seznam/detail/vypni/vrat` a test v test_ovladani. |
| 13 | test_server se v tomto prostředí přeskočí | Doinstalovat `server/requirements.txt` a pustit ho v `run_all.sh`. |

### Etapa 5 (18. 12. 2026)

| Oblast | Nový stav | Důkaz |
|---|---|---|
| C. Napiš a oprav text (po grafémech, přesný výběr slova, ochrana úpravy majitele, kopie bez přepsání) | OVĚŘENO v místním testu / MAC | `tests/test_text_c.py`, nástroje `napis_text`, `nahrad_slovo`, `uloz_kopii_pole` |
| Po pádu: nedořešené nevratné operace → karta v Doupěti, nic se nepřehrává, stejný druh čeká na potvrzení | OVĚŘENO v místním testu | `tests/test_po_padu.py` |
| Stažení: uložení bez přepsání + `soubory.over_stazeni` (Playwright) | OVĚŘENO v místním testu | `tests/test_po_padu.py` |
| Dovednosti v Doupěti: náhled, zapnout/vypnout, návrat verze | OVĚŘENO v místním testu | `tests/test_dovednosti_doupe.py` |
| Souřadnice: `desktop.ScreenGeometry` a zoom v `computer_agent.py` přes `souradnice.py` (stejné body), více displejů za `TVOR_VICE_DISPLEJU=1` | OVĚŘENO v místním testu / MAC | `tests/test_souradnice_napojeni.py` |
| Plánovač: obchod, Sítě a aktualizace s evidencí běhů a zámkem | OVĚŘENO v místním testu | `tests/test_planovac.py` |
| Soukromí: heslo z pole ani zaregistrované tajemství se nedostane k modelu, do karet, nálezů ani logů | OVĚŘENO v místním testu (snímky MAC) | `tests/test_soukromi_hranice.py` |
| Hranice: vypnutý Internet, zakázaná aplikace i po Ano, odebrané oprávnění během úkolu, injekce ze stránky (cizí adresa s daty → dotaz, vlastní nastavení nejde přesunout), denní stropy a dvojí odeslání souběhem klonů | OVĚŘENO v místním testu | `tests/test_soukromi_hranice.py` |

### Etapa 6 (18. 12. 2026)

| Oblast | Nový stav | Důkaz |
|---|---|---|
| Strukturovaný krok (task, step, generation, surface revision, target, precondition, expected, onUncertain) a nové ověření po změně prostředí | OVĚŘENO v místním testu / MAC | `kontakt.Krok`, `computer_agent.Executor`; `tests/test_krok.py` |
| Živý náhled v Doupěti (snímek, okno, URL, čas, bod kontaktu), zastaralý → „Pozastaveno“ a žádný vstup, hesla zamaskovaná | OVĚŘENO v místním testu | `tests/test_nahled.py` |
| Z okna do okna: cesta přes body (`walk via` / `path`), přechod displejů `hop_edge`, vstupy až po ukotvení | OVĚŘENO v simulaci; agent.py cestu zatím neplánuje | `tests/test_okno_do_okna.py` |
| Převzetí pracovní karty majitelem → krok zastaven (`cdp.MajitelPrevzal`), znovu po 3 s klidu | OVĚŘENO v místním testu (Chromium) | `tests/test_prevzeti.py` |
| Omezení pohybu (přepínač v Doupěti, `omezit_pohyb`) | OVĚŘENO v místním testu | `tests/test_okno_do_okna.py`, `tests/test_nahled.py` |
