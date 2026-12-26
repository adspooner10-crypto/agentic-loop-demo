"""Run settings. Every limit that keeps the loop safe lives here, in one place."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# Claude Opus 5.6 list prices, USD per million tokens (input, output).
# Thinking tokens are billed as output tokens.
PRICES_PER_MTOK = {
    "claude-opus-5-6": (4.00, 20.00),
}


@dataclass
class AgentConfig:
    workspace: Path
    model: str = "claude-opus-5-6"
    effort: str = "medium"  # low | medium | high | xhigh | max
    max_tokens: int = 16_000  # per model response

    # --- Loop engineering: when to stop ---------------------------------
    max_steps: int = 12  # hard cap on model calls in one run
    max_repeat_calls: int = 2  # same tool + same input allowed this many times
    max_loop_warnings: int = 2  # after this many repeat warnings, stop as "stuck"
    max_schema_retries: int = 2  # resend after a schema_enforcement_failed stop

    # --- Harness: cost and time ------------------------------------------
    budget_usd: float = 1.00  # stop before spending more than this
    tool_timeout_s: float = 10.0
    max_api_retries: int = 3  # the SDK retries 429/5xx/timeouts with backoff

    # --- Context engineering ---------------------------------------------
    max_tool_output_chars: int = 4_000  # bigger tool results are truncated

    # --- Guardrails ------------------------------------------------------
    # Which permission tiers this run may use. Tools outside these tiers are
    # not offered to the model at all, and are refused if called anyway.
    allowed_permissions: set[str] = field(
        default_factory=lambda: {"read", "write", "memory"}
    )
    auto_approve: bool = False  # human-in-the-loop: ask before every write

    # --- Observability ---------------------------------------------------
    trace_dir: Path = Path("runs")

    def price(self) -> tuple[float, float]:
        return PRICES_PER_MTOK.get(self.model, (4.00, 20.00))
