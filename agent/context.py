"""Context engineering: what goes into the window, and what it costs.

Two rules this harness follows:

1. Keep big things out of the window. Tool results over a size limit are cut
   at the moment they are added, with a note telling the model how to get the
   rest (read_file takes an offset). Retrieval on demand beats stuffing.

2. Never rewrite history. The message list is append-only. Claude Opus 5.6
   ties its thinking blocks to the exact conversation that produced them, and
   editing earlier turns breaks that check (and the prompt cache). When a run
   could outgrow the window, the right tool is server-side compaction
   (the compact-2026-01-12 beta), not deleting old messages by hand.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import AgentConfig


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head = text[: max_chars - 200]
    return head + f"\n[... truncated {len(text) - len(head)} characters to protect the context window. Ask for a narrower slice.]"


@dataclass
class Budget:
    """Rate limiting and cost control for one run."""

    config: AgentConfig
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, usage) -> float:
        price_in, price_out = self.config.price()
        inp = getattr(usage, "input_tokens", 0) or 0
        out = getattr(usage, "output_tokens", 0) or 0
        c_read = getattr(usage, "cache_read_input_tokens", 0) or 0
        c_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
        cost = (inp * price_in + c_write * price_in * 1.25 + c_read * price_in * 0.1 + out * price_out) / 1_000_000
        self.input_tokens += inp + c_read + c_write
        self.output_tokens += out
        self.cache_read_tokens += c_read
        self.cache_write_tokens += c_write
        self.cost_usd += cost
        return cost

    def exhausted(self) -> bool:
        return self.cost_usd >= self.config.budget_usd
