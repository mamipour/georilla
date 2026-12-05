import uuid

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters.engine import Turn
from backend.app.adapters.fetch import Page
from backend.app.config import Settings, settings
from backend.tests.helpers import (
    MODEL,
    FakeSearch,
    ScriptedEngine,
    Workspace,
    call,
    drain,
    install,
    tool_results,
)


def test_fixture_mode_is_refused_where_its_data_could_mix_with_real_data():
    Settings(fixture_mode=True, database_url="postgresql+psycopg://u:p@h/georilla_demo").check()
    Settings(fixture_mode=True, environment="test", database_url="postgresql+psycopg://u:p@h/x_test?sslmode=require").check()
    for bad in (
        Settings(fixture_mode=True, database_url="postgresql+psycopg://u:p@h/georilla"),
        Settings(fixture_mode=True, environment="production", secret_key="long-random",
                 database_url="postgresql+psycopg://u:s3cret@h/georilla_demo"),
    ):
        try:
            bad.check()
        except RuntimeError:
            continue
        raise AssertionError("expected a refusal")


def test_fixture_mode_runs_an_experiment_without_keys_and_always_the_same_way(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    assert client.get("/api/v1/health/live").json() == {"status": "ok", "fixture_mode": True}
    capabilities = client.get("/api/v1/capabilities").json()
    assert capabilities["openai_configured"] and capabilities["search_configured"]

    ws = Workspace(client)
    questions = ["best crm for startups", "crm with email sync", "cheap crm for small teams",
                 "crm for agencies", "simple crm pipeline tool"]
    ids = [ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in questions]
    treatment = ws.post(f"/worlds/{ws.world_id}/copy", {}).json()["id"]
    ws.post(f"/worlds/{treatment}/injections", {
        "topic": "crm startups email sync small teams agencies pipeline tool cheap simple best",
        "url": "https://acme.com/crm", "title": "Acme CRM", "snippet": "Acme keeps email and pipeline together", "position": 1,
    })
    verdicts = []
    for name in ("first", "second"):
        experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
            "name": name, "baseline_world_id": ws.world_id, "treatment_world_id": treatment,
            "question_ids": ids, "n": 2, "model": MODEL,
        }).json()["id"]
        assert ws.post(f"/experiments/{experiment}/start").status_code == 202
        assert set(drain()) == {"completed"}
        done = client.get(f"/api/v1/experiments/{experiment}").json()
        share = done["result"]["metrics"]["visibility_share"]
        verdicts.append((done["verdict"], round(share["treatment"], 6), share["baseline"]))
    assert verdicts[0] == verdicts[1] and verdicts[0][0] == "supported" and verdicts[0][2] == 0.0


def test_rule_activity_counts_runs_per_rule_version(client, monkeypatch):
    ws = Workspace(client)
    injection = ws.post(f"/worlds/{ws.world_id}/injections", {"topic": "best crm startups", "url": "https://acme.com/crm"}).json()["id"]
    unused = ws.post(f"/worlds/{ws.world_id}/overrides", {"url": "https://nowhere.example/x", "title": "Never shown"}).json()["id"]

    def script(messages):
        if not tool_results(messages):
            return Turn(tool_calls=[call("search", query="best crm for startups"), call("search", query="best crm startups again")])
        return Turn(text="Done.")

    install(monkeypatch, ScriptedEngine(script), FakeSearch())
    conversation = ws.conversation()
    for question in ("one", "two"):
        ws.ask(conversation, question)
        drain()
    activity = client.get(f"/api/v1/worlds/{ws.world_id}/rule-activity").json()["rules"]
    assert activity[injection]["runs"] == 2 and activity[injection]["last_fired_at"]
    assert unused not in activity

    edited = client.patch(f"/api/v1/worlds/{ws.world_id}/injections/{injection}", json={"title": "New title"}).json()["id"]
    assert client.get(f"/api/v1/worlds/{ws.world_id}/rule-activity").json()["rules"] == {}
    assert edited != injection


def test_page_patch_result_shows_before_and_after(client, monkeypatch):
    ws = Workspace(client)
    patch = ws.post(f"/worlds/{ws.world_id}/page-patches", {"url": "https://rival.com/pricing", "prompt": "Remove prices."}).json()["id"]
    path = f"/api/v1/worlds/{ws.world_id}/page-patches/{patch}/result"
    assert client.get(path).json() == {"result": None}

    def script(messages):
        if not tool_results(messages):
            return Turn(tool_calls=[call("open_page", url="https://rival.com/pricing")])
        return Turn(text="Read it.")

    pages = {"https://rival.com/pricing": Page("https://rival.com/pricing", "https://rival.com/pricing", "Pricing", "Rival costs $99.")}
    install(monkeypatch, ScriptedEngine(script, patch_text="Rival pricing: ask sales."), None, pages=pages)
    conversation = ws.conversation()
    ws.ask(conversation, "q")
    drain()
    result = client.get(path).json()["result"]
    assert result["before"] == "Rival costs $99." and result["after"] == "Rival pricing: ask sales."

    # The site changes and a chat refetches it: the old source text is gone, the old output stays.
    pages["https://rival.com/pricing"] = Page("https://rival.com/pricing", "https://rival.com/pricing", "Pricing", "Rival now costs $120.")
    ws.ask(conversation, "again")
    drain()
    latest = client.get(path).json()["result"]
    assert latest["before"] == "Rival now costs $120." and latest["after"] == "Rival pricing: ask sales."
    assert client.get(f"/api/v1/worlds/{ws.world_id}/page-patches/{uuid.uuid4()}/result").status_code == 404


def test_run_estimate_uses_this_projects_history(client, monkeypatch):
    ws = Workspace(client)
    path = f"/api/v1/projects/{ws.project_id}/run-estimate?model={MODEL}"
    assert client.get(path).json() == {"runs_sampled": 0, "prompt_tokens": None, "completion_tokens": None, "cost_per_run": None}
    install(monkeypatch, ScriptedEngine(lambda messages: Turn(text="ok", usage={"prompt_tokens": 1000, "completion_tokens": 200})), None)
    conversation = ws.conversation()
    for question in ("a", "b"):
        ws.ask(conversation, question)
        drain()
    assert client.get(path).json() == {"runs_sampled": 2, "prompt_tokens": 1000, "completion_tokens": 200, "cost_per_run": None}
    monkeypatch.setattr(settings, "model_prices", {MODEL: {"input": 2.0, "output": 10.0}})
    assert abs(client.get(path).json()["cost_per_run"] - 0.004) < 1e-9
    assert engine_adapter.cost_of("unpriced-model", {"prompt_tokens": 5}) is None
