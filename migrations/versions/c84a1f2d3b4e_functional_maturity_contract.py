"""functional maturity contract

Revision ID: c84a1f2d3b4e
Revises: 7f4d2a1c9e60
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c84a1f2d3b4e"
down_revision: Union[str, Sequence[str], None] = "7f4d2a1c9e60"
depends_on: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "is_emergency_eligible",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "categories",
        sa.Column(
            "expense_classification",
            sa.String(length=30),
            nullable=False,
            server_default="UNCLASSIFIED",
        ),
    )
    op.create_table(
        "asset_valuations",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("valuation_date", sa.Date(), nullable=False),
        sa.Column("source_type", sa.String(length=50), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("value >= 0", name="ck_asset_valuation_nonnegative"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
    )
    op.create_index(
        "ix_asset_valuation_account_date",
        "asset_valuations",
        ["account_id", "valuation_date"],
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("actor", sa.String(length=100), nullable=False, server_default="UNKNOWN"),
        sa.Column("entity_type", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("related_transaction_id", sa.Integer(), nullable=True),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("payload", sa.String(length=2000), nullable=True),
        sa.ForeignKeyConstraint(
            ["related_transaction_id"],
            ["transactions.id"],
        ),
    )
    op.create_index("ix_audit_event_created", "audit_events", ["created_at"])
    op.create_index(
        "ix_audit_event_related_transaction",
        "audit_events",
        ["related_transaction_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_audit_event_related_transaction",
        table_name="audit_events",
    )
    op.drop_index("ix_audit_event_created", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index(
        "ix_asset_valuation_account_date",
        table_name="asset_valuations",
    )
    op.drop_table("asset_valuations")
    op.drop_column("categories", "expense_classification")
    op.drop_column("accounts", "is_emergency_eligible")
