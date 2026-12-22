"""Wife reimbursement backend tests (Model A, 20 Dec 2026). TEST only."""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.domain import (
    AccountMovement, AuditEvent, BudgetChildAllocation, Category,
    ReimbursementClaim,
    ReimbursementNotification, ReimbursementSettlement, Transaction,
    TransactionItem,
)
from app.services import reimbursement as reimb
from app.services.kpis import get_financial_position, get_kpis
from app.services.planning import get_budget_health

PURCHASE = date(2026, 12, 20)
PAY = date(2026, 12, 21)
ACTOR = 424242


def make_claim(session_factory, ledger, amount=3_000, **kw):
    return reimb.create_claim(
        amount=amount, purchase_date=PURCHASE,
        category_id=ledger["food"], description="Groceries",
        actor=ACTOR, session_factory=session_factory, **kw)


def actual_for(health, name):
    """Find category/child actual by name in budget-health payload."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("name") == name and "actual" in node:
                found.append(node["actual"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(health)
    return found


def test_claim_expense_hits_ceiling_no_account_movement(
        session_factory, ledger):
    claim = make_claim(session_factory, ledger)
    assert claim["status"] == "UNPAID"
    assert claim["outstanding_amount"] == 3_000
    assert claim["created_by_actor"] == str(ACTOR)
    assert claim["duplicate_warning"] is None
    with session_factory() as db:
        tx = db.get(Transaction, claim["expense_transaction_id"])
        assert tx.funding == "wife_reimburse"
        assert tx.reimbursement_claim_id == claim["id"]
        assert tx.budget_period_id == ledger["period"]
        assert db.scalar(select(func.count()).select_from(
            AccountMovement).where(
            AccountMovement.transaction_id == tx.id)) == 0
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert 3_000 in actual_for(health, "Food")


def test_partial_exact_overpay_split(session_factory, ledger):
    claim = make_claim(session_factory, ledger)
    r1 = reimb.settle_claim(
        claim["id"], amount_paid=2_000,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    assert (r1["repay_amount"], r1["gift_amount"]) == (2_000, 0)
    assert r1["outstanding_after"] == 1_000
    assert r1["claim"]["status"] == "PARTIAL"
    assert r1["source_balance_after"] == 8_000
    r2 = reimb.settle_claim(
        claim["id"], amount_paid=1_500,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    # Server-derived split: repay capped at outstanding, excess gift.
    assert (r2["repay_amount"], r2["gift_amount"]) == (1_000, 500)
    assert r2["outstanding_after"] == 0
    assert r2["claim"]["status"] == "PAID"
    assert r2["gift_category_created"] is True
    assert r2["gift_ceiling"]["category_name"] == \
        "Hadiah / uang saku istri"
    assert r2["gift_ceiling"]["ceiling_set"] is False
    assert r2["gift_ceiling"]["actual_after"] == 500
    assert r2["source_balance_after"] == 6_500
    with session_factory() as db:
        gift = db.get(Category, r2["settlement"]["gift_category_id"])
        parent = db.get(Category, gift.parent_category_id)
        assert parent.name == "Charity"
        # Groceries expense still exactly once; gift separate.
        items = db.execute(select(TransactionItem.category_id,
                                  func.sum(TransactionItem.amount))
                           .group_by(TransactionItem.category_id)).all()
        by_cat = dict(items)
        assert by_cat[ledger["food"]] == 3_000
        assert by_cat[gift.id] == 500
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert 500 in actual_for(health, "Hadiah / uang saku istri")
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.settle_claim(claim["id"], amount_paid=100,
                           source_account_id=ledger["bank"],
                           paid_date=PAY, session_factory=session_factory)


def test_settle_from_credit_card_and_savings(session_factory, ledger):
    claim = make_claim(session_factory, ledger, amount=1_000)
    r = reimb.settle_claim(
        claim["id"], amount_paid=1_000,
        source_account_id=ledger["card"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    assert r["source_balance_after"] == 2_000  # CC debt grows
    claim2 = make_claim(session_factory, ledger, amount=400)
    r2 = reimb.settle_claim(
        claim2["id"], amount_paid=400,
        source_account_id=ledger["reserved"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    assert r2["source_balance_after"] == 100


def test_edit_and_delete_settlement_reverse_both_legs(
        session_factory, ledger):
    claim = make_claim(session_factory, ledger)
    r = reimb.settle_claim(
        claim["id"], amount_paid=4_000,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    sid = r["settlement"]["id"]
    assert r["source_balance_after"] == 6_000
    edited = reimb.update_settlement(
        sid, amount_paid=1_000, actor=999,
        session_factory=session_factory)
    assert (edited["repay_amount"], edited["gift_amount"]) == (1_000, 0)
    assert edited["outstanding_after"] == 2_000
    assert edited["source_balance_after"] == 9_000
    assert edited["settlement"]["gift_transaction_id"] is None
    assert edited["settlement"]["updated_by_actor"] == "999"
    with session_factory() as db:
        # Old gift expense gone; only claim expense remains.
        assert db.scalar(select(func.coalesce(
            func.sum(TransactionItem.amount), 0))) == 3_000
    deleted = reimb.delete_settlement(
        sid, actor=ACTOR, session_factory=session_factory)
    assert deleted["outstanding_after"] == 3_000
    assert deleted["source_balance_after"] == 10_000
    assert deleted["claim"]["status"] == "UNPAID"
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(
            ReimbursementSettlement)) == 0
        ops = {e.operation for e in db.scalars(select(AuditEvent)).all()}
        assert "REIMBURSEMENT_SETTLEMENT_UPDATED" in ops
        assert "REIMBURSEMENT_SETTLEMENT_DELETED" in ops


def test_cancel_and_waive_remainder_reverse_expense(
        session_factory, ledger):
    c1 = make_claim(session_factory, ledger)
    reimb.settle_claim(c1["id"], amount_paid=1_000,
                       source_account_id=ledger["bank"], paid_date=PAY,
                       actor=ACTOR, session_factory=session_factory)
    waived = reimb.waive_claim(c1["id"], reason="diikhlaskan",
                               actor=ACTOR,
                               session_factory=session_factory)
    assert waived["status"] == "WAIVED"
    assert waived["waived_amount"] == 2_000
    assert waived["outstanding_amount"] == 0
    assert waived["closed_remainder_amount"] == 2_000
    c2 = make_claim(session_factory, ledger, amount=700)
    cancelled = reimb.cancel_claim(c2["id"], reason="salah catat",
                                   actor=ACTOR,
                                   session_factory=session_factory)
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["cancel_reason"] == "salah catat"
    with session_factory() as db:
        # Expense actuals: settled 1_000 only (700 fully reversed).
        assert db.scalar(select(func.coalesce(
            func.sum(TransactionItem.amount), 0))) == 1_000
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.waive_claim(c1["id"], reason="lagi",
                          session_factory=session_factory)
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.cancel_claim(c2["id"], reason="  ",
                           session_factory=session_factory)


def test_summary_payable_separate_line_liquid_unchanged(
        session_factory, ledger):
    before = get_financial_position(as_of=PAY,
                                    session_factory=session_factory)
    claim = make_claim(session_factory, ledger)
    mid = get_financial_position(as_of=PAY,
                                 session_factory=session_factory)
    assert mid["reimbursement_payable"] == {
        "label": "Reimburse istri", "amount": 3_000, "claim_count": 1}
    assert mid["tracked_liabilities"] == \
        before["tracked_liabilities"] + 3_000
    assert mid["tracked_net_worth"] == before["tracked_net_worth"] - 3_000
    assert mid["available_balance"] == before["available_balance"]
    reimb.settle_claim(claim["id"], amount_paid=3_500,
                       source_account_id=ledger["bank"], paid_date=PAY,
                       actor=ACTOR, session_factory=session_factory)
    after = get_financial_position(as_of=PAY,
                                   session_factory=session_factory)
    assert after["reimbursement_payable"]["amount"] == 0
    # Vs claim state, settlement moves NW only by the 500 gift;
    # vs before the claim, NW is down expense 3_000 + gift 500.
    assert after["tracked_net_worth"] == mid["tracked_net_worth"] - 500
    assert after["tracked_net_worth"] == before["tracked_net_worth"] - 3_500
    assert after["available_balance"] == before["available_balance"] - 3_500
    kpis = get_kpis(as_of=PAY, session_factory=session_factory)
    assert kpis.reimbursement_payable == 0


def test_privacy_schema_no_wife_account_or_balance():
    claim_cols = {c.name for c in ReimbursementClaim.__table__.columns}
    settle_cols = {c.name for c in ReimbursementSettlement.__table__.columns}
    for cols in (claim_cols, settle_cols):
        assert not any("wife" in c or "balance" in c or "opening" in c
                       or "destination" in c for c in cols)
    # claimant is a plain label, not an FK; claim has no account FK.
    assert not ReimbursementClaim.__table__.c.claimant.foreign_keys
    claim_fk_tables = {fk.column.table.name for c in
                       ReimbursementClaim.__table__.columns
                       for fk in c.foreign_keys}
    assert "accounts" not in claim_fk_tables
    settle_fk = {c.name: {fk.column.table.name for fk in c.foreign_keys}
                 for c in ReimbursementSettlement.__table__.columns
                 if c.foreign_keys}
    assert settle_fk["source_account_id"] == {"accounts"}
    assert [k for k, v in settle_fk.items() if v == {"accounts"}] == \
        ["source_account_id"]


def test_duplicate_guard_warns_not_blocks(session_factory, ledger):
    make_claim(session_factory, ledger)
    again = make_claim(session_factory, ledger)
    assert again["duplicate_warning"]["claim_ids"]
    assert again["status"] == "UNPAID"


def test_idempotency_replay(session_factory, ledger):
    key = "reimb-claim-key-0001"
    c1 = make_claim(session_factory, ledger, idempotency_key=key)
    c2 = make_claim(session_factory, ledger, idempotency_key=key)
    assert c1["id"] == c2["id"] and c2["idempotent_replay"] is True
    with pytest.raises(reimb.ReimbursementConflictError):
        make_claim(session_factory, ledger, amount=9_999,
                   idempotency_key=key)


def test_notifications_intent_in_test_and_failure_never_rolls_back(
        session_factory, ledger, monkeypatch):
    monkeypatch.delenv("POCKET_LEDGER_ENV", raising=False)
    claim = make_claim(session_factory, ledger)
    assert claim["notifications"]
    assert all(n["status"] == "intent_recorded"
               for n in claim["notifications"])
    # Production sender that fails: recorded, write still stands.
    monkeypatch.setenv("POCKET_LEDGER_ENV", "production")
    monkeypatch.setenv("POCKET_LEDGER_WIFE_TELEGRAM_ID", "777")
    monkeypatch.setenv("POCKET_LEDGER_ALEX_TELEGRAM_ID", "888")
    def boom(rid, text):
        raise RuntimeError("telegram down")
    r = reimb.settle_claim(
        claim["id"], amount_paid=3_000,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        sender=boom, session_factory=session_factory)
    assert r["outstanding_after"] == 0
    assert r["notifications"][0]["status"] == "failed"
    # Successful send records message_id. Fake sender is mandatory here:
    # POCKET_LEDGER_ENV=production above + no sender would dispatch via
    # the real prod bot env file in the repo root and message Alex/wife
    # on every test run (leak seen 22 Dec 2026).
    c2 = make_claim(session_factory, ledger, amount=100,
                    sender=lambda rid, text: 556)
    assert c2["notifications"]
    assert all(n["status"] == "sent" and n["message_id"] == 556
               for n in c2["notifications"])
    r2 = reimb.settle_claim(
        c2["id"], amount_paid=100, source_account_id=ledger["bank"],
        paid_date=PAY, actor=ACTOR, sender=lambda rid, text: 555,
        session_factory=session_factory)
    assert r2["notifications"][0]["message_id"] == 555
    with session_factory() as db:
        sent = db.scalar(select(ReimbursementNotification).where(
            ReimbursementNotification.message_id == 555))
        assert sent.status == "sent" and sent.recipient_role == "wife"


def test_generic_delete_of_linked_transaction_blocked(
        session_factory, ledger):
    from app.services.transactions import (
        TransactionValidationError, delete_transaction)
    claim = make_claim(session_factory, ledger)
    with pytest.raises(TransactionValidationError):
        delete_transaction(claim["expense_transaction_id"],
                           session_factory=session_factory)


def test_migration_upgrade_downgrade(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    db_path = tmp_path / "reimb.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(config, "e1f2a3b4c5d6")
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{db_path}")
    tables = set(inspect(engine).get_table_names())
    assert {"reimbursement_claims", "reimbursement_settlements",
            "reimbursement_notifications"} <= tables
    tx_cols = {c["name"] for c in inspect(engine).get_columns(
        "transactions")}
    assert {"reimbursement_claim_id", "reimbursement_settlement_id",
            "funding"} <= tx_cols
    engine.dispose()
    command.downgrade(config, "e1f2a3b4c5d6")
    engine = create_engine(f"sqlite:///{db_path}")
    assert "reimbursement_claims" not in inspect(engine).get_table_names()
    engine.dispose()


def _reminder_module():
    script = Path(__file__).resolve().parent.parent / "scripts" / \
        "finance_reminder.py"
    spec = importlib.util.spec_from_file_location("finance_reminder_reimb",
                                                  script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reminder_payday_25_logic():
    reminder = _reminder_module()
    assert reminder.payday_reimbursement_line(
        date(2026, 12, 25), 300_000, 2) is not None
    assert reminder.payday_reimbursement_line(
        date(2026, 12, 24), 300_000, 2) is None
    assert reminder.payday_reimbursement_line(
        date(2026, 12, 25), 0, 0) is None
    line = reminder.payday_reimbursement_line(date(2026, 12, 25),
                                              300_000, 2)
    assert "Reimburse istri" in line and "2 klaim" in line


def test_miniapp_api_flow(session_factory, ledger, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import miniapp
    from app.api.dependencies import get_session_factory
    from app.main import app
    monkeypatch.setattr(miniapp, "_authorize",
                        lambda init: {"id": ACTOR})
    monkeypatch.setenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "1")
    app.dependency_overrides[get_session_factory] = \
        lambda: session_factory
    today = date.today()
    try:
        with TestClient(app) as client:
            r = client.post("/api/miniapp/reimbursement/claims", json={
                "amount": 3_000, "purchase_date": today.isoformat(),
                "category_id": ledger["food"],
                "description": "Groceries"})
            assert r.status_code == 201, r.text
            claim = r.json()
            assert claim["created_by_actor"] == str(ACTOR)
            r = client.get("/api/miniapp/reimbursement/claims",
                           params={"outstanding_only": True})
            assert r.json()["outstanding_total"] == 3_000
            r = client.post(
                f"/api/miniapp/reimbursement/claims/{claim['id']}"
                "/settlements", json={
                    "amount_paid": 3_500,
                    "source_account_id": ledger["bank"],
                    "paid_date": today.isoformat()})
            assert r.status_code == 201, r.text
            body = r.json()
            assert (body["repay_amount"], body["gift_amount"]) == \
                (3_000, 500)
            assert body["gift_category_created"] is True
            assert body["source_balance_after"] == 6_500
            sid = body["settlement"]["id"]
            r = client.patch(
                f"/api/miniapp/reimbursement/settlements/{sid}",
                json={"amount_paid": 3_000})
            assert r.json()["gift_amount"] == 0
            r = client.delete(
                f"/api/miniapp/reimbursement/settlements/{sid}")
            assert r.json()["outstanding_after"] == 3_000
            r = client.post(
                f"/api/miniapp/reimbursement/claims/{claim['id']}/waive",
                json={"reason": "diikhlaskan"})
            assert r.json()["status"] == "WAIVED"
            r = client.get("/api/miniapp/reimbursement/claims/999999")
            assert r.status_code == 404
    finally:
        app.dependency_overrides.pop(get_session_factory, None)


def test_history_payload_carries_funding_and_claim_id(
        session_factory, ledger):
    """Recent badges: list_transactions must expose funding + claim id
    for expense, repay and gift legs (and None for plain rows)."""
    from app.services.catalog import list_transactions
    claim = make_claim(session_factory, ledger)
    reimb.settle_claim(
        claim["id"], amount_paid=3_500,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    rows = list_transactions(limit=50, session_factory=session_factory)
    by_funding = {r["funding"]: r for r in rows if r.get("funding")}
    assert set(by_funding) == {"wife_reimburse",
                               "wife_reimburse_repay",
                               "wife_reimburse_gift"}
    for row in by_funding.values():
        assert row["reimbursement_claim_id"] == claim["id"]
    plain = [r for r in rows if not r.get("funding")]
    assert all(r["reimbursement_claim_id"] is None for r in plain)


def test_edit_delete_settlement_with_idempotency_key(
        session_factory, ledger):
    """Regression (TEST E2E 20 Dec 2026): edit/delete of a settlement
    created with an idempotency key must detach FK pointers before
    deleting leg transactions, and an edit repoints the idempotency
    record at the recreated repay leg."""
    from app.models.domain import IdempotencyRecord
    claim = make_claim(session_factory, ledger)
    r = reimb.settle_claim(
        claim["id"], amount_paid=3_500,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        idempotency_key="reimb-edit-idem-0001",
        session_factory=session_factory)
    sid = r["settlement"]["id"]
    old_repay = r["settlement"]["repay_transaction_id"]
    r2 = reimb.update_settlement(
        sid, amount_paid=3_200, actor=ACTOR,
        session_factory=session_factory)
    assert (r2["repay_amount"], r2["gift_amount"]) == (3_000, 200)
    new_repay = r2["settlement"]["repay_transaction_id"]
    # SQLite may reuse the freed rowid; pointer checks below are
    # the regression assertion, not id inequality.
    with session_factory() as db:
        rec = db.scalar(select(IdempotencyRecord).where(
            IdempotencyRecord.key == "reimb-edit-idem-0001"))
        assert rec.transaction_id == new_repay
    r3 = reimb.delete_settlement(
        sid, actor=ACTOR, session_factory=session_factory)
    assert r3["outstanding_after"] == 3_000
    with session_factory() as db:
        assert db.get(Transaction, new_repay) is None
        rec = db.scalar(select(IdempotencyRecord).where(
            IdempotencyRecord.key == "reimb-edit-idem-0001"))
        assert rec.transaction_id is None


def test_v1_bot_claim_endpoint_actor_allowlist(session_factory, ledger,
                                               monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import v1
    from app.api.dependencies import get_session_factory
    from app.main import app
    from app.security.middleware import required_permission_for_route
    from app.security.auth import Permission

    assert required_permission_for_route(
        "POST", "/api/v1/reimbursement/claims") is Permission.REIMBURSEMENT_WRITE
    monkeypatch.setattr(
        v1, "_telegram_allowed_user_ids", lambda: {ACTOR})
    app.dependency_overrides[get_session_factory] = \
        lambda: session_factory
    today = date.today()
    payload = {
        "amount": 3_000,
        "purchase_date": today.isoformat(),
        "category_id": ledger["food"],
        "description": "belanja dapur",
        "actor_telegram_id": ACTOR,
        "idempotency_key": "bot-claim-test-key-123",
    }
    try:
        with TestClient(app) as client:
            denied = client.post(
                "/api/v1/reimbursement/claims",
                json={**payload, "actor_telegram_id": 999})
            assert denied.status_code == 403
            created = client.post(
                "/api/v1/reimbursement/claims", json=payload)
            assert created.status_code == 201, created.text
            claim = created.json()
            assert claim["created_by_actor"] == str(ACTOR)
            assert claim["outstanding_total"] == 3_000
            assert claim["outstanding_count"] == 1
            replay = client.post(
                "/api/v1/reimbursement/claims", json=payload)
            assert replay.status_code == 201, replay.text
            assert replay.json()["id"] == claim["id"]
            listed = client.get(
                "/api/v1/reimbursement/claims",
                params={"outstanding_only": True})
            assert listed.json()["outstanding_count"] == 1
    finally:
        app.dependency_overrides.pop(get_session_factory, None)


def test_gift_parent_configurable_preserves_history_and_ceiling(
        session_factory, ledger):
    claim = make_claim(session_factory, ledger)
    r = reimb.settle_claim(
        claim["id"], amount_paid=3_500,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    gift_id = r["settlement"]["gift_category_id"]
    gift_tx_id = r["settlement"]["gift_transaction_id"]
    with session_factory.begin() as db:
        db.add(BudgetChildAllocation(
            budget_period_id=ledger["period"], child_category_id=gift_id,
            planned_amount=1_000))
        audit_before = db.scalar(select(func.count()).select_from(AuditEvent))
    changed = reimb.set_wife_gift_parent(
        ledger["household"], actor=ACTOR,
        session_factory=session_factory)
    assert changed["parent_category_name"] == "Household"
    assert changed["gift_category_id"] == gift_id
    assert changed["moved_existing_category"] is True
    with session_factory() as db:
        gift = db.get(Category, gift_id)
        assert gift.parent_category_id == ledger["household"]
        item = db.scalar(select(TransactionItem).where(
            TransactionItem.transaction_id == gift_tx_id))
        assert (item.category_id, item.amount) == (gift_id, 500)
        alloc = db.scalar(select(BudgetChildAllocation).where(
            BudgetChildAllocation.child_category_id == gift_id))
        assert alloc.planned_amount == 1_000
        assert db.scalar(select(func.count()).select_from(
            AuditEvent)) == audit_before + 1
        event = db.scalar(select(AuditEvent).where(
            AuditEvent.operation ==
            "WIFE_GIFT_CATEGORY_PARENT_CHANGED"))
        assert event is not None and "Charity" in event.payload
        assert "Household" in event.payload
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.set_wife_gift_parent(
            ledger["salary"], actor=ACTOR,
            session_factory=session_factory)
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.set_wife_gift_parent(
            ledger["inactive_category"], actor=ACTOR,
            session_factory=session_factory)


def test_gift_parent_new_name_creates_reuses_and_preserves_gift(
        session_factory, ledger):
    claim = make_claim(session_factory, ledger)
    r = reimb.settle_claim(
        claim["id"], amount_paid=3_500,
        source_account_id=ledger["bank"], paid_date=PAY, actor=ACTOR,
        session_factory=session_factory)
    gift_id = r["settlement"]["gift_category_id"]
    created = reimb.set_wife_gift_parent(
        new_parent_name="  Keluarga  ", actor=ACTOR,
        session_factory=session_factory)
    assert created["parent_category_name"] == "Keluarga"
    assert created["created_parent_category"] is True
    assert created["gift_category_id"] == gift_id
    assert created["moved_existing_category"] is True
    parent_id = created["parent_category_id"]
    # Retry with different case: reuse, no duplicate parent.
    again = reimb.set_wife_gift_parent(
        new_parent_name="keluarga", actor=ACTOR,
        session_factory=session_factory)
    assert again["parent_category_id"] == parent_id
    assert again["created_parent_category"] is False
    assert again["gift_category_id"] == gift_id
    with session_factory() as db:
        roots = db.scalars(select(Category).where(
            func.lower(Category.name) == "keluarga",
            Category.parent_category_id.is_(None))).all()
        assert len(roots) == 1
        assert db.get(Category, gift_id).parent_category_id == parent_id
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.set_wife_gift_parent(
            new_parent_name="Hadiah / uang saku istri", actor=ACTOR,
            session_factory=session_factory)
    with pytest.raises(reimb.ReimbursementValidationError):
        reimb.set_wife_gift_parent(
            actor=ACTOR, session_factory=session_factory)


def test_notification_routing_is_environment_locked(
        session_factory, ledger, monkeypatch, tmp_path):
    """TEST claim must never dispatch via Production bot file/token."""
    prod_file = tmp_path / ".env.telegram.prod.local"
    prod_file.write_text(
        "TELEGRAM_BOT_TOKEN=111:PROD\n"
        "TELEGRAM_ALLOWED_USER_IDS=1001,1002\n")
    test_file = tmp_path / ".env.telegram.local"
    test_file.write_text(
        "TELEGRAM_BOT_TOKEN=222:TEST\n"
        "TELEGRAM_ALLOWED_USER_IDS=1001,1002\n")
    # TEST env + prod env-file configured: fail closed, no sender.
    monkeypatch.setenv("POCKET_LEDGER_ENV", "test")
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENV_FILE", str(prod_file))
    assert reimb._bot_env_path("test") is None
    assert reimb._environment_sender("test") is None
    claim = make_claim(session_factory, ledger, amount=100)
    assert all(n["status"] == "intent_recorded"
               for n in claim["notifications"])
    # TEST env + TEST file: sender uses TEST token + [TEST] prefix.
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENV_FILE", str(test_file))
    captured = {}
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{\"result\": {\"message_id\": 9}}"
    def fake_urlopen(req, timeout=0):
        captured["url"] = req.full_url
        captured["body"] = req.data.decode()
        return Resp()
    monkeypatch.setattr(reimb.urllib.request, "urlopen", fake_urlopen)
    sender = reimb._environment_sender("test")
    assert sender("1001", "Reimburse istri baru Rp100") == 9
    assert "222:TEST" in captured["url"]
    assert "111:PROD" not in captured["url"]
    assert "[TEST] Reimburse" in captured["body"]
    # Production env + TEST file: fail closed the other way too.
    monkeypatch.setenv("POCKET_LEDGER_ENV", "production")
    assert reimb._bot_env_path("production") is None
    assert reimb._environment_sender("production") is None
    # Unknown environment: nothing dispatched even with a sender.
    monkeypatch.delenv("POCKET_LEDGER_ENV", raising=False)
    sent = []
    result = reimb.dispatch_notifications(
        [n["id"] for n in claim["notifications"]],
        sender=lambda rid, text: sent.append(rid) or 1,
        session_factory=session_factory)
    assert sent == []
    assert all(r["status"] == "intent_recorded" for r in result)
