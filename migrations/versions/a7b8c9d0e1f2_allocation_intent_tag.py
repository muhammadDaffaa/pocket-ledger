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
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.add_column(
            sa.Column("allocation_category_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("allocation_amount", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_transaction_allocation_category",
            "categories",
            ["allocation_category_id"],
            ["id"],
        )
        batch_op.create_check_constraint(
            "ck_transaction_allocation_tag",
            "(allocation_category_id IS NULL AND "
            "allocation_amount IS NULL) OR "
            "(allocation_category_id IS NOT NULL AND "
            "allocation_amount IS NOT NULL AND "
            "allocation_amount != 0 AND tx_type = 'TRANSFER')",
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
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.drop_constraint(
            "ck_transaction_allocation_tag", type_="check"
        )
        batch_op.drop_constraint(
            "fk_transaction_allocation_category", type_="foreignkey"
        )
        batch_op.drop_column("allocation_amount")
        batch_op.drop_column("allocation_category_id")
