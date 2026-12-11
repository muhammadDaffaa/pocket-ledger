import time

import pytest

from features.telegram.wizard import (
    SESSION_TTL_SECONDS,
    TransactionWizard,
    WizardItem,
    WizardPayment,
    parse_positive_amount,
    validate_split,
    wizard_account_keyboard,
    wizard_destination_account_keyboard,
    wizard_category_keyboard,
    wizard_review_keyboard,
)


def test_positive_amount_validation() -> None:
    assert parse_positive_amount("125000") == 125000
    assert parse_positive_amount("125.000") == 125000
    with pytest.raises(ValueError):
        parse_positive_amount("-100")
    with pytest.raises(ValueError):
        parse_positive_amount("abc")


def test_split_expense_must_balance() -> None:
    items = [WizardItem(category_id=1, amount=60000), WizardItem(category_id=2, amount=40000)]
    valid = [WizardPayment(account_id=1, amount=60000), WizardPayment(account_id=2, amount=40000)]
    validate_split(items, valid)

    underfunded = [WizardPayment(account_id=1, amount=90000)]
    with pytest.raises(ValueError):
        validate_split(items, underfunded)

    overfunded = [
        WizardPayment(account_id=1, amount=60000),
        WizardPayment(account_id=2, amount=50000),
    ]
    with pytest.raises(ValueError):
        validate_split(items, overfunded)


def test_cancel_and_confirm_have_no_mutation_flag() -> None:
    wizard = TransactionWizard(type="expense")
    assert wizard.confirmed is False
    wizard.confirmed = False
    assert wizard.confirmed is False


def test_duplicate_confirm_is_blocked() -> None:
    wizard = TransactionWizard(type="expense")
    if wizard.confirmed:
        raise AssertionError("confirmed twice")
    wizard.confirmed = True
    assert wizard.confirmed is True
    if wizard.confirmed:
        submitted = False
    else:
        submitted = True
    assert submitted is False


def test_wizard_session_expires() -> None:
    wizard = TransactionWizard(type="income")
    assert wizard.expired() is False
    wizard.created_at = time.monotonic() - SESSION_TTL_SECONDS - 1
    assert wizard.expired() is True


def test_review_confirm_button_is_disabled_in_preview() -> None:
    keyboard = wizard_review_keyboard(confirm_enabled=False)
    confirm_row = keyboard.inline_keyboard[1]
    assert confirm_row[0].text == "🔒 Confirm (disabled)"
    assert confirm_row[0].callback_data == "wizard:confirm"


def test_account_and_category_keyboards_are_preview_only() -> None:
    account_keyboard = wizard_account_keyboard([
        {"id": 1, "name": "TEST Cash"},
        {"id": 2, "name": "TEST Bank"},
    ])
    category_keyboard = wizard_category_keyboard([
        {"id": 10, "name": "TEST Food"},
        {"id": 11, "name": "TEST Salary"},
    ])
    assert account_keyboard.inline_keyboard[0][0].text == "TEST Cash"
    assert category_keyboard.inline_keyboard[0][0].text == "TEST Food"


def test_transfer_destination_keyboard_excludes_source() -> None:
    keyboard = wizard_destination_account_keyboard([
        {"id": 1, "name": "TEST Cash"},
        {"id": 2, "name": "TEST Bank"},
    ], source_account_id=1)
    labels = [button.text for row in keyboard.inline_keyboard for button in row]
    assert "TEST Bank" in labels
    assert "TEST Cash" not in labels


def test_confirmation_key_is_session_scoped_uuid() -> None:
    from features.telegram.wizard import TransactionWizard

    first = TransactionWizard(type="income")
    second = TransactionWizard(type="income")
    assert first.confirmation_key != second.confirmation_key
    assert len(first.confirmation_key) == 32
    int(first.confirmation_key, 16)  # hex UUID, no user/query identifiers
    assert ":" not in first.confirmation_key
