import calendar
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies import get_session_factory
from app.main import app
from app.models.domain import BudgetPeriod
from app.services.planning import create_savings_goal


@pytest.fixture
def responsive_client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_session_factory, None)


def test_planning_summary_and_responsive_period_history_markup(
    responsive_client, ledger, session_factory
):
    created_period = responsive_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created_period.status_code == 303
    create_savings_goal(
        name="Responsive goal",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    page = responsive_client.get("/budgeting")
    assert page.status_code == 200
    assert all(
        label in page.text
        for label in ("Planning Summary", "Planned Spending", "Planned Saving", "Total Planned")
    )
    assert 'class="budget-period-table"' in page.text
    assert 'class="budget-period-cards"' in page.text
    assert 'class="selected-cycle-summary"' in page.text
    assert 'class="surface budgeting-summary"' in page.text
    assert 'class="surface budgeting-plan-section budgeting-spending-section"' in page.text
    assert 'class="surface budgeting-plan-section budgeting-savings-section"' in page.text
    assert "Actual Spending" in page.text and "Planned Saving" in page.text
    assert "Current Saved" in page.text and "Target" in page.text

    stylesheet = responsive_client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert b"budget-period-table" in stylesheet.content
    assert b"budget-period-cards" in stylesheet.content
    budgeting_stylesheet = responsive_client.get("/static/budgeting.css")
    assert budgeting_stylesheet.status_code == 200
    assert b".selected-cycle-summary" in budgeting_stylesheet.content
    assert b"@media (max-width: 700px)" in budgeting_stylesheet.content
    assert b".cycle-plan-save-row" in budgeting_stylesheet.content


def test_settings_and_spending_plan_use_compact_responsive_classes(responsive_client, ledger):
    created_period = responsive_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created_period.status_code == 303
    settings = responsive_client.get("/settings")
    budgeting = responsive_client.get("/budgeting")
    assert settings.status_code == budgeting.status_code == 200
    assert 'class="settings-row account-settings-row"' in settings.text
    assert 'class="account-row-actions"' in settings.text
    assert 'data-auto-submit' in settings.text
    assert 'aria-label="Save Test Bank settings"' not in settings.text
    assert 'aria-label="Delete Test Bank"' in settings.text
    assert 'class="settings-row category-settings-row"' in settings.text
    assert 'class="plan-category-card"' in budgeting.text


def test_budget_period_history_paginates_and_api_is_bounded(
    responsive_client, session_factory, ledger
):
    with session_factory.begin() as db:
        for month in range(1, 13):
            last_day = calendar.monthrange(2027, month)[1]
            db.add(
                BudgetPeriod(
                    budget_config_id=1,
                    start_date=date(2027, month, 1),
                    end_date=date(2027, month, last_day),
                    overall_limit=0,
                )
            )

    first_page = responsive_client.get("/budgeting")
    second_page = responsive_client.get("/budgeting?history_page=2")
    assert first_page.status_code == second_page.status_code == 200
    assert "1 / 2" in " ".join(first_page.text.split())
    assert "2 / 2" in " ".join(second_page.text.split())
    api_page = responsive_client.get("/api/budgets/periods?limit=2&offset=0")
    assert api_page.status_code == 200
    assert len(api_page.json()) == 2