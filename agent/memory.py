"""Memory architecture.

Short-term memory is the message list inside one run.
Long-term memory is this small notes file, which survives between runs:
- The agent writes to it only through the save_note tool (an explicit,
  logged action), never silently.
- Notes are loaded into the system prompt at the start of the next run.
- Only durable facts belong here (data quirks, user preferences), not
  intermediate results, and the store is capped so it can't grow forever.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

MAX_NOTES = 20
MAX_NOTE_CHARS = 300


class MemoryStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text())
        except json.JSONDecodeError:
            return []  # a corrupt memory file must not break the agent

    def add(self, note: str) -> int:
        notes = self.load()
        if any(n["note"] == note for n in notes):
            return len(notes)
        notes.append(
            {"note": note[:MAX_NOTE_CHARS], "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        )
        notes = notes[-MAX_NOTES:]
        self.path.write_text(json.dumps(notes, indent=2))
        return len(notes)

    def as_prompt(self) -> str:
        notes = self.load()
        if not notes:
            return "No notes from earlier runs."
        return "\n".join(f"- {n['note']}" for n in notes)
