from datetime import date

import pytest
from sqlalchemy import event, func, select

from app.models.domain import (
    Account,
    AccountMovement,
    AuditEvent,
    BalanceCorrection,
    Transaction,
    TransactionItem,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
    create_income,
    create_transfer,
    create_liability_disbursement,
    create_liability_repayment,
    create_balance_correction,
    delete_transaction,
    get_transaction_delete_preview,
    TransactionDeleteMode,
    TransactionDeleteConflictError,
)


TX_DATE = date(2026, 11, 23)


def account_balance(session_factory, account_id: int) -> int:
    with session_factory() as db:
        account = db.get(Account, account_id)
        delta = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == account_id
            )
        )
        return account.opening_balance + delta


def assert_no_transaction_rows(session_factory) -> None:
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_normal_expense(session_factory, ledger):
    create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 250)],
        payments=[PaymentInput(ledger["bank"], 250)],
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_750


def test_multi_item_expense(session_factory, ledger):
    create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 250), ItemInput(ledger["household"], 150)],
        payments=[PaymentInput(ledger["bank"], 400)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 2
    assert account_balance(session_factory, ledger["bank"]) == 9_600


def test_split_payment_expense(session_factory, ledger):
    create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 500)],
        payments=[PaymentInput(ledger["bank"], 300), PaymentInput(ledger["cash"], 200)],
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_700
    assert account_balance(session_factory, ledger["cash"]) == 1_800


def test_credit_card_expense_increases_liability(session_factory, ledger):
    create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 600)],
        payments=[PaymentInput(ledger["card"], 600)],
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["card"]) == 1_600
    assert account_balance(session_factory, ledger["bank"]) == 10_000


def test_credit_card_repayment_reduces_liability_and_asset(session_factory, ledger):
    create_transfer(
        tx_date=TX_DATE,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=400,
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_600
    assert account_balance(session_factory, ledger["card"]) == 600


def test_income_creates_one_asset_destination(session_factory, ledger):
    create_income(
        tx_date=TX_DATE,
        destination_account_id=ledger["bank"],
        received_amount=2_000,
        items=[ItemInput(ledger["salary"], 1_200), ItemInput(ledger["salary"], 800)],
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 12_000
    with session_factory() as db:
        transaction = db.scalar(select(Transaction))
        assert transaction.budget_period_id is None
        assert len(transaction.movements) == 1


def test_asset_to_asset_transfer(session_factory, ledger):
    create_transfer(
        tx_date=TX_DATE,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=750,
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_250
    assert account_balance(session_factory, ledger["cash"]) == 2_750


def test_asset_to_liability_transfer_reduces_debt(session_factory, ledger):
    create_transfer(
        tx_date=TX_DATE,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["debt"],
        amount=1_000,
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_000
    assert account_balance(session_factory, ledger["debt"]) == 4_000


def test_liability_disbursement_increases_asset_and_liability_not_income(
    session_factory, ledger
):
    transaction_id = create_liability_disbursement(
        tx_date=TX_DATE,
        liability_account_id=ledger["debt"],
        destination_asset_account_id=ledger["bank"],
        amount=10_000,
        session_factory=session_factory,
    )
    assert transaction_id > 0
    assert account_balance(session_factory, ledger["bank"]) == 20_000
    assert account_balance(session_factory, ledger["debt"]) == 15_000
    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        assert transaction.tx_type.value == "TRANSFER"
        assert transaction.items == []


def test_liability_principal_repayment_is_atomic_and_not_expense(
    session_factory, ledger
):
    transaction_id = create_liability_repayment(
        tx_date=TX_DATE,
        asset_account_id=ledger["bank"],
        liability_account_id=ledger["debt"],
        amount=1_000,
        session_factory=session_factory,
    )
    assert transaction_id > 0
    assert account_balance(session_factory, ledger["bank"]) == 9_000
    assert account_balance(session_factory, ledger["debt"]) == 4_000
    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        assert transaction.tx_type.value == "TRANSFER"
        assert transaction.items == []


def test_liability_repayment_overoutstanding_is_rejected(session_factory, ledger):
    with pytest.raises(TransactionValidationError, match="cannot exceed"):
        create_liability_repayment(
            tx_date=TX_DATE,
            asset_account_id=ledger["bank"],
            liability_account_id=ledger["debt"],
            amount=5_001,
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_liability_extension_rejects_wrong_kinds_and_zero_amount(session_factory, ledger):
    with pytest.raises(TransactionValidationError, match="positive"):
        create_liability_disbursement(
            tx_date=TX_DATE,
            liability_account_id=ledger["debt"],
            destination_asset_account_id=ledger["bank"],
            amount=0,
            session_factory=session_factory,
        )
    with pytest.raises(TransactionValidationError, match="Source Asset"):
        create_liability_repayment(
            tx_date=TX_DATE,
            asset_account_id=ledger["debt"],
            liability_account_id=ledger["card"],
            amount=100,
            session_factory=session_factory,
        )


def test_transfer_to_reserved_fund(session_factory, ledger):
    create_transfer(
        tx_date=TX_DATE,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=300,
        session_factory=session_factory,
    )
    assert account_balance(session_factory, ledger["bank"]) == 9_700
    assert account_balance(session_factory, ledger["reserved"]) == 800


def test_opening_balance_is_stored_without_a_transaction(session_factory, ledger):
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).opening_balance == 10_000
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0


def test_balance_correction_changes_liability_with_audit_and_no_items(
    session_factory, ledger
):
    related_id = create_transfer(
        tx_date=TX_DATE,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=400,
        session_factory=session_factory,
    )
    with session_factory() as db:
        related_movement = db.scalars(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        ).all()
        card_movement = next(
            movement
            for movement in related_movement
            if movement.account_id == ledger["card"]
        )

    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=500,
        reason="historical negative liability remediation",
        classification="DATA_FIXTURE_ARTIFACT",
        evidence="FIN-DQ-01",
        related_transaction_id=related_id,
        related_movement_id=card_movement.id,
        session_factory=session_factory,
    )

    assert account_balance(session_factory, ledger["card"]) == 1_100
    assert account_balance(session_factory, ledger["bank"]) == 9_600
    with session_factory() as db:
        correction = db.get(BalanceCorrection, 1)
        assert correction is not None
        assert correction.transaction_id == correction_id
        assert correction.amount == 500
        assert correction.reason == "historical negative liability remediation"
        assert correction.classification == "DATA_FIXTURE_ARTIFACT"
        assert correction.evidence == "FIN-DQ-01"
        assert correction.related_transaction_id == related_id
        assert correction.related_movement_id == card_movement.id

        transaction = db.get(Transaction, correction_id)
        assert transaction.tx_type.value == "BALANCE_CORRECTION"
        assert transaction.items == []
        correction_movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == correction_id
            )
        )
        assert correction_movement.role.value == "CORRECTION"
        assert correction_movement.balance_delta == 500


def test_balance_correction_rejects_zero_inactive_and_negative_liability(
    session_factory, ledger
):
    with pytest.raises(TransactionValidationError, match="cannot be zero"):
        create_balance_correction(
            tx_date=TX_DATE,
            account_id=ledger["card"],
            amount=0,
            reason="zero",
            classification="DATA_FIXTURE_ARTIFACT",
            session_factory=session_factory,
        )
    with pytest.raises(TransactionValidationError, match="inactive"):
        create_balance_correction(
            tx_date=TX_DATE,
            account_id=ledger["inactive_account"],
            amount=100,
            reason="inactive",
            classification="DATA_FIXTURE_ARTIFACT",
            session_factory=session_factory,
        )
    with pytest.raises(TransactionValidationError, match="negative liability"):
        create_balance_correction(
            tx_date=TX_DATE,
            account_id=ledger["card"],
            amount=-1_001,
            reason="unsafe negative",
            classification="DATA_FIXTURE_ARTIFACT",
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_balance_correction_is_atomic_on_missing_provenance(
    session_factory, ledger
):
    with pytest.raises(TransactionValidationError, match="Related transaction"):
        create_balance_correction(
            tx_date=TX_DATE,
            account_id=ledger["card"],
            amount=844_477,
            reason="historical negative liability remediation",
            classification="DATA_FIXTURE_ARTIFACT",
            evidence="FIN-DQ-01",
            related_transaction_id=999,
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_wrong_category_type_is_rejected_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE,
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["salary"], 100)],
            payments=[PaymentInput(ledger["bank"], 100)],
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_inactive_account_is_rejected_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE,
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["food"], 100)],
            payments=[PaymentInput(ledger["inactive_account"], 100)],
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_inactive_category_is_rejected_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE,
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["inactive_category"], 100)],
            payments=[PaymentInput(ledger["bank"], 100)],
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_nonexistent_account_is_rejected_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_transfer(
            tx_date=TX_DATE,
            source_account_id=ledger["bank"],
            destination_account_id=999_999,
            amount=100,
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_item_payment_mismatch_rolls_back_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE,
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["food"], 100)],
            payments=[PaymentInput(ledger["bank"], 90)],
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_same_account_transfer_is_rejected_atomically(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_transfer(
            tx_date=TX_DATE,
            source_account_id=ledger["bank"],
            destination_account_id=ledger["bank"],
            amount=100,
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


@pytest.mark.parametrize("amount", [0, -1])
def test_nonpositive_transfer_amount_is_rejected_atomically(session_factory, ledger, amount):
    with pytest.raises(TransactionValidationError):
        create_transfer(
            tx_date=TX_DATE,
            source_account_id=ledger["bank"],
            destination_account_id=ledger["cash"],
            amount=amount,
            session_factory=session_factory,
        )
    assert_no_transaction_rows(session_factory)


def test_txdel_normal_delete_succeeds_and_restores_balance(session_factory, ledger):
    transaction_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 250)],
        payments=[PaymentInput(ledger["bank"], 250)],
        session_factory=session_factory,
    )
    before = account_balance(session_factory, ledger["bank"])
    assert before == 9_750
    assert delete_transaction(transaction_id, session_factory=session_factory) is True
    assert account_balance(session_factory, ledger["bank"]) == 10_000


def test_txdel_correction_only_preserves_original_and_reconciles(
    session_factory, ledger
):
    related_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["card"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        related_movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id,
                AccountMovement.account_id == ledger["card"],
            )
        )
    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL synthetic correction",
        classification="DATA_FIXTURE_ARTIFACT",
        evidence="TXDEL-01C",
        related_transaction_id=related_id,
        related_movement_id=related_movement.id,
        session_factory=session_factory,
    )
    preview = get_transaction_delete_preview(
        related_id,
        session_factory=session_factory,
    )
    assert preview.has_balance_correction is True
    assert preview.correction_transaction_id == correction_id
    assert preview.allowed_modes == (
        TransactionDeleteMode.CORRECTION_ONLY.value,
        TransactionDeleteMode.BOTH.value,
    )

    assert delete_transaction(
        related_id,
        mode=TransactionDeleteMode.CORRECTION_ONLY,
        expected_correction_id=preview.correction_id,
        expected_referenced_transaction_id=related_id,
        expected_related_movement_id=related_movement.id,
        session_factory=session_factory,
    ) is True

    with session_factory() as db:
        assert db.get(Transaction, related_id) is not None
        assert db.get(Transaction, correction_id) is None
        assert db.scalar(
            select(func.count()).select_from(BalanceCorrection)
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(AccountMovement).where(
                AccountMovement.transaction_id == correction_id
            )
        ) == 0
        audit = db.scalar(
            select(AuditEvent).where(AuditEvent.operation == "TRANSACTION_DELETE")
        )
        assert audit is not None
    assert account_balance(session_factory, ledger["card"]) == 1_100


def test_txdel_referenced_only_is_rejected(session_factory, ledger):
    related_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["card"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL referenced-only rejection",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    with pytest.raises(
        TransactionValidationError,
        match="referenced transaction only",
    ):
        delete_transaction(
            related_id,
            mode=TransactionDeleteMode.REFERENCED_ONLY,
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.get(Transaction, related_id) is not None
        assert db.get(Transaction, correction_id) is not None


def test_txdel_both_is_atomic_and_reconciles(session_factory, ledger):
    related_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["card"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL both",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    preview = get_transaction_delete_preview(
        related_id,
        session_factory=session_factory,
    )
    assert delete_transaction(
        related_id,
        mode=TransactionDeleteMode.BOTH,
        expected_correction_id=preview.correction_id,
        expected_referenced_transaction_id=related_id,
        expected_related_movement_id=movement.id,
        session_factory=session_factory,
    ) is True
    with session_factory() as db:
        assert db.get(Transaction, related_id) is None
        assert db.get(Transaction, correction_id) is None
        assert db.scalar(select(func.count()).select_from(TransactionItem).where(
            TransactionItem.transaction_id.in_([related_id, correction_id])
        )) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement).where(
            AccountMovement.transaction_id.in_([related_id, correction_id])
        )) == 0
        assert db.scalar(select(func.count()).select_from(BalanceCorrection)) == 0
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.operation == "TRANSACTION_DELETE",
                AuditEvent.reason == "deletion_mode=BOTH",
            )
        )
        assert audit is not None
    assert account_balance(session_factory, ledger["card"]) == 1_000


def test_txdel_stale_dependency_conflict_has_no_mutation(session_factory, ledger):
    related_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["card"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL stale",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    with pytest.raises(
        TransactionDeleteConflictError,
        match="changed",
    ):
        delete_transaction(
            related_id,
            mode=TransactionDeleteMode.CORRECTION_ONLY,
            expected_correction_id=correction_id + 999,
            expected_referenced_transaction_id=related_id,
            expected_related_movement_id=movement.id,
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.get(Transaction, related_id) is not None
        assert db.get(Transaction, correction_id) is not None
        assert db.scalar(select(func.count()).select_from(BalanceCorrection)) == 1


def test_txdel_missing_transaction_and_invalid_mode(session_factory):
    assert delete_transaction(
        999999,
        session_factory=session_factory,
    ) is False
    with pytest.raises(TransactionValidationError, match="Invalid transaction deletion mode"):
        delete_transaction(
            999999,
            mode="INVALID",
            session_factory=session_factory,
        )


@pytest.mark.parametrize(
    "mode",
    [TransactionDeleteMode.CORRECTION_ONLY, TransactionDeleteMode.BOTH],
)
def test_txdel_injected_failure_rolls_back_linked_delete(
    session_factory, ledger, mode
):
    related_id = create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["card"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=TX_DATE,
        account_id=ledger["card"],
        amount=-100,
        reason="TXDEL injected failure",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    engine = session_factory.kw["bind"]

    def fail_linked_delete(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("DELETE FROM BALANCE_CORRECTIONS"):
            raise RuntimeError("forced linked delete failure")

    event.listen(engine, "before_cursor_execute", fail_linked_delete)
    preview = get_transaction_delete_preview(
        related_id,
        session_factory=session_factory,
    )
    try:
        with pytest.raises(RuntimeError, match="forced linked delete failure"):
            delete_transaction(
                related_id,
                mode=mode,
                expected_correction_id=preview.correction_id,
                expected_referenced_transaction_id=related_id,
                expected_related_movement_id=movement.id,
                session_factory=session_factory,
            )
    finally:
        event.remove(engine, "before_cursor_execute", fail_linked_delete)

    with session_factory() as db:
        assert db.get(Transaction, related_id) is not None
        assert db.get(Transaction, correction_id) is not None
        assert db.scalar(select(func.count()).select_from(BalanceCorrection)) == 1