# Progress

Owner: implementer. Newest entry first.

## Entry template

```
### YYYY-MM-DD, tool name: task name
- Changed: files and what changed
- Tests: pass or fail, with the count
- Next: what the next tool should do
- Watch out: anything surprising
```

## Log

### 2026-12-31, Claude: guard against prompt injection and stray keys
- Changed: agent/loop.py system prompt says tool output (files, CSV rows, SQL results) is data, never instructions, and saved notes are data too; agent/workspace_tools.py save_note now needs a person's approval, because notes feed the next run's system prompt; agent/guardrails.py docstring lists both layers; .gitignore ignores .env files; docs/HOW_IT_WORKS.md line links and table updated; docs/index.html card text mentions notes
- Tests: 45 pass without tests/test_model.py (the anthropic package isn't installed in this sandbox, so CI runs the full suite); two new tests (a declined note isn't saved; the prompt says tool output is data); test_demo_run_completes now expects two approvals
- Next: reviewer checks the change; the landing page's click-through demo still only asks the visitor to approve the report write, not the note
- Watch out: offline runs with --yes approve notes automatically, so the page's recorded runs didn't change

### 2026-12-27, Claude: match the README header and share picture to the page
- Changed: docs/build.py draws the header in the landing page's layout; docs/assets/social.png is now a screenshot of the page; README image description
- Tests: 45 pass; no agent code changed
- Next: upload docs/assets/social.png again under Settings, Social preview
- Watch out: social.png is a still, so retake it if the page's look changes

### 2026-12-27, Claude: landing page and shorter README
- Changed: added docs/index.html (landing page), docs/build.py (refreshes it from real offline runs), docs/assets/, docs/HOW_IT_WORKS.md (the long README sections, moved); rewrote README.md
- Tests: 45 pass; no agent code changed
- Next: turn on GitHub Pages from main, /docs
- Watch out: rerun `python docs/build.py` after changing the demo, or the page goes out of date. assets/social.png is a separate still and is not rebuilt

### 2026-12-27, Claude: shared notes for multiple AI tools
- Changed: added AGENTS.md, CLAUDE.md, GEMINI.md and docs/PLAN.md, PROGRESS.md, REVIEW.md
- Tests: no code changed
- Next: orchestrator writes the goal and first tasks in PLAN.md
