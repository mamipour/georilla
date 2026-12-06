import json
import pathlib
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters.engine import EngineError, Turn
from backend.app.config import settings
from backend.app.main import app
from backend.app.models import (
    Project,
    Run,
    RunMention,
    RunQuery,
    RunRawOutput,
    SourceObservation,
)
from backend.app.observe import mentions as mention_rules
from backend.app.observe import targets
from backend.app.observe.extract import EXTRACTOR_VERSION, Extracted, Source
from backend.app.observe.runner import Brand, checked_mentions, measure, rank_mentions
from backend.app.services import observe as observe_service
from backend.app.services.accounts import create_user
from backend.tests.helpers import MODEL, ScriptedEngine, Workspace, drain, install

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
CHATGPT = "chatgpt:openai-api"
ALL = [CHATGPT, "claude:anthropic-api", "perplexity:perplexity-api"]


class Canned:
    def __init__(self, body=None, error=None):
        self.body, self.error, self.questions, self.forced = body, error, [], []

    def ask(self, question, *, force_search=False):
        self.questions.append(question)
        self.forced.append(force_search)
        if self.error:
            raise self.error
        return self.body


def recorded(name):
    return json.loads((FIXTURES / name).read_text())


def question(ws, text="How do I make a sourdough starter from scratch?"):
    return ws.post(f"/projects/{ws.project_id}/questions", {"text": text}).json()["id"]


def test_an_observation_stores_the_raw_body_and_everything_derived_from_it(client, db, monkeypatch):
    ws = Workspace(client, name="King Arthur Baking", website="kingarthurbaking.com")
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"aliases": ["King Arthur"]})
    rival = ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Starter Co", "aliases": ["starter"], "domains": ["example-rival.com"]})
    assert rival.status_code == 201
    body = recorded("openai_searched.json")
    adapter = Canned(body)
    monkeypatch.setattr(targets, "override", lambda key: adapter if key == CHATGPT else None)
    qid = question(ws)

    queued = ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 1})
    assert queued.status_code == 202 and queued.json() == {"queued": 1, "targets": [CHATGPT], "k": 1, "questions": 1}
    assert drain() == ["completed"]
    assert adapter.questions == ["How do I make a sourdough starter from scratch?"]

    run = db.scalar(select(Run).where(Run.mode == "native"))
    assert run.engine_target == CHATGPT and str(run.question_id) == qid
    stored = db.scalar(select(RunRawOutput).where(RunRawOutput.run_id == run.id))
    assert stored.raw == body and stored.target == CHATGPT and stored.extractor_version == EXTRACTOR_VERSION
    assert db.scalars(select(RunQuery.query).where(RunQuery.run_id == run.id)).all() == [
        "King Arthur baking sourdough starter recipe day 1 113 grams feeding mold"
    ]
    observations = db.scalars(select(SourceObservation).where(SourceObservation.run_id == run.id)).all()
    assert len(observations) >= 20
    cited = [o for o in observations if o.cited]
    assert len(cited) == 3 and all(o.domain_class == "own" and o.citation_number for o in cited)
    assert all(o.retrieved_by for o in observations if not o.cited)

    metrics = run.metrics
    assert metrics["cited"] is True and metrics["visibility_share"] == 1.0 and metrics["searched"] is True
    # The recorded answer cites the brand's pages three times and never writes its name.
    assert metrics["mentioned"] is False and metrics["mention_position"] is None
    assert metrics["competitor_mentioned"] is True and metrics["competitor_cited"] is False
    assert metrics["engine_target"] == CHATGPT and metrics["extractor"] == EXTRACTOR_VERSION
    mentions = db.scalars(select(RunMention).where(RunMention.run_id == run.id).order_by(RunMention.position)).all()
    assert [(m.kind, m.name, m.position) for m in mentions] == [("competitor", "Starter Co", 1)]
    assert run.usage == {"prompt_tokens": 10719, "completion_tokens": 984}

    # The run reads like any other in the trace and the conversation.
    shown = client.get(f"/api/v1/runs/{run.id}").json()
    assert shown["engine_target"] == CHATGPT and shown["mode"] == "native" and len(shown["sources"]) >= 20
    kinds = [e["type"] for e in client.get(f"/api/v1/runs/{run.id}/trace").json()["events"]]
    assert kinds == ["run.started", "search.started", "search.completed", "answer.delta", "run.completed"]
    answer = client.get(f"/api/v1/conversations/{run.conversation_id}/messages").json()["messages"][-1]["content"]
    assert "utm_source" not in answer and f"[{cited[0].citation_number}]" in answer
    assert client.get(f"/api/v1/conversations/{run.conversation_id}").json()["kind"] == "system"


def test_an_engine_that_does_not_search_is_recorded_as_such(client, db, monkeypatch):
    ws = Workspace(client)
    monkeypatch.setattr(targets, "override", lambda key: Canned(recorded("openai_no_search.json")) if key == CHATGPT else None)
    qid = question(ws)
    ws.post(f"/questions/{qid}/observe", {"k": 2})
    assert drain() == ["completed", "completed"]
    detail = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert detail["runs"] == 2 and detail["searched_rate"] == 0.0 and detail["citation_rate"] == 0.0
    assert detail["queries"] == [] and detail["sources"] == [] and detail["verified_live"] is True
    assert detail["exposes"]["queries"] is True


def test_a_provider_failure_fails_the_run_and_stores_nothing_invented(client, db, monkeypatch):
    ws = Workspace(client)
    monkeypatch.setattr(targets, "override", lambda key: Canned(error=EngineError("provider_auth", "401")) if key == CHATGPT else None)
    qid = question(ws)
    ws.post(f"/questions/{qid}/observe", {"k": 1})
    assert drain() == ["failed"]
    run = db.scalar(select(Run).where(Run.mode == "native"))
    assert run.error_category == "provider_auth" and db.scalar(select(RunRawOutput)) is None
    detail = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert detail["runs"] == 0 and detail["not_completed"] == 1 and detail["mention_rate"] is None

    monkeypatch.setattr(targets, "override", lambda key: Canned({"unexpected": True}) if key == CHATGPT else None)
    ws.post(f"/questions/{qid}/observe", {"k": 1})
    assert drain() == ["failed"]
    unreadable = db.scalar(select(Run).where(Run.error_category == "unreadable_response"))
    assert db.scalar(select(RunRawOutput).where(RunRawOutput.run_id == unreadable.id)).raw == {"unexpected": True}


def test_a_batch_runs_every_target_and_reports_rates_openness_and_calibration(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Example Reviews", "domains": ["reviews.example.org"]})
    first, second = question(ws, "best crm for startups"), question(ws, "crm with email sync")
    targets_listed = client.get("/api/v1/engine-targets").json()["targets"]
    assert [t["key"] for t in targets_listed] == ALL and all(t["configured"] for t in targets_listed)
    assert [t["verified_live"] for t in targets_listed] == [True, True, False]     # Perplexity has not been seen live
    # Perplexity states its own cost; the other two need a price per model, and none is set here.
    assert [t["priced"] for t in targets_listed] == [False, False, True]
    with monkeypatch.context() as priced:
        priced.setattr(settings, "model_prices", {targets_listed[0]["model"]: {"input": 1.0, "output": 2.0}})
        assert [t["priced"] for t in client.get("/api/v1/engine-targets").json()["targets"]] == [True, False, True]

    queued = ws.post(f"/projects/{ws.project_id}/observe", {"k": 2}).json()
    assert queued == {"queued": 12, "targets": ALL, "k": 2, "questions": 2}
    assert set(drain()) == {"completed"}

    stats = client.get(f"/api/v1/projects/{ws.project_id}/question-stats").json()["stats"]
    assert set(stats) == {first, second}
    overall = stats[first]
    assert overall["runs"] == 6 and overall["mention_rate"] == 0.0 and overall["citation_rate"] == 0.0
    assert overall["searched_rate"] == 1.0 and overall["openness"] == 0.0      # the competitor is cited in every answer
    assert set(overall["targets"]) == set(ALL) and overall["targets"][CHATGPT]["runs"] == 2

    detail = client.get(f"/api/v1/questions/{first}/observations").json()
    assert detail["simulated_runs"] == 0 and [t["target"] for t in detail["targets"]] == sorted(ALL)
    chatgpt = next(t for t in detail["targets"] if t["target"] == CHATGPT)
    assert chatgpt["queries"] == [{"query": "best crm for startups", "runs": 2}]
    assert next(s for s in chatgpt["sources"] if s["domain_class"] == "competitor") == {
        "url": "https://reviews.example.org/roundup", "title": "Example Reviews", "domain_class": "competitor",
        "retrieved_runs": 2, "cited_runs": 2,
    }
    assert [s["cited_runs"] for s in chatgpt["sources"]] == [2, 2, 0]
    assert chatgpt["calibration_overlap"] is None and len(chatgpt["run_list"]) == 2

    # A simulated baseline for the same question makes the overlap measurable.
    experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "baseline", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": [first], "n": 1, "model": MODEL,
    }).json()["id"]
    ws.post(f"/experiments/{experiment}/start")
    drain()
    detail = client.get(f"/api/v1/questions/{first}/observations").json()
    assert detail["simulated_runs"] == 1
    assert all(t["calibration_overlap"] == 1.0 for t in detail["targets"])


def test_the_daily_cap_refuses_a_manual_batch_and_trims_a_scheduled_one(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    for text in ("one question", "another question"):
        question(ws, text)
    patched = client.patch(f"/api/v1/projects/{ws.project_id}", json={
        "engine_targets": [CHATGPT], "observe_k": 3, "daily_run_cap": 4,
    }).json()
    assert patched["engine_targets"] == [CHATGPT] and patched["observe_k"] == 3 and patched["schedule_enabled"] is False

    refused = ws.post(f"/projects/{ws.project_id}/observe", {})
    assert refused.status_code == 409 and refused.json()["detail"] == "daily_run_cap_reached"
    assert observe_service.run_due_schedules() == 0            # the schedule is off by default

    client.patch(f"/api/v1/projects/{ws.project_id}", json={"schedule_enabled": True})
    assert observe_service.run_due_schedules() == 4            # 6 wanted, cut at the cap
    project = db.get(Project, uuid.UUID(ws.project_id))
    db.refresh(project)
    assert project.next_observation_at > datetime.now(UTC) + timedelta(hours=23)
    assert observe_service.run_due_schedules() == 0            # not due again today
    assert len(drain()) == 4

    project.next_observation_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert observe_service.run_due_schedules() == 0            # due, but the cap is used up
    off = client.patch(f"/api/v1/projects/{ws.project_id}", json={"schedule_enabled": False}).json()
    assert off["next_observation_at"] is None


def test_targets_and_settings_are_validated(client):
    ws = Workspace(client)
    qid = question(ws)
    listed = client.get("/api/v1/engine-targets").json()["targets"]
    assert [t["configured"] for t in listed] == [False, False, False]
    for body, status, detail in (
        ({"targets": ["nope:nope"]}, 422, "engine_target_unknown"),
        ({"targets": [CHATGPT]}, 422, "engine_target_not_configured"),
        ({}, 409, "no_engine_target_configured"),
    ):
        response = ws.post(f"/questions/{qid}/observe", body)
        assert response.status_code == status and response.json()["detail"] == detail, body
    for patch, detail in (
        ({"engine_targets": ["nope:nope"]}, "engine_target_unknown"), ({"observe_k": 0}, "k_out_of_range"),
        ({"observe_k": 21}, "k_out_of_range"), ({"daily_run_cap": -1}, "daily_run_cap_out_of_range"),
    ):
        assert client.patch(f"/api/v1/projects/{ws.project_id}", json=patch).json()["detail"] == detail


def test_competitors_can_be_added_edited_and_removed(client):
    ws = Workspace(client)
    made = ws.post(f"/projects/{ws.project_id}/competitors", {"name": " Rival  Inc ", "aliases": ["Rival", ""], "domains": ["rival.com"]}).json()
    assert made["name"] == "Rival Inc" and made["aliases"] == ["Rival"]
    assert ws.post(f"/projects/{ws.project_id}/competitors", {"name": "  "}).status_code == 422
    edited = client.patch(f"/api/v1/competitors/{made['id']}", json={"domains": ["rival.com", "rival.io"]}).json()
    assert edited["domains"] == ["rival.com", "rival.io"] and edited["name"] == "Rival Inc"
    assert client.delete(f"/api/v1/competitors/{made['id']}").status_code == 200
    assert client.get(f"/api/v1/projects/{ws.project_id}/competitors").json()["competitors"] == []


def test_mentions_are_ranked_by_where_each_brand_first_appears():
    brands = [
        Brand("brand", "Acme", ["Acme", "Acme CRM"], ["acme.com"]),
        Brand("competitor", "Rival", ["Rival"], ["rival.com"]),
        Brand("competitor", "Ghost", ["Ghost"], []),
    ]
    ranked = rank_mentions("Many teams pick Rival first. Acme CRM is a newer option; rivalry aside, both work.", brands)
    assert [(b.name, position) for b, position in ranked] == [("Rival", 1), ("Acme", 2)]


def test_forced_and_free_observations_are_never_pooled(client, db, monkeypatch):
    ws = Workspace(client, name="King Arthur Baking", website="kingarthurbaking.com")
    free, searched = Canned(recorded("openai_no_search.json")), Canned(recorded("openai_searched.json"))
    holder = {"adapter": free}
    monkeypatch.setattr(targets, "override", lambda key: holder["adapter"] if key == CHATGPT else None)
    qid = question(ws)

    # Left alone, the engine answers from memory.
    assert ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 2}).status_code == 202
    assert drain() == ["completed"] * 2 and free.forced == [False, False]
    before = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert before["search_forced"] is False and before["runs"] == 2 and before["searched_rate"] == 0.0
    assert before["other_mode_runs"] == 0

    # The project now makes every observation search; the adapter is told so.
    patched = client.patch(f"/api/v1/projects/{ws.project_id}", json={"observe_force_search": True})
    assert patched.status_code == 200 and patched.json()["observe_force_search"] is True
    holder["adapter"] = searched
    assert ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 1}).status_code == 202
    assert drain() == ["completed"] and searched.forced == [True]
    run = db.scalar(select(Run).where(Run.mode == "native").order_by(Run.created_at.desc()))
    assert run.metrics["forced_search"] is True and run.config["force_search"] is True

    # Figures cover the forced run only; the two free runs are counted, not mixed in.
    after = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert after["search_forced"] is True and after["runs"] == 1 and after["other_mode_runs"] == 2
    assert after["searched_rate"] == 1.0 and after["citation_rate"] == 1.0
    stats = client.get(f"/api/v1/projects/{ws.project_id}/question-stats").json()["stats"][qid]
    assert stats["runs"] == 1 and stats["citation_rate"] == 1.0

    # A second Question, asked only before the switch, is not called "never observed".
    earlier = question(ws, "Why is my sourdough bread dense?")
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"observe_force_search": False})
    holder["adapter"] = free
    assert ws.post(f"/questions/{earlier}/observe", {"targets": [CHATGPT], "k": 1}).status_code == 202
    assert drain() == ["completed"]
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"observe_force_search": True})
    listed = client.get(f"/api/v1/projects/{ws.project_id}/question-stats").json()["stats"]
    assert listed[earlier]["runs"] == 0 and listed[earlier]["other_mode_runs"] == 1 and listed[qid]["other_mode_runs"] == 2
    home = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert home["questions"]["observed"] == 1 and home["questions"]["observed_other_setting_only"] == 1
    kinds = {w["kind"]: w.get("count") for w in home["waiting"]}
    assert "observe_questions" not in kinds and kinds["observe_again"] == 1
    assert client.get(f"/api/v1/projects/{ws.project_id}/sources").json()["other_mode_runs"] == 3

    # Switching back shows the free runs again.
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"observe_force_search": False})
    back = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert back["runs"] == 2 and back["other_mode_runs"] == 1 and back["searched_rate"] == 0.0


def test_an_engine_that_cannot_be_forced_is_never_recorded_as_forced(client, db, monkeypatch):
    ws = Workspace(client)
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"observe_force_search": True})
    monkeypatch.setattr(settings, "fixture_mode", True)
    qid = question(ws, "best crm for startups")
    assert ws.post(f"/questions/{qid}/observe", {"targets": ["perplexity:perplexity-api"], "k": 1}).status_code == 202
    assert drain() == ["completed"]
    run = db.scalar(select(Run).where(Run.mode == "native"))
    assert run.metrics["forced_search"] is False and run.config["force_search"] is False
    row = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert row["can_force_search"] is False and row["search_forced"] is False and row["runs"] == 1


def test_no_match_figure_when_the_engine_cited_nothing(client, monkeypatch):
    ws = Workspace(client, name="King Arthur Baking", website="kingarthurbaking.com")
    monkeypatch.setattr(targets, "override", lambda key: Canned(recorded("openai_no_search.json")) if key == CHATGPT else None)
    qid = question(ws)
    ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 1})
    assert drain() == ["completed"]
    row = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert row["calibration_overlap"] is None and row["calibration_missing"] == "no_simulated_runs"

    # With a simulated baseline on record, the missing figure is explained by the engine citing nothing.
    monkeypatch.setattr(settings, "fixture_mode", True)
    experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "baseline", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": [qid], "n": 1, "model": MODEL,
    }).json()["id"]
    ws.post(f"/experiments/{experiment}/start")
    drain()
    detail = client.get(f"/api/v1/questions/{qid}/observations").json()
    assert detail["simulated_runs"] == 1
    assert detail["targets"][0]["calibration_overlap"] is None
    assert detail["targets"][0]["calibration_missing"] == "nothing_cited"


def test_sources_home_and_experiment_calibration_add_up_the_observations(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    empty = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert empty["questions"] == {
        "tracked": 0, "observed": 0, "observed_other_setting_only": 0, "open_ground": None, "competitors": 0,
        "candidates": 0,
    }
    assert [w["kind"] for w in empty["waiting"]] == ["add_questions"]
    assert client.get(f"/api/v1/projects/{ws.project_id}/sources").json()["domains"] == []

    first, second = question(ws, "best crm for startups"), question(ws, "crm with email sync")
    waiting = [w["kind"] for w in client.get(f"/api/v1/projects/{ws.project_id}/home").json()["waiting"]]
    assert waiting == ["observe_questions", "add_competitors"]

    ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Example Reviews", "domains": ["reviews.example.org"]})
    assert ws.post(f"/questions/{first}/observe", {"k": 2}).status_code == 202
    assert set(drain()) == {"completed"}

    sources = client.get(f"/api/v1/projects/{ws.project_id}/sources").json()
    assert sources["runs"] == 6 and sources["days"] is None and sources["other_mode_runs"] == 0
    top = sources["domains"][0]
    assert top["cited_runs"] == 6 and top["retrieved_runs"] == 6 and top["pages"] == 1
    assert top["question_count"] == 1 and top["questions"] == [{"id": first, "text": "best crm for startups"}]
    rival = next(d for d in sources["domains"] if d["domain"] == "reviews.example.org")
    assert rival["domain_class"] == "competitor"
    assert sources["cited_domains_by_class"] == {"own": 0, "competitor": 1, "third_party": 1}
    uncited = [p for p in sources["pages"] if p["cited_runs"] == 0]
    assert uncited and all(p["question_count"] == 0 and p["retrieved_runs"] == 6 for p in uncited)
    assert client.get(f"/api/v1/projects/{ws.project_id}/sources?days=7").json()["runs"] == 6
    assert client.get(f"/api/v1/projects/{ws.project_id}/sources?days=3").status_code == 422

    home = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    # One of two Questions is observed, and a competitor is cited in every answer to it.
    assert home["questions"] == {
        "tracked": 2, "observed": 1, "observed_other_setting_only": 0, "open_ground": 0, "competitors": 1,
        "candidates": 1,        # the scripted Perplexity's second search, mined from its runs
    }
    assert home["observation"]["runs_today"] == 6 and home["observation"]["active_runs"] == 0
    assert home["observation"]["engines"] == ["ChatGPT", "Claude", "Perplexity"]
    assert [(w["kind"], w.get("count")) for w in home["waiting"]] == [("review_candidates", 0), ("observe_questions", 1)]
    assert home["waiting"][0]["searches"] == 1      # an engine's search is not counted as a proposed question

    experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "baseline", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": [first, second], "n": 1, "model": MODEL,
    }).json()["id"]
    draft = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert draft["experiments"] == {"draft": 1, "running": 0, "finished": 0}
    assert {"kind": "start_experiment", "experiment_id": experiment, "name": "baseline"} in draft["waiting"]
    before = client.get(f"/api/v1/experiments/{experiment}/calibration").json()
    assert before["overlap"] is None and {q["missing"] for q in before["questions"]} == {"no_baseline_runs"}

    ws.post(f"/experiments/{experiment}/start")
    drain()
    calibration = client.get(f"/api/v1/experiments/{experiment}/calibration").json()
    rows = {q["question_id"]: q for q in calibration["questions"]}
    assert rows[first]["overlap"] == 1.0 and rows[first]["live_runs"] == 6 and rows[first]["shared"]
    assert rows[first]["live_also_simulated"] == 1.0 and rows[first]["live_domains"] == rows[first]["simulated_domains"]
    assert calibration["live_also_simulated"] == 1.0
    assert rows[second]["overlap"] is None and rows[second]["missing"] == "not_observed"
    assert calibration["measured_questions"] == 1 and calibration["overlap"] == 1.0
    done = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert done["experiments"]["finished"] == 1
    assert [w for w in done["waiting"] if w["kind"] == "read_result"][0]["name"] == "baseline"


def test_another_users_project_views_are_refused(client, db):
    ws = Workspace(client)
    create_user(db, "other", "another long password")
    db.commit()
    with TestClient(app) as other:
        assert other.post("/api/v1/auth/login", json={"username": "other", "password": "another long password"}).status_code == 200
        for path in ("home", "sources"):
            assert other.get(f"/api/v1/projects/{ws.project_id}/{path}").status_code == 403


def test_changing_who_counts_re_measures_the_stored_observations(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    qid = question(ws, "best crm for startups")
    assert ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 2}).status_code == 202
    assert drain() == ["completed"] * 2

    # No competitor on record: open ground cannot be said either way.
    before = client.get(f"/api/v1/questions/{qid}/observations").json()
    assert before["has_competitors"] is False and before["targets"][0]["openness"] is None
    assert client.get(f"/api/v1/projects/{ws.project_id}/question-stats").json()["stats"][qid]["openness"] is None
    assert client.get(f"/api/v1/projects/{ws.project_id}/home").json()["questions"]["open_ground"] is None
    raw_before = [row.raw for row in db.scalars(select(RunRawOutput).order_by(RunRawOutput.run_id))]

    # A competitor that the stored answers cite: both runs now count against open ground.
    rival = ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Example Reviews", "domains": ["reviews.example.org"]}).json()
    after = client.get(f"/api/v1/questions/{qid}/observations").json()
    assert after["has_competitors"] is True and after["targets"][0]["openness"] == 0.0
    assert {s["domain_class"] for s in after["targets"][0]["sources"] if "reviews.example.org" in s["url"]} == {"competitor"}
    db.expire_all()
    runs = db.scalars(select(Run).where(Run.mode == "native")).all()
    assert all(r.metrics["competitor_cited"] and r.metrics["engine_target"] == CHATGPT for r in runs)
    assert all(r.metrics["forced_search"] is False and r.metrics["searched"] for r in runs)
    assert db.scalars(select(RunMention.name).where(RunMention.kind == "competitor")).all() == ["Example Reviews"] * 2
    assert client.get(f"/api/v1/projects/{ws.project_id}/home").json()["questions"]["open_ground"] == 0
    assert [row.raw for row in db.scalars(select(RunRawOutput).order_by(RunRawOutput.run_id))] == raw_before

    # Naming the cited site as one of your own domains turns those citations into yours.
    client.delete(f"/api/v1/competitors/{rival['id']}")
    patched = client.patch(f"/api/v1/projects/{ws.project_id}", json={"extra_domains": ["reviews.example.org"]})
    assert patched.status_code == 200
    mine = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert mine["citation_rate"] == 1.0 and mine["openness"] is None
    assert {s["domain_class"] for s in mine["sources"] if "reviews.example.org" in s["url"]} == {"own"}


def test_only_a_plain_word_with_nothing_else_pointing_at_the_brand_is_ambiguous():
    notion = Brand("brand", "Notion", ["Notion"], ["notion.so"])
    text = "The notion that one tool fits every team is wrong."
    assert mention_rules.ambiguous_name(notion, text, False) == "Notion"
    assert mention_rules.ambiguous_name(notion, text, True) is None                      # its site is cited
    assert mention_rules.ambiguous_name(notion, text + " See notion.so.", False) is None  # its domain is written out
    assert mention_rules.ambiguous_name(notion, "Nothing relevant here.", False) is None  # not found at all
    several = Brand("brand", "King Arthur Baking", ["King Arthur Baking", "King Arthur"], ["kingarthurbaking.com"])
    assert mention_rules.ambiguous_name(several, "King Arthur flour works well.", False) is None
    mixed = Brand("competitor", "Notion Labs", ["Notion Labs", "Notion"], [])
    assert mention_rules.ambiguous_name(mixed, "Notion Labs ships fast; the notion spread.", False) is None
    # Used as a proper noun mid-sentence, or written like no ordinary word: taken at face value.
    assert mention_rules.ambiguous_name(notion, "Teams often pick tools like Notion for this.", False) is None
    assert mention_rules.ambiguous_name(notion, "Good options include **Notion** and others.", False) is None
    for name in ("HubSpot", "Salesforce CRM", "3M"):
        distinct = Brand("competitor", name, [name], [])
        assert mention_rules.ambiguous_name(distinct, f"{name} is popular. Many use {name}.", False) is None
    # Only at the start of a sentence or list item, where any word is capitalised: still ambiguous.
    assert mention_rules.ambiguous_name(notion, "Notion is one option.\n- Notion: flexible", False) == "Notion"
    lower = Brand("brand", "stripe", ["stripe"], ["stripe.com"])
    assert mention_rules.ambiguous_name(lower, "Add a stripe of colour like stripe does.", False) == "stripe"


def test_an_answer_that_names_the_brand_only_to_say_it_was_not_found_is_told_apart():
    names = ["Acme Tales"]
    for text in (
        "I couldn't find anything about Acme Tales, so I can't tell you whether it's good.",
        'I couldn\'t find any reliable information about a product called "Acme Tales," so I can\'t say.',
        "Nothing on Acme Tales directly.",
        "I'm not familiar with Acme Tales.",
        "There is no information about Acme Tales online.",
        "Acme Tales does not appear to exist.",
        "I've never heard of Acme Tales.",
    ):
        assert mention_rules.said_not_found(text, names), text
    # The engine found the brand and missed something about it, or the negative is about something else.
    for text in (
        "I couldn't find substantial independent reviews validating Acme Tales's effectiveness.",
        "I couldn't find reviews of Acme Tales.",
        "I could not find pricing on the Acme Tales site.",
        "There is no better option than Acme Tales for this.",
        "Acme Tales does not require a photo.",
        "If you can't find a book you like, Acme Tales lets you make one.",
        "Acme Tales is a good option.",
    ):
        assert not mention_rules.said_not_found(text, names), text

    own = Brand("brand", "Acme Tales", names, ["acmetales.example"])
    unknown = Extracted(text="I couldn't find any product called Acme Tales. Try StoryCo instead.")
    metrics, _, _ = measure(unknown, [own])
    assert metrics["mentioned"] is True and metrics["not_found"] is True
    # An answer that cites the brand's own site has found it, whatever else it says.
    cited = Extracted(
        text="Acme Tales makes story books [1]. I couldn't find any information about Acme Tales pricing.",
        sources=[Source(number=1, url="https://acmetales.example/", cited=True)],
    )
    metrics, _, _ = measure(cited, [own])
    assert metrics["cited"] is True and metrics["not_found"] is False
    assert measure(Extracted(text="StoryCo is popular."), [own])[0]["not_found"] is False


def test_a_rejected_ambiguous_match_is_dropped_and_an_unchecked_one_is_flagged():
    brands = [Brand("brand", "Notion", ["Notion"], ["notion.so"]), Brand("competitor", "Linear", ["Linear"], ["linear.app"])]
    text = "Growth was linear, and the notion of a single tool is appealing."
    asked = []

    def judge(brand, matched, body):
        asked.append((brand.name, matched))
        return brand.name == "Notion"

    kept, checks = checked_mentions(text, brands, {}, judge, None)
    assert asked == [("Linear", "Linear"), ("Notion", "Notion")]
    assert [(b.name, position) for b, position in kept] == [("Notion", 1)]       # Linear was rejected, so Notion is first
    assert [c.as_dict() for c in checks] == [
        {"kind": "competitor", "name": "Linear", "matched": "Linear", "confirmed": False},
        {"kind": "brand", "name": "Notion", "matched": "Notion", "confirmed": True},
    ]
    # With no judge the matches count, but are recorded as unconfirmed.
    kept, checks = checked_mentions(text, brands, {}, None, None)
    assert [b.name for b, _ in kept] == ["Linear", "Notion"] and [c.confirmed for c in checks] == [None, None]
    # Earlier verdicts are reused without asking again.
    asked.clear()
    kept, checks = checked_mentions(text, brands, {}, judge, {"competitor:Linear": False, "brand:Notion": True})
    assert asked == [] and [b.name for b, _ in kept] == ["Notion"]


def test_the_model_judge_reads_yes_no_and_survives_a_failure():
    brand = Brand("brand", "Notion", ["Notion"], ["notion.so"])

    class Model:
        def __init__(self, reply):
            self.reply, self.calls = reply, []

        def complete(self, *, model, messages):
            self.calls.append((model, messages))
            if isinstance(self.reply, Exception):
                raise self.reply
            return Turn(text=self.reply)

    yes = Model("Yes.")
    assert mention_rules.model_judge(yes, "m")(brand, "Notion", "Notion is a workspace app.") is True
    model, messages = yes.calls[0]
    assert model == "m" and messages[0]["content"].startswith(mention_rules.CHECK_MARKER)
    assert "notion.so" in messages[1]["content"] and "Notion is a workspace app." in messages[1]["content"]
    assert mention_rules.model_judge(Model("no"), "m")(brand, "Notion", "t") is False
    assert mention_rules.model_judge(Model("It depends"), "m")(brand, "Notion", "t") is None
    assert mention_rules.model_judge(Model(EngineError("provider_error")), "m")(brand, "Notion", "t") is None
    spent: dict = {}
    counted = Model("yes")
    counted.complete = lambda *, model, messages: Turn(text="yes", usage={"prompt_tokens": 120, "completion_tokens": 1})
    judge = mention_rules.model_judge(counted, "m", spent)
    judge(brand, "Notion", "t"), judge(brand, "Notion", "t")
    assert spent == {"prompt_tokens": 240, "completion_tokens": 2}


def test_an_observation_asks_the_model_about_an_ambiguous_brand_name(client, db, monkeypatch):
    ws = Workspace(client, name="Starter", website="starter.example")
    body = recorded("openai_searched.json")
    monkeypatch.setattr(targets, "override", lambda key: Canned(body) if key == CHATGPT else None)
    engine = ScriptedEngine(lambda messages: Turn(text="unused"), patch_text="No")
    install(monkeypatch, engine, None)
    qid = question(ws)
    ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 1})
    assert drain() == ["completed"]

    # The answer is about sourdough starters, so "starter" is the ordinary word: not a mention.
    assert len(engine.complete_calls) == 1
    run = db.scalar(select(Run).where(Run.mode == "native"))
    assert run.metrics["mentioned"] is False
    assert run.metrics["mention_checks"] == [{"kind": "brand", "name": "Starter", "matched": "Starter", "confirmed": False}]
    assert run.metrics["mention_check_usage"] == {"prompt_tokens": 50, "completion_tokens": 10}
    assert db.scalars(select(RunMention)).all() == []
    row = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert row["mention_rate"] == 0.0 and row["unconfirmed_mentions"] == 0

    # Re-measuring after a settings change reuses the verdict and never calls the model.
    ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Someone Else", "domains": ["else.example"]})
    db.expire_all()
    assert len(engine.complete_calls) == 1
    assert db.scalar(select(Run).where(Run.mode == "native")).metrics["mention_checks"][0]["confirmed"] is False


def test_one_observation_can_be_read_in_full_with_its_raw_response(client, db, monkeypatch):
    ws = Workspace(client, name="King Arthur Baking", website="kingarthurbaking.com")
    ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Starter Co", "aliases": ["sourdough starter"], "domains": []})
    body = recorded("openai_searched.json")
    monkeypatch.setattr(targets, "override", lambda key: Canned(body) if key == CHATGPT else None)
    qid = question(ws)
    ws.post(f"/questions/{qid}/observe", {"targets": [CHATGPT], "k": 1})
    assert drain() == ["completed"]
    run = db.scalar(select(Run).where(Run.mode == "native"))

    seen = client.get(f"/api/v1/runs/{run.id}/observation").json()
    assert seen["target"] == CHATGPT and seen["label"].startswith("ChatGPT") and seen["forced_search"] is False
    assert seen["queries"] == ["King Arthur baking sourdough starter recipe day 1 113 grams feeding mold"]
    assert seen["mentions"] == [{"kind": "competitor", "name": "Starter Co", "position": 1, "names": ["Starter Co", "sourdough starter"]}]
    cited = [s for s in seen["sources"] if s["cited"]]
    assert len(cited) == 3 and seen["sources"][0]["cited"] and all(s["domain_class"] == "own" for s in cited)
    assert seen["has_raw"] is True and "raw" not in seen and seen["extractor_version"] == EXTRACTOR_VERSION
    assert client.get(f"/api/v1/runs/{run.id}/observation?raw=1").json()["raw"] == body

    # The detail page reports rates by day and both one-sided views of the simulator match.
    row = client.get(f"/api/v1/questions/{qid}/observations").json()["targets"][0]
    assert [(d["runs"], d["citation_rate"]) for d in row["trend"]] == [(1, 1.0)] and len(row["trend"][0]["date"]) == 10
    assert row["live_domains"] == 1 and row["live_also_simulated"] is None

    # A simulated run has no observation record; another person cannot read this one.
    monkeypatch.setattr(settings, "fixture_mode", True)
    simulated = ws.ask(ws.conversation(), "q")
    drain()
    assert client.get(f"/api/v1/runs/{simulated}/observation").status_code == 404
    create_user(db, "other", "another long password")
    db.commit()
    with TestClient(app) as other:
        other.post("/api/v1/auth/login", json={"username": "other", "password": "another long password"})
        assert other.get(f"/api/v1/runs/{run.id}/observation").status_code == 403


def test_an_engine_query_can_be_kept_as_a_question_once(client):
    ws = Workspace(client)
    made = ws.post(f"/projects/{ws.project_id}/questions", {"text": "  sourdough starter   day 1 feeding ", "origin": "mined"})
    assert made.status_code == 201 and made.json()["origin"] == "mined" and made.json()["text"] == "sourdough starter day 1 feeding"
    again = ws.post(f"/projects/{ws.project_id}/questions", {"text": "Sourdough starter day 1 feeding", "origin": "mined"})
    assert again.status_code == 409 and again.json()["detail"] == "question_exists"
    assert ws.post(f"/projects/{ws.project_id}/questions", {"text": "x", "origin": "generated"}).status_code == 422
