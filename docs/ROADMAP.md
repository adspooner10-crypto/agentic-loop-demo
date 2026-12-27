# Roadmap: RAG extensions

Everything on this page is **planned, not built**. The repo today is an agent loop over a folder of CSVs: it reads files, runs read-only SQL, writes reports behind an approval gate, and checks its own work with a verifier. It has no document retrieval, no embeddings, no vector store and no web search.

The list below maps the repo to three projects from the "10 RAG Projects" list (Text-to-SQL, Agentic RAG, Production RAG API) so it's clear what already exists and what would come next.

## What already overlaps

| Project | Already in this repo | Not here yet |
| --- | --- | --- |
| 4. Chat with your database (Text-to-SQL) | `run_sql` accepts one `SELECT` on a `query_only` SQLite connection with a row limit; a SQL error goes back to the model with the table and column names, and the agent corrects itself (`test_sql_is_read_only`, `test_tool_error_is_fed_back_and_agent_recovers`) | Retrieved schema descriptions and example question-and-SQL pairs; a scored question set that checks executed results, not SQL text |
| 7. Agentic RAG research assistant | Step cap, dollar budget, repeat-call detection, and a read-only verifier agent that recomputes numbers and sends failures back (`agent/loop.py`, `agent/verify.py`) | Document and web search tools, splitting a question into sub-questions, grading evidence and retrieving again, a single-pass baseline to compare against |
| 10. Production RAG API | JSONL trace of every step, tool call, token and dollar (`agent/trace.py`); offline evals run in CI on every push (`.github/workflows/tests.yml`) | A FastAPI service with streaming, caching, rate limits, a container image, a health check, and a quality, latency and cost dashboard |

## Planned work, in order

- [ ] **Schema retrieval for SQL.** Write a short description for each table and column in `sample_workspace/`, plus 10 example question-and-SQL pairs, and give the agent only the ones that match the question.
- [ ] **Execution-accuracy evals.** Add 20 to 30 questions with the correct result rows and score the executed result. Track valid SQL rate and retries per question.
- [ ] **A document search tool.** Add a `search_docs` read tool over a small set of Markdown policy files (for example, the refund rule now in `README.txt`), returning passages with their file and section so answers can cite them.
- [ ] **Evidence grading.** If retrieved passages don't support an answer, rewrite the query and search again, within the existing step and budget caps. Compare multi-hop accuracy and cost against one search pass.
- [ ] **Service wrapper.** Put the loop behind a FastAPI endpoint with streaming, a timeout, a fallback when the model call fails, and a health check, then add a Dockerfile.

Hybrid keyword-and-vector search and multimodal retrieval (tables and images in PDFs) are out of scope for this repo.
