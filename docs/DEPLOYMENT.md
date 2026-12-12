# 🚀 Pocket Ledger — Deployment Guide

How to deploy Pocket Ledger from zero on a single Linux host  (the
reference setup is a small Linux host, but any box or VM
works), and how to update or roll back safely.

> 🧭 Not sure you need the full setup? Start with the
> [deployment decision tree](../README.md#-which-deployment-path-should-you-choose)
> in the README — Docker-only and no-Docker paths are much shorter.
> This guide is path **D (full production)**.

## 🎯 What you will end up with

- Production FastAPI + Mini App in Docker on `127.0.0.1:8002`
- A production Telegram bot and an optional test bot (systemd user
  services), plus an isolated TEST API on `127.0.0.1:8013`
- Public HTTPS for the Mini App via Tailscale Funnel
- Daily database backups via a systemd timer

## ✅ Prerequisites

- Linux with systemd (user services + linger), Docker with the
  Compose plugin, Python 3.13, Node.js 20+, git
- A Tailscale account (for Funnel) — or any HTTPS reverse proxy you
  control; Telegram Mini Apps require public HTTPS
- Two Telegram bots created via @BotFather (one prod, one dev/test),
  with their tokens kept private

## 1️⃣ Clone and prepare the host

```bash
git clone https://github.com/<owner>/pocket-ledger.git
cd pocket-ledger

python3 -m venv .venv
.venv/bin/pip install -r requirements.lock.txt

# Build the Mini App bundle; the Docker image copies it in,
# and it is git-ignored, so build before every image build.
cd features/telegram && npm ci && npm run build && cd ../..

mkdir -p production-data data
```

## 2️⃣ Create the env files (names only — fill in your own values)

All env files are git-ignored. Create them with mode 600 and never
commit or paste their contents anywhere.

| File | Used by | Variables |
| --- | --- | --- |
| `.env.telegram.prod.local` | prod bot + API `initData` validation | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS` |
| `.env.telegram.local` | dev/test bot + API `initData` validation | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS`, `POCKET_LEDGER_TEST_WRITES_ENABLED=0` |
| `features/telegram/telegram-test.env` | TEST API service | copy `telegram-test.env.example`, set `DATABASE_URL` to the TEST sqlite file, `POCKET_LEDGER_ENV=test`, auth variables |

```bash
chmod 600 .env.telegram.prod.local .env.telegram.local \
  features/telegram/telegram-test.env
```

`TELEGRAM_ALLOWED_USER_IDS` is a comma-separated list of numeric
Telegram user IDs allowed to use the bot and Mini App.

Production runtime flags live in `compose.yaml`:
`POCKET_LEDGER_ENV=production` and
`POCKET_LEDGER_MINIAPP_WRITES_ENABLED=1`. The container mounts
`./production-data` as `/data` and both bot env files read-only.

## 3️⃣ Initialize the production database

The app does not auto-create tables; run Alembic against the
production database file before first start:

```bash
DATABASE_URL=sqlite:///$PWD/production-data/pocket_ledger.db \
  .venv/bin/alembic upgrade head
```

Do the same for the TEST database if you use it:

```bash
DATABASE_URL=sqlite:///$PWD/data/pocket-ledger-telegram-test.db \
  .venv/bin/alembic upgrade head
```

## 4️⃣ Start production (Docker)

```bash
docker compose up -d --build
curl -s http://127.0.0.1:8002/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8002/miniapp/
curl -s -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:8002/api/miniapp/summary   # expect 401 without initData
```

The container publishes only to loopback. Optionally put a LAN
reverse proxy (e.g. Caddy) in front for the web UI; do not expose the
web UI to the internet — it has no login by design.

## 5️⃣ Install the systemd user services

Units live in `deploy/systemd/`. They contain absolute paths from the
reference host — adjust them to your checkout path first:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/*.service deploy/systemd/*.timer ~/.config/systemd/user/
# Edit WorkingDirectory / ExecStart / log paths if your checkout
# is not at the path baked into the units.
loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now \
  pocket-ledger-telegram-prod.service \
  pocket-ledger-telegram-test.service \
  pocket-ledger-test-api.service \
  pocket-ledger-backup.timer
systemctl --user status pocket-ledger-telegram-prod.service
```

- `pocket-ledger-telegram-prod` runs the prod bot against
  `http://127.0.0.1:8002` with writes enabled.
- `pocket-ledger-telegram-test` runs the dev bot with writes disabled
  (wizard preview only) against the TEST API.
- `pocket-ledger-test-api` serves the TEST database on
  `127.0.0.1:8013`. To enable Mini App writes in TEST only, add a
  drop-in setting `POCKET_LEDGER_MINIAPP_WRITES_ENABLED=1`.
- `pocket-ledger-backup.timer` runs the daily backup (02:30 local
  time plus jitter). `scripts/backup_production.py` also contains a
  reference-host path — adjust `SRC` to your production database.

## 6️⃣ Expose the Mini App with Tailscale Funnel

```bash
tailscale funnel --bg --https=443 http://127.0.0.1:8002
tailscale funnel status
```

Then set each bot's menu button URL (via @BotFather or the Bot API
`setChatMenuButton`) to `https://<your-host>.ts.net/miniapp/`.
Pointing Funnel at `:8013` instead serves the TEST environment —
that is also your instant rollback lever (below).

## 7️⃣ First-run setup in the app

1. Open the Mini App from the prod bot; the badge must read
   PRODUCTION.
2. Settings: create your accounts with opening balances (assets and
   liabilities), categories/subcategories if you did not seed them.
3. Budget: choose the cycle type (calendar or payday anchor), save,
   create the active period, set the overall limit and ceilings.
4. Record one small real transaction and reconcile the balance.

## ✔️ Verification checklist

- [ ] `GET /health` on `:8002` returns 200; container is healthy
- [ ] `/miniapp/` returns 200; `/api/miniapp/summary` without
      `initData` returns 401
- [ ] Mini App opens from the prod bot and shows the PRODUCTION badge
- [ ] Bot `/start` replies; a non-allowlisted account is rejected
- [ ] One small transaction writes exactly once and balances reconcile
- [ ] Backup timer is active and a manual backup run succeeds with
      integrity ok
- [ ] Test suite green: `.venv/bin/python -m pytest tests/ features/telegram/ -q`

## 🔁 Updating / redeploying

Only deploy code that is committed and validated in TEST first.

```bash
cd pocket-ledger
git pull
.venv/bin/pip install -r requirements.lock.txt
cd features/telegram && npm ci && npm run build && cd ../..
.venv/bin/python -m pytest tests/ features/telegram/ -q

# Back up before touching production
.venv/bin/python scripts/backup_production.py

# Apply migrations to the production database, then rebuild
DATABASE_URL=sqlite:///$PWD/production-data/pocket_ledger.db \
  .venv/bin/alembic upgrade head
docker compose up -d --build

# Restart bots if bot code changed
systemctl --user restart pocket-ledger-telegram-prod.service \
  pocket-ledger-telegram-test.service pocket-ledger-test-api.service

curl -s http://127.0.0.1:8002/health
```

## ⏪ Rollback

- **Mini App points at the wrong environment**: re-point Funnel,
  e.g. `tailscale funnel --bg --https=443 http://127.0.0.1:8013`
  for TEST, or disable it with
  `tailscale funnel --https=443 off`.
- **Bad deploy**: `git checkout <previous-good-commit>`, rebuild the
  Mini App bundle, `docker compose up -d --build`, restart bots.
  Migrations are forward-only by default — restore the database from
  backup if a migration must be undone.
- **Database restore**: stop the container (`docker compose down`),
  copy the chosen backup over
  `production-data/pocket_ledger.db`, verify with
  `sqlite3 production-data/pocket_ledger.db 'PRAGMA integrity_check;'`,
  then `docker compose up -d` and re-run the verification checklist.
- **Stop everything**: `docker compose down` and
  `systemctl --user stop pocket-ledger-telegram-prod.service
  pocket-ledger-telegram-test.service pocket-ledger-test-api.service`.
  Data files and backups are untouched by stopping services.

## 🩺 Troubleshooting

- Mini App shows a TEST badge in production: the container is missing
  `POCKET_LEDGER_ENV=production` (see `compose.yaml`).
- Mini App 401 for everyone: bot env files are not mounted into the
  container, or the allowlist does not contain your numeric user ID.
- Transactions form has no account/period selectors: create an
  account in Settings and an active budget period in Budget first.
- Docker build fails copying `features/telegram/dist`: build the
  Mini App first (step 1); the bundle is git-ignored.
