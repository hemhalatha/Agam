import logging
import os
from functools import lru_cache
from typing import Generator

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class DatabaseNotConfigured(RuntimeError):
    """Raised when PostgreSQL has not yet been configured for the application."""


def resolve_database_url() -> str:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise DatabaseNotConfigured("DATABASE_URL is not configured.")
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


@lru_cache(maxsize=4)
def _engine_for_url(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def get_engine() -> Engine:
    return _engine_for_url(resolve_database_url())


def get_database_session() -> Generator[Session, None, None]:
    try:
        engine = get_engine()
    except DatabaseNotConfigured as error:
        raise HTTPException(
            status_code=503,
            detail="Database storage is not configured yet.",
        ) from error
    except SQLAlchemyError as error:
        logger.error("Database configuration failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Database storage is temporarily unavailable.",
        ) from error

    session = Session(engine)
    try:
        yield session
    except SQLAlchemyError as error:
        session.rollback()
        logger.error("Database operation failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Database storage is temporarily unavailable.",
        ) from error
    finally:
        session.close()


def get_wishlist_session() -> Generator[Session, None, None]:
    try:
        engine = get_engine()
    except DatabaseNotConfigured as error:
        raise HTTPException(
            status_code=503,
            detail="Wishlist storage is not configured yet.",
        ) from error
    except SQLAlchemyError as error:
        logger.error("Wishlist database configuration failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Wishlist storage is temporarily unavailable.",
        ) from error

    session = Session(engine)
    try:
        yield session
    except SQLAlchemyError as error:
        session.rollback()
        logger.error("Wishlist database operation failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Wishlist storage is temporarily unavailable.",
        ) from error
    finally:
        session.close()
