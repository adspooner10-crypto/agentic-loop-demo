"""The real API adapter, checked without a network call."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from agent.config import AgentConfig
from agent.model import AnthropicModel, ModelError


class FakeMessages:
    def __init__(self, error=None):
        self.kwargs = None
        self.error = error

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason="end_turn", content=[], usage=None)


def fake_client(error=None):
    messages = FakeMessages(error)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_request_shape(tmp_path):
    client, messages = fake_client()
    AnthropicModel(AgentConfig(workspace=tmp_path), client).create(system="s", messages=[], tools=[])
    k = messages.kwargs
    assert k["model"] == "claude-opus-5-6"
    assert k["thinking"] == {"type": "adaptive"}
    assert k["output_config"] == {"effort": "medium"}
    assert k["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in k["betas"]
    assert k["cache_control"] == {"type": "ephemeral"}


def test_api_errors_become_model_errors(tmp_path):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(429, request=request)
    err = anthropic.RateLimitError("rate limited", response=response, body=None)
    client, _ = fake_client(err)
    with pytest.raises(ModelError) as info:
        AnthropicModel(AgentConfig(workspace=tmp_path), client).create(system="s", messages=[], tools=[])
    assert info.value.kind == "rate_limited"
