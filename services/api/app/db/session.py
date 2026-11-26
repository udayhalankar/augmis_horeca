from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from fastapi import Request
from app.core.audit_context import request_context

from app.core.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True, connect_args={'connect_timeout': 5})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db(request: Request):
    with SessionLocal() as session:
        request_context(session, request)
        yield session
