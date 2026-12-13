"""Shared pytest fixtures.

Tests run against a dedicated database whose name must end in ``_test``. The
schema is built with ``alembic upgrade head`` from an empty database, so every
test run also proves that a clean install migrates.
"""
from __future__ import annotations

import hashlib
import math
import os
import re

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/georilla_test",
)

# Settings and the engine are created at import time, so the environment must
# be fixed before any ``backend.app`` module is imported.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key"
# Every provider key is blanked, not only OpenAI's: a key left in a developer's .env would make
# its engine count as configured, and a test that observes "every configured engine" would then
# call the real, paid API.
os.environ["OPENAI_API_KEY"] = ""
os.environ["SEARCH_API_KEY"] = ""
os.environ["SEARCH_PROVIDER"] = "tavily"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["PERPLEXITY_API_KEY"] = ""
os.environ["FIXTURE_MODE"] = "false"
os.environ["EMBEDDING_WARM_ON_STARTUP"] = "false"
os.environ["SESSION_COOKIE_SECURE"] = "false"

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402


def _require_test_database() -> None:
    name = make_url(TEST_DATABASE_URL).database or ""
    if not name.endswith("_test"):
        raise RuntimeError(f"refusing to run tests against database {name!r}: name must end in _test")


def fake_embed(value: str) -> list[float]:
    """Deterministic bag-of-words embedding, so tests never load the real model."""
    vector = [0.0] * 384
    for word in re.findall(r"[a-z0-9]+", value.lower()):
        slot = int(hashlib.sha256(word.encode()).hexdigest(), 16) % 384
        vector[slot] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


@pytest.fixture(scope="session")
def _schema():
    _require_test_database()
    from alembic import command
    from alembic.config import Config

    from backend.app.db import engine

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    yield
    engine.dispose()


@pytest.fixture
def db(_schema, monkeypatch):
    from backend.app.db import SessionLocal, engine
    from backend.app.services import embeddings

    monkeypatch.setattr(embeddings, "embed", fake_embed)
    with engine.begin() as conn:
        tables = [
            row[0] for row in conn.execute(text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            ))
        ]
        if tables:
            conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def user(db):
    from backend.app.services.accounts import create_user

    row = create_user(db, "tester", "correct horse battery")
    db.commit()
    return row


@pytest.fixture
def client(db, user):
    """A signed-in API client. State-changing requests carry the CSRF header."""
    from fastapi.testclient import TestClient

    from backend.app.main import app

    with TestClient(app) as http:
        response = http.post("/api/v1/auth/login", json={"username": "tester", "password": "correct horse battery"})
        assert response.status_code == 200, response.text
        http.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        yield http


@pytest.fixture(autouse=True)
def _no_site_reads(monkeypatch):
    """A new project reads its site's title; tests never reach a real site."""
    from backend.app.services import site_info

    monkeypatch.setattr(site_info, "_read", lambda website: site_info.SiteInfo(title=None, icon=None))
