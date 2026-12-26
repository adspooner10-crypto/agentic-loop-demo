"""The eval checkers themselves need tests, or a broken checker passes everything."""

import json

from agent.loop import RunResult
from evals.run_evals import CASES, check_outcome, check_trajectory, run_case


def _case(case_id):
    return next(c for c in json.loads(CASES.read_text()) if c["id"] == case_id)


def test_demo_case_passes_offline():
    r = run_case(_case("q3_top_customers"), offline=True)
    assert r["passed"], r["failures"]


def test_outcome_catches_counting_refunds(tmp_path):
    wrong = RunResult("completed", "Lumen Studios brought in $33,719.96.", 3, 2, 0.0)
    fails = check_outcome(_case("refund_trap"), wrong, tmp_path)
    assert "answer is missing '14,219.96'" in fails
    assert "answer should not contain '33,719.96'" in fails


def test_trajectory_catches_skipping_the_readme():
    events = [
        {"event": "model_call"},
        {"event": "tool_call", "name": "run_sql", "input": {"query": "SELECT 1"}, "is_error": False},
        {"event": "tool_call", "name": "write_file", "input": {"path": "reports/q3_top_customers.md"}, "is_error": False},
    ]
    fails = check_trajectory(_case("q3_top_customers"), events)
    assert fails == ["called run_sql before reading README.txt"]
