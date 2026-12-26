"""Tool design: a small registry with strict schemas and errors the model can act on.

Principles from the study guide, applied:
- Clear names and descriptions the model can parse.
- Strict input schemas, validated again on our side before anything runs.
- Error messages that tell the agent how to fix the call, not just that it failed.
- Fewer, better tools: four tools cover the whole demo task.
"""

from __future__ import annotations

import concurrent.futures
import json
import time
from dataclasses import dataclass
from typing import Any, Callable


class ToolError(Exception):
    """A failure the model should see and can recover from (bad input, no such file)."""


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    fn: Callable[..., str]
    permission: str = "read"  # read | write | memory
    needs_approval: bool = False  # human must approve each call

    def to_api(self) -> dict[str, Any]:
        """The shape the Messages API expects. strict=True makes Claude's
        arguments match the schema; we still validate (defense in depth)."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "strict": True,
        }


@dataclass
class ToolResult:
    tool_use_id: str
    content: str
    is_error: bool = False
    latency_ms: int = 0

    def to_block(self) -> dict[str, Any]:
        block = {
            "type": "tool_result",
            "tool_use_id": self.tool_use_id,
            "content": self.content,
        }
        if self.is_error:
            block["is_error"] = True
        return block


_JSON_TYPES = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "object": dict,
    "array": list,
}


def validate(schema: dict[str, Any], data: Any) -> list[str]:
    """Minimal JSON Schema check (type, required, enum, additionalProperties,
    minimum/maximum). Returns readable problems; empty list means valid."""
    if not isinstance(data, dict):
        return ["input must be a JSON object"]
    problems = []
    props = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in data:
            problems.append(f"missing required field '{name}'")
    for name, value in data.items():
        if name not in props:
            if schema.get("additionalProperties") is False:
                allowed = ", ".join(sorted(props)) or "none"
                problems.append(f"unknown field '{name}' (allowed: {allowed})")
            continue
        spec = props[name]
        expected = _JSON_TYPES.get(spec.get("type", ""), object)
        if isinstance(value, bool) and spec.get("type") in ("integer", "number"):
            problems.append(f"field '{name}' must be {spec['type']}, got boolean")
            continue
        if not isinstance(value, expected):
            problems.append(
                f"field '{name}' must be {spec.get('type')}, got {type(value).__name__}"
            )
            continue
        if "enum" in spec and value not in spec["enum"]:
            problems.append(f"field '{name}' must be one of {spec['enum']}")
        if "minimum" in spec and value < spec["minimum"]:
            problems.append(f"field '{name}' must be >= {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            problems.append(f"field '{name}' must be <= {spec['maximum']}")
    return problems


class ToolRegistry:
    def __init__(self, tools: list[Tool]):
        self._tools = {t.name: t for t in tools}

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools)

    def offered(self, allowed_permissions: set[str]) -> list[Tool]:
        """Scope tool access per task: only tools in the allowed tiers are sent
        to the model. Sorted by name so the request prefix stays cache-stable."""
        return sorted(
            (t for t in self._tools.values() if t.permission in allowed_permissions),
            key=lambda t: t.name,
        )


def call_with_timeout(fn: Callable[..., str], args: dict, timeout_s: float) -> str:
    """Run a tool with a time limit so one slow tool can't hang the loop.
    (A Python thread can't be killed; a production harness would run tools in
    a subprocess or sandbox such as E2B so a timeout really stops the work.)"""
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn, **args)
    try:
        return future.result(timeout=timeout_s)
    except concurrent.futures.TimeoutError:
        raise ToolError(
            f"timed out after {timeout_s:.0f}s. Try a narrower request."
        ) from None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def timed(fn: Callable[[], ToolResult]) -> ToolResult:
    start = time.perf_counter()
    result = fn()
    result.latency_ms = int((time.perf_counter() - start) * 1000)
    return result


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
