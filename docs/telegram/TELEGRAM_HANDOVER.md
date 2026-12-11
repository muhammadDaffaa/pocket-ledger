# Telegram Mini App Open Items and Handover

**Status:** Mini App LIVE on TEST via Tailscale Funnel; target
Production go-live 25 Dec 2026 (Alex decision 11 Dec 2026; web UI
is kept, not removed).
**Branch:** `feature/telegram-miniapp`
**Date:** 11 Dec 2026

## Done (11 Dec 2026)

- Bot TEST: allowlist, wizard expense/income/transfer, Settings,
  systemd lifecycle, writes disabled by default (preview-only).
- S2-A/B/C/D: auth foundation, TEST financial middleware, actor
  attribution, durable idempotency (TEST DB only).
- Production scheduled backup + restore test PASS.
- Mini App Fase 1 read parity: balance, accounts, budget, monthly,
  goals, recent activity. initData HMAC + freshness + allowlist.
- Mini App Fase 2 write parity: Add Transaction with idempotency,
  delete transaction (idempotency FK delete bug fixed).
- Mini App Fase 3 settings: add category/account from Mini App.
- Wizard review keyboard text-button bug fixed.

## Open items

1. UAT Alex: Add Transaction + Settings from Mini App (TEST).
2. Fase 4 production bridge before 25 Dec 2026:
   a. Master data Production (accounts + opening balances,
      categories, budget period + limits) — waiting on Alex list.
   b. Idempotency migration to Production DB
      (backup -> migrate -> verify).
   c. Bot + Mini App Production mode config + small-value UAT.
3. Backup off-device copy (currently same Pi/SD card).
4. Edit transaction from Mini App (delete + recreate for now).
5. Signed Telegram actor assertion; credential rotation process.
6. Multi-user / isolated personal ledgers (not implemented).
7. Unauthorized-client and empty/error-state UAT evidence.

## Not authorized without Alex approval

- GitHub push / remotes
- Production changes outside the Fase 4 bridge plan
- Public exposure beyond the Mini App Funnel route
