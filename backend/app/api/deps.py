"""FastAPI dependencies shared across routers."""
from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import User

# ── Auth ───────────────────────────────────────────────────────────────────────

def get_current_user(
    session: Annotated[str | None, Cookie()] = None,
    db: Session = Depends(get_db, scope="function"),
) -> User:
    """Resolve session cookie → User. Raises 401 when missing or invalid."""
    if not session:
        raise HTTPException(401, "not_authenticated")
    from backend.app.services.auth import resolve_session
    user = resolve_session(db, session)
    if user is None or not user.active:
        raise HTTPException(401, "not_authenticated")
    return user


def check_csrf(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> None:
    """Verify X-CSRF-Token header for state-changing requests (POST/PATCH/DELETE).

    The expected token is derived from the session cookie via HMAC-SHA256, so
    no DB lookup is required.
    """
    if not session:
        raise HTTPException(401, "not_authenticated")
    from backend.app.services.auth import csrf_for
    expected = csrf_for(session)
    provided = request.headers.get("x-csrf-token", "")
    if not secrets.compare_digest(provided, expected):
        raise HTTPException(403, "csrf_failed")


def get_authed_user(user: CurrentUser, _csrf: CSRFCheck) -> User:
    """Auth + CSRF — use on every state-changing endpoint."""
    return user


# Function scope: the session commits before the response is sent, so a client that
# refetches straight after a write always reads it. (The default commits after.)
DB = Annotated[Session, Depends(get_db, scope="function")]
CurrentUser = Annotated[User, Depends(get_current_user)]
CSRFCheck = Annotated[None, Depends(check_csrf)]
AuthedUser = Annotated[User, Depends(get_authed_user)]
