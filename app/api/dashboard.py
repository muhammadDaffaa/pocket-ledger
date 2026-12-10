from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.kpis import get_kpis

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(
    start_date: date | None = None,
    end_date: date | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    today = date.today()
    start_date = start_date or date(today.year, today.month, 1)
    end_date = end_date or today
    result = get_kpis(
        start_date=start_date,
        end_date=end_date,
        session_factory=session_factory,
    )
    return {
        "net_worth": result.net_worth,
        "cashflow": result.cashflow,
        "spending": result.spending,
        "available_money": result.available_money,
    }