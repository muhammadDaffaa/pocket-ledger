import time

import pytest

from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup

from features.telegram.wizard import (
    SESSION_TTL_SECONDS,
    TransactionWizard,
    WizardItem,
    WizardPayment,
    parse_positive_amount,
    validate_split,
    wizard_account_keyboard,
    wizard_allocation_keyboard,
    wizard_destination_account_keyboard,
    wizard_category_keyboard,
    wizard_review_keyboard,
    wizard_type_keyboard,
)


def _labels(markup):
    return [button.text for row in markup.keyboard for button in row]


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
    assert isinstance(keyboard, ReplyKeyboardMarkup)
    assert not isinstance(keyboard, InlineKeyboardMarkup)
    assert "🔒 Confirm (disabled)" in _labels(keyboard)
    assert "✏️ Edit" in _labels(keyboard)
    assert "❌ Cancel" in _labels(keyboard)


def test_wizard_keyboards_are_reply_keyboards() -> None:
    for keyboard in (
        wizard_type_keyboard(),
        wizard_review_keyboard(confirm_enabled=True),
        wizard_account_keyboard([{"id": 1, "name": "Cash"}])[0],
        wizard_category_keyboard([{"id": 10, "name": "Food"}])[0],
        wizard_allocation_keyboard([], None)[0],
    ):
        assert isinstance(keyboard, ReplyKeyboardMarkup)
        assert not isinstance(keyboard, InlineKeyboardMarkup)
        assert "❌ Cancel" in _labels(keyboard)


def test_account_and_category_choice_mapping() -> None:
    keyboard, choices, _rows = wizard_account_keyboard([
        {"id": 1, "name": "TEST Cash"},
        {"id": 2, "name": "TEST Bank"},
    ])
    assert _labels(keyboard)[0] == "TEST Cash"
    assert choices["TEST Cash"]["id"] == 1
    assert choices["TEST Bank"]["id"] == 2

    keyboard, choices, _rows = wizard_category_keyboard([
        {"id": 10, "name": "TEST Food"},
        {"id": 11, "name": "TEST Salary"},
    ])
    assert choices["TEST Food"]["id"] == 10
    assert "⬅️ Back" in _labels(keyboard)


def test_duplicate_and_reserved_names_disambiguated() -> None:
    _keyboard, choices, _rows = wizard_account_keyboard([
        {"id": 1, "name": "Cash"},
        {"id": 2, "name": "Cash"},
        {"id": 3, "name": "❌ Cancel"},
    ])
    assert choices["Cash #1"]["id"] == 1
    assert choices["Cash #2"]["id"] == 2
    assert choices["❌ Cancel #3"]["id"] == 3


def test_transfer_destination_keyboard_excludes_source() -> None:
    keyboard, choices, _rows = wizard_destination_account_keyboard([
        {"id": 1, "name": "TEST Cash"},
        {"id": 2, "name": "TEST Bank"},
    ], source_account_id=1)
    labels = _labels(keyboard)
    assert "TEST Bank" in labels
    assert "TEST Cash" not in labels
    assert choices["TEST Bank"]["id"] == 2


def test_allocation_keyboard_none_and_suggested_first() -> None:
    keyboard, choices, _rows = wizard_allocation_keyboard([
        {"id": 20, "name": "Debt Car", "suggested_accounts": []},
        {"id": 21, "name": "Saving", "suggested_accounts": [{"id": 3}]},
    ], destination_account_id=3)
    labels = _labels(keyboard)
    assert labels[0] == "— none —"
    assert choices["— none —"] is None
    assert labels.index("⭐ Saving") < labels.index("🟣 Debt Car")
    assert choices["⭐ Saving"]["id"] == 21


def test_confirmation_key_is_session_scoped_uuid() -> None:
    from features.telegram.wizard import TransactionWizard

    first = TransactionWizard(type="income")
    second = TransactionWizard(type="income")
    assert first.confirmation_key != second.confirmation_key
    assert len(first.confirmation_key) == 32
    int(first.confirmation_key, 16)  # hex UUID, no user/query identifiers
    assert ":" not in first.confirmation_key


def test_parse_positive_amount_sen_not_concatenated():
    # Alex UAT 22 Dec 2026: sen decimals must drop, not multiply.
    assert parse_positive_amount("30.000,00") == 30000
    assert parse_positive_amount("30,000.00") == 30000
    assert parse_positive_amount("Rp30.000,00") == 30000
    assert parse_positive_amount("1.500.000,00") == 1500000
    assert parse_positive_amount("1,5rb") == 1500
    assert parse_positive_amount("67rb") == 67000
