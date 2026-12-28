<a href="https://adspooner10-crypto.github.io/agentic-loop-demo/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/header-dark.svg">
    <img src="docs/assets/header-light.svg" width="100%" alt="An agent that catches its own mistake. Claude queries revenue by customer, the database returns an error, Claude fixes the column name, and the answer comes back: the top 3 made 67.6% of $155,475.89.">
  </picture>
</a>

<p align="center">
  <a href="https://adspooner10-crypto.github.io/agentic-loop-demo/"><b>▶ Watch it run in your browser</b></a> &nbsp;·&nbsp;
  <a href="agent/loop.py">Read the loop</a> &nbsp;·&nbsp;
  <a href="docs/HOW_IT_WORKS.md">How it works</a>
</p>

[![tests](https://github.com/adspooner10-crypto/agentic-loop-demo/actions/workflows/tests.yml/badge.svg)](https://github.com/adspooner10-crypto/agentic-loop-demo/actions/workflows/tests.yml)

# Agentic loop demo

This is a small AI agent on Claude that answers questions about a folder of sales data. It uses no framework, so you can see how an agent copes when a tool fails, the money runs out or a person says no.

## Try it

No API key needed. The model's lines are scripted; the queries, the error and the approval step are real.

```bash
git clone https://github.com/adspooner10-crypto/agentic-loop-demo
cd agentic-loop-demo
pip install -r requirements.txt
python -m agent --offline
```

| Then try | What you'll see |
|---|---|
| `python -m agent --verify --offline --yes` | A second agent rejects a wrong answer, and the first one fixes it |
| `python -m agent --offline --yes --budget-usd 0.02` | The run stops when it passes its budget |
| `python -m pytest -q` | 45 tests, no network |

<details>
<summary><b>Run it live on Claude</b></summary>
<br>

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m agent                       # the demo task; asks before every file write
python -m agent "Which region had the most refunds?" --read-only
python -m agent --verify              # a second agent checks the answer before you get it
python -m evals.run_evals             # 4 eval cases, live (costs a few cents)
```

Defaults: model `claude-opus-5-6`, adaptive thinking, effort `medium`, 12 steps max, $1.00 budget per run. Claude Opus 5.6 requires 30-day data retention on the API account.

</details>

## The loop

```mermaid
flowchart LR
  G["<b>Guard</b><br/>out of steps or money?"] --> R["<b>Reason</b><br/>ask Claude"]
  R --> D["<b>Decide</b><br/>finished, or wants a tool?"]
  D -->|wants a tool| A["<b>Act</b><br/>run it, if allowed"]
  A --> O["<b>Observe</b><br/>hand the result back"]
  O --> G
  D -->|finished| F(["Answer"])
  G -->|over a limit| X(["Stop, and say why"])
```

Claude decides what to do next. The code decides whether it may, and when to stop. That code is about 120 lines in [`agent/loop.py`](agent/loop.py).

## What happens when things go wrong

| When | The agent | Where |
|---|---|---|
| A tool fails | Gets the error back with a hint, and tries again | [`executor.py`](agent/executor.py) |
| It repeats itself | Is warned on the third identical call, and stopped after two warnings | [`loop.py`](agent/loop.py) |
| It gets expensive | Stops at a step limit or a dollar limit | [`context.py`](agent/context.py) |
| A person says no | Finishes without writing the file | [`guardrails.py`](agent/guardrails.py) |
| The answer is wrong | Is sent back by a second agent that redid the numbers | [`verify.py`](agent/verify.py) |
| You need to know why | Has logged every step, tool call, token and dollar | [`trace.py`](agent/trace.py) |

## The trap in the data

The task is to find the top three customers for Q3 2026 and their share of revenue. [A note in the folder](sample_workspace/README.txt) says refunded orders don't count.

| | Q3 revenue | Top three |
|---|---:|---|
| Skips the note | $195,038.12 | Apex Robotics, Summit Health, Northwind Traders |
| Reads the note | **$155,475.89** | **Apex Robotics, Northwind Traders, Summit Health** |

One of the evals checks for exactly this mistake.

## Go deeper

- [How it works](docs/HOW_IT_WORKS.md): the loop step by step, the reviewer agent, ten concepts matched to the tests that prove them, and the design decisions
- [Roadmap](docs/ROADMAP.md): planned document retrieval extensions, none built yet

<details>
<summary><b>What's in each file</b></summary>
<br>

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
docs/
  index.html          the landing page
  build.py            refreshes the page and README header from real runs
  HOW_IT_WORKS.md     the full walkthrough
evals/
  cases.json          4 eval cases (outcome + trajectory)
  run_evals.py        eval runner
tests/                45 tests, all offline
sample_workspace/     customers.csv, orders.csv, README.txt
```

</details>
