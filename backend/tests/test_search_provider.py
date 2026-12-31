"""The simulated engine's search through OpenAI's own web search. Nothing here reaches the network."""
import uuid

import pytest
from sqlalchemy import select

from backend.app.adapters import fetch as fetch_adapter
from backend.app.adapters import search as search_adapter
from backend.app.adapters.engine import Turn
from backend.app.adapters.fetch import FetchError, Page
from backend.app.adapters.search import (
    SEARCH_INCLUDE,
    OpenAISearch,
    SearchError,
    TavilySearch,
    clean_url,
    passages,
    with_results,
)
from backend.app.config import settings
from backend.app.models import Run, WorldSearchCache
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

QUERY = "best crm for startups"
LONG = "A small team needs a crm that stays out of the way. " * 6


MARKED = "\ue200cite\ue202turn790006search{n}\ue201 [wordlim: 200] Published: 6.7 years ago; Crawled: today; {text}"


def body(*urls, tokens=11000, results=None):
    """A Responses body as OpenAI returns one for a single search: the addresses, and with
    `results` the title and snippet the search gave for some of them."""
    call = {"type": "web_search_call", "status": "completed",
            "action": {"type": "search", "query": QUERY, "queries": [QUERY], "sources": [{"type": "url", "url": url} for url in urls]}}
    if results is not None:
        call["results"] = [
            {"type": "text_result", "url": url, "title": title, "snippet": snippet} for url, title, snippet in results
        ]
    return {
        "output": [
            call,
            {"type": "message", "content": [{"type": "output_text", "text": "done"}]},
        ],
        "usage": {"input_tokens": tokens, "output_tokens": 5, "total_tokens": tokens + 5},
    }


def page(url, title="", text=LONG):
    return Page(url=url, final_url=url, title=title, text=text)


def pages(monkeypatch, found):
    """`found` maps a URL to a Page or to the reason it cannot be fetched."""
    asked = []

    def fake(url):
        asked.append(url)
        got = found.get(url, "http_status")
        if isinstance(got, str):
            raise FetchError(got)
        return got

    monkeypatch.setattr(fetch_adapter, "fetch_document", fake)
    return asked


def searching(answer="Done."):
    def script(messages):
        return Turn(text=answer) if tool_results(messages) else Turn(tool_calls=[call("search", query=QUERY)])
    return script


def test_the_listed_pages_are_read_in_order_and_unreadable_ones_are_left_out(monkeypatch):
    fetched = pages(monkeypatch, {
        "https://reviews.example.org/crm": page("https://reviews.example.org/crm", "CRM reviews"),
        "https://guide.example.com/report.pdf#page=2": "unreadable_pdf",
        "https://app.example.net/": page("https://app.example.net/", "App", "Enable JavaScript."),
        "https://plain.example.io/notes?id=7": page("https://plain.example.io/notes?id=7"),
    })
    asked = []
    search = OpenAISearch(ask=lambda query: asked.append(query) or body(
        "https://reviews.example.org/crm?utm_source=openai",
        "https://guide.example.com/report.pdf#page=2",
        "https://guide.example.com/report.pdf#page=9",          # the same file again
        "https://app.example.net/",
        "https://plain.example.io/notes?id=7&utm_source=openai",
        "https://blocked.example.org/",
    ))
    rows = search.search(QUERY)

    assert asked == [QUERY]
    assert [(r["url"], r["title"]) for r in rows] == [
        ("https://reviews.example.org/crm", "CRM reviews"), ("https://plain.example.io/notes?id=7", "plain.example.io"),
    ]
    assert all("small team needs a crm" in r["snippet"] for r in rows)
    assert sorted(fetched) == sorted([
        "https://reviews.example.org/crm", "https://guide.example.com/report.pdf#page=2", "https://app.example.net/",
        "https://plain.example.io/notes?id=7", "https://blocked.example.org/",
    ])
    assert search_adapter.run_stats(search) == {
        "search_provider": "openai", "search_model": settings.observe_openai_model,
        "search_usage": {"prompt_tokens": 11000, "completion_tokens": 5},
        "search_pages": {"tried": 5, "unreadable": 3}, "search_snippets": {"given": 0, "cut": 2},
    }


def test_a_result_is_listed_with_the_title_and_snippet_the_search_gave_and_its_page_is_not_fetched(monkeypatch):
    fetched = pages(monkeypatch, {})
    search = OpenAISearch(ask=lambda query: body(
        "https://reviews.example.org/crm?utm_source=openai", "https://blocked.example.org/",
        results=[
            ("https://reviews.example.org/crm?utm_source=openai", "CRM\nreviews  ", MARKED.format(n=0, text="Six crms compared. ... The cheapest is free.")),
            ("https://blocked.example.org/", "", "\ue200cite\ue202turn790006search1\ue201 [wordlim: 200] Published: 2.8 years ago; A page nobody can fetch."),
            ("https://reviews.example.org/crm", "The same page again", "Not used."),
        ],
    ))
    assert search.search(QUERY) == [
        {"url": "https://reviews.example.org/crm", "title": "CRM reviews", "snippet": "Six crms compared. ... The cheapest is free.",
         "published": "6.7 years ago"},
        {"url": "https://blocked.example.org/", "title": "blocked.example.org", "snippet": "A page nobody can fetch.",
         "published": "2.8 years ago"},
    ]
    assert fetched == []
    stats = search_adapter.run_stats(search)
    assert stats["search_pages"] == {"tried": 0, "unreadable": 0} and stats["search_snippets"] == {"given": 2, "cut": 0}


def test_a_page_the_search_gave_no_snippet_for_is_read_as_before(monkeypatch):
    fetched = pages(monkeypatch, {"https://plain.example.io/notes": page("https://plain.example.io/notes", "Notes")})
    search = OpenAISearch(ask=lambda query: body(
        "https://plain.example.io/notes", "https://reviews.example.org/crm", "https://gone.example.net/",
        results=[
            ("https://reviews.example.org/crm", "CRM reviews", "Six crms compared."),
            ("https://plain.example.io/notes", "Notes from the search", "\ue200cite\ue202turn1search0\ue201 [wordlim: 200] "),
            ("https://third.example.org/", "", "A third page."),
        ],
    ))
    rows = search.search(QUERY)
    # The addresses' order is kept, whatever order the results come in. A page only a result names comes last.
    assert [(r["url"], r["title"]) for r in rows] == [
        ("https://plain.example.io/notes", "Notes from the search"), ("https://reviews.example.org/crm", "CRM reviews"),
        ("https://third.example.org/", "third.example.org"),
    ]
    assert "small team needs a crm" in rows[0]["snippet"] and rows[1]["snippet"] == "Six crms compared."
    assert sorted(fetched) == ["https://gone.example.net/", "https://plain.example.io/notes"]
    stats = search_adapter.run_stats(search)
    assert stats["search_pages"] == {"tried": 2, "unreadable": 1} and stats["search_snippets"] == {"given": 2, "cut": 1}


def test_the_simulated_engine_is_told_a_pages_age_as_the_search_stated_it(client, db, monkeypatch):
    ws = Workspace(client)
    engine = ScriptedEngine(searching())
    install(monkeypatch, engine)
    pages(monkeypatch, {})
    monkeypatch.setattr(search_adapter, "factory", lambda: OpenAISearch(ask=lambda query: body(
        "https://reviews.example.org/crm", "https://undated.example.org/",
        results=[
            ("https://reviews.example.org/crm", "CRM reviews", MARKED.format(n=0, text="Six crms compared.")),
            ("https://undated.example.org/", "No date", "\ue200cite\ue202turn0search1\ue201 [wordlim: 200] Crawled: today; A page with no date."),
        ],
    )))

    ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"]
    assert tool_results(engine.stream_calls[-1]["messages"])[0]["results"] == [
        {"id": 1, "url": "https://reviews.example.org/crm", "title": "CRM reviews", "snippet": "Six crms compared.", "published": "6.7 years ago"},
        {"id": 2, "url": "https://undated.example.org/", "title": "No date", "snippet": "A page with no date."},
    ]
    # The age is kept with the saved search, so a later run is told the same.
    [saved] = db.scalars(select(WorldSearchCache)).all()
    assert [r.get("published") for r in saved.results] == ["6.7 years ago", None]


def test_a_reworded_listing_keeps_the_pages_age_and_an_added_page_has_none():
    from types import SimpleNamespace

    from backend.app.services.rules import apply_search_rules

    raw = [{"url": "https://reviews.example.org/crm", "title": "CRM reviews", "snippet": "Six crms compared.", "published": "6.7 years ago"},
           {"url": "https://plain.example.io/", "title": "Plain", "snippet": "No age."}]
    override = SimpleNamespace(id=uuid.uuid4(), url="https://reviews.example.org/crm", title="", snippet="Reworded.")
    added = SimpleNamespace(id=uuid.uuid4(), url="https://you.example.com/", title="You", snippet="Yours.", position=1,
                            topic_embedding=[1.0], created_at=0, question_id=None)
    rows, _, modified = apply_search_rules(QUERY, raw, [added], [override], embed=lambda text: [1.0], threshold=0.4, limit=10)
    assert modified and [(r["url"], r["snippet"], r.get("published")) for r in rows] == [
        ("https://you.example.com/", "Yours.", None), ("https://reviews.example.org/crm", "Reworded.", "6.7 years ago"),
        ("https://plain.example.io/", "No age.", None),
    ]


def test_a_model_that_cannot_report_its_results_is_asked_for_the_addresses_alone():
    import httpx
    import openai

    def refused(message):
        return openai.BadRequestError(message, response=httpx.Response(400, request=httpx.Request("POST", "https://api.example/")), body=None)

    asked = []

    def create(**request):
        asked.append(request["include"])
        if SEARCH_INCLUDE[1] in request["include"]:
            raise refused("This model cannot include that.")
        return "answer"

    assert with_results(create, model="m") == "answer" and asked == [SEARCH_INCLUDE, SEARCH_INCLUDE[:1]]

    # A request that is wrong for another reason is refused both times.
    def broken(**request):
        asked.append(request["include"])
        raise refused("Unknown parameter: 'input'.")

    with pytest.raises(openai.BadRequestError):
        with_results(broken, model="m")
    assert asked[2:] == [SEARCH_INCLUDE, SEARCH_INCLUDE[:1]]


def test_no_more_results_are_returned_than_a_search_delivers_and_spares_fill_the_gaps(monkeypatch):
    urls = [f"https://site{n}.example.org/" for n in range(30)]
    fetched = pages(monkeypatch, {url: page(url) for url in urls[2:]})         # the first two cannot be read
    rows = OpenAISearch(ask=lambda query: body(*urls)).search(QUERY)
    assert len(rows) == settings.search_results_delivered and rows[0]["url"] == urls[2]
    assert len(fetched) == settings.search_results_delivered + settings.search_results_delivered // 2 + 1


def test_a_search_that_fails_or_lists_nothing(monkeypatch):
    pages(monkeypatch, {})
    assert OpenAISearch(ask=lambda query: {"output": [], "usage": {}}).search(QUERY) == []

    def broken(query):
        raise TimeoutError("no answer")

    with pytest.raises(SearchError):
        OpenAISearch(ask=broken).search(QUERY)


def test_tracking_is_dropped_from_an_address_and_nothing_else():
    assert clean_url("https://a.example/p?utm_source=openai") == "https://a.example/p"
    assert clean_url("https://a.example/p?id=3&utm_source=openai&utm_medium=x#top") == "https://a.example/p?id=3"
    assert clean_url("https://a.example/p?q=utm_source") == "https://a.example/p?q=utm_source"
    # Where in a PDF the search pointed is kept.
    assert clean_url("https://a.example/report.pdf?utm_source=openai#page=12") == "https://a.example/report.pdf#page=12"


def test_a_snippet_is_the_parts_of_the_page_closest_to_the_query():
    filler = "\n".join(f"Paragraph {n} is about something else entirely, such as gardening or the weather." for n in range(40))
    text = f"{filler}\nThe best crm for startups is one a founder sets up in an afternoon.\n{filler}"
    assert "best crm for startups is one a founder" in passages(text, QUERY)
    assert len(passages(text, QUERY)) < 1500
    # A menu that repeats the words loses to a sentence that uses them.
    menu = "Best CRM Startups Pricing Blog Careers Login Best Tools For Startups CRM Guides"
    assert passages(f"{menu}\n{filler}\nA crm for startups should take an afternoon to set up.\n{filler}", QUERY).count("Careers") == 0
    # Nothing matches: the page's opening stands in.
    assert passages(filler, "zzz qqq").startswith("Paragraph 0 is about")
    assert passages("", QUERY) == ""


def test_the_setting_chooses_the_provider_and_each_needs_its_own_key(monkeypatch):
    monkeypatch.setattr(settings, "search_api_key", "tavily-key")
    monkeypatch.setattr(settings, "openai_api_key", "")
    assert isinstance(search_adapter.get_search(), TavilySearch) and search_adapter.cache_source() == "live"
    monkeypatch.setattr(settings, "search_provider", "openai")
    assert search_adapter.get_search() is None and not search_adapter.configured()
    monkeypatch.setattr(settings, "openai_api_key", "openai-key")
    assert isinstance(search_adapter.get_search(), OpenAISearch) and search_adapter.cache_source() == "openai"


def test_a_run_records_which_search_it_used_and_what_the_search_spent(client, db, monkeypatch):
    ws = Workspace(client)
    install(monkeypatch, ScriptedEngine(searching()))
    pages(monkeypatch, {"https://reviews.example.org/crm": page("https://reviews.example.org/crm", "CRM reviews")})
    asked = []
    monkeypatch.setattr(search_adapter, "factory", lambda: OpenAISearch(
        ask=lambda query: asked.append(query) or body("https://reviews.example.org/crm?utm_source=openai")))
    monkeypatch.setattr(settings, "model_prices", {MODEL: {"input": 1.0, "output": 2.0}})

    conversation = ws.conversation()
    first = ws.ask(conversation, "first")
    assert drain() == ["completed"]
    run = db.get(Run, uuid.UUID(first))
    assert run.metrics["search_provider"] == "openai" and run.metrics["search_model"] == settings.observe_openai_model
    assert run.metrics["search_usage"] == {"prompt_tokens": 11000, "completion_tokens": 5}
    assert run.metrics["search_pages"] == {"tried": 1, "unreadable": 0}
    # The engine's own tokens stay as they were; the search's are added to the cost.
    assert run.usage == {"prompt_tokens": 200, "completion_tokens": 40}
    assert float(run.cost) == pytest.approx((200 + 40 * 2 + 11000 + 5 * 2) / 1_000_000)
    assert [(c.query, c.source) for c in db.scalars(select(WorldSearchCache))] == [(QUERY, "openai")]

    # The same search again is read from the cache: nothing is asked and nothing is spent.
    second = ws.ask(conversation, "second")
    assert drain() == ["completed"] and asked == [QUERY]
    again = db.get(Run, uuid.UUID(second))
    assert again.metrics["search_provider"] == "openai" and "search_usage" not in again.metrics
    assert float(again.cost) == pytest.approx((200 + 40 * 2) / 1_000_000)

    estimate = client.get(f"/api/v1/projects/{ws.project_id}/run-estimate?model={MODEL}").json()
    assert (estimate["runs_sampled"], estimate["prompt_tokens"], estimate["completion_tokens"]) == (2, 200 + 5500, 40 + 2)
    assert estimate["cost_per_run"] == pytest.approx((200 + 40 * 2 + 5500 + 2 * 2) / 1_000_000)


def test_results_cached_by_another_provider_are_searched_again_and_hand_made_ones_are_kept(client, db, monkeypatch):
    ws = Workspace(client)
    old = [{"url": "https://old.example.org/", "title": "Old", "snippet": "From the other provider."}]
    db.add(WorldSearchCache(world_id=uuid.UUID(ws.world_id), query=QUERY, results=old, source="live"))
    db.commit()
    engine = ScriptedEngine(searching())
    install(monkeypatch, engine)
    pages(monkeypatch, {"https://reviews.example.org/crm": page("https://reviews.example.org/crm", "CRM reviews")})
    asked = []
    monkeypatch.setattr(search_adapter, "factory", lambda: OpenAISearch(
        ask=lambda query: asked.append(query) or body("https://reviews.example.org/crm")))

    ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"] and asked == [QUERY]
    assert [r["url"] for r in tool_results(engine.stream_calls[-1]["messages"])[0]["results"]] == ["https://reviews.example.org/crm"]
    db.expire_all()
    [row] = db.scalars(select(WorldSearchCache)).all()
    assert row.source == "openai" and row.results[0]["url"] == "https://reviews.example.org/crm"

    # Back on the first provider, the copy OpenAI's search left is not reused either.
    other = FakeSearch()
    monkeypatch.setattr(search_adapter, "factory", lambda: other)
    ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"] and other.queries == [QUERY]
    db.expire_all()
    assert db.scalars(select(WorldSearchCache)).one().source == "live"

    # Results a person seeded by hand serve every provider and are never replaced.
    row = db.scalars(select(WorldSearchCache)).one()
    row.source, row.results = "manual", old
    db.commit()
    monkeypatch.setattr(search_adapter, "factory", lambda: OpenAISearch(ask=lambda query: asked.append(query) or body()))
    ws.ask(ws.conversation(), "q")
    assert drain() == ["completed"] and asked == [QUERY]
    assert [r["url"] for r in tool_results(engine.stream_calls[-1]["messages"])[0]["results"]] == ["https://old.example.org/"]
    db.expire_all()
    assert db.scalars(select(WorldSearchCache)).one().source == "manual"
