"""Observability: every step, tool call, token and dollar goes into a JSONL trace.

One line per event, so a trace can be grepped, diffed, loaded into pandas, or
shipped to a tracing backend such as Langfuse or Phoenix. Read one back with:

    python -m agent.trace runs/<run_id>.jsonl
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any


def to_jsonable(obj: Any) -> Any:
    """SDK content blocks are pydantic models; scripted ones are dataclasses."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(exclude_none=True)
    if hasattr(obj, "__dataclass_fields__"):
        return {k: to_jsonable(v) for k, v in vars(obj).items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    return obj


class Tracer:
    def __init__(self, trace_dir: Path | None, *, echo: bool = True):
        self.run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.events: list[dict] = []
        self.echo = echo
        self.path: Path | None = None
        if trace_dir is not None:
            trace_dir.mkdir(parents=True, exist_ok=True)
            self.path = trace_dir / f"{self.run_id}.jsonl"

    def event(self, kind: str, **data: Any) -> None:
        record = {"ts": round(time.time(), 3), "run_id": self.run_id, "event": kind, **to_jsonable(data)}
        self.events.append(record)
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps(record, default=str) + "\n")
        if self.echo:
            print(format_event(record), file=sys.stderr)


def format_event(e: dict) -> str:
    kind = e["event"]
    if kind == "run_start":
        return f"▶ run {e['run_id']}  model={e['model']}  task: {' '.join(e['task'].split())[:80]}"
    if kind == "model_call":
        u = e.get("usage", {})
        return (
            f"  step {e['step']}: model -> {e['stop_reason']}  "
            f"in={u.get('input_tokens', 0)} out={u.get('output_tokens', 0)}  "
            f"{e['latency_ms']}ms  ${e['cost_usd']:.4f}"
            + (f"\n    says: {e['text'][:160]}" if e.get("text") else "")
        )
    if kind == "tool_call":
        status = "ERROR" if e["is_error"] else "ok"
        return (
            f"    tool {e['name']}({json.dumps(e['input'])[:100]}) -> {status} {e['latency_ms']}ms\n"
            f"      {e['output_preview'][:160].replace(chr(10), ' | ')}"
        )
    if kind == "approval":
        return f"    approval for {e['tool']}: {'granted' if e['approved'] else 'DENIED'}"
    if kind == "warning":
        return f"    ! {e['message']}"
    if kind == "round_start":
        return f"\n=== round {e['round']}: {e['role']} ==="
    if kind == "verdict":
        status = "PASSED" if e["passed"] else "REJECTED"
        lines = [f"=== verdict for round {e['round']} ({e['checked_by']}): {status} ==="]
        lines += [f"    - {f}" for f in e["failures"]]
        return "\n".join(lines)
    if kind == "pattern_start":
        return f"◆ {e['pattern']}: up to {e['max_rounds']} rounds, criteria: {', '.join(e['criteria'])}"
    if kind == "pattern_end":
        return f"◆ {e['stop_reason']} after {e['rounds']} round(s), ${e['cost_usd']:.4f} in total"
    if kind == "run_end":
        return (
            f"■ done: {e['stop_reason']} after {e['steps']} step(s), {e['tool_calls']} tool call(s), "
            f"{e['input_tokens']} in / {e['output_tokens']} out tokens, ${e['cost_usd']:.4f}, {e['elapsed_s']}s"
        )
    return f"  {kind}: {e}"


def summarize(events: list[dict]) -> dict:
    """Per-run numbers for dashboards and evals."""
    tools = [e for e in events if e["event"] == "tool_call"]
    calls = [e for e in events if e["event"] == "model_call"]
    end = next((e for e in events if e["event"] == "run_end"), {})
    return {
        "stop_reason": end.get("stop_reason"),
        "model_calls": len(calls),
        "tool_calls": len(tools),
        "tool_errors": sum(1 for e in tools if e["is_error"]),
        "tools_used": [e["name"] for e in tools],
        "cost_usd": round(sum(e["cost_usd"] for e in calls), 6),
        "model_latency_ms": sum(e["latency_ms"] for e in calls),
    }


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: python -m agent.trace runs/<run_id>.jsonl", file=sys.stderr)
        return 2
    events = [json.loads(line) for line in Path(argv[0]).read_text().splitlines() if line.strip()]
    for e in events:
        print(format_event(e))
    print("\nsummary:", json.dumps(summarize(events), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
