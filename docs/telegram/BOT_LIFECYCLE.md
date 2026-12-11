# Telegram TEST Bot Lifecycle (TG-OPS-01)

The Pocket Ledger Telegram TEST bot runs as a **user-level systemd
service**, independent from DEV/Production FastAPI services.

- Unit: `pocket-ledger-telegram-test.service`
  (source: `deploy/systemd/pocket-ledger-telegram-test.service`,
  installed to `~/.config/systemd/user/`)
- Helper: `scripts/telegram_bot.sh`
- Entry point: `.venv/bin/python -m features.telegram.bot`
- Writes: disabled by unit environment
  `POCKET_LEDGER_TEST_WRITES_ENABLED=0`, which wins over
  `.env.telegram.local` because the bot loads it with
  `override=False`. No secrets in the unit or helper script; token
  and allowlist stay in mode-600 `.env.telegram.local`, the TEST API
  credential in mode-600 `features/telegram/telegram-test.env`.
- Dependency: FastAPI TEST API on `127.0.0.1:8013` (still a manual
  process; this lifecycle does not manage it). No public port.
- Restart policy: `Restart=on-failure`, 5 s delay, SIGINT shutdown.
- Logs: append to `/home/raspi/pocket-ledger-telegram-bot.log`
  (user journal is not readable on this host). No credentials or
  user IDs are logged.
- Auto-start: enabled; user linger is on, so the bot starts at boot
  without login. It will retry on failure if the TEST API is not up
  yet, but read actions need the TEST API running.

## Commands

```bash
cd /home/raspi/pocket-ledger
./scripts/telegram_bot.sh install   # install/refresh unit, daemon-reload
./scripts/telegram_bot.sh status    # unit status + bot PIDs
./scripts/telegram_bot.sh start     # refuses if a foreign bot runs
./scripts/telegram_bot.sh stop      # stops only this unit
./scripts/telegram_bot.sh restart   # refuses if a foreign bot runs
./scripts/telegram_bot.sh enable    # auto-start at boot
./scripts/telegram_bot.sh logs 50   # last 50 log lines
./scripts/telegram_bot.sh health    # active, PID, 8013/8012/8002 health
```

Raw equivalents: `systemctl --user {status,start,stop,restart,enable}
pocket-ledger-telegram-test.service`. Prefer the helper: its guard
refuses start/restart while a bot process not owned by the unit is
running, so two polling instances cannot be created by accident.

## Troubleshooting

- `REFUSING: Telegram bot process not owned by ...` — a manually
  started bot is running. Stop that exact PID, then start the unit.
- `Conflict: terminated by other getUpdates request` in the log —
  two pollers existed; ensure only the unit PID remains
  (`./scripts/telegram_bot.sh health` shows exactly one bot PID).
- Bot active but reads fail — check TEST API health on 8013; the bot
  does not manage that process.
- Writes unexpectedly enabled — check the unit environment and the
  running process environ; expected
  `POCKET_LEDGER_TEST_WRITES_ENABLED=0`.

## Rollback

```bash
systemctl --user disable --now pocket-ledger-telegram-test.service
rm ~/.config/systemd/user/pocket-ledger-telegram-test.service
systemctl --user daemon-reload
```

Then, only if needed, start the bot manually with the writes
override: `POCKET_LEDGER_TEST_WRITES_ENABLED=0 .venv/bin/python -m
features.telegram.bot`.
