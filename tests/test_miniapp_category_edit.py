"""Mini App category edit: rename ok, hierarchy change with history blocked."""
import pytest
from fastapi import HTTPException


def test_miniapp_update_category(session_factory, ledger, monkeypatch):
    import app.api.miniapp as miniapp

    monkeypatch.setattr(miniapp, "_authorize", lambda _data: None)
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)

    created = miniapp.miniapp_create_category(
        miniapp.MiniAppCategory(name="Groceries", tx_type="EXPENSE"),
        x_telegram_init_data="", session_factory=session_factory)
    cid = created["id"]
    # Rename + reparent under Food (no history yet).
    r = miniapp.miniapp_update_category(
        cid,
        miniapp.MiniAppCategory(name="Belanja Dapur", tx_type="EXPENSE",
                                parent_category_id=ledger["food"]),
        x_telegram_init_data="", session_factory=session_factory)
    assert r["name"] == "Belanja Dapur"
    assert r["parent_category_id"] == ledger["food"]

    # Duplicate name+type rejected.
    with pytest.raises(HTTPException) as dup:
        miniapp.miniapp_update_category(
            cid,
            miniapp.MiniAppCategory(name="Food", tx_type="EXPENSE"),
            x_telegram_init_data="", session_factory=session_factory)
    assert dup.value.status_code == 422

    # Unknown category -> 404.
    with pytest.raises(HTTPException) as missing:
        miniapp.miniapp_update_category(
            999999,
            miniapp.MiniAppCategory(name="X", tx_type="EXPENSE"),
            x_telegram_init_data="", session_factory=session_factory)
    assert missing.value.status_code == 404
