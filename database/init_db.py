"""
Database initialization script for Day 1.

Usage:
    python database/init_db.py          # Creates any missing tables safely
    python database/init_db.py --reset  # Drops and recreates all tables (DEV ONLY)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect

# Allow running this script directly from the project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import Base, check_database_connection, get_engine

# Importing models registers all 8 tables on Base.metadata
import backend.app.models  # noqa: F401


def init_database(reset: bool = False) -> list[str]:
    """Verify PostgreSQL connectivity and create all Day 1 tables."""
    if not check_database_connection():
        raise RuntimeError("Failed to connect to PostgreSQL database.")

    engine = get_engine()

    if reset:
        print("[init_db] Dropping existing tables...")
        Base.metadata.drop_all(bind=engine)

    print("[init_db] Creating tables if they do not exist...")
    Base.metadata.create_all(bind=engine)

    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names())
    print(f"[init_db] Success! Tables in PostgreSQL ({len(tables)}): {', '.join(tables)}")
    return tables


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize Myntra AI Shopping Agent PostgreSQL schema.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop all existing tables and recreate them from scratch (development only).",
    )
    args = parser.parse_args()
    init_database(reset=args.reset)


if __name__ == "__main__":
    main()
