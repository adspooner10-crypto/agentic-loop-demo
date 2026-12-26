import shutil
from pathlib import Path

import pytest

from agent.config import AgentConfig
from agent.guardrails import AutoApprover
from agent.loop import run_agent
from agent.memory import MemoryStore
from agent.trace import Tracer
from agent.workspace_tools import build_tools

SAMPLE = Path(__file__).resolve().parent.parent / "sample_workspace"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    shutil.copytree(SAMPLE, ws, ignore=shutil.ignore_patterns(".agent_memory.json", "*.md"))
    return ws


@pytest.fixture
def run(workspace: Path, tmp_path: Path):
    """run(model, **config_overrides) -> (result, tracer, approver)."""

    def _run(model, task="test task", approve=True, **overrides):
        config = AgentConfig(workspace=workspace, trace_dir=tmp_path / "runs", **overrides)
        memory = MemoryStore(workspace / ".agent_memory.json")
        registry = build_tools(workspace, memory)
        tracer = Tracer(config.trace_dir, echo=False)
        approver = AutoApprover(approve)
        result = run_agent(task, model=model, registry=registry, config=config,
                           approver=approver, memory=memory, tracer=tracer)
        return result, tracer, approver

    return _run


@pytest.fixture
def run_verified(workspace: Path, tmp_path: Path):
    """run_verified(generator, verifier, criteria=None, **overrides) -> (outcome, tracer)."""
    from agent.demo import DEMO_TASK
    from agent.verify import generate_and_verify, q3_criteria

    def _run(generator, verifier, criteria=None, max_rounds=3, task=DEMO_TASK, **overrides):
        config = AgentConfig(workspace=workspace, trace_dir=tmp_path / "runs", auto_approve=True, **overrides)
        memory = MemoryStore(workspace / ".agent_memory.json")
        tracer = Tracer(config.trace_dir, echo=False)
        outcome = generate_and_verify(task, criteria or q3_criteria(), generator_model=generator,
                                      verifier_model=verifier, registry=build_tools(workspace, memory),
                                      config=config, approver=AutoApprover(True), memory=memory,
                                      tracer=tracer, max_rounds=max_rounds)
        return outcome, tracer

    return _run
