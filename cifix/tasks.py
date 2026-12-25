"""Turn fixture repos into TaskSpecs (the CI log comes from running the tests at the failing commit)."""

from __future__ import annotations

import json
from pathlib import Path

from . import gitutil
from .config import Config
from .fixtures import FIXTURE_ENV, TEST_CMD, FixtureRepo, build_fixture, checkout
from .logs import as_actions_log, parse_failed_tests
from .models import TaskSpec
from .sandbox.docker import Sandbox, SandboxError


def fixture_root(cfg: Config) -> Path:
    return cfg.work_dir / "fixtures"


def load_fixture(name: str, cfg: Config) -> FixtureRepo:
    return build_fixture(name, fixture_root(cfg) / "repos")


def fixture_task(fx: FixtureRepo, sandbox: Sandbox, cfg: Config) -> TaskSpec:
    cache = fixture_root(cfg) / f"{fx.name}.task.json"
    if cache.exists():
        task = TaskSpec.model_validate_json(cache.read_text(encoding="utf-8"))
        if task.commit_a == fx.commit_a and task.commit_b == fx.commit_b:
            return task
    tree = checkout(fx, fx.commit_a, fixture_root(cfg) / "trees" / f"{fx.name}-a")
    run = sandbox.run_tests(f"fixture:{fx.name}", FIXTURE_ENV, tree, TEST_CMD)
    if run.infra_error:
        raise SandboxError(f"fixture {fx.name}: {run.infra_error}")
    step = " ".join(TEST_CMD)
    task = TaskSpec(
        task_id=f"fixture-{fx.name}",
        repo=f"fixture:{fx.name}",
        commit_a=fx.commit_a,
        green_commit=fx.green,
        failing_tests=parse_failed_tests(run.output) or sorted(run.failed),
        failing_step=step,
        raw_log=as_actions_log(step, run.output, run.exit_code),
        diff_from_green=gitutil.diff(fx.path, fx.green, fx.commit_a),
        test_cmd=TEST_CMD,
        env=FIXTURE_ENV,
        commit_b=fx.commit_b,
        human_diff=gitutil.diff(fx.path, fx.commit_a, fx.commit_b),
        human_files=gitutil.changed_files(fx.path, fx.commit_a, fx.commit_b),
        cause_label=fx.cause_label,
    )
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(task.model_dump(mode="json"), indent=1), encoding="utf-8")
    return task
