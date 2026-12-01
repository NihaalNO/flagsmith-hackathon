"""Provider behaviour shared by every caller (planner, verdict, the backend's own prompts)."""

from __future__ import annotations

import sys
import types

import pytest

from lifecycle_engine.agents.llm import AnthropicProvider, LLMUnavailableError, MockLLMProvider

PROPOSALS = {  # shaped like the backend's experiment-proposal schema
    "type": "object",
    "properties": {"proposals": {"type": "array", "items": {"type": "object", "properties": {"flag_name": {"type": "string"}},
                                                            "required": ["flag_name"]}}},
    "required": ["proposals"],
}


def test_mock_provider_answers_any_schema_and_context():
    out = MockLLMProvider().complete_json(system="S", prompt="P", schema=PROPOSALS, context={"repository": "acme/web"})
    assert out == {"proposals": []}


def test_mock_narrative_tolerates_a_sparse_context():
    schema = {"type": "object", "properties": {"reasoning_summary": {"type": "string"}, "statements": {"type": "array"}},
              "required": ["reasoning_summary", "statements"]}
    out = MockLLMProvider().complete_json(system="S", prompt="P", schema=schema, context={})
    assert set(out) == {"reasoning_summary", "statements"}


class _Client:
    def __init__(self, exc):
        self.exc = exc
        self.messages = self.beta = self
        self.beta.messages = self

    def create(self, **_):
        raise self.exc


@pytest.fixture
def fake_sdk(monkeypatch):
    """A stand-in `anthropic` module exposing the SDK's error base class."""
    sdk = types.ModuleType("anthropic")
    sdk.AnthropicError = type("AnthropicError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "anthropic", sdk)
    return sdk


def test_anthropic_sdk_errors_mean_unavailable(fake_sdk):
    with pytest.raises(LLMUnavailableError, match="AnthropicError"):
        AnthropicProvider(client=_Client(fake_sdk.AnthropicError("down"))).complete_json(
            system="S", prompt="P", schema={}, context={})


def test_anthropic_programming_errors_propagate(fake_sdk):
    with pytest.raises(TypeError):
        AnthropicProvider(client=_Client(TypeError("bad argument"))).complete_json(system="S", prompt="P", schema={}, context={})
