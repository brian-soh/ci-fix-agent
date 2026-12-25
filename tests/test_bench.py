"""Benchmark mining, freezing and running, offline: saved GitHub JSON, a mocked HTTP transport,
a local fixture repo as the 'remote', LocalSandbox instead of Docker and a scripted model."""

import json
from pathlib import Path

import httpx
import pytest

from cifix import gitutil
from cifix.agent.loop import Agent
from cifix.bench.build import Builder, _windows, split_for, task_id_for
from cifix.bench.mine import Candidate, find_pairs, label_cause, pick_job, python_from_log, python_from_text
from cifix.bench.repos import RepoRecipe
from cifix.bench.run import run_bench
from cifix.bench.store import BenchStore
from cifix.cost import Ledger
from cifix.fixtures import TEST_CMD, build_fixture
from cifix.logs import as_actions_log
from cifix.sources.github import GitHub

from .conftest import LocalSandbox, ScriptedModel, response, run_local, tool_use

DATA = Path(__file__).parent / "data" / "github"


def run(id_, sha, conclusion, created, branch="feat", head_repo="me/r", event="pull_request", wf=1, name="Tests"):
    return {"id": id_, "head_sha": sha, "conclusion": conclusion, "status": "completed", "created_at": created,
            "run_started_at": created, "head_branch": branch, "head_repository": {"full_name": head_repo},
            "event": event, "workflow_id": wf, "name": name, "pull_requests": [], "html_url": f"u/{id_}"}


# ------------------------------------------------------------------ pairing
def test_pairs_take_the_last_red_before_green_and_skip_rerun_passes():
    runs = [
        run(1, "g0", "success", "2026-12-01T00:00:00Z"),
        run(2, "a1", "failure", "2026-12-02T00:00:00Z"),
        run(3, "a2", "failure", "2026-12-03T00:00:00Z"),
        run(4, "b", "success", "2026-12-04T00:00:00Z"),
        # same commit failed then passed on a rerun: flaky, not a fix
        run(5, "c", "failure", "2026-12-05T00:00:00Z"),
        run(6, "c", "success", "2026-12-06T00:00:00Z"),
    ]
    pairs = find_pairs("o/r", runs)
    assert [(p.sha_a, p.sha_b, p.green_sha) for p in pairs] == [("a2", "b", "g0")]
    assert pairs[0].key == "o/r#3" and pairs[0].run_b == 4


def test_pairs_keep_forks_with_the_same_branch_name_apart():
    runs = [
        run(1, "x1", "failure", "2026-12-01T00:00:00Z", branch="main", head_repo="alice/r"),
        run(2, "y1", "success", "2026-12-02T00:00:00Z", branch="main", head_repo="bob/r"),
        run(3, "x2", "success", "2026-12-03T00:00:00Z", branch="main", head_repo="alice/r"),
        run(4, "z", "failure", "2026-12-04T00:00:00Z", event="schedule"),
        run(5, "z2", "success", "2026-12-05T00:00:00Z", event="schedule"),
    ]
    pairs = find_pairs("o/r", runs)
    assert [(p.head_repo, p.sha_a, p.sha_b) for p in pairs] == [("alice/r", "x1", "x2")]


def test_pairs_from_real_runs():
    runs = json.loads((DATA / "marshmallow_runs.json").read_text(encoding="utf-8"))["workflow_runs"]
    pairs = find_pairs("marshmallow-code/marshmallow", runs)
    assert pairs, "the saved sample has a failure->success pair"
    for p in pairs:
        a = next(r for r in runs if r["id"] == p.run_a)
        b = next(r for r in runs if r["id"] == p.run_b)
        assert a["conclusion"] == "failure" and b["conclusion"] == "success"
        assert a["head_repository"]["full_name"] == b["head_repository"]["full_name"] == p.head_repo
        assert a["head_branch"] == b["head_branch"] and a["workflow_id"] == b["workflow_id"]
    # action_required / cancelled runs never pair
    assert all(r["conclusion"] in ("failure", "success") for p in pairs for r in runs if r["id"] in (p.run_a, p.run_b))


def test_job_choice_python_version_and_labels():
    jobs = [
        {"id": 1, "name": "tests (windows-latest, 3.13)", "conclusion": "failure", "labels": ["windows-latest"]},
        {"id": 2, "name": "tests (ubuntu-latest, 3.11)", "conclusion": "failure", "labels": ["ubuntu-latest"]},
        {"id": 3, "name": "tests (ubuntu-latest, 3.13)", "conclusion": "failure", "labels": ["ubuntu-latest"]},
        {"id": 4, "name": "tests (ubuntu-latest, pypy3.10)", "conclusion": "failure", "labels": ["ubuntu-latest"]},
        {"id": 5, "name": "tests (ubuntu-latest, 3.14)", "conclusion": "success", "labels": ["ubuntu-latest"]},
    ]
    assert pick_job(jobs)["id"] == 3
    assert pick_job([jobs[0]]) is None
    assert python_from_text("py312-tests") == "3.12" and python_from_text("Python 3.10 / linux") == "3.10"
    assert python_from_text("3.8") is None and python_from_text("3.16") is None  # no image for them
    assert python_from_text("test (Python 3.15, SQLite 3.54.1)") == "3.15" == python_from_text("tests (3.15t)")
    assert python_from_log("##[group]Run actions/setup-python\nSuccessfully set up CPython (3.11.9)") == "3.11"
    assert label_cause("E   ModuleNotFoundError: No module named 'x'", ["a.py"]).value == "import_or_missing_module"
    assert label_cause("E   AttributeError: 'Item' has no attribute 'qty'", ["a.py"]).value == "type_or_attribute_error"
    assert label_cause("E   assert 10 == 9", ["a.py"]).value == "logic_bug"
    assert label_cause("anything", ["pyproject.toml"]).value == "dependency_or_version"


def test_split_is_stable_and_shared_by_a_branch():
    c1 = Candidate(key="o/r#1", repo="o/r", workflow="T", workflow_id=1, event="push", head_repo="o/r",
                   branch="b", run_a=1, sha_a="a", started_a="t", run_b=2, sha_b="b")
    c2 = c1.model_copy(update={"key": "o/r#9", "run_a": 9})
    assert split_for(c1) == split_for(c2) in ("dev", "test")
    splits = {split_for(c1.model_copy(update={"branch": f"b{i}"})) for i in range(40)}
    assert splits == {"dev", "test"}
    assert _windows(__import__("datetime").date(2026, 1, 1), __import__("datetime").date(2026, 1, 31)) == [
        "2026-01-01..2026-01-15", "2026-01-16..2026-01-30", "2026-01-31..2026-01-31"]


# ------------------------------------------------------------ freeze a task
def mock_github(handlers: dict) -> GitHub:
    def handle(request: httpx.Request) -> httpx.Response:
        for (method, path), fn in handlers.items():
            if request.method == method and request.url.path == path:
                return fn(request)
        return httpx.Response(404, json={"message": f"no mock for {request.method} {request.url.path}"})

    return GitHub(token="test", transport=httpx.MockTransport(handle))


@pytest.fixture
def remote(tmp_path):
    """The pricing fixture as a 'GitHub' repo, plus commits that must be rejected."""
    fx = build_fixture("pricing", tmp_path / "remote")
    extra = {}

    def commit_on_a(name, rel, transform):
        gitutil.git(["checkout", "-q", "-B", name, fx.commit_a], fx.path)
        p = fx.path / rel
        p.write_text(transform(p.read_text()))
        extra[name] = gitutil.commit_all(fx.path, name, "2026-01-04T00:00:00Z")

    commit_on_a("edits-test", "tests/test_discounts.py", lambda t: t.replace("== 9.0", "== 10.0") + "\n# x\n")
    commit_on_a("no-fix", "pricing/__init__.py", lambda t: t + "\n# unrelated\n")
    commit_on_a("too-big", "pricing/discounts.py", lambda t: t + "".join(f"\nX{i} = {i}" for i in range(60)))
    return fx, extra


def candidate(fx, sha_b=None, **kw) -> Candidate:
    return Candidate(key="o/r#101", repo="o/r", workflow="Tests", workflow_id=1, event="pull_request",
                     head_repo="o/r", branch="fix-thing", run_a=101, sha_a=fx.commit_a,
                     started_a="2026-12-01T10:00:00Z", run_b=102, sha_b=sha_b or fx.commit_b,
                     green_sha=fx.green, **kw)


@pytest.fixture
def builder(cfg, remote, tmp_path):
    fx, _ = remote
    tree = tmp_path / "tree-a"
    gitutil.export_tree(fx.path, fx.commit_a, tree)
    at_a = run_local(tree, TEST_CMD)
    log = as_actions_log("python -m pytest -q", at_a.output, at_a.exit_code)
    jobs = {"total_count": 2, "jobs": [
        {"id": 900, "name": "tests (ubuntu-latest, 3.12)", "conclusion": "failure", "labels": ["ubuntu-latest"]},
        {"id": 901, "name": "tests (windows-latest, 3.12)", "conclusion": "failure", "labels": ["windows-latest"]},
    ]}
    gh = mock_github({
        ("GET", "/repos/o/r/actions/runs/101/jobs"): lambda r: httpx.Response(200, json=jobs),
        ("GET", "/repos/o/r/actions/jobs/900/logs"): lambda r: httpx.Response(200, text=log),
    })
    b = Builder(cfg, gh, LocalSandbox(), BenchStore(cfg.bench_db), log=lambda m: None)
    b.remote_url = lambda repo: str(fx.path)
    return b


RECIPE = RepoRecipe(repo="o/r", workflows=["Tests"], test_cmd=TEST_CMD)


def test_diff_stage_rules(builder, remote):
    fx, extra = remote
    assert builder.check_diff(candidate(fx)) is None
    assert builder.check_diff(candidate(fx, extra["edits-test"])) == "fix touches tests or CI"
    assert builder.check_diff(candidate(fx, extra["too-big"])) == "diff over 50 lines"
    # an amended, force-pushed fix: B is a sibling of A, judged by the tree diff A..B
    gitutil.git(["checkout", "-q", "-B", "amended", fx.green], fx.path)
    (fx.path / "pricing" / "discounts.py").write_bytes(gitutil.git(["show", f"{fx.commit_b}:pricing/discounts.py"], fx.path).stdout)
    for rel in ("tests/test_discounts.py", "pricing/__init__.py"):
        (fx.path / rel).write_bytes(gitutil.git(["show", f"{fx.commit_a}:{rel}"], fx.path).stdout)
    sibling = gitutil.commit_all(fx.path, "amended fix", "2026-01-05T00:00:00Z")
    c = candidate(fx, sibling)
    assert builder.check_diff(c) is None and c.b_descends is False and c.files == ["pricing/discounts.py"]


def test_log_reproduce_and_freeze(builder, remote, cfg):
    fx, extra = remote
    c = candidate(fx)
    assert builder.check_diff(c) is None
    assert builder.fetch_log(c, RECIPE) is None
    assert c.job_id == 900 and c.python == "3.12"
    assert c.log_failed == ["tests/test_discounts.py::test_bulk_threshold_is_inclusive"]

    task, outcome = builder.reproduce(c, RECIPE)
    assert outcome == "frozen"
    assert task.task_id == task_id_for(c) == "o__r-101"
    assert task.failing_tests == c.log_failed
    assert task.human_files == ["pricing/discounts.py"] and task.cause_label.value == "logic_bug"
    assert task.env.exclude_newer == c.started_a and task.split == split_for(c)
    assert task.green_commit == fx.green and task.commit_b == fx.commit_b
    assert "pricing/discounts.py" in task.diff_from_green
    assert (cfg.data_dir / "bench" / "trees" / "o__r-101.tar.gz").stat().st_size > 0
    assert (cfg.work_dir / "tasks" / "o__r-101" / "baseline_full.json").exists()
    assert [t.task_id for t in builder.store.tasks()] == ["o__r-101"]

    # a later commit that doesn't fix the test is not a task
    bad = candidate(fx, extra["no-fix"]).model_copy(update={"key": "o/r#103", "run_a": 103})
    bad.log_failed = c.log_failed
    task, reason = builder.reproduce(bad, RECIPE)
    assert task is None and reason.startswith("B doesn't make the failing tests pass in the sandbox (")


def test_mine_uses_the_named_workflow_and_date_windows(cfg):
    runs = json.loads((DATA / "marshmallow_runs.json").read_text(encoding="utf-8"))["workflow_runs"]
    wf_id = runs[0]["workflow_id"]
    name = runs[0]["name"]

    def list_runs(request):
        lo, hi = request.url.params["created"].split("..")
        page = int(request.url.params.get("page", 1))
        hits = [r for r in runs if r["workflow_id"] == wf_id and lo <= r["created_at"][:10] <= hi]
        return httpx.Response(200, json={"workflow_runs": hits if page == 1 else []})

    gh = mock_github({
        ("GET", "/repos/o/r/actions/workflows"): lambda r: httpx.Response(
            200, json={"workflows": [{"id": wf_id, "name": name}, {"id": 1, "name": "other"}]}),
        ("GET", f"/repos/o/r/actions/workflows/{wf_id}/runs"): list_runs,
    })
    b = Builder(cfg, gh, LocalSandbox(), BenchStore(cfg.bench_db), log=lambda m: None)
    import datetime as dt

    added = b.mine(RepoRecipe(repo="o/r", workflows=[name]), dt.date(2026, 9, 19), dt.date(2026, 12, 31))
    expected = find_pairs("o/r", [r for r in runs if r["workflow_id"] == wf_id], {name})
    assert added == len(expected)
    assert b.mine(RepoRecipe(repo="o/r", workflows=[name]), dt.date(2026, 9, 19), dt.date(2026, 12, 31)) == 0


def test_run_bench_scores_stores_and_resumes(builder, remote, cfg, tmp_path):
    fx, _ = remote
    c = candidate(fx)
    builder.check_diff(c)
    builder.fetch_log(c, RECIPE)
    task, _ = builder.reproduce(c, RECIPE)
    diag = {"failing_step": "python -m pytest -q", "failing_tests": task.failing_tests,
            "cause_category": "logic_bug", "suspected_files": ["pricing/discounts.py"], "explanation": "> vs >="}
    model = ScriptedModel([response(tool_use("submit_diagnosis", diag)),
                           response(tool_use("submit_patch", {"diff": task.human_diff, "summary": "inclusive"}))])
    agent = Agent(cfg, model, Ledger(cfg.spend_db, 100), builder.sandbox)
    results_md = tmp_path / "RESULTS.md"
    summary = run_bench(cfg, builder.store, agent, task.split, "full", log=lambda m: None, results_md=results_md)
    assert summary["fixed"] == 1 and summary["tasks"] == 1 and summary["complete"]
    assert summary["diagnosis_accuracy"] == 1.0 and summary["cause_accuracy"] == 1.0
    run_dir = cfg.results_dir / summary["run"]
    assert (run_dir / "summary.md").exists() and (run_dir / "tasks.csv").exists()
    assert "fixed 1 of 1" in results_md.read_text(encoding="utf-8")

    # resuming the same run makes no model calls (ScriptedModel would raise: it has no responses left)
    again = run_bench(cfg, builder.store, agent, task.split, "full", log=lambda m: None, results_md=results_md)
    assert again["fixed"] == 1 and not model.responses


def _frozen(builder, fx):
    c = candidate(fx)
    builder.check_diff(c)
    builder.fetch_log(c, RECIPE)
    task, _ = builder.reproduce(c, RECIPE)
    return task


class BrokenSandbox(LocalSandbox):
    """Docker going away mid-task."""

    def run_tests(self, slug, env, tree, test_cmd, select=None):
        from cifix.models import TestRun

        return TestRun(args=[], exit_code=-1, infra_error="Cannot connect to the Docker daemon")


def test_infra_failure_stops_the_run_without_saving_a_result(builder, remote, cfg, tmp_path):
    fx, _ = remote
    task = _frozen(builder, fx)
    diag = {"failing_step": "x", "failing_tests": task.failing_tests, "cause_category": "logic_bug",
            "suspected_files": ["pricing/discounts.py"], "explanation": "e"}
    model = ScriptedModel([response(tool_use("submit_diagnosis", diag)),
                           response(tool_use("submit_patch", {"diff": task.human_diff, "summary": "s"}))])
    agent = Agent(cfg, model, Ledger(cfg.spend_db, 100), BrokenSandbox())
    summary = run_bench(cfg, builder.store, agent, task.split, "full", log=lambda m: None,
                        results_md=tmp_path / "RESULTS.md")
    assert not summary["complete"] and "while verifying" in summary["stopped"] and "Docker" in summary["stopped"]
    assert not model.responses  # it got as far as verifying the patch (the baseline came from the freeze cache)
    assert builder.store.results(summary["run"]) == []  # nothing saved: a resume retries the task
    assert not (tmp_path / "RESULTS.md").exists()


def test_nothing_ran_is_reported_as_such(builder, remote):
    fx, _ = remote
    c = candidate(fx)
    builder.check_diff(c)
    c.log_failed = ["tests/test_gone.py::test_missing", "test_inner.py::test_from_a_nested_run"]
    task, reason = builder.reproduce(c, RECIPE)
    assert task is None and reason.startswith("none of the log's failing tests is a file")
    # a file with no tests in it: pytest runs nothing, and says why
    c.log_failed = ["pricing/discounts.py::test_x"]
    task, reason = builder.reproduce(c, RECIPE)
    assert task is None and reason.startswith("nothing ran at A (exit 5)")
    # a real test file whose id doesn't exist (exit 4): rerun by file, and report that the test wasn't run
    c.log_failed = ["tests/test_discounts.py::test_no_such_test"]
    task, reason = builder.reproduce(c, RECIPE)
    assert task is None and reason == "the log's failing tests don't fail at A in the sandbox (1 not run)"
    # nested-run names and a stale id mixed with a real failing test: the real one is kept
    assert builder.fetch_log(c, RECIPE) is None  # saves the CI log the freezer stores with the task
    c.log_failed = ["test_inner.py::test_x", "tests/test_discounts.py::test_no_such_test",
                    "tests/test_discounts.py::test_bulk_threshold_is_inclusive"]
    task, reason = builder.reproduce(c, RECIPE)
    assert reason == "frozen" and task.failing_tests == ["tests/test_discounts.py::test_bulk_threshold_is_inclusive"]


def test_pytest_summary_counts():
    from cifix.bench.build import pytest_counts

    out = "....F\n=== short test summary info ===\nFAILED t.py::a\n== 1 failed, 4 passed, 2 skipped, 1 error in 0.52s =="
    assert pytest_counts(out) == {"failed": 1, "passed": 4, "skipped": 2, "error": 1}
    assert pytest_counts("collected 0 items\n\n=== no tests ran in 0.01s ===") == {}


def test_held_out_set_needs_final_and_runs_once(monkeypatch, cfg):
    from typer.testing import CliRunner

    from cifix import cli
    from cifix.models import TaskResult

    monkeypatch.setattr(cli, "_cfg", lambda **kw: cfg)
    runner = CliRunner()
    res = runner.invoke(cli.app, ["bench", "run", "--set", "test"])
    assert res.exit_code == 2 and "--final" in res.output
    res = runner.invoke(cli.app, ["bench", "run", "--set", "test", "--final", "--limit", "3"])
    assert res.exit_code == 2 and "partial" in res.output
    store = BenchStore(cfg.bench_db)
    store.save_result(f"test-full-{cfg.model}-high-a5-promptv1",
                      TaskResult(task_id="x", config="full", model=cfg.model, prompt_version="v1", started_at="t"))
    res = runner.invoke(cli.app, ["bench", "run", "--set", "test", "--final"])
    assert res.exit_code == 2 and "already a test-set run" in res.output


def test_a_design_with_other_features_gets_its_own_held_out_run(cfg):
    from cifix.bench.run import other_final_runs
    from cifix.models import TaskResult

    store, first = BenchStore(cfg.bench_db), f"test-full-{cfg.model}-medium-a3-promptv1-worktree"
    store.save_result(first, TaskResult(task_id="x", config="full", model=cfg.model, prompt_version="v1", started_at="t"))
    (cfg.results_dir / first).mkdir(parents=True)
    (cfg.results_dir / first / "settings.json").write_text('{"features": ["worktree"]}', encoding="utf-8")
    cfg.features = []
    assert other_final_runs(cfg, store, "full", "v1") == []
    cfg.features = ["worktree"]
    assert other_final_runs(cfg, store, "full", "again") == [first]
    assert other_final_runs(cfg, store, "full", first) == []


def test_api_errors_stop_the_run_unless_the_task_is_too_big(builder, remote, cfg, tmp_path):
    import anthropic

    fx, _ = remote
    task = _frozen(builder, fx)

    def raising(status, message):
        class Model(ScriptedModel):
            def create(self, **kw):
                req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                raise anthropic.APIStatusError(message, response=httpx.Response(status, request=req), body=None)
        return Model([])

    for status, message, saved in ((400, "Your credit balance is too low", False),
                                   (500, "overloaded", False),
                                   (400, "prompt is too long: 2000000 tokens > 1000000 maximum", True)):
        agent = Agent(cfg, raising(status, message), Ledger(cfg.spend_db, 100), builder.sandbox)
        name = f"t-{status}-{saved}"
        summary = run_bench(cfg, builder.store, agent, task.split, "full", name=name, log=lambda m: None,
                            results_md=tmp_path / "RESULTS.md")
        results = builder.store.results(name)
        assert bool(results) == saved, message
        assert summary["complete"] == saved


def test_per_repo_time_limit_reaches_the_run_and_not_the_env_key(cfg, monkeypatch):
    from cifix.models import EnvSpec
    from cifix.sandbox.docker import Sandbox

    slow = EnvSpec(install=["true"], test_timeout_s=1800)
    assert slow.key() == EnvSpec(install=["true"]).key()  # cached baselines and frozen tasks stay valid
    sb = Sandbox(cfg.sandbox)
    seen = {}
    monkeypatch.setattr(sb, "ensure_image", lambda slug, env, tree: "img")
    monkeypatch.setattr(sb, "run", lambda image, tree, args, timeout_s=None: seen.setdefault("t", timeout_s))
    sb.run_tests("o/r", slow, Path("."), ["python", "-m", "pytest"])
    assert seen["t"] == 1800
    seen.clear()
    sb.run_tests("o/r", EnvSpec(), Path("."), ["python", "-m", "pytest"])
    assert seen["t"] is None  # Sandbox.run falls back to config test_timeout_s


def test_plugin_writes_its_report_only_from_the_xdist_controller(tmp_path, monkeypatch):
    import importlib.util
    from types import SimpleNamespace

    spec = importlib.util.spec_from_file_location("cifix_pytest_plugin", Path("cifix/sandbox/cifix_pytest_plugin.py"))
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    report = tmp_path / "report.json"
    monkeypatch.setenv("CIFIX_REPORT", str(report))
    plugin.pytest_runtest_logreport(SimpleNamespace(nodeid="t.py::a", when="call", outcome="failed"))
    plugin.pytest_sessionfinish(SimpleNamespace(config=SimpleNamespace(workerinput={})), 1)  # a worker
    assert not report.exists()
    plugin.pytest_sessionfinish(SimpleNamespace(config=SimpleNamespace()), 1)  # the controller
    assert json.loads(report.read_text())["outcomes"] == {"t.py::a": "failed"}


def test_a_pair_gets_the_install_steps_of_its_ci_job(builder, remote):
    fx, _ = remote
    recipe = RepoRecipe(repo="o/r", workflows=["Tests"], install=["core"], install_by_job={"optional": ["full"]})
    assert builder.env_for(candidate(fx, job_name="tests / 3.12 / core,optional deps"), recipe).install == ["full"]
    assert builder.env_for(candidate(fx, job_name="tests / 3.12 / core deps"), recipe).install == ["core"]
    assert builder.env_for(candidate(fx), recipe).install == ["core"]


def test_repeats_and_variants_are_separate_runs(cfg):
    from cifix.bench.run import _pin_settings, run_name_for, settings_of

    base = run_name_for(cfg, "dev", "full")
    assert run_name_for(cfg, "dev", "full", rep=2) == base + "-r2"
    variant = cfg.model_copy(update={"features": ["b", "a"]})
    assert run_name_for(variant, "dev", "full") == base + "-a+b"
    assert run_name_for(variant, "dev", "baseline") == run_name_for(cfg, "dev", "baseline")

    _pin_settings(cfg, "x", settings_of(cfg, "dev", "full"))
    _pin_settings(cfg, "x", settings_of(cfg, "dev", "full"))  # a resume with the same settings is fine
    with pytest.raises(ValueError, match="other settings"):
        _pin_settings(cfg, "x", settings_of(variant, "dev", "full"))
