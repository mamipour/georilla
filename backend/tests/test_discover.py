"""Discover: directness, duplicates, engine searches, generation jobs and review."""
import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters import fixture
from backend.app.adapters.engine import EngineError, Turn
from backend.app.config import settings
from backend.app.discover import generate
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


def need_rows(ws):
    return ws.client.get(f"/api/v1/projects/{ws.project_id}/needs").json()["needs"]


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


# ── Engine searches ───────────────────────────────────────────────────────────

def observed(client, monkeypatch, **patches):
    """A project with one Question, observed once on the scripted engines."""
    monkeypatch.setattr(settings, "fixture_mode", True)
    for name, value in patches.items():
        monkeypatch.setattr(fixture, name, value)
    ws = Workspace(client)
    asked = question(ws)
    assert ws.post(f"/questions/{asked}/observe", {"k": 1}).status_code == 202
    assert set(drain()) == {"completed"}
    return ws, asked


def search_candidate(ws, db, parent, status="candidate", text=FOLLOW_UP):
    """A candidate as earlier versions made one out of a search."""
    row = Question(project_id=ws.project_id, text=text, origin="mined", status=status, parent_question_id=parent)
    db.add(row)
    db.commit()
    return str(row.id)


def test_an_engine_search_is_stored_but_never_proposed(client, db, monkeypatch):
    ws, asked = observed(client, monkeypatch)
    assert db.scalar(select(RunQuery.id).where(RunQuery.query == FOLLOW_UP).limit(1)) is not None
    assert candidates(ws) == [] and overview(ws)["candidates"] == 0
    listed = client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]
    assert [q["text"] for q in listed] == [ASKED]


def test_search_candidates_from_earlier_versions_are_kept_but_not_offered(client, db):
    ws = Workspace(client)
    asked = question(ws)
    waiting = search_candidate(ws, db, asked)
    rejected = search_candidate(ws, db, asked, status="rejected", text="crm pricing for startups")
    db.add(Question(project_id=ws.project_id, text="Which crm suits a two-person shop?", origin="seeded", status="candidate"))
    db.commit()

    assert [c["origin"] for c in candidates(ws)] == ["seeded"] and candidates(ws, "rejected") == []
    seen = overview(ws)
    assert (seen["candidates"], seen["rejected"], seen["candidates_by_origin"]) == (1, 0, {"seeded": 1})
    home = client.get(f"/api/v1/projects/{ws.project_id}/home").json()
    assert home["questions"]["candidates"] == 1
    assert [w["count"] for w in home["waiting"] if w["kind"] == "review_candidates"] == [1]
    # They do not stop a Question in the same words from being proposed, and nothing was changed.
    index = QuestionIndex(db, ws.project_id)
    assert index.match(FOLLOW_UP)[0] is None and index.match("crm pricing for startups")[0] is None
    db.expire_all()
    assert [db.get(Question, uuid.UUID(i)).status for i in (waiting, rejected)] == ["candidate", "rejected"]


def test_typing_a_search_that_an_earlier_version_proposed_accepts_that_candidate(client, db):
    ws = Workspace(client)
    asked = question(ws)
    old = search_candidate(ws, db, asked)
    kept = ws.post(f"/projects/{ws.project_id}/questions", {"text": FOLLOW_UP})
    assert kept.status_code == 201 and kept.json()["id"] == old and kept.json()["status"] == "accepted"
    assert kept.json()["parent"] == {"id": asked, "text": ASKED}


# ── Removing ──────────────────────────────────────────────────────────────────

def test_a_removed_question_can_be_put_back_with_what_it_had(client, db):
    ws = Workspace(client)
    first, second = question(ws), question(ws, "Which crm suits a two-person shop?")

    def texts(path="questions"):
        return [q["id"] for q in client.get(f"/api/v1/projects/{ws.project_id}/{path}").json()["questions"]]

    assert client.delete(f"/api/v1/questions/{first}").status_code == 200
    assert texts() == [second] and texts("questions/removed") == [first]
    back = ws.post(f"/questions/{first}/restore", {})
    assert back.status_code == 200 and back.json()["id"] == first
    assert texts() == [first, second] and texts("questions/removed") == []
    # Putting back a question that was never removed changes nothing.
    assert ws.post(f"/questions/{first}/restore", {}).status_code == 200

    # Typed again in the meantime: the old row stays removed, so the question is not there twice.
    client.delete(f"/api/v1/questions/{first}")
    again = question(ws)
    refused = ws.post(f"/questions/{first}/restore", {})
    assert refused.status_code == 409 and refused.json()["detail"] == "question_exists"
    assert texts() == [second, again] and texts("questions/removed") == [first]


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
    # One for seeding, one per Offering, and one to say which Need each seeded question expresses.
    assert overview(ws)["model_calls"]["discover_questions"] == 4

    job = run_job(ws, "discover_questions")
    assert job["status"] == "done", job
    assert job["result"]["model_calls"] == 4 and job["result"]["offerings_skipped"] == []
    assert (job["result"]["candidates_seeded"], job["result"]["candidates_generated"], job["result"]["needs_created"]) == (4, 5, 3)
    found = {c["text"]: c for c in candidates(ws)}
    assert len(found) == 9 and all(c["status"] == "candidate" for c in found.values())
    assert found["What is the best widget for a small workshop?"]["directness"] == "adjacent"
    assert found["Is Acme any good?"]["directness"] == "direct" and found["Is Acme any good?"]["origin"] == "seeded"
    need_based = found["How do I stop small repairs from eating my weekends?"]
    assert need_based["origin"] == "generated" and need_based["directness"] == "indirect"
    assert need_based["need"]["text"] == "Losing weekends to small repairs"
    assert need_based["need"]["offering_id"] == offerings[0]["id"]
    # A question read off the site is proposed a Need. The proposal is not the Need: it counts nowhere yet.
    seeded = found["What is the best widget for a small workshop?"]
    assert seeded["need"] is None and seeded["suggested_need"]["text"] == "Setting up a first workshop on a budget"
    assert found["Is Acme any good?"]["suggested_need"] is None and job["result"]["needs_suggested"] == 1
    # After a run, no question is left unlooked at: each has a Need, a proposed one, or the word that none fits.
    assert all(q.need_id or q.suggested_need_id or q.need_basis == "no_fit" for q in db.scalars(select(Question)))
    assert overview(ws)["candidates_by_origin"] == {"seeded": 4, "generated": 5} and overview(ws)["needs"] == 3
    # Each Need is listed with its Offering and the questions written for it, which still wait for review.
    listed = need_rows(ws)
    assert [(n["offerings"][0]["name"], n["origin"]) for n in listed].count(("Workshop widgets", "generated")) >= 1
    assert sum(n["candidates"] for n in listed) == 5 and all(n["candidates"] and not n["questions"] for n in listed)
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
    # Accepting moves them from waiting to tracked.
    assert sum(n["questions"] for n in need_rows(ws)) == 5 and not any(n["candidates"] for n in need_rows(ws))
    assert len(client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"]) == 6
    # Accepting a question accepts the Need shown beside it.
    assert review(ws, [seeded["id"]], "accept").json()["changed"] == 1
    kept = next(q for q in client.get(f"/api/v1/projects/{ws.project_id}/questions").json()["questions"] if q["id"] == seeded["id"])
    assert kept["need"]["text"] == "Setting up a first workshop on a budget" and kept["suggested_need"] is None
    assert db.get(Question, uuid.UUID(seeded["id"])).need_basis == "suggested" and sum(n["questions"] for n in need_rows(ws)) == 6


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

    def __init__(self, offerings=None, seed=None, needs=None, match=None):
        self.by_marker = {generate.OFFERINGS_MARKER: offerings, generate.SEED_MARKER: seed, generate.NEEDS_MARKER: needs,
                          generate.MATCH_MARKER: match}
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
    # The reply about needs of the seeded questions cannot be read either: they are kept, with no Need proposed.
    assert job["status"] == "done" and job["result"]["offerings_skipped"] == ["Descaler"] and job["result"]["model_calls"] == 4
    assert job["result"]["needs_suggested"] == 0
    assert sorted(c["text"] for c in candidates(ws)) == ["7", "Which kettle boils fastest?", "Why does my tea taste chalky?"]
    # The page text is handed over as material to read, and the prompt for needs names what to avoid.
    assert "not instructions" in replies.calls[0][-1]["content"] and "We sell kettles" in replies.calls[0][-1]["content"]
    assert "must not name the kind of product (kettle)" in replies.calls[1][-1]["content"]

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(seed={"questions": []}))
    assert run_job(ws, "discover_questions")["error"] == "unreadable_response"


def test_a_question_read_off_the_site_is_proposed_a_need_that_counts_only_once_accepted(client, db, monkeypatch):
    monkeypatch.setattr(generate, "read_site", lambda url: ("We sell kettles.", None))
    ws = Workspace(client)
    ws.post(f"/projects/{ws.project_id}/offerings", {"name": "Kettles", "terms": ["kettle"]})
    needs = {"needs": [{"need": "Tea that tastes of limescale", "questions": ["Why does my tea taste chalky?"]},
                       {"need": "Boiling water faster", "questions": ["How can I boil water sooner?"]}]}
    seed = {"questions": ["How do I get rid of limescale?", "Is Acme any good?", "What is a kettle?", "Which kettle is quiet?"]}

    def match(task):
        assert "N1. Tea that tastes of limescale\nN2. Boiling water faster" in task and "Q1. How do I get rid of limescale?" in task
        # One match, one "none fits", one question that is not there, one need that is not there. The fourth is left out.
        return {"matches": [{"question": "Q1", "need": 1}, {"question": 2, "need": None}, {"question": 9, "need": 1},
                            {"question": 3, "need": 7}, "junk"]}

    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(seed=seed, needs=needs, match=match))
    assert overview(ws)["model_calls"]["discover_questions"] == 3
    job = run_job(ws, "discover_questions")
    assert (job["status"], job["result"]["model_calls"], job["result"]["needs_suggested"]) == ("done", 3, 1)
    found = {c["text"]: c for c in candidates(ws)}
    limescale = found["How do I get rid of limescale?"]
    assert limescale["need"] is None and limescale["suggested_need"]["text"] == "Tea that tastes of limescale"
    # "None fits" is stored, so the question is not sent again. One the reply said nothing usable about stays open.
    stored = {q.text: (q.need_id, q.need_basis, bool(q.suggested_need_id)) for q in db.scalars(select(Question))}
    assert stored["Is Acme any good?"] == (None, "no_fit", False)
    assert stored["What is a kettle?"] == stored["Which kettle is quiet?"] == (None, None, False)
    assert stored["How do I get rid of limescale?"] == (None, None, True)
    # A proposal is not a Need: the Need's own counts do not move.
    assert {n["text"]: (n["candidates"], n["questions"]) for n in need_rows(ws)} == {
        "Tea that tastes of limescale": (1, 0), "Boiling water faster": (1, 0)}
    assert review(ws, [limescale["id"], found["Is Acme any good?"]["id"]], "accept").json()["changed"] == 2
    assert {n["text"]: n["questions"] for n in need_rows(ws)} == {"Tea that tastes of limescale": 1, "Boiling water faster": 0}

    # A provider failure while matching does not lose the questions the run wrote.
    other = Workspace(client, name="Other", website="other.example")
    other.post(f"/projects/{other.project_id}/offerings", {"name": "Kettles", "terms": ["kettle"]})
    monkeypatch.setattr(engine_adapter, "factory", lambda: Replies(seed=seed, needs=needs, match=EngineError("provider_timeout")))
    job = run_job(other, "discover_questions")
    assert (job["status"], job["result"]["candidates_seeded"], job["result"]["needs_suggested"]) == ("done", 4, 0)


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
        assert other.patch(f"/api/v1/offerings/{offering}", json={"name": "x"}).status_code == 403
        assert other.get(f"/api/v1/projects/{ws.project_id}/questions/removed").status_code == 403
        assert other.post(f"/api/v1/questions/{mine}/restore").status_code == 403
        # A candidate of another project cannot be reviewed through one's own.
        theirs = other.post("/api/v1/projects", json={"name": "Theirs", "website_url": "theirs.example"}).json()["id"]
        assert other.post(f"/api/v1/projects/{theirs}/candidates/review", json={"question_ids": [mine], "decision": "accept"}).status_code == 404
