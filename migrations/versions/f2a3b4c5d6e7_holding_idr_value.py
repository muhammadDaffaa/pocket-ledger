"""Broker-reported IDR value on stock holdings (Alex, 30 Dec 2026).

Ajaib shows US holdings in IDR (AMDY Rp327.023); reply buttons
display that actual figure instead of dollars / FX estimates.
Nullable: MISSING stays MISSING.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, Sequence[str], None] = "e3f4a5b6c7d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("stock_holding_snapshots",
                  sa.Column("market_value_idr", sa.Integer(), nullable=True))
    op.add_column("stock_holding_snapshots",
                  sa.Column("cost_basis_idr", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("stock_holding_snapshots", "cost_basis_idr")
    op.drop_column("stock_holding_snapshots", "market_value_idr")
