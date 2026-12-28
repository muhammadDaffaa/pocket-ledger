from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetCategoryLimit,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryAccountLink,
    CategoryType,
    BudgetChildAllocation,
    SavingsGoal,
    SavingsGoalAccount,
    Transaction,
    TransactionItem,
)
from app.services.budgets import BudgetValidationError, budget_period_dates


class SettingsValidationError(ValueError):
    pass


def _valid_parent_type(child_type: CategoryType, parent_type: CategoryType) -> bool:
    """Expense subcategories sit under Expense roots. Allocation
    subcategories sit under Allocation roots, or under an Expense
    root (e.g. Car Installment under Transport) so the installment
    budgets inside Transport without counting as spending. Income
    categories never have subcategories."""
    if child_type is CategoryType.EXPENSE:
        return parent_type is CategoryType.EXPENSE
    if child_type is CategoryType.ALLOCATION:
        return parent_type in (CategoryType.EXPENSE, CategoryType.ALLOCATION)
    return False


ACCOUNT_DESCRIPTION_MAX = 500


def normalize_account_description(
    description: str | None,
) -> str | None:
    """Optional account note: trim, blank -> None, cap length."""
    if description is None:
        return None
    if not isinstance(description, str):
        raise SettingsValidationError("Account description must be text")
    normalized = description.strip()
    if not normalized:
        return None
    if len(normalized) > ACCOUNT_DESCRIPTION_MAX:
        raise SettingsValidationError(
            f"Account description must be at most "
            f"{ACCOUNT_DESCRIPTION_MAX} characters"
        )
    return normalized


def normalize_credit_limit(credit_limit, *, kind, subtype):
    """Optional CC limit: None stays None (no display); when set it
    must be a positive amount on a LIABILITY/CREDIT_CARD account."""
    if credit_limit is None:
        return None
    if isinstance(credit_limit, bool) or not isinstance(credit_limit, int):
        raise SettingsValidationError("Credit limit must be a whole amount")
    if credit_limit <= 0:
        raise SettingsValidationError(
            "Credit limit must be more than Rp0 — leave it blank to clear")
    if kind is not AccountKind.LIABILITY or (subtype or "").upper() != "CREDIT_CARD":
        raise SettingsValidationError(
            "Credit limit only applies to Credit Card liability accounts")
    return credit_limit


@dataclass(frozen=True)
class AccountInput:
    name: str
    kind: AccountKind
    subtype: str
    opening_balance: int
    opening_date: date
    is_reserved: bool = False
    is_emergency_eligible: bool = False
    currency: str = "IDR"
    description: str | None = None
    credit_limit: int | None = None


@dataclass(frozen=True)
class CategoryInput:
    name: str
    tx_type: CategoryType
    parent_category_id: int | None = None


def create_accounts(
    accounts: list[AccountInput],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[int]:
    if not accounts:
        raise SettingsValidationError("Add at least one account")

    prepared = []
    names = set()
    for row in accounts:
        name = row.name.strip()
        subtype = row.subtype.strip()
        if not name or not subtype:
            raise SettingsValidationError("Account name and subtype are required")
        if not isinstance(row.kind, AccountKind):
            raise SettingsValidationError("Account kind is invalid")
        if row.opening_balance < 0:
            raise SettingsValidationError("Opening balance cannot be negative")
        currency = (row.currency or "IDR").strip().upper()
        if currency not in ("IDR", "USD"):
            raise SettingsValidationError("Currency must be IDR or USD")
        if not isinstance(row.opening_date, date):
            raise SettingsValidationError("Opening date is required")
        if row.is_reserved and row.kind is not AccountKind.ASSET:
            raise SettingsValidationError("Only asset accounts can be reserved")
        if row.kind is AccountKind.LIABILITY and subtype.upper() == "SAVINGS_FUND":
            raise SettingsValidationError("Liability accounts cannot be Savings Accounts")
        if name in names:
            raise SettingsValidationError("An account with this name appears more than once")
        names.add(name)
        prepared.append(
            {
                "name": name,
                "kind": row.kind,
                "subtype": subtype,
                "opening_balance": row.opening_balance,
                "opening_date": row.opening_date,
                "is_reserved": row.is_reserved,
                "is_emergency_eligible": row.is_emergency_eligible,
                "currency": currency,
                "description": normalize_account_description(
                    row.description),
                "credit_limit": normalize_credit_limit(
                    row.credit_limit, kind=row.kind, subtype=subtype),
            }
        )

    try:
        with session_factory.begin() as db:
            existing_names = set(
                db.scalars(select(Account.name).where(Account.name.in_(names))).all()
            )
            if existing_names:
                raise SettingsValidationError(
                    "An account with this name already exists: "
                    + ", ".join(sorted(existing_names))
                )
            created = [Account(**row, active=True) for row in prepared]
            db.add_all(created)
            db.flush()
            account_ids = [account.id for account in created]
    except IntegrityError as exc:
        raise SettingsValidationError("An account with this name already exists") from exc
    return account_ids


def create_account(
    *,
    name: str,
    kind: AccountKind,
    subtype: str,
    opening_balance: int,
    opening_date: date,
    is_reserved: bool = False,
    is_emergency_eligible: bool = False,
    currency: str = "IDR",
    description: str | None = None,
    credit_limit: int | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    return create_accounts(
        [
            AccountInput(
                name=name,
                kind=kind,
                subtype=subtype,
                opening_balance=opening_balance,
                opening_date=opening_date,
                is_reserved=is_reserved,
                is_emergency_eligible=is_emergency_eligible,
                currency=currency,
                description=description,
                credit_limit=credit_limit,
            )
        ],
        session_factory=session_factory,
    )[0]


def create_categories(
    categories: list[CategoryInput],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[int]:
    if not categories:
        raise SettingsValidationError("Add at least one category")

    prepared = []
    keys = set()
    for row in categories:
        name = row.name.strip()
        if not name:
            raise SettingsValidationError("Category name is required")
        if not isinstance(row.tx_type, CategoryType):
            raise SettingsValidationError("Category type is invalid")
        if row.parent_category_id is not None and row.tx_type is CategoryType.INCOME:
            raise SettingsValidationError("Income categories cannot have subcategories")
        key = (name, row.tx_type, row.parent_category_id)
        if key in keys:
            raise SettingsValidationError(
                "A category with this name and type appears more than once"
            )
        keys.add(key)
        prepared.append(
            CategoryInput(
                name=name,
                tx_type=row.tx_type,
                parent_category_id=row.parent_category_id,
            )
        )

    try:
        with session_factory.begin() as db:
            requested_parents = {
                parent_id for _, _, parent_id in keys if parent_id is not None
            }
            parents = db.scalars(
                select(Category).where(Category.id.in_(requested_parents))
            ).all()
            parents_by_id = {parent.id: parent for parent in parents}
            for _, tx_type, parent_id in keys:
                if parent_id is None:
                    continue
                parent = parents_by_id.get(parent_id)
                if (
                    parent is None
                    or parent.parent_category_id is not None
                    or not _valid_parent_type(tx_type, parent.tx_type)
                    or not parent.active
                ):
                    raise SettingsValidationError(
                        "Subcategories require an active root Expense or Allocation Category"
                    )

            existing = db.scalars(
                select(Category).where(
                    Category.name.in_({name for name, _, _ in keys}),
                    Category.tx_type.in_({tx_type for _, tx_type, _ in keys}),
                )
            ).all()
            existing_keys = {
                (category.name, category.tx_type, category.parent_category_id)
                for category in existing
            }
            duplicate_keys = existing_keys & keys
            if duplicate_keys:
                names = ", ".join(sorted(name for name, _, _ in duplicate_keys))
                raise SettingsValidationError(
                    f"A category with this name and type already exists: {names}"
                )
            created = [
                Category(
                    name=row.name,
                    tx_type=row.tx_type,
                    parent_category_id=row.parent_category_id,
                    active=True,
                )
                for row in prepared
            ]
            db.add_all(created)
            db.flush()
            category_ids = [category.id for category in created]
    except IntegrityError as exc:
        raise SettingsValidationError(
            "A category with this name and type already exists"
        ) from exc
    return category_ids


def create_category(
    *,
    name: str,
    tx_type: CategoryType,
    parent_category_id: int | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    return create_categories(
        [
            CategoryInput(
                name=name,
                tx_type=tx_type,
                parent_category_id=parent_category_id,
            )
        ],
        session_factory=session_factory,
    )[0]


def update_category(
    category_id: int,
    *,
    name: str,
    tx_type: CategoryType,
    parent_category_id: int | None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    normalized_name = name.strip()
    if not normalized_name:
        raise SettingsValidationError("Category name is required")
    if not isinstance(tx_type, CategoryType):
        raise SettingsValidationError("Category type is invalid")
    if parent_category_id is not None and tx_type is CategoryType.INCOME:
        raise SettingsValidationError("Income categories cannot have subcategories")

    try:
        with session_factory.begin() as db:
            category = db.get(Category, category_id)
            if category is None:
                raise SettingsValidationError("Category does not exist")
            if parent_category_id == category.id:
                raise SettingsValidationError("Category cannot be its own parent")

            has_children = db.scalar(
                select(Category.id)
                .where(Category.parent_category_id == category.id)
                .limit(1)
            ) is not None
            hierarchy_changes = (
                parent_category_id != category.parent_category_id
                or tx_type is not category.tx_type
            )
            if hierarchy_changes:
                has_items = db.scalar(
                    select(TransactionItem.id)
                    .where(TransactionItem.category_id == category.id)
                    .limit(1)
                ) is not None
                has_budget_limits = db.scalar(
                    select(BudgetCategoryLimit.category_id)
                    .where(BudgetCategoryLimit.category_id == category.id)
                    .limit(1)
                ) is not None
                has_child_allocations = db.scalar(
                    select(BudgetChildAllocation.budget_period_id)
                    .where(BudgetChildAllocation.child_category_id == category.id)
                    .limit(1)
                ) is not None
                has_allocation_tags = db.scalar(
                    select(Transaction.id)
                    .where(Transaction.allocation_category_id == category.id)
                    .limit(1)
                ) is not None
                if (has_items or has_budget_limits
                        or has_child_allocations or has_allocation_tags):
                    raise SettingsValidationError(
                        "Category hierarchy/type cannot change after transaction or budget history exists"
                    )
            if has_children and parent_category_id is not None:
                raise SettingsValidationError(
                    "A Category with Subcategories must remain a root Category"
                )
            if has_children and tx_type is not category.tx_type:
                raise SettingsValidationError(
                    "A Parent Category type cannot change while it has Subcategories"
                )

            if tx_type is not CategoryType.ALLOCATION and db.scalar(
                select(CategoryAccountLink.id)
                .where(CategoryAccountLink.category_id == category.id)
                .limit(1)
            ) is not None:
                raise SettingsValidationError(
                    "Category has default-suggestion accounts; remove them before changing its type from Allocation"
                )
            if tx_type is not CategoryType.ALLOCATION and db.scalar(
                select(Transaction.id)
                .where(Transaction.allocation_category_id == category.id)
                .limit(1)
            ) is not None:
                raise SettingsValidationError(
                    "Category has tagged allocation movements; its type cannot change from Allocation"
                )
            if parent_category_id is not None:
                parent = db.get(Category, parent_category_id)
                if (
                    parent is None
                    or parent.parent_category_id is not None
                    or not _valid_parent_type(tx_type, parent.tx_type)
                    or not parent.active
                ):
                    raise SettingsValidationError(
                        "Subcategories require an active root Expense or Allocation Category"
                    )

            category.name = normalized_name
            category.tx_type = tx_type
            category.parent_category_id = parent_category_id
            db.flush()
    except IntegrityError as exc:
        raise SettingsValidationError(
            "A category with this name and type already exists"
        ) from exc


def delete_category(
    category_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise SettingsValidationError("Category does not exist")
        has_transaction_items = db.scalar(
            select(TransactionItem.id).where(TransactionItem.category_id == category_id).limit(1)
        )
        has_budget_limits = db.scalar(
            select(BudgetCategoryLimit.category_id)
            .where(BudgetCategoryLimit.category_id == category_id)
            .limit(1)
        )
        has_children = db.scalar(
            select(Category.id)
            .where(Category.parent_category_id == category_id)
            .limit(1)
        )
        has_child_allocations = db.scalar(
            select(BudgetChildAllocation.budget_period_id)
            .where(BudgetChildAllocation.child_category_id == category_id)
            .limit(1)
        )
        has_account_links = db.scalar(
            select(CategoryAccountLink.id)
            .where(CategoryAccountLink.category_id == category_id)
            .limit(1)
        )
        has_allocation_tags = db.scalar(
            select(Transaction.id)
            .where(Transaction.allocation_category_id == category_id)
            .limit(1)
        )
        if has_transaction_items or has_budget_limits or has_children or has_child_allocations or has_account_links or has_allocation_tags:
            raise SettingsValidationError(
                "Category is referenced; deactivate it instead of deleting it"
            )
        db.delete(category)


def delete_account(
    account_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise SettingsValidationError("Account does not exist")
        has_movements = db.scalar(
            select(AccountMovement.id).where(AccountMovement.account_id == account_id).limit(1)
        )
        has_goals = db.scalar(
            select(SavingsGoalAccount.savings_goal_id)
            .where(SavingsGoalAccount.account_id == account_id)
            .limit(1)
        )
        has_category_links = db.scalar(
            select(CategoryAccountLink.id)
            .where(CategoryAccountLink.account_id == account_id)
            .limit(1)
        )
        if has_movements or has_goals or has_category_links:
            raise SettingsValidationError(
                "Account is referenced by ledger history or a savings goal and cannot be deleted"
            )
        db.delete(account)


def update_budget_config(
    *,
    cycle_type: BudgetCycleType,
    payday_anchor: int | None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    budget_period_dates(
        cycle_type=cycle_type,
        payday_anchor=payday_anchor,
        reference_date=date.today(),
    )
    with session_factory.begin() as db:
        config = db.get(BudgetConfig, 1)
        if config is None:
            config = BudgetConfig(
                id=1,
                cycle_type=cycle_type,
                payday_anchor=payday_anchor,
                active=True,
            )
            db.add(config)
            db.flush()
        else:
            config.cycle_type = cycle_type
            config.payday_anchor = payday_anchor


def update_account_opening(
    account_id: int,
    *,
    opening_balance: int,
    opening_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if opening_balance < 0:
        raise SettingsValidationError("Opening balance cannot be negative")
    if not isinstance(opening_date, date):
        raise SettingsValidationError("Opening date is required")
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise SettingsValidationError("Account does not exist")
        has_movements = db.scalar(
            select(AccountMovement.id)
            .where(AccountMovement.account_id == account_id)
            .limit(1)
        )
        if has_movements:
            raise SettingsValidationError(
                "Opening balance and date cannot be changed after account movements exist"
            )
        account.opening_balance = opening_balance
        account.opening_date = opening_date


def update_account_settings(
    account_id: int,
    *,
    active: bool | None = None,
    is_reserved: bool | None = None,
    is_emergency_eligible: bool | None = None,
    description: str | None = None,
    update_description: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    normalized_description = (
        normalize_account_description(description)
        if update_description else None
    )
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise SettingsValidationError("Account does not exist")
        if is_reserved and account.kind is AccountKind.LIABILITY:
            raise SettingsValidationError("Only asset accounts can be reserved")
        if is_reserved is False:
            has_goals = db.scalar(
                select(SavingsGoalAccount.savings_goal_id)
                .join(
                    SavingsGoal,
                    SavingsGoal.id
                    == SavingsGoalAccount.savings_goal_id,
                )
                .where(SavingsGoalAccount.account_id == account_id,
                       SavingsGoal.active.is_(True))
                .limit(1)
            )
            if has_goals:
                raise SettingsValidationError(
                    "Account is linked to a savings goal; unlink or deactivate the goal before unreserving it"
                )
        if active is not None:
            account.active = active
        if is_reserved is not None:
            account.is_reserved = is_reserved
        if is_emergency_eligible is not None:
            account.is_emergency_eligible = is_emergency_eligible
        if update_description:
            account.description = normalized_description


ASSET_SUBTYPES = {"CASH", "CHECKING", "SAVINGS", "EWALLET", "SAVINGS_FUND"}
LIABILITY_SUBTYPES = {"CREDIT_CARD", "PERSONAL_DEBT", "PAYLATER", "LOAN"}


def update_account_details(
    account_id: int,
    *,
    name: str | None = None,
    subtype: str | None = None,
    is_reserved: bool | None = None,
    active: bool | None = None,
    description: str | None = None,
    update_description: bool = False,
    credit_limit: int | None = None,
    update_credit_limit: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    """Edit an account in place (Alex 20 Dec 2026).

    Name/subtype/reserved/active plus the optional description —
    kind, currency, opening balance and all ledger history are
    never touched, so balances and audit history survive an edit
    unchanged. ``update_description`` distinguishes "leave as is"
    from an explicit clear (blank -> None).
    """
    normalized_description = (
        normalize_account_description(description)
        if update_description else None
    )
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise SettingsValidationError("Account does not exist")
        if name is not None:
            normalized = name.strip()
            if not normalized:
                raise SettingsValidationError("Account name is required")
            clash = db.scalar(
                select(Account.id)
                .where(Account.name == normalized, Account.id != account_id)
                .limit(1)
            )
            if clash is not None:
                raise SettingsValidationError(
                    "Another account already uses that name")
            account.name = normalized
        if subtype is not None:
            allowed = (ASSET_SUBTYPES if account.kind is AccountKind.ASSET
                       else LIABILITY_SUBTYPES)
            if subtype not in allowed and subtype != account.subtype:
                raise SettingsValidationError(
                    "Subtype does not match the account kind")
            account.subtype = subtype
        if is_reserved is not None:
            if is_reserved and account.kind is AccountKind.LIABILITY:
                raise SettingsValidationError(
                    "Only asset accounts can be reserved")
            if is_reserved is False:
                has_goals = db.scalar(
                    select(SavingsGoalAccount.savings_goal_id)
                    .join(
                        SavingsGoal,
                        SavingsGoal.id
                        == SavingsGoalAccount.savings_goal_id,
                    )
                    .where(SavingsGoalAccount.account_id == account_id,
                           SavingsGoal.active.is_(True))
                    .limit(1)
                )
                if has_goals:
                    raise SettingsValidationError(
                        "Account is linked to a savings goal; unlink or "
                        "deactivate the goal before unreserving it")
            account.is_reserved = is_reserved
        if active is not None:
            account.active = active
        if update_description:
            account.description = normalized_description
        if update_credit_limit:
            account.credit_limit = normalize_credit_limit(
                credit_limit, kind=account.kind, subtype=account.subtype)
        elif account.subtype.upper() != "CREDIT_CARD":
            # Subtype moved away from Credit Card: limit no longer
            # applies, clear it instead of showing stale utilization.
            account.credit_limit = None


def update_category_active(
    category_id: int,
    *,
    active: bool,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise SettingsValidationError("Category does not exist")
        category.active = active

