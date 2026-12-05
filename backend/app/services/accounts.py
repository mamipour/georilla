"""Creating users and changing passwords."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import SessionToken, User
from backend.app.services.auth import hash_password, verify_password

MIN_PASSWORD_LENGTH = 12


class AccountError(ValueError):
    pass


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AccountError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")


def create_user(db: Session, username: str, password: str) -> User:
    username = username.strip()
    if not username or len(username) > 64:
        raise AccountError("username must be 1 to 64 characters")
    _check_password(password)
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise AccountError(f"user {username!r} already exists")
    user = User(username=username, password_hash=hash_password(password), active=True)
    db.add(user)
    db.flush()
    return user


def set_password(db: Session, user: User, new_password: str, *, keep_session_hash: str | None = None) -> None:
    """Set a new password and sign the user out everywhere except the given session."""
    _check_password(new_password)
    user.password_hash = hash_password(new_password)
    for token in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        if token.token_hash != keep_session_hash:
            db.delete(token)
    db.flush()


def change_password(db: Session, user: User, current: str, new_password: str, *, keep_session_hash: str | None) -> None:
    if not verify_password(current, user.password_hash):
        raise AccountError("current password is wrong")
    set_password(db, user, new_password, keep_session_hash=keep_session_hash)
