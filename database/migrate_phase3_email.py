"""
Phase 3 Non-Destructive Database Migration: Outbound Email Audit & Reliability Upgrade.

Safely upgrades an existing PostgreSQL database WITHOUT dropping or losing data:
1. Adds audit & reliability columns to `email_notifications`:
   - `html_body`, `provider`, `provider_message_id`, `reply_to_address`,
     `correlation_tag`, `is_simulated`, `error_message`, `retry_count`,
     `idempotency_key`, `sent_at`
2. Updates check constraints so `RETURN_REASON_PROMPT` event type, `PENDING`
   delivery status, and `log`/`smtp`/`resend` providers are allowed.
3. Adds unique index on `idempotency_key` to prevent duplicate automated emails.

Run from the repository root:
    python database/migrate_phase3_email.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import get_engine  # noqa: E402


MIGRATION_STATEMENTS = [
    # 1. Add new columns idempotently
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS html_body TEXT;",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS provider VARCHAR(20) NOT NULL DEFAULT 'log';",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS provider_message_id VARCHAR(160);",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS reply_to_address VARCHAR(255);",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS correlation_tag VARCHAR(80);",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS is_simulated BOOLEAN NOT NULL DEFAULT TRUE;",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS error_message TEXT;",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS retry_count INTEGER NOT NULL DEFAULT 0;",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(120);",
    "ALTER TABLE email_notifications ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ;",
    # 2. Backfill existing SENT rows as non-simulated if any existed
    "UPDATE email_notifications SET is_simulated = FALSE WHERE delivery_status = 'SENT' AND is_simulated IS TRUE;",
    # 3. Replace check constraints cleanly to allow new event/status/provider values
    "ALTER TABLE email_notifications DROP CONSTRAINT IF EXISTS ck_email_notifications_valid_event;",
    """
    ALTER TABLE email_notifications ADD CONSTRAINT ck_email_notifications_valid_event CHECK (
        event_type IN (
            'ORDER_CONFIRMATION', 'SHIPPING_UPDATE', 'DELIVERY_UPDATE',
            'RETURN_REASON_PROMPT', 'RETURN_CONFIRMATION', 'RETURN_REJECTED', 'SUPPORT_HANDOFF'
        )
    );
    """,
    "ALTER TABLE email_notifications DROP CONSTRAINT IF EXISTS ck_email_notifications_valid_status;",
    """
    ALTER TABLE email_notifications ADD CONSTRAINT ck_email_notifications_valid_status CHECK (
        delivery_status IN ('PENDING', 'LOGGED', 'SENT', 'FAILED')
    );
    """,
    "ALTER TABLE email_notifications DROP CONSTRAINT IF EXISTS ck_email_notifications_valid_provider;",
    """
    ALTER TABLE email_notifications ADD CONSTRAINT ck_email_notifications_valid_provider CHECK (
        provider IN ('log', 'smtp', 'resend')
    );
    """,
    # 4. Indexes + unique idempotency constraint
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_email_notifications_idempotency_key ON email_notifications (idempotency_key) WHERE idempotency_key IS NOT NULL;",
    "CREATE INDEX IF NOT EXISTS idx_email_notifications_delivery_status ON email_notifications (delivery_status);",
]


def run_migration() -> None:
    print("Running Phase 3 non-destructive email schema migration...")
    engine = get_engine()
    with engine.begin() as conn:
        for stmt in MIGRATION_STATEMENTS:
            conn.execute(text(stmt))

        cols = conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'email_notifications' ORDER BY ordinal_position"
            )
        ).scalars().all()
    print(f"OK: email_notifications now has {len(cols)} columns: {', '.join(cols)}")


if __name__ == "__main__":
    run_migration()
