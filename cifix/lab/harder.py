"""Harder tasks: bugs reported in public issues and fixed in November and December 2026, after the models' training data.

The tree is the commit before the fix plus the fix's own tests, so the tests fail; the "CI log" is their real output.
Kept in data/harder.db (split "harder"), apart from the frozen benchmark. GitHub is only read.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .. import gitutil
from ..bench.store import BenchStore
from ..config import load_config
from ..guard import is_test_path
from ..logs import as_actions_log
from ..models import CauseCategory, EnvSpec, TaskSpec
from ..sandbox.docker import GENERIC_INSTALL
from .gate import Gate, LabSandbox
from .run import TASKS

DB = Path("data/harder.db")
PYTEST = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
REPOS = {  # test command, install, apt
    "PyCQA/isort": ([*PYTEST, "tests", "--ignore", "tests/integration/test_projects_using_isort.py"], GENERIC_INSTALL, ["git"]),
    "tobymao/sqlglot": ([*PYTEST, "tests/dialects/test_bigquery.py", "tests/dialects/test_presto.py", "tests/dialects/test_sqlite.py", "tests/dialects/test_trino.py", "tests/test_transforms.py"],  # the whole suite needs over 2 GB
                        ["uv pip install --no-cache -e . pytest duckdb pandas numpy pytz python-dateutil typing_extensions"], []),
    "networkx/networkx": ([*PYTEST, "networkx/algorithms", "--doctest-modules"],
                          ["uv pip install --no-cache -e . pytest numpy scipy"], []),
    "python-babel/babel": ([*PYTEST, "tests"], ["uv pip install --no-cache -e . pytest freezegun pytz tzdata"], []),
    "pypa/packaging": ([*PYTEST, "tests"], GENERIC_INSTALL, []),
    "dateutil/dateutil": ([*PYTEST, "tests"], ["uv pip install --no-cache -e . pytest pytest-cov hypothesis six", "uv pip install --no-cache --no-deps freezegun"], []),
}
PICKS = [("PyCQA/isort", 2674), ("PyCQA/isort", 2865), ("PyCQA/isort", 2734), ("tobymao/sqlglot", 9569), ("tobymao/sqlglot", 9597),
         ("networkx/networkx", 8979), ("networkx/networkx", 8993), ("pypa/packaging", 1531),
         ("dateutil/dateutil", 1617)]
QUERY = """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){title mergedAt commits{totalCount} files(first:50){nodes{path}}
 mergeCommit{oid parents(first:1){nodes{oid}}} closingIssuesReferences(first:1){nodes{number title body}}}}}"""


def pr_info(repo: str, number: int) -> dict:
    owner, name = repo.split("/")
    out = subprocess.run(["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"o={owner}", "-f", f"r={name}", "-F", f"n={number}"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)["data"]["repository"]["pullRequest"]


def clone(repo: str, root: Path, *shas: str) -> Path:
    path = root / repo.replace("/", "__")
    if not (path / ".git").exists():
        gitutil.git(["clone", "-q", "--filter=blob:none", "--no-checkout", f"https://github.com/{repo}.git", str(path)], root, timeout=1800)
    for sha in shas:
        if not gitutil.has_commit(path, sha):
            gitutil.git(["fetch", "-q", "origin", sha], path, timeout=900)
    return path


def build(repo: str, number: int, sandbox: LabSandbox, store: BenchStore, cfg, log=print) -> None:
    task_id = f"{repo.replace('/', '__')}-pr{number}"
    if task_id in TASKS.ids():
        return
    info = pr_info(repo, number)
    fix, before = info["mergeCommit"]["oid"], info["mergeCommit"]["parents"]["nodes"][0]["oid"]
    path = clone(repo, cfg.work_dir / "repos", fix, before)
    # a PR merged by rebase has several commits on the main branch, and the merge commit is only the last of them
    for _ in range(info["commits"]["totalCount"] - 1):
        if {f["path"] for f in info["files"]["nodes"]} <= set(gitutil.changed_files(path, before, fix)):
            break
        before = gitutil.out(["rev-parse", f"{before}^"], path).strip()
    files = gitutil.changed_files(path, before, fix)
    # the PR's test data counts as tests too, so that they fail for the bug and not for a missing file
    tests = [f for f in files if is_test_path(f) or "/tests/" in f"/{f}"]
    source = [f for f in files if f not in tests]
    cmd, install, apt = REPOS[repo]
    env = EnvSpec(python="3.12", install=list(install), apt_packages=apt, exclude_newer=info["mergedAt"], test_timeout_s=1800)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        a, b = Path(d) / "a", Path(d) / "b"
        gitutil.export_tree(path, before, a)
        for rel in tests:
            data = gitutil.git(["show", f"{fix}:{rel}"], path, check=False)
            if data.returncode == 0:
                (a / rel).parent.mkdir(parents=True, exist_ok=True)
                (a / rel).write_bytes(data.stdout)
            else:
                (a / rel).unlink(missing_ok=True)
        gitutil.snapshot(a, "failing commit")
        gitutil.export_tree(path, fix, b)
        gitutil.snapshot(b, "fixed")
        run_files = [f for f in tests if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", f)]
        at_a, at_b = (sandbox.run_tests(repo, env, tree, cmd, run_files) for tree in (a, b))
        if at_a.infra_error or at_b.infra_error:
            log(f"{task_id}: REJECTED sandbox: {(at_a.infra_error or at_b.infra_error)[-600:]}")
            return
        failing = sorted(t for t in at_a.failed if at_b.outcomes.get(t) == "passed")
        if not failing:
            log(f"{task_id}: REJECTED A {at_a.summary()} | B {at_b.summary()} {at_a.output[-500:]}")
            return
        shown = sandbox.run_tests(repo, env, a, cmd, failing)
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w:gz") as tf:
            for f in sorted(p for p in a.rglob("*") if ".git" not in p.relative_to(a).parts and p.is_file()):
                tf.add(f, f.relative_to(a).as_posix())
        (cfg.data_dir / "bench" / "trees" / f"{task_id}.tar.gz").write_bytes(tar.getvalue())
        issue = info["closingIssuesReferences"]["nodes"][0]
        store.save_task(TaskSpec(
            task_id=task_id, repo=repo, commit_a=before, green_commit=before, failing_tests=failing, failing_step="Run tests",
            raw_log=as_actions_log("pytest", shown.output, shown.exit_code),
            diff_from_green=gitutil.git(["diff", before, fix, "--", *tests], path).stdout.decode("utf-8", "replace"),
            test_cmd=cmd, env=env, commit_b=fix, human_files=source, cause_label=CauseCategory.LOGIC, split="harder",
            human_diff=gitutil.git(["diff", before, fix, "--", *[f for f in source if f.endswith(".py")]], path).stdout.decode("utf-8", "replace"),
            meta={"pr": number, "title": info["title"], "merged": info["mergedAt"], "issue": issue}))
        log(f"{task_id}: frozen, {len(failing)} failing; A {at_a.summary()} | B {at_b.summary()} | source {source}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    cfg = load_config()
    sandbox = LabSandbox(cfg.sandbox, Gate(Path(".cifix/lab-gate")), cfg.work_dir / "lab-tests")
    store = BenchStore(DB)
    for repo, number in PICKS:
        try:
            build(repo, number, sandbox, store, cfg)
        except Exception as exc:  # noqa: BLE001 - one task's trouble shouldn't stop the others
            print(f"{repo} {number}: ERROR {type(exc).__name__}: {str(exc)[-700:]}")


if __name__ == "__main__":
    main()
