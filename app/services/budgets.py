from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import BudgetConfig, BudgetCycleType, BudgetPeriod


class BudgetValidationError(ValueError):
    pass


def _month_start(year: int, month: int, payday_anchor: int) -> date:
    day = min(payday_anchor, monthrange(year, month)[1])
    return date(year, month, day)


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    absolute_month = year * 12 + month - 1 + offset
    return absolute_month // 12, absolute_month % 12 + 1


def budget_period_dates(
    *,
    cycle_type: BudgetCycleType,
    payday_anchor: int | None,
    reference_date: date,
) -> tuple[date, date]:
    if cycle_type is BudgetCycleType.CALENDAR_MONTH:
        if payday_anchor is not None:
            raise BudgetValidationError("Calendar-month cycles cannot have a payday anchor")
        start = date(reference_date.year, reference_date.month, 1)
        next_year, next_month = _shift_month(reference_date.year, reference_date.month, 1)
        end = date(next_year, next_month, 1) - timedelta(days=1)
        return start, end

    if cycle_type is not BudgetCycleType.PAYDAY:
        raise BudgetValidationError("Unsupported budget cycle type")
    if payday_anchor is None or not 1 <= payday_anchor <= 31:
        raise BudgetValidationError("Payday anchor must be between 1 and 31")

    start = _month_start(reference_date.year, reference_date.month, payday_anchor)
    if reference_date < start:
        start_year, start_month = _shift_month(reference_date.year, reference_date.month, -1)
        start = _month_start(start_year, start_month, payday_anchor)

    next_year, next_month = _shift_month(start.year, start.month, 1)
    next_start = _month_start(next_year, next_month, payday_anchor)
    return start, next_start - timedelta(days=1)


def next_budget_period_dates(
    *,
    previous_end_date: date,
    cycle_type: BudgetCycleType,
    payday_anchor: int | None,
) -> tuple[date, date]:
    if cycle_type is BudgetCycleType.CALENDAR_MONTH:
        if payday_anchor is not None:
            raise BudgetValidationError("Calendar-month cycles cannot have a payday anchor")
        next_year, next_month = _shift_month(previous_end_date.year, previous_end_date.month, 1)
        start = date(next_year, next_month, 1)
        end_year, end_month = _shift_month(next_year, next_month, 1)
        return start, date(end_year, end_month, 1) - timedelta(days=1)

    if cycle_type is not BudgetCycleType.PAYDAY:
        raise BudgetValidationError("Unsupported budget cycle type")
    if payday_anchor is None or not 1 <= payday_anchor <= 31:
        raise BudgetValidationError("Payday anchor must be between 1 and 31")

    start = _month_start(previous_end_date.year, previous_end_date.month, payday_anchor)
    if start <= previous_end_date:
        next_year, next_month = _shift_month(previous_end_date.year, previous_end_date.month, 1)
        start = _month_start(next_year, next_month, payday_anchor)
    end_year, end_month = _shift_month(start.year, start.month, 1)
    next_start = _month_start(end_year, end_month, payday_anchor)
    return start, next_start - timedelta(days=1)


def initial_budget_period_dates(
    *,
    cycle_type: BudgetCycleType,
    payday_anchor: int | None,
    reference_date: date,
) -> tuple[date, date]:
    start, end = budget_period_dates(
        cycle_type=cycle_type,
        payday_anchor=payday_anchor,
        reference_date=reference_date,
    )
    if (
        cycle_type is BudgetCycleType.PAYDAY
        and payday_anchor is not None
        and reference_date < _month_start(
            reference_date.year, reference_date.month, payday_anchor
        )
    ):
        return next_budget_period_dates(
            previous_end_date=end,
            cycle_type=cycle_type,
            payday_anchor=payday_anchor,
        )
    return start, end


def ensure_initial_budget_period(
    *,
    reference_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        config = db.get(BudgetConfig, 1)
        if config is None or not config.active:
            raise BudgetValidationError("An active budget configuration is required")
        start_date, end_date = initial_budget_period_dates(
            cycle_type=config.cycle_type,
            payday_anchor=config.payday_anchor,
            reference_date=reference_date,
        )
        period = db.scalar(
            select(BudgetPeriod).where(
                BudgetPeriod.budget_config_id == config.id,
                BudgetPeriod.start_date == start_date,
            )
        )
        if period is None:
            period = BudgetPeriod(
                budget_config_id=config.id,
                start_date=start_date,
                end_date=end_date,
                overall_limit=0,
            )
            db.add(period)
            db.flush()
        period_id = period.id
    return period_id


def ensure_budget_period(
    *,
    reference_date: date,
    overall_limit: int = 0,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    if overall_limit < 0:
        raise BudgetValidationError("Overall limit cannot be negative")

    with session_factory.begin() as db:
        config = db.get(BudgetConfig, 1)
        if config is None or not config.active:
            raise BudgetValidationError("An active budget configuration is required")

        start_date, end_date = budget_period_dates(
            cycle_type=config.cycle_type,
            payday_anchor=config.payday_anchor,
            reference_date=reference_date,
        )
        period = db.scalar(
            select(BudgetPeriod).where(
                BudgetPeriod.budget_config_id == config.id,
                BudgetPeriod.start_date == start_date,
            )
        )
        if period is None:
            period = BudgetPeriod(
                budget_config_id=config.id,
                start_date=start_date,
                end_date=end_date,
                overall_limit=overall_limit,
            )
            db.add(period)
            db.flush()
        period_id = period.id
    return period_id

def ensure_active_budget_period(
    *,
    reference_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    """Return the period covering ``reference_date``, creating it if needed.

    First-ever setup keeps the historical semantics of
    :func:`ensure_initial_budget_period` (the first period starts at the
    next payday). But once any period exists -- e.g. a future planning
    period created before go-live -- "create active period" must create
    the period that actually covers today instead of returning that
    future period again, which deadlocked planning-ahead-first setup.
    Existing periods (and their overall limits) are never modified.
    """
    with session_factory() as db:
        any_period = db.scalar(select(BudgetPeriod.id).limit(1))
    if any_period is None:
        return ensure_initial_budget_period(
            reference_date=reference_date, session_factory=session_factory
        )
    return ensure_budget_period(
        reference_date=reference_date, session_factory=session_factory
    )
