from datetime import datetime, timedelta, timezone

import pytest

from fastapi import HTTPException
import jwt

from backend import crud, schemas
from backend.config import settings
from backend.dependencies import get_current_user
from backend.models_db import AuthRateLimitBucket
from backend.models_db import Session as AuthSession
from backend.models_db import User


def _create_user(session_factory, email):
    db = session_factory()
    tenant = crud.create_tenant(db, schemas.TenantCreate(name=f"Tenant for {email}"))
    user = crud.create_user(
        db,
        schemas.UserCreate(
            email=email,
            password="secure-test-password",
            tenant_id=tenant.id,
            role="admin",
        ),
    )
    result = (user.id, tenant.id)
    db.close()
    return result


def _login(client, session_factory, email):
    user_id, tenant_id = _create_user(session_factory, email)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "secure-test-password"},
    )
    assert response.status_code == 200, response.text
    return response.json(), user_id, tenant_id


def _csrf_headers(client):
    return {"X-CSRF-Token": client.cookies.get("aegis_csrf", "")}


def test_expired_access_token_is_rejected_before_session_lookup():
    token = jwt.encode(
        {
            "sub": "expired@example.com",
            "tenant_id": 1,
            "token_use": "access",
            "sid": "expired-family",
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    with pytest.raises(HTTPException) as error:
        get_current_user(token=token)

    assert error.value.status_code == 401


def test_password_reset_request_is_neutral_and_does_not_accept_a_reset(
    client,
    test_db,
):
    _create_user(test_db, "existing-reset@example.com")

    existing = client.post(
        "/api/v1/auth/reset-password",
        json={"email": "existing-reset@example.com"},
    )
    missing = client.post(
        "/api/v1/auth/reset-password",
        json={"email": "missing-reset@example.com"},
    )

    assert existing.status_code == 200
    assert missing.status_code == 200
    assert existing.json() == missing.json()
    assert "does not send a reset link" not in existing.json()["message"].lower()


def test_password_reset_request_requires_json_email(client):
    missing_email = client.post(
        "/api/v1/auth/reset-password",
        json={},
    )
    invalid_format = client.post(
        "/api/v1/auth/reset-password",
        data="not-json",
        headers={"Content-Type": "application/json"},
    )

    assert missing_email.status_code == 400
    assert invalid_format.status_code == 400


def test_refresh_tokens_are_typed_persisted_and_single_use(client, test_db):
    tokens, user_id, tenant_id = _login(client, test_db, "rotate@example.com")
    assert client.cookies.get("aegis_access")
    assert client.cookies.get("aegis_refresh")
    assert client.cookies.get("aegis_csrf")
    cookie_attributes = {
        cookie.name: cookie._rest
        for cookie in client.cookies.jar
    }
    assert "HttpOnly" in cookie_attributes["aegis_access"]
    assert "HttpOnly" in cookie_attributes["aegis_refresh"]
    assert "HttpOnly" not in cookie_attributes["aegis_csrf"]
    access_claims = jwt.decode(
        tokens["access_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    refresh_claims = jwt.decode(
        tokens["refresh_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )

    assert access_claims["token_use"] == "access"
    assert refresh_claims["token_use"] == "refresh"
    assert access_claims["sid"] == refresh_claims["sid"]

    db = test_db()
    rows = db.query(AuthSession).filter_by(user_id=user_id, tenant_id=tenant_id).all()
    assert {row.token_type for row in rows} == {"access", "refresh"}
    assert {row.family_id for row in rows} == {access_claims["sid"]}

    with pytest.raises(HTTPException):
        get_current_user(token=tokens["refresh_token"], db=db)

    wrong_type = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["access_token"]},
        headers=_csrf_headers(client),
    )
    assert wrong_type.status_code == 401

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
        headers=_csrf_headers(client),
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["refresh_token"] != tokens["refresh_token"]
    replayed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
        headers=_csrf_headers(client),
    )
    assert replayed.status_code == 401

    current_user = db.query(User).filter_by(id=user_id, tenant_id=tenant_id).one()
    current_user.role = "viewer"
    db.commit()
    next_refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refreshed.json()["refresh_token"]},
        headers=_csrf_headers(client),
    )
    assert next_refresh.status_code == 200
    next_claims = jwt.decode(
        next_refresh.json()["access_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    assert next_claims["role"] == "viewer"
    assert next_claims["sid"] == access_claims["sid"]
    db.close()


def test_cookie_session_requires_csrf_for_mutation_and_authenticates_profile(
    client,
    test_db,
):
    _login(client, test_db, "cookie-session@example.com")
    client.app.dependency_overrides.pop(get_current_user, None)

    profile = client.get("/api/v1/auth/me")
    assert profile.status_code == 200
    assert profile.json()["email"] == "cookie-session@example.com"

    missing_csrf = client.post("/api/v1/auth/logout")
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"] == "CSRF validation failed"

    logout = client.post(
        "/api/v1/auth/logout",
        headers=_csrf_headers(client),
    )
    assert logout.status_code == 200


def test_logout_revokes_the_current_access_and_refresh_family(client, test_db):
    tokens, user_id, tenant_id = _login(client, test_db, "logout@example.com")
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert logout.status_code == 200, logout.text

    refresh_after_logout = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
        headers=_csrf_headers(client),
    )
    assert refresh_after_logout.status_code == 401

    db = test_db()
    with pytest.raises(HTTPException):
        get_current_user(token=tokens["access_token"], db=db)
    rows = db.query(AuthSession).filter_by(user_id=user_id, tenant_id=tenant_id).all()
    assert rows
    assert all(row.revoked for row in rows)
    db.close()


def test_login_attempt_limit_is_account_scoped_and_resets_after_success(
    client,
    test_db,
    monkeypatch,
):
    from backend.routers import auth

    email = "limited@example.com"
    monkeypatch.setattr(auth, "LOGIN_ATTEMPT_LIMIT", 2)
    _create_user(test_db, email)

    failed = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "wrong-password"},
    )
    assert failed.status_code == 401

    successful = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "secure-test-password"},
    )
    assert successful.status_code == 200

    for _ in range(2):
        failed = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "wrong-password"},
        )
        assert failed.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "secure-test-password"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0

    db = test_db()
    bucket = db.query(AuthRateLimitBucket).one()
    assert email not in bucket.bucket_key
    assert bucket.attempt_count == 3
    db.close()


def test_production_login_rejects_disallowed_browser_origin(
    client,
    test_db,
    monkeypatch,
):
    from backend.config import settings

    monkeypatch.setattr(settings, "environment", "prod")
    monkeypatch.setattr(settings, "cors_origins", ["https://aegis.example"])

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Login origin is not allowed"


def test_refresh_rate_limit_revokes_the_family_when_exceeded(
    client,
    test_db,
    monkeypatch,
):
    from backend.routers import auth

    monkeypatch.setattr(auth, "REFRESH_ATTEMPT_LIMIT", 2)
    tokens, user_id, tenant_id = _login(client, test_db, "refresh-limit@example.com")
    refresh_token = tokens["refresh_token"]

    for _ in range(2):
        response = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200, response.text
        refresh_token = response.json()["refresh_token"]

    blocked = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
        headers=_csrf_headers(client),
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0

    revoked = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
        headers=_csrf_headers(client),
    )
    assert revoked.status_code == 401
    db = test_db()
    sessions = db.query(AuthSession).filter_by(
        user_id=user_id,
        tenant_id=tenant_id,
    ).all()
    assert sessions
    assert all(session.revoked for session in sessions)
    db.close()
