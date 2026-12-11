"""Telegram TEST service-credential header tests (disposable token)."""

from features.telegram.service_auth import service_auth_headers


def test_no_token_no_header(monkeypatch) -> None:
    monkeypatch.delenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", raising=False)
    assert service_auth_headers() == {}


def test_token_becomes_bearer_header(monkeypatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", "disposable-test-token")
    assert service_auth_headers() == {
        "Authorization": "Bearer disposable-test-token"
    }
