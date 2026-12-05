"""
Phase 5 Non-Destructive Database Migration: Human Support Handoff & Persistent Chat.

Safely upgrades an existing PostgreSQL database WITHOUT dropping any existing data:
1. Adds `conversation_summary` and `escalated_reason` columns to `support_tickets`.
2. Creates `chat_sessions` and `chat_messages` tables for persistent multi-turn chat
   and live Admin -> Customer human agent replies.

Usage:
    python database/migrate_phase5_handoff.py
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
    "ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS conversation_summary TEXT;",
    "ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS escalated_reason VARCHAR(40) NOT NULL DEFAULT 'CUSTOMER_REQUEST';",
    "CREATE INDEX IF NOT EXISTS idx_support_tickets_session_id ON support_tickets (session_id);",
    "ALTER TABLE support_tickets DROP CONSTRAINT IF EXISTS ck_support_tickets_valid_reason;",
    """
    ALTER TABLE support_tickets ADD CONSTRAINT ck_support_tickets_valid_reason CHECK (
        escalated_reason IN ('CUSTOMER_REQUEST', 'AI_UNRESOLVED', 'MANUAL_BUTTON')
    );
    """,
]


def run_migration() -> None:
    print("Running Phase 5 non-destructive Human Support Handoff migration...")
    engine = get_engine()
    # Create chat_sessions & chat_messages if they don't exist yet
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        for stmt in MIGRATION_STATEMENTS:
            conn.execute(text(stmt))

        tables = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name IN ('chat_sessions', 'chat_messages', 'support_tickets') "
                "ORDER BY table_name"
            )
        ).scalars().all()
    print(f"OK: Verified Phase 5 tables: {', '.join(tables)}")


if __name__ == "__main__":
    run_migration()
