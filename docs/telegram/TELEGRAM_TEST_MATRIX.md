# Telegram Mini App Functional Validation Matrix

**Status:** Validation plan; no implementation or test result is claimed  
**Date:** 10 Dec 2026

## Functional matrix

| Area | Required validation | Repository evidence source |
|---|---|---|
| Environment | DEV and Telegram TEST use separate SQLite DATABASE_URL values | `app/db.py`, `compose.yaml` |
| Authentication | Telegram init-data verified server-side before mutations | NOT IMPLEMENTED |
| Home | Backend dashboard and point-in-time/account values | `app/api/v1.py`, `app/services/kpis.py` |
| Activity | History and persisted AuditEvent timeline | `/api/v1/transactions/history`, `/activity` |
| Accounts | Active account catalog and derived balances | Account endpoints/settings services |
| Add Expense | Item/payment totals balance; atomic batch supported | `app/services/transactions.py`, `tests/test_api.py` |
| Add Income | One destination account; items equal received amount | `app/services/transactions.py` |
| Add Transfer | Different source/destination; movement topology preserved | `app/services/transactions.py` |
| Edit | Edit token, stale protection, successful AuditEvent | Existing edit API/service/tests |
| Delete | Stale state and linked BalanceCorrection conflict modes | Existing TXDEL API/service/tests |
| Balance adjustment | Persisted amount/account/reason/context, never classified | Balance correction service/API |
| Budgeting | Backend period, category and goal values | Budget/goal APIs |
| Financial integrity | PRAGMA integrity/FK and orphan/dangling checks | Existing test and gate process |
| Existing web | Jinja and React `/ui-shell` remain usable | `app/main.py`, `frontend/src/` |
| Production | Hash, container, image and runtime unchanged | Release gate evidence |

## Isolation matrix

| Item | DEV | Telegram TEST | Production |
|---|---|---|---|
| Database | `data/pocket_ledger.db` | Separate future SQLite path | `production-data/pocket_ledger.db` |
| API process | Existing DEV process | Separate future TEST process | Existing container |
| UI | React `/ui-shell` and Jinja | Telegram Mini App | Unchanged |
| Mutations | Approved DEV only | Synthetic TEST only | Read-only/unmodified |

## Current evidence status

No Telegram implementation or Telegram test result is claimed. The matrix is a
future validation specification, not executed evidence.

