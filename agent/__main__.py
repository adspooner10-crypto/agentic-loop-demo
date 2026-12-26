"""Command line entry point.

    python -m agent --offline                  # scripted demo, no API key needed
    python -m agent                            # same task, live on Claude Opus 5.6
    python -m agent "your own task" --read-only
    python -m agent --verify --offline --yes   # generator and verifier, scripted
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import AgentConfig
from .demo import DEMO_TASK, demo_model, verify_demo_models
from .guardrails import ConsoleApprover
from .loop import run_agent
from .memory import MemoryStore
from .model import AnthropicModel
from .trace import Tracer
from .verify import generate_and_verify, q3_criteria
from .workspace_tools import build_tools


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent", description="A small, explicit agentic loop on Claude.")
    p.add_argument("task", nargs="?", default=DEMO_TASK, help="what the agent should do (default: the Q3 demo task)")
    p.add_argument("--workspace", type=Path, default=Path("sample_workspace"))
    p.add_argument("--offline", action="store_true", help="replay the scripted demo instead of calling the API")
    p.add_argument("--yes", action="store_true", help="approve every write without asking")
    p.add_argument("--read-only", action="store_true", help="offer and allow read tools only")
    p.add_argument("--max-steps", type=int, default=12)
    p.add_argument("--budget-usd", type=float, default=1.00)
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--quiet", action="store_true", help="don't print the live trace")
    p.add_argument("--verify", action="store_true",
                   help="generator and verifier: a second agent checks the demo task's answer")
    p.add_argument("--max-rounds", type=int, default=3)
    args = p.parse_args(argv)

    config = AgentConfig(
        workspace=args.workspace,
        max_steps=args.max_steps,
        budget_usd=args.budget_usd,
        effort=args.effort,
        auto_approve=args.yes,
        allowed_permissions={"read"} if args.read_only else {"read", "write", "memory"},
    )
    if (args.offline or args.verify) and args.task != DEMO_TASK:
        p.error("--offline and --verify use the built-in demo task only")

    memory = MemoryStore(config.workspace / ".agent_memory.json")
    registry = build_tools(config.workspace, memory)
    tracer = Tracer(config.trace_dir, echo=not args.quiet)

    if args.verify:
        if args.offline:
            generator, verifier = verify_demo_models()
        else:
            generator = verifier = AnthropicModel(config)
        outcome = generate_and_verify(args.task, q3_criteria(), generator_model=generator, verifier_model=verifier,
                                      registry=registry, config=config, approver=ConsoleApprover(),
                                      memory=memory, tracer=tracer, max_rounds=args.max_rounds)
        print(f"\n[{outcome.stop_reason} after {len(outcome.rounds)} round(s), ${outcome.cost_usd:.4f}]")
        print(outcome.final_text)
        return 0 if outcome.ok else 1

    model = demo_model() if args.offline else AnthropicModel(config)

    result = run_agent(args.task, model=model, registry=registry, config=config,
                       approver=ConsoleApprover(), memory=memory, tracer=tracer)
    print("\n" + result.final_text)
    if result.trace_path:
        print(f"\ntrace: {result.trace_path}", file=sys.stderr)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
