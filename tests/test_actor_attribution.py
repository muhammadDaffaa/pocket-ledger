"""S2-C trusted actor attribution tests (isolated in-memory DB)."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models.domain import AuditEvent, Base
from app.security.auth import Environment, Principal, Role
from app.security.context import (
    audit_actor,
    audit_correlation_id,
    reset_current_principal,
    set_current_principal,
)
from app.services.functional import record_audit_event


def _factory():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def _principal() -> Principal:
    return Principal(
        subject="svc:telegram-test",
        display_name="Telegram TEST",
        roles=frozenset({Role.OPERATOR}),
        auth_method="bearer",
        channel="telegram_bot",
        environment=Environment.TEST,
        correlation_id="corr-s2c-1",
    )


def test_actor_unknown_without_principal() -> None:
    assert audit_actor() == "UNKNOWN"
    assert audit_correlation_id() is None
    factory = _factory()
    record_audit_event(
        operation="TEST_OP", source="API", session_factory=factory
    )
    with factory() as db:
        event = db.scalars(select(AuditEvent)).one()
    assert event.actor == "UNKNOWN"
    assert event.correlation_id is None


def test_actor_from_trusted_principal_context() -> None:
    factory = _factory()
    token = set_current_principal(_principal())
    try:
        assert audit_actor() == "svc:telegram-test"
        record_audit_event(
            operation="TEST_OP", source="API", session_factory=factory
        )
    finally:
        reset_current_principal(token)
    assert audit_actor() == "UNKNOWN"
    with factory() as db:
        event = db.scalars(select(AuditEvent)).one()
    assert event.actor == "svc:telegram-test"
    assert event.correlation_id == "corr-s2c-1"
    assert event.source == "API"
