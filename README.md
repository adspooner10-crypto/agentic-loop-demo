# Agentic loop demo

A small, readable AI agent on Claude Opus 5.6 that answers questions about a folder of sales data. No framework: the whole control loop is about 120 lines in [`agent/loop.py`](agent/loop.py), and everything around it (tools, guardrails, approval, memory, tracing, evals) is a separate file you can read in a few minutes.

It's built to show the difference between an agent demo and an agent system: what happens when a tool fails, when the model loops, when the budget runs out, when a person says no, and how you'd find out afterwards.

```
┌──────────────────────────────────────────────────────────────┐
│ 1. GUARD    stop if out of steps or budget                   │
│ 2. REASON   send the history + tools to Claude               │
│ 3. DECIDE   read stop_reason: finished? wants tools? broke?  │
│ 4. ACT      run each requested tool through the guardrails   │
│ 5. OBSERVE  append the results, then go back to 1            │
└──────────────────────────────────────────────────────────────┘
```

The model decides **what** to do next. The harness decides **whether it may** and **when to stop**.

---

## Run it in one minute (no API key)

```bash
pip install -r requirements.txt
python -m agent --offline --yes      # scripted model, real tools, real trace
python -m pytest -q                  # 45 tests, no network
python -m agent --verify --offline --yes   # two agents: generator and verifier
```

`--offline` replays a scripted set of model turns, but everything else is real: the tools query the actual CSVs, the SQL error comes from SQLite, the approval gate fires, memory is saved and a trace is written to `runs/`. The script includes one deliberate mistake so you can watch the agent recover.

## Run it live on Claude

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m agent                       # the demo task; asks before every file write
python -m agent "Which region had the most refunds?" --read-only
python -m agent --verify              # a second agent checks the answer before you get it
python -m evals.run_evals             # 4 eval cases, live (costs a few cents)
```

Defaults: model `claude-opus-5-6`, adaptive thinking, effort `medium`, 12 steps max, $1.00 budget per run. Claude Opus 5.6 requires 30-day data retention on the API account.

---

## The task

> Which 3 customers brought in the most revenue in Q3 2026, and what share of total Q3 revenue did they account for? Save a short Markdown report to reports/q3_top_customers.md.

The data has a trap: [`sample_workspace/README.txt`](sample_workspace/README.txt) says refunded orders don't count as revenue, and there's a $19,500 refund in Q3. An agent that skips the README gets the ranking wrong. One of the evals checks for exactly that.

## What a run looks like

```
▶ run 20261226-163324-fe431a  model=claude-opus-5-6  task: Which 3 customers brought in the most revenue...
  step 1: model -> tool_use  in=1200 out=150  $0.0078
    says: I'll start by looking at what data is in the workspace.
    tool list_files({"path": "."}) -> ok 5ms
  step 2: model -> tool_use
    tool read_file({"path": "README.txt"}) -> ok 1ms
  step 3: model -> tool_use
    says: Only completed orders count, and Q3 is Jul 1 to Sep 30. Querying revenue by customer.
    tool run_sql({"query": "SELECT customer_id, SUM(total) FROM orders ..."}) -> ERROR 5ms
      Error: SQL error: no such column: total. Tables and columns: customers(...); orders(order_id, customer_id, order_date, amount_usd, status)
  step 4: model -> tool_use
    says: The column is amount_usd, not total. Running the top-3 query and the Q3 total in parallel.
    tool run_sql(top 3 query) -> ok 3ms
    tool run_sql(total query) -> ok 2ms
  step 5: model -> tool_use
    [approval needed] write_file ... Allow this? [y/N] y
    tool write_file({"path": "reports/q3_top_customers.md", ...}) -> ok
  step 6: model -> tool_use
    tool save_note({"note": "orders.amount_usd is TEXT; CAST it. Revenue = status 'completed' only ..."}) -> ok
  step 7: model -> end_turn
■ done: completed after 7 step(s), 7 tool call(s), 8700 in / 1120 out tokens, $0.0572, 0.16s
```

Step 3 is the important one. The tool failed, the error went back to the model as an observation with the information needed to fix it, and step 4 corrected itself. Nothing crashed.

---

## Walk through the loop

Open [`agent/loop.py`](agent/loop.py). It has five marked sections.

**1. GUARD** ([loop.py#L98](agent/loop.py#L98)). Before every model call: have we used `max_steps`? Have we spent the budget? Either one ends the run with a clear `stop_reason` and a partial answer. A runaway agent costs money quietly, so the cap is checked first, every time.

**2. REASON** ([loop.py#L105](agent/loop.py#L105)). Send the system prompt, the full message history and the tool schemas to Claude. The call is wrapped so any API failure (auth, rate limit after retries, connection) becomes a `ModelError` and the run stops cleanly with the trace intact. Token usage and dollar cost are recorded for every call.

**3. DECIDE** ([loop.py#L126](agent/loop.py#L126)). `stop_reason` drives everything:

| stop_reason | What the loop does |
|---|---|
| `end_turn` | Done. Return the answer. |
| `tool_use` | Go to ACT. |
| `pause_turn` | Append and continue (server-side tools). |
| `schema_enforcement_failed` | Discard the response, run none of its tools, resend. Capped at 2 retries. |
| `max_tokens` | Stop. A tool call cut off mid-input can still parse as valid JSON, so it is never run. |
| `refusal` | Stop. (Server-side fallback already tried another model inside the same call.) |
| anything else | Stop and report it. |

**4. ACT** ([loop.py#L153](agent/loop.py#L153)). Each tool call goes through [`executor.py`](agent/executor.py), which applies every safety layer in order: does the tool exist, does this run have its permission tier, is the input valid, does a person approve it, does it finish within the timeout, is the output small enough. **Every failure comes back as an `is_error` tool result with a fix-it hint, never as an exception.** Before executing, the loop also checks for repeats: the same tool with the same input more than twice gets a "you're repeating yourself" error instead, and two of those end the run as `stuck`.

**5. OBSERVE** ([loop.py#L170](agent/loop.py#L170)). All results from one turn go back in **one** user message, each matched to its `tool_use_id`. Then back to step 1.

Two rules hold throughout:
- **History is append-only.** The assistant turn is appended exactly as returned, thinking blocks included, and earlier turns are never edited. Claude Opus 5.6 ties thinking blocks to the conversation that produced them, and the prompt cache depends on a stable prefix. A test checks that every request starts with the previous one.
- **The tool list is fixed and sorted for the run**, which keeps the prompt cache warm from step 2 onward.

---

## Multi-agent: generator and verifier

[`agent/verify.py`](agent/verify.py) adds a second agent whose only job is to check the first one's work. It reuses the same loop; what changes is the role.

```
┌───────────┐  answer + report   ┌─────────────────────────────────┐
│ GENERATOR │ ─────────────────▶ │ VERIFIER                        │
│ (loop.py) │                    │ 1. code checks (cheap, exact)   │
│           │ ◀───────────────── │ 2. verifier agent (read-only,   │
└───────────┘   failures as      │    recomputes the numbers)      │
                feedback         └─────────────────────────────────┘
      repeat until it passes, or max_rounds (default 3) is reached
```

**How a round works.**
1. **Generate.** The generator runs the normal loop on the task. From round 2 on, the task includes the reviewer's failures, and the run starts with a fresh context so the generator fixes the work instead of defending its first attempt.
2. **Check in code first.** Criteria with a `check` function run as plain Python: is the report saved, does the answer state a percentage. They're exact and free, and when one fails the verifier agent isn't called at all.
3. **Then the verifier agent.** For criteria code can't judge ("refunds are excluded", "the numbers match"), a second agent reviews the result. It has read tools and a `submit_verdict` tool, and nothing that writes, so it can't quietly fix the work itself. It sees the generator's final answer and report, never its reasoning, and it recomputes every number with its own SQL.
4. **Pass, or send the failures back.** Each failure says what's wrong and what's correct, so the generator can act on it.

**What the offline demo shows.** In round 1 the generator skips the README and counts refunded orders. Both code checks pass, because the report exists and a share is stated. The verifier reads the README, reruns the queries and rejects it: completed Q3 revenue is $155,475.89, not $195,038.12. In round 2 the generator reads the feedback, fixes the filter and passes.

```
=== verdict for round 1 (verifier): REJECTED ===
    - refunds_excluded: the numbers include refunded orders. Only status = 'completed' counts as revenue.
    - numbers_match: completed Q3 revenue is $155,475.89, not $195,038.12 ...
=== verdict for round 2 (verifier): PASSED ===
◆ passed after 2 round(s), $0.1274 in total
```

**Stop conditions.** `passed`; `rejected` after `max_rounds`; `generator_failed` if the generator's own loop stops early; `verifier_error` if the verifier never submits a verdict (a missing verdict never counts as a pass); `budget_exceeded`, with one budget shared by every round of both agents.

**When to use it.** When there are clear criteria to check against, like tests, a schema or numbers that can be recomputed, and a wrong answer costs more than a second model call. Put every criterion you can into code; use the verifier agent for the rest.

Tests: [`tests/test_verify.py`](tests/test_verify.py) covers the two-round demo, feedback reaching the generator, the verifier's read-only tools, the verifier not seeing the generator's reasoning, code checks skipping the verifier, the retry limit, a missing verdict, a failed generator and the shared budget.

---

## The 10 concepts, and where each one lives

| # | Concept | In this repo | Proved by |
|---|---|---|---|
| 1 | Harness engineering | SDK retries with backoff ([model.py](agent/model.py)), per-run dollar budget ([context.py](agent/context.py)), tool timeouts ([tools.py](agent/tools.py)), tool crashes become errors ([executor.py](agent/executor.py)) | `test_budget_stops_the_run`, `test_crashing_tool_degrades_gracefully`, `test_model_error_stops_cleanly` |
| 2 | Loop engineering | Reason, act, observe in [loop.py](agent/loop.py); stop on `end_turn`; `max_steps`; repeat-call detection | `test_max_steps_guard`, `test_detects_and_stops_a_repeating_loop` |
| 3 | Context engineering | Big tool outputs truncated on the way in, with a pointer to page through; append-only history; retrieval on demand (`read_file` offset, SQL row limit) | `test_big_tool_output_is_truncated`, `test_history_is_append_only` |
| 4 | Tool design | Five tools with clear names and descriptions, strict schemas validated again on our side, errors that say how to fix the call ([workspace_tools.py](agent/workspace_tools.py)) | `test_validation_messages_name_the_fix`, `test_tool_error_is_fed_back_and_agent_recovers` |
| 5 | Memory architecture | Short-term: the message list. Long-term: a capped notes file written only through `save_note`, loaded into the next run's system prompt ([memory.py](agent/memory.py)) | `test_memory_persists_into_the_next_run` |
| 6 | Orchestration | Single agent by default; the generator and verifier pattern adds a read-only reviewer agent with a retry limit ([verify.py](agent/verify.py)) | `test_verifier_catches_the_mistake_and_round_two_passes`, `test_verifier_is_read_only` |
| 7 | Guardrails and permissions | Read / write / memory tiers; tools outside the run's tiers are hidden and also refused; path sandbox (no `..`, absolute paths or symlink escapes); writes only under `reports/`; SQL limited to one SELECT on a `query_only` connection ([guardrails.py](agent/guardrails.py)) | `test_read_only_run_hides_and_blocks_write_tools`, `test_paths_cannot_escape_the_workspace`, `test_sql_is_read_only` |
| 8 | Evals | Outcome checks plus trajectory checks over the trace, 4 cases built from real failure modes ([evals/](evals/)) | `test_outcome_catches_counting_refunds`, `test_trajectory_catches_skipping_the_readme` |
| 9 | Human in the loop | Every write waits for a y/N; no terminal means deny; a decline goes back to the model as "don't retry, finish without it" | `test_human_can_decline_a_write` |
| 10 | Observability | JSONL trace of every step, tool call, approval, token and dollar ([trace.py](agent/trace.py)); `python -m agent.trace runs/<id>.jsonl` replays one | `test_trace_is_valid_jsonl_with_costs` |

---

## Design decisions

**Why a hand-written loop.** The Anthropic SDK has a tool runner that would drive this loop for you, and for many apps that's the right call. Here the point is the control flow: approval gates that can stop a call, loop detection, budget checks between steps, custom tracing. The SDK docs recommend the manual loop for exactly those needs, and it makes the system easy to explain.

**Why one agent, plus a verifier.** Multi-agent setups (an orchestrator handing work to specialist workers) earn their cost when work fans out across many independent sources. This task is sequential: read the notes, query, write. One agent with good tools is cheaper, faster and far easier to debug. The one second agent worth adding here is a verifier, because the answer has criteria that can be checked and a wrong number is costly. If the task became "analyze 200 regional exports", I'd split the reading across workers and keep one agent to combine the results.

**Why validate when the API already enforces the schema.** `strict: true` makes Claude's arguments match the schema, but the executor validates again anyway. The harness shouldn't trust any single layer, and the same executor serves the scripted model in tests, which has no such guarantee.

**Why retries live in the SDK.** The Anthropic SDK already retries rate limits, 5xx errors and timeouts with exponential backoff. A second retry loop on top multiplies wait time and hides failures. The harness only decides what to do once the SDK gives up.

**Refusals.** Requests use server-side fallback (`fallbacks="default"`), so if Opus declines for policy reasons, the API reruns the turn on a fallback model inside the same call. If the whole chain declines, the loop stops with `refused`.

**Known limits.** Tool timeouts use a thread, which can stop waiting but can't kill the work. In production, tools would run in a subprocess or a sandbox (E2B, a container) so a timeout really stops them and a bad tool can't touch the host.

## What I'd add for production

- Run tools in an isolated sandbox, with network off unless a tool needs it.
- Send traces to Langfuse or Phoenix and alert on cost, latency and `stop_reason` mix.
- Grow the eval set from production failures, and run it in CI on every prompt or tool change.
- Async approval (a queue someone reviews) for long-running jobs, instead of a blocking prompt.
- Server-side compaction for runs long enough to fill the context window.

## Roadmap

Planned RAG extensions (schema retrieval for SQL, execution-accuracy evals, a document search tool, evidence grading, a FastAPI wrapper) are listed in [`docs/ROADMAP.md`](docs/ROADMAP.md). None of them are built yet.

---

## Layout

```
agent/
  loop.py             the agent loop (start here)
  verify.py           generator and verifier: a second agent checks the work
  executor.py         one tool call through every safety layer
  tools.py            Tool type, registry, schema validation, timeouts
  workspace_tools.py  list_files, read_file, run_sql, write_file, save_note
  guardrails.py       path sandbox, read-only SQL, approval gate
  context.py          output truncation, token and dollar budget
  memory.py           long-term notes between runs
  model.py            Claude API adapter + scripted model for tests
  trace.py            JSONL tracing and replay
  config.py           every limit in one place
  demo.py             the scripted offline runs
evals/
  cases.json          4 eval cases (outcome + trajectory)
  run_evals.py        eval runner
tests/                45 tests, all offline
sample_workspace/     customers.csv, orders.csv, README.txt
```
