# Internal Pocket Ledger System Flow

**Version:** v1.0  
**Date:** 01 Dec 2026  
**Status:** Internal Technical Reference  
**Audience:** Pocket Ledger maintainer/engineer; future troubleshooting and
architecture handoff  
**Implementation source of truth:**
`Internal_Pocket-Ledger_Implementation-Runbook_v1.2_20261117.md` and the current
application source  
**Production state:** Known-good v1 until an approved deployment gate changes
the baseline

> **FACT**  
> If this reference conflicts with source code, the current code determines
> implemented behavior. Conflicts must be recorded in the **Assumptions and
> Source Mismatches** section rather than reconciled by invention.

## 1. Document Control

| Field | Value |
|---|---|
| Document | Internal Pocket Ledger System Flow |
| Artifact | `docs/Internal_Pocket-Ledger_System-Flow_v1.0_20261201.md` |
| Version | v1.0 |
| Purpose | Durable technical-functional explanation of the implemented system |
| Scope | Architecture, domain flows, persistence, operations, safety, and change control |
| Excluded | Production mutation, migration, deployment, and feature implementation |

This document describes the current repository and the revalidated runtime
boundaries. It does not replace the implementation runbook for gate evidence or
approval status.

## 2. System Purpose

Pocket Ledger is a local, single-household ledger with:

- Expense, Income, and Transfer recording;
- Asset and Liability accounts with opening balances;
- reserved versus unreserved Asset classification;
- Budget Cycles using Calendar Month or Payday rules;
- Parent Category ceilings and optional H05 Subcategory allocations;
- Savings Goals linked to Asset accounts;
- Dashboard KPIs and Transaction History;
- isolated Development, acceptance, and Production SQLite boundaries.

The application is a server-rendered modular monolith: FastAPI assembles
Jinja2/HTMX pages and calls domain services; SQLAlchemy persists the result in
SQLite.

## 3. Architecture Overview

### Production request path

```mermaid
flowchart LR
    User[LAN Browser] --> Caddy[Caddy TCP 80]
    Caddy --> Host[127.0.0.1:8002]
    Host --> Docker[Docker Pocket Ledger container :8000]
    Docker --> FastAPI[FastAPI application]
    FastAPI --> Web[Web routes and templates]
    FastAPI --> Services[Domain services]
    Services --> ORM[SQLAlchemy sessions]
    ORM --> DB[(SQLite Production DB<br/>production-data/pocket_ledger.db)]
    Web --> Services
```

Production is exposed on LAN TCP/80 by Caddy. The Docker host publication is
loopback-only (`127.0.0.1:8002 -> container:8000`), and the host directory
`production-data/` is mounted as `/data`.

### Development request path

```mermaid
flowchart LR
    DevBrowser[Development Browser] --> Preview[192.168.1.6:8012]
    Preview --> Uvicorn[Development Uvicorn/FastAPI]
    Uvicorn --> DevServices[Domain services]
    DevServices --> DevORM[SQLAlchemy]
    DevORM --> DevDB[(Development or isolated acceptance DB)]
```

Port **8012** is the canonical Pocket Ledger Development preview. The verified
Development process binds directly to that port; its traffic does not pass
through Production Caddy.

## 4. Runtime and Environment Boundaries

| Environment | Purpose | Network | Database |
|---|---|---|---|
| Development | implementation, debugging, Development regression | `http://192.168.1.6:8012` | `data/pocket_ledger.db` or an explicit disposable copy |
| Existing FAT | protected historical acceptance evidence | isolated explicit runtime | `data/pocket_ledger_fat.db` |
| H01 acceptance | Transaction Delete evidence | isolated explicit runtime | `data/pocket_ledger_delete_refat.db` |
| Restore drill | isolated restore validation | never used as Production automatically | `restore-test/pocket_ledger.db` |
| Production | actual Pocket Ledger use | `http://192.168.1.6` -> Caddy -> `127.0.0.1:8002` | `production-data/pocket_ledger.db` |

The current H05 preview uses the explicitly isolated temporary database
`/tmp/pocket-ledger-h05-g08-fat.db`. Temporary `/tmp` evidence is disposable and
does not change the durable database ownership rules.

> **LOCKED RULE**  
> A Development, FAT, H01, restore-test, or temporary database is never copied,
> promoted, or described as Production automatically.

## 5. Core Data Model

```mermaid
erDiagram
    ACCOUNT ||--o{ ACCOUNT_MOVEMENT : receives
    ACCOUNT ||--o{ SAVINGS_GOAL : backs
    ACCOUNT {
        int id PK
        string name UK
        enum kind
        bool is_reserved
        int opening_balance
        date opening_date
        bool active
    }

    CATEGORY ||--o{ CATEGORY : parent_child
    CATEGORY ||--o{ BUDGET_CATEGORY_LIMIT : limits
    CATEGORY ||--o{ BUDGET_CHILD_ALLOCATION : allocates_child
    CATEGORY ||--o{ TRANSACTION_ITEM : classifies
    CATEGORY {
        int id PK
        string name
        enum tx_type
        bool active
        int parent_category_id FK
    }

    BUDGET_CONFIG ||--o{ BUDGET_PERIOD : creates
    BUDGET_CONFIG {
        int id PK
        enum cycle_type
        int payday_anchor
        bool active
    }

    BUDGET_PERIOD ||--o{ BUDGET_CATEGORY_LIMIT : contains
    BUDGET_PERIOD ||--o{ BUDGET_CHILD_ALLOCATION : contains
    BUDGET_PERIOD ||--o{ TRANSACTION : assigns_expenses
    BUDGET_PERIOD ||--o{ SAVINGS_GOAL_ALLOCATION : plans_savings
    BUDGET_PERIOD {
        int id PK
        int budget_config_id FK
        date start_date
        date end_date
        int overall_limit
    }

    BUDGET_CATEGORY_LIMIT {
        int budget_period_id PK,FK
        int category_id PK,FK
        int amount_limit
    }

    BUDGET_CHILD_ALLOCATION {
        int budget_period_id PK,FK
        int child_category_id PK,FK
        int planned_amount
    }

    TRANSACTION ||--o{ TRANSACTION_ITEM : contains
    TRANSACTION ||--o{ ACCOUNT_MOVEMENT : creates
    TRANSACTION {
        int id PK
        enum tx_type
        date tx_date
        string counterparty
        string description
        int budget_period_id FK
    }

    TRANSACTION_ITEM {
        int id PK
        int transaction_id FK
        int category_id FK
        string description
        int amount
    }

    ACCOUNT_MOVEMENT {
        int id PK
        int transaction_id FK
        int account_id FK
        enum role
        int balance_delta
    }

    SAVINGS_GOAL ||--o{ SAVINGS_GOAL_ALLOCATION : contains
    SAVINGS_GOAL {
        int id PK
        string name
        int account_id FK
        int target_amount
        date target_date
        bool active
    }

    SAVINGS_GOAL_ALLOCATION {
        int savings_goal_id PK,FK
        int budget_period_id PK,FK
        int planned_amount
    }
```

The three transaction concepts are deliberately separate:

- **Transaction**: financial event/header, including type and Actual Date.
- **TransactionItem**: classified economic detail and amount.
- **AccountMovement**: balance side effect for one account.

## 6. Expense Transaction Flow

Expense terminology:

| Term | Meaning |
|---|---|
| Category | Parent Expense Category |
| Subcategory | optional direct child Category |
| Notes | optional item context |
| Amount | classified transaction-item amount |

```mermaid
sequenceDiagram
    actor User
    participant Form as Add Transaction Expense
    participant Route as POST /transactions
    participant Service as Transaction service
    participant DB as SQLite
    User->>Form: Category, optional Subcategory, Notes, Amount, payments
    Form->>Form: Filter Subcategories by selected Parent
    Form->>Route: Submit Expense
    Route->>Service: create_expense(...)
    Service->>DB: Validate Category, Parent/Child, accounts, amounts
    Service->>DB: BEGIN
    Service->>DB: Insert Transaction
    Service->>DB: Insert TransactionItem(s)
    Service->>DB: Insert AccountMovement(s)
    alt Any validation or database step fails
        Service-->>DB: ROLLBACK
        Service-->>Route: Validation error
    else All related rows are valid
        Service-->>DB: COMMIT
        Service-->>Route: Transaction ID
    end
    Route-->>User: Redirect to History
```

`TransactionItem.category_id` stores the most-specific classification:

```text
Parent only:
Category = Baby Needs
category_id = Baby Needs

Parent + Subcategory:
Category = Baby Needs
Subcategory = Susu
category_id = Susu
```

The Parent is then derived through `Category.parent_category_id`.

**Locked rules:**

- Category is required.
- Subcategory is optional.
- A child must belong to the submitted Parent and have the Expense type.
- Parent, child, and payment accounts must be active.
- Item total must equal payment total.
- A Parent with no Subcategory remains valid.
- Changing Parent clears the browser's incompatible child selection; the
  service independently rejects mismatched Parent/Child submissions.
- Asset payment: `AccountMovement.balance_delta = -payment amount`.
- Liability payment: `balance_delta = +payment amount` because the liability
  balance increases.

Expense Actual is based on the sum of qualifying `TransactionItem.amount`
values, not Account Movements.

## 7. Income Transaction Flow

```mermaid
sequenceDiagram
    actor User
    participant Form as Add Transaction Income
    participant Service as Transaction service
    participant DB as SQLite
    User->>Form: Actual Date, destination Asset, Income Category, Amount
    Form->>Service: create_income(...)
    Service->>Service: Require positive amount and active Asset destination
    Service->>DB: Insert Transaction, budget_period_id = NULL
    Service->>DB: Insert TransactionItem with Income Category
    Service->>DB: Insert DESTINATION AccountMovement with +amount
    Service-->>Form: Commit atomically
```

Income creates:

- one Income `Transaction`;
- one or more Income `TransactionItem` rows for the supplied classification;
- an `AccountMovement` on the destination Asset with a positive delta.

Income does not become Spending and is not assigned to a Budget Period. It
increases the destination balance; it also increases Cashflow and Net Worth by
the amount. Available Money increases when the destination Asset is active and
not reserved.

## 8. Transfer Transaction Flow

```mermaid
sequenceDiagram
    actor User
    participant Form as Add Transaction Transfer
    participant Service as Transaction service
    participant DB as SQLite
    User->>Form: Source Account, Destination Account, Amount, optional Description
    Form->>Service: create_transfer(...)
    Service->>Service: Require active Asset source and distinct destination
    Service->>DB: Insert Transfer, budget_period_id = NULL
    Service->>DB: Source AccountMovement = -amount
    alt Destination is Asset
        Service->>DB: Destination AccountMovement = +amount
    else Destination is Liability
        Service->>DB: Destination AccountMovement = -amount
    end
    Service-->>Form: Commit both movements atomically
```

A Transfer is not Income and not Spending. It has no `TransactionItem`.

For an Asset-to-Asset Transfer:

- source decreases and destination increases;
- Net Worth is unchanged;
- total Asset Movement Cashflow is zero;
- Available Money can decrease when money moves to a reserved Asset.

For an Asset-to-Liability Transfer:

- the source Asset decreases;
- the Liability balance decreases;
- Net Worth is unchanged;
- Asset Cashflow decreases;
- if the source is an available Asset, Available Money decreases.

## 9. Budgeting and Budget Cycle Flow

```mermaid
flowchart TD
    Config[BudgetConfig singleton] --> Cycle{Cycle type}
    Cycle -->|CALENDAR_MONTH| Calendar[1st day through month end]
    Cycle -->|PAYDAY| Payday[Anchor day through day before next anchor]
    Calendar --> Period[BudgetPeriod]
    Payday --> Period
    Period --> Ceiling[Parent Category ceilings]
    Ceiling --> Child[Optional Child allocations]
    Child --> Plan[Planning Summary]
    ActualItems[Expense TransactionItems by period] --> Actual[Actual Spending]
    Plan --> Summary[Planned Spending + Planned Saving = Total Planned]
    Actual --> Remaining[Parent Remaining]
```

`BudgetConfig` is constrained to ID 1. Calendar Month cycles require no
Payday anchor. Payday cycles require an anchor from 1 through 31; month length
is respected. Initial/current-cycle creation and next-cycle creation are
explicit write operations.

Planning records are separate from ledger activity:

- `BudgetCategoryLimit` stores Parent Category ceilings.
- `BudgetChildAllocation` stores positive Child allocations.
- `SavingsGoalAllocation` stores cycle-specific savings plans.

Changing a plan does not create `Transaction`, `TransactionItem`, or
`AccountMovement` rows.

Planning Summary:

```text
Planned Spending = sum of Parent Category ceilings
Planned Saving   = sum of Savings Goal cycle allocations
Total Planned    = Planned Spending + Planned Saving
```

## 10. H05 Category / Subcategory Flow

```mermaid
flowchart TD
    Parent[Baby Needs<br/>Parent Ceiling: Rp1,500,000] --> Susu[Susu allocation Rp500,000]
    Parent --> Pampers[Pampers allocation Rp700,000]
    Parent --> Vaccine[Vaccine allocation Rp0]
    Susu --> SusuActual[Actual Rp120,000]
    Pampers --> PampersActual[Actual Rp250,000]
    Parent --> ParentActual[Parent-only Actual Rp50,000]
    SusuActual --> Rollup[Parent Actual Rp420,000]
    PampersActual --> Rollup
    ParentActual --> Rollup
    Parent --> Allocated[Allocated Rp1,200,000]
    Allocated --> Unallocated[Unallocated Rp300,000]
    Rollup --> Remaining[Parent Remaining Rp1,080,000]
```

The H05 Development migration adds:

- `Category.parent_category_id`;
- direct Parent/Child uniqueness and depth validation;
- `BudgetChildAllocation`.

**H05 invariants:**

- `SUM(active Subcategory allocations) <= Parent ceiling`.
- Unallocated Parent ceiling is valid.
- Missing/zero allocation may be represented without a persisted zero row.
- Child allocations do not increase Planned Spending.
- Overall Planned Spending uses Parent ceilings.
- Each qualifying Expense `TransactionItem` contributes once to Overall
  Spending.
- Parent Actual is a reporting roll-up of Parent-only Actual plus direct Child
  Actual; it is not another financial event.
- Parent Remaining equals `Parent ceiling - Parent Actual`.
- Child Remaining equals `Child allocation - Child Actual`.

Historical/inactive children can remain visible for historical allocations or
actuals, but inactive children are not copied into a new plan.

### Category lifecycle / Child producer

```mermaid
sequenceDiagram
    actor Maintainer
    participant Settings as Settings Category UI
    participant Route as Category HTTP route
    participant Service as Category settings service
    participant DB as SQLite
    participant Catalog as Category read catalog
    participant Consumers as Transaction and Budget consumers
    Maintainer->>Settings: Name, Type, optional Parent Category
    Settings->>Route: POST create or edit
    Route->>Service: CategoryInput/update_category
    Service->>DB: Validate Parent exists, is active, is a root, and has matching type
    Service->>Service: Reject self, Child-as-Parent, invalid depth, and unsafe history transitions
    alt Valid
        Service->>DB: Commit root/child relationship
    else Invalid
        Service-->>Route: SettingsValidationError, no partial write
    end
    Route-->>Settings: Redirect or 422
    Catalog->>DB: Read roots and children
    Catalog-->>Consumers: Parent-scoped Subcategory options and Budget children
```

Category creation accepts an optional `parent_category_id`; an empty value is
explicitly a Root Category. Edit uses the same authoritative service rules.
The Settings UI filters valid Parent options by selected transaction type, but
server-side validation remains mandatory. Existing H05 consumers read the same
normalized Category rows:

- Add Transaction exposes active direct Children for the selected Parent;
- Budgeting includes active/direct Children in the selected Parent allocation
  editor;
- the Category API/read catalog returns `parent_category_id` for hierarchy
  consumers.

## 11. Savings Goal Flow

```mermaid
flowchart TD
    Master[Savings Goal master] --> Account[Linked active Asset<br/>marked reserved]
    Period[Optional Budget Period] --> Allocation[SavingsGoalAllocation]
    Master --> Allocation
    Transfer[Qualifying Transfer into linked Asset] --> Actual[Actual This Cycle]
    Account --> Balance[Account opening balance + all movements]
    Balance --> Saved[Current Saved]
    Saved --> RemainingTarget[Remaining to Target]
    Allocation --> Plan[Planned This Cycle]
    Actual --> CycleRemaining[Planned - Actual]
    Master --> Visibility[Visible with or without Budget Cycle]
```

The master Goal is lifecycle-independent from a Budget Cycle. A Goal remains
visible when no cycle exists or is selected. A cycle adds:

- `planned_this_cycle` from `SavingsGoalAllocation`;
- `actual_this_cycle` from positive `DESTINATION` movements on qualifying
  Transfers whose Actual Date is within the period.

Current formulas:

```text
Current Saved = linked Account opening balance + all AccountMovement deltas
Remaining Target = max(target amount - Current Saved, 0)
Progress = clamp(Current Saved / target amount, 0%, 100%)
Actual This Cycle = positive Transfer DESTINATION movements into the linked Account
                   dated within the Budget Period
Remaining This Cycle = Planned This Cycle - Actual This Cycle
```

Target-date projections are advisory. Suggested per-cycle amount is the
remaining target divided across the remaining cycles and rounded upward.

Add/Edit Goal changes master data. Cancel is a GET/navigation action and performs
no write. Deactivation preserves linked history. Delete is allowed only while
the Goal has no allocation, linked-account movement, or opening value.

## 12. Transaction History / Read Model

```mermaid
sequenceDiagram
    actor User
    participant UI as History page
    participant Catalog as list_transactions
    participant DB as SQLite
    User->>UI: GET /transactions with optional filters
    UI->>Catalog: List matching Transactions
    Catalog->>DB: Load Transaction, Items, Item Categories/Parents, Movements, Accounts, Period
    Catalog-->>UI: Read-only presentation dictionaries
    UI-->>User: Type, Budget Cycle, Category, Subcategory, Notes, Accounts, Amount, Delete
```

For a Parent-only item, History shows the Parent as Category and no
Subcategory line. For a child-classified item, History shows the Parent plus
`Subcategory: <Child>`. Optional item text appears as `Notes:`. The transaction
Amount is displayed separately and is not concatenated into the classification
text.

History also supports the existing H01 Delete confirmation and atomic
transaction deletion. **H02 Transaction Edit/Pencil is not implemented.**

## 13. KPI and Financial Reconciliation

```mermaid
flowchart LR
    Accounts[Accounts + opening balances] --> Balance[Current balances]
    Movements[AccountMovements] --> Balance
    Balance --> NetWorth[Net Worth]
    Balance --> Available[Available Money]
    Items[Expense TransactionItems] --> Spending[Spending]
    Movements --> Cashflow[Asset-movement Cashflow]
    Dates[Actual Date range] --> Spending
    Dates --> Cashflow
    NetWorth --> Dashboard[Dashboard KPIs]
    Available --> Dashboard
    Spending --> Dashboard
    Cashflow --> Dashboard
```

Actual calculation rules from `app/services/kpis.py`:

```text
Account Balance = opening balance + sum(all AccountMovement.balance_delta)
Net Worth = sum(Asset balances) - sum(Liability balances)
Available Money = sum(active, non-reserved Asset balances)
Spending = sum(TransactionItem.amount) for EXPENSE Actual Dates in range
Cashflow = sum(AccountMovement.balance_delta) for Asset accounts
           whose Transaction Actual Date is in range
```

Transfers and Expenses therefore affect KPI fields according to account kind.
In particular, a credit-card-only Expense increases Spending but contributes
zero Asset Cashflow. A reserved-Asset Transfer can shift Available Money without
changing Net Worth or net Asset Cashflow.

> **LOCKED RULE**  
> Overall Spending is never calculated by adding H05 Parent rollups. It sums each
> qualifying Expense `TransactionItem` once.

## 13A. H06 Dashboard Aggregation Contract

The future H06 Dashboard must not add a second financial source of truth.
It is a read-only projection of existing ledger and planning tables:

```mermaid
flowchart LR
    Ledger[(Accounts + AccountMovements)] --> Balance[Balance view model]
    Ledger --> KPI[KPI view model]
    Ledger --> CashFlow[6-month cash-flow view model]
    Items[(Transactions + TransactionItems)] --> Spending[Category/Subcategory spending]
    Categories[(Categories + parent_category_id)] --> Spending
    Limits[(BudgetPeriods + BudgetCategoryLimit)] --> Budget[Budget health]
    Allocations[(BudgetChildAllocation)] --> Budget
    Goals[(SavingsGoals + SavingsGoalAllocation)] --> Savings[Savings cards]
    Movements[(AccountMovements)] --> Savings
    Balance --> Dashboard[Dashboard route/view model]
    KPI --> Dashboard
    CashFlow --> Dashboard
    Spending --> Dashboard
    Budget --> Dashboard
    Savings --> Dashboard
```

Dashboard calculations must use only read operations and must not create
Accounts, Transactions, TransactionsItems, AccountMovements, Budget records,
or Savings records.

## 14. Persistence and Database Ownership

```mermaid
flowchart LR
    App[FastAPI/SQLAlchemy] --> URL[DATABASE_URL]
    URL -->|default Development| Dev[(data/pocket_ledger.db)]
    URL -->|explicit acceptance| FAT[(isolated FAT DB)]
    URL -->|Production container| Mount["/data/pocket_ledger.db"]
    Mount --> Host[(production-data/pocket_ledger.db)]
```

`app/db.py` defaults to `data/pocket_ledger.db` unless `DATABASE_URL` is set.
Every SQLite connection created by the application enables
`PRAGMA foreign_keys=ON`.

Production Compose sets:

```text
DATABASE_URL=sqlite:////data/pocket_ledger.db
Host production-data -> container /data
127.0.0.1:8002 -> container:8000
```

The bind mount means recreating the container does not by itself destroy the
host Production database. Rebuild/recreation remains a release-gated operation.

Current schema/release boundary:

- Production known-good v1: `b68d07c2727a`;
- Development H05 head: `436635b7f223`;
- Production H05 migration/deployment: not started.

## 15. Backup / Restore Flow

```mermaid
flowchart LR
    Prod[(Production SQLite DB)] --> Backup[SQLite .backup]
    Backup --> File[(Versioned backup file)]
    File --> Restore[(Isolated restore target)]
    Restore --> Integrity[PRAGMA integrity_check]
    Restore --> FK[PRAGMA foreign_key_check]
    Restore --> Revision[Alembic revision check]
    Integrity --> Evidence[Restore evidence]
    FK --> Evidence
    Revision --> Evidence
```

The validated runbook backup process uses SQLite's online `.backup` API, then
verifies the backup and isolated restore. The canonical restore target is
`restore-test/pocket_ledger.db`.

> **DO NOT**  
> Do not point Production at `restore-test`, and do not replace Production from a
> restore automatically. Any Production restore is a separately approved and
> controlled release/recovery operation.

## 16. Deployment / Runtime Flow

```mermaid
flowchart TD
    Code[Approved source] --> Build[Docker image build]
    Build --> Backup[Validated Production backup]
    Backup --> Restore[Isolated restore verification]
    Restore --> Migrate{Schema migration required?}
    Migrate -->|Yes| Alembic[Approved Alembic upgrade]
    Migrate -->|No| Deploy[Recreate/restart service]
    Alembic --> Deploy
    Deploy --> Health[Container and /health checks]
    Health --> Caddy[Caddy and LAN smoke]
    Caddy --> Integrity[SQLite integrity/FK checks]
    Integrity --> Baseline[Release baseline update]
```

Production Docker uses `restart: unless-stopped`, runs Uvicorn on container port
8000, and exposes only host loopback 8002. Caddy is the LAN-facing component on
TCP/80. Application startup does not replace the explicit migration and
deployment gates.

## 17. Development / FAT / Production Lifecycle

```mermaid
flowchart LR
    Request[Approved scoped request] --> Dev[Development source and DB]
    Dev --> Automated[Automated regression]
    Automated --> FAT[Isolated deterministic FAT]
    FAT --> Manual[Desktop and mobile manual acceptance]
    Manual --> Approval[Explicit deployment approval]
    Approval --> Prod[Protected Production release]
```

Acceptance databases must be purpose-built and explicitly bound. A temporary
FAT can be recreated from Development when absent; this is not evidence that a
Production database can be recreated from Development.

## 18. Change-Control Flow

```mermaid
flowchart TD
    Request[Feature or change request] --> Design[Design Contract]
    Design --> Dev[Development implementation]
    Dev --> Tests[Automated tests and schema checks]
    Tests --> FAT[Isolated FAT]
    FAT --> Manual[Manual acceptance]
    Manual --> Backup[Validated Production backup]
    Backup --> Migration{Migration required?}
    Migration -->|Yes| Apply[Approved migration]
    Migration -->|No| Deploy[Deployment]
    Apply --> Deploy
    Deploy --> Smoke[Production smoke]
    Smoke --> Lock[Release baseline lock]
```

Production is not a Development environment. Enhancement ideas and benchmark
references enter as `Candidate -> Design Contract -> Acceptance Criteria ->
explicit approval`; they are not merged implicitly into H05 or Production scope.

## 19. Important Invariants

1. Expense, Income, and Transfer are distinct transaction types.
2. Transaction header, classified item, and balance movement are separate
   data concepts.
3. A single Expense item is counted once in Overall Spending.
4. H05 Parent Actual and Child Actual are presentation roll-ups, not additional
   ledger events.
5. Parent/Child allocation does not fabricate financial transactions.
6. Child allocations cannot exceed the Parent ceiling.
7. A Savings Goal master does not require a Budget Cycle.
8. Only qualifying dated Transfers contribute Savings Actual for a cycle.
9. Current and historical account balances derive from opening balance plus
   AccountMovement deltas.
10. All related rows for a transaction must commit together or roll back
    together.
11. GET/read pages must not create periods, plans, transactions, movements, or
    goals.
12. Historical Budget Period planning is read-only.
13. Production v1 remains `b68d07c2727a` until approved H05 rollout.

## 20. Data Write Atomicity

```mermaid
flowchart TD
    Input[Explicit write request] --> Validate[Validate references and amounts]
    Validate -->|valid| Begin[session_factory.begin]
    Validate -->|invalid| Reject[Reject without writes]
    Begin --> Rows[Write all related rows]
    Rows -->|success| Commit[Commit]
    Rows -->|failure| Rollback[Rollback entire operation]
```

The `session_factory.begin()` boundary covers:

- Expense header, items, and movements;
- Income header, items, and destination movement;
- Transfer header and source/destination movements;
- batch Income/Transfer transaction groups;
- Parent ceiling plus complete Child allocation save;
- complete Savings plan save;
- Savings Goal creation and linked Account reservation;
- Transaction Delete and its Item/Movement removal.

Tests explicitly verify representative invalid input, mismatch, foreign-key,
and Delete rollback paths.

## 21. GET Read Safety

Dashboard, History, Budgeting, Settings, transaction context, and read APIs
construct read models from existing rows. They do not call period, plan,
transaction, movement, or Goal creation services.

Period creation, plan save, transaction save, Goal write, deactivation, and
Delete use explicit POST routes.

> **LOCKED RULE**  
> A GET failure to find expected planning data must not be “fixed” by implicit
> financial writes.

## 22. Troubleshooting Entry Points

### UI unavailable

```mermaid
flowchart TD
    UI[UI unavailable] --> LAN[Check LAN URL and TCP 80]
    LAN --> Caddy[Check Caddy service/config]
    Caddy --> Backend[Check 127.0.0.1:8002 health]
    Backend --> Docker[Check container health and port publication]
    Docker --> Firewall[Check trusted-LAN firewall rule]
```

### Incorrect KPI

```mermaid
flowchart TD
    KPI[Incorrect KPI] --> Date[Verify Actual Date range]
    Date --> Type[Verify Transaction type]
    Type --> Items[Inspect TransactionItems]
    Type --> Movements[Inspect AccountMovements]
    Movements --> Account[Verify Asset/Liability and reserved status]
    Items --> Spending[Reconcile Spending]
    Movements --> Cashflow[Reconcile Cashflow]
    Account --> Worth[Reconcile Net Worth and Available Money]
```

### Budget mismatch

```mermaid
flowchart TD
    Budget[Budget mismatch] --> Period[Verify Budget Period]
    Period --> Parent[Verify Parent ceiling]
    Parent --> Child[Verify Child allocations]
    Period --> Items[Verify Expense items assigned to period]
    Items --> Actuals[Reconcile Parent-only and Child Actual]
    Child --> Rollup[Reconcile allocated/unallocated]
    Actuals --> Remaining[Reconcile Remaining]
    Rollup --> Remaining
```

### Savings mismatch

```mermaid
flowchart TD
    Savings[Savings mismatch] --> Goal[Verify active Goal master]
    Goal --> Asset[Verify linked Asset and reserved status]
    Goal --> Allocation[Verify cycle allocation]
    Asset --> Transfer[Verify Transfer Actual Date and destination movement]
    Transfer --> Period[Verify Budget Period date range]
    Allocation --> Plan[Reconcile Planned This Cycle]
    Transfer --> Actual[Reconcile Actual This Cycle]
```

Use read-only health, listener, container, SQLite integrity, foreign-key, and
revision checks first. Do not delete/recreate databases, containers, or
permanent firewall rules as a troubleshooting shortcut.

## 23. Implemented vs Open

### Implemented and validated baseline

- Production v1 Expense, Income, Transfer, Savings Goals, Budgeting, Copy
  Previous, Transaction Delete, KPI reconciliation, Caddy/Docker persistence.
- GET read safety and atomic validation patterns.
- Development H05 hierarchy, Parent planning, optional Subcategory
  transaction classification, reporting, and isolated acceptance evidence.
- Savings Goal Cancel and no-cycle visibility functional corrections.
- Transaction History Category/Subcategory/Notes structured presentation.

### Open / not implemented

| Item | Status |
|---|---|
| H04-01C desktop/mobile final visual acceptance | OPEN |
| H04-TYPOGRAPHY Typography Harmonization | OPEN / NOT IMPLEMENTED |
| H02 Transaction Edit, including Pencil action | OPEN / NOT IMPLEMENTED |
| H03 Batch Transaction Entry | OPEN / DEFERRED |
| H05-G09 manual acceptance | AWAITING MANUAL ACCEPTANCE |
| H05-PFK Production FK rollout | NOT STARTED |
| H05 Production migration/deployment | NOT STARTED |
| Remaining H04 / UX-01..07 | OPEN/DEFERRED by item |
| ATM-01 recurring bills/reminders | NOT IMPLEMENTED |
| ATM-02 attention/action dashboard | NOT IMPLEMENTED |
| ATM-03 household sharing | NOT IMPLEMENTED |
| ATM-04 debt/loan/assets/investment | NOT IMPLEMENTED |
| ATM-05 AI-assisted transaction input | NOT IMPLEMENTED |

## 24. Quick Reference

| Question | Entry point |
|---|---|
| Production LAN | `http://192.168.1.6` |
| Production backend | `127.0.0.1:8002` |
| Production container | port 8000 |
| Development preview | `http://192.168.1.6:8012` |
| Production database | `production-data/pocket_ledger.db` |
| Development database | `data/pocket_ledger.db` |
| Existing FAT | `data/pocket_ledger_fat.db` |
| H01 acceptance | `data/pocket_ledger_delete_refat.db` |
| Isolated restore | `restore-test/pocket_ledger.db` |
| Production Alembic | `b68d07c2727a` |
| H05 Development head | `436635b7f223` |
| App health | `/health` |
| Transaction history | `/transactions` |
| Add Transaction | `/transactions/new` |
| Budgeting | `/budgeting` |
| KPI service | `app/services/kpis.py` |
| Transaction service | `app/services/transactions.py` |
| Planning service | `app/services/planning.py` |
| Web composition | `app/web.py` |

## 25. Assumptions and Source Mismatches

1. Production remains the known-good v1 schema while current Development source
   and the isolated H05 preview represent the newer H05 implementation.
2. The runbook keeps **H03 Batch Transaction Entry** open/deferred. Current code
   already supports row-based Income and Transfer batch operations and
   multi-item Expense service inputs, but this does not close or fulfill the
   formal H03 gate. This reference describes those code paths without changing
   H03 status.
3. The current H05 preview database is under `/tmp` and is intentionally
   non-durable. Its absence in a later session is not a failure.
4. Historical Production hashes in the runbook are checkpoint evidence.
   Legitimate later Production writes can change the file hash without changing
   the schema/release baseline.

## 26. Change Log

| Date | Version | Change |
|---|---|---|
| 01 Dec 2026 | v1.0 | Initial verified system-flow reference created from the implementation runbook and current source. |

### Optional Grafana analytics boundary

Grafana is not a Pocket Ledger dependency and is not an operational write
interface. If later approved, analytics data must cross a read-only boundary:

```mermaid
flowchart LR
    Ledger[(Pocket Ledger authoritative SQLite)]
    Service[Read-only H06 aggregation service]
    API[Read-only analytics API]
    Grafana[Grafana analytics UI]

    Ledger --> Service
    Service --> API
    API --> Grafana
```

Direct Grafana-to-Production-SQLite access is not recommended. Grafana must not
receive a writable database credential, direct live DB mount, or mutation
endpoint.

### H06-G02 account balance visualization

The Dashboard reads account balances only through a service view-model. Each
eligible active non-reserved Asset balance is:

```text
opening_balance + SUM(account_movements.balance_delta)
```

The sum of eligible account balances must equal G01 Available Balance. Reserved
and inactive accounts are excluded from that G01 sum. Negative and zero balances
remain valid and map to a zero or negative-safe native CSS presentation.

### H06 Grafana analytics boundary

Grafana is optional analytics only. Pocket Ledger remains authoritative:

```mermaid
flowchart LR
    Ledger[(Pocket Ledger SQLite)]
    API[Read-only aggregation API]
    Snapshot[(Read-only analytics snapshot)]
    Grafana[Grafana dashboards]
    Native[Native H06 Dashboard]

    Ledger --> API
    Ledger --> Snapshot
    API --> Grafana
    Snapshot --> Grafana
    Ledger --> Native
```

Grafana must never receive write credentials or direct writable access to
`production-data/pocket_ledger.db`. Native H06 remains independent and remains
the operational workflow; Grafana, if approved, remains analytics presentation
only.

