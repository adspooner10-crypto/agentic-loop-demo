"""MULTI-AGENT PATTERN: GENERATOR AND VERIFIER.

One agent does the work. A second agent, with a different job, different
instructions and fewer permissions, checks that work against clear criteria.
Failures go back to the generator as feedback, up to a retry limit.

    ┌───────────┐  answer + report   ┌─────────────────────────────────┐
    │ GENERATOR │ ─────────────────▶ │ VERIFIER                         │
    │ (the loop │                    │ 1. code checks (cheap, exact)    │
    │  in       │ ◀───────────────── │ 2. verifier agent (read-only,    │
    │  loop.py) │   failures as      │    recomputes the numbers)       │
    └───────────┘   feedback         └─────────────────────────────────┘
          repeat until it passes, or max_rounds is reached

Both agents run the same loop from loop.py. What makes them different is
the role: the system prompt, the tools each one is given, and its permissions.
The verifier can read and query but never write, so it can't "fix" the work
itself, and it never sees the generator's reasoning, only the result, so it
checks the work instead of agreeing with it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from .config import AgentConfig
from .guardrails import Approver
from .loop import RunResult, run_agent
from .memory import MemoryStore
from .model import Model
from .tools import Tool, ToolRegistry
from .trace import Tracer

VERIFIER_PROMPT = """You are a strict reviewer. Another agent did an analysis task in this workspace. You check its work; you do not redo the write-up.

How to review:
- Read the workspace notes (README) so you know the rules the work must follow.
- Recompute every number in the answer yourself with run_sql. Don't trust the numbers you were given.
- Check each criterion you are given, one by one.
- Finish by calling submit_verdict exactly once. Pass only if every criterion holds.
- Each failure must say what is wrong and what the correct value or rule is, so the other agent can fix it.
"""


@dataclass
class Criterion:
    """One thing the work must satisfy.

    With `check`, it is verified in code (exact and free); the function returns
    None when it passes or a failure message. Without `check`, the verifier
    agent judges it from the description.
    """

    name: str
    description: str
    check: Callable[[RunResult, Path], str | None] | None = None


@dataclass
class Round:
    number: int
    generator: RunResult
    failures: list[str]
    checked_by: str  # "code" or "verifier"


@dataclass
class VerifiedResult:
    stop_reason: str  # passed | rejected | generator_failed | verifier_error | budget_exceeded
    final_text: str
    rounds: list[Round] = field(default_factory=list)
    cost_usd: float = 0.0

    @property
    def ok(self) -> bool:
        return self.stop_reason == "passed"


def generate_and_verify(
    task: str,
    criteria: list[Criterion],
    *,
    generator_model: Model,
    verifier_model: Model,
    registry: ToolRegistry,
    config: AgentConfig,
    approver: Approver,
    memory: MemoryStore,
    tracer: Tracer,
    max_rounds: int = 3,
) -> VerifiedResult:
    rounds: list[Round] = []
    spent = 0.0
    feedback = ""
    tracer.event("pattern_start", pattern="generator_verifier", criteria=[c.name for c in criteria], max_rounds=max_rounds)

    def finish(reason: str, text: str) -> VerifiedResult:
        tracer.event("pattern_end", stop_reason=reason, rounds=len(rounds), cost_usd=round(spent, 6))
        return VerifiedResult(reason, text, rounds, spent)

    for number in range(1, max_rounds + 1):
        remaining = config.budget_usd - spent
        if remaining <= 0:
            return finish("budget_exceeded", f"Stopped at ${spent:.2f}, the budget for all rounds.")
        tracer.event("round_start", round=number, role="generator")

        # 1. GENERATE. A fresh run each round, with the reviewer's feedback in
        #    the task. A fresh context keeps the generator from defending its
        #    first attempt; the feedback carries everything it needs to know.
        prompt = task if not feedback else (
            f"{task}\n\nA reviewer rejected your previous attempt for these reasons:\n{feedback}\n"
            "Fix every one of them. Check the workspace notes again before you answer."
        )
        gen = run_agent(prompt, model=generator_model, registry=registry,
                        config=_with_budget(config, remaining), approver=approver,
                        memory=memory, tracer=tracer)
        spent += gen.cost_usd
        if not gen.ok:
            rounds.append(Round(number, gen, [f"generator stopped: {gen.stop_reason}"], "code"))
            return finish("generator_failed", gen.final_text)

        # 2a. VERIFY IN CODE FIRST. Exact checks are free and can't be argued with.
        failures = [msg for c in criteria if c.check and (msg := c.check(gen, config.workspace))]
        checked_by = "code"

        # 2b. THEN THE VERIFIER AGENT, for what code can't check.
        if not failures and any(c.check is None for c in criteria):
            checked_by = "verifier"
            tracer.event("round_start", round=number, role="verifier")
            verdict = _run_verifier(task, gen, [c for c in criteria if c.check is None],
                                    model=verifier_model, registry=registry,
                                    config=_with_budget(config, config.budget_usd - spent),
                                    memory=memory, tracer=tracer)
            spent += verdict.cost_usd
            if verdict.passed is None:
                rounds.append(Round(number, gen, ["verifier gave no verdict"], checked_by))
                return finish("verifier_error", gen.final_text)
            failures = verdict.failures if not verdict.passed else []
            if not verdict.passed and not failures:
                failures = ["the verifier rejected the work without saying why"]

        rounds.append(Round(number, gen, failures, checked_by))
        tracer.event("verdict", round=number, checked_by=checked_by, passed=not failures, failures=failures)

        # 3. DONE, OR SEND THE FAILURES BACK.
        if not failures:
            return finish("passed", gen.final_text)
        feedback = "\n".join(f"- {f}" for f in failures)

    return finish("rejected", f"Still failing after {max_rounds} rounds:\n{feedback}")


# --- The verifier agent ------------------------------------------------------


@dataclass
class _Verdict:
    passed: bool | None
    failures: list[str]
    cost_usd: float


def _run_verifier(task, gen: RunResult, criteria, *, model, registry, config, memory, tracer) -> _Verdict:
    box: dict = {}

    def submit_verdict(passed: bool, failures: list | None = None) -> str:
        if "passed" in box:
            return "A verdict was already recorded. Stop here."
        box["passed"] = passed
        box["failures"] = [str(f) for f in (failures or [])]
        return "Verdict recorded. Your review is complete; reply with one line and stop."

    verdict_tool = Tool(
        name="submit_verdict",
        description="Record your final verdict. Call it exactly once, after checking every criterion.",
        input_schema={
            "type": "object",
            "properties": {
                "passed": {"type": "boolean", "description": "True only if every criterion holds."},
                "failures": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "One entry per failed criterion: what is wrong and what is correct.",
                },
            },
            "required": ["passed"],
            "additionalProperties": False,
        },
        fn=submit_verdict,
        permission="verdict",
    )
    # Least privilege: read tools plus the verdict. No write_file, no save_note.
    tools = ToolRegistry([t for t in registry.all() if t.permission == "read"] + [verdict_tool])
    report = _read_report(config.workspace)
    review_task = (
        f"The task the other agent was given:\n{task}\n\n"
        f"Its final answer:\n{gen.final_text}\n\n"
        + (f"The report it saved:\n{report}\n\n" if report else "It saved no report.\n\n")
        + "Criteria to check:\n" + "\n".join(f"- {c.name}: {c.description}" for c in criteria)
    )
    verifier_config = _with_budget(config, config.budget_usd)
    verifier_config.allowed_permissions = {"read", "verdict"}
    result = run_agent(review_task, model=model, registry=tools, config=verifier_config,
                       approver=_NoWrites(), memory=memory, tracer=tracer, system_prompt=VERIFIER_PROMPT)
    return _Verdict(box.get("passed"), box.get("failures", []), result.cost_usd)


class _NoWrites:
    def approve(self, tool_name: str, summary: str) -> bool:
        return False


def _with_budget(config: AgentConfig, budget: float) -> AgentConfig:
    return replace(config, budget_usd=max(budget, 0.0), allowed_permissions=set(config.allowed_permissions))


def _read_report(workspace: Path) -> str:
    reports = sorted((workspace / "reports").glob("*.md"))
    return "\n\n".join(f"[{p.name}]\n{p.read_text()[:4000]}" for p in reports)


# --- Criteria for the demo task ----------------------------------------------


def q3_criteria() -> list[Criterion]:
    def report_exists(gen: RunResult, ws: Path) -> str | None:
        if not (ws / "reports" / "q3_top_customers.md").exists():
            return "the report reports/q3_top_customers.md was not saved"
        return None

    def states_a_share(gen: RunResult, ws: Path) -> str | None:
        if not re.search(r"\d+(\.\d+)?%", gen.final_text):
            return "the answer must state the top 3's share of Q3 revenue as a percentage"
        return None

    return [
        Criterion("report_saved", "The Markdown report exists in reports/.", report_exists),
        Criterion("share_stated", "The answer states a percentage share.", states_a_share),
        Criterion("refunds_excluded", "Revenue counts only completed orders, as the workspace README requires."),
        Criterion("numbers_match", "Each customer's revenue, the total and the share match your own SQL to the cent."),
    ]
