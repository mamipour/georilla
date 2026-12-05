"""Synchronous SQLAlchemy sessions. Never share one across workers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency — yields a session and commits on clean exit."""
    with session_scope() as db:
        yield db


def database_ready() -> str:
    """Return the applied Alembic revision, or raise if not migrated."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
        row = conn.execute(text("SELECT version_num FROM alembic_version")).first()
    if row is None:
        raise RuntimeError("database has no alembic revision")
    return str(row[0])
