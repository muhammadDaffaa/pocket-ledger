"""Allocation intent tag on movements (15 Dec 2026 redesign)

Revision ID: a7b8c9d0e1f2
Revises: f7a8b9c0d1e2
Create Date: 2026-12-15

Alex approved intent-at-transaction instead of account binding:
a transfer / liability payment carries one optional ALLOCATION
category tag (``transactions.allocation_category_id``) with the
signed amount snapshotted at save time
(``transactions.allocation_amount``). Budget actuals sum tagged
movements; the destination account is irrelevant and untagged
movements fill nothing.

Data changes: NONE. Existing movements are not backfilled with
invented tags (actuals start from newly tagged movements), and
``category_account_links`` rows are kept as-is but repurposed as
default suggestions only (form pre-select, changeable/clearable).

Plain ADD COLUMN (no table rebuild): child tables reference
``transactions`` with FK enforcement on, so a batch rebuild's
DROP TABLE fails. The tag pair check constraint exists in the
ORM model for fresh databases; on migrated databases the same
invariant is enforced by the transaction service layer.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Raw SQL: SQLAlchemy add_column with a ForeignKey would try
    # ALTER ADD CONSTRAINT, which SQLite does not support; the
    # inline REFERENCES clause is the supported form.
    op.execute(
        "ALTER TABLE transactions ADD COLUMN "
        "allocation_category_id INTEGER REFERENCES categories(id)"
    )
    op.add_column(
        "transactions",
        sa.Column("allocation_amount", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_transaction_allocation_category",
        "transactions",
        ["allocation_category_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_transaction_allocation_category", table_name="transactions"
    )
    op.drop_column("transactions", "allocation_amount")
    op.drop_column("transactions", "allocation_category_id")
