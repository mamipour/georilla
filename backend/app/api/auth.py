from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.config import settings
from backend.app.models import User
from backend.app.schemas import LoginIn, LoginOut, MeOut, PasswordIn
from backend.app.services import accounts
from backend.app.services import auth as auth_svc

router = APIRouter(prefix="/auth", tags=["auth"])

_COOKIE = dict(httponly=True, samesite="lax", path="/")
_SESSION_DAYS = 14


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: DB) -> LoginOut:
    """Authenticate and set a session cookie. CSRF token is returned in body."""
    ip = request.client.host if request.client else "unknown"

    if auth_svc.is_rate_limited(db, body.username, ip):
        raise HTTPException(429, "too_many_attempts")

    user = db.scalar(select(User).where(User.username == body.username))
    ok = (
        user is not None
        and user.active
        and auth_svc.verify_password(body.password, user.password_hash)
    )
    auth_svc.record_attempt(body.username, ip, ok)

    if not ok:
        raise HTTPException(401, "invalid_credentials")

    raw_token = auth_svc.create_session(db, user)
    response.set_cookie(
        "session", raw_token,
        max_age=_SESSION_DAYS * 86_400,
        secure=settings.session_cookie_secure,
        **_COOKIE,
    )
    return LoginOut(
        id=user.id,
        username=user.username,
        created_at=user.created_at,
        csrf_token=auth_svc.csrf_for(raw_token),
    )


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, user: CurrentUser, db: DB) -> None:
    """Delete the server-side session and clear the cookie."""
    raw = request.cookies.get("session")
    if raw:
        auth_svc.delete_session(db, raw)
    response.delete_cookie("session", path="/")


@router.get("/me")
def me(request: Request, user: CurrentUser) -> MeOut:
    """Return the current user + a fresh CSRF token (restores CSRF after page reload)."""
    raw = request.cookies.get("session", "")
    return MeOut(
        id=user.id,
        username=user.username,
        created_at=user.created_at,
        csrf_token=auth_svc.csrf_for(raw),
    )


@router.post("/password", status_code=204)
def change_password(body: PasswordIn, request: Request, user: AuthedUser, db: DB) -> None:
    """Change the password. Every other session of this user is signed out."""
    raw = request.cookies.get("session", "")
    try:
        accounts.change_password(
            db, user, body.current_password, body.new_password,
            keep_session_hash=auth_svc.token_hash(raw),
        )
    except accounts.AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
