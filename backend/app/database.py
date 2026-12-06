"""
PostgreSQL database engine, session factory, and declarative base.

Key concepts for beginners:
- `engine`: Manages the pool of connections to PostgreSQL.
- `SessionLocal`: A factory that creates a fresh database session (transaction)
  for each request or script operation.
- `Base`: The base class all SQLAlchemy ORM table models inherit from.
- `get_db()`: Safely opens a session and guarantees it is closed afterwards.
"""

from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models in the project."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """
    Create (and cache) the SQLAlchemy PostgreSQL engine.

    `pool_pre_ping=True` tests stale connections before using them, which is
    especially helpful with hosted PostgreSQL services like Supabase.
    """
    settings = get_settings()
    connect_args = {
        "connect_timeout": 10,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 5,
    }
    # Compact warm pool: avoids repeated TLS handshakes to remote Supabase while
    # staying well within Supavisor Transaction Mode (:6543, 200+ clients) limits.
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_recycle=120,
        pool_size=2,
        max_overflow=3,
        pool_timeout=15,
        connect_args=connect_args,
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return a cached sessionmaker bound to the PostgreSQL engine."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def create_session() -> Session:
    """Create a standalone SQLAlchemy Session (useful in scripts and tests)."""
    factory = get_session_factory()
    return factory()


def get_db() -> Generator[Session, None, None]:
    """
    Dependency generator yielding a database session and closing it cleanly.
    Used by FastAPI endpoints in Day 2 and CLI utilities in Day 1.
    """
    db = create_session()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> bool:
    """Run a lightweight `SELECT 1` query to verify PostgreSQL connectivity."""
    engine = get_engine()
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1")).scalar_one()
        return result == 1
