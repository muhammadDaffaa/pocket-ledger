from datetime import date
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.models.domain import (
    Account,
    AccountKind,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
    SavingsGoal,
    SavingsGoalAccount,
    TransactionType,
)
from app.services.budgets import (
    BudgetValidationError,
    budget_period_dates,
    ensure_initial_budget_period,
    ensure_budget_period,
    initial_budget_period_dates,
    next_budget_period_dates,
)
from app.services.catalog import (
    count_budget_periods,
    count_transactions,
    get_budget_config,
    list_accounts,
    list_budget_periods,
    list_categories,
    list_transactions,
)
from app.services.kpis import (
    get_account_balances,
    get_cash_flow_months,
    get_kpis,
    get_spending_insights,
    get_financial_health,
)
from app.services.planning import (
    create_next_budget_period,
    create_savings_goal,
    delete_budget_period,
    delete_savings_goal,
    get_planning_summary,
    get_period_history_summaries,
    get_budget_health,
    get_deletable_budget_period_ids,
    get_savings_goal_lifecycle_permissions,
    get_spending_plan,
    list_savings_goals,
    set_savings_goal_allocation,
    update_savings_goal,
    update_savings_goal_active,
    update_savings_plan,
    update_parent_spending_plan,
    update_spending_plan,
)
from app.services.transactions import (
    IncomeEntryInput,
    ItemInput,
    PaymentInput,
    TransferEntryInput,
    TransactionValidationError,
    create_expense,
    create_income,
    create_income_batch,
    create_transfer,
    create_transfer_batch,
    create_liability_disbursement,
    create_liability_repayment,
    delete_transaction,
    get_transaction_delete_preview,
    TransactionDeleteMode,
    TransactionDeleteConflictError,
    preview_income_batch,
    preview_expense,
    preview_income,
    preview_transfer_batch,
    preview_transfer,
)
from app.services.settings import (
    AccountInput,
    CategoryInput,
    SettingsValidationError,
    create_account,
    create_accounts,
    create_category,
    create_categories,
    delete_account,
    delete_category,
    update_category,
    update_account_opening,
    update_account_settings,
    update_budget_config,
    update_category_active,
)

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def format_idr(amount: int) -> str:
    return f"Rp {amount:,.0f}".replace(",", ".")


templates.env.filters["idr"] = format_idr


def _set_flash(response, message: str, kind: str = "success"):
    """Queue a toast popup for the next page load (consumed by toast.js)."""
    response.set_cookie(
        "pl_flash",
        quote(json.dumps({"kind": kind, "message": message})),
        max_age=60,
        path="/",
        samesite="lax",
    )
    return response


def _flash_redirect(url: str, message: str, kind: str = "success"):
    return _set_flash(RedirectResponse(url=url, status_code=303), message, kind)


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _delete_error_response(
    request: Request,
    transaction_id: int,
    *,
    status_code: int,
    code: str,
    message: str,
):
    """Delete failure: JSON clients keep status+code; the browser form gets
    redirected back to History with a red error toast instead of a raw
    JSON error page."""
    if _wants_json(request):
        return JSONResponse(
            status_code=status_code,
            content={"code": code, "message": message, "details": None},
        )
    reason = message.rstrip(".")
    return _flash_redirect(
        "/transactions",
        f"Transaction #{transaction_id} could not be deleted: {reason}. "
        "Nothing was deleted.",
        kind="error",
    )


def _entity_name(session_factory, model, entity_id) -> str | None:
    try:
        with session_factory() as db:
            row = db.get(model, entity_id)
            return getattr(row, "name", None) if row is not None else None
    except Exception:
        return None


def _period_label(session_factory, budget_period_id) -> str:
    try:
        with session_factory() as db:
            period = db.get(BudgetPeriod, budget_period_id)
            if period is not None:
                return (
                    f"{period.start_date:%d %b %Y} → {period.end_date:%d %b %Y}"
                )
    except Exception:
        pass
    return f"period #{budget_period_id}"


def _cycle_context_for_date(
    actual_date: date,
    *,
    budget: dict | None,
    periods: list[dict],
) -> dict | None:
    matched = next(
        (
            period
            for period in periods
            if period["start_date"] <= actual_date <= period["end_date"]
        ),
        None,
    )
    if matched is not None:
        start_date, end_date = matched["start_date"], matched["end_date"]
    elif budget is not None and budget["active"]:
        start_date, end_date = budget_period_dates(
            cycle_type=BudgetCycleType(budget["cycle_type"]),
            payday_anchor=budget["payday_anchor"],
            reference_date=actual_date,
        )
    else:
        return None
    return {
        "start_date": start_date,
        "end_date": end_date,
        "label": f"{start_date.strftime('%d %b')} – {end_date.strftime('%d %b %Y')}",
    }


def _add_transaction_cycle_context(
    transactions: list[dict], *, session_factory: sessionmaker[Session]
) -> list[dict]:
    budget = get_budget_config(session_factory=session_factory)
    periods = list_budget_periods(limit=500, session_factory=session_factory)
    for transaction in transactions:
        if transaction["budget_period"] is None:
            transaction["cycle_context"] = _cycle_context_for_date(
                transaction["tx_date"], budget=budget, periods=periods
            )
    return transactions


def _transaction_cycle_context(
    actual_date: date,
    *,
    session_factory: sessionmaker[Session],
    planned_period_id: int | None = None,
    destination_account_id: int | None = None,
) -> dict:
    budget = get_budget_config(session_factory=session_factory)
    periods = list_budget_periods(limit=500, session_factory=session_factory)
    cycle = _cycle_context_for_date(actual_date, budget=budget, periods=periods)
    selected_period = next(
        (period for period in periods if period["id"] == planned_period_id),
        periods[0] if periods else None,
    )
    goal_name = None
    if destination_account_id is not None:
        with session_factory() as db:
            goal_name = db.scalar(
                select(SavingsGoal.name)
                .join(
                    SavingsGoalAccount,
                    SavingsGoalAccount.savings_goal_id == SavingsGoal.id,
                )
                .where(
                    SavingsGoalAccount.account_id
                    == destination_account_id,
                    SavingsGoal.active.is_(True),
                )
                .order_by(SavingsGoal.id)
                .limit(1)
            )

    selected_label = None
    warning = None
    if selected_period is not None:
        selected_label = (
            f"{selected_period['start_date'].strftime('%d %b')} – "
            f"{selected_period['end_date'].strftime('%d %b %Y')}"
        )
    if (
        goal_name
        and cycle is not None
        and selected_period is not None
        and (
            cycle["start_date"] != selected_period["start_date"]
            or cycle["end_date"] != selected_period["end_date"]
        )
    ):
        warning = (
            f"This Transfer will not count toward the Savings Plan for {selected_label} "
            "because its Actual Date is outside that cycle."
        )
    return {
        "cycle_label": cycle["label"] if cycle else None,
        "selected_cycle_label": selected_label,
        "goal_name": goal_name,
        "transfer_date": actual_date.strftime("%d %b %Y"),
        "warning": warning,
    }


@router.get("/")
def dashboard_page(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    today = date.today()
    start_date = date(today.year, today.month, 1)
    kpis = get_kpis(
        as_of=today,
        session_factory=session_factory,
    )
    account_balances = get_account_balances(session_factory=session_factory)
    cash_flow = get_cash_flow_months(as_of=today, session_factory=session_factory)
    spending_insights = get_spending_insights(as_of=today, session_factory=session_factory)
    periods = list_budget_periods(limit=1, session_factory=session_factory)
    budget_health = (
        get_budget_health(periods[0]["id"], session_factory=session_factory)
        if periods
        else {"period_id": None, "has_period": False, "parents": []}
    )
    financial_health = get_financial_health(as_of=today, session_factory=session_factory)
    recent = _add_transaction_cycle_context(
        list_transactions(session_factory=session_factory)[:8],
        session_factory=session_factory,
    )
    budget = get_budget_config(session_factory=session_factory)
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "active_page": "dashboard",
            "today": today,
            "period_start": start_date,
            "kpis": kpis,
            "account_balances": account_balances,
            "cash_flow": cash_flow,
            "spending_insights": spending_insights,
            "budget_health": budget_health,
            "financial_health": financial_health,
            "recent": recent,
            "budget": budget,
        },
    )


def _allocation_category_options(session_factory) -> list[dict]:
    categories = list_categories(
        tx_type=CategoryType.ALLOCATION,
        session_factory=session_factory,
    )
    names = {c["id"]: c["name"] for c in categories}
    # Parent may be an Expense root (Car Installment under
    # Transport), so resolve labels against all categories.
    all_names = {
        c["id"]: c["name"]
        for c in list_categories(session_factory=session_factory)
    }
    options = []
    for category in categories:
        parent_id = category["parent_category_id"]
        label = (
            f"{all_names[parent_id]} / {category['name']}"
            if parent_id in all_names
            else category["name"]
        )
        options.append({**category, "label": label})
    return sorted(options, key=lambda c: c["label"])


def _transaction_form_context(
    *,
    request: Request,
    session_factory: sessionmaker[Session],
    error_message: str | None = None,
    status_code: int = 200,
):
    today = date.today()
    budget = get_budget_config(session_factory=session_factory)
    periods = list_budget_periods(session_factory=session_factory)
    selected_period_id = periods[0]["id"] if periods else None
    return templates.TemplateResponse(
        request=request,
        name="transaction_form.html",
        status_code=status_code,
        context={
            "active_page": "new-transaction",
            "today": today,
            "accounts": list_accounts(session_factory=session_factory),
            "budget": budget,
            "expense_categories": list_categories(
                tx_type=CategoryType.EXPENSE,
                roots_only=True,
                session_factory=session_factory,
            ),
            "expense_subcategories": list_categories(
                tx_type=CategoryType.EXPENSE,
                children_only=True,
                session_factory=session_factory,
            ),
            "income_categories": list_categories(
                tx_type=CategoryType.INCOME,
                session_factory=session_factory,
            ),
            # Allocation picker options (transfer / repayment
            # only): every Allocation category incl. subcategories.
            "allocation_categories": _allocation_category_options(
                session_factory
            ),
            "periods": periods,
            "selected_period_id": selected_period_id,
            "cycle_context_url": "/transactions/cycle-context",
            "initial_cycle_context": _transaction_cycle_context(
                today,
                session_factory=session_factory,
                planned_period_id=selected_period_id,
            ),
            "error_message": error_message,
        },
    )


def _form_integer(form, name: str) -> int:
    raw_value = form.get(name)
    if raw_value in (None, ""):
        return 0
    try:
        return int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name.replace('_', ' ').capitalize()} must be a whole number") from exc


def _form_required_integer(form, name: str) -> int:
    raw_value = form.get(name)
    if raw_value in (None, ""):
        raise ValueError(f"{name.replace('_', ' ').capitalize()} is required")
    return _form_integer(form, name)


def parse_idr_integer(raw_value: str | None, *, field_name: str = "Amount") -> int:
    value = str(raw_value or "").strip()
    if not value:
        raise ValueError(f"{field_name} is required")
    if value[:2].lower() == "rp":
        value = value[2:].strip()
    if re.fullmatch(r"\d+", value):
        return int(value)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", value):
        return int(value.replace(".", ""))
    raise ValueError(f"{field_name} must be a whole Rupiah amount (for example 500.000)")


def _form_account_batch(form) -> list[AccountInput]:
    fields = {
        "name": form.getlist("name"),
        "kind": form.getlist("kind"),
        "subtype": form.getlist("subtype"),
        "opening_balance": form.getlist("opening_balance"),
        "opening_date": form.getlist("opening_date"),
    }
    descriptions = form.getlist("description")
    row_count = len(fields["name"])
    if row_count == 0 or any(len(values) != row_count for values in fields.values()):
        raise SettingsValidationError("Complete at least one account row")
    if descriptions and len(descriptions) != row_count:
        raise SettingsValidationError(
            "Complete a description field for every account row")

    accounts = []
    for index in range(row_count):
        raw_balance = fields["opening_balance"][index].strip()
        raw_date = fields["opening_date"][index].strip()
        if not raw_balance or not raw_date:
            raise SettingsValidationError("Opening balance and date are required")
        try:
            accounts.append(
                AccountInput(
                    name=fields["name"][index],
                    kind=AccountKind(fields["kind"][index]),
                    subtype=fields["subtype"][index],
                    opening_balance=int(raw_balance),
                    opening_date=date.fromisoformat(raw_date),
                    description=(
                        descriptions[index] if descriptions else None),
                )
            )
        except ValueError as exc:
            raise SettingsValidationError("Account row contains an invalid value") from exc
    return accounts


def _form_category_batch(form) -> list[CategoryInput]:
    names = form.getlist("name")
    types = form.getlist("tx_type")
    parent_ids = form.getlist("parent_category_id")
    if not names or len(names) != len(types):
        raise SettingsValidationError("Complete at least one category row")
    if parent_ids and len(parent_ids) != len(names):
        raise SettingsValidationError("Complete a Parent Category choice for every row")
    try:
        return [
            CategoryInput(
                name=name,
                tx_type=CategoryType(tx_type),
                parent_category_id=(
                    int(parent_id)
                    if parent_id
                    else None
                ),
            )
            for name, tx_type, parent_id in zip(
                names,
                types,
                parent_ids if parent_ids else [""] * len(names),
                strict=True,
            )
        ]
    except ValueError as exc:
        raise SettingsValidationError("Category row contains an invalid type") from exc


def _form_items(form) -> list[ItemInput]:
    category_ids = form.getlist("item_category_id")
    child_ids = form.getlist("item_child_category_id")
    amounts = form.getlist("item_amount")
    descriptions = form.getlist("item_description")
    count = max(
        len(category_ids),
        len(child_ids),
        len(amounts),
        len(descriptions),
    )
    items = []
    for index in range(count):
        category_id = category_ids[index] if index < len(category_ids) else ""
        child_id = child_ids[index] if index < len(child_ids) else ""
        amount = amounts[index] if index < len(amounts) else ""
        description = descriptions[index] if index < len(descriptions) else ""
        try:
            items.append(
                ItemInput(
                    category_id=int(category_id or 0),
                    amount=int(amount or 0),
                    description=description or None,
                    parent_category_id=int(category_id or 0)
                    if category_id
                    else None,
                )
            )
            if child_id:
                items[-1] = ItemInput(
                    category_id=int(child_id),
                    amount=int(amount or 0),
                    description=description or None,
                    parent_category_id=int(category_id or 0),
                )
        except ValueError as exc:
            raise ValueError("Item category and amount must be valid whole numbers") from exc
    return items


def _form_payments(form) -> list[PaymentInput]:
    account_ids = form.getlist("payment_account_id")
    amounts = form.getlist("payment_amount")
    count = max(len(account_ids), len(amounts))
    payments = []
    for index in range(count):
        account_id = account_ids[index] if index < len(account_ids) else ""
        amount = amounts[index] if index < len(amounts) else ""
        try:
            payments.append(
                PaymentInput(account_id=int(account_id or 0), amount=int(amount or 0))
            )
        except ValueError as exc:
            raise ValueError("Payment account and amount must be valid whole numbers") from exc
    return payments


def _form_income_batch(form) -> list[IncomeEntryInput]:
    fields = {
        "destination_account_id": form.getlist("batch_income_destination_account_id"),
        "counterparty": form.getlist("batch_income_source"),
        "category_id": form.getlist("batch_income_category_id"),
        "amount": form.getlist("batch_income_amount"),
    }
    row_count = len(fields["amount"])
    if row_count == 0 or any(len(values) != row_count for values in fields.values()):
        raise ValueError("Complete every Income row")
    try:
        return [
            IncomeEntryInput(
                destination_account_id=int(fields["destination_account_id"][index] or 0),
                counterparty=fields["counterparty"][index] or None,
                category_id=int(fields["category_id"][index] or 0),
                amount=int(fields["amount"][index] or 0),
            )
            for index in range(row_count)
        ]
    except ValueError as exc:
        raise ValueError("Income account, category and amount must be valid") from exc


def _form_transfer_batch(form) -> list[TransferEntryInput]:
    fields = {
        "source_account_id": form.getlist("batch_transfer_source_account_id"),
        "destination_account_id": form.getlist("batch_transfer_destination_account_id"),
        "amount": form.getlist("batch_transfer_amount"),
        "description": form.getlist("batch_transfer_description"),
    }
    allocation_ids = form.getlist("batch_transfer_allocation_category_id")
    row_count = len(fields["amount"])
    if row_count == 0 or any(len(values) != row_count for values in fields.values()):
        raise ValueError("Complete every Transfer row")
    if allocation_ids and len(allocation_ids) != row_count:
        raise ValueError("Complete every Transfer row")
    try:
        return [
            TransferEntryInput(
                source_account_id=int(fields["source_account_id"][index] or 0),
                destination_account_id=int(fields["destination_account_id"][index] or 0),
                amount=int(fields["amount"][index] or 0),
                description=fields["description"][index] or None,
                allocation_category_id=(
                    int(allocation_ids[index])
                    if allocation_ids and allocation_ids[index]
                    else None
                ),
            )
            for index in range(row_count)
        ]
    except ValueError as exc:
        raise ValueError("Transfer accounts and amount must be valid") from exc


def _preview_form(form, session_factory: sessionmaker[Session]) -> dict:
    tx_type = form.get("tx_type")
    if tx_type == TransactionType.EXPENSE.value:
        return preview_expense(
            budget_period_id=_form_integer(form, "budget_period_id"),
            items=_form_items(form),
            payments=_form_payments(form),
            session_factory=session_factory,
        )
    if tx_type == TransactionType.INCOME.value:
        if form.getlist("batch_income_amount"):
            return preview_income_batch(
                _form_income_batch(form), session_factory=session_factory
            )
        items = _form_items(form)
        return preview_income(
            destination_account_id=_form_integer(form, "destination_account_id"),
            received_amount=sum(item.amount for item in items),
            items=items,
            session_factory=session_factory,
        )
    if tx_type == TransactionType.TRANSFER.value:
        if form.getlist("batch_transfer_amount"):
            return preview_transfer_batch(
                _form_transfer_batch(form), session_factory=session_factory
            )
        return preview_transfer(
            source_account_id=_form_integer(form, "source_account_id"),
            destination_account_id=_form_integer(form, "destination_account_id"),
            amount=_form_integer(form, "transfer_amount"),
            session_factory=session_factory,
        )
    raise ValueError("Choose a transaction type")


@router.get("/transactions/new")
def new_transaction_page(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return _transaction_form_context(request=request, session_factory=session_factory)


@router.get("/transactions/cycle-context")
def transaction_cycle_context(
    tx_date: date,
    planned_period_id: int | None = None,
    destination_account_id: int | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return _transaction_cycle_context(
        tx_date,
        session_factory=session_factory,
        planned_period_id=planned_period_id,
        destination_account_id=destination_account_id,
    )


@router.post("/transactions/preview")
async def transaction_preview(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        impact = _preview_form(form, session_factory)
    except (TransactionValidationError, ValueError) as exc:
        return HTMLResponse(
            f'<p class="status-message status-error" role="alert">{escape(str(exc))}</p>',
            status_code=422,
        )
    return templates.TemplateResponse(
        request=request,
        name="partials/impact.html",
        context={"impact": impact},
    )


@router.post("/transactions")
async def save_transaction(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        tx_type = form.get("tx_type")
        tx_date = date.fromisoformat(str(form.get("tx_date", "")))
        if tx_type == TransactionType.EXPENSE.value:
            create_expense(
                tx_date=tx_date,
                budget_period_id=_form_integer(form, "budget_period_id"),
                items=_form_items(form),
                payments=_form_payments(form),
                counterparty=str(form.get("merchant") or "") or None,
                session_factory=session_factory,
            )
        elif tx_type == TransactionType.INCOME.value:
            if form.getlist("batch_income_amount"):
                create_income_batch(
                    tx_date=tx_date,
                    entries=_form_income_batch(form),
                    session_factory=session_factory,
                )
            else:
                items = _form_items(form)
                create_income(
                    tx_date=tx_date,
                    destination_account_id=_form_integer(form, "destination_account_id"),
                    received_amount=sum(item.amount for item in items),
                    items=items,
                    counterparty=str(form.get("source") or "") or None,
                    session_factory=session_factory,
                )
        elif tx_type == TransactionType.TRANSFER.value:
            if form.getlist("batch_transfer_amount"):
                create_transfer_batch(
                    tx_date=tx_date,
                    entries=_form_transfer_batch(form),
                    session_factory=session_factory,
                )
            else:
                create_transfer(
                    tx_date=tx_date,
                    source_account_id=_form_integer(form, "source_account_id"),
                    destination_account_id=_form_integer(form, "destination_account_id"),
                    amount=_form_integer(form, "transfer_amount"),
                    description=str(form.get("transfer_description") or "") or None,
                    allocation_category_id=(
                        _form_integer(form, "transfer_allocation_category_id")
                        or None
                    ),
                    session_factory=session_factory,
                )
        elif tx_type == "LIABILITY_REPAYMENT":
            create_liability_repayment(
                tx_date=tx_date,
                asset_account_id=_form_integer(form, "liability_repayment_asset_id"),
                liability_account_id=_form_integer(form, "liability_repayment_liability_id"),
                amount=_form_integer(form, "liability_repayment_amount"),
                description=str(form.get("liability_repayment_description") or "") or None,
                allocation_category_id=(
                    _form_integer(
                        form, "liability_repayment_allocation_category_id"
                    )
                    or None
                ),
                session_factory=session_factory,
            )
        elif tx_type == "LIABILITY_DISBURSEMENT":
            create_liability_disbursement(
                tx_date=tx_date,
                liability_account_id=_form_integer(form, "liability_disbursement_liability_id"),
                destination_asset_account_id=_form_integer(form, "liability_disbursement_asset_id"),
                amount=_form_integer(form, "liability_disbursement_amount"),
                description=str(form.get("liability_disbursement_description") or "") or None,
                session_factory=session_factory,
            )
        else:
            raise ValueError("Choose a transaction type")
    except (TransactionValidationError, ValueError) as exc:
        if request.headers.get("HX-Request") == "true":
            return HTMLResponse(
                f'<p class="status-message status-error" role="alert">{escape(str(exc))}</p>',
                status_code=422,
            )
        return _transaction_form_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )

    label = {
        TransactionType.EXPENSE.value: "Expense",
        TransactionType.INCOME.value: "Income",
        TransactionType.TRANSFER.value: "Transfer",
        "LIABILITY_REPAYMENT": "Liability repayment",
        "LIABILITY_DISBURSEMENT": "Liability disbursement",
    }.get(str(tx_type), "Transaction")
    message = f"{label} saved for {tx_date:%d %b %Y}. See it in History below."
    if request.headers.get("HX-Request") == "true":
        return _set_flash(
            Response(status_code=204, headers={"HX-Redirect": "/transactions"}),
            message,
        )
    return _flash_redirect("/transactions", message)


@router.post("/transactions/{transaction_id}/delete")
async def remove_transaction(
    transaction_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    raw_mode = str(form.get("mode") or "NORMAL")
    try:
        mode = TransactionDeleteMode(raw_mode)
        deleted = delete_transaction(
            transaction_id,
            mode=mode,
            expected_correction_id=(
                int(str(form.get("correction_id")))
                if str(form.get("correction_id") or "").strip()
                else None
            ),
            expected_referenced_transaction_id=(
                int(str(form.get("referenced_transaction_id")))
                if str(form.get("referenced_transaction_id") or "").strip()
                else None
            ),
            expected_related_movement_id=(
                int(str(form.get("related_movement_id")))
                if str(form.get("related_movement_id") or "").strip()
                else None
            ),
            session_factory=session_factory,
        )
    except TransactionDeleteConflictError as exc:
        return _delete_error_response(
            request, transaction_id,
            status_code=409, code="DELETE_CONFLICT", message=str(exc),
        )
    except TransactionValidationError as exc:
        return _delete_error_response(
            request, transaction_id,
            status_code=422, code="DELETE_VALIDATION_ERROR", message=str(exc),
        )
    except ValueError:
        return _delete_error_response(
            request, transaction_id,
            status_code=422,
            code="INVALID_DELETE_MODE",
            message=(
                f"Unknown delete mode '{raw_mode}' — "
                "refresh the page and try again"
            ),
        )
    if not deleted:
        return _delete_error_response(
            request, transaction_id,
            status_code=404,
            code="TRANSACTION_NOT_FOUND",
            message="Transaction not found (it may already have been deleted)",
        )
    if _wants_json(request):
        return JSONResponse(
            status_code=200,
            content={"deleted": True, "mode": raw_mode},
        )
    return _flash_redirect(
        "/transactions", f"Transaction #{transaction_id} deleted."
    )


@router.get("/transactions/{transaction_id}/delete-preview")
def transaction_delete_preview(
    transaction_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    try:
        preview = get_transaction_delete_preview(
            transaction_id,
            session_factory=session_factory,
        )
    except TransactionValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return preview.to_dict()


@router.get("/transactions")
def transaction_history_page(
    request: Request,
    start_date: str | None = None,
    end_date: str | None = None,
    tx_type: str | None = None,
    date_sort: str = "desc",
    page: int = 1,
    page_size: int = 10,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    try:
        start_date = date.fromisoformat(start_date.strip()) if start_date and start_date.strip() else None
        end_date = date.fromisoformat(end_date.strip()) if end_date and end_date.strip() else None
        tx_type = TransactionType(tx_type.strip()) if tx_type and tx_type.strip() else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid transaction history filter") from exc

    if date_sort not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail="Invalid transaction date sort")
    if page_size not in (5, 10, 25, 50):
        raise HTTPException(status_code=422, detail="Invalid transaction page size")
    page = max(page, 1)

    today = date.today()
    transaction_total = count_transactions(
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        session_factory=session_factory,
    )
    transaction_pages = max((transaction_total + page_size - 1) // page_size, 1)
    page = min(page, transaction_pages)
    transactions = _add_transaction_cycle_context(
        list_transactions(
            start_date=start_date,
            end_date=end_date,
            tx_type=tx_type,
            date_sort=date_sort,
            limit=page_size,
            offset=(page - 1) * page_size,
            session_factory=session_factory,
        ),
        session_factory=session_factory,
    )
    page_start = ((page - 1) * page_size + 1) if transaction_total else 0
    page_end = min(page * page_size, transaction_total)
    return templates.TemplateResponse(
        request=request,
        name="history.html",
        context={
            "active_page": "history",
            "today": today,
            "transactions": transactions,
            "start_date": start_date,
            "end_date": end_date,
            "selected_type": tx_type.value if tx_type else "",
            "date_sort": date_sort,
            "page": page,
            "page_size": page_size,
            "transaction_total": transaction_total,
            "transaction_pages": transaction_pages,
            "page_start": page_start,
            "page_end": page_end,
        },
    )


def _budgeting_context(
    *,
    request: Request,
    session_factory: sessionmaker[Session],
    error_message: str | None = None,
    status_code: int = 200,
    history_page: int = 1,
    edit_period: int | None = None,
    view_period_id: int | None = None,
    edit_section: str | None = None,
    parent_category_id: int | None = None,
    edit_goal_id: int | None = None,
):
    today = date.today()
    budget = get_budget_config(session_factory=session_factory)
    initial_cycle_dates = (
        initial_budget_period_dates(
            cycle_type=BudgetCycleType(budget["cycle_type"]),
            payday_anchor=budget["payday_anchor"],
            reference_date=today,
        )
        if budget is not None and budget["active"]
        else None
    )
    current_periods = list_budget_periods(
        start_date=today,
        end_date=today,
        limit=1,
        session_factory=session_factory,
    )
    current_period = current_periods[0] if current_periods else None
    latest_periods = list_budget_periods(limit=1, session_factory=session_factory)
    next_cycle_source = latest_periods[0] if latest_periods else None
    next_cycle_dates = None
    if budget is not None and budget["active"] and next_cycle_source is not None:
        next_cycle_dates = next_budget_period_dates(
            previous_end_date=next_cycle_source["end_date"],
            cycle_type=BudgetCycleType(budget["cycle_type"]),
            payday_anchor=budget["payday_anchor"],
        )
    eligible_periods = list_budget_periods(
        start_date=today,
        limit=500,
        session_factory=session_factory,
    )
    planning_period = current_period
    if planning_period is None and initial_cycle_dates is not None:
        planning_period = next(
            (
                period
                for period in eligible_periods
                if period["start_date"] == initial_cycle_dates[0]
            ),
            None,
        )
    edit_mode = False
    edit_spending = False
    edit_savings = False
    if edit_period is None and view_period_id is not None:
        candidate = next(
            (period for period in eligible_periods if period["id"] == view_period_id),
            None,
        )
        if candidate is not None and candidate["end_date"] >= today:
            planning_period = candidate
        else:
            error_message = "Historical Budget Periods are read-only."
    if edit_period is not None:
        candidate = next(
            (period for period in eligible_periods if period["id"] == edit_period),
            None,
        )
        if candidate is not None and candidate["end_date"] >= today:
            planning_period = candidate
            if edit_section not in (None, "spending", "savings"):
                error_message = "Choose Spending or Savings to edit."
            else:
                edit_mode = True
                edit_spending = edit_section in (None, "spending")
                edit_savings = edit_section in (None, "savings")
        else:
            error_message = "Historical Budget Periods are read-only."
    page_size = 12
    history_total = count_budget_periods(session_factory=session_factory)
    history_pages = max((history_total + page_size - 1) // page_size, 1)
    history_page = min(max(history_page, 1), history_pages)
    periods = list_budget_periods(
        limit=page_size,
        offset=(history_page - 1) * page_size,
        session_factory=session_factory,
    )
    deletable_period_ids = get_deletable_budget_period_ids(
        [period["id"] for period in periods], session_factory=session_factory
    )
    spending_plan = (
        get_spending_plan(planning_period["id"], session_factory=session_factory)
        if planning_period
        else None
    )
    selected_parent = None
    if spending_plan and spending_plan["categories"]:
        selected_parent = next(
            (
                category
                for category in spending_plan["categories"]
                if category["id"] == parent_category_id
            ),
            spending_plan["categories"][0],
        )
    planning_summary = (
        get_planning_summary(
            planning_period["id"],
            spending_plan=spending_plan,
            session_factory=session_factory,
        )
        if planning_period
        else {
            "planned_spending": 0,
            "planned_allocation": 0,
            "planned_saving": 0,
            "total_planned": 0,
        }
    )
    savings_goals = list_savings_goals(
        planning_period["id"] if planning_period else None,
        include_inactive=True,
        session_factory=session_factory,
    )
    for goal in savings_goals:
        goal.update(
            get_savings_goal_lifecycle_permissions(
                goal["id"], session_factory=session_factory
            )
        )
    savings_assets = [
        account
        for account in list_accounts(session_factory=session_factory)
        if account["kind"] == AccountKind.ASSET.value
    ]
    reassignment_assets = [
        account
        for account in list_accounts(include_balance=True, session_factory=session_factory)
        if account["kind"] == AccountKind.ASSET.value
    ]
    for goal in savings_goals:
        goal["reassignment_assets"] = reassignment_assets
    active_savings_goal_count = sum(1 for goal in savings_goals if goal["active"])
    history_summaries = get_period_history_summaries(
        [period["id"] for period in periods],
        session_factory=session_factory,
    )
    for period in periods:
        summary = history_summaries[period["id"]]
        period["plan"] = {"actual_spending": summary["actual_spending"]}
        period["planning_summary"] = summary
        period["lifecycle"] = (
            "Upcoming"
            if period["start_date"] > today
            else "Historical"
            if period["end_date"] < today
            else "Current"
        )
        period["editable"] = period["end_date"] >= today
        period["can_delete"] = period["id"] in deletable_period_ids
    return templates.TemplateResponse(
        request=request,
        name="budgeting.html",
        status_code=status_code,
        context={
            "active_page": "budgeting",
            "today": today,
            "budget": budget,
            "periods": periods,
            "history_page": history_page,
            "history_pages": history_pages,
            "current_period": current_period,
            "initial_cycle_dates": initial_cycle_dates,
            "next_cycle_source": next_cycle_source,
            "next_cycle_dates": next_cycle_dates,
            "planning_period": planning_period,
            "edit_mode": edit_mode,
            "edit_spending": edit_spending,
            "edit_savings": edit_savings,
            "edit_section": edit_section,
            "view_period_id": planning_period["id"] if planning_period else None,
            "eligible_period_ids": {period["id"] for period in eligible_periods},
            "spending_plan": spending_plan,
            "selected_parent": selected_parent,
            "planning_summary": planning_summary,
            "savings_goals": savings_goals,
            "active_savings_goal_count": active_savings_goal_count,
            "edit_goal_id": edit_goal_id,
            "savings_assets": savings_assets,
            "categories": [
                category
                for category in list_categories(
                    session_factory=session_factory
                )
                if category["tx_type"] in ("EXPENSE", "ALLOCATION")
            ],
            "error_message": error_message,
        },
    )


@router.get("/budgeting")
def budgeting_page(
    request: Request,
    history_page: int = 1,
    edit_period: int | None = None,
    view_period_id: int | None = None,
    edit_section: str | None = None,
    parent_category_id: int | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return _budgeting_context(
        request=request,
        session_factory=session_factory,
        history_page=history_page,
        edit_period=edit_period,
        view_period_id=view_period_id,
        edit_section=edit_section,
        parent_category_id=parent_category_id,
    )


@router.post("/budgeting/periods/current")
def create_current_budget_period(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    ensure_initial_budget_period(
        reference_date=date.today(), session_factory=session_factory
    )
    return _flash_redirect(
        "/budgeting",
        "Active budget period is ready. Set category ceilings below.",
    )


@router.post("/budgeting/periods/{previous_period_id}/next")
async def add_next_budget_period(
    previous_period_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        next_period_id = create_next_budget_period(
            previous_period_id,
            copy_previous_plan=str(form.get("copy_previous_plan", "true")).lower() == "true",
            session_factory=session_factory,
        )
    except BudgetValidationError as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        f"/budgeting?edit_period={next_period_id}",
        f"Next budget period created ({_period_label(session_factory, next_period_id)}). "
        "Review its ceilings and allocations below.",
    )


@router.post("/budgeting/config")
async def save_budget_config(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        cycle_type = BudgetCycleType(str(form.get("cycle_type", "")))
        raw_anchor = str(form.get("payday_anchor") or "").strip()
        anchor = int(raw_anchor) if raw_anchor else None
        update_budget_config(
            cycle_type=cycle_type,
            payday_anchor=anchor,
            session_factory=session_factory,
        )
    except (BudgetValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    cycle_label = (
        f"payday on day {anchor}"
        if cycle_type is BudgetCycleType.PAYDAY
        else "calendar month"
    )
    return _flash_redirect(
        "/budgeting",
        f"Budget cycle saved: {cycle_label}. It applies from the next period.",
    )


@router.post("/budgeting/periods/{budget_period_id}/delete")
async def remove_budget_period(
    budget_period_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    period_label = _period_label(session_factory, budget_period_id)
    try:
        delete_budget_period(budget_period_id, session_factory=session_factory)
    except BudgetValidationError as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/budgeting",
        f"Budget period {period_label} deleted, "
        "including its ceilings and allocations.",
    )


@router.post("/budgeting/periods/{budget_period_id}/spending-plan")
async def save_spending_plan(
    budget_period_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    selected_parent_id = form.get("parent_category_id")
    if selected_parent_id is not None:
        try:
            child_ids = form.getlist("child_category_id")
            child_amounts = form.getlist("child_amount")
            if len(child_ids) != len(child_amounts):
                raise ValueError("Submit an amount for every active Subcategory")
            parsed_child_ids = [int(child_id) for child_id in child_ids]
            if len(parsed_child_ids) != len(set(parsed_child_ids)):
                raise ValueError("Duplicate Subcategory in Spending Plan")
            parent_ceiling_value = parse_idr_integer(
                    str(
                        form.get("parent_ceiling")
                        or form.get("category_amount")
                        or "0"
                    ),
                    field_name="Budget Ceiling",
                )
            child_amount_values = {
                    child_id: parse_idr_integer(
                        amount,
                        field_name="Subcategory Allocation",
                    )
                    for child_id, amount in zip(
                        parsed_child_ids,
                        child_amounts,
                        strict=True,
                    )
                }
            # Auto ceiling, same semantics as the Mini App: filled
            # subcategories make the ceiling exactly their total;
            # a manual ceiling only applies when all are 0.
            allocated_total = sum(child_amount_values.values())
            ceiling_auto = allocated_total > 0
            effective_ceiling = (
                allocated_total if ceiling_auto else parent_ceiling_value
            )
            update_parent_spending_plan(
                budget_period_id,
                int(selected_parent_id),
                parent_ceiling=effective_ceiling,
                child_amounts=child_amount_values,
                session_factory=session_factory,
            )
        except (BudgetValidationError, ValueError) as exc:
            return _budgeting_context(
                request=request,
                session_factory=session_factory,
                error_message=str(exc),
                status_code=422,
                edit_period=budget_period_id,
                edit_section="spending",
                parent_category_id=int(selected_parent_id),
            )
        parent_name = (
            _entity_name(session_factory, Category, int(selected_parent_id))
            or f"category #{selected_parent_id}"
        )
        auto_note = (
            " (set from subcategory allocations)" if ceiling_auto else ""
        )
        return _flash_redirect(
            f"/budgeting?view_period_id={budget_period_id}",
            f"Ceiling {parent_name} {format_idr(effective_ceiling)}{auto_note} "
            f"saved for period "
            f"{_period_label(session_factory, budget_period_id)}; subcategory allocations "
            f"total {format_idr(sum(child_amount_values.values()))}.",
        )

    category_ids = form.getlist("category_id")
    amounts = form.getlist("category_amount")
    try:
        if not category_ids or len(category_ids) != len(amounts):
            raise ValueError("Submit a planned amount for every active Expense category")
        parsed_category_ids = [int(category_id) for category_id in category_ids]
        if len(set(parsed_category_ids)) != len(parsed_category_ids):
            raise ValueError("Duplicate Expense category in Spending Plan")
        category_amounts = {
            category_id: parse_idr_integer(amount, field_name="Planned Spending")
            for category_id, amount in zip(parsed_category_ids, amounts, strict=True)
        }
        update_spending_plan(
            budget_period_id,
            category_amounts=category_amounts,
            require_complete=True,
            session_factory=session_factory,
        )
    except (BudgetValidationError, ValueError, IndexError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_period=budget_period_id,
            edit_section="spending",
        )
    return _flash_redirect(
        f"/budgeting?view_period_id={budget_period_id}",
        f"Spending plan saved for period {_period_label(session_factory, budget_period_id)}: "
        f"{len(category_amounts)} category ceilings, total "
        f"{format_idr(sum(category_amounts.values()))}.",
    )


@router.post("/budgeting/periods/{budget_period_id}/savings-plan")
async def save_savings_plan(
    budget_period_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    goal_ids = form.getlist("goal_id")
    amounts = form.getlist("planned_amount")
    try:
        if len(goal_ids) != len(amounts):
            raise ValueError("Submit a planned amount for every active Savings Goal")
        parsed_goal_ids = [int(goal_id) for goal_id in goal_ids]
        if len(set(parsed_goal_ids)) != len(parsed_goal_ids):
            raise ValueError("Duplicate Savings Goal in Savings Plan")
        goal_amounts = {
            goal_id: parse_idr_integer(amount, field_name="Planned Saving")
            for goal_id, amount in zip(parsed_goal_ids, amounts, strict=True)
        }
        update_savings_plan(
            budget_period_id,
            goal_amounts=goal_amounts,
            session_factory=session_factory,
        )
    except (BudgetValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_period=budget_period_id,
            edit_section="savings",
        )
    return _flash_redirect(
        f"/budgeting?view_period_id={budget_period_id}",
        f"Savings plan saved for period {_period_label(session_factory, budget_period_id)}: "
        f"total planned {format_idr(sum(goal_amounts.values()))}.",
    )


@router.post("/budgeting/goals")
async def add_savings_goal(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        raw_target_date = str(form.get("target_date") or "").strip()
        create_savings_goal(
            name=str(form.get("name") or ""),
            account_ids=[
                int(value) for value in form.getlist("account_ids")
                if str(value).strip()
            ],
            account_id=(_form_integer(form, "account_id") or None),
            target_amount=_form_integer(form, "target_amount"),
            target_date=date.fromisoformat(raw_target_date) if raw_target_date else None,
            session_factory=session_factory,
        )
    except (BudgetValidationError, SettingsValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/budgeting",
        f"Savings goal {str(form.get('name') or '').strip()} added: target "
        f"{format_idr(_form_integer(form, 'target_amount'))}.",
    )


@router.post("/budgeting/goals/{goal_id}/edit")
async def edit_savings_goal(
    goal_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        raw_target_date = str(form.get("target_date") or "").strip()
        update_savings_goal(
            goal_id,
            name=str(form.get("name") or ""),
            account_ids=[
                int(value) for value in form.getlist("account_ids")
                if str(value).strip()
            ],
            account_id=(_form_integer(form, "account_id") or None),
            target_amount=_form_required_integer(form, "target_amount"),
            target_date=date.fromisoformat(raw_target_date) if raw_target_date else None,
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_goal_id=goal_id,
        )
    return _flash_redirect(
        "/budgeting",
        f"Savings goal {str(form.get('name') or '').strip()} saved: target "
        f"{format_idr(_form_required_integer(form, 'target_amount'))}.",
    )


@router.post("/budgeting/goals/{goal_id}/edit")
async def edit_savings_goal(
    goal_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        raw_target_date = str(form.get("target_date") or "").strip()
        update_savings_goal(
            goal_id,
            name=str(form.get("name") or ""),
            account_ids=[
                int(value) for value in form.getlist("account_ids")
                if str(value).strip()
            ],
            account_id=(_form_integer(form, "account_id") or None),
            target_amount=_form_required_integer(form, "target_amount"),
            target_date=date.fromisoformat(raw_target_date) if raw_target_date else None,
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_goal_id=goal_id,
        )
    return _flash_redirect(
        "/budgeting",
        f"Savings goal {str(form.get('name') or '').strip()} saved: target "
        f"{format_idr(_form_required_integer(form, 'target_amount'))}.",
    )


@router.post("/budgeting/goals/{goal_id}/allocation")
async def save_goal_allocation(
    goal_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    budget_period_id = _form_integer(form, "budget_period_id")
    try:
        set_savings_goal_allocation(
            goal_id,
            budget_period_id,
            planned_amount=_form_integer(form, "planned_amount"),
            session_factory=session_factory,
        )
    except (BudgetValidationError, SettingsValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_period=budget_period_id,
        )
    goal_name = _entity_name(session_factory, SavingsGoal, goal_id) or f"goal #{goal_id}"
    return _flash_redirect(
        f"/budgeting?edit_period={budget_period_id}",
        f"Allocation for {goal_name} saved: "
        f"{format_idr(_form_integer(form, 'planned_amount'))} for period "
        f"{_period_label(session_factory, budget_period_id)}.",
    )


@router.post("/budgeting/periods/{budget_period_id}/savings-plan")
async def save_savings_plan(
    budget_period_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    goal_ids = form.getlist("goal_id")
    amounts = form.getlist("planned_amount")
    try:
        if len(goal_ids) != len(amounts):
            raise ValueError("Submit a planned amount for every active Savings Goal")
        parsed_goal_ids = [int(goal_id) for goal_id in goal_ids]
        if len(set(parsed_goal_ids)) != len(parsed_goal_ids):
            raise ValueError("Duplicate Savings Goal in Savings Plan")
        goal_amounts = {
            goal_id: parse_idr_integer(amount, field_name="Planned Saving")
            for goal_id, amount in zip(parsed_goal_ids, amounts, strict=True)
        }
        update_savings_plan(
            budget_period_id,
            goal_amounts=goal_amounts,
            session_factory=session_factory,
        )
    except (BudgetValidationError, ValueError) as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
            edit_period=budget_period_id,
            edit_section="savings",
        )
    return _flash_redirect(
        f"/budgeting?view_period={budget_period_id}",
        f"Savings plan saved for period {_period_label(session_factory, budget_period_id)}: "
        f"total planned {format_idr(sum(goal_amounts.values()))}.",
    )


@router.post("/budgeting/goals/{goal_id}/active")
async def save_goal_active(
    goal_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        update_savings_goal_active(
            goal_id,
            active=str(form.get("active", "false")).lower() == "true",
            session_factory=session_factory,
        )
    except SettingsValidationError as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    goal_name = _entity_name(session_factory, SavingsGoal, goal_id) or f"goal #{goal_id}"
    is_active = str(form.get("active", "false")).lower() == "true"
    return _flash_redirect(
        "/budgeting",
        f"Savings goal {goal_name} {'activated' if is_active else 'deactivated'}.",
    )


@router.post("/budgeting/goals/{goal_id}/delete")
async def remove_savings_goal(
    goal_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    goal_name = _entity_name(session_factory, SavingsGoal, goal_id) or f"goal #{goal_id}"
    try:
        delete_savings_goal(goal_id, session_factory=session_factory)
    except SettingsValidationError as exc:
        return _budgeting_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect("/budgeting", f"Savings goal {goal_name} deleted.")


def _settings_context(
    *,
    request: Request,
    session_factory: sessionmaker[Session],
    error_message: str | None = None,
    status_code: int = 200,
):
    categories = list_categories(
        include_inactive=True, session_factory=session_factory
    )
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        status_code=status_code,
        context={
            "active_page": "settings",
            "today": date.today(),
            "accounts": list_accounts(
                include_inactive=True,
                include_balance=True,
                session_factory=session_factory,
            ),
            "categories": categories,
            "category_parents": [
                category
                for category in categories
                if category["active"] and category["parent_category_id"] is None
            ],
            "error_message": error_message,
        },
    )


@router.get("/settings")
def settings_page(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return _settings_context(request=request, session_factory=session_factory)


@router.post("/settings/categories")
async def add_category(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        create_category(
            name=str(form.get("name") or ""),
            tx_type=CategoryType(str(form.get("tx_type") or "")),
            parent_category_id=(
                int(str(form.get("parent_category_id")))
                if str(form.get("parent_category_id") or "").strip()
                else None
            ),
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/settings",
        f"Category {str(form.get('name') or '').strip()} added "
        f"({str(form.get('tx_type') or '').lower()}).",
    )


@router.post("/settings/categories/batch")
async def add_category_batch(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        batch = _form_category_batch(form)
        create_categories(batch, session_factory=session_factory)
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/settings", f"{len(batch)} categories added."
    )


@router.post("/settings/categories/{category_id}/delete")
async def remove_category(
    category_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    category_name = (
        _entity_name(session_factory, Category, category_id)
        or f"category #{category_id}"
    )
    try:
        delete_category(category_id, session_factory=session_factory)
    except SettingsValidationError as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/settings",
        f"Category {category_name} deleted or deactivated (history stays safe).",
    )


@router.post("/settings/accounts")
async def add_account(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        create_account(
            name=str(form.get("name") or ""),
            kind=AccountKind(str(form.get("kind") or "")),
            subtype=str(form.get("subtype") or ""),
            opening_balance=_form_integer(form, "opening_balance"),
            opening_date=date.fromisoformat(str(form.get("opening_date") or "")),
            is_reserved=str(form.get("is_reserved", "false")).lower() == "true",
            description=str(form.get("description") or "") or None,
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/settings",
        f"Account {str(form.get('name') or '').strip()} added "
        f"({str(form.get('kind') or '').lower()}, opening "
        f"{format_idr(_form_integer(form, 'opening_balance'))}).",
    )


@router.post("/settings/accounts/batch")
async def add_account_batch(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        batch = _form_account_batch(form)
        create_accounts(batch, session_factory=session_factory)
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect("/settings", f"{len(batch)} accounts added.")


@router.post("/settings/accounts/{account_id}/delete")
async def remove_account(
    account_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    account_name = (
        _entity_name(session_factory, Account, account_id)
        or f"account #{account_id}"
    )
    try:
        delete_account(account_id, session_factory=session_factory)
    except SettingsValidationError as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    return _flash_redirect(
        "/settings",
        f"Account {account_name} deleted or deactivated (history stays safe).",
    )


@router.post("/settings/accounts/{account_id}")
async def save_account_settings(
    account_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        raw_reserved = form.get("is_reserved")
        update_account_settings(
            account_id,
            active=str(form.get("active", "false")).lower() == "true",
            is_reserved=(
                str(raw_reserved).lower() == "true" if raw_reserved is not None else None
            ),
            description=str(form.get("description") or ""),
            update_description="description" in form,
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=f"Failed: {exc} Nothing was saved; your input is kept.",
            status_code=422,
        )
    account_name = (
        _entity_name(session_factory, Account, account_id)
        or f"account #{account_id}"
    )
    is_active = str(form.get("active", "false")).lower() == "true"
    return _flash_redirect(
        "/settings",
        f"Account {account_name} settings saved "
        f"({'active' if is_active else 'inactive'}).",
    )


@router.post("/settings/accounts/{account_id}/opening")
async def save_account_opening(
    account_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        update_account_opening(
            account_id,
            opening_balance=_form_required_integer(form, "opening_balance"),
            opening_date=date.fromisoformat(str(form.get("opening_date") or "")),
            session_factory=session_factory,
        )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=str(exc),
            status_code=422,
        )
    account_name = (
        _entity_name(session_factory, Account, account_id)
        or f"account #{account_id}"
    )
    return _flash_redirect(
        "/settings",
        f"Opening balance for {account_name} saved: "
        f"{format_idr(_form_required_integer(form, 'opening_balance'))}.",
    )


@router.post("/settings/categories/{category_id}/account-links")
async def link_category_account_web(
    category_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    from app.services.allocation import link_category_account

    form = await request.form()
    try:
        account_id = int(str(form.get("account_id") or ""))
        link_category_account(
            category_id, account_id, session_factory=session_factory
        )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=f"Failed: {exc} Nothing was saved.",
            status_code=422,
        )
    return _flash_redirect(
        "/settings",
        "Default suggestion saved: movements to that account will "
        "pre-select this allocation category (changeable per "
        "transaction).",
    )


@router.post(
    "/settings/categories/{category_id}/account-links/{account_id}/delete"
)
async def unlink_category_account_web(
    category_id: int,
    account_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    from app.services.allocation import unlink_category_account

    if not unlink_category_account(
        category_id, account_id, session_factory=session_factory
    ):
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message="Failed: that account has no default suggestion for this category.",
            status_code=422,
        )
    return _flash_redirect(
        "/settings", "Default suggestion removed. Tagged movements keep their allocation."
    )


@router.post("/settings/categories/{category_id}")
async def save_category_settings(
    category_id: int,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
):
    form = await request.form()
    try:
        if form.get("name") is None:
            update_category_active(
                category_id,
                active=str(form.get("active", "false")).lower() == "true",
                session_factory=session_factory,
            )
        else:
            raw_parent_id = str(form.get("parent_category_id") or "").strip()
            update_category(
                category_id,
                name=str(form.get("name") or ""),
                tx_type=CategoryType(str(form.get("tx_type") or "")),
                parent_category_id=int(raw_parent_id) if raw_parent_id else None,
                session_factory=session_factory,
            )
    except (SettingsValidationError, ValueError) as exc:
        return _settings_context(
            request=request,
            session_factory=session_factory,
            error_message=f"Failed: {exc} Nothing was saved; your input is kept.",
            status_code=422,
        )
    category_name = (
        str(form.get("name") or "").strip()
        or _entity_name(session_factory, Category, category_id)
        or f"category #{category_id}"
    )
    return _flash_redirect(
        "/settings", f"Category {category_name} settings saved."
    )