# Balení Tvora pro zákazníky

Cíl: zákazník stáhne `Tvor.dmg`, přetáhne Tvor do Aplikací, dvakrát klikne – a dál ho vede **průvodce prvním
spuštěním** v doupěti (`agent/pruvodce.py`). Žádný Terminál, žádný Python, žádné `install.sh`.

## Co je potřeba jednou (Pavel)

1. **Apple Developer Program** (99 USD/rok) → certifikát *Developer ID Application*.
   Bez něj macOS aplikaci od neznámého vývojáře zablokuje a **po každé aktualizaci zapomene oprávnění**
   (ad-hoc podpis se mění s každým buildem). S ním drží oprávnění napořád – macOS je váže na tým + `cz.tvor.agent`.
2. Notarizační profil (jednou):
   `xcrun notarytool store-credentials tvor-notar --apple-id … --team-id … --password <app-specific heslo>`

## Sestavení (na Macu)

```bash
TVOR_IDENTITA="Developer ID Application: Pavel … (TEAMID)" TVOR_NOTAR=tvor-notar bash balicek/sestav.sh
# → dist/Tvor.app a dist/Tvor-RRRR.MM.DD.dmg (podepsané, notarizované, „staplované“)
```

## Jak to funguje

- `Contents/MacOS/Tvor` je malý spouštěč (`launcher.c`) s vestavěným Pythonem. Agent i overlay běží jako tenhle
  podepsaný proces → oprávnění patří „Tvorovi“, ne Pythonu nebo Terminálu.
- `zavadec.py` při každém startu zrcadlí kód do `~/Library/Application Support/Tvor/agent` (podepsaná aplikace se
  měnit nesmí). Nastavení, `.env`, doupě a logy majitele zůstávají. Poprvé stáhne Chromium pro Playwright.
- Aktualizace = nový DMG se stejným bundle ID a stejným Developer ID → oprávnění zůstanou.

## Co zákazník udělá sám (Apple jinak nedovolí)

Průvodce mu u každého kroku otevře správné místo a sám pozná, kdy je hotovo:
Zpřístupnění, Záznam obrazovky (přepnout vypínač u Tvora), Automatizace (kliknout Povolit), volitelně Plný přístup
k disku (přetáhnout Tvor), Chrome (jednou Povolit), Účty (uložit do Klíčenky), spouštění s Macem (jedno tlačítko).
Mac neusne, dokud Tvor běží (caffeinate v overlayi).

## Automaticky na GitHubu

`.github/workflows/dmg.yml` sestaví aplikaci i DMG na Macu na GitHubu: každý push do společné větve vydá nový
`Tvor.dmg` v Release **tvor-nejnovejsi** (stálý odkaz ke stažení), pull request udělá zkušební sestavení.
Bez Developer ID je podpis ad-hoc – zákazník poprvé otevře Tvora pravým klikem → Otevřít.

## Aktualizace bez nového DMG

Tvor se aktualizuje sám (`agent/aktualizace.py`): každých 30 min se podívá na GitHub, a když nic nedělá a majitel
nesahá na Mac, stáhne novou verzi a restartuje se.  Git klon (`~/tvor`) jde přes `git merge --ff-only`, aplikace
z DMG stáhne archiv a přepíše jen kód v `~/Library/Application Support/Tvor/agent` – podepsaná aplikace se nemění,
takže oprávnění macOS zůstanou.  Vypíná se v Doupěti → Nastavení → Pokročilé → „Aktualizovat se sám“.
