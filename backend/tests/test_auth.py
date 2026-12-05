from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app import cli
from backend.app.main import app
from backend.app.models import LoginAttempt, User
from backend.app.services import auth as auth_svc
from backend.app.services.accounts import AccountError, create_user

PASSWORD = "correct horse battery"


def _login(http, username="tester", password=PASSWORD):
    return http.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_create_user_rejects_short_passwords_and_duplicates(db):
    create_user(db, "ada", "a long enough password")
    db.commit()
    for name, password in (("ada", "another long password"), ("bob", "short")):
        try:
            create_user(db, name, password)
        except AccountError:
            continue
        raise AssertionError("expected AccountError")


def test_cli_creates_a_user_who_can_sign_in(db, monkeypatch):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("a long enough password\n"))
    assert cli.main(["create-user", "grace", "--password-stdin"]) == 0
    assert db.scalar(select(User).where(User.username == "grace")) is not None
    with TestClient(app) as http:
        assert _login(http, "grace", "a long enough password").status_code == 200


def test_a_failed_login_is_recorded_even_though_the_request_fails(db, user):
    with TestClient(app) as http:
        assert _login(http, password="wrong").status_code == 401
    count = db.scalar(select(func.count(LoginAttempt.id)).where(LoginAttempt.success.is_(False)))
    assert count == 1


def test_repeated_failures_from_one_address_are_throttled(db, user):
    with TestClient(app) as http:
        for _ in range(auth_svc.MAX_ATTEMPTS):
            assert _login(http, password="wrong").status_code == 401
        assert _login(http, password="wrong").status_code == 429
        assert _login(http).status_code == 429     # even the right password, from this address


def test_failures_from_another_address_do_not_lock_the_owner_out(db, user):
    for _ in range(auth_svc.MAX_ATTEMPTS):
        auth_svc.record_attempt("tester", "203.0.113.9", False)
    with TestClient(app) as http:
        assert _login(http).status_code == 200


def test_password_change_needs_the_current_password_and_signs_out_other_sessions(client, db):
    with TestClient(app) as other:
        assert _login(other).status_code == 200
        wrong = client.post("/api/v1/auth/password", json={"current_password": "nope", "new_password": "a brand new password"})
        assert wrong.status_code == 422
        ok = client.post("/api/v1/auth/password", json={"current_password": PASSWORD, "new_password": "a brand new password"})
        assert ok.status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 200
        assert other.get("/api/v1/auth/me").status_code == 401
    with TestClient(app) as fresh:
        assert _login(fresh).status_code == 401
        assert _login(fresh, password="a brand new password").status_code == 200


def test_state_changing_requests_need_the_csrf_header(client):
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/v1/projects", json={"name": "x", "website_url": "ex.com"}).status_code == 403
