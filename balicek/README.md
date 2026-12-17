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
