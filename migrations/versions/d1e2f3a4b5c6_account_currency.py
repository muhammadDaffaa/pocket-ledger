"""account currency (USD investment tracked in cents, no FX)

Revision ID: d1e2f3a4b5c6
Revises: c1d2e3f4a5b6
"""
from alembic import op
import sqlalchemy as sa

revision = "d1e2f3a4b5c6"
down_revision = "c1d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch:
        batch.add_column(sa.Column(
            "currency", sa.String(3), nullable=False,
            server_default="IDR"))


def downgrade() -> None:
    with op.batch_alter_table("accounts") as batch:
        batch.drop_column("currency")
