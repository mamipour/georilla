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
        page = str(messages[-1].get("content") or "")
        instruction = page.split("Page text:", 1)[0].replace("Instruction:", "").strip()
        body = page.split("Page text:", 1)[-1].strip()
        return Turn(
            text=f"{body}\n\n[Scripted patch applied: {instruction}]",
            usage={"prompt_tokens": 300, "completion_tokens": 100},
        )


class FixtureSearch:
    """Three plausible results per query, the same every time."""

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


def embed(text: str) -> list[float]:
    """Bag-of-words embedding: texts that share words are similar."""
    vector = [0.0] * 384
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % 384] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]
