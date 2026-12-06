"""
Phase 6 Non-Destructive Database Migration: Tool Execution Logs & AI Usage/Cost Logs.

Creates:
1. `tool_execution_logs` — stores every AI tool call with PII-masked JSON input/output,
   execution status, latency (ms), and timestamp.
2. `ai_usage_logs` — stores real Gemini token counts and calculated USD cost per turn.

Usage:
    python database/migrate_phase6_analytics.py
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


def run_migration() -> None:
    print("Running Phase 6 non-destructive Tool Execution & AI Cost migration...")
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        tables = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' "
                "AND table_name IN ('tool_execution_logs', 'ai_usage_logs') "
                "ORDER BY table_name"
            )
        ).scalars().all()
    print(f"OK: Verified Phase 6 tables: {', '.join(tables)}")


if __name__ == "__main__":
    run_migration()
