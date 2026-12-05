import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters.engine import Turn
from backend.app.main import app
from backend.app.models import Message, World
from backend.app.services.accounts import create_user
from backend.tests.helpers import MODEL, ScriptedEngine, Workspace, drain, install


def test_a_new_project_gets_a_default_world_that_cannot_be_archived(client, db):
    ws = Workspace(client)
    world = db.get(World, uuid.UUID(ws.world_id))
    assert world.is_default
    blocked = client.delete(f"/api/v1/worlds/{ws.world_id}")
    assert blocked.status_code == 409 and blocked.json()["detail"] == "default_world"
    second = ws.post(f"/projects/{ws.project_id}/worlds", {}).json()
    assert second["name"] == "World 2" and second["is_default"] is False
    assert client.delete(f"/api/v1/worlds/{second['id']}").status_code == 200


def test_copying_a_world_copies_its_live_rules(client):
    ws = Workspace(client)
    ws.post(f"/worlds/{ws.world_id}/injections", {"topic": "crm", "url": "https://acme.com/a"})
    ws.post(f"/worlds/{ws.world_id}/overrides", {"url": "https://x.com", "title": "X"})
    ws.post(f"/worlds/{ws.world_id}/mock-pages", {"url": "https://acme.com/m", "content": "mock"})
    ws.post(f"/worlds/{ws.world_id}/page-patches", {"url": "https://x.com/p", "prompt": "shorten"})
    ws.post(f"/worlds/{ws.world_id}/search-cache", {"query": "crm", "results": [{"url": "https://x.com", "title": "X", "snippet": ""}]})
    copy = ws.post(f"/worlds/{ws.world_id}/copy", {}).json()
    assert copy["name"] == "Default (treatment)"
    for path, key in (("injections", "injections"), ("overrides", "overrides"), ("mock-pages", "mock_pages"),
                      ("page-patches", "page_patches"), ("search-cache", "entries")):
        assert len(client.get(f"/api/v1/worlds/{copy['id']}/{path}").json()[key]) == 1, path


def test_project_identity_fields_and_archive(client):
    ws = Workspace(client)
    patched = client.patch(f"/api/v1/projects/{ws.project_id}", json={
        "aliases": [" Acme Pro ", "", "Acme Pro"], "extra_domains": ["getacme.io"],
    }).json()
    assert patched["aliases"] == ["Acme Pro"] and patched["extra_domains"] == ["getacme.io"]
    assert client.patch(f"/api/v1/projects/{ws.project_id}", json={"archived": True}).json()["archived_at"]
    assert client.get("/api/v1/projects").json()["projects"] == []
    assert client.patch(f"/api/v1/projects/{ws.project_id}", json={"archived": False}).json()["archived_at"] is None


def test_questions_can_be_added_edited_and_archived(client):
    ws = Workspace(client)
    created = ws.post(f"/projects/{ws.project_id}/questions", {"text": "  best   crm? ", "tags": ["crm"]}).json()
    assert created["text"] == "best crm?" and created["origin"] == "manual" and created["status"] == "accepted"
    assert ws.post(f"/projects/{ws.project_id}/questions", {"text": "   "}).status_code == 422
    edited = client.patch(f"/api/v1/questions/{created['id']}", json={"text": "best crm for startups?"}).json()
    assert edited["text"] == "best crm for startups?" and edited["tags"] == ["crm"]
    assert client.delete(f"/api/v1/questions/{created['id']}").status_code == 200
    assert client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"] == []


def test_the_run_endpoint_has_the_same_guards_as_a_message(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(lambda messages: Turn(text="ok")), None)
    conversation = ws.conversation()
    first = ws.post(f"/conversations/{conversation}/runs", {"question": "one"})
    assert first.status_code == 202
    busy = ws.post(f"/conversations/{conversation}/runs", {"question": "two"})
    assert busy.status_code == 409 and busy.json()["detail"] == "run_active"
    drain()
    stored = [(m.role, m.content) for m in db.scalars(select(Message).order_by(Message.ordinal))]
    assert stored == [("user", "one"), ("assistant", "ok")]

    for body, detail in (
        ({"question": "x", "model": "not-a-model"}, "model_not_allowed"),
        ({"question": "x", "mode": "weird"}, "mode_not_allowed"),
        ({"question": "  "}, "question_required"),
        ({"question": "x", "baseline_run_id": str(uuid.uuid4())}, "not_found"),
    ):
        response = ws.post(f"/conversations/{conversation}/runs", body)
        assert response.status_code in (404, 422) and response.json()["detail"] == detail, body
    ok = ws.post(f"/conversations/{conversation}/runs", {"question": "x", "baseline_run_id": first.json()["id"]})
    assert ok.status_code == 202


def test_another_users_run_cannot_be_used_as_a_baseline(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(lambda messages: Turn(text="ok")), None)
    theirs = ws.post(f"/conversations/{ws.conversation()}/runs", {"question": "private"}).json()["id"]
    drain()

    create_user(db, "mallory", "another long password")
    db.commit()
    with TestClient(app) as other:
        token = other.post("/api/v1/auth/login", json={"username": "mallory", "password": "another long password"}).json()["csrf_token"]
        other.headers["X-CSRF-Token"] = token
        mine = Workspace(other, name="Mine", website="mine.com")
        response = mine.post(f"/conversations/{mine.conversation()}/runs", {"question": "x", "baseline_run_id": theirs})
        assert response.status_code == 403
        assert other.get(f"/api/v1/runs/{theirs}").status_code == 403
        assert other.get(f"/api/v1/projects/{ws.project_id}/experiments").status_code == 403


def test_models_are_checked_against_the_allowed_list(client):
    ws = Workspace(client)
    body = {"world_id": ws.world_id, "title": "t"}
    assert ws.post(f"/projects/{ws.project_id}/conversations", {**body, "model": "made-up"}).status_code == 422
    conversation = ws.post(f"/projects/{ws.project_id}/conversations", {**body, "model": MODEL}).json()["id"]
    assert client.patch(f"/api/v1/conversations/{conversation}", json={"effort": "extreme"}).status_code == 422


def test_messages_page_with_a_cursor(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(lambda messages: Turn(text="ok")), None)
    conversation = ws.conversation()
    for index in range(20):
        ws.ask(conversation, f"q{index}")
        drain()
    seen, cursor = [], 0
    while cursor is not None:
        page = client.get(f"/api/v1/conversations/{conversation}/messages?after={cursor}&limit=15").json()
        seen += [m["ordinal"] for m in page["messages"]]
        cursor = page["next_cursor"]
    assert seen == list(range(1, 41))


def test_startup_refuses_default_secrets_outside_development(monkeypatch):
    from backend.app.config import Settings

    Settings(environment="development", secret_key="change-me").check()
    for bad in (
        Settings(environment="production", secret_key="change-me", session_cookie_secure=True, database_url="postgresql+psycopg://app:s3cret@db/georilla"),
        Settings(environment="production", secret_key="long-random", session_cookie_secure=True),
        Settings(environment="production", secret_key="long-random", session_cookie_secure=False, database_url="postgresql+psycopg://app:s3cret@db/georilla"),
    ):
        try:
            bad.check()
        except RuntimeError:
            continue
        raise AssertionError("expected a refusal")
    Settings(environment="production", secret_key="long-random", session_cookie_secure=True, database_url="postgresql+psycopg://app:s3cret@db/georilla").check()


def test_a_write_is_committed_before_its_response_is_sent(client):
    """A client that refetches the moment a write returns must read that write.

    The app is wrapped so that, as the response starts, a separate connection
    counts the rows the request created.
    """
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select

    from backend.app.db import SessionLocal
    from backend.app.main import app
    from backend.app.models import Project

    seen: list[int] = []

    async def probe(scope, receive, send):
        async def watched(message):
            if scope["type"] == "http" and message["type"] == "http.response.start":
                with SessionLocal() as other:
                    seen.append(other.scalar(select(func.count()).select_from(Project)))
            await send(message)

        await app(scope, receive, watched)

    with TestClient(probe) as http:
        http.cookies.update(client.cookies)
        http.headers["X-CSRF-Token"] = client.headers["X-CSRF-Token"]
        response = http.post("/api/v1/projects", json={"name": "Acme", "website_url": "acme.com"})
    assert response.status_code == 201, response.text
    assert seen == [1]


def test_the_event_stream_replays_a_finished_run_and_ends(client, monkeypatch):
    install(monkeypatch, ScriptedEngine(lambda messages: Turn(text="Done.")), None)
    ws = Workspace(client)
    run_id = ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"]
    with client.stream("GET", f"/api/v1/runs/{run_id}/events") as response:
        assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())
    assert "event: run.started" in body and body.rstrip().endswith('event: done\ndata: {"data":{}}')
    resumed = client.get(f"/api/v1/runs/{run_id}/events", headers={"Last-Event-ID": "9999"})
    assert resumed.text.strip() == 'event: done\ndata: {"data":{}}'
    assert client.get(f"/api/v1/runs/{run_id}/events?after=-1").status_code == 400
    assert client.get(f"/api/v1/runs/{uuid.uuid4()}/events").status_code == 404
