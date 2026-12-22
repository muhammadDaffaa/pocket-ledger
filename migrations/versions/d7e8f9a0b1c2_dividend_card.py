"""Dividend card Variant A: dividend_records + dividend_settings.

Catatan tabungan saham (Alex, 22 Dec 2026). Tracking notes only --
no ledger transaction or balance movement. Received != Expected
!= Estimate is enforced by the status/received_date check.
Downgrade refuses when records exist (would silently lose notes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7e8f9a0b1c2"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dividend_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticker", sa.String(length=30), nullable=False),
        sa.Column("amount_idr", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum("EXPECTED", "RECEIVED",
                                    name="dividendstatus"),
                  nullable=False),
        sa.Column("cum_date", sa.Date(), nullable=True),
        sa.Column("pay_date", sa.Date(), nullable=True),
        sa.Column("received_date", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_by_actor", sa.String(length=100),
                  nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("amount_idr > 0",
                           name="ck_dividend_amount_positive"),
        sa.CheckConstraint(
            "(status = 'RECEIVED' AND received_date IS NOT NULL) OR "
            "(status = 'EXPECTED' AND received_date IS NULL)",
            name="ck_dividend_received_date_matches_status"),
    )
    op.create_index("ix_dividend_status_pay_date", "dividend_records",
                    ["status", "pay_date"])
    op.create_table(
        "dividend_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target_idr", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("id = 1", name="ck_single_dividend_settings"),
        sa.CheckConstraint("target_idr IS NULL OR target_idr > 0",
                           name="ck_dividend_target_positive"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    count = bind.exec_driver_sql(
        "SELECT COUNT(*) FROM dividend_records").scalar()
    if count:
        raise RuntimeError(
            f"Refusing downgrade: {count} dividend record(s) would "
            "be lost. Export/delete them first.")
    op.drop_table("dividend_settings")
    op.drop_index("ix_dividend_status_pay_date",
                  table_name="dividend_records")
    op.drop_table("dividend_records")
