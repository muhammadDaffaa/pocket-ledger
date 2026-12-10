# Web-to-Mini App Feature Mapping

**Status:** Repository evidence baseline; implementation NOT STARTED  
**Date:** 10 Dec 2026

## Mapping rules

- IMPLEMENTED means source and test evidence exists.
- PARTIAL means a supporting mechanism exists but Mini App behavior is absent.
- MISSING means no evidence of Telegram/Mini App implementation.
- UNVERIFIED means behavior cannot be established from repository evidence alone.

| Capability | Repository status | Existing React reference | Telegram Mini App scope |
|---|---|---|---|
| Expense | IMPLEMENTED | `frontend/src/app/AddTransactionPage.tsx` | Preserve input, review, confirmation and backend mutation |
| Income, single destination | IMPLEMENTED | Add page mode | Preserve locked single-destination domain rule |
| Transfer, single source/destination | IMPLEMENTED | Add page mode | Preserve same-account rejection |
| Multiple expense items | IMPLEMENTED | Advanced Add state | Preserve 1-to-N item flow |
| Split funding across accounts | IMPLEMENTED | Advanced Add state | Preserve item/payment equality validation |
| Transaction history | IMPLEMENTED | `frontend/src/app/HistoryPage.tsx` | Mobile read-only/detail presentation |
| Transaction detail | IMPLEMENTED | History drawer | Preserve actual movement/activity content |
| Transaction edit | IMPLEMENTED | History Edit drawer | Preserve edit token and backend-authoritative fields |
| Transaction delete/TXDEL | IMPLEMENTED | History delete dialog | Preserve stale and BalanceCorrection conflict modes |
| Balance correction | IMPLEMENTED | Backend domain/API | Present as Balance adjustment, never Income or Expense |
| Activity Timeline | IMPLEMENTED | History Activity section | Present persisted AuditEvent data only |
| Account management | IMPLEMENTED | `frontend/src/app/SettingsPage.tsx` | Mobile account detail/settings flow |
| Category management | IMPLEMENTED | Settings page | Preserve active/category classification behavior |
| Budget periods | IMPLEMENTED | `frontend/src/app/BudgetingPage.tsx` | Mobile read-only or authorized mutation flow |
| Savings goals | IMPLEMENTED | Budgeting and Dashboard | Preserve backend progress and planning semantics |
| Financial dashboard | IMPLEMENTED | `frontend/src/app/DashboardPage.tsx` | HOME summary in Telegram theme |
| Financial reporting | IMPLEMENTED | Dashboard/Budgeting APIs | Preserve backend analytics |
| Liability operations | IMPLEMENTED | Domain/API | Preserve repayment/disbursement distinctions |
| Telegram navigation | MISSING | None | HOME, ACTIVITY, ADD, ACCOUNTS, Settings |
| Telegram init-data/auth | MISSING | None | Required server-side verification |
| Telegram TEST database | PARTIAL | `DATABASE_URL` support exists | Dedicated process/database not yet configured |

## Explicitly unsupported or locked

- Income multi-destination remains not supported.
- Transfer multi-leg remains not supported.
- React, Jinja, or Telegram code must not reconstruct financial movements.
- Balance correction must not be classified as Income or Expense.

