# Telegram Mini App Mobile UX Specification

**Status:** Proposed UX baseline; implementation NOT STARTED  
**Date:** 10 Dec 2026

## Primary navigation

The Mini App must use:

- HOME
- ACTIVITY
- ADD
- ACCOUNTS

Settings, Insights, Transaction Details, Account Details, and Transaction
Review are additional screens.

## Experience principles

- Telegram theme-aware colors and safe-area handling.
- Touch targets at least 44 px where feasible.
- Mobile-first layout.
- Minimal typing and clear financial values.
- Accessible labels and visible keyboard focus.
- No duplicate accounting information or duplicate mutation logic.

## Transaction journey

```text
Input
  -> backend validation
  -> review
  -> confirmation
  -> backend mutation
  -> result
```

### Supported flows

- Expense
- Income
- Transfer
- Multiple expense items
- Split funding across accounts
- Edit
- Delete
- Balance adjustment context

### Locked presentation rules

- Balance correction is labeled `Balance adjustment`.
- Balance correction is never presented as Income or Expense.
- Stale edit/delete responses are structured conflicts, not success.
- Transfer presentation preserves actual movement topology.
- Activity timestamps and fields come only from persisted AuditEvent evidence.

## Existing React reference

Implementation may reuse data types and presentation patterns from:

- `frontend/src/app/DashboardPage.tsx`
- `frontend/src/app/HistoryPage.tsx`
- `frontend/src/app/AddTransactionPage.tsx`
- `frontend/src/app/SettingsPage.tsx`
- `frontend/src/app/BudgetingPage.tsx`
- `frontend/src/components/ui/`

The existing web shell is a reference and fallback, not the Telegram source.

