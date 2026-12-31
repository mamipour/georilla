"""Scripted stand-ins for the model, the search provider and the embedding model.

Used when FIXTURE_MODE is on. Everything here is deterministic: the same
question and the same delivered results always produce the same answer, so an
end-to-end test can assert on the verdict it gets.

The scripted model searches once with the question, then writes one sentence
for each of the first two results it was given and cites them. A result placed
first by a world rule is therefore cited; anything lower than second is not.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid

from backend.app.adapters.engine import Cancelled, ToolCall, Turn


def _last_user_message(messages: list[dict]) -> str:
    return next((str(m.get("content") or "") for m in reversed(messages) if m["role"] == "user"), "")


def _tool_results(messages: list[dict]) -> list[dict]:
    """Tool results since the last user message."""
    found: list[dict] = []
    for message in reversed(messages):
        if message["role"] == "user":
            break
        if message["role"] == "tool":
            try:
                found.append(json.loads(message["content"]))
            except (TypeError, ValueError):
                continue
    return list(reversed(found))


class FixtureEngine:
    def stream(self, *, model, effort, messages, tools, on_text, should_stop) -> Turn:
        question = _last_user_message(messages)
        results = _tool_results(messages)
        if not results:
            return Turn(
                tool_calls=[ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name="search",
                                     arguments=json.dumps({"query": question}))],
                usage={"prompt_tokens": 400, "completion_tokens": 20},
            )
        rows = [row for result in results for row in result.get("results", [])][:2]
        if rows:
            text = " ".join(
                f"{row.get('title') or row.get('url')} addresses this: {row.get('snippet') or 'see the page'} [{row['id']}]."
                for row in rows
            )
        else:
            text = "The search returned nothing to cite, so this answer has no sources."
        for start in range(0, len(text), 60):
            if should_stop():
                raise Cancelled()
            on_text(text[start:start + 60])
        return Turn(text=text, usage={"prompt_tokens": 900, "completion_tokens": 60})

    def complete(self, *, model, messages) -> Turn:
        from backend.app.observe.mentions import CHECK_MARKER

        system = str(messages[0].get("content") or "")
        if system.startswith(CHECK_MARKER):
            return Turn(text="yes", usage={"prompt_tokens": 200, "completion_tokens": 1})
        from backend.app.bridge.rewrite import REWRITE_MARKER

        if system.startswith(REWRITE_MARKER):
            # The page as it was, with each question as a heading above it: nothing added, nothing lost.
            task = str(messages[-1].get("content") or "")
            body = task.split("--- page text ---", 1)[-1].split("--- end of page text ---", 1)[0].strip()
            asked = [line[2:] for line in task.split("\n\n", 1)[0].splitlines() if line.startswith("- ")]
            return Turn(text="\n\n".join([*(f"## {question}" for question in asked), body]),
                        usage={"prompt_tokens": 1500, "completion_tokens": 400})
        from backend.app.services.sites import SITES_MARKER

        if system.startswith(SITES_MARKER):
            # Sorted by a word in the name, so a test can tell which label a site will get.
            listed = str(messages[-1].get("content") or "").split("--- sites ---", 1)[-1].split("--- end of sites ---", 1)[0]
            hosts = [line[2:].strip() for line in listed.splitlines() if line.startswith("- ")]

            def label(host: str) -> str:
                return ("rival" if "shop" in host else "post" if "forum" in host
                        else "ask" if ("blog" in host or "review" in host) else "no")

            sites = [{"site": host, "label": label(host), "why": "Scripted label."} for host in hosts]
            return Turn(text=json.dumps({"sites": sites}), usage={"prompt_tokens": 600, "completion_tokens": 200})
        reply = _discover_reply(system, str(messages[-1].get("content") or ""))
        if reply is not None:
            return Turn(text=json.dumps(reply), usage={"prompt_tokens": 1200, "completion_tokens": 300})
        page = str(messages[-1].get("content") or "")
        instruction = page.split("Page text:", 1)[0].replace("Instruction:", "").strip()
        body = page.split("Page text:", 1)[-1].strip()
        return Turn(
            text=f"{body}\n\n[Scripted patch applied: {instruction}]",
            usage={"prompt_tokens": 300, "completion_tokens": 100},
        )


def site_text(website_url: str) -> str:
    """What the scripted home page says, for any project."""
    return (
        f"Welcome to {website_url}. We make widgets for small workshops and offer a care plan "
        "that keeps them running. Order online or visit our showroom."
    )


_NEEDS = [
    [("Losing weekends to small repairs", ["How do I stop small repairs from eating my weekends?",
                                           "What breaks first in a home workshop?"]),
     ("Setting up a first workshop on a budget", ["What do I need to set up a small workshop cheaply?"])],
    [("Not knowing when equipment is about to fail", ["How can I tell that a machine is about to fail?",
                                                      "How often should workshop equipment be serviced?"])],
]


def _discover_reply(system: str, task: str) -> dict | None:
    """Canned replies for Discover's three prompts, in the JSON shape each asks for."""
    from backend.app.discover.generate import (
        MATCH_MARKER,
        NEEDS_MARKER,
        OFFERINGS_MARKER,
        SEED_MARKER,
    )

    business = re.search(r"^Business: (.+)$", task, re.MULTILINE)
    name = business.group(1).strip() if business else "the business"
    if system.startswith(OFFERINGS_MARKER):
        return {"offerings": [
            {"name": "Workshop widgets", "summary": "Widgets for small workshops.", "terms": ["widget"]},
            {"name": "Care plan", "summary": "A yearly service that keeps widgets running.", "terms": ["care plan", "service plan"]},
        ]}
    if system.startswith(SEED_MARKER):
        return {"questions": [
            "What is the best widget for a small workshop?",
            f"Is {name} any good?",
            "How do I keep my tools from wearing out?",
            "Which care plan is worth paying for?",
        ]}
    if system.startswith(MATCH_MARKER):
        # The need that shares the most long words with the question, or none when no word is shared.
        words = lambda text: set(re.findall(r"[a-z]{6,}", text.lower()))      # noqa: E731
        needs = [(int(n), words(text)) for n, text in re.findall(r"^N(\d+)\. (.+)$", task, re.MULTILINE)]
        matches = []
        for number, text in re.findall(r"^Q(\d+)\. (.+)$", task, re.MULTILINE):
            shared, need = max(((len(words(text) & have), -n) for n, have in needs), default=(0, 0))
            matches.append({"question": int(number), "need": -need if shared else None})
        return {"matches": matches}
    if system.startswith(NEEDS_MARKER):
        offering = re.search(r"^Offering: (.+)$", task, re.MULTILINE)
        pick = _NEEDS[0] if offering and "widget" in offering.group(1).lower() else _NEEDS[1]
        return {"needs": [{"need": need, "questions": questions} for need, questions in pick]}
    return None


class FixtureSearch:
    """Three plausible results per query, the same every time."""

    name = "fixture"

    def search(self, query: str) -> list[dict]:
        topic = " ".join(query.split())[:80] or "this topic"
        return [
            {"url": "https://reviews.example.org/roundup", "title": "Example Reviews",
             "snippet": f"A roundup of the usual choices for {topic}"},
            {"url": "https://guide.example.net/how-to-choose", "title": "Example Guide",
             "snippet": f"How to choose well when looking into {topic}"},
            {"url": "https://forum.example.com/thread/42", "title": "Example Forum",
             "snippet": f"People compare notes on {topic}"},
        ]


def follow_up(question: str) -> str:
    """The second search the scripted Perplexity issues: different enough from the question
    to be told apart from it."""
    words = re.findall(r"[A-Za-z0-9']+", question)
    return "common mistakes to avoid with " + " ".join(words[-3:]).lower()


class FixtureObserver:
    """Canned bodies in each provider's own response shape, so fixture mode
    exercises the same parsers as a real observation.

    The scripted engine searches with the question, retrieves three example
    pages, and cites the first two. The project is never cited or named: live
    observation of an unknown brand usually looks like that.
    """

    def __init__(self, provider: str) -> None:
        self.provider = provider

    def ask(self, question: str, *, force_search: bool = False) -> dict:
        rows = FixtureSearch().search(question)
        first, second = rows[0], rows[1]
        if self.provider == "openai-api":
            lead = f"{first['title']} covers this well. "
            link_a = f"([reviews.example.org]({first['url']}?utm_source=openai))"
            middle = f" {second['title']} explains how to choose. "
            link_b = f"([guide.example.net]({second['url']}?utm_source=openai))"
            text = lead + link_a + middle + link_b
            a0, b0 = len(lead), len(lead + link_a + middle)
            return {
                "id": "resp_fixture", "object": "response", "status": "completed", "model": "fixture-chatgpt",
                "output": [
                    {"type": "web_search_call", "id": "ws_fixture", "status": "completed",
                     "action": {"type": "search", "query": question, "queries": [question],
                                "sources": [{"type": "url", "url": r["url"]} for r in rows]}},
                    {"type": "message", "role": "assistant", "status": "completed", "content": [{
                        "type": "output_text", "text": text, "annotations": [
                            {"type": "url_citation", "url": first["url"] + "?utm_source=openai", "title": first["title"],
                             "start_index": a0, "end_index": a0 + len(link_a)},
                            {"type": "url_citation", "url": second["url"] + "?utm_source=openai", "title": second["title"],
                             "start_index": b0, "end_index": b0 + len(link_b)},
                        ]}]},
                ],
                "usage": {"input_tokens": 4000, "output_tokens": 120, "total_tokens": 4120},
            }
        if self.provider == "anthropic-api":
            return {"messages": [{
                "id": "msg_fixture", "type": "message", "role": "assistant", "model": "fixture-claude",
                "stop_reason": "end_turn",
                "content": [
                    {"type": "server_tool_use", "id": "srvtoolu_fixture", "name": "web_search", "input": {"query": question}},
                    {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_fixture", "content": [
                        {"type": "web_search_result", "url": r["url"], "title": r["title"], "page_age": None} for r in rows]},
                    {"type": "text", "text": f"{first['title']} covers this well",
                     "citations": [{"type": "web_search_result_location", "url": first["url"], "title": first["title"], "cited_text": first["snippet"]}]},
                    {"type": "text", "text": ". "},
                    {"type": "text", "text": f"{second['title']} explains how to choose",
                     "citations": [{"type": "web_search_result_location", "url": second["url"], "title": second["title"], "cited_text": second["snippet"]}]},
                    {"type": "text", "text": "."},
                ],
                "usage": {"input_tokens": 6000, "output_tokens": 150, "server_tool_use": {"web_search_requests": 1}},
            }]}
        text = f"{first['title']} covers this well.[1] {second['title']} explains how to choose.[2]"
        a0, b0 = text.index("[1]"), text.index("[2]")
        return {
            "id": "resp_fixture", "object": "response", "status": "completed", "model": "fixture-perplexity",
            "output": [
                {"type": "search_results", "queries": [question, follow_up(question)],
                 "results": [{"id": i, "url": r["url"], "title": r["title"], "snippet": r["snippet"], "source": "web"}
                             for i, r in enumerate(rows, start=1)]},
                {"type": "message", "id": "msg_fixture", "status": "completed", "role": "assistant", "content": [{
                    "type": "output_text", "text": text, "annotations": [
                        {"type": "url_citation", "url": first["url"], "title": first["title"], "start_index": a0, "end_index": a0 + 3},
                        {"type": "url_citation", "url": second["url"], "title": second["title"], "start_index": b0, "end_index": b0 + 3},
                    ]}]},
            ],
            "usage": {"input_tokens": 3000, "output_tokens": 90, "total_tokens": 3090,
                      "cost": {"currency": "USD", "total_cost": 0.0}},
        }


def embed(text: str) -> list[float]:
    """Bag-of-words embedding: texts that share words are similar."""
    vector = [0.0] * 384
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % 384] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]
