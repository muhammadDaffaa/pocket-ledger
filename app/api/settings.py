from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.catalog import get_budget_config

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    return {"budget": get_budget_config(session_factory=session_factory)}