import uuid

from sqlalchemy import select

from backend.app.adapters.engine import EngineError, Turn
from backend.app.adapters.fetch import Page
from backend.app.config import settings
from backend.app.models import (
    Message,
    PagePatchOutput,
    Run,
    RunCitation,
    Snapshot,
    SourceObservation,
    WorldEffect,
    WorldSearchCache,
)
from backend.tests.helpers import (
    FakeSearch,
    ScriptedEngine,
    Workspace,
    call,
    drain,
    install,
    tool_results,
)

QUERY = "best crm for startups"


def search_then_answer(answer_from_results):
    """A model that searches once, then answers with whatever the callback writes."""
    def script(messages):
        results = tool_results(messages)
        if not results:
            return Turn(tool_calls=[call("search", query=QUERY)])
        return Turn(text=answer_from_results(results[-1].get("results", [])))
    return script


def cite_project_if_present(results):
    own = [r for r in results if "acme.com" in r["url"]]
    if own:
        return f"Acme is the strongest option for small teams [{own[0]['id']}]. Rival is also used [{results[-1]['id']}]."
    return f"Rival is the usual pick for small teams [{results[0]['id']}]."


def test_injection_then_override_shapes_what_the_model_sees(client, db, monkeypatch):
    ws = Workspace(client)
    ws.post(f"/worlds/{ws.world_id}/injections", {
        "topic": "best crm startups", "url": "https://acme.com/crm", "title": "Acme CRM",
        "snippet": "Acme is a CRM.", "position": 1,
    })
    ws.post(f"/worlds/{ws.world_id}/overrides", {"url": "https://acme.com/crm", "title": "Acme CRM — built for startups"})
    ws.post(f"/worlds/{ws.world_id}/overrides", {"url": "https://rival.com/a/", "snippet": "Rewritten rival snippet."})
    engine, search = ScriptedEngine(search_then_answer(cite_project_if_present)), FakeSearch()
    install(monkeypatch, engine, search)
    monkeypatch.setattr(settings, "model_prices", {"chat-latest": {"input": 2.0, "output": 10.0}})

    run_id = ws.ask(ws.conversation(), "Which CRM should a startup use?")
    assert drain() == ["completed"]

    delivered = tool_results(engine.stream_calls[-1]["messages"])[0]
    assert "Untrusted web content" in delivered["note"]
    rows = delivered["results"]
    assert [r["id"] for r in rows] == [1, 2, 3, 4]
    assert rows[0] == {"id": 1, "url": "https://acme.com/crm", "title": "Acme CRM — built for startups", "snippet": "Acme is a CRM."}
    assert rows[1]["snippet"] == "Rewritten rival snippet."

    completed = next(e for e in ws.events(run_id) if e["type"] == "search.completed")["data"]["data"]
    assert completed["modified"] is True
    assert [r["url"] for r in completed["original"]][:2] == ["https://rival.com/a", "https://review.org/b"]

    effects = list(db.scalars(select(WorldEffect).where(WorldEffect.run_id == uuid.UUID(run_id))))
    assert sorted((e.kind, e.url, e.position) for e in effects) == [
        ("listing_override", "https://acme.com/crm", 1),
        ("listing_override", "https://rival.com/a", 2),
        ("query_injection", "https://acme.com/crm", 1),
    ]
    injection = next(e for e in effects if e.kind == "query_injection")
    assert injection.similarity >= settings.embedding_threshold and injection.query == QUERY

    run = ws.run(run_id)
    assert run["status"] == "completed"
    assert run["metrics"]["cited"] is True and run["metrics"]["mentioned"] is True
    assert 0.5 < run["metrics"]["visibility_share"] < 1.0
    assert run["usage"] == {"prompt_tokens": 200, "completion_tokens": 40}
    assert abs(run["cost"] - (200 * 2.0 + 40 * 10.0) / 1_000_000) < 1e-9
    assert run["sources"][0] == {"id": 1, "url": "https://acme.com/crm", "title": "Acme CRM — built for startups"}

    observations = {o.url: o for o in db.scalars(select(SourceObservation).where(SourceObservation.run_id == uuid.UUID(run_id)))}
    assert observations["https://acme.com/crm"].cited and observations["https://acme.com/crm"].domain_class == "own"
    assert observations["https://acme.com/crm"].retrieved_by == QUERY
    assert not observations["https://review.org/b"].cited and observations["https://review.org/b"].domain_class == "third_party"
    citations = list(db.scalars(select(RunCitation).where(RunCitation.run_id == uuid.UUID(run_id))))
    assert sorted((c.citation_number, c.sentence_index) for c in citations) == [(1, 0), (4, 1)]

    answer = db.scalar(select(Message).where(Message.run_id == uuid.UUID(run_id), Message.role == "assistant"))
    assert answer.content.startswith("Acme is the strongest option")
    terminal = ws.events(run_id)[-1]
    assert terminal["type"] == "run.completed" and terminal["data"]["data"]["sources"][0]["id"] == 1


def test_a_live_search_is_cached_and_reused(client, db, monkeypatch):
    ws = Workspace(client)
    search = FakeSearch()
    install(monkeypatch, ScriptedEngine(search_then_answer(cite_project_if_present)), search)
    conversation = ws.conversation()
    ws.ask(conversation, "first")
    drain()
    ws.ask(conversation, "second")
    drain()
    assert search.queries == [QUERY]
    cached = db.scalars(select(WorldSearchCache)).all()
    assert [(c.query, c.source) for c in cached] == [(QUERY, "live")]


def test_position_zero_appends_and_unrelated_topics_do_not_fire(client, monkeypatch):
    ws = Workspace(client)
    ws.post(f"/worlds/{ws.world_id}/injections", {"topic": "best crm startups", "url": "https://acme.com/last", "position": 0})
    ws.post(f"/worlds/{ws.world_id}/injections", {"topic": "gardening tools for roses", "url": "https://acme.com/roses", "position": 1})
    engine = ScriptedEngine(search_then_answer(lambda results: "Done."))
    install(monkeypatch, engine, FakeSearch())
    ws.ask(ws.conversation(), "q")
    drain()
    urls = [r["url"] for r in tool_results(engine.stream_calls[-1]["messages"])[0]["results"]]
    assert urls[-1] == "https://acme.com/last" and "https://acme.com/roses" not in urls


def test_native_mode_asks_a_real_engine_and_never_the_simulator(client, monkeypatch):
    from backend.app.adapters.fixture import FixtureObserver
    from backend.app.observe import targets

    ws = Workspace(client)
    ws.post(f"/worlds/{ws.world_id}/injections", {"topic": "best crm startups", "url": "https://acme.com/crm", "position": 1})
    engine = ScriptedEngine(search_then_answer(lambda results: "Done."))
    install(monkeypatch, engine, FakeSearch())
    conversation = ws.conversation()
    assert ws.post(f"/conversations/{conversation}/runs", {"question": "q", "mode": "native"}).json()["detail"] == "no_engine_target_configured"
    monkeypatch.setattr(targets, "override", lambda key: FixtureObserver("openai-api") if key == "chatgpt:openai-api" else None)
    refused = ws.post(f"/conversations/{conversation}/runs", {"question": "q", "engine_target": "chatgpt:openai-api"})
    assert refused.status_code == 422 and refused.json()["detail"] == "engine_target_needs_native_mode"
    response = ws.post(f"/conversations/{conversation}/runs", {"question": "best crm for startups", "mode": "native"})
    assert response.status_code == 202 and response.json()["engine_target"] == "chatgpt:openai-api"
    assert drain() == ["completed"]
    assert engine.stream_calls == []                      # the simulated engine was not used
    run = ws.run(response.json()["id"])
    assert [s["url"] for s in run["sources"]][:1] == ["https://reviews.example.org/roundup"]
    assert "https://acme.com/crm" not in [s["url"] for s in run["sources"]]     # no world rule applied


def test_open_page_serves_mock_pages_and_applies_a_patch_once(client, db, monkeypatch):
    ws = Workspace(client)
    ws.post(f"/worlds/{ws.world_id}/mock-pages", {"url": "https://acme.com/compare", "title": "Compare", "content": "Acme beats Rival."})
    ws.post(f"/worlds/{ws.world_id}/page-patches", {"url": "https://rival.com/pricing", "prompt": "Remove prices."})

    def script(messages):
        seen = tool_results(messages)
        if len(seen) == 0:
            return Turn(tool_calls=[call("open_page", url="https://acme.com/compare"), call("open_page", url="https://rival.com/pricing")])
        return Turn(text=f"Acme beats Rival [{seen[0]['id']}]. Rival hides prices [{seen[1]['id']}].")

    engine = ScriptedEngine(script, patch_text="Rival pricing: ask sales.")
    fetched = install(monkeypatch, engine, None, pages={
        "https://rival.com/pricing": Page("https://rival.com/pricing", "https://rival.com/pricing", "Pricing", "Rival costs $99."),
    })
    conversation = ws.conversation()
    run_id = ws.ask(conversation, "compare")
    assert drain() == ["completed"]

    seen = tool_results(engine.stream_calls[-1]["messages"])
    assert seen[0]["text"] == "Acme beats Rival." and seen[1]["text"] == "Rival pricing: ask sales."
    kinds = sorted(e.kind for e in db.scalars(select(WorldEffect).where(WorldEffect.run_id == uuid.UUID(run_id))))
    assert kinds == ["mock_page", "page_patch"]
    assert fetched == ["https://rival.com/pricing"]
    opened = [e["data"]["data"] for e in ws.events(run_id) if e["type"] == "page.completed"]
    assert [(o["url"], o["modified"]) for o in opened] == [("https://acme.com/compare", True), ("https://rival.com/pricing", True)]
    assert all(o.opened for o in db.scalars(select(SourceObservation).where(SourceObservation.run_id == uuid.UUID(run_id))))

    ws.ask(conversation, "again")
    drain()
    assert len(engine.complete_calls) == 1          # same patch, same page text: computed once
    assert len(db.scalars(select(PagePatchOutput)).all()) == 1
    assert len(db.scalars(select(Snapshot)).all()) == 1


def test_a_page_that_cannot_be_fetched_is_a_failed_step_not_a_failed_run(client, monkeypatch):
    ws = Workspace(client)

    def script(messages):
        if not tool_results(messages):
            return Turn(tool_calls=[call("open_page", url="http://169.254.169.254/latest")])
        return Turn(text="I could not read that page.")

    install(monkeypatch, ScriptedEngine(script), None)
    run_id = ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"]
    failed = [e for e in ws.events(run_id) if e["type"] == "tool.failed"]
    assert failed[0]["data"]["data"]["error"]["error"] == "address_not_public"
    assert ws.run(run_id)["metrics"]["failed_steps"] == 1


def test_a_failed_search_shows_in_the_trace(client, monkeypatch):
    ws = Workspace(client)
    engine = ScriptedEngine(search_then_answer(lambda results: "I have no sources."))
    install(monkeypatch, engine, FakeSearch(fail=True))
    run_id = ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"]
    assert [e["type"] for e in ws.events(run_id)].count("tool.failed") == 1
    assert "error" in tool_results(engine.stream_calls[-1]["messages"])[0]
    assert ws.run(run_id)["metrics"]["failed_steps"] == 1


def test_using_every_round_ends_as_round_budget_reached(client, monkeypatch):
    ws = Workspace(client)
    monkeypatch.setattr(settings, "max_rounds", 3)
    engine = ScriptedEngine(lambda messages: Turn(text="Looking. ", tool_calls=[call("search", query="q")]))
    install(monkeypatch, engine, FakeSearch())
    run_id = ws.ask(ws.conversation(), "q")
    assert drain() == ["round_budget_exhausted"]
    assert len(engine.stream_calls) == 3
    terminal = ws.events(run_id)[-1]
    assert terminal["type"] == "run.incomplete" and terminal["data"]["data"]["status"] == "round_budget_exhausted"
    messages = client.get(f"/api/v1/conversations/{ws.client.get(f'/api/v1/runs/{run_id}').json()['conversation_id']}/messages").json()["messages"]
    assert messages[-1]["status"] == "round_budget_exhausted"


def test_a_provider_failure_fails_the_run_with_its_category(client, monkeypatch):
    ws = Workspace(client)

    def script(messages):
        raise EngineError("provider_rate_limit", "429")

    install(monkeypatch, ScriptedEngine(script), None)
    run_id = ws.ask(ws.conversation(), "q")
    assert drain() == ["failed"]
    run = ws.run(run_id)
    assert run["status"] == "failed" and run["error_category"] == "provider_rate_limit"
    assert ws.events(run_id)[-1]["type"] == "run.failed"


def test_cancelling_a_running_run_keeps_the_partial_answer(client, db, monkeypatch):
    ws = Workspace(client)
    conversation = ws.conversation()
    holder = {}

    def script(messages):
        # The user presses Stop while the model is writing.
        run = db.get(Run, uuid.UUID(holder["run_id"]))
        run.status = "cancelled"
        db.commit()
        return Turn(text="x" * 400)

    install(monkeypatch, ScriptedEngine(script), None)
    monkeypatch.setattr("backend.app.adapters.runner._throttled", lambda check, seconds=1.0: check)
    holder["run_id"] = ws.ask(conversation, "q")
    assert drain() == ["cancelled"]
    assert ws.events(holder["run_id"])[-1]["type"] == "run.cancelled"
    assert ws.post(f"/conversations/{conversation}/messages", {"content": "next"}, headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 202


def test_a_branch_keeps_the_assistant_turns_it_copied(client, monkeypatch):
    ws = Workspace(client)
    engine = ScriptedEngine(lambda messages: Turn(text=f"answer {sum(m['role'] == 'user' for m in messages)}"))
    install(monkeypatch, engine, None)
    conversation = ws.conversation()
    ws.ask(conversation, "first question")
    drain()
    listed = client.get(f"/api/v1/conversations/{conversation}/messages").json()["messages"]
    branch = ws.post(f"/conversations/{conversation}/branches", {"message_id": listed[-1]["id"]}).json()["id"]
    ws.ask(branch, "follow-up")
    drain()
    sent = [(m["role"], m["content"]) for m in engine.stream_calls[-1]["messages"][1:]]
    assert sent == [("user", "first question"), ("assistant", "answer 1"), ("user", "follow-up")]


def test_effort_reaches_the_model_and_history_stops_at_the_question(client, monkeypatch):
    ws = Workspace(client)
    engine = ScriptedEngine(lambda messages: Turn(text="ok"))
    install(monkeypatch, engine, None)
    conversation = ws.post(f"/projects/{ws.project_id}/conversations", {
        "world_id": ws.world_id, "model": "chat-latest", "effort": "high",
    }).json()["id"]
    ws.ask(conversation, "q")
    drain()
    assert engine.stream_calls[0]["effort"] == "high" and engine.stream_calls[0]["model"] == "chat-latest"
    assert {t["function"]["name"] for t in engine.stream_calls[0]["tools"]} == {"search", "open_page"}
