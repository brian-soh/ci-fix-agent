"""The design experiments: features and architectures, offline, with a scripted model."""

import json

import pytest

from cifix import gitutil
from cifix.agent import variants
from cifix.agent.context import prepare
from cifix.agent.loop import Agent
from cifix.cost import Ledger
from cifix.fixtures import build_fixture
from cifix.lab import arch, run as lab
from cifix.lab.gate import Gate, allowed
from cifix.tasks import fixture_task

from .conftest import LocalSandbox, ScriptedModel, response, text_block, tool_use
from .test_loop import DIAG

GOOD = {"path": "pricing/discounts.py", "old_string": "return quantity > BULK_THRESHOLD",
        "new_string": "return quantity >= BULK_THRESHOLD"}
BAD = {**GOOD, "new_string": "return quantity > BULK_THRESHOLD + 5"}
NOPLACE = {**GOOD, "old_string": "no such line"}


@pytest.fixture
def ctx(tmp_path, cfg):
    fx = build_fixture("pricing", tmp_path / "repos")
    task = fixture_task(fx, LocalSandbox(), cfg)
    return prepare(task, fx.path, LocalSandbox(), cfg)


def agent(cfg, features, responses, sandbox=None):
    cfg.features = features
    model = ScriptedModel(responses)
    model.cfg = cfg
    return Agent(cfg, model, Ledger(cfg.spend_db, 100), sandbox or LocalSandbox()), model


def answer(**data):
    return response(text_block(json.dumps(data)), stop_reason="end_turn")


def test_scoped_runs_only_related_files_but_still_checks_the_target(ctx, cfg):
    a, model = agent(cfg, ["worktree", "scoped"], [
        response(tool_use("submit_diagnosis", DIAG)), response(tool_use("edit_file", GOOD)),
        response(tool_use("submit_patch", {"summary": "x"}))])
    result = a.run(ctx)
    assert result.fixed and result.attempts[0].scope[0] == "tests/test_discounts.py"
    assert {n.split("::")[0] for n in result.attempts[0].full.outcomes} <= set(result.attempts[0].scope)


def test_nodiag_removes_the_step_and_accepts_a_patch_at_once(ctx, cfg):
    a, model = agent(cfg, ["worktree", "nodiag"], [
        response(tool_use("edit_file", GOOD)), response(tool_use("submit_patch", {"summary": "x"}))])
    assert a.run(ctx).fixed
    sent = model.requests[0]
    assert "submit_diagnosis" not in [t["name"] for t in sent["tools"]]
    assert "submit_diagnosis" not in sent["system"] + sent["messages"][0]["content"]


def test_fresh_restarts_with_a_note_and_a_clean_tree(ctx, cfg):
    a, model = agent(cfg, ["worktree", "nodiag", "fresh"], [
        response(tool_use("edit_file", BAD)), response(tool_use("submit_patch", {"summary": "x"})),
        response(tool_use("edit_file", GOOD)), response(tool_use("submit_patch", {"summary": "y"}))])
    result = a.run(ctx)
    assert result.fixed and [x.passed for x in result.attempts] == [False, True]
    assert len(model.requests[2]["messages"]) == 1 and "BULK_THRESHOLD + 5" in model.requests[2]["messages"][0]["content"]
    saved = json.loads((ctx.attempts_dir.parent / "transcript-full.json").read_text(encoding="utf-8"))
    assert len(saved["messages"]) == 5 + 5


def test_tool_counts_by_type(tmp_path):
    use = {"type": "tool_use", "name": "shell"}
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": [use, use]}]}))
    assert lab.tool_counts(path) == {"shell": 2} and lab.tool_counts(tmp_path / "none.json") == {}


def test_symbols_and_context_features(ctx, cfg):
    a, model = agent(cfg, ["symbols", "repomap", "diffup", "nolog"], [
        response(tool_use("find_symbol", {"name": "BULK_THRESHOLD"})), response(tool_use("submit_diagnosis", DIAG)),
        response(tool_use("submit_patch", {"diff": ctx.task.human_diff, "summary": "x"}))])
    assert a.run(ctx).fixed
    first = model.requests[0]["messages"][0]["content"]
    assert "pricing/discounts.py: " in first and "diff_from_last_green" in first and "the log is not available" in first
    assert "assert 50.0 == 45.0" not in first
    assert "defined (1):" in model.requests[1]["messages"][-1]["content"][0]["content"]


def test_shell_keeps_source_edits_and_undoes_test_edits(ctx, cfg):
    class Box(LocalSandbox):
        def script(self, slug, env, tree, command, timeout_s):
            text = (tree / "pricing/discounts.py").read_text().replace("> BULK", ">= BULK")
            return "exit 0", {"pricing/discounts.py": text.encode(), "tests/test_discounts.py": b""}, ["tests/conftest.py"]

    a, model = agent(cfg, ["worktree", "shell"], [
        response(tool_use("submit_diagnosis", DIAG)), response(tool_use("shell", {"command": "sed", "timeout_s": None})),
        response(tool_use("submit_patch", {"summary": "x"}))], Box())
    result = a.run(ctx)
    assert result.fixed and "tests/" not in result.attempts[0].diff
    assert "undone, read-only: tests/test_discounts.py" in model.requests[2]["messages"][-1]["content"][0]["content"]
    assert {t["name"] for t in model.requests[0]["tools"]} == {"shell", "view_diff", "submit_diagnosis", "submit_patch"}


def test_features_that_need_a_working_copy_say_so(cfg):
    with pytest.raises(ValueError):
        agent(cfg, ["shell"], [])


def test_oneshot_edits_and_an_edit_that_does_not_apply(ctx, cfg):
    a, _ = agent(cfg, [], [answer(**DIAG, edits=[GOOD])])
    assert arch.oneshot(a, ctx, a.model).fixed
    a, _ = agent(cfg, [], [answer(**DIAG, edits=[NOPLACE])])
    result = arch.oneshot(a, ctx, a.model)
    assert not result.fixed and "not found" in result.attempts[0].apply_error


def test_oneshot_files_cannot_change_tests(ctx, cfg):
    text = (ctx.workspace / "pricing/discounts.py").read_text().replace("> BULK", ">= BULK")
    a, _ = agent(cfg, [], [answer(**DIAG, files=[{"path": "pricing/discounts.py", "content": text}])])
    assert arch.oneshot(a, ctx, a.model, "files").fixed
    a, _ = agent(cfg, [], [answer(**DIAG, files=[{"path": "tests/test_discounts.py", "content": ""}])])
    assert "read-only" in arch.oneshot(a, ctx, a.model, "files").attempts[0].reason


def test_pipeline_repairs_after_a_red_patch(ctx, cfg):
    a, model = agent(cfg, [], [answer(**DIAG, files_to_read=["pricing/cart.py", "nope.py", "../x"], searches=["BULK", "("]),
                               answer(edits=[BAD]), answer(edits=[GOOD])])
    result = arch.pipeline(a, ctx, a.model)
    assert result.fixed and len(result.attempts) == 2 and result.usage.calls == 3
    assert "=== search 'BULK' ===" in model.requests[1]["messages"][0]["content"]
    assert "BULK_THRESHOLD + 5" in model.requests[2]["messages"][0]["content"]


def test_candidates_picks_among_green_ones(ctx, cfg):
    other = {**GOOD, "new_string": "return not quantity < BULK_THRESHOLD"}
    a, _ = agent(cfg, [], [answer(**DIAG, edits=[e]) for e in (GOOD, BAD, other)] + [answer(evidence="", best=1)])
    result = arch.candidates(a, ctx, a.model)
    assert result.fixed and len(result.attempts) == 3 and result.usage.calls == 4
    green = [x.diff for x in result.attempts if x.passed]
    assert len(green) == 2 and result.final_patch.diff == green[-1]


def test_planner_hands_over_only_the_plan(ctx, cfg):
    a, model = agent(cfg, ["worktree"], [
        response(tool_use("submit_diagnosis", DIAG)),
        response(tool_use("edit_file", GOOD)), response(tool_use("submit_patch", {"summary": "x"}))])
    result = arch.planner(a, ctx, a.model)
    assert result.fixed and result.usage.calls == 3 and result.diagnosis
    assert "edit_file" not in [t["name"] for t in model.requests[0]["tools"]]
    assert len(model.requests[1]["messages"]) == 1 and DIAG["explanation"] in model.requests[1]["messages"][0]["content"]


def test_cascade_starts_the_strong_model_only_after_a_failure(ctx, cfg):
    cfg.attempt_budget = 1
    bad = [response(tool_use("edit_file", BAD)), response(tool_use("submit_patch", {"summary": "x"}))]
    good = [response(tool_use("edit_file", GOOD)), response(tool_use("submit_patch", {"summary": "x"}))]
    a, _ = agent(cfg, ["worktree", "nodiag"], bad)
    strong = ScriptedModel(good, model="claude-opus-5-6")
    strong.cfg = cfg
    result = arch.cascade(a, ctx, strong)
    assert result.fixed and len(result.attempts) == 2 and len(strong.requests[0]["messages"]) == 1
    assert "Earlier attempts" in strong.requests[0]["messages"][0]["content"]
    assert (ctx.attempts_dir.parent / "transcript-cheap.json").exists()
    a, _ = agent(cfg, ["worktree", "nodiag"], good[:0] + [response(tool_use("edit_file", GOOD)),
                                                       response(tool_use("submit_patch", {"summary": "x"}))])
    assert arch.cascade(a, ctx, ScriptedModel([])).fixed


def test_gate_follows_the_memory_rules(tmp_path):
    assert [allowed(x) for x in (1.4, 1.5, 2.9, 3.0)] == [0, 1, 1, 3]
    from cifix.lab.gate import _try_lock

    held = _try_lock(tmp_path / "a")
    assert held and _try_lock(tmp_path / "a") is None
    held.close()
    again = _try_lock(tmp_path / "a")
    assert again
    again.close()
    assert Gate(tmp_path / "gate").most == 3


def test_scope_without_a_python_change_is_the_failing_tests_files(ctx):
    assert variants.scope_tests(ctx, "") == ["tests/test_discounts.py"]


def test_scope_limit_and_log_rows(tmp_path, ctx, cfg):
    a, _ = agent(cfg, [], [answer(**DIAG, edits=[GOOD])])
    result = arch.oneshot(a, ctx, a.model)
    key = lab.patch_key(ctx.task.task_id, result.final_patch.diff)
    assert lab.is_correct(ctx.task.task_id, result, {}) is None
    assert lab.is_correct(ctx.task.task_id, result, {key: {"verdict": "minor_flaw"}}) is True
    assert lab.is_correct(ctx.task.task_id, result, {key: {"verdict": "uncertain"}}) is False
    row = lab.row_for(lab.Arm(exp="E", arm="a"), 1, ctx.task, result, tools={})
    lab.append(row, tmp_path / "log.jsonl")
    assert json.loads((tmp_path / "log.jsonl").read_text())["passed"] is True


# ------------------------------------------------------------ objections that a script has to show
class ScriptSandbox(LocalSandbox):
    """Runs a script on the tree itself and hands back the files it wrote, as the lab sandbox does."""

    def script(self, slug, env, tree, command, timeout_s=120):
        import subprocess
        import sys

        subprocess.run([sys.executable, *command[1:]], cwd=tree, timeout=timeout_s, check=True)
        return "", {"cifix_probe_tmp/results.json": (tree / "cifix_probe_tmp" / "results.json").read_bytes()}, []


def test_what_a_script_shows_decides_where_an_objection_goes():
    from cifix.agent.counter import classify

    assert classify("holds", "holds", "fails") == "regression"
    assert classify("fails", "holds", "fails") == "intent"  # only the breaking change made it hold
    assert classify("holds", "fails", "fails") == classify("fails", "fails", "fails") == "unfixed"
    assert classify("holds", "fails", "holds") == "refuted"
    assert classify("holds", "holds", "broken") == "broken"


@pytest.mark.parametrize("verdict", ["refuted", "regression"])
def test_only_a_confirmed_objection_goes_back(ctx, cfg, verdict):
    holds = "discounts._is_bulk(discounts.BULK_THRESHOLD)"
    check = holds if verdict == "refuted" else f"not {holds}"
    script = f"from pricing import discounts\nassert {check}\n"
    objection = answer(evidence="at the threshold", defect="wrong_or_incomplete", verdict="reject")
    turns = [response(tool_use("submit_diagnosis", DIAG)), response(tool_use("edit_file", GOOD)),
             response(tool_use("submit_patch", {"summary": "inclusive"})), objection, answer(testable=True, script=script)]
    if verdict == "regression":
        turns.append(response(tool_use("submit_patch", {"summary": "it is right"})))
    a, model = agent(cfg, ["worktree", "honest", "review", "counter"], turns, ScriptSandbox())
    result = a.run(ctx)
    review = result.attempts[0].review
    assert result.fixed and review.checked == verdict and review.script == script
    assert review.sent_back == review.kept == (verdict == "regression")


def test_counter_needs_review(cfg):
    with pytest.raises(ValueError, match="counter needs review"):
        agent(cfg, ["worktree", "honest", "counter"], [])


def test_confirm_runs_the_whole_suite_once_the_scoped_tests_are_green(ctx, cfg):
    turns = [response(tool_use("submit_diagnosis", DIAG)), response(tool_use("edit_file", GOOD)),
             response(tool_use("submit_patch", {"summary": "x"}))]
    a, _ = agent(cfg, ["worktree", "scoped", "confirm"], turns)
    result = a.run(ctx)
    assert result.fixed and result.attempts[0].scope is None
    assert set(result.attempts[0].full.outcomes) == set(ctx.baseline_full.outcomes)
    with pytest.raises(ValueError, match="confirm needs scoped"):
        agent(cfg, ["worktree", "confirm"], [])


def test_confirm_rejects_a_patch_that_breaks_a_test_outside_the_scope(ctx, cfg):
    ctx.scope, ctx.confirm = lambda c, d: ["tests/test_discounts.py"], True
    elsewhere = "tests/test_orders.py::test_total"  # the toy project has one test file, so this one is made up
    real = LocalSandbox.run_tests

    class Breaks(LocalSandbox):
        def run_tests(self, slug, env, tree, cmd, select=None):
            run = real(self, slug, env, tree, cmd, select)
            if select is None or elsewhere in select:
                run.outcomes[elsewhere] = "failed"
            return run

    from cifix.agent.verify import verify_patch

    att = verify_patch(ctx, Breaks(), ctx.task.human_diff, 1)
    assert not att.passed and att.new_failures == [elsewhere]


def test_the_held_out_runner_runs_a_design_once_and_logs_every_task(ctx, cfg, tmp_path, monkeypatch):
    import tarfile

    from cifix.bench.store import BenchStore
    from cifix.lab import final

    task = ctx.task.model_copy(update={"split": "test"})
    trees = cfg.data_dir / "bench" / "trees"
    trees.mkdir(parents=True)
    with tarfile.open(trees / f"{task.task_id}.tar.gz", "w:gz") as tf:
        for f in (p for p in ctx.workspace.rglob("*") if p.is_file() and ".git" not in p.relative_to(ctx.workspace).parts):
            tf.add(f, f.relative_to(ctx.workspace).as_posix())
    BenchStore(cfg.bench_db).save_task(task)

    class Model(ScriptedModel):
        def __init__(self, cfg, key):
            super().__init__([response(tool_use("submit_diagnosis", DIAG)), response(tool_use("edit_file", GOOD)),
                              response(tool_use("submit_patch", {"summary": "x"}))])
            self.cfg, self.seconds = cfg, 1.5

    class Box(LocalSandbox):
        def __init__(self, cfg, gate, cache):
            super().__init__()
            self.seconds = 2.0

    logged = []
    monkeypatch.setattr(final, "load_config", lambda **kw: cfg.model_copy(update=kw))
    monkeypatch.setattr(final, "TimedModel", Model)
    monkeypatch.setattr(final, "CountingSandbox", Box)
    monkeypatch.setattr(final, "get_secret", lambda name: "none")
    monkeypatch.setattr(final, "append", logged.append)
    monkeypatch.chdir(tmp_path)
    out = final.main(["full", "claude-haiku-5-5", "scoped,confirm,worktree"], results_md=tmp_path / "RESULTS.md")
    assert out["complete"] and [(r["task"], r["passed"], r["exp"]) for r in logged] == [(task.task_id, True, "FINAL")]
    assert (logged[0]["model_seconds"], logged[0]["test_seconds"]) == (3.0, 2.0)  # loop and reviewer clients
    out = final.main(["full", "claude-haiku-5-5", "scoped,confirm,worktree"], results_md=tmp_path / "RESULTS.md")
    assert out["complete"] and len(logged) == 1  # nothing is run twice


def test_headers_let_a_plain_diff_change_two_files(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    for name in ("a.py", "b.py", "gone.py"):
        (repo / name).write_text("x = 1\ny = 2\n", encoding="utf-8", newline="\n")
    gitutil.snapshot(repo, "x")
    plain = ("--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n-x = 1\n+x = 3\n y = 2\n"
             "--- a/b.py\n+++ b/b.py\n@@ -1,2 +1,2 @@\n x = 1\n-y = 2\n+y = 3\n"
             "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+z = 1\n"
             "--- a/gone.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-x = 1\n-y = 2\n")
    assert "a.py" in gitutil.apply_patch(repo, plain)  # what v1 does, and must keep doing
    fixed = gitutil.with_git_headers(plain)
    assert gitutil.apply_patch(repo, fixed) is None and gitutil.with_git_headers(fixed) == fixed
    assert (repo / "a.py").read_text() + (repo / "b.py").read_text() == "x = 3\ny = 2\nx = 1\ny = 3\n"
    assert (repo / "new.py").exists() and not (repo / "gone.py").exists()


def test_declining_counts_as_right_only_when_the_test_was_at_fault():
    from cifix.lab.run import is_correct
    from cifix.models import TaskResult

    def declined(task_id):
        return TaskResult(task_id=task_id, config="full", model="m", prompt_version="v1", started_at="2026-12-24", status="declined")

    assert is_correct("ansible__ansible-lint-42267811000", declined("ansible__ansible-lint-42267811000"), {}) is True
    assert is_correct("pallets__click-46977496399", declined("pallets__click-46977496399"), {}) is False


def test_a_script_escaped_twice_is_repaired_and_others_are_left_alone():
    from cifix.agent.counter import unescaped

    good = 'text = "a\\nb"\nassert text.count("\\n") == 1\n'
    assert unescaped(good) == good
    twice = json.dumps(good)[1:-1]
    assert "\n" not in twice and unescaped(twice) == good
    assert unescaped("not python (\\n") == "not python (\\n"
