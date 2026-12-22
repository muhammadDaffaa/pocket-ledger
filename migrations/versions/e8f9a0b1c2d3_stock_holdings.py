"""Stock holding snapshots for Dividend page visualization."""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
revision: str = "e8f9a0b1c2d3"
down_revision: Union[str, Sequence[str], None] = "d7e8f9a0b1c2"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("stock_holding_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticker", sa.String(30), nullable=False),
        sa.Column("market", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("avg_cost", sa.Float(), nullable=False),
        sa.Column("cost_basis", sa.Float()),
        sa.Column("last_price", sa.Float()),
        sa.Column("price_date", sa.Date()),
        sa.Column("dividend_received", sa.Float()),
        sa.Column("source_note", sa.String(500)),
        sa.Column("updated_at", sa.DateTime()),
        sa.CheckConstraint("quantity > 0", name="ck_holding_quantity_positive"),
        sa.CheckConstraint("avg_cost > 0", name="ck_holding_avg_cost_positive"),
        sa.CheckConstraint("last_price IS NULL OR last_price > 0", name="ck_holding_last_price_positive"),
        sa.CheckConstraint("dividend_received IS NULL OR dividend_received >= 0", name="ck_holding_dividend_nonnegative"),
        sa.UniqueConstraint("ticker", "market", name="uq_holding_ticker_market"))

def downgrade() -> None:
    count = op.get_bind().exec_driver_sql("SELECT COUNT(*) FROM stock_holding_snapshots").scalar()
    if count: raise RuntimeError(f"Refusing downgrade: {count} holding snapshot(s) would be lost.")
    op.drop_table("stock_holding_snapshots")
