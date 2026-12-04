"""
Phase 2 Authentication API Router.

Provides four distinct authentication flows plus secure logout & profile lookup:
- POST /api/auth/customer/register
- POST /api/auth/customer/login
- POST /api/auth/admin/register (requires backend-validated invitation code)
- POST /api/auth/admin/login
- POST /api/auth/logout (revokes server-side JWT session)
- GET  /api/auth/me & GET /api/me
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_session_and_user, get_current_user
from backend.app.database import get_db
from backend.app.models import AuthSession, Customer
from backend.app.schemas.auth import (
    AdminRegisterRequest,
    AuthTokenResponse,
    AuthUserOut,
    CustomerRegisterRequest,
    LoginRequest,
    LogoutResponse,
)
from backend.app.schemas.shopping import CustomerOut
from backend.app.services.auth_service import (
    login_user_service,
    logout_session_service,
    register_admin_service,
    register_customer_service,
)

router = APIRouter(prefix="/api", tags=["Authentication"])


@router.post(
    "/auth/customer/register",
    response_model=AuthTokenResponse,
    status_code=201,
    summary="Register a new CUSTOMER account",
)
def register_customer_endpoint(
    payload: CustomerRegisterRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    return register_customer_service(db, payload)


@router.post(
    "/auth/customer/login",
    response_model=AuthTokenResponse,
    summary="Log in as an existing CUSTOMER",
)
def login_customer_endpoint(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    return login_user_service(db, payload, expected_role="CUSTOMER")


@router.post(
    "/auth/admin/register",
    response_model=AuthTokenResponse,
    status_code=201,
    summary="Register a new ADMIN account using a valid backend invitation code",
)
def register_admin_endpoint(
    payload: AdminRegisterRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    return register_admin_service(db, payload)


@router.post(
    "/auth/admin/login",
    response_model=AuthTokenResponse,
    summary="Log in as an existing ADMIN",
)
def login_admin_endpoint(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    return login_user_service(db, payload, expected_role="ADMIN")


@router.post(
    "/auth/logout",
    response_model=LogoutResponse,
    summary="Securely revoke the current authentication session",
)
def logout_endpoint(
    session_and_user: tuple[AuthSession, Customer] = Depends(get_current_session_and_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    session_row, _ = session_and_user
    return logout_session_service(db, jti=session_row.jti)


@router.get("/auth/me", response_model=AuthUserOut, summary="Get currently authenticated user")
def get_auth_me(current_user: Customer = Depends(get_current_user)) -> AuthUserOut:
    return AuthUserOut.model_validate(current_user)


@router.get("/me", response_model=CustomerOut, summary="Get currently authenticated profile")
def get_me(current_user: Customer = Depends(get_current_user)) -> CustomerOut:
    return CustomerOut.model_validate(current_user)
