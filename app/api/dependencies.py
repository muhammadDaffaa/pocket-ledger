from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal


def get_session_factory() -> sessionmaker[Session]:
    return SessionLocal