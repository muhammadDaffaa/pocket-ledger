"""Paged Mini App transaction history (Alex 19 Dec 2026).

Recent is collapsible with max 5 historical rows per page; the
endpoint pages the full history newest-first and clamps an
out-of-range page (e.g. after deleting the last row of the last
page) instead of returning an empty page.
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import Transaction, TransactionType


def _seed(session_factory, count: int) -> None:
    with session_factory.begin() as db:
        for i in range(count):
            db.add(Transaction(
                tx_type=TransactionType.BALANCE_CORRECTION,
                tx_date=date(2026, 12, 1) + timedelta(days=i),
                description=f"Tx {i + 1}",
            ))


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def test_history_pages_five_newest_first(session_factory):
    _seed(session_factory, 12)
    page1 = miniapp.miniapp_transaction_history(
        page=1, page_size=5, x_telegram_init_data="x",
        session_factory=session_factory)
    assert page1["total"] == 12
    assert page1["pages"] == 3
    assert [t["description"] for t in page1["items"]] == [
        "Tx 12", "Tx 11", "Tx 10", "Tx 9", "Tx 8"]
    assert all("edit_token" not in t for t in page1["items"])

    page3 = miniapp.miniapp_transaction_history(
        page=3, page_size=5, x_telegram_init_data="x",
        session_factory=session_factory)
    assert [t["description"] for t in page3["items"]] == ["Tx 2", "Tx 1"]


def test_history_clamps_page_after_shrink(session_factory):
    _seed(session_factory, 10)
    result = miniapp.miniapp_transaction_history(
        page=3, page_size=5, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["page"] == 2
    assert result["pages"] == 2
    assert len(result["items"]) == 5


def test_history_empty_and_validation(session_factory):
    result = miniapp.miniapp_transaction_history(
        page=1, page_size=5, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {"items": [], "total": 0, "page": 1,
                      "page_size": 5, "pages": 1,
                      "daily_subtotals": []}
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_transaction_history(
            page=0, page_size=5, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_transaction_history(
            page=1, page_size=21, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422
