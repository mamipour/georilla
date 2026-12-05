"""Live web search behind one interface."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from backend.app.config import settings


class SearchError(Exception):
    """The search provider failed after its retries."""


class SearchProvider(Protocol):
    def search(self, query: str) -> list[dict]: ...


_RETRY_DELAYS = (0.5, 1.5)


class TavilySearch:
    def search(self, query: str) -> list[dict]:
        import httpx

        last: Exception | None = None
        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                response = httpx.post(
                    "https://api.tavily.com/search",
                    json={"api_key": settings.search_api_key.strip(), "query": query, "max_results": 8},
                    timeout=15,
                )
                response.raise_for_status()
                return [
                    {
                        "url": row.get("url", ""),
                        "title": row.get("title", ""),
                        "snippet": row.get("content", row.get("snippet", "")),
                    }
                    for row in response.json().get("results", [])
                    if row.get("url")
                ]
            except Exception as exc:  # network error, bad status or bad JSON
                last = exc
                if attempt < len(_RETRY_DELAYS):
                    time.sleep(_RETRY_DELAYS[attempt])
        raise SearchError(f"{type(last).__name__}") from last


def _default() -> SearchProvider | None:
    return TavilySearch() if settings.search_api_key.strip() else None


# Replaced in tests. Returns None when no live search is configured.
factory: Callable[[], SearchProvider | None] = _default


def get_search() -> SearchProvider | None:
    if settings.fixture_mode:
        from backend.app.adapters.fixture import FixtureSearch

        return FixtureSearch()
    return factory()


def configured() -> bool:
    return get_search() is not None
