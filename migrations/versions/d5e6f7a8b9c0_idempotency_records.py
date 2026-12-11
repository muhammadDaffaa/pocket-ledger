"""idempotency records (S2-D, additive)

Revision ID: d5e6f7a8b9c0
Revises: c84a1f2d3b4e
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "c84a1f2d3b4e"
depends_on: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("operation", sa.String(50), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(100), nullable=False, server_default="UNKNOWN"),
        sa.Column(
            "transaction_id",
            sa.Integer(),
            sa.ForeignKey("transactions.id"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("key", name="uq_idempotency_key"),
    )
    op.create_index(
        "ix_idempotency_transaction", "idempotency_records", ["transaction_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_idempotency_transaction", table_name="idempotency_records")
    op.drop_table("idempotency_records")
