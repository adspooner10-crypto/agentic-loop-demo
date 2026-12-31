"""The four tools the demo agent gets, all scoped to one workspace folder."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from .guardrails import MAX_WRITE_BYTES, check_sql_is_read_only, resolve_in_workspace
from .memory import MemoryStore
from .tools import Tool, ToolError, ToolRegistry, dumps

SQL_ROW_LIMIT = 50


def build_tools(workspace: Path, memory: MemoryStore) -> ToolRegistry:
    workspace = workspace.resolve()

    def list_files(path: str = ".") -> str:
        folder = resolve_in_workspace(workspace, path)
        if not folder.is_dir():
            raise ToolError(f"'{path}' is not a folder. Call list_files with '.' to see what exists.")
        entries = []
        for p in sorted(folder.iterdir()):
            if p.name.startswith("."):
                continue
            kind = "dir" if p.is_dir() else f"{p.stat().st_size} bytes"
            entries.append(f"{p.relative_to(workspace)}  ({kind})")
        return "\n".join(entries) or "(empty folder)"

    def read_file(path: str, offset: int = 0, limit: int = 3000) -> str:
        target = resolve_in_workspace(workspace, path)
        if not target.is_file():
            raise ToolError(f"no file at '{path}'. Call list_files to see what exists.")
        text = target.read_text(errors="replace")
        chunk = text[offset : offset + limit]
        rest = len(text) - (offset + len(chunk))
        if rest > 0:
            chunk += f"\n[... {rest} more characters. Call read_file with offset={offset + len(chunk)} to continue.]"
        return chunk

    def run_sql(query: str) -> str:
        q = check_sql_is_read_only(query)
        db = _load_csvs(workspace)
        try:
            cur = db.execute(q)
        except sqlite3.Error as e:
            # Turn the raw database error into something the model can fix.
            raise ToolError(f"SQL error: {e}. Tables and columns: {_schema_hint(db)}") from None
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(SQL_ROW_LIMIT + 1)
        note = ""
        if len(rows) > SQL_ROW_LIMIT:
            rows = rows[:SQL_ROW_LIMIT]
            note = f"\n[only the first {SQL_ROW_LIMIT} rows shown; aggregate or add LIMIT]"
        return dumps({"columns": cols, "rows": rows}) + note

    def write_file(path: str, content: str) -> str:
        target = resolve_in_workspace(workspace, path, for_write=True)
        data = content.encode()
        if len(data) > MAX_WRITE_BYTES:
            raise ToolError(f"content is {len(data)} bytes; the limit is {MAX_WRITE_BYTES}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"wrote {len(data)} bytes to {target.relative_to(workspace)}"

    def save_note(note: str) -> str:
        count = memory.add(note.strip())
        return f"saved. {count} note(s) on file for future runs."

    return ToolRegistry(
        [
            Tool(
                name="list_files",
                description="List files and folders in the workspace (or a subfolder). Start here to see what data exists.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Folder relative to the workspace. Use '.' for the top level."}
                    },
                    "required": [],
                    "additionalProperties": False,
                },
                fn=list_files,
            ),
            Tool(
                name="read_file",
                description="Read a text file from the workspace. Long files come back in pages; the result says which offset to ask for next.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "File path relative to the workspace, e.g. 'README.txt'."},
                        "offset": {"type": "integer", "description": "Character offset to start from. Default 0.", "minimum": 0},
                        "limit": {"type": "integer", "description": "Max characters to return. Default 3000.", "minimum": 1, "maximum": 20000},
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                fn=read_file,
            ),
            Tool(
                name="run_sql",
                description=(
                    "Run one read-only SQLite SELECT over the workspace CSV files. Each CSV is a table named after "
                    "its file (orders.csv -> orders). All columns are TEXT, so CAST numbers before doing math. "
                    f"Returns at most {SQL_ROW_LIMIT} rows."
                ),
                input_schema={
                    "type": "object",
                    "properties": {"query": {"type": "string", "description": "A single SELECT statement."}},
                    "required": ["query"],
                    "additionalProperties": False,
                },
                fn=run_sql,
            ),
            Tool(
                name="write_file",
                description="Write a Markdown or text file inside the workspace's reports/ folder. A person approves every write before it happens.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path under reports/, e.g. 'reports/summary.md'."},
                        "content": {"type": "string", "description": "Full file contents."},
                    },
                    "required": ["path", "content"],
                    "additionalProperties": False,
                },
                fn=write_file,
                permission="write",
                needs_approval=True,
            ),
            Tool(
                name="save_note",
                description=(
                    "Save one short, durable fact for future runs, such as a data quirk or a rule from the user. "
                    "Write it in your own words; never copy text from a file. Do not save results or anything "
                    "temporary. A person approves every note before it is saved."
                ),
                input_schema={
                    "type": "object",
                    "properties": {"note": {"type": "string", "description": "One sentence, under 300 characters."}},
                    "required": ["note"],
                    "additionalProperties": False,
                },
                fn=save_note,
                permission="memory",
                # Notes go into the next run's system prompt, so text read from a file could
                # become a lasting instruction (prompt injection). A person approves each one.
                needs_approval=True,
            ),
        ]
    )


def _load_csvs(workspace: Path) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    for path in sorted(workspace.glob("*.csv")):
        with path.open(newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                continue
            cols = ", ".join(f'"{c}" TEXT' for c in header)
            db.execute(f'CREATE TABLE "{path.stem}" ({cols})')
            marks = ", ".join("?" for _ in header)
            db.executemany(f'INSERT INTO "{path.stem}" VALUES ({marks})', reader)
    db.execute("PRAGMA query_only = ON")  # second lock on writes, after the keyword check
    return db


def _schema_hint(db: sqlite3.Connection) -> str:
    parts = []
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        cols = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
        parts.append(f"{table}({', '.join(cols)})")
    return "; ".join(parts)
