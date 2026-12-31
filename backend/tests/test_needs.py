"""Questions with no Need: a model proposes one, a person accepts it, and nothing rests on a proposal."""
import json
import uuid

from sqlalchemy import select

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters.engine import EngineError, Turn
from backend.app.models import Job, Question
from backend.app.services import needs
from backend.tests.helpers import Workspace
from backend.tests.test_bridge import CLAUDE, need, observed, offering, pathways, question, rebuild

QUIET, CHEAP = "Keep a workshop quiet", "Set up a workshop on a small budget"
RATTLE, BUDGET, BRAND, OTHER = "Why do my widgets rattle?", "What tools fit a small budget workshop?", "Is Acme any good?", "How loud is a quiet widget?"


class Matcher:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, *, model, messages):
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return Turn(text=json.dumps(self.reply), usage={"prompt_tokens": 80, "completion_tokens": 20})


def home(ws):
    return {w["kind"]: w.get("count") for w in ws.client.get(f"/api/v1/projects/{ws.project_id}/home").json()["waiting"]}


def test_a_proposed_need_builds_nothing_until_a_person_accepts_it(client, db, monkeypatch):
    ws = Workspace(client)
    rattle, budget, brand = question(ws, RATTLE), question(ws, BUDGET), question(ws, BRAND)
    # With no Needs at all there is nothing to choose from, so Home does not ask.
    assert "choose_needs" not in home(ws) and pathways(ws)["need_suggestions"]["waiting"] == 0
    widgets = offering(ws)
    quiet, cheap = need(ws, widgets, QUIET), need(ws, widgets, CHEAP)
    # A candidate Discover still offers is sent too. A search an engine ran, from earlier versions, is not.
    db.add_all([
        Question(project_id=uuid.UUID(ws.project_id), text=OTHER, origin="seeded", status="candidate"),
        Question(project_id=uuid.UUID(ws.project_id), text="site:example.org widgets", origin="mined", status="candidate"),
    ])
    db.commit()

    listed = pathways(ws)
    assert [q["text"] for q in listed["unassigned_questions"]] == [RATTLE, BUDGET, BRAND]
    # The Needs nearest in meaning open the list, with no model call.
    assert listed["unassigned_questions"][1]["closest"][0] == cheap
    assert (listed["need_suggestions"]["waiting"], listed["need_suggestions"]["model_calls"]) == (4, 1)
    assert home(ws)["choose_needs"] == 3
    assert ws.client.post(f"/api/v1/projects/{ws.project_id}/needs/closest", json={"text": "a quiet workshop"}).json()["need_ids"][0] == quiet

    model = Matcher({"matches": [{"question": 1, "need": 1}, {"question": 2, "need": 2}, {"question": 3, "need": None}, {"question": 4, "need": 1}]})
    monkeypatch.setattr(engine_adapter, "factory", lambda: model)
    queued = ws.post(f"/projects/{ws.project_id}/needs/suggest")
    assert queued.status_code == 202 and queued.json()["job"]["status"] == "queued"
    assert ws.post(f"/projects/{ws.project_id}/needs/suggest").json()["detail"] == "match_running"
    assert needs.process_one() == "done" and needs.process_one() is None
    task = model.calls[0][1]["content"]
    assert f"N1. {QUIET}\nN2. {CHEAP}" in task and f"Q1. {RATTLE}" in task and f"Q4. {OTHER}" in task and "site:example.org" not in task
    result = pathways(ws)["need_suggestions"]["job"]["result"]
    assert (result["suggested"], result["no_fit"], result["model_calls"], result["usage"]) == (3, 1, 1, {"prompt_tokens": 80, "completion_tokens": 20})

    # A proposal is shown and nothing more: the Question is still in no Pathway, and the Need's counts have not moved.
    listed = pathways(ws)
    assert [(q["text"], (q["suggested_need"] or {}).get("text"), q["no_fit"]) for q in listed["unassigned_questions"]] == [
        (RATTLE, QUIET, False), (BUDGET, CHEAP, False), (BRAND, None, True)]
    assert all(n["questions"] == 0 for n in listed["needs"]) and home(ws)["choose_needs"] == 3
    observed(db, ws, rattle, CLAUDE)
    assert rebuild(ws)["pathways"] == 0
    # Everything has been looked at once, so nothing is sent again.
    assert pathways(ws)["need_suggestions"]["waiting"] == 0
    assert ws.post(f"/projects/{ws.project_id}/needs/suggest").json()["detail"] == "nothing_to_match"

    # One is accepted on its own, then the rest together.
    assert ws.post(f"/projects/{ws.project_id}/needs/accept", {"question_ids": [rattle]}).json() == {"accepted": 1}
    assert db.get(Question, uuid.UUID(rattle)).need_basis == "suggested" and rebuild(ws)["pathways"] == 1
    # Typing a candidate's text accepts the question, not the Need proposed for it: that form never showed it.
    assert ws.post(f"/projects/{ws.project_id}/questions", {"text": OTHER}).json()["need"] is None
    assert [(q["text"], q["suggested_need"]["text"]) for q in pathways(ws)["unassigned_questions"] if q["text"] == OTHER] == [(OTHER, QUIET)]
    assert ws.post(f"/projects/{ws.project_id}/needs/accept", {}).json() == {"accepted": 2}
    assert [q["text"] for q in pathways(ws)["unassigned_questions"]] == [BRAND] and home(ws)["choose_needs"] == 1
    assert {n["text"]: n["questions"] for n in pathways(ws)["needs"]} == {QUIET: 2, CHEAP: 1}

    # A person's word ends it: "no need" stops the asking, and a Need they choose replaces a proposal.
    assert client.patch(f"/api/v1/questions/{brand}", json={"need_id": None}).json()["need"] is None
    assert "choose_needs" not in home(ws) and pathways(ws)["no_need_questions"] == 1
    assert [(q["text"], q["no_need"]) for q in pathways(ws)["unassigned_questions"]] == [(BRAND, True)]
    assert client.patch(f"/api/v1/questions/{budget}", json={"need_id": quiet}).json()["need"]["text"] == QUIET

    # A typed Question can be given its Need as it is added.
    typed = ws.post(f"/projects/{ws.project_id}/questions", {"text": "Which widget is quietest?", "need_id": quiet})
    assert typed.status_code == 201 and typed.json()["need"]["text"] == QUIET
    assert db.get(Question, uuid.UUID(typed.json()["id"])).need_basis == "assigned"
    refused = ws.post(f"/projects/{ws.project_id}/questions", {"text": "Another one?", "need_id": str(uuid.uuid4())})
    assert refused.status_code == 422 and refused.json()["detail"] == "need_not_in_project"


def test_a_failed_or_unreadable_match_stores_nothing(client, db, monkeypatch):
    ws = Workspace(client)
    asked = question(ws, RATTLE)
    need(ws, offering(ws), QUIET)
    monkeypatch.setattr(engine_adapter, "factory", lambda: Matcher(EngineError("provider_timeout")))
    ws.post(f"/projects/{ws.project_id}/needs/suggest")
    assert needs.process_one() == "failed"
    status = pathways(ws)["need_suggestions"]
    assert (status["job"]["error"], status["waiting"]) == ("provider_timeout", 1)
    monkeypatch.setattr(engine_adapter, "factory", lambda: Matcher({"matches": "none"}))
    ws.post(f"/projects/{ws.project_id}/needs/suggest")
    assert needs.process_one() == "done" and pathways(ws)["need_suggestions"]["waiting"] == 1
    row = db.get(Question, uuid.UUID(asked))
    assert (row.need_id, row.suggested_need_id, row.need_basis) == (None, None, None)
    assert db.scalar(select(Job).where(Job.status.in_(("queued", "running")))) is None
