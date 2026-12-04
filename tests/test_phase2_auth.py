"""
Phase 2 Automated Tests — 4-Option Authentication, Secure Admin Invite Codes,
Role-Based Authorization, Secure Logout, and Strict Customer Data Isolation.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    AdminInvitationCode,
    AuthSession,
    Cart,
    CartItem,
    Customer,
    Order,
    Product,
    ProductVariant,
)
from backend.app.services.auth_service import create_admin_invitation_service

client = TestClient(app)


def _unique_email(prefix: str) -> str:
    return f"{prefix}.{uuid.uuid4().hex[:8]}@example.com"


def _cleanup_users_and_invites(emails: list[str], invite_ids: list[int]) -> None:
    with create_session() as db:
        user_ids = list(
            db.scalars(select(Customer.customer_id).where(Customer.email.in_(emails))).all()
        )
        if user_ids:
            cart_ids = list(db.scalars(select(Cart.cart_id).where(Cart.customer_id.in_(user_ids))).all())
            if cart_ids:
                db.execute(delete(CartItem).where(CartItem.cart_id.in_(cart_ids)))
                db.execute(delete(Cart).where(Cart.cart_id.in_(cart_ids)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_(user_ids)))
            db.execute(delete(Customer).where(Customer.customer_id.in_(user_ids)))
        if invite_ids:
            db.execute(delete(AdminInvitationCode).where(AdminInvitationCode.invite_id.in_(invite_ids)))
        db.commit()


def test_unauthenticated_and_header_spoofing_blocked() -> None:
    """Automatic Aarav Sharma login and X-Customer-Id spoofing must be completely blocked (401)."""
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/cart").status_code == 401
    assert client.get("/api/orders").status_code == 401
    assert client.get("/api/admin/orders").status_code == 401

    # Sending legacy X-Customer-Id without a valid Bearer JWT must STILL return 401
    assert client.get("/api/me", headers={"X-Customer-Id": "1"}).status_code == 401
    assert client.get("/api/admin/analytics", headers={"X-Admin-Key": "dev-admin-key"}).status_code == 401


def test_customer_register_login_data_isolation_and_secure_logout() -> None:
    """Test Customer A & B registration, duplicate check, bcrypt login, isolation, and logout."""
    email_a = _unique_email("cust_a")
    email_b = _unique_email("cust_b")

    try:
        # 1. Register Customer A
        reg_a = client.post(
            "/api/auth/customer/register",
            json={
                "name": "Customer Alpha",
                "email": email_a,
                "phone": "+91-9811111111",
                "city": "Bengaluru",
                "delivery_address": "101 MG Road, Bengaluru",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert reg_a.status_code == 201, reg_a.text
        data_a = reg_a.json()
        assert data_a["user"]["role"] == "CUSTOMER"
        assert data_a["user"]["email"] == email_a
        token_a = data_a["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        # Verify password is stored hashed with bcrypt (never plaintext)
        with create_session() as db:
            db_a = db.scalar(select(Customer).where(Customer.email == email_a))
            assert db_a is not None
            assert db_a.password_hash is not None
            assert db_a.password_hash.startswith("$2b$")
            assert "Password123!" not in db_a.password_hash

        # 2. Duplicate email registration -> 409 CONFLICT
        dup_a = client.post(
            "/api/auth/customer/register",
            json={
                "name": "Duplicate Alpha",
                "email": email_a,
                "phone": "+91-9811111111",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert dup_a.status_code == 409

        # 3. Register Customer B
        reg_b = client.post(
            "/api/auth/customer/register",
            json={
                "name": "Customer Beta",
                "email": email_b,
                "phone": "+91-9822222222",
                "password": "BetaPassword99!",
                "confirm_password": "BetaPassword99!",
            },
        )
        assert reg_b.status_code == 201, reg_b.text
        headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

        # 4. Customer A cannot access Admin APIs (403) or log in on Admin Login (403)
        assert client.get("/api/admin/orders", headers=headers_a).status_code == 403
        admin_login_attempt = client.post(
            "/api/auth/admin/login",
            json={"email": email_a, "password": "Password123!"},
        )
        assert admin_login_attempt.status_code == 403

        # 5. Customer A adds an item to their cart -> Customer B's cart stays completely empty!
        with create_session() as db:
            in_stock = db.scalar(select(ProductVariant).where(ProductVariant.stock >= 2).limit(1))
            assert in_stock is not None
            pid, sz = in_stock.product_id, in_stock.size

        add_a = client.post(
            "/api/cart/items",
            headers=headers_a,
            json={"product_id": pid, "size": sz, "quantity": 1},
        )
        assert add_a.status_code == 200
        assert add_a.json()["total_quantity"] == 1

        cart_b = client.get("/api/cart", headers=headers_b)
        assert cart_b.status_code == 200
        assert cart_b.json()["total_quantity"] == 0

        # Customer A cannot access seeded customer #1's order -> 403
        with create_session() as db:
            other_order = db.scalar(select(Order).limit(1))
            assert other_order is not None
            other_oid = other_order.order_id
        assert client.get(f"/api/orders/{other_oid}", headers=headers_a).status_code == 403

        # 6. Secure logout immediately revokes token_a server-side
        logout_resp = client.post("/api/auth/logout", headers=headers_a)
        assert logout_resp.status_code == 200
        assert logout_resp.json()["logged_out"] is True

        # Reusing logged-out token MUST fail with 401
        assert client.get("/api/auth/me", headers=headers_a).status_code == 401

        # 7. Customer A can log back in with correct password (wrong password returns 401)
        bad_pw = client.post(
            "/api/auth/customer/login",
            json={"email": email_a, "password": "WrongPassword!"},
        )
        assert bad_pw.status_code == 401

        good_login = client.post(
            "/api/auth/customer/login",
            json={"email": email_a, "password": "Password123!"},
        )
        assert good_login.status_code == 200
        assert good_login.json()["user"]["email"] == email_a
    finally:
        _cleanup_users_and_invites([email_a, email_b], [])


def test_admin_invitation_codes_registration_revocation_and_rbac() -> None:
    """Test Admin Register requires valid invite code, single-use cap, revoke, and ADMIN RBAC."""
    admin_email_1 = _unique_email("admin1")
    admin_email_2 = _unique_email("admin2")
    created_invite_ids: list[int] = []

    try:
        # 1. Invalid invitation code -> 403 ACCESS_DENIED
        bad_reg = client.post(
            "/api/auth/admin/register",
            json={
                "name": "Fake Admin",
                "email": admin_email_1,
                "phone": "+91-9833333333",
                "password": "AdminPassword123!",
                "confirm_password": "AdminPassword123!",
                "invitation_code": "INVALID-CODE-9999",
            },
        )
        assert bad_reg.status_code == 403

        # 2. Generate a valid single-use invitation code on the backend
        with create_session() as db:
            created = create_admin_invitation_service(
                db,
                created_by_id=None,
                label="Phase 2 Test Invite",
                max_uses=1,
                expires_in_days=1,
            )
            raw_code_1 = created.raw_code
            created_invite_ids.append(created.invitation.invite_id)

        # 3. Register Admin #1 with valid invite code -> 201 + role ADMIN
        ok_reg = client.post(
            "/api/auth/admin/register",
            json={
                "name": "Verified Admin",
                "email": admin_email_1,
                "phone": "+91-9833333333",
                "password": "AdminPassword123!",
                "confirm_password": "AdminPassword123!",
                "invitation_code": raw_code_1,
            },
        )
        assert ok_reg.status_code == 201, ok_reg.text
        admin_data = ok_reg.json()
        assert admin_data["user"]["role"] == "ADMIN"
        admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

        # 4. Reusing exhausted single-use invite code -> 403 ACCESS_DENIED
        reused_reg = client.post(
            "/api/auth/admin/register",
            json={
                "name": "Second Admin",
                "email": admin_email_2,
                "phone": "+91-9844444444",
                "password": "AdminPassword123!",
                "confirm_password": "AdminPassword123!",
                "invitation_code": raw_code_1,
            },
        )
        assert reused_reg.status_code == 403

        # 5. Authenticated Admin can access /api/admin/analytics and generate + revoke a new invite
        assert client.get("/api/admin/analytics", headers=admin_headers).status_code == 200

        new_inv_resp = client.post(
            "/api/admin/invitations",
            headers=admin_headers,
            json={"label": "Revokable Invite", "max_uses": 3, "expires_in_days": 5},
        )
        assert new_inv_resp.status_code == 201
        inv2_id = new_inv_resp.json()["invitation"]["invite_id"]
        raw_code_2 = new_inv_resp.json()["raw_code"]
        created_invite_ids.append(inv2_id)

        rev_resp = client.post(f"/api/admin/invitations/{inv2_id}/revoke", headers=admin_headers)
        assert rev_resp.status_code == 200
        assert rev_resp.json()["is_active"] is False

        # Attempting to register with revoked invite code -> 403
        revoked_reg = client.post(
            "/api/auth/admin/register",
            json={
                "name": "Blocked Admin",
                "email": admin_email_2,
                "phone": "+91-9844444444",
                "password": "AdminPassword123!",
                "confirm_password": "AdminPassword123!",
                "invitation_code": raw_code_2,
            },
        )
        assert revoked_reg.status_code == 403

        # 6. Admin Login works; Customer Login rejects ADMIN account
        assert client.post(
            "/api/auth/customer/login",
            json={"email": admin_email_1, "password": "AdminPassword123!"},
        ).status_code == 403

        admin_login = client.post(
            "/api/auth/admin/login",
            json={"email": admin_email_1, "password": "AdminPassword123!"},
        )
        assert admin_login.status_code == 200
        assert admin_login.json()["user"]["role"] == "ADMIN"
    finally:
        _cleanup_users_and_invites([admin_email_1, admin_email_2], created_invite_ids)
