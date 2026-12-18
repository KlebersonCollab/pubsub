from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

if TYPE_CHECKING:
    from app.database import Database

PUBLIC_PATHS = {"/api/health", "/api/auth/status", "/api/auth/token", "/api/auth/login", "/api/metrics"}
_EPHEMERAL_SIGNING_KEY = secrets.token_bytes(32)


def get_configured_api_key() -> str | None:
    key = os.getenv("PUBSUB_API_KEY", "").strip()
    return key or None


def _get_token_signing_key() -> bytes:
    env_secret = os.getenv("PUBSUB_TOKEN_SECRET") or os.getenv("PUBSUB_API_KEY")
    if env_secret:
        return env_secret.encode("utf-8")
    return _EPHEMERAL_SIGNING_KEY


def hash_secret(secret: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_secret(secret: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def issue_bearer_token(
    subject_id: str,
    scopes: list[str] | None = None,
    subject_type: str = "client",
    ttl_seconds: int = 3600,
) -> str:
    payload = {
        "sub": subject_id,
        "typ": subject_type,
        "scopes": scopes if scopes is not None else ["admin"],
        "exp": int(time.time()) + ttl_seconds,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_get_token_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_bearer_token(token: str) -> tuple[str, list[str], str] | None:
    if "." not in token:
        return None
    payload_b64, sig_b64 = token.split(".", 1)
    expected_sig = _b64url_encode(
        hmac.new(_get_token_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    sub = payload.get("sub")
    if not sub:
        return None
    raw_scopes = payload.get("scopes")
    scopes = [str(s) for s in raw_scopes] if isinstance(raw_scopes, list) else ["admin"]
    subject_type = str(payload.get("typ") or "client")
    return str(sub), scopes, subject_type


def _scope_matches(granted: str, required: str) -> bool:
    if granted in ("admin", "*", required):
        return True
    if granted.endswith(":*"):
        prefix = granted[:-1]
        return required.startswith(prefix)
    return False


def require_scope(request: Request, db: Database, *required_scopes: str) -> None:
    if not is_auth_required(db):
        return
    granted_scopes: list[str] = getattr(request.state, "auth_scopes", [])
    for req in required_scopes:
        if any(_scope_matches(g, req) for g in granted_scopes):
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Missing required scope: {', '.join(required_scopes)}",
    )


def has_registered_clients(db: Database) -> bool:
    with db.transaction() as conn:
        client_row = conn.execute("SELECT 1 FROM api_clients LIMIT 1").fetchone()
        user_row = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    return client_row is not None or user_row is not None


def is_auth_required(db: Database) -> bool:
    return get_configured_api_key() is not None or has_registered_clients(db)


class ApiKeyAuthMiddleware(BaseHTTPMiddleware):
    """Enforce API Key or OAuth2 Client Credentials Bearer token on /api/* routes."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        is_demo_push_webhook = (
            request.method == "POST"
            and path.startswith("/api/demo-subscribers/")
            and not path.endswith(("/config", "/logs"))
        )
        if (
            request.method == "OPTIONS"
            or not path.startswith("/api")
            or path in PUBLIC_PATHS
            or is_demo_push_webhook
        ):
            return await call_next(request)

        db: Database | None = getattr(request.app.state, "db", None)
        configured_key = get_configured_api_key()
        clients_exist = has_registered_clients(db) if db is not None else False

        if not configured_key and not clients_exist:
            return await call_next(request)

        provided = request.headers.get("X-API-Key")
        if not provided:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.lower().startswith("bearer "):
                provided = auth_header[7:].strip()
        if not provided and path == "/api/events/stream":
            provided = request.query_params.get("api_key")

        if not provided:
            return JSONResponse(status_code=401, content={"detail": "Invalid or missing API key"})

        if configured_key and hmac.compare_digest(provided, configured_key):
            request.state.auth_scopes = ["admin"]
            request.state.auth_subject = "api_key"
            request.state.auth_subject_type = "api_key"
            return await call_next(request)

        if clients_exist and db is not None:
            verified = verify_bearer_token(provided)
            if verified:
                sub, scopes, subject_type = verified
                table = "users" if subject_type == "user" else "api_clients"
                col = "username" if subject_type == "user" else "client_id"
                with db.transaction() as conn:
                    exists = conn.execute(
                        f"SELECT 1 FROM {table} WHERE {col} = ?", (sub,)
                    ).fetchone()
                if exists:
                    request.state.auth_scopes = scopes
                    request.state.auth_subject = sub
                    request.state.auth_subject_type = subject_type
                    return await call_next(request)

        return JSONResponse(status_code=401, content={"detail": "Invalid or missing API key"})
