"""Engine targets: which real AI engines GeoRilla can observe, and how.

A target is an engine reached through one provider, written `engine:provider`.
Adding a target means adding one adapter that takes a question and returns the
provider's raw response body, and one parser in extract.py.

Each target declares what its responses expose, so a missing value is never
read as "the engine did not do this". `verified_live` says whether that
declaration was checked against a real response or taken from documentation.
"""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from backend.app.adapters.engine import EngineError
from backend.app.adapters.search import with_results
from backend.app.config import settings


class Adapter(Protocol):
    def ask(self, question: str, *, force_search: bool = False) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Target:
    key: str                # "chatgpt:openai-api"
    engine: str             # "ChatGPT"
    provider: str           # "openai-api" — selects the parser
    label: str
    model: Callable[[], str]
    configured: Callable[[], bool]
    adapter: Callable[[], Adapter]
    # What a response exposes: True, False, or "partial".
    exposes_queries: bool | str = True
    exposes_retrieved: bool | str = True
    exposes_query_to_source: bool | str = True
    exposes_citation_positions: bool | str = True
    verified_live: bool = False
    # Whether the adapter can make the engine search: "required" (the API enforces it),
    # "asked" (an instruction the model may ignore), or False.
    can_force_search: bool | str = False
    # The provider states what each response cost, so no price per model is needed.
    reports_cost: bool = False

    def describe(self) -> dict:
        return {
            "key": self.key, "engine": self.engine, "provider": self.provider, "label": self.label,
            "model": self.model(), "configured": configured(self), "verified_live": self.verified_live,
            # Without a price for the model, a run records its tokens and no cost.
            "priced": self.reports_cost or bool(settings.model_prices.get(self.model())),
            "can_force_search": self.can_force_search,
            "exposes": {
                "queries": self.exposes_queries, "retrieved_sources": self.exposes_retrieved,
                "query_to_source": self.exposes_query_to_source,
                "citation_positions": self.exposes_citation_positions,
            },
        }


_RETRY_DELAYS = (2.0, 6.0)


def _retrying(call: Callable[[], Any], transient: tuple[type[Exception], ...], translate: Callable[[Exception], EngineError]) -> Any:
    for attempt in range(len(_RETRY_DELAYS) + 1):
        try:
            return call()
        except transient as exc:
            if attempt == len(_RETRY_DELAYS):
                raise translate(exc) from exc
            time.sleep(_RETRY_DELAYS[attempt])
        except EngineError:
            raise
        except Exception as exc:
            raise translate(exc) from exc
    raise EngineError("provider_error")  # unreachable


# ── ChatGPT ───────────────────────────────────────────────────────────────────

class OpenAIObserver:
    """ChatGPT's model with OpenAI's own web search tool, through the Responses API.

    With search left to the model, it often answers from memory and searches
    nothing; that is recorded as it happens. With `force_search` the API is
    told a search is required.
    """

    def ask(self, question: str, *, force_search: bool = False) -> dict[str, Any]:
        import openai

        from backend.app.adapters.engine import _translate

        client = openai.OpenAI(api_key=settings.openai_api_key.strip(), timeout=180, max_retries=0)
        kwargs: dict[str, Any] = dict(
            model=settings.observe_openai_model, input=question,
            tools=[{"type": "web_search"}],
        )
        if force_search:
            kwargs["tool_choice"] = "required"
        response = _retrying(
            lambda: with_results(client.responses.create, **kwargs),
            (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError), _translate,
        )
        return response.model_dump(mode="json")


# ── Claude ────────────────────────────────────────────────────────────────────

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_RESUMES = 5


class AnthropicObserver:
    """Claude with Anthropic's web search tool, through the Messages API.

    Search runs as a direct tool call, so the response carries the plain
    query and result blocks. If the model declines a request, the API's
    server-side fallback answers with another model; the stored body records
    which model served.
    """

    def ask(self, question: str, *, force_search: bool = False) -> dict[str, Any]:
        import anthropic

        key = settings.anthropic_api_key.strip()
        client = anthropic.Anthropic(api_key=key, timeout=300.0, max_retries=0) if key else anthropic.Anthropic(timeout=300.0, max_retries=0)
        tools = [{
            "type": "web_search_20260318", "name": "web_search",
            "max_uses": settings.observe_max_searches, "allowed_callers": ["direct"],
        }]
        if force_search:
            system = "Search the web before answering, and cite the sources you use."
        else:
            system = anthropic.NOT_GIVEN
        messages: list[dict[str, Any]] = [{"role": "user", "content": question}]

        def request():
            return client.beta.messages.create(
                model=settings.observe_claude_model, max_tokens=16000, system=system,
                tools=tools, messages=messages, betas=[FALLBACK_BETA], fallbacks="default",
            )

        transient = (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError)
        collected = []
        response = _retrying(request, transient, _translate_anthropic)
        collected.append(response.to_dict())
        # The API can pause a long search turn; sending the paused message back unchanged resumes it.
        for _ in range(MAX_RESUMES):
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
            response = _retrying(request, transient, _translate_anthropic)
            collected.append(response.to_dict())
        return {"messages": collected}


def _translate_anthropic(exc: Exception) -> EngineError:
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        return EngineError("provider_auth", str(exc))
    if isinstance(exc, anthropic.PermissionDeniedError):
        return EngineError("provider_auth", str(exc))
    if isinstance(exc, anthropic.RateLimitError):
        return EngineError("provider_rate_limit", str(exc))
    if isinstance(exc, anthropic.BadRequestError):
        return EngineError("provider_rejected", str(exc))
    if isinstance(exc, anthropic.APITimeoutError):
        return EngineError("provider_timeout", str(exc))
    if isinstance(exc, anthropic.APIConnectionError):
        return EngineError("provider_unreachable", str(exc))
    return EngineError("provider_error", str(exc))


def _anthropic_configured() -> bool:
    return bool(
        settings.anthropic_api_key.strip()
        or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    )


# ── Perplexity ────────────────────────────────────────────────────────────────

class PerplexityObserver:
    """Perplexity through its Agent API with its web search tool."""

    def ask(self, question: str, *, force_search: bool = False) -> dict[str, Any]:
        import httpx

        body: dict[str, Any] = {
            "effort": settings.observe_perplexity_effort, "input": question,
            "tools": [{"type": "web_search"}],
        }

        def request():
            response = httpx.post(
                "https://api.perplexity.ai/v1/agent", json=body, timeout=300,
                headers={"Authorization": f"Bearer {settings.perplexity_api_key.strip()}"},
            )
            if response.status_code in (429, 500, 502, 503, 504):
                raise _Transient(response.status_code, response.text[:300])
            if response.status_code in (401, 403):
                raise EngineError("provider_auth", response.text[:300])
            if response.status_code >= 400:
                raise EngineError("provider_rejected", response.text[:300])
            return response.json()

        return _retrying(
            request, (_Transient, httpx.TransportError),
            lambda exc: EngineError(
                "provider_rate_limit" if isinstance(exc, _Transient) and exc.status == 429
                else "provider_unreachable" if isinstance(exc, httpx.TransportError) else "provider_error",
                str(exc),
            ),
        )


class _Transient(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status


# ── Registry ──────────────────────────────────────────────────────────────────

TARGETS: dict[str, Target] = {
    target.key: target for target in (
        Target(
            key="chatgpt:openai-api", engine="ChatGPT", provider="openai-api",
            label="ChatGPT (OpenAI API with web search)",
            model=lambda: settings.observe_openai_model,
            configured=lambda: bool(settings.openai_api_key.strip()),
            adapter=OpenAIObserver, verified_live=True, can_force_search="required",
        ),
        Target(
            key="claude:anthropic-api", engine="Claude", provider="anthropic-api",
            label="Claude (Anthropic API with web search)",
            model=lambda: settings.observe_claude_model,
            configured=_anthropic_configured, adapter=AnthropicObserver, can_force_search="asked",
            # Checked in December 2026 against 42 live answers: every body parsed, with its searches, results and citations.
            verified_live=True,
        ),
        Target(
            key="perplexity:perplexity-api", engine="Perplexity", provider="perplexity-api",
            label="Perplexity (Agent API with web search)",
            model=lambda: f"effort {settings.observe_perplexity_effort}",
            configured=lambda: bool(settings.perplexity_api_key.strip()),
            adapter=PerplexityObserver, exposes_query_to_source="partial", reports_cost=True,
        ),
    )
}

# Replaced in tests: maps a target key to an adapter, or returns None to use the real one.
override: Callable[[str], Adapter | None] = lambda key: None  # noqa: E731


def configured(target: Target) -> bool:
    return settings.fixture_mode or override(target.key) is not None or target.configured()


def adapter_for(target: Target) -> Adapter:
    replaced = override(target.key)
    if replaced is not None:
        return replaced
    if settings.fixture_mode:
        from backend.app.adapters.fixture import FixtureObserver

        return FixtureObserver(target.provider)
    return target.adapter()


def get(key: str) -> Target | None:
    return TARGETS.get(key)


def configured_keys() -> list[str]:
    return [key for key, target in TARGETS.items() if configured(target)]
