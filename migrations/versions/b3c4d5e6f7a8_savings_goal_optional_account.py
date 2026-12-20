"""savings goal linked account optional (unlink support)

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7

Alex 20 Dec 2026: a savings goal can be edited and unlinked from its
account without deleting either record or moving money. The account
keeps its balance/reserved flag as a standalone savings account.
"""
from alembic import op
import sqlalchemy as sa

revision = "b3c4d5e6f7a8"
down_revision = "a2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "savings_goals" not in sa.inspect(bind).get_table_names():
        return
    columns = {c["name"]: c for c in sa.inspect(bind).get_columns("savings_goals")}
    if columns.get("account_id", {}).get("nullable"):
        return
    with op.batch_alter_table("savings_goals") as batch_op:
        batch_op.alter_column(
            "account_id",
            existing_type=sa.Integer(),
            nullable=True,
        )


def downgrade() -> None:
    # Fails safely if an unlinked goal exists; relink or delete those
    # goals first rather than inventing an account for them.
    bind = op.get_bind()
    if "savings_goals" not in sa.inspect(bind).get_table_names():
        return
    with op.batch_alter_table("savings_goals") as batch_op:
        batch_op.alter_column(
            "account_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
