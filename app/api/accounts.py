from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.catalog import list_accounts

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


@router.get("")
def get_accounts(
    include_inactive: bool = False,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_accounts(
        include_inactive=include_inactive,
        session_factory=session_factory,
    )