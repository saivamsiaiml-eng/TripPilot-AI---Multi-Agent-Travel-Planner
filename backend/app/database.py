import os
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def configured_database_url() -> str:
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise HTTPException(
            status_code=503,
            detail=(
                "PostgreSQL is not configured. Set DATABASE_URL and start the "
                "local database service."
            ),
        )
    return database_url


@lru_cache(maxsize=8)
def engine_for_url(database_url: str) -> Engine:
    engine_options: dict[str, object] = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        engine_options["connect_args"] = {"check_same_thread": False}
        if database_url in {"sqlite://", "sqlite:///:memory:"}:
            engine_options["poolclass"] = StaticPool
    return create_engine(database_url, **engine_options)


@lru_cache(maxsize=8)
def session_factory_for_url(database_url: str) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine_for_url(database_url),
        autoflush=False,
        expire_on_commit=False,
    )
