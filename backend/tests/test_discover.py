"""Discover: directness, duplicates, mining of engine searches, generation jobs and review."""
import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters import fixture
from backend.app.adapters.engine import EngineError, Turn
from backend.app.config import settings
from backend.app.discover import generate, mining
from backend.app.discover import jobs as discover_jobs
from backend.app.discover.directness import directness, names_any
from backend.app.discover.similar import QuestionIndex, normalise
from backend.app.main import app
from backend.app.models import Job, Need, Question, RunQuery
from backend.app.services.accounts import create_user
from backend.tests.helpers import MODEL, Workspace, drain

PERPLEXITY = "perplexity:perplexity-api"
ASKED = "How do I pick a crm for startups?"
FOLLOW_UP = "common mistakes to avoid with crm for startups"


def question(ws, text=ASKED):
    made = ws.post(f"/projects/{ws.project_id}/questions", {"text": text})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def candidates(ws, status="candidate"):
    return ws.client.get(f"/api/v1/projects/{ws.project_id}/candidates?status={status}").json()["candidates"]


def review(ws, ids, decision):
    return ws.post(f"/projects/{ws.project_id}/candidates/review", {"question_ids": ids, "decision": decision})


def overview(ws):
    return ws.client.get(f"/api/v1/projects/{ws.project_id}/discover").json()


def run_job(ws, kind):
    started = ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": kind})
    assert started.status_code == 202, started.text
    assert discover_jobs.process_one() is not None
    return overview(ws)["job"]


# ── Rules ─────────────────────────────────────────────────────────────────────

def test_directness_follows_the_brand_names_and_the_offering_terms():
    brand, terms = ["King Arthur Baking", "King Arthur", "kingarthurbaking.com"], ["bread flour", "baking mix"]
    assert directness("Is King Arthur bread flour worth it?", brand, terms) == "direct"
    assert directness("recipes on kingarthurbaking.com", brand, terms) == "direct"
    assert directness("Which bread flours have the most protein?", brand, terms) == "adjacent"
    assert directness("best baking mixes for pancakes", brand, terms) == "adjacent"
    assert directness("Why is my loaf dense?", brand, terms) == "indirect"
    # "arthur" inside another word is not the brand, and a term inside another word is not the term.
    assert directness("Who was MacArthur?", ["Arthur"], ["mix"]) == "indirect"
    assert directness("What is a remix?", ["Arthur"], ["mix"]) == "indirect"


def test_without_offering_terms_only_direct_can_be_told():
    assert directness("Is Acme any good?", ["Acme"], []) == "direct"
    assert directness("Why is my loaf dense?", ["Acme"], []) is None


def test_a_term_given_in_the_plural_matches_the_singular():
    assert names_any("which widget lasts longest", ["widgets"], plural=True)
    assert not names_any("which gadget lasts longest", ["widgets"], plural=True)


def test_the_same_question_is_recognised_in_other_spacing_case_and_punctuation(client, db):
    ws = Workspace(client)
    question(ws, "Best CRM for startups?")
    index = QuestionIndex(db, ws.project_id)
    assert normalise("  best crm   for STARTUPS ") == normalise("Best CRM for startups?")
    assert index.match("best crm for startups")[0] is not None
    assert index.match("startups: best CRM for")[0] is not None        # same words, so the embeddings agree
    assert index.match("how do I descale a kettle")[0] is None


# ── Mining ────────────────────────────────────────────────────────────────────

def test_engine_searches_become_candidates_once_and_a_rejection_sticks(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    asked = question(ws)
    assert ws.post(f"/questions/{asked}/observe", {"k": 1}).status_code == 202
    assert set(drain()) == {"completed"}

    found = candidates(ws)
    assert [(c["text"], c["origin"], c["status"]) for c in found] == [(FOLLOW_UP, "mined", "candidate")]
    mined = found[0]
    assert mined["parent"] == {"id": asked, "text": ASKED}
    assert mined["searched_in_runs"] == 1 and mined["searched_by"] == [PERPLEXITY]
    assert mined["directness"] is None            # no Offering terms yet
    # A search that repeats the Question is counted on the Question and proposes nothing.
    listed = client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]
    assert [(q["text"], q["searched_in_runs"]) for q in listed] == [(ASKED, 3)]
    assert db.scalar(select(RunQuery.id).where(RunQuery.question_id.is_(None))) is None
    assert overview(ws)["unmined_searches"] == 0 and overview(ws)["candidates_by_origin"] == {"mined": 1}

    # A candidate is not observed, and cannot be put in an Experiment, before it is accepted.
    assert ws.post(f"/questions/{mined['id']}/observe", {"k": 1}).json()["detail"] == "question_not_accepted"
    refused = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "x", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id,
        "question_ids": [mined["id"]], "n": 1, "model": MODEL,
    })
    assert refused.status_code == 422 and refused.json()["detail"] == "question_not_accepted"

    assert review(ws, [mined["id"]], "reject").json() == {"changed": 1, "decision": "reject"}
    assert candidates(ws) == [] and [c["text"] for c in candidates(ws, "rejected")] == [FOLLOW_UP]
    # The engines issue the same search again: nothing new is proposed.
    assert ws.post(f"/questions/{asked}/observe", {"k": 1}).status_code == 202
    drain()
    assert candidates(ws) == []
    assert candidates(ws, "rejected")[0]["searched_in_runs"] == 2

    assert review(ws, [mined["id"]], "reopen").json()["changed"] == 1
    assert review(ws, [mined["id"]], "accept").json()["changed"] == 1
    listed = client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]
    assert [(q["text"], q["origin"], q["status"]) for q in listed] == [(ASKED, "manual", "accepted"), (FOLLOW_UP, "mined", "accepted")]
    assert ws.post(f"/questions/{mined['id']}/observe", {"k": 1}).status_code == 202
    drain()
    # Review does nothing to a Question that is already accepted.
    assert review(ws, [mined["id"]], "reject").json()["changed"] == 0
    assert review(ws, [mined["id"]], "delete").status_code == 422


def test_mining_again_finds_nothing_and_backfills_searches_stored_before_it_existed(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    monkeypatch.setattr(mining, "mine_after_run", lambda project_id: None)     # as if observed before Discover existed
    ws = Workspace(client)
    asked = question(ws)
    ws.post(f"/questions/{asked}/observe", {"k": 2})
    drain()
    assert candidates(ws) == [] and overview(ws)["unmined_searches"] == 8

    assert ws.post(f"/projects/{ws.project_id}/discover/mine").json() == {"searches": 8, "candidates": 1}
    assert ws.post(f"/projects/{ws.project_id}/discover/mine").json() == {"searches": 0, "candidates": 0}
    assert [(c["text"], c["searched_in_runs"]) for c in candidates(ws)] == [(FOLLOW_UP, 2)]


def test_a_search_that_rewords_the_question_asked_is_not_a_new_question(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    reworded = ASKED.rstrip("?") + " right now"           # 0.89 like ASKED: under the duplicate bar, over the rewording bar
    monkeypatch.setattr(fixture, "follow_up", lambda question: reworded)
    ws = Workspace(client)
    asked = question(ws)
    ws.post(f"/questions/{asked}/observe", {"k": 1})
    drain()
    assert candidates(ws) == [] and overview(ws)["unmined_searches"] == 0

    # The lower bar is only for the Question a search was issued for. Issued for another Question,
    # the same search is something new the engine went looking for.
    other = question(ws, "Which widgets last longest outdoors?")
    ws.post(f"/questions/{other}/observe", {"k": 1})
    drain()
    assert [(c["text"], c["parent"]["id"]) for c in candidates(ws)] == [(reworded, other)]


def test_search_operators_and_quotes_are_not_part_of_what_was_searched_for():
    assert mining.searched_for('site:example.org  "crm for startups"  pricing') == "crm for startups pricing"
    assert mining.searched_for("crm -site:reddit.com filetype:pdf \u201cstartups\u201d") == "crm startups"
    assert mining.searched_for("website: how to build one") == "website: how to build one"      # a word, not an operator
    assert mining.searched_for(' site:example.org ') == ""


def test_a_search_with_an_operator_is_the_same_candidate_as_the_search_without_it(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    monkeypatch.setattr(fixture, "follow_up", lambda question: f'site:reviews.example.org "{FOLLOW_UP}"')
    ws = Workspace(client)
    asked = question(ws)
    ws.post(f"/questions/{asked}/observe", {"k": 1})
    drain()
    assert [c["text"] for c in candidates(ws)] == [FOLLOW_UP]
    # What the engine typed is kept as it was; only the candidate is proposed without the operator.
    assert db.scalar(select(RunQuery.query).where(RunQuery.query.like("site:%")).limit(1)).startswith("site:reviews.example.org")

    monkeypatch.setattr(fixture, "follow_up", lambda question: FOLLOW_UP)
    ws.post(f"/questions/{asked}/observe", {"k": 1})
    drain()
    assert [(c["text"], c["searched_in_runs"]) for c in candidates(ws)] == [(FOLLOW_UP, 2)]

    # A search that is nothing but an operator proposes nothing.
    monkeypatch.setattr(fixture, "follow_up", lambda question: "site:example.org")
    ws.post(f"/questions/{asked}/observe", {"k": 1})
    drain()
    assert [c["text"] for c in candidates(ws)] == [FOLLOW_UP] and overview(ws)["unmined_searches"] == 0


def test_questions_written_for_the_project_are_listed_before_engine_searches(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    ws.post(f"/questions/{question(ws)}/observe", {"k": 1})
    drain()
    db.add(Question(project_id=ws.project_id, text="Which crm suits a two-person shop?", origin="seeded", status="candidate"))
    db.commit()
    assert [(c["origin"], c["searched_in_runs"]) for c in candidates(ws)] == [("seeded", 0), ("mined", 1)]
    home = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    waiting = next(w for w in home["waiting"] if w["kind"] == "review_candidates")
    assert (waiting["count"], waiting["searches"]) == (1, 1) and home["questions"]["candidates"] == 2


def test_two_workers_mining_one_project_do_not_propose_the_same_candidate(client, db, monkeypatch):
    import threading

    from backend.app.db import SessionLocal, session_scope

    monkeypatch.setattr(settings, "fixture_mode", True)
    monkeypatch.setattr(mining, "mine_after_run", lambda project_id: None)
    ws = Workspace(client)
    ws.post(f"/questions/{question(ws)}/observe", {"k": 1})
    drain()

    first = SessionLocal()
    try:
        assert mining.mine_project(first, ws.project_id) == {"searches": 4, "candidates": 1}     # not committed yet
        found: list[dict] = []

        def second():
            with session_scope() as other:
                found.append(mining.mine_project(other, ws.project_id))

        worker = threading.Thread(target=second)
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive() and not found          # it waits for the first to finish
        first.commit()
        worker.join(timeout=10)
    finally:
        first.close()
    assert found == [{"searches": 0, "candidates": 0}]
    assert [c["text"] for c in candidates(ws)] == [FOLLOW_UP]


def test_keeping_a_search_that_is_already_a_candidate_accepts_it(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    asked = question(ws)
    ws.post(f"/questions/{asked}/observe", {"k": 1})
    drain()
    mined = candidates(ws)[0]

    kept = ws.post(f"/projects/{ws.project_id}/questions", {"text": FOLLOW_UP, "origin": "mined"})
    assert kept.status_code == 201 and kept.json()["id"] == mined["id"] and kept.json()["status"] == "accepted"
    assert candidates(ws) == []
    again = ws.post(f"/projects/{ws.project_id}/questions", {"text": FOLLOW_UP, "origin": "mined"})
    assert again.status_code == 409 and again.json()["detail"] == "question_exists"


def test_keeping_a_search_with_an_operator_keeps_the_candidate_mined_from_it(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    typed = f'site:reviews.example.org "{FOLLOW_UP}"'
    monkeypatch.setattr(fixture, "follow_up", lambda question: typed)
    ws = Workspace(client)
    ws.post(f"/questions/{question(ws)}/observe", {"k": 1})
    drain()
    mined = candidates(ws)[0]

    # The question page offers the search as the engine typed it; it is the candidate already waiting.
    kept = ws.post(f"/projects/{ws.project_id}/questions", {"text": typed, "origin": "mined"})
    assert kept.status_code == 201 and kept.json()["id"] == mined["id"] and kept.json()["text"] == FOLLOW_UP
    assert candidates(ws) == []
    nothing = ws.post(f"/projects/{ws.project_id}/questions", {"text": "site:example.org", "origin": "mined"})
    assert nothing.status_code == 422 and nothing.json()["detail"] == "question_text_required"
    # A question a person types is kept as typed.
    typed_by_hand = ws.post(f"/projects/{ws.project_id}/questions", {"text": 'What does "CRM" mean?'})
    assert typed_by_hand.json()["text"] == 'What does "CRM" mean?'


# ── Offerings ─────────────────────────────────────────────────────────────────

def test_offering_terms_and_brand_names_decide_directness_of_every_question(client):
    ws = Workspace(client)
    for text in ("Which widget lasts longest?", "How do I stop losing weekends to repairs?", "Is Acme any good?"):
        question(ws, text)

    def by_text():
        rows = client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]
        return {q["text"]: q["directness"] for q in rows}

    assert by_text() == {"Which widget lasts longest?": None, "How do I stop losing weekends to repairs?": None, "Is Acme any good?": "direct"}
    assert overview(ws)["has_offering_terms"] is False

    made = ws.post(f"/projects/{ws.project_id}/offerings", {"name": "  Workshop   widgets ", "terms": ["Widget", "widget", " "]})
    assert made.status_code == 201 and made.json()["name"] == "Workshop widgets" and made.json()["terms"] == ["widget"]
    offering = made.json()["id"]
    assert by_text() == {"Which widget lasts longest?": "adjacent", "How do I stop losing weekends to repairs?": "indirect", "Is Acme any good?": "direct"}
    assert overview(ws)["has_offering_terms"] is True and overview(ws)["offerings"] == 1

    assert client.patch(f"/api/v1/offerings/{offering}", json={"terms": ["repairs"]}).json()["terms"] == ["repairs"]
    assert by_text()["Which widget lasts longest?"] == "indirect" and by_text()["How do I stop losing weekends to repairs?"] == "adjacent"

    # A new alias makes a Question direct.
    client.patch(f"/api/v1/projects/{ws.project_id}", json={"aliases": ["widget"]})
    assert by_text()["Which widget lasts longest?"] == "direct"

    assert client.delete(f"/api/v1/offerings/{offering}").json()["deleted"] is True
    assert client.get(f"/api/v1/projects/{ws.project_id}/offerings").json()["offerings"] == []
    assert by_text()["How do I stop losing weekends to repairs?"] is None
    assert ws.post(f"/projects/{ws.project_id}/offerings", {"name": "  "}).status_code == 422
    assert client.patch(f"/api/v1/offerings/{offering}", json={"name": "x"}).status_code == 404


# ── Generation ────────────────────────────────────────────────────────────────

def test_generation_suggests_offerings_then_proposes_seeded_and_need_based_questions(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    before = overview(ws)
    assert before["model_calls"] == {"discover_offerings": 1, "discover_questions": 1} and before["job"] is None
    assert before["model_configured"] is True and before["model"] == MODEL

    job = run_job(ws, "discover_offerings")
    assert job["status"] == "done" and job["error"] is None
    assert job["result"]["offerings_created"] == 2 and job["result"]["model_calls"] == 1 and job["result"]["site_read"] is True
    assert job["result"]["usage"] == {"prompt_tokens": 1200, "completion_tokens": 300} and job["result"]["cost"] is None
    offerings = client.get(f"/api/v1/projects/{ws.project_id}/offerings").json()["offerings"]
    assert [(o["name"], o["terms"], o["origin"]) for o in offerings] == [
        ("Workshop widgets", ["widget"], "suggested"), ("Care plan", ["care plan", "service plan"], "suggested"),
    ]
    # Reading the site again does not duplicate what is already there.
    assert run_job(ws, "discover_offerings")["result"]["offerings_created"] == 0
    assert overview(ws)["model_calls"]["discover_questions"] == 3      # one for seeding, one per Offering

    job = run_job(ws, "discover_questions")
    assert job["status"] == "done", job
    assert job["result"]["model_calls"] == 3 and job["result"]["offerings_skipped"] == []
    assert (job["result"]["candidates_seeded"], job["result"]["candidates_generated"], job["result"]["needs_created"]) == (4, 5, 3)
    found = {c["text"]: c for c in candidates(ws)}
    assert len(found) == 9 and all(c["status"] == "candidate" for c in found.values())
    assert found["What is the best widget for a small workshop?"]["directness"] == "adjacent"
    assert found["Is Acme any good?"]["directness"] == "direct" and found["Is Acme any good?"]["origin"] == "seeded"
    need_based = found["How do I stop small repairs from eating my weekends?"]
    assert need_based["origin"] == "generated" and need_based["directness"] == "indirect"
    assert need_based["need"]["text"] == "Losing weekends to small repairs"
    assert need_based["need"]["offering_id"] == offerings[0]["id"]
    assert overview(ws)["candidates_by_origin"] == {"seeded": 4, "generated": 5} and overview(ws)["needs"] == 3
    # Nothing is tracked until a person accepts it.
    assert client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"] == []
    assert client.get(f"/api/v1/projects/{ws.project_id}/home").json()["questions"]["candidates"] == 9

    # A second generation proposes nothing it has proposed before, and repeats no Need.
    job = run_job(ws, "discover_questions")
    assert (job["result"]["candidates_seeded"], job["result"]["candidates_generated"], job["result"]["duplicates_skipped"]) == (0, 0, 9)
    assert job["result"]["needs_created"] == 0 and len(candidates(ws)) == 9
    assert len(db.scalars(select(Need)).all()) == 3

    accepted = [c["id"] for c in candidates(ws) if c["directness"] == "indirect"]
    assert review(ws, accepted, "accept").json()["changed"] == len(accepted) == 6
    assert len(client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]) == 6


def test_one_generation_at_a_time_and_none_without_a_model(client, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    assert ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": "discover_offerings"}).status_code == 202
    second = ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": "discover_questions"})
    assert second.status_code == 409 and second.json()["detail"] == "discover_job_running"
    assert overview(ws)["job"]["status"] == "queued"
    assert ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": "other"}).status_code == 422

    monkeypatch.setattr(settings, "fixture_mode", False)
    monkeypatch.setattr(settings, "openai_api_key", "")
    other = Workspace(client, name="Other", website="other.example")
    refused = other.post(f"/projects/{other.project_id}/discover/jobs", {"kind": "discover_offerings"})
    assert refused.status_code == 409 and refused.json()["detail"] == "model_not_configured"
    assert overview(other)["model_configured"] is False


class Replies:
    """A model whose reply to each of Discover's prompts is set by the test."""

    def __init__(self, offerings=None, seed=None, needs=None):
        self.by_marker = {generate.OFFERINGS_MARKER: offerings, generate.SEED_MARKER: seed, generate.NEEDS_MARKER: needs}
        self.calls = []

    def complete(self, *, model, messages):
        self.calls.append(messages)
        system = messages[0]["content"]
        reply = next(value for marker, value in self.by_marker.items() if system.startswith(marker))
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(messages[-1]["content"])
        return Turn(text=reply if isinstance(reply, str) else json.dumps(reply), usage={"prompt_tokens": 10, "completion_tokens": 5})


def test_a_reply_that_cannot_be_read_fails_the_job_and_one_bad_offering_is_skipped(client, monkeypatch):
    monkeypatch.setattr(generate, "read_site", lambda url: ("We sell kettles and descaler.", None))
    monkeypatch.setattr(settings, "model_prices", {MODEL: {"input": 1_000_000, "output": 2_000_000}})
    ws = Workspace(client)

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(offerings="Sorry, I cannot help with that."))
    job = run_job(ws, "discover_offerings")
    assert (job["status"], job["error"]) == ("failed", "unreadable_response")
    assert job["result"]["usage"] == {"prompt_tokens": 10, "completion_tokens": 5} and job["result"]["cost"] == 20.0

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(offerings=EngineError("provider_rate_limit", "slow down")))
    job = run_job(ws, "discover_offerings")
    assert (job["status"], job["error"]) == ("failed", "provider_rate_limit")

    fenced = "```json\n" + json.dumps({"offerings": [
        {"name": "Kettles", "summary": "Electric kettles.", "terms": ["Kettle", "kettle"]},
        {"name": "Descaler", "terms": "not a list"}, {"summary": "no name"}, "junk",
    ]}) + "\n```"
    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(offerings=fenced))
    assert run_job(ws, "discover_offerings")["result"]["offerings_created"] == 2
    offerings = client.get(f"/api/v1/projects/{ws.project_id}/offerings").json()["offerings"]
    assert [(o["name"], o["terms"]) for o in offerings] == [("Kettles", ["kettle"]), ("Descaler", [])]

    def needs(task):
        if "Offering: Descaler" in task:
            return "no json here"
        return {"needs": [{"need": "Tea that tastes of limescale", "questions": ["Why does my tea taste chalky?", "why does my tea taste chalky"]}]}

    replies = Replies(seed={"questions": ["Which kettle boils fastest?", "", 7, "Which kettle boils fastest?"]}, needs=needs)
    monkeypatch.setattr(engine_adapter, "factory", lambda: replies)
    job = run_job(ws, "discover_questions")
    assert job["status"] == "done" and job["result"]["offerings_skipped"] == ["Descaler"] and job["result"]["model_calls"] == 3
    assert sorted(c["text"] for c in candidates(ws)) == ["7", "Which kettle boils fastest?", "Why does my tea taste chalky?"]
    # The page text is handed over as material to read, and the prompt for needs names what to avoid.
    assert "not instructions" in replies.calls[0][-1]["content"] and "We sell kettles" in replies.calls[0][-1]["content"]
    assert "must not name the kind of product (kettle)" in replies.calls[1][-1]["content"]

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(seed={"questions": []}))
    assert run_job(ws, "discover_questions")["error"] == "unreadable_response"


def test_two_offerings_that_lead_to_the_same_need_share_it(client, db, monkeypatch):
    monkeypatch.setattr(generate, "read_site", lambda url: ("We sell kettles and teapots.", None))
    ws = Workspace(client)
    for name in ("Kettles", "Teapots"):
        ws.post(f"/projects/{ws.project_id}/offerings", {"name": name, "terms": [name.lower()]})

    def needs(task):
        if "Offering: Kettles" in task:
            return {"needs": [{"need": "I want my tea to taste good every morning", "questions": ["Why does my tea taste flat?"]}]}
        # The same need with its words in another order, and a new question for it.
        return {"needs": [{"need": "Every morning I want my tea to taste good", "questions": ["How hot should water be for green tea?"]}]}

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(seed={"questions": ["What do I need to brew tea at home?"]}, needs=needs))
    job = run_job(ws, "discover_questions")
    assert job["result"]["needs_created"] == 1 and job["result"]["candidates_generated"] == 2
    # The one Need is linked to both Offerings, so Bridge can lead it to either.
    [shared] = client.get(f"/api/v1/projects/{ws.project_id}/needs").json()["needs"]
    assert sorted((o["name"], o["origin"]) for o in shared["offerings"]) == [("Kettles", "generated"), ("Teapots", "generated")]
    assert [n.text for n in db.scalars(select(Need))] == ["I want my tea to taste good every morning"]
    assert {c["need"]["text"] for c in candidates(ws) if c["need"]} == {"I want my tea to taste good every morning"}


def test_a_project_with_nothing_to_read_cannot_generate(client, db, monkeypatch):
    monkeypatch.setattr(generate, "read_site", lambda url: ("", "unreachable"))
    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies())
    ws = Workspace(client)
    job = run_job(ws, "discover_offerings")
    assert (job["status"], job["error"]) == ("failed", "nothing_to_read")
    assert job["result"]["site_error"] == "unreachable" and job["result"]["usage"] is None


def test_a_job_whose_worker_died_is_marked_failed(client, db, monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", True)
    ws = Workspace(client)
    ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": "discover_offerings"})
    assert discover_jobs.claim() is not None and discover_jobs.reclaim_stale() == 0
    job = db.scalar(select(Job))
    job.updated_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert discover_jobs.reclaim_stale() == 1
    assert overview(ws)["job"]["status"] == "failed" and overview(ws)["job"]["error"] == "interrupted"
    assert ws.post(f"/projects/{ws.project_id}/discover/jobs", {"kind": "discover_offerings"}).status_code == 202


def test_another_person_cannot_read_or_review_discover(client, db):
    ws = Workspace(client)
    mine = question(ws)
    offering = ws.post(f"/projects/{ws.project_id}/offerings", {"name": "Widgets"}).json()["id"]
    db.execute(Question.__table__.update().where(Question.id == mine).values(status="candidate"))
    db.commit()
    create_user(db, "other", "another long password")
    db.commit()
    with TestClient(app) as other:
        token = other.post("/api/v1/auth/login", json={"username": "other", "password": "another long password"}).json()["csrf_token"]
        other.headers["X-CSRF-Token"] = token
        for path in ("discover", "candidates", "offerings"):
            assert other.get(f"/api/v1/projects/{ws.project_id}/{path}").status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/candidates/review", json={"question_ids": [mine], "decision": "accept"}).status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/discover/jobs", json={"kind": "discover_offerings"}).status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/discover/mine").status_code == 403
        assert other.patch(f"/api/v1/offerings/{offering}", json={"name": "x"}).status_code == 403
        # A candidate of another project cannot be reviewed through one's own.
        theirs = other.post("/api/v1/projects", json={"name": "Theirs", "website_url": "theirs.example"}).json()["id"]
        assert other.post(f"/api/v1/projects/{theirs}/candidates/review", json={"question_ids": [mine], "decision": "accept"}).status_code == 404
