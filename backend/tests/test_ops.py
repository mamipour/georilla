import json
import logging
import uuid

from backend.app import logs
from backend.app.config import settings
from backend.app.services.overview import run_counts
from backend.tests.helpers import Workspace, drain


def test_json_log_lines_carry_the_fields_passed_as_extra():
    record = logging.LogRecord("georilla.request", logging.INFO, __file__, 1, "%s %s", ("GET", "/x"), None)
    record.request_id, record.status = "abc", 200
    row = json.loads(logs.JsonFormatter("api").format(record))
    assert row["message"] == "GET /x" and row["level"] == "info" and row["service"] == "api"
    assert row["request_id"] == "abc" and row["status"] == 200 and row["time"].endswith("+00:00")
    try:
        raise ValueError("boom")
    except ValueError:
        import sys
        failed = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    assert "ValueError: boom" in json.loads(logs.JsonFormatter("worker").format(failed))["exception"]


def test_configure_installs_one_handler_in_the_chosen_format(monkeypatch):
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    try:
        monkeypatch.setattr(settings, "log_format", "json")
        logs.configure("api")
        logs.configure("api")
        ours = [h for h in root.handlers if getattr(h, "georilla", False)]
        assert len(ours) == 1 and isinstance(ours[0].formatter, logs.JsonFormatter)
        others = [h for h in before if not getattr(h, "georilla", False)]
        assert all(h in root.handlers for h in others)          # handlers installed by others are kept
        monkeypatch.setattr(settings, "log_format", "plain")
        logs.configure("api")
        ours = [h for h in root.handlers if getattr(h, "georilla", False)]
        assert len(ours) == 1 and not isinstance(ours[0].formatter, logs.JsonFormatter)
    finally:
        root.handlers[:] = before
        root.setLevel(level)


def test_error_tracking_starts_with_options_the_installed_sdk_accepts(monkeypatch):
    import inspect

    import sentry_sdk
    from sentry_sdk.consts import ClientConstructor
    from sentry_sdk.data_collection import _resolve

    passed = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: passed.update(options))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *args: None)
    monkeypatch.setattr(settings, "sentry_dsn", "http://public@127.0.0.1:9/1")

    logs._error_tracking("worker")

    assert passed["dsn"] and passed["server_name"] == "worker"
    assert set(passed) <= set(inspect.signature(ClientConstructor.__init__).parameters)
    collect = _resolve(passed["data_collection"])     # raises on a value the SDK does not know
    assert collect["http_bodies"] == [] and collect["stack_frame_variables"] is False
    assert collect["gen_ai"] == {"inputs": False, "outputs": False}
    assert collect["user_info"] is False and collect["database_query_data"] is False
    assert passed["max_request_body_size"] == "never" and passed["traces_sample_rate"] == 0.0
    logging_hook = passed["integrations"][0]
    assert logging_hook._event_handler.level == logging.ERROR      # the worker's logged failures arrive
    assert logging_hook._logs_handler is None and logging_hook._breadcrumb_handler is None


def test_error_tracking_that_cannot_start_does_not_stop_the_service(monkeypatch, caplog):
    import sentry_sdk

    def refuse(**options):
        raise ValueError("bad DSN")

    monkeypatch.setattr(sentry_sdk, "init", refuse)
    monkeypatch.setattr(settings, "sentry_dsn", "not-a-dsn")
    with caplog.at_level(logging.ERROR, logger="backend.app.logs"):
        logs._error_tracking("api")
    assert "error tracking could not start" in caplog.text


def test_every_response_carries_a_request_id_and_requests_are_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="georilla.request"):
        generated = client.get("/api/v1/projects")
        echoed = client.get("/api/v1/projects", headers={"X-Request-ID": "from-the-proxy"})
        client.get("/api/v1/health/live")
    assert len(generated.headers["X-Request-ID"]) == 32 and echoed.headers["X-Request-ID"] == "from-the-proxy"
    logged = [r for r in caplog.records if r.name == "georilla.request"]
    assert [(r.method, r.path, r.status) for r in logged] == [("GET", "/api/v1/projects", 200)] * 2
    assert logged[1].request_id == "from-the-proxy" and logged[0].duration_ms >= 0


def test_a_crashed_request_still_answers_with_its_request_id_and_is_logged_once(db, caplog):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    def crash():
        raise RuntimeError("boom")

    app.add_api_route("/api/v1/_crash", crash)
    try:
        with caplog.at_level(logging.INFO, logger="georilla.request"):
            response = TestClient(app, raise_server_exceptions=False).get("/api/v1/_crash", headers={"x-request-id": "abc-123"})
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/v1/_crash"]

    assert response.status_code == 500
    assert response.headers["x-request-id"] == "abc-123"
    assert response.json() == {"detail": "server_error", "request_id": "abc-123"}
    failures = [r for r in caplog.records if r.name == "georilla.request" and r.levelno >= logging.ERROR]
    assert len(failures) == 1 and failures[0].request_id == "abc-123" and failures[0].exc_info


def test_the_servers_repeat_of_a_crash_is_dropped_but_its_other_lines_are_kept():
    def record(message):
        return logging.LogRecord("uvicorn.error", logging.ERROR, "", 0, message, (), None)

    assert logs._not_a_crash_repeat(record("Exception in ASGI application\n")) is False
    assert logs._not_a_crash_repeat(record("Started server process [%d]")) is True


def test_run_counts_group_recent_runs_by_status_kind_and_cause(client, db, monkeypatch):
    from backend.app.adapters.engine import EngineError
    from backend.app.observe import targets

    class Failing:
        def ask(self, question, *, force_search=False):
            raise EngineError("provider_auth", "bad key")

    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    qid = ws.post(f"/projects/{ws.project_id}/questions", {"text": "best crm for startups"}).json()["id"]
    ws.post(f"/questions/{qid}/observe", {"targets": ["chatgpt:openai-api"], "k": 2})
    drain()
    monkeypatch.setattr(targets, "override", lambda key: Failing())
    ws.post(f"/questions/{qid}/observe", {"targets": ["chatgpt:openai-api"], "k": 1})
    drain()
    ws.ask(ws.conversation(), "q")
    drain()
    counts = run_counts(db, hours=1)
    assert counts["total"] == 4 and counts["by_status"] == {"completed": 3, "failed": 1}
    assert counts["by_kind"] == {"observation": 3, "simulated": 1} and counts["failures"] == {"provider_auth": 1}

    from backend.app import cli

    assert cli.main(["run-stats", "--hours", "1"]) == 0


def test_unknown_run_observation_is_not_found(client):
    assert client.get(f"/api/v1/runs/{uuid.uuid4()}/observation").status_code == 404
