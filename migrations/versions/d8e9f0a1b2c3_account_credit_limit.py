"""account credit_limit (CC utilization, Alex 28 Dec 2026)

Revision ID: d8e9f0a1b2c3
Revises: c9d0e1f2a3b5

Raw ADD COLUMN: batch table-recreate fails on FK references to
accounts in SQLite; inline CHECK keeps the same guard.
"""
from alembic import op

revision = "d8e9f0a1b2c3"
down_revision = "c9d0e1f2a3b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE accounts ADD COLUMN credit_limit INTEGER "
        "CHECK (credit_limit IS NULL OR credit_limit > 0)")


def downgrade() -> None:
    op.execute("ALTER TABLE accounts DROP COLUMN credit_limit")
