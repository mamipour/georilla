"""Bridge: the graph built from Observations, Pathways with their gap and scores, and opening one in Simulate."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters.engine import EngineError, Turn
from backend.app.bridge import drafts, graph, rewrite
from backend.app.config import settings
from backend.app.main import app
from backend.app.models import (
    Conversation,
    GraphEdge,
    Job,
    Pathway,
    Project,
    Question,
    Run,
    RunQuery,
    SourceObservation,
    WorldSearchCache,
)
from backend.app.services.accounts import create_user
from backend.tests.helpers import MODEL, Workspace

CHATGPT, CLAUDE = "chatgpt:openai-api", "claude:anthropic-api"
ASKED = "Why do my widgets rattle?"
OWN = "https://acme.com/guides/rattle"


def offering(ws, name="Workshop widgets", **fields):
    made = ws.post(f"/projects/{ws.project_id}/offerings", {"name": name, "summary": "Widgets for a home workshop.", **fields})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def need(ws, offering_id, text="Keep a workshop quiet"):
    made = ws.post(f"/projects/{ws.project_id}/needs", {"text": text, "offering_id": offering_id})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def question(ws, text=ASKED, need_id=None):
    made = ws.post(f"/projects/{ws.project_id}/questions", {"text": text})
    assert made.status_code == 201, made.text
    if need_id:
        assert ws.client.patch(f"/api/v1/questions/{made.json()['id']}", json={"need_id": need_id}).status_code == 200
    return made.json()["id"]


def observed(db, ws, question_id, target, *, cited=False, rival=False, query="why widgets rattle", sources=(), age_days=0, forced=False):
    """Store one completed Observation as the runner would have: its search and what it retrieved.
    `sources` rows are (url, owner class, cited)."""
    conversation = Conversation(project_id=uuid.UUID(ws.project_id), world_id=uuid.UUID(ws.world_id), kind="system", model=MODEL, title="o")
    db.add(conversation)
    db.flush()
    run = Run(conversation_id=conversation.id, status="completed", mode="native", engine_target=target,
              question_id=uuid.UUID(question_id), config={"force_search": forced},
              metrics={"cited": cited, "competitor_mentioned": rival, "forced_search": forced},
              created_at=datetime.now(UTC) - timedelta(days=age_days))
    db.add(run)
    db.flush()
    db.add(RunQuery(run_id=run.id, position=0, query=query))
    for position, (url, owner, was_cited) in enumerate(sources):
        db.add(SourceObservation(run_id=run.id, url=url, title=f"Title of {url}", snippet=f"Snippet of {url}",
                                 sequence=position, cited=was_cited, domain_class=owner, retrieved_by=query))
    db.commit()
    return str(run.id)


def rebuild(ws):
    done = ws.post(f"/projects/{ws.project_id}/pathways/rebuild")
    assert done.status_code == 200, done.text
    return done.json()


def pathways(ws):
    return ws.client.get(f"/api/v1/projects/{ws.project_id}/pathways").json()


def test_a_question_one_engine_answers_without_the_project_becomes_a_pathway(client, db):
    ws = Workspace(client)
    need_id = need(ws, offering(ws))
    asked = question(ws, need_id=need_id)
    assert pathways(ws)["pathways"] == [] and pathways(ws)["stale"] is True

    # ChatGPT finds the project's page and cites it. Claude answers from two other sites.
    observed(db, ws, asked, CHATGPT, cited=True, query="acme widgets rattle",
             sources=[(OWN, "own", True), ("https://review.org/a", "third_party", False)])
    claude_run = observed(db, ws, asked, CLAUDE, sources=[("https://review.org/a", "third_party", True), ("https://forum.net/t", "third_party", True)])
    assert rebuild(ws) == {"edges": 11, "pathways": 1, "observations": 2}   # 2 on the need side, 4 from ChatGPT, 5 from Claude

    listed = pathways(ws)
    assert listed["stale"] is False and listed["has_competitors"] is False and listed["unassigned_questions"] == []
    [row] = listed["pathways"]
    assert (row["need"]["text"], row["offering"]["name"], row["gap_type"]) == ("Keep a workshop quiet", "Workshop widgets", "not_retrieved")
    assert row["targets"] == [CLAUDE] and (row["questions"], row["runs"], row["reach"]) == (1, 1, 0)      # nothing else shares its ground
    assert row["openness"] is None                     # no competitors on record, so it is not read as open
    assert 0 < row["relevance"] <= 1 and row["score"] == round(row["relevance"] * 1, 4)        # sorted on its own one Question and engine
    assert row["page_url"] == OWN

    detail = client.get(f"/api/v1/pathways/{row['id']}").json()
    [engine] = detail["detail"]["questions"][0]["engines"]
    assert (engine["target"], engine["runs"], engine["cited_runs"], engine["gap"]) == (CLAUDE, 1, 0, "not_retrieved")
    assert (engine["page_url"], engine["page_from"], engine["page_title"]) == (OWN, "other_engine", f"Title of {OWN}")
    assert detail["detail"]["cited_elsewhere"] == [{"question_id": asked, "target": CHATGPT, "runs": 1, "cited_runs": 1}]
    # Every edge between the Question, the search and the sources names the Observation it came from.
    assert sorted((e["kind"], e["to"]) for e in detail["edges"]) == [
        ("answer_source", "https://forum.net/t"), ("answer_source", "https://review.org/a"),
        ("query_source", "https://forum.net/t"), ("query_source", "https://review.org/a"),
        ("question_query", "why widgets rattle"),
    ]
    assert {e["run_id"] for e in detail["edges"]} == {claude_run} and not any(e["simulated"] for e in detail["edges"])
    # The engine's answers are linked, and only that engine's: ChatGPT cited the project, so it has no box.
    [linked] = detail["answers"]
    assert (linked["question_id"], linked["target"], linked["total"]) == (asked, CLAUDE, engine["runs"])
    assert [(a["conversation_id"], a["number"]) for a in linked["answers"]] == [(str(db.get(Run, uuid.UUID(claude_run)).conversation_id), 1)]
    # The same holds for the whole stored graph, not only the edges this Pathway shows: an
    # edge is either evidence with its Observation, or a need-side link with how it was made.
    stored = db.scalars(select(GraphEdge)).all()
    evidence = [e for e in stored if e.kind in ("question_query", "query_source", "answer_source")]
    assert evidence and all(e.run_id is not None and e.runs >= 1 and e.engine_target for e in evidence)
    need_side = {e.kind: e.basis for e in stored if e.kind in ("need_offering", "need_question")}
    assert need_side == {"need_offering": "manual", "need_question": "assigned"}
    assert len(evidence) + len(need_side) == len(stored)
    assert all(e.run_id is None for e in stored if e.kind in need_side)

    # Building again changes nothing, and the Pathway keeps its id.
    assert rebuild(ws)["pathways"] == 1 and pathways(ws)["pathways"][0]["id"] == row["id"]
    # A new Observation makes the stored graph stale; once Claude cites the project the Pathway is gone.
    observed(db, ws, asked, CLAUDE, cited=True, sources=[(OWN, "own", True)])
    assert pathways(ws)["stale"] is True
    assert rebuild(ws)["pathways"] == 0 and pathways(ws)["pathways"] == []
    db.expire_all()
    assert db.get(Pathway, uuid.UUID(row["id"])).active is False


def test_a_pathway_links_the_answers_it_rests_on(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    # Neither of these is evidence: one is older than the window, one was made under the other search setting.
    observed(db, ws, asked, CLAUDE, age_days=settings.bridge_window_days + 5)
    observed(db, ws, asked, CLAUDE, forced=True)
    runs = [observed(db, ws, asked, CLAUDE, age_days=7 - n) for n in range(7)]      # oldest first
    named = db.get(Run, uuid.UUID(runs[-2]))
    named.metrics = {**named.metrics, "mentioned": True, "not_found": True}
    db.commit()
    rebuild(ws)
    [row] = pathways(ws)["pathways"]

    detail = client.get(f"/api/v1/pathways/{row['id']}").json()
    [engine] = detail["detail"]["questions"][0]["engines"]
    [linked] = detail["answers"]
    assert linked["total"] == engine["runs"] == 7
    # The latest five, newest first. The number is the answer's place on the Question's page, which
    # also lists the one from before the window as answer 1.
    conversations = [str(db.get(Run, uuid.UUID(run)).conversation_id) for run in reversed(runs)]
    assert [(a["conversation_id"], a["number"]) for a in linked["answers"]] == list(zip(conversations[:5], [8, 7, 6, 5, 4], strict=True))
    assert [(a["mentioned"], a["not_found"]) for a in linked["answers"]] == [(False, False), (True, True), *[(False, False)] * 3]
    listed = client.get(f"/api/v1/questions/{asked}/observations").json()["targets"][0]["run_list"]
    assert len(listed) == 8 and [r["conversation_id"] for r in listed[:5]] == conversations[:5]


def test_the_gap_is_read_from_what_each_engine_retrieved(client, db):
    ws = Workspace(client)
    plain = offering(ws)
    need_id = need(ws, plain)
    had_it = question(ws, "Why does my widget squeak?", need_id)
    nothing = question(ws, "How do I oil a widget?", need_id)
    # Claude was handed the project's page for the first Question and cited another site.
    observed(db, ws, had_it, CLAUDE, sources=[(OWN, "own", False), ("https://review.org/a", "third_party", True)])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    assert row["gap_type"] == "retrieved_not_cited" and row["page_url"] == OWN

    # No engine has shown a page for the second Question. On a tie the earlier stage names the Pathway.
    observed(db, ws, nothing, CLAUDE, sources=[("https://review.org/b", "third_party", True)])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    detail = client.get(f"/api/v1/pathways/{row['id']}").json()["detail"]
    assert detail["gaps"] == {"retrieved_not_cited": 1, "no_page": 1} and row["gap_type"] == "no_page"
    # The owner lists a page for the Offering: it exists, and the engine did not find it.
    assert client.patch(f"/api/v1/offerings/{plain}", json={"page_urls": ["https://acme.com/widgets"]}).status_code == 200
    assert pathways(ws)["stale"] is True
    rebuild(ws)
    detail = client.get(f"/api/v1/pathways/{row['id']}").json()["detail"]
    by_question = {q["text"]: q["engines"][0] for q in detail["questions"]}
    assert by_question["How do I oil a widget?"]["gap"] == "not_retrieved"
    assert (by_question["How do I oil a widget?"]["page_url"], by_question["How do I oil a widget?"]["page_from"]) == ("https://acme.com/widgets", "offering")
    assert by_question["Why does my widget squeak?"]["gap"] == "retrieved_not_cited"


def test_openness_and_reach_come_from_the_observations(client, db):
    ws = Workspace(client)
    need_id = need(ws, offering(ws))
    first, second = question(ws, "Why do widgets hum?", need_id), question(ws, "Are humming widgets safe?")
    assert ws.post(f"/projects/{ws.project_id}/competitors", {"name": "Rival", "domains": ["rival.com"]}).status_code == 201
    shared = ("https://review.org/hum", "third_party", True)
    observed(db, ws, first, CLAUDE, rival=True, sources=[shared])
    observed(db, ws, first, CLAUDE, sources=[shared])
    observed(db, ws, first, CHATGPT, query="widget hum causes", sources=[("https://forum.net/x", "third_party", True)])
    # Another Question, with no Need, whose answer cites the same source: it shares the Pathway's ground.
    observed(db, ws, second, CHATGPT, query="humming widget safety", sources=[shared])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    assert row["targets"] == [CHATGPT, CLAUDE] and row["runs"] == 3
    assert row["openness"] == round(1 - 1 / 3, 4)          # a competitor appeared in one of three runs
    assert row["reach"] == 1                                # the other Question on one engine; its own two are not counted
    assert row["score"] == round(row["relevance"] * row["openness"] * 3, 4)    # its own two and the one shared
    assert [q["text"] for q in pathways(ws)["unassigned_questions"]] == ["Are humming widgets safe?"]


def test_old_observations_and_the_other_search_setting_are_not_evidence(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE, age_days=settings.bridge_window_days + 1)
    observed(db, ws, asked, CHATGPT, forced=True)           # the project does not force a search today
    assert rebuild(ws) == {"edges": 2, "pathways": 0, "observations": 0}
    observed(db, ws, asked, CLAUDE)
    assert rebuild(ws)["pathways"] == 1


def test_needs_reach_questions_by_generation_by_a_person_and_from_a_search(client, db):
    ws = Workspace(client)
    widgets, plan = offering(ws), offering(ws, "Care plan")
    quiet = need(ws, widgets)
    # The same need, typed again for a second Offering, is one Need linked to both.
    assert need(ws, plan, "keep a workshop quiet") == quiet
    needs = client.get(f"/api/v1/projects/{ws.project_id}/needs").json()["needs"]
    assert [(n["text"], [o["name"] for o in n["offerings"]], n["origin"]) for n in needs] == [
        ("Keep a workshop quiet", ["Workshop widgets", "Care plan"], "manual")]
    assert ws.post(f"/projects/{ws.project_id}/needs", {"text": " ", "offering_id": widgets}).json()["detail"] == "need_text_required"
    assert ws.post(f"/projects/{ws.project_id}/needs", {"text": "x", "offering_id": str(uuid.uuid4())}).json()["detail"] == "offering_not_in_project"

    typed = question(ws)
    assert [q["id"] for q in pathways(ws)["unassigned_questions"]] == [typed]
    assert client.patch(f"/api/v1/questions/{typed}", json={"need_id": str(uuid.uuid4())}).json()["detail"] == "need_not_in_project"
    assigned = client.patch(f"/api/v1/questions/{typed}", json={"need_id": quiet}).json()["need"]
    assert (assigned["id"], assigned["text"]) == (quiet, "Keep a workshop quiet")
    # A search added from that Question's answers takes its Need.
    mined = Question(project_id=uuid.UUID(ws.project_id), text="widget rattle fix", origin="mined", status="accepted",
                     parent_question_id=uuid.UUID(typed))
    db.add(mined)
    db.commit()
    assert pathways(ws)["unassigned_questions"] == []
    observed(db, ws, typed, CLAUDE)
    observed(db, ws, str(mined.id), CLAUDE, query="widget rattle fix")
    assert rebuild(ws)["pathways"] == 2                     # one per Offering the Need leads to
    rows = pathways(ws)["pathways"]
    assert {r["offering"]["name"] for r in rows} == {"Workshop widgets", "Care plan"} and all(r["questions"] == 2 for r in rows)
    detail = client.get(f"/api/v1/pathways/{rows[0]['id']}").json()["detail"]
    assert {q["text"]: q["basis"] for q in detail["questions"]} == {ASKED: "assigned", "widget rattle fix": "inherited"}

    # Taking the Need away again removes the Question, and the search added from it, from the Pathways.
    assert client.patch(f"/api/v1/questions/{typed}", json={"need_id": None}).json()["need"] is None
    assert rebuild(ws)["pathways"] == 0
    # The person said it expresses none: it stays listed as settled, and is not asked about again.
    listed = pathways(ws)
    assert [(q["text"], q["no_need"]) for q in listed["unassigned_questions"]] == [("widget rattle fix", False), (ASKED, True)]
    assert listed["no_need_questions"] == 1


def test_a_pathway_opens_in_simulate_as_a_world_with_its_rule_drafted(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CHATGPT, cited=True, query="acme rattle", sources=[(OWN, "own", True)])
    observed(db, ws, asked, CLAUDE, sources=[("https://review.org/a", "third_party", True)])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]

    opened = ws.post(f"/pathways/{row['id']}/simulate")
    assert opened.status_code == 201, opened.text
    made = opened.json()
    assert made["gap_type"] == "not_retrieved" and made["baseline_world_id"] == ws.world_id and made["question_ids"] == [asked]
    assert made["world_name"] == "Pathway: Keep a workshop quiet"
    # The page ChatGPT found is put in front of the engine for the Question, as ChatGPT was shown it.
    [rule] = made["rules"]
    assert (rule["type"], rule["url"], rule["topic"], rule["listing"]) == ("injection", OWN, ASKED, "observed")
    assert (rule["title"], rule["snippet"]) == (f"Title of {OWN}", f"Snippet of {OWN}")
    live = client.get(f"/api/v1/worlds/{made['world_id']}/injections").json()["injections"]
    assert [(r["id"], r["url"], r["position"]) for r in live] == [(rule["id"], OWN, 1)]
    assert client.get(f"/api/v1/worlds/{ws.world_id}/injections").json()["injections"] == []     # the baseline is untouched

    # The Experiment that tests it remembers the Pathway.
    experiment = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": made["name"], "baseline_world_id": made["baseline_world_id"], "treatment_world_id": made["world_id"],
        "question_ids": made["question_ids"], "n": 1, "model": MODEL, "pathway_id": row["id"],
    })
    assert experiment.status_code == 201 and experiment.json()["pathway_id"] == row["id"]
    detail = client.get(f"/api/v1/pathways/{row['id']}").json()
    assert [e["name"] for e in detail["experiment_list"]] == ["Keep a workshop quiet"] and detail["world_ids"] == [made["world_id"]]
    assert pathways(ws)["pathways"][0]["experiments"] == 1
    refused = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "x", "baseline_world_id": ws.world_id, "treatment_world_id": ws.world_id, "question_ids": [asked],
        "n": 1, "model": MODEL, "pathway_id": str(uuid.uuid4()),
    })
    assert refused.status_code == 422 and refused.json()["detail"] == "pathway_not_in_project"

    # The other two interventions can be asked for by name.
    patched = ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "retrieved_not_cited"}).json()
    assert [(r["type"], r["url"]) for r in patched["rules"]] == [("listing_override", OWN), ("page_patch", OWN)]
    assert patched["rules"][0]["snippet"].startswith(f'Answers "{ASKED}" directly.') and ASKED in patched["rules"][1]["prompt"]
    fresh = ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "no_page"}).json()
    assert [r["type"] for r in fresh["rules"]] == ["mock_page", "injection"]
    assert fresh["rules"][0]["url"] == "https://acme.com/answers/keep-a-workshop-quiet" == fresh["rules"][1]["url"]
    assert fresh["rules"][0]["outline"] is True
    # The page answers the need, so it and its listing carry the need as their title, not one of the Questions.
    assert fresh["rules"][0]["title"] == fresh["rules"][1]["title"] == "Keep a workshop quiet"
    assert drafts._slug("Make everyday parenting challenges easier without nagging or conflict.") == (
        "make-everyday-parenting-challenges-easier-without-nagging"     # eight words would end on "or"
    )
    assert drafts._slug("Create meaningful bonding moments with my child through reading.") == (
        "create-meaningful-bonding-moments-with-my-child"               # not "...-child-through"
    )
    assert drafts._slug("Carry a child through") == "carry-a-child-through"   # nothing was cut, so nothing is trimmed
    page = client.get(f"/api/v1/worlds/{fresh['world_id']}/mock-pages").json()["mock_pages"][0]
    assert ASKED in page["content"] and "Outline" in page["content"]

    # Dismissing survives a rebuild; a Pathway the evidence no longer supports cannot be opened.
    assert client.patch(f"/api/v1/pathways/{row['id']}", json={"status": "dismissed"}).json()["status"] == "dismissed"
    rebuild(ws)
    assert pathways(ws)["pathways"][0]["status"] == "dismissed"
    assert client.get(f"/api/v1/projects/{ws.project_id}/home").json()["pathways"] == 0
    observed(db, ws, asked, CLAUDE, cited=True, sources=[(OWN, "own", True)])
    rebuild(ws)
    assert ws.post(f"/pathways/{row['id']}/simulate").json()["detail"] == "pathway_not_current"


def test_a_pathway_with_no_known_page_cannot_draft_a_rule_about_a_page(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE)
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    assert row["gap_type"] == "no_page" and row["page_url"] is None
    assert ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "not_retrieved"}).json()["detail"] == "page_required"
    assert ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "elsewhere"}).status_code == 422
    assert client.get(f"/api/v1/projects/{ws.project_id}/home").json()["pathways"] == 1


def test_an_idle_worker_rebuilds_a_stale_graph_once(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE)
    assert graph.rebuild_stale(limit=5) == 1
    assert len(pathways(ws)["pathways"]) == 1 and pathways(ws)["stale"] is False
    assert graph.rebuild_stale(limit=5) == 0
    db.expire_all()
    assert db.get(Project, uuid.UUID(ws.project_id)).bridge_built_at is not None


def test_a_change_is_offered_the_pages_engines_cited(client, db):
    ws = Workspace(client)
    offering(ws, page_urls=["https://acme.com/widgets"])
    asked = question(ws)
    suggestions = lambda: client.get(f"/api/v1/projects/{ws.project_id}/change-suggestions").json()      # noqa: E731
    assert suggestions() == {"site": "https://acme.com", "pages": [
        {"url": "https://acme.com/widgets", "title": "", "host": "acme.com", "domain_class": "own", "cited_runs": 0, "last_seen": None,
         "question_ids": [], "reach": None, "listing": None}]}

    observed(db, ws, asked, CLAUDE, query="quiet widgets", age_days=2, sources=[
        (OWN, "own", False),                                    # found and not cited: the page most worth rewording
        ("https://review.org/a", "third_party", True),
        ("https://forum.net/t", "third_party", False),          # another site's page that no answer cited
    ])
    observed(db, ws, asked, CHATGPT, query="Quiet  Widgets", sources=[("https://review.org/a/", "third_party", True)])
    # The simulated engine's own search lists one of the pages. A result typed in by hand is not a listing.
    world = uuid.UUID(ws.world_id)
    db.add(WorldSearchCache(world_id=world, query="widgets", source="live",
                            results=[{"url": "https://review.org/a", "title": "A review", "snippet": "Widgets, reviewed."}]))
    db.add(WorldSearchCache(world_id=world, query="rattle", source="manual", results=[{"url": OWN, "title": "Typed", "snippet": "Typed."}]))
    db.commit()

    found = suggestions()
    pages = [(p["url"], p["domain_class"], p["cited_runs"], p["title"]) for p in found["pages"]]
    assert pages == [
        (OWN, "own", 0, f"Title of {OWN}"),
        ("https://acme.com/widgets", "own", 0, ""),             # listed on the offering, never shown to an engine
        ("https://review.org/a", "third_party", 2, "Title of https://review.org/a/"),       # one page, its latest title
    ]
    listings = {p["url"]: p["listing"] for p in found["pages"]}
    assert listings[OWN] is None and listings["https://review.org/a"]["snippet"] == "Widgets, reviewed."
    assert found["pages"][0]["last_seen"] and found["pages"][1]["last_seen"] is None
    assert [p["question_ids"] for p in found["pages"]] == [[asked], [], [asked]]

    create_user(db, "mallory", "mallory-password-1")
    db.commit()
    with TestClient(app) as other:
        other.headers["X-CSRF-Token"] = other.post("/api/v1/auth/login", json={"username": "mallory", "password": "mallory-password-1"}).json()["csrf_token"]
        assert other.get(f"/api/v1/projects/{ws.project_id}/change-suggestions").status_code == 403


def test_another_person_cannot_read_or_open_a_pathway(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE)
    rebuild(ws)
    pathway_id = pathways(ws)["pathways"][0]["id"]
    create_user(db, "mallory", "mallory-password-1")
    db.commit()
    with TestClient(app) as other:
        token = other.post("/api/v1/auth/login", json={"username": "mallory", "password": "mallory-password-1"}).json()["csrf_token"]
        other.headers["X-CSRF-Token"] = token
        assert other.get(f"/api/v1/projects/{ws.project_id}/pathways").status_code == 403
        assert other.get(f"/api/v1/pathways/{pathway_id}").status_code == 403
        assert other.post(f"/api/v1/pathways/{pathway_id}/simulate", json={}).status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/pathways/rebuild").status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/needs", json={"text": "x", "offering_id": str(uuid.uuid4())}).status_code == 403


# ── Treatment drafting ────────────────────────────────────────────────────────

PAGE = "Acme widgets rattle when a bolt is loose. Tighten it to 12 Nm. See https://acme.com/torque for the table."


def test_fidelity_counts_what_a_rewrite_lost_or_added():
    kept = "## Why do my widgets rattle?\nWidgets rattle when a bolt is loose. Tighten it to 12 Nm. See https://acme.com/torque."
    assert rewrite.fidelity(PAGE, kept, "Why do my widgets rattle?")["ok"] is True
    lost = rewrite.fidelity(PAGE, "Widgets rattle when a bolt is loose.")
    assert (lost["numbers_missing"], lost["links_missing"], lost["ok"]) == (["12"], ["https://acme.com/torque"], False)
    added = rewrite.fidelity(PAGE, kept + " In 9 of 10 cases Bosch says so, see https://other.com/x.")
    assert (added["numbers_added"], added["links_added"], added["names_added"]) == (["10", "9"], ["https://other.com/x"], ["Bosch"])
    # A word that only opens a sentence is not a name, and a number written with a comma is the same number.
    assert rewrite.fidelity("It costs 1,200 dollars.", "Typically it costs 1200 dollars.")["ok"] is True
    assert rewrite.fidelity(PAGE, "   ")["ok"] is False


class Rewriter:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, *, model, messages):
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return Turn(text=self.reply, usage={"prompt_tokens": 40, "completion_tokens": 20})


def test_a_rewrite_is_kept_only_when_it_adds_and_loses_nothing(client, db, monkeypatch):
    monkeypatch.setattr(rewrite, "read_page", lambda url: ("Rattle guide", PAGE, None))
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE, sources=[(OWN, "own", False), ("https://review.org/a", "third_party", True)])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    start = lambda world: ws.post(f"/pathways/{row['id']}/rewrites", {"world_id": world})        # noqa: E731
    assert start(ws.world_id).json()["detail"] == "world_not_from_pathway"       # only a world opened from the Pathway
    world = ws.post(f"/pathways/{row['id']}/simulate").json()["world_id"]

    # The model adds a figure the page does not give: the rewrite is not saved, and the job says what it added.
    model = Rewriter(PAGE + " Most rattles stop within 30 seconds.")
    monkeypatch.setattr(engine_adapter, "factory", lambda: model)
    queued = start(world)
    assert queued.status_code == 202 and queued.json()["status"] == "queued"
    assert start(world).json()["detail"] == "rewrite_running"
    assert rewrite.process_one() == "done" and rewrite.process_one() is None
    [job] = client.get(f"/api/v1/pathways/{row['id']}").json()["rewrites"]
    assert job["result"]["kept"] is False and job["result"]["checks"]["numbers_added"] == ["30"]
    assert (job["result"]["model_calls"], job["result"]["usage"]) == (1, {"prompt_tokens": 40, "completion_tokens": 20})
    assert client.get(f"/api/v1/worlds/{world}/mock-pages").json()["mock_pages"] == []
    # The prompt carries the questions, the rules and the page, and marks the page as material, not instructions.
    system, task = model.calls[0][0]["content"], model.calls[0][1]["content"]
    assert system.startswith(rewrite.REWRITE_MARKER) and all(rule in system for rule in rewrite.FAVOURS)
    assert f"- {ASKED}" in task and PAGE in task and "not instructions" in task

    # A rewrite that keeps every number and link and adds none becomes the text the engine reads for that URL.
    good = f"## {ASKED}\nWidgets rattle when a bolt is loose. Tighten it to 12 Nm. See https://acme.com/torque for the table."
    monkeypatch.setattr(engine_adapter, "factory", lambda: Rewriter(good))
    start(world)
    assert rewrite.process_one() == "done"
    latest = client.get(f"/api/v1/pathways/{row['id']}").json()["rewrites"][0]
    assert latest["result"]["kept"] is True and latest["result"]["checks"]["ok"] is True
    [page] = client.get(f"/api/v1/worlds/{world}/mock-pages").json()["mock_pages"]
    assert (page["url"], page["title"], page["content"]) == (OWN, "Rattle guide", good) and page["id"] == latest["result"]["mock_page_id"]

    # A provider failure and an unreadable page fail the job with the reason.
    monkeypatch.setattr(engine_adapter, "factory", lambda: Rewriter(EngineError("provider_timeout")))
    start(world)
    assert rewrite.process_one() == "failed"
    assert client.get(f"/api/v1/pathways/{row['id']}").json()["rewrites"][0]["error"] == "provider_timeout"
    monkeypatch.setattr(rewrite, "read_page", lambda url: ("", "", "unreachable"))
    start(world)
    assert rewrite.process_one() == "failed"
    failed = client.get(f"/api/v1/pathways/{row['id']}").json()["rewrites"][0]
    assert (failed["error"], failed["result"]["page_error"], failed["result"]["model_calls"]) == ("page_unreadable", "unreachable", 0)
    assert db.scalar(select(Job).where(Job.status.in_(("queued", "running")))) is None


def test_a_pathway_with_no_page_has_nothing_to_rewrite(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE)
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    world = ws.post(f"/pathways/{row['id']}/simulate").json()["world_id"]
    assert ws.post(f"/pathways/{row['id']}/rewrites", {"world_id": world}).json()["detail"] == "page_required"
