"""
Aegis Backend - Authentication Router
Login, token refresh, user management.
"""

import hashlib
import hmac
import logging
import math
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from sqlalchemy import case
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
import jwt
from jwt.exceptions import InvalidTokenError
from typing import Optional

logger = logging.getLogger(__name__)

from backend.dependencies import (
    BUILTIN_ROLE_PERMISSIONS,
    get_db,
    get_current_user,
    get_role_permissions,
    has_permission,
    require_permission,
    role_exists_for_tenant,
)
from backend.exceptions import AuthenticationError
from backend import crud, models_db, schemas
from backend.config import settings
from backend.audit_utils import record_actor_audit_event, record_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.models_db import AuditLog, Session as AuthSession
from backend.middleware import set_auth_cookies, clear_auth_cookies

router = APIRouter(prefix="/api/v1", tags=["auth"])

LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60
REFRESH_ATTEMPT_LIMIT = 30
REFRESH_ATTEMPT_WINDOW_SECONDS = 60


def _reject_disallowed_browser_login_origin(request: Request) -> None:
    """Reject cross-site form/JSON login responses before issuing cookies."""
    if settings.environment != "prod":
        return
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    browser_source = origin or referer
    if not browser_source:
        return
    if origin:
        allowed = origin in settings.cors_origins
    else:
        try:
            from urllib.parse import urlsplit
            parsed = urlsplit(referer)
            allowed = f"{parsed.scheme}://{parsed.netloc}" in settings.cors_origins
        except Exception:
            allowed = False
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Login origin is not allowed",
        )


def _rate_limit_key(scope: str, identifier: str) -> str:
    value = f"{scope}:{identifier}".encode()
    return hmac.new(settings.jwt_secret_key.encode(), value, hashlib.sha256).hexdigest()


def _rate_limit_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _consume_rate_limit(
    db: Session,
    bucket_key: str,
    attempt_limit: int,
    window_seconds: int,
    now: datetime,
) -> tuple[int, datetime]:
    bucket_model = models_db.AuthRateLimitBucket
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        insert = postgresql_insert
    elif dialect == "sqlite":
        insert = sqlite_insert
    else:
        raise RuntimeError(f"Authentication rate limiting is unsupported for {dialect}")

    reset_at = now + timedelta(seconds=window_seconds)
    window_expired = bucket_model.reset_at <= now
    statement = insert(bucket_model).values(
        bucket_key=bucket_key,
        window_started_at=now,
        reset_at=reset_at,
        attempt_count=1,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[bucket_model.bucket_key],
        set_={
            "window_started_at": case(
                (window_expired, now),
                else_=bucket_model.window_started_at,
            ),
            "reset_at": case(
                (window_expired, reset_at),
                else_=bucket_model.reset_at,
            ),
            "attempt_count": case(
                (window_expired, 1),
                (bucket_model.attempt_count <= attempt_limit, bucket_model.attempt_count + 1),
                else_=bucket_model.attempt_count,
            ),
        },
    )
    db.execute(statement)
    db.query(bucket_model).filter(
        bucket_model.reset_at <= now,
        bucket_model.bucket_key != bucket_key,
    ).delete(synchronize_session=False)
    attempt_count, bucket_reset_at = db.query(
        bucket_model.attempt_count,
        bucket_model.reset_at,
    ).filter_by(bucket_key=bucket_key).one()
    return attempt_count, bucket_reset_at


def _rate_limit_error(reset_at: datetime, now: datetime, detail: str) -> HTTPException:
    retry_after = max(1, math.ceil((reset_at - now).total_seconds()))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail,
        headers={"Retry-After": str(retry_after)},
    )


def _record_user_action(db: Session, actor: dict, event_type: str, user, details: dict | None = None):
    return record_actor_audit_event(
        db,
        actor["tenant_id"],
        actor,
        event_type,
        "user",
        user.id,
        {"target_email": user.email, **(details or {})},
        blockchain=get_blockchain_connector(),
    )

class TokenResponse(schemas.BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class RefreshTokenRequest(schemas.BaseModel):
    refresh_token: str | None = None


class ChangePasswordRequest(schemas.BaseModel):
    current_password: str
    new_password: str

class RegisterRequest(schemas.UserCreate):
    pass

def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes))
    to_encode.update({
        "exp": int(expire.timestamp()),
        "token_use": "access",
        "jti": str(uuid4()),
    })
    encoded_jwt = jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded_jwt

def create_refresh_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(days=settings.jwt_refresh_token_expire_days))
    to_encode.update({
        "exp": int(expire.timestamp()),
        "token_use": "refresh",
        "jti": str(uuid4()),
    })
    encoded_jwt = jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded_jwt


def _session_for_token(user, token: str, token_type: str, family_id: str) -> AuthSession:
    claims = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    expires_at = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    return AuthSession(
        tenant_id=user.tenant_id,
        user_id=user.id,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        token_type=token_type,
        family_id=family_id,
        expires_at=expires_at,
    )


@router.post("/auth/register", response_model=schemas.UserRead)
def register(request: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new user (tenant-scoped)."""
    if settings.environment == "prod":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled. Contact your tenant administrator.",
        )
    try:
        user = crud.create_user(db, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    _record_user_action(
        db,
        {"id": user.id, "email": user.email, "tenant_id": user.tenant_id},
        "user_created",
        user,
        {"role": user.role, "registration": "self_service"},
    )

    return schemas.UserRead.from_orm(user)

@router.post("/auth/signup", response_model=schemas.UserRead)
def signup(request: RegisterRequest, db: Session = Depends(get_db)):
    """Self-service registration always creates a least-privilege viewer."""
    return register(request.model_copy(update={"role": "viewer"}), db)

@router.post("/auth/reset-password")
async def reset_password(request: Request, db: Session = Depends(get_db)):
    """Accept a reset request and return a neutral success response."""
    try:
        body = await request.json()
        email = body.get("email")
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid request format")

    if not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")

    user = crud.get_user_by_email(db, email)
    if user:
        # In Phase 1 we do not send real email, but log the intent for audit.
        try:
            record_audit_event(db, None, user.tenant_id, "password_reset_requested", {
                "action": "password_reset_requested",
                "actor_user_id": None,
                "actor_email": None,
                "entity_type": "user",
                "entity_id": str(user.id),
                "outcome": "accepted",
                "target_email": user.email,
                "delivery_configured": False,
                "user_agent": request.headers.get("user-agent"),
                "client_ip": request.client.host if request.client else None,
            })
        except Exception:
            logger.exception("Failed to write password_reset_requested audit log for tenant %s", user.tenant_id)

    return {"message": "If the account exists, the reset request was recorded. Contact your tenant administrator to complete the reset."}

@router.post("/auth/login", response_model=TokenResponse)
async def login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    """
    Sovereign Login: Handles both Form Data (Swagger) and JSON (Frontend) 
    manually to avoid Pydantic validation 422 errors.
    """
    _reject_disallowed_browser_login_origin(request)
    email = None
    password = None
    content_type = request.headers.get("Content-Type", "")

    # 1. Handle Swagger / OAuth2 Form Data
    if "application/x-www-form-urlencoded" in content_type:
        form_data = await request.form()
        email = str(form_data.get("username") or "")  # Swagger field is 'username'
        password = str(form_data.get("password") or "")
    
    # 2. Handle Frontend JSON Data
    else:
        try:
            body = await request.json()
            email = str(body.get("email") or "")
            password = str(body.get("password") or "")
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="Invalid request format"
            )

        if not email or not password:
            raise AuthenticationError("Missing email or password")

    email = email.strip()
    rate_limit_key = _rate_limit_key("login", email.casefold())
    rate_limit_now = _rate_limit_now()
    attempt_count, reset_at = _consume_rate_limit(
        db,
        rate_limit_key,
        LOGIN_ATTEMPT_LIMIT,
        LOGIN_ATTEMPT_WINDOW_SECONDS,
        rate_limit_now,
    )
    db.commit()
    if attempt_count > LOGIN_ATTEMPT_LIMIT:
        raise _rate_limit_error(
            reset_at,
            rate_limit_now,
            "Too many sign-in attempts. Try again later.",
        )

    # Authenticate via CRUD
    try:
        user = crud.authenticate_user(db, email, password)
    except Exception as e:
        # If the DB isn't initialized (no tables), attempt to initialize and retry once.
        err_str = str(e).lower()
        if "no such table" in err_str or "operationalerror" in e.__class__.__name__.lower():
            try:
                from backend.database import init_db
                init_db()
                user = crud.authenticate_user(db, email, password)
            except Exception as e2:
                raise HTTPException(status_code=500, detail=f"Authentication backend error: {str(e2)}")
        else:
            # Defensive: map unexpected errors to 500 with clear message
            raise HTTPException(status_code=500, detail=f"Authentication backend error: {str(e)}")

    if not user:
        raise AuthenticationError("Invalid email or password")

    # Token payload
    session_family_id = str(uuid4())
    payload = {
        "sub": user.email, 
        "tenant_id": user.tenant_id, 
        "role": user.role,
        "sid": session_family_id,
    }
    
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    # Record session for revocation support
    session_row = _session_for_token(user, access_token, "access", session_family_id)
    refresh_session = _session_for_token(user, refresh_token, "refresh", session_family_id)
    try:
        db.query(models_db.AuthRateLimitBucket).filter_by(
            bucket_key=rate_limit_key,
        ).delete(synchronize_session=False)
        db.add_all([session_row, refresh_session])
        db.commit()
        db.refresh(session_row)
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to persist login session for user %s", user.id)
        raise HTTPException(status_code=500, detail="Failed to persist login session") from exc

    try:
        login_time = datetime.now(timezone.utc)
        record_audit_event(db, get_blockchain_connector(), user.tenant_id, "login_success", {
            "action": "login",
            "actor_user_id": user.id,
            "actor_email": user.email,
            "entity_type": "session",
            "entity_id": str(session_row.id) if session_row else None,
            "outcome": "success",
            "timestamp": login_time.isoformat(),
            "user_agent": request.headers.get("user-agent"),
            "client_ip": request.client.host if request.client else None,
        })
    except Exception as exc:
        logger.exception("Failed to write login_success audit log for tenant %s", user.tenant_id)
        raise HTTPException(status_code=500, detail="Failed to record login audit event") from exc

    set_auth_cookies(response, access_token, refresh_token)
    return TokenResponse(
        access_token=access_token, 
        refresh_token=refresh_token, 
        token_type="bearer"
    )

@router.get("/auth/me", response_model=schemas.UserProfile)
def get_current_user_profile(current_user=Depends(get_current_user)):
    """Return the current authenticated user's profile."""
    return schemas.UserProfile(
        id=current_user["id"],
        email=current_user["email"],
        role=current_user["role"],
        tenant_id=current_user["tenant_id"],
        permissions=current_user.get("permissions", []),
    )


@router.post("/auth/change-password")
def change_password(
    request: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    from passlib.hash import bcrypt
    from backend.models_db import Session as UserSession

    if len(request.new_password) < 16:
        raise HTTPException(status_code=400, detail="New password must be at least 16 characters")
    user = crud.get_user_by_id(db, current_user["id"])
    if not user or user.tenant_id != current_user["tenant_id"]:
        raise HTTPException(status_code=404, detail="User not found")
    if not bcrypt.verify(request.current_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if bcrypt.verify(request.new_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="New password must differ from current password")

    user.hashed_password = bcrypt.hash(request.new_password)
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        UserSession.tenant_id == user.tenant_id,
        UserSession.revoked.is_(False),
    ).update({UserSession.revoked: True}, synchronize_session=False)
    db.add(user)
    db.commit()

    _record_user_action(
        db,
        current_user,
        "password_changed",
        user,
        {"revoked_sessions": True},
    )

    return {"message": "Password changed. Sign in again to refresh your sessions."}

@router.post("/auth/refresh", response_model=TokenResponse)
def refresh_token(
    refresh_request: RefreshTokenRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Rotate a persisted refresh token once and issue a new token pair."""
    refresh_token_value = (
        refresh_request.refresh_token
        if refresh_request.refresh_token
        else request.cookies.get("aegis_refresh")
    )
    if not refresh_token_value:
        raise AuthenticationError("Invalid refresh token")
    try:
        payload = jwt.decode(refresh_token_value, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid refresh token") from exc

    subject = payload.get("sub")
    tenant_id = payload.get("tenant_id")
    family_id = payload.get("sid")
    if (
        payload.get("token_use") != "refresh"
        or not isinstance(subject, str)
        or not subject
        or not isinstance(tenant_id, int)
        or not family_id
    ):
        raise AuthenticationError("Invalid refresh token")

    rate_limit_key = _rate_limit_key("refresh", family_id)
    rate_limit_now = _rate_limit_now()
    attempt_count, reset_at = _consume_rate_limit(
        db,
        rate_limit_key,
        REFRESH_ATTEMPT_LIMIT,
        REFRESH_ATTEMPT_WINDOW_SECONDS,
        rate_limit_now,
    )

    token_hash = hashlib.sha256(refresh_token_value.encode()).hexdigest()
    session_row = db.query(AuthSession).filter(
        AuthSession.token_hash == token_hash,
        AuthSession.token_type == "refresh",
        AuthSession.family_id == family_id,
        AuthSession.tenant_id == tenant_id,
    ).with_for_update().first()
    if session_row is None or session_row.revoked:
        raise AuthenticationError("Invalid refresh token")

    user = db.query(models_db.User).filter(
        models_db.User.email == subject,
        models_db.User.tenant_id == tenant_id,
    ).first()
    if user is None or session_row.user_id != user.id:
        raise AuthenticationError("Invalid refresh token")

    if attempt_count > REFRESH_ATTEMPT_LIMIT:
        db.query(AuthSession).filter(
            AuthSession.family_id == family_id,
            AuthSession.user_id == user.id,
            AuthSession.tenant_id == tenant_id,
        ).update({AuthSession.revoked: True}, synchronize_session=False)
        db.commit()
        raise _rate_limit_error(
            reset_at,
            rate_limit_now,
            "Too many token refreshes. Sign in again.",
        )

    new_payload = {
        "sub": user.email,
        "tenant_id": user.tenant_id,
        "role": user.role,
        "sid": family_id,
    }
    access_token = create_access_token(new_payload)
    new_refresh_token = create_refresh_token(new_payload)
    access_session = _session_for_token(user, access_token, "access", family_id)
    refresh_session = _session_for_token(user, new_refresh_token, "refresh", family_id)
    session_row.revoked = True
    db.add_all([access_session, refresh_session])
    try:
        db.commit()
        db.refresh(access_session)
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to rotate refresh session for user %s", user.id)
        raise HTTPException(status_code=500, detail="Failed to rotate refresh session") from exc

    set_auth_cookies(response, access_token, new_refresh_token)
    return TokenResponse(access_token=access_token, refresh_token=new_refresh_token)

@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke the current access token and record the session duration."""
    authorization = request.headers.get("Authorization", "")
    token = authorization.partition(" ")[2].strip()
    if not token:
        token = request.cookies.get("aegis_access", "")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    session_row = db.query(AuthSession).filter(
        AuthSession.token_hash == token_hash,
        AuthSession.token_type == "access",
        AuthSession.user_id == current_user["id"],
        AuthSession.tenant_id == current_user["tenant_id"],
    ).first()
    if session_row is None or session_row.family_id is None:
        raise AuthenticationError("Could not validate session")
    db.query(AuthSession).filter(
        AuthSession.family_id == session_row.family_id,
        AuthSession.user_id == current_user["id"],
        AuthSession.tenant_id == current_user["tenant_id"],
    ).update({AuthSession.revoked: True}, synchronize_session=False)
    duration_seconds = max(0, int((datetime.utcnow() - session_row.created_at).total_seconds()))
    db.commit()

    record_audit_event(db, get_blockchain_connector(), current_user["tenant_id"], "user_logout", {
        "action": "logout",
        "actor_user_id": current_user["id"],
        "actor_email": current_user["email"],
        "entity_type": "session",
        "entity_id": str(session_row.id) if session_row else None,
        "outcome": "success",
        "session_duration_seconds": duration_seconds,
        "user_agent": request.headers.get("user-agent"),
        "client_ip": request.client.host if request.client else None,
    })
    clear_auth_cookies(response)
    return {"message": "Logout successful", "session_duration_seconds": duration_seconds}

# === Day 19: RBAC User Management ===
@router.get("/users")
def list_users(current_user=Depends(require_permission("users.manage")), db: Session = Depends(get_db)):
    """
    List all users in the current tenant (admin only).
    Returns user list with roles for admin panel.
    """
    users = crud.list_users_by_tenant(db, current_user["tenant_id"])
    return [
        {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "tenant_id": user.tenant_id,
            "created_at": user.created_at.isoformat() if hasattr(user, 'created_at') else None,
        }
        for user in users
    ]

@router.get("/auth/users")
def list_users_auth(current_user=Depends(require_permission("users.manage")), db: Session = Depends(get_db)):
    """
    List all users in the current tenant (admin only) - /auth path.
    Returns user list with roles for admin panel.
    """
    users = crud.list_users_by_tenant(db, current_user["tenant_id"])
    return [
        {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "tenant_id": user.tenant_id,
            "created_at": user.created_at.isoformat() if hasattr(user, 'created_at') else None,
        }
        for user in users
    ]

@router.post("/auth/users")
async def create_user_endpoint(
    request: Request,
    current_user=Depends(require_permission("users.manage")),
    db: Session = Depends(get_db)
):
    """
    Create a new user (admin only, within same tenant).
    Expects: {"email": "user@example.com", "password": "password123", "role": "operator"}
    """
    try:
        body = await request.json()
    except:
        raise HTTPException(status_code=400, detail="Invalid request format")
    
    if not body:
        raise HTTPException(status_code=400, detail="Invalid request format")
    
    email = body.get("email", "").strip().lower()
    password = body.get("password", "").strip()
    role = body.get("role", "operator")
    
    # Validation
    if not email:
        raise HTTPException(status_code=400, detail="Email is required")
    if not password:
        raise HTTPException(status_code=400, detail="Password is required")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if not role_exists_for_tenant(db, current_user["tenant_id"], role):
        raise HTTPException(status_code=400, detail="Role is not defined for this tenant")
    if role == "superadmin" and current_user.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Only a superadmin can assign the superadmin role")
    if role == "admin" and not has_permission(current_user, "admin.access"):
        raise HTTPException(status_code=403, detail="Only an administrator can assign the admin role")
    _ensure_assignable_role(db, current_user, role)
    
    # Check if user exists
    existing_user = crud.get_user_by_email(db, email)
    if existing_user:
        raise HTTPException(status_code=400, detail=f"User with email {email} already exists")
    
    # Create user
    try:
        user_create = schemas.UserCreate(
            email=email,
            password=password,
            role=role,
            tenant_id=current_user["tenant_id"]
        )
        new_user = crud.create_user(db, user_create)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create user: {str(e)}")
    
    _record_user_action(
        db,
        current_user,
        "user_created_by_admin",
        new_user,
        {"role": new_user.role},
    )
    
    return {
        "id": new_user.id,
        "email": new_user.email,
        "role": new_user.role,
        "tenant_id": new_user.tenant_id,
        "message": f"User {new_user.email} created successfully"
    }

from fastapi import Body


def _ensure_assignable_role(db: Session, current_user: dict, role_key: str):
    current_permissions = set(
        current_user.get("permissions")
        or BUILTIN_ROLE_PERMISSIONS.get(current_user.get("role"), set())
    )
    role_permissions = get_role_permissions(db, current_user["tenant_id"], role_key)
    if role_permissions is None or not role_permissions.issubset(current_permissions):
        raise HTTPException(status_code=403, detail="Cannot assign a role with permissions you do not hold")


@router.put("/users/{user_id}/role")
def update_user_role(
    user_id: int,
    body: dict = Body(...),
    current_user=Depends(require_permission("users.manage")),
    db: Session = Depends(get_db)
):
    """
    Update a user's role (admin only, within same tenant).
    Prevents privilege escalation by verifying tenant ownership.
    """
    new_role = body.get("role")

    if not new_role or not role_exists_for_tenant(db, current_user["tenant_id"], new_role):
        raise HTTPException(status_code=400, detail="Role is not defined for this tenant")
    if new_role == "superadmin" and current_user.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Only a superadmin can assign the superadmin role")
    if new_role == "admin" and not has_permission(current_user, "admin.access"):
        raise HTTPException(status_code=403, detail="Only an administrator can assign the admin role")
    _ensure_assignable_role(db, current_user, new_role)

    # Get target user
    user = crud.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Verify same tenant (security)
    if user.tenant_id != current_user["tenant_id"]:
        raise HTTPException(status_code=403, detail="Cannot modify users from other tenants")

    # Prevent self-demotion
    if user_id == current_user.get("id") and new_role != "admin":
        raise HTTPException(status_code=400, detail="Cannot remove your own admin privileges")

    # Update role
    previous_role = user.role
    updated_user = crud.update_user_role(db, user_id, new_role)
    _record_user_action(
        db,
        current_user,
        "user_role_changed",
        updated_user,
        {"previous_role": previous_role, "new_role": new_role},
    )

    return {
        "id": updated_user.id,
        "email": updated_user.email,
        "role": updated_user.role,
        "message": f"User role updated to {new_role}"
    }

@router.delete("/users/{user_id}")
def delete_user_endpoint(
    user_id: int,
    current_user=Depends(require_permission("users.manage")),
    db: Session = Depends(get_db)
):
    """
    Delete a user (admin only, within same tenant).
    """
    # Get target user
    user = crud.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Verify same tenant
    if user.tenant_id != current_user["tenant_id"]:
        raise HTTPException(status_code=403, detail="Cannot delete users from other tenants")
    
    # Prevent self-deletion
    if user_id == current_user.get("id"):
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    
    deleted_user_email = user.email
    deleted_user_role = user.role
    deleted_sessions = db.query(AuthSession).filter(
        AuthSession.user_id == user_id,
        AuthSession.tenant_id == current_user["tenant_id"],
    ).count()
    db.query(AuthSession).filter(
        AuthSession.user_id == user_id,
        AuthSession.tenant_id == current_user["tenant_id"],
    ).delete(synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.actor_user_id == user_id).update(
        {AuditLog.actor_user_id: None},
        synchronize_session=False,
    )
    db.delete(user)
    record_actor_audit_event(
        db,
        current_user["tenant_id"],
        current_user,
        "user_deleted",
        "user",
        user_id,
        {
            "target_email": deleted_user_email,
            "previous_role": deleted_user_role,
            "revoked_sessions": deleted_sessions,
        },
        blockchain=get_blockchain_connector(),
    )
    return {"message": f"User {deleted_user_email} deleted successfully"}