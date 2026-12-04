"""
Non-destructive Phase 2 PostgreSQL migration script.

Safely adds authentication columns (`password_hash`, `role`, `is_active`, `created_at`)
to the existing `customers` table and creates `admin_invitation_codes` & `auth_sessions`
WITHOUT deleting any existing products, customers, orders, or returns!

Usage:
    python database/migrate_phase2_auth.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import Base, check_database_connection, get_engine
import backend.app.models  # noqa: F401


def migrate_phase2_auth() -> None:
    if not check_database_connection():
        raise RuntimeError("Could not connect to PostgreSQL database.")

    engine = get_engine()
    alter_statements = [
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);",
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'CUSTOMER';",
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;",
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();",
        "CREATE INDEX IF NOT EXISTS idx_customers_role ON customers (role);",
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'ck_customers_valid_role'
            ) THEN
                ALTER TABLE customers
                ADD CONSTRAINT ck_customers_valid_role CHECK (role IN ('CUSTOMER', 'ADMIN'));
            END IF;
        END$$;
        """,
    ]

    with engine.begin() as conn:
        for stmt in alter_statements:
            conn.execute(text(stmt))

    # Create any new tables (`admin_invitation_codes`, `auth_sessions`) safely
    Base.metadata.create_all(bind=engine)
    print("[migrate_phase2_auth] Success! `customers` auth columns, `admin_invitation_codes`, and `auth_sessions` are ready.")


if __name__ == "__main__":
    migrate_phase2_auth()
