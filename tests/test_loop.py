"""Loop engineering: the happy path and every way a run can stop."""

import json

from agent.demo import DEMO_TASK, demo_model
from agent.model import ModelError, ScriptedModel, ScriptedResponse, TextBlock, ToolUseBlock, Usage, call, say


def test_demo_run_completes_and_writes_report(run, workspace):
    result, tracer, approver = run(demo_model(), task=DEMO_TASK)
    assert result.stop_reason == "completed"
    assert result.steps == 7
    assert "67.6%" in result.final_text
    report = (workspace / "reports" / "q3_top_customers.md").read_text()
    assert "Apex Robotics" in report
    assert [name for name, _ in approver.requests] == ["write_file", "save_note"]  # a person approves each


def test_results_go_back_in_one_message_matched_by_id(run):
    model = ScriptedModel([
        call(("list_files", {"path": "."}), ("read_file", {"path": "README.txt"})),
        say("done"),
    ])
    run(model)
    second_request = model.requests[1]["messages"]
    assistant, results = second_request[-2], second_request[-1]
    asked = [b.id for b in assistant["content"] if b.type == "tool_use"]
    assert results["role"] == "user"
    assert [b["tool_use_id"] for b in results["content"]] == asked


def test_history_is_append_only(run):
    model = demo_model()
    run(model, task=DEMO_TASK)
    for earlier, later in zip(model.requests, model.requests[1:]):
        assert later["messages"][: len(earlier["messages"])] == earlier["messages"]


def test_max_steps_guard(run):
    # A model that never stops asking for (different) tools.
    model = ScriptedModel([call(("read_file", {"path": "README.txt", "offset": i})) for i in range(50)])
    result, _, _ = run(model, max_steps=4)
    assert result.stop_reason == "max_steps"
    assert result.steps == 4


def test_detects_and_stops_a_repeating_loop(run):
    model = ScriptedModel([call(("list_files", {"path": "."})) for _ in range(10)])
    result, tracer, _ = run(model, max_repeat_calls=2, max_loop_warnings=2)
    assert result.stop_reason == "stuck"
    warnings = [e for e in tracer.events if e["event"] == "warning"]
    assert len(warnings) == 2
    # The model was told, in a tool result, that it was repeating itself.
    last_results = model.requests[-1]["messages"][-1]["content"]
    assert "already called list_files" in last_results[0]["content"]


def test_budget_stops_the_run(run):
    expensive = [call(("list_files", {"path": "."}), input_tokens=100_000, output_tokens=10_000)] * 5
    result, _, _ = run(ScriptedModel(expensive), budget_usd=0.50)
    assert result.stop_reason == "budget_exceeded"
    assert result.steps == 1  # one call cost $0.60, so no second call was made


def test_tool_error_is_fed_back_and_agent_recovers(run):
    model = ScriptedModel([
        call(("read_file", {"path": "nope.csv"})),
        call(("read_file", {"path": "README.txt"})),
        say("recovered"),
    ])
    result, _, _ = run(model)
    assert result.stop_reason == "completed"
    error_block = model.requests[1]["messages"][-1]["content"][0]
    assert error_block["is_error"] is True
    assert "list_files" in error_block["content"]  # the error says how to fix it


def test_model_error_stops_cleanly(run):
    result, tracer, _ = run(ScriptedModel([ModelError("rate_limited", "429 after retries")]))
    assert result.stop_reason == "model_error"
    assert tracer.events[-1]["event"] == "run_end"


def test_refusal_and_max_tokens_never_run_tools(run, workspace):
    cut_off = ScriptedResponse(
        [ToolUseBlock("toolu_x", "write_file", {"path": "reports/a.md", "content": "half"})], "max_tokens"
    )
    result, _, approver = run(ScriptedModel([cut_off]))
    assert result.stop_reason == "truncated"
    assert not (workspace / "reports" / "a.md").exists()
    assert approver.requests == []

    refused = ScriptedResponse([TextBlock("")], "refusal")
    result, _, _ = run(ScriptedModel([refused]))
    assert result.stop_reason == "refused"


def test_schema_enforcement_failure_is_discarded_and_retried(run):
    bad = ScriptedResponse([ToolUseBlock("toolu_bad", "run_sql", {"query": 1})], "schema_enforcement_failed")
    model = ScriptedModel([bad, say("ok")])
    result, _, _ = run(model)
    assert result.stop_reason == "completed"
    # The failed response was never appended, so the retry resent the same history.
    assert model.requests[0]["messages"] == model.requests[1]["messages"]


def test_trace_is_valid_jsonl_with_costs(run):
    result, tracer, _ = run(demo_model(), task=DEMO_TASK)
    lines = [json.loads(line) for line in open(result.trace_path)]
    kinds = [e["event"] for e in lines]
    assert kinds[0] == "run_start" and kinds[-1] == "run_end"
    assert kinds.count("model_call") == 7
    assert kinds.count("tool_call") == 7
    assert lines[-1]["cost_usd"] > 0
