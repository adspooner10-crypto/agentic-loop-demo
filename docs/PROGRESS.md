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

### 2026-12-27, Claude: landing page and shorter README
- Changed: added docs/index.html (landing page), docs/build.py (refreshes it from real offline runs), docs/assets/, docs/HOW_IT_WORKS.md (the long README sections, moved); rewrote README.md
- Tests: 45 pass; no agent code changed
- Next: turn on GitHub Pages from main, /docs
- Watch out: rerun `python docs/build.py` after changing the demo, or the page goes out of date. assets/social.png is a separate still and is not rebuilt

### 2026-12-27, Claude: shared notes for multiple AI tools
- Changed: added AGENTS.md, CLAUDE.md, GEMINI.md and docs/PLAN.md, PROGRESS.md, REVIEW.md
- Tests: no code changed
- Next: orchestrator writes the goal and first tasks in PLAN.md
