# Tvor

Webový/desktopový AI agent (crawler) postavený na Claude API.

## Struktura

- `agent/` – samotný agent (desktopová aplikace, `start.sh`, `install.sh`, `Pavouk.command`). Podrobnosti v `agent/README.md`.
- `server/` – Tvor server (proxy „mozek“ pro zákazníky, Docker). Viz `server/README.md`.
- `tests/` – testy (`test_server.py`, `test_prodej.py`, `test_natoc.py`, `fake_upstream.py`).
- `docs/ZADANI.md` – zadání projektu.

## Rychlý start

```bash
cd agent
cp .env.example .env   # doplň ANTHROPIC_API_KEY
./install.sh
./start.sh
```

API klíče nikdy necommituj – `.env` je v `.gitignore`.
