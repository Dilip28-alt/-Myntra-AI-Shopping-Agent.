"""
Application configuration loaded strictly from environment variables.

Why this file exists:
- Keeps secrets (database passwords, API keys) completely out of Python source code.
- Automatically loads `.env` from the project root during local development.
- Normalizes PostgreSQL connection strings so both `postgresql://` (Supabase/Render style)
  and `postgresql+psycopg2://` work smoothly with SQLAlchemy.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Resolve the repository root: backend/app/config.py -> ../../..
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

# Load `.env` if present (does NOT overwrite already-set OS environment variables)
load_dotenv(dotenv_path=ENV_FILE, override=False)


def normalize_database_url(raw_url: str) -> str:
    """
    Ensure SQLAlchemy uses the psycopg2 driver for PostgreSQL URLs.

    Examples:
        postgres://user:pass@host/db    -> postgresql+psycopg2://user:pass@host/db
        postgresql://user:pass@host/db  -> postgresql+psycopg2://user:pass@host/db
    """
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


@dataclass(frozen=True)
class Settings:
    """Immutable application settings read from environment variables."""

    database_url: str
    gemini_api_key: str
    gemini_model: str
    app_env: str
    log_level: str
    # Day 5 Email Automation settings (defaults safely to database log mode when SMTP is unset)
    email_mode: str = "log"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@myntra-ai-demo.local"
    # Day 6 Admin access token (dev default clearly documented)
    admin_api_key: str = "dev-admin-key"


def get_settings() -> Settings:
    """Load and validate current settings from the environment."""
    raw_db_url = os.getenv("DATABASE_URL", "").strip()
    if not raw_db_url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy `.env.example` to `.env` and "
            "configure your PostgreSQL connection string."
        )

    return Settings(
        database_url=normalize_database_url(raw_db_url),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        # Verified live Google Gemini model supporting function calling (see README.md)
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        app_env=os.getenv("APP_ENV", "development").strip(),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip(),
        email_mode=os.getenv("EMAIL_MODE", "log").strip().lower(),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        smtp_from_email=os.getenv("SMTP_FROM_EMAIL", "noreply@myntra-ai-demo.local").strip(),
        admin_api_key=os.getenv("ADMIN_API_KEY", "dev-admin-key").strip(),
    )
