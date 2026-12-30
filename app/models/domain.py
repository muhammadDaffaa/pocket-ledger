from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class AccountKind(str, Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"


class TransactionType(str, Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"
    TRANSFER = "TRANSFER"
    BALANCE_CORRECTION = "BALANCE_CORRECTION"


class CategoryType(str, Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"
    # Budgeted money movement that is not spending. Intent is
    # tagged on the transfer / liability payment itself
    # (Transaction.allocation_category_id); the destination
    # account does not decide the actual. Never an
    # expense/income transaction item type.
    ALLOCATION = "ALLOCATION"


class MovementRole(str, Enum):
    SOURCE = "SOURCE"
    DESTINATION = "DESTINATION"
    CORRECTION = "CORRECTION"


class BudgetCycleType(str, Enum):
    CALENDAR_MONTH = "CALENDAR_MONTH"
    PAYDAY = "PAYDAY"


class DividendStatus(str, Enum):
    EXPECTED = "EXPECTED"
    RECEIVED = "RECEIVED"


class ExpenseClassification(str, Enum):
    ESSENTIAL = "ESSENTIAL"
    LIFESTYLE = "LIFESTYLE"
    FINANCIAL = "FINANCIAL"
    OTHER = "OTHER"
    UNCLASSIFIED = "UNCLASSIFIED"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("opening_balance >= 0", name="ck_account_opening_nonnegative"),
        CheckConstraint("kind = 'ASSET' OR is_reserved = 0", name="ck_reserved_asset_only"),
        CheckConstraint(
            "credit_limit IS NULL OR credit_limit > 0",
            name="ck_account_credit_limit_positive",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    kind: Mapped[AccountKind] = mapped_column(SAEnum(AccountKind), nullable=False)
    subtype: Mapped[str] = mapped_column(String(50), nullable=False)
    is_reserved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_emergency_eligible: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("0"),
        nullable=False,
    )
    # ISO currency; amounts are minor units (IDR rupiah, USD cents).
    # Non-IDR balances stay the truth and are excluded from pure IDR
    # totals; displays may add an estimated IDR conversion using the
    # stored fx_rates rate, labelled with rate/date (Alex, 19 Dec 2026).
    currency: Mapped[str] = mapped_column(
        String(3), default="IDR", server_default=text("'IDR'"), nullable=False
    )
    opening_balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    opening_date: Mapped[date] = mapped_column(Date, nullable=False)
    # Optional free-text note (Alex, 21 Dec 2026). Blank is stored
    # as NULL by the service layer; never required.
    description: Mapped[Optional[str]] = mapped_column(String(500))
    # Optional credit-card limit (Alex, 28 Dec 2026). NULL = not set,
    # utilization is not displayed. Only LIABILITY/CREDIT_CARD.
    credit_limit: Mapped[Optional[int]] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    movements: Mapped[list["AccountMovement"]] = relationship(back_populates="account")
    savings_goal_links: Mapped[list["SavingsGoalAccount"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    category_links: Mapped[list["CategoryAccountLink"]] = relationship(
        back_populates="account", passive_deletes="all"
    )


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint(
            "parent_category_id IS NULL OR parent_category_id <> id",
            name="ck_category_parent_not_self",
        ),
        Index(
            "uq_category_root_name_type",
            "name",
            "tx_type",
            unique=True,
            sqlite_where=text("parent_category_id IS NULL"),
        ),
        Index(
            "uq_category_child_parent_name",
            "parent_category_id",
            "name",
            unique=True,
            sqlite_where=text("parent_category_id IS NOT NULL"),
        ),
        Index("ix_category_parent", "parent_category_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    tx_type: Mapped[CategoryType] = mapped_column(SAEnum(CategoryType), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expense_classification: Mapped[ExpenseClassification] = mapped_column(
        SAEnum(ExpenseClassification),
        server_default="UNCLASSIFIED",
        nullable=False,
    )
    parent_category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categories.id")
    )

    parent: Mapped[Optional["Category"]] = relationship(
        back_populates="children",
        remote_side="Category.id",
        foreign_keys=[parent_category_id],
    )
    children: Mapped[list["Category"]] = relationship(
        back_populates="parent",
        foreign_keys=[parent_category_id],
        passive_deletes="all",
    )
    items: Mapped[list["TransactionItem"]] = relationship(back_populates="category")
    budget_limits: Mapped[list["BudgetCategoryLimit"]] = relationship(back_populates="category")
    child_allocations: Mapped[list["BudgetChildAllocation"]] = relationship(
        back_populates="child_category",
        passive_deletes="all",
    )
    account_links: Mapped[list["CategoryAccountLink"]] = relationship(
        back_populates="category", passive_deletes="all"
    )
    allocation_transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="allocation_category",
        foreign_keys="Transaction.allocation_category_id",
    )


class CategoryAccountLink(Base):
    """Default-suggestion mapping (repurposed 15 Dec 2026): when a
    transfer / liability payment destination is this account, the
    form pre-selects this ALLOCATION category. It is NOT binding:
    the user can change or clear the tag before saving, and only
    the tag stored on the transaction fills the budget actual."""

    __tablename__ = "category_account_links"
    __table_args__ = (
        UniqueConstraint(
            "category_id", "account_id", name="uq_category_account_link"
        ),
        Index("ix_category_account_link_account", "account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )

    category: Mapped["Category"] = relationship(back_populates="account_links")
    account: Mapped["Account"] = relationship(back_populates="category_links")


class BudgetConfig(Base):
    __tablename__ = "budget_configs"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_single_budget_config"),
        CheckConstraint("payday_anchor IS NULL OR (payday_anchor >= 1 AND payday_anchor <= 31)", name="ck_payday_anchor_range"),
        CheckConstraint(
            "(cycle_type = 'CALENDAR_MONTH' AND payday_anchor IS NULL) OR "
            "(cycle_type = 'PAYDAY' AND payday_anchor IS NOT NULL)",
            name="ck_budget_cycle_anchor",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    cycle_type: Mapped[BudgetCycleType] = mapped_column(SAEnum(BudgetCycleType), nullable=False)
    payday_anchor: Mapped[Optional[int]] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Parent category for the wife-reimbursement gift subcategory.
    # Configurable in Mini App Settings; default Charity (20 Dec 2026).
    wife_gift_parent_category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categories.id"))

    periods: Mapped[list["BudgetPeriod"]] = relationship(back_populates="config")


class BudgetPeriod(Base):
    __tablename__ = "budget_periods"
    __table_args__ = (
        UniqueConstraint("budget_config_id", "start_date", name="uq_budget_period_start"),
        CheckConstraint("start_date <= end_date", name="ck_budget_period_dates"),
        CheckConstraint("overall_limit >= 0", name="ck_budget_overall_nonnegative"),
        Index("ix_budget_period_dates", "start_date", "end_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_config_id: Mapped[int] = mapped_column(ForeignKey("budget_configs.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    overall_limit: Mapped[int] = mapped_column(Integer, nullable=False)

    config: Mapped[BudgetConfig] = relationship(back_populates="periods")
    category_limits: Mapped[list["BudgetCategoryLimit"]] = relationship(
        back_populates="period", cascade="all, delete-orphan"
    )
    child_allocations: Mapped[list["BudgetChildAllocation"]] = relationship(
        back_populates="period",
        passive_deletes="all",
    )
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="budget_period")


class BudgetCategoryLimit(Base):
    __tablename__ = "budget_category_limits"
    __table_args__ = (CheckConstraint("amount_limit >= 0", name="ck_category_limit_nonnegative"),)

    budget_period_id: Mapped[int] = mapped_column(ForeignKey("budget_periods.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), primary_key=True)
    amount_limit: Mapped[int] = mapped_column(Integer, nullable=False)

    period: Mapped[BudgetPeriod] = relationship(back_populates="category_limits")
    category: Mapped[Category] = relationship(back_populates="budget_limits")


class BudgetChildAllocation(Base):
    __tablename__ = "budget_child_allocations"
    __table_args__ = (
        CheckConstraint(
            "planned_amount >= 0",
            name="ck_child_allocation_nonnegative",
        ),
        Index("ix_budget_child_allocation_child", "child_category_id"),
    )

    budget_period_id: Mapped[int] = mapped_column(
        ForeignKey("budget_periods.id", ondelete="CASCADE"),
        primary_key=True,
    )
    child_category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id"),
        primary_key=True,
    )
    planned_amount: Mapped[int] = mapped_column(Integer, nullable=False)

    period: Mapped[BudgetPeriod] = relationship(back_populates="child_allocations")
    child_category: Mapped[Category] = relationship(back_populates="child_allocations")


class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    __table_args__ = (CheckConstraint("target_amount > 0", name="ck_savings_goal_target_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    target_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    target_date: Mapped[Optional[date]] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )

    # Junction rows are the single source of truth for linked
    # accounts (v1 full-balance, 21 Dec 2026): one goal may link
    # many asset accounts; service validation keeps an account in
    # at most one ACTIVE goal so balances never double-count.
    account_links: Mapped[list["SavingsGoalAccount"]] = relationship(
        back_populates="savings_goal", cascade="all, delete-orphan"
    )
    allocations: Mapped[list["SavingsGoalAllocation"]] = relationship(
        back_populates="savings_goal"
    )


class SavingsGoalAccount(Base):
    __tablename__ = "savings_goal_accounts"
    __table_args__ = (
        Index("ix_savings_goal_accounts_account", "account_id"),
    )

    savings_goal_id: Mapped[int] = mapped_column(
        ForeignKey("savings_goals.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )

    savings_goal: Mapped[SavingsGoal] = relationship(
        back_populates="account_links"
    )
    account: Mapped[Account] = relationship(
        back_populates="savings_goal_links"
    )


class SavingsGoalAllocation(Base):
    __tablename__ = "savings_goal_allocations"
    __table_args__ = (
        UniqueConstraint(
            "savings_goal_id",
            "budget_period_id",
            name="uq_savings_goal_period_allocation",
        ),
        CheckConstraint("planned_amount >= 0", name="ck_savings_allocation_nonnegative"),
    )

    savings_goal_id: Mapped[int] = mapped_column(
        ForeignKey("savings_goals.id"), primary_key=True
    )
    budget_period_id: Mapped[int] = mapped_column(
        ForeignKey("budget_periods.id"), primary_key=True
    )
    planned_amount: Mapped[int] = mapped_column(Integer, nullable=False)

    savings_goal: Mapped[SavingsGoal] = relationship(back_populates="allocations")
    budget_period: Mapped[BudgetPeriod] = relationship()


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        # Cycle assignment (Alex, 23 Dec 2026): every transaction
        # type may carry an explicit payday-cycle assignment, even
        # when tx_date falls before that cycle starts (salary paid
        # early). Expense still requires a cycle.
        CheckConstraint(
            "tx_type != 'EXPENSE' OR budget_period_id IS NOT NULL",
            name="ck_transaction_budget_assignment",
        ),
        CheckConstraint(
            "(allocation_category_id IS NULL AND allocation_amount IS NULL) OR "
            "(allocation_category_id IS NOT NULL AND allocation_amount IS NOT NULL "
            "AND allocation_amount != 0 AND tx_type = 'TRANSFER')",
            name="ck_transaction_allocation_tag",
        ),
        Index("ix_transaction_date", "tx_date"),
        Index("ix_transaction_budget_period", "budget_period_id"),
        Index("ix_transaction_allocation_category", "allocation_category_id"),
        CheckConstraint(
            "(recurring_obligation_id IS NULL AND recurring_due_date IS NULL) OR "
            "(recurring_obligation_id IS NOT NULL AND recurring_due_date IS NOT NULL)",
            name="ck_transaction_recurring_link",
        ),
        Index("ix_transaction_recurring_obligation", "recurring_obligation_id"),
        Index("ix_transaction_reimbursement_claim", "reimbursement_claim_id"),
        Index("ix_transaction_reimbursement_settlement",
              "reimbursement_settlement_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tx_type: Mapped[TransactionType] = mapped_column(SAEnum(TransactionType), nullable=False)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    counterparty: Mapped[Optional[str]] = mapped_column(String(150))
    description: Mapped[Optional[str]] = mapped_column(String(500))
    budget_period_id: Mapped[Optional[int]] = mapped_column(ForeignKey("budget_periods.id"))
    # Allocation intent tag (15 Dec 2026 redesign): one optional
    # ALLOCATION category per transfer / liability payment, with
    # the signed amount snapshotted at save time (+ fills the
    # allocation budget, - un-fills on a tagged withdrawal from a
    # suggestion account). Null = untagged, fills nothing.
    allocation_category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categories.id")
    )
    allocation_amount: Mapped[Optional[int]] = mapped_column(Integer)
    # Explicit Due-safety link (19 Dec 2026): tap-to-pay records
    # exactly which recurring occurrence this payment settles.
    recurring_obligation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recurring_obligations.id", ondelete="SET NULL")
    )
    recurring_due_date: Mapped[Optional[date]] = mapped_column(Date)
    # Paid-in-full marker (30 Dec 2026): the actual amount paid may
    # be below nominal (paid early / cheaper) yet still settle the
    # occurrence. Only meaningful with the recurring link above;
    # partial payments leave it False and the rest stays due.
    recurring_settles: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    # Wife reimbursement links (20 Dec 2026, Model A accrual): claim
    # expense has funding='wife_reimburse' and NO account movement
    # (wife fronted her own money; she is never an account/balance).
    # Settlement legs carry funding='wife_reimburse_repay' (TRANSFER,
    # non-expense) / 'wife_reimburse_gift' (EXPENSE gift subcategory).
    reimbursement_claim_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("reimbursement_claims.id", ondelete="SET NULL",
                   use_alter=True, name="fk_tx_reimbursement_claim")
    )
    reimbursement_settlement_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("reimbursement_settlements.id", ondelete="SET NULL",
                   use_alter=True, name="fk_tx_reimbursement_settlement")
    )
    funding: Mapped[Optional[str]] = mapped_column(String(30))

    budget_period: Mapped[Optional[BudgetPeriod]] = relationship(back_populates="transactions")
    allocation_category: Mapped[Optional[Category]] = relationship(
        back_populates="allocation_transactions",
        foreign_keys=[allocation_category_id],
    )
    items: Mapped[list["TransactionItem"]] = relationship(back_populates="transaction", cascade="all, delete-orphan")
    movements: Mapped[list["AccountMovement"]] = relationship(back_populates="transaction", cascade="all, delete-orphan")


class TransactionItem(Base):
    __tablename__ = "transaction_items"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_item_amount_positive"),
        Index("ix_item_transaction", "transaction_id"),
        Index("ix_item_category", "category_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    amount: Mapped[int] = mapped_column(Integer, nullable=False)

    transaction: Mapped[Transaction] = relationship(back_populates="items")
    category: Mapped[Category] = relationship(back_populates="items")


class AccountMovement(Base):
    __tablename__ = "account_movements"
    __table_args__ = (
        CheckConstraint("balance_delta != 0", name="ck_movement_nonzero"),
        Index("ix_movement_transaction", "transaction_id"),
        Index("ix_movement_account", "account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), nullable=False)
    role: Mapped[MovementRole] = mapped_column(SAEnum(MovementRole), nullable=False)
    balance_delta: Mapped[int] = mapped_column(Integer, nullable=False)

    transaction: Mapped[Transaction] = relationship(back_populates="movements")
    account: Mapped[Account] = relationship(back_populates="movements")


class BalanceCorrection(Base):
    __tablename__ = "balance_corrections"
    __table_args__ = (
        UniqueConstraint("transaction_id", name="uq_balance_correction_transaction"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    related_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id"), nullable=True
    )
    related_movement_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("account_movements.id"), nullable=True
    )
    classification: Mapped[str] = mapped_column(String(100), nullable=False)
    evidence: Mapped[Optional[str]] = mapped_column(String(500))


class AssetValuation(Base):
    __tablename__ = "asset_valuations"
    __table_args__ = (
        CheckConstraint("value >= 0", name="ck_asset_valuation_nonnegative"),
        Index("ix_asset_valuation_account_date", "account_id", "valuation_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"),
        nullable=False,
    )
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
    )


class IdempotencyRecord(Base):
    """Durable backend idempotency (S2-D). Written atomically with the
    financial transaction it protects."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("key", name="uq_idempotency_key"),
        Index("ix_idempotency_transaction", "transaction_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    operation: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), default="UNKNOWN", nullable=False)
    transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_event_created", "created_at"),
        Index("ix_audit_event_related_transaction", "related_transaction_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), default="UNKNOWN", nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(50))
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    related_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id"),
        nullable=True,
    )
    correlation_id: Mapped[Optional[str]] = mapped_column(String(100))
    reason: Mapped[Optional[str]] = mapped_column(String(500))
    payload: Mapped[Optional[str]] = mapped_column(String(2000))

class RecurringObligation(Base):
    """Monthly recurring bill/subscription (15 Dec 2026 UI upgrade).

    due_day is the calendar day of month it falls due (clamped to the
    month's last day when shorter, e.g. 31 -> 28 Feb). The calendar
    card maps occurrences onto the active budget period (payday
    25th-24th), not the calendar month. Amount is the expected
    nominal; paying it is still recorded as a normal transaction.
    """

    __tablename__ = "recurring_obligations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_recurring_amount_positive"),
        CheckConstraint(
            "due_day >= 1 AND due_day <= 31", name="ck_recurring_due_day_range"
        ),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR start_date <= end_date",
            name="ck_recurring_date_bounds",
        ),
        Index("ix_recurring_obligation_active", "active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    due_day: Mapped[int] = mapped_column(Integer, nullable=False)
    # Optional occurrence bounds. Null/null = monthly forever;
    # start=end=due date = one-time calendar mark (Alex, 19 Dec 2026:
    # a credit-card bill due 03 Jan must not project onto 03 Dec/Feb).
    start_date: Mapped[Optional[date]] = mapped_column(Date)
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categories.id")
    )
    # Optional liability this obligation pays (Due safety): when set,
    # tap-to-pay is a Repay to this account and paid-matching is
    # anchored to it. Null = expense obligation via category_id.
    account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )

    category: Mapped[Optional["Category"]] = relationship()
    account: Mapped[Optional["Account"]] = relationship()


class FxRate(Base):
    """Daily FX reference rate for estimated display conversion only.

    Fetched on the Pi by scripts/fetch_fx_rate.py (systemd timer);
    never used to rewrite balances or pure IDR totals.
    """

    __tablename__ = "fx_rates"
    __table_args__ = (
        UniqueConstraint("pair", "rate_date", name="uq_fx_pair_date"),
        Index("ix_fx_rates_pair_date", "pair", "rate_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pair: Mapped[str] = mapped_column(String(6), nullable=False)
    rate: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ReimbursementClaim(Base):
    """Wife-fronted household expense payable (Model A, 20 Dec 2026).

    Privacy hard rule: claimant is a fixed label ("istri"), never an
    account FK; there is no wife balance/opening-balance/source field
    anywhere. Only the household payable is tracked. Status is
    derived in app.services.reimbursement, never stored/hand-edited.
    """

    __tablename__ = "reimbursement_claims"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_reimb_claim_amount_positive"),
        CheckConstraint("waived_amount >= 0", name="ck_reimb_claim_waived_nonneg"),
        CheckConstraint("cancelled_amount >= 0",
                        name="ck_reimb_claim_cancelled_nonneg"),
        CheckConstraint("waived_amount + cancelled_amount <= amount",
                        name="ck_reimb_claim_remainder_within_amount"),
        Index("ix_reimb_claim_purchase_date", "purchase_date"),
        Index("ix_reimb_claim_category", "category_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    claimant: Mapped[str] = mapped_column(
        String(20), default="istri", server_default=text("'istri'"),
        nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id"), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    expense_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), unique=True)
    created_by_actor: Mapped[str] = mapped_column(
        String(100), default="UNKNOWN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False)
    cancelled_amount: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500))
    cancelled_by_actor: Mapped[Optional[str]] = mapped_column(String(100))
    waived_amount: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False)
    waived_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    waive_reason: Mapped[Optional[str]] = mapped_column(String(500))
    waived_by_actor: Mapped[Optional[str]] = mapped_column(String(100))

    category: Mapped["Category"] = relationship()
    settlements: Mapped[list["ReimbursementSettlement"]] = relationship(
        back_populates="claim")


class ReimbursementSettlement(Base):
    """One payment toward a claim; backend derives repay/gift split.

    repay_amount = min(amount_paid, outstanding at write time);
    gift_amount = amount_paid - repay_amount (overpay excess, Alex
    20 Dec 2026: gift/uang saku, expense at payment date). Both legs
    are linked transactions sharing this settlement id; edit/delete
    reverses both atomically. source_account_id is Alex's account
    only; there is no destination account.
    """

    __tablename__ = "reimbursement_settlements"
    __table_args__ = (
        CheckConstraint("amount_paid > 0", name="ck_reimb_settle_paid_positive"),
        CheckConstraint("repay_amount >= 0", name="ck_reimb_settle_repay_nonneg"),
        CheckConstraint("gift_amount >= 0", name="ck_reimb_settle_gift_nonneg"),
        CheckConstraint("repay_amount + gift_amount = amount_paid",
                        name="ck_reimb_settle_split_sums"),
        Index("ix_reimb_settlement_claim", "claim_id"),
        Index("ix_reimb_settlement_paid_date", "paid_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(
        ForeignKey("reimbursement_claims.id"), nullable=False)
    amount_paid: Mapped[int] = mapped_column(Integer, nullable=False)
    repay_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    gift_amount: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False)
    excess_as: Mapped[str] = mapped_column(
        String(20), default="gift", server_default=text("'gift'"),
        nullable=False)
    paid_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False)
    method: Mapped[str] = mapped_column(
        String(20), default="transfer", server_default=text("'transfer'"),
        nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500))
    repay_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), unique=True)
    gift_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), unique=True)
    gift_category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categories.id"))
    gift_category_created: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("0"), nullable=False)
    created_by_actor: Mapped[str] = mapped_column(
        String(100), default="UNKNOWN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    updated_by_actor: Mapped[Optional[str]] = mapped_column(String(100))

    claim: Mapped["ReimbursementClaim"] = relationship(back_populates="settlements")
    source_account: Mapped["Account"] = relationship()


class ReimbursementNotification(Base):
    """Notification intent/delivery record. Failure never rolls back
    the financial write; message_id is recorded when actually sent.
    In TEST the sender is stubbed: intent recorded, nothing sent."""

    __tablename__ = "reimbursement_notifications"
    __table_args__ = (
        Index("ix_reimb_notification_claim", "claim_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(
        ForeignKey("reimbursement_claims.id"), nullable=False)
    settlement_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("reimbursement_settlements.id", ondelete="SET NULL"))
    event: Mapped[str] = mapped_column(String(50), nullable=False)
    recipient_role: Mapped[str] = mapped_column(String(20), nullable=False)
    recipient_telegram_id: Mapped[Optional[str]] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(
        String(30), default="intent_recorded", nullable=False)
    message_id: Mapped[Optional[int]] = mapped_column(Integer)
    error: Mapped[Optional[str]] = mapped_column(String(500))
    text: Mapped[Optional[str]] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False)


class DividendRecord(Base):
    """Stock dividend note (catatan tabungan saham, 22 Dec 2026).

    Received != Expected != Estimate: only RECEIVED rows count toward
    YTD received; EXPECTED rows are schedule notes until Alex marks
    them received (idempotent). This is a tracking note only -- it
    never creates a ledger transaction or moves an account balance;
    cash landing in an account is recorded separately via intake.
    Yield stays MISSING until a verified cost basis exists.
    """

    __tablename__ = "dividend_records"
    __table_args__ = (
        CheckConstraint("amount_idr > 0",
                        name="ck_dividend_amount_positive"),
        CheckConstraint(
            "(status = 'RECEIVED' AND received_date IS NOT NULL) OR "
            "(status = 'EXPECTED' AND received_date IS NULL)",
            name="ck_dividend_received_date_matches_status"),
        Index("ix_dividend_status_pay_date", "status", "pay_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_idr: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[DividendStatus] = mapped_column(
        SAEnum(DividendStatus), nullable=False)
    cum_date: Mapped[Optional[date]] = mapped_column(Date)
    pay_date: Mapped[Optional[date]] = mapped_column(Date)
    received_date: Mapped[Optional[date]] = mapped_column(Date)
    note: Mapped[Optional[str]] = mapped_column(String(500))
    created_by_actor: Mapped[str] = mapped_column(
        String(100), default="UNKNOWN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class DividendSettings(Base):
    """Single-row dividend target; NULL = target not set (MISSING)."""

    __tablename__ = "dividend_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_single_dividend_settings"),
        CheckConstraint("target_idr IS NULL OR target_idr > 0",
                        name="ck_dividend_target_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    target_idr: Mapped[Optional[int]] = mapped_column(Integer)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class StockHoldingSnapshot(Base):
    """Verified stock holding snapshot for Dividend page visualization.

    Notes only: never moves ledger balances. last_price/dividend are
    nullable -- MISSING stays MISSING, never inferred as zero.
    """
    __tablename__ = "stock_holding_snapshots"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_holding_quantity_positive"),
        CheckConstraint("avg_cost > 0", name="ck_holding_avg_cost_positive"),
        CheckConstraint("last_price IS NULL OR last_price > 0", name="ck_holding_last_price_positive"),
        CheckConstraint("dividend_received IS NULL OR dividend_received >= 0", name="ck_holding_dividend_nonnegative"),
        UniqueConstraint("ticker", "market", name="uq_holding_ticker_market"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(30), nullable=False)
    market: Mapped[str] = mapped_column(String(20), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    avg_cost: Mapped[float] = mapped_column(Float, nullable=False)
    cost_basis: Mapped[Optional[float]] = mapped_column(Float)
    last_price: Mapped[Optional[float]] = mapped_column(Float)
    price_date: Mapped[Optional[date]] = mapped_column(Date)
    dividend_received: Mapped[Optional[float]] = mapped_column(Float)
    # Broker-reported IDR values (Alex, 30 Dec 2026): Ajaib shows
    # US holdings in IDR; display that actual figure, never an FX
    # estimate. Nullable: MISSING stays MISSING.
    market_value_idr: Mapped[Optional[int]] = mapped_column(Integer)
    cost_basis_idr: Mapped[Optional[int]] = mapped_column(Integer)
    source_note: Mapped[Optional[str]] = mapped_column(String(500))
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
