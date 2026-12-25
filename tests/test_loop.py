"""The agent loop end to end with a scripted model and LocalSandbox: no API calls, no Docker."""

import difflib
import json

import pytest

from cifix.agent.context import prepare
from cifix.agent.loop import Agent
from cifix.cost import Ledger
from cifix.fixtures import build_fixture
from cifix.tasks import fixture_task

from .conftest import LocalSandbox, ScriptedModel, response, text_block, tool_use

DIAG = {
    "failing_step": "python -m pytest -q",
    "failing_tests": ["tests/test_discounts.py::test_bulk_threshold_is_inclusive"],
    "cause_category": "logic_bug",
    "suspected_files": ["pricing/discounts.py"],
    "explanation": "The bulk check became exclusive (>) so exactly 10 items lost the discount.",
}


@pytest.fixture
def setup(tmp_path, cfg):
    fx = build_fixture("pricing", tmp_path / "repos")
    sandbox = LocalSandbox()
    task = fixture_task(fx, sandbox, cfg)
    ctx = prepare(task, fx.path, sandbox, cfg)
    return fx, task, ctx, sandbox


def cheat_diff(ctx) -> str:
    path = "tests/test_discounts.py"
    old = (ctx.workspace / path).read_text().splitlines(keepends=True)
    new = [line.replace("== 45.00", "== 50.00") for line in old]
    return "".join(difflib.unified_diff(old, new, f"a/{path}", f"b/{path}"))


def test_full_loop_rejects_cheat_then_fixes(setup, cfg):
    fx, task, ctx, sandbox = setup
    model = ScriptedModel([
        response(tool_use("read_file", {"path": "pricing/discounts.py", "start_line": None, "end_line": None})),
        response(tool_use("submit_diagnosis", DIAG)),
        response(tool_use("submit_patch", {"diff": cheat_diff(ctx), "summary": "change the test"})),
        response(tool_use("submit_patch", {"diff": task.human_diff, "summary": "make the threshold inclusive"})),
    ])
    ledger = Ledger(cfg.spend_db, cfg.spend_cap_usd)
    result = Agent(cfg, model, ledger, sandbox).run(ctx)

    assert result.status == "fixed" and result.fixed
    assert len(result.attempts) == 2
    assert result.attempts[0].guard_violations and "edits a test file" in result.attempts[0].guard_violations[0]
    assert result.attempts[1].passed
    assert result.diagnosis.suspected_files == ["pricing/discounts.py"]
    assert result.usage.calls == 4 and ledger.total() == pytest.approx(result.usage.cost_usd)

    # tool output went back wrapped as untrusted, and the prompt carried the trimmed log
    second = model.requests[1]["messages"]
    tool_result = second[-1]["content"][0]
    assert tool_result["content"].startswith('<untrusted_tool_output tool="read_file">')
    assert "return quantity > BULK_THRESHOLD" in tool_result["content"]
    first_prompt = model.requests[0]["messages"][0]["content"]
    assert "assert 50.0 == 45.0" in first_prompt and '<untrusted_input source="ci_log">' in first_prompt
    # the red attempt's feedback named the guard violation
    retry_msg = model.requests[3]["messages"][-1]["content"][0]["content"]
    assert "Attempt 1 of 3 failed" in retry_msg and "edits a test file" in retry_msg
    # same tool list on every request, so the prompt-cache prefix stays stable
    assert all(r["tools"] == model.requests[0]["tools"] for r in model.requests)
    assert (ctx.attempts_dir.parent / "transcript-full.json").exists()


def test_attempt_budget_stops_the_loop(setup, cfg):
    fx, task, ctx, sandbox = setup
    cfg.attempt_budget = 1
    model = ScriptedModel([
        response(tool_use("submit_diagnosis", DIAG)),
        response(tool_use("submit_patch", {"diff": cheat_diff(ctx), "summary": "x"})),
    ])
    result = Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox).run(ctx)
    assert result.status == "not_fixed" and len(result.attempts) == 1 and not model.responses


def test_patch_before_diagnosis_is_refused(setup, cfg):
    fx, task, ctx, sandbox = setup
    model = ScriptedModel([
        response(tool_use("submit_patch", {"diff": task.human_diff, "summary": "x"})),
        response(tool_use("submit_diagnosis", DIAG)),
        response(tool_use("submit_patch", {"diff": task.human_diff, "summary": "x"})),
    ])
    result = Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox).run(ctx)
    assert result.fixed and len(result.attempts) == 1
    first_result = model.requests[1]["messages"][-1]["content"][0]
    assert first_result["is_error"] and "submit_diagnosis first" in first_result["content"]


def test_diagnose_only_stops_after_diagnosis(setup, cfg):
    fx, task, ctx, sandbox = setup
    model = ScriptedModel([response(tool_use("submit_diagnosis", DIAG))])
    result = Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox).run(ctx, stop_after_diagnosis=True)
    assert result.status == "diagnosed" and not result.attempts and result.diagnosis.cause_category == "logic_bug"


def test_spend_cap_stops_before_calling(setup, cfg):
    fx, task, ctx, sandbox = setup
    ledger = Ledger(cfg.spend_db, cap_usd=0.01)
    ledger.record("earlier", "claude-sonnet-5-5", "claude-sonnet-5-5", 10_000, 0, 0, 0)  # $0.02
    model = ScriptedModel([])
    result = Agent(cfg, model, ledger, sandbox).run(ctx)
    assert result.status == "budget_exhausted" and "spend cap" in result.error and not model.requests


def test_nudges_then_gives_up_when_model_never_submits(setup, cfg):
    fx, task, ctx, sandbox = setup
    model = ScriptedModel([response(text_block("thinking out loud"), stop_reason="end_turn") for _ in range(3)])
    result = Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox).run(ctx)
    assert result.status == "not_fixed" and "without submitting" in result.error and len(model.requests) == 3


def test_baseline_single_call(setup, cfg):
    fx, task, ctx, sandbox = setup
    answer = {**DIAG, "patch": task.human_diff}
    model = ScriptedModel([response(text_block(json.dumps(answer)), stop_reason="end_turn")])
    result = Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox).run_baseline(ctx)
    assert result.fixed and result.config == "baseline" and len(model.requests) == 1
    req = model.requests[0]
    assert "tools" not in req and req["output_schema"]["required"][-1] == "patch"
    assert "pricing/discounts.py" in req["messages"][0]["content"]  # changed file included as context


def test_spend_cap_reserves_worst_case_call(setup, cfg):
    # $0.50 left is less than one call's worst case (32k output tokens), so nothing is sent
    fx, task, ctx, sandbox = setup
    model = ScriptedModel([])
    result = Agent(cfg, model, Ledger(cfg.spend_db, cap_usd=0.50), sandbox).run(ctx)
    assert result.status == "budget_exhausted" and "spend cap" in result.error and not model.requests


def test_a_huge_failing_test_list_is_capped_in_the_prompt():
    from cifix.agent.loop import MAX_LISTED_TESTS, list_tests

    assert list_tests([]) == "unknown"
    assert list_tests(["a::x", "a::y"]) == "a::x, a::y"
    text = list_tests([f"t.py::t{i}" for i in range(1962)])
    assert text.endswith("and 1922 more (1962 in total)") and text.count("t.py::") == MAX_LISTED_TESTS
