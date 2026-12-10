from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.models.domain import CategoryType
from app.services.catalog import list_categories

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("")
def get_categories(
    tx_type: CategoryType | None = None,
    include_inactive: bool = False,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_categories(
        tx_type=tx_type,
        include_inactive=include_inactive,
        session_factory=session_factory,
    )