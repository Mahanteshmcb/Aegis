"""
Aegis Backend - Middleware
Request logging, error handling, request ID tracing, and CORS.
"""

import uuid
import time
import logging
import json
import math
import secrets
import hmac
from collections import deque
from threading import Lock
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from backend.exceptions import AegisException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.config import settings

# Configure logging
logger = logging.getLogger(__name__)

_request_metrics_lock = Lock()
_request_count = 0
_error_count = 0
_request_latency_total_ms = 0.0
_recent_request_latencies_ms = deque(maxlen=256)


def record_request_metrics(status_code: int, duration_ms: float) -> None:
    global _request_count, _error_count, _request_latency_total_ms
    with _request_metrics_lock:
        _request_count += 1
        _request_latency_total_ms += duration_ms
        _recent_request_latencies_ms.append(duration_ms)
        if status_code >= 400:
            _error_count += 1


def get_request_metrics() -> tuple[int, int, float, float, int]:
    with _request_metrics_lock:
        average_latency_ms = (
            _request_latency_total_ms / _request_count if _request_count else 0.0
        )
        recent_latencies_ms = sorted(_recent_request_latencies_ms)
        sample_count = len(recent_latencies_ms)
        p95_latency_ms = (
            recent_latencies_ms[math.ceil(sample_count * 0.95) - 1]
            if sample_count
            else 0.0
        )
        return (
            _request_count,
            _error_count,
            average_latency_ms,
            p95_latency_ms,
            sample_count,
        )


def log_http_event(
    request: Request,
    *,
    event: str,
    status_code: int,
    duration_ms: float | None = None,
    exception_type: str | None = None,
    level: int = logging.INFO,
) -> None:
    route = request.scope.get("route")
    record = {
        "event": event,
        "request_id": getattr(request.state, "request_id", "unknown"),
        "method": request.method,
        "path": getattr(route, "path", "unmatched"),
        "status_code": status_code,
    }
    if duration_ms is not None:
        record["duration_ms"] = round(duration_ms, 2)
    if exception_type is not None:
        record["exception_type"] = exception_type
    logger.log(level, json.dumps(record, separators=(",", ":"), sort_keys=True))


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add common security headers to all responses."""
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        return response

class RequestIDMiddleware(BaseHTTPMiddleware):
    """Add unique request ID to each request."""
    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

class LoggingMiddleware(BaseHTTPMiddleware):
    """Log all requests and responses."""
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()

        try:
            response = await call_next(request)
            process_time = time.time() - start_time
            record_request_metrics(response.status_code, process_time * 1000)
            log_http_event(
                request,
                event="http_request_completed",
                status_code=response.status_code,
                duration_ms=process_time * 1000,
                level=logging.ERROR if response.status_code >= 500 else (
                    logging.WARNING if response.status_code >= 400 else logging.INFO
                ),
            )
            return response
        except Exception as exc:
            process_time = time.time() - start_time
            record_request_metrics(500, process_time * 1000)
            log_http_event(
                request,
                event="http_request_failed",
                status_code=500,
                duration_ms=process_time * 1000,
                exception_type=type(exc).__name__,
                level=logging.ERROR,
            )
            raise

class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    """Handle exceptions and return consistent error responses."""
    async def dispatch(self, request: Request, call_next):
        request_id = getattr(request.state, "request_id", "unknown")
        try:
            return await call_next(request)
        except Exception as exc:
            status_code = (
                exc.status_code
                if isinstance(exc, (AegisException, HTTPException))
                else 500
            )
            log_http_event(
                request,
                event="http_request_exception",
                status_code=status_code,
                exception_type=type(exc).__name__,
                level=logging.ERROR,
            )
            # Map known application exceptions to their status codes
            if isinstance(exc, AegisException):
                return JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "error": exc.message,
                        "request_id": request_id,
                    },
                )
            if isinstance(exc, HTTPException):
                return JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "error": exc.detail if hasattr(exc, 'detail') else str(exc),
                        "request_id": request_id,
                    },
                )
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "request_id": request_id,
                    "detail": str(exc) if settings.debug else "An error occurred",
                },
            )

class CSRFMiddleware(BaseHTTPMiddleware):
    """Require a double-submit CSRF token for browser cookie mutations."""

    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
    EXEMPT_PATHS = {
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/signup",
        "/api/v1/auth/reset-password",
    }

    async def dispatch(self, request: Request, call_next):
        authorization = request.headers.get("Authorization", "")
        bearer_request = authorization.lower().startswith("bearer ")
        cookie_session = "aegis_access" in request.cookies or "aegis_csrf" in request.cookies
        if (
            request.method not in self.SAFE_METHODS
            and request.url.path not in self.EXEMPT_PATHS
            and not bearer_request
            and cookie_session
        ):
            cookie_token = request.cookies.get("aegis_csrf")
            header_token = request.headers.get("X-CSRF-Token")
            if (
                not cookie_token
                or not header_token
                or not hmac.compare_digest(cookie_token, header_token)
                or len(cookie_token) < 32
            ):
                return JSONResponse(
                    status_code=403,
                    content={"error": "CSRF validation failed", "request_id": getattr(request.state, "request_id", "unknown")},
                )
        return await call_next(request)

def issue_csrf_cookie(response) -> str:
    token = secrets.token_urlsafe(32)
    is_prod = settings.environment == "prod"
    response.set_cookie(
        "aegis_csrf",
        token,
        httponly=False,
        secure=is_prod,
        samesite="none" if is_prod else "lax",
        max_age=settings.jwt_refresh_token_expire_days * 24 * 60 * 60,
        path="/",
    )
    return token

def set_auth_cookies(response, access_token: str, refresh_token: str) -> None:
    is_prod = settings.environment == "prod"
    cookie_kwargs = {
        "secure": is_prod,
        "httponly": True,
        "samesite": "none" if is_prod else "lax",
        "path": "/",
    }
    response.set_cookie(
        "aegis_access",
        access_token,
        max_age=settings.jwt_access_token_expire_minutes * 60,
        **cookie_kwargs,
    )
    response.set_cookie(
        "aegis_refresh",
        refresh_token,
        max_age=settings.jwt_refresh_token_expire_days * 24 * 60 * 60,
        **cookie_kwargs,
    )
    issue_csrf_cookie(response)

def clear_auth_cookies(response) -> None:
    is_prod = settings.environment == "prod"
    cookie_kwargs = {
        "secure": is_prod,
        "httponly": True,
        "samesite": "none" if is_prod else "lax",
        "path": "/",
    }
    response.delete_cookie("aegis_access", **cookie_kwargs)
    response.delete_cookie("aegis_refresh", **cookie_kwargs)
    response.delete_cookie(
        "aegis_csrf",
        secure=is_prod,
        httponly=False,
        samesite="none" if is_prod else "lax",
        path="/",
    )

def setup_cors_middleware(app):
    """Configure CORS for the application."""
    is_production = settings.environment == "prod"
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins if is_production else [
            "http://localhost:3000",   # Your Next.js frontend
            "http://localhost:3001",   # Next.js fallback port
            "http://localhost:3002",   # Next.js fallback port
            "http://127.0.0.1:3000",   # 127.0.0.1 variants
            "http://127.0.0.1:3001",
            "http://127.0.0.1:3002",
            "http://localhost:8001",   # Backend (for testing)
            "http://127.0.0.1:8001",
            "http://localhost:8080",   # Swagger UI
        ],
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods if is_production else ["*"],
        allow_headers=settings.cors_allow_headers if is_production else ["*"],
        expose_headers=["X-Request-ID"] if is_production else ["*"],
    )
    return app

def setup_custom_middleware(app):
    """Setup custom middleware in order."""
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(ErrorHandlingMiddleware)
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RequestIDMiddleware)
    return app

def setup_production_security_middleware(app):
    """Reject production requests with an unconfigured Host header."""
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    return app