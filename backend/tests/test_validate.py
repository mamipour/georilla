"""Validate: shipped changes, checkpoints graded from stored Observations, and read-only share links."""
import random
import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from backend.app.config import settings
from backend.app.main import app
from backend.app.models import (
    Conversation,
    Experiment,
    Message,
    Outcome,
    Project,
    Run,
    ShareLink,
    ShippedChange,
)
from backend.app.services import observe as observe_service
from backend.app.services import validate
from backend.app.services.accounts import create_user
from backend.tests.helpers import MODEL, Workspace

CHATGPT, CLAUDE = "chatgpt:openai-api", "claude:anthropic-api"
TODAY = datetime.now(UTC).date()
PAGE = "https://acme.com/guides/rattle"


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def questions(ws, count=5) -> list[str]:
    out = []
    for index in range(count):
        made = ws.post(f"/projects/{ws.project_id}/questions", {"text": f"Why do widgets rattle, part {index}?"})
        assert made.status_code == 201, made.text
        out.append(made.json()["id"])
    return out


def supported(db, ws, question_ids, *, finished=-40, metrics=("visibility_share",), target_pages=(), name="Rattle guide") -> str:
    """A finished Experiment whose result found `metrics` supported, as the worker would have left it."""
    made = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": name, "hypothesis": "A guide gets cited.", "baseline_world_id": ws.world_id,
        "treatment_world_id": ws.world_id, "question_ids": question_ids, "n": 5, "model": MODEL,
        "target_pages": list(target_pages),
    })
    assert made.status_code == 201, made.text
    row = db.get(Experiment, uuid.UUID(made.json()["id"]))
    row.status, row.verdict = "finished", "supported" if "visibility_share" in metrics else "inconclusive"
    row.started_at = row.finished_at = datetime.combine(day(finished), time(12), tzinfo=UTC)
    row.result = {
        "metrics": {
            metric: {
                "baseline": 0.05, "treatment": 0.35, "difference": 0.30, "low": 0.12, "high": 0.48,
                "verdict": "supported" if metric in metrics else "inconclusive", "reason": "",
            }
            for metric in ("visibility_share", "citation_rate", "mention_rate")
        },
        "questions": [
            {"question_id": q, "text": "Why do widgets rattle?", "difference": 0.3,
             "baseline": {"runs": 5, "run_ids": ["r"], "conversation_ids": ["c"], "values": [0.0], "visibility_share": 0.05,
                          "citation_rate": 0.2, "mention_rate": 0.0},
             "treatment": {"runs": 5, "run_ids": ["r"], "conversation_ids": ["c"], "values": [0.3], "visibility_share": 0.35,
                           "citation_rate": 0.8, "mention_rate": 0.2}}
            for q in question_ids
        ],
        "runs": {"total": 50, "completed": 50, "active": 0, "not_completed": 0, "expected": 50},
        "tokens": {"prompt": 123456, "completion": 7890}, "cost": 4.2,
        "checks": {"pinned_queries": 3},
    }
    db.commit()
    return str(row.id)


def answer(db, ws, question_id, target, on: date, share: float, *, status="completed", forced=False, registry=None, text_=None):
    """One live answer made on a given day, stored as the Observe runner would have."""
    conversation = Conversation(id=uuid.uuid4(), project_id=uuid.UUID(ws.project_id), world_id=uuid.UUID(ws.world_id), kind="system", model=MODEL, title="o")
    db.add(conversation)
    run = Run(
        id=uuid.uuid4(), conversation_id=conversation.id, status=status, mode="native", engine_target=target,
        question_id=uuid.UUID(question_id), config={"force_search": forced},
        metrics={"visibility_share": share, "cited": share > 0, "mentioned": False, "forced_search": forced} if status == "completed" else None,
        citation_registry=registry, created_at=datetime.combine(on, time(9), tzinfo=UTC),
    )
    db.add(run)
    if text_ is not None:
        db.flush()      # the run first: messages and runs point at each other
        db.add(Message(conversation_id=conversation.id, ordinal=2, role="assistant", content=text_, run_id=run.id))
    return run


def observe_days(db, ws, question_ids, target, first: int, last: int, share: float, k=3, **kwargs):
    """k answers per Question on every day from `first` to `last` (offsets from today, inclusive).
    A share above zero gets a little noise, the same on every run of the tests, so an interval has
    something to be drawn from."""
    rng = random.Random(f"{target}:{first}:{last}:{share}")
    for offset in range(first, last + 1):
        for question_id in question_ids:
            for _ in range(k):
                answer(db, ws, question_id, target, day(offset), share + rng.uniform(-0.05, 0.05) if share else 0.0, **kwargs)
    db.commit()


def ship(ws, experiment_id, applied: int, url=PAGE, note=""):
    return ws.post(f"/experiments/{experiment_id}/shipped-changes", {"url": url, "applied_on": day(applied).isoformat(), "note": note})


def outcomes(ws):
    return ws.client.get(f"/api/v1/projects/{ws.project_id}/outcomes").json()


def grade(ws) -> int:
    done = ws.post(f"/projects/{ws.project_id}/outcomes/grade")
    assert done.status_code == 200, done.text
    return done.json()["graded"]


def cell(row, target, days):
    return next(c for c in row["cells"][target] if c["days"] == days)


# ── The gate: one shipped change graded at seven days beside its prediction ───

def test_a_shipped_change_is_graded_at_seven_days_beside_the_prediction(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    # ChatGPT almost never cited the project in the two weeks before the change, and often did after.
    observe_days(db, ws, asked, CHATGPT, -22, -9, 0.0)
    observe_days(db, ws, asked, CHATGPT, -8, 0, 0.4)

    before = ws.client.get(f"/api/v1/experiments/{experiment_id}/tracking", params={"applied_on": day(-8).isoformat()}).json()
    [coverage] = [t["coverage"] for t in before["targets"]]
    assert (coverage["runs"], coverage["days"], coverage["questions_short"], coverage["enough"]) == (5 * 14 * 3, 14, 0, True)
    assert before["first_checkpoint_on"] == day(-1).isoformat()

    recorded = ship(ws, experiment_id, -8, note="Published the guide")
    assert recorded.status_code == 201 and recorded.json()["url"] == PAGE

    listed = outcomes(ws)
    [row] = listed["experiments"]
    assert row["shipped_change"]["applied_on"] == day(-8).isoformat() and row["reference_date"] == day(-8).isoformat()
    assert row["prediction"]["visibility_share"]["difference"] == 0.30 and row["supported_metrics"] == ["visibility_share"]
    assert [c["state"] for c in row["cells"][CHATGPT]] == ["due", "waiting", "waiting"] and listed["due"] == 1
    assert cell(row, CHATGPT, 14)["days_left"] == 6 and cell(row, CHATGPT, 28)["days_left"] == 20

    assert grade(ws) == 1 and grade(ws) == 0          # graded once; asking again writes nothing
    listed = outcomes(ws)
    seven = cell(listed["experiments"][0], CHATGPT, 7)
    assert (seven["state"], seven["grade"], seven["direction"], seven["metric"], seven["predicted"]) == ("graded", "verified", "up", "visibility_share", True)
    assert seven["before_rate"] == 0 and 0.35 < seven["after_rate"] < 0.45 and seven["low"] > 0
    assert (seven["before_runs"], seven["after_runs"]) == (210, 105) and listed["due"] == 0
    assert seven["detail"]["before"] == {"start": day(-22).isoformat(), "end": day(-8).isoformat(), "days": 14}
    assert seven["detail"]["after"] == {"start": day(-8).isoformat(), "end": day(-1).isoformat(), "days": 7}
    assert seven["detail"]["interval"] == "days" and len(seven["detail"]["questions"]) == 5

    # The hit rate waits for the 28-day checkpoint.
    [rate] = listed["hit_rate"]
    assert (rate["key"], rate["verified"], rate["judged"], rate["waiting"]) == (CHATGPT, 0, 0, 1)

    shown = ws.client.get(f"/api/v1/experiments/{experiment_id}/outcome").json()
    [engine] = shown["targets"]
    assert engine["predicted"] is True and engine["checkpoints"][0]["grade"] == "verified"
    assert [point["date"] for point in engine["trend"]] == [day(o).isoformat() for o in range(-22, 1)]
    assert engine["trend"][0]["visibility_share"] == 0 and engine["trend"][-1]["visibility_share"] > 0.3
    assert shown["ledger"][0]["note"] == "Published the guide" and shown["earlier_grades"] == []
    assert shown["schedule"]["enabled"] is False and shown["schedule"]["runs_per_day"] == 0     # no engine is configured here

    home = ws.client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert home["outcomes"] == {"tracked": 1, "awaiting": 1}
    assert "schedule_off_while_tracking" in [w["kind"] for w in home["waiting"]]


def test_a_move_with_no_shipped_change_is_unattributed_and_recording_one_starts_again(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked, finished=-8)
    observe_days(db, ws, asked, CLAUDE, -22, -9, 0.0)
    observe_days(db, ws, asked, CLAUDE, -8, 0, 0.5)

    home = ws.client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert {"kind": "record_shipped_change", "experiment_id": experiment_id, "name": "Rattle guide"} in home["waiting"]

    # Nothing is on record, so the checkpoints count from the day the Experiment finished.
    assert grade(ws) == 1
    [row] = outcomes(ws)["experiments"]
    assert row["shipped_change"] is None and row["track"] == "completion"
    assert cell(row, CLAUDE, 7)["grade"] == "resolved_unattributed"

    # A change dated three days later moves the reference date: its 7-day checkpoint is not due yet.
    assert ship(ws, experiment_id, -5).status_code == 201
    [row] = outcomes(ws)["experiments"]
    assert row["track"].startswith("shipped:") and cell(row, CLAUDE, 7) == {"days": 7, "due_on": day(2).isoformat(), "state": "waiting", "days_left": 2}
    assert grade(ws) == 0
    shown = ws.client.get(f"/api/v1/experiments/{experiment_id}/outcome").json()
    [earlier] = shown["earlier_grades"]
    assert (earlier["grade"], earlier["attributed"], earlier["days"]) == ("resolved_unattributed", False, 7)

    # Taking the record back returns to the first track, whose grade is still there.
    assert ws.post(f"/experiments/{experiment_id}/shipped-changes/withdraw", {"note": "Rolled back"}).status_code == 201
    [row] = outcomes(ws)["experiments"]
    assert row["shipped_change"] is None and cell(row, CLAUDE, 7)["grade"] == "resolved_unattributed"
    assert [r.kind for r in validate.ledger(db, uuid.UUID(experiment_id))] == ["shipped", "withdrawn"]
    assert ws.post(f"/experiments/{experiment_id}/shipped-changes/withdraw", {}).json()["detail"] == "no_shipped_change"


def test_a_metric_that_did_not_move_is_unchanged_and_a_fall_is_recorded_as_one(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    flat, fell = supported(db, ws, asked[:5], name="Flat"), supported(db, ws, asked[:5], name="Fell")
    observe_days(db, ws, asked, CHATGPT, -22, -9, 0.3)
    observe_days(db, ws, asked, CHATGPT, -8, 0, 0.3)
    observe_days(db, ws, asked, CLAUDE, -22, -9, 0.5)
    observe_days(db, ws, asked, CLAUDE, -8, 0, 0.0)
    for experiment_id in (flat, fell):
        assert ship(ws, experiment_id, -8).status_code == 201
    assert grade(ws) == 4
    for row in outcomes(ws)["experiments"]:
        assert (cell(row, CHATGPT, 7)["grade"], cell(row, CHATGPT, 7)["direction"]) == ("unchanged", "flat")
        assert (cell(row, CLAUDE, 7)["grade"], cell(row, CLAUDE, 7)["direction"]) == ("unchanged", "down")
        assert cell(row, CLAUDE, 7)["high"] < 0


def test_too_few_answers_or_days_is_unobservable_not_guessed(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    # ChatGPT: plenty after the change, but only two days of answers before it.
    observe_days(db, ws, asked, CHATGPT, -10, -9, 0.0)
    observe_days(db, ws, asked, CHATGPT, -8, 0, 0.4)
    # Claude: one Question was never asked before the change.
    observe_days(db, ws, asked[:4], CLAUDE, -22, -9, 0.0)
    observe_days(db, ws, asked, CLAUDE, -8, 0, 0.4)

    checked = ws.client.get(f"/api/v1/experiments/{experiment_id}/tracking", params={"applied_on": day(-8).isoformat()}).json()
    by_key = {t["key"]: t["coverage"] for t in checked["targets"]}
    assert (by_key[CHATGPT]["days"], by_key[CHATGPT]["enough"]) == (2, False)
    assert (by_key[CLAUDE]["questions_short"], by_key[CLAUDE]["enough"]) == (1, False)

    assert ship(ws, experiment_id, -8).status_code == 201
    assert grade(ws) == 2
    [row] = outcomes(ws)["experiments"]
    assert (cell(row, CHATGPT, 7)["grade"], cell(row, CHATGPT, 7)["reason"]) == ("unobservable", "too_few_days")
    assert (cell(row, CLAUDE, 7)["grade"], cell(row, CLAUDE, 7)["reason"]) == ("unobservable", "too_few_answers")
    assert cell(row, CHATGPT, 7)["low"] is None and cell(row, CHATGPT, 7)["direction"] is None
    # The rates that could be read are still shown; only the judgement is withheld.
    assert cell(row, CHATGPT, 7)["after_rate"] > 0.3

    # An engine with no answer at all in either window.
    empty = Workspace(client, name="Empty", website="empty.com")
    unasked = questions(empty)
    lonely = supported(db, empty, unasked)
    answer(db, empty, unasked[0], CHATGPT, day(-3), 0.0, status="failed")
    db.commit()
    assert ship(empty, lonely, -8).status_code == 201 and grade(empty) == 1
    [row] = outcomes(empty)["experiments"]
    assert (cell(row, CHATGPT, 7)["reason"], cell(row, CHATGPT, 7)["before_rate"]) == ("no_answers", None)


def test_a_checkpoint_is_not_graded_early_and_waits_for_answers_still_coming(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    observe_days(db, ws, asked, CHATGPT, -22, -9, 0.0)
    observe_days(db, ws, asked, CHATGPT, -8, 0, 0.4)
    assert ship(ws, experiment_id, -8).status_code == 201
    project = db.get(Project, uuid.UUID(ws.project_id))
    due = validate.due_at(day(-8), 7)

    assert validate.grade_project(db, project, due - timedelta(minutes=1)) == 0     # a minute before the day comes
    # One answer queued on the last day of the window has not come back.
    answer(db, ws, asked[0], CHATGPT, day(-2), 0.0, status="queued")
    db.commit()
    assert validate.grade_project(db, project, due + timedelta(hours=1)) == 0
    [row] = validate._overview(db, project, due + timedelta(hours=1))["experiments"]
    assert cell(row, CHATGPT, 7)["state"] == "settling"
    # After the grace period it is graded without it, so a stuck queue cannot hold a grade for ever.
    later = due + timedelta(hours=settings.validate_grace_hours, minutes=1)
    [row] = validate._overview(db, project, later)["experiments"]
    assert cell(row, CHATGPT, 7)["state"] == "due"
    assert validate.grade_project(db, project, later) == 1
    db.commit()
    assert db.scalar(select(Outcome.grade)) == "verified"


def test_the_worker_grades_due_checkpoints_and_all_three_follow_with_time(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked, finished=-60)
    observe_days(db, ws, asked, CHATGPT, -44, -31, 0.0)
    observe_days(db, ws, asked, CHATGPT, -30, 0, 0.4)
    assert ship(ws, experiment_id, -30).status_code == 201
    assert validate.grade_due() == 3 and validate.grade_due() == 0
    listed = outcomes(ws)
    assert [c["grade"] for c in listed["experiments"][0]["cells"][CHATGPT]] == ["verified"] * 3
    [rate] = listed["hit_rate"]
    assert (rate["verified"], rate["judged"], rate["unobservable"], rate["waiting"]) == (1, 1, 0, 0)
    home = ws.client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert home["outcomes"] == {"tracked": 1, "awaiting": 0}


def test_the_hit_rate_does_not_wait_for_an_engine_an_experiment_was_never_followed_on():
    change = {"url": PAGE, "applied_on": day(-3).isoformat()}
    waiting = [{"days": days, "state": "waiting"} for days in validate.CHECKPOINTS]
    rows = [
        # Followed on ChatGPT only. Claude is listed because the other Experiment was followed on it.
        {"shipped_change": change, "supported_metrics": ["visibility_share"], "cells": {CHATGPT: waiting}},
        {"shipped_change": change, "supported_metrics": ["visibility_share"], "cells": {CHATGPT: waiting, CLAUDE: waiting}},
    ]
    by_engine = {rate["key"]: rate["waiting"] for rate in validate.hit_rate(rows, [CHATGPT, CLAUDE])}
    assert by_engine == {CHATGPT: 2, CLAUDE: 1}


def test_the_hit_rate_counts_only_metrics_the_experiment_found_supported(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    # ChatGPT started citing the project 44 days ago and has held that level since.
    observe_days(db, ws, asked, CHATGPT, -58, -45, 0.0)
    observe_days(db, ws, asked, CHATGPT, -44, 0, 0.4)
    hit = supported(db, ws, asked, name="Hit", finished=-60)
    miss = supported(db, ws, asked, name="Miss", finished=-60)
    # Supported on citation rate only: ChatGPT is graded on visibility share, which it did not predict.
    other = supported(db, ws, asked, name="Other metric", finished=-60, metrics=("citation_rate",))
    unrecorded = supported(db, ws, asked, name="Nothing shipped", finished=-44)
    assert ship(ws, hit, -44).status_code == 201 and ship(ws, other, -44).status_code == 201
    assert ship(ws, miss, -29, url="https://acme.com/other").status_code == 201      # shipped once the level was already high
    assert grade(ws) == 12                                                           # four Experiments, three checkpoints each

    listed = outcomes(ws)
    last = {row["name"]: cell(row, CHATGPT, 28) for row in listed["experiments"]}
    assert (last["Hit"]["grade"], last["Hit"]["predicted"]) == ("verified", True)
    assert (last["Miss"]["grade"], last["Miss"]["predicted"]) == ("unchanged", True)
    assert (last["Other metric"]["grade"], last["Other metric"]["predicted"]) == ("verified", False)
    assert last["Nothing shipped"]["grade"] == "resolved_unattributed"
    # Two count: "Other metric" predicted nothing ChatGPT is graded on, and "Nothing shipped" has no change on record.
    [rate] = listed["hit_rate"]
    assert (rate["verified"], rate["judged"], rate["unobservable"], rate["waiting"]) == (1, 2, 0, 0)
    assert db.scalar(select(Outcome.track).where(Outcome.experiment_id == uuid.UUID(unrecorded)).limit(1)) == "completion"


def test_answers_under_the_other_search_setting_are_not_pooled(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    # Before the change the engine chose whether to search; after it, every answer was made to.
    observe_days(db, ws, asked, CHATGPT, -22, -9, 0.0)
    observe_days(db, ws, asked, CHATGPT, -8, 0, 0.4, forced=True)
    assert ship(ws, experiment_id, -8).status_code == 201
    assert grade(ws) == 1
    [row] = outcomes(ws)["experiments"]
    seven = cell(row, CHATGPT, 7)
    # The project observes without forcing, so only the earlier answers count and there is nothing to compare.
    assert (seven["grade"], seven["reason"], seven["after_runs"]) == ("unobservable", "too_few_answers", 0)
    assert seven["detail"]["other_setting_runs"] == 5 * 9 * 3


def test_live_answers_are_narrowed_to_the_experiments_target_pages(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked, target_pages=[PAGE + "/"])
    registry = [{"id": 1, "url": "https://acme.com/pricing", "title": "Pricing"}, {"id": 2, "url": PAGE, "title": "Guide"}]
    # Every answer cites the project's domain. Only after the change does it cite the page the Experiment was about.
    for offset in range(-22, 1):
        for question_id in asked:
            for _ in range(3):
                cites = "[1]" if offset < -8 else "[2]"
                answer(db, ws, question_id, CHATGPT, day(offset), 0.8, registry=registry, text_=f"Widgets rattle when loose {cites}. Tighten them.")
    db.commit()
    assert ship(ws, experiment_id, -8).status_code == 201 and grade(ws) == 1
    [row] = outcomes(ws)["experiments"]
    seven = cell(row, CHATGPT, 7)
    # Over the whole domain nothing moved (0.8 throughout); over the target page it went from none to all.
    assert (seven["grade"], seven["before_rate"], seven["after_rate"]) == ("verified", 0.0, 1.0)
    assert seven["detail"]["target_pages"] == [PAGE + "/"]


# ── The record ────────────────────────────────────────────────────────────────

def test_shipped_changes_and_grades_are_append_only(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    observe_days(db, ws, asked, CHATGPT, -22, 0, 0.2)
    assert ship(ws, experiment_id, -8).status_code == 201 and grade(ws) == 1

    assert ship(ws, experiment_id, -8).json()["detail"] == "shipped_change_unchanged"
    corrected = ship(ws, experiment_id, -9, note="It went out a day earlier")
    assert corrected.status_code == 201
    rows = validate.ledger(db, uuid.UUID(experiment_id))
    assert [(r.kind, r.applied_on) for r in rows] == [("shipped", day(-8)), ("shipped", day(-9))]
    assert validate.in_force(rows).id == rows[1].id

    # The database itself refuses to rewrite the record.
    for statement in (
        "UPDATE shipped_changes SET url = 'https://elsewhere.example'", "DELETE FROM shipped_changes",
        "UPDATE outcomes SET grade = 'verified'", "DELETE FROM outcomes",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(statement))
        db.rollback()
    assert db.scalar(select(ShippedChange.url).order_by(ShippedChange.created_at).limit(1)) == PAGE

    assert ship(ws, experiment_id, 3).json()["detail"] == "date_in_future"
    assert ship(ws, experiment_id, -400).json()["detail"] == "date_too_old"
    assert ship(ws, experiment_id, -8, url="ftp://acme.com/x").json()["detail"] == "url_invalid"
    assert ship(ws, experiment_id, -8, url="acme.com/x").json()["detail"] == "url_invalid"


def test_only_a_supported_finished_experiment_is_tracked(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    draft = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "Draft", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": asked, "n": 5, "model": MODEL,
    }).json()["id"]
    inconclusive = supported(db, ws, asked, metrics=(), name="Inconclusive")
    for experiment_id in (draft, inconclusive):
        assert ship(ws, experiment_id, -8).json()["detail"] == "experiment_not_supported"
        assert ws.client.get(f"/api/v1/experiments/{experiment_id}/outcome").json()["detail"] == "experiment_not_supported"
    listed = outcomes(ws)
    assert listed["experiments"] == [] and listed["hit_rate"] == [] and listed["due"] == 0
    assert grade(ws) == 0


def test_the_schedule_asks_the_questions_being_validated_first(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    others = questions(ws, 3)
    made = ws.post(f"/projects/{ws.project_id}/questions", {"text": "The one being validated"})
    watched = made.json()["id"]
    experiment_id = supported(db, ws, [watched], finished=-3)
    assert experiment_id and others
    client.patch(f"/api/v1/projects/{ws.project_id}", json={
        "engine_targets": [CHATGPT], "observe_k": 2, "daily_run_cap": 2, "schedule_enabled": True,
    })
    # Four Questions want eight runs and the limit allows two: both go to the tracked Question, created last.
    assert observe_service.run_due_schedules() == 2
    queued = db.scalars(select(Run.question_id).where(Run.mode == "native", Run.status == "queued")).all()
    assert {str(q) for q in queued} == {watched}
    schedule = outcomes(ws)["schedule"]
    assert schedule["runs_per_day"] == 2        # one tracked Question, one engine, two runs
    assert schedule["project_runs_per_day"] == 8        # what switching the schedule on asks for: all four Questions


# ── Share links ───────────────────────────────────────────────────────────────

def _keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_a_share_link_opens_one_result_read_only_without_an_account(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    observe_days(db, ws, asked, CHATGPT, -22, 0, 0.2)
    assert ship(ws, experiment_id, -8).status_code == 201 and grade(ws) == 1

    made = ws.post(f"/projects/{ws.project_id}/share-links", {"kind": "experiment", "experiment_id": experiment_id})
    assert made.status_code == 201, made.text
    token = made.json()["token"]
    assert len(token) >= 40 and made.json()["state"] == "active" and made.json()["experiment_name"] == "Rattle guide"
    stored = db.scalar(select(ShareLink))
    assert token not in (stored.token_hash, str(stored.id)) and len(stored.token_hash) == 64     # only a digest is kept
    assert stored.expires_at - stored.created_at == timedelta(days=settings.share_link_default_days)
    listed = ws.client.get(f"/api/v1/projects/{ws.project_id}/share-links").json()["links"]
    assert "token" not in listed[0] and listed[0]["opened_count"] == 0

    with TestClient(app) as anyone:                 # no cookie, no CSRF token
        opened = anyone.get("/api/v1/shared", headers={"X-Share-Token": token})
        assert opened.status_code == 200, opened.text
        assert opened.headers["cache-control"] == "no-store" and "noindex" in opened.headers["x-robots-tag"]
        body = opened.json()
        assert body["kind"] == "experiment" and body["project"] == "Acme"
        shown = body["experiment"]
        assert shown["name"] == "Rattle guide" and shown["verdict"] == "supported"
        assert shown["metrics"]["visibility_share"]["difference"] == 0.30 and len(shown["questions"]) == 5
        assert shown["questions"][0]["treatment"] == {"runs": 5, "visibility_share": 0.35, "citation_rate": 0.8, "mention_rate": 0.2}
        # Nothing that identifies a row, and nothing about what it cost.
        leaked = {k for k in _keys(body) if k.endswith("_id") or k.endswith("_ids") or k in ("id", "cost", "tokens", "checks", "values")}
        assert leaked == set(), leaked
        assert experiment_id not in opened.text and ws.project_id not in opened.text

        # The token opens that one result and nothing else.
        assert anyone.get(f"/api/v1/experiments/{experiment_id}").status_code == 401
        assert anyone.get(f"/api/v1/projects/{ws.project_id}/outcomes").status_code == 401
        assert anyone.get("/api/v1/shared").status_code == 404
        assert anyone.get("/api/v1/shared", headers={"X-Share-Token": token[:-1] + "x"}).json()["detail"] == "link_not_found"

        whole = ws.post(f"/projects/{ws.project_id}/share-links", {"kind": "outcomes", "days": 7}).json()
        summary = anyone.get("/api/v1/shared", headers={"X-Share-Token": whole["token"]}).json()
        assert summary["kind"] == "outcomes" and summary["outcomes"]["experiments"][0]["name"] == "Rattle guide"
        first = summary["outcomes"]["experiments"][0]
        assert first["shipped_change"] == {"url": PAGE, "applied_on": day(-8).isoformat()}
        assert first["cells"][CHATGPT][0]["grade"] == "unchanged" and "detail" not in first["cells"][CHATGPT][0]
        assert {k for k in _keys(summary) if k.endswith("_id") or k in ("id", "detail")} == set()
        # The small trend beside the grades: the live rate per day, and nothing that names a run.
        points = first["trend"][CHATGPT]
        assert len(points) >= 14 and all(set(point) == {"date", "runs", "value"} for point in points)
        assert first["trend_start"] == day(-22).isoformat() and points[0]["date"] == day(-22).isoformat()
        # A reader with no account is told when the answers behind the page are scripted.
        assert summary["fixture"] is settings.fixture_mode and body["fixture"] is settings.fixture_mode

        # Revoked: gone at once. Expired: says so.
        revoked = client.delete(f"/api/v1/share-links/{whole['id']}")
        assert revoked.status_code == 200 and revoked.json()["state"] == "revoked"
        assert anyone.get("/api/v1/shared", headers={"X-Share-Token": whole["token"]}).status_code == 404
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
        expired = anyone.get("/api/v1/shared", headers={"X-Share-Token": token})
        assert expired.status_code == 410 and expired.json()["detail"] == "link_expired"

    links = {link["kind"]: link for link in ws.client.get(f"/api/v1/projects/{ws.project_id}/share-links").json()["links"]}
    assert (links["experiment"]["state"], links["experiment"]["opened_count"]) == ("expired", 1)
    assert (links["outcomes"]["state"], links["outcomes"]["opened_count"]) == ("revoked", 1)


def test_share_links_are_validated_and_belong_to_their_owner(client, db):
    ws = Workspace(client)
    asked = questions(ws)
    experiment_id = supported(db, ws, asked)
    draft = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "Draft", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": asked, "n": 5, "model": MODEL,
    }).json()["id"]
    link = f"/projects/{ws.project_id}/share-links"
    assert ws.post(link, {"kind": "experiment"}).json()["detail"] == "experiment_required"
    assert ws.post(link, {"kind": "experiment", "experiment_id": draft}).json()["detail"] == "experiment_not_finished"
    assert ws.post(link, {"kind": "everything"}).json()["detail"] == "share_kind_unknown"
    assert ws.post(link, {"kind": "outcomes", "days": 0}).json()["detail"] == "share_days_out_of_range"
    assert ws.post(link, {"kind": "outcomes", "days": 366}).json()["detail"] == "share_days_out_of_range"
    elsewhere = Workspace(client, name="Elsewhere", website="elsewhere.com")
    assert elsewhere.post(f"/projects/{elsewhere.project_id}/share-links", {"kind": "experiment", "experiment_id": experiment_id}).json()["detail"] == "experiment_not_in_project"
    made = ws.post(link, {"kind": "outcomes"}).json()

    create_user(db, "mallory", "mallory-password-1")
    db.commit()
    with TestClient(app) as other:
        other.headers["X-CSRF-Token"] = other.post("/api/v1/auth/login", json={"username": "mallory", "password": "mallory-password-1"}).json()["csrf_token"]
        assert other.get(f"/api/v1/projects/{ws.project_id}/share-links").status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/share-links", json={"kind": "outcomes"}).status_code == 403
        assert other.delete(f"/api/v1/share-links/{made['id']}").status_code == 403
        assert other.get(f"/api/v1/projects/{ws.project_id}/outcomes").status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/outcomes/grade").status_code == 403
        assert other.get(f"/api/v1/experiments/{experiment_id}/outcome").status_code == 403
        assert other.get(f"/api/v1/experiments/{experiment_id}/tracking").status_code == 403
        assert other.post(f"/api/v1/experiments/{experiment_id}/shipped-changes", json={"url": PAGE, "applied_on": day(-1).isoformat()}).status_code == 403
        assert other.post(f"/api/v1/experiments/{experiment_id}/shipped-changes/withdraw", json={}).status_code == 403
    assert db.scalar(select(ShareLink.revoked_at)) is None and validate.ledger(db, uuid.UUID(experiment_id)) == []


# ── Invented data for demos and the browser test ──────────────────────────────

def test_the_demo_seed_refuses_a_real_database_and_grades_as_scripted(client, db, monkeypatch):
    from backend.app.devtools import seed_validate

    real = settings.database_url
    monkeypatch.setattr(settings, "database_url", real.rsplit("/", 1)[0] + "/georilla")
    with pytest.raises(SystemExit, match="refusing"):
        seed_validate.seed("tester")
    monkeypatch.setattr(settings, "database_url", real)
    assert db.scalar(select(Project.id)) is None                    # nothing was written

    project_id = seed_validate.seed("tester")
    experiment_id = str(db.scalar(select(Experiment.id)))
    made = client.post(f"/api/v1/experiments/{experiment_id}/shipped-changes", json={
        "url": "https://fellfoot.example/guides/sizing", "applied_on": day(-seed_validate.ROSE_FROM).isoformat(),
    })
    assert made.status_code == 201, made.text
    assert client.post(f"/api/v1/projects/{project_id}/outcomes/grade").json() == {"graded": 2}
    [row] = client.get(f"/api/v1/projects/{project_id}/outcomes").json()["experiments"]
    assert cell(row, seed_validate.ROSE, 7)["grade"] == "verified"
    assert cell(row, seed_validate.FLAT, 7)["grade"] == "unchanged"
    with pytest.raises(SystemExit, match="already there"):
        seed_validate.seed("tester")
