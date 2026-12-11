"""Telegram TEST service-credential header tests (disposable token)."""

from features.telegram.service_auth import service_auth_headers


def test_no_token_no_header(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", raising=False)
    monkeypatch.setenv(
        "POCKET_LEDGER_TEST_SERVICE_TOKEN_FILE", str(tmp_path / "missing.env")
    )
    assert service_auth_headers() == {}


def test_token_becomes_bearer_header(monkeypatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", "disposable-test-token")
    assert service_auth_headers() == {
        "Authorization": "Bearer disposable-test-token"
    }


def test_token_loaded_from_runtime_env_file(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", raising=False)
    env_file = tmp_path / "telegram-test.env"
    env_file.write_text("POCKET_LEDGER_TEST_SERVICE_TOKEN=disposable-file-token\n")
    monkeypatch.setenv("POCKET_LEDGER_TEST_SERVICE_TOKEN_FILE", str(env_file))
    assert service_auth_headers() == {
        "Authorization": "Bearer disposable-file-token"
    }
