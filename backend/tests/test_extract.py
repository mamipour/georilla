"""Parsers for each engine target's raw response.

The OpenAI bodies in fixtures/ were recorded from the live API on 5 December
2026. The Claude and Perplexity bodies follow the providers' published
response shapes; neither has been recorded from a live call yet.
"""
import json
import pathlib

from backend.app.adapters.fixture import FixtureObserver
from backend.app.measure.citations import parse_answer, source_shares
from backend.app.observe.extract import clean_url, extract, extract_anthropic, extract_perplexity

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_openai_recorded_search_gives_queries_sources_and_markers():
    found = extract("openai-api", load("openai_searched.json"))
    assert found.status == "completed" and found.searched and found.search_calls == 1
    assert found.queries == ["King Arthur baking sourdough starter recipe day 1 113 grams feeding mold"]
    retrieved = [s for s in found.sources if s.retrieved]
    assert len(retrieved) >= 20 and all(s.retrieved_by == found.queries[0] for s in retrieved)
    cited = [s for s in found.sources if s.cited]
    assert len(cited) == 3 and all("kingarthurbaking.com" in s.url for s in cited)
    assert not any("utm_source" in s.url for s in found.sources)
    # The inline links the engine wrote are now [n] markers that name the cited sources.
    assert "utm_source=openai" not in found.text and "(https://" not in found.text
    for source in cited:
        assert f"[{source.number}]" in found.text
    shares = source_shares(parse_answer(found.text), set(found.registry()))
    assert set(shares) == {s.number for s in cited} and abs(sum(shares.values()) - 1) < 1e-9
    assert found.usage == {"prompt_tokens": 10719, "completion_tokens": 984}
    assert found.model == "chat-latest"


def test_openai_recorded_answer_without_search_is_reported_as_not_searched():
    found = extract("openai-api", load("openai_no_search.json"))
    assert found.status == "completed" and not found.searched
    assert found.queries == [] and found.sources == [] and len(found.text) > 1000


def test_fixture_bodies_parse_the_same_way_for_all_three_providers():
    question = "best crm for startups"
    for provider in ("openai-api", "anthropic-api", "perplexity-api"):
        found = extract(provider, FixtureObserver(provider).ask(question))
        # The scripted Perplexity fans out into a second search, as the real one does.
        follow = ["common mistakes to avoid with crm for startups"] if provider == "perplexity-api" else []
        assert found.queries == [question, *follow], provider
        assert [s.url for s in found.sources] == [
            "https://reviews.example.org/roundup", "https://guide.example.net/how-to-choose",
            "https://forum.example.com/thread/42",
        ], provider
        assert [s.cited for s in found.sources] == [True, True, False], provider
        assert all(s.retrieved and s.retrieved_by == question for s in found.sources), provider
        sentences = parse_answer(found.text)
        assert [s.numbers for s in sentences] == [(1,), (2,)], (provider, found.text)


def test_anthropic_documented_shape_with_a_failed_search_and_a_resumed_turn():
    raw = {"messages": [
        {"model": "claude-opus-5-5", "stop_reason": "pause_turn", "usage": {"input_tokens": 100, "output_tokens": 10},
         "content": [
             {"type": "text", "text": "I'll search for when Claude Shannon was born."},
             {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "claude shannon birth date"}},
             {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                 {"type": "web_search_result", "url": "https://en.wikipedia.org/wiki/Claude_Shannon", "title": "Claude Shannon - Wikipedia",
                  "encrypted_content": "Eqgf...", "page_age": "April 30, 2025"}]},
             {"type": "server_tool_use", "id": "srvtoolu_2", "name": "web_search", "input": {"query": "shannon petoskey"}},
             {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_2",
              "content": {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}},
         ]},
        {"model": "claude-opus-5-5", "stop_reason": "end_turn",
         "usage": {"input_tokens": 6039, "output_tokens": 931, "server_tool_use": {"web_search_requests": 1}},
         "content": [
             {"type": "text", "text": " Based on the search results, "},
             {"type": "text", "text": "Claude Shannon was born on April 30, 1916, in Petoskey, Michigan",
              "citations": [{"type": "web_search_result_location", "url": "https://en.wikipedia.org/wiki/Claude_Shannon",
                             "title": "Claude Shannon - Wikipedia", "encrypted_index": "Eo8B..", "cited_text": "Claude Elwood Shannon ..."}]},
             {"type": "text", "text": "."},
         ]},
    ]}
    found = extract_anthropic(raw)
    assert found.status == "completed" and found.search_calls == 2 and found.failed_searches == 1
    assert found.queries == ["claude shannon birth date", "shannon petoskey"]
    assert len(found.sources) == 1 and found.sources[0].cited and found.sources[0].retrieved_by == "claude shannon birth date"
    # What Claude wrote before its searches is a working note, not part of the answer.
    assert found.text == "Based on the search results, Claude Shannon was born on April 30, 1916, in Petoskey, Michigan[1]."
    assert found.usage == {"prompt_tokens": 6139, "completion_tokens": 941}
    assert extract_anthropic({"messages": [{"stop_reason": "refusal", "content": []}]}).status == "refused"


def test_anthropic_notes_between_searches_are_not_the_answer_and_their_citations_do_not_count():
    def search(call: str, query: str, url: str) -> list[dict]:
        return [
            {"type": "server_tool_use", "id": call, "name": "web_search", "input": {"query": query}},
            {"type": "web_search_tool_result", "tool_use_id": call, "content": [
                {"type": "web_search_result", "url": url, "title": "A page"}]},
        ]

    cite = [{"type": "web_search_result_location", "url": "https://first.example/a", "title": "A page"}]
    raw = {"messages": [{"model": "claude-opus-5-5", "stop_reason": "end_turn", "usage": {}, "content": [
        *search("s1", "acme stories", "https://first.example/a"),
        {"type": "text", "text": "Nothing on Acme directly. ", "citations": cite},
        {"type": "text", "text": "Try another search."},
        *search("s2", "acme app", "https://second.example/b"),
        {"type": "text", "text": "I couldn't find any product called Acme."},
    ]}]}
    found = extract_anthropic(raw)
    assert found.text == "I couldn't find any product called Acme."
    assert [(s.url, s.retrieved, s.cited) for s in found.sources] == [
        ("https://first.example/a", True, False), ("https://second.example/b", True, False),
    ]
    assert found.queries == ["acme stories", "acme app"]

    # A turn cut off after its last search has no answer after it: what was written is kept, so the run is not empty.
    cut = {"messages": [{"model": "claude-opus-5-5", "stop_reason": "max_tokens", "usage": {}, "content": [
        {"type": "text", "text": "Acme is a story app. ", "citations": cite},
        *search("s1", "acme stories", "https://first.example/a"),
    ]}]}
    kept = extract_anthropic(cut)
    assert kept.text == "Acme is a story app. [1]" and kept.status == "incomplete" and kept.sources[0].cited


def test_perplexity_documented_shape_with_a_passage_citation_and_reported_cost():
    text = "Canberra is the capital of Australia. It was founded in 1913."
    raw = {"status": "completed", "model": "perplexity/sonar", "output": [
        {"type": "search_results", "queries": ["capital of australia", "canberra founded"],
         "results": [{"id": 1, "url": "https://example.org/canberra", "title": "Canberra", "snippet": "…", "source": "web"}]},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text, "annotations": [
            {"type": "url_citation", "url": "https://example.org/canberra", "title": "Canberra",
             "start_index": 0, "end_index": len("Canberra is the capital of Australia.")}]}]},
    ], "usage": {"input_tokens": 50, "output_tokens": 20, "cost": {"currency": "USD", "total_cost": 0.0123}}}
    found = extract_perplexity(raw)
    assert found.text == "Canberra is the capital of Australia.[1] It was founded in 1913."
    assert found.queries == ["capital of australia", "canberra founded"] and found.provider_cost == 0.0123
    assert found.sources[0].retrieved_by == "capital of australia" and found.sources[0].cited


def test_clean_url_drops_only_tracking_parameters():
    assert clean_url("https://ex.com/a?utm_source=openai&id=7#frag") == "https://ex.com/a?id=7"
    assert clean_url("https://ex.com/a?utm_source=openai") == "https://ex.com/a"
