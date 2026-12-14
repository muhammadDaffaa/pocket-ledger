from datetime import date
import json
import re
from urllib.parse import unquote

from sqlalchemy import event, func, select
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_session_factory
from app.main import app
from app import web as web_module
from app.web import parse_idr_integer
from app.models.domain import (
    Account,
    AccountMovement,
    BalanceCorrection,
    AccountKind,
    BudgetCategoryLimit,
    BudgetChildAllocation,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
    Transaction,
    TransactionItem,
)
from app.services.kpis import get_kpis
from app.services.planning import create_savings_goal, get_spending_plan, set_savings_goal_allocation
from app.services.settings import create_account, create_category
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_expense,
    create_balance_correction,
    create_transfer,
    delete_transaction,
    TransactionDeleteConflictError,
)


def _flash_payload(response):
    cookie = response.headers.get("set-cookie", "")
    match = re.search(r"pl_flash=([^;]*)", cookie)
    assert match, f"no pl_flash cookie in {cookie!r}"
    return json.loads(unquote(match.group(1)))


@pytest.fixture
def web_client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_session_factory, None)


@pytest.mark.parametrize(
    "path",
    ["/", "/transactions", "/transactions/new", "/budgeting", "/settings"],
)
def test_existing_jinja_routes_remain_available(web_client, path):
    response = web_client.get(path)
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("entered", "expected"),
    [
        ("500000", 500_000),
        ("500.000", 500_000),
        ("Rp500.000", 500_000),
        ("Rp 500.000", 500_000),
        ("300000", 300_000),
        ("300.000", 300_000),
    ],
)
def test_idr_parser_accepts_integer_and_grouped_idr(entered, expected):
    assert parse_idr_integer(entered) == expected


@pytest.mark.parametrize("entered", ["500,000", "50.00", "500.0000", "-500.000", "1.000,00"])
def test_idr_parser_rejects_ambiguous_values(entered):
    with pytest.raises(ValueError, match="whole Rupiah"):
        parse_idr_integer(entered)


def test_dashboard_account_balance_empty_state(
    web_client, ledger, session_factory
):
    with session_factory.begin() as db:
        bank = db.get(Account, ledger["bank"])
        cash = db.get(Account, ledger["cash"])
        bank.active = False
        cash.active = False

    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "Account balances" in dashboard.text
    assert "No available accounts" in dashboard.text


def test_base_dashboard_transaction_and_history_pages_render(web_client, ledger):
    dashboard = web_client.get("/")
    form = web_client.get("/transactions/new")
    history = web_client.get("/transactions")
    budgeting = web_client.get("/budgeting")
    settings = web_client.get("/settings")
    assert dashboard.status_code == 200
    assert all(label in dashboard.text for label in (
        "Available Balance",
        "Current-month Income",
        "Current-month Expense",
        "Net Cash Flow",
        "Account balances",
    ))
    assert form.status_code == 200
    assert all(text in form.text for text in ("Actual date", "Budget cycle", "Merchant", "Paid from", "Expense total", "Allocated", "Remaining", "Impact preview"))
    assert all(mode in form.text for mode in ("Expense", "Income", "Transfer"))
    assert all(action in form.text for action in ("Add income", "Add transfer"))
    assert history.status_code == 200
    assert all(text in history.text for text in ("From", "To", "Type", "Apply filters"))
    assert budgeting.status_code == 200
    assert "Calendar Month" in " ".join(budgeting.text.split())
    assert settings.status_code == 200 and "Savings Account" in settings.text and "Categories" in settings.text
    assert web_client.get("/static/app.css").status_code == 200
    assert web_client.get("/static/app.js").status_code == 200
    assert web_client.get("/static/vendor/htmx.min.js").status_code == 200
    assert web_client.get("/static/favicon.svg").status_code == 200


def test_transaction_history_sort_and_pagination(
    web_client, ledger, session_factory
):
    for day in range(1, 7):
        create_expense(
            tx_date=date(2026, 11, day),
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["food"], 100 + day)],
            payments=[PaymentInput(ledger["bank"], 100 + day)],
            session_factory=session_factory,
        )

    newest = web_client.get(
        "/transactions",
        params={"date_sort": "desc", "page": 1, "page_size": 5},
    )
    assert newest.status_code == 200
    assert "Newest first" in newest.text
    assert "Showing 1–5 of 6" in newest.text
    assert "Next" in newest.text
    assert "page_size=5" in newest.text

    oldest = web_client.get(
        "/transactions",
        params={"date_sort": "asc", "page": 1, "page_size": 5},
    )
    assert oldest.status_code == 200
    assert "Oldest first" in oldest.text
    assert "01 Nov 2026" in oldest.text

    second = web_client.get(
        "/transactions",
        params={"date_sort": "asc", "page": 2, "page_size": 5},
    )
    assert second.status_code == 200
    assert "Showing 6–6 of 6" in second.text
    assert "Previous" in second.text

    invalid_sort = web_client.get(
        "/transactions",
        params={"date_sort": "sideways"},
    )
    assert invalid_sort.status_code == 422


def test_dashboard_renders_spending_insights(web_client, ledger):
    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "Spending insights" in dashboard.text
    assert "Top Spending Category" in dashboard.text or "No tracked Expense this month" in dashboard.text
    assert "spending-insights-section" in dashboard.text


def test_dashboard_renders_budget_health_empty_or_status(web_client, ledger):
    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "Budget health" in dashboard.text
    assert "budget-health-section" in dashboard.text
    assert "No Budget Cycle yet" in dashboard.text or "Healthy" in dashboard.text or "Approaching Limit" in dashboard.text or "Over Budget" in dashboard.text or "Neutral" in dashboard.text


def test_dashboard_renders_financial_health_and_goals(web_client, ledger):
    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "Financial health" in dashboard.text
    assert "Surplus" in dashboard.text
    assert "Surplus Rate" in dashboard.text
    assert "Cash Flow" in dashboard.text
    assert "Budget Summary" in dashboard.text
    assert "Financial goals" in dashboard.text
    assert "No Savings Goals yet" in dashboard.text or "Progress" in dashboard.text
    assert "NaN" not in dashboard.text
    assert "Infinity" not in dashboard.text


def test_dashboard_visual_semantic_classes_and_safe_chart(web_client, ledger):
    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "/static/app.css?v=20261203.uix03b" in dashboard.text
    assert "kpi-available" in dashboard.text
    assert "kpi-income" in dashboard.text
    assert "kpi-expense" in dashboard.text
    assert "kpi-net" in dashboard.text
    assert "cash-flow-chart" in dashboard.text
    assert "cash-flow-bar income" in dashboard.text
    assert "cash-flow-bar expense" in dashboard.text
    assert "cash-flow-net-zero" in dashboard.text
    assert "account-balance-positive" in dashboard.text
    assert "account-balance-zero" not in dashboard.text
    assert "NaN" not in dashboard.text
    assert "Infinity" not in dashboard.text


def test_dashboard_account_positive_negative_and_zero_visual_states(
    web_client, ledger, session_factory
):
    with session_factory.begin() as db:
        bank = db.get(Account, ledger["bank"])
        cash = db.get(Account, ledger["cash"])
        bank.opening_balance = 5_000
        cash.opening_balance = 1_000
    create_account(
        name="Zero visual asset",
        kind=AccountKind.ASSET,
        subtype="CASH",
        opening_balance=0,
        opening_date=date(2026, 12, 1),
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 12, 3),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=6_000,
        session_factory=session_factory,
    )

    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "account-balance-positive" in dashboard.text
    assert "account-balance-negative" in dashboard.text
    assert "account-balance-zero" in dashboard.text


def test_dashboard_renders_accessible_six_month_cash_flow(web_client, ledger):
    dashboard = web_client.get("/")
    assert dashboard.status_code == 200
    assert "Six-month cash flow" in dashboard.text
    assert "Jul 2026" in dashboard.text
    assert "Aug 2026" in dashboard.text
    assert "Sep 2026" in dashboard.text
    assert "Oct 2026" in dashboard.text
    assert "Nov 2026" in dashboard.text
    assert "Dec 2026" in dashboard.text
    assert 'aria-label="Six-month cash flow"' in dashboard.text
    assert "Common scale:" in dashboard.text


def test_savings_goal_target_and_cycle_plan_editors_are_distinct(
    web_client, ledger, session_factory
):
    goal_id = create_savings_goal(
        name="Below-target test",
        account_id=ledger["reserved"],
        target_amount=100,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        before_counts = (
            db.scalar(select(func.count()).select_from(Transaction)),
            db.scalar(select(func.count()).select_from(TransactionItem)),
            db.scalar(select(func.count()).select_from(AccountMovement)),
        )
        before_balance = db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        )

    overview = web_client.get("/budgeting")
    assert overview.status_code == 200
    assert 'aria-label="Edit Savings Plan"' in overview.text
    assert ">Edit Plan</span>" in overview.text
    assert "LONG-TERM GOAL" in overview.text
    assert "THIS BUDGET CYCLE" in overview.text
    normalized_overview = " ".join(overview.text.split())
    assert "Changes the long-term savings target. This does not change the current Budget Cycle plan." in normalized_overview
    assert "Goal reached" in overview.text
    assert "Exceeded target by Rp 400" in overview.text

    goal_form_start = overview.text.index(f'action="/budgeting/goals/{goal_id}/edit"')
    goal_form_end = overview.text.index("</form>", goal_form_start)
    goal_form = overview.text[goal_form_start:goal_form_end]
    assert "Target Amount" in goal_form
    assert "Planned This Cycle" not in goal_form

    savings_edit = web_client.get(
        "/budgeting",
        params={"edit_period": ledger["period"], "edit_section": "savings"},
    )
    assert savings_edit.status_code == 200
    assert 'id="savings-plan-form"' in savings_edit.text
    assert "Save Savings Plan" in savings_edit.text
    assert 'name="planned_amount"' in savings_edit.text

    with session_factory() as db:
        after_counts = (
            db.scalar(select(func.count()).select_from(Transaction)),
            db.scalar(select(func.count()).select_from(TransactionItem)),
            db.scalar(select(func.count()).select_from(AccountMovement)),
        )
        after_balance = db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        )
    assert after_counts == before_counts == (0, 0, 0)
    assert after_balance == before_balance == 500


def test_savings_goal_master_remains_visible_without_budget_cycle_and_has_cancel(
    web_client, ledger, session_factory
):
    goal_id = create_savings_goal(
        name="Cycle independent goal",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory.begin() as db:
        db.delete(db.get(BudgetPeriod, ledger["period"]))

    page = web_client.get("/budgeting")
    assert page.status_code == 200
    assert "Cycle independent goal" in page.text
    assert "No Savings Goals yet" not in page.text
    assert "No Budget Cycle selected" in page.text
    assert "Select or create a cycle to plan this cycle's contribution." in page.text
    assert "Add Savings Goal" in page.text
    assert f'action="/budgeting/goals/{goal_id}/edit"' in page.text
    assert page.text.count('<a class="button button-secondary" href="/budgeting">Cancel</a>') >= 2


def test_history_filters_accept_empty_values_and_apply_date_range_and_type(
    web_client, ledger
):
    for tx_date, source in (("2026-11-22", "In-window"), ("2026-11-24", "Out-of-window")):
        response = web_client.post(
            "/transactions",
            data={
                "tx_type": "INCOME",
                "tx_date": tx_date,
                "destination_account_id": str(ledger["bank"]),
                "source": source,
                "item_category_id": str(ledger["salary"]),
                "item_amount": "1000",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text

    empty_filters = web_client.get(
        "/transactions?start_date=&end_date=&tx_type="
    )
    assert empty_filters.status_code == 200
    assert "In-window" in empty_filters.text and "Out-of-window" in empty_filters.text

    filtered = web_client.get(
        "/transactions",
        params={
            "start_date": "2026-11-22",
            "end_date": "2026-11-22",
            "tx_type": "INCOME",
        },
    )
    assert filtered.status_code == 200
    assert "In-window" in filtered.text
    assert "Out-of-window" not in filtered.text
    assert web_client.get("/transactions?start_date=not-a-date").status_code == 422


def test_split_expense_impact_preview_and_hx_save(web_client, ledger, session_factory):
    expense = {
        "tx_type": "EXPENSE",
        "tx_date": "2026-11-23",
        "budget_period_id": str(ledger["period"]),
        "merchant": "Market",
        "item_category_id": [str(ledger["food"]), str(ledger["household"])],
        "item_amount": ["300", "200"],
        "payment_account_id": [str(ledger["bank"]), str(ledger["card"])],
        "payment_amount": ["300", "200"],
    }
    preview = web_client.post("/transactions/preview", data=expense)
    assert preview.status_code == 200
    assert "Rp 500" in preview.text
    assert "Rp -300" in preview.text
    assert "Rp 200" in preview.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0

    saved = web_client.post(
        "/transactions",
        data=expense,
        headers={"HX-Request": "true"},
    )
    assert saved.status_code == 204
    assert saved.headers["HX-Redirect"] == "/transactions"
    expense_history = web_client.get("/transactions", params={"tx_type": "EXPENSE"})
    income_history = web_client.get("/transactions", params={"tx_type": "INCOME"})
    assert "Market" in expense_history.text
    assert "Market" not in income_history.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 2
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 2
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.sum(AccountMovement.balance_delta)).where(AccountMovement.account_id == ledger["bank"])
        ) == 9_700


def test_split_mismatch_is_rejected_by_service_without_partial_write(web_client, ledger, session_factory):
    response = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-23",
            "budget_period_id": str(ledger["period"]),
            "item_category_id": str(ledger["food"]),
            "item_amount": "300",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "200",
        },
    )
    assert response.status_code == 422
    assert "must balance" in response.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_income_and_transfer_server_rendered_posts(web_client, ledger, session_factory):
    income = web_client.post(
        "/transactions",
        data={
            "tx_type": "INCOME",
            "tx_date": "2026-11-22",
            "destination_account_id": str(ledger["bank"]),
            "source": "Salary",
            "item_category_id": str(ledger["salary"]),
            "item_amount": "7000",
        },
        follow_redirects=False,
    )
    assert income.status_code == 303
    assert income.headers["location"] == "/transactions"

    transfer = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-24",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["reserved"]),
            "transfer_amount": "2500",
        },
        follow_redirects=False,
    )
    assert transfer.status_code == 303
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 2
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 3
        saved = db.scalars(select(Transaction).order_by(Transaction.id)).all()
        assert [transaction.budget_period_id for transaction in saved] == [None, None]
    history = web_client.get("/transactions")
    dashboard = web_client.get("/")
    assert history.status_code == dashboard.status_code == 200
    assert "25 Oct – 24 Nov 2026" in history.text
    assert "Context only" in history.text
    assert "25 Oct – 24 Nov 2026" in dashboard.text
    assert "Context only" in dashboard.text


def test_income_batch_creates_separate_transactions_atomically(
    web_client, ledger, session_factory
):
    response = web_client.post(
        "/transactions",
        data={
            "tx_type": "INCOME",
            "tx_date": "2026-11-22",
            "batch_income_destination_account_id": [
                str(ledger["bank"]),
                str(ledger["cash"]),
            ],
            "batch_income_source": ["Salary", "Gift"],
            "batch_income_category_id": [str(ledger["salary"])] * 2,
            "batch_income_amount": ["7000", "3000"],
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with session_factory() as db:
        transactions = db.scalars(select(Transaction).order_by(Transaction.id)).all()
        assert len(transactions) == 2
        assert [transaction.tx_type.value for transaction in transactions] == ["INCOME", "INCOME"]
        assert [transaction.budget_period_id for transaction in transactions] == [None, None]
        assert [transaction.counterparty for transaction in transactions] == ["Salary", "Gift"]
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 2
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 2


def test_transfer_batch_creates_separate_transactions_and_movements(
    web_client, ledger, session_factory
):
    response = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-24",
            "batch_transfer_source_account_id": [
                str(ledger["bank"]),
                str(ledger["bank"]),
            ],
            "batch_transfer_destination_account_id": [
                str(ledger["reserved"]),
                str(ledger["cash"]),
            ],
            "batch_transfer_amount": ["2500", "1500"],
            "batch_transfer_description": ["Savings", "Cash reserve"],
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with session_factory() as db:
        transactions = db.scalars(select(Transaction).order_by(Transaction.id)).all()
        assert len(transactions) == 2
        assert [transaction.tx_type.value for transaction in transactions] == ["TRANSFER", "TRANSFER"]
        assert [transaction.budget_period_id for transaction in transactions] == [None, None]
        assert [transaction.description for transaction in transactions] == ["Savings", "Cash reserve"]
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 4


@pytest.mark.parametrize(
    "tx_type",
    ["INCOME", "TRANSFER"],
)
def test_invalid_income_or_transfer_batch_writes_nothing(
    web_client, ledger, session_factory, tx_type
):
    if tx_type == "INCOME":
        batch_fields = {
            "batch_income_destination_account_id": [str(ledger["bank"])] * 2,
            "batch_income_source": ["Salary", "Gift"],
            "batch_income_category_id": [str(ledger["salary"])] * 2,
            "batch_income_amount": ["7000", "0"],
        }
    else:
        batch_fields = {
            "batch_transfer_source_account_id": [str(ledger["bank"])] * 2,
            "batch_transfer_destination_account_id": [
                str(ledger["reserved"]),
                str(ledger["bank"]),
            ],
            "batch_transfer_amount": ["2500", "1500"],
            "batch_transfer_description": ["Savings", "Invalid self transfer"],
        }
    response = web_client.post(
        "/transactions",
        data={"tx_type": tx_type, "tx_date": "2026-11-24", **batch_fields},
    )
    assert response.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_income_batch_preview_is_read_only(web_client, ledger, session_factory):
    response = web_client.post(
        "/transactions/preview",
        data={
            "tx_type": "INCOME",
            "batch_income_destination_account_id": [str(ledger["bank"])] * 2,
            "batch_income_source": ["Salary", "Gift"],
            "batch_income_category_id": [str(ledger["salary"])] * 2,
            "batch_income_amount": ["7000", "3000"],
        },
    )
    assert response.status_code == 200
    assert "Rp 10.000" in response.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_transaction_delete_removes_ledger_rows_and_restores_balance(
    web_client, ledger, session_factory
):
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-23",
            "budget_period_id": str(ledger["period"]),
            "merchant": "Market",
            "item_category_id": str(ledger["food"]),
            "item_amount": "300",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "300",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    history = web_client.get("/transactions")
    assert "<th>Action</th>" in history.text
    assert 'aria-label="Delete transaction"' in history.text
    assert 'aria-label="Edit transaction"' not in history.text
    assert "/transactions/1/edit" not in history.text
    assert 'data-delete-url="/transactions/1/delete"' in history.text
    assert "Delete this transaction?" in history.text
    assert "Market" in history.text
    assert "23 Nov 2026" in history.text
    normalized_history = " ".join(history.text.split())
    assert "Account balances and reports will be recalculated." in normalized_history
    assert "This action cannot be undone." in normalized_history
    assert 'data-delete-cancel' in history.text
    assert 'Cancel' in history.text
    assert '<button class="button button-danger" type="submit">Delete</button>' in history.text
    assert 'method="post"' in history.text

    deleted = web_client.post("/transactions/1/delete", follow_redirects=False)
    assert deleted.status_code == 303
    assert deleted.headers["location"] == "/transactions"
    flash = _flash_payload(deleted)
    assert flash["kind"] == "success"
    assert "Transaction #1 deleted" in flash["message"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 10_000
    # Browser form retry: back to History with a red error toast, not a
    # raw JSON error page.
    repeated = web_client.post("/transactions/1/delete", follow_redirects=False)
    assert repeated.status_code == 303
    assert repeated.headers["location"] == "/transactions"
    flash = _flash_payload(repeated)
    assert flash["kind"] == "error"
    assert "Transaction #1 could not be deleted" in flash["message"]
    assert "Nothing was deleted" in flash["message"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_transaction_delete_missing_redirects_with_error_toast(web_client):
    response = web_client.post("/transactions/999/delete", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/transactions"
    flash = _flash_payload(response)
    assert flash["kind"] == "error"
    assert "Transaction #999 could not be deleted" in flash["message"]
    assert "not found" in flash["message"]
    assert "Nothing was deleted" in flash["message"]


def test_transaction_delete_missing_json_client_keeps_404(web_client):
    response = web_client.post(
        "/transactions/999/delete", headers={"accept": "application/json"}
    )
    assert response.status_code == 404
    assert response.json()["code"] == "TRANSACTION_NOT_FOUND"


def test_transaction_delete_invalid_mode_ui_toast_and_json_422(web_client):
    ui = web_client.post(
        "/transactions/1/delete",
        data={"mode": "NOPE"},
        follow_redirects=False,
    )
    assert ui.status_code == 303
    flash = _flash_payload(ui)
    assert flash["kind"] == "error"
    assert "could not be deleted" in flash["message"]
    assert "Nothing was deleted" in flash["message"]

    api = web_client.post(
        "/transactions/1/delete",
        data={"mode": "NOPE"},
        headers={"accept": "application/json"},
    )
    assert api.status_code == 422
    assert api.json()["code"] == "INVALID_DELETE_MODE"
    assert "Unknown delete mode 'NOPE'" in api.json()["message"]


def test_transaction_delete_conflict_ui_toast_and_json_409(
    web_client, monkeypatch
):
    def conflict(*args, **kwargs):
        raise TransactionDeleteConflictError(
            "Transaction is linked to a balance correction"
        )

    monkeypatch.setattr(web_module, "delete_transaction", conflict)
    ui = web_client.post("/transactions/7/delete", follow_redirects=False)
    assert ui.status_code == 303
    assert ui.headers["location"] == "/transactions"
    flash = _flash_payload(ui)
    assert flash["kind"] == "error"
    assert "Transaction #7 could not be deleted" in flash["message"]
    assert "linked to a balance correction" in flash["message"]
    assert "Nothing was deleted" in flash["message"]

    api = web_client.post(
        "/transactions/7/delete", headers={"accept": "application/json"}
    )
    assert api.status_code == 409
    assert api.json()["code"] == "DELETE_CONFLICT"


def test_txdel_web_preview_and_correction_only_delete(
    web_client, ledger, session_factory
):
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "item_category_id": str(ledger["food"]),
            "item_amount": "100",
            "payment_account_id": str(ledger["card"]),
            "payment_amount": "100",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction = db.scalar(
            select(Transaction).order_by(Transaction.id.desc())
        )
        related_transaction_id = transaction.id
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_transaction_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=date(2026, 11, 27),
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL web",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_transaction_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    preview = web_client.get(
        f"/transactions/{related_transaction_id}/delete-preview"
    )
    assert preview.status_code == 200
    assert preview.json()["has_balance_correction"] is True
    assert preview.json()["correction_transaction_id"] == correction_id

    deleted = web_client.post(
        f"/transactions/{related_transaction_id}/delete",
        data={
            "mode": "CORRECTION_ONLY",
            "correction_id": str(preview.json()["correction_id"]),
            "referenced_transaction_id": str(related_transaction_id),
            "related_movement_id": str(movement.id),
        },
        headers={"accept": "application/json"},
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    with session_factory() as db:
        assert db.get(Transaction, related_transaction_id) is not None
        assert db.get(Transaction, correction_id) is None


def test_txdel_delete_modal_and_hit_target_markup(web_client):
    history = web_client.get("/transactions")
    assert 'id="linked-delete-dialog"' in history.text
    assert 'data-linked-correction-only' in history.text
    assert 'data-linked-delete-both' in history.text
    assert 'data-linked-delete-cancel' in history.text
    css = web_client.get("/static/history.css")
    assert css.status_code == 200
    assert "position: fixed" in css.text
    assert "left: 50%" in css.text
    assert "top: 50%" in css.text
    assert "transform: translate(-50%, -50%)" in css.text
    assert "margin: 0" in css.text
    assert "inline-size: 36px" in css.text


def test_delete_split_expense_restores_budget_balances_and_kpis(
    web_client, ledger, session_factory
):
    baseline_kpis = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    baseline_plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "merchant": "Split Market",
            "item_category_id": [str(ledger["food"]), str(ledger["household"])],
            "item_amount": ["400", "100"],
            "payment_account_id": [str(ledger["bank"]), str(ledger["card"])],
            "payment_amount": ["300", "200"],
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        bank = db.get(Account, ledger["bank"])
        card = db.get(Account, ledger["card"])
        assert bank.opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 9_700
        assert card.opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["card"]
            )
        ) == 1_200
    before_delete_plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    assert before_delete_plan["actual_spending"] == 500
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ).spending == 500

    deleted = web_client.post(
        f"/transactions/{transaction_id}/delete", follow_redirects=False
    )
    assert deleted.status_code == 303
    assert get_spending_plan(ledger["period"], session_factory=session_factory)["actual_spending"] == 0
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == baseline_kpis
    assert get_spending_plan(
        ledger["period"], session_factory=session_factory
    )["planned_spending"] == baseline_plan["planned_spending"]
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 10_000
        assert db.get(Account, ledger["card"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["card"]
            )
        ) == 1_000
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == ledger["period"]
            )
        ) == 0


def test_transaction_delete_preserves_unrelated_ledger_and_master_rows(
    web_client, ledger, session_factory
):
    income = web_client.post(
        "/transactions",
        data={
            "tx_type": "INCOME", "tx_date": "2026-11-22",
            "destination_account_id": str(ledger["cash"]), "source": "Unrelated salary",
            "item_category_id": str(ledger["salary"]), "item_amount": "1000",
        },
        follow_redirects=False,
    )
    transfer = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER", "tx_date": "2026-11-23",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["cash"]),
            "transfer_amount": "250", "transfer_description": "Unrelated transfer",
        },
        follow_redirects=False,
    )
    expense = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE", "tx_date": "2026-11-24",
            "budget_period_id": str(ledger["period"]), "merchant": "Delete this only",
            "item_category_id": str(ledger["food"]), "item_amount": "100",
            "payment_account_id": str(ledger["bank"]), "payment_amount": "100",
        },
        follow_redirects=False,
    )
    assert income.status_code == transfer.status_code == expense.status_code == 303

    with session_factory() as db:
        deleted_id = db.scalar(
            select(Transaction.id).where(Transaction.tx_type == "EXPENSE")
        )
        before_transactions = db.execute(
            select(Transaction.__table__).where(Transaction.id != deleted_id).order_by(Transaction.id)
        ).all()
        before_items = db.execute(
            select(TransactionItem.__table__).where(
                TransactionItem.transaction_id != deleted_id
            ).order_by(TransactionItem.id)
        ).all()
        before_movements = db.execute(
            select(AccountMovement.__table__).where(
                AccountMovement.transaction_id != deleted_id
            ).order_by(AccountMovement.id)
        ).all()
        before_accounts = db.execute(select(Account.__table__).order_by(Account.id)).all()
        before_categories = db.execute(select(Category.__table__).order_by(Category.id)).all()
        before_periods = db.execute(select(BudgetPeriod.__table__).order_by(BudgetPeriod.id)).all()

    response = web_client.post(f"/transactions/{deleted_id}/delete", follow_redirects=False)
    assert response.status_code == 303
    with session_factory() as db:
        assert db.execute(select(Transaction.__table__).order_by(Transaction.id)).all() == before_transactions
        assert db.execute(select(TransactionItem.__table__).order_by(TransactionItem.id)).all() == before_items
        assert db.execute(select(AccountMovement.__table__).order_by(AccountMovement.id)).all() == before_movements
        assert db.execute(select(Account.__table__).order_by(Account.id)).all() == before_accounts
        assert db.execute(select(Category.__table__).order_by(Category.id)).all() == before_categories
        assert db.execute(select(BudgetPeriod.__table__).order_by(BudgetPeriod.id)).all() == before_periods
        assert db.scalar(select(func.count()).select_from(Transaction)) == 2
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 3


def test_delete_income_restores_account_and_kpis(web_client, ledger, session_factory):
    baseline = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "INCOME",
            "tx_date": "2026-11-22",
            "destination_account_id": str(ledger["bank"]),
            "source": "Salary",
            "item_category_id": str(ledger["salary"]),
            "item_amount": "7000",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 17_000

    assert web_client.post(
        f"/transactions/{transaction_id}/delete", follow_redirects=False
    ).status_code == 303
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == baseline
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 10_000
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_delete_asset_transfer_restores_both_accounts_without_kpi_change(
    web_client, ledger, session_factory
):
    baseline = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-24",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["cash"]),
            "transfer_amount": "1500",
            "transfer_description": "Cash withdrawal",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 2
    assert web_client.post(
        f"/transactions/{transaction_id}/delete", follow_redirects=False
    ).status_code == 303
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == baseline
    with session_factory() as db:
        for account_id, expected in ((ledger["bank"], 10_000), (ledger["cash"], 2_000)):
            account = db.get(Account, account_id)
            balance = account.opening_balance + db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                    AccountMovement.account_id == account_id
                )
            )
            assert balance == expected
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_delete_savings_transfer_recalculates_goal_actual_and_available_money(
    web_client, ledger, session_factory
):
    goal_id = create_savings_goal(
        name="Delete Savings",
        account_id=ledger["reserved"],
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=1_000, session_factory=session_factory
    )
    baseline = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-26",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["reserved"]),
            "transfer_amount": "1000",
            "transfer_description": "Savings",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        actual_before = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
            .join(Transaction, Transaction.id == AccountMovement.transaction_id)
            .where(
                Transaction.tx_type == "TRANSFER",
                Transaction.tx_date >= date(2026, 11, 25),
                Transaction.tx_date <= date(2026, 12, 24),
                AccountMovement.account_id == ledger["reserved"],
                AccountMovement.role == "DESTINATION",
            )
        )
        current_saved_before = db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        )
    assert actual_before == 1_000
    assert current_saved_before == 1_500

    assert web_client.post(
        f"/transactions/{transaction_id}/delete", follow_redirects=False
    ).status_code == 303
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == baseline
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0
        assert db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
            .join(Transaction, Transaction.id == AccountMovement.transaction_id)
            .where(
                Transaction.tx_type == "TRANSFER",
                Transaction.tx_date >= date(2026, 11, 25),
                Transaction.tx_date <= date(2026, 12, 24),
                AccountMovement.account_id == ledger["reserved"],
                AccountMovement.role == "DESTINATION",
            )
        ) == 0
        assert db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        ) == 500
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 10_000


def test_delete_credit_card_repayment_restores_bank_and_liability(web_client, ledger, session_factory):
    baseline = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-24",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["card"]),
            "transfer_amount": "300",
            "transfer_description": "Card repayment",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        card = db.get(Account, ledger["card"])
        assert card.opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["card"]
            )
        ) == 700
    assert web_client.post(
        f"/transactions/{transaction_id}/delete", follow_redirects=False
    ).status_code == 303
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == baseline
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["bank"]
            )
        ) == 10_000
        assert db.get(Account, ledger["card"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["card"]
            )
        ) == 1_000
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0


def test_transaction_delete_rollback_preserves_all_rows_and_financial_state(
    web_client, ledger, session_factory
):
    goal_id = create_savings_goal(
        name="Rollback Savings",
        account_id=ledger["reserved"],
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=500, session_factory=session_factory
    )
    saved = web_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-26",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["reserved"]),
            "transfer_amount": "500",
            "transfer_description": "Existing savings",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    created = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "merchant": "Rollback Market",
            "item_category_id": [str(ledger["food"]), str(ledger["household"])],
            "item_amount": ["400", "100"],
            "payment_account_id": [str(ledger["bank"]), str(ledger["card"])],
            "payment_amount": ["300", "200"],
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        transaction_id = db.scalar(select(Transaction.id))
        before_rows = {
            Transaction: db.execute(select(Transaction.__table__).order_by(Transaction.id)).all(),
            TransactionItem: db.execute(select(TransactionItem.__table__).order_by(TransactionItem.id)).all(),
            AccountMovement: db.execute(select(AccountMovement.__table__).order_by(AccountMovement.id)).all(),
        }
        before_balances = {
            account_id: db.get(Account, account_id).opening_balance + db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                    AccountMovement.account_id == account_id
                )
            )
            for account_id in (ledger["bank"], ledger["card"])
        }
    before_kpis = get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    before_actual = get_spending_plan(
        ledger["period"], session_factory=session_factory
    )["actual_spending"]
    with session_factory() as db:
        before_savings_actual = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
            .join(Transaction, Transaction.id == AccountMovement.transaction_id)
            .where(
                Transaction.tx_type == "TRANSFER",
                Transaction.tx_date >= date(2026, 11, 25),
                Transaction.tx_date <= date(2026, 12, 24),
                AccountMovement.account_id == ledger["reserved"],
                AccountMovement.role == "DESTINATION",
            )
        )
        before_current_saved = db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        )
    assert before_savings_actual == 500
    assert before_current_saved == 1_000

    engine = session_factory.kw["bind"]

    def fail_before_transaction_delete(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("DELETE FROM TRANSACTIONS"):
            raise RuntimeError("forced delete failure")

    event.listen(engine, "before_cursor_execute", fail_before_transaction_delete)
    try:
        with pytest.raises(RuntimeError, match="forced delete failure"):
            delete_transaction(transaction_id, session_factory=session_factory)
    finally:
        event.remove(engine, "before_cursor_execute", fail_before_transaction_delete)

    with session_factory() as db:
        assert db.execute(select(Transaction.__table__).order_by(Transaction.id)).all() == before_rows[Transaction]
        assert db.execute(select(TransactionItem.__table__).order_by(TransactionItem.id)).all() == before_rows[TransactionItem]
        assert db.execute(select(AccountMovement.__table__).order_by(AccountMovement.id)).all() == before_rows[AccountMovement]
        after_balances = {
            account_id: db.get(Account, account_id).opening_balance + db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                    AccountMovement.account_id == account_id
                )
            )
            for account_id in (ledger["bank"], ledger["card"])
        }
        assert after_balances == before_balances
        assert db.scalar(
            select(func.count()).select_from(TransactionItem).where(
                ~select(Transaction.id).where(Transaction.id == TransactionItem.transaction_id).exists()
            )
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(AccountMovement).where(
                ~select(Transaction.id).where(Transaction.id == AccountMovement.transaction_id).exists()
            )
        ) == 0
    assert get_kpis(
        start_date=date(2026, 11, 1), end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ) == before_kpis
    assert get_spending_plan(
        ledger["period"], session_factory=session_factory
    )["actual_spending"] == before_actual
    with session_factory() as db:
        assert db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
            .join(Transaction, Transaction.id == AccountMovement.transaction_id)
            .where(
                Transaction.tx_type == "TRANSFER",
                Transaction.tx_date >= date(2026, 11, 25),
                Transaction.tx_date <= date(2026, 12, 24),
                AccountMovement.account_id == ledger["reserved"],
                AccountMovement.role == "DESTINATION",
            )
        ) == before_savings_actual
        assert db.get(Account, ledger["reserved"]).opening_balance + db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == ledger["reserved"]
            )
        ) == before_current_saved


def test_budget_cycle_and_category_plan_are_editable(web_client, ledger, session_factory):
    updated_cycle = web_client.post(
        "/budgeting/config",
        data={"cycle_type": "CALENDAR_MONTH", "payday_anchor": ""},
        follow_redirects=False,
    )
    assert updated_cycle.status_code == 303
    with session_factory() as db:
        config = db.get(BudgetConfig, 1)
        assert config.cycle_type is BudgetCycleType.CALENDAR_MONTH
        assert config.payday_anchor is None

    plan = web_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["60000", "40000"],
        },
        follow_redirects=False,
    )
    assert plan.status_code == 303
    with session_factory() as db:
        period = db.get(BudgetPeriod, ledger["period"])
        assert {limit.category_id: limit.amount_limit for limit in period.category_limits} == {
            ledger["food"]: 60_000,
            ledger["household"]: 40_000,
        }
    budgeting = web_client.get("/budgeting")
    assert "Planned Spending" in budgeting.text
    assert "name=\"overall_budget\"" not in budgeting.text


def test_h05_budgeting_overview_opens_one_atomic_parent_editor(
    web_client, ledger, session_factory
):
    susu = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    pampers = create_category(
        name="Pampers",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )

    page = web_client.get(
        "/budgeting",
        params={
            "edit_period": ledger["period"],
            "edit_section": "spending",
            "parent_category_id": ledger["food"],
        },
    )
    assert page.status_code == 200
    assert 'data-budget-category-selector' in page.text
    assert page.text.count('name="category_amount" data-idr-value') == 1
    assert "Susu" in page.text and "Pampers" in page.text
    assert "Allocated" in page.text and "Unallocated" in page.text

    # Auto ceiling: manual 100000 with 110000 allocated normalizes
    # to the subcategory total instead of rejecting.
    normalized = web_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "parent_category_id": str(ledger["food"]),
            "category_amount": "100000",
            "child_category_id": [str(susu), str(pampers)],
            "child_amount": ["80000", "30000"],
        },
        follow_redirects=False,
    )
    assert normalized.status_code == 303
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (ledger["period"], ledger["food"])
        ).amount_limit == 110_000
    locked_page = web_client.get(
        "/budgeting",
        params={
            "edit_period": ledger["period"],
            "edit_section": "spending",
            "parent_category_id": ledger["food"],
        },
    )
    assert "auto = total of subcategories, locked" in locked_page.text
    assert "readonly" in locked_page.text

    saved = web_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "parent_category_id": str(ledger["food"]),
            "category_amount": "1500000",
            "child_category_id": [str(susu), str(pampers)],
            "child_amount": ["500000", "700000"],
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit,
            (ledger["period"], ledger["food"]),
        ).amount_limit == 1_200_000
        assert db.get(
            BudgetChildAllocation,
            (ledger["period"], susu),
        ).planned_amount == 500_000
        assert db.get(
            BudgetChildAllocation,
            (ledger["period"], pampers),
        ).planned_amount == 700_000


def test_web_spending_plan_blank_ceiling_becomes_subcategory_total(
    web_client, ledger, session_factory
):
    """Bottom-up parity with the Mini App: ceiling 0 + subcategory
    allocations saves ceiling = allocation total."""
    susu = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    saved = web_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "parent_category_id": str(ledger["food"]),
            "category_amount": "0",
            "child_category_id": [str(susu)],
            "child_amount": ["250000"],
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (ledger["period"], ledger["food"])
        ).amount_limit == 250_000
        assert db.get(
            BudgetChildAllocation, (ledger["period"], susu)
        ).planned_amount == 250_000


def test_h05_expense_form_accepts_optional_active_subcategory(
    web_client, ledger, session_factory
):
    susu = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    form = web_client.get("/transactions/new")
    assert form.status_code == 200
    assert "Expense entries" in form.text
    assert "Category" in form.text
    assert "Subcategory" in form.text
    assert "Notes" in form.text
    assert "Amount" in form.text
    assert 'class="expense-grid-header"' in form.text
    assert 'expense-row-label' in form.text
    assert 'data-item-subcategory' in form.text
    assert 'expense-subcategory-field" data-subcategory-field' in form.text
    assert 'Manage subcategories' in form.text
    assert form.text.count('Manage subcategories') == 1
    assert 'data-entry-row data-expense-item' in form.text
    assert '<template id="expense-item-row-template">' in form.text
    assert 'data-entry-row data-expense-item>' in form.text
    assert f'data-parent-category="{ledger["food"]}"' in form.text

    saved = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "merchant": "H05 UI merchant",
            "item_category_id": str(ledger["food"]),
            "item_child_category_id": str(susu),
            "item_description": "Susu anak bulanan",
            "item_amount": "120000",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "120000",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        item = db.scalar(select(TransactionItem))
        assert item.category_id == susu
        assert item.description == "Susu anak bulanan"

    history = web_client.get("/transactions", params={"tx_type": "EXPENSE"})
    assert history.status_code == 200
    assert "Food" in history.text
    assert '<span class="classification-label">Subcategory:</span> Susu' in history.text
    assert '<span class="classification-label">Notes:</span> Susu anak bulanan' in history.text
    classification = history.text.split(
        'data-transaction-classification', 1
    )[1].split("</div>", 1)[0]
    assert "Rp 120.000" not in classification
    assert get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ).spending == 120_000


def test_h05_expense_form_accepts_parent_without_subcategory(
    web_client, ledger, session_factory
):
    saved = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "item_category_id": str(ledger["food"]),
            "item_child_category_id": "",
            "item_description": "Parent-only note",
            "item_amount": "50000",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "50000",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        item = db.scalar(select(TransactionItem))
        assert item.category_id == ledger["food"]

    history = web_client.get("/transactions", params={"tx_type": "EXPENSE"})
    assert '<strong>Food</strong>' in history.text
    assert "Parent-only note" in history.text
    assert "Subcategory:" not in history.text


def test_expense_form_multiple_rows_filter_active_children_and_submit_once(
    web_client, ledger, session_factory
):
    core = create_category(
        name="Core Living",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    transportation = create_category(
        name="Transportation",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    core_child = create_category(
        name="Electricity",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=core,
        session_factory=session_factory,
    )
    transport_child = create_category(
        name="Parking",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=transportation,
        session_factory=session_factory,
    )
    inactive_child = create_category(
        name="Inactive Transport",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=transportation,
        session_factory=session_factory,
    )
    with session_factory.begin() as db:
        db.get(Category, inactive_child).active = False

    form = web_client.get("/transactions/new")
    assert form.status_code == 200
    assert f'data-parent-category="{core}"' in form.text
    assert f'data-parent-category="{transportation}"' in form.text
    assert "Electricity" in form.text
    assert "Parking" in form.text
    assert "Inactive Transport" not in form.text
    assert 'expense-subcategory-field" data-subcategory-field' in form.text

    saved = web_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-26",
            "budget_period_id": str(ledger["period"]),
            "item_category_id": [str(core), str(transportation)],
            "item_child_category_id": [str(core_child), str(transport_child)],
            "item_description": ["Electricity bill", "Parking fee"],
            "item_amount": ["300000", "50000"],
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "350000",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        items = db.scalars(
            select(TransactionItem).order_by(TransactionItem.id)
        ).all()
        assert [item.category_id for item in items][-2:] == [
            core_child,
            transport_child,
        ]
        assert sum(item.amount for item in items[-2:]) == 350_000

    plan = get_spending_plan(
        ledger["period"],
        session_factory=session_factory,
    )
    categories = {category["name"]: category for category in plan["categories"]}
    assert plan["actual_spending"] == 350_000
    assert categories["Core Living"]["actual_spent"] == 300_000
    assert categories["Transportation"]["actual_spent"] == 50_000


def test_reserved_asset_and_category_visibility_settings(web_client, ledger, session_factory):
    before = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    reserved = web_client.post(
        f"/settings/accounts/{ledger['bank']}",
        data={"active": "true", "is_reserved": "true"},
        follow_redirects=False,
    )
    assert reserved.status_code == 303
    after = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    assert after.net_worth == before.net_worth
    assert after.available_money == before.available_money - 10_000

    hidden = web_client.post(
        f"/settings/categories/{ledger['food']}",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert hidden.status_code == 303
    with session_factory() as db:
        assert db.get(Category, ledger["food"]).active is False
    assert all(
        category["id"] != ledger["food"]
        for category in web_client.get("/api/categories?tx_type=EXPENSE").json()
    )

    restored = web_client.post(
        f"/settings/categories/{ledger['food']}",
        data={"active": "true"},
        follow_redirects=False,
    )
    assert restored.status_code == 303
    with session_factory() as db:
        assert db.get(Category, ledger["food"]).active is True


def test_uix02_liability_modes_render_and_submit_as_transfers(
    web_client, ledger, session_factory
):
    form = web_client.get("/transactions/new")
    assert form.status_code == 200
    assert "Liability repayment" in form.text
    assert "Loan proceeds" in form.text
    assert 'name="liability_repayment_asset_id"' in form.text
    assert 'name="liability_disbursement_liability_id"' in form.text

    disbursement = web_client.post(
        "/transactions",
        data={
            "tx_type": "LIABILITY_DISBURSEMENT",
            "tx_date": "2026-11-26",
            "liability_disbursement_liability_id": str(ledger["debt"]),
            "liability_disbursement_asset_id": str(ledger["bank"]),
            "liability_disbursement_amount": "100",
        },
        follow_redirects=False,
    )
    assert disbursement.status_code == 303

    repayment = web_client.post(
        "/transactions",
        data={
            "tx_type": "LIABILITY_REPAYMENT",
            "tx_date": "2026-11-27",
            "liability_repayment_asset_id": str(ledger["bank"]),
            "liability_repayment_liability_id": str(ledger["debt"]),
            "liability_repayment_amount": "50",
        },
        follow_redirects=False,
    )
    assert repayment.status_code == 303

    with session_factory() as db:
        liability_rows = db.scalars(
            select(Transaction).order_by(Transaction.id)
        ).all()
        assert liability_rows
        assert all(row.tx_type.value == "TRANSFER" for row in liability_rows)
        assert all(row.items == [] for row in liability_rows)


def test_uix03_settings_hierarchy_and_delete_confirmation(web_client, ledger):
    page = web_client.get("/settings")
    assert page.status_code == 200
    assert "Category hierarchy" in page.text
    assert "Subcategories remain grouped" in page.text
    assert 'id="settings-delete-dialog"' in page.text
    assert 'data-settings-delete' in page.text

def test_flash_cookie_and_toast_assets_on_budgeting_page(web_client):
    page = web_client.get("/budgeting")
    assert page.status_code == 200
    assert "/static/toast.css" in page.text
    assert "/static/toast.js" in page.text


def test_success_redirect_sets_flash_cookie(web_client, ledger):
    response = web_client.post(
        "/settings/categories",
        data={"name": "ToastCat", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/settings"
    cookie = response.headers.get("set-cookie", "")
    assert "pl_flash=" in cookie
    assert "ToastCat" in cookie



def test_spending_plan_manual_ceiling_normalizes_to_subcategory_total(
    web_client, ledger, session_factory
):
    child = create_category(
        name="ToastChild",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    saved = web_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "parent_category_id": str(ledger["food"]),
            "category_amount": "100000",
            "child_category_id": [str(child)],
            "child_amount": ["150000"],
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (ledger["period"], ledger["food"])
        ).amount_limit == 150_000
    cookie = saved.headers.get("set-cookie", "")
    assert "pl_flash=" in cookie
    assert "Food" in cookie
