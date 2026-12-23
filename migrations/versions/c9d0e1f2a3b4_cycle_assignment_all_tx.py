"""Explicit payday-cycle assignment for every transaction type.

Alex, 23 Dec 2026: salary can land before payday and all existing
transactions are assigned to the 25 Dec 2026-24 Jan 2027 cycle.
Previously only EXPENSE could carry budget_period_id and every
other type was forced NULL by ck_transaction_budget_assignment.

Branch note: Production/DEV sit at e2f3a4b5c6d7 (dividend/stock
migrations are DEVTEST-only), TEST sits at e8f9a0b1c2d3. This
revision branches from e2f3a4b5c6d7 so Production can take the
cycle change without the dividend tables; the merge revision
c9d0e1f2a3b5 rejoins TEST. Upgrade Production to this revision
explicitly, never blindly to head, until dividend is approved.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c9d0e1f2a3b4"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None

OLD = (
    "(tx_type = 'EXPENSE' AND budget_period_id IS NOT NULL) OR "
    "(tx_type != 'EXPENSE' AND budget_period_id IS NULL)"
)
NEW = "tx_type != 'EXPENSE' OR budget_period_id IS NOT NULL"


COLUMNS = (
    "id, tx_type, tx_date, counterparty, description, "
    "budget_period_id, allocation_category_id, allocation_amount, "
    "recurring_obligation_id, recurring_due_date, "
    "reimbursement_claim_id, reimbursement_settlement_id, funding"
)

INDEXES = (
    ("ix_transaction_date", "tx_date"),
    ("ix_transaction_budget_period", "budget_period_id"),
    ("ix_transaction_allocation_category", "allocation_category_id"),
    ("ix_transaction_recurring_obligation", "recurring_obligation_id"),
    ("ix_transaction_reimbursement_claim", "reimbursement_claim_id"),
    ("ix_transaction_reimbursement_settlement",
     "reimbursement_settlement_id"),
)


def _recreate(constraint_sql: str) -> None:
    """Recreate transactions with a new budget-assignment check.

    Raw SQL on purpose: Alembic batch recreate converts the inline
    REFERENCES ... ON DELETE SET NULL columns added by
    f1e2d3c4b5a6 into table FK constraints (losing ondelete in
    reflection, and blocking that migration's downgrade DROP
    COLUMN). This preserves the exact column/FK syntax.
    """
    op.execute("PRAGMA foreign_keys=OFF")
    try:
        op.execute(f"""
            CREATE TABLE transactions_cycle_new (
                id INTEGER NOT NULL,
                tx_type VARCHAR(8) NOT NULL,
                tx_date DATE NOT NULL,
                counterparty VARCHAR(150),
                description VARCHAR(500),
                budget_period_id INTEGER
                    REFERENCES budget_periods(id),
                allocation_category_id INTEGER
                    REFERENCES categories(id),
                allocation_amount INTEGER,
                recurring_obligation_id INTEGER
                    REFERENCES recurring_obligations(id)
                    ON DELETE SET NULL,
                recurring_due_date DATE,
                reimbursement_claim_id INTEGER
                    REFERENCES reimbursement_claims(id)
                    ON DELETE SET NULL,
                reimbursement_settlement_id INTEGER
                    REFERENCES reimbursement_settlements(id)
                    ON DELETE SET NULL,
                funding VARCHAR(30),
                PRIMARY KEY (id),
                CONSTRAINT ck_transaction_budget_assignment
                    CHECK ({constraint_sql}),
                CONSTRAINT ck_transaction_allocation_tag CHECK (
                    (allocation_category_id IS NULL
                     AND allocation_amount IS NULL) OR
                    (allocation_category_id IS NOT NULL
                     AND allocation_amount IS NOT NULL
                     AND allocation_amount != 0
                     AND tx_type = 'TRANSFER')),
                CONSTRAINT ck_transaction_recurring_link CHECK (
                    (recurring_obligation_id IS NULL
                     AND recurring_due_date IS NULL) OR
                    (recurring_obligation_id IS NOT NULL
                     AND recurring_due_date IS NOT NULL))
            )""")
        op.execute(
            f"INSERT INTO transactions_cycle_new ({COLUMNS}) "
            f"SELECT {COLUMNS} FROM transactions")
        op.execute("DROP TABLE transactions")
        op.execute(
            "ALTER TABLE transactions_cycle_new RENAME TO transactions")
        for name, column in INDEXES:
            op.execute(
                f"CREATE INDEX {name} ON transactions ({column})")
    finally:
        op.execute("PRAGMA foreign_keys=ON")
    violations = op.get_bind().exec_driver_sql(
        "PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"foreign_key_check failed: {violations}")


def upgrade() -> None:
    _recreate(NEW)


def downgrade() -> None:
    count = op.get_bind().exec_driver_sql(
        "SELECT COUNT(*) FROM transactions "
        "WHERE tx_type != 'EXPENSE' AND budget_period_id IS NOT NULL"
    ).scalar()
    if count:
        raise RuntimeError(
            f"Refusing downgrade: {count} non-expense transaction(s) "
            "carry a cycle assignment that the old constraint forbids.")
    _recreate(OLD)
