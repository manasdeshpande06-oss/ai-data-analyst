"""Production-oriented authentication, session management, and CSRF helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import psycopg2
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg2 import pool as pg_pool
from pydantic import BaseModel, Field

from app.schema_inspector import get_db_connect_timeout, resolve_db_sslmode

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = Path(__file__).resolve().parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_APP_DIR / ".env", override=False)

AUTH_ROUTER = APIRouter(prefix="/auth", tags=["auth"])

ACCESS_COOKIE_NAME = "ai_analyst_access"
REFRESH_COOKIE_NAME = "ai_analyst_refresh"
CSRF_COOKIE_NAME = "ai_analyst_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"

ACCESS_TOKEN_TTL_SECONDS = int(os.getenv("AUTH_ACCESS_TTL_SECONDS", "900"))
REFRESH_TOKEN_TTL_DAYS = int(os.getenv("AUTH_REFRESH_TTL_DAYS", "7"))
DEMO_DATASET_ID = "00000000-0000-0000-0000-000000000001"
DEMO_USER_EMAIL = (os.getenv("DEMO_USER_EMAIL") or "").strip().lower() or "demo@datrix.app"
DEMO_USER_NAME = (os.getenv("DEMO_USER_NAME") or "").strip() or "Recruiter Demo"
DEMO_AUTH_RATE_LIMIT = max(1, int((os.getenv("DEMO_AUTH_RATE_LIMIT") or "20").strip() or "20"))
DEMO_AUTH_RATE_WINDOW_SECONDS = max(1, int((os.getenv("DEMO_AUTH_RATE_WINDOW_SECONDS") or "60").strip() or "60"))
DEMO_GLOBAL_RATE_LIMIT = max(1, int((os.getenv("DEMO_GLOBAL_RATE_LIMIT") or "60").strip() or "60"))
MAX_DEMO_RATE_KEYS = 2048

_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_DEMO_RATE_LOCK = threading.Lock()
_DEMO_LOGIN_ATTEMPTS: dict[str, deque[float]] = {}


def is_demo_mode_enabled() -> bool:
    raw = (os.getenv("DEMO_MODE_ENABLED") or "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _extract_client_ip(request: Request) -> str:
    vercel_ip = (request.headers.get("x-vercel-forwarded-for") or "").strip()
    if vercel_ip:
        first = vercel_ip.split(",")[0].strip()
        if first:
            return first[:64]
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip[:64]
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


def _enforce_demo_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    cutoff = now - DEMO_AUTH_RATE_WINDOW_SECONDS
    with _DEMO_RATE_LOCK:
        stale_keys = []
        for ip_key, q in _DEMO_LOGIN_ATTEMPTS.items():
            while q and q[0] <= cutoff:
                q.popleft()
            if not q:
                stale_keys.append(ip_key)
        for ip_key in stale_keys:
            del _DEMO_LOGIN_ATTEMPTS[ip_key]

        if client_ip not in _DEMO_LOGIN_ATTEMPTS and len(_DEMO_LOGIN_ATTEMPTS) >= MAX_DEMO_RATE_KEYS:
            oldest_key = min(
                _DEMO_LOGIN_ATTEMPTS,
                key=lambda k: _DEMO_LOGIN_ATTEMPTS[k][-1] if _DEMO_LOGIN_ATTEMPTS[k] else 0.0,
            )
            del _DEMO_LOGIN_ATTEMPTS[oldest_key]

        bucket = _DEMO_LOGIN_ATTEMPTS.setdefault(client_ip, deque())
        if len(bucket) >= DEMO_AUTH_RATE_LIMIT:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many demo sign-in attempts. Please wait a moment and try again.",
                headers={"Retry-After": str(DEMO_AUTH_RATE_WINDOW_SECONDS)},
            )
        bucket.append(now)


def _get_signing_secret() -> bytes:
    configured = (os.getenv("AUTH_SECRET_KEY") or "").strip()
    secret = configured if configured else _EPHEMERAL_SECRET
    return secret.encode("utf-8")


def _is_secure_cookie() -> bool:
    return (os.getenv("ENVIRONMENT", "development").strip().lower() == "production") or (
        os.getenv("AUTH_COOKIE_SECURE", "").strip().lower() in {"1", "true", "yes"}
    )


def get_auth_db_config() -> dict[str, Any]:
    """Build auth/metadata PostgreSQL connection config from environment variables."""
    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    load_dotenv(_APP_DIR / ".env", override=False)
    password = os.getenv("DB_INGEST_PASSWORD")
    if not password:
        raise RuntimeError("DB_INGEST_PASSWORD environment variable is not configured.")
    host = (os.getenv("DB_HOST") or "").strip() or "localhost"
    port = (os.getenv("DB_PORT") or "").strip() or "5432"
    config: dict[str, Any] = {
        "host": host,
        "port": port,
        "dbname": (os.getenv("DB_NAME") or "").strip() or "ai_analyst",
        "user": (os.getenv("DB_INGEST_USER") or "").strip() or "ai_analyst_ingest",
        "password": password,
        "connect_timeout": get_db_connect_timeout(),
    }
    sslmode = resolve_db_sslmode(host)
    if sslmode:
        config["sslmode"] = sslmode
    return config


_AUTH_POOL_LOCK = threading.Lock()
_AUTH_POOL: Optional[pg_pool.ThreadedConnectionPool] = None
_AUTH_POOL_KEY: Optional[tuple[Any, ...]] = None


class _AuthPooledConnectionWrapper:
    """Wrap a pooled auth psycopg2 connection so .close() resets and returns it safely."""

    def __init__(self, conn_pool, conn):
        self._pool = conn_pool
        self._conn = conn
        self._closed = False

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        if self._closed or self._conn is None:
            return
        self._closed = True
        broken = bool(self._conn.closed)
        try:
            if not broken:
                self._conn.rollback()
        except Exception:
            broken = True
        try:
            self._pool.putconn(self._conn, close=broken or bool(self._conn.closed))
        except Exception:
            pass
        self._conn = None

    def __del__(self):
        self.close()


def _get_auth_pool(config: dict[str, Any]) -> pg_pool.ThreadedConnectionPool:
    global _AUTH_POOL, _AUTH_POOL_KEY
    key = (
        config.get("host"),
        str(config.get("port")),
        config.get("dbname"),
        config.get("user"),
        config.get("password"),
        config.get("sslmode"),
    )
    if _AUTH_POOL is not None and _AUTH_POOL_KEY == key:
        return _AUTH_POOL

    with _AUTH_POOL_LOCK:
        if _AUTH_POOL is not None and _AUTH_POOL_KEY == key:
            return _AUTH_POOL
        if _AUTH_POOL is not None:
            try:
                _AUTH_POOL.closeall()
            except Exception:
                pass
            _AUTH_POOL = None
        max_raw = (os.getenv("DB_AUTH_POOL_MAXCONN") or os.getenv("DB_POOL_MAXCONN") or "").strip()
        maxconn = max(2, int(max_raw)) if max_raw.isdigit() else 6
        _AUTH_POOL = pg_pool.ThreadedConnectionPool(minconn=0, maxconn=maxconn, **config)
        _AUTH_POOL_KEY = key
        return _AUTH_POOL


def get_auth_connection():
    """Return a pooled, liveness-checked connection for app_auth metadata."""
    config = get_auth_db_config()
    auth_pool = None
    for attempt in range(2):
        try:
            auth_pool = _get_auth_pool(config)
            break
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            if attempt == 1:
                raise
            logger.warning("Auth DB pool init failed (%s), retrying once", type(exc).__name__)
            time.sleep(0.25)

    max_attempts = max(3, getattr(auth_pool, "maxconn", 6) + 2)
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            conn = auth_pool.getconn()
        except pg_pool.PoolError as exc:
            last_exc = exc
            if attempt == max_attempts - 1:
                raise psycopg2.OperationalError(
                    "Authentication database pool is busy. Please try again shortly."
                ) from exc
            time.sleep(min(0.2, 0.04 * (attempt + 1)))
            continue

        if conn.closed:
            try:
                auth_pool.putconn(conn, close=True)
            except Exception:
                pass
            continue

        try:
            if getattr(conn, "autocommit", False) is True:
                conn.autocommit = False
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '10s'")
            return _AuthPooledConnectionWrapper(auth_pool, conn)
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            last_exc = exc
            try:
                auth_pool.putconn(conn, close=True)
            except Exception:
                pass
            if attempt == max_attempts - 1:
                raise
            time.sleep(0.1)
        except Exception:
            try:
                auth_pool.putconn(conn, close=True)
            except Exception:
                pass
            raise

    if last_exc is not None:
        raise last_exc
    raise psycopg2.OperationalError("Unable to obtain an active auth PostgreSQL connection.")


def hash_password(password: str) -> str:
    """Hash a password with per-user salt using hashlib.scrypt."""
    salt = secrets.token_bytes(16)
    n_cost, r_cost, p_cost = 16384, 8, 1
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n_cost,
        r=r_cost,
        p=p_cost,
        dklen=64,
    )
    return (
        f"scrypt${n_cost}${r_cost}${p_cost}$"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(derived).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt digest in constant time."""
    try:
        algo, n_str, r_str, p_str, salt_b64, digest_b64 = stored_hash.split("$", 5)
        if algo != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def _hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def create_access_token(user_id: str, session_id: str, role: str) -> str:
    """Create a short-lived HMAC-SHA256 signed access token."""
    now = int(time.time())
    payload = {
        "sub": user_id,
        "sid": session_id,
        "role": role,
        "iat": now,
        "exp": now + ACCESS_TOKEN_TTL_SECONDS,
    }
    header_b64 = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Optional[dict[str, Any]]:
    """Validate signature and expiry of an access token; returns payload or None."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if not payload.get("sub") or not payload.get("sid"):
            return None
        return payload
    except Exception:
        return None


def validate_registration_fields(name: str, email: str, password: str, confirm_password: str) -> tuple[str, str]:
    """Validate and normalize registration fields."""
    clean_name = (name or "").strip()
    if len(clean_name) < 2 or len(clean_name) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Full name must be between 2 and 120 characters.",
        )

    clean_email = (email or "").strip().lower()
    if len(clean_email) > 255 or not _EMAIL_RE.match(clean_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid email address.",
        )

    if password != confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password and confirmation password do not match.",
        )

    if len(password) < 8 or len(password) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be between 8 and 128 characters long.",
        )

    has_letter = any(ch.isalpha() for ch in password)
    has_digit_or_symbol = any(not ch.isalpha() for ch in password)
    if not (has_letter and has_digit_or_symbol):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one letter and at least one number or symbol.",
        )

    return clean_name, clean_email


def _set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    secure = _is_secure_cookie()
    refresh_max_age = REFRESH_TOKEN_TTL_DAYS * 86400
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=ACCESS_TOKEN_TTL_SECONDS,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=refresh_max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        max_age=refresh_max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    for cookie_name in (ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME, CSRF_COOKIE_NAME):
        response.delete_cookie(key=cookie_name, path="/", samesite="lax")


def _serialize_user(user_row: dict[str, Any], csrf_token: Optional[str] = None) -> dict[str, Any]:
    role = str(user_row["role"])
    payload: dict[str, Any] = {
        "user_id": str(user_row["id"]),
        "name": user_row["name"],
        "email": user_row["email"],
        "role": role,
        "is_demo": role.lower() == "demo",
        "created_at": user_row["created_at"].isoformat() if user_row.get("created_at") else None,
    }
    if csrf_token:
        payload["csrf_token"] = csrf_token
    return payload


def _create_session_for_user(conn, user_row: dict[str, Any], response: Response) -> dict[str, Any]:
    session_id = str(uuid.uuid4())
    raw_refresh = secrets.token_urlsafe(48)
    refresh_hash = _hash_refresh_token(raw_refresh)
    csrf_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_TTL_DAYS)

    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO app_auth.user_sessions (id, user_id, refresh_token_hash, csrf_token, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (session_id, str(user_row["id"]), refresh_hash, csrf_token, expires_at),
        )
    conn.commit()

    access_token = create_access_token(
        user_id=str(user_row["id"]),
        session_id=session_id,
        role=str(user_row["role"]),
    )
    _set_auth_cookies(response, access_token, raw_refresh, csrf_token)
    return _serialize_user(user_row, csrf_token=csrf_token)


def get_current_user(request: Request) -> dict[str, Any]:
    """Authenticate the request from HttpOnly access cookie and active session."""
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    claims = decode_access_token(access_token)
    if not claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please sign in again.",
        )

    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Auth DB unavailable in get_current_user: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication database is temporarily unavailable. Please try again shortly.",
        ) from exc

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.id, u.name, u.email, u.role, u.is_active, u.created_at,
                       s.id AS session_id, s.csrf_token
                FROM app_auth.user_sessions s
                JOIN app_auth.users u ON u.id = s.user_id
                WHERE s.id = %s
                  AND s.user_id = %s
                  AND s.revoked_at IS NULL
                  AND s.expires_at > NOW()
                  AND u.is_active = TRUE
                LIMIT 1
                """,
                (claims["sid"], claims["sub"]),
            )
            row = cursor.fetchone()
    except psycopg2.Error as exc:
        logger.error("Auth session query failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        ) from exc
    finally:
        conn.close()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer active. Please sign in again.",
        )

    if str(row[3]).lower() == "demo" and not is_demo_mode_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Interactive demo mode is currently disabled.",
        )

    return {
        "user_id": str(row[0]),
        "name": row[1],
        "email": row[2],
        "role": row[3],
        "is_active": bool(row[4]),
        "created_at": row[5],
        "session_id": str(row[6]),
        "csrf_token": row[7],
    }


def verify_csrf(request: Request, current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Verify CSRF token on cookie-authenticated state-changing requests."""
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return current_user

    header_token = (request.headers.get(CSRF_HEADER_NAME) or "").strip()
    cookie_token = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
    session_token = (current_user.get("csrf_token") or "").strip()

    if (
        not header_token
        or not cookie_token
        or not session_token
        or not hmac.compare_digest(header_token, cookie_token)
        or not hmac.compare_digest(header_token, session_token)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed. Refresh the page and try again.",
        )
    return current_user


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


@AUTH_ROUTER.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, response: Response):
    clean_name, clean_email = validate_registration_fields(
        payload.name,
        payload.email,
        payload.password,
        payload.confirm_password,
    )
    user_id = str(uuid.uuid4())
    pw_hash = hash_password(payload.password)

    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Auth DB unavailable during registration: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        ) from exc
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM app_auth.users WHERE email = %s LIMIT 1", (clean_email,))
            if cursor.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with this email address already exists.",
                )

            cursor.execute(
                """
                INSERT INTO app_auth.users (id, name, email, password_hash, role, is_active)
                VALUES (%s, %s, %s, %s, 'user', TRUE)
                RETURNING id, name, email, role, created_at
                """,
                (user_id, clean_name, clean_email, pw_hash),
            )
            inserted = cursor.fetchone()
        user_row = {
            "id": inserted[0],
            "name": inserted[1],
            "email": inserted[2],
            "role": inserted[3],
            "created_at": inserted[4],
        }
        user_data = _create_session_for_user(conn, user_row, response)
        return {"authenticated": True, "user": user_data}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register user account.",
        ) from exc
    finally:
        conn.close()


@AUTH_ROUTER.post("/login")
def login_user(payload: LoginRequest, response: Response):
    clean_email = (payload.email or "").strip().lower()
    if not clean_email or not payload.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email and password are required.",
        )

    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Auth DB unavailable during login: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        ) from exc
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, email, password_hash, role, is_active, created_at
                FROM app_auth.users
                WHERE email = %s
                LIMIT 1
                """,
                (clean_email,),
            )
            row = cursor.fetchone()

        if not row or not bool(row[5]) or str(row[4]).lower() == "demo" or not verify_password(payload.password, row[3]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        user_row = {
            "id": row[0],
            "name": row[1],
            "email": row[2],
            "role": row[4],
            "created_at": row[6],
        }
        user_data = _create_session_for_user(conn, user_row, response)
        return {"authenticated": True, "user": user_data}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to complete sign in.",
        ) from exc
    finally:
        conn.close()


@AUTH_ROUTER.post("/demo")
def login_demo_user(request: Request, response: Response):
    """Authenticate a recruiter visitor into the isolated dedicated demo account."""
    if not is_demo_mode_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Interactive demo mode is currently disabled.",
        )

    _enforce_demo_rate_limit(_extract_client_ip(request))

    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Auth DB unavailable during demo sign-in: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        ) from exc

    demo_email = (os.getenv("DEMO_USER_EMAIL") or "").strip().lower() or DEMO_USER_EMAIL
    demo_name = (os.getenv("DEMO_USER_NAME") or "").strip() or DEMO_USER_NAME

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, email, role, is_active, created_at
                FROM app_auth.users
                WHERE email = %s
                LIMIT 1
                FOR UPDATE
                """,
                (demo_email,),
            )
            row = cursor.fetchone()

            if row is None:
                demo_user_id = str(uuid.uuid4())
                unusable_hash = hash_password(secrets.token_urlsafe(32))
                cursor.execute(
                    """
                    INSERT INTO app_auth.users (id, name, email, password_hash, role, is_active)
                    VALUES (%s, %s, %s, %s, 'demo', TRUE)
                    ON CONFLICT (email) DO UPDATE SET updated_at = NOW()
                    RETURNING id, name, email, role, is_active, created_at
                    """,
                    (demo_user_id, demo_name, demo_email, unusable_hash),
                )
                row = cursor.fetchone()

            if str(row[3]).lower() != "demo":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Configured demo account conflicts with a non-demo user.",
                )
            if not bool(row[4]):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Demo account is currently disabled.",
                )

            cursor.execute(
                """
                DELETE FROM app_auth.user_sessions
                WHERE user_id = %s AND expires_at < NOW()
                """,
                (str(row[0]),),
            )
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM app_auth.user_sessions
                WHERE user_id = %s
                  AND created_at > NOW() - (%s * INTERVAL '1 second')
                """,
                (str(row[0]), DEMO_AUTH_RATE_WINDOW_SECONDS),
            )
            recent_count_row = cursor.fetchone()
            if recent_count_row and int(recent_count_row[0] or 0) >= DEMO_GLOBAL_RATE_LIMIT:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Interactive demo is temporarily busy. Please wait a moment and try again.",
                    headers={"Retry-After": str(DEMO_AUTH_RATE_WINDOW_SECONDS)},
                )

            cursor.execute(
                """
                INSERT INTO app_auth.demo_dataset_access (user_id, dataset_id, is_enabled)
                SELECT %s, dataset_id, TRUE
                FROM app_auth.datasets
                WHERE dataset_id = %s OR (dataset_type = 'demo' AND physical_table_name = 'ecommerce')
                LIMIT 1
                ON CONFLICT (user_id) DO NOTHING
                """,
                (str(row[0]), DEMO_DATASET_ID),
            )

        user_row = {
            "id": row[0],
            "name": row[1],
            "email": row[2],
            "role": row[3],
            "created_at": row[5],
        }
        user_data = _create_session_for_user(conn, user_row, response)
        return {"authenticated": True, "user": user_data}
    except HTTPException:
        conn.rollback()
        raise
    except psycopg2.Error as exc:
        conn.rollback()
        logger.error("Demo auth DB setup error (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo workspace is not ready yet. Ensure database demo migration has been applied.",
        ) from exc
    except Exception as exc:
        conn.rollback()
        logger.error("Unexpected error in demo login: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to start interactive demo session.",
        ) from exc
    finally:
        conn.close()


@AUTH_ROUTER.post("/refresh")
def refresh_session(request: Request, response: Response):
    raw_refresh = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing.",
        )

    header_csrf = (request.headers.get(CSRF_HEADER_NAME) or "").strip()
    cookie_csrf = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
    if not header_csrf or not cookie_csrf or not hmac.compare_digest(header_csrf, cookie_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed for session refresh.",
        )

    refresh_hash = _hash_refresh_token(raw_refresh)
    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.error("Auth DB unavailable during session refresh: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        ) from exc
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.id, s.csrf_token, u.id, u.name, u.email, u.role, u.is_active, u.created_at
                FROM app_auth.user_sessions s
                JOIN app_auth.users u ON u.id = s.user_id
                WHERE s.refresh_token_hash = %s
                  AND s.revoked_at IS NULL
                  AND s.expires_at > NOW()
                LIMIT 1
                """,
                (refresh_hash,),
            )
            row = cursor.fetchone()

            if not row or not bool(row[6]):
                _clear_auth_cookies(response)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session expired or revoked.",
                )

            if str(row[5]).lower() == "demo" and not is_demo_mode_enabled():
                _clear_auth_cookies(response)
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Interactive demo mode is currently disabled.",
                )

            session_id = str(row[0])
            session_csrf = str(row[1])
            if not hmac.compare_digest(header_csrf, session_csrf):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="CSRF token mismatch.",
                )

            new_refresh = secrets.token_urlsafe(48)
            new_refresh_hash = _hash_refresh_token(new_refresh)
            new_csrf = secrets.token_urlsafe(32)
            new_expires_at = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_TTL_DAYS)

            cursor.execute(
                """
                UPDATE app_auth.user_sessions
                SET refresh_token_hash = %s,
                    csrf_token = %s,
                    expires_at = %s
                WHERE id = %s AND revoked_at IS NULL
                """,
                (new_refresh_hash, new_csrf, new_expires_at, session_id),
            )
        conn.commit()

        user_row = {
            "id": row[2],
            "name": row[3],
            "email": row[4],
            "role": row[5],
            "created_at": row[7],
        }
        access_token = create_access_token(str(row[2]), session_id, str(row[5]))
        _set_auth_cookies(response, access_token, new_refresh, new_csrf)
        return {"authenticated": True, "user": _serialize_user(user_row, csrf_token=new_csrf)}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to refresh session.",
        ) from exc
    finally:
        conn.close()


@AUTH_ROUTER.post("/logout")
def logout_user(request: Request, response: Response):
    raw_refresh = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    access_token = (request.cookies.get(ACCESS_COOKIE_NAME) or "").strip()
    claims = decode_access_token(access_token) if access_token else None

    if raw_refresh or claims:
        header_csrf = (request.headers.get(CSRF_HEADER_NAME) or "").strip()
        cookie_csrf = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
        if not header_csrf or not cookie_csrf or not hmac.compare_digest(header_csrf, cookie_csrf):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed for logout.",
            )

    try:
        conn = get_auth_connection()
    except (psycopg2.Error, RuntimeError) as exc:
        logger.warning("Auth DB unavailable during logout (%s); clearing client cookies", type(exc).__name__)
        _clear_auth_cookies(response)
        return {"authenticated": False, "message": "Signed out successfully."}

    try:
        with conn.cursor() as cursor:
            if raw_refresh:
                cursor.execute(
                    """
                    UPDATE app_auth.user_sessions
                    SET revoked_at = NOW()
                    WHERE refresh_token_hash = %s AND revoked_at IS NULL
                    """,
                    (_hash_refresh_token(raw_refresh),),
                )
            if claims and claims.get("sid"):
                cursor.execute(
                    """
                    UPDATE app_auth.user_sessions
                    SET revoked_at = NOW()
                    WHERE id = %s AND revoked_at IS NULL
                    """,
                    (claims["sid"],),
                )
        conn.commit()
    except psycopg2.Error as exc:
        logger.warning("Session revocation failed during logout (%s); clearing cookies", type(exc).__name__)
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        conn.close()

    _clear_auth_cookies(response)
    return {"authenticated": False, "message": "Signed out successfully."}


@AUTH_ROUTER.get("/me")
def read_current_user(current_user: dict[str, Any] = Depends(get_current_user)):
    role = str(current_user["role"])
    return {
        "authenticated": True,
        "user": {
            "user_id": current_user["user_id"],
            "name": current_user["name"],
            "email": current_user["email"],
            "role": role,
            "is_demo": role.lower() == "demo",
            "created_at": current_user["created_at"].isoformat() if current_user.get("created_at") else None,
            "csrf_token": current_user["csrf_token"],
        },
    }

