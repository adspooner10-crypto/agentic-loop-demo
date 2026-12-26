"""Multi-agent pattern: generator and verifier."""

from agent.demo import REPORT, verify_demo_models
from agent.model import ScriptedModel, call, say


def test_verifier_catches_the_mistake_and_round_two_passes(run_verified, workspace):
    generator, verifier = verify_demo_models()
    outcome, _ = run_verified(generator, verifier)
    assert outcome.stop_reason == "passed"
    assert len(outcome.rounds) == 2
    first, second = outcome.rounds
    assert first.checked_by == "verifier" and any("refunded" in f for f in first.failures)
    assert second.failures == []
    assert "67.6%" in outcome.final_text
    assert (workspace / "reports" / "q3_top_customers.md").read_text() == REPORT


def test_feedback_goes_back_to_the_generator(run_verified):
    generator, verifier = verify_demo_models()
    run_verified(generator, verifier)
    round_two_task = generator.requests[4]["messages"][0]["content"]
    assert "A reviewer rejected your previous attempt" in round_two_task
    assert "Only status = 'completed' counts" in round_two_task
    assert len(generator.requests[4]["messages"]) == 1  # a fresh context, not the old conversation


def test_verifier_is_read_only(run_verified):
    generator, verifier = verify_demo_models()
    run_verified(generator, verifier)
    offered = {t["name"] for t in verifier.requests[0]["tools"]}
    assert offered == {"list_files", "read_file", "run_sql", "submit_verdict"}
    assert "strict reviewer" in verifier.requests[0]["system"]


def test_verifier_sees_the_result_not_the_reasoning(run_verified):
    generator, verifier = verify_demo_models()
    run_verified(generator, verifier)
    review_task = verifier.requests[0]["messages"][0]["content"]
    assert "59.8%" in review_task  # the answer it must check
    assert "Querying Q3 revenue by customer" not in review_task  # the generator's working notes


def test_code_checks_run_first_and_skip_the_verifier(run_verified):
    no_report = ScriptedModel([say("Apex Robotics led with 27.8%."), say("Apex Robotics led with 27.8%.")])
    verifier = ScriptedModel([])
    outcome, _ = run_verified(no_report, verifier, max_rounds=2)
    assert outcome.stop_reason == "rejected"
    assert all(r.checked_by == "code" for r in outcome.rounds)
    assert "was not saved" in outcome.rounds[0].failures[0]
    assert verifier.requests == []  # never paid for a model review


def test_retry_limit(run_verified):
    always_wrong = ScriptedModel([say("No idea.")] * 5)
    outcome, _ = run_verified(always_wrong, ScriptedModel([]), max_rounds=3)
    assert outcome.stop_reason == "rejected"
    assert len(outcome.rounds) == 3
    assert "Still failing after 3 rounds" in outcome.final_text


def test_missing_verdict_is_an_error_not_a_pass(run_verified, workspace):
    (workspace / "reports" / "q3_top_customers.md").write_text("x")
    generator = ScriptedModel([say("Share is 50%.")])
    lazy_verifier = ScriptedModel([say("Looks fine to me.")])
    outcome, _ = run_verified(generator, lazy_verifier)
    assert outcome.stop_reason == "verifier_error"


def test_generator_failure_stops_the_pattern(run_verified):
    looping = ScriptedModel([call(("list_files", {"path": "."})) for _ in range(10)])
    outcome, _ = run_verified(looping, ScriptedModel([]))
    assert outcome.stop_reason == "generator_failed"
    assert len(outcome.rounds) == 1


def test_budget_covers_all_rounds(run_verified):
    pricey = ScriptedModel([say("Nothing.", input_tokens=100_000, output_tokens=10_000)] * 5)
    outcome, _ = run_verified(pricey, ScriptedModel([]), budget_usd=1.00, max_rounds=5)
    assert outcome.stop_reason == "budget_exceeded"
    assert outcome.cost_usd >= 1.00
    assert len(outcome.rounds) == 2  # $0.60 each, so a third round never starts


def test_trace_records_each_verdict(run_verified):
    generator, verifier = verify_demo_models()
    _, tracer = run_verified(generator, verifier)
    verdicts = [e for e in tracer.events if e["event"] == "verdict"]
    assert [v["passed"] for v in verdicts] == [False, True]
    assert tracer.events[-1]["event"] == "pattern_end"
