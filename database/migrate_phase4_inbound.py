"""
Phase 4 Non-Destructive Database Migration:
1. Adds `ORDER_CANCELLED` to `email_notifications` valid events constraint.
2. Creates `inbound_email_events` (duplicate webhook/IMAP protection) and
   `email_return_conversations` (two-step RETURN -> ask reason -> confirm state machine).

Usage:
    python database/migrate_phase4_inbound.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import Base, get_engine  # noqa: E402
import backend.app.models  # noqa: F401, E402


MIGRATION_STATEMENTS = [
    "ALTER TABLE email_notifications DROP CONSTRAINT IF EXISTS ck_email_notifications_valid_event;",
    """
    ALTER TABLE email_notifications ADD CONSTRAINT ck_email_notifications_valid_event CHECK (
        event_type IN (
            'ORDER_CONFIRMATION', 'ORDER_CANCELLED', 'SHIPPING_UPDATE', 'DELIVERY_UPDATE',
            'RETURN_REASON_PROMPT', 'RETURN_CONFIRMATION', 'RETURN_REJECTED', 'SUPPORT_HANDOFF'
        )
    );
    """,
]


def run_migration() -> None:
    print("Running Phase 4 non-destructive Inbound Email Return migration...")
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        for stmt in MIGRATION_STATEMENTS:
            conn.execute(text(stmt))
        tables = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' "
                "AND table_name IN ('email_notifications', 'inbound_email_events', 'email_return_conversations') "
                "ORDER BY table_name"
            )
        ).scalars().all()
    print(f"OK: Verified Phase 4 tables: {', '.join(tables)}")


if __name__ == "__main__":
    run_migration()
