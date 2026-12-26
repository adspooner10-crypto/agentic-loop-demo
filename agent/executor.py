"""Runs one tool call through every safety layer, and always returns a result.

The rule: a tool failure is an observation, not a crash. Whatever goes wrong
(unknown tool, bad input, permission, a person saying no, a timeout, a bug in
the tool), the model gets an is_error result that says what happened and what
to try instead. That's graceful degradation, and it's what lets the agent
self-correct on the next step.
"""

from __future__ import annotations

from typing import Any

from .config import AgentConfig
from .context import truncate
from .guardrails import Approver
from .tools import ToolError, ToolRegistry, ToolResult, call_with_timeout, dumps, timed, validate
from .trace import Tracer


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, config: AgentConfig, approver: Approver, tracer: Tracer):
        self.registry = registry
        self.config = config
        self.approver = approver
        self.tracer = tracer

    def run(self, call: Any) -> ToolResult:
        result = timed(lambda: self._run(call))
        self.tracer.event(
            "tool_call",
            name=call.name,
            input=call.input,
            is_error=result.is_error,
            latency_ms=result.latency_ms,
            output_chars=len(result.content),
            output_preview=result.content[:300],
        )
        return result

    def _run(self, call: Any) -> ToolResult:
        def error(msg: str) -> ToolResult:
            return ToolResult(call.id, f"Error: {msg}", is_error=True)

        tool = self.registry.get(call.name)
        if tool is None:
            return error(f"no tool named '{call.name}'. Available: {', '.join(self.registry.names())}")

        # Guardrail 2: enforce permissions at execution time, not only by hiding tools.
        if tool.permission not in self.config.allowed_permissions:
            return error(f"'{tool.name}' needs '{tool.permission}' permission, which this run does not have")

        problems = validate(tool.input_schema, call.input)
        if problems:
            return error("invalid input: " + "; ".join(problems) + ". Fix these fields and call again.")

        # Human in the loop: irreversible or outward actions wait for a person.
        if tool.needs_approval and not self.config.auto_approve:
            summary = dumps(call.input)
            if len(summary) > 600:
                summary = summary[:600] + "..."
            approved = self.approver.approve(tool.name, summary)
            self.tracer.event("approval", tool=tool.name, approved=approved)
            if not approved:
                return error(
                    "a person declined this action. Do not retry it. Finish the task without it, "
                    "and say in your answer what you would have written."
                )

        try:
            output = call_with_timeout(tool.fn, call.input, self.config.tool_timeout_s)
        except ToolError as e:
            return error(str(e))
        except Exception as e:  # a bug in a tool must not kill the run
            return error(f"the tool crashed ({type(e).__name__}: {e}). Try a different approach.")

        # Context engineering: big outputs are cut before they enter the history.
        return ToolResult(call.id, truncate(output, self.config.max_tool_output_chars))
