"""
Test authentication helpers for issuing real PostgreSQL-backed JWT Bearer sessions
in automated tests (replaces legacy X-Customer-Id / X-Admin-Key headers).
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from collections.abc import Generator

from sqlalchemy import delete

from backend.app.database import create_session
from backend.app.models import AuthSession, Customer
from backend.app.utils.security import create_access_token, hash_password


def issue_bearer_headers_for_customer(customer_id: int) -> dict[str, str]:
    """Create a real `AuthSession` + signed JWT Bearer header for an existing seeded customer."""
    with create_session() as db:
        customer = db.get(Customer, customer_id)
        assert customer is not None, f"Seeded customer {customer_id} not found."
        token, jti, expires_at = create_access_token(
            user_id=customer.customer_id,
            role=customer.role,
            email=customer.email,
        )
        db.add(
            AuthSession(
                jti=jti,
                user_id=customer.customer_id,
                role=customer.role,
                expires_at=expires_at,
            )
        )
        db.commit()
        return {"Authorization": f"Bearer {token}"}


@contextmanager
def temporary_admin_headers() -> Generator[dict[str, str], None, None]:
    """Create a temporary ADMIN account + JWT Bearer header and clean it up afterwards."""
    email = f"test.admin.{uuid.uuid4().hex[:8]}@example.com"
    admin_id = None
    try:
        with create_session() as db:
            admin = Customer(
                name="Test Admin",
                email=email,
                phone="+91-9000000001",
                city="Bengaluru",
                delivery_address="Admin HQ",
                password_hash=hash_password("AdminTestPass123!"),
                role="ADMIN",
                is_active=True,
            )
            db.add(admin)
            db.flush()
            admin_id = admin.customer_id
            token, jti, expires_at = create_access_token(
                user_id=admin.customer_id,
                role="ADMIN",
                email=admin.email,
            )
            db.add(AuthSession(jti=jti, user_id=admin.customer_id, role="ADMIN", expires_at=expires_at))
            db.commit()
        yield {"Authorization": f"Bearer {token}"}
    finally:
        if admin_id is not None:
            with create_session() as db:
                db.execute(delete(AuthSession).where(AuthSession.user_id == admin_id))
                db.execute(delete(Customer).where(Customer.customer_id == admin_id))
                db.commit()
