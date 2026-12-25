import pytest

from cifix.cost import Ledger, SpendCapExceeded, cost_usd, worst_case_usd
from cifix.models import CauseCategory, Diagnosis, PatchAttempt, TaskResult, TaskSpec, Usage
from cifix.report import markdown_table, summary_row
from cifix.scoring import score, summarize


def make_task(tid: str, files=("pkg/a.py",), cause=CauseCategory.LOGIC) -> TaskSpec:
    return TaskSpec(task_id=tid, repo="o/r", commit_a="a" * 40, human_files=list(files), cause_label=cause)


def make_result(tid: str, fixed: bool, seconds: float, cost: float, files=("pkg/a.py",),
                cause=CauseCategory.LOGIC, attempts: int = 1) -> TaskResult:
    r = TaskResult(task_id=tid, config="full", model="m", prompt_version="v1", started_at="now",
                   wall_seconds=seconds, fixed=fixed, usage=Usage(cost_usd=cost))
    r.diagnosis = Diagnosis(failing_step="pytest", failing_tests=[], cause_category=cause,
                            suspected_files=list(files), explanation="x")
    r.attempts = [PatchAttempt(attempt=i + 1, diff="", passed=fixed and i == attempts - 1) for i in range(attempts)]
    return r


def test_score_file_hit_and_cause():
    task = make_task("t1", files=["pkg/a.py", "pkg/b.py"])
    r = score(make_result("t1", True, 10, 0.1, files=["./pkg/b.py"]), task)
    assert r.diagnosis_file_hit is True and r.cause_match is True
    r = score(make_result("t1", True, 10, 0.1, files=["pkg/c.py"], cause=CauseCategory.IMPORT), task)
    assert r.diagnosis_file_hit is False and r.cause_match is False


def test_summarize_excludes_flaky_and_computes_medians():
    tasks = {
        "t1": make_task("t1"),
        "t2": make_task("t2"),
        "t3": make_task("t3"),
        "flaky": make_task("flaky", cause=CauseCategory.FLAKY),
    }
    results = [
        score(make_result("t1", True, 10, 0.10, attempts=1), tasks["t1"]),
        score(make_result("t2", True, 30, 0.30, attempts=3), tasks["t2"]),
        score(make_result("t3", False, 20, 0.20, files=["z.py"]), tasks["t3"]),
        make_result("flaky", True, 1, 0.01),
    ]
    s = summarize(results, tasks)
    assert s["tasks"] == 3 and s["fixed"] == 2
    assert s["median_seconds"] == 20 and s["median_cost_usd"] == pytest.approx(0.20)
    assert s["mean_attempts_on_fixed"] == 2
    assert s["diagnosis_accuracy"] == pytest.approx(2 / 3)
    row = summary_row("full loop", s, "claude-sonnet-5-5", "v1", day="2026-12-18")
    assert row["fix rate"] == "fixed 2 of 3"
    assert "| full loop | fixed 2 of 3 |" in markdown_table([row])


def test_cost_matches_published_prices():
    # Sonnet 5.5: $2 in, $2.50 5m cache write, $0.10 cache read, $10 out per MTok
    assert cost_usd("claude-sonnet-5-5", 1_000_000, 0, 0, 0) == pytest.approx(2.0)
    assert cost_usd("claude-sonnet-5-5", 0, 1_000_000, 0, 0) == pytest.approx(10.0)
    assert cost_usd("claude-sonnet-5-5", 0, 0, 1_000_000, 1_000_000) == pytest.approx(2.6)
    assert cost_usd("claude-opus-5-5", 1_000_000, 1_000_000, 0, 0) == pytest.approx(24.0)
    # unknown model is charged at the most expensive known rates
    assert cost_usd("mystery", 1_000_000, 0, 0, 0) >= 5.0


def test_ledger_enforces_cap(tmp_path):
    ledger = Ledger(tmp_path / "spend.db", cap_usd=0.05)
    ledger.check()
    ledger.record("x", "claude-sonnet-5-5", "claude-sonnet-5-5", 10_000, 2_000, 0, 0)  # $0.04
    assert ledger.total() == pytest.approx(0.04)
    with pytest.raises(SpendCapExceeded):
        ledger.check(headroom_usd=0.02)
    # persists across instances
    assert Ledger(tmp_path / "spend.db", cap_usd=0.05).total() == pytest.approx(0.04)


def test_ledger_prices_fallback_at_more_expensive_model(tmp_path):
    ledger = Ledger(tmp_path / "spend.db", cap_usd=100)
    cost = ledger.record("x", "claude-sonnet-5-5", "claude-opus-5", 1_000_000, 0, 0, 0)
    assert cost == pytest.approx(5.0)


def test_worst_case_covers_full_output_budget():
    # Sonnet 5.5 without fallbacks: input at the cache-write rate ($2.50) plus 32k output at $10
    assert worst_case_usd("claude-sonnet-5-5", 1_000, 32_000, fallbacks=False) == pytest.approx(0.3225)
    # with fallbacks another model may serve it, so it is priced at least as high
    assert worst_case_usd("claude-sonnet-5-5", 1_000, 32_000) >= 0.3225
