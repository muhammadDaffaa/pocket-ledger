"""balance correction provenance

Revision ID: 7f4d2a1c9e60
Revises: 436635b7f223
Create Date: 2026-12-02

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7f4d2a1c9e60"
down_revision: Union[str, Sequence[str], None] = "436635b7f223"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "balance_corrections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("related_transaction_id", sa.Integer(), nullable=True),
        sa.Column("related_movement_id", sa.Integer(), nullable=True),
        sa.Column("classification", sa.String(length=100), nullable=False),
        sa.Column("evidence", sa.String(length=500), nullable=True),
        sa.CheckConstraint("amount != 0", name="ck_balance_correction_amount_nonzero"),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(
            ["related_transaction_id"],
            ["transactions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["related_movement_id"],
            ["account_movements.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "transaction_id",
            name="uq_balance_correction_transaction",
        ),
    )
    op.create_index(
        "ix_balance_correction_account",
        "balance_corrections",
        ["account_id"],
    )
    op.create_index(
        "ix_balance_correction_related_transaction",
        "balance_corrections",
        ["related_transaction_id"],
    )
    op.create_index(
        "ix_balance_correction_related_movement",
        "balance_corrections",
        ["related_movement_id"],
    )


def downgrade() -> None:
    has_corrections = op.get_bind().execute(
        sa.text("SELECT EXISTS(SELECT 1 FROM balance_corrections)")
    ).scalar_one()
    if has_corrections:
        raise RuntimeError(
            "Balance correction provenance exists; restore the pre-migration "
            "backup instead of downgrading"
        )
    op.drop_index(
        "ix_balance_correction_related_movement",
        table_name="balance_corrections",
    )
    op.drop_index(
        "ix_balance_correction_related_transaction",
        table_name="balance_corrections",
    )
    op.drop_index(
        "ix_balance_correction_account",
        table_name="balance_corrections",
    )
    op.drop_table("balance_corrections")
