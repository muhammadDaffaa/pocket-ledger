# Telegram Mini App Open Items and Handover

**Status:** Mini App LIVE on TEST via Tailscale Funnel; Production bot
@pocket_ledger_prod_bot LIVE (writes enabled, DB empty zero);
Alex decision 11 Dec 2026: finish DEV, trial and error until ready,
only then Production go-live target 25 Dec 2026 (web UI kept).
**Branch:** `feature/telegram-miniapp`
**Date:** 11 Dec 2026

## Done (11 Dec 2026)

- Bot TEST + Production: allowlist, wizard, Settings, systemd
  lifecycle; TEST writes preview-only, Production writes enabled.
  Mode label PRODUCTION/TEST; Mini App initData accepts both bots.
- S2-A/B/C/D: auth foundation, TEST financial middleware, actor
  attribution, durable idempotency. Idempotency migration applied
  to Production DB (head d5e6f7a8b9c0, data still zero).
- Production: master data wiped to zero (backup first), current
  code image running, /miniapp/ served, scheduled backup PASS.
- Mini App: read parity (balance, accounts, budget, monthly, goals,
  recent), add/edit/delete transaction, add category/account,
  budget ceiling edit, savings goal create, multiple-add queue
  (edit/cancel per item), impact preview, compact forest/lime UI.
- Mini App liabilities: net worth in hero, Liabilities section,
  liability account create (kind/subtype), liability repayment
  type in queue + impact (idempotent).

## Open items

1. DEV UAT/soak: Alex trial all Mini App + bot flows, fix findings;
   DEV ready gate before any Production switch.
2. Go-live 25 Dec 2026: switch Funnel TEST :8013 -> Production
   :8002, enable POCKET_LEDGER_MINIAPP_WRITES_ENABLED in Production,
   Alex sets up Production master data (accounts/categories/budget)
   via Mini App Settings, small-value UAT + reconciliation.
3. Backup off-device copy (currently same Pi/SD card).
4. Signed Telegram actor assertion; credential rotation process.
5. Multi-user / isolated personal ledgers (not implemented).
6. Unauthorized-client and empty/error-state UAT evidence.

## Not authorized without Alex approval

- GitHub push / remotes
- Production changes outside the go-live plan above
- Public exposure beyond the Mini App Funnel route
