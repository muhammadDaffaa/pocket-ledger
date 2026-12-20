"""wife reimbursement claims/settlements (Model A accrual payable)

Revision ID: f1e2d3c4b5a6
Revises: e1f2a3b4c5d6

Privacy: claimant is a fixed label, never an account FK; no wife
balance/source column exists. Settlement source is Alex's account.
"""
from alembic import op
import sqlalchemy as sa

revision = "f1e2d3c4b5a6"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reimbursement_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claimant", sa.String(20), server_default="istri",
                  nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=False),
        sa.Column("category_id", sa.Integer(),
                  sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("expense_transaction_id", sa.Integer(),
                  sa.ForeignKey("transactions.id", ondelete="SET NULL"),
                  unique=True),
        sa.Column("created_by_actor", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("cancelled_amount", sa.Integer(), server_default="0",
                  nullable=False),
        sa.Column("cancelled_at", sa.DateTime()),
        sa.Column("cancel_reason", sa.String(500)),
        sa.Column("cancelled_by_actor", sa.String(100)),
        sa.Column("waived_amount", sa.Integer(), server_default="0",
                  nullable=False),
        sa.Column("waived_at", sa.DateTime()),
        sa.Column("waive_reason", sa.String(500)),
        sa.Column("waived_by_actor", sa.String(100)),
        sa.CheckConstraint("amount > 0",
                           name="ck_reimb_claim_amount_positive"),
        sa.CheckConstraint("waived_amount >= 0",
                           name="ck_reimb_claim_waived_nonneg"),
        sa.CheckConstraint("cancelled_amount >= 0",
                           name="ck_reimb_claim_cancelled_nonneg"),
        sa.CheckConstraint("waived_amount + cancelled_amount <= amount",
                           name="ck_reimb_claim_remainder_within_amount"),
    )
    op.create_index("ix_reimb_claim_purchase_date",
                    "reimbursement_claims", ["purchase_date"])
    op.create_index("ix_reimb_claim_category",
                    "reimbursement_claims", ["category_id"])
    op.create_table(
        "reimbursement_settlements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(),
                  sa.ForeignKey("reimbursement_claims.id"), nullable=False),
        sa.Column("amount_paid", sa.Integer(), nullable=False),
        sa.Column("repay_amount", sa.Integer(), nullable=False),
        sa.Column("gift_amount", sa.Integer(), server_default="0",
                  nullable=False),
        sa.Column("excess_as", sa.String(20), server_default="gift",
                  nullable=False),
        sa.Column("paid_date", sa.Date(), nullable=False),
        sa.Column("source_account_id", sa.Integer(),
                  sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("method", sa.String(20), server_default="transfer",
                  nullable=False),
        sa.Column("note", sa.String(500)),
        sa.Column("repay_transaction_id", sa.Integer(),
                  sa.ForeignKey("transactions.id", ondelete="SET NULL"),
                  unique=True),
        sa.Column("gift_transaction_id", sa.Integer(),
                  sa.ForeignKey("transactions.id", ondelete="SET NULL"),
                  unique=True),
        sa.Column("gift_category_id", sa.Integer(),
                  sa.ForeignKey("categories.id")),
        sa.Column("gift_category_created", sa.Boolean(),
                  server_default="0", nullable=False),
        sa.Column("created_by_actor", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime()),
        sa.Column("updated_by_actor", sa.String(100)),
        sa.CheckConstraint("amount_paid > 0",
                           name="ck_reimb_settle_paid_positive"),
        sa.CheckConstraint("repay_amount >= 0",
                           name="ck_reimb_settle_repay_nonneg"),
        sa.CheckConstraint("gift_amount >= 0",
                           name="ck_reimb_settle_gift_nonneg"),
        sa.CheckConstraint("repay_amount + gift_amount = amount_paid",
                           name="ck_reimb_settle_split_sums"),
    )
    op.create_index("ix_reimb_settlement_claim",
                    "reimbursement_settlements", ["claim_id"])
    op.create_index("ix_reimb_settlement_paid_date",
                    "reimbursement_settlements", ["paid_date"])
    op.create_table(
        "reimbursement_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(),
                  sa.ForeignKey("reimbursement_claims.id"), nullable=False),
        sa.Column("settlement_id", sa.Integer(),
                  sa.ForeignKey("reimbursement_settlements.id",
                                ondelete="SET NULL")),
        sa.Column("event", sa.String(50), nullable=False),
        sa.Column("recipient_role", sa.String(20), nullable=False),
        sa.Column("recipient_telegram_id", sa.String(30)),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("message_id", sa.Integer()),
        sa.Column("error", sa.String(500)),
        sa.Column("text", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_reimb_notification_claim",
                    "reimbursement_notifications", ["claim_id"])
    # Raw ADD COLUMN (not batch recreate / alembic FK add, both fail
    # on SQLite here): other tables FK-reference transactions, so
    # recreating it breaks FK checks with real data.
    op.execute(
        "ALTER TABLE transactions ADD COLUMN reimbursement_claim_id "
        "INTEGER REFERENCES reimbursement_claims(id) "
        "ON DELETE SET NULL")
    op.execute(
        "ALTER TABLE transactions ADD COLUMN "
        "reimbursement_settlement_id INTEGER "
        "REFERENCES reimbursement_settlements(id) ON DELETE SET NULL")
    op.execute("ALTER TABLE transactions ADD COLUMN funding VARCHAR(30)")
    op.create_index("ix_transaction_reimbursement_claim",
                    "transactions", ["reimbursement_claim_id"])
    op.create_index("ix_transaction_reimbursement_settlement",
                    "transactions", ["reimbursement_settlement_id"])


def downgrade() -> None:
    op.drop_index("ix_transaction_reimbursement_settlement",
                  table_name="transactions")
    op.drop_index("ix_transaction_reimbursement_claim",
                  table_name="transactions")
    op.drop_index("ix_reimb_notification_claim",
                  table_name="reimbursement_notifications")
    op.drop_table("reimbursement_notifications")
    op.drop_index("ix_reimb_settlement_paid_date",
                  table_name="reimbursement_settlements")
    op.drop_index("ix_reimb_settlement_claim",
                  table_name="reimbursement_settlements")
    op.drop_table("reimbursement_settlements")
    op.drop_index("ix_reimb_claim_category",
                  table_name="reimbursement_claims")
    op.drop_index("ix_reimb_claim_purchase_date",
                  table_name="reimbursement_claims")
    op.drop_table("reimbursement_claims")
    op.execute("ALTER TABLE transactions DROP COLUMN funding")
    op.execute(
        "ALTER TABLE transactions DROP COLUMN "
        "reimbursement_settlement_id")
    op.execute(
        "ALTER TABLE transactions DROP COLUMN reimbursement_claim_id")
