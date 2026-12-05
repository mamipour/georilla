"""Password hashing, session tokens, CSRF derivation, and rate-limiting."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import LoginAttempt, SessionToken, User

SESSION_TTL = timedelta(days=14)
COOKIE_NAME = "session"
MAX_ATTEMPTS = 10                   # failures from one address for one username within WINDOW
MAX_ATTEMPTS_ANY_ADDRESS = 100      # failures for one username from all addresses within WINDOW
WINDOW = timedelta(minutes=15)


# ── Passwords ──────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    from pwdlib import PasswordHash
    return PasswordHash.recommended().hash(password)


def verify_password(password: str, hashed: str) -> bool:
    from pwdlib import PasswordHash
    try:
        return PasswordHash.recommended().verify(password, hashed)
    except Exception:
        # Malformed/unknown hash format — treat as non-match, never raise to the caller.
        return False


# ── CSRF ───────────────────────────────────────────────────────────────────────

def csrf_for(raw_token: str) -> str:
    """Derive a CSRF token from the raw session token via HMAC-SHA256.

    No DB storage needed — the server can recompute it from the cookie value.
    """
    return hmac.new(
        settings.secret_key.encode(),
        raw_token.encode(),
        hashlib.sha256,
    ).hexdigest()


# ── Sessions ───────────────────────────────────────────────────────────────────

def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    """Insert a SessionToken row and return the raw (unhashed) token."""
    raw = secrets.token_urlsafe(32)
    row = SessionToken(
        user_id=user.id,
        token_hash=token_hash(raw),
        expires_at=datetime.now(UTC) + SESSION_TTL,
    )
    db.add(row)
    db.flush()
    return raw


def resolve_session(db: Session, raw_token: str) -> User | None:
    """Return the User for a valid, non-expired session; None otherwise."""
    h = token_hash(raw_token)
    now = datetime.now(UTC)
    row = db.scalar(
        select(SessionToken).where(
            SessionToken.token_hash == h,
            SessionToken.expires_at > now,
        )
    )
    if row is None:
        return None
    return db.get(User, row.user_id)


def delete_session(db: Session, raw_token: str) -> None:
    """Remove a session row so the token is immediately invalid."""
    row = db.scalar(
        select(SessionToken).where(SessionToken.token_hash == token_hash(raw_token))
    )
    if row is not None:
        db.delete(row)
        db.flush()


# ── Rate limiting ──────────────────────────────────────────────────────────────

def record_attempt(username: str, ip: str, success: bool) -> None:
    """Record a login attempt in its own transaction.

    The login endpoint answers a failure with an exception, which rolls back the
    request's session; a failed attempt written there would never be counted.
    """
    from backend.app.db import session_scope

    with session_scope() as db:
        db.add(LoginAttempt(username=username[:64], ip=ip[:45], success=success))


def is_rate_limited(db: Session, username: str, ip: str) -> bool:
    """True when this address has failed MAX_ATTEMPTS logins for this username
    within WINDOW, or the username has failed MAX_ATTEMPTS_ANY_ADDRESS overall.

    Counting by username and address together means a stranger guessing
    passwords locks out their own address, not the account's owner.
    """
    since = datetime.now(UTC) - WINDOW
    failed = (
        LoginAttempt.username == username[:64],
        LoginAttempt.success.is_(False),
        LoginAttempt.created_at > since,
    )
    here = db.scalar(select(func.count(LoginAttempt.id)).where(*failed, LoginAttempt.ip == ip[:45])) or 0
    if here >= MAX_ATTEMPTS:
        return True
    anywhere = db.scalar(select(func.count(LoginAttempt.id)).where(*failed)) or 0
    return anywhere >= MAX_ATTEMPTS_ANY_ADDRESS
