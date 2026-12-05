"""The OpenAI adapter, against a stand-in client."""
from types import SimpleNamespace

import httpx
import openai
import pytest

from backend.app.adapters.engine import EngineError, OpenAIEngine


def _chunk(text=None, usage=None):
    delta = SimpleNamespace(content=text, tool_calls=None)
    choices = [SimpleNamespace(delta=delta, finish_reason=None)] if text is not None else []
    return SimpleNamespace(choices=choices, usage=usage)


class _Stream(list):
    def close(self):
        pass


def _bad_request(message: str) -> openai.BadRequestError:
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    return openai.BadRequestError(message, response=httpx.Response(400, request=request), body=None)


def _engine(create) -> OpenAIEngine:
    engine = OpenAIEngine.__new__(OpenAIEngine)
    engine._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return engine


def _stream(engine, effort):
    pieces = []
    turn = engine.stream(model="m", effort=effort, messages=[], tools=[], on_text=pieces.append, should_stop=lambda: False)
    return turn, pieces


def test_an_effort_level_the_model_refuses_is_dropped_and_reported():
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if "reasoning_effort" in kwargs:
            raise _bad_request("Unsupported value: 'reasoning_effort' does not support 'low' with this model.")
        usage = SimpleNamespace(prompt_tokens=7, completion_tokens=3)
        return _Stream([_chunk("Hello"), _chunk(" there"), _chunk(usage=usage)])

    turn, pieces = _stream(_engine(create), "low")
    assert [("reasoning_effort" in c) for c in calls] == [True, False]
    assert turn.effort_ignored and turn.text == "Hello there" and pieces == ["Hello", " there"]
    assert turn.usage == {"prompt_tokens": 7, "completion_tokens": 3}


def test_default_effort_is_not_sent_and_an_accepted_level_is_kept():
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return _Stream([_chunk("ok")])

    engine = _engine(create)
    assert not _stream(engine, "default")[0].effort_ignored
    assert not _stream(engine, "medium")[0].effort_ignored
    assert "reasoning_effort" not in calls[0] and calls[1]["reasoning_effort"] == "medium"
    assert calls[0]["stream_options"] == {"include_usage": True}


def test_other_rejections_still_fail_the_run():
    def create(**kwargs):
        raise _bad_request("The model `nope` does not exist")

    with pytest.raises(EngineError) as error:
        _stream(_engine(create), "low")
    assert error.value.category == "provider_rejected"
