"""The chat model behind the simulated engine.

The runner talks to this interface only, so a second model provider can be
added without touching the runner, and tests can script the model's turns.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from backend.app.config import settings


class EngineError(Exception):
    """The model provider failed. `category` is stored as the run's error category."""

    def __init__(self, category: str, detail: str = "") -> None:
        super().__init__(detail or category)
        self.category = category


class Cancelled(Exception):
    """The run was cancelled while the model was streaming."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class Turn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    # True when the model refused the requested effort and the turn ran at its default.
    effort_ignored: bool = False


class Engine(Protocol):
    def stream(
        self, *, model: str, effort: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
        on_text: Callable[[str], None], should_stop: Callable[[], bool],
    ) -> Turn: ...

    def complete(self, *, model: str, messages: list[dict[str, Any]]) -> Turn: ...


_RETRY_DELAYS = (1.0, 3.0)


class OpenAIEngine:
    def __init__(self) -> None:
        from openai import OpenAI

        self._client = OpenAI(api_key=settings.openai_api_key.strip(), timeout=120, max_retries=0)

    def stream(self, *, model, effort, messages, tools, on_text, should_stop) -> Turn:
        kwargs: dict[str, Any] = dict(
            model=model, messages=messages, stream=True, stream_options={"include_usage": True},
        )
        if tools:
            kwargs["tools"] = tools
        if effort and effort != "default":
            kwargs["reasoning_effort"] = effort

        turn = Turn()
        try:
            stream = self._with_retries(lambda: self._client.chat.completions.create(**kwargs))
        except EngineError as exc:
            # Models accept different effort levels and some accept none. A level this
            # model refuses is dropped and the run records that, so the run still answers.
            if exc.category != "provider_rejected" or "reasoning_effort" not in kwargs or "reasoning_effort" not in str(exc):
                raise
            del kwargs["reasoning_effort"]
            turn.effort_ignored = True
            stream = self._with_retries(lambda: self._client.chat.completions.create(**kwargs))
        pending: dict[int, ToolCall] = {}
        try:
            for chunk in stream:
                if should_stop():
                    raise Cancelled()
                if chunk.usage is not None:
                    turn.usage = _usage(chunk.usage)
                choice = chunk.choices[0] if chunk.choices else None
                if choice is None:
                    continue
                delta = choice.delta
                if delta.content:
                    turn.text += delta.content
                    on_text(delta.content)
                for call in delta.tool_calls or []:
                    slot = pending.setdefault(call.index, ToolCall(id="", name="", arguments=""))
                    if call.id:
                        slot.id = call.id
                    if call.function:
                        if call.function.name:
                            slot.name = call.function.name
                        if call.function.arguments:
                            slot.arguments += call.function.arguments
        except Cancelled:
            raise
        except Exception as exc:  # the stream broke after it started
            raise _translate(exc) from exc
        finally:
            stream.close()
        turn.tool_calls = [pending[index] for index in sorted(pending)]
        return turn

    def complete(self, *, model, messages) -> Turn:
        response = self._with_retries(
            lambda: self._client.chat.completions.create(model=model, messages=messages)
        )
        usage = _usage(response.usage) if response.usage is not None else {}
        return Turn(text=response.choices[0].message.content or "", usage=usage)

    def _with_retries(self, call: Callable[[], Any]) -> Any:
        import openai

        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                return call()
            except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError) as exc:
                if attempt == len(_RETRY_DELAYS):
                    raise _translate(exc) from exc
                time.sleep(_RETRY_DELAYS[attempt])
            except Exception as exc:
                raise _translate(exc) from exc
        raise EngineError("provider_error")  # unreachable


def _usage(usage: Any) -> dict[str, int]:
    return {
        "prompt_tokens": int(usage.prompt_tokens or 0),
        "completion_tokens": int(usage.completion_tokens or 0),
    }


def _translate(exc: Exception) -> EngineError:
    import openai

    if isinstance(exc, EngineError):
        return exc
    if isinstance(exc, openai.AuthenticationError):
        return EngineError("provider_auth", str(exc))
    if isinstance(exc, openai.RateLimitError):
        return EngineError("provider_rate_limit", str(exc))
    if isinstance(exc, openai.BadRequestError):
        return EngineError("provider_rejected", str(exc))
    if isinstance(exc, openai.APITimeoutError):
        return EngineError("provider_timeout", str(exc))
    if isinstance(exc, openai.APIConnectionError):
        return EngineError("provider_unreachable", str(exc))
    return EngineError("provider_error", str(exc))


def add_usage(total: dict[str, int], more: dict[str, int]) -> None:
    for key, value in more.items():
        total[key] = total.get(key, 0) + int(value)


def cost_of(model: str, usage: dict[str, int]) -> float | None:
    """Cost in the currency of settings.model_prices, or None when the model has no price."""
    price = settings.model_prices.get(model)
    if not price:
        return None
    return (
        usage.get("prompt_tokens", 0) * float(price.get("input", 0.0))
        + usage.get("completion_tokens", 0) * float(price.get("output", 0.0))
    ) / 1_000_000


# Replaced in tests with a scripted engine.
factory: Callable[[], Engine] = OpenAIEngine


def get_engine() -> Engine:
    if settings.fixture_mode:
        from backend.app.adapters.fixture import FixtureEngine

        return FixtureEngine()
    return factory()


def configured() -> bool:
    """True when runs can reach a model: a key is set, fixture mode is on, or a
    test replaced the factory."""
    return settings.fixture_mode or factory is not OpenAIEngine or bool(settings.openai_api_key.strip())
