# Tvor

Webový/desktopový AI agent (crawler) postavený na Claude API.

## Struktura

- `agent/` – samotný agent (desktopová aplikace, `start.sh`, `install.sh`, `Pavouk.command`). Podrobnosti v `agent/README.md`.
- `server/` – Tvor server (proxy „mozek“ pro zákazníky, Docker). Viz `server/README.md`.
- `tests/` – testy: pytest soubory (`test_kontakt.py`, `test_souradnice.py`, `test_visual_agent.py`…), skriptové testy
  (`python3 tests/X.py agent`, např. `test_prodej.py`, `test_natoc.py`, `test_dotahni.py`), `test_server.py` se
  falešným Anthropicem (`fake_upstream.py`, spouští `tests/run_test_server.sh`) a `tests/live/` jen pro skutečný Mac.
- `docs/ZADANI.md` – zadání projektu.

## Rychlý start

```bash
cd agent
cp .env.example .env   # doplň ANTHROPIC_API_KEY
./install.sh
./start.sh
```

API klíče nikdy necommituj – `.env` je v `.gitignore`.

## Testy

Všechny testy jedním příkazem (Linux i macOS, headless, bez skutečného Macu na ploše):

```bash
bash tests/run_all.sh            # všechno (~4–5 min)
bash tests/run_all.sh --rychle   # bez pomalých test_skins a test_ramecky
bash tests/run_all.sh -v         # i výstup testů, které prošly
```

Skript sám rozliší dva druhy testů: soubory s funkcemi `def test_…` pustí hromadně jedním pytestem, ostatní
(kontroly běží při importu a končí `sys.exit`) spustí každý zvlášť jako `$PY tests/X.py agent`. Každý test má
timeout (`TIMEOUT`, výchozí 300 s), na konci vypíše souhrn prošlo / selhalo / přeskočeno a při chybě skončí
nenulovým kódem. Interpret volí `PY` (výchozí `agent/.venv/bin/python`, jinak `python3`). `test_server.py` jde
přes `tests/run_test_server.sh` a přeskočí se, když chybí balíčky serveru; `test_natoc.py` se přeskočí bez
`ffmpeg`. `tests/live/` se nespouští – potřebuje Mac (`tests/live/run_live.sh`).
