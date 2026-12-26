"""A scripted run of the demo task, so anyone can watch the loop work with no
API key and no cost. The model's turns are canned; everything else is real:
the tools run on the real CSVs, the guardrails and approval gate fire, the
SQL error comes from SQLite, and the trace is written to runs/.

The script deliberately includes one mistake (a wrong column name) so you can
see the error go back to the model and the next step correct it.
"""

from __future__ import annotations

from .model import ScriptedModel, call, say

DEMO_TASK = (
    "Which 3 customers brought in the most revenue in Q3 2026, and what share of total "
    "Q3 revenue did they account for? Save a short Markdown report to reports/q3_top_customers.md."
)

TOP3_SQL = (
    "SELECT c.name, ROUND(SUM(CAST(o.amount_usd AS REAL)), 2) AS revenue "
    "FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
    "WHERE o.status = 'completed' AND o.order_date BETWEEN '2026-07-01' AND '2026-09-30' "
    "GROUP BY c.name ORDER BY revenue DESC LIMIT 3"
)
TOTAL_SQL = (
    "SELECT ROUND(SUM(CAST(amount_usd AS REAL)), 2) AS total_revenue, COUNT(*) AS orders "
    "FROM orders WHERE status = 'completed' AND order_date BETWEEN '2026-07-01' AND '2026-09-30'"
)

REPORT = """# Q3 2026: top customers by revenue

Revenue counts completed orders only (refunds excluded), July 1 to September 30, 2026.

| Rank | Customer | Revenue (USD) | Share of Q3 |
|---|---|---:|---:|
| 1 | Apex Robotics | 43,297.95 | 27.8% |
| 2 | Northwind Traders | 31,966.17 | 20.6% |
| 3 | Summit Health | 29,782.59 | 19.2% |
| | **Top 3 total** | **105,046.71** | **67.6%** |

Total Q3 revenue: $155,475.89 across 43 completed orders.

Method: two read-only SQL queries over orders.csv joined to customers.csv.
"""


def demo_model() -> ScriptedModel:
    return ScriptedModel(
        [
            call(("list_files", {"path": "."}), text="I'll start by looking at what data is in the workspace."),
            call(("read_file", {"path": "README.txt"}), text="There's a README. Reading it for definitions before I query."),
            call(
                ("run_sql", {"query": "SELECT customer_id, SUM(total) FROM orders GROUP BY customer_id"}),
                text="Only completed orders count, and Q3 is Jul 1 to Sep 30. Querying revenue by customer.",
            ),
            call(
                ("run_sql", {"query": TOP3_SQL}),
                ("run_sql", {"query": TOTAL_SQL}),
                text="The column is amount_usd, not total. Running the top-3 query and the Q3 total in parallel.",
            ),
            call(
                ("write_file", {"path": "reports/q3_top_customers.md", "content": REPORT}),
                text="Top 3 come to $105,046.71 of $155,475.89, which is 67.6%. Writing the report.",
            ),
            call(
                ("save_note", {"note": "orders.amount_usd is TEXT; CAST it. Revenue = status 'completed' only (refunds excluded)."}),
                text="Saving the data quirk so the next run doesn't trip on it.",
            ),
            say(
                "The top 3 Q3 2026 customers were Apex Robotics ($43,297.95), Northwind Traders ($31,966.17) "
                "and Summit Health ($29,782.59). Together they brought in $105,046.71, which is 67.6% of the "
                "$155,475.89 in completed Q3 revenue. Refunded orders are excluded. The report is in "
                "reports/q3_top_customers.md."
            ),
        ]
    )


# --- Generator and verifier demo ---------------------------------------------
# Round 1: the generator skips the README and counts refunded orders. The code
# checks pass (the report exists, a share is stated), but the verifier agent
# recomputes the numbers and rejects it. Round 2: the generator reads the
# feedback, fixes the query, and the verifier passes it.

ALL_ORDERS_TOP3_SQL = TOP3_SQL.replace("o.status = 'completed' AND ", "")
ALL_ORDERS_TOTAL_SQL = TOTAL_SQL.replace("status = 'completed' AND ", "")

WRONG_REPORT = """# Q3 2026: top customers by revenue

| Rank | Customer | Revenue (USD) |
|---|---|---:|
| 1 | Apex Robotics | 43,297.95 |
| 2 | Summit Health | 36,884.40 |
| 3 | Northwind Traders | 36,400.26 |

The top 3 brought in $116,582.61 of $195,038.12 (59.8%).
"""


def verify_demo_models() -> tuple[ScriptedModel, ScriptedModel]:
    generator = ScriptedModel(
        [
            # Round 1: rushed, skips the README.
            call(("list_files", {"path": "."}), text="Looking at the data."),
            call(
                ("run_sql", {"query": ALL_ORDERS_TOP3_SQL}),
                ("run_sql", {"query": ALL_ORDERS_TOTAL_SQL}),
                text="Querying Q3 revenue by customer and the Q3 total.",
            ),
            call(("write_file", {"path": "reports/q3_top_customers.md", "content": WRONG_REPORT}), text="Writing the report."),
            say(
                "The top 3 Q3 customers were Apex Robotics, Summit Health and Northwind Traders, with "
                "$116,582.61 of $195,038.12 in Q3 revenue (59.8%). The report is in reports/q3_top_customers.md."
            ),
            # Round 2: fresh run with the reviewer's feedback in the task.
            call(("read_file", {"path": "README.txt"}), text="The reviewer says refunds must be excluded. Checking the README."),
            call(
                ("run_sql", {"query": TOP3_SQL}),
                ("run_sql", {"query": TOTAL_SQL}),
                text="Only completed orders count. Rerunning both queries with that filter.",
            ),
            call(("write_file", {"path": "reports/q3_top_customers.md", "content": REPORT}), text="Rewriting the report."),
            say(
                "The top 3 Q3 2026 customers were Apex Robotics ($43,297.95), Northwind Traders ($31,966.17) "
                "and Summit Health ($29,782.59). Together they brought in $105,046.71, which is 67.6% of the "
                "$155,475.89 in completed Q3 revenue. Refunded orders are excluded. The report is in "
                "reports/q3_top_customers.md."
            ),
        ]
    )
    verifier = ScriptedModel(
        [
            # Review of round 1: recomputes and rejects.
            call(("read_file", {"path": "README.txt"}), text="Reading the rules the work must follow."),
            call(
                ("run_sql", {"query": TOP3_SQL}),
                ("run_sql", {"query": TOTAL_SQL}),
                text="The README says only completed orders count. Recomputing with that rule.",
            ),
            call(
                (
                    "submit_verdict",
                    {
                        "passed": False,
                        "failures": [
                            "refunds_excluded: the numbers include refunded orders. Only status = 'completed' counts as revenue.",
                            "numbers_match: completed Q3 revenue is $155,475.89, not $195,038.12, and the top 3 are "
                            "Apex Robotics, Northwind Traders and Summit Health, in that order.",
                        ],
                    },
                ),
                text="The numbers don't match. Recording the failures.",
            ),
            say("Rejected: refunded orders were counted."),
            # Review of round 2: recomputes and passes.
            call(
                ("run_sql", {"query": TOP3_SQL}),
                ("run_sql", {"query": TOTAL_SQL}),
                text="Recomputing the new numbers.",
            ),
            call(("submit_verdict", {"passed": True, "failures": []}), text="Every number matches and refunds are excluded."),
            say("Passed."),
        ]
    )
    return generator, verifier
