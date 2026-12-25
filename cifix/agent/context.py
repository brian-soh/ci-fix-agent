"""Everything one task run needs: the task, a clean workspace at the failing commit,
the trimmed log, and the full-suite baseline at the failing commit."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import gitutil
from ..config import Config
from ..guard import GuardResult, check_diff
from ..logs import TrimmedLog, trim_log
from ..models import TaskSpec, TestRun
from ..sandbox.docker import Sandbox, SandboxError

BASELINE_LIMIT_S = 3600  # for the one full run that measures how long the suite normally takes
SLACK = 3  # a patched suite may take this many times as long: a busy machine must not fail a correct patch


@dataclass
class TaskContext:
    task: TaskSpec
    workspace: Path  # one-commit snapshot of the failing commit: no later history is reachable
    attempts_dir: Path
    trimmed: TrimmedLog
    baseline_full: TestRun
    limit_s: int | None = None  # time limit for each test run; None = the sandbox's own
    prompt_names: dict[str, str] = field(default_factory=dict)  # prompts to use instead, for tasks that aren't CI failures
    guard: Callable[[str], GuardResult] = check_diff
    # Tests to run instead of the whole suite when checking a patch; None = the whole suite.
    scope: Callable[[TaskContext, str], list[str]] | None = None
    confirm: bool = False  # with a scope: also run the whole suite once a patch is green on the scope
    headers: bool = False  # give each file of a submitted diff its `diff --git` line before applying it
    notes: str = ""  # added to the first message: a plan from another model, or what failed before

    def run_tests(self, sandbox: Sandbox, tree: Path, select: list[str] | None = None) -> TestRun:
        env = self.task.env.model_copy(update={"test_timeout_s": self.limit_s}) if self.limit_s else self.task.env
        return sandbox.run_tests(self.task.repo, env, tree, self.task.test_cmd, select)


def prepare(task: TaskSpec, source_repo: Path, sandbox: Sandbox, cfg: Config, run_baseline: bool = True,
            run: str | None = None) -> TaskContext:
    """`run` gives a benchmark run its own workspace, attempts and transcript, so repeats never overwrite
    each other; the full-suite result at the failing commit is shared, since it can't differ."""
    task_root = cfg.work_dir / "tasks" / task.task_id
    root = cfg.work_dir / "runs" / run / task.task_id if run else task_root
    workspace = root / "workspace"
    gitutil.remove_tree(workspace)
    if source_repo.is_file():  # a frozen benchmark task: A's files as a .tar.gz
        import tarfile

        workspace.mkdir(parents=True, exist_ok=True)
        with tarfile.open(source_repo, "r:gz") as tf:
            tf.extractall(workspace, filter="data")
    else:
        gitutil.export_tree(source_repo, task.commit_a, workspace)
    gitutil.snapshot(workspace, "failing commit")
    attempts = root / "attempts"
    gitutil.remove_tree(attempts)
    attempts.mkdir(parents=True, exist_ok=True)

    limit = task.env.test_timeout_s or cfg.sandbox.test_timeout_s
    baseline = TestRun(args=[], exit_code=-1, infra_error="baseline not run")
    if run_baseline:
        cache = task_root / "baseline_full.json"
        key = {"commit": task.commit_a, "cmd": task.test_cmd, "env": task.env.key()}
        if cache.exists():
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("key") == key and not data["run"].get("timed_out"):
                baseline = TestRun.model_validate(data["run"])
        if baseline.infra_error:
            env = task.env.model_copy(update={"test_timeout_s": max(limit, BASELINE_LIMIT_S)})
            baseline = sandbox.run_tests(task.repo, env, workspace, task.test_cmd)
            if baseline.timed_out:  # a cut-off run hides failures the repo already had
                raise SandboxError(f"the suite at the failing commit didn't finish in {env.test_timeout_s} s")
            if not baseline.infra_error:
                task_root.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps({"key": key, "run": baseline.model_dump()}), encoding="utf-8")

    trimmed = trim_log(task.raw_log, cfg.log_token_budget, cfg.chars_per_token)
    if not baseline.infra_error:
        limit = max(limit, int(SLACK * baseline.duration_s))
    return TaskContext(task=task, workspace=workspace, attempts_dir=attempts, trimmed=trimmed,
                       baseline_full=baseline, limit_s=limit)
