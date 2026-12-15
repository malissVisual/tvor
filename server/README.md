# Tvor server (mozek pro zákazníky)

Zákazníci posílají Tvorovy dotazy sem s klíčem `tvor_…`. Server přidá tvůj Claude klíč, hlídá plán,
měsíční strop a rychlost a počítá spotřebu. Hostuje i weby zákazníků na `/w/<adresa>/`.

## Spuštění (Docker, např. Railway / Fly.io / VPS)
```
docker build -t tvor-server .
docker run -p 8080:8080 -v tvor-data:/data \
  -e ANTHROPIC_API_KEY=sk-ant-… \
  -e TVOR_ADMIN_HESLO=<dlouhé heslo> \
  -e TVOR_ADRESA=https://tvuj-server.cz \
  -e STRIPE_WEBHOOK_SECRET=whsec_… \
  tvor-server
```
Pak dej adresu serveru na první řádek `server.txt` v kódu Tvora, než ho pošleš zákazníkům.

## Plány
`zkouska` ($2 strop), `start` ($15, Haiku + Sonnet, 1 web), `pro` ($50, + Opus, 3 weby).
Vlastní plány: `TVOR_PLANY` (JSON). Mapování cen Stripe → plán: `TVOR_STRIPE_CENY`.

## Platby (Stripe)
- Webhook: `https://tvuj-server.cz/stripe/webhook` (události checkout.session.completed, customer.subscription.*).
- Platební odkaz: success URL `https://tvuj-server.cz/hotovo?session_id={CHECKOUT_SESSION_ID}`, do metadat `plan`.
- Zákazník na `/hotovo` jednou uvidí svůj klíč.

## Ručně
```
python tvor_server.py pridej jan@firma.cz start   # vytvoří klíč
python tvor_server.py plan jan@firma.cz pro
python tvor_server.py vypni jan@firma.cz
python tvor_server.py prehled
```
Přehled v prohlížeči: `/admin` s hlavičkou `Authorization: Bearer <TVOR_ADMIN_HESLO>`.

## Riziko
Do obchodních podmínek dej, že Tvor ovládá zákazníkovy účty (sítě, jeho AI) jeho jménem a riziko
zablokování účtu nese zákazník.
