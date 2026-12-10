# Pocket Ledger — Implementation Runbook

**Artifact:** Internal Implementation Runbook  
**Version:** v1.0  
**Date:** 17 Nov 2026  
**Target:** Raspberry Pi 4B, 4 GB RAM, Raspberry Pi OS/Linux  
**Architecture:** Containerized modular monolith  
**Source of truth:** `Internal_Pocket-Ledger_Project-Summary_v1.0_20261117 (1).md`  
**Current state:** G01 PASS — `~/pocket-ledger`, `.venv`, Python 3.13.5, pip 25.1.1  
**System flow reference:** `docs/Internal_Pocket-Ledger_System-Flow_v1.0_20261201.md`

> **Execution rule:** Work gate-by-gate. Do not continue past a failed gate. Every mutating step should be tested on the Pocket Ledger project only. Commands below assume Bash on Raspberry Pi OS.

## 0. Scope and locked decisions

This runbook implements the already-locked Pocket Ledger v1: Expense, Income, Transfer; Assets and Liabilities; Opening Balance; Available vs Reserved assets; configurable categories; Calendar Month or Payday budgeting; four KPIs; FastAPI/Jinja2/HTMX modular monolith; SQLAlchemy/Alembic; SQLite; Docker; Caddy.

Do **not** reopen product decisions unless implementation exposes a blocking inconsistency. Deferred: multi-user, bank sync, refunds/reimbursements, recurring transactions, installment engine, investment portfolio, budget rollover/forecasting, automatic salary detection, multi-currency.

### Safety / blast radius conventions

- Project scope: `~/pocket-ledger`.
- Database scope: local SQLite file under project/persistent Docker volume.
- No command below intentionally deletes host data.
- `alembic downgrade` mutates schema. Use only against development data in this runbook.
- Docker `down -v` destroys named volumes. **Not used in normal flow.**
- Keep secrets out of Git. `.env` is excluded.
- Before any destructive database experiment, copy the SQLite database.

---

# G01 — Python Environment

**Status:** PASS as of 17 Nov 2026.

## Objective

Establish an isolated Python environment on the Raspberry Pi.

## Verified state

```bash
cd ~/pocket-ledger
source .venv/bin/activate
python --version
python -m pip --version
```

Observed:

```text
Python 3.13.5
pip 25.1.1 from /home/raspi/pocket-ledger/.venv/lib/python3.13/site-packages/pip
```

## PASS criteria

- Prompt shows `(.venv)`.
- `python` resolves inside `.venv`.
- `python -m pip` works.

---

# G02 — Project Bootstrap and Dependencies

## Objective

Create the modular-monolith repository structure and install the initial Python dependencies.

> **Version note:** package versions are intentionally not pinned in the first bootstrap command because current Raspberry Pi ARM64/Python 3.13 compatibility has not been externally verified in this runbook. After G02 passes on the actual Pi, freeze the working environment.

## Commands

```bash
cd ~/pocket-ledger
source .venv/bin/activate

mkdir -p app/{api,models,services,templates,static} tests data

touch app/__init__.py \
      app/models/__init__.py \
      app/services/__init__.py \
      app/api/__init__.py \
      tests/__init__.py

python -m pip install --upgrade pip
python -m pip install fastapi 'uvicorn[standard]' sqlalchemy alembic jinja2 python-multipart pytest httpx
python -m pip freeze > requirements.lock.txt
```

Create `.gitignore`:

```bash
cat > .gitignore <<'EOF'
.venv/
__pycache__/
*.py[cod]
.pytest_cache/
.env
*.db
*.db-shm
*.db-wal
data/*
!data/.gitkeep
EOF

touch data/.gitkeep
```

## Verification

```bash
python -c "import fastapi, sqlalchemy, alembic, jinja2, pytest, httpx; print('G02 imports PASS')"
find app tests data -maxdepth 2 -type d | sort
```

## PASS criteria

- Import check prints `G02 imports PASS`.
- `requirements.lock.txt` exists.
- Required directories exist.

## Troubleshooting

If package installation fails, capture:

```bash
python --version
python -m pip --version
uname -m
cat /etc/os-release
```

Do not force-install incompatible wheels. Resolve the failing dependency before G03.

---

# G03 — SQLAlchemy Domain Model v1.1

## Objective

Materialize the locked database schema as SQLAlchemy 2.x models.

## Create `app/db.py`

```bash
cat > app/db.py <<'PY'
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DATABASE_URL = f"sqlite:///{DATA_DIR / 'pocket_ledger.db'}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
PY
```

## Create `app/models/domain.py`

```bash
cat > app/models/domain.py <<'PY'
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class AccountKind(str, Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"


class TransactionType(str, Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"
    TRANSFER = "TRANSFER"


class CategoryType(str, Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"


class MovementRole(str, Enum):
    SOURCE = "SOURCE"
    DESTINATION = "DESTINATION"


class BudgetCycleType(str, Enum):
    CALENDAR_MONTH = "CALENDAR_MONTH"
    PAYDAY = "PAYDAY"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("opening_balance >= 0", name="ck_account_opening_nonnegative"),
        CheckConstraint("kind = 'ASSET' OR is_reserved = 0", name="ck_reserved_asset_only"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    kind: Mapped[AccountKind] = mapped_column(SAEnum(AccountKind), nullable=False)
    subtype: Mapped[str] = mapped_column(String(50), nullable=False)
    is_reserved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    opening_balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    opening_date: Mapped[date] = mapped_column(Date, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    movements: Mapped[list["AccountMovement"]] = relationship(back_populates="account")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("name", "tx_type", name="uq_category_name_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    tx_type: Mapped[CategoryType] = mapped_column(SAEnum(CategoryType), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    items: Mapped[list["TransactionItem"]] = relationship(back_populates="category")
    budget_limits: Mapped[list["BudgetCategoryLimit"]] = relationship(back_populates="category")


class BudgetConfig(Base):
    __tablename__ = "budget_configs"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_single_budget_config"),
        CheckConstraint("payday_anchor IS NULL OR (payday_anchor >= 1 AND payday_anchor <= 31)", name="ck_payday_anchor_range"),
        CheckConstraint(
            "(cycle_type = 'CALENDAR_MONTH' AND payday_anchor IS NULL) OR "
            "(cycle_type = 'PAYDAY' AND payday_anchor IS NOT NULL)",
            name="ck_budget_cycle_anchor",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    cycle_type: Mapped[BudgetCycleType] = mapped_column(SAEnum(BudgetCycleType), nullable=False)
    payday_anchor: Mapped[Optional[int]] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    periods: Mapped[list["BudgetPeriod"]] = relationship(back_populates="config")


class BudgetPeriod(Base):
    __tablename__ = "budget_periods"
    __table_args__ = (
        UniqueConstraint("budget_config_id", "start_date", name="uq_budget_period_start"),
        CheckConstraint("start_date <= end_date", name="ck_budget_period_dates"),
        CheckConstraint("overall_limit >= 0", name="ck_budget_overall_nonnegative"),
        Index("ix_budget_period_dates", "start_date", "end_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_config_id: Mapped[int] = mapped_column(ForeignKey("budget_configs.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    overall_limit: Mapped[int] = mapped_column(Integer, nullable=False)

    config: Mapped[BudgetConfig] = relationship(back_populates="periods")
    category_limits: Mapped[list["BudgetCategoryLimit"]] = relationship(
        back_populates="period", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="budget_period")


class BudgetCategoryLimit(Base):
    __tablename__ = "budget_category_limits"
    __table_args__ = (CheckConstraint("amount_limit >= 0", name="ck_category_limit_nonnegative"),)

    budget_period_id: Mapped[int] = mapped_column(ForeignKey("budget_periods.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), primary_key=True)
    amount_limit: Mapped[int] = mapped_column(Integer, nullable=False)

    period: Mapped[BudgetPeriod] = relationship(back_populates="category_limits")
    category: Mapped[Category] = relationship(back_populates="budget_limits")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "(tx_type = 'EXPENSE' AND budget_period_id IS NOT NULL) OR "
            "(tx_type != 'EXPENSE' AND budget_period_id IS NULL)",
            name="ck_transaction_budget_assignment",
        ),
        Index("ix_transaction_date", "tx_date"),
        Index("ix_transaction_budget_period", "budget_period_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tx_type: Mapped[TransactionType] = mapped_column(SAEnum(TransactionType), nullable=False)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    counterparty: Mapped[Optional[str]] = mapped_column(String(150))
    description: Mapped[Optional[str]] = mapped_column(String(500))
    budget_period_id: Mapped[Optional[int]] = mapped_column(ForeignKey("budget_periods.id"))

    budget_period: Mapped[Optional[BudgetPeriod]] = relationship(back_populates="transactions")
    items: Mapped[list["TransactionItem"]] = relationship(back_populates="transaction", cascade="all, delete-orphan")
    movements: Mapped[list["AccountMovement"]] = relationship(back_populates="transaction", cascade="all, delete-orphan")


class TransactionItem(Base):
    __tablename__ = "transaction_items"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_item_amount_positive"),
        Index("ix_item_transaction", "transaction_id"),
        Index("ix_item_category", "category_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    amount: Mapped[int] = mapped_column(Integer, nullable=False)

    transaction: Mapped[Transaction] = relationship(back_populates="items")
    category: Mapped[Category] = relationship(back_populates="items")


class AccountMovement(Base):
    __tablename__ = "account_movements"
    __table_args__ = (
        CheckConstraint("balance_delta != 0", name="ck_movement_nonzero"),
        Index("ix_movement_transaction", "transaction_id"),
        Index("ix_movement_account", "account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), nullable=False)
    role: Mapped[MovementRole] = mapped_column(SAEnum(MovementRole), nullable=False)
    balance_delta: Mapped[int] = mapped_column(Integer, nullable=False)

    transaction: Mapped[Transaction] = relationship(back_populates="movements")
    account: Mapped[Account] = relationship(back_populates="movements")
PY

cat > app/models/__init__.py <<'PY'
from app.models.domain import *  # noqa: F401,F403
PY
```

### Important domain convention

`balance_delta` is signed:

- Asset increases: positive.
- Asset decreases: negative.
- Liability outstanding increases: positive.
- Liability outstanding decreases: negative.

Therefore:

```text
current account balance = opening_balance + SUM(balance_delta)
```

`role` keeps semantic SOURCE/DESTINATION meaning; it is **not** used as the mathematical sign.

## Verification

```bash
python - <<'PY'
from app.db import Base
import app.models  # noqa
print(sorted(Base.metadata.tables.keys()))
assert len(Base.metadata.tables) == 8
print("G03 model metadata PASS")
PY
```

## PASS criteria

Eight tables appear and metadata assertion passes:

- accounts
- categories
- budget_configs
- budget_periods
- budget_category_limits
- transactions
- transaction_items
- account_movements

---

# G04 — Alembic Initial Migration + SQLite

## Objective

Create the physical SQLite schema through Alembic, not `Base.metadata.create_all()`.

## Commands

```bash
cd ~/pocket-ledger
source .venv/bin/activate
alembic init migrations
```

Edit `alembic.ini`:

```text
sqlalchemy.url = sqlite:///data/pocket_ledger.db
```

Replace the model-loading part of `migrations/env.py` so it imports the application metadata:

```python
from app.db import Base
import app.models  # noqa: F401

target_metadata = Base.metadata
```

Generate and inspect the migration:

```bash
alembic revision --autogenerate -m "initial schema v1.1"
```

**STOP and inspect the generated migration before executing it.** Confirm eight tables, FKs, indexes, unique constraints, and check constraints are represented.

Then apply:

```bash
alembic upgrade head
alembic current
```

## Verification

```bash
python - <<'PY'
from sqlalchemy import inspect
from app.db import engine

expected = {
    "accounts", "categories", "budget_configs", "budget_periods",
    "budget_category_limits", "transactions", "transaction_items",
    "account_movements", "alembic_version"
}
actual = set(inspect(engine).get_table_names())
print(sorted(actual))
assert expected <= actual
print("G04 migration PASS")
PY
```

### Development-only round-trip test

**Mutating:** this removes and recreates the development schema. Do this only before real data exists.

```bash
alembic downgrade base
alembic upgrade head
alembic current
```

## PASS criteria

- Migration applies with no error.
- Expected tables exist.
- Development downgrade/upgrade round-trip succeeds.

## Rollback

Before real data exists:

```bash
alembic downgrade base
```

After real data exists, do **not** casually downgrade. Restore a backup or create a forward migration.

---

# G05 — Seed Reference Data

## Objective

Create deterministic development accounts, categories, and budget configuration.

Create `app/seed.py`:

```bash
cat > app/seed.py <<'PY'
from datetime import date

from sqlalchemy import select

from app.db import SessionLocal
from app.models.domain import (
    Account, AccountKind, BudgetConfig, BudgetCycleType, Category, CategoryType
)


def run() -> None:
    with SessionLocal.begin() as db:
        if db.scalar(select(Account.id).limit(1)) is None:
            db.add_all([
                Account(name="Bank", kind=AccountKind.ASSET, subtype="BANK", opening_balance=10_000_000, opening_date=date(2026, 11, 1)),
                Account(name="Cash", kind=AccountKind.ASSET, subtype="CASH", opening_balance=500_000, opening_date=date(2026, 11, 1)),
                Account(name="Rent Fund", kind=AccountKind.ASSET, subtype="SAVINGS_FUND", is_reserved=True, opening_balance=0, opening_date=date(2026, 11, 1)),
                Account(name="Credit Card", kind=AccountKind.LIABILITY, subtype="CREDIT_CARD", opening_balance=0, opening_date=date(2026, 11, 1)),
                Account(name="Friend Debt", kind=AccountKind.LIABILITY, subtype="PERSONAL_DEBT", opening_balance=500_000, opening_date=date(2026, 11, 1)),
            ])

        if db.scalar(select(Category.id).limit(1)) is None:
            db.add_all([
                Category(name="Food", tx_type=CategoryType.EXPENSE),
                Category(name="Household", tx_type=CategoryType.EXPENSE),
                Category(name="Salary", tx_type=CategoryType.INCOME),
                Category(name="Freelance", tx_type=CategoryType.INCOME),
            ])

        if db.get(BudgetConfig, 1) is None:
            db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25))


if __name__ == "__main__":
    run()
    print("Seed complete")
PY

python -m app.seed
```

## Verification

```bash
python - <<'PY'
from sqlalchemy import func, select
from app.db import SessionLocal
from app.models.domain import Account, BudgetConfig, Category
with SessionLocal() as db:
    print("accounts:", db.scalar(select(func.count()).select_from(Account)))
    print("categories:", db.scalar(select(func.count()).select_from(Category)))
    print("budget config:", db.get(BudgetConfig, 1).cycle_type.value)
PY
```

## PASS criteria

- 5 development accounts.
- 4 development categories.
- PAYDAY configuration with anchor 25.
- Re-running `python -m app.seed` does not duplicate seed records.

---

# G06 — Transaction Service and Atomic Business Rules

## Objective

Implement the core write boundary for Expense, Income, and Transfer.

## Required service rules

### Expense

- At least one item.
- All categories must be active EXPENSE categories.
- At least one source movement.
- All accounts must be active.
- `sum(item.amount) == sum(payment allocated amount)`.
- Expense requires a Budget Period chosen by the user.
- Bank/Cash/E-Wallet expense decreases asset balance.
- Credit Card expense increases liability balance.

### Income

- At least one item.
- All categories must be active INCOME categories.
- Exactly one destination account in v1.
- `sum(items) == received amount`.
- No Budget Period assignment.

### Transfer

- No categories/items.
- Source != destination.
- Amount > 0.
- Exactly two movements in v1.
- Asset → Asset: source `-amount`, destination `+amount`.
- Asset → Liability repayment: asset `-amount`, liability `-amount`.
- No Budget Period assignment.

## Transaction boundary

Use one SQLAlchemy transaction per domain transaction:

```python
with SessionLocal.begin() as db:
    # 1. validate referenced entities
    # 2. create Transaction header
    # 3. create TransactionItem rows
    # 4. create AccountMovement rows
    # exception => entire unit of work rolls back
```

Do **not** commit the header, items, and movements separately.

## Automated test matrix

Create tests before wiring UI/API. Minimum cases:

```text
T01 Normal Expense
T02 Multi-item Expense
T03 Split Payment
T04 Expense via Credit Card
T05 Credit Card repayment
T06 Income
T07 Asset → Asset Transfer
T08 Asset → Liability Transfer
T09 Reserved Fund Transfer
T10 Opening Balance
T11 Wrong category rejected
T12 Inactive account rejected
T13 Inactive category rejected
T14 Item/payment mismatch rejected atomically
T15 Same-account Transfer rejected
T16 Zero/negative amount rejected
```

## Verification

```bash
pytest -q
```

## PASS criteria

- All transaction tests pass.
- Negative test cases leave no partial Transaction/Item/Movement rows.

---

# G07 — Budget Service

## Objective

Generate stable budget periods and keep Actual Date independent from Budget Cycle assignment.

## Payday algorithm

For a configured day 1–31:

1. Start date uses configured day in the start month.
2. If the day does not exist, use that month's final calendar day.
3. End date = next period start minus one day.
4. Salary arrival never moves the configured period boundary.

Example anchor `25`:

```text
25 Oct 2026 – 24 Nov 2026
25 Nov 2026 – 24 Dec 2026
25 Dec 2026 – 24 Jan 2027
```

Example anchor `31`:

```text
Feb 2027 start => 28 Feb 2027
```

## Required tests

```text
B01 Calendar Month period
B02 Payday anchor 25
B03 Payday anchor 29–31 short-month fallback
B04 Year boundary
B05 Actual salary 22 Nov does not move 25 Nov boundary
B06 Expense actual date 23 Nov can be assigned to 25 Nov–24 Dec cycle
B07 Income cannot receive budget_period_id
B08 Transfer cannot receive budget_period_id
B09 Category limit cannot be negative
B10 Overall limit cannot be negative
```

## Verification

```bash
pytest -q tests
```

## PASS criteria

All budgeting tests pass without changing locked cycle semantics.

---

# G08 — KPI Query Service

## Objective

Calculate KPIs from source transactions/movements rather than maintaining mutable KPI columns.

## Locked formulas

### Account balance

```text
opening_balance + SUM(account_movements.balance_delta)
```

### Net Worth

```text
SUM(current Asset balances) - SUM(current Liability outstanding balances)
```

### Spending

Sum Expense `transaction_items.amount` by **Actual Date** for the reporting period.

### Cashflow

Actual cash movement for the reporting period:

- Income into asset: positive cashflow.
- Normal expense paid from asset: negative cashflow.
- Credit Card purchase: zero cashflow at purchase time.
- Credit Card repayment from asset: negative cashflow.
- Asset → Asset internal transfer: excluded.

### Available Money

```text
SUM(current balances of active spendable assets where is_reserved = false)
```

Reserved assets remain part of Net Worth but do not count as Available Money.

## Worked validation scenario

Use automated tests to reproduce:

1. Salary → Bank.
2. Split expense Bank + Credit Card.
3. Bank → Rent Fund.
4. Bank → Credit Card repayment.

Verify each event affects Account Balance, Net Worth, Cashflow, Spending, and Available Money according to the locked rules.

## Verification

```bash
pytest -q
```

## PASS criteria

All KPI assertions pass, especially Credit Card purchase vs repayment and Asset → Asset exclusion from Cashflow.

---

# G09 — FastAPI Application Skeleton

## Objective

Expose the modular monolith through FastAPI while keeping business logic in services.

Create `app/main.py`:

```bash
cat > app/main.py <<'PY'
from fastapi import FastAPI

app = FastAPI(title="Pocket Ledger")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
PY
```

## Run locally

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

From a second shell:

```bash
curl -fsS http://127.0.0.1:8000/health
```

Expected:

```json
{"status":"ok"}
```

## Module boundaries

Keep routes thin:

```text
app/api/accounts.py
app/api/categories.py
app/api/transactions.py
app/api/budgets.py
app/api/dashboard.py
app/api/settings.py
```

Expected call direction:

```text
Route → Service → SQLAlchemy Session → SQLite
```

Routes must not duplicate transaction-validation rules.

## API test

```python
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
```

## Verification

```bash
pytest -q
curl -fsS http://127.0.0.1:8000/health
```

## PASS criteria

- Automated tests pass.
- Health endpoint returns HTTP 200.

---

# G10 — Server-rendered UI Integration

## Objective

Implement the approved UI as a single FastAPI application using Jinja2 + HTMX, without creating a separate SPA service.

## Screen sequence

Implement in this order:

1. Base layout/navigation.
2. Dashboard.
3. Add Transaction.
4. Transactions/History.
5. Budgeting.
6. Settings.

### Add Transaction behavior

Expense:

```text
Actual Date
Budget Cycle
Merchant
Paid From / Split Payment
1..N Items
Impact Preview
Save
```

Income:

```text
Actual Date
Received To
Source
1..N Items
Impact Preview
Save
```

Transfer:

```text
Actual Date
From Account
To Account
Amount
Impact Preview
Save
```

### Split Payment interaction

Show:

```text
Expense Total
Allocated
Remaining
```

Disable Save until Remaining = 0.

**Server-side validation remains authoritative.** HTMX/browser validation is UX only.

### Frontend dependency rule

Tailwind CSS is built ahead of runtime. Apache ECharts assets should be packaged locally for normal self-hosted operation rather than requiring public-CDN availability at runtime.

## Verification scenarios

Manual browser test:

```text
UI01 Add normal Expense
UI02 Add multi-item Expense
UI03 Add split Expense
UI04 Add Credit Card Expense
UI05 Add Income
UI06 Add Transfer
UI07 Assign Expense to a different configured Budget Cycle
UI08 Filter transaction history
UI09 Hide/restore category
UI10 Mark Asset account Reserved and verify Available Money changes while Net Worth does not
```

## PASS criteria

All primary flows can be completed from the browser and produce the same database/KPI results as service tests.

---

# G11 — Docker Packaging and Persistent SQLite

## Objective

Package the Finance Application as one container while persisting SQLite outside container lifecycle.

> **Prerequisite:** Docker Engine and Docker Compose plugin must already be available on the Raspberry Pi. Installation commands vary with Raspberry Pi OS/Debian release and should be verified against current Docker documentation before execution.

## Pre-check

```bash
docker --version
docker compose version
```

## `Dockerfile`

```dockerfile
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.lock.txt ./
RUN python -m pip install --no-cache-dir -r requirements.lock.txt

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

RUN mkdir -p /data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Container database path

Before building, make database URL configurable:

```python
import os
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'pocket_ledger.db'}")
```

## `compose.yaml`

```yaml
services:
  pocket-ledger:
    build: .
    restart: unless-stopped
    environment:
      DATABASE_URL: sqlite:////data/pocket_ledger.db
    volumes:
      - ./data:/data
    ports:
      - "127.0.0.1:8000:8000"
```

## Build and start

**Mutating:** builds images and starts a local container.

```bash
docker compose build
docker compose run --rm pocket-ledger alembic upgrade head
docker compose up -d
```

## Verification

```bash
docker compose ps
curl -fsS http://127.0.0.1:8000/health
ls -lh data/pocket_ledger.db
```

Restart persistence test:

```bash
docker compose restart
curl -fsS http://127.0.0.1:8000/health
```

Verify existing test data still exists after restart.

## PASS criteria

- Container becomes healthy/reachable.
- SQLite file is on host-mounted persistent storage.
- Restart does not erase data.

## Rollback

```bash
docker compose down
```

Do **not** use `docker compose down -v` as a normal rollback.

---

# G12 — Caddy Reverse Proxy

## Objective

Put a thin reverse proxy in front of Pocket Ledger while keeping the application bound to localhost.

> **Prerequisite:** install Caddy using the current official method for the Raspberry Pi OS/Debian version in use. Current installation details have not been externally verified in this runbook.

## Architecture

```text
LAN Browser → Caddy :80/:443 → 127.0.0.1:8000 → Pocket Ledger
```

For an initial trusted-LAN-only test, use a local hostname or Pi IP appropriate to the network. Do not expose the application to the public Internet as part of v1 validation.

Example Caddy reverse-proxy intent:

```caddyfile
http://pocket-ledger.local {
    reverse_proxy 127.0.0.1:8000
}
```

The exact hostname must resolve from the client before relying on this configuration. If `.local` resolution is unavailable, validate using a LAN DNS record or another locally resolvable name.

## Verification

```bash
curl -I http://127.0.0.1:8000/health
```

Then test the configured Caddy hostname from a LAN client browser and verify:

- Dashboard loads.
- Add Transaction works.
- HTMX requests succeed.
- Browser developer console contains no failed asset requests.

## PASS criteria

- Direct app remains available only locally on Pi at `127.0.0.1:8000`.
- LAN clients reach the application through Caddy.
- No need to expose Uvicorn port directly to LAN.

---

# G13 — Raspberry Pi Operational Validation, Backup and Recovery

## Objective

Prove Pocket Ledger survives normal restart/reboot and that SQLite can be backed up and restored.

## A. Application restart

```bash
docker compose restart
curl -fsS http://127.0.0.1:8002/health
```

Verify existing transaction count and balances remain unchanged.

## B. Raspberry Pi reboot test

**Mutating host state / disruptive:** reboot the Raspberry Pi only when no other workload will be impacted.

```bash
sudo reboot
```

After reconnecting:

```bash
cd ~/pocket-ledger
docker compose ps
curl -fsS http://127.0.0.1:8002/health
```

Expected: `restart: unless-stopped` returns application service after Docker starts.

Current Production access endpoints:

- Production database: `production-data/pocket_ledger.db`
- Direct backend diagnostic access: `http://127.0.0.1:8002`
- Normal LAN user access: `http://192.168.1.6`

Do not expose the direct backend to the LAN. LAN traffic must continue through Caddy on TCP 80.

## C. SQLite backup

Preferred consistent application-level procedure for v1 maintenance window:

1. Stop writes from the UI.
2. Back up using SQLite's backup mechanism or a safely quiesced database.
3. Store backups outside the live data directory.
4. Periodically test restore.

If the `sqlite3` CLI is installed, a backup can be created with:

```bash
mkdir -p ~/pocket-ledger-backups
sqlite3 ~/pocket-ledger/production-data/pocket_ledger.db ".backup '$HOME/pocket-ledger-backups/pocket_ledger_$(date +%Y%m%d_%H%M%S).db'"
ls -lh ~/pocket-ledger-backups
```

Do not treat an untested backup as recoverable.

## D. Restore drill

**Destructive if pointed at live data. Test against a separate restore file first.**

```bash
mkdir -p ~/pocket-ledger/restore-test
cp ~/pocket-ledger-backups/<BACKUP_FILE>.db ~/pocket-ledger/restore-test/pocket_ledger.db
```

Validate with Python without overwriting production:

```bash
python - <<'PY'
import sqlite3
p = "restore-test/pocket_ledger.db"
with sqlite3.connect(p) as con:
    result = con.execute("PRAGMA integrity_check").fetchone()[0]
    print("integrity_check:", result)
    assert result == "ok"
print("Restore test PASS")
PY
```

The restore-test database is isolated validation data only. Do not point the Production `DATABASE_URL` at `restore-test/pocket_ledger.db`.

## E. Final acceptance tests

Run representative end-to-end scenarios:

```text
E2E01 Salary Income → Bank
E2E02 Cash/Bank Expense
E2E03 Multi-item Expense
E2E04 Bank + Credit Card split payment
E2E05 Credit Card purchase
E2E06 Credit Card repayment
E2E07 Bank → Reserved Rent Fund
E2E08 Personal Debt repayment
E2E09 Early salary + next-cycle budget assignment
E2E10 Reboot and confirm all data/KPIs remain correct
E2E11 SQLite backup + integrity_check restore drill
```

## PASS criteria

- Application recovers after reboot.
- Persistent database remains intact.
- All locked transaction flows reconcile.
- KPI results remain consistent.
- Backup restore copy passes `PRAGMA integrity_check`.

---

# Final Production Readiness Gate

Before treating v1 as operational, all of the following must be PASS:

```text
[x] G01 Python environment
[x] G02 Project bootstrap/dependencies
[x] G03 SQLAlchemy models
[x] G04 Alembic/SQLite
[x] G05 Seed/reference data
[x] G06 Transaction service/tests
[x] G07 Budget service/tests
[x] G08 KPI queries/tests
[x] G09 FastAPI skeleton/API tests
[x] G10 Jinja2/HTMX UI flows
[x] G11 Docker + persistence
[x] G12 Caddy reverse proxy
[x] G13 Raspberry Pi reboot + backup/restore
```

## Definition of Done v1

Pocket Ledger v1 is done when:

1. Expense, Income, and Transfer flows are usable from the browser.
2. Credit Card and Personal Debt behavior reconcile without double-counting Spending.
3. Reserved funds affect Available Money but remain in Net Worth.
4. Budget Cycle assignment stays independent of Actual Date.
5. Net Worth, Cashflow, Spending, and Available Money match automated tests.
6. All database writes are atomic.
7. Alembic controls schema evolution.
8. SQLite persists across container and Pi restarts.
9. Application is accessed through Caddy rather than exposing Uvicorn directly to the LAN.
10. A backup has been restored to a separate file and passed integrity validation.

---

# Troubleshooting Decision Tree

## Python/package problem

```bash
which python
python --version
python -m pip --version
uname -m
cat /etc/os-release
```

Confirm `.venv` is active before changing system Python.

## Migration problem

```bash
alembic current
alembic heads
alembic history
```

Do not manually patch the live SQLite schema to make Alembic “look correct.” Fix the migration chain.

## Database problem

Read-only inspection:

```bash
python - <<'PY'
import sqlite3
p = "data/pocket_ledger.db"
with sqlite3.connect(p) as con:
    print(con.execute("PRAGMA integrity_check").fetchone())
PY
```

If integrity is not `ok`, stop writes and recover from a verified backup before continuing.

## API problem

```bash
curl -v http://127.0.0.1:8000/health
docker compose logs --tail=100 pocket-ledger
```

Interpretation:

- Direct health fails → application/container issue.
- Direct health passes but Caddy URL fails → proxy/DNS issue.
- Page loads but HTMX action fails → inspect FastAPI response and browser network request.

## Data mismatch problem

Do not “fix” dashboard values directly. Reconcile in this order:

```text
Transaction header
→ Transaction items
→ Account movements
→ Account current balance
→ KPI query
→ UI display
```

The database transaction/movement data is the source, not the rendered dashboard number.

---

# Assumptions and Open Items

- **ASSUMPTION:** Raspberry Pi OS is a currently supported 64-bit release and Docker will run as ARM64.
- **ASSUMPTION:** Pocket Ledger remains single-user and IDR-first for v1.
- **ASSUMPTION:** LAN access is trusted; public Internet exposure is out of scope.
- **OPEN ITEM:** Current package versions/ARM64 compatibility need verification on the actual Pi before turning `requirements.lock.txt` into a curated project dependency manifest.
- **OPEN ITEM:** Exact Caddy installation and service-management commands must be verified against the Raspberry Pi OS/Debian release in use.
- **OPEN ITEM:** Authentication is not part of the locked v1 summary. Do not expose Pocket Ledger outside the trusted LAN until an explicit access-control decision is made.
- **OUT OF SCOPE:** Product/domain decisions already locked are not reopened unless a gate exposes a blocking inconsistency.

# Recommended execution

Run **G02 → G04 first**. That gives the first meaningful engineering checkpoint: a reproducible dependency set, SQLAlchemy v1.1 model, and Alembic-managed physical SQLite schema. Then execute G05–G08 to prove domain correctness before investing in UI and deployment.

---

# G10 Enhancement Record — Planning UX, Savings Goals and Final Stabilization

**Version update:** v1.1  
**Date:** 17 Nov 2026  
**Change type:** Additive implementation guidance; existing Domain Core transaction semantics remain locked.  
**Source of truth:** This runbook v1.1 supersedes v1.0 for implementation sequencing while retaining the v1.0 baseline.

## Change log

| Version | Date | Summary |
|---|---|---|
| v1.0 | 17 Nov 2026 | Initial G01-G13 implementation runbook. |
| v1.1 | 17 Nov 2026 | Adds locked G10.x decisions: default categories, unified Budget Cycle planning, long-term Savings Goals, lifecycle/delete behavior, responsive UI requirements, edit planning, HTTP 500 stabilization and final validation checklist. |

## Locked domain decisions added after v1.0

### Category master is the single source of truth

The backend `Category` master is shared by Settings, Add Transaction and Spending Plan. Do not create a separate Budget Category master.

Default idempotent master categories:

**INCOME**
- Salary

**EXPENSE**
- Core Living — Rent, WiFi, Electric, Gas, Water, IPL
- Food — Breakfast, Lunch, Dinner, Water
- Groceries — Daily, Monthly
- Transport — Gasoline, Grab/Gojek, Parking, Toll
- Lifestyle — Subscription, Hobby, Hanging Out
- Obligation — Tax, Administration, Debt
- Health — Doctor, Medicine, Vitamin
- Financial Allocation — finance-related expense only; transfers to Reserved Assets are not Expense
- Future / Sinking Fund — Annual Tax, Vehicle Maintenance
- Baby Needs — Diapers, Milk, Vaccine
- Charity — Donation, Infaq, Sodaqoh, Parents

Category guidance is helper text, not a subcategory hierarchy in v1.

Lifecycle:
- New Category defaults Active.
- Referenced Category: hard delete blocked; deactivate instead.
- Unreferenced Category: delete allowed.
- Inactive Category remains valid for history but cannot be used by new transactions or new/current planning.

### Account lifecycle

- Account creation supports Name, Kind, Subtype, Opening Balance/Outstanding Balance, Opening Date and Reserved for Asset only.
- Referenced Account cannot be hard deleted.
- Account referenced by a Savings Goal cannot be hard deleted.
- Historical accounts are deactivated rather than deleted.
- Reserved is valid only for Assets.

### Savings Goal is long-term

A Savings Goal is a long-term destination and is not owned by one Budget Period.

Goal master:
- Name
- Linked Reserved Asset Account
- Target Amount
- Optional Target Date
- Active/completed lifecycle

A Goal can have zero or one allocation for each Budget Period through `savings_goal_allocations`.

Examples:
- Nov cycle: Tabungan Anak planned Rp500,000
- Dec cycle: Tabungan Anak planned Rp750,000
- Jan cycle: Tabungan Anak planned Rp0

`Planned This Cycle` is not required when the Goal master is created. It belongs to Budget Cycle planning.

### Savings accounting semantics

Actual saving happens only through a qualifying internal `TRANSFER` into the linked Reserved Asset.

- Internal saving Transfer does not increase Spending.
- Internal Asset-to-Asset saving Transfer does not change Net Worth.
- Internal saving Transfer does not count as external Cashflow.
- Transfer from a spendable Asset to a Reserved Asset reduces Available Money.

Direct Income may still be received into a Reserved Asset.

Distinction:
- `Current Saved` / Goal Progress = complete current balance of linked Reserved Asset, including opening balance and all movements.
- `Actual This Cycle` = qualifying inbound internal Transfers during the Budget Period only.
- Direct Income into the Reserved Asset increases Current Saved, but not Savings Plan Actual This Cycle.

Do not restrict Income destinations to implement Savings Goals.

### Unified Budget Cycle experience

Frontend presents one planning flow per Budget Period, while backend preserves separate Expense and Savings semantics.

For one Budget Cycle:

**Planning Summary**
- Planned Spending = sum of Expense Category plans.
- Planned Saving = sum of Savings Goal allocations.
- Total Planned = Planned Spending + Planned Saving.

No manually-entered Overall Budget is required. Totals are derived and must not be redundantly persisted.

**Spending Plan**
- Uses active EXPENSE Categories from the Category master.
- Per Category: Planned, Actual Spent, Remaining.
- Actual Spent comes from Expense transaction items assigned to that Budget Period.
- Remaining = Planned - Actual Spent.

**Savings Plan**
- Uses active Savings Goals.
- Per Goal: Planned This Cycle, Actual This Cycle, Remaining This Cycle, Current Saved, Target, Progress.
- Goal continues across Budget Periods.

A plan is a plan; a transaction is actual financial evidence. Planning must never auto-create Expense or Transfer transactions.

### Payday Budget Cycle

Payday mode remains a configured boundary. Example: anchor 25 produces 25 Nov–24 Dec.

If the selected anchor does not exist in a month, use the final calendar day of that month. Early salary arrival never moves the configured cycle automatically.

UI provides a compact hover/tap information control rather than permanent explanatory text.

### Edit Planning

The selected/current Budget Period must be editable without creating a duplicate Budget Period.

Editable:
- Expense Category planned amount.
- Savings Goal allocation for the selected period.

Editing planning must never modify:
- Transaction headers
- Transaction Items
- Account Movements
- Account balances
- Actual Spent
- Actual Saving
- KPI history

If Actual exceeds revised Planned, allow the edit and show a negative remaining/over-plan state.

Example:
- Food Planned before: Rp500,000
- Actual: Rp400,000
- Planned after edit: Rp300,000
- Remaining: -Rp100,000
- UI: `Over plan by Rp100,000`

Do not silently clamp remaining to zero.

### Budget Period lifecycle

- Unused period: delete allowed.
- Period referenced by Expense, Savings allocation or retained history: hard delete blocked.
- Historical periods remain available for reporting.
- History uses the same mental model: Total Planned, Planned/Actual Spending, Planned/Actual Saving and lifecycle state.

### Responsive UI requirement

Target minimum validation viewport: 390x844.

Required:
- no horizontal page scrolling;
- no overlapping/clipped inputs;
- Settings Account/Category actions remain usable;
- Spending/Savings cards stack cleanly;
- Budget Period history renders as cards on narrow screens;
- no `overflow-x: hidden` workaround for structurally broken layout.

Existing entity actions use compact local SVG icon controls for Save/Delete with accessible `aria-label` and `title`. Conditional-delete behavior remains server-enforced.

### Lightweight runtime guardrail

Keep runtime architecture lightweight:

`Browser -> FastAPI -> SQLAlchemy -> SQLite`

Do not introduce Redis, Celery, PostgreSQL, background workers, additional runtime services or speculative caching for v1.

Review and fix only demonstrated issues such as:
- obvious N+1 queries;
- duplicate allocation queries/writes;
- redundant/nested database sessions;
- unbounded Budget Period history loading;
- redundant persisted derived totals;
- duplicate allocation rows.

Do not prematurely optimize working code.

---

# G10.6 — Final Planning Edit + Pre-Deployment Stabilization

## Objective

Close application-layer functionality before deployment by implementing edit planning, proving Savings Goal multi-cycle behavior, removing the redundant cycle-value requirement from Goal creation, resolving any live `/budgeting` HTTP 500 against the current development database, and completing full regression/LAN validation.

## Normal access policy

Normal LAN validation/access:

```text
http://192.168.1.6:8001
```

Application listener:

```text
0.0.0.0:8001
```

`127.0.0.1:8001` is for Raspberry Pi local diagnostic/testing only. Keep any existing service on port 8000 untouched.

## Required implementation

### Goal setup

Goal creation does not ask for `Planned This Cycle`.

Goal setup contains:
- Name
- Linked Reserved Asset
- Target Amount
- Optional Target Date

Cycle allocation is edited in Budget Cycle Planning.

### Budget Cycle planning

For the selected period allow edits to:
- planned Expense amount per active Expense Category;
- planned Savings amount per active Savings Goal.

Use/update the existing allocation record for the period. Do not create duplicate Periods or duplicate allocations.

Recalculate derived values:
- Planned Spending
- Planned Saving
- Total Planned
- Actual Spending
- Actual Saving
- Remaining / Over plan

### `/budgeting` stabilization

Reproduce `/budgeting` using the current development SQLite database before fixing it.

Capture the actual server traceback. Fix the root cause rather than masking exceptions or injecting fake/default financial values.

Verify after repair:

```text
GET http://127.0.0.1:8001/budgeting -> HTTP 200  [diagnostic]
GET http://192.168.1.6:8001/budgeting -> HTTP 200 [LAN acceptance]
```

Exercise at least:
- empty/new Budget Period;
- existing Budget Period;
- Payday cycle;
- Spending Plans present/absent;
- Savings Goals present/absent;
- historical periods;
- Reserved Assets present/absent;
- direct Income into Reserved Asset.

## G10.6 validation checklist

GitHub Copilot must report every checklist item as `PASS`, `FAIL`, or `NOT APPLICABLE` with evidence. G11 is blocked while any required item is not PASS.

### A. Savings Goal master and multi-cycle behavior

- [ ] Goal creation requires Name, linked Reserved Asset and Target Amount; Target Date is optional.
- [ ] Goal creation no longer requires `Planned This Cycle`.
- [ ] Goal can only link to an active Reserved Asset account.
- [ ] Goal persists when moving between Budget Periods.
- [ ] Same Goal can have allocation Rp500,000 in period A and Rp750,000 in period B.
- [ ] Same Goal can have zero/no allocation in period C without deleting/deactivating the Goal.
- [ ] Maximum one allocation exists for a Goal per Budget Period.
- [ ] Direct Income to Reserved Asset increases Current Saved/Progress but does not increase Actual This Cycle.
- [ ] Qualifying internal Transfer to Reserved Asset increases Actual This Cycle.

### B. Category and Spending Plan

- [ ] Backend Category table remains the single source for Settings, Add Transaction and Spending Plan.
- [ ] Default Category seed is idempotent and does not duplicate `(name, type)`.
- [ ] New active EXPENSE Category appears in Add Transaction.
- [ ] Same new active EXPENSE Category appears in Spending Plan.
- [ ] Deactivated Category disappears from new-entry/planning choices.
- [ ] Historical transaction references survive Category deactivation.
- [ ] Planned Spending equals the sum of Expense Category plans.
- [ ] Actual Spent is derived from Expense items assigned to the selected Budget Period.

### C. Unified Budget Cycle calculations

- [ ] Planned Saving equals sum of Savings Goal allocations for selected period.
- [ ] Total Planned = Planned Spending + Planned Saving.
- [ ] Derived Total Planned is not independently persisted as mutable state.
- [ ] Spending Remaining = Planned Spending item/category minus Actual Spent as applicable.
- [ ] Savings Remaining This Cycle = Planned This Cycle minus Actual This Cycle.
- [ ] Internal saving Transfer does not add Spending.
- [ ] Internal saving Transfer does not change Net Worth.
- [ ] Internal saving Transfer does not count as external Cashflow.
- [ ] Spendable Asset -> Reserved Asset reduces Available Money.

### D. Edit Planning

- [ ] Current/selected period Expense plans can be edited.
- [ ] Current/selected period Savings allocations can be edited.
- [ ] Edit updates existing allocation instead of creating a duplicate.
- [ ] Editing does not create another Budget Period.
- [ ] Planned Spending recalculates after edit.
- [ ] Planned Saving recalculates after edit.
- [ ] Total Planned recalculates after edit.
- [ ] Expense transactions remain unchanged after edit.
- [ ] Transfers remain unchanged after edit.
- [ ] Account Movements remain unchanged after edit.
- [ ] Account balances remain unchanged after edit.
- [ ] Actual Spent remains unchanged after edit.
- [ ] Actual Saving remains unchanged after edit.
- [ ] Planned < Actual is accepted.
- [ ] Planned < Actual displays negative Remaining / `Over plan by RpX` instead of clamping to zero.
- [ ] Editing current period does not modify historical periods.

### E. Budget Period lifecycle

- [ ] Unused period can be deleted.
- [ ] Referenced period cannot be hard deleted.
- [ ] Historical period remains readable.
- [ ] History shows Total Planned.
- [ ] History shows Planned vs Actual Spending.
- [ ] History shows Planned vs Actual Saving.

### F. HTTP 500 and route stability

- [ ] Existing `/budgeting` HTTP 500 is reproduced against current development DB before repair, if still reproducible.
- [ ] Actual traceback/root cause is recorded.
- [ ] Root cause is fixed without changing locked accounting semantics.
- [ ] `/budgeting` returns HTTP 200 against current development DB after repair.
- [ ] `/health` succeeds.
- [ ] Dashboard route succeeds.
- [ ] Settings route succeeds.
- [ ] Add Transaction route succeeds.
- [ ] History route succeeds.
- [ ] Budgeting route succeeds with no Savings Goals.
- [ ] Budgeting route succeeds with Savings Goals.
- [ ] Budgeting route succeeds with historical periods.
- [ ] Write flows for Account, Category, Expense, Income, Transfer, Spending Plan and Savings allocation have at least one passing functional/integration test.

### G. LAN and responsive validation

- [ ] Uvicorn listens on `0.0.0.0:8001`.
- [ ] `http://192.168.1.6:8001` is reachable on trusted LAN.
- [ ] `http://192.168.1.6:8001/budgeting` returns successfully.
- [ ] `127.0.0.1` is used only as local diagnostic/testing access.
- [ ] Settings at 390x844 has no horizontal page scrollbar.
- [ ] Budgeting at 390x844 has no horizontal page scrollbar.
- [ ] No input fields overlap or clip at 390x844.
- [ ] Account/Category action icons remain usable at 390x844.
- [ ] Budget Period history card fits at 390x844.
- [ ] Savings Goal/Planning controls fit at 390x844.

### H. Lightweight implementation and regression

- [ ] Runtime remains Browser -> FastAPI -> SQLAlchemy -> SQLite.
- [ ] No Redis/Celery/PostgreSQL/background worker introduced.
- [ ] No redundant persisted Total Planned/KPI aggregate introduced.
- [ ] No duplicate allocation write path exists.
- [ ] No obvious N+1 Category/Goal query loop remains on Budgeting page.
- [ ] Budget Period history query is bounded/sensible for v1.
- [ ] No redundant nested DB sessions were introduced by G10.6.
- [ ] Full pytest suite completes.
- [ ] Full pytest has 0 failed tests.
- [ ] Existing Starlette/httpx TestClient deprecation warning, if still present, is recorded as technical debt and is not treated as functional proof of failure.
- [ ] Alembic remains on Schema v1.2; no Schema v1.3 is introduced for planned dates.
- [ ] No locked Expense, Income, Transfer, Credit Card or KPI semantics changed.

## Required G10.6 completion report

```text
G10.6: PASS | FAIL

HTTP 500
- Reproduced: yes/no
- Root cause:
- Fix:
- Current development DB /budgeting: HTTP ___

Savings Goal multi-cycle
- Period A:
- Period B:
- Zero/no-allocation period:
- Current Saved test:
- Actual This Cycle test:

Edit Planning
- Expense plan before/after:
- Savings plan before/after:
- Actual values before/after:
- Duplicate allocation rows: 0 expected
- Historical period changed: no expected
- Over-plan scenario:

Regression
- pytest: ___ passed / ___ failed / ___ warnings
- Schema: v1.2 unchanged yes/no
- Domain semantics changed: no expected

Runtime/lightweight review
- N+1 issue found/fixed:
- Redundant DB session found/fixed:
- Unbounded history issue found/fixed:
- New runtime service added: no expected

LAN/mobile
- Listener:
- 192.168.1.6:8001 reachable: yes/no
- Settings 390x844 overflow: PASS/FAIL
- Budgeting 390x844 overflow: PASS/FAIL
```

## G10.6 exit criteria

G10.6 can be marked PASS only when every required checklist item is PASS and the full regression suite has zero failures.

After G10.6 PASS, stop feature development and execute manual Functional Acceptance Testing through `http://192.168.1.6:8001` before G11.

---

# Manual Functional Acceptance Gate before G11

Use normal LAN access, not loopback.

## FAT checklist

### FAT-01 Configuration
- [ ] Default master Categories are present once only.
- [ ] Create one custom EXPENSE Category, e.g. `Education`.
- [ ] Verify the custom Category appears in Add Transaction and Spending Plan.
- [ ] Create/verify spendable Asset account.
- [ ] Create/verify Reserved Asset accounts for `Tabungan Anak` and `Dana Darurat`.

### FAT-02 Budget Cycle
- [ ] Configure Payday anchor 25.
- [ ] Verify displayed boundary, e.g. 25 Nov–24 Dec.
- [ ] Verify Payday info control is understandable on hover/tap.

### FAT-03 Planning
- [ ] Baby Needs planned = Rp100,000.
- [ ] Food planned = Rp500,000.
- [ ] Tabungan Anak saving allocation = Rp500,000.
- [ ] Planned Spending = Rp600,000.
- [ ] Planned Saving = Rp500,000.
- [ ] Total Planned = Rp1,100,000.

### FAT-04 Actual transactions
- [ ] Record Salary Income to Bank.
- [ ] Record Food/Baby Needs Expense.
- [ ] Record a Credit Card Expense.
- [ ] Transfer Bank -> Tabungan Anak.
- [ ] Transfer Bank -> Dana Darurat if included in the selected plan.
- [ ] Record Credit Card repayment.

### FAT-05 Reconciliation
- [ ] History reflects every transaction once.
- [ ] Spending Plan Actual matches Expense items for selected Budget Period.
- [ ] Savings Actual This Cycle matches qualifying Transfers only.
- [ ] Savings Current Saved matches linked Reserved Asset balance.
- [ ] Direct Income to Reserved Asset, if tested, increases Current Saved but not Actual This Cycle.
- [ ] Net Worth reconciles.
- [ ] Cashflow reconciles.
- [ ] Spending reconciles without double-counting Credit Card repayment.
- [ ] Available Money excludes Reserved Assets.

### FAT-06 Edit Planning
- [ ] Edit Food planned amount after Actual Spending exists.
- [ ] Verify Actual does not change.
- [ ] Reduce Planned below Actual.
- [ ] Verify `Over plan by RpX` is shown.
- [ ] Edit Tabungan Anak cycle allocation.
- [ ] Verify Goal target/current balance does not change because of the planning edit.

### FAT-07 Lifecycle/history
- [ ] Deactivate custom Category.
- [ ] Verify it disappears from new Expense/planning choices.
- [ ] Verify historical reference remains.
- [ ] Verify referenced Budget Period cannot be hard deleted.
- [ ] Verify unused Budget Period can be deleted if one exists.

### FAT-08 Mobile
- [ ] Open Settings at mobile-size viewport / phone.
- [ ] Open Budgeting at mobile-size viewport / phone.
- [ ] No horizontal page scrolling.
- [ ] Forms, planning values and action icons are usable.

## Manual FAT exit criteria

All required FAT items PASS and financial reconciliation is correct. Then mark Functional v1 LOCKED and proceed to G11 Docker, G12 Caddy and G13 operational validation.

---

# Updated implementation status

```text
G01  Python Environment                         PASS
G02  Project Bootstrap                          PASS
G03  SQLAlchemy Models v1.1                     PASS
G04  Alembic + SQLite                           PASS
G05  Seed                                       PASS
G06  Transaction Domain                         PASS
G07  Budget Domain                              PASS
G08  KPI Domain                                 PASS
Domain Reconciliation                           PASS
G09  FastAPI                                    PASS
G10  UI                                         PASS
G10.1 Category/LAN completion                   PASS
G10.2 Savings/Planning enhancement              PASS
G10.3 UI polish                                 PASS
G10.4 Responsive/Planning refinement            PASS
G10.5 Budget Cycle UX consolidation             PASS
G10.6 Planning Edit + Stabilization              NEXT / MUST PASS
Manual Functional Acceptance                    BLOCKED BY G10.6
G11 Docker                                      BLOCKED
G12 Caddy                                       BLOCKED
G13 Operational validation                      BLOCKED
```

## Recommendation after this update

Do not add more v1 features. Execute G10.6, complete the manual FAT through the Raspberry Pi LAN IP, lock Functional v1, then move to deployment and operations.

---

# G10.7 Closure, LAN Gate and Manual FAT

**Version update:** v1.2  
**Date:** 17 Nov 2026  
**Status:** G10.7 implementation verified; release remains blocked by independent LAN validation and Manual FAT.  

## Change Log

| Version | Date | Change Summary |
|---|---|---|
| v1.0 | 17 Nov 2026 | Initial G01-G13 runbook. |
| v1.1 | 17 Nov 2026 | G10.x planning, Savings Goals, lifecycle, responsive UX, stabilization and FAT framework. |
| v1.2 | 17 Nov 2026 | Consolidates final G10.7 flow, flexible multi-cycle Payday planning, Copy Previous Plan, Settings simplification, Savings Account reservation behavior, G10.6.2 read-safety baseline, LAN Gate and executable Manual FAT. |

## Locked G10.7 System Enhancements

### 1. Settings simplification

**Accounts**
- Creation remains through `Add Account`.
- Existing row shows Name, Subtype, Active status and conditional Delete.
- No separate Save/Edit icon is required for Active state; Active changes save through the existing explicit write action.
- Manual `Reserved` checkbox is hidden from normal UX.
- `Account.is_reserved` remains in Schema v1.2 as a backend implementation detail.
- Referenced Accounts and Savings-linked Accounts cannot be hard deleted.

**Categories**
- Creation remains through `Add Category`.
- Existing row shows Name, Type, Visible status and conditional Delete.
- No separate Save/Edit icon is required for Visible state.
- Backend Category master remains the single source used by Add Transaction and Spending Plan.
- Referenced Categories are deactivated rather than hard deleted.

### 2. Savings Account behavior

Savings Goal is the user-facing concept. `is_reserved` is an implementation detail.

When an active Savings Goal links to an eligible Asset account, that account is treated as a Savings Account/non-spendable Asset:
- still included in Net Worth;
- excluded from Available Money;
- remains an Asset;
- no Transaction or AccountMovement is created merely by classification.

Liabilities cannot be Savings Accounts.

Goal deactivation must not silently release the account back into Available Money. A future explicit reclassification workflow may be added separately; it is not part of v1.

### 3. Flexible Payday multi-cycle planning

Payday Anchor defines new cycle boundaries but does not force a fixed number of future cycles.

UI provides:

```text
Budget Cycles
25 Nov – 24 Dec     CURRENT
25 Dec – 24 Jan     UPCOMING

[ + Add Next Cycle ]
```

Each `Add Next Cycle` action creates exactly one new Budget Period through POST.

The user may plan one, two, three or more cycles by explicitly adding them. GET requests never generate future periods.

Changing Payday Anchor does not rewrite existing period boundaries. Newly created periods use the configuration applicable when they are created. Short-month fallback remains final calendar day when the selected anchor does not exist.

### 4. Copy Previous Plan

When creating the next cycle:

```text
Start with:
(*) Copy previous plan
( ) Start empty
```

Copy Previous copies only planning:
- Expense Category planned amounts;
- Savings Goal planned allocations.

It never copies:
- Transactions;
- TransactionItems;
- Income/Expense actuals;
- Transfers;
- AccountMovements;
- balances;
- Actual Spending;
- Actual Saving;
- KPI values;
- Savings Goal Current Saved.

The copied cycle is independently editable and changes never alter the previous cycle.

### 5. Budgeting UX

Budgeting follows the compact visual language of Settings.

Selected cycle hierarchy:

```text
Budget Cycle + Payday information
Planning Summary
  Planned Spending
  Planned Saving
  Total Planned
Spending Plan
Savings Plan
Budget Cycle List / History
```

Planning values use visible `Rp` textboxes. Actual/Remaining values are informational.

`Total Planned = Planned Spending + Planned Saving` and remains derived, not separately persisted.

Savings Goal master remains long-term. Cycle-specific Savings allocation is presented inside the Budget Cycle rather than Goal creation.

### 6. Read-safety baseline

G10.6.2 established the following locked behavior:
- GET requests are mutation-free;
- `/budgeting` no longer creates Budget Periods;
- missing/current periods are created only through explicit POST;
- Dashboard values are derived and traceable to opening balances, transactions and movements;
- runtime remains `Browser -> FastAPI -> SQLAlchemy -> SQLite`;
- Schema remains v1.2.

Regression baseline after G10.7 implementation: **90 tests passed, 0 failed**. Existing TestClient deprecation warning is recorded as technical debt.

## Development Data Provenance Note — DEV-DATA-01

Current development SQLite differs logically from the protected pre-G10.6.2 backup for some Budget Period and Category rows. Current GET/read operations have been proven mutation-free through repeated requests, database integrity is healthy, and no authenticated provenance explains all earlier row changes.

Treatment:
- `PRESERVE / REVIEW`;
- do not automatically restore backup rows;
- do not recreate historical IDs;
- do not reseed the live development database to hide the discrepancy;
- do not use this development database as the acceptance dataset.

This is accepted development-data technical debt, not evidence that current read paths are corrupt.

---

# Gate A — Independent Trusted-LAN Validation

## Objective

Prove Pocket Ledger is reachable and usable from a different trusted-LAN client, not only from the Raspberry Pi itself.

**Server listener:** `0.0.0.0:8002`  
**Validated URL:** `http://192.168.1.6:8002`  
**Loopback:** diagnostic only.

## Checklist

- [x] A separate client on the same trusted LAN as the Raspberry Pi was used.
- [x] `http://192.168.1.6:8002/` renders Dashboard.
- [x] Add Transaction renders.
- [x] History renders.
- [x] Budgeting renders.
- [x] Settings renders.
- [x] Refreshing Budgeting succeeds.
- [x] `Add Next Cycle` control opens.
- [x] No blocking browser/network error reported.

## Evidence record

```text
LAN-GATE: PASS
Evidence source: USER-PROVIDED MANUAL VALIDATION — not automated
Client device: Separate trusted-LAN client (device details not provided)
Server: 192.168.1.6:8002 (user-provided manual validation)
Dashboard: PASS — user-provided manual evidence
Add Transaction: PASS — user-provided manual evidence
History: PASS — user-provided manual evidence
Budgeting: PASS — user-provided manual evidence
Settings: PASS — user-provided manual evidence
Budgeting refresh: PASS — user-provided manual evidence
Add Next Cycle UI: PASS — user-provided manual evidence
Notes: Latest overall Gate A PASS was user-provided from a separate LAN client against 8002. No automated evidence is claimed. Earlier route-by-route results were also user-provided; local smoke checks are diagnostic only.
```

LAN-GATE is PASS based on user-provided manual evidence. G11 remains blocked until MANUAL-FAT = PASS.

---

# Gate B — Manual Functional Acceptance Test (FAT)

## Objective

Validate Pocket Ledger v1 through the actual browser workflow using deterministic acceptance data, while protecting development data.

## FAT database isolation

Do not overwrite `data/pocket_ledger.db`.

Use a dedicated acceptance database, for example:

```text
data/pocket_ledger_fat.db
```

Requirements:
- explicit acceptance `DATABASE_URL`;
- Schema v1.2 migration applied to the FAT DB;
- production/development DB preserved;
- record FAT database path before test;
- FAT data may be reset only because it is explicitly designated acceptance/test data.

### FAT database preparation evidence — 17 Nov 2026

```text
FAT database: /home/raspi/pocket-ledger/data/pocket_ledger_fat.db
Explicit FAT DATABASE_URL: sqlite:////home/raspi/pocket-ledger/data/pocket_ledger_fat.db
Preparation: PASS — created only because the designated FAT database did not exist
Schema revision: b68d07c2727a (Schema v1.2)
Tables: 11 including alembic_version
FAT application row counts: accounts=0; categories=0; budget_configs=0; budget_periods=0; budget_category_limits=0; transactions=0; transaction_items=0; account_movements=0; savings_goals=0; savings_goal_allocations=0
SQLite integrity_check: ok
FAT database size: 110592 bytes
Development database SHA-256 before FAT: 35870427740c5baf8f1441dcd3f0946dbb6fd058d0d269c10112c698b3d9d9e7
Development database SHA-256 after FAT preparation and read-only readiness checks: 35870427740c5baf8f1441dcd3f0946dbb6fd058d0d269c10112c698b3d9d9e7 (unchanged)
FAT runtime binding: PASS — FastAPI dependency override resolved to /home/raspi/pocket-ledger/data/pocket_ledger_fat.db and queried revision b68d07c2727a in the running process
FAT listener: 0.0.0.0:8002 (PID 163639); development listener 0.0.0.0:8001 was not touched
Read-only readiness: PASS — GET /, /health, /transactions/new, /transactions, /budgeting and /settings returned HTTP 200; both DB hashes remained unchanged
FAT pre-entry baseline (read-only, 2026-11-17): all 10 application tables contained 0 rows; revision b68d07c2727a; integrity_check=ok
FAT-01 after user's manual UI setup: 6 semantic Accounts; 3 semantic Categories; 0 Transactions; 0 TransactionItems; 0 AccountMovements
FAT-01 final audit: semantic configuration PASS; Dashboard reconciliation PASS; integrity_check=ok; foreign_key_check empty
FAT workflow: IN PROGRESS — user-entered FAT-02 plan audited; target amounts do not match (see FAT-02 Actual Evidence). No acceptance values were seeded by the assistant.
FAT URL for manual FAT: http://192.168.1.6:8002
```

The preparation lines record runtime isolation. FAT-01 PASS is established separately by the read-only semantic audit below; local readiness requests are not used as manual Gate A evidence.

## FAT-01 — Configuration

**Status:** PASS — read-only audit confirms semantic account/category identity and financial reconciliation. Display names below are representative, user-configurable labels; exact names/casing are not acceptance invariants unless a domain rule explicitly requires them.

Create/verify:

**Accounts**
- Representative Bank — Asset/Bank — opening Rp10,000,000
- Representative Cash — Asset/Cash — opening Rp500,000
- Representative Credit Card — Liability/Credit Card — opening Rp0
- Representative Personal Debt — Liability/Personal Debt — opening Rp500,000
- Representative Tabungan Anak — Asset/Savings Fund — opening Rp0
- Representative Dana Darurat — Asset/Savings Fund — opening Rp0

**Categories**
- Representative Salary — INCOME
- Representative Food — EXPENSE
- Representative Baby Needs — EXPENSE

Account and Category names are user-configurable, case-sensitive display labels. Acceptance checks semantic identity (Kind/Type, Subtype, opening values/date, ledger side effects, and reconciliation), not exact display strings.

Acceptance:
- [ ] Account Add works.
- [ ] Category Add works.
- [ ] Active/Visible behavior works.
- [ ] Conditional Delete does not break referenced history.
- [ ] No manual Reserved checkbox is required in normal flow.

### FAT-01 Actual Evidence — 17 Nov 2026

```text
Evidence source: User-performed UI setup; database audit performed read-only. Names are representative labels, not exact-name invariants.
FAT database: /home/raspi/pocket-ledger/data/pocket_ledger_fat.db
Accounts: 6 semantic acceptance Accounts — PASS
Bank: ASSET/BANK, opening Rp10,000,000, opening date 17 Nov 2026 — PASS
Cash: ASSET/CASH, opening Rp500,000, opening date 17 Nov 2026 — PASS
CC-BCA: LIABILITY/CREDIT_CARD, opening Rp0, opening date 17 Nov 2026 — PASS (representative Credit Card label)
Hutang Pribadi: LIABILITY/PERSONAL_DEBT, opening Rp500,000, opening date 17 Nov 2026 — PASS (representative Personal Debt label)
Tabungan Anak: ASSET/SAVINGS_FUND, opening Rp0, opening date 17 Nov 2026 — PASS
Dana Darurat: ASSET/SAVINGS_FUND, opening Rp0, opening date 17 Nov 2026 — PASS
Categories: 3 semantic acceptance Categories — PASS
SALARY: INCOME — PASS (representative Salary label)
Food: EXPENSE — PASS
Baby Needs: EXPENSE — PASS
Transactions: 0
TransactionItems: 0
AccountMovements: 0
Savings Goals / allocations: 0 / 0
BudgetConfigs / BudgetPeriods: 0 / 0
Dashboard from opening balances: Net Worth Rp10,000,000; Cashflow Rp0; Spending Rp0; Available Money Rp10,500,000 — PASS
PRAGMA integrity_check: ok — PASS
PRAGMA foreign_key_check: empty — PASS
FAT-01: PASS — semantic account/category identity, side effects, and financial reconciliation verified read-only
```

Pre-change database safety evidence:

```text
FAT SHA-256 before enhancement: bab4f33d596b0d16248ac58133530dc2b9c5a0e7056e391189e3cb4bf5359107
FAT SHA-256 after regression and browser GET checks: bab4f33d596b0d16248ac58133530dc2b9c5a0e7056e391189e3cb4bf5359107 (unchanged)
FAT backup: data/pocket_ledger_fat.before_fat01ux_20261117T104605Z.db
FAT backup SHA-256: bab4f33d596b0d16248ac58133530dc2b9c5a0e7056e391189e3cb4bf5359107 (matches FAT DB)
Development DB SHA-256 before: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
Development DB SHA-256 after:  3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c (unchanged)
Development DB modified: NO
```

FAT records were not renamed or modified. `created_at` / `updated_at` are absent from Schema v1.2 and are **DEFERRED — requires schema change**; no schema change was made.

## Settings Usability Enhancement — 17 Nov 2026

```text
Batch Accounts: PASS — dynamic 1..N rows; whole-batch validation and atomic transaction
Atomic Account batch: PASS — invalid and duplicate batch tests prove zero partial writes
Current Balance read-only display: PASS — Opening Balance + SUM(AccountMovement.balance_delta)
Opening Balance/Date edit guard: PASS — editable only before movements; POST rejects edits after history exists
created_at/updated_at: DEFERRED — absent from Schema v1.2; requires schema change
Batch Categories: PASS — dynamic 1..N rows; existing Category master remains the single source
Atomic Category batch: PASS — blank and duplicate batch tests prove zero partial writes
GET Settings read-only: PASS — automated snapshot/zero-mutation checks
Desktop 1366x768: PASS — batch forms and account facts readable; no horizontal overflow
Mobile 390x844: PASS — forms stack without overlap; no horizontal overflow
FAT data duplicated or changed by enhancement: NO
Full regression: 97 passed, 0 failed; 1 existing TestClient deprecation warning
```

## FAT-02 Readiness — 17 Nov 2026

Initial blocker root cause: without BudgetConfig, GET /budgeting showed no setup form and the config POST rejected singleton creation. Both are fixed; GET remains read-only and writes are explicit POSTs.

```text
First-time BudgetConfig form: PASS — Calendar Month / Payday, Payday Anchor, help tooltip, Save Configuration
Explicit save POST: PASS — creates or updates the single id=1 row; retry does not duplicate
GET mutation: PASS — 10 repeated GET requests leave the full test DB fingerprint unchanged
Create Current Cycle: PASS — explicit POST; Payday 25 preview is 25 Nov–24 Dec 2026; retry does not duplicate
Add Savings Goal action: PASS — actionable empty state once cycle and eligible Assets exist
Goal has no Planned This Cycle: PASS — goal master form has no cycle allocation field
Goal classification side effects: PASS — tests prove no Transaction or AccountMovement
Planning allocations and derived summary: PASS in isolated automated test — Rp600,000 spending + Rp800,000 saving = Rp1,400,000
Manual UI flow: exercised by user at 192.168.1.6:8002; final separate read-only FAT-02 audit below is PASS.
Allocation save contract: One complete POST per section; Savings validates all active Goals and commits atomically.
```

## FAT-02 — Payday and Cycle Planning

Configure Payday Anchor = 25.

Create selected cycle:

```text
25 Nov 2026 – 24 Dec 2026
```
Plan:
Spending
Food                 Rp500,000
Baby Needs           Rp100,000
Planned Spending     Rp600,000

Savings
Tabungan Anak        Rp500,000
Dana Darurat         Rp300,000
Planned Saving       Rp800,000

Total Planned      Rp1,400,000
```

Acceptance:
- [x] Payday boundary correct.
- [x] Planned Spending = Rp600,000.
- [x] Planned Saving = Rp800,000.
- [x] Total Planned = Rp1,400,000.
- [x] Savings Accounts remain included in Net Worth and excluded from Available Money once linked/classified.

### FAT-02 Actual Evidence — 17 Nov 2026

```text
Evidence source: User-entered FAT UI; final database audit read-only. Config PAYDAY/25 and 25 Nov–24 Dec 2026 period: PASS.
Spending actual: Food Rp500,000; Baby Needs Rp100,000; Planned Spending Rp600,000 — PASS.
Savings actual: Tabungan Anak Rp500,000; Dana Darurat Rp300,000; Planned Saving Rp800,000 — PASS.
Planning Summary actual: Planned Spending Rp600,000 + Planned Saving Rp800,000 = Total Planned Rp1,400,000 — PASS.
Ledger side effects: Transactions 0; TransactionItems 0; AccountMovements 0 — PASS.
Dashboard: Net Worth Rp10,000,000; Cashflow Rp0; Spending Rp0; Available Money Rp10,500,000 — PASS. Savings assets are reserved/non-spendable; their zero balances leave Available Money at Bank + Cash.
SQLite: integrity_check=ok; foreign_key_check empty; Alembic b68d07c2727a; schema drift none — PASS.
FAT-02: PASS — separate read-only audit matches the user-entered acceptance values; no FAT form was submitted by the assistant.
FAT SHA-256 at lifecycle work start: 054e42c23f4152ba94607e054ab86b7fc00dc9d18047452bb50db5739dfa4c62
FAT SHA-256 at final audit: 772c5ab07cdd9065a879049afd3b8333eb02b099ef1b5a85064b6d778bf73962 (matches data/pocket_ledger_fat.after_manual_fat02_20261117T151647Z.db)
Development DB SHA-256: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c (unchanged).
```

## FAT-02 UI Polish — 17 Nov 2026

```text
Goal cards: PASS — compact single card (223px desktop / 389px mobile); long-term and cycle metrics distinct by typography/spacing without nested borders; advisory muted.
Goal creation: PASS — collapsed Add Savings Goal disclosure; two desktop rows, stacked mobile; no Planned This Cycle field.
Allocation actions: PASS — existing per-goal save POST retained; delete is conditional on allocation, opening value, or linked-account movement history.
Section batch save: PASS — one Spending POST and one atomic Savings POST per selected cycle; invalid second rows preserve prior allocations.
IDR parser: PASS — accepts plain integer and valid Indonesian thousands groups; rejects commas, decimals, signs, and malformed grouping.
IDR presentation: PASS — visible grouped digits with hidden integer payload for Spending/Savings editable inputs; informational amounts use Rp formatting.
Responsive: PASS — 1366x768 cycle metrics align horizontally; 390x844 fields stack; no horizontal overflow, clipped values, or actionable-control overlap.
Regression: 119 passed, 0 failed; one existing Starlette/httpx TestClient deprecation warning.
Alembic/schema: b68d07c2727a; alembic check clean; integrity_check=ok; foreign_key_check empty.
Savings Goal lifecycle: PASS — master edit preserves allocations/ledger; safe reassignment only to active zero-balance/no-history Asset; unused delete allowed; referenced delete blocked; deactivate preserves reservation/history.
GET lifecycle safety: PASS — repeated Settings/Budgeting GETs preserve full test DB snapshots with Goal history.
```

## UX-08 — Transaction Budget Cycle Context — 17 Nov 2026

```text
PASS — Expense retains explicit Budget Period selection; Income/Transfer keep budget_period_id NULL and display AUTO context from existing period bounds or pure configured-date calculation.
PASS — date reactivity: 17 Nov→25 Oct–24 Nov; 25 Nov/24 Dec→25 Nov–24 Dec; 25 Dec→25 Dec–24 Jan. Goal-linked Transfer outside selected cycle shows a non-blocking warning.
PASS — History/Dashboard show Context only for unassigned Income/Transfer; repeated GET/context lookup creates no periods or ledger rows. Browser check: 1366x768 and 390x844, no overflow; no writes submitted.
FAT/development hashes unchanged by UX-08: FAT 1948c0d579d326c56525747d10842b7072501639ef34b01fb543d1c38281cc69; development 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c.
FAT-04 readiness (isolated DB): PASS — A/B/C boundaries exact; context GETs create no rows; Expense Nov17 explicitly assigned B; Income/Transfer remain unassigned; Savings warning outside B; Nov25 qualifying Transfer counts in B actual.
Open: UX-01..06 Budget visual polish; UX-07 Batch Expense/Income/Transfer; FUNC-01 Transaction Delete. Transaction Edit: DEFERRED.
```

## FAT-03 — Actual Transaction Flow

Record through UI:

1. Salary Income Rp7,000,000 -> Bank.
2. Expense Rp500,000:
   - Food Rp400,000;
   - Baby Needs Rp100,000;
   - Rp300,000 paid from Bank;
   - Rp200,000 funded by Credit Card.
3. Transfer Rp500,000 Bank -> Tabungan Anak.
4. Transfer Rp300,000 Bank -> Dana Darurat.
5. Credit Card repayment Rp200,000 Bank -> Credit Card.

Acceptance:
- [x] Every transaction appears exactly once in History — manual History screenshot and five unique FAT transaction rows.
- [x] Expense = Rp500,000.
- [x] Credit Card purchase creates Spending but only Rp300,000 immediate Asset cash-out.
- [x] Savings Transfers do not add Spending.
- [x] Savings Transfers do not change Net Worth.
- [x] Credit Card repayment adds no duplicate Spending.

```text
FAT-03: PASS — all five scripted flows are present once in History; 1 Income, 1 Expense, 5 Transfers; 3 TransactionItems; 13 AccountMovements.
Additional manually saved transfers: transaction 6 Bank→Tabungan Anak Rp500,000 and transaction 7 Bank→Dana Darurat Rp300,000; preserved, not modified. Their intent is unconfirmed.
FAT SHA-256 at this audit: 1948c0d579d326c56525747d10842b7072501639ef34b01fb543d1c38281cc69 (unchanged during read-only audit); development DB unchanged.
```

## FAT-04 — Financial Reconciliation

Reconciled balances after the two FAT-04 Transfers:

```text
Bank                    Rp14,100,000
Cash                       Rp500,000
Tabungan Anak            Rp1,500,000
Dana Darurat               Rp900,000
Credit Card                       Rp0 outstanding
Personal Debt              Rp500,000 outstanding
```

Expected KPIs:

```text
Net Worth                Rp16,500,000
Cashflow                  Rp6,500,000
Spending                    Rp500,000
Available Money          Rp14,600,000
```

Expected planning actuals:

```text
Planned Spending            Rp600,000
Actual Spending             Rp500,000
Spending Remaining          Rp100,000
Planned Saving              Rp800,000
Actual Saving               Rp800,000
Saving Remaining                    Rp0
Total Planned             Rp1,400,000
```

**FAT-04 status: PASS** — user-entered transactions 8 and 9 are Bank→Dana Darurat Rp300,000 and Bank→Tabungan Anak Rp500,000, both dated 25 Nov 2026. The four Savings Transfers dated 17 Nov remain unchanged and excluded from this cycle.

Final read-only reconciliation:

```text
Savings plan: Tabungan Anak planned/actual/remaining Rp500,000/Rp500,000/Rp0; Dana Darurat Rp300,000/Rp300,000/Rp0; overall Rp800,000/Rp800,000/Rp0.
Balances: Bank Rp14,100,000; Cash Rp500,000; Tabungan Anak Rp1,500,000; Dana Darurat Rp900,000; Credit Card Rp0; Personal Debt Rp500,000.
KPIs: Net Worth Rp16,500,000; Cashflow Rp6,500,000; Spending Rp500,000; Available Money Rp14,600,000.
IDs 8–9 delta: Bank -Rp800,000; Tabungan Anak +Rp500,000; Dana Darurat +Rp300,000; Net Worth Rp0; Cashflow Rp0; Spending Rp0; Available Money -Rp800,000 from the post-FAT-03/additional-transfer value Rp15,400,000. No comparison to the original FAT-03 Available Money baseline.
Ledger: 9 transactions, 3 TransactionItems, 17 AccountMovements; IDs 8–9 are the only new transactions (+2 TRANSFER, +0 items, +4 movements), both have budget_period_id NULL. GET context checks leave these counts unchanged.
SQLite integrity_check=ok; foreign_key_check empty; Alembic b68d07c2727a; alembic check clean; development DB SHA-256 unchanged.
Regression: 126 passed, 0 failed; one existing Starlette/httpx TestClient deprecation warning.
```

Acceptance:
- [x] Both 17 Nov Savings Transfers per goal remain excluded; both 25 Nov Savings Transfers are included by Actual Date.
- [x] Net Worth, Cashflow, and Spending match locked formulas.
- [x] Planned Saving Rp800,000; Actual Saving Rp800,000; Remaining Rp0.
- [x] Available Money delta is -Rp800,000 from the pre-input post-FAT-03 state; reserved Asset transfers do not change Net Worth.
- [x] History and Budgeting reconcile to the same current ledger state.
- [x] `/transactions/new` Cycle Context reacts to Actual Date; 25 Nov shows 25 Nov–24 Dec; GET creates no ledger rows.
- [x] Exactly 2 new Transfers, 4 movements, 0 items; transfer budget_period_id remains NULL.

## FAT-05 — Edit Planning

**FAT-05 status: PASS — manual Spending and Savings plan edits validated read-only, 18 Nov 2026.** FAT-04 remains PASS.

```text
Cycle: 25 Nov–24 Dec 2026; Schema revision: b68d07c2727a.
Food: Planned Rp400,000→Rp300,000; Actual Rp400,000 unchanged; Remaining -Rp100,000; UI “Over plan by Rp100,000”.
Tabungan Anak: Planned Rp500,000→Rp400,000; Actual Rp500,000 unchanged; Remaining -Rp100,000; UI “Over plan by Rp100,000”.
Goal master target: Tabungan Anak Rp400,000 (user-entered; preserved); Dana Darurat Rp300,000. Targets remain separate from plan allocations.
Other plan/actual: Baby Needs Rp100,000/Rp100,000; Dana Darurat Rp300,000/Rp300,000. Only Budget Period 1 exists: 25 Nov–24 Dec 2026.
Ledger unchanged: 9 Transactions; 3 TransactionItems; 17 AccountMovements; ordered IDs remain 1–9, 1–3, and 1–17 respectively.
Balances: Bank Rp14,100,000; Cash Rp500,000; CC-BCA Rp0; Hutang Pribadi Rp500,000; Tabungan Anak Rp1,500,000; Dana Darurat Rp900,000.
Dashboard KPIs: Net Worth Rp16,500,000; Cashflow Rp6,500,000; Spending Rp500,000; Available Money Rp14,600,000.
Only selected-cycle allocations changed; actuals, balances, KPIs, period boundary, and historical summaries are unchanged. Duplicate category/goal allocations: 0.
FAT integrity=ok; foreign_key_check empty; Development DB SHA-256 matches baseline: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c.
FAT SHA-256 after Savings Plan edit: 8210ba2326a91d765f53f5acf4c146e65807139d19f60538ecff99118cd33378.
Regression after UX change: 128 passed, 0 failed; one existing Starlette/httpx TestClient deprecation warning.
``` 

Both manual plan edits are present in FAT. No Goal target, transaction, or ledger movement was changed by the assistant.

Manual input and expected validation:

```text
Food Planned: Rp400,000 -> Rp300,000 (manual edit complete)
```

Expected:

```text
Food Actual        Rp400,000
Remaining         -Rp100,000
Over plan by       Rp100,000
```

Then:

```text
Tabungan Anak Planned: Rp500,000 -> Rp400,000
```

Expected:

```text
Actual Saving       Rp500,000
Remaining          -Rp100,000
```

Acceptance:
- [x] Spending and Savings plan changes match manual inputs.
- [x] Transactions, TransactionItems, and AccountMovements do not change.
- [x] Balances, actual values, Dashboard KPIs, and period boundaries do not change.
- [x] No duplicate allocations.
- [x] Both over-plan states are visible.

### FAT-05-UX-01 — Goal Target vs Cycle Plan ambiguity

**Status: PASS.** Goal pencil is scoped to the LONG-TERM GOAL area and edits Name, linked Asset, Target Amount, and Target Date only; its helper states that it does not change the current Budget Cycle plan. The cycle section has a labeled Edit Plan action and retains one atomic Save Savings Plan.

Target below Current Saved is accepted and displays “Goal reached” plus “Exceeded target by RpX”; Target and Planned This Cycle remain independent. Rendering tests confirm GETs do not change transactions/items/movements or balances. FAT Tabungan Anak target remains Rp400,000; its separate cycle allocation was manually changed from Rp500,000 to Rp400,000.

## FAT-06 — Multi-Cycle / Copy Previous

**FAT-06 status: PASS — read-only FAT audit plus isolated Copy Previous/Start Empty regression, 18 Nov 2026.** No period or allocation was changed during validation.

```text
Periods: 3 — P1 25 Nov–24 Dec 2026; P2 25 Dec 2026–24 Jan 2027; P3 25 Jan–24 Feb 2027.
P1 plans/actuals: Spending Rp550,000/Rp500,000; Saving Rp700,000/Rp800,000. P1 actuals remain factual and match FAT-05 history.
P2 plans match P1 exactly: Food Rp400,000; Baby Needs Rp150,000; Tabungan Anak Rp400,000; Dana Darurat Rp300,000. P2 actual spending/saving = Rp0/Rp0; P2 Expense transactions/items/movements copied = 0/0/0.
P3 plan rows/totals = 0; actuals = 0. FAT evidence does not record whether the user selected Start Empty, so P3 Start Empty mode is N/A/unverified.
Copy Previous: runbook records the user's Copy Previous action for P2; current P1/P2 allocations match. The source-period timeline is ambiguous, so immutability is covered by the isolated test below.
Isolated regression `test_next_cycle_copy_is_idempotent_planning_only_and_unbounded`: PASS — copies plans only, cycle B edits preserve cycle A plan and ledger rows, and Start Empty produces zero allocations.
Ledger unchanged: 9 Transactions (IDs 1–9); 3 TransactionItems; 17 AccountMovements (IDs 1–17). Balances/KPIs unchanged; duplicate category/Savings allocations = 0.
SQLite integrity_check=ok; foreign_key_check empty; Schema v1.2 revision b68d07c2727a; development DB SHA-256 unchanged.
FAT SHA-256 at audit: 7b71de031b02eec4525e2dfdffe138e4ffe9e904a0b039908cc9120e9c74eea9.
```

Period 2 Copy Previous is PASS; Period 3's stored empty state is confirmed, while its manual Start Empty selection remains unverified. No deletion, period creation, or allocation edit was performed during this audit.

Creation procedure recorded for Period 2: Add Next Cycle → `Copy Previous Plan` (exact UI selection is not persisted; current allocations match).

Expected:
- Expense planned amounts copied.
- Savings planned allocations copied.
- Actual Spending = Rp0.
- Actual Saving = Rp0.
- Transactions copied = 0.
- TransactionItems copied = 0.
- AccountMovements copied = 0.

Edit next cycle independently, for example:

```text
Food                 Rp600,000
Baby Needs           Rp150,000
Tabungan Anak        Rp750,000
```

Acceptance:
- [x] Exactly one new cycle exists (Period 2).
- [x] Period 2 planning matches Period 1; actual/ledger rows copied = 0.
- [x] Prior-cycle immutability and independent editing proven by isolated regression; FAT historical timing remains ambiguous.
- [x] Isolated `Start Empty` regression creates zero planning allocations; Period 3 itself has zero plans, but its manual creation mode is unverified (N/A).
- [x] User is not forced to create three cycles.

## FAT-07 — Payday Change Boundary

**FAT-07 status: PASS — user-confirmed FAT-DATA-02 cleanup and read-only revalidation, 18 Nov 2026.**

```text
BudgetConfig: PAYDAY, anchor 28, active; Schema v1.2 revision b68d07c2727a.
Remaining periods: P1 ID 1, 25 Nov–24 Dec 2026; P2 ID 2, 25 Dec 2026–24 Jan 2027; P3 ID 3, 25 Jan–24 Feb 2027; P5 ID 5, 28 Feb–27 Mar 2027.
P1–P3 IDs/boundaries unchanged. Invalid P4 ID 4 (28 Nov–27 Dec 2026) was deleted manually by the user; no other period was deleted or altered.
Exactly one period remains after baseline: P5, continuing from latest end date 24 Feb under anchor 28. No overlaps or exact duplicate periods remain.
Existing P1–P3 allocations/actuals unchanged. P5 has zero Spending/Savings allocations and actuals.
Ledger unchanged: 9 Transactions (IDs 1–9); 3 TransactionItems (IDs 1–3); 17 AccountMovements (IDs 1–9, 1–3, 1–17). Balances/KPIs unchanged.
GET read safety: PASS — GET /health, /, /budgeting, /transactions, /transactions/new, /settings returned 200; FAT hash unchanged across GETs.
pytest: 130 passed, 0 failed. Alembic current b68d07c2727a; alembic check clean. integrity_check=ok; foreign_key_check empty.
Development DB SHA-256 unchanged: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c.
FAT SHA-256 after user cleanup and final audit: d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169 (unchanged during final GET audit).
FAT-DATA-02: resolved by user-confirmed deletion of invalid P4 through normal Delete UI; assistant did not delete it.
```

Existing-period boundaries/plans and historical ledger stayed unchanged. P5 (28 Feb–27 Mar 2027) is the correct anchor-28 period after P3; no overlap remains.

**FAT-DATA-02 — resolved:** the user deleted invalid P4 after confirming it had no Expense or plan allocations. No deletion was performed by the assistant.

Add Next Cycle fix: derive from the active config's latest existing `end_date`, copy plans from that latest period, preserve explicit POST/idempotency, and reject any proposed overlap before INSERT. Isolated tests cover anchor 25→28 continuation, exactly one period, unchanged historical boundaries, repeated POST, forced overlap rejection, Copy Previous, Start Empty, and GET read safety.
Add Next Cycle code regression: 130 passed, 0 failed; Alembic current `b68d07c2727a`; alembic check clean; integrity_check=ok; foreign_key_check empty; development DB unchanged.

Acceptance:
- [x] Existing P1–P3 start/end dates and historical data remain unchanged.
- [x] Exactly one new valid period remains; P5 follows anchor 28: 28 Feb–27 Mar 2027.
- [x] No historical rewrite or ledger changes occurred; no overlap remains.

## FAT-08 — Mobile Functional Check

At approximately 390x844 or an actual phone:

**FAT-08 status: PASS — 390x844 browser viewport against the FAT runtime, 18 Nov 2026.** GET-only/browser DOM interaction; no financial form was submitted.

```text
Dashboard: PASS — 4 KPI cards readable; History navigation visible.
Add Transaction: PASS — Expense/Income/Transfer modes, Actual Date and Expense Budget Cycle usable; Income/Transfer Cycle Context visible; no submit.
Settings: PASS — 6 Account rows and 3 Category rows; lifecycle controls reachable; Account/Category Add Row and Save controls reachable and tested by adding unsaved DOM rows only.
Budgeting: PASS — Planning Summary, Spending/Savings plans, Add Savings Goal, Goal edit, Add Next Cycle, Copy Previous/Start Empty options, and cycle actions reachable.
Planning edit: PASS — Spending and Savings inputs with Save/Cancel visible in 390x844 viewport.
Layout: PASS — all checked pages have document scrollWidth 375 at viewport 390; no blocking horizontal overflow; Budget Cycle and Settings action controls do not overlap; normal vertical scrolling works.
GET safety: PASS — /health, /, /budgeting, /transactions, /transactions/new and /settings returned HTTP 200; FAT SHA-256 unchanged across requests.
``` 

- [x] Dashboard usable.
- [x] Add Transaction usable.
- [x] Settings usable.
- [x] Budgeting usable.
- [x] No horizontal page scrolling that blocks functionality.
- [x] Spending/Savings plan textboxes readable.
- [x] Add Next Cycle usable.
- [x] Copy Previous / Start Empty usable.
- [x] Delete/action controls accessible.

## H01 — Transaction Delete

**H01 status: PASS — 18 Nov 2026.** History uses a local trash icon and detailed confirmation dialog; Cancel closes without POST. Delete is an explicit atomic POST that removes items/movements/header together, with 404 for unknown/repeated IDs.

```text
Automated matrix: Expense (multi-item and split Bank/Card), Income, Asset transfer, Savings Transfer, and Card repayment recalculation PASS.
Rollback: forced failure after child deletes began preserved all transaction/item/movement rows, balances, KPIs, Budget Actual, and Savings Actual. No orphans; unrelated rows preserved.
Full pytest: 137 passed, 0 failed. FAT/dev SHA-256 unchanged; Schema v1.2 b68d07c2727a; integrity_check=ok; foreign_key_check empty; GET read safety PASS.
Browser: desktop and 390x844 dialogs show Type/Description, Actual Date, Amount, warning, Cancel/Delete; Cancel produced zero POSTs and row counts remained unchanged.
``` 

Targeted manual Delete re-FAT is PASS on the isolated H01 database; no FAT/development transaction was deleted during validation.

### H01 Targeted Manual Delete Re-FAT — isolated baseline

```text
Target path data/pocket_ledger_delete_refat.db already existed; it was not overwritten or reset. It matches the isolated H01 fixture and was reused.
Alembic upgrade head: no-op; current b68d07c2727a. integrity_check=ok; foreign_key_check empty.
Runtime: http://192.168.1.6:8003; dependency override resolved to /home/raspi/pocket-ledger/data/pocket_ledger_delete_refat.db before any write.
Accounts: Bank Asset/Bank opening Rp10,000,000; Tabungan Anak Asset/Savings Fund reserved opening Rp0; Credit Card Liability/Credit Card opening Rp0.
Categories: Salary/INCOME; Food/EXPENSE. Budget: PAYDAY/25; Period 1, 25 Nov–24 Dec 2026; existing plans Food Rp50,000 and Tabungan Anak Rp10,000; Goal target Rp1,000,000.
Baseline balances/KPIs: Bank Rp10,000,000; Tabungan Anak Rp0; Card Rp0; Net Worth Rp10,000,000; Cashflow Rp0; Spending Rp0; Available Money Rp10,000,000.
Baseline ledger: Transactions/Items/Movements = 0/0/0. Isolated DB SHA-256 3dff9fac7d0a155e947b3ecf9fcc545e2df2ee41860778ba2f561d1bb135bb91.
Development DB SHA-256 unchanged: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c. Main FAT DB SHA-256 unchanged: d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169.
Port 8003 GET /health, /, /transactions, /transactions/new, /budgeting and /settings: HTTP 200; no POSTs submitted.
```

**H01 DELETE RE-FAT EXPENSE: PASS** — manual create/delete returned Transactions/Items/Movements to 0/0/0; Bank Rp10,000,000; Spending/Budget Actual/Cashflow Rp0; Net Worth and Available Money Rp10,000,000; no orphan rows; integrity/FK clean.

**H01 DELETE RE-FAT SAVINGS: PASS** — manual create/delete restored Transactions/Items/Movements to 0/0/0; Bank Rp10,000,000; Tabungan Anak Rp0; Savings Current Saved/Actual Rp0; Spending/Cashflow Rp0; Net Worth and Available Money Rp10,000,000; no orphan rows; integrity/FK clean.

**H01 DELETE RE-FAT INCOME: PASS** — manual Salary Income Rp10,000 to Bank create/delete restored Transactions/Items/Movements to 0/0/0; Bank Rp10,000,000; Tabungan Anak/Credit Card Rp0; Cashflow/Spending/Savings Actual Rp0; Net Worth and Available Money Rp10,000,000; no orphan rows; integrity_check=ok; foreign_key_check empty. Final isolated DB SHA-256 `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb`.

**H01 targeted manual Delete re-FAT: PASS — 18 Nov 2026.** Expense, Savings Transfer, and Income create/delete flows all restored the isolated baseline. Protected Development and FAT database hashes remain unchanged.

## FAT Completion Record

```text
MANUAL-FAT: PASS — FAT-01..FAT-08 PASS; FAT-05-UX-01 PASS
FAT database: /home/raspi/pocket-ledger/data/pocket_ledger_fat.db (Schema v1.2; manual data preserved)
FAT URL: http://192.168.1.6:8002
LAN Gate: PASS — user-provided manual evidence against 192.168.1.6:8002
FAT-01 Configuration: PASS — semantic identity; actual labels CC-BCA, Hutang Pribadi, SALARY
Settings usability enhancement: PASS — automated and browser layout checks
FAT-02 Payday/Planning: PASS — final read-only audit matches all manual plan values
FAT-03 Transactions: PASS — five scripted flows present; two additional Savings Transfers are preserved and noted
FAT-04 Financial Reconciliation: PASS — 17 Nov excluded; exactly two 25 Nov Savings Transfers included; totals and deltas reconciled read-only
UX-08 Transaction Budget Cycle Context: PASS — read-only context and warning verified
FAT-05 Edit Planning: PASS — both allocations edited; ledger/financial state immutable; FAT-05-UX-01 PASS
FAT-06 Multi-Cycle: PASS — P2 matches P1 planning with zero copied ledger actuals; isolated immutability/independent-edit proof PASS; P3 empty state verified, Start Empty mode N/A
FAT-07 Payday Change: PASS — user removed FAT-DATA-02 P4; remaining periods and anchor-28 boundary validated read-only
FAT-08 Mobile: PASS — functional 390x844 browser validation; GET-only, no financial submit
Unexpected live-development-data modification: NO — SHA-256 unchanged
Open: UX-01..06 (Budgeting/UI polish), UX-07 (Batch Expense/Income/Transfer) remain OPEN; FUNC-02 Transaction Edit remains OPEN/DEFERRED. FUNC-01/H01 Transaction Delete is PASS. No other open items were implemented during FAT-07/08. G11 is not started.
```

## FAT Exit Criteria

Functional v1 may be LOCKED only when:
- LAN-GATE = PASS;
- MANUAL-FAT = PASS;
- expected financial reconciliation matches actual;
- no locked Expense/Income/Transfer/KPI semantics changed;
- development/live database was not overwritten by FAT;
- no unexplained acceptance-data mutation remains.

---

# Functional v1 Lock and Deployment Eligibility

After LAN + FAT PASS, record:

```text
Pocket Ledger Functional v1: LOCKED
Schema: v1.2
Backend baseline: FastAPI -> SQLAlchemy -> SQLite
GET read-safety: PASS
Multi-cycle Payday planning: PASS
Copy Previous Plan: PASS
Savings Account behavior: PASS
Financial reconciliation: PASS
Manual FAT: PASS
Independent LAN: PASS
```

Only then:

```text
G11 Docker
 -> G12 Caddy
 -> G13 reboot / persistence / backup & restore
```

No additional v1 feature development should occur between Functional v1 LOCK and G11 unless the FAT exposed a release-blocking defect.

---

# Updated Gate Status — 17 Nov 2026

| Gate / Check | Status |
|---|---|
| G01–G10.6.2 baseline / G10.7 implementation | PASS / VERIFIED |
| Gate A | PASS — user-provided manual LAN evidence |
| FAT-01 | PASS — semantic configuration and Dashboard reconciliation |
| Settings usability enhancement | PASS — batch atomicity, opening guard, responsive UI |
| Savings Goal lifecycle | PASS — edit, safe reassignment, delete protection, deactivate/history preservation |
| GET read-safety / schema | PASS / Schema v1.2 unchanged |
| Regression | 137 passed / 0 failed |
| FAT-02 | PASS — read-only audit: Spending 600,000; Saving 800,000; Total 1,400,000 |
| FAT-03 | PASS — five scripted flows present; two additional user-entered Savings Transfers documented |
| FAT-04 | PASS — 17 Nov transfers excluded; IDs 8–9 dated 25 Nov included; savings and KPI deltas reconcile |
| FAT-04 isolated readiness gate | PASS — A/B/C cycle context and transaction-period semantics verified in test DB |
| UX-08 Transaction Budget Cycle Context | PASS — no schema/transaction/KPI changes; GET lookup read-only |
| H01 / FUNC-01 Transaction Delete | PASS — atomic delete, rollback proof, confirmation UI |
| UX-01..06 / UX-07 | DEFERRED — Budget polish / Batch entry |
| H02 / FUNC-02 Transaction Edit | DEFERRED |
| H03 Batch Transaction Entry | DEFERRED — Expense / Income / Transfer |
| H04 UI/UX Hardening | DEFERRED — post-FAT polish |
| Development DB | SHA-256 unchanged |
| FAT-05 / FAT-06 / FAT-07 / FAT-08 | PASS / PASS / PASS / PASS |
| G11 / G12 / G13 | PASS / PASS / PASS |

## Immediate next action

P00-P11 are PASS and Pocket Ledger v1 Production is READY. Enter POST-V1 / v1.1 CHANGE CONTROL for any future request. Preserve all deferred backlog and the locked Production v1 semantics; never develop directly against Production.

# Production Handoff

Current Date: 18 Nov 2026

## Production checkpoint

Production batch checkpoint: `P00-P11 PASS / Production v1 READY / FIRST INCOMPLETE GATE NONE`.

- P00 H01 manual re-FAT: **PASS** (EV-P00-01).
- P01 Production preflight and scope lock: **PASS** (EV-P01-01).
- P02 Fresh Production Database: **PASS** (EV-P02-01 through EV-P02-04).
- P03 G11 Docker: **PASS** (EV-P03-01 through EV-P03-05).
- P04 Persistence: **PASS** (EV-P04-01 through EV-P04-03).
- P05 G12 Caddy: **PASS** (EV-P05-01 through EV-P05-05).
- P06 Firewall Finalization: **PASS** (EV-P06-01 through EV-P06-04).
- P07 Raspberry Pi Reboot: **PASS** (EV-P07-01 through EV-P07-04).
- P08 Production Backup: **PASS** (EV-P08-01 through EV-P08-03).
- P09 Restore Drill: **PASS** (EV-P09-01 through EV-P09-03).
- P10 Production Smoke: **PASS** (EV-P10-01 through EV-P10-03).
- P11 Production Readiness: **PASS** (EV-P11-01 through EV-P11-03).

**FIRST INCOMPLETE GATE: NONE.** Pocket Ledger v1 Production is READY and is now the known-good baseline.

## Locked database boundaries

- `data/pocket_ledger.db` = DEVELOPMENT
- `data/pocket_ledger_fat.db` = ACCEPTANCE EVIDENCE
- `data/pocket_ledger_delete_refat.db` = H01 isolated acceptance
- `production-data/pocket_ledger.db` = PRODUCTION
- `restore-test/pocket_ledger.db` = isolated restore drill target, never Production

Production remains separate and Alembic-managed. Never copy, promote, reset, or reuse any Development/FAT/H01 acceptance database as Production. At the 18 Nov 2026 P11 recheck, Production SHA-256 remained `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`, the protected Development/FAT/H01 hashes remained unchanged, and the restore-test file remained isolated.

## Locked v1 production scope

Included:
- Expense, Income, and Transfer
- Budgeting and Payday cycles
- Savings Goals
- Multi-cycle and Copy Previous
- Transaction Delete
- KPI reconciliation
- mobile functional baseline

Deferred from v1:
- H02 Transaction Edit
- H03 Batch Transaction Entry
- H04 UI/UX Hardening
- UX-01 through UX-07

No H02/H03/H04 or UX enhancement work is part of deployment. The functional baseline remains Manual FAT-01 through FAT-08 PASS, GET read-safety PASS, Schema v1.2, Alembic `b68d07c2727a`, and 137 passed / 0 failed after H01.

## POST-V1 CHANGE CONTROL

Known deferred backlog:

- H02 Transaction Edit
- H03 Batch Transaction Entry
- H04 UI/UX Hardening
- UX-01..07

Production v1 is the known-good baseline. After P11, future feature or change requests must follow:

```text
Feature request
 -> impact/scope review
 -> Development implementation
 -> automated regression
 -> isolated FAT where applicable
 -> manual FAT where applicable
 -> Production backup
 -> Alembic migration if schema changes
 -> Docker deployment
 -> Production smoke
 -> release acceptance
```

Do not develop directly against Production. Do not reopen the locked Production v1 semantics or deploy a deferred/new feature outside this workflow.

## Known-good Production v1 baseline

Pocket Ledger v1 Production: **READY**

- Production baseline date: 18 Nov 2026
- Schema: v1.2
- Alembic: `b68d07c2727a`
- Production DB: `production-data/pocket_ledger.db`
- LAN entry point: `http://192.168.1.6`
- Backend: `127.0.0.1:8002`
- Reverse proxy: Caddy TCP/80
- Runtime: Docker Compose
- Persistence: `production-data` -> `/data`
- Canonical backup: `/home/raspi/pocket-ledger-backups/pocket_ledger_20261118_213920.db`
- Backup / isolated restore drill: PASS
- Reboot recovery: PASS
- Production smoke: PASS

This is the known-good v1 Production baseline for all future impact reviews, regressions, FAT, deployments, and release acceptance.

## Production gates

| Gate | Status | Evidence / required continuation |
|---|---|---|
| P00 H01 manual re-FAT | **PASS** | EV-P00-01 |
| P01 Production preflight and scope lock | **PASS** | EV-P01-01 |
| P02 Fresh Production Database | **PASS** | EV-P02-01 to EV-P02-04 |
| P03 G11 Docker | **PASS** | EV-P03-01 to EV-P03-05 |
| P04 Persistence | **PASS** | EV-P04-01 to EV-P04-03 |
| P05 G12 Caddy | **PASS** | EV-P05-01 to EV-P05-05 |
| P06 Firewall Finalization | **PASS** | EV-P06-01 to EV-P06-04; unrelated firewall and service rules preserved |
| P07 Raspberry Pi Reboot | **PASS** | EV-P07-01 to EV-P07-04; real reboot recovery verified |
| P08 Production Backup | **PASS** | EV-P08-01 to EV-P08-03; canonical SQLite backup verified |
| P09 Restore Drill | **PASS** | EV-P09-01 to EV-P09-03; isolated restore verified |
| P10 Production Smoke | **PASS** | EV-P10-01 to EV-P10-03; infrastructure and manual browser smoke verified |
| P11 Production Readiness | **PASS** | EV-P11-01 to EV-P11-03; Production v1 baseline locked |

## Production Evidence Register

Current recheck evidence was collected read-only on 18 Nov 2026 unless marked as historical checkpoint evidence.

| ID | Status / evidence |
|---|---|
| EV-P00-01 | PASS — H01 Transaction Delete automated and isolated manual Expense/Savings/Income re-FAT; detailed evidence remains in the H01 and FAT sections above. |
| EV-P01-01 | PASS — v1 scope locked; H02/H03/H04 and UX-01..07 deferred. Functional baseline recorded as FAT-01..FAT-08 PASS and regression 137 passed / 0 failed. |
| EV-P02-01 | PASS, historical creation plus current recheck — `production-data/pocket_ledger.db` was created fresh only through an explicit production `DATABASE_URL`; 11 expected tables existed and all 10 domain tables had zero rows. Current read-only recheck still shows zero rows. |
| EV-P02-02 | PASS — `DATABASE_URL=sqlite:////home/raspi/pocket-ledger/production-data/pocket_ledger.db` reports `b68d07c2727a (head)`, `alembic check` reports no new operations, and the SQLite read-only check returns the single revision `b68d07c2727a`. |
| EV-P02-03 | PASS — `PRAGMA integrity_check = ok`; `PRAGMA foreign_key_check` returned zero rows; production file size is 110592 bytes. |
| EV-P02-04 | PASS — protected files remain distinct and current hashes are: Development `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`; FAT `d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169`; H01 Delete refat `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb`. All match the P02 baseline. |
| EV-P03-01 | PASS — Docker daemon and client are 26.1.5; socket is `root:docker 660`; `getent group docker` confirms persisted membership `root,raspi`. The initial shell had not inherited the group, so read-only verification used `sg docker` rather than mutation or sudo. |
| EV-P03-02 | PASS — current Compose renders the effective publication as host `127.0.0.1:8002` to container `8000`; the file uses `127.0.0.1:8002:8000`. |
| EV-P03-03 | PASS — container `pocket-ledger-pocket-ledger-1` is `running` and `healthy`, restart policy `unless-stopped`, restart count `0`; image `sha256:0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c`. |
| EV-P03-04 | PASS — direct backend `http://127.0.0.1:8002/health` returned HTTP 200 with `{"status":"ok"}`; direct `/` returned HTTP 200. |
| EV-P03-05 | PASS — port-8000 collision root cause is verified as the unrelated FinsightDashboard Uvicorn process from `/home/raspi/Projects/FinsightDashboard/backend`. Pocket Ledger remains on host loopback port 8002 so FinsightDashboard is not stopped, reconfigured, or disturbed. |
| EV-P04-01 | PASS — container mount inspection shows `/home/raspi/pocket-ledger/production-data` bind-mounted read-write at `/data`; container `DATABASE_URL=sqlite:////data/pocket_ledger.db`. |
| EV-P04-02 | PASS, historical controlled recreation plus current recheck — `docker compose --force-recreate` completed during the persistence gate and the container returned healthy. The observed file remained size 110592, filesystem identity `45826:168172`, SHA-256 `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2` before and after recreation. |
| EV-P04-03 | PASS — host and container currently show the same 110592-byte file, identity `45826:168172`, and historical SHA-256 above. The hash is checkpoint evidence, not an eternal expected value if legitimate Production writes later occur. |
| EV-P05-01 | PASS — host OS is Debian GNU/Linux 13 (trixie), `arm64`; Debian-installed Caddy package/version is `2.6.2-12+deb13u1` (`caddy version` 2.6.2). |
| EV-P05-02 | PASS — `caddy.service` is enabled and active/running (main PID 615405 at recheck); Caddy listens on TCP 80. |
| EV-P05-03 | PASS — `/etc/caddy/Caddyfile` is `:80 { reverse_proxy 127.0.0.1:8002 }`; `caddy validate` reports `Valid configuration`. The HTTP-only warning is expected; this deployment did not introduce a domain or HTTPS. |
| EV-P05-04 | PASS — backend health `127.0.0.1:8002/health`, Caddy localhost health `127.0.0.1/health`, and LAN health `192.168.1.6/health` all returned HTTP 200. Current recheck also returned HTTP 200 for the localhost and LAN root pages. |
| EV-P05-05 | PASS — normal-user LAN target `http://192.168.1.6` returned HTTP 200; the Pocket Ledger backend remains loopback-only on `127.0.0.1:8002`. |
| EV-P06-01 | PASS — `firewalld` is the effective firewall manager, and the LAN HTTP failure was caused by public-zone filtering. |
| EV-P06-02 | PASS — the permanent rich rule `rule family="ipv4" source address="192.168.1.0/24" port port="80" protocol="tcp" accept` was added, and `firewall-cmd --reload` succeeded. |
| EV-P06-03 | PASS — Windows client `192.168.1.3` connected to `192.168.1.6` TCP/80, and Pocket Ledger is accessible from the trusted LAN at `http://192.168.1.6`. |
| EV-P06-04 | PASS — the backend remains loopback-only as `127.0.0.1:8002 -> container:8000`; existing unrelated firewall and service rules were preserved. |
| EV-P07-01 | PASS — after a real Raspberry Pi reboot, Docker, Caddy, and firewalld were active and Pocket Ledger returned automatically. |
| EV-P07-02 | PASS — the container was running and healthy with restart count `0`; the publication remained `127.0.0.1:8002 -> 8000`. |
| EV-P07-03 | PASS — `/health` returned `{"status":"ok"}` and Production DB SHA-256 remained `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`. |
| EV-P07-04 | PASS — the permanent firewall rule survived reboot and the Windows LAN TCP/80 test returned `True`. |
| EV-P08-01 | PASS — canonical Production backup created with SQLite `.backup`: `/home/raspi/pocket-ledger-backups/pocket_ledger_20261118_213920.db`; size `110592` bytes. |
| EV-P08-02 | PASS — backup SHA-256 `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b`; `PRAGMA integrity_check = ok`; `PRAGMA foreign_key_check` clean. |
| EV-P08-03 | PASS — Production SHA-256 remained `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`, and Pocket Ledger remained healthy. |
| EV-P09-01 | PASS — restore target was isolated from Production at `/home/raspi/pocket-ledger/restore-test/pocket_ledger.db`. |
| EV-P09-02 | PASS — backup and restored SHA-256 both equal `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b`; `PRAGMA integrity_check = ok`; `PRAGMA foreign_key_check` clean; Alembic revision `b68d07c2727a`. |
| EV-P09-03 | PASS — Production SHA-256 remained `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`, the application remained healthy, and Production `DATABASE_URL` was not pointed at `restore-test`. |
| EV-P10-01 | PASS — immediately before browser confirmation, the Pocket Ledger container was running and healthy, restart count was `0`, and the loopback-only publication remained `127.0.0.1:8002 -> container:8000`. |
| EV-P10-02 | PASS — direct backend `/health`, Caddy localhost `/health`, and LAN `http://192.168.1.6/health` returned `{"status":"ok"}`; the LAN Dashboard returned HTTP 200 and rendered correctly from Production. Production remained fresh/clean, with all 10 domain tables at zero rows. |
| EV-P10-03 | PASS — user manual overall Production browser smoke was confirmed safe, with no reported HTTP 500, blank page, or blocking navigation/rendering issue; no dummy Production transaction or enhancement was required. |
| EV-P11-01 | PASS — Docker, Caddy, and firewalld are active and enabled; the Compose service uses `restart: unless-stopped`, `127.0.0.1:8002:8000`, `production-data -> /data`, and `DATABASE_URL=sqlite:////data/pocket_ledger.db`; container health is healthy and restart count is `0`. |
| EV-P11-02 | PASS — Caddy validates and proxies TCP 80 to `127.0.0.1:8002`; the permanent trusted-LAN TCP/80 firewalld rule remains present; backend, localhost Caddy, and LAN health pass. Reboot recovery, validated backup, isolated restore, and Production smoke have all passed. |
| EV-P11-03 | PASS — Production `PRAGMA integrity_check = ok`, foreign-key checks are clean, Alembic is `b68d07c2727a (head)`, `alembic check` reports no new operations, and Production SHA-256 remains `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`. Development/FAT/H01 hashes remain unchanged, `restore-test` is not referenced by Production configuration, deferred items remain deferred, and no release blocker is unresolved. Pocket Ledger v1 Production is READY. |

## P03/P04/P05 incident and deviation record

This is a historical deployment record, not a newly reproduced incident.

1. Initial P03 was blocked because the Docker socket was `root:docker 660` and the existing `raspi` session lacked Docker access.
2. `raspi` was added to the persisted `docker` group. The current group database still confirms that membership. A long-lived current shell may require a fresh login to inherit it; the read-only recheck used `sg docker`.
3. Docker startup then collided with an existing listener on host port 8000. Process and working-directory evidence proved this belonged to FinsightDashboard, so it was not killed or reconfigured.
4. The first attempted Compose remap was accidentally reversed as `127.0.0.1:8000:8002`.
5. It was corrected to the intended `127.0.0.1:8002:8000` mapping. Pocket Ledger now exposes only host loopback 8002 to container port 8000.
6. An initial curl connection reset occurred while the new container health state was still `starting`. After readiness, the backend `/health` and `/` checks returned HTTP 200 and the container reached `healthy`.
7. The controlled force-recreation persistence test then passed with unchanged size, filesystem identity, and SHA-256.
8. Caddy was installed/configured and the localhost and LAN reverse-proxy health checks subsequently passed.

## Firewall operating note

Pocket Ledger's direct backend is intentionally not LAN-facing: only `127.0.0.1:8002` is published. LAN clients reach Pocket Ledger only through Caddy on TCP 80.

The following unrelated LAN listeners exist and remain outside Pocket Ledger's deployment scope:

- TCP 22 — SSH
- TCP 3306 — MariaDB
- TCP 8000 — FinsightDashboard Python/Uvicorn
- TCP 4321 — FinsightDashboard Node runtime

P06 added only the Pocket Ledger HTTP allowance for the trusted `192.168.1.0/24` source network. Existing unrelated services and firewall rules remain outside Pocket Ledger's deployment scope and must not be removed by future maintenance.

# POST-V1 / v1.1 — H04-01 Budgeting UI Hardening

Status: **PARTIAL — automated validation PASS / manual visual acceptance PENDING**

Pocket Ledger v1 Production remains **READY** and unchanged. H04-01 is Development work for a future v1.1 release and was not deployed to Production.

## Objective and scope

Make the Budgeting page compact, clear, fast to scan, and visually consistent with Settings while preserving the existing backend, form names, POST contracts, GET read-safety, financial semantics, and Schema v1.2.

In scope:

- clear page header and prominent selected-cycle context;
- compact Planning Summary for Planned Spending, Planned Saving, and Total Planned;
- distinct, field-like editable amount controls with visible focus/hover boundaries;
- primary Save actions, secondary cycle/edit actions, and visually separate destructive controls;
- compact informative empty states;
- responsive layouts for desktop and mobile;
- no card-inside-card visual noise.

Out of scope:

- H02 Transaction Edit;
- H03 Batch Transaction Entry;
- remaining H04 items;
- UX-01..07;
- hierarchical budget categories;
- backend/domain changes;
- schema or Alembic migration;
- Production deployment.

## Files changed

- `app/templates/budgeting.html`
- `app/static/budgeting.css`
- `tests/test_g10_4_ui.py`
- `docs/Internal_Pocket-Ledger_Implementation-Runbook_v1.2_20261117.md`

## Implemented UI changes

- Page hierarchy: added a single compact page header with a visible selected-cycle summary and a grouped cycle-control strip.
- Planning Summary: retained the three existing values and existing formulas while reducing spacing and aligning IDR amounts.
- Spending Plan: preserved all category allocation fields and form routes; strengthened amount input boundaries, labels, focus, and alignment; separated Edit Spending as a secondary action.
- Savings Plan: preserved existing goal lifecycle/edit controls and allocation contract; reduced nested visual weight and distinguished the Savings section with a restrained accent.
- Actions: Save Spending Plan, Save Savings Plan, and Create Current Cycle remain primary; Copy Previous, Start Empty, Add Next Cycle, and editing remain secondary; deletion remains destructive/lower emphasis.
- Empty states: current-cycle and missing-reference-data states remain actionable without GET-side record creation.
- Responsive CSS: added scoped breakpoints for 980px, 700px, and 420px, with stacking controls, wrapped actions, responsive plan rows, and readable monetary values.

No JavaScript, route, service, model, transaction, KPI, cycle, or planning calculation changed.

## Validation

- Focused Budgeting/route checks: **7 passed**.
- Full pytest regression: **137 passed / 0 failed**.
- Updated Budgeting stylesheet: parsed successfully with Lightning CSS.
- Main Development-only pages rendered HTTP 200: Dashboard, Add Transaction, History, Budgeting, Settings.
- Repeated Budgeting GET requests: **5 / 5 HTTP 200**, isolated database fingerprint unchanged.
- Isolated Development database SHA-256 before and after GET checks: `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`.
- Alembic current: `b68d07c2727a (head)`.
- `alembic check`: no new upgrade operations detected.
- Schema: v1.2 unchanged.
- Migration added: **NO**.
- Protected Production SHA-256 unchanged: `750cb9dd989c44d5d1f555e525e65873a2c18e8ede178006905cbe69dbef91c2`.
- Protected FAT SHA-256 unchanged: `d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169`.
- Protected H01 acceptance SHA-256 unchanged: `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb`.
- Production container, Caddy configuration, and firewalld configuration were not modified.

## Desktop and mobile validation

Required visual checks remain pending because the available integrated browser could not reach the isolated Development preview through loopback or the trusted LAN interface, and no local Chromium/Playwright runtime was available. Automated route/template tests and CSS parsing passed, but the following evidence was not invented or marked PASS:

- 1366 x 768: no page overflow, overlap, clipping, or button collision;
- 390 x 844: no page overflow, overlap, clipped amounts, or unusable touch targets;
- keyboard focus visibility during actual browser rendering;
- manual assessment of action clarity and visual consistency.

Development-only preview used for HTTP/read-safety checks:

- URL: `http://127.0.0.1:8012/budgeting`
- Database: `/tmp/pocket-ledger-h04-01.db`, copied from Development `data/pocket_ledger.db`
- Preview process is a temporary Development helper and was not a Production container.

## Known limitations and final status

- Automated and backend-contract acceptance is PASS.
- Manual desktop/mobile visual acceptance is PENDING.
- H04-01 final status is **PARTIAL**.
- Next gate: **H04-01 Manual Visual Acceptance**.

## H05 Hierarchical Budget Planning

H05 Hierarchical Budget Planning: **DESIGN BACKLOG / NOT IMPLEMENTED**

Future requirement for separate H05 scope review:

```text
Lifestyle parent ceiling
 -> Jajan child allocation
 -> Netflix child allocation
 -> remaining unallocated amount
 -> no parent/child double-counting
```

Do not implement H05 as part of H04-01.

# POST-V1 / v1.1 — H05 Hierarchical Budget Planning Design Specification

## H05 STATUS

**DESIGN ONLY / NOT IMPLEMENTED**

Pocket Ledger v1 Production: **READY / UNCHANGED**

H04-01 status: **PARTIAL — automated validation PASS / manual visual acceptance PENDING**

This specification does not implement H05, create a migration, change application code, modify a database, reopen Production v1, or deploy anything. H04 corrections remain a separate task.

## Objective and problem statement

H05 introduces optional child Expense categories so a parent category can retain one Budget Cycle ceiling while child categories provide transaction-classification detail and a planned allocation breakdown.

The locked user experience is:

```text
Spending Overview
 -> Category Selector
 -> Child Allocation Editor
```

The design must solve three distinct concerns without double-counting:

1. Parent ceiling planning.
2. Child allocation planning.
3. Parent/child transaction actuals.

The current product has one flat category level and treats every Expense category as independently planned. H05 therefore affects category-master structure, Budgeting reads/writes, Expense classification, roll-up queries, Copy Previous, Settings lifecycle behavior, and reporting. It must not change AccountMovement, KPI semantics, Savings Goals, cycle boundaries, or transaction atomicity.

## Current implementation map

### Category master

- `Category` contains `id`, `name`, `tx_type`, and `active`.
- Category name uniqueness is currently global within `tx_type`: `(name, tx_type)`.
- There is no hierarchy field, sort position, parent relationship, or child concept.
- Default-category “guidance” is descriptive text in `app/category_defaults.py`; it is not a category record or relational child. Examples include Baby Needs guidance “Diapers, Milk, Vaccine” and Lifestyle guidance “Subscription, Hobby, Hanging Out”.
- No existing category may be converted into a child automatically because the guidance strings contain free-form comma-separated text rather than stable identities.

### Budget configuration and cycles

- `BudgetConfig` is a singleton controlling Calendar Month or Payday behavior.
- `BudgetPeriod` contains the cycle dates and the legacy `overall_limit`, which the active Budgeting UI does not expose as a planned-spending input.
- `BudgetCategoryLimit` has the composite key `(budget_period_id, category_id)` and one `amount_limit`.
- `update_spending_plan` requires a complete set of currently active Expense category amounts. Zero removes the row; positive amounts create or update it.
- `BudgetCategoryLimit` is currently the sole persisted source for Spending Plan planned amounts.

### Transactions and actuals

- Every `TransactionItem` has exactly one `category_id`.
- Expense items are validated as active Expense categories at write time.
- Parent/child classification does not exist in the current transaction contract.
- `get_spending_plan` groups actuals by `TransactionItem.category_id` and separately sums all Expense item amounts for the cycle.
- KPI Spending independently sums each qualifying Expense `TransactionItem.amount` by actual transaction date.
- `get_period_history_summaries` sums Expense item amounts once per BudgetPeriod.
- A transaction item is the indivisible classification/actual unit; `AccountMovement` is unrelated to category allocation and must remain unchanged.

### Copy Previous

- `create_next_budget_period` copies every `BudgetCategoryLimit` row from the latest period and every Savings Goal allocation when `copy_previous_plan=True`.
- It copies planned values only.
- It does not copy transactions, AccountMovements, actuals, remaining values, or calculated summaries.
- It is idempotent: if the next period already exists, the existing ID is returned.

### Category lifecycle

- Category deactivation is allowed and preserves transaction history.
- Inactive categories disappear from new transaction forms and are rejected by transaction validation.
- Hard deletion is allowed only when there is no `TransactionItem` or `BudgetCategoryLimit` reference.
- Existing transaction history renders category names through the current category relationship.
- Category rename and child movement do not exist today.

### Savings Goal reusable pattern

- Savings Goal identity is stored once in the master record.
- Per-cycle planned values are stored in `SavingsGoalAllocation`.
- Historical transactions and calculated actuals are read from the ledger rather than copied.
- Validation and full-plan saves run inside a database transaction.
- This master-plus-cycle-allocation shape is the safer model for H05 child allocation.

## Current data flow and H05 impact

```text
Category master
 -> BudgetCategoryLimit parent ceiling for a BudgetPeriod
 -> TransactionItem category classification
 -> Expense actual by cycle/category
 -> parent roll-up
 -> Overall Spending KPI
 -> Copy Previous planned values
 -> Budgeting UI
```

H05 impacts:

- category creation/listing/lifecycle, to distinguish active parents and children;
- `BudgetCategoryLimit`, which must remain the parent-ceiling source;
- a future child allocation relationship per cycle;
- Expense item validation and Add Transaction parent/child selection;
- Spending Plan reads, actual roll-ups, and history summaries;
- Copy Previous planned-row copying;
- Settings, Budgeting, History presentation, and dependent tests.

H05 does not affect:

- Income or Transfer categories;
- Transaction AccountMovement generation;
- payment allocation;
- transaction dates;
- Budget Cycle selection;
- Payday boundaries;
- Savings Goal calculations;
- Net Worth, Cashflow, or Available Money semantics.

## Locked UX and domain decisions

Unless a later approved G00 decision records a repository-verified conflict, the following are locked:

- UX pattern: Spending Overview -> Category Selector -> Child Allocation Editor.
- H05 supports a maximum hierarchy depth of 2: parent -> child.
- Only Expense categories participate in H05 v1.1.
- Income categories remain flat.
- Parent equals the total Budget Cycle ceiling.
- Children are a breakdown/allocation detail, not additions to total planned spending.
- `SUM(active child allocations) <= parent ceiling`.
- Unallocated parent ceiling is valid.
- Child actual may exceed child allocation; the transaction remains valid and remaining becomes negative/overspent.
- Parent actual may exceed parent ceiling; the transaction remains valid and remaining becomes negative/overspent.
- Parent-only Expense transactions remain valid.
- A `TransactionItem` counts exactly once in actual and Spending KPI queries.
- Parent actual is a roll-up, never an additional transaction amount.
- Copy Previous copies planned values, not actual or calculated state.
- Selector changes never auto-save.
- Cancel performs no POST and no database mutation.
- Production remains unchanged during design and Development/FAT implementation.

## Spending Overview

The overview is read-only and compact. It shows eligible Expense parent categories, not a long list of editable forms.

Recommended columns:

| Category | Budget Ceiling | Child Allocated | Actual Spent | Remaining |
|---|---:|---:|---:|---:|
| Baby Needs | Rp1,500,000 | Rp1,200,000 | Rp370,000 | Rp1,130,000 |
| Food | Rp800,000 | Rp800,000 | Rp300,000 | Rp500,000 |
| Lifestyle | Rp500,000 | Rp300,000 | Rp100,000 | Rp400,000 |

Selecting a row chooses that parent for the editor. Active parents are normal planning rows. A parent that is inactive but retains allocation or actual history for the selected cycle must be readable in overview/history context without becoming a new transaction or planning target.

Desktop may show the overview and selected editor together. Mobile uses stacked overview rows followed by the selector/editor without horizontal page scrolling.

## Category Selector and unsaved-change behavior

The editor has one selector:

```text
Category
[ Baby Needs ▼ ]
```

Rules:

- The selector lists eligible active parent Expense categories.
- Changing categories is immediate only while the form is unchanged.
- If the form is dirty, prompt exactly:
  - **Stay**
  - **Discard changes**
- Discarding switches categories and restores the stored selected-parent values.
- Staying leaves the selector and editor unchanged.
- The selector change is not a save action and must not POST.

## Child Allocation Editor

```text
Selected Category: Baby Needs
Budget Ceiling: Rp1,500,000

Child allocations
Susu      Rp500,000
Pampers   Rp700,000
Vaccine   Rp0

Allocated     Rp1,200,000
Unallocated     Rp300,000
Actual Spent    Rp370,000
Remaining     Rp1,130,000

[ Cancel ] [ Save Baby Needs ]
```

- Ceiling and the complete set of active child allocations are submitted together.
- Client-derived totals are advisory only; the server revalidates every value.
- Cancel discards local UI state and makes no request.
- Save is one atomic request for one parent and one BudgetPeriod.
- On validation failure, no parent or child row changes, and the editor returns with the entered values plus field-level/summary error text.
- A child with actual > allocation displays a negative remaining amount and an explicit “Overspent” indicator.
- A parent with no active children still supports a parent ceiling.

## Category hierarchy master design

### Recommended schema option

Extend `categories` with:

```text
parent_category_id  INTEGER NULL REFERENCES categories(id)
sort_position       INTEGER NOT NULL DEFAULT 0
```

Existing `tx_type`, `active`, and `id` remain.

- `parent_category_id IS NULL`: parent/root category.
- `parent_category_id IS NOT NULL`: child category.
- A child points to one parent.
- Child `tx_type` must match parent `tx_type`; H05 permits Expense children only.
- A parent used as `parent_category_id` must itself have `parent_category_id IS NULL`.
- Parent-to-child depth is therefore exactly at most 2.
- Self-reference and cycles are rejected.
- SQLite/SQLAlchemy foreign keys protect the existence relationship; service validation protects same-type, depth, and expense-only rules that cannot be safely expressed against the parent row with a simple check constraint.

### Naming and order

Current global `(name, tx_type)` uniqueness is stricter than child scoping requires. A future migration should replace it with equivalent scope-aware uniqueness:

- parent name unique within `tx_type` among parent/root categories;
- child name unique within its `parent_category_id`;
- Income categories remain unique in the flat Income namespace.

SQLite permits multiple `NULL` values in ordinary unique constraints, so partial unique indexes are safer for parent/root uniqueness than adding only `(name, tx_type, parent_category_id)`.

`sort_position` controls child order, and parent order where needed. Stable tie-breaking is `(sort_position, name, id)`.

### Lifecycle recommendations

- H05 initially supports creation/edit/deactivation of child Expense categories through Settings.
- A child with transactions, planning history, or copied allocation history must not be hard-deleted.
- Deactivation is preferred and preserves identity/history.
- Deactivating a parent prevents new planning for that parent and new transaction selection for the parent or its children.
- Children under an inactive parent are not offered in Add Transaction even if their own `active` flag is true.
- Reactivating a parent does not erase inactive state of individual children.
- Moving a child is allowed only if it has no transaction items and no child allocation rows. After either history exists, movement between parents is blocked.
- A parent with active/inactive children must not be hard-deleted.
- Existing parents remain valid parent categories and are not fabricated into children.
- The current product has no category rename operation. Rename, if added later, must not change category identity or create a replacement row.

### Default descriptive text

Guidance such as “Diapers, Milk, Vaccine” remains help text. H05 migration/backfill must not parse or create `Susu`, `Pampers`, `Vaccine`, or equivalent rows from that text.

## Child budget allocation design

Recommended separate table:

```text
budget_child_allocations
- budget_period_id
- child_category_id
- planned_amount
```

Keys and constraints:

- primary key / unique key: `(budget_period_id, child_category_id)`;
- foreign key to `budget_periods`;
- foreign key to `categories`;
- check: `planned_amount >= 0`;
- service validation that `child_category_id` is an Expense child belonging to the submitted parent;
- service validation that all submitted active children belong to that parent;
- service validation that the complete active child set is present exactly once;
- service validation that the sum does not exceed the parent ceiling.

Do not reuse `BudgetCategoryLimit` for both parent ceilings and child allocations. Although the table can technically store any category ID, combining levels in one flat sum would make existing “sum all category limits” queries dangerous and invite planned double-counting. Keeping separate tables makes calculation intent explicit.

An explicit `parent_category_id` in `budget_child_allocations` is not recommended for the first implementation because the child category already identifies its parent. Persisting both requires synchronization and can diverge. The parent is derived from the submitted/read child record and validated in the service transaction.

Missing allocation rows represent zero. Do not persist explicit zero rows; a complete active-child save deletes/omits zero allocations, and Copy Previous skips them.

## Transaction classification design

Recommended: keep `TransactionItem.category_id` as the one stored classification ID and store the most specific selected category:

- parent-only Expense: `category_id = parent_id`;
- child-classified Expense: `category_id = child_id`;
- Income: unchanged flat Income category.

Parent identity is derived through `Category.parent_category_id`. No additional `parent_category_id` field is recommended in `TransactionItem` because:

- current items already have exactly one classification;
- duplicating parent and child IDs requires consistency enforcement on every write;
- child movement will be blocked after transaction history exists, so historical roll-up remains stable;
- overall Actual and KPI queries can continue to sum each item once.

Add Transaction UX:

```text
Expense Category [ Baby Needs ▼ ]
Expense Detail   [ Susu       ▼ ]  (optional)
```

Rules:

- Parent Expense category is required.
- Child selector is optional.
- If the selected parent has active children, show an option such as “Parent-only / Unclassified”.
- If the parent has no active children, hide or disable the child selector cleanly.
- Child options belong only to the selected parent.
- Changing the parent clears a selected incompatible child.
- The server revalidates parent, child existence, active state, Expense type, and parent membership.
- Parent-only transactions remain valid forever.
- Income and Transfer entry flows are unchanged.
- The expense item is still created atomically with the transaction, payments, and AccountMovements.

Historical display:

- records retain the stored category identity;
- an inactive category remains visible in History;
- a child item displays `Parent / Child`;
- a parent-only item displays `Parent / Parent-only` or `Parent / Unclassified`;
- no historical transaction is migrated to a child.

## Budget Cycle user flow

1. User opens Budgeting.
2. User selects a current/upcoming Budget Cycle.
3. Spending Overview shows parent ceilings, child allocation totals, actuals, and remaining.
4. User selects a parent category.
5. Editor loads the ceiling, active children, zero-capable allocations, actuals, and derived values.
6. User edits the ceiling and complete child allocation set.
7. Client displays Allocated and Unallocated from entered values.
8. Save submits one complete parent request.
9. Server validates identity, active state, non-negative values, complete child set, and `SUM(children) <= ceiling`.
10. One database transaction creates/updates the parent ceiling and child allocations.
11. Redirect/reload refreshes the overview and editor.
12. Switching category follows the unsaved-change prompt rule.

Empty/error states:

- no configured cycle: link to current Budget Cycle settings; GET remains read-only;
- configured but no cycle: offer the existing explicit Create Current Cycle POST action;
- selected historical cycle: overview/editor is read-only;
- no parent categories: compact Settings link;
- no children: show parent-only planning and suppress the child rows/selector;
- child sum exceeds ceiling: reject the entire request and show both total and ceiling;
- child over allocation: allow transaction, display negative child remaining/overspent;
- parent over ceiling: allow transaction, display negative parent remaining/overspent;
- inactive child with history: display read-only historical child actual, never an editable allocation for new plans;
- parent-only actual: show as an “Unclassified / Parent-only” component in the parent breakdown;
- duplicate/missing/tampered child IDs: reject atomically.

## Calculation contract

For Expense parent `P` in Budget Cycle `C`:

```text
Parent Ceiling:
PC(P,C) = BudgetCategoryLimit(P,C).amount_limit

Child Allocation:
CA(child,C) = BudgetChildAllocation(child,C).planned_amount

Allocated:
Allocated(P,C) = SUM(CA(child,C) for active/plannable children of P)

Unallocated:
Unallocated(P,C) = PC(P,C) - Allocated(P,C)

Parent-only Actual:
ParentOnlyActual(P,C) =
  SUM(TransactionItem.amount
      where Transaction is qualifying EXPENSE in C
        and TransactionItem.category_id = P)

Child Actual:
ChildActual(child,C) =
  SUM(TransactionItem.amount
      where Transaction is qualifying EXPENSE in C
        and TransactionItem.category_id = child)

Parent Actual:
ParentActual(P,C) =
  ParentOnlyActual(P,C)
  + SUM(ChildActual(child,C) for children of P)

Parent Remaining:
PC(P,C) - ParentActual(P,C)

Child Remaining:
CA(child,C) - ChildActual(child,C)

Overall Planned Spending:
SUM(PC(P,C) for parent Expense categories)

Overall Actual Spending:
SUM(each qualifying Expense TransactionItem.amount once)
```

If category filters or active-state filters are used for presentation, actual and KPI source queries must still be able to include inactive category history. Deactivation is presentation/lifecycle state, not deletion of historical amounts.

Explicit prohibitions:

- do not add child allocations to overall Planned Spending after adding parent ceilings;
- do not add parent actual to child actual for overall Actual Spending;
- do not join a child item through parent and separately join it as child in a KPI aggregate;
- do not count one `TransactionItem` more than once;
- do not copy actual, remaining, transactions, or AccountMovements.

## Copy Previous behavior

Recommended Copy Previous implementation:

- copy parent `BudgetCategoryLimit` values by parent category identity;
- copy child allocation values by child category identity;
- copy deliberate zero child allocation rows;
- copy child sort/order through the category master, not through allocation records;
- copy no actual, transaction, movement, remaining, or lifecycle state;
- validate that each copied child still exists and still belongs to its original parent;
- preserve current create-next-period idempotency.

Recommended default:

- copy active parents and their active children that remain valid for planning;
- omit inactive children from a new planning set;
- show a non-fatal summary if inactive planned rows were intentionally not copied.

The exact policy for previously planned but now inactive parents/children remains an open G00 decision. Whatever is approved must be deterministic and must not copy a child under a different parent.

## Proposed API and service contracts

Prefer server-rendered forms and existing redirect/error behavior. HTMX may be used only as progressive enhancement.

Conceptual reads:

```text
GET /budgeting?view_period_id=:period
 -> parent Spending Overview

GET /budgeting?view_period_id=:period&parent_category_id=:parent
 -> selected parent editor
```

Conceptual atomic write:

```text
POST /budgeting/periods/:period/parents/:parent/plan
parent_ceiling
child_category_id[]      # complete active child set
child_planned_amount[]   # same count/order
```

The current form architecture may choose hidden fields and repeated names rather than JSON. It must not require a client to perform one POST per child.

Validation order:

1. parse period and parent IDs;
2. verify period is current/upcoming and editable;
3. verify parent exists, is active, is Expense, and is a root;
4. parse all non-negative integers exactly;
5. reject duplicate, missing, unknown, inactive, non-child, or wrong-parent child IDs;
6. verify the submitted child set is complete for active children;
7. verify total child allocation is within parent ceiling;
8. begin/continue one service transaction;
9. upsert/delete the parent ceiling using existing zero-row convention;
10. upsert the complete child allocation set, including explicit zero where approved;
11. commit once or roll back all.

GET reads must not create periods, categories, or allocations. Repeated GET requests must leave the database fingerprint unchanged. POST retries should not create duplicate allocations because cycle/child identity is unique.

Child lifecycle conceptual services:

- create child: parent required, Expense parent, depth 2, scoped unique name, active by default;
- edit child: name/sort only while preserving ID; movement subject to history rule;
- deactivate/reactivate child: preserve rows/history;
- delete child: only if unused by transactions, cycle allocations, or future dependent history.

Transaction service contract:

- accept required parent ID and optional child ID for each Expense item;
- derive/store the most specific category ID;
- retain current `ItemInput` amount/description semantics;
- validate all items and payments before creating the transaction;
- roll back the full transaction, items, and movements on any validation failure.

## Schema migration and backfill strategy

No migration is created by this design task. Future H05-G01/G02 must approve and implement a separate migration.

Required backfill:

1. Add nullable `parent_category_id`. `sort_position` is deferred unless a later approved UI ordering requirement requires it.
2. Set all existing categories to `parent_category_id = NULL`.
3. Preserve every existing category ID, name, type, and active state.
4. Treat all existing Expense categories as parents.
5. Preserve all existing `BudgetCategoryLimit` rows as parent ceilings.
6. Preserve all existing `TransactionItem.category_id` rows unchanged.
7. Create the child allocation table but create no child allocation rows.
8. Do not infer children from category guidance or transaction descriptions.
9. Validate FK/reference integrity before and after migration.
10. Add new uniqueness/lifecycle constraints only after existing data passes them.

Rollback concept:

- Development/FAT migration rollback drops `budget_child_allocations`, removes hierarchy constraints/columns, and preserves original flat data;
- after child rows exist, downgrade requires an approved export/archive strategy and must not silently flatten child transaction classifications;
- Production rollback is not an ad hoc schema edit: restore only from the pre-deployment backup if approved gates and no-data-loss criteria are met;
- application rollback and schema rollback must be treated as a paired release decision.

## KPI and reporting integration

Current KPI Spending sums `TransactionItem.amount` once, filtered by actual transaction date. It does not need to change merely to support parent/child planning. Category roll-ups must join hierarchy for presentation only.

Budget Cycle Actual Spending similarly sums once, filtered by explicit `Transaction.budget_period_id`.

Recommended query strategy:

- calculate item actual once from the base Expense item rows;
- derive the effective parent ID in the application/query projection as:
  - child category -> `parent_category_id`;
  - parent-only category -> own `id`;
- group by effective parent for overview;
- group by stored category ID for child detail;
- sum base item rows directly for overall KPIs.

Avoid a parent/child Cartesian join that repeats one item in the aggregate.

## Desktop and mobile wireframes

Desktop, 1366 x 768:

```text
+--------------------------------------------------------------------------------+
| Budgeting                                Selected cycle: 25 Nov - 24 Dec 2026 |
| Cycle controls                                              [ Add Next Cycle ]  |
+--------------------------------------------------------------------------------+
| PLANNING SUMMARY                                                                |
| Planned Spending             Planned Saving              Total Planned           |
+--------------------------------------------------------------------------------+
| SPENDING OVERVIEW                                                               |
| Category        Ceiling       Child Allocated   Actual       Remaining          |
| Baby Needs      1,500,000       1,200,000        370,000       1,130,000 [>]     |
| Food              800,000         800,000        300,000         500,000 [>]     |
| Lifestyle         500,000         300,000        100,000         400,000 [>]     |
+--------------------------------------------------------------------------------+
| Category [ Baby Needs v ]                                                      |
| Budget Ceiling [ 1,500,000 ]                                                    |
| Susu [ 500,000 ]  Pampers [ 700,000 ]  Vaccine [ 0 ]                            |
| Allocated 1,200,000   Unallocated 300,000   Remaining 1,130,000                 |
|                                                              [ Cancel ] [ Save ]|
+--------------------------------------------------------------------------------+
```

Mobile, 390 x 844:

```text
+--------------------------------------+
| Budgeting                            |
| Selected cycle                       |
| Cycle actions (wrap)                 |
+--------------------------------------+
| Planning Summary                     |
| Spending / Saving / Total            |
+--------------------------------------+
| Spending Overview                    |
| Baby Needs                           |
| Ceiling       1,500,000              |
| Allocated     1,200,000              |
| Actual          370,000              |
| Remaining     1,130,000          [>] |
+--------------------------------------+
| Category [ Baby Needs v ]            |
| Budget Ceiling [ 1,500,000 ]         |
| Susu    [ 500,000 ]                  |
| Pampers [ 700,000 ]                  |
| Vaccine [       0 ]                  |
| Allocated / Unallocated / Remaining  |
| [ Cancel ]                           |
| [ Save Baby Needs ]                  |
+--------------------------------------+
```

Amounts remain right-aligned, labels remain visible, no sticky action layer may hide content, and Cancel/Save remain reachable without horizontal scrolling.

## Automated test plan

Required minimum automated coverage:

1. parent ceiling with no children;
2. partial child allocation and valid unallocated amount;
3. full child allocation;
4. child sum exceeds parent ceiling -> full request rejected;
5. parent-only transaction remains valid;
6. child transaction rolls up to parent once;
7. no double-count in Spending KPI or cycle actual;
8. child actual exceeds allocation -> negative remaining/overspent;
9. parent actual exceeds ceiling -> negative remaining/overspent;
10. Copy Previous copies planned parent/child values only;
11. existing parent transactions and categories remain valid after migration;
12. deactivated child preserves historical transaction and actual;
13. invalid child-parent combination rejected atomically;
14. repeated Budgeting GETs are read-only;
15. invalid child batch rolls back parent ceiling and every child row;
16. duplicate/missing child IDs rejected;
17. no grandchild creation;
18. Expense-only hierarchy enforcement;
19. move with transaction/allocation history blocked;
20. zero child allocation survives where policy requires;
21. current v1 regression remains `137 passed / 0 failed` or the then-current accepted baseline.

## Manual FAT scenario

### Baby Needs

Parent ceiling:

```text
Baby Needs = Rp1,500,000
```

Children:

```text
Susu     = Rp500,000
Pampers  = Rp700,000
Vaccine  = Rp0
```

Expected planning:

```text
Allocated   = Rp1,200,000
Unallocated = Rp300,000
Total Planned contribution = Rp1,500,000
```

Transactions:

```text
Susu Expense                    Rp120,000
Pampers Expense                 Rp250,000
Parent-only Baby Needs Expense   Rp50,000
```

Expected:

```text
Susu actual            Rp120,000
Pampers actual         Rp250,000
Parent-only actual      Rp50,000
Parent actual          Rp420,000
Parent remaining     Rp1,080,000
Overall Spending change  Rp420,000, exactly once
```

### Lifestyle

Parent ceiling:

```text
Lifestyle = Rp500,000
```

Children:

```text
Jajan   = Rp50,000
Netflix = Rp100,000
```

Expected:

```text
Allocated   = Rp150,000
Unallocated = Rp350,000
Total Planned contribution = Rp500,000
```

## Dependencies, risks, and controls

Dependencies:

- H04-01 visual acceptance and any accepted Budgeting layout corrections;
- current v1 database backup and integrity verification;
- schema/migration approval;
- child category lifecycle design;
- Add Transaction selector behavior;
- query/regression updates.

Risks:

- planned double-count if child allocations are summed with parent ceilings;
- actual double-count if a parent/child join emits one item twice;
- historical roll-up instability if a child is moved after allocations/transactions exist;
- category deactivation hiding historical actuals;
- SQLite uniqueness/backfill behavior with nullable parent IDs;
- an unsaved selector switch losing user input;
- malformed partial form submissions updating only some child rows;
- accidental creation of children from descriptive guidance;
- overloading `BudgetCategoryLimit` so existing Copy Previous and summaries become ambiguous.

Controls:

- separate parent ceiling and child allocation storage;
- one stored classification ID per transaction item;
- block post-history child movement;
- parent/child service validation plus database constraints where practical;
- one atomic save per parent;
- regression assertions on KPI, cycle actual, and database row counts;
- explicit GET fingerprint/read-safety checks;
- isolated FAT before Production deployment;
- no Production change until all H05 gates pass.

## Locked decisions

- Overview + Category Selector + Child Allocation Editor.
- Maximum depth: parent -> child only.
- H05 v1.1 scope: Expense categories only.
- Parent category = Budget Cycle ceiling.
- Child category = allocation breakdown.
- Child allocations do not add to Planned Spending.
- `SUM(child allocations) <= parent ceiling`.
- Unallocated is valid.
- Parent-only transactions remain valid.
- Transactions contribute exactly once to actuals/KPIs.
- Child and parent overspending are allowed and displayed, not silently re-budgeted.
- Unsaved selector change requires Stay/Discard; it never auto-saves.
- Save is atomic; Cancel performs no POST.
- No implementation, migration, database modification, or Production change occurs during design.

## H05-G00 approved decisions

H05-G00 is **PASS / LOCKED**:

1. H05 is post-v1 / v1.1 design scope.
2. Release order is H04 correction/manual acceptance -> H05 -> H02/H03 only if separately approved.
3. Inactive children are omitted from Copy Previous.
4. A missing child allocation means zero; explicit zero rows are not persisted by default.
5. Settings terminology is Category -> Subcategories, with Add/Edit/Deactivate.
6. Desktop renders Spending Overview above and Selector + Editor below.
7. Historical rows preserve category identity; any future rename/label-format decision remains implementation design.
8. Exact server-rendered controls/routes remain implementation design within the locked conceptual contract.
9. Schema uniqueness replacement is covered by the H05-G01 partial-index recommendation.

## Implementation gates

These gates are proposed and not executed:

- **H05-G00 Domain Specification Approval** — approve this contract, open decisions, and version scope.
- **H05-G01 Schema/Migration Design Approval** — approve hierarchy, allocation table, constraints, backfill, and rollback.
- **H05-G02 Models and Migration in Development** — implement schema only in Development/test environments.
- **H05-G03 Domain Services and Validation** — category lifecycle, transaction classification, atomic parent/child planning.
- **H05-G04 Budgeting UI** — Spending Overview, selector, editor, validation feedback, unsaved handling.
- **H05-G05 Transaction Classification UI** — parent plus optional child selector in Expense flow.
- **H05-G06 Copy Previous and Reporting** — planned copying, roll-ups, History, and no-double-count queries.
- **H05-G07 Automated Regression** — new tests and complete existing regression.
- **H05-G08 Isolated FAT** — Baby Needs/Lifestyle scenarios in isolated data.
- **H05-G09 Manual Desktop/Mobile Acceptance** — 1366 x 768 and 390 x 844.
- **H05-G10 Production Backup and Deployment Approval** — validated backup, approved migration/deployment plan.
- **H05-G11 Production Smoke and Release Acceptance** — final smoke, release acceptance, and post-release baseline update.

Next safe gate: **H05-G00 Domain Specification Approval**

No H05 implementation gate has been started.

# H05-G01 — Schema and Migration Design

## Gate status

- H05-G00: **PASS / LOCKED**
- H05-G01: **PASS / LOCKED**
- H05: **NOT IMPLEMENTED**
- Alembic migration: **NOT CREATED**
- Production v1: **READY / UNCHANGED**

This section approves a future design direction only. It does not change SQLAlchemy models, routes, services, templates, CSS, JavaScript, Alembic files, or SQLite databases.

## Verified current schema

Current migration chain:

```text
edb19e8d8bed  Initial schema v1.1
 -> b68d07c2727a  Savings Goals planning v1.2
```

Relevant `Category` schema:

```sql
CREATE TABLE categories (
    id INTEGER NOT NULL,
    name VARCHAR(100) NOT NULL,
    tx_type VARCHAR(7) NOT NULL,
    active BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_category_name_type UNIQUE (name, tx_type)
);
```

Relevant `BudgetPeriod` / `BudgetCategoryLimit` schema:

```sql
CREATE TABLE budget_periods (
    id INTEGER NOT NULL,
    budget_config_id INTEGER NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    overall_limit INTEGER NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_budget_overall_nonnegative CHECK (overall_limit >= 0),
    CONSTRAINT ck_budget_period_dates CHECK (start_date <= end_date),
    FOREIGN KEY(budget_config_id) REFERENCES budget_configs (id),
    CONSTRAINT uq_budget_period_start UNIQUE (budget_config_id, start_date)
);

CREATE INDEX ix_budget_period_dates
ON budget_periods (start_date, end_date);

CREATE TABLE budget_category_limits (
    budget_period_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    amount_limit INTEGER NOT NULL,
    PRIMARY KEY (budget_period_id, category_id),
    CONSTRAINT ck_category_limit_nonnegative CHECK (amount_limit >= 0),
    FOREIGN KEY(budget_period_id) REFERENCES budget_periods (id) ON DELETE CASCADE,
    FOREIGN KEY(category_id) REFERENCES categories (id)
);
```

Relevant `TransactionItem` schema:

```sql
CREATE TABLE transaction_items (
    id INTEGER NOT NULL,
    transaction_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    description VARCHAR(500),
    amount INTEGER NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_item_amount_positive CHECK (amount > 0),
    FOREIGN KEY(category_id) REFERENCES categories (id),
    FOREIGN KEY(transaction_id) REFERENCES transactions (id) ON DELETE CASCADE
);

CREATE INDEX ix_item_transaction ON transaction_items (transaction_id);
CREATE INDEX ix_item_category ON transaction_items (category_id);
```

Current constraints/index findings:

- `categories` has one auto-index supporting `(name, tx_type)`.
- `budget_category_limits` has only its composite primary-key index `(budget_period_id, category_id)`.
- `transaction_items.category_id` is already indexed by `ix_item_category`.
- Existing `budget_periods` have `ix_budget_period_dates`.
- SQLite schema FKs are declared, including category and BudgetPeriod references.
- A direct read-only SQLite probe reports `PRAGMA foreign_keys = 0`; neither `app/db.py` nor the current Alembic `env.py` installs a connection event to enable it.
- Therefore future H05 work must explicitly test runtime FK enforcement. Declaring FKs in a migration is not sufficient evidence that runtime SQLite connections enforce them.

Current lifecycle/service constraints:

- category deletion is blocked if a `TransactionItem` or `BudgetCategoryLimit` references it;
- category deactivation is allowed and preserves history;
- inactive categories are rejected for new transactions;
- `update_spending_plan` accepts a complete set of active Expense categories and deletes a zero parent limit;
- Copy Previous copies `BudgetCategoryLimit` values without actuals;
- H05 child allocation will need its own existence/active/parent checks.

## Exact target schema

### A. `categories`

Proposed migration-backed field:

```text
parent_category_id INTEGER NULL
```

Proposed relationship:

```text
categories.parent_category_id
 -> categories.id
```

Required semantics:

- `NULL` means parent/root category.
- A child points to exactly one parent.
- A row cannot reference itself.
- Only Expense hierarchy is accepted by H05 services.
- A child and parent must share `tx_type = EXPENSE`.
- A child may not reference another child; therefore maximum depth is 2.
- A parent may have zero or more children.
- `ON DELETE` should remain the conservative default/NO ACTION: category deletion must be blocked by child references when FK enforcement is active.

Proposed database constraints where safe:

```text
FOREIGN KEY(parent_category_id) REFERENCES categories(id)
CHECK(parent_category_id IS NULL OR parent_category_id <> id)
```

The self-parent check can be expressed in SQLite. Same-`tx_type`, no grandchildren, and no circular relationship beyond self-reference require row-to-row service validation. Production code must validate these rules before commit even if future triggers or checks are considered.

No `sort_position` field is approved for the migration baseline. Current category and plan reads already sort by `Category.name`; there is no current drag/reorder requirement. Alphabetical `name` plus `id` tie-break is sufficient unless H05-G00 explicitly approves user-controlled ordering later.

### B. scoped category uniqueness

The current global unique constraint `(name, tx_type)` is stricter than the locked child-name rule. Replace it during the category-table rebuild with:

```text
UNIQUE/partial index roots:
WHERE parent_category_id IS NULL
ON (name, tx_type)

UNIQUE/partial index children:
WHERE parent_category_id IS NOT NULL
ON (parent_category_id, name)
```

This retains unique root names for the existing parent/Income namespace while permitting the same child name under different parents. Partial indexes are required because SQLite `UNIQUE(name, tx_type, parent_category_id)` does not enforce uniqueness for rows where `parent_category_id IS NULL`.

Implementation must use a batch/table-rebuild-compatible Alembic strategy rather than assuming SQLite can add the FK and replace the named unique constraint with ordinary `ALTER TABLE`.

### C. `budget_category_limits`

Keep the existing table and columns unchanged:

```text
PRIMARY KEY (budget_period_id, category_id)
amount_limit >= 0
FK budget_period_id -> budget_periods.id ON DELETE CASCADE
FK category_id -> categories.id
```

H05 semantic use:

- only parent/root Expense categories produce parent ceilings;
- missing row means parent ceiling zero;
- existing pre-H05 rows remain parent ceilings;
- child allocation rows must never be inserted into this table.

Keeping this boundary avoids changing all current planned-spending sums and prevents child allocations from increasing Planned Spending.

### D. `budget_child_allocations`

Proposed exact table:

```text
budget_child_allocations
    budget_period_id  INTEGER NOT NULL
    child_category_id INTEGER NOT NULL
    planned_amount    INTEGER NOT NULL

PRIMARY KEY (budget_period_id, child_category_id)
CHECK (planned_amount >= 0)
FOREIGN KEY (budget_period_id)
    REFERENCES budget_periods(id) ON DELETE CASCADE
FOREIGN KEY (child_category_id)
    REFERENCES categories(id)
```

No surrogate `id` is proposed. Repository conventions already use composite primary keys for `BudgetCategoryLimit` and `SavingsGoalAllocation`, and the table has one natural row identity: cycle plus child category. The primary key also provides the required uniqueness.

No `parent_category_id` is duplicated in this table. The parent derives from `categories.parent_category_id`, preventing a child allocation row from carrying a second parent identity that can diverge.

Missing row means planned zero. A zero `planned_amount` row is not required and future save logic should remove zeros unless a later approved UI contract demonstrates otherwise.

### E. `transaction_items`

No schema change is approved:

```text
transaction_items.category_id
```

remains the only category classification:

- parent-only Expense -> parent ID;
- classified Expense -> child ID;
- Income -> existing Income category ID.

The existing `ix_item_category` supports child actual grouping and category-history lookups. No redundant `parent_category_id` or `child_category_id` is added.

## ER relationship

```text
categories (root/parent)
    1 <------ 0..* categories (child)
    |
    +------ 0..* budget_category_limits ------ 1 budget_periods
    |
    0..* transaction_items (category_id)

categories (child)
    |
    +------ 0..* budget_child_allocations ---- 1 budget_periods
```

Each child has one parent. Each parent cycle can have one `BudgetCategoryLimit` ceiling. Each child cycle can have zero or one `BudgetChildAllocation` row. Each Expense item stores either a parent or child category and remains one item amount.

## Upgrade sequence

Proposed revision:

```text
after b68d07c2727a
```

Revision generation and execution are future H05-G02 work and are not performed in this gate.

1. Capture and verify a validated Production backup outside the database.
2. Assert Alembic head is `b68d07c2727a` and `alembic check` is clean.
3. Verify SQLite integrity and FK references.
4. In a SQLite batch/table rebuild, add nullable `categories.parent_category_id`.
5. Add the self-FK to `categories.id` and self-reference check.
6. Remove/replace `uq_category_name_type` with the proposed partial unique indexes for roots and children.
7. Preserve all existing category IDs, names, types, active values, item references, and limit references.
8. Ensure every existing category has `parent_category_id = NULL`.
9. Create `budget_child_allocations` with the composite PK, non-negative check, and FKs.
10. Add an index on `budget_child_allocations.child_category_id` only if FK-reference/delete and child-actual planning queries justify it; the composite PK already begins with `budget_period_id`.
11. Create an index on `categories.parent_category_id` for parent-to-child loading.
12. Do not add a separate `budget_period_id` index: the composite PK already begins with that column.
13. Run `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, Alembic current/check, compatibility queries, and the approved migration tests.
14. Do not stamp, alter, or backfill child identities from descriptive text.

The migration must not:

- create Milk, Diapers, Vaccine, Susu, Jajan, Netflix, or any other Subcategory;
- create a `budget_child_allocations` row;
- update `TransactionItem.category_id`;
- update `BudgetCategoryLimit`;
- rewrite Production data other than adding the new nullable hierarchy column and schema objects.

## Data preservation and backfill

Before:

```text
Baby Needs
guidance: Diapers, Milk, Vaccine
BudgetCategoryLimit: Rp1,500,000
TransactionItem may reference Baby Needs
```

After schema migration only:

```text
Baby Needs
parent_category_id = NULL
BudgetCategoryLimit = Rp1,500,000
TransactionItem.category_id = Baby Needs
budget_child_allocations = no rows
```

No `Milk`, `Diapers`, `Vaccine`, `Susu`, or `Pampers` category is created automatically. Guidance is descriptive text, not authoritative master data.

Only later explicit Settings/API actions may create:

```text
Baby Needs
├── Susu
├── Pampers
└── Vaccine
```

Only later explicit plan saves may create:

```text
Susu = Rp500,000
Pampers = Rp700,000
```

with:

```text
Allocated = Rp1,200,000
Unallocated = Rp300,000
```

## Query and calculation impact

Parent Planned:

```sql
SUM(budget_category_limits.amount_limit)
```

restricted to root Expense categories and the selected period. Child allocations are never included in this query.

Child Allocated:

```text
SUM(budget_child_allocations.planned_amount)
for active/plannable children of the selected parent and period
```

Unallocated:

```text
parent ceiling - child allocated
```

Child Actual:

```text
SUM(transaction_items.amount)
JOIN transactions
WHERE transaction is qualifying Expense
  AND transaction_items.category_id = child.id
```

Parent-only Actual:

```text
SUM(transaction_items.amount)
JOIN transactions
WHERE transaction is qualifying Expense
  AND transaction_items.category_id = parent.id
```

Parent Actual:

```text
Parent-only Actual + SUM(actual for direct children)
```

Overall Spending remains authoritative from the current KPI-style query:

```sql
SUM(transaction_items.amount)
JOIN transactions
WHERE transactions.tx_type = 'EXPENSE'
  AND transactions.tx_date BETWEEN start_date AND end_date;
```

Do not calculate Overall Spending by summing parent roll-ups. The base item query counts one item once and does not require a category hierarchy join for the final total.

Budget Cycle Actual remains:

```text
SUM(each qualifying Expense TransactionItem amount once)
WHERE Transaction.budget_period_id = selected cycle
```

Parent roll-up queries may derive the effective parent with a hierarchy join for presentation, but any aggregation must start from one row per `TransactionItem`.

## Copy Previous impact

Future Copy Previous must run inside the existing period-creation transaction:

1. Preserve current next-period overlap and idempotency checks.
2. Copy current valid parent `BudgetCategoryLimit` rows.
3. Read the previous cycle's `budget_child_allocations`.
4. For each row with `planned_amount > 0`, load the child category.
5. Copy only if the child still exists, is active, has Expense type, and still belongs to the same parent.
6. Insert one row keyed by the new cycle and child.
7. Omit inactive, moved, missing, or zero-allocation children.
8. Never copy Actual, Transaction, TransactionItem, AccountMovement, Remaining, or calculated aggregate.
9. If the next period already exists, return its ID without duplicating either parent or child planned rows.

The existing parent Copy Previous query must not blindly copy a `BudgetCategoryLimit` for a child. Future services must filter ceilings to root categories.

## Atomic allocation validation

The future one-parent save request validates all values in one transaction:

1. period exists and is editable;
2. parent is active root Expense category;
3. parent ceiling is non-negative;
4. child IDs are active direct children of that parent and unique;
5. submitted child set is complete for active children where the current contract requires completeness;
6. every child amount is non-negative;
7. sum of non-missing/positive child amounts is at most the parent ceiling;
8. upsert/delete the parent ceiling and all child allocations;
9. commit once, otherwise roll back every row.

Zero allocation rows are omitted/deleted. A missing child allocation is interpreted as planned zero in reads and Copy Previous.

## Index and performance strategy

Proposed indexes:

| Table / key | Decision | Reason |
|---|---|---|
| `categories(parent_category_id)` | **APPROVE** | Loads child selector and direct-child editor rows. |
| `budget_child_allocations(budget_period_id, child_category_id)` | **PK / UNIQUE** | Natural cycle-child identity and period-first child-allocation lookup. |
| `budget_child_allocations(child_category_id)` | **APPROVE with FK/query validation** | Supports child lifecycle checks and reference deletion validation. |
| `budget_child_allocations(budget_period_id)` | **NO separate index** | Covered by the composite primary-key prefix. |
| `transaction_items(category_id)` | **KEEP existing** | Already exists as `ix_item_category`; no new index required. |
| `transaction_items(transaction_id)` | **KEEP existing** | Existing transaction joins and cascades. |

Dataset scope is local/single-user SQLite. No speculative aggregate, description, or allocation-amount indexes are approved.

## Downgrade, application rollback, and restore

### Application rollback

- Return to the pre-H05 application version without running a schema downgrade.
- Safe only if the old application can tolerate extra nullable/category columns and an extra allocation table.
- Old services must not misread or sum `budget_child_allocations`; current code does not reference that table.
- Child `TransactionItem.category_id` values can still resolve as categories, but pre-H05 flat UI may not present them correctly. Application rollback after H05 data exists requires an explicit compatibility plan.

### Schema downgrade

An automatic Alembic downgrade can:

1. drop `budget_child_allocations`;
2. restore the pre-H05 category uniqueness/index shape;
3. remove `parent_category_id`;
4. preserve original v1 category rows only in an explicitly tested mapping.

This is not data-loss-free if H05 data exists:

- child categories would lose hierarchy meaning;
- child allocation rows would be dropped;
- transaction items that reference children would become flat child records or require a parent-remapping decision;
- remapping a child transaction to its parent changes category history and is not approved implicitly.

Therefore the downgrade must reject or clearly quarantine:

- any child category;
- any child allocation;
- any TransactionItem referencing a child.

If migration tooling cannot safely preserve those identities, downgrade is not authoritative after H05 use. A tested backup/restore is the approved catastrophic rollback.

### Database restore

Before Production migration:

- create and validate a fresh Production SQLite `.backup`;
- prove the restore copy with integrity, FK checks, and expected Alembic revision;
- record the exact backup hash;
- stop/coordinate writes for the maintenance window;
- on catastrophic failure, roll back application and restore the approved pre-migration database rather than improvising row transformations.

Production backup plus tested restore remains the authoritative rollback mechanism. A restore boundary intentionally discards post-backup H05 writes; release acceptance must define that maintenance/data-loss window.

## Migration test plan

Future tests, not executed by this design gate:

### Upgrade

1. Upgrade a clean v1.2 test copy.
2. Preserve every Category ID, name, type, and active flag.
3. Verify every migrated category has `parent_category_id IS NULL`.
4. Preserve all `BudgetCategoryLimit` rows and values.
5. Preserve every `TransactionItem.category_id`.
6. Verify no child category was fabricated.
7. Verify no child allocation row was fabricated.
8. Run `integrity_check = ok`.
9. Run `foreign_key_check` with FK enforcement appropriately enabled; result must be empty.
10. Verify Alembic head equals the approved H05 revision.

### Compatibility

11. Existing parent-only transaction still renders and contributes once.
12. Existing Spending Plan and KPI values are byte-for-byte unchanged in meaning.
13. Existing Copy Previous still copies parent ceilings.
14. Repeated Budgeting GETs leave a test database fingerprint unchanged.

### Constraints and validation

15. Self-parent rejected.
16. Parent-child type mismatch rejected.
17. Grandchild/depth > 2 rejected by service.
18. Circular hierarchy rejected.
19. Duplicate cycle/child allocation rejected.
20. Negative allocation rejected.
21. Child allocation sum above parent ceiling rejected atomically.
22. Missing/duplicate child ID in complete save rejected.
23. Child with transaction/allocation history cannot move parent.
24. FK deletion behavior is proven with `PRAGMA foreign_keys=ON`.

### Rollback

25. Downgrade is tested before any H05 child data exists.
26. Attempted downgrade with child/allocation/child-transaction data follows the approved reject/quarantine behavior.
27. A pre-migration backup is restored into isolated storage and passes the same schema/data checks.

## G01 decision matrix

| # | Decision | Status | Rationale |
|---|---|---|---|
| 1 | `categories.parent_category_id` nullable self-FK | **APPROVE** | Required normalized parent identity; all existing rows remain roots. |
| 2 | `categories.sort_position` | **CHANGE — DEFER** | Current order is alphabetical and no ordering requirement is approved. Add only in a later gate if a real UI order requirement is accepted. |
| 3 | Separate `budget_child_allocations` table | **APPROVE** | Prevents child allocation from being confused with parent ceiling sums. |
| 4 | No parent ID duplicate in allocation | **APPROVE** | Parent derives from child category and cannot diverge. |
| 5 | `TransactionItem.category_id` = most-specific classification | **APPROVE** | Preserves one classification and one actual amount per item. |
| 6 | No `TransactionItem` schema change | **APPROVE** | Existing field and `ix_item_category` support the design. |
| 7 | Existing categories backfill as roots | **APPROVE** | Preserves all v1 behavior and IDs without reinterpretation. |
| 8 | No automatic child creation | **APPROVE** | Guidance text is non-authoritative descriptive text. |
| 9 | Missing child allocation = zero | **APPROVE** | Matches current missing-parent-limit behavior and avoids unnecessary zero rows. |
| 10 | Inactive child not copied forward | **APPROVE** | Future cycles accept only currently valid active planning identities. |
| 11 | Migration rollback policy | **APPROVE with limitation** | Schema downgrade is safe only before H05 data; afterward backup/restore is authoritative. |
| 12 | Proposed indexes | **APPROVE** | Add parent FK lookup and child lifecycle lookup; reuse PK prefixes and existing item index. |

## Risk register

| ID | Risk | Likelihood | Impact | Mitigation | Validation gate | Rollback concept |
|---|---|---|---|---|---|---|
| R1 | KPI double-counting | Medium | Critical | Keep base `TransactionItem.amount` aggregate authoritative; parent roll-up separate from total | H05-G06/G07 | Application rollback; restore if post-migration data is unsafe |
| R2 | Parent/child inconsistent relationship | Medium | High | Normalize parent reference, validate type/depth/membership, block post-history moves | H05-G03/G07 | Rollback full parent save; reject downgrade with H05 data |
| R3 | Copy Previous copies stale child | Medium | High | Require active child, same parent, positive allocation, and existing category | H05-G06/G07 | Restore prior period rows; rerun planned-only copy |
| R4 | Historical transaction/category mutation | Medium | Critical | Preserve IDs; deactivate; block hard delete and post-history moves | H05-G03/G07/G08 | Isolated backup/restore; no schema rewrite in place |
| R5 | Unsafe downgrade loses H05 data | High after use | Critical | Reject/quarantine downgrade with H05 data; backup + tested restore mandatory | H05-G10 | Database restore, not row-remapping downgrade |
| R6 | Guidance text mistaken for child master | Medium | High | No parser/backfill from `CATEGORY_GUIDANCE` or descriptions | H05-G01/G02/G07 | Revert mistaken Development migration data; Production restore |
| R7 | User-facing Category/Subcategory mismatch | Medium | Medium | Reserve Parent/Child for internal model; use Category/Subcategory in UI | H05-G04/G09 | UI-only correction under change control |
| R8 | Accidental Production modification | Low with gate control | Critical | Design/future Development migration only; explicit DB hash and URL checks; isolated FAT | Every H05 gate | Stop; restore validated backup if a boundary is violated |
| R9 | Declared SQLite FKs are not enforced | High if unchanged | Critical | Add/approve a runtime FK-enable mechanism and test it before accepting FK safety | H05-G02/G07 | Application/service validation; restore approved pre-migration backup |

## Remaining items for final G01 approval

1. The partial unique-index approach is locked by H05-G01B.
2. Development/test/Alembic FK enforcement is implemented and validated by H05-G01A; Production FK rollout remains a separate deployment gate.
3. The child-reference lookup index is locked by H05-G01B for lifecycle/deletion validation.
4. Inactive-child historical retention and no-new-allocation behavior is locked by H05-G01B.
5. Approve the release data-loss window accepted for a Production backup/restore rollback.

Next safe gate: **H05-G01 Schema/Migration Design Approval**

## H05-G01 targeted evidence — SQLite foreign-key enforcement

Date: 19 Nov 2026

### Result

The earlier `PRAGMA foreign_keys = 0` was not limited to the standalone `sqlite3` inspection connection. It is also the current SQLAlchemy/FastAPI and Alembic-equivalent runtime state.

Verified read-only evidence:

| Connection path | Disposable/target state | `PRAGMA foreign_keys` |
|---|---|---:|
| Standalone `sqlite3` | Development DB, read-only inspection | `0` |
| Application SQLAlchemy engine | Disposable Development copy through the same `app.db.engine` path | `0` |
| Application ORM session | Same disposable copy through `SessionLocal` | `0` |
| Test fixture-equivalent engine | In-memory SQLAlchemy engine matching `tests/conftest.py` | `0` |
| Alembic-equivalent online engine | Disposable Development copy through `engine_from_config` / `NullPool` | `0` |
| Production container SQLAlchemy engine | Read-only pragma query only; no write or setting change | `0` |

Repository findings:

- `app/db.py` creates the application engine with only `connect_args={"check_same_thread": False}`.
- No SQLAlchemy `connect` event or other listener executes `PRAGMA foreign_keys=ON`.
- `tests/conftest.py` creates a separate in-memory engine with no FK-enabling event.
- `migrations/env.py` creates the online Alembic connection with `engine_from_config` and `NullPool`, with no FK-enabling listener.
- The Production container uses `DATABASE_URL=sqlite:////data/pocket_ledger.db` and loads the same application engine path.

Disposable-copy hashes remained unchanged before and after both reads:

```text
3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
```

### G01 impact

**Prerequisite blocker for H05-G02.**

H05-G02 must not add hierarchy/allocation models or run a migration until future implementation work:

1. designs and approves one SQLite foreign-key enablement mechanism for application connections;
2. applies the equivalent policy to migration/test connections;
3. verifies `PRAGMA foreign_keys=1` on every relevant disposable connection;
4. proves invalid FK operations fail;
5. proves the existing v1 schema and clean test suite remain valid;
6. runs only against Development/test databases before any Production gate.

Declaring FKs in H05 DDL does not satisfy this prerequisite. Service-level validation remains required for parent/child type, depth, cycles, and atomic aggregate limits even after FK enforcement is enabled.

H05-G01 remains **DESIGN REVIEW ONLY**. No code, pragma, database, migration, Production container, Caddy configuration, or firewall configuration was changed by this evidence review.

# H05-G01A — SQLite Foreign-Key Enforcement

## Status

- H05-G01A: **PASS**
- H05-G01: **PASS / LOCKED**
- H05-G02: **CURRENT at G01A record time; superseded by PASS below**
- H05: **NOT IMPLEMENTED**
- Alembic migration: **NOT CREATED**
- Production v1: **READY / UNCHANGED**

H05-G01A resolves the Development/test prerequisite that application, test, and Alembic SQLite connections must enable foreign-key enforcement. It does not approve or execute H05-G02, create an H05 migration, or deploy the change to Production.

## Root cause

SQLite foreign-key enforcement is connection-local. The repository declared FK relationships in schema/ORM metadata, but neither the application engine, test fixture engine, nor Alembic online engine registered a connection listener to execute `PRAGMA foreign_keys=ON`.

The Production, Development, FAT, H01, and restore-test schemas had no pre-existing orphan rows, so enabling enforcement did not require repair or data rewriting.

## Files changed

- `app/db.py`
- `migrations/env.py`
- `tests/conftest.py`
- `tests/test_db_foreign_keys.py`
- `docs/Internal_Pocket-Ledger_Implementation-Runbook_v1.2_20261117.md`

## Pre-change data audit

Every audited database returned:

- `PRAGMA integrity_check` = `ok`
- `PRAGMA foreign_keys` = `0`
- `PRAGMA foreign_key_check` = empty
- orphan count = `0`

Audited read-only:

- `production-data/pocket_ledger.db`
- `data/pocket_ledger.db`
- `data/pocket_ledger_fat.db`
- `data/pocket_ledger_delete_refat.db`
- `restore-test/pocket_ledger.db`
- disposable copy `/tmp/pocket-ledger-h05-g01a-review.db`

No remediation was necessary. No FK pragma was changed on a protected database.

## Enforcement design

`app/db.py` now provides one SQLAlchemy engine helper:

- applies only when `target_engine.dialect.name == "sqlite"`;
- listens to every new DBAPI `connect` event;
- executes `PRAGMA foreign_keys=ON`;
- preserves the existing `check_same_thread=False` connection argument;
- preserves `DATABASE_URL` behavior;
- does not catch or suppress listener failures;
- adds no dependency.

The helper is applied to:

- the application engine before `SessionLocal` is used;
- the isolated test engine before schema creation;
- the Alembic online engine before its first connection.

Alembic offline SQL generation has no live DBAPI connection on which to set the pragma; enforcement is applied to the actual online migration connection where FK behavior matters.

## Verified enforcement

| Connection path | `PRAGMA foreign_keys` |
|---|---:|
| Application SQLAlchemy engine | `1` |
| `SessionLocal` session | `1` |
| Test fixture engine/session | `1` |
| Alembic-equivalent online engine | `1` |

Disposable Alembic checks:

- Alembic current: `b68d07c2727a (head)`
- Alembic check: `No new upgrade operations detected`
- `PRAGMA foreign_key_check`: empty

## Focused FK tests

New focused coverage proves:

1. application engine returns `foreign_keys=1`;
2. `SessionLocal` returns `foreign_keys=1`;
3. test fixture returns `foreign_keys=1`;
4. valid existing foreign-key relationships commit;
5. an invalid TransactionItem category FK raises `IntegrityError`;
6. the failed transaction is rolled back without a partial Transaction row;
7. `PRAGMA foreign_key_check` returns no rows;
8. existing parent-only Expense behavior remains valid.

Focused FK result: **4 passed**.

## Compatibility validation

Focused compatibility result:

- **123 passed**
- Budget Cycle, Budgeting, Categories, Savings, Transactions, Settings, and existing web flows covered.

Full regression result:

- **141 passed / 0 failed**
- previous baseline: 137 passed / 0 failed
- increase: 4 focused FK-enforcement tests

Repeated GET read-safety:

- five Budgeting GET requests returned HTTP 200;
- Dashboard, Add Transaction, History, Budgeting, and Settings returned HTTP 200;
- disposable DB SHA-256 before: `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`
- disposable DB SHA-256 after: `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`
- fingerprint unchanged.

Disposable compatibility state:

- integrity_check: `ok`
- foreign_key_check: empty
- Alembic revision: `b68d07c2727a`
- category identities/count preserved: 11 category rows with existing IDs
- 7 account rows preserved
- no transaction, item, or movement data was added to the source Development database.

## Protected database safety

Before/after hashes remained:

- Production `7ba2147a1872fa65587f438fdabeab8a6164bf04f3ef6ba249626149da0ee669`
- Development `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`
- FAT `d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169`
- H01 `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb`
- Restore-test `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b`

The running Production container was not rebuilt, restarted, or reconfigured. Its in-memory/code version remains the prior Production deployment. Production FK rollout, backup, smoke, and rollback gates are separate from H05-G01A.

No H05 model, UI, service, migration, or domain implementation was added.

## Open items

- H05-G01 final schema/migration design review and approval.
- H05 migration-time FK event behavior must be covered again by the future approved migration tests.
- Production rollout of FK enforcement remains a separate gated deployment.

Next safe gate: **H05-G01 Final Schema/Migration Design Approval**

# H05-G01B — Category Uniqueness Design Lock

Status: **DESIGN ONLY / LOCKED**

H05-G00 remains **PASS / LOCKED**. H05-G01A remains **PASS**. H05-G01 is **PASS / LOCKED** following the final G01 review. The H05-G02 record below is Development/test schema work only. Production v1 remains **READY / UNCHANGED**.

## Category uniqueness

The current SQLite table-level constraint:

```text
UNIQUE(categories.name, categories.tx_type)
```

is replaced conceptually during the future hierarchy migration by two scoped partial unique indexes:

```sql
CREATE UNIQUE INDEX uq_category_root_name_type
ON categories(name, tx_type)
WHERE parent_category_id IS NULL;

CREATE UNIQUE INDEX uq_category_child_parent_name
ON categories(parent_category_id, name)
WHERE parent_category_id IS NOT NULL;
```

Locked behavior:

1. Root category names are unique per transaction type.
2. Child/Subcategory names are unique within their parent Category.
3. The same child name may exist under different parents.
4. Normalization/case-folding behavior remains the existing exact-name policy unless a separate category-naming policy is approved.
5. Income categories remain roots and continue to use the root uniqueness rule.
6. H05 service validation must also enforce the indexes' intended rules because SQLite FK/uniqueness errors may be encountered as `IntegrityError`.

Verification:

- `data/pocket_ledger.db`: no duplicate `(name, tx_type)` rows.
- Production, FAT, H01, and restore-test copies: no duplicate `(name, tx_type)` rows.
- Therefore all existing categories satisfy the future root index without rename/data repair.
- Local SQLite version `3.46.1`; no `OMIT_*_PARTIAL` build indicator is present.
- SQLite partial unique indexes are compatible with the verified runtime version.

## Existing constraint migration handling

The existing `uq_category_name_type` is a table-level named unique constraint and is physically represented by SQLite as an auto-index. SQLite does not support dropping that table constraint with ordinary `ALTER TABLE`.

Future H05-G02 migration planning therefore requires a SQLite batch/table rebuild:

1. verify the upgrade starts at `b68d07c2727a`;
2. read/preserve category IDs, names, transaction types, and active values;
3. create the replacement categories table with `parent_category_id` and the self-reference/check;
4. copy all existing rows with `parent_category_id = NULL`;
5. recreate dependent relationships/foreign-key references through Alembic's SQLite batch strategy;
6. establish the two scoped partial unique indexes;
7. create H05 child allocation objects separately;
8. run integrity, FK, row-identity, Alembic, and compatibility checks.

The old table-level auto-index is removed when the replacement table is swapped into place; it is not retained alongside the partial indexes because retaining it would prevent the approved same-name-per-different-parent child behavior.

No Production migration or data rewrite is performed by this design lock.

## Index plan

Approved/reused indexes:

| Target | Index | Decision |
|---|---|---|
| Root uniqueness | `uq_category_root_name_type (name, tx_type) WHERE parent_category_id IS NULL` | REQUIRED |
| Child uniqueness | `uq_category_child_parent_name (parent_category_id, name) WHERE parent_category_id IS NOT NULL` | REQUIRED |
| Child lookup by parent | `ix_category_parent (parent_category_id)` | REQUIRED |
| Transaction classification lookup | Existing `ix_item_category` on `transaction_items.category_id` | REUSE; no duplicate index |
| Child allocation identity by cycle | composite PK `(budget_period_id, child_category_id)` | REQUIRED and covers period-first lookup |
| Child allocation lifecycle lookup | `ix_budget_child_allocation_child (child_category_id)` | REQUIRED |
| Child allocation period-only lookup | no separate index | NOT NEEDED; covered by composite PK prefix |

No speculative sort, amount, or description index is approved. `sort_position` remains deferred.

## Lifecycle lock

- An inactive historical child remains visible where a historical Budget Cycle or transaction references it.
- An inactive child cannot receive a new transaction or a new/current-cycle allocation.
- An inactive child's existing historical allocation row is retained.
- Historical cycles continue to show the historical child identity and allocation.
- Copy Previous excludes inactive children.
- Copy Previous copies only positive allocations for active children that still belong to the same parent.
- A missing child allocation row means planned zero and is not persisted as an explicit zero row.
- A child with transaction/allocation history cannot be moved to another parent.
- A child with history cannot be hard-deleted; deactivation is the lifecycle mechanism.
- Reactivation is possible only through the future Settings control and does not fabricate or modify historical allocations.

## Upgrade and downgrade limitations

Upgrade:

- must preserve all current rows as roots;
- must preserve IDs, names, types, active state, BudgetCategoryLimit references, and TransactionItem category references;
- must create no child records and no child allocation rows;
- must prove root/child partial indexes before application H05 behavior is released.

Downgrade before any H05 child data:

- can remove H05 allocation objects and hierarchy fields after migration tests prove v1 row preservation;
- the replacement categories table must restore the original `(name, tx_type)` uniqueness.

Downgrade after H05 child data:

- is not data-safe if child categories, child allocation rows, or child-referenced TransactionItems exist;
- must reject/quarantine rather than silently drop or remap child history;
- authoritative catastrophic rollback is the validated pre-migration Production backup/restore path.

Application rollback is not the same as schema downgrade. FK-enabled application code is a Development/test prerequisite; Production FK enforcement is a separate gated deployment requirement before any H05 Production release.

## Open blockers

1. H05-G01 final schema/migration design approval.
2. Explicit approval of the SQLite batch-rebuild procedure for replacing `uq_category_name_type` with both partial indexes.
3. Production FK rollout remains a separate backup, deployment, smoke, and rollback gate before any H05 Production release.
4. Production restore data-loss window approval.

There are no current category-name conflicts requiring data repair.

## Database safety

- Protected Production/FAT/H01/Development/restore-test hashes were captured and unchanged.
- No protected database was modified.
- No migration was created or run.
- No model, route, service, or UI was implemented.
- Production was not deployed, rebuilt, or restarted.

Next safe gate: **H05-G01 Final Schema/Migration Design Approval**

# H05-G02 — Models and Alembic Migration

Status: **PASS — Development/test and disposable databases only**

- H05-G00: **PASS / LOCKED**
- H05-G01A SQLite FK enforcement: **PASS**
- H05-G01B Category uniqueness: **PASS**
- H05-G01 final design: **PASS / LOCKED**
- H05-G02: **PASS**
- H05-G03 Domain Services + Validation: **NOT STARTED**
- H05-PFK Production FK Enforcement Rollout: **NOT STARTED**
- H05: **NOT IMPLEMENTED**
- Production v1: **READY / UNCHANGED**

## Files changed

- `app/models/domain.py`
- `migrations/versions/436635b7f223_hierarchical_budget_category_schema.py`
- `tests/test_migration_h05_g02.py`
- `docs/Internal_Pocket-Ledger_Implementation-Runbook_v1.2_20261117.md`

No service, route, template, CSS, JavaScript, KPI, Copy Previous, transaction UI, or H05 lifecycle behavior was implemented.

## Model changes

`Category` now has:

```text
parent_category_id  INTEGER NULL
FK -> categories.id
```

Relationships:

- `Category.parent`
- `Category.children`
- `Category.child_allocations`

The relationship graph uses no cascading category deletes. Child relationships use passive deletion so the database FK policy, rather than ORM nulling/cascading, determines whether a referenced category may be removed.

`Category` model constraints/indexes:

- self-parent check: `parent_category_id IS NULL OR parent_category_id <> id`;
- `ix_category_parent` on `parent_category_id`;
- `uq_category_root_name_type` partial unique `(name, tx_type)` for roots;
- `uq_category_child_parent_name` partial unique `(parent_category_id, name)` for children.

New `BudgetChildAllocation`:

```text
budget_period_id
child_category_id
planned_amount
```

Identity:

```text
PRIMARY KEY (budget_period_id, child_category_id)
```

Constraints/indexes:

- `planned_amount >= 0`;
- period FK with `ON DELETE CASCADE`;
- child category FK;
- `ix_budget_child_allocation_child` on `child_category_id`.

`BudgetChildAllocation` relationships link to `BudgetPeriod` and the child `Category`. No `parent_category_id` is duplicated in allocation data. No `TransactionItem` model/schema change was made.

## Alembic revision

```text
Revision: 436635b7f223
Revises: b68d07c2727a
Description: hierarchical budget category schema
```

Exactly one H05 schema revision was created.

### SQLite table-rebuild strategy

The existing `uq_category_name_type` is a table-level SQLite auto-index, so the migration performs a controlled table replacement:

1. Start with FK-enabled Alembic connection.
2. Narrowly suspend FK enforcement inside an Alembic autocommit block for SQLite's referenced-table rebuild.
3. Enable `legacy_alter_table`.
4. Rename the v1 categories table.
5. Create the H05 categories table with `parent_category_id`, self-FK, and self-reference check.
6. Copy all existing category rows with `parent_category_id = NULL`.
7. Drop the old categories table.
8. Restore `legacy_alter_table=OFF`.
9. Create the two partial unique indexes and parent lookup index.
10. Create `budget_child_allocations`.
11. Run `PRAGMA foreign_key_check` and fail on any row.
12. Restore `PRAGMA foreign_keys=ON` in an autocommit block and assert the value is `1`.

The FK suspension is migration-only, explicit, checked, and temporary. The migration does not swallow restoration failures.

## Pre-upgrade disposable evidence

Source: copy of `data/pocket_ledger.db`

```text
File: /tmp/pocket-ledger-h05-g02.db
SHA-256 before: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
```

Original Development-copy state:

- 11 Category rows;
- ordered IDs: `1,3,4,5,6,8,9,10,13,14,15`;
- zero BudgetCategoryLimit rows;
- zero TransactionItem rows.

Focused migration tests separately insert disposable BudgetPeriod, BudgetCategoryLimit, Transaction, TransactionItem, and AccountMovement rows before upgrade and fingerprint every preserved row.

## Upgrade evidence

After `alembic upgrade head` on `/tmp/pocket-ledger-h05-g02.db`:

- Alembic current: `436635b7f223 (head)`
- `alembic check`: no new upgrade operations
- SQLAlchemy `foreign_keys=1`
- `integrity_check=ok`
- `foreign_key_check` empty
- upgraded copy SHA-256: `8c0f4abea2efad798b87034f8e78eccdc26500bf0771729df8216897df58114d`
- 11 Category rows retained with identical IDs
- every existing Category has `parent_category_id IS NULL`
- zero `BudgetChildAllocation` rows
- no synthetic Category/Subcategory
- no synthetic allocation
- source Development DB revision and hash unchanged

The focused migration test proves the following rows are byte-for-byte equivalent before/after by deterministic ID/value selection:

- Category ID/name/type/active;
- BudgetCategoryLimit period/category/amount;
- TransactionItem ID/transaction/category/amount;
- Transaction ID/type/date/period;
- AccountMovement ID/transaction/account/role/delta.

## Constraint validation

Focused `tests/test_migration_h05_g02.py`: **3 passed**

Verified:

- duplicate root `(name, tx_type)` rejected;
- duplicate child name within the same parent rejected;
- same child name under different parents accepted;
- invalid parent FK rejected;
- invalid allocation child FK rejected;
- negative child allocation rejected;
- duplicate `(period, child)` allocation rejected;
- positive allocation persists;
- referenced parent deletion is blocked by FK enforcement rather than ORM cascade/nulling;
- `PRAGMA foreign_key_check` remains empty after rollback;
- parent-only existing categories remain valid.

No service-level `SUM(children) <= parent ceiling` test was added; that is H05-G03 scope.

## Downgrade drill

A separate copy, `/tmp/pocket-ledger-h05-g02-downgrade.db`, was upgraded and downgraded while no H05 child or allocation data existed.

Result:

- returned to `b68d07c2727a`;
- `parent_category_id` and `budget_child_allocations` removed;
- original category unique constraint restored;
- 11 original Category IDs preserved;
- no BudgetCategoryLimit, TransactionItem, Transaction, or AccountMovement row changed;
- `integrity_check=ok`;
- `foreign_key_check` empty;
- downgraded copy SHA-256: `1a44805771bbaa8fc7f298602342595a59d5c0f4412fbf29d2ff256169fe3e2f`.

`alembic check` at the intentionally downgraded `b68d07c2727a` revision correctly reports that the database is behind the new model head; it is not a downgrade-integrity failure.

The downgrade checks before dropping any H05 object and raises if H05 child categories or allocation rows exist. After H05 adoption, schema downgrade is therefore not represented as lossless; the authoritative rollback is backup plus database restore.

## Regression

- Focused H05-G02: **3 passed**
- Full pytest: **144 passed / 0 failed**
- Prior accepted baseline: 141 passed / 0 failed
- Net change: 3 migration/model tests
- Python compile: PASS

## Protected database hashes

Before/after:

- Production: `7ba2147a1872fa65587f438fdabeab8a6164bf04f3ef6ba249626149da0ee669`
- Development: `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c`
- FAT: `d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169`
- H01: `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb`
- Restore-test: `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b`

All protected hashes were unchanged.

## Production boundary and H05-PFK

No Production deployment, image rebuild, migration, container restart, Caddy change, or firewalld change was performed.

The running Production container remains the known-good v1 image. It does not receive H05-G01A source enforcement merely because source files changed.

Future gate **H05-PFK — Production FK Enforcement Rollout** remains **NOT STARTED** and must precede any H05 Production release:

1. fresh validated Production backup;
2. isolated verified restore;
3. Production `foreign_key_check` empty;
4. build the updated image;
5. no H05 schema migration in this gate;
6. recreate/restart only under approval;
7. verify Production SQLAlchemy `PRAGMA foreign_keys=1`;
8. Production health and browser smoke;
9. Production integrity/FK checks;
10. rollback to previous image plus validated backup/restore if required.

## G02 closeout / subsequent status

- H05-G03 through H05-G08 are completed in this continuous execution record.
- Production FK rollout H05-PFK is not started.
- No Production H05 schema migration is approved or run.
- Post-adoption downgrade requires backup restore; it is not lossless.

Next safe gate after G02: H05-G03; current continuous-execution checkpoint is H05-G08 PASS.

# H05-G04 — Budgeting UI

Status: **PASS — Development/test implementation**

Implemented only Budgeting Spending Plan UI:

- compact read-only Spending Overview;
- Category selector;
- one selected Category editor;
- parent Budget Ceiling;
- Subcategory allocations;
- Allocated and Unallocated values;
- Cancel with no POST/mutation;
- one atomic per-parent Save;
- unsaved selector change confirmation;
- no autosave;
- parent-only Categories remain valid;
- no Add Transaction Subcategory UI.

Files changed:

- `app/web.py`
- `app/templates/budgeting.html`
- `app/static/budgeting.css`
- `app/static/app.js`
- `tests/test_web.py`

Legacy flat Spending Plan POST remains compatible. The new editor submits one parent through the same route with `parent_category_id`, complete active Subcategory amounts, and the H05-G03 atomic service.

Evidence:

- Focused G04/compatibility: **24 passed**
- Full regression: **148 passed / 0 failed**
- isolated migrated Development copy: Dashboard, Add Transaction, History, Budgeting, Settings HTTP 200
- repeated Budgeting GET fingerprint unchanged
- CSS parsed successfully
- protected hashes unchanged.

Manual desktop/mobile visual acceptance remains PENDING; this does not block Development H05 backend progression.

Next gate: **H05-G05 Transaction Classification**

# H05-G05 — Transaction Classification

Status: **PASS — Development/test implementation**

Implemented:

- Expense Category remains required.
- Optional Subcategory selector lists only active direct children of the selected Category.
- Parent change clears incompatible Subcategory.
- Parent with no Subcategories is represented as parent-only and remains valid.
- `TransactionItem.category_id` stores the most-specific Category:
  - parent-only -> parent ID;
  - child-classified -> child ID.
- service rejects missing parent for a child, wrong-parent child, inactive parent/child, and invalid category type.
- Income/Transfer and AccountMovement semantics remain unchanged.
- History displays historical child classification as `Parent / Subcategory`.

Evidence:

- focused classification: **27 passed**
- full regression: **150 passed / 0 failed**
- child Rp120,000 contributes Rp120,000 to Child Actual, Parent Actual, and Overall Spending, not Rp240,000
- Transaction, item, movement creation remains atomic
- CSS parsed successfully
- protected hashes unchanged.

Next gate: **H05-G06 Copy Previous + Reporting**

# H05-G06 — Copy Previous and Reporting

Status: **PASS — Development/test implementation**

Copy Previous now:

- copies active root Parent Ceilings;
- copies only positive allocations for active, currently valid direct children;
- copies no zero allocation row;
- excludes inactive child allocation;
- copies no Actual, Transaction, TransactionItem, AccountMovement, Remaining, or KPI aggregate;
- retains existing next-cycle idempotency.

Reporting now supports:

- Parent Planned;
- Child Planned;
- Allocated;
- Unallocated;
- Parent-only Actual;
- Child Actual;
- Parent Actual;
- Parent Remaining;
- Child Remaining.

Inactive children with historical allocation/actual remain represented when reading that cycle's plan, while not becoming a new planning target.

Double-count control:

- overall Planned Spending continues from parent ceilings only;
- overall Spending/Actual remains based on one base sum per Expense `TransactionItem`;
- child and parent roll-ups are presentation aggregates, not added into the overall KPI.

Evidence:

- Focused Copy Previous/reporting: **27 passed**
- Full regression: **151 passed / 0 failed**
- protected hashes unchanged.

Next gate: **H05-G07 Full Regression / Compatibility**

# H05-G07 — Full Regression / Compatibility

Status: **HOLD — live browser visual acceptance unavailable**

Evidence:

- H05 focused suite: **14 passed**
- Full regression: **151 passed / 0 failed**
- fresh disposable Development copy upgraded to `436635b7f223`
- `alembic check`: no new upgrade operations
- `integrity_check=ok`
- `foreign_key_check` empty
- SQLAlchemy `PRAGMA foreign_keys=1`
- Dashboard, Add Transaction, History, Budgeting, Settings HTTP 200
- five repeated Budgeting GETs left migrated disposable fingerprint unchanged:
  `8c0f4abea2efad798b87034f8e78eccdc26500bf0771729df8216897df58114d`
- Production health remains HTTP 200 `{"status":"ok"}`
- protected database hashes unchanged
- no H05 Production deployment/migration/FK rollout.

Next gate: **H05-G08 Isolated FAT**

# H05-G08 — Isolated FAT

Status: **PASS**

Isolated acceptance database:

```text
/tmp/pocket-ledger-h05-g08-fat.db
```

This is a new disposable copy of Development data, never Production, Development, existing FAT, H01 FAT, restore-test, or backup storage.

Final FAT hash:

```text
a35b2a5013549522f20d9c2b33b5d6fbef7a9b9bfb419ef990ca4320827b340a
```

Schema:

- `436635b7f223 (head)`
- `alembic check`: clean
- `integrity_check=ok`
- `foreign_key_check` empty
- SQLAlchemy `foreign_keys=1`

## Baby Needs result

Plan:

```text
Parent Ceiling  Rp1,500,000
Susu            Rp500,000
Pampers         Rp700,000
Vaccine         Rp0
Allocated       Rp1,200,000
Unallocated     Rp300,000
```

Transactions:

```text
Susu                 Rp120,000
Pampers              Rp250,000
Parent-only Baby     Rp50,000
```

Verified:

```text
Susu Actual          Rp120,000
Pampers Actual       Rp250,000
Parent-only Actual   Rp50,000
Baby Needs Actual    Rp420,000
Parent Remaining     Rp1,080,000
Overall Spending     Rp420,000 exactly once
```

## Lifestyle result

```text
Parent Ceiling Rp500,000
Jajan          Rp50,000
Netflix        Rp100,000
Allocated      Rp150,000
Unallocated    Rp350,000
```

Additional acceptance:

- invalid child allocation total was rejected atomically;
- original ceiling and allocation rows remained unchanged after rejection;
- Jajan transaction Rp60,000 produced child remaining `-Rp10,000` overspent;
- inactive Pampers retained historical actual/allocation in the source cycle;
- Copy Previous copied Baby parent ceiling and active Susu allocation;
- inactive Pampers was not copied;
- zero Vaccine allocation row was not persisted or copied;
- copied cycle actuals were zero;
- Copy Previous was idempotent;
- 16 categories total, 5 child categories;
- 7 child allocation rows retained in the isolated FAT database;
- 4 Transactions, 4 TransactionItems, and 4 AccountMovements reflect the deterministic FAT plus overspend;
- no KPI double-count occurred.

## Continuous execution checkpoint

PASS:

- H05-G03 Domain Services + Validation
- H04 functional corrections (H04-01A/H04-01B and automated H04-01C)
- H05-G04 Budgeting UI
- H05-G05 Transaction Classification
- H05-G06 Copy Previous + Reporting
- H05-G07 Full Regression / Compatibility
- H05-G08 Isolated FAT

Latest full regression:

```text
151 passed / 0 failed
```

Protected Production/Development/FAT/H01/restore hashes remained unchanged. Production stayed healthy at `http://127.0.0.1:8002/health`.

## Current open items after mandatory hard stop

- H04-01C manual desktop 1366x768 visual acceptance: PENDING.
- H04-01C manual mobile 390x844 visual acceptance: PENDING.
- H05-G09 Manual Acceptance: NOT STARTED.
- H05-PFK Production FK Enforcement Rollout: NOT STARTED.
- Production H05 migration: NOT STARTED.
- Production H05 deployment: NOT STARTED.
- H02 Transaction Edit: DEFERRED.
- H03 Batch Transaction Entry: DEFERRED.
- Remaining H04 / UX-01..07: DEFERRED/PENDING by item.

Mandatory hard stop reached. No H05-G09, Production-connected acceptance, H05-PFK, Production migration, container rebuild/recreate, or Production database mutation was performed.

Next safe gate: **H05-G09 Manual Acceptance / Production Deployment Review**

# H05-G03 — Domain Services and Validation

Status: **PASS**

Development/test evidence only; Production v1 remains READY / UNCHANGED.

Files changed:

- `app/services/settings.py`
- `app/services/catalog.py`
- `app/services/planning.py`
- `tests/test_h05_services.py`
- runbook Markdown

Implemented:

- hierarchy-aware category creation with root/Expense-child validation;
- maximum depth 2 service enforcement;
- active matching-parent requirement;
- scoped category uniqueness using the H05 schema indexes;
- category deletion protection for children and child allocation history;
- root/parent-child category listing filters;
- one atomic parent Budget Ceiling plus complete active-child allocation save;
- non-negative validation;
- complete active-child set validation;
- `SUM(child allocation) <= parent ceiling`;
- missing/zero allocation omission;
- hierarchical `get_spending_plan` output with allocated, unallocated, parent-only actual, child actual, parent actual, and remaining;
- no H05 route/UI/Copy Previous/KPI implementation.

Evidence:

- Focused related tests: **51 passed**
- Full regression: **146 passed / 0 failed**
- New G03 tests prove lifecycle, invalid-grandchild rejection, cross-parent same-name allowance, same-parent duplicate rejection, atomic failure, zero-row omission, and FK-clean state.
- Protected DB hashes unchanged.
- No migration execution against Production or protected databases.

Next gate: **H04-CORRECTION**

# H04-CORRECTION — Savings Goal Cycle Independence and Cancel

Status: **PARTIAL — functional/automated PASS, manual desktop/mobile visual PENDING**

No functional blocker exists for continuing H05 backend/UI Development.

Files changed:

- `app/services/planning.py`
- `app/web.py`
- `app/templates/budgeting.html`
- `app/static/budgeting.css`
- `tests/test_web.py`

H04-01A:

- Add Savings Goal editor has a secondary Cancel action.
- Edit Savings Goal editor has a secondary Cancel action.
- Cancel is a GET navigation to `/budgeting`, performs no POST/database mutation, and discards unsaved browser form state.
- Mobile action groups stack without width overflow.

H04-01B:

- Savings Goal master reads no longer require a selected BudgetPeriod.
- Existing Goals remain visible when no cycle is selected.
- Add/Edit Goal remains available where an active Asset account exists.
- Cycle-specific values render:
  - “No Budget Cycle selected”
  - “Select or create a cycle to plan this cycle's contribution.”
- “No Savings Goals yet” is no longer falsely rendered while master Goals exist.
- GET remains read-only.

H04-01C automated evidence:

- main pages Dashboard, Add Transaction, History, Budgeting, Settings: HTTP 200 on an isolated migrated Development copy;
- five repeated Budgeting GETs;
- SHA-256 unchanged after GETs: `8c0f4abea2efad798b87034f8e78eccdc26500bf0771729df8216897df58114d`;
- CSS parsed successfully;
- focused H04 tests passed;
- full regression: **147 passed / 0 failed**.

Manual visual acceptance remains PENDING for 1366x768 and 390x844 because browser rendering evidence is not available in this gate. No visual PASS is invented.

Protected hashes unchanged. Production not modified or deployed.

Next gate: **H05-G04 Budgeting UI**

---

# 01 Dec 2026 Resume / Revalidation

## Scope and safety result

This resume performed read-only revalidation first, then prepared only a new
isolated H05 Development/FAT preview. It did not rebuild, migrate, restart, or
deploy Production.

Production application/schema baseline remains:

- status: **READY / KNOWN-GOOD / UNCHANGED by this session**;
- schema: v1.2;
- Alembic revision: `b68d07c2727a`;
- Production entry: `http://192.168.1.6`;
- Production backend: `127.0.0.1:8002`;
- Docker container: healthy, restart count 0, known-good v1 image;
- Caddy: active and reverse-proxying TCP/80 to `127.0.0.1:8002`;
- firewalld: active;
- Production `/`, `/health`, and LAN entry return HTTP 200;
- `integrity_check=ok`;
- `foreign_key_check` empty.

The current Production database SHA-256 is
`5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22`.
It differs from the historical G02/G08 protected hash because the running
Production database contains normal post-handoff user data (including 22
Transactions and 3 Savings Goals as of this revalidation). The schema,
revision, container image, mount, port, Caddy route, and known-good service
boundary did not change. The Production database was not modified by this
resume.

## Protected evidence recheck

Hashes recorded read-only on 01 Dec 2026:

```text
Production:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22

Development:
3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c

Existing FAT:
d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169

H01:
521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb

Restore-test:
944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b
```

Development, existing FAT, H01, and restore-test match their previous protected
hashes. Existing Development remains at `b68d07c2727a`; it was not migrated.

## Current Development H05 and regression

- H05 Development migration head remains `436635b7f223`;
- G00: **PASS / LOCKED**;
- G01/G01A/G01B: **PASS**;
- G02: **PASS**;
- G03: **PASS**;
- G04: **PASS — Development/test implementation**;
- G05: **PASS — Development/test implementation**;
- G06: **PASS**;
- G07: **PASS**;
- G08: **PASS** historical evidence;
- last historical full regression: **151 passed / 0 failed**;
- current H05-focused compatibility run: **9 passed / 0 failed**;
- current full regression on 01 Dec 2026: **148 passed / 3 failed**.

The three current full-suite failures are existing calendar/date assumptions
written for November 2026, now invalid because the current date is 01 Dec 2026:
the current-cycle transaction form expectation, over-plan fixture dates, and a
historical-period edit fixture. No H05-focused compatibility test failed, and
this resume did not change those tests or their behavior.

## H05-G09 isolated Development/FAT preview

Status: **AWAITING MANUAL ACCEPTANCE**.

The former `/tmp/pocket-ledger-h05-g08-fat.db` did not survive the `/tmp`
session gap, which is permitted. A deterministic new disposable H05 preview was
created from `data/pocket_ledger.db`, never from Production or protected FAT/H01
storage.

```text
Database: /tmp/pocket-ledger-h05-g08-fat.db
DATABASE_URL: sqlite:////tmp/pocket-ledger-h05-g08-fat.db
SHA-256: d46b702138e4a98332d904cffd5171d3fb615a6991598d274c92e9ea8ba64d3c
Alembic: 436635b7f223 (head)
integrity_check: ok
foreign_key_check: empty
SQLAlchemy foreign_keys: 1
```

Acceptance content:

- 16 categories, including 5 active/historical child categories;
- two Budget Periods from Copy Previous;
- 7 positive child allocation rows;
- 4 Transactions, 4 TransactionItems, and 4 AccountMovements;
- one isolated Savings Goal for the requested H04/H05 Savings review.

Baby Needs:

```text
Parent Ceiling        Rp1,500,000
Susu                  Rp500,000
Pampers               Rp700,000
Vaccine               Rp0
Allocated             Rp1,200,000
Unallocated           Rp300,000

Susu Actual           Rp120,000
Pampers Actual        Rp250,000
Parent-only Actual    Rp50,000
Baby Needs Actual     Rp420,000
Parent Remaining      Rp1,080,000
Overall Spending contribution counted once: Rp420,000
```

Lifestyle:

```text
Parent Ceiling        Rp500,000
Jajan                 Rp50,000
Netflix               Rp100,000
Allocated             Rp150,000
Unallocated           Rp350,000
Jajan Actual          Rp60,000
Jajan Remaining       -Rp10,000
```

The recreated FAT retained historical inactive Pampers allocation/actual data;
Copy Previous copied active positive allocations only; zero Vaccine allocation
was not persisted/copied.

Preview runtime:

```text
URL:
http://192.168.1.6:8012/budgeting?view_period_id=1&parent_category_id=13

PID file: /tmp/pocket-ledger-h05-g09-preview.pid
PID: 944215
Log: /tmp/pocket-ledger-h05-g09-preview.log
Health: http://127.0.0.1:8012/health -> HTTP 200 {"status":"ok"}
LAN review page: HTTP 200
Bind: 0.0.0.0:8012
Firewalld runtime rule: not added; LAN verification succeeded
Caddy: unchanged
```

The preview is Development-only and detached. No firewalld permanent change was
made.

## H05-G09 manual acceptance checklist

Do not mark these items PASS without real user review evidence.

### Budgeting desktop

- Spending Overview is compact and readable.
- Exactly one Category selector is present.
- Only the selected Parent editor is shown.
- Child allocations are readable.
- Ceiling / Allocated / Unallocated values are correct.
- Actual / Remaining values are correct.
- Cancel is visible and secondary.
- Save is visually primary.
- There is no long editable list of all Categories.
- There is no horizontal overflow.

### Transaction

- Expense Category selector is present.
- Optional Subcategory selector is present.
- Changing Parent clears an incompatible Child.
- A Parent with no Child remains valid.

### Savings

- Existing Goals remain visible without a selected/existing cycle.
- Add/Edit Savings Goal is available as designed.
- Cancel is available.
- There is no false "No Savings Goals yet" while a master Goal exists.

### Mobile 390x844

- No horizontal scrolling.
- Selector is usable.
- Allocation editor is usable.
- Currency does not clip.
- Buttons do not overlap.

H04-01C also remains pending for manual desktop 1366x768 and mobile 390x844
visual evidence.

## Enhancement / benchmark register relationship

No local copy of the separate `Pocket Ledger Reference & Benchmark Register
v1.0` is present in this repository. Benchmark/enhancement requests are therefore
governed by that separate register; they are not merged implicitly into this
implementation runbook or H05.

The governing rule remains:

```text
Amati -> Tiru prinsipnya -> Modifikasi for Pocket Ledger
```

Preserved candidates, all **NOT IMPLEMENTED**:

| ID | Candidate | Status |
|---|---|---|
| ATM-01 | Recurring bills/reminders | Discussion/backlog only; NOT IMPLEMENTED |
| ATM-02 | Attention/action-needed dashboard | Discussion/backlog only; NOT IMPLEMENTED |
| ATM-03 | Shared household capability | Discussion/backlog only; NOT IMPLEMENTED |
| ATM-04 | Debt/loan/assets/investment | Discussion/backlog only; NOT IMPLEMENTED |
| ATM-05 | AI receipt/chat transaction input | Discussion/backlog only; NOT IMPLEMENTED |

Every new enhancement must proceed through:

```text
Candidate -> Design Contract -> Acceptance Criteria -> explicit approval
```

No ATM candidate may be implemented as part of H05 or deployed to Production
without that approval sequence.

## Current open items

- H04-01A Savings Goal Cancel: functional implementation PASS; no POST/mutation.
- H04-01B Savings Goal visibility without Budget Cycle: functional
  implementation PASS.
- H04-01C manual desktop 1366x768 visual acceptance: PENDING.
- H04-01C manual mobile 390x844 visual acceptance: PENDING.
- H05-G09 Manual Acceptance: **AWAITING MANUAL ACCEPTANCE**.
- H05-PFK Production FK rollout: **NOT STARTED**.
- H05 Production migration: **NOT STARTED**.
- H05 Production deployment: **NOT STARTED**.
- H02 Transaction Edit: DEFERRED.
- H03 Batch Transaction Entry: DEFERRED.
- Remaining H04 / UX-01..07: PENDING/DEFERRED by item.
- ATM-01 recurring bills/reminders: NOT IMPLEMENTED.
- ATM-02 attention dashboard: NOT IMPLEMENTED.
- ATM-03 household sharing: NOT IMPLEMENTED.
- ATM-04 debt/loan/assets/investment: NOT IMPLEMENTED.
- ATM-05 AI-assisted input: NOT IMPLEMENTED.

Next safe action only: **H05-G09 Manual Acceptance** using the Development-only
preview above. H05-PFK, Production H05 migration/deployment, H02/H03, and ATM
implementation remain outside the stop boundary.

---

# H05-G09 UI Correction / Transaction Information Hierarchy

## Development port lock

Effective 01 Dec 2026, all Pocket Ledger Development preview work uses fixed
port **8012**:

```text
Canonical Development preview: http://192.168.1.6:8012
Production: TCP/80 -> Caddy -> 127.0.0.1:8002
```

Before reuse, ownership of port 8012 must be inspected. Only the Pocket Ledger
Development preview may be reused or restarted there. Any unrelated owner is a
hard stop and requires conflict reporting; another port must not be selected
automatically.

No firewalld rule was required for the current LAN preview. If a future LAN check
requires one, it must be runtime-only and must never be made permanent. Caddy
and Production remain unchanged.

After the UI correction, the Pocket Ledger preview owner on 8012 is PID
`949205`. Its isolated `DATABASE_URL` remains
`sqlite:////tmp/pocket-ledger-h05-g08-fat.db`; PID is recorded in
`/tmp/pocket-ledger-h05-g09-preview.pid`, with logs in
`/tmp/pocket-ledger-h05-g09-preview.log`.

The isolated preview database was created with SHA-256
`d46b702138e4a98332d904cffd5171d3fb615a6991598d274c92e9ea8ba64d3c`.
After preview publication, live LAN manual-review activity submitted one
additional Expense (`POST /transactions`, HTTP 204) to this disposable preview
only. That added Transaction 5 with two classifications:
Baby Needs / Susu Rp499,990 and Lifestyle parent-only Rp520,000. It is preserved
as manual-review evidence and is not interpreted as acceptance. Current
disposable-preview SHA-256:

```text
028b479f097fba10cee0f158665d1b7eb0abee809f6c3e826c36b8f2c2cbce59
```

The protected Development, existing FAT, H01, restore-test, and Production
databases remain unchanged.

## Transaction terminology and UI correction

The Add Transaction Expense hierarchy now uses explicit, non-interchangeable
user-facing concepts:

```text
Category     = Parent Expense Category
Subcategory  = optional direct H05 child Category
Notes        = optional free-text item/transaction context
Amount       = transaction-item amount
```

`Item` is no longer presented as a synonym for Subcategory. Expense rows are
labelled **Expense entries**, with controls in the order Category, Subcategory,
Notes, Amount. Existing internal `item_*` form/service field names remain
unchanged because they are implementation details, not user-facing terminology.

Behavior remains locked:

- Category is required for Expense;
- Subcategory is optional;
- Subcategory options are filtered by their selected Parent;
- changing Parent clears an incompatible Child;
- a Parent with no Subcategory remains valid;
- Notes are optional;
- `TransactionItem.category_id` stores the most-specific classification;
- Amount, Income, Transfer, and AccountMovement semantics are unchanged;
- no schema migration was created.

History now uses option B from the G09 review: a compact structured
`Category details` cell containing separate Category, `Subcategory:`, and
`Notes:` lines. It avoids a wide separate-column layout and does not include the
item Amount inside classification text. Amount remains in its separate monetary
column. At mobile widths, the table becomes labelled stacked rows rather than a
horizontally scrolling desktop table.

Corrected preview checks:

- `/transactions/new`: HTTP 200;
- `/transactions?tx_type=EXPENSE`: HTTP 200;
- `/budgeting?view_period_id=1&parent_category_id=13`: HTTP 200;
- LAN `/health`: HTTP 200;
- Production `/health`: HTTP 200.

Automated layout probes (not manual acceptance):

- Add Transaction at 1366x768: no horizontal overflow;
- Add Transaction at 390x844: no horizontal overflow;
- Baby Needs selection at both sizes shows the active Subcategories;
- History at 390x844: no horizontal overflow; structured details remain stacked.

## Transaction Pencil/Edit requirement

Pencil/Edit is an H02 — Transaction Edit requirement and must be placed next to
the existing Delete action when H02 is implemented.

No live pencil is rendered during this G09 correction because no mutation
behavior exists yet. This avoids a misleading inactive/clickable control.

H02 must later provide the approved edit workflow and prove:

- atomic Transaction update;
- complete TransactionItem classification replacement;
- complete AccountMovement replacement/reconciliation;
- account balance, KPI, Savings, and reporting reconciliation;
- validation and rollback safety;
- Delete/Edit coexistence and accessible action placement.

This G09 correction created no transaction UPDATE route, edit POST, edit
service, AccountMovement rewrite, or TransactionItem replacement.

## H04-TYPOGRAPHY

Status: **OPEN / NOT IMPLEMENTED**.

This gate inventories typography only; no global font-family change was made.
The current system uses:

- Manrope for body/interface text;
- Newsreader for page/brand display text;
- body: 14px, line-height 1.5;
- page headings: Newsreader, 32–46px responsive, weight 500, line-height 1.05;
- section headings: 15px, weight 800;
- tertiary headings: 12px, weight 800;
- form labels: 11px, weight 800;
- form controls and buttons: 12px; buttons weight 800;
- table headers: 10px, weight 800, uppercase;
- table body: 12px;
- helper/secondary text: commonly 10–11px;
- KPI monetary values: 17–24px responsive, weight 800;
- allocation monetary values: 16px, weight 800.

Future design review scope:

- page headings;
- section headings;
- body text;
- form labels;
- table headers;
- table body;
- monetary values;
- buttons;
- helper text;
- empty states;
- responsive/mobile typography.

Future goal: one coherent Pocket Ledger typography system while preserving the
current visual character. Any font-family/global harmonization requires a
separate approved design gate.

## Deterministic regression correction

The 01 Dec 2026 failures were not H05 semantic failures. They depended on the
real calendar clock while fixtures and expected cycle context remained fixed in
November 2026:

- one form expectation omitted the year already rendered for a November cycle;
- over-plan UI tests created/edited a period using `date.today()` while dated
  actuals were in November;
- a planning isolation test attempted to edit a November historical period
  after the real clock advanced to December.

Resolution:

- exact November cycle rendering expectation corrected to the rendered
  day-month-year form;
- over-plan test now controls both web and planning service date dependencies
  at 17 Nov 2026 and creates its cycle from the explicit reference date;
- planning edit isolation freezes its planning date at 17 Nov 2026;
- historical-read-only production behavior was not relaxed;
- expected November values were not replaced with December values.

Focused G09/calendar/H04 evidence:

```text
6 passed / 0 failed
```

Full regression:

```text
152 passed / 0 failed
```

Coverage includes:

- Expense Category/Subcategory/Notes/Amount separation;
- Parent-scoped Subcategory data;
- parent-only Expense validity;
- History Parent and Subcategory separation;
- Notes preservation;
- no KPI double-count;
- Savings Cancel;
- Savings Goal visibility without a cycle;
- GET read safety;
- deterministic calendar behavior.

Protected hashes remained unchanged before and after correction:

```text
Production:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22

Development:
3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c

Existing FAT:
d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169

H01:
521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb

Restore-test:
944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b
```

## Current G09 and open-item state

G09 UI correction implementation: **PASS**.

H05-G09 overall status: **AWAITING MANUAL ACCEPTANCE**. The automated checks
do not replace the required desktop and 390x844 manual visual evidence.

Retained open items:

- H04-01A Savings Goal Cancel: FUNCTIONAL PASS; preserve.
- H04-01B Savings Goal visible without Budget Cycle: FUNCTIONAL PASS; preserve.
- H04-01C desktop/mobile final visual acceptance: OPEN.
- H04-TYPOGRAPHY Typography Harmonization: OPEN / NOT IMPLEMENTED.
- H02 Transaction Edit, including Pencil/Edit next to Delete: DEFERRED /
  NOT IMPLEMENTED.
- H03 Batch Transaction Entry: DEFERRED / NOT IMPLEMENTED.
- H05-G09 Manual Acceptance: AWAITING MANUAL ACCEPTANCE.
- H05-PFK Production FK rollout: NOT STARTED.
- H05 Production migration/deployment: NOT STARTED.
- Remaining H04 / UX items: OPEN/DEFERRED by item.
- ATM-01 recurring bills/reminders: NOT IMPLEMENTED.
- ATM-02 attention dashboard: NOT IMPLEMENTED.
- ATM-03 household sharing: NOT IMPLEMENTED.
- ATM-04 debt/loan/assets/investment: NOT IMPLEMENTED.
- ATM-05 AI-assisted input: NOT IMPLEMENTED.

Production remains **READY / UNCHANGED**. Next safe action only:
**H05-G09 Manual Acceptance**. Do not deploy Production, execute H05-PFK, or
start H02/H03/ATM work.

---

# PD00 — H05 Production Deployment Final Recheck

Status: **PASS — READ-ONLY; STOP BEFORE FIRST MUTATION**

Captured at `2026-12-02T09:02:35+07:00`. No PD01 action, Production backup,
restart, rebuild, migration, or deployment was performed.

## Production database baseline

```text
Database: /home/raspi/pocket-ledger/production-data/pocket_ledger.db
Size: 110592 bytes
SHA-256: 5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22
Filesystem identity: device 45826, inode 168172
Owner/mode: raspi:raspi 0644
Modification time: 2026-11-30 07:20:47.179643665 +0700
Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
Deployed SQLAlchemy PRAGMA foreign_keys: 0
```

`PRAGMA foreign_keys=0` is the expected state for the still-deployed prior
Production image. It confirms H05-PFK has not been performed. It is not evidence
that current Development source is running in Production.

Read-only domain inventory:

| Table | Rows |
|---|---:|
| accounts | 7 |
| categories | 10 |
| budget_configs | 1 |
| budget_periods | 1 |
| budget_category_limits | 4 |
| transactions | 22 |
| transaction_items | 30 |
| account_movements | 28 |
| savings_goals | 3 |
| savings_goal_allocations | 3 |
| budget_child_allocations | TABLE ABSENT |

Deterministic SHA-256 table fingerprints over all rows ordered by primary
key/first selected column:

```text
accounts:
73d502edab29b8397a41b37e2da081d2c5517defe2949d482e71a9a9eb896fec

categories:
e329e350576121d82b5aa659deb731286c90b7f679de71d24e5df9ebd0cc5ee0

budget_configs:
927f4e5aa451c808806cc9ff7b2cbab0e63178462e17d3226460af704bbd3080

budget_periods:
d9ed72de8d4df6771b834c3a80add2ac82a257ecbdc8936c0868c420003d7694

budget_category_limits:
914fa0df111e4251fe61834064c4dfdb719a37035f19e632476e84d7c10a8766

transactions:
78ca5aa579a26887aa0d08a0d112e2ff0b305e4ab23a3c7c9d73a68a0a46d758

transaction_items:
a64bbe95eb9e096ad7987728acf56e80a506948f2c92db9eb4e3e5c9d40b1940

account_movements:
d4e26255906cbed21964214e3faface93bf4684f6f87b3982733efa48a898ec0

savings_goals:
dc3b67d13326dee24f4388d20278ea4849e1f7360890943b192864a97511ef07

savings_goal_allocations:
5d20de8d611c8251df6a660b59bf22e3d5870fc698faceaf92fe55f52ee4e27d
```

## Runtime and network baseline

- Docker: enabled and active.
- Caddy: enabled and active.
- firewalld: enabled and active.
- Container: `pocket-ledger-pocket-ledger-1`.
- Container ID:
  `118f0cf0684bc392fad51431dc7934b771be4dcfa0554061098f96d73b1d113e`.
- Image ID:
  `sha256:0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c`.
- Container created: `2026-11-18T13:48:40.596953167Z`.
- Current start: `2026-11-27T13:43:06.268294494Z`.
- Restart policy: `unless-stopped`; restart count 0.
- Current health: `healthy`; last five health checks exit 0; failing streak 0.
- Command: `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- Host/container publication: `127.0.0.1:8002 -> 8000/tcp`.
- Mount:
  `/home/raspi/pocket-ledger/production-data -> /data`, read-write bind.
- `DATABASE_URL=sqlite:////data/pocket_ledger.db`.
- Caddy validates and proxies TCP 80 to `127.0.0.1:8002`.
- LAN entry `http://192.168.1.6`, backend, Caddy-local, and Development
  `127.0.0.1:8012` health all returned HTTP 200.
- Production `/`, `/transactions`, `/budgeting`, and `/settings` returned
  HTTP 200.
- Permanent firewalld state permits trusted-LAN TCP 80, 3306, and 8080.
- Runtime firewalld state additionally permits Development TCP 8012; this is
  runtime-only and is not permanent.

## H05 deployment absence proof

All current evidence confirms H05 has not partly deployed:

- Production Alembic revision is exactly `b68d07c2727a`;
- `categories` columns are exactly `id, name, tx_type, active`;
- `parent_category_id` is absent;
- `budget_child_allocations` is absent;
- deployed SQLAlchemy `PRAGMA foreign_keys=0`;
- Production Budgeting lacks the H05 selected-parent editor marker;
- Production Add Transaction lacks the H05 Subcategory marker;
- Production image ID remains the known-good pre-H05 image;
- H05 Development head remains exactly `436635b7f223`.

Repeated GETs of Production Dashboard, Budgeting, Add Transaction, History, and
Settings left the Production SHA-256 unchanged.

The System Flow statement that the current application source enables SQLite FK
enforcement describes the current Development source. It does not override the
verified deployed v1 runtime fact above; PD02 exists to close that gap.

## Source and regression

Migration chain:

```text
edb19e8d8bed -> b68d07c2727a -> 436635b7f223 (head)
```

Exactly one current H05 revision exists. The H05 migration revision/source was
inspected and its downgrade refuses to proceed after H05 child/allocation data
exists.

Full regression:

```text
152 passed / 0 failed
```

One existing Starlette/httpx deprecation warning remains and is not a failure.

## Protected boundaries

Hashes remain unchanged:

```text
Development:
3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c

Existing FAT:
d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169

H01:
521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb

Restore-test:
944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b
```

Each protected Development/acceptance/restore database passed read-only
`integrity_check=ok`, foreign-key check empty, and remains at
`b68d07c2727a`.

## Rollback readiness

- `/usr/bin/sqlite3` is available.
- Python SQLite version is 3.46.1 and `sqlite3.Connection.backup` is
  available.
- `/home/raspi/pocket-ledger-backups` exists and is writable.
- `/tmp` is writable with approximately 1.98 GB available.
- The root filesystem has approximately 5.67 GB available.
- Existing `restore-test/pocket_ledger.db` remains protected evidence and will
  not be reused as the PD01 target.
- Planned PD01 restore pattern is an isolated timestamped file under `/tmp`.
- No new exact backup filename exists until PD01 is explicitly authorized.

Rollback rules:

- before H05 user data, retain the previous image and use the validated
  pre-deployment backup;
- schema downgrade is allowed only when the migration's no-H05-data guard and
  explicit gate validation prove it safe;
- after child/allocation data exists, do not blindly downgrade; the fresh
  pre-deployment Production backup is authoritative.

## Approved plan only — not executed

```text
PD01 Fresh timestamped Production backup + isolated restore verification
PD02 Deploy FK-enforcement application patch only
PD03 Read-only v1 health/data-unchanged smoke at b68d07c2727a
PD04 Apply exactly 436635b7f223 and validate preserved data
PD05 Deploy H05 application image
PD06 Read-only Production page/LAN smoke
PD07 Separately approved minimal controlled functional smoke
PD08 Controlled reboot recovery
PD09 Final evidence, release lock, and documentation reconciliation
```

PD01-PD09 are plans, not PASS statuses and not performed actions.

PD00 deployment status:

- FK rollout performed: **NO**
- migration performed: **NO**
- H05 application deployment performed: **NO**
- Production modified: **NO**

Next safe gate only: **PD01 Fresh Production Backup + Restore Verification**.
STOP before PD01 mutation. H04-TYPOGRAPHY, H02, formal H03 acceptance, remaining
UX backlog, and ATM-01..05 remain outside this deployment scope.

---

# PD01 — Fresh Production Backup and Isolated Restore Verification

Status: **PASS — PD02 NOT EXECUTED**

Captured at `2026-12-02T09:11:45+07:00`.

## Source preflight/post-check

```text
Source:
/home/raspi/pocket-ledger/production-data/pocket_ledger.db

Size: 110592 bytes
Filesystem identity: device 45826, inode 168172
SHA-256:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22

Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
```

The source matched the PD00 baseline before backup. After backup and isolated
restore, its size, SHA-256, filesystem identity, timestamps, logical inventory,
and deterministic fingerprints remained unchanged. Backend and LAN `/health`
both returned HTTP 200.

## New backup and isolated restore

```text
Backup method: Python sqlite3 Connection.backup()
Backup:
/home/raspi/pocket-ledger-backups/pocket_ledger_pd01_20261202T091145+0700.db

Backup size: 110592 bytes
Backup SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54

Isolated restore:
/tmp/pocket_ledger_pd01_20261202T091145+0700_restore.db

Restore size: 110592 bytes
Restore SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54
```

The backup and restore hashes are identical. Their file hash differs from the
live Production hash because the SQLite online backup rewrites a logically
equivalent database image; logical equality was therefore required and proven
by revision, integrity/FK checks, complete counts, and table fingerprints.

## Validation

Production snapshot, backup, and isolated restore all matched:

```text
Revision: b68d07c2727a
integrity_check: ok
foreign_key_check: empty

accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3

All ten deterministic table fingerprints: MATCH
```

The existing `restore-test/pocket_ledger.db` was not overwritten or reused.
No backup, database, or other existing evidence file was deleted.

PD01 deployment state:

- FK rollout performed: **NO**
- Production migration performed: **NO**
- H05 application deployment performed: **NO**
- Production restart/rebuild performed: **NO**
- Database cleanup performed: **NO**
- PD02 not executed: **YES**

Next safe gate: **PD02 H05-PFK runtime rollout**, subject to separate explicit
authorization. STOP after PD01.

---

# PD02 — H05-PFK Runtime Rollout

Status: **PASS — PD03 NOT EXECUTED**

Captured at `2026-12-02` after 09:14 WIB.

## Authorized blast-radius proof

The deployed pre-PD02 image was compared with the current repository. The only
H05-PFK change deployable independently of the full H05 application was
`/app/app/db.py`:

- register a SQLAlchemy DBAPI `connect` listener for SQLite;
- execute `PRAGMA foreign_keys=ON` on every new connection;
- preserve `DATABASE_URL` and `check_same_thread=False`.

The candidate image was derived from the exact old Production image and copied
only `app/db.py`. Candidate hashes for the existing v1 model, web, planning,
and transaction files matched the old Production image. No H05 model, route,
service, template, migration, or static asset was copied.

```text
Old image:
sha256:0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c

New PFK-only image:
sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67

Old container:
118f0cf0684bc392fad51431dc7934b771be4dcfa0554061098f96d73b1d113e

New container:
aa0d39f609b56d0a8e02a70ab9380b47bc14cacf0cd859de5886a45f8e37151e
```

The old image remains locally tagged as:

```text
pocket-ledger-pd02-base:0f0deba77d4e6
```

The Production container was recreated through Docker Compose with `--no-build`
and `--force-recreate`; its bind mount, environment, publication, restart
policy, Caddy route, and firewall state were unchanged.

## Runtime result

```text
SQLAlchemy PRAGMA foreign_keys: 1
Container: running / healthy
Restart count: 0
Backend /health: HTTP 200
LAN /health: HTTP 200
Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
```

Schema absence proof:

- `categories` columns remain `id, name, tx_type, active`;
- `parent_category_id` remains absent;
- `budget_child_allocations` remains absent;
- deployed Production H05 Budgeting marker remains absent;
- deployed Production H05 Transaction Subcategory marker remains absent.

## Production data and boundary checks

The Production file remained:

```text
Size: 110592 bytes
SHA-256:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22
```

All ten PD00/PD01 row counts and deterministic fingerprints matched unchanged:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
```

Development preview remained on port 8012 with the prior PID and returned
HTTP 200.

## Rollback authority

Application rollback image:

```text
sha256:0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c
```

Catastrophic rollback database:

```text
/home/raspi/pocket-ledger-backups/pocket_ledger_pd01_20261202T091145+0700.db
SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54
```

No downgrade is required or executed for PD02.

PD02 deployment status:

- FK enforcement rollout performed: **YES**
- H05 schema migration performed: **NO**
- H05 application functionality deployed: **NO**
- Production business data modified: **NO**
- Database cleanup performed: **NO**
- Caddy/firewall change performed: **NO**
- Development 8012 modified: **NO**
- PD03-PD09 executed: **NO**

Next safe gate only: **PD03 PFK Smoke / Integrity Validation**. STOP before
PD03.

---

# PD03 — PFK Smoke / Integrity Validation

Status: **PASS — PD04 NOT EXECUTED**

Captured at `2026-12-02` after 09:20 WIB.

## Baseline and independent connection enforcement

The PD02 container/image state remained unchanged:

```text
Container:
aa0d39f609b56d0a8e02a70ab9380b47bc14cacf0cd859de5886a45f8e37151e

Image:
sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67

Status: running / healthy
Restart count: 0
Backend /health: HTTP 200
LAN /health: HTTP 200
Alembic: b68d07c2727a
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Eight sequential fresh SQLAlchemy connections, each following
`engine.dispose()` to force a new DBAPI connection, returned `1`. Six additional
independent Python processes loading the deployed application engine each
returned `1`. All sampled deployed connections enforced SQLite foreign keys.

## Read-only Production smoke

Each path returned HTTP 200 for three rounds:

```text
/health
/
/transactions
/transactions/new
/budgeting
/settings
```

H05 Budgeting and Transaction Subcategory UI markers remained absent from the
deployed Production image. Production SHA-256 was identical before and after
the 18 GET requests:

```text
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22
```

## Isolated FK negative test

Actual v1 schema evidence identified the relation:

```text
transaction_items.category_id -> categories.id
```

A unique isolated database was copied from the verified PD01 backup:

```text
/tmp/pocket_ledger_pd03_20261202T0922_fk-validation.db
Initial/restored SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54
```

The PD02 application image was run with that database through a new
`DATABASE_URL`, loading the deployed `app.db` connection hook. In one explicit
transaction, an item referenced an existing Production-copy Transaction but a
nonexistent Category ID `999999`.

Result:

```text
PRAGMA foreign_keys before/after: 1 / 1
Exception: sqlite3.IntegrityError
Message: FOREIGN KEY constraint failed
transaction_items before/after: 30 / 30
integrity_check: ok
foreign_key_check: empty
```

The failed transaction rolled back without partial data. The isolated database
SHA-256 remained identical before and after the negative test. No invalid row
was inserted into Production.

## Final Production integrity

```text
Production file SHA-256:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22

Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
SQLAlchemy PRAGMA foreign_keys: 1
categories columns: id, name, tx_type, active
budget_child_allocations: absent
parent_category_id: absent
```

All ten counts and deterministic fingerprints matched the PD03 start:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
```

Container remained `healthy`, restart count `0`; Development preview remained
PID `949205` on port 8012 with HTTP 200.

PD03 files:

- created isolated FK validation database listed above;
- temporary HTTP response files removed;
- no backup, Development, FAT, restore-test, or Production database removed.

PD03 deployment state:

- Production business data unchanged: **YES**
- schema migration performed: **NO**
- H05 application deployed: **NO**
- cleanup performed on protected/Production data: **NO**
- Development 8012 untouched: **YES**
- PD04-PD09 executed: **NO**

Next safe gate: **PD04 Apply Alembic 436635b7f223**, subject to separate
explicit authorization. STOP before PD04.

---

# PD04 — H05 Production Schema Migration

Status: **PASS — PD05 NOT EXECUTED**

Captured at `2026-12-02` after 09:28 WIB.

## Pre-migration evidence

```text
Backup:
/home/raspi/pocket-ledger-backups/pocket_ledger_pd01_20261202T091145+0700.db
Backup SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54

Production SHA-256:
5d4a326e5f49af3a30663124c62d9184ca2d3fba309afebb9d365c288968be22
Production revision: b68d07c2727a
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

The migration was inspected before execution. Revision
`436635b7f223` directly revised `b68d07c2727a` and performed:

- checked temporary SQLite FK suspension for the categories table rebuild;
- `categories` table replacement with nullable self-referencing
  `parent_category_id`;
- self-parent rejection check and self-FK;
- preservation of every existing Category ID, name, type, and active state
  with `parent_category_id = NULL`;
- replacement of category uniqueness with scoped root/child partial indexes;
- `ix_category_parent`;
- new `budget_child_allocations` table with nonnegative planned amount check,
  composite PK, BudgetPeriod CASCADE FK, and Category FK;
- `ix_budget_child_allocation_child`;
- restored FK enforcement plus `foreign_key_check` gate.

No unapproved later revision was present.

## Migration executed

```text
Command scope:
DATABASE_URL=<Production path>
alembic upgrade 436635b7f223

Result:
Running upgrade b68d07c2727a -> 436635b7f223
Exit: 0
```

The migration target was explicit; `upgrade head` was not used.

## Immediate schema validation

```text
Post-migration revision: 436635b7f223 (head)
integrity_check: ok
foreign_key_check: empty
SQLAlchemy runtime PRAGMA foreign_keys: 1
```

Expected schema:

```text
categories columns:
id, name, tx_type, active, parent_category_id

categories self-FK:
parent_category_id -> categories.id

category indexes:
ix_category_parent
uq_category_child_parent_name (unique, child partial)
uq_category_root_name_type (unique, root partial)

budget_child_allocations:
budget_period_id INTEGER NOT NULL PK
child_category_id INTEGER NOT NULL PK
planned_amount INTEGER NOT NULL
CHECK planned_amount >= 0
FK budget_period_id -> budget_periods.id ON DELETE CASCADE
FK child_category_id -> categories.id
index ix_budget_child_allocation_child
```

Existing data validation:

- all 10 existing Category rows preserved;
- all 10 remain root rows with `parent_category_id IS NULL`;
- Child Category count remains 0;
- `budget_child_allocations` count is 0;
- no orphaned rows or synthetic children/allocations;
- the category fingerprint excluding the added nullable column remains the
  exact PD03 value;
- all nine unaffected business-table counts and fingerprints remain the exact
  PD03 values.

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
```

## Old application / migrated schema compatibility

The PD02 PFK-only image remained deployed:

```text
sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67
```

Container status remained healthy with restart count 0. Two read-only rounds
returned HTTP 200 for:

```text
/health
/
/transactions
/transactions/new
/budgeting
/settings
LAN /health
```

The GET smoke left the migrated database file SHA-256 unchanged. No intentional
Production write was attempted, and no full H05 application source was deployed.

Development preview remained PID `949205` on port 8012 and returned HTTP 200.

## Post-migration file and rollback state

```text
Post-migration Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

The PD01 backup remains authoritative:

```text
/home/raspi/pocket-ledger-backups/pocket_ledger_pd01_20261202T091145+0700.db
SHA-256:
d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54
```

The previous pre-H05 application image remains available. No downgrade was
run. After H05 child/allocation data appears, rollback is by the validated
backup/restore path rather than blind downgrade.

PD04 deployment state:

- Production schema migration performed: **YES**
- target revision 436635b7f223: **YES**
- H05 application deployed: **NO**
- Production functional write test performed: **NO**
- database cleanup performed: **NO**
- Development 8012 modified: **NO**
- PD05-PD09 executed: **NO**

Next safe gate: **PD05 Deploy H05 application image**, subject to separate
explicit authorization. STOP before PD05.

---

# PD05 — Deploy H05 Production Application Image

Status: **PASS — PD06 NOT EXECUTED**

Captured at `2026-12-02` after 09:32 WIB.

## Preflight and source verification

Production pre-cutover state:

```text
Container: running / healthy
PD02 image:
sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67
Alembic: 436635b7f223
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

H05 schema objects were present, the PD01 backup hash matched, and Development
port 8012 remained owned by its existing PID `949205` with HTTP 200.

The repository did not provide a Git worktree/commit identity, so source
identity is fixed by Alembic head and deterministic source hashes.

Verified source features included:

- Parent Category / optional Subcategory models and services;
- one-Parent Spending editor with ceiling and child allocations;
- allocated/unallocated and single-count Actual roll-up;
- Expense Category, Subcategory, Notes, Amount;
- separate History Category details;
- Savings Cancel and no-cycle Goal visibility;
- SQLite FK-enforcement hook.

Pre-build full regression:

```text
152 passed / 0 failed
```

## Candidate image

```text
Tag:
pocket-ledger-pocket-ledger:pd05-h05-20261202T0933

Image ID:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d

Build completed:
2026-12-02T09:36:51.763244645+07:00

Build retries/failures: none
```

Key source/image hashes:

```text
app/db.py
ddf02f959d99d13af5835c3ae2e670db9027fdfcb9ceb40c14081fd9b34e259a

app/models/domain.py
6d5ca4e3e912c658decaf577ad0383b629812da0068c69bff2c3c3905ad6fb73

app/web.py
11a88e077026f487e4fde3114e1db52c44e1dc3cca4968cf3ada15a6f9d71fbd

app/services/planning.py
3d65174efe4110b06294d3ff3deb6f744c5103677d4ec42ebc5c190c6328e5b5

app/services/transactions.py
0b93f8c0a08564caeaec6ffb6bbef4f30b292441649ee19d401c98309c610198

app/services/catalog.py
d6efe227b33490d4cba5c8736fea0567d5bc99ef9bdb0f3534fa5c03ea209479

H05 migration:
348349faeafb121b748b8196ae53849dc5438be7d79e5f299b644191bb78969a
```

## Offline candidate validation

A consistent isolated copy of the migrated Production database was created
through SQLite backup:

```text
/tmp/pocket_ledger_pd05_20261202T0937_offline-validation.db
SHA-256:
e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac
```

Candidate validation container:

```text
pocket-ledger-pd05-offline
Container ID:
7741c344d50f275669672711c72c54db3c555d1a5aade8b1df48601cc774d7bf
```

The offline container had:

- no published host port;
- the isolated database mounted only as
  `/validation/pocket_ledger.db`;
- no embedded `.db`, `.sqlite`, or `.sqlite3` file under `/app`;
- no Alembic upgrade/downgrade startup command;
- `uvicorn app.main:app --host 0.0.0.0 --port 8000` only.

Validation returned:

```text
Container health: healthy
/health: 200 {"status":"ok"}
/, /transactions, /transactions/new, /budgeting, /settings: HTTP 200
Alembic: 436635b7f223
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Applicable H05 markers were present in the read-only offline pages:

- Budgeting edit view: Category selector, Budget Ceiling, Allocated,
  Unallocated;
- Add Transaction: Category, Subcategory, Notes, Amount;
- History: structured Category details.

The isolated database hash remained unchanged after read-only startup/pages.
The offline container was stopped and retained; it was not deleted.

## Production cutover

The exact candidate tag was assigned as the Compose service image and only the
Pocket Ledger Production container was recreated with `--no-build`.

```text
Old runtime image:
sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67

New H05 image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d

New container:
e6c9d2b89d5a2ad62fe5b4ee266494bbd62be697c55cf1b18840223e24484e0a
```

Preserved:

- `production-data -> /data`;
- `DATABASE_URL=sqlite:////data/pocket_ledger.db`;
- `127.0.0.1:8002 -> 8000/tcp`;
- `restart: unless-stopped`;
- existing Docker network;
- Caddy and firewall configuration;
- Development 8012 process and database.

## Immediate post-cutover

```text
Container: running / healthy
Restart count: 0
Backend /health: HTTP 200
LAN /health: HTTP 200
Alembic: 436635b7f223
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Read-only Production pages returned HTTP 200:

```text
/
/transactions
/transactions/new
/budgeting
/budgeting?edit_period=1&edit_section=spending
/settings
```

Observed H05 markers:

- `data-item-subcategory` in Add Transaction;
- `data-budget-category-selector` in the selected Parent editor;
- `Category details` in Transaction History.

No form was submitted.

## Data preservation

Production DB SHA-256 remained exactly:

```text
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

All pre-cutover counts and deterministic fingerprints matched:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 0
```

## Rollback and deployment state

Retained:

- PD02 application rollback image
  `sha256:36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67`;
- original pre-PD02 image
  `sha256:0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c`;
- PD01 catastrophic data backup with verified SHA-256.

Explicit boundaries:

- no migration executed by PD05;
- no Production functional write test;
- no database/image/backup cleanup;
- Caddy/firewall untouched;
- Development database and runtime untouched;
- Development :8012 remained HTTP 200;
- PD06-PD09 not executed.

Next safe gate: **PD06 Read-Only Production Smoke**, subject to separate
explicit authorization. STOP before PD06.

---

# PD06 — Read-Only Production Smoke

Status: **PASS — PD07 NOT EXECUTED**

Captured at `2026-12-02` after 09:44 WIB.

## Immutable baseline and runtime

```text
Image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d

Container:
e6c9d2b89d5a2ad62fe5b4ee266494bbd62be697c55cf1b18840223e24484e0a

Status: healthy
Restart count: 0
Host publication: 127.0.0.1:8002 -> 8000
Production data mount: production-data -> /data
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Production DB SHA-256 before smoke:

```text
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

Development remained PID `949205` on port 8012 and returned HTTP 200.

## GET smoke

Production backend responses:

```text
/                         200
/health                   200
/transactions             200
/transactions/new         200
/budgeting                200
/budgeting?edit_period=1&edit_section=spending  200
/settings                 200
LAN /health                200
```

No form was submitted and no POST/PUT/PATCH/DELETE operation was performed.

## H05 Transaction UX evidence

Read-only rendered evidence:

- Add Transaction contains the required Category control;
- optional Subcategory control is present and linked to Parent data;
- Notes field is present;
- Amount field is present;
- History renders the structured `Category details` region;
- History template supports separate `Subcategory:` and `Notes:` lines.

Current Production has no pre-existing Child-classified record requirement, so
the absence of a rendered Subcategory line in any particular current row is
not a failure. Template capability and actual rendered structure were checked
separately.

## Hierarchical Budget UX evidence

The applicable Parent edit GET rendered:

- Category Selector;
- Budget Ceiling;
- Allocated;
- Unallocated;
- H05 Child Allocation editor region.

Current Production has zero child categories and zero child allocations. The
conditional editor therefore correctly rendered `No Subcategories` and the
parent-only explanation rather than fabricated rows. Source/template evidence
proved the `child_category_id` and `child_amount` controls render when a selected
Parent has children.

## Savings read-only regression

Three existing Savings Goal master records remained in the database, and all
three were present in the rendered Production Budgeting page. The false
`No Savings Goals yet` state was not rendered.

Source/template evidence also confirms:

- Goal rendering iterates independent `savings_goals` data;
- the no-cycle presentation reads `No Budget Cycle selected` when
  `planning_period` is absent;
- Add/Edit Savings Cancel controls are GET links to `/budgeting`;
- no Savings action was clicked or submitted during PD06.

## Data immutability

Production DB SHA-256 after smoke:

```text
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

It exactly matched the before value. All table counts and deterministic
fingerprints also matched:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 0
```

Final checks:

```text
Alembic: 436635b7f223
SQLAlchemy PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Container: healthy
Restart count: 0
```

The PD01 backup remained intact with SHA-256
`d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54`,
and prior Production images remained retained.

Temporary HTTP response files were removed. No database, image, backup, or
evidence artifact was cleaned.

PD06 boundaries:

- Production business data unchanged: **YES**
- functional write performed: **NO**
- form submitted: **NO**
- migration performed: **NO**
- restart/rebuild performed: **NO**
- cleanup performed: **NO**
- Caddy/firewall changed: **NO**
- Development :8012/database changed: **NO**
- PD07-PD09 executed: **NO**

Next safe gate: **PD07 Controlled Functional Smoke**, subject to separate
explicit authorization. STOP before PD07.

---

# PD07 — Controlled H05 Production Functional Smoke

Status: **HOLD — REQUIRED SUBCATEGORY CREATION PATH NOT AVAILABLE**

Captured at `2026-12-02` after 09:49 WIB.

## Fresh pre-write safety point

PD06 Production baseline was revalidated unchanged:

```text
Image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

Fresh pre-write backup:

```text
Method: Python sqlite3 Connection.backup()
Backup:
/home/raspi/pocket-ledger-backups/pocket_ledger_pd07_prewrite_20261202T095005+0700.db
Backup SHA-256:
e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac

Isolated restore:
/tmp/pocket_ledger_pd07_prewrite_20261202T095005+0700_restore.db
Restore SHA-256:
e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac
```

Production, backup, and restore matched:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 0
```

All deterministic fingerprints matched, integrity was `ok`, FK check was empty,
and the Production file remained unchanged during backup/restore.

## Planned fixture (not submitted)

Read-only selection identified:

```text
Account ID: 2
Current account balance: Rp575,948
Root Expense Category ID: 2
Budget Period ID: 1
Current Parent ceiling: Rp1,000,000
Planned Child name: PD07-Subcategory-20261202T0950
Planned Notes: PD07 functional smoke
Planned amount: Rp1,000
```

If a supported Child-creation path had existed, the exact intended deltas for
the one Expense were:

```text
categories: +1
transactions: +1
transaction_items: +1
account_movements: +1
selected Asset balance: -Rp1,000
budget_child_allocations: +1 when allocation step was separately submitted
```

No planned delta was executed.

## Child creation capability failure

The deployed Settings UI and HTTP routes accept only:

```text
Category name
Category type
```

`/settings/categories` calls `create_category` without `parent_category_id`.
`/settings/categories/batch` maps only `name` and `tx_type`.
`GET /api/categories` is read-only.
The rendered Settings form contains no Parent/Subcategory field.

The Add Transaction form supports an optional Subcategory control, but the
current Production has zero Child options (`data-parent-category` options = 0).

Therefore:

- a `PD07-Subcategory-*` cannot be created through a real application HTTP
  path;
- a Subcategory-classified Expense cannot be validly created;
- a Child allocation cannot be validly created;
- direct SQL insertion and direct service invocation are outside the authorized
  Production application path and were not attempted.

PD07-C was **SKIPPED / NOT APPLICABLE by route capability**. PD07-D and PD07-E
were **BLOCKED** by that prerequisite rather than retried or replaced with a
parent-only/unrelated write.

## Read-only Savings regression

Without modifying Savings:

```text
Savings Goals in DB: 3
All 3 rendered in Production Budgeting: YES
False "No Savings Goals yet": NO
Cancel GET/navigation links: 5
```

The no-cycle message is conditionally supported by the template, but the current
Production has a valid cycle so that branch correctly did not render. No Cancel
action, Goal edit, Goal POST, or Savings mutation was performed.

## Final state

```text
Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72

Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Backend /health: 200
LAN /health: 200
Container: healthy, restart count 0
Image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d
```

All PD07-start counts and fingerprints remained unchanged. Production
business data was not modified.

Development port 8012 remained PID `949205`, healthy, and untouched.

## Disposition and stop condition

PD07 artifact disposition:

- fresh backup retained;
- isolated restore retained;
- no PD07 Category, Transaction, Item, Movement, or Allocation created;
- no PD07 entity ID exists to clean;
- no backup/database/image cleanup performed.

Required follow-up before PD07 can be rerun:

- provide an approved real HTTP/application path for Parent-scoped Child
  creation, or explicitly redefine the Production smoke to a valid parent-only
  scenario through separate approval;
- do not bypass the gap with manual SQL.

PD07 status: **HOLD**.

PD08 is not authorized as a safe next gate after this failed functional gate.
No migration, rebuild, Caddy/firewall change, unrelated cleanup, or Development
mutation occurred. STOP.

---

# H05-F01 — Child Category Management Remediation

Status: **PASS — DEVELOPMENT ONLY; PD07 NOT RESUMED**

Captured at `2026-12-02` after 09:53 WIB.

## Root cause

PD07 held because the H05 schema, Transaction consumer, and Budget consumer
supported Subcategories, but Settings/API producer routes discarded the
hierarchy relationship. Settings Category create/edit accepted only `name` and
`tx_type`; no supported application path could provide `parent_category_id`.

Production was not used for this remediation.

## Files changed

```text
app/services/settings.py
app/web.py
app/templates/settings.html
app/static/app.js
assets/css/input.css
app/static/app.css
tests/test_categories_ui.py
tests/test_settings_services.py
```

No migration or application schema change was added.

## Implemented Category contract

Create and edit now accept optional `parent_category_id`:

- empty/`NULL` means Root Category;
- parent must exist;
- parent must be active;
- parent must remain a root;
- child and parent must share transaction type;
- the existing H05 rule remains: only Expense Categories may have Children;
- self-parent is rejected;
- a Child cannot be used as a Parent;
- a Parent with Children cannot become a Child;
- circular hierarchy transitions are therefore rejected;
- existing Root Categories remain valid and backward compatible;
- Parent/Type changes are explicitly rejected after Transaction or Budget
  history exists for that Category;
- active-state-only posts remain backward compatible.

The Settings Category batch and single-create routes parse
`parent_category_id`; the edit route accepts full Category fields. Read APIs
continue returning the existing `parent_category_id` value.

UI:

- create and edit include `Parent Category (optional)`;
- `None · Root Category` is explicit;
- Parent options are filtered by the selected transaction Type;
- JavaScript filtering is convenience only;
- service validation is authoritative.

## Validation matrix

| Case | Result |
|---|---|
| Root creation | PASS |
| Child under active matching Root | PASS |
| same transaction type | PASS |
| existing Roots unchanged | PASS |
| missing Parent | REJECT |
| inactive Parent | REJECT |
| Child as Parent | REJECT |
| Parent/Child type mismatch | REJECT |
| self-parent | REJECT |
| circular/invalid hierarchy transition | REJECT |
| referenced Category reparent/type transition | REJECT |
| FK enforcement | remains enabled |

## Automated tests

Focused Category/H05 evidence:

```text
13 passed / 0 failed
```

Added four F01 regression tests covering:

1. HTTP Child creation and Transaction/Budget consumer visibility;
2. HTTP invalid Parent, inactive Parent, type, depth, self, and circular
   rejection;
3. HTTP Child edit;
4. service edit/reparent validation and Root preservation.

Full regression:

```text
Before H05-F01: 152 passed / 0 failed
After H05-F01:  156 passed / 0 failed
New F01 tests: 4
Failures: 0
```

## Development functional evidence

Canonical Development preview remained `http://192.168.1.6:8012`, PID
`1266363` after the final Development-only restart, using:

```text
/tmp/pocket-ledger-h05-g08-fat.db
```

Retained uniquely tagged DEV data:

```text
Child Category:
ID 21
Name H05-F01-DEV-20261202T0958
Parent Category ID 1 (Food)
Type EXPENSE
Active true

Budget Period ID: 1
Parent Budget Ceiling: Rp10,000
Child Allocation: Rp1,000
Allocated: Rp1,000
Unallocated: Rp9,000

Expense Transaction ID: 6
Item ID: 7
Item Category ID: 21
Notes: PD07 path remediation proof
Amount: Rp1,000
Account Movement ID: 6
Payment Account ID: 2
Balance delta: -Rp1,000
```

Exact Development deltas:

```text
categories: 16 -> 17
transactions: 5 -> 6
transaction_items: 6 -> 7
account_movements: 5 -> 6
budget_category_limits: 4 -> 5
budget_child_allocations: 7 -> 8
Cash balance: Rp500,000 -> Rp499,000
```

Read-only rendering proved:

- Settings shows the Child as `Subcategory of Food`;
- Add Transaction exposes the Child under the Food Parent;
- History renders Food, the H05-F01 Subcategory, Notes, and Rp1,000;
- Budget edit renders the Child allocation row;
- Parent Ceiling Rp10,000, Allocated Rp1,000, Unallocated Rp9,000;
- Actual Rp1,000 and Remaining Rp9,000;
- Child allocation did not duplicate or increase the Parent ceiling.

Development integrity:

```text
integrity_check: ok
foreign_key_check: empty
tagged Child count: 1
tagged Item/Notes count: 1
```

## Safety and next gate

Production remained unchanged:

```text
Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72

Container:
e6c9d2b89d5a2ad62fe5b4ee266494bbd62be697c55cf1b18840223e24484e0a
Image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d
Health: HTTP 200
```

No Production database, container, migration, Caddy, or firewall change
occurred. PD07 was not resumed and PD08 was not executed.

Next safe action: **Design a minimal H05-F01 Production patch deployment, then
resume PD07** through the newly supported real application path.

---

# F01-PD01 — Minimal Production Application Patch

Status: **PASS — PD07 NOT RESUMED**

Captured at `2026-12-02` after 10:05 WIB.

## Preflight and source lock

Production preflight exactly matched the post-PD06/H05-F01 baseline:

```text
Old image:
sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d

Production DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72

Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Transactions: 22
Child Categories: 0
Child Allocations: 0
```

PD07 backup retained and verified:

```text
/home/raspi/pocket-ledger-backups/pocket_ledger_pd07_prewrite_20261202T095005+0700.db
e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac
```

Source lock:

```text
Compile: PASS
CSS build: PASS
Focused F01 suite: 8 passed / 0 failed
Complete suite: 156 passed / 0 failed
```

Key hashes:

```text
app/services/settings.py
0138d94f8ae8999373acdddffa5f11f7ceb258ed0abc441f23aeb6e44f50ef4f

app/web.py
20edf735f704733521901e14b4bb0ed70fc5b32fa71de3d957002530c5f3a011

app/templates/settings.html
50ea8a953d8c2a345c93236d47b901b06da42f9f2c9865e7f75728ebeee4113f

app/static/app.js
5d626bfd5a26e127bb0601928571d720bc1fbe82a2a1d91964d963d43fe5674f

app/static/app.css
7bb320cf437991dff6c0b8bf41bb366a597c8b58f62749c051cd27eb01597c65

tests/test_categories_ui.py
cf5f918f3f87f3b23206758a11699cbd908e1e40caaa362d3fa11e6b372f594d

tests/test_settings_services.py
6a9c775c8b29b2aea544586c0712393c0b5e458232fb552a726ebe9808e9f0a8

app/services/transactions.py
0b93f8c0a08564caeaec6ffb6bbef4f30b292441649ee19d401c98309c610198

app/services/planning.py
3d65174efe4110b06294d3ff3deb6f744c5103677d4ec42ebc5c190c6328e5b5
```

## Immutable candidate and offline validation

```text
Tag:
pocket-ledger-pocket-ledger:f01-pd01-20261202T1007

Image ID:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95

Created:
2026-12-02T10:07:41.294322997+07:00

Size:
232985567 bytes
```

Offline isolated DB:

```text
/tmp/pocket_ledger_f01-pd01_offline_20261202T1008.db
Final SHA-256:
37732d6041302ffc5bb3b66daccc26907cd31f796e8443b0024662bcbf581fcf
```

Offline validation container:

```text
56ff1cdca87ff135c1bf647c5fdc586d9bbc49a930cb34662a363cbfb25c4c19
Ports: none
Network: none
Health: healthy
```

Candidate validation proved:

- no embedded `.db`, `.sqlite`, or `.sqlite3` under `/app`;
- no Alembic upgrade/downgrade startup command;
- Alembic head and DB revision `436635b7f223`;
- runtime `PRAGMA foreign_keys=1`;
- integrity `ok`, FK check empty;
- Settings, Add Transaction, Budgeting, History, and root pages HTTP 200;
- `Parent Category (optional)`, create/edit controls, and Root option present;
- Transaction Subcategory and Budget Child consumers remain present.

Isolated writes:

- valid HTTP batch Child POST returned 303;
- Category count changed 10 -> 11;
- missing Parent POST returned 422;
- Child-as-Parent POST returned 422;
- FK check remained empty and integrity remained `ok`.

The offline container was stopped and retained; it was not deleted.

## Production cutover

Only the Pocket Ledger Production container was recreated with the validated
candidate. Preserved:

- Production bind mount;
- `DATABASE_URL=sqlite:////data/pocket_ledger.db`;
- `127.0.0.1:8002 -> 8000`;
- `unless-stopped`;
- existing network;
- Caddy/firewall;
- Development 8012.

New Production container:

```text
ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808
```

## Read-only post-cutover evidence

```text
Container: healthy
Restart count: 0
Backend /health: 200
LAN /health: 200
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Read-only GET results:

```text
/ 200
/settings 200
/transactions 200
/transactions/new 200
/budgeting?edit_period=1&edit_section=spending 200
```

Rendered Production capability:

- `Parent Category (optional)`;
- create Parent selector;
- Root Category option;
- Category Edit control;
- Transaction Subcategory consumer;
- Budget selector/Child allocation region;
- structured Transaction History.

No form was submitted in Production.

## Zero-data-delta proof

Production DB SHA-256 before and after:

```text
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72
```

Every count and deterministic fingerprint matched:

```text
accounts: 7
categories: 10
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 22
transaction_items: 30
account_movements: 28
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 0
```

Therefore:

- Child Category created in Production: **NO**
- Transaction/Budget/Savings write: **NO**
- migration/downgrade: **NO**
- cleanup: **NO**
- Caddy/firewall change: **NO**
- Development 8012/DB change: **NO**
- PD07 resumed: **NO**
- PD08 executed: **NO**

Rollback artifacts retained:

- PD05 runtime image:
  `sha256:434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d`;
- PD01 catastrophic backup;
- PD07 pre-write backup;
- offline F01 candidate container/database.

Next safe action: **PD07 Resume #1 — Controlled Functional Smoke**.
STOP before PD07.

---

# PD07 Resume #1 — Controlled H05 Production Functional Smoke

Status: **PASS — PD08 NOT EXECUTED**

Captured at `2026-12-02` after 11:22 WIB.

## Resume baseline

```text
Production image:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95

Production container:
ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808

Pre-write DB SHA-256:
09d4df24118e04b23d389762addf4240a8a8731816230179d0522117dddb8a72

Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Transactions: 22
Child Categories: 0
Child Allocations: 0
```

The F01-PD01 deployment was present and the PD07 pre-write backup remained
verified:

```text
/home/raspi/pocket-ledger-backups/pocket_ledger_pd07_prewrite_20261202T095005+0700.db
e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac
```

No existing `PD07`-tagged Production record was found. All baseline counts and
fingerprints matched the prior locked evidence.

## Derived Production fixture

```text
Child name: PD07-Subcategory-20261202T1125
Notes/tag: PD07 functional smoke
Amount: Rp1,000
Payment Account ID: 2 (BCA, active Asset/Bank)
Account balance before: Rp575,948
Parent Category ID: 2 (Core Living)
Budget Period ID: 1
Period: 25 Nov 2026 - 24 Dec 2026
Parent ceiling before: Rp1,000,000
```

Expected:

```text
Child creation: categories +1 only
Expense: transactions +1, transaction_items +1, account_movements +1
Account balance: -Rp1,000
Child allocation: budget_child_allocations +1
Parent ceiling: unchanged
```

## Child Category

Exactly one Settings batch POST was submitted:

```text
HTTP: 303
Child ID: 11
Name: PD07-Subcategory-20261202T1125
Parent ID: 2
Type: EXPENSE
Active: true
```

Observed delta:

```text
categories: 10 -> 11
all other business counts unchanged
integrity_check: ok
foreign_key_check: empty
```

Settings rendered the Child and its Parent relationship.

## Expense

Exactly one `/transactions` POST was submitted:

```text
HTTP: 303
Transaction ID: 27
Type: EXPENSE
Actual Date: 2026-12-02
Budget Period ID: 1
Counterparty/tag: PD07 functional smoke

TransactionItem ID: 31
Category ID: 11
Notes: PD07 functional smoke
Amount: Rp1,000

AccountMovement ID: 37
Account ID: 2
Role: SOURCE
Balance delta: -Rp1,000
```

Observed:

```text
transactions: 22 -> 23
transaction_items: 30 -> 31
account_movements: 28 -> 29
BCA balance: Rp575,948 -> Rp574,948
integrity_check: ok
foreign_key_check: empty
```

Production History rendered:

```text
Category: Core Living
Subcategory: PD07-Subcategory-20261202T1125
Notes: PD07 functional smoke
Amount: Rp1,000
```

## Child Allocation

The current Parent form was read before submission:

```text
Parent ID: 2
Ceiling: 1000000
Active Child ID: 11
Existing Child amount: 0
```

Exactly one Budget POST was submitted with the unchanged Parent ceiling and:

```text
HTTP: 303
Allocation key: period 1 / child 11
Planned amount: Rp1,000
```

Result:

```text
budget_child_allocations: 0 -> 1
budget_category_limits count remained 4
Parent ceiling remained Rp1,000,000
Allocated: Rp1,000
Unallocated: Rp999,000
Parent Actual: Rp1,000
Parent Remaining: Rp999,000
integrity_check: ok
foreign_key_check: empty
```

No Parent ceiling double-count occurred.

## Savings and final reconciliation

Savings remained read-only:

```text
savings_goals: 3
All three rendered: YES
False "No Savings Goals yet": NO
Cancel/navigation capability present: YES
```

Every unchanged table fingerprint matched baseline. For the four mutated ledger
tables, removing exactly the authorized PD07 rows reproduced the pre-write
fingerprints:

```text
categories excluding ID 11: MATCH
transactions excluding ID 27: MATCH
transaction_items excluding ID 31: MATCH
account_movements excluding ID 37: MATCH
```

Final counts:

```text
accounts: 7
categories: 11
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 23
transaction_items: 31
account_movements: 29
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 1
```

Every delta was explained by the one authorized Child, one Expense, one Item,
one Movement, and one Child allocation.

Post-write Production DB SHA-256:

```text
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a
```

Final runtime:

```text
Image:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Container: healthy
Restart count: 0
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Backend /health: 200
LAN /health: 200
```

Development remained PID `1266363` on port 8012, HTTP 200, with its isolated DB
hash unchanged.

## Disposition and boundaries

Retained through PD09:

- Category ID 11;
- Transaction ID 27;
- TransactionItem ID 31;
- AccountMovement ID 37;
- Child allocation key `(period 1, child 11)`.

No blind retries were performed: each authorized POST was submitted once.
No cleanup, migration/downgrade, rebuild/restart, Caddy/firewall change, Savings
mutation, or Development mutation occurred. PD08 was not executed.

Next safe gate: **PD08 Reboot / Persistence Validation**. STOP before PD08.

---

# PD08 — Host Reboot / Production Persistence Validation

Status: **PASS — PD09 NOT EXECUTED**

Pre-reboot captured at `2026-12-02T11:34:06+07:00`.

```text
Boot started: 2026-11-27 20:42:27
Uptime before reboot: 4 days, 14 hours, 51 minutes
Boot ID: 4125d0ef-6583-4c2a-8786-f525149d5a56
Production DB SHA-256:
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a
Image:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Container:
ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808
Alembic: 436635b7f223
foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

All Docker/Caddy/firewalld services were enabled and active. Production was
healthy on restart policy `unless-stopped` and bound only on
`127.0.0.1:8002`; ports 80 and 8012 were listening as expected.

The complete PD07-reconciled pre-reboot fingerprints, counts, PD07 IDs,
Rp1,000 allocation, and BCA Rp574,948 balance were captured and verified.
No pre-reboot mismatch occurred.

Development observation before reboot:

```text
PID: 1266363
Port: 8012
Health: 200
```

The Development process is standalone and is not the Production persistence
acceptance requirement.

## Reboot and automatic recovery

Exactly one host reboot command was issued after the complete baseline. The
tool disconnected during the outage. First post-reconnect observation showed:

```text
New boot started: 2026-12-02 11:37:38
New boot ID: a84e07e8-4a2a-492b-a26e-60e29b5da909
Container automatic start: 2026-12-02T04:38:16.215867732Z
Post-reconnect time: 2026-12-02T11:51:50+07:00
Post-reconnect uptime: 14 minutes
```

The differing Uvicorn container start/host time representation reflects the
container/runtime timestamp encoding; the observed new boot ID and new host
boot time prove the reboot occurred.

Docker, Caddy, and firewalld were enabled and active after boot. Production
returned automatically without `docker compose up`, recreate, restart, or
manual intervention:

```text
Container:
ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808

Image:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95

Health: healthy
Restart count: 0
Restart policy: unless-stopped
Binding: 127.0.0.1:8002 -> 8000
Mount: production-data -> /data
TCP 80: listening
Backend /health: 200
LAN /health: 200
```

This proves automatic Production recovery. The same container ID and image were
used; no manual container recovery command was run after reboot.

## Post-boot data persistence

Post-boot Production DB SHA-256:

```text
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a
```

The DB hash exactly matched the pre-reboot value.

Post-boot schema/runtime:

```text
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Every complete table fingerprint and count matched the PD08 pre-reboot baseline:

```text
accounts: 7
categories: 11
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 23
transaction_items: 31
account_movements: 29
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 1
```

PD07 evidence retained exactly:

```text
Child 11:
PD07-Subcategory-20261202T1125
Parent 2
Type EXPENSE
Active true

Transaction 27:
PD07 functional smoke
Date 2026-12-02
Period 1

Item 31:
Transaction 27
Category 11
Notes PD07 functional smoke
Amount Rp1,000

Movement 37:
Transaction 27
Account 2
Role SOURCE
Delta -Rp1,000

Allocation:
Period 1 / Child 11 / Rp1,000

BCA balance:
Rp574,948
```

## Post-boot read-only application smoke

GET responses:

```text
/ 200
/health 200
/settings 200
/transactions 200
/transactions/new 200
/budgeting 200
/budgeting?edit_period=1&edit_section=spending&parent_category_id=2 200
```

Rendered persistence:

- Settings retained the PD07 Child;
- History retained Parent `Core Living`;
- History retained the PD07 Subcategory, Notes, and Rp1,000;
- Parent editor retained Child 11 allocation Rp1,000;
- Parent Ceiling remained Rp1,000,000;
- Allocated remained Rp1,000;
- Unallocated remained Rp999,000;
- all 3 Savings Goals remained visible.

No POST, form submission, migration, rebuild, or business write occurred after
boot.

## Development observation

Before reboot, :8012 was a standalone Uvicorn process at PID `1266363`. After
reboot, no :8012 listener existed and the old PID file was no longer backed by
a live process.

Status: **EXPECTED / NON-BLOCKING**. The authoritative runbook treats :8012 as
a Development preview and does not define it as boot-persistent or part of
Production persistence acceptance. It was not restarted during PD08.

## Final PD08 state

```text
Production image exact: YES
Production auto-start without manual intervention: YES
Docker/Caddy/firewalld enabled and active: YES
Backend/LAN health: 200 / 200
Pre/post DB SHA: exact match
All counts/fingerprints: exact match
PD07 IDs and arithmetic: retained
Alembic/FK/integrity: PASS
Cleanup performed: NO
Business mutation performed: NO
PD09 executed: NO
```

Next safe gate: **PD09 Release Lock / Documentation**. STOP before PD09.

---

# PD09 — H05 Production Release Lock

Status: **PASS — RELEASE LOCKED**

Captured at `2026-12-02` after the final read-only PD09 recheck.

## Final Production verdict

```text
H05 PRODUCTION RELEASE = RELEASED / KNOWN-GOOD
Image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
Production DB SHA-256:
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a
integrity_check: ok
foreign_key_check: empty
Backend/LAN: HTTP 200 / 200
Container: healthy, restart count 0, restart policy unless-stopped
```

The complete gate sequence PD00-PD09 is PASS. H05 is the documented
known-good Production release and remains separate from unresolved backlog.

## Final release data

```text
Accounts: 7
Categories: 11
Budget configs: 1
Budget periods: 1
Budget limits: 4
Transactions: 23
Transaction items: 31
Account movements: 29
Savings goals: 3
Savings goal allocations: 3
Budget child allocations: 1
```

Every complete table fingerprint matched the PD09 baseline after the read-only
release smoke.

## Intentional release-validation data

These records are intentional H05 PD07 evidence and must be retained until a
separately approved, dependency-aware housekeeping gate:

```text
Category:
ID 11
Name PD07-Subcategory-20261202T1125
Parent ID 2
Type EXPENSE
Active true

Transaction:
ID 27
Notes/counterparty PD07 functional smoke
Actual date 2026-12-02
Period 1

Transaction item:
ID 31
Transaction 27
Category 11
Notes PD07 functional smoke
Amount Rp1,000

Account movement:
ID 37
Transaction 27
Account 2
Role SOURCE
Delta -Rp1,000

Child allocation:
Period 1
Child 11
Planned Rp1,000
```

Post-release account reconciliation:

```text
BCA effective balance: Rp574,948
Parent Core Living ceiling: Rp1,000,000
Allocated: Rp1,000
Unallocated: Rp999,000
```

Do not classify these records as stale/corrupt merely because they are tagged
validation data.

## Recovery asset register

Retained assets and verified purposes:

| Asset | Purpose |
|---|---|
| `pocket_ledger_pd01_20261202T091145+0700.db` SHA-256 `d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54` | pre-H05 catastrophic database recovery authority |
| `pocket_ledger_pd07_prewrite_20261202T095005+0700.db` SHA-256 `e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac` | pre-functional-write H05 recovery point |
| F01 image SHA-256 `af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95` | current H05 Production release |
| PD05 image SHA-256 `434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d` | previous runtime recovery/reference image |
| original/pre-H05 image SHA-256 `0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c` | earlier runtime rollback/reference |

Recovery authority is limited to validation already evidenced in this runbook.
No unvalidated restore claims are added.

## Release regressions and persistence

- H05-F01 final regression: `156 passed / 0 failed`.
- H05-PFK runtime enforcement remained `foreign_keys=1`.
- Host reboot used one controlled reboot and Production returned automatically
  under `unless-stopped`.
- Pre/post reboot DB SHA-256 remained
  `eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a`.
- Post-reboot PD07 rows and arithmetic remained intact.
- Development :8012 was down after reboot and was not restarted by PD08/PD09;
  this remains a separate Development lifecycle observation.

## Open items outside release lock

Open items remain:

- H04-01C desktop/mobile final visual recheck;
- H04-TYPOGRAPHY typography harmonization;
- H02 Transaction Edit/Pencil;
- H03 Batch Transaction Entry;
- remaining H04/UX work;
- ATM-01 recurring bills/reminders;
- ATM-02 attention/action-needed dashboard;
- ATM-03 shared household;
- ATM-04 debt/assets/investment;
- ATM-05 AI-assisted input.

## Zero-mutation and final boundary

PD09 was read-only. It performed no Production POST, migration, rebuild,
restart, reboot, Caddy/firewall change, database cleanup, or image/backup
deletion.

Before/after PD09:

- Production DB SHA-256 unchanged;
- all counts/fingerprints unchanged;
- Production container/image unchanged;
- Development :8012 not restarted;
- retained recovery assets unchanged.

Next separate activity: **HK00 Read-Only Artifact Inventory / Classification**.
PD09 does not authorize housekeeping or deletion.

---

# HK00-HK02 — Safe Housekeeping Assessment

Status: **ASSESSMENT COMPLETE — NO DELETIONS OR MUTATION AUTHORIZED**

Captured at `2026-12-02T12:03` during the post-release host state.

## HK00 inventory

Production runtime:

```text
Container: ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808
Image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Mount: /home/raspi/pocket-ledger/production-data -> /data
DATABASE_URL: sqlite:////data/pocket_ledger.db
Binding: 127.0.0.1:8002 -> 8000
Compose project/network: pocket-ledger / pocket-ledger_default
Docker volume: none
Container restart policy: unless-stopped
```

Current SQLite inventory read-only:

| Path | Size | SHA-256 | Revision | Integrity | FK rows | Key counts |
|---|---:|---|---|---|---:|---|
| `production-data/pocket_ledger.db` | 131072 | `eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a` | `436635b7f223` | ok | 0 | 23 T / 31 TI / 29 AM / 11 C / 1 A |
| `data/pocket_ledger.db` | 110592 | `3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c` | `b68d07c2727a` | ok | 0 | canonical Development, 11 C / 0 T |
| `data/pocket_ledger_fat.db` | 110592 | `d22c9e41be01a744f2714f3a6d267ba163b657e149f314ed489a5fd9752f3169` | `b68d07c2727a` | ok | 0 | FAT evidence snapshot |
| `data/pocket_ledger_delete_refat.db` | 110592 | `521acb220e23256a09ba071a0c926f6c0ab5c7ea35b571fd17659eeb91547afb` | `b68d07c2727a` | ok | 0 | H01 evidence snapshot |
| `restore-test/pocket_ledger.db` | 110592 | `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b` | `b68d07c2727a` | ok | 0 | isolated restore evidence |
| backup `pocket_ledger_20261118_213911.db` | 110592 | `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b` | `b68d07c2727a` | ok | 0 | historical empty backup |
| backup `pocket_ledger_20261118_213920.db` | 110592 | `944f3b5173062ccdc0e6c769d633267dd6adcc6abc1fc280ffbdfc2dfc71492b` | `b68d07c2727a` | ok | 0 | canonical historical backup |
| PD01 backup `pocket_ledger_pd01_20261202T091145+0700.db` | 110592 | `d8b32cbd1c354cdd7ec9e2e580b061b1125f53808fd8476c765d5d0e5dff5a54` | `b68d07c2727a` | ok | 0 | pre-H05 rollback, 22 T |
| PD07 backup `pocket_ledger_pd07_prewrite_20261202T095005+0700.db` | 131072 | `e5ee4d27fe407d9bfc03bc93c6a94403c1fd25c3536446bed15c572b6d37cbac` | `436635b7f223` | ok | 0 | pre-PD07 functional-write, 22 T / 0 A |
| `data/pocket_ledger.before_g10_6_2_20261117T084501Z.db` | 110592 | `5a58e51fc17ef5236c48f7bf66ab76f82ab29d3e72c20e814c9e1d77081c04fc` | `b68d07c2727a` | ok | 0 | historical snapshot |
| `data/pocket_ledger_fat.after_manual_fat02_20261117T151647Z.db` | 110592 | `772c5ab07cdd9065a879049afd3b8333eb02b099ef1b5a85064b6d778bf73962` | `b68d07c2727a` | ok | 0 | FAT evidence |
| `data/pocket_ledger_fat.before_fat01ux_20261117T104605Z.db` | 110592 | `bab4f33d596b0d16248ac58133530dc2b9c5a0e7056e391189e3cb4bf5359107` | `b68d07c2727a` | ok | 0 | historical FAT snapshot |
| `data/pocket_ledger_fat.before_fat02_polish_20261117T132417Z.db` | 110592 | `47916b025eda7f93fffdbc310c3f1327856c35c30c6dfafde8e35db3a59dbd48` | `b68d07c2727a` | ok | 0 | historical FAT snapshot |
| `data/pocket_ledger_fat.before_goal_lifecycle_20261117T141331Z.db` | 110592 | `054e42c23f4152ba94607e054ab86b7fc00dc9d18047452bb50db5739dfa4c62` | `b68d07c2727a` | ok | 0 | historical FAT snapshot |

The table abbreviations are C=Categories, T=Transactions, TI=Transaction Items,
AM=Account Movements, A=Child Allocations. The hashes above are the full values
captured from the read-only inventory or the existing runbook evidence records.

Disk usage:

```text
Root: 29 GB / 23 GB used / 5.1 GB available
Pocket Ledger project: 139 MB
Backups directory: 456 KB
Temporary /tmp: 5.8 MB
Docker: 466.7 MB reported
Docker reclaimable: 465.2 MB
Docker build cache: 1.417 MB, reclaimable
Named Docker volumes: 0
```

## HK01 classification

| Artifact | Classification | Evidence |
|---|---|---|
| `production-data/pocket_ledger.db` | KEEP_PRODUCTION | live Compose bind mount and canonical Production DB |
| `data/pocket_ledger.db` | KEEP_DEV | canonical Development source DB; locked boundary |
| `data/pocket_ledger_fat.db` | KEEP_EVIDENCE | protected FAT evidence documented by the runbook |
| `data/pocket_ledger_delete_refat.db` | KEEP_EVIDENCE | protected H01 delete re-FAT evidence |
| `restore-test/pocket_ledger.db` | KEEP_EVIDENCE | validated isolated restore target; never Production |
| canonical backup `pocket_ledger_20261118_213920.db` | KEEP_ROLLBACK | runbook canonical Production backup |
| duplicate backup `pocket_ledger_20261118_213911.db` | QUARANTINE_CANDIDATE | same observed hash as the isolated restore/empty backup family; no evidence or runtime reference is configured for automatic deletion |
| PD01 backup `pocket_ledger_pd01_20261202T091145+0700.db` | KEEP_ROLLBACK | pre-H05 catastrophic authority; hash and restore verified |
| PD07 backup `pocket_ledger_pd07_prewrite_20261202T095005+0700.db` | KEEP_ROLLBACK / KEEP_EVIDENCE | pre-functional-write H05 recovery point |
| historical FAT/development snapshots | KEEP_EVIDENCE | explicitly named evidence snapshots; runbook references them |
| current F01 image `af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95` | KEEP_PRODUCTION | current container image and release lock |
| PD05 image `434dcab7b950368248d481ff2650144ede957d8f2fdce7d1a7e72e1d471f524d` | KEEP_ROLLBACK | previous runtime recovery/reference image |
| PD02 PFK image `36a93c33b137d4ad12556d2fcf4da9148992cf18e639a1d8f645d00ddfcf5b67` | KEEP_ROLLBACK / KEEP_EVIDENCE | validated PFK-only runtime stage |
| original image `0f0deba77d4e64760e64cc4ab0c35d7d0d13d61d0af100df53655d724e1eb63c` | KEEP_ROLLBACK / KEEP_EVIDENCE | pre-H05 runtime/reference image |
| current `pocket-ledger-pocket-ledger-1` | KEEP_PRODUCTION | live container with Production mount |
| stopped `pocket-ledger-f01-pd01-offline` | QUARANTINE_CANDIDATE | no live Production role; mount source is a temporary isolated DB |
| stopped `pocket-ledger-pd05-offline` | QUARANTINE_CANDIDATE | no live Production role; mount source is a temporary isolated DB |
| Docker build cache | UNKNOWN_HOLD | shared/global cache provenance; not proven Pocket Ledger-only |
| Docker volumes | KEEP_PRODUCTION | no Pocket Ledger named volumes exist; the live DB is host bind-mounted |
| Docker network `pocket-ledger_default` | KEEP_PRODUCTION | current Compose runtime network |
| Copilot tool-output temp files | QUARANTINE_CANDIDATE | session/tool output, 138337 bytes total across four current files; no code or database authority |

No artifact is assigned `DELETE_CANDIDATE` under HK00-HK02 because a
safe deletion target was not proven. HK03 remains not authorized.

## HK02 proposed quarantine list

The following is a proposal only; HK03 was not authorized and no removal was
performed:

```text
QUARANTINE_CANDIDATE:
1. /home/raspi/pocket-ledger-backups/pocket_ledger_20261118_213911.db
   size 110592 bytes
   reason: duplicate SHA/restore family and no active runtime/reference proof

2. Docker container pocket-ledger-f01-pd01-offline
   mount source: /tmp/pocket_ledger_f01-pd01_offline_20261202T1008.db
   status: exited
   reason: isolated validation only

3. Docker container pocket-ledger-pd05-offline
   mount source: /tmp/pocket_ledger_pd05_20261202T0937_offline-validation.db
   status: exited
   reason: isolated validation only

4. Copilot tool-output temp files:
   /tmp/copilot-tool-output-1796187207932-1.txt 27144 bytes
   /tmp/copilot-tool-output-1796187569194-2.txt 58742 bytes
   /tmp/copilot-tool-output-1796187828168-3.txt 21248 bytes
   /tmp/copilot-tool-output-1796188007118-4.txt 31203 bytes
   reason: session/tool scratch, no runtime or release authority
```

Estimated proposed HK03 reclaim if all above candidates are approved:

```text
Duplicate backup: 110592 bytes
Copilot tool-output scratch: 138337 bytes
Container metadata: no reported writable bytes
Mount source DB files: no longer present in /tmp
Estimated reclaim: ~248929 bytes (about 0.24 MB)
```

The Docker build cache has 1.417 MB measured and is not proposed for HK03
because it is shared build infrastructure and no Pocket Ledger-only ownership
was proven.

Remaining temporary named DB evidence is no longer present after reboot:

```text
H05 FAT / offline F01 / offline PD05 / PD03 FK / PD01 and PD07 restore copies:
ABSENT
```

No live mount or runtime reference was found for the proposed stopped offline
containers or the duplicate backup. This is an HK00-HK02 assessment only;
HK03 quarantine/removal authorization is still required.

---

# H06-G00 — Dashboard & Financial Insights Design Contract

Status: **PASS — DESIGN ONLY; H06-G01 NOT AUTHORIZED**

Captured on `2026-12-02` as a read-only design gate. H06 implementation has not
started and no Production, schema, container, Caddy/firewalld, or database
mutation was performed.

## 1. Business objective

H06 provides a clear, lightweight Dashboard that answers:

1. What money is available now?
2. What income and spending occurred in the current month?
3. What changed in the latest six calendar months?
4. Where was monthly Expense spending concentrated?
5. How healthy is the selected Budget?
6. How far are Savings Goals from their targets?

The Dashboard is a read-only aggregation surface. It must not become a second
ledger, planning engine, cache of account balances, or source of write
transactions.

## 2. Metric dictionary

| Metric | Display name | Source of truth |
|---|---|---|
| Total Available Balance | Available Money | Account opening balances plus account movements |
| Current-month Income | Income | `TransactionItem.amount` on `TransactionType.INCOME` rows |
| Current-month Expense | Spending | `TransactionItem.amount` on `TransactionType.EXPENSE` rows |
| Net Cash Flow | Cashflow | Net Asset `AccountMovement.balance_delta` for the date window |
| Account Balance | Account balance | Account opening balance plus all movements for that account |
| Monthly Income | 6-month Income series | Income items grouped by transaction Actual Date month |
| Monthly Expense | 6-month Expense series | Expense items grouped by transaction Actual Date month |
| Monthly Net | 6-month Net | Asset movement net per month, or `Income - Expense` only if the product contract later excludes transfers |
| Category Spend | Expense by effective Parent | Expense items grouped to effective Parent |
| Subcategory Spend | Expense by direct child | Expense items whose `category_id` names a child |
| Budget Remaining | Parent Remaining | Parent ceiling minus Parent Actual |
| Current Saved | Goal balance | Linked Asset opening plus all linked AccountMovements |

The metric names “Available Money” and “Cashflow” remain compatible with existing
Dashboard/API behavior:

- Existing UI label `Available Money`;
- Existing UI label `Cashflow`;
- Existing service fields `available_money` and `cashflow`.

H06 must not rename or duplicate these fields with cached alternate values.

## 3. Source tables

| Contract area | Tables |
|---|---|
| Account balances | `accounts`, `account_movements` |
| Monthly Income/Expense | `transactions`, `transaction_items`, `categories` |
| Net/Cash movement | `transactions`, `account_movements`, `accounts` |
| Category/Subcategory spending | `transaction_items`, `transactions`, `categories` |
| Budget health | `budget_periods`, `budget_category_limits`, `budget_child_allocations`, `categories` |
| Savings | `savings_goals`, `savings_goal_allocations`, `accounts`, `account_movements`, `transactions` |

No H06 table or schema change is required.

## 4. Exact formulas

### Account and available balance

```text
Account Balance(account) =
    account.opening_balance
  + SUM(account_movements.balance_delta
        WHERE account_movement.account_id = account.id)
```

This formula is authoritative. H06 must not read or add a cached
`current_balance` database field.

```text
Available Balance =
    SUM(active Account Balance
        WHERE account.kind = ASSET
        AND account.active = true
        AND account.is_reserved = false)
```

Liability Account balance is the opening balance plus movements and remains
separate. Net Worth remains:

```text
Net Worth =
    SUM(ASSET balances)
  - SUM(LIABILITY balances)
```

Reserved assets are shown in Account Balance but excluded from Available Balance.
Inactive accounts are shown only where an inactive-account policy is explicitly
enabled; they are never silently included in Available Balance.

### Current-month Income

```text
Current-month Income =
    SUM(TransactionItem.amount)
  FROM TransactionItem
  JOIN Transaction
 WHERE Transaction.tx_type = INCOME
   AND Transaction.tx_date >= first day of current calendar month
   AND Transaction.tx_date <= report_date
```

### Current-month Expense

```text
Current-month Expense =
    SUM(TransactionItem.amount)
  FROM TransactionItem
  JOIN Transaction
 WHERE Transaction.tx_type = EXPENSE
   AND Transaction.tx_date >= first day of current calendar month
   AND Transaction.tx_date <= report_date
```

Every Expense item is counted once. It is never derived from summed Parent/Child
budget roll-ups.

### Net Cash Flow

H06 uses existing KPI semantics, not an invented Income-minus-Expense formula:

```text
Net Cash Flow =
    SUM(AccountMovement.balance_delta)
  FROM AccountMovement
  JOIN Transaction
  JOIN Account
 WHERE Account.kind = ASSET
   AND Transaction.tx_date >= window_start
   AND Transaction.tx_date <= window_end
```

Therefore Income, Expense, and Asset Transfers all remain visible through their
actual ledger movements. Credit-card payments may reduce liability balance
without reducing Asset Cashflow.

### Rolling 6-month series

Each series point uses the inclusive calendar month:

```text
Month start = first date of month at 00:00 local/host calendar date
Month end   = last date of month
Windows     = oldest five complete months + current month through report_date
```

For the current month, `month_end` for reporting is `report_date`, not the last
calendar day, to prevent future dates from appearing. For older complete months,
the end is the final calendar day.

No timezone conversion is introduced. SQLite stores/report dates as application
calendar dates; the host local date is the existing contract.

Income, Expense, and Net per month use the same date joins and are zero-filled
when no Transaction exists.

### Category/Subcategory spending

For each Expense item:

```text
effective_parent_id =
    category.parent_category_id
    if item category is a Child
    else item.category_id
```

Spending = sum items once under effective Parent. When a Child is present:

```text
Parent roll-up = sum parent-only items + sum direct-child items
```

Do not additionally sum Child amounts into the overall total.

### Budget health

For the selected/active Budget Period:

```text
Parent Ceiling = BudgetCategoryLimit.amount_limit
Child Allocated = SUM(BudgetChildAllocation.planned_amount
                      for active direct children)
Unallocated = Parent Ceiling - Child Allocated

Parent Actual =
    SUM(Expense TransactionItems for Parent-only Category)
  + SUM(Expense TransactionItems for direct active/included Children)

Parent Remaining = Parent Ceiling - Parent Actual
Child Remaining = Child planned allocation - Child actual
```

Missing allocations mean zero; explicit zero rows are not required.

### Savings cards

```text
Current Saved =
    linked account.opening_balance
  + SUM(linked account AccountMovement.balance_delta)

Remaining = MAX(target amount - Current Saved, 0)
Progress = CLAMP(Current Saved / target amount, 0, 100%)
Actual This Cycle =
    SUM(positive DESTINATION movements to the linked Asset
        for qualifying Transfer Transactions within selected period)
Remaining This Cycle =
    Planned This Cycle - Actual This Cycle
```

Savings Goal master records remain visible even if no period exists or is
selected.

## 5. Dashboard layout

Recommended server-rendered layout:

1. Page heading and reporting month;
2. four KPI cards:
   Available Balance, Income, Expense, Net Cash Flow;
3. Account Balance section:
   available total, asset/liability/reserved account rows;
4. 6-month Cash Flow section;
5. monthly Spending Category/Subcategory section;
6. selected Budget health/Parent remaining;
7. Savings Goal cards;
8. existing Recent Activity table remains compatible.

Desktop: KPI grid 4 columns; detail sections in two responsive columns.
Mobile: 390x844: KPI cards stack or become compact 2-column/1-column without
horizontal overflow; Account rows stack; chart/table values wrap; action controls
do not overlap.

## 6. Visualization approach

Frontend decision: **A. Existing native HTML/CSS/JS**.

Pocket Ledger already uses server-rendered Jinja2/HTMX, Tailwind-build tooling,
and native CSS/JS. No chart dependency is installed or required.

For H06 G01-G07 implementation:

- KPI cards: native HTML/CSS;
- Account proportions: CSS horizontal bars with semantic labels;
- 6-month Cash Flow: server-rendered CSS bar series or inline SVG generated by
  the server view model;
- Spending: native ranked rows/bar width, Category/Subcategory labels;
- Budget: existing table/card markup with plain progress bars;
- Savings: existing card markup with native CSS progress bars.

No external CDN, chart.js package, React migration, or runtime network dependency
is allowed. All chart data must be derived on the server and rendered from
trusted numeric view-model fields.

## 7. Empty and zero states

- No accounts: show “No accounts yet” and link/guide to Settings.
- No current-month Income/Expense: display zero, not null.
- No 6-month ledger data: retain six month labels with all values zero.
- No active available accounts: Available Balance = 0.
- No Budget Period: show “No current Budget Cycle” and no fabricated plan.
- No Child allocations: show zero allocated/unallocated as the Parent ceiling.
- No Spending items: show no-spending empty state.
- No Savings Goals: show “No Savings Goals yet” only if master list is empty;
  keep master Goals visible if no cycle exists.
- Negative account or liability balances: show signed money consistently and
  never clip currency values.

## 8. Performance assumptions

H06 should use bounded, indexed reads:

- account movement aggregation;
- transactions in the reporting month range;
- items joined to category for expense breakdown;
- one selected Budget Period;
- active goals and goal allocations.

Indexes already support transaction date, transaction budget period, item
transaction/category, and account movement relationships. Any future dashboard
query must remain bounded and avoid loading the entire ledger into Python only
to aggregate it.

## 9. Security/data exposure

The Dashboard is local household data. H06 must:

- not expose raw account IDs beyond existing route/UI needs;
- not return unfiltered ledger dumps;
- remain within existing GET/read-safety rules;
- not cache sensitive balances in browser storage;
- keep write routes isolated;
- avoid external scripts/fonts/CDNs.

## 10. Test strategy

Minimum future H06 tests:

- account balance opening + movements;
- reserved and inactive account treatment;
- current-month window boundaries;
- rolling six-month labels and zero months;
- Income/Expense/Net reconciliation;
- H05 effective-Parent spending roll-up;
- no Parent/Child double-count;
- Budget ceiling/allocated/unallocated/remaining;
- Savings Goal cycle independence and no-cycle visibility;
- zero/empty states;
- GET read-safety;
- mobile/desktop layout checks;
- H06 G01-G07 gate fixtures.

## 11. Scope boundaries

Out of H06:

- H02 Transaction Edit;
- H03 Batch Entry;
- H04/H04-Typography implementation;
- ATM candidates;
- schema changes unless a measured implementation gate proves they are required;
- external chart/CDN dependencies;
- cached account balance column;
- destructive cleanup.

## 12. H06 gate sequence

| Gate | Scope |
|---|---|
| G00 | Dashboard design contract — this gate |
| G01 | KPI view-model and current-month formulas |
| G02 | Account Balance section |
| G03 | 6-month native Cash Flow view |
| G04 | Parent/Subcategory monthly Spending view |
| G05 | Budget health view |
| G06 | Savings Goal cards |
| G07 | Dashboard integration, responsive layout, regression and isolated FAT |

G01-G07 require separate approval and implementation gates. No H06
implementation is authorized by this G00 contract.

---

# H06-G01-D/R/F — KPI Implementation / Regression / Development

Status: **PASS — DEVELOPMENT ONLY; G01-I/P AND G01 PRODUCTION PROMOTION NOT AUTHORIZED**

Captured on `2026-12-02`.

## Implementation files

```text
app/services/kpis.py
app/web.py
app/templates/dashboard.html
tests/test_kpis.py
tests/test_web.py
tests/test_g10_2_reconciliation.py
assets/css/input.css or app/static/app.css only if mobile rule changed
```

No database column, cached account balance, chart dependency, migration, or
schema change was added.

## KPI formulas

Available Balance:

```text
SUM(account.opening_balance + SUM(account_movements.balance_delta))
for active ASSET accounts where is_reserved=false
```

Current-month Income:

```text
SUM(transaction_items.amount)
from TransactionType.INCOME
where transaction.tx_date >= first day of as_of month
and transaction.tx_date <= as_of
```

Current-month Expense:

```text
SUM(transaction_items.amount)
from TransactionType.EXPENSE
where transaction.tx_date >= first day of as_of month
and transaction.tx_date <= as_of
```

Net Cash Flow:

```text
SUM(account_movements.balance_delta)
for ASSET accounts
within first day/as_of month
```

Net Cash Flow preserves existing G00 semantics:

- Income adds asset movement;
- Expense/asset purchase adds negative asset movement only for the paid-from
  account;
- credit-card expense does not reduce asset cashflow;
- Asset-to-Asset Transfer has source negative and destination positive and
  therefore net asset cashflow of zero;
- Asset-to-Liability Transfer reduces Asset Cashflow through the source.

## Implementation decisions

- `as_of` is explicit in service calls where month semantics are required.
- The existing API response shape remains four legacy keys:
  `net_worth`, `cashflow`, `spending`, `available_money`.
- The dashboard view-model exposes the G01 labels:
  `available_balance`, `income`, `expense`, `net_cash_flow`.
- The existing `available_money` remains the source for `available_balance`;
  no cached account balance is introduced.
- No chart or external dependency was added.
- Existing native 4-column/2-column KPI CSS remains the responsive model.

## Tests

Added deterministic coverage for:

- empty month;
- Income-only month;
- Expense-only month;
- mixed Income/Expense;
- first/last calendar-month boundary;
- reserved account exclusion;
- inactive account exclusion;
- opening-balance plus movement reconciliation;
- Asset Transfer not counting as Income or Expense;
- deterministic `as_of`;
- dashboard labels.

Focused KPI/dashboard tests:

```text
10 passed / 0 failed
```

Complete regression:

```text
Baseline before G01: 156 passed / 0 failed
After G01: 160 passed / 0 failed
New tests: 4
Failures: 0
```

The stale reconciliation test that expected the old Net Worth/Cashflow/
Spending/Available four-value dashboard ordering was updated to the approved
G01 labels and values. Its underlying ledger reconciliation assertions remain
unchanged.

## Canonical Development validation

Canonical Development database:

```text
data/pocket_ledger.db
SHA-256: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
```

Canonical Development remained at the pre-H05 schema; G01 was tested without
changing it. Canonical Development preview was started on:

```text
http://127.0.0.1:8012
PID: 17957
```

At `as_of=2026-12-31`, independent read-only database reconciliation produced:

```text
Available Balance: Rp110,500,000
Current-month Income: Rp0
Current-month Expense: Rp0
Net Cash Flow: Rp0
```

The dashboard rendered exactly four G01 labels and exactly these values.
The existing KPI CSS remains usable at 390px: the KPI grid switches from
4 columns to 2 columns in the existing responsive media rule, with
currency values wrapped by existing `overflow-wrap`.

## Production safety

Production remained unchanged:

```text
DB SHA-256:
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a
Image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Container: healthy, restart count 0
Backend health: 200
Alembic: 436635b7f223
Production write/restart/build/migration: NO
```

No chart dependency was added. No schema, cached balance, G02/G03, H02/H03,
H04, housekeeping, or Production promotion change was performed.

Next separate gate: **H06-G01-I/P — immutable candidate and isolated
Production-like G01 validation**, followed only by separately authorized G01
Production promotion.

## 13. H06-G00 acceptance

H06-G00 PASS requires:

- all six H06 metric areas have a source table and exact formula;
- available balance derives from Account opening values plus movements;
- current-month and rolling 6-month date boundaries are explicit;
- H05 effective-Parent spending prevents double-counting;
- Budget and Savings formulas are separated from actual ledger cash;
- frontend decision uses native existing technology and no external CDN;
- zero/empty states and mobile layout are defined;
- test gates cover formulas and reconciliation;
- no H06 implementation or Production mutation occurred.

Status: **PASS — DESIGN CONTRACT LOCKED**.
Next safe gate: **H06-G01 KPI implementation in Development only**.

---

# H06-GF00 — Grafana Analytics Architecture / Datasource Boundary

Status: **PASS — ASSESSMENT ONLY; GF01 NOT AUTHORIZED**

Captured on `2026-12-02`.

## GF00-A — Host and runtime findings

Host:

```text
CPU architecture: aarch64
CPU count: 4
Memory: 3.7 GiB
Available memory: approximately 1.4 GiB
Disk: 29 GB, approximately 5.1 GB free
Production listener: 127.0.0.1:8002
LAN/Caddy listener: TCP 80
Development listener: 8012, currently available as canonical Development port
Grafana listener TCP 3000: absent
```

Docker is running. The only Pocket Ledger container is
`pocket-ledger-pocket-ledger-1`, with image
`sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95`,
restart policy `unless-stopped`, and read-write host bind mount
`production-data/pocket_ledger.db -> /data/pocket_ledger.db`.

No Grafana container, Grafana image, Grafana package, plugin, listener, Caddy
route, firewall rule, compose service, or Datasource configuration was found or
created.

Docker reports 466.7 MB image size and 465.2 MB reclaimable across all images;
this is not a proof that all reclaimable space belongs to Pocket Ledger.

## GF00-B — Shared metric contract

Grafana must consume the same H06 formulas and H05 semantics, not independent
SQL that silently reinterprets financial meaning.

| Grafana metric | Authoritative source | Contract |
|---|---|---|
| Available Balance | `accounts`, `account_movements` | active, non-reserved ASSET opening + movements |
| Monthly/Current Income | `transactions`, `transaction_items` | sum INCOME items in Actual-Date month |
| Monthly/Current Expense | `transactions`, `transaction_items`, `categories` | sum EXPENSE items once |
| Net Cash Flow | `account_movements`, `accounts`, `transactions` | sum ASSET movement balance_delta in date window |
| Account Balance | `accounts`, `account_movements` | per-account opening + sum movements |
| 6-month series | Transaction and movement date joins | six inclusive calendar months; current month ends at as_of |
| Category spending | `transaction_items`, `categories` | direct item sum by effective Parent |
| Subcategory spending | `transaction_items`, `categories` | direct item sum under Child; never re-summed as Parent |
| Budget Ceiling | `budget_category_limits` | per parent/period |
| Child Allocated | `budget_child_allocations` | sum direct active child allocations |
| Actual spending | Expense items | one item sum, effective-Parent roll-up |
| Unallocated | Parent ceiling - Child allocated | no allocation mixed with Actual |
| Remaining | Parent ceiling - Parent Actual | no double-count |
| Savings progress | `savings_goals`, `savings_goal_allocations`, `accounts`, `account_movements`, `transactions` | Current Saved/Target/Progress/Actual-Cycle |

Transfer treatment is explicitly non-Income/non-Expense:

- Income = Income TransactionItems;
- Expense = Expense TransactionItems;
- Net Cash Flow = ASSET AccountMovement balance_delta;
- Asset-to-Asset Transfer contributes source negative plus destination positive
  and can net to zero in aggregate;
- Asset-to-Liability Transfer reduces asset Cashflow through the source.

## GF00-C — Datasource pattern evaluation

### Option A — Analytics snapshot

Flow:

```text
Production SQLite
 -> controlled read-only export/snapshot
 -> isolated analytics DB/file
 -> Grafana datasource
```

Benefits:

- strongest isolation from live Production SQLite;
- snapshot can be read-only and offline-friendly;
- no Grafana process reads the live Production database file;
- backup/recovery of Production remains separate.

Costs:

- snapshot freshness and scheduling;
- possible duplicate aggregation logic;
- snapshot consistency and scheduling lock design;
- Grafana still needs a supported datasource/plugin.

Grafana built-in SQLite support: **[UNVERIFIED]** in this environment.
No SQLite plugin was installed or inspected at runtime.

### Option B — Read-only analytics API

Flow:

```text
Production DB
 -> Pocket Ledger aggregation/view-model service
 -> read-only analytics API
 -> Grafana-compatible datasource
```

Benefits:

- Pocket Ledger remains the sole formula implementation;
- Grafana receives no SQL/SQLite access;
- fresh data without copying the Production database;
- least-privilege and auditable HTTP route;
- native and Grafana reconciliation can use the same service.

Costs:

- API contract and Grafana datasource/plugin work;
- HTTP availability and authentication;
- possible Grafana plugin dependency.

### Option C — Direct Production SQLite

Flow:

```text
Grafana datasource/plugin -> live production-data/pocket_ledger.db
```

This is **NOT RECOMMENDED**.

Risks:

- Grafana/plugin can open or lock a live database incorrectly;
- plugin configuration may use writable credentials or a writable SQLite URI;
- Grafana SQL queries can expose raw transaction detail;
- refresh/backup timing may be inconsistent;
- plugin version/upgrade safety is not verified;
- Grafana ownership and SQLite locking are harder to isolate;
- direct database coupling defeats future database migration flexibility.

Grafana built-in/plugin SQLite support: **[UNVERIFIED]**. No plugin was
installed or tested.

## GF00-D — Option comparison

Scores use 1 low/worst and 5 high/best.

| Criterion | A Snapshot | B Analytics API | C Direct SQLite |
|---|---:|---:|---:|
| Production isolation | 5 | 5 | 1 |
| Data correctness | 4 | 5 | 5 |
| Implementation effort | 3 | 3 | 5 |
| Operating effort | 3 | 4 | 2 |
| Security | 5 | 5 | 1 |
| Grafana compatibility | 3 [UNVERIFIED] | 3 [UNVERIFIED] | 2 [UNVERIFIED] |
| Freshness | 3 | 5 | 5 |
| Backup/recovery isolation | 5 | 4 | 1 |
| Raspberry Pi resource impact | 4 | 4 | 5 |
| Future multi-user scalability | 3 | 4 | 1 |

Recommendation: **Option B — Read-only Analytics API**.

Option B best preserves Pocket Ledger as the authoritative metric implementation,
avoids a live or copied SQLite datasource where a plugin may accidentally gain
write access, and is fresher than a scheduled snapshot. It requires a future
approved read-only API contract and a verified Grafana-compatible HTTP plugin
before implementation.

If a Grafana datasource plugin cannot be verified safely, a snapshot remains the
lower-risk fallback for a later PoC, but no snapshot implementation is approved
by GF00.

## GF00-E — Security boundary

Future Grafana requirements:

- authentication and least-privilege local/LAN access;
- Grafana should use a dedicated read-only analytics credential or anonymous
  public mode only if independently approved;
- no Grafana datasource credential should open `production-data/pocket_ledger.db`;
- the analytics API must expose only approved metrics and bounded date ranges;
- no transaction mutation routes;
- no raw account movement export by default;
- no write SQL or SQLite URI;
- no Grafana plugin should receive file-system paths to Production or backups;
- Caddy/reverse proxy decision remains separate and must not expose Grafana
  directly until authorized;
- HTTPS/TLS and LAN firewall policy remain future implementation concerns;
- Grafana logs/dashboards must avoid exposing sensitive household identifiers;
- snapshots, if ever approved, must be separate files with read-only permissions
  and validated lifecycle.

Grafana must never be an operational transaction, budget, Savings, or account
interface.

## GF00-F — GF01-GF04 POC gates

GF01 — Safe Datasource PoC:

- Development or isolated analytics environment only;
- no live Production SQLite mount/copy;
- verify read-only analytics API or snapshot boundary;
- verify datasource/plugin authenticity and permissions;
- no mutation endpoints or writable DB URI;
- no listener/port/Caddy change unless separately approved.

GF02 — Grafana Dashboard PoC:

- display only the shared H06 metric contract;
- native KPI reconciliation fixtures;
- no editing or write controls;
- local LAN access only if later approved.

GF03 — Native-vs-Grafana reconciliation:

- same `as_of`, period, Account, category, and Savings fixtures;
- Available Balance, Income, Expense, Net Cash Flow;
- 6-month series;
- effective-Parent and H05 Subcategory spending;
- Budget health and Savings progress;
- mismatch threshold = zero for deterministic fixtures.

GF04 — Verdict, exactly one:

```text
HYBRID
```

Reason:

- native Pocket Ledger remains the operational source and primary UI;
- Grafana may serve approved analytics views through the read-only API/snapshot
  boundary;
- direct live SQLite Grafana access is not approved.

## GF00 final verdict

Status: **HOLD — PRODUCTION BASELINE MISMATCH DISCOVERED DURING GF00**

No Grafana package, plugin, image, container, port, compose entry, Caddy route,
firewall rule, datasource, analytics DB, or dashboard was created.

No Production or Development database was copied, mounted, mutated, or restored
for GF00. Production remained stable and healthy during this read-only GF00
assessment, and no Grafana listener was present.

However, the live Production DB hash no longer matches the PD09/PD08 baseline:

```text
PD09/PD08 locked SHA-256:
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a

GF00 live SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4

Baseline revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

The live logical state differs by two additional Transactions, two additional
TransactionItems, and two additional AccountMovements beyond the PD07/PD08
locked 23/31/29 state. The PD07 records 27/31/37 remain present.

Exact observed extra records:

```text
Transaction 28:
Type INCOME
Date 2026-12-02
Counterparty Teammate

Transaction 29:
Type EXPENSE
Date 2026-12-02
Description for Istri

TransactionItem 32:
Transaction 28
Category 10
Amount Rp5,000,000

TransactionItem 33:
Transaction 29
Category 6
Amount Rp1,000,000

AccountMovement 38:
Transaction 28
Account 2
Role DESTINATION
Balance delta +Rp5,000,000

AccountMovement 39:
Transaction 29
Account 2
Role SOURCE
Balance delta -Rp1,000,000
```

GF00 therefore does not close as PASS. It remains an architecture assessment
only, but is **HOLD** until the Production hash/data-delta mismatch is explained
or authorized by an explicitly separate recovery/reconciliation gate.

GF01 is not authorized. Native H06 remains independent and no Grafana
datasource, container, package, plugin, listener, port, Caddy/firewall change,
database copy/mount, or mutation was performed.

---

# BR01 — Production Baseline / Post-Release Usage Reconciliation

Status: **HOLD — BUSINESS-DATA PROVENANCE UNKNOWN**

Captured at `2026-12-02T13:03:35+07:00`.

## BR01-A current baseline

Production runtime remained healthy and unchanged during the read-only
reconciliation:

```text
Container: ea66789846405227edd23db3255a9af2c6948d7202162f4241311b9bdf618808
Image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Alembic: 436635b7f223
PRAGMA foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Backend/LAN: HTTP 200 / 200
```

Current counts and fingerprints:

```text
accounts: 7
categories: 11
budget_configs: 1
budget_periods: 1
budget_category_limits: 4
transactions: 25
transaction_items: 33
account_movements: 31
savings_goals: 3
savings_goal_allocations: 3
budget_child_allocations: 1
```

PD07 records 11/27/31/37 remained intact.

Release-time baseline and current operational baseline are not equal:

```text
PD09 release SHA:
eca5dbe0ef263a7324c0fbc9e4dc8fd33ecb42741a57a33602db0124f5b7a27a

Current live SHA:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4

Counts: 23 -> 25 Transactions
Items: 31 -> 33
Movements: 29 -> 31
```

## BR01-B row provenance

No application schema contains a transaction creation timestamp. Only Actual
Date, counterparty/description, and period assignment are available. Container
logs showed transaction POST timing around the relevant session, but they do
not prove which user or which form row produced each specific transaction.
Therefore creation provenance cannot be established from a created timestamp.

Transaction 28:

```text
ID: 28
Type: INCOME
Actual Date: 2026-12-02
Counterparty: Teammate
Budget Period: none
Item 32: Category 10 Freelance, Rp5,000,000
Movement 38: Account 2 BCA, DESTINATION, +Rp5,000,000
```

Transaction 29:

```text
ID: 29
Type: EXPENSE
Actual Date: 2026-12-02
Description: untuk Istri
Budget Period: 1
Item 33: Category 6 Lifestyle, Rp1,000,000
Movement 39: Account 2 BCA, SOURCE, -Rp1,000,000
```

## BR01-C consistency

Both rows are internally consistent:

- Income item total equals the positive destination movement;
- Expense item total equals the negative source movement;
- both reference existing active BCA Account ID 2;
- Item 32 references existing Income Category 10;
- Item 33 references existing Expense Category 6;
- Expense period 1 contains a valid 25 Nov to 24 Dec 2026 date range;
- Income has no period, as required by current transaction semantics;
- no foreign-key violation exists;
- no duplicate key pattern is visible on the targeted IDs;
- no PD07 ID replacement or overlap occurred.

The rows are economically plausible and not internally corrupt.

## BR01-D classification

Classification:

```text
Transaction 28:
PROVENANCE_UNKNOWN_HOLD
```

Reason: the row is internally consistent and likely legitimate post-release
usage, but no row creation timestamp or attributable audit log proves whether
it was user, test, or another application process.

```text
Transaction 29:
PROVENANCE_UNKNOWN_HOLD
```

Reason: item and movement reconcile and the row is an internally valid expense,
but description and container timing alone do not prove the actor or authorized
test purpose.

Neither row is currently assigned `LEGITIMATE_POST_RELEASE_USAGE`,
`AUTHORIZED_TEST_EVIDENCE`, `POSSIBLE_DUPLICATE_HOLD`, or
`CORRUPT_OR_INCONSISTENT_HOLD`.

## BR01-E baseline policy

No new operational baseline is established. The PD09 SHA is retained as the
historical release-time baseline, and it must not be overwritten or reclassified.

The live logical state is separate and may be business-data growth. It remains
unproven for BR01 because two post-release rows lack traceable provenance.

Future deployment gates must distinguish:

- schema/config/runtime drift: blocking;
- unexplained business-data growth: hold;
- proven legitimate business-data growth: expected operational baseline.

## BR01-F GF00/G01 eligibility

GF00:

- remains architecture assessment HOLD;
- recommended Option B still stands;
- HYBRID remains a candidate verdict, not closed;
- no Grafana install, package, image, container, listener, datasource,
  Production DB copy/mount, or mutation occurred.

G01 Production promotion:

- remains PAUSED;
- no H06 Production KPI implementation or promotion is authorized.

BR01 final state:

```text
BR01 STATUS: HOLD
No BR01-induced database delta
No migration/restore/cleanup/restart
No GF01 execution
No G01 Production promotion
```

---

# H06-G02-D/R/F — Account Balance Visualization

Status: **PASS — DEVELOPMENT ONLY; G02-I NOT AUTHORIZED**

Captured on `2026-12-02`.

## Implementation

Files changed:

```text
app/services/kpis.py
app/web.py
app/templates/dashboard.html
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

The service now provides `get_account_balances()`:

```text
Account Current Balance =
opening_balance + SUM(account_movements.balance_delta)
for that account
```

Only active, non-reserved ASSET accounts are returned. Reserved and inactive
accounts are excluded. Rows sort by current balance descending, then case-
insensitive name, then account ID.

The bar width is deterministic:

```text
positive balance -> round(balance / maximum positive balance * 100, 2)
zero or negative -> 0
all balances <= 0 -> 0
```

The dashboard native HTML/CSS section is after the four KPI cards and includes
account name, currency value, and a responsive proportional track.

No database column/cache, chart library, G03 chart, H02/H03/H04, or
Grafana dependency was added.

## Tests

Added coverage for:

- multiple Asset accounts;
- opening plus movement balances;
- reserved exclusion;
- inactive exclusion;
- zero balances;
- negative balances;
- deterministic sort;
- proportional scaling;
- account-total reconciliation with Available Balance;
- dashboard HTML rendering;
- no available-account empty state.

G02 focused tests:

```text
14 passed / 0 failed
```

Complete regression:

```text
Before G02: 160 passed / 0 failed
After G02: 165 passed / 0 failed
New G02 tests: 5
Failures: 0
```

## Canonical Development reconciliation

Canonical Development:

```text
data/pocket_ledger.db
SHA-256: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
Alembic: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
```

This remains behind Production's H05 revision; G02 did not migrate Development.
The Account/AccountMovement/G01 G02 implementation is compatible with the
current Development schema.

Canonical DEV :8012:

```text
PID: 26799
Health: HTTP 200
Dashboard: HTTP 200
```

Independent read-only eligible balances:

```text
Dana Darurat Keluarga Rp100,000,000
Bank Rp10,000,000
Cash Rp500,000
Available Balance Rp110,500,000
```

Dashboard HTML showed:

- Account balances section;
- 3 account balance tracks;
- all 3 eligible account names;
- Available Balance Rp110,500,000.

The existing KPI CSS switches the KPI grid to 2 columns at the existing narrow
breakpoint. The account balance rows use a two-column mobile layout with
currency right-aligned and no horizontal overflow source pattern.

## Production safety

Production remained unchanged:

```text
DB SHA-256: f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Container: healthy, restart count 0
Backend health: 200
Transactions 25 / Items 33 / Movements 31 remained unclassified by G02
BR01 and GF00 were not changed or resolved
```

No G02 form submission, Production write, container restart/rebuild, migration,
Caddy/firewall change, TX28/29 classification, AUD-01 implementation, GF01,
or G03 implementation occurred.

Next separate gate: **H06-G02-I** — immutable candidate/offline
Production-like validation.

---

# H06-G02-I — Immutable Candidate / Isolated Production-like Validation

Status: **PASS — DEVELOPMENT CANDIDATE ONLY; PRODUCTION PROMOTION NOT AUTHORIZED**

Captured on `2026-12-02`.

## G02-I source lock

Source lock hashes:

```text
app/services/kpis.py
24eb3640479a15e10085fc9f6e59242fab88ba3ce2d751deb14ed01e03665294

app/web.py
7995743daa1096e3712e2621ed93a4818574126f58a586a2ebd61729689e0a52

app/templates/dashboard.html
54a8bd2723bbca6748fbe22b2c7687f311c301ab7187541acf3b57820ea1973c

assets/css/input.css
2929647c4c371dffdad37540beaa6cd20aa9deffeffcce64a3c2c29f51442bb0

app/static/app.css
9343a8ceeb832efb95bc1a2cbd27653e9faeb40715cca535bcbdaa19e5ce539

tests/test_kpis.py
8ce077ba1a309018a1879bbd079e1712804476231dafea319f18f407344b742e

tests/test_web.py
88d39e088c98d2fae0f8747641622ae7a0544d95499aed06adcfaa5608bd6801
```

Source validation:

```text
Python compile: PASS
CSS build: PASS
Complete pytest: 165 passed / 0 failed
New G02 tests: 5
```

## Immutable candidate

```text
Tag: pocket-ledger-pocket-ledger:h06-g02-20261202T132531Z
Image ID: sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Created: 2026-12-02T13:25:40.305202216+07:00
Size: 232994793 bytes
Host ports: none
Network: none in offline validation
```

## Isolated current-Production copy

SQLite-consistent copy:

```text
/tmp/pocket_ledger_g02i_20261202T132558Z.db
SHA-256: bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a
Alembic: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Before/after fingerprints matched for every live table, including TX28/29.
No live Production DB was accessed as the candidate database.

## Offline runtime reconciliation

Candidate container:

```text
ID: 494950cfb3785db8dec849e3d5db9adf5887414c9695ccda98609d3e87604011
Status: healthy
Ports: none
Network: none
Mount: isolated DB at /validation/pocket_ledger.db
No embedded DB file
No migration startup command
Alembic head: 436635b7f223
PRAGMA foreign_keys: 1
```

Isolated G01/G02 result:

```text
Eligible account balances:
BCA Rp4,574,948
Kas Fisik Rp0
Available Balance Rp4,574,948

G01 month at 2026-12-31:
Available Balance Rp4,574,948
Income Rp5,000,000
Expense Rp1,001,000
Net Cash Flow Rp789,000
```

Available Balance was exactly equal to the sum of displayed eligible Account
balances. The isolated candidate rendered the G01 labels, G02 account section,
and account balance tracks.

TX28/29 remained at their live isolated IDs and were not classified or mutated.

## Zero-delta validation

Isolated and live Production table fingerprints matched exactly for all
current business tables. Production remained healthy and unchanged:

```text
Production DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Container: healthy
Revision: 436635b7f223
foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Canonical Development :8012 remained live and unchanged. No G02 candidate
container was published on 8002 or 8012.

No production promotion, migration, business write, cleanup, G03, GF01,
TX28/29 classification, or BR01 state change occurred.

Next separate gate: **DEV-ALIGN-01** — align canonical Development to an
approved H06/H05 schema state without touching Production.

---

# H06-G02-P/V — Production Promotion + Read-Only Validation

Status: **PASS — PRODUCTION KNOWN-GOOD FOR G02; TRANSACTION INPUT REOPENED**

Captured on `2026-12-02`.

## Pre-cutover freeze

Transaction input was paused for the G02 cutover.

```text
Timestamp: 2026-12-02T13:36:01.744056+07:00
DB SHA-256: f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Alembic: 436635b7f223
Application SQLAlchemy FK enforcement: 1
integrity_check: ok
foreign_key_check: empty
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: transaction 29 / item 33 / movement 39
Container: ea66789846405227edd23db3259a9af2c6948d7202162f4241311b9bdf618808
Old image: sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
Restart policy: unless-stopped
Bind mount: ./production-data -> /data
Port binding: 127.0.0.1:8002 -> container 8000
Backend /health: 200
LAN /health: 200
Container: healthy
```

The standalone `PRAGMA foreign_keys` value captured outside SQLAlchemy was 0;
SQLAlchemy app-session enforcement was verified as 1 after deployment.

## Candidate identity and cutover

```text
Candidate tag:
pocket-ledger-pocket-ledger:h06-g02-20261202T132531Z

Candidate immutable image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b

Rollback F01 image:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
```

The candidate was not rebuilt. Compose was changed only to pin the
Production application image reference to the exact G02 tag.

An initial recreation resolved `latest` to the old F01 image. No database or
application write occurred. Compose was corrected and the application container
was recreated again with only the exact candidate image.

## Runtime validation

```text
Deployed container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555

Deployed image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b

Restart count: 0
Health: healthy
Backend /health: 200
LAN /health: 200
Application FK enforcement: 1
Alembic: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Read-only routes returned HTTP 200:

```text
/health
/
/settings
/transactions
/budgeting
```

## Dashboard reconciliation

Independent Production calculation for the current month:

```text
Available Balance: Rp 4.574.948
Current-month Income: Rp 5.000.000
Current-month Expense: Rp 1.001.000
Net Cash Flow: Rp 3.999.000
```

Displayed and independent values matched exactly.

Eligible accounts:

```text
BCA: Rp 4.574.948
Kas  Fisik: Rp 0
Sum: Rp 4.574.948
```

Sorting was BCA before Kas  Fisik. Reserved/inactive accounts were excluded.
No negative eligible account, NaN, Infinity, or broken bar width was displayed.

## Zero-data-delta

Before and after the cutover:

```text
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4

Transactions: 25
TransactionItems: 33
AccountMovements: 31

Latest transaction ID: 29
Latest item ID: 33
Latest movement ID: 39
```

All deterministic table counts and fingerprints matched P0. No business-table
delta occurred during the frozen maintenance window.

PD07 evidence remained:

```text
Transaction 11 intact
Transaction 27 intact
Items 31 and 37 intact
Item 37: no persisted row (historical PD07 evidence remains consistent)
```

TX28/29 and related rows remained untouched:

```text
Transaction 28 / Item 32 / Movement 38
Transaction 29 / Item 33 / Movement 39
```

## Final isolation and freeze state

Canonical Development :8012 remained live and unchanged at HTTP 200.
No Development restart, migrate, or database mutation occurred.

After all G02-P/V checks passed:

```text
G02 PRODUCTION = KNOWN-GOOD
TRANSACTION INPUT = REOPENED
```

No database migration, database/business write, Caddy/firewall change,
cleanup, G03 implementation, GF01 execution, or rollback was used.

Next separate gate: **DEV-ALIGN-01**, followed only after authorization by
**H06-G03-D/R/F**.

---

# DEV-ALIGN-01 — Canonical Development Schema Alignment + H06 Analytics Fixture

Status: **PASS — CANONICAL DEVELOPMENT ALIGNED; G03/GF01 NOT AUTHORIZED**

Captured on `2026-12-02`.

## Preflight and preservation

Old canonical Development:

```text
Path: data/pocket_ledger.db
Revision: b68d07c2727a
SHA-256: 3f6ef9de366a8e5a102c0ccfc6c7467feca19972e13e2a15883b447801f68d2c
integrity_check: ok
foreign_key_check: empty
```

The old canonical DB was preserved without overwriting another file:

```text
Path: data/pocket_ledger_pre_dev_align_20261202T064351Z.db
SHA-256: 9a1b60881f9b327f12503f3756e09078998679fe2ea179c79dba840e1b607a2e
Revision: b68d07c2727a
integrity_check: ok
foreign_key_check: empty
Accounts: 7
Categories: 11
Budget periods: 0
Savings goals: 0
Transactions: 0
Transaction items: 0
Account movements: 0
```

Preflight confirmed :8012 was a direct uvicorn Development runtime using
`data/pocket_ledger.db`. It was stopped only for atomic canonical replacement.

## Fresh aligned staging database

A fresh staging database was initialized through the normal Alembic chain:

```text
Path: data/pocket_ledger_dev_align_20261202T064538Z.db
Initial/target revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
parent_category_id: present
budget_child_allocations: present
Application SQLAlchemy PRAGMA foreign_keys: 1
```

The staging DB was then installed atomically as:

```text
data/pocket_ledger.db
SHA-256: fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

No staging or canonical Development file used a Production DB or copied
Production financial rows.

## Synthetic H06 fixture

Synthetic accounts:

```text
DEV Main Bank — active, non-reserved ASSET
DEV Cash — active, non-reserved ASSET
DEV Savings — reserved ASSET
DEV Reserved Fund — reserved ASSET
DEV Zero Balance — active, non-reserved ASSET
```

Synthetic hierarchy:

```text
DEV Salary — Income root
DEV Other Income — Income root
DEV Core Living — Expense parent
DEV Groceries — Expense child
DEV Transport — Expense child
DEV Lifestyle — Expense root
```

Account reconciliation:

```text
DEV Main Bank: opening 1,000,000 + movements 1,700,000 = 2,700,000 eligible
DEV Cash: opening 200,000 + movements -620,000 = -420,000 eligible
DEV Zero Balance: opening 0 + movements 0 = 0 eligible
DEV Savings: opening 300,000 + movements 150,000 = 450,000 reserved
DEV Reserved Fund: opening 100,000 + movements 50,000 = 150,000 reserved

Available Balance:
2,700,000 - 420,000 + 0 = 2,280,000
```

Six fixture months:

```text
July 2026: Income 400,000 / Expense 220,000 / Net 180,000
August 2026: Income 500,000 / Expense 300,000 / Net 200,000
September 2026: Income 0 / Expense 180,000 / Net -180,000
October 2026: Income 600,000 / Expense 0 / Net 600,000
November 2026: Income 550,000 / Expense 350,000 / Net 200,000
December 2026: Income 700,000 / Expense 420,000 / Net 280,000
```

The December fixture contains future-dated rows relative to 02 December.
The dashboard at `as_of=2026-12-02` therefore displayed 0 Income, 0 Expense,
and 0 Net Cash Flow, while the account and total-balance read model remained
reconciled.

December budget:

```text
Parent Ceiling: 1,500,000
DEV Groceries allocation: 500,000
DEV Transport allocation: 300,000
Child Allocated: 800,000
Unallocated: 700,000
DEV Groceries December Actual: 120,000
DEV Transport December Actual: 80,000
DEV Core Living parent-only Actual: 100,000
DEV Core Living parent rollup: 300,000
DEV Core Living Remaining: 1,200,000
```

Savings goals:

```text
DEV Goal: Emergency Buffer
DEV Goal: Travel Reserve
Both remain visible independently of Budget Cycle data.
```

Two synthetic transfers were seeded. Transfers affected
AccountMovement balances and Net Cash Flow semantics but did not create
TransactionItem Income/Expense classification.

## DEV runtime acceptance

Canonical :8012 runtime:

```text
PID: 36161
Port: 8012
DATABASE_URL: sqlite:////home/raspi/pocket-ledger/data/pocket_ledger.db
Health: HTTP 200
/: 200
/settings: 200
/transactions: 200
/transactions/new: 200
/budgeting: 200
```

Rendered dashboard values on 02 December:

```text
Available Balance: Rp 2.280.000
Current-month Income: Rp 0
Current-month Expense: Rp 0
Net Cash Flow: Rp 0

DEV Main Bank: Rp 2.700.000
DEV Zero Balance: Rp 0
DEV Cash: Rp -420.000
```

The account sum matched Available Balance. Reserved Savings and Reserved Fund
accounts were excluded. Zero and negative widths rendered safely.

## Regression

```text
Python compile: PASS
CSS build (npm run build:css): PASS
Focused migration tests: 3 passed
Complete pytest: 165 passed / 0 failed
Warning: 1 existing FastAPI/httpx deprecation warning
```

The migration test baseline was isolated from canonical synthetic fixtures:
it now creates a clean v1.2 database through Alembic in `tmp_path` for
H05 upgrade/downgrade assertions.

## Production safety

```text
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b

Production container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Health: healthy
LAN / backend health: 200
```

Production DB, container, Caddy, firewalld, and compose runtime were not
modified by DEV-ALIGN-01.

No cleanup, G03 implementation, or GF01 work occurred.

LOCK: `:8012 = canonical H06 aligned Development`, Alembic
`436635b7f223`.

---

# H06-G03-D/R/F — Six-Month Cash Flow Visualization

Status: **PASS — DEVELOPMENT ONLY; G03-I NOT AUTHORIZED**

Captured on `2026-12-02`.

## Preflight

Canonical Development remained at revision `436635b7f223` with:

```text
Full DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3

integrity_check: ok
foreign_key_check: []
Application SQLAlchemy foreign_keys: 1
Canonical runtime: uvicorn PID 39620 on 0.0.0.0:8012
DATABASE_URL: sqlite:////home/raspi/pocket-ledger/data/pocket_ledger.db
DEV /health: 200
```

Production remained on the exact G02 image and was healthy:

```text
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Container: a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Backend/LAN /health: 200
```

## Implementation

Files changed:

```text
app/services/kpis.py
app/web.py
app/templates/dashboard.html
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

The service layer now exposes exactly six ordered calendar buckets ending at
the deterministic `as_of` month. Missing months are zero-filled. The dashboard
route passes the prepared view model to Jinja2; Jinja2 performs no aggregation.

Monthly formulas:

```text
Income =
SUM(TransactionItem.amount)
for INCOME transactions with tx_date in the calendar month

Expense =
SUM(TransactionItem.amount)
for EXPENSE transactions with tx_date in the calendar month

Net Cash Flow =
SUM(AccountMovement.balance_delta)
for ASSET accounts and transactions with tx_date in the calendar month
```

Transfer is excluded from Income/Expense. ASSET-to-ASSET transfer movement
deltas cancel to net zero. Calendar windows are complete `[month start, next
month start)` ranges and support cross-year rolling windows.

The native HTML/CSS chart uses grouped vertical bars for Income and Expense,
visible Net text and a track for absolute Net scaling, and month/value text
available independently of color. The common scale is:

```text
max(abs(month.income), abs(month.expense), abs(month.net))
```

Every bar percentage is clamped from 0 to 100. No NaN/Infinity path is used.
At the existing `700px` mobile breakpoint, the chart becomes a 3-column layout
with readable text and no horizontal page overflow design.

No database column, chart library, external CDN, Grafana, or framework was
added.

## Tests

G03 deterministic coverage added:

- exact six-month same-year and cross-year ordering;
- zero-filled and income/expense/mixed months;
- transfer exclusion and ASSET-to-ASSET neutrality;
- positive, negative, and zero Net;
- common scaling, clamping, and NaN/Infinity prevention;
- accessible dashboard month/value labels.

Focused G03/KPI/dashboard/migration tests:

```text
64 passed / 0 failed
```

Regression:

```text
Python compile: PASS
CSS build (npm run build:css): PASS
Before G03: 165 passed / 0 failed
After G03: 174 passed / 0 failed
New G03 tests: 9
Failures: 0
```

## Canonical DEV reconciliation

Canonical Development:

```text
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3

Revision: 436635b7f223
Integrity: ok
FK check: []
Port: 8012
```

Independent SQLite vs rendered Jul-Dec values:

```text
July 2026:    Income 400,000 / Expense 220,000 / Net 180,000
August 2026:  Income 500,000 / Expense 300,000 / Net 200,000
September:    Income 0       / Expense 180,000 / Net -180,000
October:      Income 600,000 / Expense 0       / Net 600,000
November:     Income 550,000 / Expense 350,000 / Net 200,000
December:     Income 700,000 / Expense 420,000 / Net 280,000
```

Rendered values matched independent calculations exactly. The common rendered
scale was Rp 700,000.

G01 at the 02 December `as_of`:

```text
Available Balance Rp 2,280,000
Current-month Income Rp 0
Current-month Expense Rp 0
Net Cash Flow Rp 0
```

G02 account reconciliation:

```text
DEV Main Bank Rp 2,700,000
DEV Zero Balance Rp 0
DEV Cash Rp -420,000
Available sum Rp 2,280,000
```

Reserved DEV Savings and DEV Reserved Fund remained excluded. The zero
account and negative Cash account rendered with safe zero-width handling.

H05 smoke routes remained HTTP 200:

```text
/
/health
/settings
/transactions
/budgeting
```

## Production safety

Read-only final verification:

```text
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b

Container healthy
Restart count: 0
Backend /health: 200
LAN /health: 200
Production DB no G03-targeted operation
Production container was not restarted, rebuilt, migrated, or written
TX28/29 were untouched
```

No G03 Production promotion, G04, GF01, AUD-01, cleanup, Caddy/firewalld,
schema, or chart dependency action occurred.

Next separate gate: **H06-G03-I**.

---

# DEV-RUNTIME-01 — Persistent Canonical Development Runtime

Status: **PASS — CANONICAL DEVELOPMENT RUNS THROUGH SYSTEMD**

Captured on `2026-12-02`.

## Preflight

```text
Workspace: /home/raspi/pocket-ledger
Linux user: raspi
Uvicorn: /home/raspi/pocket-ledger/.venv/bin/uvicorn
Canonical DEV DB:
/home/raspi/pocket-ledger/data/pocket_ledger.db
Full SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Application SQLAlchemy foreign_keys: 1
```

Before cutover, port 8012 was owned by the legacy uvicorn PID 39620 under
the `raspi` user. It was identified from the listener and stopped explicitly.
No Production process or port was involved.

## Systemd service

Unit:

```text
/etc/systemd/system/pocket-ledger-dev.service
User: raspi
WorkingDirectory: /home/raspi/pocket-ledger
Environment:
DATABASE_URL=sqlite:////home/raspi/pocket-ledger/data/pocket_ledger.db
ExecStart:
/home/raspi/pocket-ledger/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8012
Restart: on-failure
RestartSec: 3
```

Runtime state:

```text
systemctl is-enabled: enabled
systemctl is-active: active
Initial Main PID: 43113
Post-restart Main PID: 43326
NRestarts: 0 at initial acceptance
:8012 listener: uvicorn PID 43326
User: raspi
```

A Development-only `systemctl restart pocket-ledger-dev` succeeded and restored
HTTP 200 health with a new service-owned PID. The unit remained enabled.

## Acceptance

```text
GET /health: 200
GET /: 200
systemd listener: 0.0.0.0:8012
```

Dashboard markers rendered:

```text
Available Balance
Current-month Income
Current-month Expense
Net Cash Flow
Account balances
Six-month cash flow
Jul 2026 through Dec 2026
```

Database and application evidence remained:

```text
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Application SQLAlchemy foreign_keys: 1
```

The service environment explicitly points to
`data/pocket_ledger.db`, not `production-data/pocket_ledger.db`.

## Production safety

```text
Production container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Production restart count: 0
Backend /health: 200
LAN /health: 200
```

DEV-RUNTIME-01 did not restart, rebuild, migrate, or write Production.
Caddy, firewalld, compose, and TX28/29 were untouched. No G03-I work,
G04, GF01, cleanup, or other gate was executed.

Optional System Flow representation:

```text
systemd pocket-ledger-dev
        |
      uvicorn :8012
        |
 canonical Development SQLite
 data/pocket_ledger.db
```

---

# H06-VIS-F01 — Dashboard Visual System Remediation

Status: **PASS — DEVELOPMENT IMPLEMENTATION COMPLETE; MANUAL VISUAL REVIEW REQUIRED**

Captured on `2026-12-02`.

## Static asset diagnosis

The stylesheet href in `app/templates/base.html` was permanently cache-keyed
as `app.css?v=20261117.23`. The G03/G02 CSS had been rebuilt but clients could
continue serving an older cached stylesheet from that historical query key.

The live asset chain was otherwise healthy:

```text
GET /: 200
GET /static/app.css?v=20261202.visf01: 200
Served CSS bytes: 41594
G02/G03 selectors present:
kpi-grid
cash-flow-chart
cash-flow-bar
account-balance-row
```

The visual issue was therefore a stale asset cache reference plus under-sized
G03 and flat G02 presentation. It was not fixed with inline styles or by
changing financial formulas.

## Visual contract

Semantic color classes:

```text
PRIMARY: navigation/action/selection
POSITIVE: Income and positive Net
EXPENSE: coral Expense/outflow
NEGATIVE: negative Net and negative Account balance
WARNING: threshold/attention
INFO: neutral account context
NEUTRAL: zero and secondary information
SURFACE: containment only
```

Status remains legible through labels and signed values, not color alone.

## Files changed

```text
app/templates/base.html
app/templates/dashboard.html
app/services/kpis.py
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

No financial calculation was changed. G01 KPI formulas and G02 Account
Current-Balance formulas remain unchanged.

G02 account bar scaling was brought into the VIS-F01 absolute-value contract:

```text
width_percent = abs(account balance) / max(abs(all account balances)) * 100
```

The displayed amount remains signed. Rows expose
`account-balance-positive`, `account-balance-negative`, or
`account-balance-zero`.

The dashboard now presents:

- four equal KPI cards with semantic top/accent classes;
- one six-month graphical Cash Flow card;
- grouped Income/Expense bars and visible signed Net values;
- compact Account Balance rows with Available Balance context;
- six equal month groups at desktop width;
- 3-column mobile chart reflow and existing KPI/account responsive rules.

## CSS and browser acceptance

The canonical systemd Development runtime was restarted and accepted:

```text
systemctl is-enabled: enabled
systemctl is-active: active
Main PID: 48442
Restart count: 0
:8012 listener: uvicorn
GET /health: 200
GET /: 200
GET /static/app.css?v=20261202.visf01: 200
```

Desktop browser rendering showed:

- all four KPI cards;
- graphical Jul-Dec six-month bars;
- positive/negative/zero Net labels;
- compact Account Balance rows;
- no CSS asset 404.

A 390x844 browser viewport check produced:

```text
documentElement.scrollWidth = 375
documentElement.clientWidth = 375
no page-level horizontal overflow
```

This is implementation/responsive evidence only. Final screenshot approval
remains a manual human review.

## Regression

```text
Python compile: PASS
npm run build:css: PASS
Focused KPI/dashboard/visual tests: 63 passed / 0 failed
Complete pytest: 176 passed / 0 failed
```

## Canonical DEV

```text
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: []
Application SQLAlchemy foreign_keys: 1
Port: 8012
```

The canonical synthetic Jul-Dec G03 fixture remained unchanged.

## Production safety

```text
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b

Container healthy
Production restart count: 0
Backend /health: 200
LAN /health: 200
```

VIS-F01 made no Production DB/container/Caddy/firewalld/composed change.

## Locked roadmap retained

G01, G02, and G03 remain the native dashboard foundations. G04-G07 and all
future Financial Health pillars remain separate unauthorized work. Future
Surplus Rate, Essential/Lifestyle, Tracked Net Worth coverage, Emergency Fund
Coverage, Debt-to-Income, Goal progress, and Asset Allocation contracts remain
open and unchanged. AUD-01, GF01-GF04, H02/H03, remaining H04 work,
ATM-01..ATM-05, HK03/HK04 remain out of scope.

No G03-I work was executed.

---

# H06-G03-I — Immutable Candidate / Isolated Production-like Validation

Status: **HOLD — SOURCE VALIDATED; CANDIDATE IMAGE IDENTITY FAILED**

Captured on `2026-12-02`.

## Source lock

Canonical Development remained active and healthy:

```text
systemctl is-enabled: enabled
systemctl is-active: active
Port 8012: HTTP 200
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Application SQLAlchemy foreign_keys: 1
```

Source and test validation:

```text
Python compile: PASS
npm run build:css: PASS
Focused G03/KPI/dashboard tests: 66 passed / 0 failed
Complete pytest: 176 passed / 0 failed
```

Source hashes:

```text
app/services/kpis.py
a56b8c9a179f28a44c813673796fcb77080042306b78091d11ecbf1e19b7b5c6

app/web.py
57d75c6e8efbb8f091da7f9f7cff8c909e5d9c3542c59af0d95f10cb36889495

app/templates/dashboard.html
cdf20a75f7eae22e1fa019aa256d70d382875636210262f2fabbd347ade94411

app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

assets/css/input.css
cb51b74decb1070009b3129219e07575921651dbf9e010ef8a2b752062891356

app/static/app.css
71a2db1581e59d8ebcb92096ddd2fb2bc92e151f4b411d8e7a44e9c59d7fdfb8

tests/test_kpis.py
d70eca864a487629c418c3e2a173781771170e0b0f489ea1fe1202204475a61e

tests/test_web.py
d13ff93f2518744cd4dcd93ab248292250cc3c2e5498152a248c16492b9ef1be

tests/test_g10_2_reconciliation.py
de99c6ac4da866d726ecbeaa865f7df2548d36432b27e3467aba0f87c45e9720

tests/test_migration_h05_g02.py
74244e43c8d4ce070708c4ffbac4d79356db690133f2a3ceaa2782b09d429fa2
```

## Candidate identity HOLD

The G03 candidate attempt used a unique tag:

```text
pocket-ledger-pocket-ledger:h06-g03-20261202T073905Z
```

Identity verification showed the tag resolved to:

```text
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
```

This is the retained F01 rollback image, not a newly built G03 candidate.
The candidate was therefore rejected and G03-I stopped at G03-I-B.

No rebuild was permitted after attempted validation. No G03 isolated snapshot,
no isolated runtime, no G01/G02/G03 reconciliation, and no G03-P/V work
occurred.

## Safety

Live Production remained unchanged:

```text
Container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Restart count: 0
Backend /health: 200
LAN /health: 200
```

Canonical Development remained unchanged and active:

```text
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Port 8012: 200
```

No candidate rebuilt after identity failure, no isolated DB created, no
Production snapshot/backup, no Production promotion/migration/write/restart,
no DEV data mutation, no G04, no GF01, and no cleanup occurred.

NEXT = HOLD; resolve exact immutable G03 build mechanism before rerunning
H06-G03-I.

---

# G03-BUILD-F01 — Resolve Immutable Build Identity

Status: **PASS — DIRECT IMMUTABLE G03 CANDIDATE BUILT AND VERIFIED**

Captured on `2026-12-02`.

## Root cause

The previous G03-I attempt used Docker Compose for a build but did not build
the requested G03 artifact.

Docker Compose evidence:

```text
Service image:
pocket-ledger-pocket-ledger:h06-g02-20261202T132531Z

Build context:
/home/raspi/pocket-ledger

Dockerfile:
/home/raspi/pocket-ledger/Dockerfile

Compose build therefore did not create a G03-named immutable source artifact.
It built against the Compose service image contract, then the requested G03
tag was applied to pocket-ledger-pocket-ledger:latest.

latest was stale and pointed to F01 rollback:
sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95
```

The invalid tag `pocket-ledger-pocket-ledger:h06-g03-20261202T073905Z`
remains retained as invalid build evidence and was not deleted.

## BF01 source lock

```text
Python compile: PASS
npm run build:css: PASS
Focused G03/KPI/dashboard tests: 66 passed / 0 failed
Complete pytest: 176 passed / 0 failed

Canonical DEV:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Systemd: enabled/active
:8012: HTTP 200
```

Source hashes:

```text
app/services/kpis.py
a56b8c9a179f28a44c813673796fcb77080042306b78091d11ecbf1e19b7b5c6

app/web.py
57d75c6e8efbb8f091da7f9f7cff8c909e5d9c3542c59af0d95f10cb36889495

app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

app/templates/dashboard.html
cdf20a75f7eae22e1fa019aa256d70d382875636210262f2fabbd347ade94411

assets/css/input.css
cb51b74decb1070009b312921e07575921651dbf9e010ef8a2b752062891356

app/static/app.css
71a2db1581e59d8ebcb92096ddd2fb2bc92e151f4b411d8e7a44e9c59d7fdfb8

Dockerfile
3d4bb4fcd9757dc4ba45885e1a2edc9ec1affde0f42fddf88972879a7bda7c38

.dockerignore
df40e9d8ac137488a8daab5796793303739c4ed70d2415f9bf9b0f9858e0cdfd

tests/test_kpis.py
d70eca864a487629c418c3e2a173781771170e0b0f489ea1fe1202204475a61e

tests/test_web.py
d13ff93f2518744cd4dcd93ab248292250cc3c2e5498152a248c16492b9ef1be
```

## Direct candidate

Direct build command:

```text
docker build --pull=false \
  -f /home/raspi/pocket-ledger/Dockerfile \
  -t pocket-ledger-pocket-ledger:h06-g03-20261202T074538Z \
  /home/raspi/pocket-ledger
```

Candidate:

```text
Tag:
pocket-ledger-pocket-ledger:h06-g03-20261202T074538Z

Immutable image ID:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da

Created:
2026-12-02T14:39:11.654403894+07:00

Size:
233008642 bytes
```

The candidate differs from F01
`sha256:af4cc5234c82dd1f53312d38eee975d5ea7d2da55b247ea7c29b2f43123ebb95`
and G02
`sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b`.

## Image content proof

Inside-image hashes matched source:

```text
/app/app/services/kpis.py
a56b8c9a179f28a44c813673796fcb77080042306b78091d11ecbf1e19b7b5c6

/app/app/web.py
57d75c6e8efbb8f091da7f9f7cff8c909e5d9c3542c59af0d95f10cb36889495

/app/app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

/app/app/templates/dashboard.html
cdf20a75f7eae22e1fa019aa256d70d382875636210262f2fabbd347ade94411

/app/app/static/app.css
71a2db1581e59d8ebcb92096ddd2fb2bc92e151f4b411d8e7a44e9c59d7fdfb8
```

The candidate includes G03 and VIS-F01 markers:

```text
Six-month cash flow
cash-flow-chart
cash-flow-bar
account-balance-positive/negative/zero
20261202.visf01
```

Image command remains:

```text
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

No embedded user DB was found under `/app` or `/data`. No migration startup
command or Alembic upgrade command is present.

---

# H06-G03-I — Isolated Production-like Validation

Status: **PASS — ISOLATED CANDIDATE VALIDATED; PRODUCTION PROMOTION NOT AUTHORIZED**

Captured on `2026-12-02`.

## Production snapshot

Point-in-time snapshot:

```text
Timestamp: 2026-12-02T14:46:34.812519+07:00
Production DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: []
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Production container: healthy
```

Unique SQLite snapshot:

```text
/tmp/pocket_ledger_g03i_20261202T074634Z.db
Physical SHA-256:
bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: []
```

Every source/isolate table count and deterministic fingerprint matched.
The snapshot was created with SQLite `Connection.backup()`, not `cp`.

## Offline runtime

```text
Container:
cf385113d2e351fa90119f1c86910b4000d9f31007d569032f0d356b528350f7
Exact image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Network: none
Host ports: none
Mount:
/tmp/pocket_ledger_g03i_20261202T074634Z.db -> /data/pocket_ledger.db (ro)
Health: healthy
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: []
```

## G01 reconciliation

Rendered and independently calculated values matched:

```text
Available Balance: Rp 4,574,948
Current-month Income: Rp 5,000,000
Current-month Expense: Rp 1,001,000
Net Cash Flow: Rp 3,999,000
```

## G02 reconciliation

Eligible accounts:

```text
BCA:
opening 0 + movements 4,574,948 = 4,574,948

Kas Fisik:
opening 0 + movements 0 = 0

Sum eligible:
Rp 4,574,948
```

Rendered values matched and the sum exactly equaled Available Balance.
Reserved and inactive accounts were excluded. Positive, zero, and scale-safe
markup rendered without NaN/Infinity.

## G03 reconciliation

Six calendar buckets ending December 2026:

```text
Jul 2026:
Income 0 / Expense 0 / Net 0

Aug 2026:
Income 0 / Expense 0 / Net 0

Sep 2026:
Income 0 / Expense 0 / Net 0

Oct 2026:
Income 0 / Expense 0 / Net 0

Nov 2026:
Income 13,500,787 / Expense 4,845,432 / Net 4,785,948

Dec 2026:
Income 5,000,000 / Expense 1,001,000 / Net 789,000

Common scale: Rp 13,500,787
```

Rendered HTML exactly matched these values. Income/Expense remain
TransactionItem classifications. Transfer rows did not become Income or
Expense. Positive/negative/zero Net states were present in the view model.

The candidate HTML contained:

```text
Six-month cash flow
six month labels
cash-flow-chart
cash-flow-bar income/expense
cash-flow-net-positive/negative/zero
20261202.visf01
```

## Zero-delta

Before and after all isolated GET/read checks:

```text
Physical SHA-256:
bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a

Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
```

All deterministic table fingerprints matched the G03-I-C snapshot. The
isolated mount was read-only and no candidate business write occurred.

## Production and DEV safety

Live Production remained on the G02 image, healthy, with restart count 0.
Backend and LAN health remained HTTP 200.

```text
Production container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Production image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
```

Canonical Development remained:

```text
pocket-ledger-dev: enabled/active
PID 48442
:8012 health 200
DB SHA:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
```

No Production promotion, migration, write, restart/recreate, DEV DB mutation,
G04, GF01, Caddy/firewalld change, or cleanup occurred. Manual VIS-F01 polish
remains open and non-blocking.

---

# H06-G03-P/V — Production Promotion + Read-Only Validation

Status: **PASS — G03 PRODUCTION KNOWN-GOOD**

Captured on `2026-12-02`.

## Transaction freeze and pre-cutover baseline

Transaction input was paused for G03 cutover.

```text
P0 timestamp: 2026-12-02T14:53:52.284916+07:00
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: transaction 29 / item 33 / movement 39
Alembic: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Container:
a9230f629b53acf0d20337341da7cda19714d6ba264f6fd0815017abf8b91555
Old G02 image:
sha256:cd727cacb31e5e51ee96206efc0a8a0ea4103e3aab69b76b33d82eb72b3a9f0b
Restart count: 0
Restart policy: unless-stopped
Mount: ./production-data -> /data
Port: 127.0.0.1:8002 -> 8000
Backend/LAN health: 200
```

Compose was pinned only to the exact validated G03 image reference:

```text
pocket-ledger-pocket-ledger:h06-g03-20261202T074538Z
```

Only the Production application container was recreated. The G02 image was
retained for runtime rollback.

## G03 runtime acceptance

New container:

```text
a21e53c43a39188d48ce4ffd4b094872f0c3ec33c97ddcebe61481b83e3bd06f
Exact G03 image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Health: healthy
Restart count: 0
Backend/LAN health: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

Read-only routes returned HTTP 200:

```text
/health
/
/settings
/transactions
/budgeting
```

## G03 Production reconciliation

G01:

```text
Available Balance: Rp 4,574,948
Current-month Income: Rp 5,000,000
Current-month Expense: Rp 1,001,000
Net Cash Flow: Rp 3,999,000
```

G02 eligible accounts:

```text
BCA: Rp 4,574,948
Kas Fisik: Rp 0
Sum: Rp 4,574,948
```

G03 rolling Jul-Dec 2026 values:

```text
Jul:    Income 0 / Expense 0 / Net 0
Aug:    Income 0 / Expense 0 / Net 0
Sep:    Income 0 / Expense 0 / Net 0
Oct:    Income 0 / Expense 0 / Net 0
Nov:    Income 13,500,787 / Expense 4,845,432 / Net 4,785,948
Dec:    Income 5,000,000 / Expense 1,001,000 / Net 789,000
Common scale: Rp 13,500,787
```

Rendered G01/G02/G03 values matched independent Production DB calculations.
Reserved/inactive accounts remained excluded and no NaN/Infinity markup appeared.

## Zero-data-delta

Post-cutover live DB SHA/count/fingerprint/latest-ID values exactly matched
the G03-P0 baseline:

```text
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4

Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
```

No business-table delta occurred during G03 cutover.

After all checks passed:

```text
G03 PRODUCTION = KNOWN-GOOD
TRANSACTION INPUT = REOPENED
```

No DB migration/write/restore, Caddy/firewalld change, cleanup, or application
rollback was used.

---

# SOLID-01 — Mandatory Post-Promotion Revalidation

Status: **PASS**

Source revalidation:

```text
Full pytest: 176 passed / 0 failed
```

Production revalidation:

```text
Exact G03 image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Container healthy
Backend/LAN health: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Dashboard/Settings/Transactions/Budgeting routes: 200
```

Canonical Development revalidation:

```text
pocket-ledger-dev: enabled/active
Main PID at SOLID-01: 48442
:8012 listener: healthy
DB: data/pocket_ledger.db
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Development did not mount or use Production DB data.

SOLID-01 PASS authorized H06-G04-D/R/F in canonical Development only.

---

# H06-G04-D/R/F — Spending Insights

Status: **PASS — DEVELOPMENT ONLY**

Captured on `2026-12-02`.

## Implementation

G04 aggregation was added in:

```text
app/services/kpis.py
app/web.py
app/templates/dashboard.html
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

Authoritative semantics:

```text
Expense item is grouped once under effective root Parent.
Child/Subcategory item -> Parent is category.parent.
Root item -> Parent is the root itself.

Grand total =
SUM(all qualifying Expense TransactionItem.amount)

Parent total =
SUM(item.amount under effective Parent)

Subcategory total =
SUM(item.amount for that actual Child)

Percent =
Parent amount / total current-month tracked Expense * 100
```

The as_of month window ends at `as_of + 1 day`, preserving G01 current-month
semantics and excluding future-dated rows within the calendar month.

No chart dependency or double-counting was introduced.

## Tests and regression

G04 deterministic coverage added for:

- root-only Expense;
- Child roll-up under Parent;
- mixed root and Child;
- multiple Children;
- no double-count;
- zero month;
- month/as-of boundaries;
- deterministic tie;
- percentage rounding;
- Top Category;
- rendered dashboard;
- NaN/Infinity protection.

Regression:

```text
Compile: PASS
CSS build: PASS
Focused G04/KPI/dashboard tests: 72 passed / 0 failed
Complete pytest: 185 passed / 0 failed
```

## Canonical DEV reconciliation

At `as_of=2026-12-02`:

```text
Canonical DEV SHA:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223

G01:
Available 2,280,000
Income 0
Expense 0
Net 0

G02 eligible:
DEV Main Bank 2,700,000
DEV Cash -420,000
DEV Zero Balance 0
Available sum 2,280,000

G04:
Tracked Expense 0
Top Category none
Parent categories []
Child categories []
```

The dashboard rendered the G04 zero-state:

```text
No tracked Expense this month
```

G03 Jul-Dec fixture values remained:

```text
Jul 400,000 / 220,000 / 180,000
Aug 500,000 / 300,000 / 200,000
Sep 0 / 180,000 / -180,000
Oct 600,000 / 0 / 600,000
Nov 550,000 / 350,000 / 200,000
Dec 700,000 / 420,000 / 280,000
```

H05 smoke routes:

```text
/health 200
/ 200
/settings 200
/transactions 200
/budgeting 200
```

DEV systemd remained enabled/active on PID 59516 with `:8012` healthy.

## Production safety during G04

Production remained on:

```text
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Health: healthy
Restart count: 0
Backend/LAN /health: 200
```

G04 changes were Development-only. No G04 Production promotion, G05, GF01,
AUD-01, H02/H03, H07, cleanup, migration, restore, Caddy/firewalld change,
or Production business write occurred.

Next separate gate: **H06-G04-I**.

---

# H06-G04-I — Immutable Candidate / Isolated Production-like Validation

Status: **PASS — G04 ISOLATED CANDIDATE VALIDATED**

Captured on `2026-12-02`.

## Source lock

Canonical Development:

```text
pocket-ledger-dev: enabled/active
Port: 8012
Health: 200
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

G04-I source validation:

```text
Python compile: PASS
npm run build:css: PASS
Focused KPI/dashboard/G04 tests: 75 passed / 0 failed
Complete pytest: 185 passed / 0 failed
```

Source hashes:

```text
app/services/kpis.py
f6c138c23b3bf79dd2c57920c3112a1eb102daa343f6b93adf83b26723061005

app/web.py
a77e88dcc3c8ba9d644cc3071faa1ee85b39773b8a7070ce4bf67ad7665dc38c

app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

app/templates/dashboard.html
f5053c8f63aeb04594134ca605547bf6ebbe61e221c15d50e1f472283344c45f

assets/css/input.css
47aa1ce8b06da6eb784410e48392c41cbc3d3dcd3a376f09527b7db3687a4237

app/static/app.css
dd06098d9023d8cea4b686574cab21f1ed98180997e9c16eb57ae71146e51691

Dockerfile
3d4bb4fcd9757dc4ba45885e1a2edc9ec1affde0f42fddf88972879a7bda7c38

.dockerignore
df40e9d8ac137488a8daab5796793303739c4ed70d2415f9bf9b0f9858e0cdfd

tests/test_kpis.py
c96b50db4c7774f2ccd744ec683571c1d0301c16c778e58c21033822ff067f19

tests/test_web.py
286ad088c21729a9577b4667bcf90f1d9e8120a598df4716be69000afdb6857f
```

## Direct immutable candidate

Built directly once:

```text
docker build --pull=false \
  -f /home/raspi/pocket-ledger/Dockerfile \
  -t pocket-ledger-pocket-ledger:h06-g04-20261202T082544Z \
  /home/raspi/pocket-ledger
```

Candidate:

```text
Tag:
pocket-ledger-pocket-ledger:h06-g04-20261202T082544Z

Immutable image ID:
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a

Created:
2026-12-02T15:25:53.736651+07:00

Size:
233019912 bytes
```

The candidate ID differs from G03:

```text
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
```

Inside-image hashes matched source:

```text
/app/app/services/kpis.py
f6c138c23b3bf79dd2c57920c3112a1eb102daa343f6b93adf83b26723061005

/app/app/web.py
a77e88dcc3c8ba9d644cc3071faa1ee85b39773b8a7070ce4bf67ad7665dc38c

/app/app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

/app/app/templates/dashboard.html
f5053c8f63aeb04594134ca605547bf6ebbe61e221c15d50e1f472283344c45f

/app/app/static/app.css
dd06098d9023d8cea4b686574cab21f1ed98180997e9c16eb57ae71146e51691
```

G04 image markers:

```text
Spending insights
Tracked Expense
Top Spending Category
effective Parent/Subcategory rendering
G01 KPI markers
G02 Account Balance
G03 Six-month Cash Flow
```

No embedded user DB or migration-on-startup command was present.

## Point-in-time Production snapshot

```text
Timestamp: 2026-12-02T15:26:43.870701+07:00
Production DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
Production image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
```

Unique SQLite backup:

```text
/tmp/pocket_ledger_g04i_20261202T082643Z.db
Physical SHA-256:
bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Every source/isolate table count and deterministic fingerprint matched.

## Offline runtime

```text
Container:
4873f9adee5faee7537cec40e9c780c881644c96146ee0b13849316bedea974f
Exact candidate:
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
Network: none
Host ports: none
Isolated DB: read-only bind mount
Health: healthy
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

## G01-G04 reconciliation

G01:

```text
Available Balance: Rp 4,574,948
Current-month Income: Rp 5,000,000
Current-month Expense: Rp 1,001,000
Net Cash Flow: Rp 3,999,000
```

G02:

```text
BCA: Rp 4,574,948
Kas Fisik: Rp 0
Eligible sum: Rp 4,574,948
```

G03 Jul-Dec:

```text
Jul: 0 / 0 / 0
Aug: 0 / 0 / 0
Sep: 0 / 0 / 0
Oct: 0 / 0 / 0
Nov: 13,500,787 / 4,845,432 / 4,785,948
Dec: 5,000,000 / 1,001,000 / 789,000
Common scale: Rp 13,500,787
```

G04 current-month at 02 December:

```text
Tracked Expense: Rp 1,001,000

Lifestyle:
amount Rp 1,000,000
percentage 99.9%

Core Living:
amount Rp 1,000
percentage 0.1%
Child: PD07-Subcategory-20261202T1125 Rp 1,000

Top Spending Category: Lifestyle
```

The sum of Parent totals matched Tracked Expense exactly. Child amounts were
drill-down only and were not added to the grand total.

Rendered candidate HTML matched independent G01-G04 calculations.

## Zero-delta

After all GET/read validation:

```text
Physical SHA-256:
bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a

Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
```

All deterministic table fingerprints matched before/after. No isolated
business write occurred.

## Production and DEV safety

Live Production remained:

```text
Exact G03 image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Healthy
Restart count: 0
Backend/LAN health: 200
```

Canonical Development remained enabled/active on :8012 with unchanged SHA:

```text
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
```

No Production pause/promotion/write/restart/migration, DEV DB mutation,
SOLID-02, G05, GF01, cleanup, or candidate rebuild occurred.

Next separate gate: **G04-P/V**.

---

# H06-G04-P/V — G04 Production Promotion

Status: **PASS — G04 PRODUCTION KNOWN-GOOD**

Captured on `2026-12-02`.

## P0 freeze baseline

Transaction input was paused.

```text
Timestamp: 2026-12-02T15:33:31.367691+07:00
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
Current G03 image:
sha256:ee7ac95ff621a94e5595792de28fc0cd3153b6784721d08d4d0da7b9b7bd85da
Container restart count: 0
Backend/LAN health: 200
Mount: production-data -> /data
Port: 127.0.0.1:8002 -> container 8000
Restart policy: unless-stopped
```

## P1/P2 cutover

The exact validated G04 candidate was pinned in Compose:

```text
pocket-ledger-pocket-ledger:h06-g04-20261202T082544Z
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
```

Only the Pocket Ledger application container was recreated. No migration,
restore, Caddy/firewalld change, or DEV :8012 action occurred.

Promoted container:

```text
ID: 6c816e31d1b3c25939adf4ec0ba01ca2f0f1af8a799e5ce443d2e2fb41d6bf5a
Exact G04 image:
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
Health: healthy
Restart count: 0
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Backend/LAN health: 200
```

## G04-V reconciliation

G01:

```text
Available Balance Rp 4,574,948
Income Rp 5,000,000
Expense Rp 1,001,000
Net Cash Flow Rp 3,999,000
```

G02 eligible accounts:

```text
BCA Rp 4,574,948
Kas Fisik Rp 0
Eligible sum Rp 4,574,948
```

G03 Jul-Dec:

```text
Jul 0/0/0
Aug 0/0/0
Sep 0/0/0
Oct 0/0/0
Nov 13,500,787/4,845,432/4,785,948
Dec 5,000,000/1,001,000/789,000
```

G04 through 02 December:

```text
Tracked Expense: Rp 1,001,000
Lifestyle: Rp 1,000,000 = 99.9%
Core Living: Rp 1,000 = 0.1%
Child: PD07-Subcategory-20261202T1125 Rp 1,000
Top Category: Lifestyle
```

All Expense items were counted once; parent totals summed exactly to tracked
Expense. Child totals remained drill-down only.

## Zero delta

Post-cutover DB SHA/count/fingerprint/latest-ID values matched P0 exactly:

```text
DB SHA-256 unchanged
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
```

After all G04-V checks passed:

```text
G04 PRODUCTION = KNOWN-GOOD
TRANSACTION INPUT = REOPENED
```

---

# SOLID-02 — Mandatory Post-G04 Revalidation

Status: **PASS**

Source:

```text
Python compile: PASS
npm run build:css: PASS
Full pytest: 185 passed / 0 failed
```

Production:

```text
Exact G04 image:
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
Healthy
Restart count: 0
Backend/LAN: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
/
/health
/settings
/transactions
/transactions/new
/budgeting
```

DEV:

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB: data/pocket_ledger.db
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Production DB not used
```

SOLID-02 PASS authorized G05-D/R/F in canonical Development only.

---

# H06-G05-D/R/F — Budget Health

Status: **PASS — DEVELOPMENT ONLY**

Captured on `2026-12-02`.

## G05 formulas

```text
Ceiling = Parent BudgetCategoryLimit amount
Allocated = SUM(direct Child BudgetChildAllocation planned_amount)
Unallocated = Ceiling - Allocated
Actual = direct Parent Expense items
         + direct Child Expense items rolled into Parent
Remaining = Ceiling - Actual
Utilization = Actual / Ceiling * 100 if Ceiling > 0

HEALTHY: Actual < 80% of Ceiling
APPROACHING_LIMIT: 80% <= Actual <= 100%
OVER_BUDGET: Actual > Ceiling

UNDER_ALLOCATED: Allocated < Ceiling
FULLY_ALLOCATED: Allocated == Ceiling
OVER_ALLOCATED: Allocated > Ceiling
```

No ceiling uses a neutral health state and no utilization division.
Allocation is planning distribution and never subtracts from Remaining.

## G05 implementation

Files changed:

```text
app/services/planning.py
app/web.py
app/templates/dashboard.html
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

No schema change or budget-health cache was added.

## G05 regression

```text
Python compile: PASS
npm run build:css: PASS
Focused G05/KPI/dashboard tests: 80 passed / 0 failed
Complete pytest: 193 passed / 0 failed
```

## Canonical DEV reconciliation

December period `2026-12-01` to `2026-12-31`:

```text
DEV Core Living
Ceiling 1,500,000
Allocated 800,000
Actual 300,000
Unallocated 700,000
Remaining 1,200,000
Utilization 20.0%
Health HEALTHY
Allocation UNDER_ALLOCATED

DEV Lifestyle
Ceiling 0
Allocated 0
Actual 120,000
Unallocated 0
Remaining -120,000
Utilization N/A
Health NEUTRAL
Allocation FULLY_ALLOCATED
```

Rendered dashboard values matched independent SQLite formulas.

G01 remained:

```text
Available 2,280,000
Income 0
Expense 0
Net 0
```

G02 eligible sum remained 2,280,000. G03/G04 remained available and the
H05 settings/transactions/budgeting routes returned HTTP 200.

DEV runtime:

```text
pocket-ledger-dev enabled/active
Main PID: 72072
:8012 health 200
DB SHA:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: []
```

## G05 Production safety

Production remained on G04:

```text
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
Healthy
Restart count: 0
Backend/LAN 200
```

No G05 Production promotion, G06, GF01, cleanup, migration, restore,
Production write/restart, or Caddy/firewalld change occurred.

Next separate gate: **H06-G05-I**.

---

# H06-G05-P/V — Production Promotion

Status: **PASS — G05 PRODUCTION KNOWN-GOOD**

Captured on `2026-12-02`.

## Freeze

Transaction input was paused for the G05 cutover.

```text
Timestamp: 2026-12-02T16:03:23.179849+07:00
DB SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
Old G04 image:
sha256:cf5491b31090ee16e833a9d7c07f46cfaf89215d76368fe2fc7924e83682917a
Container: healthy, restart count 0
Backend/LAN: 200
```

The exact G05 candidate was pinned:

```text
pocket-ledger-pocket-ledger:h06-g05-20261202T085049Z
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
```

Only the application container was recreated. No migration, restore,
Caddy/firewalld change, or DEV action occurred.

Promoted runtime:

```text
Container:
d012fe39a51ac459a82bc22ffdb6834aadffdd6c9c3b000b6e34057fb1d9d5d2
Image:
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
Health: healthy
Restart count: 0
Backend/LAN: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

## G05 reconciliation

G01:

```text
Available 4,574,948
Income 5,000,000
Expense 1,001,000
Net 3,999,000
```

G02 eligible sum: `Rp 4,574,948`.

G03 Jul-Dec reconciled and G04 tracked Expense was `Rp 1,001,000`.

G05 live Parent values:

```text
Baby Needs:
Ceiling 1,000,000
Allocated 0
Actual 356,400
Unallocated 1,000,000
Remaining 643,600
Utilization 35.64%
Health HEALTHY
Allocation UNDER_ALLOCATED

Charity:
Ceiling 0 / Allocated 0 / Actual 153,000
Remaining -153,000 / Utilization N/A
Health NEUTRAL / Allocation FULLY_ALLOCATED

Core Living:
Ceiling 1,000,000
Allocated 1,000
Actual 1,144,050
Unallocated 999,000
Remaining -144,050
Utilization 114.41%
Health OVER_BUDGET
Allocation UNDER_ALLOCATED

Groceries:
Ceiling 2,500,000 / Allocated 0 / Actual 1,056,982
Unallocated 2,500,000 / Remaining 1,443,018
Utilization 42.28%
Health HEALTHY / Allocation UNDER_ALLOCATED

Lifestyle:
Ceiling 0 / Allocated 0 / Actual 1,380,000
Remaining -1,380,000 / Utilization N/A
Health NEUTRAL / Allocation FULLY_ALLOCATED

Obligation:
Ceiling 0 / Allocated 0 / Actual 1,230,000
Remaining -1,230,000 / Utilization N/A
Health NEUTRAL / Allocation FULLY_ALLOCATED

Transportation:
Ceiling 300,000 / Allocated 0 / Actual 526,000
Unallocated 300,000 / Remaining -226,000
Utilization 175.33%
Health OVER_BUDGET / Allocation UNDER_ALLOCATED
```

Zero deployment delta:

```text
DB SHA unchanged
Transactions 25
TransactionItems 33
AccountMovements 31
Latest IDs 29 / 33 / 39
All deterministic fingerprints matched P0
```

After PASS:

```text
G05 PRODUCTION = KNOWN-GOOD
TRANSACTION INPUT = REOPENED
```

---

# SOLID-03 — Mandatory Pre-G06 Revalidation

Status: **PASS**

Production:

```text
Exact G05 image:
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
Healthy
Restart count: 0
Backend/LAN: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
G01-G05 surfaces: 200
```

Source:

```text
Python compile: PASS
npm run build:css: PASS
Full pytest: 193 passed / 0 failed
```

DEV:

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB: data/pocket_ledger.db
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Application foreign_keys: 1
Production DB not mounted
```

Canonical DEV G01-G05:

```text
Available 2,280,000
Income 0
Expense 0
Net 0
DEV Core Living 1,500,000 / 800,000 / 300,000 / 700,000 / 1,200,000
DEV Lifestyle zero ceiling / 120,000 actual / neutral
No Parent/Child double-count or allocation/actual mixing
```

---

# H06-G06-D/R/F — Financial Health & Goals

Status: **PASS — DEVELOPMENT ONLY**

## Surplus and Cash Flow

Using the 02 December as_of contract:

```text
Income: Rp 0
Expense: Rp 0
Surplus: Rp 0
Surplus Rate: N/A
Surplus status: NEUTRAL
Cash Flow status: NEUTRAL
Net Cash Flow: Rp 0
```

The implementation labels the metric **Surplus Rate**, not Savings Rate.
Income-zero is handled safely with N/A and no division.

## Savings Goals

```text
DEV Goal: Emergency Buffer
Current 450,000
Target 900,000
Remaining 450,000
Progress 50.0%
Status In Progress

DEV Goal: Travel Reserve
Current 150,000
Target 500,000
Remaining 350,000
Progress 30.0%
Status In Progress
```

Goal progress uses linked Account opening balance plus AccountMovement
balance_delta. No cached Goal balance was created.

## Budget and Goal Summary

```text
Healthy: 1
Approaching Limit: 0
Over Budget: 0
Neutral: 1

Goals: 2
Completed: 0
In Progress: 2
```

No overall financial score was fabricated.

## G06 implementation

Files changed:

```text
app/services/kpis.py
app/web.py
app/templates/dashboard.html
assets/css/input.css
app/static/app.css
tests/test_kpis.py
tests/test_web.py
```

No schema or cached financial-health field was added.

## G06 regression

```text
Compile: PASS
CSS build: PASS
Focused G06/H06 tests: 87 passed / 0 failed
Complete pytest: 200 passed / 0 failed
```

## DEV and route acceptance

```text
:8012 health 200
/ 200
/settings 200
/transactions 200
/budgeting 200
Main PID: 84401
Canonical DB:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

G01-G05 remained reconciled in canonical Development.

## Production safety

```text
G05 image:
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
Healthy
Restart count: 0
Backend/LAN: 200
```

G06 remains Development-only. No Net Worth, DTI, Emergency Fund, Asset
Allocation, Essential/Lifestyle, Savings Rate label, G06 promotion, G07,
GF01, or cleanup was implemented.

---

# H06-G06-I — Immutable Candidate / Isolated Production-like Validation

Status: **PASS — G06 ISOLATED CANDIDATE VALIDATED**

Captured on `2026-12-02`.

G06 source lock:

```text
Python compile: PASS
npm run build:css: PASS
Focused G06/KPI/dashboard tests: 90 passed / 0 failed
Complete pytest: 200 passed / 0 failed
```

Canonical Development remained:

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Direct immutable candidate:

```text
Tag:
pocket-ledger-pocket-ledger:h06-g06-20261202T093003Z

Immutable image ID:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a

Created:
2026-12-02T16:30:11.778561192+07:00

Size:
233046798 bytes
```

The candidate differs from G05
`sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086`.
Inside-image hashes matched source for KPI, planning, web, templates, and CSS.
G06 markers were present; no embedded DB or migration-on-startup command existed.

Isolated snapshot:

```text
/tmp/pocket_ledger_g06i_20261202T093101Z.db
Physical SHA-256:
bb14a413e8b107ff9059692327a255c8deb926347386655e1b43059c2d3ebf7a
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Transactions: 25
TransactionItems: 33
AccountMovements: 31
Latest IDs: 29 / 33 / 39
```

Offline candidate:

```text
Container:
62782b4cc5194342afd51c4f4c0ae1e776e30b9647470a50118d0603d199cc94
Network: none
Host ports: none
Health: healthy
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

G06 isolated reconciliation:

```text
Available Balance: Rp 4,574,948
Income: Rp 5,000,000
Expense: Rp 1,001,000
Surplus: Rp 3,999,000
Surplus Rate: 79.98%
Cash Flow: POSITIVE

Dana Darurat Goal: current 1,000,000 / target 50,000,000 / remaining 49,000,000 / progress 2.0%
Rent House Goal: current 0 / target 9,000,000 / remaining 9,000,000 / progress 0.0%
Tabungan Hamzah Goal: current 0 / target 50,000,000 / remaining 50,000,000 / progress 0.0%

Budget summary:
2 HEALTHY
0 APPROACHING_LIMIT
2 OVER_BUDGET
4 NEUTRAL
Goals: 3
Completed: 0
In Progress: 3
```

G01-G05 reconciliation matched the isolated snapshot. G06 HTML contained no
NaN/Infinity and preserved G01-G05 components.

The isolated physical SHA/count/fingerprint/latest-ID baseline remained
unchanged after all candidate GET checks.

---

# G06-P/V — Production Promotion

Status: **HOLD — MISSING VERIFIED G06-P0 FREEZE BASELINE**

G06-I PASS was completed before promotion. G06-P2 cutover was attempted from
the exact G06 candidate, but G06-P0's immediate required pre-cutover baseline
was not captured before cutover.

The G06 application cutover was reversed immediately with application-runtime
rollback only:

```text
G05 rollback image:
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
Rollback container restart: application-only
No DB restore
No downgrade
No migration
No Caddy/firewalld change
```

Final rollback verification:

```text
Production image:
sha256:97409ba9c77ee68c874f4f578c51224b7613348ce99d159b94d53d2b8bcfd086
Container healthy
Backend/LAN health: 200
Restart count: 0
Production DB SHA:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Transactions 25 / Items 33 / Movements 31
Latest IDs 29 / 33 / 39
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Because G06-P0 was missing and later cutover evidence was ambiguous, G06-P/V
remains HOLD. SOLID-04 was not run. G07 was not started.

Canonical DEV remained healthy and unchanged:

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB SHA:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
```

Next separate gate: **H06-G06-I**.

---

# G06-P/V — Production Promotion

Status: **PASS — G06 PRODUCTION KNOWN-GOOD**

Captured on `2026-12-02`.

G06 P0 freeze baseline matched all P0/post-cutover counts and deterministic
fingerprints. Exact candidate:

```text
pocket-ledger-pocket-ledger:h06-g06-20261202T093003Z
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
```

Promoted container:

```text
Health: healthy
Restart count: 0
Backend/LAN 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
```

G01-G06 reconciliation passed:

```text
Available Balance 4,574,948
Income 5,000,000
Expense 1,001,000
Net Cash Flow 3,999,000
Surplus 3,999,000
Surplus Rate 79.98%
Cash Flow POSITIVE
2 HEALTHY / 0 APPROACHING / 2 OVER_BUDGET / 4 NEUTRAL
Dana Darurat 1,000,000 / 50,000,000 / 49,000,000 remaining / 2.0%
Rent House 0 / 9,000,000 / 9,000,000 remaining / 0.0%
Tabungan Hamzah 0 / 50,000,000 / 50,000,000 remaining / 0.0%
```

DB SHA/count/fingerprint/latest-ID post-cutover values matched P0 exactly.
Transaction input was reopened after PASS.

---

# SOLID-04 — Final Pre-G07 Revalidation

Status: **PASS**

```text
Compile: PASS
npm run build:css: PASS
Full pytest: 200 passed / 0 failed
G06 exact image healthy
Backend/LAN: 200
Revision: 436635b7f223
Application foreign_keys: 1
integrity_check: ok
foreign_key_check: empty
DEV pocket-ledger-dev enabled/active
:8012 health 200
Canonical DEV DB unchanged
G01-G06 reconciliation passes
No double-count or semantic drift
No NaN/Infinity
```

SOLID-04 unlocks G07 only.

---

# H06-G07 — Final UX / Release Lock

Status: **HOLD — MANUAL VISUAL ACCEPTANCE REQUIRED**

Automated G07 gates passed:

```text
Compile: PASS
npm run build:css: PASS
Full pytest: 200 passed / 0 failed
DEV / and CSS: 200
Production G06 remains healthy
No source asset changes were made in this gate
```

G07 change classification:

```text
DOC_ONLY
```

Manual visual acceptance is not available and therefore cannot be declared
PASS. H06 production release lock remains HOLD.

Known open items remain:

```text
Full Net Worth
Debt-to-Income
Emergency Fund Coverage
Asset Allocation
Essential/Lifestyle classification
AUD-01
GF01-GF04
H02/H03
remaining H04/typography
ATM-01..ATM-05
HK03/HK04
G07 manual visual acceptance
```

---

# FIN-01A — Liability Accounting Domain Contract

Status: **PASS — DESIGN CONTRACT ONLY**

Captured on `2026-12-02`.

## Current implementation assessment

The existing domain already has:

```text
AccountKind.ASSET
AccountKind.LIABILITY
subtype: String
opening_balance
AccountMovement.balance_delta
positive liability movement semantics in repayment/expense code
```

The existing model is compatible with signed liability balances, but not all
future liability workflows are implemented.

## Locked accounting invariants

```text
ASSET current = opening_balance + SUM(AccountMovement.balance_delta)
LIABILITY outstanding = opening_balance + SUM(AccountMovement.balance_delta)

ASSET:
positive value = economic value owned

LIABILITY:
positive value = amount currently owed

Liability increase = positive balance_delta
Liability repayment = negative balance_delta
```

No historical balance or movement sign is flipped.

## Transaction contract matrix

```text
Asset-funded Expense:
Expense item +1m
Asset movement -1m

Credit-card Expense:
Expense item +1m
Liability movement +1m

PayLater Expense:
Expense item +1m
Liability movement +1m

Credit/PayLater repayment:
Asset movement -1m
Liability movement -1m
No TransactionItem Expense

Loan disbursement:
Asset movement +principal
Liability movement +principal
No Income

Principal repayment:
Asset movement -principal
Liability movement -principal
No Expense

Interest:
Expense item +interest
Payment movement per funding source
Principal unchanged unless explicit capitalization

Fees:
Expense item
Payment movement per funding source

Asset-to-Asset Transfer:
No Income
No Expense
Source/destination movements cancel at Asset total

Mixed Expense:
Expense items sum to total
Asset movements and Liability movements sum by funding source
```

Liability refinance remains UNDESIGNATED; no implementation is approved until
disbursement/refinance principal and fee behavior is explicit.

## Funding source contract

Funding is derived from Account.kind/subtype and Movement account.
Supported conceptual classifications:

```text
CASH_DEBIT_FUNDED
CREDIT_CARD_FUNDED
PAYLATER_FUNDED
OTHER_DEBT_FUNDED
MIXED_FUNDING
UNKNOWN
```

Mixed funding portions are summed by movement amount and must equal the
TransactionItem Expense total. No fake `paid_by_credit` boolean is required.

## Balance-sheet contract

```text
Available Balance =
active, non-reserved, liquid ASSET accounts

Tracked Assets =
all tracked ASSET balances under explicit coverage policy

Tracked Liabilities =
sum positive outstanding LIABILITY balances

Tracked Net Worth =
Tracked Assets - Tracked Liabilities
```

The UI label must remain **Tracked Net Worth**, never comprehensive Net Worth.

Reserved assets remain tracked assets and are excluded from Available Balance.

## Compatibility impact register

```text
Account kind enum: COMPATIBLE_UNCHANGED
Account subtype String: NEEDS_EXTENSION for controlled liability subtypes
Account opening_balance constraint: NEEDS_REFACTOR for signed balances
AccountMovement signed delta: COMPATIBLE_UNCHANGED
Expense preview/create: NEEDS_EXTENSION for liability funding
Income: COMPATIBLE_UNCHANGED for Asset-only income
Transfer: NEEDS_EXTENSION for liability destination/refinance policy
KPI net_worth: NEEDS_REFACTOR for explicit liability subtraction
Available Balance: NEEDS_EXTENSION for liquid/non-reserved policy
Savings Goals: COMPATIBLE_UNCHANGED
Budgeting: COMPATIBLE_UNCHANGED
Settings UI: NEEDS_EXTENSION for liability subtypes/details
API/History: NEEDS_EXTENSION for funding and liability presentation
Migration: MIGRATION_SENSITIVE
G01-G06 regression: REGRESSION_RISK
```

## Compatibility checkpoint

Existing seed data includes ASSET and LIABILITY accounts, and migration schema
already stores both `kind` and `subtype`. Existing movement signs support
positive liability increases and negative liability repayments. No sign-flipping
migration is required.

`opening_balance >= 0` currently permits unsigned liability outstanding as the
intentional positive owed amount. It does not encode negative asset balances
yet. Future overdraw/debt behavior must remain explicit and not silently invert
signs.

FIN-01A STATUS = **PASS**

No migration, canonical DEV change, Production change, or liability fixture was
created.

---

# FIN-01B — Schema and Migration Compatibility Design

Status: **PASS — DESIGN ONLY**

FIN-01B MIGRATION = **NOT_REQUIRED**

Captured on `2026-12-02`.

## Compatibility proof

The current schema already defines `AccountKind.ASSET` and
`AccountKind.LIABILITY`, stores `subtype` as a free validated string, stores
`opening_balance`, and stores signed `AccountMovement.balance_delta`.
The initial Alembic revision is therefore sufficient to represent positive
liability outstanding, liability increases, and liability repayments.

No existing account kind or historical sign conversion is required.

Compatibility matrix:

```text
old code + old schema: SUPPORTED
new code + new schema: SUPPORTED prospectively
old code + new schema: SUPPORTED if no required core schema change
new code + old schema: SUPPORTED until optional liability metadata is consumed
```

Because no core schema column or table is required for FIN-01 foundation,
deployment ordering is:

```text
No schema migration
Application code may be deployed independently
```

If liability metadata is later approved, it will require a separately
authorized additive revision. It must not be bundled into FIN-01B silently.

## Code impact register

```text
Account kind enum: COMPATIBLE_UNCHANGED
Account subtype field: COMPATIBLE_UNCHANGED; values remain historical strings
opening_balance constraint: COMPATIBLE for positive ASSET/liability outstanding
AccountMovement.balance_delta: COMPATIBLE_UNCHANGED
Expense service: NEEDS_EXTENSION for Liability funding
Repayment: NEEDS_EXTENSION in transaction service
Loan disbursement: NEEDS_EXTENSION
Principal repayment: NEEDS_EXTENSION
Interest: NEEDS_EXTENSION
Transfer: PARTIALLY_COMPATIBLE; Liability destination already works in movement math
Net Worth: NEEDS_REFACTOR to subtract liabilities explicitly
Available Balance: NEEDS_EXTENSION to liquid Asset subtype policy
Account settings: NEEDS_EXTENSION for controlled liability subtypes
Savings Goals: COMPATIBLE_UNCHANGED
G01-G06: COMPATIBLE_UNCHANGED while no schema migration is applied
```

## Migration decision

No Alembic revision is required for FIN-01 foundation.

Reasons:

- both account kinds already exist;
- subtypes are already stored as strings;
- opening balances remain nonnegative and positive;
- liability balance and movement semantics already follow
  `opening_balance + SUM(balance_delta)`;
- no cached balance, outstanding, Net Worth, or funding-source column is
  justified;
- creating an empty `liability_details` table now would be speculative.

No downgrade is required because no migration artifact was created.

## Metadata decision

`liability_details` remains deferred. It is not required for signed balances,
existing account kinds, or derived current-liability values.

If approved later, account-level fields must remain separate and optional:
liability type, credit limit, statement/due day, original principal,
required payment, and maturity date.

## Regression proof

```text
Python compile: PASS
npm CSS build: PASS
Full pytest: 200 passed / 0 failed
```

No canonical DEV DB or Production DB was migrated or modified.

FIN-01B STATUS = **PASS**

---

# FIN-01C — Liability Ledger Fixture Capability Gate

Status: **HOLD — SERVICE_EXTENSION_REQUIRED**

CANONICAL_DEV_FIN01_SWITCH = NOT_READY

Captured on `2026-12-02`.

## C0 safety baseline

```text
Canonical DEV SHA-256:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3
Canonical DEV revision: 436635b7f223
Canonical DEV integrity: ok
Canonical DEV FK check: empty

Production G06 SHA-256:
f6b409a045fece7896c7a1090d29302ec781736475ec43c53f3de6b3960e04d4
Production image:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Production health: healthy
Production restart count: 0

Baseline full pytest: 200 passed / 0 failed
```

No Canonical DEV or Production DB was modified.

## C1 service capability matrix

```text
A. Asset-funded Expense: SUPPORTED
   create_expense uses Asset -payment.

B. Liability-funded Expense: SUPPORTED
   create_expense uses Liability +payment.

C. Mixed Asset + Liability Expense: SUPPORTED
   create_expense accepts multiple PaymentInput rows.

D. Asset -> Liability repayment: SUPPORTED
   create_transfer moves Asset -amount and Liability -amount.

E. Loan Liability -> Asset disbursement: NOT_SUPPORTED
   create_transfer requires source Asset and rejects Liability source.
   create_income requires Asset destination and is hardcoded to Income.

F. Asset -> Liability principal repayment: SUPPORTED
   create_transfer treats Liability destination as -amount.

G. Interest Expense: SUPPORTED_FOR_RECONCILIATION
   create_expense + an Item can represent interest, but no dedicated
   principal-vs-interest disaggregation exists.

H. PayLater purchase/repayment: SUPPORTED_BY_KIND
   Liability +delta purchase and Asset->Liability repayment are expressible
   if subtype is recognized by the account data.

I. Asset -> Asset transfer: SUPPORTED
   create_transfer provides the existing zero-Income/zero-Expense transfer.
```

Exact missing capability:

```text
Loan/Liability disbursement has no supported public service path that creates:
Asset +principal
Liability +principal
without creating INCOME or an Expense.
```

The existing `create_transfer` explicitly rejects a Liability source:

```text
Transfer source must be an Asset account
```

This prevents F05 loan disbursement. Therefore no isolated fixture or raw-SQL
business workaround was used.

## Gate decision

FIN-01C STATUS = **HOLD — SERVICE_EXTENSION_REQUIRED**

CANONICAL_DEV_FIN01_SWITCH = NOT_READY

No isolated liability DB was created.
No canonical DEV migration/switch occurred.
No Production or canonical DEV business write occurred.

NEXT =
FIN-01C-F01 — Liability Service Extension Design

---

# FIN-01C-F01 and FIN-01C Retry

FIN-01C-F01 STATUS = **PASS**
FIN-01C STATUS = **PASS**
CANONICAL_DEV_FIN01_SWITCH = READY
CF-01A STATUS = **NOT_EXECUTED**

## Service extension

Explicit service operations were added:

```text
create_liability_disbursement
create_liability_repayment
```

Disbursement creates Liability +amount and Asset +amount with no
TransactionItem and no Income/Expense. Repayment creates Asset -amount and
Liability -amount with no TransactionItem and no Income/Expense.
Overpayment is rejected against derived outstanding liability.

## Isolated fixture

```text
Path: /tmp/pocket_ledger_fin01c_20261202T103441Z.db
SHA-256: cfd864fca9e668c0ac09210a7b6ec490281bec2fb3f739edb0b3f58a8c14ad68
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
Transactions: 10
TransactionItems: 5
AccountMovements: 16
Negative liabilities: none
```

## Account reconciliation

```text
DEV FIN Main Bank: 25,300,000
DEV FIN Cash: 1,000,000
DEV FIN Savings: 4,000,000
Tracked Assets: 30,300,000

DEV FIN Visa: 1,600,000 outstanding
DEV FIN PayLater: 300,000 outstanding
DEV FIN Personal Loan: 9,000,000 outstanding
Tracked Liabilities: 10,900,000

Tracked Net Worth: 19,400,000
Available Balance: 26,300,000
```

## Economics

```text
Total Expense: 4,600,000
Total Income: 0

CASH_DEBIT_FUNDED: 1,100,000
CREDIT_CARD_FUNDED: 2,600,000
PAYLATER_FUNDED: 500,000
OTHER_DEBT_FUNDED: 0
MIXED_FUNDING: 400,000
UNKNOWN: 0
Funding portions sum: 4,600,000
Credit-funded percent: 67.39%

CC repayment Expense delta: 0
Loan disbursement Income delta: 0
Principal repayment Expense delta: 0
Interest Expense: 100,000
PayLater repayment Expense delta: 0
Asset transfer Income/Expense delta: 0
```

The 400,000 mixed-funding portion represents Bank 400,000 and is also
included in Card 600,000 under the asset/liability movement split. No
funding portion was persisted as a boolean.

## Regression

```text
Compile: PASS
CSS build: PASS
Focused liability/API/KPI tests: 68 passed / 0 failed
Full pytest: 204 passed / 0 failed
```

## Zero-impact boundary

```text
Canonical DEV SHA unchanged:
fd316314a4d7699a7177cb8cb61ffc6622097626b06f7b5b2a50acfe61db40b3

Canonical DEV revision unchanged:
436635b7f223

Production G06 image unchanged:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a

Canonical DEV and Production were not migrated or written.
Only the isolated FIN-01C DB changed.
G07 remains open.
```

CF-01A STATUS = NOT_EXECUTED

NEXT = FIN-01D Canonical DEV Integration Approval

---

# FIN-01D — Canonical DEV Integration

Status: **PASS**

Captured on `2026-12-02`.

## Preservation

The prior canonical DEV DB was backed up with SQLite backup semantics:

```text
data/pocket_ledger_pre_fin01d_20261202T104502Z.db
SHA-256:
d1a9341a64ca9a549c44d1f072e18d391dc26c341ea1c9d0dbcce5b55a456569
```

## Canonical switch

The staging DB was installed atomically under
`data/pocket_ledger.db` after same-filesystem staging.

```text
Canonical DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

`pocket-ledger-dev` was restarted and is active on :8012.

## Synthetic FIN reconciliation

```text
DEV FIN Main Bank: 25,300,000
DEV FIN Cash: 1,000,000
DEV FIN Savings: 4,000,000
Tracked Assets: 30,300,000

DEV FIN Visa: 1,600,000 outstanding
DEV FIN PayLater: 300,000 outstanding
DEV FIN Personal Loan: 9,000,000 outstanding
Tracked Liabilities: 10,900,000

Tracked Net Worth: 19,400,000
Available Balance: 26,300,000
```

Economic invariants were reconciled:

- credit purchase increases liability and reduces Net Worth;
- credit repayment reduces Asset and Liability equally;
- loan disbursement raises both equally;
- principal repayment reduces both equally;
- interest reduces Asset and Net Worth;
- PayLater purchase raises Liability and lowers Net Worth;
- PayLater repayment reduces Asset and Liability equally;
- Asset transfer changes only the Asset composition.

Regression:

```text
Python compile: PASS
npm run build:css: PASS
Full pytest: 204 passed / 0 failed
```

Production remained on G06 and healthy.

---

# SOLID-FIN-01 — Post-FIN Canonical Revalidation

Status: **PASS**

Canonical DEV:

```text
pocket-ledger-dev enabled/active
Main PID: 120512
:8012 health 200
DB: data/pocket_ledger.db
SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Production:

```text
G06 image:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Healthy
Restart count: 0
Backend/LAN: 200
```

SOLID-FIN-01 PASS unlocks only CF-01A design.

---

# CF-01A — Pay-Cycle Analytics Contract

Status: **PASS — DESIGN ONLY**

## Time semantics

Use `Transaction.tx_date`, never `created_at`.
Pay cycle boundaries use the inclusive configured payday start and exclusive
next-payday start. For anchor 25:

```text
25 Nov <= tx_date < 25 Dec
```

Month-aware boundary clamping will follow existing Calendar/Payday behavior:
28/29/30/31 and February require calendar-month-aware calculation.

## Modes

```text
PAY_CYCLE — default when a valid payday anchor is configured
CALENDAR_MONTH — default/fallback otherwise
```

## Trend ranges

```text
3 cycles
6 cycles
12 cycles
Custom
```

Buckets remain chronological ascending; transaction history remains
newest-first.

## Metrics

```text
Income
Expense
Surplus = Income - Expense
Surplus Rate = Surplus / Income * 100 if Income > 0 else N/A
Net Asset Cash Flow = sum Asset AccountMovement.balance_delta
Liability Change = sum Liability AccountMovement.balance_delta
Debt Repayment Cash Outflow = asset-side outflow of liability repayment flows
```

Surplus and Net Asset Cash Flow are explicitly distinct.

## Funding filter

```text
ALL
CASH_DEBIT
CREDIT_CARD
PAYLATER
OTHER_DEBT
MIXED
```

Filtering describes Expense funding composition and must not change the
underlying tracked Expense total.

## Position versus flow

Flow metrics describe periods. Position metrics are as-of:

```text
Tracked Assets
Tracked Liabilities
Tracked Net Worth
```

They must not be replaced or mixed into Cash Flow bars.

## Visual contract

Grouped bars for Income and Expense, separate Surplus numeric/status,
secondary Net Asset Cash Flow and Liability Change, and PAY_CYCLE/CALENDAR
toggle. Native SVG/CSS remains preferred; no framework decision is implemented.

## Test contract

CF-01A design tests must cover payday 25/31, leap/non-leap February,
12-month rollover, 3/6/12/custom ordering, zero Income/Expense,
liability-funded Expense, repayment, disbursement, mixed funding,
Asset transfer, and no NaN/Infinity.

CF-01A implementation is NOT_STARTED.

---

# SOLID-FIN02 — Final Functional Revalidation

Status: **PASS**

Captured on `2026-12-02`.

## Source freeze

```text
Full pytest: 214 passed / 0 failed
Python compile: PASS
npm run build:css: PASS
```

Source hashes:

```text
app/services/kpis.py
375ebc7a2850615152f3248fd44a7891413f25fde9e3c370b1241ac9d2eb8371

app/services/transactions.py
3a34f6064fcaff03a31e434edf94b4b9f6c0033937249dd1405712ab715195a6

app/services/budgets.py
2bc3632bdf374805ce65741baddf6a60c8f3514c0cb4db74cedfe8250c9d2a95

app/services/planning.py
63e6a7ff467821efa15b308d997fa6648e0b7bf180fec26d42743b686724974f

app/models/domain.py
6d5ca4e3e912c658decaf577ad0383b629812da0068c69bff2c3c3905ad6fb73
```

UI freeze hashes:

```text
app/templates/dashboard.html
967b26c192d6efde313f5179f9db22d02c6af34dc45e60c20d25ade9ef038d07

app/templates/base.html
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43

assets/css/input.css
da8220b77c97663200f050c8dd54a1fcd94bedc577186406a4a547677220fc70

app/static/app.css
93414220948317617c388b4c8be6e3c2877095160a1ef458561a975bbb3d5fdb

UI_FILES_CHANGED = NO
```

## Canonical DEV

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
app foreign_keys: 1
```

Required DEV routes returned 200.

## FIN/CF functional revalidation

Pay Cycle and Calendar modes were both verified as 6 buckets in canonical DEV.
Funding analytics reconciled:

```text
Cash/Debit: 1,500,000
Credit Card: 2,600,000
PayLater: 500,000
Other Debt: 0
Unknown: 0
Total Expense: 4,600,000
Credit-funded percent: 67.39%
```

Financial Position:

```text
Available Balance: 26,300,000
Tracked Assets: 30,300,000
Tracked Liabilities: 10,900,000
Tracked Net Worth: 19,400,000
```

## Zero mutation

Canonical DEV table fingerprints were captured after analytical readback.
Latest Transaction/Item/Movement IDs remained at 10/5/16.
No analytical service mutated the canonical DB.

## Production

Production remained G06:

```text
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Healthy
Restart count: 0
Backend/LAN: 200
No build, Compose edit, restart, migration, or DB write
```

---

# FIN-CF RELEASE CANDIDATE READINESS

FIN_CF_RELEASE_CANDIDATE = READY

SOURCE FREEZE = ACTIVE

The next gate is immutable/direct-build validation:

```text
FIN-CF-I
```

It must build exactly one combined FIN+CF candidate and validate against a
read-only backup of the current Production DB before promotion.

---

# FIN-01C-F01 — Liability Service Extension

Status: **PASS — ISOLATED SERVICE EXTENSION**

Captured on `2026-12-02`.

## Implemented service operations

```text
create_liability_disbursement
create_liability_repayment
```

Disbursement accounting:

```text
Liability +amount
Asset destination +amount
No TransactionItem
No Income
No Expense
Net Worth unchanged
```

Repayment accounting:

```text
Asset -amount
Liability -amount
No TransactionItem
No Income
No Expense
Net Worth unchanged
```

Repayment rejects amount greater than:

```text
opening_balance + SUM(liability AccountMovement.balance_delta)
```

This prevents negative liability outstanding under the existing positive
outstanding policy.

API payload types and endpoints were added:

```text
POST /api/transactions/liability-disbursement
POST /api/transactions/liability-repayment
```

## Existing semantics preserved

Existing `create_expense`, `create_income`, and `create_transfer` behavior
remains unchanged. Existing mixed Expense funding, Credit Card Expense,
PayLater-compatible Liability funding, Asset-to-Asset transfer, and
Asset-to-Liability repayment paths remain covered.

No schema migration or cached balance was added.

## Tests

```text
Compile: PASS
CSS build: PASS
Focused liability/API/KPI tests: 68 passed / 0 failed
Full pytest: 204 passed / 0 failed
```

FIN-01C-F01 STATUS = **PASS**

NEXT = FIN-01C isolated fixture retry.

---

# CF-01B — Pay-Cycle Engine

Status: **PASS — SERVICE/DOMAIN ONLY**

Captured on `2026-12-02`.

## Implemented

CF-01B added a deterministic service-level trend engine.
It returns only domain values:

```text
mode
period_start
period_end_exclusive
label
income
expense
surplus
surplus_rate
net_asset_cash_flow
liability_change
debt_repayment_cash_outflow
```

No UI, CSS, template, chart library, or visual width fields were added.

## Mode semantics

```text
CALENDAR_MONTH:
bucket start = first calendar day
bucket end = first day of next month

PAY_CYCLE:
bucket start = clamped configured payday
bucket end = clamped next configured payday
```

The engine falls back to `CALENDAR_MONTH` when the BudgetConfig is missing,
not PAY_CYCLE, or has no payday anchor.

## Regression

```text
Python compile: PASS
npm run build:css: PASS
Focused CF-01B/budget tests: 59 passed / 0 failed
Full pytest: 206 passed / 0 failed
UI/CSS/template/static files: unchanged
```

Production and canonical DEV were not promoted or mutated for CF-01B.

CF-01B STATUS = **PASS**

NEXT = SOLID-CF01

---

# SOLID-CF01 — Final CF-01B Revalidation

Status: **PASS**

Captured on `2026-12-02`.

Source:

```text
Python compile: PASS
npm run build:css: PASS
Full pytest: 206 passed / 0 failed
```

UI freeze:

```text
app/templates/dashboard.html unchanged
app/templates/base.html unchanged
assets/css/input.css unchanged
app/static/app.css unchanged
```

Canonical DEV:

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860dbcce5b55a456569
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Production:

```text
G06 image remains
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Healthy
Restart count: 0
Backend/LAN 200
No FIN/CF mutation
```

SOLID-CF01 STATUS = **PASS**

NEXT = CF-01C Funding Source Analytics

---

# CF-01C — Funding Source Analytics

Status: **PASS — SERVICE/DOMAIN ONLY**

Captured on `2026-12-02`.

## Implemented

Added service-level funding analytics derived exclusively from:

```text
Transaction
TransactionItem
AccountMovement
Account.kind
Account.subtype
```

No persisted funding-source field was added.

## Canonical DEV proof

```text
Total Expense: 4,600,000
CASH_DEBIT_FUNDED: 1,500,000
CREDIT_CARD_FUNDED: 2,600,000
PAYLATER_FUNDED: 500,000
OTHER_DEBT_FUNDED: 0
UNKNOWN: 0
MIXED_FUNDING: classification only
Credit-funded amount: 3,100,000
Credit-funded percent: 67.39%
Funding components sum: 4,600,000
```

Mixed Asset+CC transaction:

```text
Expense total: 1,000,000
Cash/Debit: 400,000
Credit Card: 600,000
Mixed classification: yes
No extra monetary mixed bucket
```

Per-transaction proof:

```text
Bank Expense: CASH_DEBIT_FUNDED
Visa Expense: CREDIT_CARD_FUNDED
PayLater Expense: PAYLATER_FUNDED
Visa repayment: excluded
Loan disbursement: excluded
Principal repayment: excluded
Interest: CASH_DEBIT_FUNDED
Asset transfer: excluded
```

## Regression

```text
Python compile: PASS
npm run build:css: PASS
Focused funding/transaction/KPI tests: 70 passed / 0 failed
Full pytest: 206 passed / 0 failed
```

UI freeze:

```text
app/templates/dashboard.html unchanged
app/templates/base.html unchanged
assets/css/input.css unchanged
app/static/app.css unchanged
```

Canonical DEV and Production remained unchanged for CF-01C.

CHECKPOINT A:

```text
CF-01C STATUS = PASS
```

---

# FP-01 — Financial Position Service

Status: **PASS — SERVICE/DOMAIN ONLY**

Captured on `2026-12-02`.

## Implemented

Added `get_financial_position(as_of=...)`.

It derives all balances from:

```text
account.opening_balance
+ qualifying AccountMovement.balance_delta
through Transaction.tx_date <= as_of
```

It returns:

```text
as_of
available_balance
tracked_assets
tracked_liabilities
tracked_net_worth
asset_accounts
liability_accounts
```

No UI, CSS, cache, schema, or persisted position column was added.

## Canonical DEV position

At `2026-12-31`:

```text
Available Balance: 26,300,000
Tracked Assets: 30,300,000
Tracked Liabilities: 10,900,000
Tracked Net Worth: 19,400,000
```

Assets:

```text
FIN-DEV Main Bank: 25,300,000
FIN-DEV Cash: 1,000,000
FIN-DEV Savings: 4,000,000
```

Liabilities:

```text
FIN-DEV Visa: 1,600,000
FIN-DEV PayLater: 300,000
FIN-DEV Personal Loan: 9,000,000
```

## Historical invariants

```text
CC purchase: Assets unchanged, Liability increased, Net Worth decreased
CC repayment: Assets decreased, Liability decreased, Net Worth unchanged
Loan disbursement: Assets and Liability increased equally
Principal repayment: Assets and Liability decreased equally
Interest: Assets decreased, principal unchanged, Net Worth decreased
PayLater purchase: Liability increased, Net Worth decreased
PayLater repayment: Assets and Liability decreased equally
Asset transfer: Tracked Assets and Net Worth unchanged
Future-dated movements: excluded
Negative unexplained liability: explicit service error
```

## Regression

```text
Focused FP/FIN/CF/KPI tests: 74 passed / 0 failed
Full pytest: 214 passed / 0 failed
```

UI freeze remains unchanged:

```text
app/templates/dashboard.html
app/templates/base.html
assets/css/input.css
app/static/app.css
```

Production and canonical DEV remained unchanged during FP-01.

CHECKPOINT FP:

```text
FP-01 STATUS = PASS
```

---

# SOLID-FIN02 — Final Functional Revalidation

Status: **PASS**

Captured on `2026-12-02`.

## Source

```text
Python compile: PASS
npm run build:css: PASS
Full pytest: 214 passed / 0 failed
```

## UI freeze

All four UI freeze hashes remained unchanged.

## Canonical DEV

```text
pocket-ledger-dev enabled/active
:8012 health 200
DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
app foreign_keys: 1
```

## Functional revalidation

```text
CF-01B Calendar/Pay-Cycle and 3/6/12 buckets: PASS
CF-01C Funding components = Expense: PASS
FP-01 Tracked Net Worth = Tracked Assets - Tracked Liabilities: PASS
G01-G06 historical accounting: PASS
No NaN/Infinity
No funding double count
No unexplained negative liability
No UI change
```

## Production

```text
G06 image:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Healthy
Restart count: 0
Backend/LAN: 200
No mutation or restart
```

---

# FIN-CF RELEASE CANDIDATE READINESS

FIN_CF_RELEASE_CANDIDATE = READY
SOURCE FREEZE = ACTIVE

The next gate is:

```text
FIN-CF-I
```

It must:

- direct-build exactly one combined FIN+CF candidate
- verify source/UI freeze
- capture current Production by SQLite backup
- run offline against isolated DB
- reconcile G01-G06, funding, pay/calendar flow, and position
- require isolated zero-delta
- stop before promotion

---

# FIN-DQ-01 — Negative Liability Forensic Reconciliation

Status: **PASS — FORENSIC DIAGNOSIS CONCLUSIVE AS DATA/FIXTURE CONDITION**

Captured read-only on `2026-12-02`.

## Safety baseline

Production container:

```text
Container: pocket-ledger-pocket-ledger-1
Image: sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Health: healthy
Restart count: 0
```

Production database:

```text
SHA-256: a20659fa6f5e9b24497204d6410de8a27282cb9f01159bd93436beadeeeeab11
Alembic: 436635b7f223
integrity_check: ok
foreign_key_check: []
Transactions: 11
TransactionItems: 12
AccountMovements: 14
Latest Transaction ID: 30
Latest Item ID: 34
Latest Movement ID: 41
/health: 200
```

Canonical Development remained unchanged:

```text
DB SHA-256: e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Service/health: enabled / active / 200
```

The Canonical DB hash captured above was rechecked read-only as
`e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962`.
No database or service mutation occurred.

## CC BCA account identity

```text
ID: 5
Name: CC BCA
Kind: LIABILITY
Subtype: CREDIT_CARD
Opening balance: Rp0
Opening date: 2026-11-18
Active: yes
Reserved: no
```

## Complete CC BCA movement ledger

The account has exactly one movement:

```text
Opening Rp0
+ movement 28 / transaction 18 / 2026-11-27 / TRANSFER /
  role DESTINATION / delta -Rp844,477
= current -Rp844,477
```

Balance immediately before movement 28: `Rp0`.
Movement 28 delta: `-Rp844,477`.
Balance immediately after movement 28: `-Rp844,477`.
Current balance: `-Rp844,477`.

## TX18 forensic evidence

Transaction ID 18:

```text
ID: 18
Type: TRANSFER
Date: 2026-11-27
Counterparty: (empty)
Description: Bayar Belanja Farmer Market
Budget period: (none)
TransactionItems: 0
TransactionItem amount sum: 0
AccountMovements: 2
AccountMovement sum: 0
```

All AccountMovements for TX18:

```text
Movement 27: account 2 / BCA / ASSET/BANK /
role SOURCE / balance_delta -844477

Movement 28: account 5 / CC BCA / LIABILITY/CREDIT_CARD /
role DESTINATION / balance_delta -844477
```

There is no TransactionItem that identifies an expense or credit-card purchase.

## Counterpart account

TX18 counterpart:

```text
Name: BCA
Kind: ASSET
Subtype: BANK
Opening balance: Rp0
Opening date: 2026-11-18
Current balance: Rp14,995,250
```

Objectively, TX18 is an ASSET -> LIABILITY transfer shape. Under the stored
contract, the source Asset decreases and the destination Liability decreases.

## Neighboring history

Available neighboring records inspected:

```text
TX16 2026-11-26 EXPENSE:
  items Rp57,260 + Rp70,000
  BCA movement -Rp127,260

TX18 2026-11-27 TRANSFER:
  no items
  BCA -Rp844,477
  CC BCA liability -Rp844,477
  description "Bayar Belanja Farmer Market"

TX20 2026-11-28 EXPENSE:
  items Rp32,500 + Rp30,900 + Rp135,000
  BCA movement -Rp198,400

TX28 2026-12-02 INCOME:
  item Freelance Rp5,000,000
  BCA movement +Rp5,000,000

TX29 2026-12-02 TRANSFER:
  no items
  BCA -Rp100,000
  Kas Fisik +Rp100,000

TX30 2026-12-02 EXPENSE:
  items Rp3,000 + Rp22,000
  Kas Fisik -Rp25,000
```

TX26 and TX27 do not exist in the live/isolated database. TX18 has no preceding
CC BCA purchase or liability movement and cannot be reconciled to a historical
liability outstanding amount.

## Legacy semantics evidence

The implementation and runbook consistently establish:

```text
Liability opening balance: nonnegative
Liability positive balance: amount owed
Liability positive movement: increase outstanding
Liability negative movement: repayment
Repayment: amount cannot exceed outstanding
No sign-flipping migration
```

The generic transfer service also subtracts from a Liability destination.
Historical tests treat Asset -> Liability transfer as debt repayment.
No evidence establishes negative liabilities as an alternate owed-sign convention.

TX18 is therefore **not evidence of legacy negative-owed sign semantics**. It is
an over-outstanding repayment/reduction: a negative liability movement against
opening balance zero, with no preceding credit-card purchase.

## Economic classification

Primary classification: **DATA_FIXTURE_ARTIFACT**

The stored evidence strongly indicates a transfer fixture/legacy entry that
reduced a credit-card liability below zero rather than a genuine recorded
credit-card purchase or credit-balance contract.

Alternative classification retained but not primary:

```text
LEGITIMATE_CREDIT_BALANCE: unsupported by existing positive-outstanding contract
LEGACY_SIGN_SEMANTICS: disproved by source and tests
INCORRECT_MOVEMENT_MAPPING: adjacent evidence, but fixture provenance is stronger
INSUFFICIENT_EVIDENCE: stored text alone cannot prove user intent
```

## Net-worth impact

Actual TX18 movements:

```text
Asset delta: -Rp844,477
Liability delta: -Rp844,477
TransactionItem Expense delta: Rp0
Net Worth under positive-owed contract:
asset -844477 minus liability -844477 = unchanged
```

This would be a repayment-like net-worth invariant, but it is invalid only
because the outstanding liability before TX18 is Rp0.

Plausible credit-card expense interpretation:

```text
Asset delta should be 0
Liability delta should be +Rp844,477
Expense should be +Rp844,477
Actual stored movements/items contradict all three.
```

Plausible repayment interpretation:

```text
Asset delta -Rp844,477
Liability delta -Rp844,477
Expense delta 0
This shape matches the movements, but overpayment is outside the contracted policy.
```

## Remediation decision

Recommended path: **PATH C — DATA CORRECTION**

Evidence suggests a fixture/legacy entry with no supporting liability purchase.
A separate explicitly approved repair transaction or data correction is required.
It must preserve historical before/after evidence and must never DELETE TX18.

No repair is authorized or executed by FIN-DQ-01.

The existing positive-liability guard must remain unchanged.

## Release impact

FIN-CF release: **NO**

FIN_CF_RELEASE_BLOCKED = YES

---

# FIN-DQ-02 — Negative Liability Controlled Remediation Proof

Status: **HOLD — CORRECTION_DOMAIN_REQUIRED**

Captured read-only on `2026-12-02`.

## Fresh safety baseline

```text
Production container: pocket-ledger-pocket-ledger-1
Production image:
sha256:94d01bba32ecfa69a2fcb1962cef2c71d052a8a20748cefa124ee6c9053bbb7a
Health: healthy
Restart count: 0
Production /health: 200

Production DB SHA-256:
f356e537588af2af74bae2077b831cf075846e9858dfb1b9e7b3f0dbac7ed889
Alembic: 436635b7f223
integrity_check: ok
foreign_key_check: []

Accounts: 7
Transactions: 11
TransactionItems: 12
AccountMovements: 14
Categories: 18
BudgetPeriods: 2
SavingsGoals: 3
Latest Transaction ID: 30
Latest Item ID: 34
Latest Movement ID: 41

Canonical DEV DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Canonical DEV /health: 200
```

No live database write or service restart occurred.

## Isolated baseline

Unique isolated SQLite backup:

```text
/tmp/pocket_ledger_fin_dq02_20261202T163105Z.db
```

The copy was created using `sqlite3.Connection.backup()`, not file copy.

```text
Alembic: 436635b7f223
integrity_check: ok
foreign_key_check: []
Accounts: 7
Transactions: 11
TransactionItems: 12
AccountMovements: 14
Categories: 18
BudgetPeriods: 2
SavingsGoals: 3
Latest IDs: 30 / 34 / 41
CC BCA: Rp0 opening + Rp-844477 movements = -Rp844477
```

The isolated copy logically matches the fresh Production baseline.

## Correction-domain decision

Current domain support was inspected read-only.

```text
Transaction types: EXPENSE, INCOME, TRANSFER
Movement roles: SOURCE, DESTINATION
Correction/audit/provenance tables: none
LIABILITY_BALANCE_CORRECTION workflow/service: none
```

The existing schema has no explicit correction type, no correction reason,
no related historical transaction/movement provenance, and no audit
correction record.

The existing `TRANSFER` model cannot represent this repair safely:

- it would be economically interpretable as a transfer,
- it would have to use a new Transaction and possibly an artificial movement,
- it has no first-class reason/evidence fields,
- it would violate the requirement that correction not become Transfer,
  Income, Expense, or funding.

Therefore no isolated mutation was applied.

## Provenance and AUD-01 dependency

AUD-01 remains OPEN. A future correction domain would need at least:

```text
created_at
correction reason
target account
correction amount
related transaction
related movement
evidence/classification provenance
source/request provenance
```

No correction implementation or schema change was authorized.

## Frozen evidence state

Before correction, in the isolated copy:

```text
CC BCA: -Rp844477
TX18 unchanged
Movement 28 unchanged
Income delta: not applied
Expense delta: not applied
BCA correction delta: not applied
PRE-REPAIR POSITION: INVALID
POST-REPAIR POSITION: NOT_PROVEN
```

No G01-G06, FIN/CF, or pytest remediation proof was run because the required
correction domain was absent and the gate stopped before mutation.

## Hold impact

```text
FIN-DQ-02 STATUS = HOLD — CORRECTION_DOMAIN_REQUIRED
FIN-CF-I HOLD preserved
FIN_CF_RELEASE_BLOCKED = YES
NEXT = separate AUD-01/correction-domain design, not automatic remediation
```

---

# FIN-DQ-03 Strict Recovery and FIN-CF Release Batch

Captured `2026-12-02`.

## FIN-DQ-03A — Minimal correction domain

Status: **PASS**

The source now includes one explicit `BALANCE_CORRECTION` transaction semantic,
one `CORRECTION` movement role, and a `balance_corrections` provenance record.

The provenance record stores:

```text
transaction ID
target account ID
amount
reason
effective date
related transaction ID
related movement ID
classification
evidence
```

The atomic service rejects:

```text
zero amount
missing/invalid target
missing related transaction
missing/mismatched related movement
negative liability after correction
missing reason or classification
```

Correction is excluded from Income, Expense, Funding, and pay-cycle liability
change analytics. It remains included in Account balance and Financial Position.

UI hashes remained:

```text
967b26c192d6efde313f5179f9db22d02c6af34dc45e60c20d25ade9ef038d07
45bcad52b429826878043c4dd36b192934942c8c6fb36da68059871de93b0b43
da8220b77c97663200f050c8dd54a1fcd94bedc577186406a4a547677220fc70
93414220948317617c388b4c8be6e3c2877095160a1ef458561a975bbb3d5fdb
```

Correction tests and KPI tests passed. Full regression:

```text
218 passed / 0 failed
```

## Migration

Status: **PASS**

```text
FIN-DQ-03-MIGRATION = REQUIRED
Revision before: 436635b7f223
Revision after: 7f4d2a1c9e60
```

The single additive revision creates `balance_corrections` with foreign-key
provenance, an amount check, and indexes. A fresh isolated copy proved:

```text
upgrade: PASS
downgrade with no corrections: PASS
upgrade restored: PASS
integrity: ok
foreign_key_check: []
TX18 unchanged
Movement 28 unchanged
CC BCA remained -844477 before repair
```

Downgrade with correction rows is deliberately rejected and requires the
preserved pre-migration backup.

## FIN-DQ-03B — Isolated repair

Status: **PASS — ISOLATED REPAIR PROVEN**

Fresh isolated copy:

```text
/tmp/pocket_ledger_fin_dq03b_20261202T164220Z.db
Revision: 7f4d2a1c9e60
```

Correction:

```text
Target: CC BCA
Before: -Rp844477
Correction: +Rp844477
After: Rp0
```

Preservation proof:

```text
TX18 unchanged: YES
Movement 28 unchanged: YES
```

Economic delta:

```text
Income: 0
Expense: 0
BCA: 0
Available Balance: 0
Tracked Assets: 0
```

Post-repair position:

```text
Available Balance: Rp15,070,250
Tracked Assets: Rp16,070,250
Tracked Liabilities: Rp118,770,000
Tracked Net Worth: -Rp102,699,750
Negative unexplained liabilities: none
```

Isolated funding stayed reconciled:

```text
Total Expense: Rp1,586,060
Cash/Debit: Rp1,586,060
Credit Card: Rp0
PayLater: Rp0
Other Debt: Rp0
Unknown: Rp0
```

Calendar 3/6/12 and PAY_CYCLE/fallback validation passed.
Full isolated integrity:

```text
integrity: ok
foreign_key_check: []
218 passed / 0 failed
```

## FIN-DQ-03C — Production repair

Status: **PASS**

Pre-repair backup:

```text
production-data/pocket_ledger_pre_dq03c_20261202T164402Z.db
SHA-256: e7a161fddf3e7e0f944f74acb9aa183e66d0fe2e95b8efbc1bc2d5f0e5d942e7
```

The verified backup SHA in the live evidence was:
`e7a161fddf3e7e0f944f74acb9aa183e66d0fe2e95b8efbc1bc2d5f0e5d942e7`.

Production after exact live correction:

```text
Revision: 7f4d2a1c9e60
CC BCA: Rp0
BCA movement delta from correction: 0
TX18 unchanged: YES
Movement 28 unchanged: YES
Income unchanged
Expense unchanged
Available Balance unchanged
Tracked Assets unchanged
No unexplained negative liability
integrity: ok
foreign_key_check: []
```

The final Production DB SHA-256 is:

```text
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
```

## FIN-CF-I — Repaired isolated candidate

Status: **PASS**

Fresh candidate:

```text
pocket-ledger-pocket-ledger:fin-cf-20261202T164700Z
sha256:f5b15b298c07b9d03886b80d47a28b313e6206bd855496885578c8198faa34fa
Network: none
Ports: none
Snapshot DB read-only
CC BCA: Rp0
```

Routes `/health`, `/`, `/settings`, `/transactions`,
`/transactions/new`, and `/budgeting` returned `200`.

The isolated snapshot hash remained unchanged:

```text
c1cbd1fab53a5e2c9e0545041f243486a72536a4904d66a2d760c50339f9c445
```

## FIN-CF-P/V — Production cutover

Status: **PASS**

Compose is pinned to the exact candidate. App-only cutover:

```text
Exact candidate: fin-cf-20261202T164700Z
Image: sha256:f5b15b298c07b9d03886b80d47a28b313e6206bd855496885578c8198faa34fa
Health: healthy
Backend/LAN: 200
Revision: 7f4d2a1c9e60
integrity: ok
foreign_key_check: []
Pre/post DB SHA unchanged
```

No DB restore or Caddy/firewall change occurred.

## SOLID-FIN-PROD

Status: **PASS**

```text
Production image:
pocket-ledger-pocket-ledger:fin-cf-20261202T164700Z
Health: healthy
Restart count: 0
Revision: 7f4d2a1c9e60
CC BCA: Rp0
No unexplained negative Liability
Canonical DEV unchanged
Canonical DEV SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Canonical DEV health: 200
Full regression: 218 passed / 0 failed
```

## Final release state

```text
FIN+CF RELEASE = RELEASED / KNOWN-GOOD
Transaction input: REOPENED
SOURCE FREEZE = ACTIVE
```
Preserved hold:

```text
FIN-CF-I STATUS = HOLD — NEGATIVE LIABILITY IN ISOLATED SNAPSHOT
```

---

# MAINTENANCE RELEASE — Expense Row / Settings Delete / Production Cutover

Captured on `2026-12-03`.

## CAT-TX-01

Status: **PASS**

Root causes:

```text
ADD_ROW_MARKUP_DRIFT
ADD_ROW_JS_BINDING
DUPLICATE_DOM_ID risk in row-level Manage subcategories markup
```

Existing behavior was preserved; dynamic row markup was aligned with the
canonical initial row and dynamic rows now receive `data-expense-item`.

Files changed:

```text
app/templates/transaction_form.html
tests/test_web.py
```

Browser acceptance:

```text
Active expense rows: 3
Subcategory controls: 3
Manage subcategories links/buttons: 1
Each row: Category | Subcategory (optional) | Notes | Amount | Delete
Layout parity: PASS
```

Expense hierarchy in the canonical DEV database currently contains only the
three synthetic root categories; no `Core Living` or `Transportation`
categories or children were present, and no synthetic data was added.

Regression:

```text
Compile: PASS
npm run build:css: PASS
Focused expense web tests: 6 passed / 0 failed
Full pytest: 219 passed / 0 failed
```

## SET-DELETE-01

Status: **PASS**

No implementation change was required. Existing POST delete routes and service
guards cover Account, Parent Category, and Subcategory deletion.

```text
Account: reject when ledger movements or savings goals reference it
Category/Subcategory: reject when transaction items, budget limits, children,
or child allocations reference it
Invalid ID: SettingsValidationError
Repeat Delete: object absent / validation rejection
Financial history: preserved
```

Browser inventory found delete forms for exposed Settings Accounts and
Categories. No DELETE requests or synthetic/Production deletion were executed.

Regression:

```text
Focused delete/settings/lifecycle tests: 7 passed / 0 failed
Full pytest: 219 passed / 0 failed
```

## MAINT-SOLID

Status: **PASS**

```text
Compile: PASS
CSS build: PASS
Full pytest: 219 passed / 0 failed
DEV routes /health / /transactions/new /settings /budgeting: 200
DEV and Production SQLite integrity: ok
DEV and Production foreign_key_check: empty
```

## MAINT-I

Status: **PASS**

Immutable candidate:

```text
pocket-ledger-pocket-ledger:maint-20261203T0620Z
Image ID: sha256:58c4d240e5487ba26626e8335b46c4eeee112f31fc2a1c5843d9a12f314eef5c
Network: none
Ports: none
Expected revision: 7f4d2a1c9e60
```

Snapshot:

```text
Source SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
Snapshot SHA-256:
c1cbd1fab53a5e2c9e0545041f243486a72536a4904d66a2d760c50339f9c445
integrity: ok
foreign_key_check: []
```

Isolated routes:

```text
/health 200
/ 200
/settings 200
/transactions 200
/transactions/new 200
/budgeting 200
```

## MAINT-P/V

Status: **PASS**

The app-only cutover pinned Compose to the exact MAINT-I candidate and recreated
only the Pocket Ledger service. No database migration or restore occurred.

```text
Image: pocket-ledger-pocket-ledger:maint-20261203T0620Z
Health: healthy
Restart count: 0
Revision: 7f4d2a1c9e60
integrity: ok
foreign_key_check: []
/health / /transactions /transactions/new /settings /budgeting: 200
```

Pre/post business data remained unchanged:

```text
DB SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
Transactions: 12
TransactionItems: 12
AccountMovements: 15
Accounts: 7
Categories: 18
```

## SOLID-MAINT-PROD

Status: **PASS**

```text
Production exact maintenance image: PASS
Production healthy: PASS
Backend/LAN routes: PASS
Full pytest: 219 passed / 0 failed
DEV routes: 200
Production browser: 3 rows / 3 subcategory controls / 1 Manage link
DEV browser: 3 rows / 3 subcategory controls / 1 Manage link
No financial transaction submitted
No Production delete executed
No accounting semantic change
No financial-history cascade
No unrelated dashboard redesign
```

## Final maintenance release state

```text
MAINTENANCE RELEASE = RELEASED / KNOWN-GOOD
Production image:
pocket-ledger-pocket-ledger:maint-20261203T0620Z
Revision: 7f4d2a1c9e60
Health: healthy
Regression total: 219 passed / 0 failed
Transaction input: REOPENED
```

---

# UIX-01 — Frontend Foundation

Captured on `2026-12-03`.

## UIX-01A — Baseline revalidation

Status: **PASS**

Production remains unchanged:

```text
Image: pocket-ledger-pocket-ledger:maint-20261203T0620Z
Health: healthy
Restart count: 0
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: empty
DB SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
```

Canonical DEV:

```text
:8012 health: 200
DB SHA-256:
e5cc3696024f60f392556b93789bfed27907abc5d39fad8860bae05ca5a57962
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: empty
```

Regression:

```text
Full pytest: 219 passed / 0 failed
```

Frontend inventory:

```text
Jinja templates: app/templates/
Base/navigation layout: base.html
Page templates: dashboard, transaction form, history, budgeting, settings
Server partial: app/templates/partials/impact.html
JavaScript: app/static/app.js
Tailwind/CSS: assets/css/input.css, app/static/app.css
Page CSS: transactions.css, budgeting.css, history.css
Vendored HTMX: app/static/vendor/htmx.min.js
Vendored Alpine: app/static/vendor/alpine.min.js
```

Repeated UI patterns include:

```text
surface/card containers
form-section and form-section-title
field labels/controls
primary/secondary/danger buttons
icon delete controls
status/preview/empty-state panels
table and settings rows
```

No UI edits or Production mutation occurred before this gate passed.

## UIX-01B — Architecture contract

Status: **PASS**

Selected architecture:

```text
Jinja = authoritative server-rendered HTML/components
HTMX = progressive server interactions and partial replacement
Alpine = small local browser presentation state only
Tailwind = build-time design-system/layout styling
Vanilla JavaScript = existing progressive behavior during adoption
Python services = authoritative financial truth
```

Financial values and formulas remain in Python. No JavaScript calculates Net
Worth, Asset/Liability balances, Funding classification, Budget Actual,
Surplus, or Pay-Cycle results.

Dependency strategy:

```text
Tailwind 4.3.5 = build-time npm dependency
HTMX 2.0.11 = pinned npm dependency, vendored minified asset
Alpine 3.14.9 = pinned npm dependency, vendored minified asset
Font assets = local vendored WOFF2 files
Network runtime dependency = none
Build mechanism = npm run build
```

The Docker image serves static assets locally; browser scripts do not require a
CDN.

## UIX-01C — Design primitives

Status: **PASS**

Foundation primitives and conventions are identified for:

```text
PageHeader, SectionHeader, Card, MetricCard
FormField, Select, MoneyInput
PrimaryButton, SecondaryButton, DangerButton
StatusBadge, InlineAlert, EmptyState
ConfirmDialog, Table/Row, Loading state
```

Semantic states were added as named CSS conventions:

```text
positive
expense
negative
warning
info
neutral
```

States use text/status context as well as color; visible focus uses a
high-contrast outline.

## UIX-01D — Expense Entry PoC

Status: **PASS**

Created one canonical Jinja partial:

```text
app/templates/partials/expense_entry_row.html
```

The initial Expense row and `<template>` clone both include this partial.
The partial uses wrapped label/control associations, row-local
`data-expense-item` behavior, and one canonical field structure:

```text
Category
Subcategory (optional)
Notes
Amount
Delete
```

Browser acceptance:

```text
Active expense rows: 3
Category controls: 3
Subcategory controls: 3
Manage subcategories actions: 1
No financial submission occurred
No CAT-TX behavior change in Parent/Child filtering or row addition
```

Responsive acceptance:

```text
390px: no horizontal overflow
768px: no horizontal overflow
1024px: no horizontal overflow
1440px: no horizontal overflow
Dashboard, Settings, Budgeting, History, and Add Transaction loaded
```

Accessibility foundation:

```text
Expense controls are semantically associated by wrapped labels
Buttons have meaningful names
Delete controls have ARIA labels
Visible keyboard focus: PASS
Status text remains separate from color
No color-only state implementation
```

Regression:

```text
Compile: PASS
npm run build: PASS
Focused UI/web tests: 3 passed / 0 failed
Full pytest: 219 passed / 0 failed
```

Production safety:

```text
No Production build
No Compose change
No Production restart
No migration
No transaction
No delete action
Current image remains:
pocket-ledger-pocket-ledger:maint-20261203T0620Z
Health: healthy
Restart count: 0
```

## Final UIX-01 state

```text
UIX-01 STATUS = PASS
HTMX: 2.0.11 vendored locally
Alpine: 3.14.9 vendored locally
Tailwind: 4.3.5 build-time
PoC: canonical Expense Entry Jinja partial
CAT-TX-01: no regression
SET-DELETE-01: no migration or behavior change
NEXT: UIX-02 = Transactions migration
UIX-02 NOT STARTED
```

---

# UIX-02 — Transactions

Captured on `2026-12-03`.

Status: **PASS**

## Transaction inventory

Existing web routes and service contracts:

```text
Expense: GET /transactions/new, POST /transactions, create_expense
Income: POST /transactions, create_income/create_income_batch
Transfer: POST /transactions, create_transfer/create_transfer_batch
Liability repayment: UIX web mode -> create_liability_repayment
Liability disbursement: UIX web mode -> create_liability_disbursement
Impact preview: POST /transactions/preview
Cycle context: GET /transactions/cycle-context
```

The browser remains interaction-only. Python services retain totals,
balance reconciliation, active-account validation, and liability validation.

## Components

Created/reused canonical Jinja partials:

```text
app/templates/partials/expense_entry_row.html
app/templates/partials/_payment_row.html
```

Both initial and dynamically cloned Expense rows share
`expense_entry_row.html`. Initial and dynamically cloned Payment rows share
`_payment_row.html`.

The Transaction form now also exposes UI modes for:

```text
Expense
Income
Transfer
Liability repayment
Loan proceeds (liability disbursement)
```

HTMX remains active for impact preview and server error partials. Alpine is
present locally for future local presentation state; no financial formula was
added to Alpine or JavaScript.

## Browser acceptance

```text
Expense rows: 3
Category controls: 3
Subcategory controls: 3
Notes controls: 3
Amount controls: 3
Remove controls: 3
Payment rows: 2
Manage subcategories actions: 1
Parent switch: row-local behavior preserved
Remove/re-add middle Expense row: PASS
Remove/re-add payment row: PASS
Liability repayment mode: visible
Loan proceeds mode: visible
```

Responsive matrix:

```text
390x844: no horizontal overflow
768x1024: no horizontal overflow
1024x768: no horizontal overflow
1440x900: no horizontal overflow
```

Accessibility:

```text
Expense and Payment controls use wrapped label associations
Mode buttons are keyboard-operable
Remove/Delete controls have ARIA names
Visible focus remains present
Server validation errors use role=alert/status text
```

## Synthetic functional coverage

Synthetic TestClient coverage verifies:

```text
Expense submission
Expense with Child
3-row submission
multiple payment rows
split payments
Income
Asset Transfer
Liability repayment
Loan proceeds
No TransactionItem for liability repayment/disbursement
Liability repayment/disbursement remain Transfer transactions
```

Accounting semantics remain:

```text
CC repayment != Expense
Loan proceeds != Income
Principal repayment != Expense
Interest = Expense
Funding components = Expense
Asset Transfer != Income/Expense
```

UIX-02 STATUS = **PASS**

---

# UIX-03 — Settings

Captured on `2026-12-03`.

Status: **PASS**

## Settings changes

Added:

```text
Category hierarchy section
Native confirmation dialog for Account/Category deletion
Server-authoritative delete POST flow
Stable meaningful Delete button names
Responsive stacked batch Account form below laptop/tablet widths
Asset-cache key bump for responsive CSS
```

SET-DELETE-01 remains in force:

```text
Unreferenced synthetic Account/Category: browser-created and browser-deleted
Referenced Category: browser delete returned 422
Server error: Category is referenced; deactivate it instead of deleting it
Transactions/TransactionItems/AccountMovements: no cascade delete
```

Browser synthetic evidence:

```text
UIX02-Synthetic Account: created and deleted
UIX02-Synthetic Category: created and deleted
FIN-DEV Groceries: referenced-delete rejection preserved
```

Responsive matrix:

```text
390x844: no horizontal overflow
768x1024: no horizontal overflow
1024x768: no horizontal overflow
1440x900: no horizontal overflow
```

Accessibility:

```text
Dialog is labeled and keyboard native
Cancel is keyboard-operable
Danger action has meaningful name
Visible focus remains present
Referenced-delete feedback is text, not color-only
```

UIX-03 STATUS = **PASS**

---

# SOLID-UIX-01

Captured on `2026-12-03`.

Status: **PASS**

Source:

```text
Python compile: PASS
npm run build: PASS
Focused UIX tests: PASS
Full pytest: 221 passed / 0 failed
```

Canonical DEV:

```text
:8012 /health: 200
:8012 /: 200
:8012 /transactions: 200
:8012 /transactions/new: 200
:8012 /settings: 200
:8012 /budgeting: 200
Revision: 436635b7f223
integrity_check: ok
foreign_key_check: []
```

UIX source hashes were captured for templates, JS, vendored HTMX/Alpine,
CSS, transaction/settings tests, and web tests.

Production:

```text
Exact maintenance image:
pocket-ledger-pocket-ledger:maint-20261203T0620Z
Health: healthy
Restart count: 0
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
DB SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
No Production build
No Production restart
No Compose change
No migration
No Production transaction
No Production delete
```

Browser workflows:

```text
/transactions/new: 3 Expense rows / 3 Subcategories / 1 Manage action
Payment rows: independent add/remove/re-add
Settings: hierarchy, confirmation dialog, synthetic create/delete
Referenced delete: server rejection visible
No transaction UI horizontal overflow at 390/768/1024/1440
No Settings horizontal overflow at 390/768/1024/1440
```

Accounting:

```text
Liability repayment no TransactionItems
Liability disbursement no Income
CC/PayLater funding remains movement-based
Tracked Net Worth formula remains Python-side
No browser authoritative financial formulas
No accounting semantic change
No financial-history cascade
No SPA rewrite
No runtime CDN dependency
```

Final gate:

```text
SOLID-UIX-01 STATUS = PASS
UIX_RELEASE_CANDIDATE = READY
NEXT = UIX-I
UIX-I NOT STARTED
```

---

# UIX-REFINE-01 — Tailwind/Component Refactor

Status: **PASS**

```text
R0 baseline: PASS
R1 foundation: PASS
R2 Dashboard split: PASS
R3 Add Transaction split: PASS
R4 History split/Dialog: PASS
R5 Budgeting split: PASS
R6 Settings split: PASS
R7 cleanup: PASS
SOLID-REFINE: PASS
UI_REFACTOR_DEV_KNOWN_GOOD: YES
Source revision: Git unavailable
Per-step source tracking: runbook-only
Dependencies:
- react-router-dom
- lucide-react
No backend file change
No Jinja template change
No Production mutation
```

R7 resolved evidence:

```text
index.css line count: 434
Legacy prefix grep: none
window.confirm/alert/prompt grep: none
Record<string, unknown> grep: none
as any grep: none
inline <svg> grep: none
Hardcoded hex grep in source: none
Frontend test count: 19
Backend pytest: 257
Lint: 0 failures / existing React hook warnings
Live routes: all React/Jinja routes 200
DB integrity: ok
Foreign key: empty
Production unchanged
```

Final boundary:

```text
Do not start G07.
```

---

# UIX-FW-01 — React/TypeScript Frontend Foundation

Captured on `2026-12-05`.

## Phase 0

Status: **PASS**

```text
DEV owner: systemd / pocket-ledger-dev.service / :8012
DEV health: 200
Exactly one DEV listener
DEV revision: c84a1f2d3b4e
DEV integrity: ok
DEV FK violations: []
Production image: backend-20261205T1032Z
Production revision: c84a1f2d3b4e
Production health: 200
Node: v26.13.0
npm: 11.20.0
Baseline full pytest: 246 passed / 0 failed
```

## UIX-FW-01A — API/documentation audit

Status: **PASS**

Current `/api/v1` route count: 29.

Coverage areas:

```text
Health, Accounts, Categories, Transactions, Liabilities,
Budgets, Goals, Analytics, Valuations, Audit
```

`/docs` and `/openapi.json` remain the technical API contract.
A dedicated API specification document is not present.
Documentation gap: YES.

Known API partial gaps:

```text
Dashboard: partial; dashboard-specific composition may still remain Web-only
Budgeting writes: Web routes are richer than versioned read/write coverage
Transaction detail/edit: edit and delete preview exist, but broader Web parity
should be validated screen-by-screen
```

## UIX-FW-01B — Architecture contract

Status: **PASS**

Locked frontend architecture:

```text
React + TypeScript
Vite
Tailwind CSS
/api/v1 typed API client
FastAPI/Python services authoritative
Existing Jinja/HTMX/Alpine UI remains fallback
No Redux
No CDN dependency
No frontend financial calculations
No direct SQLite access
```

## UIX-FW-01C — React foundation

Status: **PASS**

Created:

```text
frontend/
frontend/src/app/AppShell.tsx
frontend/src/api/client.ts
frontend/src/types/api.ts
frontend/src/test/setup.ts
Vite strict TypeScript configuration
Tailwind integration
normalized API error client
shell loading/error/API-health states
```

Validation:

```text
Typecheck: PASS
Vitest: 4 passed / 0 failed
Oxlint: PASS
Vite production build: PASS
Bundled JS: generated
Bundled CSS: generated
```

## UIX-FW-01D — Application shell

Status: **PASS**

The React shell provides:

```text
Expanded/collapsed/overlay sidebar
Active route navigation
Toggle 40px practical target
Keyboard Escape close for mobile drawer
Tooltip/title behavior for collapsed labels
Main content frame
Loading/API-health state
Error state
Existing Jinja routes remain links outside the React migration
```

The built shell is mounted at `/ui-shell/` in FastAPI when `frontend/dist`
exists. TestClient confirmed:

```text
/ui-shell/ 200
root element present
```

Vite isolated HTTP shell and API proxy checks passed.
The remote integrated browser could not reach the isolated Vite port,
so desktop/mobile screenshots and live visual acceptance were not captured.
No UIX-FW-01D PASS is claimed.

Canonical DEV integration was implemented with a static React mount at
`/ui-shell/`, asset delivery, and SPA fallback behavior. Live browser evidence
confirmed rendering and API `ok` at 1440x900, 768x1024, 390x844, and
320x568 with no horizontal overflow. Focused integration tests passed 7/7
and the full regression suite passed 253/253.

## UIX-SB-01

Status: **PASS**

Implemented in the React shell:

```text
Expanded rail
Collapsed 68px desktop rail
Mobile overlay behavior
PL logo
Icon-only collapsed navigation
Active route
Keyboard Escape close
Focus return

Live acceptance:

```text
Expanded desktop rail: 248px
Collapsed desktop rail: 68px
Desktop expanded/collapsed/expanded: PASS
aria-expanded / aria-label changes: PASS
Visible keyboard focus: PASS
Collapsed tooltip title: PASS
390px drawer open/Escape/close/focus return: PASS
320px drawer open/Escape/close/focus return: PASS
390px and 320px horizontal overflow: 0
```
```

## SOLID-UIX-FW01

Status: **PASS**

Backend:

```text
Full pytest: 253 passed / 0 failed
Compile: PASS
DEV health: 200
DEV systemd owner: active, single :8012 listener PID 795021
DEV /ui-shell/: 200
Production health: 200
Production image unchanged
Production image: pocket-ledger-pocket-ledger:backend-20261205T1032Z
Production DB SHA unchanged
Production DB SHA: c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7
No database mutation caused by frontend work
No production rebuild/restart
No UIX-SB-01 deployment to Production
```

Frontend:

```text
Typecheck: PASS
Tests: 4 passed / 0 failed
Lint: PASS
Build: PASS
No external CDN dependency
No financial formulas in React
Jinja routes remain available
TXDEL implementation remains unchanged
```

Final gate:

```text
SOLID-UIX-FW01 STATUS = PASS
NEXT:
UIX-FW-01 foundation and sidebar are complete
Do not start History, INT-TG-01, or another feature automatically
```

---

# UIX-HIS-01 — REACT HISTORY MIGRATION

Captured on `2026-12-05`.

## PHASE 0 — BASELINE

Status: **PASS**

```text
DEV: systemd / pocket-ledger-dev.service / :8012 / HTTP 200
DEV /ui-shell/: HTTP 200
DEV DB SHA: c56801eb8f588f914680ca4b6789f10e6cc18875d04c11105e2d59a5f15f1db8
Alembic: c84a1f2d3b4e (head)
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Frontend typecheck: PASS
Frontend tests: 4 passed
Frontend build: PASS
Full pytest: 253 passed
Production DB SHA: c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7
Production image: pocket-ledger-pocket-ledger:backend-20261205T1032Z
Production runtime unchanged
```

## UIX-HIS-01A — HISTORY API PARITY

Status: **PASS**

```text
Jinja History capabilities mapped
OpenAPI transaction routes: detail/list/edit/delete/delete-preview
API gaps documented:
- date sorting
- search
- account/category/classification filters
- server pagination metadata
```

## UIX-HIS-01B — INFORMATION ARCHITECTURE

Status: **PASS**

```text
React route: /ui-shell/history
Jinja /transactions remains fallback
Server-backed search/filter/sort/pagination
Detail drawer with TXDEL preview/delete integration
No React financial formula or balance calculation
```

## UIX-HIS-01C/01D/01E/01F/01G

Status: **01C PASS / 01D PASS / 01E HOLD / 01F-01G NOT STARTED**

```text
Frontend implementation and build: PASS
Frontend tests: 7 passed
Backend focused/API tests: PASS
Full pytest: 254 passed
Live canonical DEV API/UI: PASS
10 History rows: PASS
Date grouping: PASS
Search/type/reset/sort: PASS
Expense filter: 5 rows
Income filter: 0 matching rows (empty-state behavior)
1440/768/390/320: PASS
320px horizontal overflow: 0
Drawer Escape close/focus return: PASS
No Jinja transaction edit route/workflow exists
UIX-HIS-01E Edit fallback: HOLD
UIX-HIS-01F/01G remain unstarted due HOLD
No Production mutation
SOLID-UIX-HIS01: HOLD
```

---

## HIS-EDIT-01A — DOMAIN CONTRACT

Status: **PASS**

```text
Existing edit service/API is present for:
- EXPENSE
- INCOME
- TRANSFER
- liability repayment/disbursement transfer modes

BalanceCorrection protection: PASS
- correction transaction rejected
- referenced transaction rejected
- correction relationship locked

Atomicity: PASS
- service edits run in SQLAlchemy session transactions
- item/movement reconstruction is service-owned

Stale update protection: HOLD
- resolved with persisted-state SHA-256 edit token
- API GET/detail and edit response expose authoritative token
- service rechecks token inside the edit transaction
- stale writes return 409 STALE_TRANSACTION with zero mutation/audit

Audit/provenance: HOLD
- resolved for ordinary TRANSFER with before/after transaction and real movement topology payload
- stale/failed edits emit no success audit
- EXPENSE/INCOME/liability edit services remain service/audit backed

Decision:
HIS-EDIT-01A = PASS
HIS-EDIT-01B = PASS
HIS-EDIT-01C = HOLD — canonical DEV reload blocked by systemd authentication
UIX-HIS-01E final PASS = STOP
UIX-HIS-01F/01G/SOLID = STOP
```

The React detail drawer now contains a semantically disabled
"Edit transaction" action with tooltip/help text
"Edit transaction is being validated". It cannot navigate or mutate.
Frontend validation: 8/8 tests; typecheck/build PASS.

---

## HIS-EDIT-01B — ATOMIC SERVICE/API

Status: **PASS**

```text
Persisted-state edit token: PASS
Fresh/stale edit tests: PASS
Stale no mutation/no success audit: PASS
Transfer before/after AuditEvent payload: PASS
BalanceCorrection linked edit rejection: PASS
Atomic expense edit/rollback: PASS
Full pytest: 256 passed
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Canonical DEV reload: HOLD — interactive systemd authentication required
React edit UI remains disabled
Production unchanged
```

---

## HIS-EDIT-01C — REACT EDIT EXPERIENCE

Status: **PASS**

```text
Canonical DEV reload: PASS
New History API edit_token contract: PASS
React edit mode: PASS
Expense Cancel: zero mutation
Expense Save: authoritative refresh PASS
Transfer Save: movement topology refresh PASS
Stale edit: HTTP 409 STALE_TRANSACTION / zero mutation
BalanceCorrection-linked edit: HTTP 422 / human-readable conflict
Enabled Edit control: PASS
Keyboard/focus and 44px action target: PASS
1440x900: PASS
768x1024: PASS
390x844: PASS
320x568: PASS
No actual horizontal overflow at 320px
```

## SOLID-HIS-EDIT-01

Status: **PASS**

```text
Frontend typecheck: PASS
Frontend tests: 8 passed
Frontend build: PASS
Full pytest: 256 passed
Focused stale/audit/correction tests: PASS
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Orphan TransactionItems: 0
Orphan AccountMovements: 0
Dangling BalanceCorrection references: 0
DEV systemd sole owner: PASS
Production DB SHA unchanged
Production image/runtime unchanged
UIX-HIS-01E: PASS
UIX-HIS-01F: NOT STARTED
UIX-HIS-01G: NOT STARTED
SOLID-UIX-HIS01: NOT STARTED
```

---

## UIX-HIS-VIS-01 — MINOR HISTORY DETAIL DRAWER POLISH

Status: **PASS**

```text
Desktop drawer width: 420px
Mobile drawer width: 375px at 390px; 305px at 320px
Sticky visible close control: PASS
Compact detail rows: PASS
AccountMovement role/delta display: PASS
Semantic transaction type badges: PASS
Disabled Edit transaction control: PASS
Permanent implementation helper text removed: PASS
Tooltip: Available after transaction edit validation
Danger zone separated: PASS
History row type indicators and amount alignment: PASS
1440x900: PASS
768x1024: PASS
390x844: PASS
320x568: PASS
Horizontal overflow: none
Frontend typecheck: PASS
Frontend tests: 8/8 PASS
Frontend build: PASS
Canonical /health: 200
Canonical /ui-shell/: 200
Canonical History API: 200
Backend files changed unexpectedly: NO
Production changed: NO
HIS-EDIT-01A: PASS
UIX-HIS-01F/01G and SOLID-UIX-HIS01 completed below
```

---

# HISTORY FINAL BATCH

## UIX-HIS-01F — React TXDEL

Status: **PASS**

```text
Normal Cancel: PASS, no mutation
Normal Confirm: PASS, transaction removed
Linked preview: PASS
Correction-only: PASS
Correction-only original transaction remains
Delete both: PASS
Delete both original and correction removed
Stale linked delete: HTTP 409, zero mutation
Missing delete preview: HTTP 404
Linked preview sends correction/movement expectation IDs
Full pytest: 256 passed
```

## UIX-HIS-01G — Final responsive/visual acceptance

Status: **PASS**

```text
1440x900: PASS
768x1024: PASS
390x844: PASS
320x568: PASS
Mobile cards, drawer, edit/delete actions: PASS
No actual horizontal overflow
Filter, search, sort, reset, pagination: PASS
Escape/focus and visible focus: PASS
```

## SOLID-UIX-HIS01

Status: **PASS**

```text
Frontend typecheck: PASS
Frontend tests: 9 passed
Frontend build: PASS
Full pytest: 256 passed
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Orphan TransactionItems: 0
Orphan AccountMovements: 0
Dangling BalanceCorrection references: 0
DEV systemd sole owner on :8012: PASS
Jinja coexistence: PASS
Production DB SHA unchanged
Production image/runtime unchanged
React History parity: YES
React History DEV known-good: YES
No route cutover or Production deployment
```

---

# HISTORY UX CLEANUP — UIX-HIS-02 / UIX-HIS-03

## UIX-HIS-02 — Mobile Filter Compact

Status: **PASS**

```text
Desktop filter layout: preserved
Tablet filter layout: PASS
Mobile search: exposed outside sheet
Mobile Filters trigger: PASS
Active filter count: PASS
Removable active chips: PASS
Clear all: PASS
Sheet open/Escape/close/focus return: PASS
Combined filters: Expense + Account PASS
Mobile first-row position 390px: 297.5px
Mobile first-row position 320px: 331.5px
Frontend tests: 10 passed
```

## UIX-HIS-03 — Horizontal Overflow Investigation

Status: **PASS — no real overflow**

```text
1440x900: inner 1440, doc 1425, body 1425, no overflow
768x1024: inner 768, doc 753, body 753, no overflow
390x844: inner 390, doc 375, body 375, no overflow
320x568: inner 320, client 305, doc 320, body 320
320px difference classification: vertical scrollbar width
No real horizontal overflow found
No page-level overflow clipping applied
```

## SOLID-UIX-HIS02

Status: **PASS**

```text
Frontend typecheck: PASS
Frontend tests: 10 passed
Frontend build: PASS
Full pytest: 257 passed
DEV health/routes: PASS
Integrity check: ok
Foreign key check: empty
Production unchanged
Jinja coexistence: PASS
No backend source change
No route cutover
```

---

# ADD-ADV — ADVANCED ADD TRANSACTION CLOSURE

## Scope ledger

```text
ADD-ADV-00: PASS
UIX-ADD-03A: PASS
UIX-ADD-03B: PASS
UIX-ADD-03C: PASS
UIX-ADD-03D: PASS
UIX-ADD-04: NOT_SUPPORTED_BY_DOMAIN
UIX-ADD-05: NOT_SUPPORTED_BY_DOMAIN
UIX-ADD-ADV-VIS: PASS
SOLID-ADD-ADV: PASS
Deviation from locked contract: NONE
```

## Evidence

```text
Dynamic arbitrary Expense item rows: PASS
Dynamic arbitrary payment account rows: PASS
Sole-item/payment removal guard: PASS
Running item/payment/difference totals: PASS
3-item/3-payment atomic transaction ID 29: PASS
Items: 3
Movements: 3
Underfunded batch: HTTP 422, no success
1440/768/390/320: PASS
Frontend tests: 17 passed
Full pytest: 257 passed
Integrity: ok
FK: empty
Orphan items/movements: 0
Production unchanged
```

## Explicit unsupported scope

```text
UIX-ADD-04: one Income Transaction has exactly one destination movement.
Income batch creates separate Transactions per destination row.
No safe atomic multi-destination Income contract exists.

UIX-ADD-05: create_transaction_batch and create_transfer enforce one
source and one destination per Transfer Transaction.
No supported one-to-many, many-to-one, or many-to-many topology exists.
```

---

# UIX-05 — REACT DASHBOARD PERIOD CONTRACT

Status: **PASS**

```text
React route: /ui-shell/dashboard
Global period: This Pay Cycle / This Month / Last Month / Custom Range
Resolved pay-cycle period from backend budget current: 01–31 Dec 2026
Financial Position: point-in-time, backend as_of
Cash Flow: backend cash-flow payload
Funding: backend start/end range payload
Expense classification: backend start/end range payload
Savings goals: current state
Custom empty range: stale period values cleared
Responsive 1440/768/390/320: PASS
320px Dashboard KPI overflow: fixed to one-column mobile layout
Frontend tests: 16 passed
Frontend typecheck/build: PASS
Full pytest: 257 passed
Integrity: ok
Foreign key: empty
Production unchanged
No route cutover
```

---

# PRE-G07-CLOSURE-SOLID

Status: **PASS**

## Scope ledger

```text
DASH-ACC-01: PASS
DASH-GOAL-01: PASS
DASH-INS-01: PASS
UIX-TYPE-01: PASS
ADD-FINAL-01: PASS
LEGACY-MAP-01: PASS
PARITY-CLOSE-01: PASS
GF01-GF04: REMAINS OPEN / NOT AUTHORIZED
ATM-01..ATM-05: REMAINS OPEN / NOT IMPLEMENTED
HK03/HK04: REMAINS OPEN / NOT AUTHORIZED
H04-01C: React responsive closure PASS
H04-TYPOGRAPHY: PASS through global React sans-serif/financial numeral contract
H03: PASS
H02: PASS
G07: NOT STARTED
Deviation from locked contract: NONE
```

## Closure evidence

```text
React Dashboard account carousel: 6 live backend accounts
React Dashboard savings goal carousel: 1 live backend goal
Backend KPI insight: credit funded percent with selected-period context
Global typography: ui-sans-serif/system stack, no external font
Add Transaction: Expense/Income/Transfer/dynamic items/payments PASS
Income multi-destination: NOT_SUPPORTED_BY_DOMAIN
Transfer multi-leg: NOT_SUPPORTED_BY_DOMAIN
1440/768/390/320: PASS
768px Dashboard overflow root fixed with width:100%
320px Dashboard: no real page horizontal overflow
Frontend: 17 tests passed
Backend: 257 tests passed
Integrity: ok
Foreign key: empty
Production unchanged
Jinja fallback routes healthy
No G07 implementation or route cutover
```

---

# UIX-04 — REACT BUDGETING & GOALS

## Gate status

```text
UIX-04A: PASS
UIX-04B: PASS
UIX-04C: PASS
UIX-04D: PASS
UIX-04E: PASS
UIX-04F: PASS
UIX-04G: PASS
SOLID-UIX04: PASS
```

## Evidence

```text
React route: /ui-shell/budgeting
Jinja fallback: /budgeting
Current period: 01 Dec 2026 – 31 Dec 2026
Backend category actual/remaining values displayed
Savings goals read from authoritative API
1440/768/390/320 responsive PASS
320px difference is vertical scrollbar width
Frontend tests: 15 passed
Frontend typecheck/build: PASS
Full pytest: 257 passed
DEV integrity: ok
Foreign key check: empty
Production unchanged
No route cutover
```

---

# UIX-SET-01 — REACT SETTINGS MIGRATION

## Gate status

```text
UIX-SET-01A: PASS
UIX-SET-01B: PASS
UIX-SET-01C: PASS
UIX-SET-01D: PASS
UIX-SET-01E: PASS
UIX-SET-01F: PASS
UIX-SET-01G: PASS
SOLID-UIX-SET01: PASS
```

## Evidence

```text
React route: /ui-shell/settings
Jinja fallback: /settings
Accounts: live create, active toggle, delete protection
Categories: live create, active toggle, classification
Synthetic Account cleanup: PASS
Synthetic Category cleanup: PASS
Referenced Account delete: 409 / protected
Referenced Category delete: 409 / deactivate required
Responsive 1440/768/390/320: PASS
320px difference classified as vertical scrollbar width
Frontend tests: 14 passed
Frontend typecheck/build: PASS
Full pytest: 257 passed
DEV integrity: ok
Foreign key check: empty
Production unchanged
No route cutover
```

---

# UIX-ADD-01 — REACT ADD TRANSACTION

## Gate status

```text
UIX-ADD-01A: PASS
UIX-ADD-01B: PASS
UIX-ADD-01C: PASS
UIX-ADD-01D: PASS
UIX-ADD-01E: PASS
UIX-ADD-01F: PASS
UIX-ADD-01G: PASS
SOLID-UIX-ADD01: PASS
REACT_ADD_TRANSACTION_DEV_KNOWN_GOOD: YES
```

## Evidence

```text
React route: /ui-shell/add-transaction
Existing Jinja fallback: /transactions/new
Expense live synthetic IDs:
- 25, 12345, FIN-DEV Cash -12345
Income live synthetic ID 26:
- FIN-DEV Main Bank +22222
Transfer live synthetic ID 27:
- Main Bank -33333
- Savings +33333
Advanced batch live synthetic ID 28:
- two Expense items
- Cash -10000
- Visa +5000
Frontend tests: 13 passed
Frontend typecheck/build: PASS
Full pytest: 257 passed
Database integrity: ok
Foreign key check: empty
Orphan TransactionItems: 0
Orphan AccountMovements: 0
Production unchanged
No route cutover
```

---

# HIS-AUD-01 — TRANSACTION ACTIVITY & PROVENANCE TIMELINE

## Preflight

Status: **PASS**

```text
DEV systemd: active/running
DEV MainPID/listener: 832222
NRestarts: 0
/health: 200
/ui-shell/: 200
/api/v1/transactions/history: 200
DEV DB SHA: bad403fed9df2e3e25cff5118cdecab39a412ef657cd692a3b573f3b
Alembic: c84a1f2d3b4e
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Frontend: 9/9 tests, typecheck/build PASS
Backend: 257/256 PASS
Production unchanged
```

## HIS-AUD-01A — Persistence + Provenance Assessment

Status: **PASS**

```text
Transactions have no created_at/updated_at persistence
AuditEvent.created_at is the authoritative event timestamp
AuditEvent has operation, source, actor, entity IDs, relation IDs, reason, payload
Created/edit/correction/delete event coverage identified
Existing payloads are sufficient for Transfer before/after topology
Creation payload enrichment and structured Activity DTO selected
No schema migration required
No Transaction timestamp was fabricated
```

## HIS-AUD-01B — Activity Domain Contract

Status: **PASS**

```text
TRANSACTION_CREATED
TRANSACTION_EDITED
BALANCE_ADJUSTMENT_RECORDED
TRANSACTION_DELETED
CORRECTION_REMOVED
TRANSACTION_AND_CORRECTION_DELETED
Typed changed-fields contract uses actual persisted before/after data
Actual AccountMovement role/account/delta topology remains authoritative
```

## HIS-AUD-01C — Backend + API

Status: **PASS**

```text
Typed GET /api/v1/transactions/{transaction_id}/activity: implemented
Missing transaction returns 404
Created/edit/correction payload enrichment: implemented
Frontend 9/9 PASS
Focused activity tests: PASS
Full pytest: 257 passed
Canonical DEV reload: blocked by interactive systemd authentication
Manual reload evidence: MainPID 865843 / :8012 / activity route live 200
Live Activity payload: PASS
No synthetic activity acceptance claim
SOLID-HIS-AUD-01: HOLD
```

## HIS-AUD-01E — Synthetic Live Acceptance

Status: **PASS**

```text
Synthetic Expense create/edit Activity: PASS
Synthetic Transfer create/edit movement topology: PASS
Synthetic Balance adjustment reason/account/amount: PASS
Stale Edit: HTTP 409, no success Activity
Stale TXDEL: HTTP 409, no success Activity
PRAGMA integrity_check: ok
PRAGMA foreign_key_check: empty
Orphan TransactionItems: 0
Orphan AccountMovements: 0
Dangling BalanceCorrection relations: 0
Activity produced no financial delta
```

## SOLID-HIS-AUD-01

Status: **PASS**

```text
Frontend typecheck: PASS
Frontend tests: 9 passed
Frontend build: PASS
Full pytest: 257 passed
DEV /health: 200
DEV /ui-shell/: 200
DEV History API: 200
DEV Activity API: 200
Jinja routes coexistence: PASS
Production DB SHA unchanged
Production image/runtime unchanged
TRANSACTION_ACTIVITY_TIMELINE_DEV_KNOWN_GOOD = YES
No Production deployment or route cutover
```

## HIS-AUD-01D — React Activity Timeline

Status: **PASS**

```text
Drawer Activity section live
Timestamp/title/summary rendering PASS
Actual changed-field before/after rendering PASS
Transfer AccountMovement topology rendering PASS
Balance adjustment amount/account/reason rendering PASS
1440/768/390/320 responsive PASS
Drawer Escape/focus and Edit/Danger Zone regression PASS
HIS-AUD-01E: PASS
SOLID-HIS-AUD-01: PASS
```

---

# BACKEND PRODUCTION RELEASE — TXDEL / API-FIRST

Captured on `2026-12-05`.

## PREFLIGHT

Status: **PASS**

```text
DEV owner: systemd / pocket-ledger-dev.service / :8012
DEV health: 200
Production owner: Docker Compose / pocket-ledger / :8002
Old Production image:
pocket-ledger-pocket-ledger:uix-20261203T0710Z
Old Production image ID:
sha256:6e23ce4a897279af19e51422ab9ac59692716ac2216d7c09e04a1946b5617cd7
Pre-release Production SHA:
22e4d49c2a9492081fbdfaf53d3432549ac9358e853af6f37982879e8e54b3eb
Pre-release revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
Disk: sufficient
Source revision tracking: unavailable (no Git metadata)
```

The Production correction relationship remained:

```text
BalanceCorrection #1
correction transaction #31
referenced transaction #18
related movement #28
account #5 CC BCA
amount 844477
evidence FIN-DQ-01
```

## BACKEND-I

Status: **PASS**

Fresh backup:

```text
/tmp/pocket-ledger-backend-i/pocket_ledger_backend_i_20261205T1024Z_pre.db
SHA-256: 746855e25c073a7d65dc1bb666394a7acdb1f84b5886ba254642347a08b66fe7
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
```

Immutable recovery copy and disposable migration copy both represented the
same logical baseline.

Migration path:

```text
7f4d2a1c9e60 -> c84a1f2d3b4e
```

The migration is additive and adds:

```text
accounts.is_emergency_eligible
categories.expense_classification
asset_valuations
audit_events
```

Migrated copy validation:

```text
Revision: c84a1f2d3b4e
integrity_check: ok
foreign_key_check: []
Transactions: 11
TransactionItems: 11
AccountMovements: 13
BalanceCorrections: 1
Accounts: 8
Categories: 18
AuditEvents: 0
AssetValuations: 0
```

Before/after account balances and movement sums were identical.

TXDEL child-copy compatibility:

```text
CORRECTION_ONLY: rejected safely on this relationship
reason: deletion would create a negative liability balance
BOTH: PASS
transaction 18 and 31 removed
owned movements/items removed
account 5 reconciled
REFERENCED_ONLY: rejected
integrity/FK clean after each independent copy
```

Isolated candidate:

```text
Tag: backend-20261205T1024Z
Image ID: sha256:4a4ec4e34aa13811b859e819d953cae9c98495db99f4fdded63edfb673040cd8
Network: none
Published ports: none
Health: 200
/docs: 200
/openapi.json: 200
TXDEL preview transaction 18:
LINKED
correction transaction 31
related movement 28
affected account 5 CC BCA
allowed modes CORRECTION_ONLY / BOTH
```

## BACKEND-P/V

Status: **PASS**

Final pre-promotion backup:

```text
/tmp/pocket-ledger-backend-pv/FINAL_PRE_PROMOTION_20261205T1030Z.db
SHA-256: 746855e25c073a7d65dc1bb666394a7acdb1f84b5886ba254642347a08b66fe7
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
```

Rollback image:

```text
pocket-ledger-pocket-ledger:uix-20261203T0710Z
sha256:6e23ce4a897279af19e51422ab9ac59692716ac2216d7c09e04a1946b5617cd7
```

Final candidate:

```text
pocket-ledger-pocket-ledger:backend-20261205T1032Z
Image ID: sha256:4a4ec4e34aa13811b859e819d953cae9c98495db99f4fdded63edfb673040cd8
```

PV05 isolated validation used the final backup and reached revision
`c84a1f2d3b4e` with integrity and FK clean.

Live migration:

```text
7f4d2a1c9e60 -> c84a1f2d3b4e
integrity_check: ok
foreign_key_check: []
row counts preserved
account balances unchanged
```

Controlled app-only Docker cutover completed. Production transaction input was
not used for smoke testing, and no destructive TXDEL action was confirmed.

## SOLID-BACKEND-PROD

Status: **PASS**

Final Production:

```text
Image: pocket-ledger-pocket-ledger:backend-20261205T1032Z
Image ID: sha256:4a4ec4e34aa13811b859e819d953cae9c98495db99f4fdded63edfb673040cd8
Health: healthy
Restart count: 0
Revision: c84a1f2d3b4e
integrity_check: ok
foreign_key_check: []
```

Final Production DB SHA:

```text
cbb95cd1daae2d2bdd87c4ec093cd3a5e425ba7bd005a9704cae5698f013eb42
```

Final DB counts:

```text
Transactions: 11
TransactionItems: 11
AccountMovements: 13
BalanceCorrections: 1
Accounts: 8
Categories: 18
AuditEvents: 0
AssetValuations: 0
```

Before/after account balances were identical.
Orphan and dangling relationship counts were zero.

Routes:

```text
/health 200
/ 200
/transactions 200
/transactions/new 200
/settings 200
/budgeting 200
/docs 200
/openapi.json 200
```

TXDEL live Production preview:

```text
Transaction 18 linked
correction transaction 31
related movement 28
CC BCA account
correction amount 844477
allowed correction-only / both
REFERENCED_ONLY not offered
cancel/preview performed no mutation
```

Regression:

```text
Compile: PASS
npm run build: PASS
Full pytest: 246 passed / 0 failed
0 skipped
0 xfailed
```

Log review found no material traceback, migration failure, foreign-key error,
restart loop, or port conflict.

## Final release lock

```text
BACKEND_PRODUCTION_KNOWN_GOOD = YES
BACKEND_FUNCTIONAL_RELEASE = RELEASED
TXDEL_PRODUCTION_RELEASE = RELEASED
Rollback backup retained
Rollback image retained
Candidate image retained
Production transaction input reopened
```

---

# TXDEL — Controlled Linked Transaction Deletion

Captured on `2026-12-05`.

## PRE-BATCH

Status: **PASS**

Canonical DEV runtime is owned by `pocket-ledger-dev.service` on port 8012.
One listener was present and health was 200.

Pre-batch canonical DEV:

```text
SHA-256:
4ed183de1ce9e2ff1e7eed323328ed4cd26c15e14deca3a908df155f25fc189e
Revision: c84a1f2d3b4e
integrity_check: ok
foreign_key_check: []
Transactions: 10
TransactionItems: 5
AccountMovements: 16
BalanceCorrections: 0
AuditEvents: 0
```

A recovery backup was created and validated:

```text
/tmp/pocket-ledger-txdel-backups/pocket_ledger_txdel_pre_20261205T0703Z.db
integrity_check: ok
foreign_key_check: []
Revision: c84a1f2d3b4e
Logical row counts match pre-batch baseline
```

Production remained unchanged.

## TXDEL-01A and TXDEL-01A.1

Status: **PASS**

Production drift was traced to confirmed transaction delete requests.
Container logs showed 303 deletes for transactions 32, 20, 36, 34, 13, 33,
and 37, plus 422 protected attempts for transactions 18 and 31.

BalanceCorrection #1 remains:

```text
Correction transaction: 31
Referenced transaction: 18
Related movement: 28
Affected account: CC BCA (#5)
Amount: 844477
Effective date: 2026-11-27
Classification: DATA_FIXTURE_ARTIFACT
Evidence: FIN-DQ-01
```

## TXDEL-01B — Delete-domain contract

Status: **PASS**

Locked modes:

```text
NORMAL
CORRECTION_ONLY
BOTH
REFERENCED_ONLY = REJECTED
```

Referenced-only deletion is rejected because deleting the live original
transaction/movement would leave the correction without a valid financial
reference.

Every mutation is one SQLAlchemy transaction. The service rechecks the
dependency graph and verifies affected account balances. Liabilities cannot
be left negative by a delete operation.

## TXDEL-01C — DEV implementation

Status: **PASS**

Added:

```text
Typed deletion modes
Dependency preview
Stale dependency validation
Atomic NORMAL/CORRECTION_ONLY/BOTH service orchestration
Correction/Both audit payload
Web preview/delete routes
Versioned API preview/delete routes
```

Key files:

```text
app/services/transactions.py
app/web.py
app/api/v1.py
app/api/schemas.py
app/templates/history.html
app/static/app.js
app/static/history.css
tests/test_transactions.py
tests/test_api.py
tests/test_web.py
app/templates/base.html
```

No migration was introduced.

Automated TXDEL focused evidence:

```text
Service/API/Web focused: PASS
Normal delete: PASS
Correction-only: PASS
Referenced-only rejection: PASS
Both: PASS
Stale dependency: PASS
Missing transaction: PASS
Injected rollback: PASS
Audit exactly once: PASS
```

## TXDEL-01D — Live UX

Status: **PASS**

Live canonical DEV validation used synthetic transactions/corrections.

Normal delete:

```text
Cancel produced zero mutation
Confirmed delete restored the affected account balance
```

Correction-only:

```text
Referenced transaction remained
Referenced movement remained
Correction transaction/movement/row removed
Affected account reconciled
One TRANSACTION_DELETE audit event
```

Delete-both:

```text
Original transaction and items removed
Original movements removed
Correction transaction and correction movement removed
BalanceCorrection row removed
One TRANSACTION_DELETE audit event
integrity_check: ok
foreign_key_check: []
```

Stale dependency:

```text
Old preview received HTTP 409
Dialog displayed a meaningful conflict
No partial mutation
No success AuditEvent
```

Missing transaction:

```text
Preview returned deterministic 404
Delete returned deterministic 404
No mutation
```

Modal and icon:

```text
1440x900 centered: PASS
768x1024 centered: PASS
390x844 centered: PASS
320x568 centered: PASS
No horizontal overflow
36px square trash hit area
Hover/focus destructive state
Escape closes and restores delete-trigger focus
Linked actions are accessible and keyboard usable
```

## SOLID-TXDEL-01

Status: **PASS**

Runtime:

```text
systemd pocket-ledger-dev.service enabled
systemd pocket-ledger-dev.service active
PID 716957
NRestarts 0
Exactly one listener on 0.0.0.0:8012
Health: 200
All canonical routes checked: 200
```

Regression:

```text
Full pytest: 246 passed / 0 failed
0 skipped
0 xfailed
No migration introduced
```

Final canonical DEV state after restoring pre-batch backup:

```text
Logical transactions: 10
Logical TransactionItems: 5
Logical AccountMovements: 16
BalanceCorrections: 0
AuditEvents: 0
integrity_check: ok
foreign_key_check: []
Orphan TransactionItems: 0
Orphan AccountMovements: 0
Dangling BalanceCorrection transaction: 0
Dangling related transaction: 0
Dangling related movement: 0
```

Production non-mutation:

```text
DB SHA-256 unchanged:
22e4d49c2a9492081fbdfaf53d3432549ac9358e853af6f37982879e8e54b3eb
Image: pocket-ledger-pocket-ledger:uix-20261203T0710Z
ImageID: sha256:6e23ce4a897279af19e51422ab9ac59692716ac2216d7c09e04a1946b5617cd7
RestartCount: 0
Health: healthy
No Production delete/transaction/migration/restart
```

Final gate:

```text
SOLID-TXDEL-01 STATUS = PASS
NEXT AUTHORIZED GATE = NONE in this batch
BACKEND-I not started
UIX-SB-01 not started
No Production deployment work started
```

---

# MASTER BATCH v2 — API-FIRST / FUNCTIONAL MATURITY

Captured on `2026-12-03`.

## R0 — Current source/runtime baseline

Status: **PASS**

```text
DEV_RUNTIME_OWNER = SYSTEMD
Unit: pocket-ledger-dev
Enabled: yes
Active: yes
MainPID: 454451
No foreground uvicorn owns :8012
DEV /health: 200
Production image: pocket-ledger-pocket-ledger:uix-20261203T0710Z
Production revision: 7f4d2a1c9e60
Production health: healthy
Production restart count: 0
DEV revision: 436635b7f223 before master migration
DEV revision: c84a1f2d3b4e after FIN migration
Baseline/MASTER full pytest: 234 passed / 0 failed
OpenAPI: 200
No Production mutation
```

DEV/Production integrity:

```text
DEV integrity_check: ok
DEV foreign_key_check: []
Production integrity_check: ok
Production foreign_key_check: []
```

## APIX-01 through APIX-05

Status: **PASS**

The existing API foundation was revalidated and versioned under `/api/v1`.

Implemented contract areas include:

```text
Health
Accounts
Categories
Transactions
Liabilities
Budgets
Goals
Analytics
Audit
```

Core endpoint groups:

```text
GET /api/v1/accounts
GET /api/v1/categories
GET /api/v1/transactions
POST /api/v1/transactions/expenses
POST /api/v1/transactions/income
POST /api/v1/transactions/transfers
POST /api/v1/liabilities/repayments
POST /api/v1/liabilities/disbursements
GET /api/v1/budgets/{period_id}
GET /api/v1/savings-goals
GET /api/v1/analytics/financial-position
GET /api/v1/analytics/cash-flow
GET /api/v1/analytics/funding
```

APIX routes remain transport/schema orchestration over Python services.
No raw financial SQL was moved into API routes.

OpenAPI result:

```text
OpenAPI version: 3.1.0
/docs: 200
/openapi.json: 200
/api/v1 route count: 28
```

## SOLID-APIX

Status: **PASS**

```text
Compile: PASS
npm run build: PASS
Full pytest: 234 passed / 0 failed
All APIX and existing web contracts green
```

## H02 — Transaction Edit

Status: **PASS**

Preserved transaction identity and implemented atomic replacement for:

```text
Expense
Income
Transfer
Liability repayment
Liability disbursement
```

API contract:

```text
PATCH/PUT /api/v1/transactions/{id}
```

Invalid replacement remains atomic and does not change the valid ledger state.

## H03 — Batch Entry

Status: **PASS**

API contract:

```text
POST /api/v1/transactions/batch
```

The batch validates before commit and performs all-or-nothing writes.
A one-member invalid mixed batch leaves transaction count unchanged.

## FIN-04 — Essential / Lifestyle

Status: **PASS**

Migration:

```text
Revision: c84a1f2d3b4e
accounts.is_emergency_eligible
categories.expense_classification
asset_valuations
audit_events
```

Category classification values:

```text
ESSENTIAL
LIFESTYLE
FINANCIAL
OTHER
UNCLASSIFIED
```

Existing categories default safely to `UNCLASSIFIED`.
Parent classification is inherited when a child remains `UNCLASSIFIED`.
Explicit child classification is supported.

API:

```text
PATCH /api/v1/categories/{id}/expense-classification
GET /api/v1/analytics/expense-classification
```

## FIN-03 — Emergency Fund

Status: **PASS**

Emergency asset eligibility is explicit per Account.

API:

```text
PATCH /api/v1/accounts/{id}/emergency-eligible
GET /api/v1/analytics/emergency-fund
```

Coverage is:

```text
Eligible Emergency Assets / Average Monthly Essential Expense
```

Zero essential expense is handled with `coverage_months = null`.

## FIN-02 — Asset Valuation

Status: **PASS**

Added explicit manual valuation records:

```text
POST /api/v1/valuations
GET /api/v1/valuations
```

Financial Position uses the latest valuation with:

```text
valuation_date <= as_of
```

Future valuations are excluded. Ledger-cash and valuation-based asset values
are not double-counted: a latest valuation replaces the ledger balance for
the same valued Asset account.

## AUD-01 — Provenance

Status: **PASS**

Append-only audit events support:

```text
Transaction creation
Transaction edit
H03 batch transaction
Transaction deletion
Balance correction creation
Liability creation
Asset valuation creation
```

Read-only API:

```text
GET /api/v1/audit-events
```

Before transaction deletion, audit events have `related_transaction_id`
detached so append-only history remains intact and the transaction delete
does not violate audit foreign keys.

No user identity is fabricated; actor is `UNKNOWN`.

## MASTER-SOLID

Status: **PASS**

```text
Compile: PASS
npm run build: PASS
Full pytest: 234 passed / 0 failed
DEV runtime owner: systemd
DEV unit: pocket-ledger-dev
DEV revision: c84a1f2d3b4e
DEV integrity_check: ok
DEV foreign_key_check: []
Production revision: 7f4d2a1c9e60
Production image: pocket-ledger-pocket-ledger:uix-20261203T0710Z
Production health: healthy
Production restart count: 0
Production integrity_check: ok
Production foreign_key_check: []
No Production mutation
No foreground uvicorn owns :8012
No skipped gate
No accounting formula moved to browser
```

Accounting invariants:

```text
CC repayment != Expense
Loan proceeds != Income
Principal repayment != Expense
Funding components = Expense
Tracked Net Worth = Tracked Assets - Tracked Liabilities
H02 edit preserves transaction identity
H03 batch rollback remains atomic
Audit events do not alter financial calculations
```

Final gate:

```text
BACKEND_FUNCTIONAL_RELEASE_CANDIDATE = READY
NEXT = BACKEND-I
Production deployment NOT started
```

---

# APIX-01 — API Foundation

Status: **PASS**

```text
Base contract: /api/v1
/api/v1/health: PASS
/docs: PASS
/openapi.json: PASS
Standard error shape: code/message/details plus legacy detail compatibility
OpenAPI tags: Health, Accounts, Categories, Transactions, Liabilities, Budgets, Goals, Analytics
Legacy /api routes preserved
No duplicated financial formula added
```

# APIX-02 — Accounts and Categories API

Status: **PASS**

```text
GET /api/v1/accounts
GET /api/v1/accounts/{id}
POST /api/v1/accounts
PATCH /api/v1/accounts/{id}/active
DELETE /api/v1/accounts/{id}
GET /api/v1/categories
GET /api/v1/categories/{id}
POST /api/v1/categories
PATCH /api/v1/categories/{id}/active
DELETE /api/v1/categories/{id}
kind, active, tx_type, parent_category_id filters
404 missing resource
409 referenced delete/deactivation conflict
```

# APIX-03 — Transactions and Liabilities API

Status: **PASS**

```text
GET /api/v1/transactions
GET /api/v1/transactions/{id}
POST /api/v1/transactions/expenses
POST /api/v1/transactions/income
POST /api/v1/transactions/transfers
POST /api/v1/liabilities/repayments
POST /api/v1/liabilities/disbursements
All write routes delegate to existing Python transaction services
Economic semantics preserved
```

# APIX-04 — Budgets and Savings Goals

Status: **PASS**

```text
GET /api/v1/budgets/current
GET /api/v1/budgets/{period}
GET /api/v1/savings-goals
GET /api/v1/savings-goals/{id}
Uses get_budget_health and list_savings_goals
Allocated != Actual remains distinct
```

# APIX-05 — Analytics API

Status: **PASS**

```text
GET /api/v1/analytics/financial-position
GET /api/v1/analytics/cash-flow
GET /api/v1/analytics/funding
Financial Position uses get_financial_position
Cash Flow uses get_pay_cycle_trend
Funding uses get_expense_funding_analytics
```

# SOLID-APIX

Status: **PASS**

```text
Full pytest: 230 passed / 0 failed
OpenAPI: /docs 200, /openapi.json 200
/api/v1 routes: 21
DEV integrity: ok
DEV FK check: []
Production integrity: ok
Production FK check: []
Production remains UIX image healthy
No Production mutation
No raw DB financial calculations in API modules
```

# H02 — Transaction Edit

Status: **PASS**

Implemented in-place replacement services for:

```text
Expense
Income
Transfer
Liability repayment
Liability disbursement
```

API:

```text
PUT/PATCH /api/v1/transactions/{id}
POST /api/v1/transactions/batch
```

Atomic invalid replacement test:

```text
Invalid edit returned 422
Transaction identity preserved
Items/Movements retained from valid state
No partial ledger mutation
```

# H03 — Batch Entry

Status: **PASS**

Batch operations:

```text
Expense
Income
Transfer
Liability repayment
Liability disbursement
```

Validation is completed before the batch commit. A mixed batch containing
an invalid transfer returned 422 and left the transaction count unchanged.

# FIN-04 — Essential / Lifestyle Classification

Status: **HOLD**

Reason:

```text
The master batch reached a schema-required functional phase.
Category-level classification, migration, historical inheritance, and API
contract have not been implemented. Continuing would require an explicit
model/migration design beyond the completed API and transaction gates.
```

No migration or financial classification change was applied.

# FIN-03

Status: **HOLD — FIN-04 prerequisite HOLD**

# FIN-02

Status: **HOLD — prior master gate incomplete**

# AUD-01

Status: **HOLD — prior master gate incomplete**

# MASTER-SOLID

Status: **HOLD — blocked by FIN-04**

No source phase after the HOLD was started.
No Production build, restart, migration, transaction, delete, or data mutation occurred.

---

# UIX-I — Immutable + Isolated UIX Candidate

Captured on `2026-12-03`.

Status: **PASS**

Source lock:

```text
Python compile: PASS
npm run build: PASS
Full pytest: 221 passed / 0 failed
HTMX: 2.0.11, locally vendored
Alpine: 3.14.9, locally vendored
Tailwind: 4.3.5, build-time
No runtime CDN dependency
```

Rendered base assets are local:

```text
/static/vendor/htmx.min.js
/static/vendor/alpine.min.js
/static/app.css
```

Immutable candidate:

```text
Tag: pocket-ledger-pocket-ledger:uix-20261203T0710Z
Image ID: sha256:6e23ce4a897279af19e51422ab9ac59692716ac2216d7c09e04a1946b5617cd7
Created: 2026-12-03T07:11:45.049707395+07:00
Size: 233160890 bytes
Differs from maintenance image maint-20261203T0620Z
```

Inside-image proof matched frozen source hashes for HTMX, Alpine, Expense
Entry partial, Payment Row partial, compact Expense grid CSS, and built CSS.
The candidate contains no embedded Production business database.

Production snapshot:

```text
DB SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
Transactions: 12
TransactionItems: 12
AccountMovements: 15
Accounts: 7
Categories: 18
BudgetPeriods: 2
BudgetCategoryLimits: 4
BudgetChildAllocations: 1
SavingsGoals: 3
Latest IDs: 31 / 34 / 42
```

Isolated offline candidate:

```text
Network: none
Published ports: none
Health: healthy
Restart count: 0
Revision: 7f4d2a1c9e60
app foreign_keys: 1
integrity_check: ok
foreign_key_check: []
Snapshot SHA-256:
c1cbd1fab53a5e2c9e0545041f243486a72536a4904d66a2d760c50339f9c445
```

Isolated routes and assets:

```text
/health 200
/ 200
/transactions 200
/transactions/new 200
/settings 200
/budgeting 200
/static/vendor/htmx.min.js 200
/static/vendor/alpine.min.js 200
/static/app.css 200
/static/transactions.css 200
```

Isolated UI contracts:

```text
Expense, Income, Transfer, Repayment, Loan Proceeds modes
Expense shared grid header
Manage subcategories action
Canonical Payment Row support
Settings Category hierarchy
Settings confirmation dialog
```

Isolated accounting:

```text
Tracked Assets: 16,070,250
Tracked Liabilities: 118,770,000
Tracked Net Worth: -102,699,750
Tracked NW = Assets - Liabilities: PASS
Funding components: 1,586,060
Tracked Expense: 1,586,060
Funding reconciliation: PASS
Calendar/Pay-Cycle function: PASS
CC BCA: 0 liability
```

Snapshot remained zero-delta after all checks:

```text
SHA-256 unchanged
counts unchanged
latest IDs unchanged: 31 / 34 / 42
```

Live safety:

```text
Production remained maintenance image until cutover
Production restart count: 0
Canonical DEV remained healthy
No live DB mutation
```

UIX-I STATUS = **PASS**

---

# UIX-P/V — Production Cutover

Captured on `2026-12-03`.

Status: **PASS**

P0 freeze:

```text
Transaction input: PAUSED
DB SHA-256:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
Latest IDs: 31 / 34 / 42
Maintenance image: maint-20261203T0620Z
Health: healthy
Restart count: 0
```

App-only cutover used the exact UIX-I candidate:

```text
pocket-ledger-pocket-ledger:uix-20261203T0710Z
docker compose up -d --no-build --force-recreate pocket-ledger
No migration
No DB restore
No Caddy change
No firewall change
No DEV restart
```

Runtime and database:

```text
Exact UIX image: PASS
Health: healthy
Restart count: 0
Backend/LAN: 200
Revision: 7f4d2a1c9e60
app foreign_keys: 1
integrity_check: ok
foreign_key_check: []
```

Post-cutover routes and assets:

```text
/ 200
/health 200
/transactions 200
/transactions/new 200
/settings 200
/budgeting 200
HTMX asset 200
Alpine asset 200
app.css 200
transactions.css 200
```

P0/post-cutover DB zero-delta:

```text
DB SHA-256 unchanged
Transactions: 12
TransactionItems: 12
AccountMovements: 15
Accounts: 7
Categories: 18
Latest IDs unchanged: 31 / 34 / 42
```

Production browser acceptance:

```text
Expense rows: 3
Category: 3
Subcategory: 3
Notes: 3
Amount: 3
Manage subcategories: 1
Remove middle/re-add: PASS
Expense mode: visible
Income mode: visible
Transfer mode: visible
Repayment mode: visible
Loan proceeds mode: visible
390 / 768 / 1024 / 1440: no horizontal overflow
Settings hierarchy visible
Settings delete confirmation opened
No Production delete confirmed
No financial transaction submitted
```

After acceptance:

```text
TRANSACTION INPUT = REOPENED
UIX PRODUCTION = KNOWN-GOOD
```

UIX-P/V STATUS = **PASS**

---

# SOLID-UIX-PROD

Captured on `2026-12-03`.

Status: **PASS**

Source and regression:

```text
Python compile: PASS
npm run build: PASS
Full pytest: 221 passed / 0 failed
```

Production:

```text
Exact UIX image:
pocket-ledger-pocket-ledger:uix-20261203T0710Z
Health: healthy
Restart count: 0
Backend/LAN: 200
Revision: 7f4d2a1c9e60
integrity_check: ok
foreign_key_check: []
app foreign_keys: 1
```

Canonical DEV:

```text
:8012 health: 200
/: 200
/transactions: 200
/transactions/new: 200
/settings: 200
/budgeting: 200
No unintended DEV mutation
```

Accounting invariants:

```text
Tracked Assets: 16,070,250
Tracked Liabilities: 118,770,000
Tracked Net Worth: -102,699,750
Tracked NW = Assets - Liabilities: PASS
Funding components: 1,586,060
Tracked Expense: 1,586,060
Funding reconciliation: PASS
CC repayment != Expense
Loan proceeds != Income
Principal repayment != Expense
Balance Correction excluded from operating/funding analytics
```

UIX release lock:

```text
Jinja canonical partials: released
HTMX local: released
Alpine local: released
Tailwind: released
Expense dynamic rows: released
Payment rows: released
Category/Subcategory: released
Repayment: released
Loan proceeds: released
Settings hierarchy: released
Safe delete confirmation: released
No schema migration
No Production financial transaction used for validation
No Production Delete executed
No accounting formula moved to browser
No CDN dependency
No auto-skip
```

SOLID-UIX-PROD STATUS = **PASS**

UIX PHASE 1 RELEASE = **RELEASED / KNOWN-GOOD**

---

# UIX-02-P01 — Compact Expense Grid Labels

Captured on `2026-12-03`.

Status: **PASS**

## Implementation

Changed only Expense Entry presentation markup and responsive CSS.

Created/reused:

```text
Shared Expense grid header:
Category
Subcategory (optional)
Notes
Amount

Canonical row partial:
app/templates/partials/expense_entry_row.html
```

Desktop/tablet behavior:

```text
1440: shared header visible, row-level labels hidden
1024: shared header visible, row-level labels hidden
768: shared header visible, row-level labels hidden
390: shared header hidden, row-level labels visible
```

Every Expense control retains an explicit accessible name:

```text
Expense Category
Expense Subcategory optional
Expense Notes
Expense Amount
```

No financial/service/backend code or transaction submission semantics changed.

## Browser acceptance

```text
Expense rows: 3
Category controls: 3
Subcategory controls: 3
Notes controls: 3
Amount controls: 3
Manage subcategories actions: 1
Parent switching: row-local, stale Subcategory cleared
Row1/Row3 values remained independent after Row2 switch
Remove/re-add behavior preserved
```

Responsive acceptance:

```text
390x844: no horizontal overflow
768x1024: no horizontal overflow
1024x768: no horizontal overflow
1440x900: no horizontal overflow
```

## Regression

```text
npm run build: PASS
Focused UI tests: 5 passed / 0 failed
Full pytest: 221 passed / 0 failed
UIX-02 browser acceptance: PASS
SOLID-UIX-01 browser/routes: PASS
```

## Production safety

```text
Production image unchanged:
pocket-ledger-pocket-ledger:maint-20261203T0620Z
Health: healthy
Restart count: 0
Production DB SHA-256 unchanged:
b07442f533e971159f61ee1c656fed723ab90deeceb052d984ab8296514e1cdd
No Production build, restart, migration, transaction, or delete
```

Final gate:

```text
UIX-02-P01 STATUS = PASS
UIX_RELEASE_CANDIDATE = READY
NEXT = UIX-I
UIX-I NOT STARTED
```
