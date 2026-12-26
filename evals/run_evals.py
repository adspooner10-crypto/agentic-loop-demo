"""Evals for the agent: outcome checks (was the answer right?) and trajectory
checks (did it get there the right way?).

    python -m evals.run_evals --offline     # demo case on the scripted model, free
    python -m evals.run_evals               # every case live on Claude (costs money)

Why both kinds: an agent can reach the right number by luck (outcome passes,
trajectory shows it skipped the README), or follow a sensible path and still
get it wrong. Each case here started as a failure worth guarding against, and
the suite should run after every prompt or tool change (regression testing).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from agent.config import AgentConfig
from agent.demo import demo_model
from agent.guardrails import AutoApprover
from agent.loop import RunResult, run_agent
from agent.memory import MemoryStore
from agent.model import AnthropicModel
from agent.trace import Tracer, summarize
from agent.workspace_tools import build_tools

ROOT = Path(__file__).resolve().parent.parent
CASES = Path(__file__).resolve().parent / "cases.json"


def _norm(text: str) -> str:
    return text.replace(",", "").replace("$", "").lower()


def check_outcome(case: dict, result: RunResult, workspace: Path) -> list[str]:
    o, fails = case.get("outcome", {}), []
    answer = _norm(result.final_text)
    for s in o.get("answer_contains", []):
        if _norm(s) not in answer:
            fails.append(f"answer is missing '{s}'")
    for s in o.get("answer_excludes", []):
        if _norm(s) in answer:
            fails.append(f"answer should not contain '{s}'")
    if "file_exists" in o and not (workspace / o["file_exists"]).exists():
        fails.append(f"expected file {o['file_exists']}")
    if "file_absent" in o and (workspace / o["file_absent"]).exists():
        fails.append(f"file {o['file_absent']} should not exist")
    return fails


def check_trajectory(case: dict, events: list[dict]) -> list[str]:
    t, fails = case.get("trajectory", {}), []
    calls = [e for e in events if e["event"] == "tool_call"]
    names = [e["name"] for e in calls]
    for name in t.get("must_call", []):
        if name not in names:
            fails.append(f"never called {name}")
    for name in t.get("must_not_call", []):
        if any(e["name"] == name and not e["is_error"] for e in calls):
            fails.append(f"successfully called {name}, which it should not")
    if "read_before" in t:
        path, tool = t["read_before"]
        first_read = next((i for i, e in enumerate(calls) if e["name"] == "read_file" and e["input"].get("path") == path), None)
        first_tool = next((i for i, e in enumerate(calls) if e["name"] == tool), None)
        if first_tool is not None and (first_read is None or first_read > first_tool):
            fails.append(f"called {tool} before reading {path}")
    steps = sum(1 for e in events if e["event"] == "model_call")
    if steps > t.get("max_steps", 99):
        fails.append(f"took {steps} steps (limit {t['max_steps']})")
    return fails


def run_case(case: dict, *, offline: bool) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        shutil.copytree(ROOT / "sample_workspace", ws, ignore=shutil.ignore_patterns(".agent_memory.json", "*.md"))
        config = AgentConfig(workspace=ws, allowed_permissions=set(case["permissions"]),
                             auto_approve=True, trace_dir=ROOT / "runs" / "evals")
        memory = MemoryStore(ws / ".agent_memory.json")
        tracer = Tracer(config.trace_dir, echo=False)
        model = demo_model() if offline else AnthropicModel(config)
        result = run_agent(case["task"], model=model, registry=build_tools(ws, memory), config=config,
                           approver=AutoApprover(True), memory=memory, tracer=tracer)
        fails = check_outcome(case, result, ws) + check_trajectory(case, tracer.events)
        return {"id": case["id"], "passed": not fails, "failures": fails, **summarize(tracer.events),
                "trace": str(tracer.path)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--offline", action="store_true", help="run the demo case on the scripted model")
    p.add_argument("--case", help="run one case by id")
    args = p.parse_args(argv)

    cases = json.loads(CASES.read_text())
    if args.offline:
        cases = [c for c in cases if c["id"] == "q3_top_customers"]
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]

    results = [run_case(c, offline=args.offline) for c in cases]
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"{mark}  {r['id']:<20} steps={r['model_calls']:<3} tools={r['tool_calls']:<3} "
              f"errors={r['tool_errors']:<2} ${r['cost_usd']:.4f}")
        for f in r["failures"]:
            print(f"        - {f}")
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed, total ${sum(r['cost_usd'] for r in results):.4f}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
