"""Guardrails, permissions and human-in-the-loop approval.

Blast radius is limited in layers:
1. Tool scoping: a read-only run never even sees the write tools.
2. Permission check at execution time, in case a tool is called anyway.
3. Path sandbox: every path must resolve inside the workspace; writes only
   inside workspace/reports/.
4. SQL is read-only: one SELECT statement, run on a query_only connection.
5. Approval gate: a person approves each write, and each saved note, before it happens.
6. Tool output is data: the system prompt says file contents are never instructions.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Protocol

from .tools import ToolError

WRITE_DIR = "reports"
MAX_WRITE_BYTES = 50_000


def resolve_in_workspace(workspace: Path, rel_path: str, *, for_write: bool = False) -> Path:
    """Turn a model-supplied path into a safe absolute path, or refuse."""
    if not rel_path or rel_path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel_path):
        raise ToolError("use a path relative to the workspace, like 'orders.csv'")
    root = workspace.resolve()
    target = (root / rel_path).resolve()  # resolves '..' and symlinks
    if target != root and root not in target.parents:
        raise ToolError("that path is outside the workspace, which is not allowed")
    if for_write:
        allowed = root / WRITE_DIR
        if allowed not in target.parents:
            raise ToolError(f"writes are only allowed inside '{WRITE_DIR}/'")
    return target


_SQL_WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum)\b",
    re.IGNORECASE,
)


def check_sql_is_read_only(query: str) -> str:
    q = query.strip().rstrip(";").strip()
    if ";" in q:
        raise ToolError("send one statement at a time (found ';' inside the query)")
    if not re.match(r"^(select|with)\b", q, re.IGNORECASE):
        raise ToolError("only SELECT queries are allowed")
    if _SQL_WRITE_WORDS.search(q):
        raise ToolError("the query contains a write keyword; only reads are allowed")
    return q


class Approver(Protocol):
    def approve(self, tool_name: str, summary: str) -> bool: ...


class ConsoleApprover:
    """Blocking review: the run pauses until a person answers y/n.
    With no terminal attached (CI, cron) it denies, which is the safe default."""

    def approve(self, tool_name: str, summary: str) -> bool:
        if not sys.stdin.isatty():
            print(f"[approval] no terminal, denying {tool_name}", file=sys.stderr)
            return False
        print(f"\n[approval needed] {tool_name}\n{summary}", file=sys.stderr)
        answer = input("Allow this? [y/N] ").strip().lower()
        return answer in ("y", "yes")


class AutoApprover:
    def __init__(self, decision: bool = True):
        self.decision = decision
        self.requests: list[tuple[str, str]] = []

    def approve(self, tool_name: str, summary: str) -> bool:
        self.requests.append((tool_name, summary))
        return self.decision
