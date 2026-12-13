"""Test doubles for the model, the search provider and page fetching."""
from __future__ import annotations

import json
import uuid
from collections.abc import Callable

from backend.app.adapters import engine as engine_adapter
from backend.app.adapters import fetch as fetch_adapter
from backend.app.adapters import search as search_adapter
from backend.app.adapters.engine import ToolCall, Turn
from backend.app.adapters.fetch import FetchError, Page
from backend.app.adapters.search import SearchError
from backend.app.jobs import worker

MODEL = "chat-latest"


def call(name: str, **arguments) -> ToolCall:
    return ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=json.dumps(arguments))


def tool_results(messages: list[dict]) -> list[dict]:
    """The decoded content of every tool message the model has been sent."""
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


class ScriptedEngine:
    """Plays `script(messages) -> Turn` for every model call."""

    def __init__(self, script: Callable[[list[dict]], Turn], patch_text: str = "PATCHED") -> None:
        self.script = script
        self.patch_text = patch_text
        self.stream_calls: list[dict] = []
        self.complete_calls: list[dict] = []

    def stream(self, *, model, effort, messages, tools, on_text, should_stop) -> Turn:
        self.stream_calls.append({"model": model, "effort": effort, "messages": list(messages), "tools": tools})
        turn = self.script(messages)
        for start in range(0, len(turn.text), 40):
            if should_stop():
                raise engine_adapter.Cancelled()
            on_text(turn.text[start:start + 40])
        if not turn.usage:
            turn.usage = {"prompt_tokens": 100, "completion_tokens": 20}
        return turn

    def complete(self, *, model, messages) -> Turn:
        self.complete_calls.append({"model": model, "messages": messages})
        return Turn(text=self.patch_text, usage={"prompt_tokens": 50, "completion_tokens": 10})


class FakeSearch:
    def __init__(self, results: dict[str, list[dict]] | None = None, fail: bool = False) -> None:
        self.results = results or {}
        self.fail = fail
        self.queries: list[str] = []

    def search(self, query: str) -> list[dict]:
        self.queries.append(query)
        if self.fail:
            raise SearchError("ConnectError")
        # Each call returns a marker row, so a test can tell two live searches apart.
        rows = self.results.get(query, [
            {"url": "https://rival.com/a", "title": "Rival A", "snippet": "Rival is good."},
            {"url": "https://review.org/b", "title": "Review B", "snippet": "A review."},
        ])
        return [dict(r) for r in rows] + [
            {"url": f"https://marker.test/{len(self.queries)}", "title": "marker", "snippet": ""}
        ]


def install(monkeypatch, engine: ScriptedEngine, search: FakeSearch | None = None, pages: dict[str, Page | str] | None = None):
    """Route the runner to the doubles. `pages` maps a URL to a Page or to a FetchError reason."""
    monkeypatch.setattr(engine_adapter, "factory", lambda: engine)
    monkeypatch.setattr(search_adapter, "factory", lambda: search)
    fetched: list[str] = []

    def fake_fetch(url: str) -> Page:
        fetched.append(url)
        found = (pages or {}).get(url)
        if found is None:
            raise FetchError("address_not_public", url)
        if isinstance(found, str):
            raise FetchError(found)
        return found

    monkeypatch.setattr(fetch_adapter, "fetch_page", fake_fetch)
    monkeypatch.setattr(fetch_adapter, "fetch_document", fake_fetch)
    return fetched


def drain(limit: int = 500) -> list[str]:
    """Run the worker until the queue is empty; return the statuses in order."""
    statuses = []
    for _ in range(limit):
        status = worker.process_one()
        if status is None:
            return statuses
        statuses.append(status)
    raise AssertionError("queue did not drain")


class Workspace:
    """A project with its default world, built through the API."""

    def __init__(self, client, name: str = "Acme", website: str = "acme.com") -> None:
        self.client = client
        response = client.post("/api/v1/projects", json={"name": name, "website_url": website})
        assert response.status_code == 201, response.text
        self.project_id = response.json()["id"]
        worlds = client.get(f"/api/v1/projects/{self.project_id}/worlds").json()["worlds"]
        self.world_id = worlds[0]["id"]

    def post(self, path: str, body: dict | None = None, **kwargs):
        return self.client.post(f"/api/v1{path}", json=body or {}, **kwargs)

    def conversation(self, world_id: str | None = None) -> str:
        response = self.post(f"/projects/{self.project_id}/conversations", {
            "world_id": world_id or self.world_id, "model": MODEL, "title": "t",
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def ask(self, conversation_id: str, content: str) -> str:
        response = self.post(
            f"/conversations/{conversation_id}/messages", {"content": content},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert response.status_code == 202, response.text
        return response.json()["id"]

    def events(self, run_id: str) -> list[dict]:
        return self.client.get(f"/api/v1/runs/{run_id}/trace").json()["events"]

    def run(self, run_id: str) -> dict:
        return self.client.get(f"/api/v1/runs/{run_id}").json()
