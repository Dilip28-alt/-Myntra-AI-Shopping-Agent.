"""
Phase 2 Authentication & Admin Invitation Code Service.

Handles:
- Customer registration (bcrypt password hash, duplicate email check, role='CUSTOMER').
- Customer login (bcrypt verification, role='CUSTOMER' enforcement, server-side AuthSession + JWT).
- Admin registration (backend-only hashed invitation code validation under row lock, role='ADMIN').
- Admin login (bcrypt verification, role='ADMIN' enforcement, server-side AuthSession + JWT).
- Secure logout (marks `auth_sessions.revoked_at = NOW()` so token can never be reused).
- Admin invitation code generation, listing, and revocation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import AdminInvitationCode, AuthSession, Customer
from backend.app.schemas.auth import (
    AdminRegisterRequest,
    AuthTokenResponse,
    AuthUserOut,
    CreatedInvitationOut,
    CustomerRegisterRequest,
    InvitationCodeOut,
    LoginRequest,
    LogoutResponse,
)
from backend.app.utils.exceptions import (
    AccessDeniedError,
    AuthenticationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from backend.app.utils.security import (
    create_access_token,
    generate_invite_code,
    hash_invite_code,
    hash_password,
    verify_password,
)


def _issue_session_token(db: Session, user: Customer) -> AuthTokenResponse:
    """Create a signed JWT and persist its `jti` in PostgreSQL `auth_sessions`."""
    token, jti, expires_at = create_access_token(
        user_id=user.customer_id,
        role=user.role,
        email=user.email,
    )
    session_row = AuthSession(
        jti=jti,
        user_id=user.customer_id,
        role=user.role,
        expires_at=expires_at,
    )
    db.add(session_row)
    db.commit()
    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        expires_at=expires_at,
        user=AuthUserOut.model_validate(user),
    )


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _serialize_invite(inv: AdminInvitationCode) -> InvitationCodeOut:
    now = datetime.now(timezone.utc)
    expired = inv.expires_at is not None and now > inv.expires_at
    active = inv.revoked_at is None and (not expired) and inv.uses_count < inv.max_uses
    return InvitationCodeOut(
        invite_id=inv.invite_id,
        code_prefix=inv.code_prefix,
        label=inv.label,
        max_uses=inv.max_uses,
        uses_count=inv.uses_count,
        expires_at=inv.expires_at,
        revoked_at=inv.revoked_at,
        created_at=inv.created_at,
        is_active=active,
    )


def register_customer_service(db: Session, payload: CustomerRegisterRequest) -> AuthTokenResponse:
    """Register a new CUSTOMER account with bcrypt password hashing and return a live session."""
    email = _normalize_email(str(payload.email))
    existing = db.scalar(select(Customer).where(func.lower(Customer.email) == email))
    if existing is not None:
        raise ConflictError("An account with this email address already exists. Please log in instead.")

    city = payload.city.strip() or "Bengaluru"
    address = payload.delivery_address.strip() or f"{city}, India"

    customer = Customer(
        name=payload.name.strip(),
        email=email,
        phone=payload.phone.strip(),
        city=city,
        delivery_address=address,
        password_hash=hash_password(payload.password),
        role="CUSTOMER",
        is_active=True,
    )
    db.add(customer)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email address already exists.") from exc

    return _issue_session_token(db, customer)


def register_admin_service(db: Session, payload: AdminRegisterRequest) -> AuthTokenResponse:
    """
    Register a new ADMIN account strictly gated by a valid backend invitation code.

    Locks the `admin_invitation_codes` row (`FOR UPDATE`) so a single-use invite code
    cannot be raced by two simultaneous admin registration requests.
    """
    email = _normalize_email(str(payload.email))
    existing = db.scalar(select(Customer).where(func.lower(Customer.email) == email))
    if existing is not None:
        raise ConflictError("An account with this email address already exists.")

    code_hash = hash_invite_code(payload.invitation_code)
    invite = db.scalar(
        select(AdminInvitationCode)
        .where(AdminInvitationCode.code_hash == code_hash)
        .with_for_update()
    )

    now = datetime.now(timezone.utc)
    if invite is None:
        raise AccessDeniedError("Invalid admin invitation code.")
    if invite.revoked_at is not None:
        raise AccessDeniedError("This admin invitation code has been revoked.")
    if invite.expires_at is not None and now > invite.expires_at:
        raise AccessDeniedError("This admin invitation code has expired.")
    if invite.uses_count >= invite.max_uses:
        raise AccessDeniedError("This admin invitation code has already reached its usage limit.")

    admin_user = Customer(
        name=payload.name.strip(),
        email=email,
        phone=payload.phone.strip(),
        city="Bengaluru",
        delivery_address="Myntra AI Admin HQ",
        password_hash=hash_password(payload.password),
        role="ADMIN",
        is_active=True,
    )
    db.add(admin_user)
    invite.uses_count += 1
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email address already exists.") from exc

    return _issue_session_token(db, admin_user)


def login_user_service(db: Session, payload: LoginRequest, *, expected_role: str) -> AuthTokenResponse:
    """Authenticate an existing CUSTOMER or ADMIN account with bcrypt password verification."""
    email = _normalize_email(str(payload.email))
    user = db.scalar(select(Customer).where(func.lower(Customer.email) == email))

    if user is None or not verify_password(payload.password, user.password_hash):
        raise AuthenticationError("Invalid email address or password.")
    if not user.is_active:
        raise AccessDeniedError("This account has been deactivated.")
    if user.role != expected_role:
        if expected_role == "ADMIN":
            raise AccessDeniedError("This account does not have administrator privileges. Please use Customer Login.")
        raise AccessDeniedError("Administrator accounts must sign in using Admin Login.")

    return _issue_session_token(db, user)


def logout_session_service(db: Session, *, jti: str) -> LogoutResponse:
    """Immediately revoke the current JWT session in PostgreSQL."""
    session_row = db.scalar(select(AuthSession).where(AuthSession.jti == jti))
    if session_row is not None and session_row.revoked_at is None:
        session_row.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return LogoutResponse(logged_out=True, message="You have been securely logged out.")


def create_admin_invitation_service(
    db: Session,
    *,
    created_by_id: int | None,
    label: str = "Admin Invitation",
    max_uses: int = 1,
    expires_in_days: int | None = 7,
    custom_raw_code: str | None = None,
) -> CreatedInvitationOut:
    """Create a hashed, revocable admin invitation code in PostgreSQL."""
    raw_code = (custom_raw_code.strip().upper() if custom_raw_code else generate_invite_code())
    if len(raw_code) < 6:
        raise ValidationError("Invitation code must be at least 6 characters long.")

    code_hash = hash_invite_code(raw_code)
    existing = db.scalar(select(AdminInvitationCode).where(AdminInvitationCode.code_hash == code_hash))
    if existing is not None:
        raise ConflictError("That invitation code already exists.")

    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=expires_in_days)
        if expires_in_days is not None
        else None
    )
    invite = AdminInvitationCode(
        code_hash=code_hash,
        code_prefix=raw_code[:12],
        label=label.strip() or "Admin Invitation",
        created_by_id=created_by_id,
        max_uses=max_uses,
        uses_count=0,
        expires_at=expires_at,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)

    return CreatedInvitationOut(
        invitation=_serialize_invite(invite),
        raw_code=raw_code,
    )


def list_admin_invitations_service(db: Session) -> list[InvitationCodeOut]:
    rows = db.scalars(
        select(AdminInvitationCode).order_by(AdminInvitationCode.created_at.desc())
    ).all()
    return [_serialize_invite(r) for r in rows]


def revoke_admin_invitation_service(db: Session, *, invite_id: int) -> InvitationCodeOut:
    invite = db.get(AdminInvitationCode, invite_id)
    if invite is None:
        raise NotFoundError(f"Invitation #{invite_id} was not found.")
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(invite)
    return _serialize_invite(invite)
