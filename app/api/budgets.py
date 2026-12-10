from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.budgets import ensure_budget_period
from app.services.catalog import list_budget_periods

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


@router.get("/periods")
def get_periods(
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_budget_periods(
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
        session_factory=session_factory,
    )


@router.post("/periods", status_code=201)
def post_period(
    reference_date: date,
    overall_limit: int = 0,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    period_id = ensure_budget_period(
        reference_date=reference_date,
        overall_limit=overall_limit,
        session_factory=session_factory,
    )
    return {"budget_period_id": period_id}