"""The model call, behind a tiny interface so the loop can run against the real
Claude API or against a scripted fake (for tests and the offline demo)."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any, Protocol

from .config import AgentConfig


class ModelError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(f"{kind}: {message}")
        self.kind = kind


class Model(Protocol):
    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> Any: ...


class AnthropicModel:
    """Claude Opus 5.6 through the official Anthropic SDK.

    Harness choices made here:
    - Retries: the SDK already retries 429s, 5xx and timeouts with exponential
      backoff (max_retries). We don't write a second retry loop on top.
    - Fallback: server-side fallback ("default") reroutes a policy decline to a
      fallback model inside the same call, so a refusal doesn't end the run.
    - Prompt caching: tools and system prompt are a stable prefix, so automatic
      caching makes every step after the first much cheaper.
    - Errors become one ModelError with a kind, so the loop can stop cleanly.
    """

    def __init__(self, config: AgentConfig, client: Any = None):
        self.config = config
        if client is None:
            import anthropic  # imported here so offline runs don't need credentials

            client = anthropic.Anthropic(max_retries=config.max_api_retries, timeout=120.0)
        self.client = client

    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> Any:
        import anthropic

        try:
            return self.client.beta.messages.create(
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                system=system,
                messages=messages,
                tools=tools,
                thinking={"type": "adaptive"},
                output_config={"effort": self.config.effort},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        # Most specific first, so the trace says what kind of failure it was.
        except anthropic.AuthenticationError as e:
            raise ModelError("auth", "no valid credentials (run `ant auth login` or set ANTHROPIC_API_KEY)") from e
        except anthropic.RateLimitError as e:
            raise ModelError("rate_limited", "still rate limited after SDK retries") from e
        except anthropic.BadRequestError as e:
            raise ModelError("bad_request", e.message) from e
        except anthropic.APIStatusError as e:
            raise ModelError(f"http_{e.status_code}", e.message) from e
        except anthropic.APIConnectionError as e:
            raise ModelError("connection", str(e)) from e


# --- A scripted model for tests and the no-API-key demo ---------------------


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict
    type: str = "tool_use"


@dataclass
class ScriptedResponse:
    content: list
    stop_reason: str
    usage: Usage = field(default_factory=lambda: Usage(1200, 150))
    model: str = "scripted"


def say(text: str, **usage: int) -> ScriptedResponse:
    return ScriptedResponse([TextBlock(text)], "end_turn", Usage(**usage) if usage else Usage(1500, 220))


_ids = itertools.count(1)


def call(*calls: tuple[str, dict], text: str = "", **usage: int) -> ScriptedResponse:
    blocks: list = [TextBlock(text)] if text else []
    for name, args in calls:
        blocks.append(ToolUseBlock(id=f"toolu_{next(_ids):03d}", name=name, input=args))
    return ScriptedResponse(blocks, "tool_use", Usage(**usage) if usage else Usage(1200, 150))


class ScriptedModel:
    """Replays a fixed list of responses, and records every request it got,
    so tests can assert exactly what the loop sent back to the model."""

    def __init__(self, responses: list[ScriptedResponse | Exception]):
        self.responses = list(responses)
        self.requests: list[dict] = []

    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> Any:
        self.requests.append({"system": system, "messages": list(messages), "tools": tools})
        if not self.responses:
            raise ModelError("script_exhausted", "the scripted model has no more responses")
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
