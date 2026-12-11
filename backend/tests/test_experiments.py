import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from backend.app.adapters.engine import Turn
from backend.app.adapters.fetch import Page
from backend.app.jobs import worker
from backend.app.models import Experiment, ExperimentSearchPin, Run, Snapshot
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

QUESTIONS = [
    "best crm for startups", "crm with email sync", "cheap crm for small teams",
    "crm for agencies", "simple sales pipeline tool",
]


def research(messages):
    """Search with the question itself, then cite the project if it was delivered."""
    question = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    results = tool_results(messages)
    if not results:
        return Turn(tool_calls=[call("search", query=question)])
    rows = results[-1]["results"]
    own = [r for r in rows if "acme.com" in r["url"]]
    if own:
        return Turn(text=f"Acme fits this need well [{own[0]['id']}]. Rival is an alternative [{rows[-1]['id']}].")
    return Turn(text=f"Rival is the common choice [{rows[0]['id']}].")


def build(ws: Workspace, n: int = 2, questions=QUESTIONS):
    """Five Questions, a baseline world and a treatment world that injects the project."""
    ids = [ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in questions]
    treatment = ws.post(f"/worlds/{ws.world_id}/copy", {"name": "With Acme injected"}).json()["id"]
    injection = ws.post(f"/worlds/{treatment}/injections", {
        "topic": "crm sales pipeline tool for startups small teams agencies email sync cheap simple best",
        "url": "https://acme.com/crm", "title": "Acme CRM", "snippet": "Acme is a CRM.", "position": 1,
    }).json()["id"]
    experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "Inject Acme", "hypothesis": "Ranking first gets Acme cited.",
        "baseline_world_id": ws.world_id, "treatment_world_id": treatment,
        "question_ids": ids, "n": n, "model": MODEL,
    })
    assert experiment.status_code == 201, experiment.text
    return experiment.json()["id"], treatment, injection, ids


def test_an_experiment_runs_both_worlds_and_reports_a_supported_effect(client, db, monkeypatch):
    ws = Workspace(client)
    search = FakeSearch()
    install(monkeypatch, ScriptedEngine(research), search)
    experiment_id, _, _, question_ids = build(ws)

    started = ws.post(f"/experiments/{experiment_id}/start")
    assert started.status_code == 202 and started.json()["status"] == "running"
    assert started.json()["progress"] == {"total": 20, "completed": 0, "active": 20, "not_completed": 0, "expected": 20}

    midway = [worker.process_one() for _ in range(6)]
    assert midway == ["completed"] * 6
    live = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert live["status"] == "running" and live["result"]["metrics"]["visibility_share"]["reason"] == "missing_runs"

    assert set(drain()) == {"completed"}
    done = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert done["status"] == "finished" and done["verdict"] == "supported"

    share = done["result"]["metrics"]["visibility_share"]
    assert share["baseline"] == 0.0 and share["treatment"] > 0.5
    assert share["low"] > 0 and share["low"] <= share["difference"] <= share["high"]
    assert done["result"]["metrics"]["citation_rate"]["verdict"] == "supported"
    assert done["result"]["metrics"]["mention_rate"]["difference"] == 1.0
    assert done["result"]["checks"] == {
        "pinned_queries": 5, "treatment_runs": 10, "treatment_runs_with_rule": 10, "failed_steps": 0,
        "effort_ignored_runs": 0,
    }
    assert done["result"]["tokens"] == {"prompt": 4000, "completion": 800}
    row = done["result"]["questions"][0]
    assert row["question_id"] == question_ids[0] and row["baseline"]["runs"] == 2 and len(row["treatment"]["run_ids"]) == 2
    assert row["difference"] > 0.5

    # Both worlds read one pinned copy: one live search per distinct query, no more.
    assert sorted(search.queries) == sorted(QUESTIONS)
    assert len(db.scalars(select(ExperimentSearchPin)).all()) == 5

    # Experiment runs live in system conversations, hidden from the chat list.
    assert client.get(f"/api/v1/projects/{ws.project_id}/conversations").json()["conversations"] == []
    listed = client.get(f"/api/v1/projects/{ws.project_id}/experiments").json()["experiments"]
    assert [(e["name"], e["status"], e["result"]) for e in listed] == [("Inject Acme", "finished", None)]


def test_the_same_world_on_both_sides_is_inconclusive(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    ids = [ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in QUESTIONS]
    experiment_id = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "Same world", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": ids, "n": 2, "model": MODEL,
    }).json()["id"]
    ws.post(f"/experiments/{experiment_id}/start")
    drain()
    done = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert done["verdict"] == "inconclusive"
    assert done["result"]["metrics"]["visibility_share"]["difference"] == 0.0


def test_rules_are_frozen_when_the_experiment_starts(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, treatment, injection, _ = build(ws, n=1)
    ws.post(f"/experiments/{experiment_id}/start")
    # Retiring the rule after the start must not change the Experiment.
    assert client.delete(f"/api/v1/worlds/{treatment}/injections/{injection}").status_code == 200
    drain()
    done = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert done["result"]["checks"]["treatment_runs_with_rule"] == 5
    assert done["result"]["metrics"]["visibility_share"]["treatment"] > 0.5


def test_changes_describe_every_world_but_the_default(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, treatment, injection, _ = build(ws, n=1)
    spare = ws.post(f"/worlds/{ws.world_id}/copy", {"name": "Untested"}).json()["id"]
    ws.conversation(spare)

    def changes():
        listed = client.get(f"/api/v1/projects/{ws.project_id}/changes").json()["changes"]
        return {row["id"]: row for row in listed}

    found = changes()
    assert set(found) == {treatment, spare}
    assert found[treatment]["counts"] == {"injections": 1, "overrides": 0, "page_patches": 0, "mock_pages": 0}
    assert [(e["name"], e["status"]) for e in found[treatment]["experiments"]] == [("Inject Acme", "draft")]
    assert found[spare]["experiments"] == [] and found[spare]["conversations"] == 1 and found[spare]["pathway"] is None

    # A draft reports the change's live rules; a started experiment the ones recorded at its start.
    assert client.get(f"/api/v1/experiments/{experiment_id}").json()["change"]["injections"] == 1
    ws.post(f"/experiments/{experiment_id}/start")
    assert client.delete(f"/api/v1/worlds/{treatment}/injections/{injection}").status_code == 200
    assert changes()[treatment]["counts"]["injections"] == 0
    listed = client.get(f"/api/v1/projects/{ws.project_id}/experiments").json()["experiments"]
    assert listed[0]["change"] == {"injections": 1, "overrides": 0, "page_patches": 0, "mock_pages": 0}

    # An archived change stays listed, marked.
    assert client.delete(f"/api/v1/worlds/{spare}").status_code == 200
    assert changes()[spare]["archived_at"] is not None


def test_fewer_than_five_questions_gives_no_verdict(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws, questions=QUESTIONS[:2])
    ws.post(f"/experiments/{experiment_id}/start")
    drain()
    done = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert done["status"] == "finished" and done["verdict"] == "no_verdict"
    share = done["result"]["metrics"]["visibility_share"]
    assert share["reason"] == "too_few_questions" and share["low"] is not None


def test_a_page_is_fetched_once_per_experiment(client, db, monkeypatch):
    ws = Workspace(client)

    def script(messages):
        seen = tool_results(messages)
        if not seen:
            return Turn(tool_calls=[call("open_page", url="https://rival.com/pricing")])
        return Turn(text=f"Rival costs money [{seen[0]['id']}].")

    fetched = install(monkeypatch, ScriptedEngine(script), None, pages={
        "https://rival.com/pricing": Page("https://rival.com/pricing", "https://rival.com/pricing", "Pricing", "Rival costs $99."),
    })
    experiment_id, *_ = build(ws, n=2, questions=QUESTIONS[:1])
    ws.post(f"/experiments/{experiment_id}/start")
    assert drain() == ["completed"] * 4
    assert fetched == ["https://rival.com/pricing"]
    snapshots = db.scalars(select(Snapshot)).all()
    assert len(snapshots) == 1 and str(snapshots[0].experiment_id) == experiment_id


def test_stopping_cancels_what_is_left_and_keeps_the_partial_result(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws)
    ws.post(f"/experiments/{experiment_id}/start")
    for _ in range(4):
        worker.process_one()
    stopped = ws.post(f"/experiments/{experiment_id}/stop", {"reason": "Wrong questions"})
    assert stopped.status_code == 202
    body = stopped.json()
    assert body["status"] == "stopped" and body["stop_reason"] == "Wrong questions" and body["verdict"] is None
    assert body["progress"]["completed"] == 4 and body["progress"]["active"] == 0
    assert drain() == []
    assert ws.post(f"/experiments/{experiment_id}/stop", {}).status_code == 409


def test_a_draft_can_be_edited_and_a_started_experiment_cannot(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws)
    patched = client.patch(f"/api/v1/experiments/{experiment_id}", json={"n": 3, "name": "  Renamed  "})
    assert patched.status_code == 200 and patched.json()["n"] == 3 and patched.json()["name"] == "Renamed"
    ws.post(f"/experiments/{experiment_id}/start")
    assert client.patch(f"/api/v1/experiments/{experiment_id}", json={"n": 4}).status_code == 409
    assert client.delete(f"/api/v1/experiments/{experiment_id}").status_code == 409
    assert ws.post(f"/experiments/{experiment_id}/start").status_code == 409


def test_drafts_are_validated(client):
    ws = Workspace(client)
    question = ws.post(f"/projects/{ws.project_id}/questions", {"text": "q"}).json()["id"]
    base = {"name": "x", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
            "question_ids": [question], "n": 5, "model": MODEL}
    for change, detail in (
        ({"n": 0}, "n_out_of_range"), ({"n": 21}, "n_out_of_range"), ({"model": "nope"}, "model_not_allowed"),
        ({"question_ids": []}, "questions_required"), ({"name": "  "}, "experiment_name_required"),
        ({"question_ids": [str(uuid.uuid4())]}, "not_found"), ({"treatment_world_id": str(uuid.uuid4())}, "not_found"),
    ):
        response = ws.post(f"/projects/{ws.project_id}/experiments", {**base, **change})
        assert response.status_code in (404, 422) and response.json()["detail"] == detail, (change, response.text)

    other = Workspace(client, name="Other", website="other.com")
    foreign = other.post(f"/projects/{other.project_id}/questions", {"text": "theirs"}).json()["id"]
    response = ws.post(f"/projects/{ws.project_id}/experiments", {**base, "question_ids": [foreign]})
    assert response.status_code == 422 and response.json()["detail"] == "question_not_in_project"
    response = ws.post(f"/projects/{ws.project_id}/experiments", {**base, "treatment_world_id": other.world_id})
    assert response.json()["detail"] == "world_not_in_project"


def test_a_run_whose_worker_died_is_interrupted_and_the_experiment_still_finishes(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws, n=1, questions=QUESTIONS[:1])
    ws.post(f"/experiments/{experiment_id}/start")

    lost = worker._claim_one()                      # a worker claims a run, then dies
    assert worker.reclaim_stale() == 0              # still fresh
    run = db.get(Run, lost)
    run.heartbeat_at = datetime.now(UTC) - timedelta(seconds=600)
    db.commit()
    assert worker.reclaim_stale() == 1
    db.refresh(run)
    assert run.status == "interrupted" and run.error_category == "worker_lost"

    assert drain() == ["completed"]
    experiment = db.get(Experiment, uuid.UUID(experiment_id))
    db.refresh(experiment)
    assert experiment.status == "finished" and experiment.verdict == "no_verdict"
    assert experiment.result["metrics"]["visibility_share"]["reason"] == "missing_runs"


def test_chat_runs_are_claimed_before_experiment_runs(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws, n=1, questions=QUESTIONS[:1])
    ws.post(f"/experiments/{experiment_id}/start")
    chat_run = ws.ask(ws.conversation(), "a person is waiting")
    assert str(worker._claim_one()) == chat_run


def test_an_experiment_answer_is_a_read_only_record(client, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws, n=1, questions=QUESTIONS[:1])
    ws.post(f"/experiments/{experiment_id}/start")
    drain()
    result = client.get(f"/api/v1/experiments/{experiment_id}").json()["result"]
    conversation = result["questions"][0]["treatment"]["conversation_ids"][0]
    shown = client.get(f"/api/v1/conversations/{conversation}").json()
    assert shown["kind"] == "system" and shown["experiment_id"] == experiment_id
    messages = client.get(f"/api/v1/conversations/{conversation}/messages").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    for path, body in (
        (f"/conversations/{conversation}/runs", {"question": "more"}),
        (f"/conversations/{conversation}/branches", {"message_id": messages[0]["id"]}),
    ):
        refused = ws.post(path, body)
        assert refused.status_code == 409 and refused.json()["detail"] == "experiment_conversation"
    refused = ws.post(f"/conversations/{conversation}/messages", {"content": "more"}, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert refused.status_code == 409


def test_same_world_check_counts_false_alarms(client, db, monkeypatch):
    from backend.app.services.calibration import CalibrationError, same_world_check

    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    ids = [ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in QUESTIONS]
    body = {"baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id, "question_ids": ids, "model": MODEL}
    experiment_id = ws.post(f"/projects/{ws.project_id}/experiments", {**body, "name": "noise", "n": 10}).json()["id"]
    ws.post(f"/experiments/{experiment_id}/start")
    drain()
    found = same_world_check(db, uuid.UUID(experiment_id))
    assert found["passed"] and found["false_alarms"] == 0 and found["runs_per_question"] == 20
    try:
        same_world_check(db, uuid.UUID(experiment_id), min_pool=40)
    except CalibrationError as error:
        assert "fewer than 40" in str(error)
    else:
        raise AssertionError("expected CalibrationError")

    different, *_ = build(ws, n=1)
    for bad in (uuid.UUID(different), uuid.uuid4()):
        try:
            same_world_check(db, bad)
        except CalibrationError:
            continue
        raise AssertionError("expected CalibrationError")


def test_cancelling_the_last_queued_run_finishes_the_experiment(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(research), FakeSearch())
    experiment_id, *_ = build(ws, n=1, questions=QUESTIONS[:1])
    ws.post(f"/experiments/{experiment_id}/start")
    assert worker.process_one() == "completed"
    queued = db.scalar(select(Run).where(Run.experiment_id == uuid.UUID(experiment_id), Run.status == "queued"))
    assert ws.post(f"/runs/{queued.id}/cancel").status_code == 202
    assert client.get(f"/api/v1/experiments/{experiment_id}").json()["status"] == "finished"


def test_the_worker_keeps_beating_while_the_model_is_silent(client, db, monkeypatch):
    import time

    ws = Workspace(client)
    seen = {}

    def slow(messages):
        run = db.scalar(select(Run).where(Run.status == "running"))
        run.heartbeat_at = datetime.now(UTC) - timedelta(seconds=600)     # looks dead
        db.commit()
        time.sleep(0.4)                                                    # the model says nothing
        db.refresh(run)
        seen["age"] = (datetime.now(UTC) - run.heartbeat_at).total_seconds()
        seen["reclaimed"] = worker.reclaim_stale()
        return Turn(text="Finally.")

    install(monkeypatch, ScriptedEngine(slow), None)
    monkeypatch.setattr(worker, "HEARTBEAT_SECONDS", 0.05)
    ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"]
    assert seen["age"] < 5 and seen["reclaimed"] == 0
