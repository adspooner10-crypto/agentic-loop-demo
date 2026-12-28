# Working on this repo with several AI tools

This repo is built by more than one AI coding tool. They share state through
three files in `docs/`, so any tool can pick up where the last one stopped.

## Roles

| Role | Job | Writes to |
|---|---|---|
| Orchestrator | Breaks the goal into small tasks, orders them, turns review findings into new tasks | `docs/PLAN.md` |
| Implementer | Does the next open task, runs the tests, records what changed | code, `docs/PROGRESS.md` |
| Reviewer | Reads the latest changes without editing code, runs tests and evals, records findings | `docs/REVIEW.md` |

Any tool can take any role. Use a different model for review than the one that wrote the code.

## Rules for every tool

1. Before doing anything, read `AGENTS.md`, `docs/PLAN.md`, `docs/PROGRESS.md` and `docs/REVIEW.md`.
2. Do one task per turn, in your role only. Don't change another role's file except to tick a box.
3. Before you stop, update your file with what you did, what's left and anything the next tool must know.
4. Run `python -m pytest -q` before marking a task done. Don't mark it done if tests fail.
5. Commit your changes and your notes together, with a message that starts with your role, like `implementer: add refund filter`.
6. Never commit API keys or other secrets.

## Starting prompts

Orchestrator:
```
Read AGENTS.md and docs/. As the orchestrator, update docs/PLAN.md: turn any open findings in REVIEW.md into tasks and put the next task first.
```

Implementer:
```
Read AGENTS.md and docs/. As the implementer, do the next open task in docs/PLAN.md, run the tests, then update docs/PROGRESS.md and commit.
```

Reviewer:
```
Read AGENTS.md and docs/. As the reviewer, review the latest commit without editing code, run the tests, then write your findings in docs/REVIEW.md and commit.
```

## Project basics

- Python. Install with `pip install -r requirements.txt`.
- Tests: `python -m pytest -q` (no network needed).
- Offline demo: `python -m agent --offline --yes`.
- The agent loop is in `agent/loop.py`. Evals are in `evals/`.
