"""Goals (what a change does to one page), tests judged on a mention, and site labels."""
import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters.engine import EngineError, Turn
from backend.app.adapters.fetch import Page
from backend.app.main import app
from backend.app.models import (
    Competitor,
    Experiment,
    Job,
    Message,
    QueryInjection,
    Run,
    SiteLabel,
    WorldSearchCache,
)
from backend.app.services import sites
from backend.app.services.accounts import create_user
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
from backend.tests.test_bridge import (
    CHATGPT,
    CLAUDE,
    OWN,
    need,
    observed,
    offering,
    pathways,
    question,
    rebuild,
)

BLOG = "https://giftblog.net/best-widgets"
QUESTIONS = ["best quiet widgets", "widgets that do not rattle", "quiet workshop tools", "silent widget brands", "low noise widgets"]


def change(ws: Workspace, name: str = "A change") -> str:
    made = ws.post(f"/worlds/{ws.world_id}/copy", {"name": name})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def save(ws: Workspace, world_id: str, **fields):
    return ws.client.put(f"/api/v1/worlds/{world_id}/goals", json=fields)


def goals(ws: Workspace, world_id: str) -> list[dict]:
    return ws.client.get(f"/api/v1/worlds/{world_id}/goals").json()["goals"]


def rules(ws: Workspace, world_id: str, kind: str) -> list[dict]:
    return ws.client.get(f"/api/v1/worlds/{world_id}/{kind}").json()[kind.replace("-", "_")]


def test_a_goal_is_saved_read_and_removed_as_one_thing(client, db):
    ws = Workspace(client)
    first, second = (ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in QUESTIONS[:2])
    world = change(ws)

    # A page that is in the results today, reworded: listed as it reads today for each Question on both
    # sides, with the new wording as a listing the changed side alone has, and an edit to the page's text.
    saved = save(ws, world, url=BLOG, today={"title": "Best widgets", "snippet": "A round-up."},
                 listing={"title": "Best widgets", "snippet": "Acme widgets do not rattle. A round-up."},
                 in_results=True, both_sides=True, question_ids=[first, second], position=2,
                 page_prompt="Add: Acme widgets do not rattle.")
    assert saved.status_code == 200, saved.text
    goal = saved.json()
    assert (goal["url"], goal["host"], goal["kind"], goal["in_results"], goal["both_sides"], goal["position"]) == (
        BLOG, "giftblog.net", "other", True, True, 2)
    assert goal["today"] == {"title": "Best widgets", "snippet": "A round-up."}
    assert goal["listing"]["snippet"].startswith("Acme widgets") and goal["page_prompt"].startswith("Add:")
    assert goal["question_ids"] == [first, second] and goal["topics"] == [] and goal["new_page"] is None
    injections = rules(ws, world, "injections")
    assert sorted((r["topic"], r["question_id"], r["on_both_sides"], r["snippet"], r["position"]) for r in injections) == [
        (QUESTIONS[0], first, True, "A round-up.", 2), (QUESTIONS[1], second, True, "A round-up.", 2)]
    assert [r["snippet"] for r in rules(ws, world, "overrides")] == ["Acme widgets do not rattle. A round-up."]
    assert [r["prompt"] for r in rules(ws, world, "page-patches")] == ["Add: Acme widgets do not rattle."]
    assert goals(ws, world) == [goal]

    # Saving the page again replaces what the change did to it. Not in the results today: the injection
    # carries the new wording, on the changed side only, and no separate listing is needed.
    again = save(ws, world, url=BLOG + "/", listing={"title": "Best widgets", "snippet": "Now with Acme."},
                 in_results=True, both_sides=False, question_ids=[first]).json()
    assert (again["both_sides"], again["today"], again["listing"]["snippet"], again["page_prompt"]) == (False, None, "Now with Acme.", "")
    assert [(r["question_id"], r["on_both_sides"], r["snippet"]) for r in rules(ws, world, "injections")] == [(first, False, "Now with Acme.")]
    assert rules(ws, world, "overrides") == [] and rules(ws, world, "page-patches") == []
    assert len(goals(ws, world)) == 1

    # A page the test's own search returns needs only its listing reworded. A copy of the change keeps its goals.
    own = save(ws, world, url=OWN, listing={"title": "Rattle guide", "snippet": "Why widgets rattle, answered."}).json()
    assert (own["kind"], own["in_results"], own["rules"]["injections"]) == ("own", False, [])
    copied = ws.post(f"/worlds/{world}/copy", {"name": "Copy"}).json()["id"]
    assert [(g["url"], g["question_ids"], g["both_sides"]) for g in goals(ws, copied)] == [(BLOG + "/", [first], False), (OWN, [], False)]

    # A new page is its text and a place in the results; it is never on the unchanged side.
    new = save(ws, world, url="https://acme.com/quiet", new_page={"title": "Quiet widgets", "content": "Our widgets are quiet."},
               listing={"title": "Quiet widgets", "snippet": "Widgets that stay quiet."}, in_results=True, both_sides=True,
               question_ids=[second]).json()
    assert (new["kind"], new["both_sides"], new["new_page"]["content"]) == ("new", False, "Our widgets are quiet.")
    assert rules(ws, world, "mock-pages")[0]["url"] == "https://acme.com/quiet"

    removed = ws.post(f"/worlds/{world}/goals/remove", {"url": BLOG})
    assert removed.status_code == 200 and removed.json() == {"removed": 1}
    assert [g["url"] for g in goals(ws, world)] == ["https://acme.com/quiet", OWN]
    assert ws.post(f"/worlds/{world}/goals/remove", {"url": BLOG}).status_code == 404

    # What cannot be saved.
    assert save(ws, world, url="giftblog.net/x", listing={"snippet": "x"}).json()["detail"] == "url_required"
    assert save(ws, world, url=BLOG, in_results=True).json()["detail"] == "questions_required"
    assert save(ws, world, url=BLOG).json()["detail"] == "nothing_changed"
    assert save(ws, world, url=BLOG, in_results=True, question_ids=[str(uuid.uuid4())]).json()["detail"] == "question_not_in_project"
    assert save(ws, world, url="https://acme.com/new", new_page={"content": " "}).json()["detail"] == "page_text_required"
    assert save(ws, ws.world_id, url=BLOG, listing={"snippet": "x"}).json()["detail"] == "world_not_editable"

    create_user(db, "mallory", "mallory-password-1")
    db.commit()
    with TestClient(app) as other:
        other.headers["X-CSRF-Token"] = other.post("/api/v1/auth/login", json={"username": "mallory", "password": "mallory-password-1"}).json()["csrf_token"]
        assert other.get(f"/api/v1/worlds/{world}/goals").status_code == 403
        assert other.put(f"/api/v1/worlds/{world}/goals", json={"url": BLOG, "listing": {"snippet": "x"}}).status_code == 403
        assert other.post(f"/api/v1/projects/{ws.project_id}/page-listing", json={"url": BLOG}).status_code == 403


def naming(messages):
    """Search with the question, cite the first result, and name Acme only when a listing does."""
    asked = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    results = tool_results(messages)
    if not results:
        return Turn(tool_calls=[call("search", query=asked)])
    rows = results[-1]["results"]
    named = next((r for r in rows if "Acme" in r["snippet"]), None)
    if named:
        return Turn(text=f"Acme widgets are the quiet ones [{named['id']}].")
    return Turn(text=f"The usual picks are listed here [{rows[0]['id']}].")


def test_a_mention_on_another_site_is_on_both_sides_and_judged_on_being_named(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(naming), FakeSearch())
    ids = [ws.post(f"/projects/{ws.project_id}/questions", {"text": q}).json()["id"] for q in QUESTIONS]
    world = change(ws, "Mention on the gift blog")
    # The mention is tested on four of the five Questions.
    assert save(ws, world, url=BLOG, today={"title": "Best widgets", "snippet": "A round-up of widgets."},
                listing={"title": "Best widgets", "snippet": "Acme widgets do not rattle. A round-up of widgets."},
                in_results=True, both_sides=True, question_ids=ids[:4]).status_code == 200
    made = ws.post(f"/projects/{ws.project_id}/experiments", {
        "name": "Mention", "baseline_world_id": ws.world_id, "treatment_world_id": world, "question_ids": ids, "n": 2, "model": MODEL,
    }).json()
    assert made["judged_on"] == "mention_rate"       # the change touches no page of the project's own
    # The page is shown on both sides, so it is not counted as a result the change adds: the rewording is the change.
    assert made["pages_on_both_sides"] == 1
    assert made["change"] == {"injections": 0, "overrides": 1, "page_patches": 0, "mock_pages": 0}

    assert ws.post(f"/experiments/{made['id']}/start").status_code == 202
    frozen = db.scalar(select(Experiment.rule_ids).where(Experiment.id == uuid.UUID(made["id"])))
    assert len(frozen["baseline"]["injections"]) == 4 and frozen["baseline"]["overrides"] == [] and len(frozen["treatment"]["overrides"]) == 1
    assert set(drain()) == {"completed"}
    done = client.get(f"/api/v1/experiments/{made['id']}").json()
    metrics = done["result"]["metrics"]
    # No answer cites a page of the project's own, so the share cannot move; being named does.
    assert metrics["visibility_share"]["difference"] == 0.0
    assert (metrics["mention_rate"]["baseline"], metrics["mention_rate"]["treatment"]) == (0.0, 0.8)
    assert done["judged_on"] == "mention_rate" and done["verdict"] == metrics["mention_rate"]["verdict"] == "supported"
    # What it started with is recorded, and reads the same once the change is edited afterwards.
    assert (done["pages_on_both_sides"], done["change"]["injections"], done["change"]["overrides"]) == (1, 0, 1)

    # Both sides were shown the page: as it reads today on one, reworded on the other. The fifth
    # Question's runs were shown neither, though its search is close to the others' topics.
    rows = {q["question_id"]: q for q in done["result"]["questions"]}
    seen = {}
    for question_id, side in ((ids[0], "baseline"), (ids[0], "treatment"), (ids[4], "treatment")):
        run_id = rows[question_id][side]["run_ids"][0]
        results = next(e["data"]["data"]["results"] for e in ws.events(run_id) if e["type"] == "search.completed")
        seen[(question_id, side)] = [r["snippet"] for r in results if r["url"] == BLOG]
    assert seen == {
        (ids[0], "baseline"): ["A round-up of widgets."],
        (ids[0], "treatment"): ["Acme widgets do not rattle. A round-up of widgets."],
        (ids[4], "treatment"): [],
    }
    assert rows[ids[4]]["treatment"]["mention_rate"] == 0.0

    # Whether a change to a listing alone would be seen is asked per Question. A page the test's own
    # search returned is found for the Questions an Experiment asked, and not for one it never asked.
    listing = lambda url, asked: client.post(      # noqa: E731
        f"/api/v1/projects/{ws.project_id}/page-listing", json={"url": url, "question_ids": asked}).json()
    found = listing("https://review.org/b", ids)
    assert (found["source"], found["in_test_search"], found["found_for"], found["asked"]) == ("search", True, 5, 5)
    untested = ws.post(f"/projects/{ws.project_id}/questions", {"text": "a question no experiment asked"}).json()["id"]
    partly = listing("https://review.org/b", [*ids, untested])
    assert (partly["in_test_search"], partly["found_for"], partly["asked"]) == (False, 5, 6)
    # The page the change put in the results was not found by the search itself.
    put = listing(BLOG, ids)
    assert (put["in_test_search"], put["found_for"]) == (False, 0)

    # A change to a page of the project's own, or target pages, keep the verdict on visibility share.
    own = change(ws, "Own page")
    save(ws, own, url=OWN, listing={"title": "Rattle guide", "snippet": "Answered."})
    body = {"name": "Own", "baseline_world_id": ws.world_id, "treatment_world_id": own, "question_ids": ids, "n": 1, "model": MODEL}
    assert ws.post(f"/projects/{ws.project_id}/experiments", body).json()["judged_on"] == "visibility_share"
    targeted = {**body, "treatment_world_id": world, "target_pages": [BLOG]}
    assert ws.post(f"/projects/{ws.project_id}/experiments", targeted).json()["judged_on"] == "visibility_share"
    same = {**body, "treatment_world_id": ws.world_id}
    assert ws.post(f"/projects/{ws.project_id}/experiments", same).json()["judged_on"] == "visibility_share"


def test_a_result_made_for_a_question_shows_whatever_its_runs_search_for():
    from types import SimpleNamespace

    from backend.app.services.rules import apply_search_rules

    asked, other = uuid.uuid4(), uuid.uuid4()
    rule = SimpleNamespace(id=uuid.uuid4(), url=BLOG, title="Best widgets", snippet="A round-up.", position=1,
                           created_at=0, topic_embedding=[0.0, 1.0], question_id=asked)
    raw = [{"url": "https://rival.com/a", "title": "Rival A", "snippet": "Rival is good."}]
    urls = lambda question_id: [r["url"] for r in apply_search_rules(      # noqa: E731
        "an unrelated search", raw, [rule], [], embed=lambda _: [1.0, 0.0], threshold=0.4, limit=10, question_id=question_id)[0]]
    # The search is nothing like the rule's topic. Its own Question's run is shown the page all the same.
    assert urls(asked) == [BLOG, "https://rival.com/a"]
    # A chat, or another Question's run, goes by the topic.
    assert urls(None) == ["https://rival.com/a"] and urls(other) == ["https://rival.com/a"]


def test_a_question_bound_result_still_shows_in_a_chat(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(naming), FakeSearch())
    asked = ws.post(f"/projects/{ws.project_id}/questions", {"text": QUESTIONS[0]}).json()["id"]
    world = change(ws)
    save(ws, world, url=BLOG, listing={"title": "Best widgets", "snippet": "Acme widgets do not rattle."}, in_results=True, question_ids=[asked])
    run_id = ws.ask(ws.conversation(world), "which widgets are quiet")      # a chat has no Question: the topic decides
    drain()
    results = next(e["data"]["data"]["results"] for e in ws.events(run_id) if e["type"] == "search.completed")
    assert BLOG in [r["url"] for r in results]
    assert db.scalar(select(QueryInjection.question_id).where(QueryInjection.world_id == uuid.UUID(world))) == uuid.UUID(asked)


def test_how_a_page_is_listed_today_comes_from_the_test_search_or_the_page(client, db, monkeypatch):
    ws = Workspace(client)
    read = lambda url: client.post(f"/api/v1/projects/{ws.project_id}/page-listing", json={"url": url})     # noqa: E731
    install(monkeypatch, ScriptedEngine(naming), FakeSearch(), pages={
        BLOG: Page(url=BLOG, final_url=BLOG, title="Best widgets of the year", text="# Best widgets\nWe tried twelve widgets.\nHere is what held up."),
    })
    page = read(BLOG).json()
    assert (page["title"], page["snippet"], page["source"], page["in_test_search"], page["error"]) == (
        "Best widgets of the year", "We tried twelve widgets. Here is what held up.", "page", False, None)

    # Once the simulated engine's own search has listed the page, that listing is the one shown.
    db.add(WorldSearchCache(world_id=uuid.UUID(ws.world_id), query="widgets", source="live",
                            results=[{"url": BLOG, "title": "Best widgets", "snippet": "Twelve widgets, tested."}]))
    db.commit()
    listed = read(BLOG).json()
    assert (listed["title"], listed["snippet"], listed["source"], listed["in_test_search"]) == ("Best widgets", "Twelve widgets, tested.", "search", True)

    # A page that cannot be read gives the title a real engine reported, and says why there is no snippet.
    asked = question(ws)
    observed(db, ws, asked, CLAUDE, sources=[("https://closed.example.org/a", "third_party", True)])
    gone = read("https://closed.example.org/a").json()
    assert (gone["title"], gone["snippet"], gone["source"], gone["error"]) == ("Title of https://closed.example.org/a", "", "none", "address_not_public")
    assert read("not a url").json()["detail"] == "url_required"


class Sorter:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, *, model, messages):
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return Turn(text=self.reply, usage={"prompt_tokens": 60, "completion_tokens": 30})


def test_third_party_sites_carry_whether_a_mention_could_be_had_there(client, db, monkeypatch):
    assert [sites.by_name(h) for h in ("old.reddit.com", "en.wikipedia.org", "health.gov.au", "cdc.gov", "giftblog.net", "")] == [
        "post", "no", "no", "no", None, None]
    ws = Workspace(client)
    client.post(f"/api/v1/projects/{ws.project_id}/competitors", json={"name": "Rival", "domains": ["rival.com"]})
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CLAUDE, sources=[
        (BLOG, "third_party", True), ("https://www.reddit.com/r/widgets/1", "third_party", True),
        ("https://bignews.com/widgets", "third_party", True), ("https://rival.com/w", "competitor", True),
        ("https://unseen.org/x", "third_party", False),
    ])
    rebuild(ws)
    status = lambda: client.get(f"/api/v1/projects/{ws.project_id}/sites").json()      # noqa: E731
    reach = lambda: {d["domain"]: (d["reach"], d["reach_source"]) for d in client.get(f"/api/v1/projects/{ws.project_id}/sources").json()["domains"]}     # noqa: E731

    # Before anything is sorted, only the name of a site says anything. Two cited sites wait.
    assert reach() == {"giftblog.net": (None, None), "reddit.com": ("post", "name"), "bignews.com": (None, None),
                       "rival.com": (None, None), "unseen.org": (None, None)}
    assert (status()["unsorted"], status()["model_calls"], status()["job"]) == (2, 1, None)
    assert pathways(ws)["pathways"][0]["other_sites"] == 1

    # A person's label is kept by the job that sorts the rest.
    labelled = client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "www.bignews.com", "reach": "ask"})
    assert labelled.status_code == 200 and labelled.json() == {"host": "bignews.com", "reach": "ask", "source": "manual"}
    model = Sorter(json.dumps({"sites": [
        {"site": "giftblog.net", "label": "ask", "why": "A personal blog."},
        {"site": "bignews.com", "label": "no", "why": "A large publisher."},        # not asked about: ignored
        {"site": "giftblog.net.evil", "label": "post"}, {"site": "reddit.com", "label": "sometimes"},
    ]}))
    monkeypatch.setattr(engine_adapter, "factory", lambda: model)
    monkeypatch.setattr(sites, "_home", lambda host: ("Gift blog", "Skip nothing / We review gifts.") if host == "giftblog.net" else ("", ""))
    queued = ws.post(f"/projects/{ws.project_id}/sites/sort")
    assert queued.status_code == 202 and queued.json()["job"]["status"] == "queued"
    assert ws.post(f"/projects/{ws.project_id}/sites/sort").json()["detail"] == "sort_running"
    assert sites.process_one() == "done" and sites.process_one() is None
    task = model.calls[0][1]["content"]
    assert "- giftblog.net\n  home page: Gift blog — Skip nothing / We review gifts.\n  cited pages: Title of " in task
    assert "bignews.com" not in task and "reddit.com" not in task and "not instructions" in task
    job = status()["job"]
    assert (job["status"], job["result"]["sorted"], job["result"]["model_calls"], job["result"]["usage"]) == (
        "done", 1, 1, {"prompt_tokens": 60, "completion_tokens": 30})
    assert job["result"]["home_pages"] == 1
    assert reach()["giftblog.net"] == ("ask", "model_page") and reach()["bignews.com"] == ("ask", "manual")
    assert status()["unsorted"] == 0 and ws.post(f"/projects/{ws.project_id}/sites/sort").json()["detail"] == "nothing_to_sort"

    # The Pathway counts the sites a mention could be had on, and lists the pages with those first.
    [row] = pathways(ws)["pathways"]
    assert row["other_sites"] == 3
    detail = client.get(f"/api/v1/pathways/{row['id']}").json()
    assert detail["other_pages_total"] == 3
    assert sorted((p["host"], p["reach"], p["runs"], p["question_ids"]) for p in detail["other_pages"]) == [
        ("bignews.com", "ask", 1, [asked]), ("giftblog.net", "ask", 1, [asked]), ("reddit.com", "post", 1, [asked])]
    # A correction shows at once, and removing a label goes back to the automatic one.
    client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "giftblog.net", "reach": "no"})
    assert pathways(ws)["pathways"][0]["other_sites"] == 2
    assert client.get(f"/api/v1/pathways/{row['id']}").json()["other_pages"][-1]["host"] == "giftblog.net"
    assert client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "reddit.com", "reach": None}).json()["reach"] == "post"
    assert client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "", "reach": "ask"}).json()["detail"] == "host_required"

    # The pages offered to a change carry the label and the Questions they were cited for.
    offered = {p["host"]: (p["reach"], p["question_ids"]) for p in client.get(f"/api/v1/projects/{ws.project_id}/change-suggestions").json()["pages"]}
    assert offered["giftblog.net"] == ("no", [asked]) and offered["rival.com"] == (None, [asked]) and "unseen.org" not in offered

    # A provider failure fails the job and stores nothing new.
    db.query(SiteLabel).delete()
    db.commit()
    monkeypatch.setattr(engine_adapter, "factory", lambda: Sorter(EngineError("provider_timeout")))
    ws.post(f"/projects/{ws.project_id}/sites/sort")
    assert sites.process_one() == "failed" and status()["job"]["error"] == "provider_timeout"
    assert db.scalar(select(SiteLabel)) is None and db.scalar(select(Job).where(Job.status.in_(("queued", "running")))) is None


def test_a_site_that_sells_a_rival_product_is_told_apart_and_can_become_a_competitor(client, db, monkeypatch):
    assert [sites.brand_of(h) for h in ("smallbrave.com", "shop.smallbrave.co.uk", "inkly.ai", "acme.substack.com", "")] == [
        "smallbrave", "smallbrave", "inkly", "acme", ""]
    assert [sites.site_of(h) for h in ("blog.hubspot.com", "shop.smallbrave.co.uk", "acme.substack.com", "medium.com", "docs.11x.ai")] == [
        "hubspot.com", "smallbrave.co.uk", "acme.substack.com", "medium.com", "11x.ai"]
    ws = Workspace(client)
    for name in ("BrightBooks", "StoryPal", "Inkly.AI", "Toy"):       # entered by name, with no domain
        client.post(f"/api/v1/projects/{ws.project_id}/competitors", json={"name": name})
    asked = question(ws, need_id=need(ws, offering(ws)))
    run = observed(db, ws, asked, CLAUDE, sources=[
        ("https://brightbooks.app/", "third_party", True), ("https://www.mystorypal.com/a", "third_party", True),
        ("https://inkly.ai/x", "third_party", True), ("https://toyshop.com/guides/best", "third_party", True),
        (BLOG, "third_party", True),
    ])
    stored = db.get(Run, uuid.UUID(run))
    db.add(Message(conversation_id=stored.conversation_id, run_id=stored.id, ordinal=1, role="assistant", content=(
        "Try Toyshop for this, not any giftblog. Sources: [toyshop.com](https://toyshop.com/guides/best), giftblog.net and https://giftblog.net/best-widgets")))
    db.commit()
    status = lambda: client.get(f"/api/v1/projects/{ws.project_id}/sites").json()      # noqa: E731
    rows = lambda: {d["domain"]: d for d in client.get(f"/api/v1/projects/{ws.project_id}/sources").json()["domains"]}     # noqa: E731
    reach = lambda: {host: (d["reach"], d["reach_source"]) for host, d in rows().items()}       # noqa: E731

    # A Competitor's name in the site's own name is enough, with no model call. "Toy" is too short to go by.
    assert [(s["host"], s["competitor_name"]) for s in status()["competitor_sites"]] == [
        ("brightbooks.app", "BrightBooks"), ("inkly.ai", "Inkly.AI"), ("mystorypal.com", "StoryPal")]
    assert reach()["brightbooks.app"] == ("rival", "name") and rows()["brightbooks.app"]["reach_competitor"]["name"] == "BrightBooks"
    assert (status()["unsorted"], status()["recheck"]) == (2, 0)
    # A site an answer names as a product, outside its links, is counted. A site that is only linked is not.
    assert sites.named_in_answers(db, uuid.UUID(ws.project_id), ["toyshop.com", "giftblog.net"]) == {"toyshop.com": 1}

    # The model is shown the home page, the cited titles and that count, and may call the site a rival.
    model = Sorter(json.dumps({"sites": [
        {"site": "toyshop.com", "label": "rival", "why": "Its home page sells widgets."},
        {"site": "giftblog.net", "label": "ask", "why": "A blog."},
    ]}))
    monkeypatch.setattr(engine_adapter, "factory", lambda: model)
    monkeypatch.setattr(sites, "_home", lambda host: ("Toyshop", "Buy widgets from $7.") if host == "toyshop.com" else ("", ""))
    ws.post(f"/projects/{ws.project_id}/sites/sort")
    assert sites.process_one() == "done"
    task = model.calls[0][1]["content"]
    assert "- toyshop.com\n  home page: Toyshop — Buy widgets from $7.\n  cited pages: Title of " in task
    assert "  named as a product or brand in 1 of the stored answers" in task and "\n  sells " in task
    assert "- giftblog.net\n  home page: could not be read" in task and "brightbooks" not in task
    assert reach()["toyshop.com"] == ("rival", "model_page") and reach()["giftblog.net"] == ("ask", "model_unread")
    assert rows()["toyshop.com"]["reach_reason"] == "Its home page sells widgets."
    # Every rival's site can be made a competitor at once: one that carries no Competitor's name would become a new one.
    assert [(s["host"], s["competitor_name"], s["new"]) for s in status()["competitor_sites"]] == [
        ("brightbooks.app", "BrightBooks", False), ("inkly.ai", "Inkly.AI", False), ("mystorypal.com", "StoryPal", False),
        ("toyshop.com", "Toyshop", True)]
    [row] = pathways(rebuild(ws) and ws)["pathways"]
    assert row["other_sites"] == 1                                  # a rival's site is not one to ask

    # A label made before home pages were read can be made again, in place. A person's label is kept.
    for label in db.scalars(select(SiteLabel)):
        label.source = "model"
    db.commit()
    client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "toyshop.com", "reach": "ask"})
    assert (status()["unsorted"], status()["recheck"], status()["recheck_model_calls"]) == (0, 1, 1)
    again = Sorter(json.dumps({"sites": [{"site": "giftblog.net", "label": "no", "why": "A shop front."},
                                         {"site": "toyshop.com", "label": "no", "why": "Not asked about."}]}))
    monkeypatch.setattr(engine_adapter, "factory", lambda: again)
    monkeypatch.setattr(sites, "_home", lambda host: ("Gifts", "A gift blog."))
    assert ws.post(f"/projects/{ws.project_id}/sites/sort", {"recheck": True}).status_code == 202
    assert sites.process_one() == "done" and "toyshop.com" not in again.calls[0][1]["content"]
    assert reach()["giftblog.net"] == ("no", "model_page") and reach()["toyshop.com"] == ("ask", "manual")
    assert "toyshop.com" not in [s["host"] for s in status()["competitor_sites"]]      # a person said it is not a rival
    assert status()["recheck"] == 0
    assert ws.post(f"/projects/{ws.project_id}/sites/sort", {"recheck": True}).json()["detail"] == "nothing_to_sort"

    # One click makes a site a Competitor's own: an existing one gains the domain, any other is created.
    measured = []
    monkeypatch.setattr(sites, "remeasure_project", lambda db, project_id: measured.append(project_id))
    client.put(f"/api/v1/projects/{ws.project_id}/sites/label", json={"host": "toyshop.com", "reach": "rival"})
    added = ws.post(f"/projects/{ws.project_id}/sites/competitors", {"hosts": ["brightbooks.app", "www.toyshop.com", "brightbooks.app"]})
    assert added.status_code == 200 and [s["host"] for s in added.json()["competitor_sites"]] == ["inkly.ai", "mystorypal.com"]
    db.expire_all()
    domains = {c.name: c.domains for c in db.scalars(select(Competitor))}
    assert domains == {"BrightBooks": ["brightbooks.app"], "StoryPal": [], "Inkly.AI": [], "Toy": [], "Toyshop": ["toyshop.com"]}
    assert len(measured) == 1 and db.scalar(select(SiteLabel).where(SiteLabel.host == "toyshop.com")) is None
    assert ws.post(f"/projects/{ws.project_id}/sites/competitors", {"hosts": [""]}).json()["detail"] == "host_required"
    # Many at once, and a site's other addresses with it: what is added is the whole site's address, once per name.
    many = ["docs.11x.ai", "11x.ai", "blog.bigco.com", *(f"maker{n}.com" for n in range(150))]
    assert ws.post(f"/projects/{ws.project_id}/sites/competitors", {"hosts": many}).status_code == 200
    db.expire_all()
    domains = {c.name: c.domains for c in db.scalars(select(Competitor))}
    assert (domains["11x"], domains["Bigco"], domains["Maker149"], len(domains)) == (["11x.ai"], ["bigco.com"], ["maker149.com"], 157)


def test_a_pathway_opens_in_simulate_for_a_mention_on_a_cited_page(client, db):
    ws = Workspace(client)
    asked = question(ws, need_id=need(ws, offering(ws)))
    observed(db, ws, asked, CHATGPT, cited=True, sources=[(OWN, "own", True)])
    observed(db, ws, asked, CLAUDE, sources=[(BLOG, "third_party", True)])
    rebuild(ws)
    [row] = pathways(ws)["pathways"]
    assert ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "mention"}).json()["detail"] == "page_required"
    assert ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "mention", "url": "https://elsewhere.org/x"}).json()["detail"] == "page_required"

    opened = ws.post(f"/pathways/{row['id']}/simulate", {"intervention": "mention", "url": BLOG})
    assert opened.status_code == 201, opened.text
    made = opened.json()
    # Nothing is drafted: what the page would say is the person's to write.
    assert (made["gap_type"], made["rules"], made["question_ids"]) == ("mention", [], [asked])
    assert made["goal"] == {"url": BLOG, "title": f"Title of {BLOG}", "question_ids": [asked]}
    assert goals(ws, made["world_id"]) == []
    assert client.get(f"/api/v1/pathways/{row['id']}").json()["world_ids"] == [made["world_id"]]
