"""
Shared Pytest fixtures for database testing.

Each test that writes temporary rows receives a SQLAlchemy session wrapped in
an outer transaction that is rolled back at teardown, keeping seeded PostgreSQL
data clean and repeatable.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

# Ensure project root is importable regardless of where pytest is invoked from
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import create_session, get_engine


@pytest.fixture(autouse=True)
def _default_offline_email_mode_for_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Prevent automated pytest runs from sending real SMTP/Resend emails to fake
    seeded addresses (e.g. `@example.com` / `@myntra-demo.in`).
    Tests that verify SMTP or Resend providers override `EMAIL_MODE` explicitly
    with mocked network/SMTP clients.
    """
    monkeypatch.setenv("EMAIL_MODE", "log")


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Read/write session connected to PostgreSQL, closed after each test."""
    session = create_session()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(scope="function")
def transactional_db_session() -> Generator[Session, None, None]:
    """
    Isolated session wrapped in a transaction + nested savepoint.
    Any inserts/updates performed inside a test are completely rolled back.
    """
    engine = get_engine()
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()
