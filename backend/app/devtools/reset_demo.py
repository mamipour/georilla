"""Rebuild a demo or test database from nothing and create one user.

    FIXTURE_MODE=true DATABASE_URL=postgresql+psycopg://.../georilla_demo \\
        uv run python -m backend.app.devtools.reset_demo --user demo --password "a long password"

Everything in the database is deleted. To make that impossible to do by
accident, the command only runs on a database whose name ends in _test or _demo.
"""
from __future__ import annotations

import argparse

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from backend.app.config import settings


def reset(username: str, password: str) -> None:
    url = make_url(settings.database_url)
    name = url.database or ""
    if not name.endswith(("_test", "_demo")):
        raise SystemExit(f"refusing to reset database {name!r}: its name must end in _test or _demo")

    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).scalar():
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()

    from alembic import command
    from alembic.config import Config

    from backend.app.db import engine, session_scope
    from backend.app.services.accounts import create_user

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    with session_scope() as db:
        create_user(db, username, password)
    print(f"database {name} rebuilt; user {username} created")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m backend.app.devtools.reset_demo")
    parser.add_argument("--user", default="demo")
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    reset(args.user, args.password)


if __name__ == "__main__":
    main()
