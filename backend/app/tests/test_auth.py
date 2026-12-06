"""Authentication, JWT, and RBAC tests."""

from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.user import User
from app.tests.conftest import register_and_login


@pytest.mark.anyio
async def test_register_and_login_success(client: httpx.AsyncClient, db_session: Session):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Priya Nair",
            "email": "Priya.Nair@example.com",
            "password": "StrongPassword!123",
            "role": "auditor",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["email"] == "priya.nair@example.com"
    assert data["role"] == "auditor"
    assert "hashed_password" not in data
    assert "password" not in data

    # Verify plain-text password is never stored in database.
    user_in_db = db_session.scalar(select(User).where(User.email == "priya.nair@example.com"))
    assert user_in_db is not None
    assert user_in_db.hashed_password != "StrongPassword!123"
    assert user_in_db.hashed_password.startswith("$argon2")

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "priya.nair@example.com", "password": "StrongPassword!123"},
    )
    assert login.status_code == 200
    token_data = login.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["access_token"]
    assert "hashed_password" not in token_data["user"]

    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "priya.nair@example.com"

    logout = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert logout.status_code == 200


@pytest.mark.anyio
async def test_duplicate_email_registration_rejected(client: httpx.AsyncClient):
    payload = {
        "full_name": "Auditor One",
        "email": "dup@example.com",
        "password": "StrongPassword!123",
        "role": "auditor",
    }
    first = await client.post("/api/v1/auth/register", json=payload)
    assert first.status_code == 201

    second = await client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


@pytest.mark.anyio
async def test_admin_registration_bootstrap_and_restriction(client: httpx.AsyncClient):
    # First admin bootstrap succeeds without prior token.
    _admin, admin_token = await register_and_login(
        client,
        full_name="Root Admin",
        email="admin1@example.com",
        role="admin",
    )

    # Unauthenticated registration of a second admin is blocked.
    unauth_admin = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Rogue Admin",
            "email": "rogue@example.com",
            "password": "StrongPassword!123",
            "role": "admin",
        },
    )
    assert unauth_admin.status_code == 403
    assert unauth_admin.json()["error"]["code"] == "ADMIN_REGISTRATION_RESTRICTED"

    # Existing admin can create another admin.
    auth_admin = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Second Admin",
            "email": "admin2@example.com",
            "password": "StrongPassword!123",
            "role": "admin",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert auth_admin.status_code == 201


@pytest.mark.anyio
async def test_incorrect_password_and_invalid_jwt(client: httpx.AsyncClient):
    await register_and_login(
        client,
        full_name="Tester",
        email="tester@example.com",
        password="CorrectPassword!123",
        role="reviewer",
    )

    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "tester@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Missing token
    no_auth = await client.get("/api/v1/auth/me")
    assert no_auth.status_code == 401

    # Malformed token
    bad_jwt = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert bad_jwt.status_code == 401
    assert bad_jwt.json()["error"]["code"] == "INVALID_TOKEN"

    # Expired token
    settings = get_settings()
    expired_payload = {
        "sub": "00000000-0000-0000-0000-000000000001",
        "email": "tester@example.com",
        "role": "reviewer",
        "type": "access",
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(expired_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    exp_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert exp_resp.status_code == 401
    assert exp_resp.json()["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.anyio
async def test_inactive_account_blocked(client: httpx.AsyncClient, db_session: Session):
    _user, token = await register_and_login(
        client,
        full_name="Inactive User",
        email="inactive@example.com",
        password="StrongPassword!123",
        role="auditor",
    )

    user_obj = db_session.scalar(select(User).where(User.email == "inactive@example.com"))
    assert user_obj is not None
    user_obj.is_active = False
    db_session.commit()

    login_attempt = await client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": "StrongPassword!123"},
    )
    assert login_attempt.status_code == 403
    assert login_attempt.json()["error"]["code"] == "INACTIVE_ACCOUNT"

    me_attempt = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_attempt.status_code == 403
    assert me_attempt.json()["error"]["code"] == "INACTIVE_ACCOUNT"


@pytest.mark.anyio
async def test_rbac_enforcement_on_conversation_endpoints(client: httpx.AsyncClient):
    _reviewer, reviewer_token = await register_and_login(
        client,
        full_name="Reviewer User",
        email="reviewer@example.com",
        role="reviewer",
    )
    _auditor, auditor_token = await register_and_login(
        client,
        full_name="Auditor User",
        email="auditor@example.com",
        role="auditor",
    )

    sample_payload = {
        "external_conversation_id": "CALL_RBAC_1",
        "turns": [
            {"turn_number": 1, "speaker": "customer", "text": "Hello"},
            {"turn_number": 2, "speaker": "agent", "text": "Hi, how can I help?"},
        ],
    }

    # Unauthenticated access rejected
    unauth = await client.get("/api/v1/conversations")
    assert unauth.status_code == 401

    # Reviewer cannot ingest conversations
    rev_post = await client.post(
        "/api/v1/conversations",
        json=sample_payload,
        headers={"Authorization": f"Bearer {reviewer_token}"},
    )
    assert rev_post.status_code == 403
    assert rev_post.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    # Auditor can ingest conversations
    aud_post = await client.post(
        "/api/v1/conversations",
        json=sample_payload,
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert aud_post.status_code == 202

    # Reviewer can read conversations
    rev_get = await client.get(
        "/api/v1/conversations",
        headers={"Authorization": f"Bearer {reviewer_token}"},
    )
    assert rev_get.status_code == 200
    assert rev_get.json()["total"] == 1
