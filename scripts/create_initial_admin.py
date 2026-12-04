"""
Secure Initial Administrator & Invitation Code Bootstrap CLI (Phase 2).

Why this script exists:
- Prevents hardcoding admin credentials or invitation codes in React or GitHub.
- Lets the project owner bootstrap either:
  1. A one-time or limited-use Admin Invitation Code to register via the website's
     "Admin Register" form, OR
  2. An initial ADMIN account directly from the terminal.

Examples:
    # Option 1 (Recommended): Generate an invitation code to use on Admin Register
    python scripts/create_initial_admin.py --create-invite --label "Initial Setup" --max-uses 2

    # Option 2: Create an initial ADMIN account directly
    python scripts/create_initial_admin.py --create-admin --name "Store Admin" --email admin@example.com --phone "+91-9876543210"
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy import func, select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import create_session
from backend.app.models import Customer
from backend.app.services.auth_service import create_admin_invitation_service
from backend.app.utils.security import hash_password
from database.migrate_phase2_auth import migrate_phase2_auth


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap initial Admin account or Admin invitation code.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create-invite", action="store_true", help="Generate a secure admin invitation code.")
    group.add_argument("--create-admin", action="store_true", help="Create an initial ADMIN account directly.")

    parser.add_argument("--label", default="Initial Admin Setup", help="Label for the invitation code.")
    parser.add_argument("--max-uses", type=int, default=1, help="Max registrations allowed for this invite.")
    parser.add_argument("--expires-days", type=int, default=7, help="Expiry in days (default: 7).")
    parser.add_argument("--name", help="Admin full name (with --create-admin).")
    parser.add_argument("--email", help="Admin email address (with --create-admin).")
    parser.add_argument("--phone", default="+91-9000000000", help="Admin phone number.")
    parser.add_argument("--password", help="Admin password (omit to enter securely via prompt).")
    args = parser.parse_args()

    # Ensure Phase 2 schema exists
    migrate_phase2_auth()

    with create_session() as db:
        if args.create_invite:
            created = create_admin_invitation_service(
                db,
                created_by_id=None,
                label=args.label,
                max_uses=args.max_uses,
                expires_in_days=args.expires_days,
            )
            print("=" * 68)
            print("SECURE ADMIN INVITATION CODE GENERATED")
            print("=" * 68)
            print(f"Invite ID  : {created.invitation.invite_id}")
            print(f"Label      : {created.invitation.label}")
            print(f"Max Uses   : {created.invitation.max_uses}")
            print(f"Expires At : {created.invitation.expires_at}")
            print(f"RAW CODE   : {created.raw_code}")
            print("=" * 68)
            print("Enter this RAW CODE in the 'Admin Register' tab on http://localhost:5173/")
            print("Keep it private — only its SHA-256 hash is stored in PostgreSQL.")
            return

        # Direct admin account creation
        if not args.name or not args.email:
            parser.error("--create-admin requires --name and --email.")

        email = args.email.strip().lower()
        existing = db.scalar(select(Customer).where(func.lower(Customer.email) == email))
        if existing is not None:
            print(f"[error] An account with email '{email}' already exists (role={existing.role}).")
            sys.exit(1)

        password = args.password or getpass.getpass("Enter strong admin password (min 8 chars): ")
        if len(password) < 8:
            print("[error] Password must be at least 8 characters long.")
            sys.exit(1)

        admin = Customer(
            name=args.name.strip(),
            email=email,
            phone=args.phone.strip(),
            city="Bengaluru",
            delivery_address="Myntra AI Admin HQ",
            password_hash=hash_password(password),
            role="ADMIN",
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        print(f"[success] Initial ADMIN account created: ID={admin.customer_id}, email={admin.email}")


if __name__ == "__main__":
    main()
